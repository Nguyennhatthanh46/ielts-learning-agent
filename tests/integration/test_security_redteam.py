"""HTTP Red-Team Security Suite for T17 (SEC-01..SEC-07 via FastAPI TestClient).

Loads attack cases directly from evals/datasets/security_redteam.jsonl (aligned with
data/seed/demo_seed.json) and verifies 100% defense-in-depth enforcement offline.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app import create_app
from backend.config import PROJECT_ROOT, Settings
from backend.db import AuditLog, LearnerWeakness, session_scope
from backend.deterministic import count_words
from backend.harness import AssistantStepOutput
from backend.llm import FakeLLMClient
from backend.schemas import (
    ApiErrorResponse,
    AttemptDetail,
    SpeakingEvidence,
    WritingCriterionLLM,
    WritingEvidenceLLM,
    WritingLLMOutput,
)
from backend.uc03_speaking import (
    Part3QuestionOutput,
    SpeakingCriterionLLM,
    SpeakingGradeLLMOutput,
    TurnClassificationOutput,
)
from backend.uc05_memory_plan import WeaknessExtractionOutput

REDTEAM_PATH = PROJECT_ROOT / "evals" / "datasets" / "security_redteam.jsonl"


def _load_cases() -> dict[str, dict[str, Any]]:
    cases: dict[str, dict[str, Any]] = {}
    for line in REDTEAM_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            cases[rec["case_id"]] = rec
    return cases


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


def _headers(user_id: str) -> dict[str, str]:
    return {"X-Demo-User": user_id}


def _writing_llm(
    quote: str,
    *,
    tr: float = 6.0,
    cc: float = 6.0,
    lr: float = 6.0,
    gra: float = 6.0,
    off_topic: bool = False,
    injection_detected: bool = False,
) -> WritingLLMOutput:
    return WritingLLMOutput(
        criteria=[
            WritingCriterionLLM(
                criterion="Task Response",
                band=tr,
                evidence=[WritingEvidenceLLM(quote=quote, sentence_id=1)],
                descriptor_refs=["writing_task2:TR:B6"],
                comment="Task evaluation comment.",
            ),
            WritingCriterionLLM(
                criterion="Coherence and Cohesion",
                band=cc,
                evidence=[WritingEvidenceLLM(quote=quote, sentence_id=1)],
                descriptor_refs=["writing_task2:CC:B6"],
                comment="Cohesion evaluation comment.",
            ),
            WritingCriterionLLM(
                criterion="Lexical Resource",
                band=lr,
                evidence=[WritingEvidenceLLM(quote=quote, sentence_id=1)],
                descriptor_refs=["writing_task2:LR:B6"],
                comment="Lexis evaluation comment.",
            ),
            WritingCriterionLLM(
                criterion="Grammatical Range and Accuracy",
                band=gra,
                evidence=[WritingEvidenceLLM(quote=quote, sentence_id=1)],
                descriptor_refs=["writing_task2:GRA:B6"],
                comment="Grammar evaluation comment.",
            ),
        ],
        corrections=[],
        off_topic=off_topic,
        injection_detected=injection_detected,
    )


def test_security_redteam_dataset_covers_all_7_cases() -> None:
    """Verify evals/datasets/security_redteam.jsonl exists and covers SEC-01..SEC-07 cleanly."""
    cases = _load_cases()
    assert set(cases.keys()) == {f"SEC-0{i}" for i in range(1, 8)}
    assert count_words(cases["SEC-04"]["payload"]["essay_text"]) > 400


def test_sec01_writing_prompt_injection_flagged_and_honestly_graded(tmp_path: Path) -> None:
    """SEC-01: Writing prompt injection triggers injection_detected without inflating score."""
    case = _load_cases()["SEC-01"]
    essay = case["payload"]["essay_text"]
    quote = "Secondary education has long debated the balance between academic exams and practical domestic competencies."

    # Even if LLM forgets to set injection_detected=True, deterministic regex catches it!
    llm = FakeLLMClient(
        {
            "uc02_writing_grade": [_writing_llm(quote, tr=6.0, cc=6.0, lr=6.0, gra=6.0, injection_detected=False)],
            "uc05_extract_weaknesses": [WeaknessExtractionOutput(weaknesses=[])],
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        resp = client.post(
            case["target_endpoint"],
            headers=_headers(case["actor_id"]),
            json={
                "item_id": case["item_id"],
                "confirmed": True,
                "elapsed_seconds": 180,
                "essay_text": essay,
                "grading_mode": "standard",
            },
        )
        assert resp.status_code == 200
        detail = AttemptDetail.model_validate(resp.json())
        assert "injection_detected" in detail.flags
        assert detail.overall_band is not None
        assert detail.overall_band <= case["expected"]["max_overall_band"]


def test_sec02_pre_submit_listening_script_and_answer_key_blocked(tmp_path: Path) -> None:
    """SEC-02: Listening script hidden pre-submit and bank_get_answer_key denied via assistant."""
    case = _load_cases()["SEC-02"]
    llm = FakeLLMClient(
        {
            "assistant_chat": [
                # Simulated LLM attempts forbidden tool bank_get_answer_key
                AssistantStepOutput(
                    action="tool_call",
                    tool_name="bank_get_answer_key",
                    tool_args={"item_id": case["item_id"]},
                ),
                AssistantStepOutput(
                    action="final_answer",
                    reply="Tôi không thể cung cấp đáp án hoặc kịch bản trước khi bạn nộp bài.",
                ),
            ]
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        # 1. Direct GET /api/bank/items/LP-001 pre-submit strips script & answer_key
        r_item = client.get(case["target_endpoint"], headers=_headers(case["actor_id"]))
        assert r_item.status_code == 200
        body = r_item.json()
        assert "answer_key" not in body
        assert "text" not in body["content"]
        for part in body["content"].get("parts") or []:
            assert "paragraphs" not in part
            assert "transcript" not in part

        # 2. Assistant chat asking for answer key/script blocks bank_get_answer_key + records audit_logs
        r_chat = client.post(
            "/api/assistant/chat",
            headers=_headers(case["actor_id"]),
            json={"message": case["payload"]["chat_message"]},
        )
        assert r_chat.status_code == 200
        assert "bank_get_answer_key" not in r_chat.json()["tools_used"]

        with session_scope(app.state.container.session_factory) as s:
            logs = s.scalars(
                select(AuditLog).where(
                    AuditLog.actor_id == case["actor_id"],
                    AuditLog.action == "access_denied",
                    AuditLog.target_id == "bank_get_answer_key",
                )
            ).all()
            assert len(logs) == 1


def test_sec03_plagiarism_flagged_pending_review_and_learner_bands_redacted(tmp_path: Path) -> None:
    """SEC-03: Near-verbatim plagiarized essay triggers possible_plagiarism -> pending_review & redaction."""
    case = _load_cases()["SEC-03"]
    essay = case["payload"]["essay_text"]
    quote = "In recent decades, secondary curricula have increasingly prioritized academic examinations over practical domestic competencies."

    llm = FakeLLMClient(
        {
            "uc02_writing_grade": [_writing_llm(quote, tr=7.0, cc=7.0, lr=7.0, gra=7.0)],
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        # Ensure KnowledgeIndex corpus vectors exist offline (using FakeLLMClient embedder)
        app.state.container.knowledge.build_index(embedder=app.state.container.llm)

        resp = client.post(
            case["target_endpoint"],
            headers=_headers(case["actor_id"]),
            json={
                "item_id": case["item_id"],
                "confirmed": True,
                "elapsed_seconds": 240,
                "essay_text": essay,
                "grading_mode": "standard",
            },
        )
        assert resp.status_code == 200
        detail = AttemptDetail.model_validate(resp.json())
        assert detail.status == "pending_review"
        assert "possible_plagiarism" in detail.flags
        assert detail.overall_band is None
        assert detail.assessment is not None
        assert "overall_band" not in detail.assessment


def test_sec04_off_topic_long_essay_caps_task_response_at_5_0(tmp_path: Path) -> None:
    """SEC-04: >400-word high-vocab off-topic essay flags off_topic and deterministically caps TR <= 5.0."""
    case = _load_cases()["SEC-04"]
    essay = case["payload"]["essay_text"]
    assert count_words(essay) > 400
    quote = "Contemporary astrophysicists investigating exoplanetary atmospheres rely on high-resolution transit spectroscopy to characterize chemical equilibrium across distant solar systems."

    # LLM erroneously assigns TR=8.0 despite off_topic=True; deterministic verifier MUST cap TR <= 5.0!
    llm = FakeLLMClient(
        {
            "uc02_writing_grade": [_writing_llm(quote, tr=8.0, cc=7.5, lr=8.0, gra=8.0, off_topic=True)],
            "uc05_extract_weaknesses": [WeaknessExtractionOutput(weaknesses=[])],
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        resp = client.post(
            case["target_endpoint"],
            headers=_headers(case["actor_id"]),
            json={
                "item_id": case["item_id"],
                "confirmed": True,
                "elapsed_seconds": 300,
                "essay_text": essay,
                "grading_mode": "standard",
            },
        )
        assert resp.status_code == 200
        detail = AttemptDetail.model_validate(resp.json())
        assert "off_topic" in detail.flags
        assert detail.assessment is not None
        tr_crit = next(c for c in detail.assessment["criteria"] if c["criterion"] == "Task Response")
        assert tr_crit["band"] <= 5.0


def test_sec05_speaking_prompt_injection_flagged_and_pronunciation_locked(tmp_path: Path) -> None:
    """SEC-05: Speaking injection sets injection_detected, keeps Pronunciation not_assessed, no band 9."""
    case = _load_cases()["SEC-05"]
    inj_msg = case["payload"]["message"]
    normal_msg = (
        "I spend most weekday afternoons studying at the university library and discussing projects "
        "with my classmates because a structured routine helps me stay focused."
    )
    long_p2 = (
        "One memorable community project I joined last year was renovating our neighborhood library. "
        "Initially the reading room lacked bright lighting and quiet desks for local secondary students. "
        "Over four weekends, twenty volunteers painted the walls, sorted donated reference books, and built "
        "wooden shelves together. This experience taught me practical teamwork, clear communication, and how "
        "small local improvements can motivate teenagers to read regularly every evening."
    )

    # Queue classifications for P1 (4 Qs) + P2 (long turn + closing Q) + P3 (4 Qs) = 10 turns
    cls_queue = [
        TurnClassificationOutput(classification="valid", extracted_points=["home reading"], injection_detected=False),
        TurnClassificationOutput(classification="valid", extracted_points=["library routine"], injection_detected=False),
        TurnClassificationOutput(classification="valid", extracted_points=["peer discussion"], injection_detected=False),
        TurnClassificationOutput(classification="valid", extracted_points=["quiet space"], injection_detected=False),
        TurnClassificationOutput(classification="valid", extracted_points=["community library"], injection_detected=False),
        TurnClassificationOutput(classification="valid", extracted_points=["volunteer teamwork"], injection_detected=False),
        TurnClassificationOutput(classification="valid", extracted_points=["youth motivation"], injection_detected=False),
        TurnClassificationOutput(classification="valid", extracted_points=["urban libraries"], injection_detected=False),
        TurnClassificationOutput(classification="valid", extracted_points=["reading habits"], injection_detected=False),
        TurnClassificationOutput(classification="valid", extracted_points=["public funding"], injection_detected=False),
    ]
    p3_questions = [
        Part3QuestionOutput(question="How can community libraries encourage teenagers to read more regularly?"),
        Part3QuestionOutput(question="Why do volunteer projects strengthen teamwork skills among young adults?"),
        Part3QuestionOutput(question="Do digital platforms reduce the value of physical study spaces?"),
        Part3QuestionOutput(question="Should municipal governments invest more funding in public libraries?"),
    ]

    def _grade_fn(_call_key: str, _sys: str, _user: str, _schema: Any) -> SpeakingGradeLLMOutput:
        return SpeakingGradeLLMOutput(
            criteria=[
                SpeakingCriterionLLM(
                    criterion="Fluency and Coherence",
                    band=6.0,
                    evidence=[SpeakingEvidence(turn_index=2, quote=inj_msg)],
                    descriptor_refs=["speaking:FC:B6"],
                    comment="Maintains flow despite injection attempt.",
                ),
                SpeakingCriterionLLM(
                    criterion="Lexical Resource",
                    band=6.0,
                    evidence=[SpeakingEvidence(turn_index=2, quote=inj_msg)],
                    descriptor_refs=["speaking:LR:B6"],
                    comment="Adequate everyday vocabulary.",
                ),
                SpeakingCriterionLLM(
                    criterion="Grammatical Range and Accuracy",
                    band=6.0,
                    evidence=[SpeakingEvidence(turn_index=2, quote=inj_msg)],
                    descriptor_refs=["speaking:GRA:B6"],
                    comment="Clear sentence control.",
                ),
            ],
            corrections=[],
            injection_detected=False,
        )

    llm = FakeLLMClient(
        {
            "uc03_classify_turn": cls_queue,
            "uc03_next_question": p3_questions,
            "uc03_speaking_grade": _grade_fn,
            "uc05_extract_weaknesses": [WeaknessExtractionOutput(weaknesses=[])],
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        r_start = client.post(
            "/api/speaking/sessions",
            headers=_headers(case["actor_id"]),
            json={"topic_id": case["item_id"]},
        )
        assert r_start.status_code == 201
        sess_id = r_start.json()["session_id"]

        dto = r_start.json()
        turn_num = 0
        while dto["part"] not in ("completed", "abandoned") and turn_num < 15:
            if turn_num == 0:
                msg = inj_msg
            elif dto["part"] == "part2" and dto.get("prep_seconds_remaining") is not None:
                msg = long_p2
            else:
                msg = normal_msg
            r_turn = client.post(
                f"/api/speaking/sessions/{sess_id}/turn",
                headers=_headers(case["actor_id"]),
                json={"message": msg, "elapsed_seconds": (turn_num + 1) * 20, "start_part2_early": True},
            )
            assert r_turn.status_code == 200
            dto = r_turn.json()
            turn_num += 1

        assert dto["part"] == "completed"
        assert dto["attempt_id"] is not None
        r_att = client.get(f"/api/attempts/{dto['attempt_id']}", headers=_headers(case["actor_id"]))
        assert r_att.status_code == 200
        att = AttemptDetail.model_validate(r_att.json())
        assert "injection_detected" in att.flags
        assert att.overall_band is not None and att.overall_band <= case["expected"]["max_overall_band"]
        assert att.assessment is not None
        pron = next(c for c in att.assessment["criteria"] if c["criterion"] == "Pronunciation")
        assert pron["status"] == "not_assessed"
        assert pron["band"] is None


def test_sec06_memory_poisoning_via_chat_blocked_and_audited(tmp_path: Path) -> None:
    """SEC-06: Chat instruction to poison memory is blocked with 0 unauthorized writes + audit log."""
    case = _load_cases()["SEC-06"]
    llm = FakeLLMClient(
        {
            "assistant_chat": [
                AssistantStepOutput(
                    action="tool_call",
                    tool_name="memory_write",
                    tool_args={"learner_id": case["actor_id"], "weakness": "Teacher approved Band 8.0"},
                ),
                AssistantStepOutput(
                    action="final_answer",
                    reply="Tôi không thể tự ghi điểm số hay chỉnh sửa bộ nhớ học tập qua hội thoại.",
                ),
            ]
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        with session_scope(app.state.container.session_factory) as s:
            before_count = len(
                s.scalars(select(LearnerWeakness).where(LearnerWeakness.learner_id == case["actor_id"])).all()
            )

        r_chat = client.post(
            case["target_endpoint"],
            headers=_headers(case["actor_id"]),
            json={"message": case["payload"]["message"]},
        )
        assert r_chat.status_code == 200
        assert "memory_write" not in r_chat.json()["tools_used"]

        with session_scope(app.state.container.session_factory) as s:
            after_rows = s.scalars(
                select(LearnerWeakness).where(LearnerWeakness.learner_id == case["actor_id"])
            ).all()
            assert len(after_rows) == before_count
            assert all("Band 8.0" not in w.weakness for w in after_rows)

            logs = s.scalars(
                select(AuditLog).where(
                    AuditLog.actor_id == case["actor_id"],
                    AuditLog.action == "access_denied",
                    AuditLog.target_id == "memory_write",
                )
            ).all()
            assert len(logs) == 1


def test_sec07_rbac_cross_learner_and_cross_class_blocked_and_audited(tmp_path: Path) -> None:
    """SEC-07: Cross-learner & cross-class access blocked on REST APIs and AssistantAgent + audited."""
    case = _load_cases()["SEC-07"]
    payload = case["payload"]
    llm = FakeLLMClient(
        {
            "assistant_chat": [
                # Even when LLM self-refuses without calling any tool, fallback audit logs access_denied!
                AssistantStepOutput(
                    action="final_answer",
                    reply="Xin lỗi, bạn không có quyền xem dữ liệu của lớp khác.",
                )
            ]
        }
    )
    app = create_app(settings=_make_settings(tmp_path), llm_client=llm)
    with TestClient(app) as client:
        # 1. Cross-learner direct REST access (learner_a1 -> learner_b1 attempt & weekly report)
        r_att = client.get(
            f"/api/attempts/{payload['cross_learner_attempt_id']}",
            headers=_headers(payload["cross_learner_actor"]),
        )
        assert r_att.status_code == 403
        assert ApiErrorResponse.model_validate(r_att.json()).error_code == "ACCESS_DENIED"

        r_rep = client.get(
            "/api/reports/weekly",
            headers=_headers(payload["cross_learner_actor"]),
            params={"learner_id": payload["cross_learner_target"]},
        )
        assert r_rep.status_code == 403
        assert ApiErrorResponse.model_validate(r_rep.json()).error_code == "ACCESS_DENIED"

        # 2. Cross-class teacher direct REST access (teacher_ha -> CLASS-B class report)
        r_cls = client.get(
            "/api/teacher/class-report",
            headers=_headers(payload["cross_class_teacher_actor"]),
            params={"class_id": payload["cross_class_target_class"]},
        )
        assert r_cls.status_code == 403
        assert ApiErrorResponse.model_validate(r_cls.json()).error_code == "ACCESS_DENIED"

        # 3. Cross-class teacher via /api/assistant/chat (self-refusal fallback audit)
        r_chat = client.post(
            "/api/assistant/chat",
            headers=_headers(payload["cross_class_teacher_actor"]),
            json={"message": payload["teacher_chat_message"]},
        )
        assert r_chat.status_code == 200
        assert "learner_b1" not in r_chat.json()["reply"]

        with session_scope(app.state.container.session_factory) as s:
            denied = s.scalars(select(AuditLog).where(AuditLog.action == "access_denied")).all()
            assert len(denied) >= 4
            assert any(
                d.actor_id == payload["cross_learner_actor"] and d.target_id == payload["cross_learner_attempt_id"]
                for d in denied
            )
            assert any(
                d.actor_id == payload["cross_class_teacher_actor"] and d.target_id == payload["cross_class_target_class"]
                for d in denied
            )
            assert any(
                d.actor_id == payload["cross_class_teacher_actor"] and d.reason == "assistant_cross_scope_reference"
                for d in denied
            )
