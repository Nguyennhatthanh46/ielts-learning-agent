"""Local IELTS practice and teacher review API."""

import csv
import json
import logging
import re
import sqlite3
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Annotated
from uuid import UUID

from anyio import create_memory_object_stream, create_task_group, to_thread
from anyio.from_thread import BlockingPortal
from fastapi import FastAPI, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from starlette.exceptions import HTTPException

from .assessment import AssessmentError, AssessmentProgress, assess_submission
from .bank import ItemNotFound, load_item
from .config import Settings
from .practice import TOPICS, PracticeItem, PracticeRequest, QuestionId
from .practice_audio import PracticeAudioError, synthesize_listening_audio
from .practice_generation import PracticeGenerationError, PracticeProviderError, generate_practice
from .practice_store import PracticeError, PracticeStore
from .retrieval import RubricError
from .schemas import StrictModel, Submission, Text, WritingItem
from .writing_store import DemoConfigurationError, SESSION_SECONDS, TEACHER_REVIEWED, WritingStore, attempt_summary
from .writing_workflow import ReviewError as ApiError, WritingWorkflow

LOGGER = logging.getLogger(__name__)
ITEM_PATTERN = r"^WT[12]-[0-9]{3}$"
SESSION_COOKIE = "ielts_session"
NO_STORE = {"Cache-Control": "no-store"}
ERROR_MESSAGES = {
    "invalid_request": "Check the information you entered and try again.",
    "item_not_found": "That writing question was not found.",
    "bank_unavailable": "The writing question bank is unavailable.",
    "assessment_unavailable": "Writing assessment is unavailable. Check the server configuration.",
    "rubric_unavailable": "The writing rubric is unavailable. Check the local index.",
    "assessment_failed": "The essay could not be assessed. Please try again.",
    "invalid_credentials": "The username or password is incorrect.",
    "authentication_required": "Sign in to continue.",
    "forbidden": "This action is unavailable for your account.",
    "invalid_origin": "This action must come from the IELTS Learning Agent.",
    "attempt_not_found": "That writing attempt was not found.",
    "review_not_ready": "This writing attempt is not ready for review.",
    "storage_unavailable": "Writing review storage is unavailable. Check the server configuration and try again.",
    "practice_item_not_found": "That practice exercise was not found.",
    "practice_item_retired": "That Listening exercise is no longer available.",
    "practice_attempt_not_found": "That practice attempt was not found.",
    "practice_attempt_submitted": "This practice attempt has already been submitted.",
    "practice_unavailable": "Reading and Listening practice is unavailable. Check the server configuration.",
    "practice_provider_unavailable": "Exercise generation is unavailable. Check the server configuration and try again.",
    "practice_generation_failed": "The exercise did not pass verification. Please try again.",
    "practice_audio_not_found": "That exercise has no Listening audio.",
    "practice_audio_unavailable": "Listening audio could not be prepared. Please try again.",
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


class LoginRequest(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=1024)


class PracticeAttemptRequest(StrictModel):
    item_id: Text

    @field_validator("item_id")
    @classmethod
    def validate_utf8(cls, value: str) -> str:
        value.encode("utf-8")
        return value


class PracticeSubmitRequest(StrictModel):
    answers: dict[QuestionId, str]

    @field_validator("answers")
    @classmethod
    def validate_utf8(cls, answers: dict[str, str]) -> dict[str, str]:
        for value in answers.values():
            value.encode("utf-8")
        return answers


def session_payload(user: sqlite3.Row) -> dict:
    return {key: user[key] for key in ("id", "username", "role")}


def require_origin(request: Request) -> None:
    if request.headers.get("origin") != f"{request.url.scheme}://{request.url.netloc}":
        raise ApiError(403, "invalid_origin")


def error_body(code: str) -> dict:
    return {"error": {"code": code, "message": ERROR_MESSAGES[code]}}


class AssessmentStream(StreamingResponse):
    """Forward worker events and stop the worker at the next callback on disconnect."""

    def __init__(self, worker: Callable[[Callable[[dict], None]], None]):
        self.worker = worker
        sender, receiver = create_memory_object_stream[bytes](1)
        self.sender = sender
        super().__init__(receiver, media_type="application/jsonl", headers=NO_STORE)

    async def __call__(self, scope, receive, send) -> None:
        async def run_worker() -> None:
            async with self.sender, BlockingPortal() as portal:
                def emit(event: dict) -> None:
                    line = json.dumps(event, ensure_ascii=False) + "\n"
                    portal.call(self.sender.send, line.encode("utf-8"))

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


def assessment_payload(item: WritingItem, submission: Submission, settings: Settings, emit: Callable[[dict], None]) -> dict:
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
        return {"assessment": result.model_dump(mode="json"), "rubric_sources": sources}
    except RubricError:
        raise ApiError(503, "rubric_unavailable") from None
    except AssessmentError:
        raise ApiError(503, "assessment_failed") from None
    except Exception:
        raise ApiError(500, "internal_error") from None


def run_assessment(workflow: WritingWorkflow, attempt_id: str, assess: Callable[[], dict], emit: Callable[[dict], None]) -> None:
    try:
        workflow.run_scoring(attempt_id, assess)
        event = {"type": "pending_review", "attempt_id": attempt_id, "status": "pending_review"}
    except ApiError as exc:
        event = {"type": "error", **error_body(exc.code)}
    except (sqlite3.Error, OSError):
        event = {"type": "error", **error_body("storage_unavailable")}
    except Exception:
        event = {"type": "error", **error_body("internal_error")}
    emit(event)


def create_app(settings: Settings | None = None) -> FastAPI:
    workflow: WritingWorkflow | None = None
    practice: PracticeStore | None = None

    @asynccontextmanager
    async def lifespan(_):
        nonlocal workflow, practice
        try:
            configuration = get_settings()
            local = configuration.project_dir / ".local"
            service = WritingWorkflow(WritingStore(local / "m2.sqlite3"), local / "m2_checkpoints.sqlite3",
                                      configuration)
            await to_thread.run_sync(service.setup)
            workflow = service
        except DemoConfigurationError as exc:
            LOGGER.warning("%s", exc)
        except (ApiError, sqlite3.Error, OSError):
            LOGGER.warning("Writing review storage could not be initialized.")
        if workflow is not None:
            try:
                store = PracticeStore(workflow.store)
                await to_thread.run_sync(store.setup, workflow.settings.bank_dir)
                practice = store
            except (ValueError, sqlite3.Error, OSError):
                LOGGER.warning("Reading and Listening storage or seed bank could not be initialized.")
        try:
            yield
        finally:
            workflow = None
            practice = None

    app = FastAPI(title="IELTS Learning Agent", lifespan=lifespan)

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

    def get_workflow() -> WritingWorkflow:
        if workflow is None:
            raise ApiError(503, "storage_unavailable")
        return workflow

    def current_user(request: Request, role: str | None = None) -> sqlite3.Row:
        user = get_workflow().store.user_for_token(request.cookies.get(SESSION_COOKIE))
        if user is None:
            raise ApiError(401, "authentication_required")
        if role is not None and user["role"] != role:
            raise ApiError(403, "forbidden")
        return user

    def get_practice() -> PracticeStore:
        if practice is None:
            raise ApiError(503, "practice_unavailable")
        return practice

    @app.exception_handler(ApiError)
    @app.exception_handler(PracticeError)
    async def api_error(_, exc: ApiError | PracticeError):
        return JSONResponse(error_body(exc.code), status_code=exc.status, headers=NO_STORE)

    @app.exception_handler(sqlite3.Error)
    async def storage_error(_, __):
        return JSONResponse(error_body("storage_unavailable"), status_code=503, headers=NO_STORE)

    @app.exception_handler(PracticeAudioError)
    async def practice_audio_error(_, __):
        return JSONResponse(error_body("practice_audio_unavailable"), status_code=503, headers=NO_STORE)

    @app.exception_handler(RequestValidationError)
    async def request_error(_, exc: RequestValidationError):
        status = 400 if any(error["type"] == "json_invalid" for error in exc.errors()) else 422
        return JSONResponse(error_body("invalid_request"), status_code=status, headers=NO_STORE)

    @app.exception_handler(HTTPException)
    async def http_error(_, exc: HTTPException):
        return JSONResponse(error_body("invalid_request"), status_code=exc.status_code,
                            headers={**NO_STORE, **(exc.headers or {})})

    @app.exception_handler(Exception)
    async def internal_error(_, __):
        return JSONResponse(error_body("internal_error"), status_code=500, headers=NO_STORE)

    @app.post("/api/session")
    def login(credentials: LoginRequest, request: Request):
        require_origin(request)
        try:
            session = get_workflow().store.login(credentials.username, credentials.password,
                                                 request.cookies.get(SESSION_COOKIE))
        except UnicodeError:
            session = None
        if session is None:
            raise ApiError(401, "invalid_credentials")
        user, token = session
        response = JSONResponse(session_payload(user), headers=NO_STORE)
        response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="lax",
                            secure=request.url.scheme == "https")
        return response

    @app.get("/api/session")
    def session(request: Request):
        return JSONResponse(session_payload(current_user(request)), headers=NO_STORE)

    @app.delete("/api/session")
    def logout(request: Request):
        require_origin(request)
        current_user(request)
        get_workflow().store.logout(request.cookies[SESSION_COOKIE])
        response = Response(status_code=204, headers=NO_STORE)
        response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="lax", secure=request.url.scheme == "https")
        return response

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
            "question_type": item.question_type,
            "title": item.content.title,
            "prompt_text": item.prompt_text,
            "task_data": item.task_data,
        }

    @app.post("/api/writing/assessments", response_class=StreamingResponse)
    def submit(submission: AssessmentRequest, request: Request):
        require_origin(request)
        learner = current_user(request, "learner")
        service = get_workflow()
        item = get_item(submission.item_id, service.settings)
        if not service.settings.api_key:
            raise ApiError(503, "assessment_unavailable")
        attempt_id = service.store.create_attempt(learner, item.item_id, submission.essay_text)

        def worker(emit: Callable[[dict], None]) -> None:
            run_assessment(service, attempt_id, lambda: assessment_payload(item, submission, service.settings, emit), emit)

        return AssessmentStream(worker)

    @app.get("/api/writing/attempts")
    def list_attempts(request: Request):
        user = current_user(request)
        return JSONResponse({"attempts": get_workflow().store.list_attempts(user)}, headers=NO_STORE)

    @app.get("/api/writing/attempts/{attempt_id}")
    def attempt_detail(attempt_id: UUID, request: Request):
        user = current_user(request)
        row = get_workflow().store.attempt(str(attempt_id))
        if row is None:
            raise ApiError(404, "attempt_not_found")
        teacher = user["role"] == "teacher"
        in_scope = row["class_id"] == user["class_id"] if teacher else row["learner_id"] == user["id"]
        if not in_scope:
            raise ApiError(404, "attempt_not_found")
        result = attempt_summary(row)
        published = row["status"] == "published"
        if published or (teacher and row["status"] == "pending_review"):
            result.update(json.loads(row["result_json"]), essay_text=row["essay_text"],
                          source=TEACHER_REVIEWED if published else "AI estimate")
        return JSONResponse(result, headers=NO_STORE)

    @app.post("/api/writing/attempts/{attempt_id}/approve")
    def approve(attempt_id: UUID, request: Request):
        require_origin(request)
        teacher = current_user(request, "teacher")
        identifier = str(attempt_id)
        get_workflow().approve_attempt(identifier, teacher)
        return JSONResponse({"attempt_id": identifier, "status": "published"}, headers=NO_STORE)

    @app.get("/api/writing/weekly-report")
    def weekly_report(request: Request):
        learner = current_user(request, "learner")
        return JSONResponse(get_workflow().store.weekly_report(learner["id"]), headers=NO_STORE)

    @app.get("/api/practice/items")
    def practice_items(request: Request):
        current_user(request, "learner")
        return JSONResponse({
            "items": get_practice().list_items(),
            "topics": [{"id": identifier, "label": label} for identifier, label in TOPICS.items()],
        }, headers=NO_STORE)

    @app.post("/api/practice/items/generate")
    def generate_item(payload: PracticeRequest, request: Request):
        require_origin(request)
        current_user(request, "learner")
        store = get_practice()
        configuration = get_workflow().settings

        def save(item: PracticeItem) -> bool:
            if item.skill == "reading":
                return store.save_item(item)
            if store.has_listening_text(item.text):
                return False
            return store.save_item(item, synthesize_listening_audio(item, configuration))

        try:
            item = generate_practice(payload, configuration, save)
        except PracticeProviderError:
            raise ApiError(503, "practice_provider_unavailable") from None
        except PracticeGenerationError:
            raise ApiError(502, "practice_generation_failed") from None
        except OSError:
            raise ApiError(503, "practice_unavailable") from None
        return JSONResponse(item.summary(), headers=NO_STORE)

    @app.post("/api/practice/attempts")
    def create_practice_attempt(payload: PracticeAttemptRequest, request: Request):
        require_origin(request)
        learner = current_user(request, "learner")
        attempt = get_practice().create_attempt(learner["id"], payload.item_id)
        return JSONResponse(attempt, headers=NO_STORE)

    @app.get("/api/practice/attempts/{attempt_id}")
    def get_practice_attempt(attempt_id: UUID, request: Request):
        learner = current_user(request, "learner")
        return JSONResponse(get_practice().attempt(learner["id"], str(attempt_id)), headers=NO_STORE)

    @app.post("/api/practice/attempts/{attempt_id}/audio")
    def get_practice_audio(attempt_id: UUID, request: Request):
        require_origin(request)
        learner = current_user(request, "learner")
        configuration = get_workflow().settings
        wav = get_practice().audio_for_attempt(
            learner["id"], str(attempt_id), lambda item: synthesize_listening_audio(item, configuration),
        )
        return Response(wav, media_type="audio/wav", headers=NO_STORE)

    @app.post("/api/practice/attempts/{attempt_id}/submit")
    def submit_practice_attempt(attempt_id: UUID, payload: PracticeSubmitRequest, request: Request):
        require_origin(request)
        learner = current_user(request, "learner")
        result = get_practice().submit(learner["id"], str(attempt_id), payload.answers)
        return JSONResponse(result, headers=NO_STORE)

    return app


app = create_app()
