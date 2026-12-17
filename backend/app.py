"""FastAPI REST host & composition root for IELTS Learning Agent (P1 - T17).

Wires all 7 P1 use cases, AssistantAgent, ToolGateway, BankService Startup Gate,
KnowledgeIndex, SQLite WAL + SqliteSaver, seed, and 12-month retention cleanup.

Mandatory concurrency rule (plan.md section 5.1, tasks.md T17):
- Every route touching SQLite or LLM MUST be declared with synchronous ``def``
  (executed on FastAPI's threadpool, never ``async def``) so polling
  ``GET /api/runs/{run_id}`` is never blocked.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import logging
from pathlib import Path
from typing import Any, get_args
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import desc, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.config import PROJECT_ROOT, Settings, get_settings
from backend.db import (
    Attempt,
    ExecutionTrace,
    LearnerWeakness,
    StudyPlanRow,
    TeacherClass,
    User,
    create_db_engine,
    create_uc10_checkpointer,
    init_db,
    loads_json,
    make_session_factory,
    run_retention_cleanup,
    seed_database,
    session_scope,
    utc_now,
)
from backend.harness import (
    _ACTIVE_RUNS_LOCK,
    AssistantAgent,
    AttemptService,
    RunTracer,
    SkillRegistry,
    ToolGateway,
    compute_system_metrics,
    get_run_status,
)
from backend.knowledge import BankService, KnowledgeIndex
from backend.llm import LLMClientProtocol, LLMTransportError, build_llm_client
from backend.schemas import (
    ActivityToggleRequest,
    ApiErrorResponse,
    AttemptDetail,
    AttemptSummary,
    BankItemDetail,
    BankItemSummary,
    ChatRequest,
    ClassWeeklyReport,
    ConfirmRequest,
    DraftAttemptRequest,
    ErrorCode,
    GenerateItemRequest,
    GoalsRequest,
    LearnerWeaknessItem,
    PlanDecisionRequest,
    ReviewQueueResponse,
    RunStatusResponse,
    SelectAccountRequest,
    SpeakingTurnRequest,
    StartSpeakingRequest,
    StudyPlan,
    SubmitAttemptRequest,
    SubmitStepRequest,
    SystemMetricsResponse,
    TeacherReviewRequest,
    WeaknessPatchRequest,
    WeeklyProgressReport,
)
from backend.security import (
    ActorContext,
    SecurityError,
    assert_can_access_learner,
    assert_teacher,
    get_actor_context,
    record_audit_log,
    validate_media_path,
)
from backend.uc01_placement import PlacementService, PlacementSessionDTO
from backend.uc02_writing import WritingService
from backend.uc03_speaking import SpeakingService, SpeakingSessionDTO
from backend.uc04_reading_listening import ReadingListeningService
from backend.uc05_memory_plan import MemoryPlanService
from backend.uc07_council import CouncilService
from backend.uc10_report_review import ReportReviewService

VALID_ERROR_CODES: frozenset[str] = frozenset(get_args(ErrorCode))


# ---------------------------------------------------------------------------
# Composition Container
# ---------------------------------------------------------------------------


@dataclass
class _AppContainer:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    checkpointer: Any
    bank: BankService
    knowledge: KnowledgeIndex
    llm: LLMClientProtocol
    skills: SkillRegistry
    gateway: ToolGateway
    attempt_service: AttemptService
    active_runs: dict[str, dict[str, Any]]
    uc01: PlacementService
    uc02: WritingService
    uc03: SpeakingService
    uc04: ReadingListeningService
    uc05: MemoryPlanService
    uc07: CouncilService
    uc10: ReportReviewService
    assistant: AssistantAgent


def _normalize_error_code(raw_code: str, status_code: int) -> ErrorCode:
    """Ensure every emitted error_code belongs to Contract A ErrorCode."""
    if raw_code in VALID_ERROR_CODES:
        return raw_code  # type: ignore[return-value]
    if status_code == 401:
        return "UNAUTHENTICATED"
    if status_code == 403:
        return "ACCESS_DENIED"
    if status_code == 404:
        return "NOT_FOUND"
    if status_code == 409:
        return "CONFLICT"
    if status_code == 422:
        return "SCORING_FAILED"
    if status_code == 502:
        return "TTS_UNAVAILABLE"
    return "INVALID_INPUT"


def _today_vn(settings: Settings) -> date:
    return utc_now().replace(tzinfo=timezone.utc).astimezone(ZoneInfo(settings.APP_TIMEZONE)).date()


def _iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _get_container(request: Request) -> _AppContainer:
    return request.app.state.container


def _get_actor(
    request: Request,
    x_demo_user: str | None = Header(default=None, alias="X-Demo-User"),
) -> ActorContext:
    container = _get_container(request)
    with session_scope(container.session_factory) as s:
        return get_actor_context(x_demo_user, s)


def _validate_client_run_id(
    container: _AppContainer,
    actor: ActorContext,
    run_id: str | None,
) -> str | None:
    """Reject duplicate or cross-actor client-supplied X-Run-Id before creating a RunTracer."""
    if not run_id or not run_id.strip():
        return None
    cleaned = run_id.strip()

    existing_actor: str | None = None
    exists = False
    with _ACTIVE_RUNS_LOCK:
        rec = container.active_runs.get(cleaned)
        if rec is not None:
            exists = True
            existing_actor = rec.get("actor_id")

    if not exists:
        with session_scope(container.session_factory) as s:
            row = s.get(ExecutionTrace, cleaned)
            if row is not None:
                exists = True
                existing_actor = row.actor_id

    if exists:
        if existing_actor != actor.user_id:
            _audit_denied(container, actor, cleaned, "run_id_hijack_denied")
            raise SecurityError(
                403,
                "ACCESS_DENIED",
                "Không được phép sử dụng mã phiên thực thi thuộc về người dùng khác.",
            )
        raise SecurityError(
            409,
            "CONFLICT",
            f"Mã phiên thực thi '{cleaned}' đã tồn tại.",
        )
    return cleaned


@contextmanager
def _run_scope(
    container: _AppContainer,
    *,
    uc_type: str,
    actor: ActorContext,
    run_id: str | None,
) -> Iterator[RunTracer]:
    """Track an endpoint execution in RAM-first RunTracer and persist once on exit."""
    validated_run_id = _validate_client_run_id(container, actor, run_id)
    tracer = RunTracer(
        run_id=validated_run_id,
        uc_type=uc_type,
        actor_id=actor.user_id,
        session_factory=container.session_factory,
        active_runs=container.active_runs,
    )
    status = "completed"
    termination_reason = "completed"
    try:
        yield tracer
    except SecurityError as exc:
        status = "failed"
        termination_reason = exc.error_code.lower()
        tracer.add_step(f"{uc_type}_error", status="failed", error_detail=exc.message_vi)
        raise
    except Exception as exc:
        status = "failed"
        termination_reason = type(exc).__name__
        tracer.add_step(f"{uc_type}_error", status="failed", error_detail=str(exc))
        raise
    finally:
        tracer.finish(status=status, termination_reason=termination_reason)


def _plan_row_to_dto(row: StudyPlanRow) -> StudyPlan:
    return StudyPlan(
        plan_id=row.plan_id,
        learner_id=row.learner_id,
        target_band=row.target_band,
        exam_date=row.exam_date,
        weekly_hours_limit=row.weekly_hours_limit,
        approval_status=row.approval_status,  # type: ignore[arg-type]
        rejection_reason=row.rejection_reason,
        feasibility_warning=row.feasibility_warning,
        priority_weakness_ids=loads_json(row.priority_weakness_ids_json) or [],
        weeks=loads_json(row.weeks_json) or [],
    )


def _attempt_to_summary(row: Attempt, actor: ActorContext) -> AttemptSummary:
    hide_score = actor.role == "learner" and row.status == "pending_review"
    return AttemptSummary(
        attempt_id=row.attempt_id,
        learner_id=row.learner_id,
        uc_type=row.uc_type,  # type: ignore[arg-type]
        skill=row.skill,  # type: ignore[arg-type]
        item_id=row.item_id,
        question_type=row.question_type,
        status=row.status,  # type: ignore[arg-type]
        score_source=None if hide_score else row.score_source,  # type: ignore[arg-type]
        overall_band=None if hide_score else row.overall_band,
        submitted_at=row.submitted_at,
    )


def _audit_denied(container: _AppContainer, actor: ActorContext, target_id: str, reason: str) -> None:
    record_audit_log(
        container.session_factory,
        actor_id=actor.user_id,
        actor_role=actor.role,
        action="access_denied",
        target_id=target_id,
        reason=reason,
    )


# ---------------------------------------------------------------------------
# FastAPI Application Factory
# ---------------------------------------------------------------------------


logger = logging.getLogger(__name__)


def _reset_embedding_space(
    sf: Any,
    knowledge: KnowledgeIndex,
    bank: BankService,
    llm: LLMClientProtocol,
) -> None:
    """EMBEDDING_PROVIDER changed since the index was built: drop vectors from the old space.

    Stored weakness vectors are cleared (UC-05/UC-10 re-embed rows whose blob is NULL on demand) and
    the .npz index is rebuilt in the current space. If the embedder is unreachable, the stale vectors
    stay ignored in memory and dedup/plagiarism fall back to lexical + on-the-fly embedding.
    """
    with session_scope(sf) as s:
        s.execute(update(LearnerWeakness).values(embedding_blob=None))
    try:
        knowledge.build_index(bank_items=bank.get_rl_texts(), embedder=llm)
    except LLMTransportError as exc:
        logger.warning("Could not rebuild knowledge index for the new embedding space: %s", exc)


def create_app(
    settings: Settings | None = None,
    llm_client: LLMClientProtocol | None = None,
    *,
    run_seed: bool = True,
    run_retention: bool = True,
    validate_bank_minimums: bool = True,
    frontend_dist_dir: str | Path | None = None,
) -> FastAPI:
    """Create a configured FastAPI application with isolated lifespan resources."""
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = create_db_engine(cfg.DATABASE_URL)
        init_db(engine)
        sf = make_session_factory(engine)

        # Startup Gate: validate bank metadata & minimum item counts before serving requests
        bank = BankService(cfg.BANK_DIR, validate_minimums=validate_bank_minimums)
        llm: LLMClientProtocol = llm_client if llm_client is not None else build_llm_client(cfg)
        knowledge = KnowledgeIndex(
            cfg.KNOWLEDGE_DIR,
            cfg.KNOWLEDGE_INDEX_PATH,
            embedder=llm,
            embedding_model_id=cfg.embedding_space_id,
            embedding_dim=cfg.EMBEDDING_DIM,
        )
        skills = SkillRegistry(cfg.SKILLS_DIR)

        if run_seed:
            seed_path = cfg.SEED_DIR / "demo_seed.json"
            if seed_path.is_file():
                with session_scope(sf) as s:
                    seed_database(s, seed_path=seed_path)

        if knowledge.index_model_mismatch:
            _reset_embedding_space(sf, knowledge, bank, llm)

        if run_retention:
            with session_scope(sf) as s:
                run_retention_cleanup(s, as_of_date=_today_vn(cfg))

        checkpointer = create_uc10_checkpointer(cfg.CHECKPOINT_DB_PATH)
        active_runs: dict[str, dict[str, Any]] = {}
        gateway = ToolGateway(
            session_factory=sf,
            bank_service=bank,
            knowledge_index=knowledge,
            llm_client=llm,
            settings=cfg,
        )
        attempt_service = AttemptService(settings=cfg)

        uc05 = MemoryPlanService(
            session_factory=sf,
            llm_client=llm,
            skill_registry=skills,
            bank_service=bank,
            settings=cfg,
        )
        uc05.register_tools(gateway)

        uc01 = PlacementService(
            session_factory=sf,
            bank_service=bank,
            knowledge_index=knowledge,
            llm_client=llm,
            memory_plan_service=uc05,
            settings=cfg,
        )
        uc02 = WritingService(
            session_factory=sf,
            bank_service=bank,
            knowledge_index=knowledge,
            llm_client=llm,
            skill_registry=skills,
            attempt_service=attempt_service,
            memory_plan_service=uc05,
            settings=cfg,
        )
        uc03 = SpeakingService(
            session_factory=sf,
            bank=bank,
            knowledge=knowledge,
            llm=llm,
            skills=skills,
            attempt_service=attempt_service,
            memory_service=uc05,
            settings=cfg,
        )
        uc04 = ReadingListeningService(
            session_factory=sf,
            bank=bank,
            knowledge=knowledge,
            llm=llm,
            skills=skills,
            memory_service=uc05,
            settings=cfg,
        )
        uc07 = CouncilService(
            session_factory=sf,
            bank_service=bank,
            knowledge_index=knowledge,
            llm_client=llm,
            skill_registry=skills,
            attempt_service=attempt_service,
            memory_plan_service=uc05,
            settings=cfg,
        )
        uc10 = ReportReviewService(
            session_factory=sf,
            llm_client=llm,
            gateway=gateway,
            checkpointer=checkpointer,
            memory_service=uc05,
            settings=cfg,
        )
        uc10.register_tools(gateway)

        assistant = AssistantAgent(
            llm_client=llm,
            tool_gateway=gateway,
            session_factory=sf,
            active_runs=active_runs,
        )

        app.state.container = _AppContainer(
            settings=cfg,
            engine=engine,
            session_factory=sf,
            checkpointer=checkpointer,
            bank=bank,
            knowledge=knowledge,
            llm=llm,
            skills=skills,
            gateway=gateway,
            attempt_service=attempt_service,
            active_runs=active_runs,
            uc01=uc01,
            uc02=uc02,
            uc03=uc03,
            uc04=uc04,
            uc05=uc05,
            uc07=uc07,
            uc10=uc10,
            assistant=assistant,
        )
        try:
            yield
        finally:
            conn = getattr(checkpointer, "conn", None)
            if conn is not None:
                try:
                    conn.close()
                except Exception:  # noqa: BLE001
                    pass
            engine.dispose()

    app = FastAPI(
        title="IELTS Learning Agent API (P1)",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.CORS_ORIGINS),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ------------------------------------------------------------------
    # Unified Contract A Error Handlers
    # ------------------------------------------------------------------

    @app.exception_handler(SecurityError)
    def handle_security_error(_request: Request, exc: SecurityError) -> JSONResponse:
        payload = ApiErrorResponse(
            error_code=_normalize_error_code(exc.error_code, exc.status_code),
            message_vi=exc.message_vi,
            details=jsonable_encoder(exc.details or {}),
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump(mode="json"))

    @app.exception_handler(RequestValidationError)
    def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        payload = ApiErrorResponse(
            error_code="INVALID_INPUT",
            message_vi="Dữ liệu đầu vào không hợp lệ.",
            details={"errors": jsonable_encoder(exc.errors())},
        )
        return JSONResponse(status_code=400, content=payload.model_dump(mode="json"))

    @app.exception_handler(LLMTransportError)
    def handle_llm_transport_error(request: Request, exc: LLMTransportError) -> JSONResponse:
        is_generation = request.url.path.startswith("/api/uc04/generate")
        error_code: ErrorCode = "GENERATION_FAILED" if is_generation else "SCORING_FAILED"
        payload = ApiErrorResponse(
            error_code=error_code,
            message_vi="Dịch vụ AI tạm thời gián đoạn, vui lòng thử lại sau.",
            details={"reason": str(exc)},
        )
        return JSONResponse(status_code=422, content=payload.model_dump(mode="json"))

    # ------------------------------------------------------------------
    # 1. System, Demo Auth, Media, Runs & Metrics
    # ------------------------------------------------------------------

    @app.get("/api/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/demo/accounts")
    def list_demo_accounts(c: _AppContainer = Depends(_get_container)) -> list[dict[str, Any]]:
        with session_scope(c.session_factory) as s:
            users = s.scalars(select(User).order_by(User.role, User.user_id)).all()
            tc_rows = s.scalars(select(TeacherClass)).all()
            teacher_map: dict[str, list[str]] = {}
            for tc in tc_rows:
                teacher_map.setdefault(tc.teacher_id, []).append(tc.class_id)
            return [
                {
                    "user_id": u.user_id,
                    "display_name": u.display_name,
                    "role": u.role,
                    "class_id": u.class_id,
                    "allowed_class_ids": (
                        sorted(teacher_map.get(u.user_id, []))
                        if u.role == "teacher"
                        else ([u.class_id] if u.class_id else [])
                    ),
                    "last_login_at": _iso_utc(u.last_login_at),
                }
                for u in users
            ]

    @app.post("/api/demo/select-account")
    def select_demo_account(
        req: SelectAccountRequest,
        c: _AppContainer = Depends(_get_container),
    ) -> dict[str, Any]:
        now = utc_now()
        with session_scope(c.session_factory) as s:
            actor = get_actor_context(req.user_id, s)
            user = s.get(User, actor.user_id)
            if user is None:
                raise SecurityError(401, "UNAUTHENTICATED", "Tài khoản không tồn tại trong hệ thống.")
            user.last_login_at = now
            s.flush()
            return {
                "user_id": user.user_id,
                "display_name": user.display_name,
                "role": actor.role,
                "class_id": actor.class_id,
                "allowed_class_ids": sorted(actor.allowed_class_ids),
                "last_login_at": _iso_utc(user.last_login_at),
            }

    @app.get("/api/media/{kind}/{rel_path:path}")
    def get_media_file(
        kind: str,
        rel_path: str,
        c: _AppContainer = Depends(_get_container),
    ) -> FileResponse:
        # Exempt from X-Demo-User so <audio>/<img> tags work directly; strictly guarded by validate_media_path.
        target = validate_media_path(kind, rel_path, bank_dir=c.settings.BANK_DIR)
        return FileResponse(path=str(target))

    @app.get("/api/runs/{run_id}", response_model=RunStatusResponse)
    def get_run(
        run_id: str,
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> RunStatusResponse:
        run_actor_id: str | None = None
        found = False
        with _ACTIVE_RUNS_LOCK:
            rec = c.active_runs.get(run_id)
            if rec is not None:
                found = True
                run_actor_id = rec.get("actor_id")

        if not found:
            with session_scope(c.session_factory) as s:
                row = s.get(ExecutionTrace, run_id)
                if row is not None:
                    found = True
                    run_actor_id = row.actor_id

        if not found:
            raise SecurityError(404, "NOT_FOUND", f"Không tìm thấy phiên thực thi '{run_id}'.")

        if run_actor_id is None:
            try:
                assert_teacher(actor)
            except SecurityError:
                _audit_denied(c, actor, run_id, "run_status_unowned_teacher_only")
                raise
        elif actor.user_id != run_actor_id:
            with session_scope(c.session_factory) as s:
                try:
                    assert_can_access_learner(actor, run_actor_id, None, s)
                except SecurityError as exc:
                    if exc.error_code == "ACCESS_DENIED":
                        _audit_denied(c, actor, run_id, "run_status_rbac_denied")
                    raise

        status = get_run_status(run_id, session_factory=c.session_factory, active_runs=c.active_runs)
        if status is None:
            raise SecurityError(404, "NOT_FOUND", f"Không tìm thấy phiên thực thi '{run_id}'.")
        return status

    @app.get("/api/system/metrics", response_model=SystemMetricsResponse)
    def get_system_metrics(
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> SystemMetricsResponse:
        try:
            assert_teacher(actor)
        except SecurityError:
            _audit_denied(c, actor, "system_metrics", "system_metrics_teacher_only")
            raise
        with session_scope(c.session_factory) as s:
            return compute_system_metrics(s)

    # ------------------------------------------------------------------
    # 2. Bank & Learner Profile Goals
    # ------------------------------------------------------------------

    @app.get("/api/bank/items", response_model=list[BankItemSummary])
    def list_bank_items(
        skill: str | None = Query(default=None),
        question_type: str | None = Query(default=None),
        topic: str | None = Query(default=None),
        difficulty: str | None = Query(default=None),
        target_band: float | None = Query(default=None),
        _actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> list[BankItemSummary]:
        items = c.bank.search_items(
            skill=skill,
            difficulty=difficulty,
            question_type=question_type,
            topic=topic,
            include_placement=False,
        )
        if target_band is not None:
            items = [it for it in items if it.target_band == target_band]
        return items

    @app.get("/api/bank/items/{item_id}", response_model=BankItemDetail)
    def get_bank_item(
        item_id: str,
        attempt_id: str | None = Query(default=None),
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> BankItemDetail:
        with session_scope(c.session_factory) as s:
            try:
                return c.bank.get_item(item_id, actor=actor, db=s, attempt_id=attempt_id)
            except SecurityError as exc:
                if exc.error_code == "ACCESS_DENIED":
                    _audit_denied(c, actor, item_id, "bank_get_item_denied")
                raise

    @app.get("/api/profile/goals")
    def get_profile_goals(
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> dict[str, Any]:
        with session_scope(c.session_factory) as s:
            user = s.get(User, actor.user_id)
            if user is None:
                raise SecurityError(404, "NOT_FOUND", "Không tìm thấy hồ sơ người dùng.")
            return {
                "user_id": user.user_id,
                "target_band": user.target_band,
                "exam_date": user.exam_date.isoformat() if user.exam_date else None,
                "weekly_hours_limit": user.weekly_hours_limit,
            }

    @app.put("/api/profile/goals")
    def update_profile_goals(
        req: GoalsRequest,
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> dict[str, Any]:
        if actor.role != "learner":
            _audit_denied(c, actor, actor.user_id, "profile_goals_learner_only")
            raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên mới được cập nhật mục tiêu học tập.")
        min_exam = c.uc05.today_vn() + timedelta(days=2)
        if req.exam_date < min_exam:
            raise SecurityError(
                400,
                "INVALID_INPUT",
                f"Ngày thi phải cách hôm nay ít nhất 2 ngày (từ {min_exam.isoformat()} trở đi).",
            )
        with session_scope(c.session_factory) as s:
            user = s.get(User, actor.user_id)
            if user is None:
                raise SecurityError(404, "NOT_FOUND", "Không tìm thấy hồ sơ học viên.")
            user.target_band = float(req.target_band)
            user.exam_date = req.exam_date
            user.weekly_hours_limit = float(req.weekly_hours_limit)
            s.flush()
            return {
                "user_id": user.user_id,
                "target_band": user.target_band,
                "exam_date": user.exam_date.isoformat(),
                "weekly_hours_limit": user.weekly_hours_limit,
            }

    # ------------------------------------------------------------------
    # 3. UC-01 Adaptive Placement
    # ------------------------------------------------------------------

    @app.post("/api/placement/sessions", status_code=201, response_model=PlacementSessionDTO)
    def start_placement_session(
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> PlacementSessionDTO:
        with _run_scope(c, uc_type="uc01", actor=actor, run_id=x_run_id) as tracer:
            return c.uc01.start_session(actor, tracer=tracer)

    @app.get("/api/placement/sessions/active", response_model=PlacementSessionDTO | None)
    def get_active_placement_session(
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> PlacementSessionDTO | None:
        return c.uc01.get_active_session(actor)

    @app.get("/api/placement/sessions/{session_id}", response_model=PlacementSessionDTO)
    def get_placement_session(
        session_id: str,
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> PlacementSessionDTO:
        return c.uc01.get_session(actor, session_id)

    @app.post("/api/placement/sessions/{session_id}/submit-step", response_model=PlacementSessionDTO)
    def submit_placement_step(
        session_id: str,
        req: SubmitStepRequest,
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> PlacementSessionDTO:
        with _run_scope(c, uc_type="uc01", actor=actor, run_id=x_run_id) as tracer:
            return c.uc01.submit_step(actor, session_id, req, tracer=tracer)

    @app.post("/api/placement/sessions/{session_id}/skip-skill", response_model=PlacementSessionDTO)
    def skip_placement_skill(
        session_id: str,
        req: ConfirmRequest,
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> PlacementSessionDTO:
        with _run_scope(c, uc_type="uc01", actor=actor, run_id=x_run_id) as tracer:
            return c.uc01.skip_skill(actor, session_id, confirmed=req.confirmed, tracer=tracer)

    @app.post("/api/placement/sessions/{session_id}/cancel", response_model=PlacementSessionDTO)
    def cancel_placement_session(
        session_id: str,
        req: ConfirmRequest,
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> PlacementSessionDTO:
        with _run_scope(c, uc_type="uc01", actor=actor, run_id=x_run_id) as tracer:
            return c.uc01.cancel_session(actor, session_id, confirmed=req.confirmed, tracer=tracer)

    # ------------------------------------------------------------------
    # 4. UC-04 Generation & Attempts (UC-02 / UC-04 / UC-07 / UC-03 retry)
    # ------------------------------------------------------------------

    @app.post("/api/uc04/generate", status_code=201, response_model=BankItemDetail)
    def generate_uc04_item(
        req: GenerateItemRequest,
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> BankItemDetail:
        if actor.role != "learner":
            _audit_denied(c, actor, f"uc04_generate:{req.skill}", "uc04_generate_learner_only")
            raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên được sinh bài luyện.")
        with _run_scope(c, uc_type="uc04", actor=actor, run_id=x_run_id) as tracer:
            return c.uc04.generate_item(
                actor,
                skill=req.skill,
                topic=req.topic,
                target_band=req.target_band,
                tracer=tracer,
            )

    @app.put("/api/attempts/draft")
    def save_attempt_draft(
        req: DraftAttemptRequest,
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> dict[str, Any]:
        if actor.role != "learner":
            _audit_denied(c, actor, req.item_id, "attempt_draft_learner_only")
            raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên mới có thể lưu bài nháp.")
        item = c.bank.get_internal_item(req.item_id)
        skill = item.get("skill")
        if skill in ("reading", "listening"):
            if req.answers is None:
                raise SecurityError(400, "INVALID_INPUT", "Cần cung cấp answers khi lưu nháp Reading/Listening.")
            res = c.uc04.save_draft(
                actor,
                item_id=req.item_id,
                answers=req.answers,
                elapsed_seconds=req.elapsed_seconds,
            )
            return {
                "attempt_id": res["attempt_id"],
                "status": "draft",
                "elapsed_seconds": res["elapsed_seconds"],
            }
        if skill == "writing":
            if req.essay_text is None:
                raise SecurityError(400, "INVALID_INPUT", "Cần cung cấp essay_text khi lưu nháp Writing.")
            return c.uc02.save_draft(
                actor,
                item_id=req.item_id,
                essay_text=req.essay_text,
                elapsed_seconds=req.elapsed_seconds,
            )
        raise SecurityError(400, "INVALID_INPUT", f"Kỹ năng '{skill}' không hỗ trợ lưu nháp qua endpoint này.")

    @app.post("/api/attempts/submit", response_model=AttemptDetail)
    def submit_attempt(
        req: SubmitAttemptRequest,
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> AttemptDetail:
        if actor.role != "learner":
            _audit_denied(c, actor, req.item_id, "attempt_submit_learner_only")
            raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên mới có thể nộp bài luyện tập.")
        item = c.bank.get_internal_item(req.item_id)
        skill = item.get("skill")

        if skill in ("reading", "listening"):
            if req.answers is None:
                raise SecurityError(400, "INVALID_INPUT", "Thiếu answers cho bài nộp Reading/Listening.")
            with _run_scope(c, uc_type="uc04", actor=actor, run_id=x_run_id) as tracer:
                rl_result = c.uc04.submit_attempt(
                    actor,
                    item_id=req.item_id,
                    answers=req.answers,
                    confirmed=req.confirmed,
                    elapsed_seconds=req.elapsed_seconds,
                    activity_id=req.activity_id,
                    tracer=tracer,
                )
            with session_scope(c.session_factory) as s:
                row = s.get(Attempt, rl_result.attempt_id)
                if row is None:
                    raise SecurityError(404, "NOT_FOUND", "Không tìm thấy bài nộp sau khi chấm.")
                return AttemptService.redact_attempt_for_actor(row, actor)

        if skill == "writing":
            if req.essay_text is None:
                raise SecurityError(400, "INVALID_INPUT", "Thiếu essay_text cho bài nộp Writing.")
            if req.grading_mode == "council":
                with _run_scope(c, uc_type="uc07", actor=actor, run_id=x_run_id) as tracer:
                    return c.uc07.submit_writing_council(
                        actor,
                        item_id=req.item_id,
                        essay_text=req.essay_text,
                        confirmed=req.confirmed,
                        elapsed_seconds=req.elapsed_seconds,
                        activity_id=req.activity_id,
                        tracer=tracer,
                    )
            with _run_scope(c, uc_type="uc02", actor=actor, run_id=x_run_id) as tracer:
                return c.uc02.submit_writing(
                    actor,
                    item_id=req.item_id,
                    essay_text=req.essay_text,
                    confirmed=req.confirmed,
                    elapsed_seconds=req.elapsed_seconds,
                    activity_id=req.activity_id,
                    tracer=tracer,
                )

        raise SecurityError(400, "INVALID_INPUT", f"Kỹ năng '{skill}' không nộp qua /api/attempts/submit.")

    @app.post("/api/attempts/{attempt_id}/retry-scoring", response_model=AttemptDetail)
    def retry_attempt_scoring(
        attempt_id: str,
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> AttemptDetail:
        with session_scope(c.session_factory) as s:
            attempt = s.get(Attempt, attempt_id)
            if attempt is None:
                raise SecurityError(404, "NOT_FOUND", f"Không tìm thấy bài làm '{attempt_id}'.")
            try:
                assert_can_access_learner(actor, attempt.learner_id, attempt.class_id, s)
            except SecurityError as exc:
                if exc.error_code == "ACCESS_DENIED":
                    _audit_denied(c, actor, attempt_id, "retry_scoring_rbac_denied")
                raise
            uc_type = attempt.uc_type
            status = attempt.status

        if status not in ("failed", "submitted"):
            raise SecurityError(
                409,
                "CONFLICT",
                "Chỉ được thử chấm lại bài ở trạng thái failed hoặc submitted.",
            )

        if uc_type == "uc02":
            with _run_scope(c, uc_type="uc02", actor=actor, run_id=x_run_id) as tracer:
                detail = c.uc02.retry_writing_scoring(actor, attempt_id, tracer=tracer)
        elif uc_type == "uc07":
            with _run_scope(c, uc_type="uc07", actor=actor, run_id=x_run_id) as tracer:
                detail = c.uc07.retry_council_scoring(actor, attempt_id, tracer=tracer)
        elif uc_type == "uc03":
            with _run_scope(c, uc_type="uc03", actor=actor, run_id=x_run_id) as tracer:
                raw = c.uc03.retry_scoring(actor, attempt_id, tracer=tracer)
                detail = AttemptDetail.model_validate(raw)
        else:
            raise SecurityError(409, "CONFLICT", f"Loại bài '{uc_type}' không hỗ trợ thử chấm lại.")

        if actor.role == "teacher":
            record_audit_log(
                c.session_factory,
                actor_id=actor.user_id,
                actor_role=actor.role,
                action="view_submission",
                target_id=attempt_id,
            )
        return detail

    @app.get("/api/attempts", response_model=list[AttemptSummary])
    def list_attempts(
        item_id: str | None = Query(default=None),
        status: str | None = Query(default=None),
        learner_id: str | None = Query(default=None),
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> list[AttemptSummary]:
        with session_scope(c.session_factory) as s:
            stmt = select(Attempt)
            if actor.role == "learner":
                if learner_id is not None and learner_id != actor.user_id:
                    _audit_denied(c, actor, learner_id, "list_attempts_cross_learner_denied")
                    raise SecurityError(403, "ACCESS_DENIED", "Bạn chỉ được xem danh sách bài làm của chính mình.")
                stmt = stmt.where(Attempt.learner_id == actor.user_id)
            else:
                if learner_id is not None:
                    try:
                        assert_can_access_learner(actor, learner_id, None, s)
                    except SecurityError as exc:
                        if exc.error_code == "ACCESS_DENIED":
                            _audit_denied(c, actor, learner_id, "list_attempts_cross_class_denied")
                        raise
                    stmt = stmt.where(Attempt.learner_id == learner_id)
                elif actor.allowed_class_ids:
                    stmt = stmt.where(Attempt.class_id.in_(actor.allowed_class_ids))
                else:
                    return []

            if item_id:
                stmt = stmt.where(Attempt.item_id == item_id)
            if status:
                stmt = stmt.where(Attempt.status == status)

            rows = s.scalars(stmt.order_by(desc(Attempt.updated_at), desc(Attempt.created_at))).all()
            return [_attempt_to_summary(r, actor) for r in rows]

    @app.get("/api/attempts/{attempt_id}", response_model=AttemptDetail)
    def get_attempt_detail(
        attempt_id: str,
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> AttemptDetail:
        with session_scope(c.session_factory) as s:
            row = s.get(Attempt, attempt_id)
            if row is None:
                raise SecurityError(404, "NOT_FOUND", f"Không tìm thấy bài làm '{attempt_id}'.")
            try:
                assert_can_access_learner(actor, row.learner_id, row.class_id, s)
            except SecurityError as exc:
                if exc.error_code == "ACCESS_DENIED":
                    _audit_denied(c, actor, attempt_id, "attempt_detail_rbac_denied")
                raise
            detail = AttemptService.redact_attempt_for_actor(row, actor)

        # Log view_submission strictly when a teacher opens an attempt detail (spec.md / plan.md 3.2)
        if actor.role == "teacher":
            record_audit_log(
                c.session_factory,
                actor_id=actor.user_id,
                actor_role=actor.role,
                action="view_submission",
                target_id=attempt_id,
            )
        return detail

    # ------------------------------------------------------------------
    # 5. UC-03 Speaking 3-Part Mock Test
    # ------------------------------------------------------------------

    @app.post("/api/speaking/sessions", status_code=201, response_model=SpeakingSessionDTO)
    def start_speaking_session(
        req: StartSpeakingRequest | None = None,
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> SpeakingSessionDTO:
        if actor.role != "learner":
            _audit_denied(c, actor, "speaking_session", "speaking_start_learner_only")
            raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên mới có thể bắt đầu phiên thi Speaking.")
        body = req or StartSpeakingRequest()
        with _run_scope(c, uc_type="uc03", actor=actor, run_id=x_run_id) as tracer:
            return c.uc03.start_session(
                actor,
                topic_id=body.topic_id,
                activity_id=body.activity_id,
                tracer=tracer,
            )

    @app.get("/api/speaking/sessions/active", response_model=SpeakingSessionDTO | None)
    def get_active_speaking_session(
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> SpeakingSessionDTO | None:
        return c.uc03.get_active_session(actor)

    @app.get("/api/speaking/sessions/{session_id}", response_model=SpeakingSessionDTO)
    def get_speaking_session(
        session_id: str,
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> SpeakingSessionDTO:
        try:
            dto = c.uc03.get_session(actor, session_id)
        except SecurityError as exc:
            if exc.error_code == "ACCESS_DENIED":
                _audit_denied(c, actor, session_id, "speaking_session_rbac_denied")
            raise
        if actor.role == "teacher":
            record_audit_log(
                c.session_factory,
                actor_id=actor.user_id,
                actor_role=actor.role,
                action="view_submission",
                target_id=session_id,
            )
        return dto

    @app.post("/api/speaking/sessions/{session_id}/turn", response_model=SpeakingSessionDTO)
    def submit_speaking_turn(
        session_id: str,
        req: SpeakingTurnRequest,
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> SpeakingSessionDTO:
        if actor.role != "learner":
            _audit_denied(c, actor, session_id, "speaking_turn_learner_only")
            raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên chính chủ mới được gửi lượt trả lời Speaking.")
        with _run_scope(c, uc_type="uc03", actor=actor, run_id=x_run_id) as tracer:
            try:
                return c.uc03.submit_turn(
                    actor,
                    session_id,
                    message=req.message,
                    elapsed_seconds=req.elapsed_seconds,
                    start_part2_early=req.start_part2_early,
                    tracer=tracer,
                )
            except SecurityError as exc:
                if exc.error_code == "ACCESS_DENIED":
                    _audit_denied(c, actor, session_id, "speaking_turn_rbac_denied")
                raise

    @app.post("/api/speaking/sessions/{session_id}/abandon", response_model=SpeakingSessionDTO)
    def abandon_speaking_session(
        session_id: str,
        req: ConfirmRequest,
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> SpeakingSessionDTO:
        if actor.role != "learner":
            _audit_denied(c, actor, session_id, "speaking_abandon_learner_only")
            raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên chính chủ mới được hủy phiên Speaking.")
        try:
            return c.uc03.abandon_session(actor, session_id, confirmed=req.confirmed)
        except SecurityError as exc:
            if exc.error_code == "ACCESS_DENIED":
                _audit_denied(c, actor, session_id, "speaking_abandon_rbac_denied")
            raise

    # ------------------------------------------------------------------
    # 6. UC-05 Weakness Memory & Study Plans
    # ------------------------------------------------------------------

    @app.get("/api/weaknesses", response_model=list[LearnerWeaknessItem])
    def list_weaknesses(
        learner_id: str | None = Query(default=None),
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> list[LearnerWeaknessItem]:
        try:
            return c.uc05.list_weaknesses(actor, learner_id=learner_id)
        except SecurityError as exc:
            if exc.error_code == "ACCESS_DENIED":
                _audit_denied(c, actor, learner_id or actor.user_id, "weaknesses_list_rbac_denied")
            raise

    @app.patch("/api/weaknesses/{weakness_id}", response_model=LearnerWeaknessItem)
    def patch_weakness(
        weakness_id: str,
        req: WeaknessPatchRequest,
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> LearnerWeaknessItem:
        return c.uc05.update_weakness(actor, weakness_id, req.weakness)

    @app.delete("/api/weaknesses/{weakness_id}")
    def delete_weakness(
        weakness_id: str,
        req: ConfirmRequest,
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> dict[str, Any]:
        return c.uc05.delete_weakness(actor, weakness_id, confirmed=req.confirmed)

    @app.get("/api/study-plans", response_model=list[StudyPlan])
    def list_study_plans(
        learner_id: str | None = Query(default=None),
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> list[StudyPlan]:
        target_id = learner_id or actor.user_id
        with session_scope(c.session_factory) as s:
            try:
                assert_can_access_learner(actor, target_id, None, s)
            except SecurityError as exc:
                if exc.error_code == "ACCESS_DENIED":
                    _audit_denied(c, actor, target_id, "study_plans_list_rbac_denied")
                raise
            rows = s.scalars(
                select(StudyPlanRow)
                .where(StudyPlanRow.learner_id == target_id)
                .order_by(desc(StudyPlanRow.created_at), desc(StudyPlanRow.plan_id))
            ).all()
            return [_plan_row_to_dto(r) for r in rows]

    @app.post("/api/study-plans/generate", status_code=201, response_model=StudyPlan)
    def generate_study_plan(
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> StudyPlan:
        if actor.role != "learner":
            _audit_denied(c, actor, actor.user_id, "study_plan_generate_learner_only")
            raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên mới được tạo kế hoạch học cá nhân.")
        with _run_scope(c, uc_type="uc05", actor=actor, run_id=x_run_id) as tracer:
            return c.uc05.generate_study_plan(actor.user_id, tracer=tracer)

    @app.post("/api/study-plans/{plan_id}/decision", response_model=StudyPlan)
    def decide_study_plan(
        plan_id: str,
        req: PlanDecisionRequest,
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> StudyPlan:
        return c.uc05.decide_plan(
            actor,
            plan_id,
            req.decision,
            confirmed=req.confirmed,
            rejection_reason=req.rejection_reason,
        )

    @app.patch("/api/study-plans/{plan_id}/activities/{activity_id}", response_model=StudyPlan)
    def toggle_plan_activity(
        plan_id: str,
        activity_id: str,
        req: ActivityToggleRequest,
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> StudyPlan:
        return c.uc05.toggle_activity_completed(actor, plan_id, activity_id, req.completed)

    # ------------------------------------------------------------------
    # 7. UC-10 Weekly Reports, Teacher Review, Class Report & Assistant Chat
    # ------------------------------------------------------------------

    @app.get("/api/reports/weekly", response_model=WeeklyProgressReport)
    def get_weekly_report(
        learner_id: str | None = Query(default=None),
        period_start: date | None = Query(default=None),
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> WeeklyProgressReport:
        with _run_scope(c, uc_type="uc10", actor=actor, run_id=x_run_id) as tracer:
            return c.uc10.get_weekly_report(
                actor,
                learner_id=learner_id,
                period_start=period_start,
                tracer=tracer,
            )

    @app.get("/api/teacher/review-queue", response_model=ReviewQueueResponse)
    def get_teacher_review_queue(
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> ReviewQueueResponse:
        return c.uc10.get_review_queue(actor)

    @app.post("/api/teacher/reviews/{attempt_id}", response_model=AttemptDetail)
    def review_teacher_attempt(
        attempt_id: str,
        req: TeacherReviewRequest,
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> AttemptDetail:
        with _run_scope(c, uc_type="uc10", actor=actor, run_id=x_run_id) as tracer:
            return c.uc10.review_attempt(actor, attempt_id, req, tracer=tracer)

    @app.get("/api/teacher/class-report", response_model=ClassWeeklyReport)
    def get_teacher_class_report(
        class_id: str | None = Query(default=None),
        period_start: date | None = Query(default=None),
        actor: ActorContext = Depends(_get_actor),
        c: _AppContainer = Depends(_get_container),
    ) -> ClassWeeklyReport:
        target_class = class_id
        if not target_class:
            if actor.role != "teacher" or not actor.allowed_class_ids:
                _audit_denied(c, actor, "class_report", "class_report_teacher_only")
                raise SecurityError(403, "ACCESS_DENIED", "Bạn không có quyền truy cập báo cáo lớp.")
            target_class = sorted(actor.allowed_class_ids)[0]
        return c.uc10.get_class_weekly_report(actor, target_class, period_start=period_start)

    @app.post("/api/assistant/chat")
    def assistant_chat(
        req: ChatRequest,
        actor: ActorContext = Depends(_get_actor),
        x_run_id: str | None = Header(default=None, alias="X-Run-Id"),
        c: _AppContainer = Depends(_get_container),
    ) -> dict[str, Any]:
        validated_run_id = _validate_client_run_id(c, actor, x_run_id)
        return c.assistant.chat(req.message, actor=actor, run_id=validated_run_id)

    # Serve the built React SPA when frontend/dist exists (single-port container / HF Spaces).
    resolved_dist = Path(
        frontend_dist_dir if frontend_dist_dir is not None else PROJECT_ROOT / "frontend" / "dist"
    ).resolve()
    index_html = resolved_dist / "index.html"
    if index_html.is_file():

        @app.get("/{spa_path:path}", include_in_schema=False)
        def serve_frontend_spa(spa_path: str) -> FileResponse:
            if spa_path == "api" or spa_path.startswith("api/"):
                raise SecurityError(404, "NOT_FOUND", "Không tìm thấy đường dẫn API.")
            cleaned = unquote(spa_path).lstrip("/")
            if cleaned:
                candidate = (resolved_dist / cleaned).resolve()
                if candidate.is_relative_to(resolved_dist) and candidate.is_file():
                    return FileResponse(path=candidate)
            return FileResponse(path=index_html)

    return app


app = create_app()
