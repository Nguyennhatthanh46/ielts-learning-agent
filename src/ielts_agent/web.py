"""Local Writing practice API for the M1 browser demo."""

import csv
import json
import re
from collections.abc import Callable
from dataclasses import asdict
from typing import Annotated

from anyio import create_memory_object_stream, create_task_group, from_thread, to_thread
from fastapi import FastAPI, Path
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import field_validator
from starlette.exceptions import HTTPException

from .assessment import AssessmentError, AssessmentProgress, assess_submission
from .bank import ItemNotFound, load_item
from .config import Settings
from .retrieval import RubricError
from .schemas import Submission, WritingItem

ITEM_PATTERN = r"^WT[12]-[0-9]{3}$"
ERROR_MESSAGES = {
    "invalid_request": "Enter a valid writing question ID and a non-empty essay.",
    "item_not_found": "That writing question was not found.",
    "bank_unavailable": "The writing question bank is unavailable.",
    "assessment_unavailable": "Writing assessment is unavailable. Check the server configuration.",
    "rubric_unavailable": "The writing rubric is unavailable. Check the local index.",
    "assessment_failed": "The essay could not be assessed. Please try again.",
    "internal_error": "An unexpected error occurred.",
}


class AssessmentRequest(Submission):
    @field_validator("item_id")
    @classmethod
    def validate_item_id(cls, value: str) -> str:
        if not re.fullmatch(ITEM_PATTERN, value):
            raise ValueError("Invalid writing item ID.")
        return value

    @field_validator("essay_text")
    @classmethod
    def validate_utf8(cls, value: str) -> str:
        value.encode("utf-8")
        return value


class ApiError(Exception):
    def __init__(self, status: int, code: str):
        self.status = status
        self.code = code


def error_body(code: str) -> dict:
    return {"error": {"code": code, "message": ERROR_MESSAGES[code]}}


class AssessmentStream(StreamingResponse):
    """Forward worker events and stop the worker at the next callback on disconnect."""

    def __init__(self, worker: Callable[[Callable[[dict], None]], None]):
        self.worker = worker
        sender, receiver = create_memory_object_stream[bytes](1)
        self.sender = sender
        super().__init__(receiver, media_type="application/jsonl", headers={"Cache-Control": "no-store"})

    async def __call__(self, scope, receive, send) -> None:
        async def run_worker() -> None:
            def emit(event: dict) -> None:
                from_thread.check_cancelled()
                line = json.dumps(event, ensure_ascii=False) + "\n"
                from_thread.run(self.sender.send, line.encode("utf-8"))

            async with self.sender:
                await to_thread.run_sync(self.worker, emit, abandon_on_cancel=True)

        async with create_task_group() as tasks:
            async def watch_disconnect() -> None:
                await self.listen_for_disconnect(receive)
                tasks.cancel_scope.cancel()

            tasks.start_soon(watch_disconnect)
            tasks.start_soon(run_worker)
            try:
                await self.stream_response(send)
            except OSError:
                pass  # The client connection was closed during a write.
            finally:
                tasks.cancel_scope.cancel()


def run_assessment(item: WritingItem, submission: Submission, settings: Settings, emit: Callable[[dict], None]) -> None:
    def report(progress: AssessmentProgress) -> None:
        emit({"type": "progress", **{key: value for key, value in asdict(progress).items() if value is not None}})

    try:
        result, context = assess_submission(item, submission, settings, report)
        chunks = context.by_id
        sources = {}
        for criterion in result.criteria:
            for chunk_id in criterion.descriptor_refs:
                chunk = chunks[chunk_id]
                sources[chunk_id] = {"source_url": chunk.source_url, "source_page": chunk.source_page}
        event = {"type": "result", "assessment": result.model_dump(mode="json"), "rubric_sources": sources}
    except RubricError:
        event = {"type": "error", **error_body("rubric_unavailable")}
    except AssessmentError:
        event = {"type": "error", **error_body("assessment_failed")}
    except Exception:
        event = {"type": "error", **error_body("internal_error")}
    emit(event)


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="IELTS Learning Agent")

    def get_settings() -> Settings:
        try:
            return settings if settings is not None else Settings.from_env()
        except (ValueError, OSError):
            raise ApiError(503, "assessment_unavailable") from None

    def get_item(item_id: str, configuration: Settings) -> WritingItem:
        try:
            if not configuration.bank_dir.is_dir():
                raise OSError("Missing bank directory.")
            return load_item(item_id, configuration.bank_dir)
        except ItemNotFound:
            raise ApiError(404, "item_not_found") from None
        except (ValueError, OSError, AttributeError, csv.Error):
            raise ApiError(503, "bank_unavailable") from None

    @app.exception_handler(ApiError)
    async def api_error(_, exc: ApiError):
        return JSONResponse(error_body(exc.code), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def request_error(_, exc: RequestValidationError):
        status = 400 if any(error["type"] == "json_invalid" for error in exc.errors()) else 422
        return JSONResponse(error_body("invalid_request"), status_code=status)

    @app.exception_handler(HTTPException)
    async def http_error(_, exc: HTTPException):
        return JSONResponse(error_body("invalid_request"), status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(Exception)
    async def internal_error(_, __):
        return JSONResponse(error_body("internal_error"), status_code=500)

    @app.get("/api/writing/items")
    def list_items():
        configuration = get_settings()
        items = []
        try:
            for number in (1, 2):
                directory = configuration.bank_dir / f"writing_task_{number}"
                for path in sorted(directory.iterdir()):
                    if not path.is_dir() or not re.fullmatch(rf"WT{number}-[0-9]{{3}}", path.name):
                        continue
                    item = load_item(path.name, configuration.bank_dir)
                    items.append({
                        "item_id": item.item_id,
                        "task_type": item.test_part,
                        "label": item.content.title or item.topic,
                    })
        except (ValueError, OSError, AttributeError, csv.Error):
            raise ApiError(503, "bank_unavailable") from None
        if not items:
            raise ApiError(503, "bank_unavailable")
        return {"items": items}

    @app.get("/api/writing/items/{item_id}")
    def item_detail(item_id: Annotated[str, Path(pattern=ITEM_PATTERN)]):
        item = get_item(item_id, get_settings())
        return {
            "item_id": item.item_id,
            "task_type": item.test_part,
            "prompt_text": item.prompt_text,
            "task_data": item.task_data,
        }

    @app.post("/api/writing/assessments", response_class=StreamingResponse)
    def submit(submission: AssessmentRequest):
        configuration = get_settings()
        item = get_item(submission.item_id, configuration)
        if not configuration.api_key:
            raise ApiError(503, "assessment_unavailable")
        return AssessmentStream(lambda emit: run_assessment(item, submission, configuration, emit))

    return app


app = create_app()
