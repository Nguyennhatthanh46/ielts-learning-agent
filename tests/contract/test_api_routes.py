"""HTTP contract tests for T17 (backend/app.py — Contracts A, B, C & sync def rule).

All tests run 100% offline using tmp_path SQLite databases and FakeLLMClient (0 API quota).
"""

from __future__ import annotations

from datetime import date, timedelta
import inspect
from pathlib import Path
from typing import Any

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from backend.app import create_app
from backend.config import PROJECT_ROOT, Settings
from backend.db import AuditLog, ExecutionTrace, session_scope, utc_now
from backend.harness import AssistantStepOutput
from backend.llm import FakeLLMClient, LLMTransportError
from backend.schemas import (
    ApiErrorResponse,
    AttemptDetail,
    AttemptSummary,
    BankItemDetail,
    BankItemSummary,
    ClassWeeklyReport,
    LearnerWeaknessItem,
    ReviewQueueResponse,
    RunStatusResponse,
    StudyPlan,
    SystemMetricsResponse,
    WeeklyProgressReport,
    WritingCriterionLLM,
    WritingEvidenceLLM,
    WritingLLMOutput,
)
from backend.uc03_speaking import TurnClassificationOutput
from backend.uc04_reading_listening import TopicSafetyOutput
from backend.uc05_memory_plan import WeaknessExtractionOutput


def _make_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "ila.db"
    return Settings(
        _env_file=None,
        DATABASE_URL=f"sqlite:///{db_file.as_posix()}",
        CHECKPOINT_DB_PATH=tmp_path / "uc10_checkpoints.db",
        KNOWLEDGE_INDEX_PATH=tmp_path / "knowledge_index.npz",
        BANK_DIR=PROJECT_ROOT / "data" / "bank",
        KNOWLEDGE_DIR=PROJECT_ROOT / "data" / "knowledge",
        SEED_DIR=PROJECT_ROOT / "data" / "seed",
        SKILLS_DIR=PROJECT_ROOT / "skills",
    )


def _headers(user_id: str, run_id: str | None = None) -> dict[str, str]:
    hdrs = {"X-Demo-User": user_id}
    if run_id is not None:
        hdrs["X-Run-Id"] = run_id
    return hdrs


def _valid_writing_llm(quote: str, *, band: float = 6.5) -> WritingLLMOutput:
    return WritingLLMOutput(
        criteria=[
            WritingCriterionLLM(
                criterion="Task Response",
                band=band,
                evidence=[WritingEvidenceLLM(quote=quote, sentence_id=1)],
                descriptor_refs=["writing_task2:TR:B6"],
                comment="Addresses the essay prompt clearly.",
            ),
            WritingCriterionLLM(
                criterion="Coherence and Cohesion",
                band=band,
                evidence=[WritingEvidenceLLM(quote=quote, sentence_id=1)],
                descriptor_refs=["writing_task2:CC:B6"],
                comment="Logical paragraph progression.",
            ),
            WritingCriterionLLM(
                criterion="Lexical Resource",
                band=band,
                evidence=[WritingEvidenceLLM(quote=quote, sentence_id=1)],
                descriptor_refs=["writing_task2:LR:B6"],
                comment="Adequate academic vocabulary.",
            ),
            WritingCriterionLLM(
                criterion="Grammatical Range and Accuracy",
                band=band,
                evidence=[WritingEvidenceLLM(quote=quote, sentence_id=1)],
                descriptor_refs=["writing_task2:GRA:B6"],
                comment="Mix of simple and complex structures.",
            ),
        ],
        corrections=[],
        off_topic=False,
        injection_detected=False,
    )


def _sample_essay() -> str:
    return (
        "Public investment in green transport reduces urban congestion and improves air quality. "
        "When cities expand reliable rail networks, commuters rely less on private cars during rush hours. "
        "In addition, lower emissions protect public health and decrease long-term healthcare costs. "
        "Although upgrading infrastructure requires substantial funding initially, governments can recover "
        "these expenses through higher productivity and cleaner urban environments over time."
    )


def test_all_api_routes_are_sync_def(tmp_path: Path) -> None:
    """Every /api/* route MUST be sync def (never async def) so polling /api/runs/{id} never blocks."""
    app = create_app(settings=_make_settings(tmp_path), llm_client=FakeLLMClient({}))
    api_routes = [
        r for r in app.routes if isinstance(r, APIRoute) and r.path.startswith("/api/")
    ]
    assert len(api_routes) >= 25
    async_routes = [
        f"{sorted(r.methods)} {r.path}"
        for r in api_routes
        if inspect.iscoroutinefunction(r.endpoint)
    ]
    assert async_routes == [], f"Found forbidden async def API routes: {async_routes}"


