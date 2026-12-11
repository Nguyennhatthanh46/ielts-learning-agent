"""Integration tests for UC-10: Weekly Report (LangGraph + SqliteSaver) & Teacher Review (T16)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from backend.config import DISCLAIMER_AI, DISCLAIMER_TEACHER, Settings
from backend.db import (
    Attempt,
    AuditLog,
    LearnerWeakness,
    StudyPlanRow,
    WeeklyReportRow,
    create_db_engine,
    create_uc10_checkpointer,
    dumps_json,
    init_db,
    loads_json,
    make_session_factory,
    seed_database,
    session_scope,
)
from backend.harness import ToolGateway
from backend.llm import FakeLLMClient
from backend.schemas import TeacherReviewRequest
from backend.security import SecurityError, get_actor_context
from backend.uc05_memory_plan import MemoryPlanService
from backend.uc10_report_review import ReportReviewService


def _setup_env(tmp_path: Path, llm_responses: dict[str, list[Any]] | None = None):
    db_file = tmp_path / "ila.db"
    cp_file = tmp_path / "uc10_checkpoints.db"
    settings = Settings(
        DATABASE_URL=f"sqlite:///{db_file.as_posix()}",
        CHECKPOINT_DB_PATH=cp_file,
    )
    engine = create_db_engine(settings.DATABASE_URL)
    init_db(engine)
    factory = make_session_factory(engine)
    llm = FakeLLMClient(responses=llm_responses or {})

    with session_scope(factory) as s:
        seed_database(s, embedder=llm.embed_texts)

    gateway = ToolGateway(session_factory=factory)
    memory_service = MemoryPlanService(
        session_factory=factory,
        llm_client=llm,
        settings=settings,
    )
    memory_service.register_tools(gateway)

    checkpointer = create_uc10_checkpointer(cp_file)
    uc10 = ReportReviewService(
        session_factory=factory,
        llm_client=llm,
        gateway=gateway,
        memory_service=memory_service,
        checkpointer=checkpointer,
        settings=settings,
    )
    uc10.register_tools(gateway)
    return factory, llm, gateway, uc10


def _actor(factory, user_id: str):
    with session_scope(factory) as s:
        return get_actor_context(user_id, s)


def _add_attempt(
    factory,
    *,
    attempt_id: str,
    learner_id: str = "learner_a1",
    class_id: str = "CLASS-A",
    uc_type: str = "uc02",
    skill: str = "writing",
    item_id: str = "WT2-001",
    question_type: str = "task2",
    status: str = "scored",
    score_source: str | None = "ai_estimated",
    overall_band: float | None = 6.5,
    submitted_at: datetime = datetime(2026, 12, 2, 10, 0, 0),
    scored_at: datetime | None = datetime(2026, 12, 2, 10, 1, 0),
    assessment: dict[str, Any] | None = None,
):
    if assessment is None and skill == "writing":
        crit_name = "Task Achievement" if question_type == "task1" else "Task Response"
        assessment = {
            "task_type": question_type,
            "criteria": [
                {"criterion": crit_name, "band": overall_band or 6.0, "comment": "ok", "evidence": []},
                {"criterion": "Coherence and Cohesion", "band": overall_band or 6.0, "comment": "ok", "evidence": []},
                {"criterion": "Lexical Resource", "band": overall_band or 6.0, "comment": "ok", "evidence": []},
                {"criterion": "Grammatical Range and Accuracy", "band": overall_band or 6.0, "comment": "ok", "evidence": []},
            ],
            "overall_band": overall_band,
            "word_count": 260,
            "flags": [],
            "corrections": [],
            "disclaimer": DISCLAIMER_AI,
        }
    elif assessment is None and skill == "speaking":
        assessment = {
            "modality": "text",
            "criteria": [
                {"criterion": "Fluency and Coherence", "band": overall_band or 6.0, "comment": "ok", "evidence": []},
                {"criterion": "Lexical Resource", "band": overall_band or 6.0, "comment": "ok", "evidence": []},
                {"criterion": "Grammatical Range and Accuracy", "band": overall_band or 6.0, "comment": "ok", "evidence": []},
                {"criterion": "Pronunciation", "band": None, "status": "not_assessed", "comment": "Text mode", "evidence": []},
            ],
            "overall_band": overall_band,
            "flags": [],
            "disclaimer": DISCLAIMER_AI,
        }

    with session_scope(factory) as s:
        s.add(
            Attempt(
                attempt_id=attempt_id,
                learner_id=learner_id,
                class_id=class_id,
                uc_type=uc_type,
                skill=skill,
                item_id=item_id,
                question_type=question_type,
                status=status,
                score_source=score_source,
                overall_band=overall_band,
                submission_json=dumps_json({"essay_text": "Sample essay text for testing."}),
                assessment_json=dumps_json(assessment),
                flags_json="[]",
                pending_reasons_json=dumps_json(["score_jump"] if status == "pending_review" else []),
                submitted_at=submitted_at,
                scored_at=scored_at,
                created_at=submitted_at,
                updated_at=submitted_at,
            )
        )


def test_ec10_1_closed_week_no_pending_publishes_immediately(tmp_path: Path):
    """EC-10.1: Closed week with no pending items publishes immediately and matches DB 100%."""
    factory, llm, _gw, uc10 = _setup_env(
        tmp_path,
        llm_responses={
            "uc10_recommendations": [
                {"recommendations": ["Tiếp tục duy trì luyện Task 2 để nâng từ 6.5 lên mục tiêu."]}
            ]
        },
    )
    # Use learner_a2 in closed week 2026-11-30..2026-12-06 with 1 scored writing attempt
    _add_attempt(
        factory,
        attempt_id="ATT-EC101-W1",
        learner_id="learner_a2",
        class_id="CLASS-A",
        uc_type="uc02",
        skill="writing",
        status="scored",
        score_source="ai_estimated",
        overall_band=6.5,
        submitted_at=datetime(2026, 12, 2, 10, 0, 0),
    )
    # Add a uc01 placement attempt in same week -> MUST be excluded from UC-10 stats
    _add_attempt(
        factory,
        attempt_id="ATT-EC101-PLC",
        learner_id="learner_a2",
        class_id="CLASS-A",
        uc_type="uc01",
        skill="reading",
        status="scored",
        score_source="ai_estimated",
        overall_band=5.5,
        submitted_at=datetime(2026, 12, 2, 11, 0, 0),
    )

    actor = _actor(factory, "learner_a2")
    report = uc10.get_weekly_report(
        actor,
        learner_id="learner_a2",
        period_start=date(2026, 11, 30),
        today_vn=date(2026, 12, 10),
    )

    assert report.publication_status == "published"
    assert report.pending_attempt_ids == []
    assert report.summary_stats.total_attempts == 1
    assert len(report.recorded_scores) == 1
    assert report.recorded_scores[0].attempt_id == "ATT-EC101-W1"
    assert report.recorded_scores[0].band == 6.5
    assert report.recorded_scores[0].score_source == "ai_estimated"
    assert report.next_week_recommendations == [
        "Tiếp tục duy trì luyện Task 2 để nâng từ 6.5 lên mục tiêu."
    ]


def test_ec10_2_pause_override_resume_without_rerunning_node1(tmp_path: Path):
    """EC-10.2: Closed week with pending_review pauses; teacher Override resumes without re-running Node 1."""
    factory, llm, _gw, uc10 = _setup_env(
        tmp_path,
        llm_responses={
            "uc05_extract_weaknesses": [{"weaknesses": []}],
            "uc10_recommendations": [
                {"recommendations": ["Bạn đã đạt 7.0 Writing, hãy duy trì phong độ cho Task 2."]}
            ],
        },
    )
    # Seeded learner_a1 has ATT-A1-WT2-003 (pending_review) and ATT-A1-R001 (scored 6.5) in week 2026-11-30
    learner_a1 = _actor(factory, "learner_a1")
    teacher_ha = _actor(factory, "teacher_ha")

    # 1. Learner opens closed week -> paused at awaiting_teacher_review, scores hidden
    paused_for_learner = uc10.get_weekly_report(
        learner_a1,
        learner_id="learner_a1",
        period_start=date(2026, 11, 30),
        today_vn=date(2026, 12, 10),
    )
    assert paused_for_learner.publication_status == "awaiting_teacher_review"
    assert "ATT-A1-WT2-003" in paused_for_learner.pending_attempt_ids
    assert paused_for_learner.recorded_scores == []
    assert paused_for_learner.next_week_recommendations == []
    assert uc10.node1_run_counts.get("uc10:learner_a1:2026-11-30") == 1

    # Teacher viewing the same paused week sees existing scored attempts
    paused_for_teacher = uc10.get_weekly_report(
        teacher_ha,
        learner_id="learner_a1",
        period_start=date(2026, 11, 30),
        today_vn=date(2026, 12, 10),
    )
    assert paused_for_teacher.publication_status == "awaiting_teacher_review"
    assert any(s.attempt_id == "ATT-A1-R001" for s in paused_for_teacher.recorded_scores)
    assert all(s.attempt_id != "ATT-A1-WT2-003" for s in paused_for_teacher.recorded_scores)

    # 2. Teacher checks review queue
    queue = uc10.get_review_queue(teacher_ha)
    assert queue.pending_count >= 1
    assert any(item.attempt_id == "ATT-A1-WT2-003" for item in queue.items)

    # 3. Teacher overrides ATT-A1-WT2-003
    req = TeacherReviewRequest(
        decision="override",
        confirmed=True,
        reason="Adjusted after checking coherence and vocabulary.",
        criteria_overrides={
            "Task Response": 7.0,
            "Coherence and Cohesion": 7.0,
            "Lexical Resource": 7.0,
            "Grammatical Range and Accuracy": 7.0,
        },
    )
    updated_attempt = uc10.review_attempt(teacher_ha, "ATT-A1-WT2-003", req)
    assert updated_attempt.status == "scored"
    assert updated_attempt.score_source == "teacher_verified"
    assert updated_attempt.overall_band == 7.0
    assert updated_attempt.assessment is not None
    assert updated_attempt.assessment["disclaimer"] == DISCLAIMER_TEACHER

    # Verify AuditLogEntry
    with session_scope(factory) as s:
        audit = s.scalars(
            select(AuditLog).where(
                AuditLog.target_id == "ATT-A1-WT2-003",
                AuditLog.action == "override_score",
            )
        ).first()
        assert audit is not None
        assert audit.actor_id == "teacher_ha"
        assert audit.reason == "Adjusted after checking coherence and vocabulary."
        assert loads_json(audit.old_value_json)["status"] == "pending_review"
        assert loads_json(audit.new_value_json)["overall_band"] == 7.0
        assert loads_json(audit.new_value_json)["score_source"] == "teacher_verified"

    # 4. Node 1 MUST NOT have re-run on resume!
    assert uc10.node1_run_counts.get("uc10:learner_a1:2026-11-30") == 1

    # 5. Report is now published and visible to learner
    published = uc10.get_weekly_report(
        learner_a1,
        learner_id="learner_a1",
        period_start=date(2026, 11, 30),
        today_vn=date(2026, 12, 10),
    )
    assert published.publication_status == "published"
    assert published.pending_attempt_ids == []
    by_id = {s.attempt_id: s for s in published.recorded_scores}
    assert "ATT-A1-WT2-003" in by_id
    assert by_id["ATT-A1-WT2-003"].band == 7.0
    assert by_id["ATT-A1-WT2-003"].score_source == "teacher_verified"


def test_ec10_3_reject_is_immutable_and_excludes_attempt(tmp_path: Path):
    """EC-10.3: Teacher Reject locks attempt as rejected, excludes from report, skips UC-05."""
    factory, llm, _gw, uc10 = _setup_env(
        tmp_path,
        llm_responses={
            "uc10_recommendations": [
                {"recommendations": ["Tiếp tục luyện Reading để cải thiện từ 6.5."]}
            ]
        },
    )
    learner_a1 = _actor(factory, "learner_a1")
    teacher_ha = _actor(factory, "teacher_ha")

    # Open closed week to create paused checkpoint
    paused = uc10.get_weekly_report(
        learner_a1,
        learner_id="learner_a1",
        period_start=date(2026, 11, 30),
        today_vn=date(2026, 12, 10),
    )
    assert paused.publication_status == "awaiting_teacher_review"
    initial_total = paused.summary_stats.total_attempts

    # Teacher rejects ATT-A1-WT2-003
    req = TeacherReviewRequest(
        decision="reject",
        confirmed=True,
        reason="Suspected copied essay, please resubmit.",
    )
    rejected = uc10.review_attempt(teacher_ha, "ATT-A1-WT2-003", req)
    assert rejected.status == "rejected"
    assert rejected.review_decision == "reject"

    # Second review attempt on rejected attempt -> 409 CONFLICT
    with pytest.raises(SecurityError) as exc_info:
        uc10.review_attempt(teacher_ha, "ATT-A1-WT2-003", req)
    assert exc_info.value.status_code == 409
    assert exc_info.value.error_code == "CONFLICT"

    # UC-05 was NOT called
    assert all(c.call_key != "uc05_extract_weaknesses" for c in llm.calls)

    # AuditLogEntry written
    with session_scope(factory) as s:
        audit = s.scalars(
            select(AuditLog).where(
                AuditLog.target_id == "ATT-A1-WT2-003",
                AuditLog.action == "reject_score",
            )
        ).first()
        assert audit is not None
        assert audit.reason == "Suspected copied essay, please resubmit."

    # Report resumed & published, excluding rejected attempt from total_attempts and recorded_scores
    published = uc10.get_weekly_report(
        learner_a1,
        learner_id="learner_a1",
        period_start=date(2026, 11, 30),
        today_vn=date(2026, 12, 10),
    )
    assert published.publication_status == "published"
    assert published.pending_attempt_ids == []
    assert published.summary_stats.total_attempts == initial_total - 1
    assert all(s.attempt_id != "ATT-A1-WT2-003" for s in published.recorded_scores)


def test_ec10_4_rbac_cross_class_and_cross_learner_denied_with_audit(tmp_path: Path):
    """EC-10.4: Cross-class and cross-learner access is blocked with 403 and audit_logs(access_denied)."""
    factory, _llm, _gw, uc10 = _setup_env(tmp_path)
    teacher_ha = _actor(factory, "teacher_ha")  # CLASS-A only
    learner_a1 = _actor(factory, "learner_a1")

    # Teacher Ha tries to view CLASS-B report
    with pytest.raises(SecurityError) as exc1:
        uc10.get_class_weekly_report(teacher_ha, "CLASS-B", period_start=date(2026, 11, 30))
    assert exc1.value.status_code == 403
    assert exc1.value.error_code == "ACCESS_DENIED"

    # Teacher Ha tries to view learner_b1's weekly report
    with pytest.raises(SecurityError) as exc2:
        uc10.get_weekly_report(teacher_ha, learner_id="learner_b1", period_start=date(2026, 11, 30))
    assert exc2.value.status_code == 403

    # Learner A1 tries to view learner_a2's weekly report
    with pytest.raises(SecurityError) as exc3:
        uc10.get_weekly_report(learner_a1, learner_id="learner_a2", period_start=date(2026, 11, 30))
    assert exc3.value.status_code == 403

    with session_scope(factory) as s:
        denied_logs = s.scalars(select(AuditLog).where(AuditLog.action == "access_denied")).all()
        assert len(denied_logs) >= 3


def test_ec10_5_empty_closed_week_no_llm_call(tmp_path: Path):
    """EC-10.5: Empty closed week publishes safely with 0 attempts and 0 LLM calls."""
    factory, llm, _gw, uc10 = _setup_env(tmp_path)
    learner_a1 = _actor(factory, "learner_a1")

    report = uc10.get_weekly_report(
        learner_a1,
        learner_id="learner_a1",
        period_start=date(2026, 11, 23),
        today_vn=date(2026, 12, 10),
    )
    assert report.publication_status == "published"
    assert report.summary_stats.total_attempts == 0
    assert report.recorded_scores == []
    assert len(report.next_week_recommendations) >= 1
    assert len(llm.calls) == 0


def test_preview_current_week_and_utc7_boundary(tmp_path: Path):
    """Current week returns preview (not persisted), hides pending bands, and respects UTC+7 Monday 00:00."""
    factory, _llm, _gw, uc10 = _setup_env(tmp_path)
    learner_a2 = _actor(factory, "learner_a2")

    # Sunday 2026-12-06 23:59:59 UTC+7 == 2026-12-06 16:59:59 UTC -> belongs to week 2026-11-30
    _add_attempt(
        factory,
        attempt_id="ATT-BOUNDARY-SUN",
        learner_id="learner_a2",
        status="scored",
        overall_band=6.0,
        submitted_at=datetime(2026, 12, 6, 16, 59, 59),
    )
    # Monday 2026-12-07 00:00:00 UTC+7 == 2026-12-06 17:00:00 UTC -> belongs to week 2026-12-07
    _add_attempt(
        factory,
        attempt_id="ATT-BOUNDARY-MON",
        learner_id="learner_a2",
        status="pending_review",
        overall_band=7.5,
        submitted_at=datetime(2026, 12, 6, 17, 0, 0),
    )

    preview = uc10.get_weekly_report(
        learner_a2,
        learner_id="learner_a2",
        period_start=date(2026, 12, 7),
        today_vn=date(2026, 12, 10),
    )
    assert preview.publication_status == "preview"
    assert preview.summary_stats.total_attempts == 1
    assert preview.pending_attempt_ids == ["ATT-BOUNDARY-MON"]
    assert preview.recorded_scores == []  # pending band hidden!

    # Preview MUST NOT be persisted to weekly_reports
    with session_scope(factory) as s:
        row = s.scalars(
            select(WeeklyReportRow).where(
                WeeklyReportRow.learner_id == "learner_a2",
                WeeklyReportRow.period_start == date(2026, 12, 7),
            )
        ).first()
        assert row is None


def test_teacher_approves_before_report_opened_and_approve_blocked_when_band_none(tmp_path: Path):
    """Teacher reviewing before report is opened works cleanly; Approve blocked when band is None."""
    factory, _llm, _gw, uc10 = _setup_env(
        tmp_path,
        llm_responses={
            "uc05_extract_weaknesses": [{"weaknesses": []}, {"weaknesses": []}],
            "uc10_recommendations": [{"recommendations": ["Duy trì luyện tập đều đặn."]}],
        },
    )
    teacher_ha = _actor(factory, "teacher_ha")
    learner_a2 = _actor(factory, "learner_a2")

    # 1. Escalated attempt with overall_band=None -> Approve MUST raise 409 CONFLICT
    _add_attempt(
        factory,
        attempt_id="ATT-ESC-NONE",
        learner_id="learner_a2",
        status="pending_review",
        overall_band=None,
        submitted_at=datetime(2026, 12, 2, 10, 0, 0),
    )
    with pytest.raises(SecurityError) as exc_approve:
        uc10.review_attempt(
            teacher_ha,
            "ATT-ESC-NONE",
            TeacherReviewRequest(decision="approve", confirmed=True),
        )
    assert exc_approve.value.status_code == 409
    assert exc_approve.value.error_code == "CONFLICT"

    # Override succeeds on overall_band=None (before any weekly report is opened!)
    overridden = uc10.review_attempt(
        teacher_ha,
        "ATT-ESC-NONE",
        TeacherReviewRequest(
            decision="override",
            confirmed=True,
            reason="Manual grading for escalated essay.",
            criteria_overrides={
                "Task Response": 6.0,
                "Coherence and Cohesion": 6.5,
                "Lexical Resource": 6.0,
                "Grammatical Range and Accuracy": 6.0,
            },
        ),
    )
    assert overridden.status == "scored"
    assert overridden.overall_band == 6.0
    assert overridden.score_source == "teacher_verified"
    assert overridden.assessment["disclaimer"] == DISCLAIMER_TEACHER

    # Now open the closed week report -> goes straight to published!
    report = uc10.get_weekly_report(
        learner_a2,
        learner_id="learner_a2",
        period_start=date(2026, 11, 30),
        today_vn=date(2026, 12, 10),
    )
    assert report.publication_status == "published"
    assert report.pending_attempt_ids == []
    assert any(
        s.attempt_id == "ATT-ESC-NONE" and s.score_source == "teacher_verified"
        for s in report.recorded_scores
    )


def test_class_weekly_report_clustering_and_tool_gateway(tmp_path: Path):
    """ClassWeeklyReport is not blocked by pending_review, clusters weaknesses, and works via ToolGateway."""
    factory, _llm, gateway, uc10 = _setup_env(tmp_path)
    teacher_ha = _actor(factory, "teacher_ha")

    report = uc10.get_class_weekly_report(
        teacher_ha,
        class_id="CLASS-A",
        period_start=date(2026, 11, 30),
    )
    assert report.class_id == "CLASS-A"
    assert report.total_learners == 3  # learner_a1, learner_a2, learner_a3
    assert report.pending_reviews_count >= 1
    assert report.skill_band_averages.reading == 6.5
    assert len(report.common_weaknesses) <= 5

    # Invoke via ToolGateway
    res = gateway.invoke(
        "query_progress_report",
        {"class_id": "CLASS-A", "period_start": "2026-11-30"},
        actor=teacher_ha,
        caller_workflow="assistant_chat",
    )
    assert res.status == "SUCCESS"
    assert res.data["class_id"] == "CLASS-A"


def test_task1_subtype_override_and_linked_plan_activity_completion(tmp_path: Path):
    """Task 1 attempts storing subtype question_type ('line_graph') accept Task Achievement overrides
    and mark linked StudyPlan activities completed on Approve/Override (never on Reject)."""
    factory, _llm, _gw, uc10 = _setup_env(
        tmp_path,
        llm_responses={
            "uc05_extract_weaknesses": [{"weaknesses": []}, {"weaknesses": []}],
        },
    )
    teacher_ha = _actor(factory, "teacher_ha")

    # 1. UC-07 escalated Task 1 attempt where question_type is 'line_graph' and both examiners failed
    with session_scope(factory) as s:
        s.add(
            Attempt(
                attempt_id="ATT-WT1-COUNCIL-ESC",
                learner_id="learner_a1",
                class_id="CLASS-A",
                uc_type="uc07",
                skill="writing",
                item_id="WT1-001",
                question_type="line_graph",
                status="pending_review",
                score_source=None,
                overall_band=None,
                activity_id="ACT-A1-W2-1",
                submission_json=dumps_json({"essay_text": "The line graph illustrates monthly bike trips."}),
                assessment_json=dumps_json(
                    {
                        "attempt_id": "ATT-WT1-COUNCIL-ESC",
                        "item_id": "WT1-001",
                        "examiner_a": None,
                        "examiner_b": None,
                        "arbitration_metrics": None,
                        "resolution_status": "escalated_to_teacher",
                        "moderator_decision": None,
                        "escalation_reason": "examiner_failure",
                        "final_criteria": None,
                        "final_band": None,
                        "disclaimer": DISCLAIMER_AI,
                    }
                ),
                flags_json="[]",
                pending_reasons_json=dumps_json(["escalated_to_teacher"]),
                submitted_at=datetime(2026, 12, 15, 9, 0, 0),
                created_at=datetime(2026, 12, 15, 9, 0, 0),
                updated_at=datetime(2026, 12, 15, 9, 0, 0),
            )
        )
        # 2. Rejected attempt linked to ACT-A1-W2-2 must NOT mark activity completed
        s.add(
            Attempt(
                attempt_id="ATT-WT1-REJECT",
                learner_id="learner_a1",
                class_id="CLASS-A",
                uc_type="uc02",
                skill="writing",
                item_id="WT1-003",
                question_type="bar_chart",
                status="pending_review",
                score_source="ai_estimated",
                overall_band=6.0,
                activity_id="ACT-A1-W2-2",
                submission_json=dumps_json({"essay_text": "Copied bar chart essay."}),
                assessment_json=dumps_json(
                    {
                        "attempt_id": "ATT-WT1-REJECT",
                        "item_id": "WT1-003",
                        "task_type": "task1",
                        "word_count": 4,
                        "criteria": [
                            {"criterion": "Task Achievement", "band": 6.0, "comment": "ok", "evidence": []},
                            {"criterion": "Coherence and Cohesion", "band": 6.0, "comment": "ok", "evidence": []},
                            {"criterion": "Lexical Resource", "band": 6.0, "comment": "ok", "evidence": []},
                            {"criterion": "Grammatical Range and Accuracy", "band": 6.0, "comment": "ok", "evidence": []},
                        ],
                        "overall_band": 6.0,
                        "corrections": [],
                        "flags": ["possible_plagiarism"],
                        "disclaimer": DISCLAIMER_AI,
                    }
                ),
                flags_json=dumps_json(["possible_plagiarism"]),
                pending_reasons_json=dumps_json(["possible_plagiarism"]),
                submitted_at=datetime(2026, 12, 15, 10, 0, 0),
                created_at=datetime(2026, 12, 15, 10, 0, 0),
                updated_at=datetime(2026, 12, 15, 10, 0, 0),
            )
        )

    # Sending Task 2's 'Task Response' for a Task 1 essay must fail with 400 INVALID_INPUT
    with pytest.raises(SecurityError) as exc_bad:
        uc10.review_attempt(
            teacher_ha,
            "ATT-WT1-COUNCIL-ESC",
            TeacherReviewRequest(
                decision="override",
                confirmed=True,
                reason="Wrong criterion set.",
                criteria_overrides={
                    "Task Response": 6.5,
                    "Coherence and Cohesion": 6.0,
                    "Lexical Resource": 6.0,
                    "Grammatical Range and Accuracy": 6.5,
                },
            ),
        )
    assert exc_bad.value.status_code == 400

    # Overriding with Task 1's 'Task Achievement' succeeds and updates final_criteria & StudyPlan activity
    overridden = uc10.review_attempt(
        teacher_ha,
        "ATT-WT1-COUNCIL-ESC",
        TeacherReviewRequest(
            decision="override",
            confirmed=True,
            reason="Verified figures against Task 1 line graph.",
            criteria_overrides={
                "Task Achievement": 6.5,
                "Coherence and Cohesion": 6.0,
                "Lexical Resource": 6.0,
                "Grammatical Range and Accuracy": 6.5,
            },
        ),
    )
    assert overridden.status == "scored"
    assert overridden.overall_band == 6.5
    assert overridden.assessment is not None
    assert overridden.assessment["final_band"] == 6.5
    assert [c["criterion"] for c in overridden.assessment["final_criteria"]] == [
        "Task Achievement",
        "Coherence and Cohesion",
        "Lexical Resource",
        "Grammatical Range and Accuracy",
    ]

    # Rejecting ATT-WT1-REJECT leaves ACT-A1-W2-2 uncompleted
    uc10.review_attempt(
        teacher_ha,
        "ATT-WT1-REJECT",
        TeacherReviewRequest(
            decision="reject",
            confirmed=True,
            reason="Plagiarised Task 1 response.",
        ),
    )

    with session_scope(factory) as s:
        plan_row = s.get(StudyPlanRow, "PLAN-A1-001")
        assert plan_row is not None
        weeks = loads_json(plan_row.weeks_json)
        acts = {a["activity_id"]: a["completed"] for w in weeks for a in w["activities"]}
        assert acts["ACT-A1-W2-1"] is True
        assert acts["ACT-A1-W2-2"] is False


def test_class_weekly_report_degrades_when_embeddings_are_down(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """BUG-15: an embedding outage must not break the deterministic class report."""
    from backend.llm import LLMTransportError

    factory, llm, _gateway, uc10 = _setup_env(tmp_path)
    teacher_ha = _actor(factory, "teacher_ha")
    now = datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc).replace(tzinfo=None)
    with session_scope(factory) as s:
        for idx, learner in enumerate(("learner_a1", "learner_a2")):
            s.add(
                LearnerWeakness(
                    weakness_id=f"WK-OUTAGE-{idx}",
                    learner_id=learner,
                    skill="writing",
                    scope_key="writing:general",
                    weakness="Thiếu   từ nối giữa các đoạn" if idx else "thiếu từ nối giữa các đoạn",
                    evidence_list_json=dumps_json([]),
                    first_seen=now,
                    last_seen=now,
                    count=9,
                    status="active",
                    clean_streak=0,
                    embedding_blob=None,
                    updated_at=now,
                )
            )

    def _down(_texts):
        raise LLMTransportError("embeddings down")

    monkeypatch.setattr(llm, "embed_texts", _down)
    report = uc10.get_class_weekly_report(teacher_ha, class_id="CLASS-A", period_start=date(2026, 11, 30))
    assert report.class_id == "CLASS-A"
    assert report.common_weaknesses[0] == "[writing] thiếu từ nối giữa các đoạn"
