"""SQLite persistence (P1): WAL engine, 11 ORM tables, 3 immutability triggers,
UC-10 SqliteSaver checkpointer, idempotent demo seed and 12-month retention cleanup.

Conventions:
* All timestamps are stored as naive UTC datetimes; business dates (weeks, retention)
  are evaluated in APP_TIMEZONE (Asia/Ho_Chi_Minh) by callers or by helpers here.
* Columns ending in ``_json`` hold JSON text (use ``dumps_json`` / ``loads_json``).
* Write transactions must stay short: never call an LLM, TTS, RunTracer or
  record_audit_log while a ``session_scope()`` block holds uncommitted writes.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    delete,
    event,
    func,
    select,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from backend.config import get_settings

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def utc_now() -> datetime:
    """Current time as naive UTC (storage convention)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def parse_utc(value: str | None) -> datetime | None:
    """Parse an ISO-8601 string (``Z`` or offset allowed) into naive UTC."""
    if value is None:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def dumps_json(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False)


def loads_json(value: str | None) -> Any:
    return None if value is None else json.loads(value)


# ---------------------------------------------------------------------------
# ORM models (11 tables, plan.md section 2.1)
# ---------------------------------------------------------------------------


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String, primary_key=True)
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)  # learner | teacher
    class_id: Mapped[str | None] = mapped_column(String)  # null for teachers
    consent_id: Mapped[str | None] = mapped_column(String)
    target_band: Mapped[float | None] = mapped_column(Float)
    exam_date: Mapped[date | None] = mapped_column(Date)
    weekly_hours_limit: Mapped[float | None] = mapped_column(Float)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)


class TeacherClass(Base):
    __tablename__ = "teacher_classes"

    teacher_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), primary_key=True)
    class_id: Mapped[str] = mapped_column(String, primary_key=True)


class PlacementSession(Base):
    __tablename__ = "placement_sessions"
    __table_args__ = (
        # At most one in_progress session per learner
        Index(
            "uq_placement_in_progress",
            "learner_id",
            unique=True,
            sqlite_where=text("status = 'in_progress'"),
        ),
    )

    session_id: Mapped[str] = mapped_column(String, primary_key=True)
    learner_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)  # in_progress | completed | cancelled
    current_phase: Mapped[str] = mapped_column(String, nullable=False)
    state_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    result_json: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class SpeakingSession(Base):
    __tablename__ = "speaking_sessions"
    __table_args__ = (
        # At most one open session (part1..part3) per learner
        Index(
            "uq_speaking_open",
            "learner_id",
            unique=True,
            sqlite_where=text("part IN ('part1', 'part2', 'part3')"),
        ),
    )

    session_id: Mapped[str] = mapped_column(String, primary_key=True)
    learner_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    topic_id: Mapped[str] = mapped_column(String, nullable=False)
    modality: Mapped[str] = mapped_column(String, nullable=False, default="text")
    part: Mapped[str] = mapped_column(String, nullable=False)  # part1..3 | completed | abandoned
    state_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    attempt_id: Mapped[str | None] = mapped_column(ForeignKey("attempts.attempt_id"))
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class Attempt(Base):
    __tablename__ = "attempts"
    __table_args__ = (
        # Exactly one draft per (learner, item) so submit can upgrade it in place
        Index(
            "uq_attempt_draft",
            "learner_id",
            "item_id",
            unique=True,
            sqlite_where=text("status = 'draft'"),
        ),
        Index("ix_attempts_learner_submitted", "learner_id", "submitted_at"),
        Index("ix_attempts_class_status", "class_id", "status"),
    )

    attempt_id: Mapped[str] = mapped_column(String, primary_key=True)
    learner_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    class_id: Mapped[str] = mapped_column(String, nullable=False)
    uc_type: Mapped[str] = mapped_column(String, nullable=False)  # uc01 | uc02 | uc03 | uc04 | uc07
    skill: Mapped[str] = mapped_column(String, nullable=False)
    item_id: Mapped[str] = mapped_column(String, nullable=False)
    question_type: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, nullable=False)
    score_source: Mapped[str | None] = mapped_column(String)  # ai_estimated | teacher_verified
    overall_band: Mapped[float | None] = mapped_column(Float)
    is_deterministic_short: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    elapsed_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    submission_json: Mapped[str | None] = mapped_column(Text)
    assessment_json: Mapped[str | None] = mapped_column(Text)
    flags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    pending_reasons_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    escalation_payload_json: Mapped[str | None] = mapped_column(Text)
    review_decision: Mapped[str | None] = mapped_column(String)
    review_reason: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[str | None] = mapped_column(String)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    activity_id: Mapped[str | None] = mapped_column(String)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)
    scored_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)