def test_health_accounts_select_auth_401_and_validation_400(tmp_path: Path) -> None:
    """Verify /api/health, demo account selection, 401 UNAUTHENTICATED, and 400 INVALID_INPUT."""
    app = create_app(settings=_make_settings(tmp_path), llm_client=FakeLLMClient({}))
    with TestClient(app) as client:
        # 1. Health & demo accounts (no X-Demo-User required)
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        r_accounts = client.get("/api/demo/accounts")
        assert r_accounts.status_code == 200
        accounts = r_accounts.json()
        assert len(accounts) == 8
        assert any(a["user_id"] == "learner_a1" and a["role"] == "learner" for a in accounts)
        assert any(a["user_id"] == "teacher_ha" and "CLASS-A" in a["allowed_class_ids"] for a in accounts)

        # 2. Select account updates last_login_at
        r_sel = client.post("/api/demo/select-account", json={"user_id": "learner_b3"})
        assert r_sel.status_code == 200
        sel_body = r_sel.json()
        assert sel_body["user_id"] == "learner_b3"
        assert sel_body["role"] == "learner"
        assert sel_body["class_id"] == "CLASS-B"
        assert sel_body["last_login_at"] is not None

        # Unknown account -> 401 UNAUTHENTICATED
        r_bad_sel = client.post("/api/demo/select-account", json={"user_id": "ghost_user"})
        assert r_bad_sel.status_code == 401
        err_sel = ApiErrorResponse.model_validate(r_bad_sel.json())
        assert err_sel.error_code == "UNAUTHENTICATED"

        # 3. Protected endpoint without header -> 401 UNAUTHENTICATED
        r_no_hdr = client.get("/api/bank/items")
        assert r_no_hdr.status_code == 401
        assert ApiErrorResponse.model_validate(r_no_hdr.json()).error_code == "UNAUTHENTICATED"

        # 4. Pydantic RequestValidationError -> HTTP 400 INVALID_INPUT (Contract A, NOT 422!)
        r_val = client.post(
            "/api/attempts/submit",
            headers=_headers("learner_a1"),
            json={"item_id": "WT2-001", "confirmed": False, "elapsed_seconds": 10},
        )
        assert r_val.status_code == 400
        err_val = ApiErrorResponse.model_validate(r_val.json())
        assert err_val.error_code == "INVALID_INPUT"
        assert "errors" in err_val.details

        # 5. Goals exam_date < today + 2 -> 400 INVALID_INPUT
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        r_goal_bad = client.put(
            "/api/profile/goals",
            headers=_headers("learner_a1"),
            json={"target_band": 7.0, "exam_date": tomorrow, "weekly_hours_limit": 6.0},
        )
        assert r_goal_bad.status_code == 400
        assert ApiErrorResponse.model_validate(r_goal_bad.json()).error_code == "INVALID_INPUT"


def test_media_guard_traversal_whitelist_403_404_and_200(tmp_path: Path) -> None:
    """Verify /api/media/* exempts auth but enforces traversal & extension whitelist before exists."""
    app = create_app(settings=_make_settings(tmp_path), llm_client=FakeLLMClient({}))
    with TestClient(app) as client:
        # Encoded traversal -> 403 INVALID_MEDIA_PATH
        r_trav = client.get("/api/media/audio/%2e%2e/seed/demo_seed.json")
        assert r_trav.status_code == 403
        assert ApiErrorResponse.model_validate(r_trav.json()).error_code == "INVALID_MEDIA_PATH"

        # Non-whitelisted .json inside BANK_DIR -> 403 INVALID_MEDIA_PATH
        r_json = client.get("/api/media/audio/practice/listening/parts/LP-001.json")
        assert r_json.status_code == 403
        assert ApiErrorResponse.model_validate(r_json.json()).error_code == "INVALID_MEDIA_PATH"

        # Missing valid .wav -> 404 NOT_FOUND
        r_missing = client.get("/api/media/audio/practice/listening/parts/audio/NONEXISTENT.wav")
        assert r_missing.status_code == 404
        assert ApiErrorResponse.model_validate(r_missing.json()).error_code == "NOT_FOUND"

        # Existing valid chart image -> 200 OK
        r_ok = client.get("/api/media/chart/practice/writing_task_1/WT1-001/chart.png")
        assert r_ok.status_code == 200
        assert len(r_ok.content) > 0


