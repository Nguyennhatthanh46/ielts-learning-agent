"""UC-10: Weekly Progress Reports (LangGraph + SqliteSaver) & Teacher Review (P3 - T16)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import logging
import threading
from typing import Any, Literal, TypedDict
from uuid import uuid4
from zoneinfo import ZoneInfo

import numpy as np
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, sessionmaker

from backend.config import DISCLAIMER_AI, DISCLAIMER_TEACHER, Settings, get_settings
from backend.db import (
    Attempt,
    LearnerWeakness,
    StudyPlanRow,
    User,
    WeeklyReportRow,
    dumps_json,
    loads_json,
    session_scope,
    utc_now,
)
from backend.deterministic import compute_band, verify_report_numbers
from backend.harness import AttemptService, BoundedSelfCorrection, RunTracer, ToolGateway
from backend.llm import LLMClientProtocol, LLMTransportError
from backend.schemas import (
    AttemptDetail,
    AttemptSummary,
    ClassWeeklyReport,
    LearnerSummary,
    RecordedScore,
    ReviewQueueResponse,
    SkillBandAverages,
    SummaryStats,
    TeacherReviewRequest,
    WeeklyProgressReport,
)
from backend.security import (
    ActorContext,
    SecurityError,
    assert_can_access_class,
    assert_can_access_learner,
    assert_teacher,
    record_audit_log,
)
from backend.uc05_memory_plan import MemoryPlanService

PRACTICE_UC_TYPES: frozenset[str] = frozenset({"uc02", "uc03", "uc04", "uc07"})

WRITING_TASK1_ORDER: tuple[str, ...] = (
    "Task Achievement",
    "Coherence and Cohesion",
    "Lexical Resource",
    "Grammatical Range and Accuracy",
)
WRITING_TASK2_ORDER: tuple[str, ...] = (
    "Task Response",
    "Coherence and Cohesion",
    "Lexical Resource",
    "Grammatical Range and Accuracy",
)
SPEAKING_TEXT_ORDER: tuple[str, ...] = (
    "Fluency and Coherence",
    "Lexical Resource",
    "Grammatical Range and Accuracy",
)
WRITING_TASK1_CRITERIA: frozenset[str] = frozenset(WRITING_TASK1_ORDER)
WRITING_TASK2_CRITERIA: frozenset[str] = frozenset(WRITING_TASK2_ORDER)
SPEAKING_TEXT_CRITERIA: frozenset[str] = frozenset(SPEAKING_TEXT_ORDER)

TASK1_QUESTION_SUBTYPES: frozenset[str] = frozenset(
    {
        "task1",
        "line_graph",
        "bar_chart",
        "pie_chart",
        "table",
        "bar_chart_and_table",
        "process",
        "map",
        "diagram",
        "mixed_charts",
    }
)

EMPTY_WEEK_REMINDER_VI = (
    "Tuần này bạn chưa hoàn thành lượt luyện tập nào. "
    "Hãy bắt đầu với các hoạt động ưu tiên trong kế hoạch học tập của bạn."
)
FALLBACK_RECOMMENDATION_VI = (
    "Hãy tiếp tục luyện tập đều đặn theo kế hoạch học tập và tập trung khắc phục các điểm yếu hiện tại."
)

logger = logging.getLogger(__name__)


class _RecommendationsLLMOutput(BaseModel):
    recommendations: list[str] = Field(min_length=1, max_length=5)


class _ReportGraphState(TypedDict, total=False):
    report_id: str
    learner_id: str
    class_id: str
    period_start: str
    period_end: str
    thread_id: str
    total_attempts: int
    plan_completion_rate: float | None
    recorded_scores: list[dict[str, Any]]
    pending_attempt_ids: list[str]
    top_weaknesses: list[str]
    resolutions: list[dict[str, Any]]
    next_week_recommendations: list[str]
    publication_status: Literal["preview", "awaiting_teacher_review", "published"]
    disclaimer: str


def _local_date(dt: datetime, tz: ZoneInfo) -> date:
    """Convert naive UTC datetime to local date in APP_TIMEZONE."""
    return dt.replace(tzinfo=timezone.utc).astimezone(tz).date()


def _today_vn(tz: ZoneInfo) -> date:
    return datetime.now(timezone.utc).astimezone(tz).date()


def _monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _week_bounds(period_start: date | None, tz: ZoneInfo) -> tuple[date, date]:
    start = _monday_of(period_start if period_start is not None else _today_vn(tz))
    return start, start + timedelta(days=6)


class ReportReviewService:
    """UC-10 service: WeeklyProgressReport (LangGraph + SqliteSaver), Teacher Review, ClassWeeklyReport."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        llm_client: LLMClientProtocol,
        gateway: ToolGateway,
        checkpointer: Any,
        memory_service: MemoryPlanService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._llm = llm_client
        self._gateway = gateway
        self._checkpointer = checkpointer
        self._memory_service = memory_service
        self._settings = settings or get_settings()
        self._tz = ZoneInfo(self._settings.APP_TIMEZONE)
        self._tracer_local = threading.local()
        self.node1_run_counts: dict[str, int] = defaultdict(int)
        self._graph = self._build_graph()

    def _current_tracer(self) -> RunTracer | None:
        return getattr(self._tracer_local, "tracer", None)

    # ------------------------------------------------------------------
    # ToolGateway registration
    # ------------------------------------------------------------------

    def register_tools(self, gateway: ToolGateway) -> None:
        gateway.register("query_progress_report", self._tool_query_progress_report)
        gateway.register("publish_report", self._tool_publish_report)

    def _tool_query_progress_report(
        self, args: dict[str, Any], actor: ActorContext, caller: str
    ) -> dict[str, Any]:
        raw_start = args.get("period_start")
        period_start = date.fromisoformat(raw_start) if isinstance(raw_start, str) and raw_start else None
        class_id = args.get("class_id")
        if class_id:
            report = self.get_class_weekly_report(actor, str(class_id), period_start=period_start)
            return report.model_dump(mode="json")
        learner_id = str(args.get("learner_id") or actor.user_id)
        report = self.get_weekly_report(actor, learner_id=learner_id, period_start=period_start)
        return report.model_dump(mode="json")

    def _tool_publish_report(
        self, args: dict[str, Any], actor: ActorContext, caller: str
    ) -> dict[str, Any]:
        report_id = str(args["report_id"])
        report_payload = args["report"]
        with session_scope(self._session_factory) as s:
            row = s.get(WeeklyReportRow, report_id)
            if row is None:
                raise SecurityError(404, "NOT_FOUND", "Không tìm thấy báo cáo tuần để phát hành.")
            row.publication_status = "published"
            row.pending_attempt_ids_json = "[]"
            row.report_json = dumps_json(report_payload) or "{}"
            row.updated_at = utc_now()
        return {"report_id": report_id, "publication_status": "published"}

    # ------------------------------------------------------------------
    # LangGraph StateGraph (Node 1 -> Conditional -> Node 2 -> Node 3)
    # ------------------------------------------------------------------

    def _build_graph(self) -> Any:
        builder: StateGraph = StateGraph(_ReportGraphState)
        builder.add_node("aggregate_initial_stats", self._node_aggregate_initial_stats)
        builder.add_node("await_teacher_reviews", self._node_await_teacher_reviews)
        builder.add_node("finalize_and_publish", self._node_finalize_and_publish)

        builder.add_edge(START, "aggregate_initial_stats")
        builder.add_conditional_edges(
            "aggregate_initial_stats",
            self._route_after_aggregate,
            {
                "await_teacher_reviews": "await_teacher_reviews",
                "finalize_and_publish": "finalize_and_publish",
            },
        )
        builder.add_edge("await_teacher_reviews", "finalize_and_publish")
        builder.add_edge("finalize_and_publish", END)
        return builder.compile(checkpointer=self._checkpointer)

    @staticmethod
    def _route_after_aggregate(state: _ReportGraphState) -> str:
        if state.get("pending_attempt_ids"):
            return "await_teacher_reviews"
        return "finalize_and_publish"

    def _node_aggregate_initial_stats(self, state: _ReportGraphState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        self.node1_run_counts[thread_id] += 1

        learner_id = state["learner_id"]
        period_start = date.fromisoformat(state["period_start"])
        period_end = date.fromisoformat(state["period_end"])

        stats = self._compute_weekly_stats(learner_id, period_start, period_end)
        pub_status: Literal["awaiting_teacher_review", "published"] = (
            "awaiting_teacher_review" if stats["pending_attempt_ids"] else "published"
        )
        disclaimer = self._select_report_disclaimer(stats["recorded_scores"])

        # Idempotent UPSERT into weekly_reports before any interrupt()
        now = utc_now()
        with session_scope(self._session_factory) as s:
            existing = s.scalars(
                select(WeeklyReportRow).where(
                    WeeklyReportRow.learner_id == learner_id,
                    WeeklyReportRow.period_start == period_start,
                )
            ).first()
            report_id = existing.report_id if existing is not None else f"RPT-{uuid4().hex[:12]}"
            draft_report = WeeklyProgressReport(
                report_id=report_id,
                learner_id=learner_id,
                class_id=stats["class_id"],
                period_start=period_start,
                period_end=period_end,
                publication_status=pub_status,
                pending_attempt_ids=stats["pending_attempt_ids"],
                summary_stats=SummaryStats(
                    total_attempts=stats["total_attempts"],
                    plan_completion_rate=stats["plan_completion_rate"],
                ),
                recorded_scores=[RecordedScore.model_validate(x) for x in stats["recorded_scores"]],
                top_weaknesses=stats["top_weaknesses"],
                next_week_recommendations=[],
                disclaimer=disclaimer,
            )
            payload_json = dumps_json(draft_report.model_dump(mode="json")) or "{}"
            if existing is None:
                s.add(
                    WeeklyReportRow(
                        report_id=report_id,
                        learner_id=learner_id,
                        class_id=stats["class_id"],
                        period_start=period_start,
                        period_end=period_end,
                        publication_status=pub_status,
                        pending_attempt_ids_json=dumps_json(stats["pending_attempt_ids"]) or "[]",
                        report_json=payload_json,
                        thread_id=thread_id,
                        created_at=now,
                        updated_at=now,
                    )
                )
            else:
                existing.publication_status = pub_status
                existing.pending_attempt_ids_json = dumps_json(stats["pending_attempt_ids"]) or "[]"
                existing.report_json = payload_json
                existing.updated_at = now

        tracer = self._current_tracer()
        if tracer is not None:
            tracer.add_step(
                "uc10_aggregate_initial_stats",
                status="completed",
                metadata={
                    "publication_status": pub_status,
                    "pending_count": len(stats["pending_attempt_ids"]),
                },
            )

        return {
            "report_id": report_id,
            "class_id": stats["class_id"],
            "total_attempts": stats["total_attempts"],
            "plan_completion_rate": stats["plan_completion_rate"],
            "recorded_scores": stats["recorded_scores"],
            "pending_attempt_ids": stats["pending_attempt_ids"],
            "top_weaknesses": stats["top_weaknesses"],
            "publication_status": pub_status,
            "disclaimer": disclaimer,
        }

    def _node_await_teacher_reviews(self, state: _ReportGraphState) -> dict[str, Any]:
        tracer = self._current_tracer()
        if tracer is not None:
            tracer.add_step(
                "uc10_await_teacher_reviews",
                status="completed",
                metadata={"pending_count": len(state.get("pending_attempt_ids", []))},
            )
        resume_payload = interrupt({"pending_attempt_ids": list(state.get("pending_attempt_ids", []))})
        resolutions = resume_payload.get("resolutions", []) if isinstance(resume_payload, dict) else []
        return {"resolutions": resolutions}

    def _node_finalize_and_publish(self, state: _ReportGraphState) -> dict[str, Any]:
        learner_id = state["learner_id"]
        period_start = date.fromisoformat(state["period_start"])
        period_end = date.fromisoformat(state["period_end"])

        # Apply delta from teacher review resolutions onto checkpointed state
        pending = list(state.get("pending_attempt_ids", []))
        recorded = list(state.get("recorded_scores", []))
        total_attempts = int(state.get("total_attempts", 0))

        for res in state.get("resolutions") or []:
            att_id = res["attempt_id"]
            if att_id in pending:
                pending.remove(att_id)
            decision = res["decision"]
            if decision in ("approve", "override"):
                recorded = [r for r in recorded if r["attempt_id"] != att_id]
                if res.get("band") is not None:
                    recorded.append(
                        {
                            "attempt_id": att_id,
                            "skill": res["skill"],
                            "band": res["band"],
                            "score_source": "teacher_verified",
                            "recorded_at": res["recorded_at"],
                        }
                    )
            elif decision == "reject":
                total_attempts = max(0, total_attempts - 1)
                recorded = [r for r in recorded if r["attempt_id"] != att_id]

        # 100% deterministic cross-check against SQLite source of truth
        verified = self._compute_weekly_stats(learner_id, period_start, period_end)
        total_attempts = verified["total_attempts"]
        recorded = verified["recorded_scores"]
        pending = verified["pending_attempt_ids"]
        plan_rate = verified["plan_completion_rate"]
        top_weaknesses = verified["top_weaknesses"]
        disclaimer = self._select_report_disclaimer(recorded)

        # Generate recommendations (0 LLM for empty week)
        if total_attempts == 0:
            recommendations = [EMPTY_WEEK_REMINDER_VI]
        else:
            recommendations = self._generate_verified_recommendations(
                total_attempts=total_attempts,
                plan_completion_rate=plan_rate,
                recorded_scores=recorded,
                top_weaknesses=top_weaknesses,
            )

        final_report = WeeklyProgressReport(
            report_id=state["report_id"],
            learner_id=learner_id,
            class_id=verified["class_id"],
            period_start=period_start,
            period_end=period_end,
            publication_status="published",
            pending_attempt_ids=pending,
            summary_stats=SummaryStats(
                total_attempts=total_attempts,
                plan_completion_rate=plan_rate,
            ),
            recorded_scores=[RecordedScore.model_validate(x) for x in recorded],
            top_weaknesses=top_weaknesses,
            next_week_recommendations=recommendations,
            disclaimer=disclaimer,
        )

        system_actor = ActorContext(
            user_id="system",
            role="teacher",
            class_id=None,
            allowed_class_ids=frozenset({verified["class_id"]}),
        )
        tracer = self._current_tracer()
        pub_result = self._gateway.invoke(
            "publish_report",
            {
                "report_id": state["report_id"],
                "pending_attempt_ids": pending,
                "report": final_report.model_dump(mode="json"),
            },
            actor=system_actor,
            caller_workflow="uc10_report",
            tracer=tracer,
        )
        if pub_result.status != "SUCCESS":
            raise SecurityError(
                409,
                "CONFLICT",
                pub_result.message_vi or "Không thể phát hành báo cáo tuần.",
            )
        if tracer is not None:
            tracer.add_step(
                "uc10_finalize_and_publish",
                status="completed",
                metadata={"total_attempts": total_attempts},
            )

        return {
            "total_attempts": total_attempts,
            "plan_completion_rate": plan_rate,
            "recorded_scores": recorded,
            "pending_attempt_ids": pending,
            "top_weaknesses": top_weaknesses,
            "next_week_recommendations": recommendations,
            "publication_status": "published",
            "disclaimer": disclaimer,
        }

    # ------------------------------------------------------------------
    # Public API: Weekly Report (Individual)
    # ------------------------------------------------------------------

    def get_weekly_report(
        self,
        actor: ActorContext,
        *,
        learner_id: str | None = None,
        period_start: date | None = None,
        today_vn: date | None = None,
        tracer: RunTracer | None = None,
    ) -> WeeklyProgressReport:
        target_learner_id = learner_id or actor.user_id
        with session_scope(self._session_factory) as s:
            try:
                assert_can_access_learner(actor, target_learner_id, None, s)
            except SecurityError as exc:
                if exc.error_code == "ACCESS_DENIED":
                    record_audit_log(
                        self._session_factory,
                        actor_id=actor.user_id,
                        actor_role=actor.role,
                        action="access_denied",
                        target_id=target_learner_id,
                        reason="weekly_report_rbac_denied",
                    )
                raise

        start, end = _week_bounds(period_start, self._tz)
        today = today_vn if today_vn is not None else _today_vn(self._tz)

        # Current / ongoing week -> direct preview (not persisted, no checkpoint)
        if end >= today:
            stats = self._compute_weekly_stats(target_learner_id, start, end)
            return WeeklyProgressReport(
                report_id=f"PREV-{target_learner_id}-{start.isoformat()}",
                learner_id=target_learner_id,
                class_id=stats["class_id"],
                period_start=start,
                period_end=end,
                publication_status="preview",
                pending_attempt_ids=stats["pending_attempt_ids"],
                summary_stats=SummaryStats(
                    total_attempts=stats["total_attempts"],
                    plan_completion_rate=stats["plan_completion_rate"],
                ),
                recorded_scores=[RecordedScore.model_validate(x) for x in stats["recorded_scores"]],
                top_weaknesses=stats["top_weaknesses"],
                next_week_recommendations=[],
                disclaimer=self._select_report_disclaimer(stats["recorded_scores"]),
            )

        # Closed week -> check existing WeeklyReportRow first
        with session_scope(self._session_factory) as s:
            existing = s.scalars(
                select(WeeklyReportRow).where(
                    WeeklyReportRow.learner_id == target_learner_id,
                    WeeklyReportRow.period_start == start,
                )
            ).first()
            existing_status = existing.publication_status if existing is not None else None
            existing_json = loads_json(existing.report_json) if existing is not None else None

        if existing_status in ("published", "awaiting_teacher_review") and existing_json is not None:
            report = WeeklyProgressReport.model_validate(existing_json)
            return self._redact_weekly_report_for_actor(report, actor)

        # Invoke LangGraph for closed week
        thread_id = f"uc10:{target_learner_id}:{start.isoformat()}"
        prev_tracer = self._current_tracer()
        self._tracer_local.tracer = tracer
        try:
            self._graph.invoke(
                {
                    "learner_id": target_learner_id,
                    "period_start": start.isoformat(),
                    "period_end": end.isoformat(),
                    "thread_id": thread_id,
                },
                config={"configurable": {"thread_id": thread_id}},
            )
        finally:
            self._tracer_local.tracer = prev_tracer

        with session_scope(self._session_factory) as s:
            row = s.scalars(
                select(WeeklyReportRow).where(
                    WeeklyReportRow.learner_id == target_learner_id,
                    WeeklyReportRow.period_start == start,
                )
            ).first()
            assert row is not None
            report = WeeklyProgressReport.model_validate(loads_json(row.report_json))

        return self._redact_weekly_report_for_actor(report, actor)

    @staticmethod
    def _redact_weekly_report_for_actor(
        report: WeeklyProgressReport, actor: ActorContext
    ) -> WeeklyProgressReport:
        if actor.role == "learner" and report.publication_status == "awaiting_teacher_review":
            return report.model_copy(
                update={
                    "recorded_scores": [],
                    "next_week_recommendations": [],
                }
            )
        return report

    # ------------------------------------------------------------------
    # Public API: Teacher Review Queue & Decision
    # ------------------------------------------------------------------

    def get_review_queue(self, actor: ActorContext) -> ReviewQueueResponse:
        try:
            assert_teacher(actor)
        except SecurityError:
            record_audit_log(
                self._session_factory,
                actor_id=actor.user_id,
                actor_role=actor.role,
                action="access_denied",
                target_id="teacher_review_queue",
                reason="review_queue_teacher_only",
            )
            raise

        if not actor.allowed_class_ids:
            return ReviewQueueResponse(pending_count=0, items=[])

        with session_scope(self._session_factory) as s:
            rows = s.scalars(
                select(Attempt)
                .where(
                    Attempt.status == "pending_review",
                    Attempt.class_id.in_(actor.allowed_class_ids),
                )
                .order_by(desc(Attempt.submitted_at), desc(Attempt.created_at))
            ).all()
            items = [
                AttemptSummary(
                    attempt_id=r.attempt_id,
                    learner_id=r.learner_id,
                    uc_type=r.uc_type,  # type: ignore[arg-type]
                    skill=r.skill,  # type: ignore[arg-type]
                    item_id=r.item_id,
                    question_type=r.question_type,
                    status=r.status,  # type: ignore[arg-type]
                    score_source=r.score_source,  # type: ignore[arg-type]
                    overall_band=r.overall_band,
                    submitted_at=r.submitted_at,
                )
                for r in rows
            ]
        return ReviewQueueResponse(pending_count=len(items), items=items)

    def review_attempt(
        self,
        actor: ActorContext,
        attempt_id: str,
        req: TeacherReviewRequest,
        *,
        tracer: RunTracer | None = None,
    ) -> AttemptDetail:
        try:
            assert_teacher(actor)
        except SecurityError:
            record_audit_log(
                self._session_factory,
                actor_id=actor.user_id,
                actor_role=actor.role,
                action="access_denied",
                target_id=attempt_id,
                reason="teacher_review_role_denied",
            )
            raise

        now = utc_now()
        with session_scope(self._session_factory) as s:
            attempt = s.get(Attempt, attempt_id)
            if attempt is None:
                raise SecurityError(404, "NOT_FOUND", "Không tìm thấy bài nộp cần thẩm định.")

            if attempt.class_id not in actor.allowed_class_ids:
                record_audit_log(
                    self._session_factory,
                    actor_id=actor.user_id,
                    actor_role=actor.role,
                    action="access_denied",
                    target_id=attempt_id,
                    reason="teacher_review_cross_class_denied",
                )
                raise SecurityError(403, "ACCESS_DENIED", "Bài nộp không thuộc lớp bạn phụ trách.")

            if attempt.status != "pending_review":
                raise SecurityError(
                    409,
                    "CONFLICT",
                    "Chỉ có thể thẩm định bài nộp đang ở trạng thái pending_review.",
                )

            assessment = loads_json(attempt.assessment_json) or {}
            old_snapshot = {
                "status": attempt.status,
                "overall_band": attempt.overall_band,
                "score_source": attempt.score_source,
            }

            if req.decision == "approve":
                if attempt.overall_band is None:
                    raise SecurityError(
                        409,
                        "CONFLICT",
                        "Không thể duyệt nguyên điểm khi bài chưa có điểm Band AI hợp lệ.",
                    )
                attempt.status = "scored"
                attempt.score_source = "teacher_verified"
                attempt.review_decision = "approve"
                attempt.review_reason = req.reason
                attempt.reviewed_by = actor.user_id
                attempt.reviewed_at = now
                attempt.scored_at = now
                attempt.updated_at = now
                if isinstance(assessment, dict):
                    assessment["disclaimer"] = DISCLAIMER_TEACHER
                    attempt.assessment_json = dumps_json(assessment)
                audit_action: Literal["approve_score", "override_score", "reject_score"] = "approve_score"

            elif req.decision == "override":
                overrides = self._validate_criteria_overrides(
                    attempt,
                    req.criteria_overrides or {},
                    assessment if isinstance(assessment, dict) else None,
                )
                new_band = compute_band(list(overrides.values()))
                attempt.overall_band = new_band
                attempt.status = "scored"
                attempt.score_source = "teacher_verified"
                attempt.review_decision = "override"
                attempt.review_reason = req.reason
                attempt.reviewed_by = actor.user_id
                attempt.reviewed_at = now
                attempt.scored_at = now
                attempt.updated_at = now
                if isinstance(assessment, dict):
                    self._apply_overrides_to_assessment(assessment, overrides, new_band)
                    assessment["disclaimer"] = DISCLAIMER_TEACHER
                    attempt.assessment_json = dumps_json(assessment)
                audit_action = "override_score"

            else:  # reject
                attempt.status = "rejected"
                attempt.review_decision = "reject"
                attempt.review_reason = req.reason
                attempt.reviewed_by = actor.user_id
                attempt.reviewed_at = now
                attempt.updated_at = now
                audit_action = "reject_score"

            new_snapshot = {
                "status": attempt.status,
                "overall_band": attempt.overall_band,
                "score_source": attempt.score_source,
                "review_decision": attempt.review_decision,
            }
            learner_id = attempt.learner_id
            submitted_at = attempt.submitted_at
            detail = AttemptService.redact_attempt_for_actor(attempt, actor)

        # Independent immutable audit log (outside write transaction)
        record_audit_log(
            self._session_factory,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action=audit_action,
            target_id=attempt_id,
            old_value=old_snapshot,
            new_value=new_snapshot,
            reason=req.reason,
        )

        if tracer is not None:
            tracer.add_step(
                "uc10_teacher_review",
                status="completed",
                metadata={"attempt_id": attempt_id, "decision": req.decision},
            )

        # Trigger UC-05 weakness extraction & linked StudyPlan activity completion for Approve / Override only
        if req.decision in ("approve", "override") and self._memory_service is not None:
            extraction = self._memory_service.extract_and_update_weaknesses(attempt_id, tracer=tracer)
            if isinstance(extraction, dict) and extraction.get("status") == "failed":
                # No essay content here: only the attempt id and the failure reason.
                logger.warning(
                    "UC-05 weakness extraction failed after teacher %s on %s: %s",
                    req.decision,
                    attempt_id,
                    extraction.get("reason"),
                )
            self._memory_service.mark_activity_completed_for_attempt(attempt_id)

        # Resume paused LangGraph report ONLY if it exists in awaiting_teacher_review AND no pending left
        if submitted_at is not None:
            prev_tracer = self._current_tracer()
            self._tracer_local.tracer = tracer
            try:
                self._maybe_resume_weekly_report(learner_id, submitted_at)
            finally:
                self._tracer_local.tracer = prev_tracer

        return detail

    @staticmethod
    def _infer_writing_task_type(
        attempt: Attempt,
        assessment: dict[str, Any] | None = None,
    ) -> Literal["task1", "task2"]:
        if isinstance(assessment, dict):
            for source in (
                assessment,
                assessment.get("examiner_a") or {},
                assessment.get("examiner_b") or {},
            ):
                if isinstance(source, dict):
                    tt = source.get("task_type")
                    if tt in ("task1", "task2"):
                        return tt  # type: ignore[return-value]
            for crit_list in (
                assessment.get("criteria"),
                assessment.get("final_criteria"),
                (assessment.get("examiner_a") or {}).get("criteria") if isinstance(assessment.get("examiner_a"), dict) else None,
                (assessment.get("examiner_b") or {}).get("criteria") if isinstance(assessment.get("examiner_b"), dict) else None,
            ):
                if isinstance(crit_list, list):
                    names = {c.get("criterion") for c in crit_list if isinstance(c, dict)}
                    if "Task Achievement" in names:
                        return "task1"
                    if "Task Response" in names:
                        return "task2"
        qtype = (attempt.question_type or "").strip().lower()
        if qtype in TASK1_QUESTION_SUBTYPES:
            return "task1"
        if qtype == "task2":
            return "task2"
        return "task1" if attempt.item_id.upper().startswith("WT1") else "task2"

    def _validate_criteria_overrides(
        self,
        attempt: Attempt,
        overrides: dict[str, float],
        assessment: dict[str, Any] | None = None,
    ) -> dict[str, float]:
        if attempt.skill == "writing":
            task_type = self._infer_writing_task_type(attempt, assessment)
            order = WRITING_TASK1_ORDER if task_type == "task1" else WRITING_TASK2_ORDER
            expected = WRITING_TASK1_CRITERIA if task_type == "task1" else WRITING_TASK2_CRITERIA
        elif attempt.skill == "speaking":
            order = SPEAKING_TEXT_ORDER
            expected = SPEAKING_TEXT_CRITERIA
        else:
            raise SecurityError(400, "INVALID_INPUT", "Kỹ năng này không hỗ trợ sửa điểm theo tiêu chí.")

        if set(overrides.keys()) != expected:
            raise SecurityError(
                400,
                "INVALID_INPUT",
                f"Cần cung cấp đúng {len(expected)} tiêu chí chấm điểm hợp lệ.",
            )
        return {k: float(overrides[k]) for k in order}

    @staticmethod
    def _apply_overrides_to_assessment(
        assessment: dict[str, Any], overrides: dict[str, float], new_band: float
    ) -> None:
        if "criteria" in assessment and isinstance(assessment["criteria"], list):
            for entry in assessment["criteria"]:
                if isinstance(entry, dict) and entry.get("criterion") in overrides:
                    entry["band"] = overrides[entry["criterion"]]
        if "overall_band" in assessment:
            assessment["overall_band"] = new_band
        if "final_band" in assessment:
            assessment["final_band"] = new_band
        if "final_criteria" in assessment:
            assessment["final_criteria"] = [
                {"criterion": k, "band": v} for k, v in overrides.items()
            ]

    def _maybe_resume_weekly_report(self, learner_id: str, submitted_at: datetime) -> None:
        week_start = _monday_of(_local_date(submitted_at, self._tz))
        week_end = week_start + timedelta(days=6)

        with session_scope(self._session_factory) as s:
            row = s.scalars(
                select(WeeklyReportRow).where(
                    WeeklyReportRow.learner_id == learner_id,
                    WeeklyReportRow.period_start == week_start,
                )
            ).first()
            if row is None or row.publication_status != "awaiting_teacher_review":
                return

            orig_pending = loads_json(row.pending_attempt_ids_json) or []
            thread_id = row.thread_id

        # Check if any pending_review attempts still remain in this week
        stats = self._compute_weekly_stats(learner_id, week_start, week_end)
        if stats["pending_attempt_ids"]:
            return

        # Gather resolutions for originally pending attempts
        resolutions: list[dict[str, Any]] = []
        with session_scope(self._session_factory) as s:
            for att_id in orig_pending:
                att = s.get(Attempt, att_id)
                if att is None:
                    continue
                rec_time = att.scored_at or att.submitted_at or utc_now()
                resolutions.append(
                    {
                        "attempt_id": att.attempt_id,
                        "decision": att.review_decision or ("reject" if att.status == "rejected" else "approve"),
                        "skill": att.skill,
                        "band": att.overall_band,
                        "recorded_at": rec_time.replace(tzinfo=timezone.utc).isoformat(),
                    }
                )

        self._graph.invoke(
            Command(resume={"resolutions": resolutions}),
            config={"configurable": {"thread_id": thread_id}},
        )

    # ------------------------------------------------------------------
    # Public API: ClassWeeklyReport (Direct query, never blocked)
    # ------------------------------------------------------------------

    def get_class_weekly_report(
        self,
        actor: ActorContext,
        class_id: str,
        *,
        period_start: date | None = None,
    ) -> ClassWeeklyReport:
        try:
            assert_can_access_class(actor, class_id)
        except SecurityError:
            record_audit_log(
                self._session_factory,
                actor_id=actor.user_id,
                actor_role=actor.role,
                action="access_denied",
                target_id=class_id,
                reason="class_weekly_report_rbac_denied",
            )
            raise

        start, end = _week_bounds(period_start, self._tz)

        with session_scope(self._session_factory) as s:
            learners = s.scalars(
                select(User)
                .where(User.role == "learner", User.class_id == class_id)
                .order_by(User.user_id)
            ).all()
            learner_ids = [u.user_id for u in learners]

        learner_summaries: list[LearnerSummary] = []
        plan_rates: list[float] = []
        skill_bands: dict[str, list[float]] = {
            "listening": [],
            "reading": [],
            "writing": [],
            "speaking": [],
        }
        pending_reviews_count = 0
        active_learners = 0

        for lid in learner_ids:
            stats = self._compute_weekly_stats(lid, start, end)
            total_att = stats["total_attempts"]
            pend_cnt = len(stats["pending_attempt_ids"])
            rate = stats["plan_completion_rate"]

            if total_att >= 1:
                active_learners += 1
            pending_reviews_count += pend_cnt
            if rate is not None:
                plan_rates.append(rate)

            for sc in stats["recorded_scores"]:
                skill_bands[sc["skill"]].append(float(sc["band"]))

            learner_summaries.append(
                LearnerSummary(
                    learner_id=lid,
                    total_attempts=total_att,
                    pending_count=pend_cnt,
                    plan_completion_rate=rate,
                )
            )

        avg_plan_rate = round(sum(plan_rates) / len(plan_rates), 4) if plan_rates else None
        skill_avgs = SkillBandAverages(
            listening=round(sum(skill_bands["listening"]) / len(skill_bands["listening"]), 2)
            if skill_bands["listening"]
            else None,
            reading=round(sum(skill_bands["reading"]) / len(skill_bands["reading"]), 2)
            if skill_bands["reading"]
            else None,
            writing=round(sum(skill_bands["writing"]) / len(skill_bands["writing"]), 2)
            if skill_bands["writing"]
            else None,
            speaking=round(sum(skill_bands["speaking"]) / len(skill_bands["speaking"]), 2)
            if skill_bands["speaking"]
            else None,
        )

        common_weaknesses = self._cluster_class_weaknesses(learner_ids)

        return ClassWeeklyReport(
            report_id=f"CLS-{class_id}-{start.isoformat()}",
            class_id=class_id,
            period_start=start,
            period_end=end,
            total_learners=len(learner_ids),
            active_learners=active_learners,
            pending_reviews_count=pending_reviews_count,
            avg_plan_completion_rate=avg_plan_rate,
            skill_band_averages=skill_avgs,
            common_weaknesses=common_weaknesses,
            learner_summaries=learner_summaries,
            disclaimer=DISCLAIMER_AI,
        )

    # ------------------------------------------------------------------
    # Deterministic Aggregation & Verification Helpers
    # ------------------------------------------------------------------

    def _compute_weekly_stats(
        self, learner_id: str, period_start: date, period_end: date
    ) -> dict[str, Any]:
        with session_scope(self._session_factory) as s:
            user = s.get(User, learner_id)
            if user is None:
                raise SecurityError(404, "NOT_FOUND", "Không tìm thấy học viên.")
            class_id = user.class_id or ""

            # Fetch practice attempts for learner
            attempts = s.scalars(
                select(Attempt)
                .where(
                    Attempt.learner_id == learner_id,
                    Attempt.uc_type.in_(PRACTICE_UC_TYPES),
                    Attempt.status.in_(("pending_review", "scored")),
                    Attempt.submitted_at.is_not(None),
                )
                .order_by(Attempt.submitted_at, Attempt.attempt_id)
            ).all()

            in_period = [
                a for a in attempts
                if period_start <= _local_date(a.submitted_at, self._tz) <= period_end  # type: ignore[arg-type]
            ]

            total_attempts = len(in_period)
            pending_ids = sorted(a.attempt_id for a in in_period if a.status == "pending_review")

            recorded_scores: list[dict[str, Any]] = []
            for a in in_period:
                if a.status == "scored" and a.overall_band is not None:
                    rec_dt = a.scored_at or a.submitted_at or a.created_at
                    recorded_scores.append(
                        {
                            "attempt_id": a.attempt_id,
                            "skill": a.skill,
                            "band": float(a.overall_band),
                            "score_source": a.score_source or "ai_estimated",
                            "recorded_at": rec_dt.replace(tzinfo=timezone.utc).isoformat(),
                        }
                    )

            # Plan completion rate on current approved StudyPlan overlapping [period_start, period_end]
            plan = s.scalars(
                select(StudyPlanRow)
                .where(
                    StudyPlanRow.learner_id == learner_id,
                    StudyPlanRow.approval_status == "approved",
                )
                .order_by(desc(StudyPlanRow.updated_at))
            ).first()
            plan_rate = self._compute_plan_completion_rate(plan, period_start, period_end)

            # Top 3 active weaknesses sorted by count DESC, last_seen DESC, weakness_id ASC
            weaknesses = s.scalars(
                select(LearnerWeakness)
                .where(
                    LearnerWeakness.learner_id == learner_id,
                    LearnerWeakness.status == "active",
                )
                .order_by(
                    desc(LearnerWeakness.count),
                    desc(LearnerWeakness.last_seen),
                    LearnerWeakness.weakness_id,
                )
                .limit(3)
            ).all()
            top_weaknesses = [f"[{w.skill}] {w.weakness}" for w in weaknesses]

        return {
            "class_id": class_id,
            "total_attempts": total_attempts,
            "plan_completion_rate": plan_rate,
            "recorded_scores": recorded_scores,
            "pending_attempt_ids": pending_ids,
            "top_weaknesses": top_weaknesses,
        }

    @staticmethod
    def _compute_plan_completion_rate(
        plan: StudyPlanRow | None, period_start: date, period_end: date
    ) -> float | None:
        if plan is None:
            return None
        weeks = loads_json(plan.weeks_json) or []
        total_hours = Decimal("0")
        completed_hours = Decimal("0")
        for w in weeks:
            w_start = date.fromisoformat(w["start_date"])
            w_end = date.fromisoformat(w["end_date"])
            if w_start <= period_end and w_end >= period_start:
                for act in w.get("activities", []):
                    dur = Decimal(str(act.get("duration_hours", 0)))
                    total_hours += dur
                    if act.get("completed"):
                        completed_hours += dur
        if total_hours <= 0:
            return None
        return round(float(completed_hours / total_hours), 4)

    @staticmethod
    def _select_report_disclaimer(recorded_scores: list[dict[str, Any]]) -> str:
        if recorded_scores and all(s.get("score_source") == "teacher_verified" for s in recorded_scores):
            return DISCLAIMER_TEACHER
        return DISCLAIMER_AI

    def _generate_verified_recommendations(
        self,
        *,
        total_attempts: int,
        plan_completion_rate: float | None,
        recorded_scores: list[dict[str, Any]],
        top_weaknesses: list[str],
    ) -> list[str]:
        allowed_numbers: list[Any] = [total_attempts]
        if plan_completion_rate is not None:
            allowed_numbers.append(plan_completion_rate)
            allowed_numbers.append(round(plan_completion_rate * 100, 2))
        for sc in recorded_scores:
            allowed_numbers.append(sc["band"])

        system_prefix = (
            "You are an IELTS Academic study advisor. Write 1 to 3 concise, actionable "
            "next-week recommendations in Vietnamese based ONLY on the verified weekly stats. "
            "Every number you mention MUST match one of the verified numbers provided. "
            "Do not invent scores, counts, or percentages."
        )
        user_payload = {
            "total_attempts": total_attempts,
            "plan_completion_rate": plan_completion_rate,
            "recorded_scores": [
                {"skill": s["skill"], "band": s["band"], "score_source": s["score_source"]}
                for s in recorded_scores
            ],
            "top_weaknesses": top_weaknesses,
        }

        tracer = self._current_tracer()

        def _call_llm(errors: list[str], _attempt_idx: int) -> _RecommendationsLLMOutput:
            content = dumps_json(user_payload) or "{}"
            if errors:
                content += f"\nFix these verification errors from your previous output: {errors}"
            parsed, usage, _lat = self._llm.generate_structured(
                call_key="uc10_recommendations",
                system_prefix=system_prefix,
                user_content=content,
                response_schema=_RecommendationsLLMOutput,
            )
            if tracer is not None:
                tracer.record_llm_usage(usage)
            if isinstance(parsed, _RecommendationsLLMOutput):
                return parsed
            return _RecommendationsLLMOutput.model_validate(parsed)

        def _verify(out: _RecommendationsLLMOutput) -> tuple[bool, list[str]]:
            ok, unverified = verify_report_numbers(out.recommendations, allowed_numbers)
            if not ok:
                return False, [f"Unverified numbers found in recommendations: {unverified}"]
            return True, []

        try:
            corrector = BoundedSelfCorrection(max_retries=self._settings.MAX_SELF_CORRECTION_RETRIES)
            outcome = corrector.run(
                _call_llm, _verify, tracer=tracer, step_prefix="uc10_recommendations"
            )
            if outcome.succeeded and outcome.value is not None:
                return outcome.value.recommendations
            return [FALLBACK_RECOMMENDATION_VI]
        except LLMTransportError:
            return [FALLBACK_RECOMMENDATION_VI]

    def _cluster_class_weaknesses(self, learner_ids: list[str]) -> list[str]:
        if not learner_ids:
            return []

        with session_scope(self._session_factory) as s:
            rows = s.scalars(
                select(LearnerWeakness)
                .where(
                    LearnerWeakness.learner_id.in_(learner_ids),
                    LearnerWeakness.status == "active",
                )
                .order_by(desc(LearnerWeakness.count), LearnerWeakness.weakness_id)
            ).all()

        if not rows:
            return []

        # Ensure every row has a normalized float32 embedding vector
        missing_texts = [r.weakness for r in rows if r.embedding_blob is None]
        try:
            missing_vecs = (
                np.asarray(self._llm.embed_texts(missing_texts), dtype=np.float32)
                if missing_texts
                else None
            )
        except LLMTransportError:
            # Degrade gracefully: group identical texts (case/space-insensitive) when embeddings are down.
            grouped: dict[tuple[str, str], tuple[set[str], str]] = {}
            for r in rows:
                norm_key = (r.skill, " ".join(r.weakness.lower().split()))
                learners, _text = grouped.setdefault(norm_key, (set(), r.weakness))
                learners.add(r.learner_id)
            ranked = sorted(
                ((len(learners), skill, text) for (skill, _), (learners, text) in grouped.items()),
                key=lambda c: (-c[0], c[1], c[2]),
            )
            return [f"[{skill}] {text}" for _, skill, text in ranked[:5]]
        miss_idx = 0
        items_by_skill: dict[str, list[tuple[LearnerWeakness, np.ndarray]]] = defaultdict(list)
        for r in rows:
            if r.embedding_blob is not None:
                vec = np.frombuffer(r.embedding_blob, dtype=np.float32).copy()
            else:
                vec = missing_vecs[miss_idx]  # type: ignore[index]
                miss_idx += 1
            norm = float(np.linalg.norm(vec))
            if norm > 0:
                vec = vec / norm
            items_by_skill[r.skill].append((r, vec))

        threshold = self._settings.CLASS_WEAKNESS_CLUSTER_THRESHOLD
        clusters: list[tuple[int, str, str]] = []  # (distinct_learners, skill, representative_text)

        for skill, entries in items_by_skill.items():
            skill_clusters: list[dict[str, Any]] = []
            for row, vec in entries:
                placed = False
                for cl in skill_clusters:
                    if float(np.dot(vec, cl["centroid"])) >= threshold:
                        cl["learners"].add(row.learner_id)
                        placed = True
                        break
                if not placed:
                    skill_clusters.append(
                        {
                            "centroid": vec,
                            "text": row.weakness,
                            "learners": {row.learner_id},
                        }
                    )
            for cl in skill_clusters:
                clusters.append((len(cl["learners"]), skill, cl["text"]))

        clusters.sort(key=lambda c: (-c[0], c[1], c[2]))
        return [f"[{skill}] {text}" for _, skill, text in clusters[:5]]