class LearnerWeakness(Base):
    __tablename__ = "learner_weaknesses"
    __table_args__ = (Index("ix_weakness_scope", "learner_id", "skill", "scope_key"),)

    weakness_id: Mapped[str] = mapped_column(String, primary_key=True)
    learner_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    skill: Mapped[str] = mapped_column(String, nullable=False)
    scope_key: Mapped[str] = mapped_column(String, nullable=False)
    weakness: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_list_json: Mapped[str] = mapped_column(Text, nullable=False)
    first_seen: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    clean_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embedding_blob: Mapped[bytes | None] = mapped_column(LargeBinary)  # float32[EMBEDDING_DIM]
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)


class RLWrongTally(Base):
    __tablename__ = "rl_wrong_tally"
    __table_args__ = (Index("ix_tally_scope", "learner_id", "skill", "question_type", "consumed"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    learner_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    skill: Mapped[str] = mapped_column(String, nullable=False)
    question_type: Mapped[str] = mapped_column(String, nullable=False)
    attempt_id: Mapped[str] = mapped_column(ForeignKey("attempts.attempt_id"), nullable=False)
    question_number: Mapped[int] = mapped_column(Integer, nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    consumed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)


class StudyPlanRow(Base):
    __tablename__ = "study_plans"
    __table_args__ = (Index("ix_plans_learner_status", "learner_id", "approval_status"),)

    plan_id: Mapped[str] = mapped_column(String, primary_key=True)
    learner_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    target_band: Mapped[float] = mapped_column(Float, nullable=False)
    exam_date: Mapped[date] = mapped_column(Date, nullable=False)
    weekly_hours_limit: Mapped[float] = mapped_column(Float, nullable=False)
    approval_status: Mapped[str] = mapped_column(String, nullable=False)
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    feasibility_warning: Mapped[str | None] = mapped_column(Text)
    priority_weakness_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    weeks_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)


class WeeklyReportRow(Base):
    __tablename__ = "weekly_reports"
    __table_args__ = (UniqueConstraint("learner_id", "period_start", name="uq_report_learner_period"),)

    report_id: Mapped[str] = mapped_column(String, primary_key=True)
    learner_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    class_id: Mapped[str] = mapped_column(String, nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    publication_status: Mapped[str] = mapped_column(String, nullable=False)
    pending_attempt_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    report_json: Mapped[str] = mapped_column(Text, nullable=False)
    thread_id: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    log_id: Mapped[str] = mapped_column(String, primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    actor_id: Mapped[str] = mapped_column(String, nullable=False)
    actor_role: Mapped[str] = mapped_column(String, nullable=False)
    action: Mapped[str] = mapped_column(String, nullable=False)
    target_id: Mapped[str] = mapped_column(String, nullable=False)
    old_value_json: Mapped[str | None] = mapped_column(Text)
    new_value_json: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)


class ExecutionTrace(Base):
    __tablename__ = "execution_traces"

    run_id: Mapped[str] = mapped_column(String, primary_key=True)
    actor_id: Mapped[str | None] = mapped_column(String)
    uc_type: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    steps_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    tool_calls_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    skills_activated_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    descriptor_refs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    termination_reason: Mapped[str | None] = mapped_column(String)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


TABLE_NAMES: tuple[str, ...] = tuple(Base.metadata.tables)

# ---------------------------------------------------------------------------
# Triggers (immutability, enforced by SQLite itself)
# ---------------------------------------------------------------------------

TRIGGERS_SQL: tuple[str, ...] = (
    """CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_update
       BEFORE UPDATE ON audit_logs
       BEGIN SELECT RAISE(ABORT, 'audit_logs is immutable'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
       BEFORE DELETE ON audit_logs
       BEGIN SELECT RAISE(ABORT, 'audit_logs is immutable'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_attempts_rejected_immutable
       BEFORE UPDATE ON attempts
       WHEN OLD.status = 'rejected'
       BEGIN SELECT RAISE(ABORT, 'rejected attempt is immutable'); END""",
)

# ---------------------------------------------------------------------------
# Engine & sessions
# ---------------------------------------------------------------------------


def _apply_sqlite_pragmas(dbapi_conn: Any, _record: Any) -> None:
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create an engine with WAL, foreign keys and busy_timeout applied on every connection."""
    url = database_url or get_settings().DATABASE_URL
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False})
    event.listen(engine, "connect", _apply_sqlite_pragmas)
    return engine


def init_db(engine: Engine) -> None:
    """Create all tables, partial unique indexes and the 3 triggers (idempotent)."""
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        for sql in TRIGGERS_SQL:
            conn.exec_driver_sql(sql)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Short transaction: commit on success, rollback on error, always close."""
    session = factory()
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


# ---------------------------------------------------------------------------
# UC-10 checkpointer (separate file to avoid write-lock contention with ila.db)
# ---------------------------------------------------------------------------


def create_uc10_checkpointer(checkpoint_db_path: str | Path | None = None) -> Any:
    """Open a LangGraph SqliteSaver on its own WAL database file."""
    from langgraph.checkpoint.sqlite import SqliteSaver

    path = Path(checkpoint_db_path or get_settings().CHECKPOINT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    saver = SqliteSaver(conn)
    saver.setup()
    return saver


# ---------------------------------------------------------------------------
# Demo seed (idempotent)
# ---------------------------------------------------------------------------

Embedder = Callable[[Sequence[str]], Any]  # returns array-like shape (n, dim)


def _default_seed_path() -> Path:
    return Path(get_settings().SEED_DIR) / "demo_seed.json"


def _to_date(value: str | None) -> date | None:
    return None if value is None else date.fromisoformat(value)


def seed_database(
    session: Session,
    embedder: Embedder | None = None,
    seed_path: str | Path | None = None,
) -> dict[str, int]:
    """Insert demo records whose primary key does not exist yet; return inserted counts.

    Existing rows are never modified, so running it repeatedly is safe. If ``embedder``
    is given, seeded weaknesses get ``embedding_blob``; otherwise it stays NULL and is
    backfilled later by ``scripts/prepare_assets.py --index``.
    """
    data = json.loads(Path(seed_path or _default_seed_path()).read_text(encoding="utf-8"))
    inserted = {name: 0 for name in ("users", "teacher_classes", "attempts", "learner_weaknesses",
                                     "rl_wrong_tally", "study_plans")}

    def add_if_missing(model: type[Base], key: Any, row: Base, bucket: str) -> None:
        if session.get(model, key) is None:
            session.add(row)
            inserted[bucket] += 1

    for u in data.get("users", []):
        add_if_missing(User, u["user_id"], User(
            user_id=u["user_id"], display_name=u["display_name"], role=u["role"], class_id=u["class_id"],
            consent_id=u.get("consent_id"), target_band=u.get("target_band"),
            exam_date=_to_date(u.get("exam_date")), weekly_hours_limit=u.get("weekly_hours_limit"),
            last_login_at=parse_utc(u.get("last_login_at")), created_at=parse_utc(u["created_at"]),
        ), "users")
    session.flush()

    for tc in data.get("teacher_classes", []):
        add_if_missing(TeacherClass, (tc["teacher_id"], tc["class_id"]),
                       TeacherClass(teacher_id=tc["teacher_id"], class_id=tc["class_id"]), "teacher_classes")

    for a in data.get("attempts", []):
        add_if_missing(Attempt, a["attempt_id"], Attempt(
            attempt_id=a["attempt_id"], learner_id=a["learner_id"], class_id=a["class_id"],
            uc_type=a["uc_type"], skill=a["skill"], item_id=a["item_id"], question_type=a.get("question_type"),
            status=a["status"], score_source=a.get("score_source"), overall_band=a.get("overall_band"),
            is_deterministic_short=a.get("is_deterministic_short", False),
            elapsed_seconds=a.get("elapsed_seconds", 0),
            submission_json=dumps_json(a.get("submission")), assessment_json=dumps_json(a.get("assessment")),
            flags_json=dumps_json(a.get("flags", [])), pending_reasons_json=dumps_json(a.get("pending_reasons", [])),
            escalation_payload_json=dumps_json(a.get("escalation_payload")),
            review_decision=a.get("review_decision"), review_reason=a.get("review_reason"),
            reviewed_by=a.get("reviewed_by"), reviewed_at=parse_utc(a.get("reviewed_at")),
            activity_id=a.get("activity_id"), submitted_at=parse_utc(a.get("submitted_at")),
            scored_at=parse_utc(a.get("scored_at")), created_at=parse_utc(a["created_at"]),
            updated_at=parse_utc(a["updated_at"]),
        ), "attempts")
    session.flush()

    weaknesses = data.get("learner_weaknesses", [])
    vectors: Any = None
    if embedder is not None and weaknesses:
        import numpy as np

        vectors = np.asarray(embedder([w["weakness"] for w in weaknesses]), dtype=np.float32)
    for i, w in enumerate(weaknesses):
        add_if_missing(LearnerWeakness, w["weakness_id"], LearnerWeakness(
            weakness_id=w["weakness_id"], learner_id=w["learner_id"], skill=w["skill"], scope_key=w["scope_key"],
            weakness=w["weakness"], evidence_list_json=dumps_json(w["evidence_list"]),
            first_seen=parse_utc(w["first_seen"]), last_seen=parse_utc(w["last_seen"]), count=w["count"],
            status=w["status"], clean_streak=w.get("clean_streak", 0),
            embedding_blob=None if vectors is None else vectors[i].tobytes(),
            updated_at=parse_utc(w["updated_at"]),
        ), "learner_weaknesses")

    for t in data.get("rl_wrong_tally", []):
        add_if_missing(RLWrongTally, t["id"], RLWrongTally(
            id=t["id"], learner_id=t["learner_id"], skill=t["skill"], question_type=t["question_type"],
            attempt_id=t["attempt_id"], question_number=t["question_number"], quote=t["quote"],
            consumed=t["consumed"], created_at=parse_utc(t["created_at"]),
        ), "rl_wrong_tally")

    for p in data.get("study_plans", []):
        add_if_missing(StudyPlanRow, p["plan_id"], StudyPlanRow(
            plan_id=p["plan_id"], learner_id=p["learner_id"], target_band=p["target_band"],
            exam_date=_to_date(p["exam_date"]), weekly_hours_limit=p["weekly_hours_limit"],
            approval_status=p["approval_status"], rejection_reason=p.get("rejection_reason"),
            feasibility_warning=p.get("feasibility_warning"),
            priority_weakness_ids_json=dumps_json(p["priority_weakness_ids"]), weeks_json=dumps_json(p["weeks"]),
            created_at=parse_utc(p["created_at"]), updated_at=parse_utc(p["updated_at"]),
        ), "study_plans")

    session.flush()
    return inserted


# ---------------------------------------------------------------------------
# Retention cleanup (F05.8)
# ---------------------------------------------------------------------------


def _local_date(value: datetime, tz: ZoneInfo) -> date:
    return value.replace(tzinfo=timezone.utc).astimezone(tz).date()


def run_retention_cleanup(
    session: Session,
    as_of_date: date,
    retention_days: int | None = None,
) -> dict[str, Any]:
    """Hard-delete weaknesses, R/L tallies and study plans of inactive learners.

    A learner is inactive when ``max(last_login_at, last submitted_at)`` (as a local
    Asia/Ho_Chi_Minh date) is ``<= as_of_date - retention_days``. Learners with neither
    timestamp fall back to ``created_at``. Attempts, weekly reports and audit logs are kept.
    """
    settings = get_settings()
    days = settings.INACTIVE_RETENTION_DAYS if retention_days is None else retention_days
    tz = ZoneInfo(settings.APP_TIMEZONE)
    cutoff = as_of_date - timedelta(days=days)

    last_submit = dict(
        session.execute(
            select(Attempt.learner_id, func.max(Attempt.submitted_at)).group_by(Attempt.learner_id)
        ).all()
    )
    inactive: list[str] = []
    for user in session.scalars(select(User).where(User.role == "learner")):
        candidates = [t for t in (user.last_login_at, last_submit.get(user.user_id)) if t is not None]
        last_activity = max(candidates) if candidates else user.created_at
        if _local_date(last_activity, tz) <= cutoff:
            inactive.append(user.user_id)

    deleted = {"learner_weaknesses": 0, "rl_wrong_tally": 0, "study_plans": 0}
    if inactive:
        for model, bucket in ((LearnerWeakness, "learner_weaknesses"), (RLWrongTally, "rl_wrong_tally"),
                              (StudyPlanRow, "study_plans")):
            result = session.execute(delete(model).where(model.learner_id.in_(inactive)))
            deleted[bucket] = result.rowcount or 0
        session.flush()
    return {"inactive_learner_ids": inactive, "deleted": deleted}