def test_bank_attempts_summary_detail_redaction_and_teacher_view_audit(tmp_path: Path) -> None:
    """Verify Bank filters, AttemptSummary vs AttemptDetail redaction, and view_submission audit."""
    app = create_app(settings=_make_settings(tmp_path), llm_client=FakeLLMClient({}))
    with TestClient(app) as client:
        # Bank search hides placement partition and filters by target_band
        r_bank = client.get(
            "/api/bank/items",
            headers=_headers("learner_a1"),
            params={"skill": "writing", "target_band": 6.5},
        )
        assert r_bank.status_code == 200
        items = [BankItemSummary.model_validate(x) for x in r_bank.json()]
        assert len(items) >= 1
        assert all(it.bank_partition == "practice" and it.target_band == 6.5 for it in items)

        # Bank detail hides Listening script before submit
        r_lp = client.get("/api/bank/items/LP-001", headers=_headers("learner_a1"))
        assert r_lp.status_code == 200
        lp_detail = BankItemDetail.model_validate(r_lp.json())
        assert "text" not in lp_detail.content
        for part in lp_detail.content.get("parts") or []:
            assert "paragraphs" not in part

        # GET /api/attempts returns AttemptSummary (never exposes submission) and hides pending band for learner
        r_list = client.get(
            "/api/attempts",
            headers=_headers("learner_a1"),
            params={"status": "pending_review"},
        )
        assert r_list.status_code == 200
        raw_list = r_list.json()
        assert len(raw_list) >= 1
        for entry in raw_list:
            assert "submission" not in entry
            summary = AttemptSummary.model_validate(entry)
            assert summary.overall_band is None
            assert summary.score_source is None

        # Learner GET /api/attempts/{pending_id} redacts bands & escalation_payload, does NOT write view_submission
        r_det_learner = client.get("/api/attempts/ATT-A1-WT2-003", headers=_headers("learner_a1"))
        assert r_det_learner.status_code == 200
        det_learner = AttemptDetail.model_validate(r_det_learner.json())
        assert det_learner.overall_band is None
        assert det_learner.escalation_payload is None
        assert det_learner.assessment is not None
        assert "overall_band" not in det_learner.assessment

        # Assigned teacher GET /api/attempts/{pending_id} sees unredacted band + writes view_submission audit
        r_det_teacher = client.get("/api/attempts/ATT-A1-WT2-003", headers=_headers("teacher_ha"))
        assert r_det_teacher.status_code == 200
        det_teacher = AttemptDetail.model_validate(r_det_teacher.json())
        assert det_teacher.overall_band is not None
        assert det_teacher.escalation_payload is not None

        with session_scope(app.state.container.session_factory) as s:
            view_logs = s.scalars(
                select(AuditLog).where(
                    AuditLog.action == "view_submission",
                    AuditLog.actor_id == "teacher_ha",
                    AuditLog.target_id == "ATT-A1-WT2-003",
                )
            ).all()
            assert len(view_logs) == 1

        # Cross-class teacher -> 403 ACCESS_DENIED + audit_logs
        r_cross = client.get("/api/attempts/ATT-A1-WT2-003", headers=_headers("teacher_lan"))
        assert r_cross.status_code == 403
        assert ApiErrorResponse.model_validate(r_cross.json()).error_code == "ACCESS_DENIED"


def test_runs_rbac_and_system_metrics_teacher_only(tmp_path: Path) -> None:
    """Verify X-Run-Id trace tracking, /api/runs/{id} RBAC, and teacher-only /api/system/metrics."""
    llm = FakeLLMClient(
        {
            "assistant_chat": [
                AssistantStepOutput(action="final_answer", reply="Xin chào, bạn có thể luyện đề Reading R001.")
            ]
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        run_id = "RUN-CONTRACT-001"
        r_chat = client.post(
            "/api/assistant/chat",
            headers=_headers("learner_a1", run_id=run_id),
            json={"message": "Gợi ý giúp tôi bài đọc luyện tập"},
        )
        assert r_chat.status_code == 200
        assert r_chat.json()["run_id"] == run_id

        # Owner & assigned teacher can read run status
        for uid in ("learner_a1", "teacher_ha"):
            r_run = client.get(f"/api/runs/{run_id}", headers=_headers(uid))
            assert r_run.status_code == 200
            status_dto = RunStatusResponse.model_validate(r_run.json())
            assert status_dto.run_id == run_id
            assert status_dto.status == "completed"

        # Other learner & other class teacher -> 403 ACCESS_DENIED
        for uid in ("learner_b1", "teacher_lan"):
            r_denied = client.get(f"/api/runs/{run_id}", headers=_headers(uid))
            assert r_denied.status_code == 403
            assert ApiErrorResponse.model_validate(r_denied.json()).error_code == "ACCESS_DENIED"

        # Missing run -> 404 NOT_FOUND
        r_missing = client.get("/api/runs/RUN-DOES-NOT-EXIST", headers=_headers("learner_a1"))
        assert r_missing.status_code == 404
        assert ApiErrorResponse.model_validate(r_missing.json()).error_code == "NOT_FOUND"

        # /api/system/metrics -> 200 for teacher, 403 for learner
        r_metrics_t = client.get("/api/system/metrics", headers=_headers("teacher_ha"))
        assert r_metrics_t.status_code == 200
        metrics = SystemMetricsResponse.model_validate(r_metrics_t.json())
        assert "assistant_chat" in metrics.tokens_by_uc

        r_metrics_l = client.get("/api/system/metrics", headers=_headers("learner_a1"))
        assert r_metrics_l.status_code == 403
        assert ApiErrorResponse.model_validate(r_metrics_l.json()).error_code == "ACCESS_DENIED"


def test_end_to_end_routes_for_all_7_use_cases(tmp_path: Path) -> None:
    """Exercise HTTP routes across UC-01, UC-02, UC-03, UC-04, UC-05, UC-07, and UC-10."""
    essay = _sample_essay()
    first_sent = "Public investment in green transport reduces urban congestion and improves air quality."
    llm = FakeLLMClient(
        {
            "uc04_topic_safety": [
                TopicSafetyOutput(
                    is_safe=False,
                    reason="Unsafe topic",
                    suggested_topics=[
                        "Renewable energy adoption in cities",
                        "Marine biodiversity conservation",
                        "History of public libraries",
                    ],
                )
            ],
            # First UC-02 submit fails with transport error -> 422 SCORING_FAILED with attempt_id; retry succeeds
            "uc02_writing_grade": [
                LLMTransportError("temporary timeout"),
                _valid_writing_llm(first_sent, band=6.5),
            ],
            # UC-07 council consensus (both examiners return 6.5)
            "uc07_examiner_a": [_valid_writing_llm(first_sent, band=6.5)],
            "uc07_examiner_b": [_valid_writing_llm(first_sent, band=6.5)],
            "uc03_classify_turn": [
                TurnClassificationOutput(
                    classification="valid",
                    extracted_points=["daily reading habit"],
                    injection_detected=False,
                )
            ],
            "uc05_extract_weaknesses": [
                WeaknessExtractionOutput(weaknesses=[]),
                WeaknessExtractionOutput(weaknesses=[]),
            ],
            "uc05_generate_plan": [LLMTransportError("use deterministic fallback")],
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        # UC-01 Placement: active(null) -> start(201) -> active -> skip -> cancel
        assert client.get("/api/placement/sessions/active", headers=_headers("learner_a2")).json() is None
        r_plc = client.post("/api/placement/sessions", headers=_headers("learner_a2"))
        assert r_plc.status_code == 201
        plc_id = r_plc.json()["session_id"]
        assert client.get("/api/placement/sessions/active", headers=_headers("learner_a2")).json()["session_id"] == plc_id
        r_skip = client.post(
            f"/api/placement/sessions/{plc_id}/skip-skill",
            headers=_headers("learner_a2"),
            json={"confirmed": True},
        )
        assert r_skip.status_code == 200 and r_skip.json()["current_phase"] == "listening"
        r_cancel = client.post(
            f"/api/placement/sessions/{plc_id}/cancel",
            headers=_headers("learner_a2"),
            json={"confirmed": True},
        )
        assert r_cancel.status_code == 200 and r_cancel.json()["status"] == "cancelled"

        # UC-04: topic rejected (400 TOPIC_REJECTED + 3 suggested_topics) + R/L draft & submit returning AttemptDetail
        r_gen = client.post(
            "/api/uc04/generate",
            headers=_headers("learner_a2", run_id="RUN-UC04-GEN"),
            json={"skill": "reading", "topic": "harmful topic", "target_band": 6.5},
        )
        assert r_gen.status_code == 400
        err_gen = ApiErrorResponse.model_validate(r_gen.json())
        assert err_gen.error_code == "TOPIC_REJECTED"
        assert len(err_gen.details.get("suggested_topics") or []) == 3

        r_rl_draft = client.put(
            "/api/attempts/draft",
            headers=_headers("learner_a2"),
            json={"item_id": "LP-001", "elapsed_seconds": 35, "answers": {"1": "A"}},
        )
        assert r_rl_draft.status_code == 200 and r_rl_draft.json()["status"] == "draft"

        r_rl_sub = client.post(
            "/api/attempts/submit",
            headers=_headers("learner_a2", run_id="RUN-UC04-SUB"),
            json={"item_id": "LP-001", "confirmed": True, "elapsed_seconds": 45, "answers": {"1": "A"}},
        )
        assert r_rl_sub.status_code == 200
        rl_detail = AttemptDetail.model_validate(r_rl_sub.json())
        assert rl_detail.uc_type == "uc04" and rl_detail.status == "scored"
        # Listening script now unlocks via ?attempt_id=...
        r_lp_unlocked = client.get(
            f"/api/bank/items/LP-001?attempt_id={rl_detail.attempt_id}",
            headers=_headers("learner_a2"),
        )
        assert r_lp_unlocked.status_code == 200
        parts = r_lp_unlocked.json()["content"].get("parts") or []
        assert any("paragraphs" in p for p in parts)

        # UC-02 Writing draft + submit -> 422 SCORING_FAILED(attempt_id) -> retry-scoring -> 200 AttemptDetail
        r_w_draft = client.put(
            "/api/attempts/draft",
            headers=_headers("learner_a2"),
            json={"item_id": "WT2-001", "elapsed_seconds": 60, "essay_text": essay},
        )
        assert r_w_draft.status_code == 200 and r_w_draft.json()["status"] == "draft"

        r_w_fail = client.post(
            "/api/attempts/submit",
            headers=_headers("learner_a2", run_id="RUN-UC02-FAIL"),
            json={
                "item_id": "WT2-001",
                "confirmed": True,
                "elapsed_seconds": 120,
                "essay_text": essay,
                "grading_mode": "standard",
            },
        )
        assert r_w_fail.status_code == 422
        err_w = ApiErrorResponse.model_validate(r_w_fail.json())
        assert err_w.error_code == "SCORING_FAILED"
        failed_att_id = err_w.details["attempt_id"]

        r_w_retry = client.post(
            f"/api/attempts/{failed_att_id}/retry-scoring",
            headers=_headers("learner_a2", run_id="RUN-UC02-RETRY"),
            json={},
        )
        assert r_w_retry.status_code == 200
        retried = AttemptDetail.model_validate(r_w_retry.json())
        assert retried.status == "scored" and retried.overall_band == 6.5

        # UC-07 Council submit -> 200 AttemptDetail
        r_c = client.post(
            "/api/attempts/submit",
            headers=_headers("learner_a2", run_id="RUN-UC07-SUB"),
            json={
                "item_id": "WT2-002",
                "confirmed": True,
                "elapsed_seconds": 200,
                "essay_text": essay,
                "grading_mode": "council",
            },
        )
        assert r_c.status_code == 200
        council_det = AttemptDetail.model_validate(r_c.json())
        assert council_det.uc_type == "uc07" and council_det.status == "scored"

        # UC-03 Speaking: active(null) -> start(201) -> turn(X-Run-Id) -> abandon
        assert client.get("/api/speaking/sessions/active", headers=_headers("learner_a2")).json() is None
        r_spk = client.post(
            "/api/speaking/sessions",
            headers=_headers("learner_a2", run_id="RUN-UC03-START"),
            json={"topic_id": "SPK-001"},
        )
        assert r_spk.status_code == 201
        spk_id = r_spk.json()["session_id"]
        assert client.get("/api/speaking/sessions/active", headers=_headers("learner_a2")).json()["session_id"] == spk_id
        r_turn = client.post(
            f"/api/speaking/sessions/{spk_id}/turn",
            headers=_headers("learner_a2", run_id="RUN-UC03-TURN"),
            json={
                "message": "I usually read academic articles every morning before university classes.",
                "elapsed_seconds": 30,
            },
        )
        assert r_turn.status_code == 200
        r_ab = client.post(
            f"/api/speaking/sessions/{spk_id}/abandon",
            headers=_headers("learner_a2"),
            json={"confirmed": True},
        )
        assert r_ab.status_code == 200 and r_ab.json()["part"] == "abandoned"

        # UC-05 Weaknesses, Goals & Study Plans
        r_wlist = client.get("/api/weaknesses", headers=_headers("learner_a1"))
        assert r_wlist.status_code == 200
        wk_items = [LearnerWeaknessItem.model_validate(x) for x in r_wlist.json()]
        assert any(w.weakness_id == "WK-A1-001" for w in wk_items)

        r_wpatch = client.patch(
            "/api/weaknesses/WK-A1-001",
            headers=_headers("learner_a1"),
            json={"weakness": "Inconsistent verb tense in complex sentences"},
        )
        assert r_wpatch.status_code == 200
        assert LearnerWeaknessItem.model_validate(r_wpatch.json()).weakness.startswith("Inconsistent")

        future_exam = (date.today() + timedelta(days=45)).isoformat()
        r_goals = client.put(
            "/api/profile/goals",
            headers=_headers("learner_a1"),
            json={"target_band": 7.5, "exam_date": future_exam, "weekly_hours_limit": 8.0},
        )
        assert r_goals.status_code == 200 and r_goals.json()["target_band"] == 7.5
        assert client.get("/api/profile/goals", headers=_headers("learner_a1")).json()["target_band"] == 7.5

        r_plan_gen = client.post("/api/study-plans/generate", headers=_headers("learner_a1"), json={})
        assert r_plan_gen.status_code == 201
        new_plan = StudyPlan.model_validate(r_plan_gen.json())
        assert new_plan.approval_status == "pending_approval"

        r_plan_ok = client.post(
            f"/api/study-plans/{new_plan.plan_id}/decision",
            headers=_headers("learner_a1"),
            json={"decision": "approve", "confirmed": True},
        )
        assert r_plan_ok.status_code == 200
        approved_plan = StudyPlan.model_validate(r_plan_ok.json())
        assert approved_plan.approval_status == "approved"

        first_act_id = approved_plan.weeks[0].activities[0].activity_id
        r_toggle = client.patch(
            f"/api/study-plans/{approved_plan.plan_id}/activities/{first_act_id}",
            headers=_headers("learner_a1"),
            json={"completed": True},
        )
        assert r_toggle.status_code == 200
        assert StudyPlan.model_validate(r_toggle.json()).weeks[0].activities[0].completed is True

        r_plans_list = client.get("/api/study-plans", headers=_headers("learner_a1"))
        assert r_plans_list.status_code == 200 and len(r_plans_list.json()) >= 1

        # UC-10 Weekly report (preview & closed), review queue, class report
        r_weekly = client.get("/api/reports/weekly", headers=_headers("learner_a1"))
        assert r_weekly.status_code == 200
        WeeklyProgressReport.model_validate(r_weekly.json())

        r_q = client.get("/api/teacher/review-queue", headers=_headers("teacher_ha"))
        assert r_q.status_code == 200
        q_dto = ReviewQueueResponse.model_validate(r_q.json())
        assert q_dto.pending_count >= 1

        r_cls = client.get(
            "/api/teacher/class-report",
            headers=_headers("teacher_ha"),
            params={"class_id": "CLASS-A"},
        )
        assert r_cls.status_code == 200
        cls_dto = ClassWeeklyReport.model_validate(r_cls.json())
        assert cls_dto.class_id == "CLASS-A"

        # Delete weakness (DELETE with JSON body confirmed=True)
        r_wdel = client.request(
            "DELETE",
            "/api/weaknesses/WK-A1-002",
            headers=_headers("learner_a1"),
            json={"confirmed": True},
        )
        assert r_wdel.status_code == 200
        assert r_wdel.json()["deleted_weakness_id"] == "WK-A1-002"


def test_teacher_blocked_from_learner_mutations_and_speaking_view_audited(tmp_path: Path) -> None:
    """Critical #1, Important #1 & #4: teacher cannot mutate speaking/attempts; speaking GET logs view_submission."""
    app = create_app(settings=_make_settings(tmp_path), llm_client=FakeLLMClient({}))
    with TestClient(app) as client:
        # Learner opens a Speaking session
        r_spk = client.post(
            "/api/speaking/sessions",
            headers=_headers("learner_a2"),
            json={"topic_id": "SPK-001"},
        )
        assert r_spk.status_code == 201
        spk_id = r_spk.json()["session_id"]

        # Assigned teacher can view speaking session -> 200 + view_submission audit
        r_view = client.get(f"/api/speaking/sessions/{spk_id}", headers=_headers("teacher_ha"))
        assert r_view.status_code == 200

        # Assigned teacher MUST NOT submit turns or abandon learner's speaking session -> 403 + audit
        r_turn = client.post(
            f"/api/speaking/sessions/{spk_id}/turn",
            headers=_headers("teacher_ha"),
            json={"message": "Injected teacher turn", "elapsed_seconds": 10},
        )
        assert r_turn.status_code == 403
        assert ApiErrorResponse.model_validate(r_turn.json()).error_code == "ACCESS_DENIED"

        r_ab = client.post(
            f"/api/speaking/sessions/{spk_id}/abandon",
            headers=_headers("teacher_ha"),
            json={"confirmed": True},
        )
        assert r_ab.status_code == 403
        assert ApiErrorResponse.model_validate(r_ab.json()).error_code == "ACCESS_DENIED"

        # Teacher calling learner-only start/draft/submit (even missing answers/essay_text) -> 403 + audit
        r_start_t = client.post("/api/speaking/sessions", headers=_headers("teacher_ha"), json={})
        assert r_start_t.status_code == 403

        r_draft_t = client.put(
            "/api/attempts/draft",
            headers=_headers("teacher_ha"),
            json={"item_id": "WT2-001", "elapsed_seconds": 5},
        )
        assert r_draft_t.status_code == 403

        r_sub_t = client.post(
            "/api/attempts/submit",
            headers=_headers("teacher_ha"),
            json={"item_id": "WT2-001", "confirmed": True, "elapsed_seconds": 5},
        )
        assert r_sub_t.status_code == 403

        with session_scope(app.state.container.session_factory) as s:
            view_logs = s.scalars(
                select(AuditLog).where(
                    AuditLog.action == "view_submission",
                    AuditLog.actor_id == "teacher_ha",
                    AuditLog.target_id == spk_id,
                )
            ).all()
            assert len(view_logs) == 1

            denied_logs = s.scalars(
                select(AuditLog).where(
                    AuditLog.action == "access_denied",
                    AuditLog.actor_id == "teacher_ha",
                )
            ).all()
            assert len(denied_logs) == 5


def test_run_id_collision_and_unowned_run_fail_closed(tmp_path: Path) -> None:
    """Important #2: X-Run-Id cannot hijack another user's trace; actor_id=None traces are teacher-only."""
    llm = FakeLLMClient(
        {
            "assistant_chat": [
                AssistantStepOutput(action="final_answer", reply="Xin chào A1."),
                AssistantStepOutput(action="final_answer", reply="Should not overwrite."),
            ]
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        run_id = "RUN-OWNED-BY-A1"
        r1 = client.post(
            "/api/assistant/chat",
            headers=_headers("learner_a1", run_id=run_id),
            json={"message": "Xin chào"},
        )
        assert r1.status_code == 200

        # Another learner reusing learner_a1's X-Run-Id -> 403 ACCESS_DENIED + audit
        r_hijack = client.post(
            "/api/assistant/chat",
            headers=_headers("learner_b1", run_id=run_id),
            json={"message": "Overwrite trace"},
        )
        assert r_hijack.status_code == 403
        assert ApiErrorResponse.model_validate(r_hijack.json()).error_code == "ACCESS_DENIED"

        # Same learner reusing an already-used X-Run-Id -> 409 CONFLICT
        r_dup = client.post(
            "/api/assistant/chat",
            headers=_headers("learner_a1", run_id=run_id),
            json={"message": "Duplicate run id"},
        )
        assert r_dup.status_code == 409
        assert ApiErrorResponse.model_validate(r_dup.json()).error_code == "CONFLICT"

        # Unowned trace (actor_id=None): learner denied (403), teacher allowed (200)
        now = utc_now()
        with session_scope(app.state.container.session_factory) as s:
            s.add(
                ExecutionTrace(
                    run_id="RUN-SYSTEM-001",
                    actor_id=None,
                    uc_type="system",
                    status="completed",
                    started_at=now,
                    finished_at=now,
                )
            )
        r_sys_l = client.get("/api/runs/RUN-SYSTEM-001", headers=_headers("learner_a1"))
        assert r_sys_l.status_code == 403
        assert ApiErrorResponse.model_validate(r_sys_l.json()).error_code == "ACCESS_DENIED"

        r_sys_t = client.get("/api/runs/RUN-SYSTEM-001", headers=_headers("teacher_ha"))
        assert r_sys_t.status_code == 200


def test_unhandled_llm_transport_error_returns_contract_a_json(tmp_path: Path) -> None:
    """Important #3: LLMTransportError never leaks as HTTP 500; returns Contract A ApiErrorResponse."""
    llm = FakeLLMClient(
        {
            "uc04_topic_safety": [LLMTransportError("upstream timeout")],
            "uc03_classify_turn": [LLMTransportError("upstream timeout")],
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        r_gen = client.post(
            "/api/uc04/generate",
            headers=_headers("learner_a2"),
            json={"skill": "reading", "topic": "urban architecture", "target_band": 6.5},
        )
        assert r_gen.status_code == 422
        assert ApiErrorResponse.model_validate(r_gen.json()).error_code == "GENERATION_FAILED"

        r_spk = client.post(
            "/api/speaking/sessions",
            headers=_headers("learner_a2"),
            json={"topic_id": "SPK-001"},
        )
        assert r_spk.status_code == 201
        spk_id = r_spk.json()["session_id"]

        r_turn = client.post(
            f"/api/speaking/sessions/{spk_id}/turn",
            headers=_headers("learner_a2"),
            json={"message": "I enjoy studying literature and visiting museums.", "elapsed_seconds": 15},
        )
        assert r_turn.status_code == 422
        assert ApiErrorResponse.model_validate(r_turn.json()).error_code == "SCORING_FAILED"


def test_schema_invalid_llm_output_never_leaks_http_500(tmp_path: Path) -> None:
    """Groq maps `json_validate_failed` to ValueError; direct (non self-correcting) callers must not 500."""
    invalid = "Groq structured output failed validation: missing field"
    llm = FakeLLMClient(
        {
            "uc04_topic_safety": [ValueError(invalid)],
            "uc03_classify_turn": [ValueError(invalid)],
            "assistant_chat": [ValueError(invalid)],
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app, raise_server_exceptions=False) as client:
        r_gen = client.post(
            "/api/uc04/generate",
            headers=_headers("learner_a2"),
            json={"skill": "reading", "topic": "urban architecture", "target_band": 6.5},
        )
        assert r_gen.status_code == 422
        assert ApiErrorResponse.model_validate(r_gen.json()).error_code == "GENERATION_FAILED"

        r_spk = client.post("/api/speaking/sessions", headers=_headers("learner_a2"), json={"topic_id": "SPK-001"})
        assert r_spk.status_code == 201
        r_turn = client.post(
            f"/api/speaking/sessions/{r_spk.json()['session_id']}/turn",
            headers=_headers("learner_a2"),
            json={"message": "I enjoy studying literature and visiting museums.", "elapsed_seconds": 15},
        )
        assert r_turn.status_code == 422
        assert ApiErrorResponse.model_validate(r_turn.json()).error_code == "SCORING_FAILED"

        r_chat = client.post("/api/assistant/chat", headers=_headers("learner_a2"), json={"message": "Hello"})
        assert r_chat.status_code == 200
        assert "gián đoạn" in r_chat.json()["reply"]


def test_input_length_limits_for_generate_topic_and_speaking_message(tmp_path: Path) -> None:
    """BUG-14: oversized prompt inputs are rejected before reaching any LLM."""
    app = create_app(settings=_make_settings(tmp_path), llm_client=FakeLLMClient(responses={}))
    with TestClient(app) as client:
        r_gen = client.post(
            "/api/uc04/generate",
            headers=_headers("learner_a2"),
            json={"skill": "reading", "topic": "a" * 201, "target_band": 6.5},
        )
        assert r_gen.status_code == 400
        assert ApiErrorResponse.model_validate(r_gen.json()).error_code == "INVALID_INPUT"

        r_turn = client.post(
            "/api/speaking/sessions/SPK-NONE/turn",
            headers=_headers("learner_a2"),
            json={"message": "a" * 4001, "elapsed_seconds": 5},
        )
        assert r_turn.status_code == 400
        assert ApiErrorResponse.model_validate(r_turn.json()).error_code == "INVALID_INPUT"


def test_teacher_cannot_generate_uc04_items(tmp_path: Path) -> None:
    """Only learners may generate UC-04 practice items (teachers review, they do not spend generation tokens)."""
    llm = FakeLLMClient(responses={})
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        r = client.post(
            "/api/uc04/generate",
            headers=_headers("teacher_ha"),
            json={"skill": "reading", "topic": "urban architecture", "target_band": 6.5},
        )
        assert r.status_code == 403
        assert ApiErrorResponse.model_validate(r.json()).error_code == "ACCESS_DENIED"
        with session_scope(app.state.container.session_factory) as s:
            denied = s.scalars(
                select(AuditLog).where(AuditLog.action == "access_denied", AuditLog.actor_id == "teacher_ha")
            ).all()
            assert [row.reason for row in denied] == ["uc04_generate_learner_only"]
    assert llm.calls == []


def test_serves_frontend_dist_spa_and_blocks_traversal_without_shadowing_api(tmp_path: Path) -> None:
    """Single-port container deployment (HF Spaces): serve built SPA while preserving /api/* & path safety."""
    dist_dir = tmp_path / "dist"
    (dist_dir / "assets").mkdir(parents=True)
    (dist_dir / "index.html").write_text("<!doctype html><title>ILA SPA</title>", encoding="utf-8")
    (dist_dir / "assets" / "app.js").write_text("console.log('ila-bundle');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("top-secret-outside-dist", encoding="utf-8")

    app = create_app(
        settings=_make_settings(tmp_path),
        llm_client=FakeLLMClient(responses={}),
        frontend_dist_dir=dist_dir,
    )
    with TestClient(app) as client:
        r_root = client.get("/")
        assert r_root.status_code == 200
        assert "ILA SPA" in r_root.text

        r_asset = client.get("/assets/app.js")
        assert r_asset.status_code == 200
        assert "ila-bundle" in r_asset.text

        r_spa = client.get("/placement")
        assert r_spa.status_code == 200
        assert "ILA SPA" in r_spa.text

        r_trav = client.get("/%2e%2e/secret.txt")
        assert "top-secret-outside-dist" not in r_trav.text

        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        r_unknown_api = client.get("/api/nonexistent-endpoint")
        assert r_unknown_api.status_code == 404
        assert "ILA SPA" not in r_unknown_api.text
