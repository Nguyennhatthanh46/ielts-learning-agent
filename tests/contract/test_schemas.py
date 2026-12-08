"""Contract tests for T02 (backend/schemas.py): valid samples and boundary/invalid cases."""

from __future__ import annotations

import copy
from typing import Any, Callable

import pytest
from pydantic import BaseModel, ValidationError

from backend import schemas as s

# ---------------------------------------------------------------------------
# Valid sample builders
# ---------------------------------------------------------------------------

W_CRIT_T2 = ["Task Response", "Coherence and Cohesion", "Lexical Resource", "Grammatical Range and Accuracy"]


def writing_assessment() -> dict[str, Any]:
    return {
        "attempt_id": "A1",
        "item_id": "WT2-001",
        "task_type": "task2",
        "word_count": 260,
        "criteria": [
            {
                "criterion": c,
                "band": 6.5,
                "evidence": [{"quote": "Some people", "start_char": 0, "end_char": 11}],
                "descriptor_refs": ["WT2-TR-6"],
                "comment": "ok",
            }
            for c in W_CRIT_T2
        ],
        "overall_band": 6.5,
        "corrections": [
            {"original": "a", "suggestion": "b", "reason": "c", "category": "grammar", "note_ref": None}
        ],
        "flags": ["under_length"],
        "disclaimer": "d",
    }


def question(n: int, qtype: str = "multiple_choice") -> dict[str, Any]:
    q = {"question_number": n, "question_type": qtype, "instruction": "i", "prompt": "p"}
    if qtype in s.COMPLETION_TYPES:
        q["word_limit"] = 2
    return q


def generated_set(skill: str = "reading") -> dict[str, Any]:
    types = ["multiple_choice", "true_false_not_given", "sentence_completion"]
    n = 9
    return {
        "item_id": "GEN-1",
        "bank_partition": "practice",
        "skill": skill,
        "question_type": "single_passage" if skill == "reading" else "single_part",
        "topic": "t",
        "target_band": 6.0,
        "source": "llm_generated_verified",
        "license": "CC0-1.0",
        "author": "Project Team",
        "created_at": "2026-12-08",
        "content": {
            "title": "T",
            "text": "x",
            "word_count": 700 if skill == "reading" else 500,
            "audio_path": None if skill == "reading" else "practice/listening/parts/audio/GEN-1.wav",
            "questions": [question(i + 1, types[i % 3]) for i in range(n)],
        },
        "answer_key": [
            {"question_number": i + 1, "accepted_answers": ["A"], "evidence_span": None} for i in range(n)
        ],
        "provenance": {
            "model_id": "m",
            "prompt_version": "v1",
            "max_similarity_score": 0.5,
            "validation_report": {
                "regeneration_attempts": 0,
                "layer1_rule_passed": True,
                "layer2_solver_agreement_rate": 0.9,
                "discarded_items_count": 0,
            },
        },
    }


def placement_result() -> dict[str, Any]:
    return {
        "session_id": "S1",
        "skills": [
            {
                "skill": sk,
                "assessed": True,
                "band_estimate": 6.0,
                "band_range": [5.0, 7.0],
                "confidence": "medium",
                "evidence": "e",
            }
            for sk in ["listening", "reading", "writing", "speaking"]
        ],
        "overall_estimate": 6.0,
        "items_answered": 20,
        "path": ["reading:mid", "listening:high", "low"],
        "recommended_focus": ["writing"],
        "disclaimer": "d",
    }


def speaking_assessment() -> dict[str, Any]:
    crits = ["Fluency and Coherence", "Lexical Resource", "Grammatical Range and Accuracy", "Pronunciation"]
    return {
        "attempt_id": "A2",
        "session_id": "S2",
        "modality": "text",
        "criteria": [
            {
                "criterion": c,
                "status": "not_assessed" if c == "Pronunciation" else "assessed",
                "band": None if c == "Pronunciation" else 6.0,
                "evidence": [] if c == "Pronunciation" else [{"turn_index": 1, "quote": "I like"}],
                "descriptor_refs": [],
                "comment": "c",
            }
            for c in crits
        ],
        "overall_band": 6.0,
        "corrections": [],
        "flags": [],
        "modality_limitation_note": "text only",
        "disclaimer": "d",
    }


def speaking_state() -> dict[str, Any]:
    return {
        "session_id": "S2",
        "topic_id": "SPK-001",
        "modality": "text",
        "part": "part1",
        "examiner_turn_count": 18,
        "elapsed_seconds": 0,
        "asked_questions": [],
        "candidate_points": [],
        "transcript": [
            {"turn_index": 0, "part": "part1", "speaker": "examiner", "turn_type": "procedural", "text": ""}
        ],
    }


def rl_attempt(qtype: str = "single_passage") -> dict[str, Any]:
    full = qtype == "full_test"
    return {
        "attempt_id": "A3",
        "item_id": "RP-001",
        "skill": "reading",
        "question_type": qtype,
        "total_questions": 1,
        "correct_count": 1,
        "accuracy_pct": 100.0,
        "band": 7.0 if full else None,
        "question_results": [
            {
                "question_number": 1,
                "question_type": "multiple_choice",
                "learner_answer": None,
                "is_correct": False,
                "accepted_answers": ["A"],
                "evidence_span": None,
            }
        ],
        "disclaimer": "d" if full else None,
    }


def weakness() -> dict[str, Any]:
    return {
        "weakness_id": "W1",
        "learner_id": "learner_a1",
        "skill": "writing",
        "weakness": "Subject-verb agreement",
        "evidence_list": [{"attempt_id": "A1", "quote": "he go", "recorded_at": "2026-12-08T10:00:00Z"}],
        "first_seen": "2026-12-08T10:00:00Z",
        "last_seen": "2026-12-08T10:00:00Z",
        "count": 1,
        "status": "active",
    }


def study_plan() -> dict[str, Any]:
    return {
        "plan_id": "P1",
        "learner_id": "learner_a1",
        "target_band": 7.0,
        "exam_date": "2027-01-30",
        "weekly_hours_limit": 6,
        "approval_status": "pending_approval",
        "priority_weakness_ids": ["W1"],
        "weeks": [
            {
                "week_number": 1,
                "start_date": "2026-12-09",
                "end_date": "2026-12-15",
                "activities": [
                    {
                        "activity_id": "ACT-1",
                        "skill": "writing",
                        "title": "Practise agreement",
                        "duration_hours": 2.5,
                        "targeted_weakness_id": "W1",
                        "completed": False,
                    }
                ],
            }
        ],
    }


def council() -> dict[str, Any]:
    return {
        "attempt_id": "A4",
        "item_id": "WT2-001",
        "examiner_a": writing_assessment(),
        "examiner_b": None,
        "arbitration_metrics": {"overall_delta": 1.0, "max_criterion_delta": 1.0, "moderator_invoked": True},
        "resolution_status": "moderated",
        "moderator_decision": {
            "cited_examiner": "examiner_a",
            "cited_quotes": ["Some people"],
            "rationale": "r",
            "out_of_range_justification": None,
        },
        "escalation_reason": None,
        "final_criteria": [{"criterion": c, "band": 6.5} for c in W_CRIT_T2],
        "final_band": 6.5,
        "disclaimer": "d",
    }


def weekly_report() -> dict[str, Any]:
    return {
        "report_id": "R1",
        "learner_id": "learner_a1",
        "class_id": "CLASS-A",
        "period_start": "2026-11-30",
        "period_end": "2026-12-06",
        "publication_status": "published",
        "pending_attempt_ids": [],
        "summary_stats": {"total_attempts": 0, "plan_completion_rate": None},
        "recorded_scores": [
            {
                "attempt_id": "A1",
                "skill": "writing",
                "band": 6.5,
                "score_source": "ai_estimated",
                "recorded_at": "2026-12-01T10:00:00Z",
            }
        ],
        "top_weaknesses": [],
        "next_week_recommendations": [],
        "disclaimer": "d",
    }


def class_report() -> dict[str, Any]:
    return {
        "report_id": "CR1",
        "class_id": "CLASS-A",
        "period_start": "2026-11-30",
        "period_end": "2026-12-06",
        "total_learners": 3,
        "active_learners": 1,
        "pending_reviews_count": 0,
        "avg_plan_completion_rate": None,
        "skill_band_averages": {"listening": None, "reading": 6.33, "writing": None, "speaking": None},
        "common_weaknesses": [],
        "learner_summaries": [
            {"learner_id": "learner_a1", "total_attempts": 1, "pending_count": 0, "plan_completion_rate": 0.5}
        ],
        "disclaimer": "d",
    }


def audit_log() -> dict[str, Any]:
    return {
        "log_id": "L1",
        "timestamp": "2026-12-08T10:00:00Z",
        "actor_id": "teacher_ha",
        "actor_role": "teacher",
        "action": "view_submission",
        "target_id": "A1",
        "old_value": None,
        "new_value": None,
    }


def bank_item() -> dict[str, Any]:
    return {
        "item_id": "PLC-R-LOW-01",
        "bank_partition": "placement",
        "skill": "reading",
        "question_type": "placement_cluster",
        "topic": "t",
        "target_band": 4.5,
        "difficulty": "low",
        "source": "self_written",
        "license": "CC0-1.0",
        "author": "Project Team",
        "created_at": "2026-12-05",
        "provenance": None,
    }


VALID: dict[type[BaseModel], Callable[[], dict[str, Any]]] = {
    s.BankItemMetadata: bank_item,
    s.PlacementResult: placement_result,
    s.WritingAssessment: writing_assessment,
    s.SpeakingSessionState: speaking_state,
    s.SpeakingAssessment: speaking_assessment,
    s.GeneratedPracticeSet: generated_set,
    s.ReadingListeningAttempt: rl_attempt,
    s.LearnerWeaknessItem: weakness,
    s.StudyPlan: study_plan,
    s.CouncilAssessment: council,
    s.WeeklyProgressReport: weekly_report,
    s.ClassWeeklyReport: class_report,
    s.AuditLogEntry: audit_log,
}


def mutate(data: dict[str, Any], path: str, value: Any) -> dict[str, Any]:
    """Return a deep copy with `path` (dot-separated, ints for list index) set; `DEL` removes it."""
    out = copy.deepcopy(data)
    keys = [int(k) if k.isdigit() else k for k in path.split(".")]
    node = out
    for k in keys[:-1]:
        node = node[k]
    if value == "DEL":
        del node[keys[-1]]
    else:
        node[keys[-1]] = value
    return out


# ---------------------------------------------------------------------------
# Valid samples for all 13 domain schemas
# ---------------------------------------------------------------------------


def test_thirteen_domain_schemas_exist() -> None:
    assert len(VALID) == 13


@pytest.mark.parametrize("model", list(VALID), ids=lambda m: m.__name__)
def test_valid_sample_passes(model: type[BaseModel]) -> None:
    model.model_validate(VALID[model]())


# ---------------------------------------------------------------------------
# Invalid / boundary cases: (model, path, bad value)
# ---------------------------------------------------------------------------

INVALID: list[tuple[type[BaseModel], str, Any]] = [
    # Band step & range
    (s.WritingAssessment, "overall_band", 6.3),
    (s.WritingAssessment, "overall_band", 9.5),
    (s.WritingAssessment, "overall_band", -0.5),
    (s.WritingAssessment, "criteria.0.band", 6.25),
    # BankItemMetadata
    (s.BankItemMetadata, "difficulty", None),  # placement requires difficulty
    (s.BankItemMetadata, "source", "copied"),
    (s.BankItemMetadata, "license", ""),
    (s.BankItemMetadata, "author", "DEL"),
    (s.BankItemMetadata, "bank_partition", "other"),
    (s.BankItemMetadata, "created_at", "yesterday"),
    # PlacementResult
    (s.PlacementResult, "skills", []),
    (s.PlacementResult, "skills.0.band_range", [5.0]),
    (s.PlacementResult, "skills.0.band_range", [5.0, 6.0, 7.0]),
    (s.PlacementResult, "skills.0.confidence", "very_high"),
    (s.PlacementResult, "skills.0.evidence", ""),
    (s.PlacementResult, "items_answered", 31),
    (s.PlacementResult, "items_answered", -1),
    (s.PlacementResult, "path", ["writing:mid"]),
    (s.PlacementResult, "path", ["reading:hard"]),
    (s.PlacementResult, "recommended_focus", []),
    (s.PlacementResult, "recommended_focus", ["writing", "writing"]),
    (s.PlacementResult, "recommended_focus", ["writing", "speaking", "reading", "listening"]),
    (s.PlacementResult, "overall_estimate", "DEL"),
    # WritingAssessment
    (s.WritingAssessment, "word_count", 0),
    (s.WritingAssessment, "task_type", "task3"),
    (s.WritingAssessment, "criteria.0.criterion", "Task Achievement"),  # wrong for task2
    (s.WritingAssessment, "criteria.1.criterion", "Lexical Resource"),  # duplicate
    (s.WritingAssessment, "criteria.0.evidence", []),
    (s.WritingAssessment, "criteria.0.evidence.0.start_char", -1),
    (s.WritingAssessment, "criteria.0.evidence.0.end_char", 0),
    (s.WritingAssessment, "criteria.0.evidence.0.quote", ""),
    (s.WritingAssessment, "criteria.0.descriptor_refs", []),
    (s.WritingAssessment, "criteria.0.comment", ""),
    (s.WritingAssessment, "corrections.0.category", "spelling"),
    (s.WritingAssessment, "flags", ["off_topic", "off_topic"]),
    (s.WritingAssessment, "flags", ["unknown"]),
    (s.WritingAssessment, "disclaimer", ""),
    # SpeakingSessionState
    (s.SpeakingSessionState, "examiner_turn_count", 19),
    (s.SpeakingSessionState, "elapsed_seconds", -1),
    (s.SpeakingSessionState, "part", "part4"),
    (s.SpeakingSessionState, "modality", "video"),
    (s.SpeakingSessionState, "transcript.0.part", "completed"),
    (s.SpeakingSessionState, "transcript.0.speaker", "system"),
    (s.SpeakingSessionState, "transcript.0.turn_type", "other"),
    # SpeakingAssessment
    (s.SpeakingAssessment, "overall_band", None),
    (s.SpeakingAssessment, "criteria.0.status", "skipped"),
    (s.SpeakingAssessment, "criteria.0.evidence.0.quote", ""),
    (s.SpeakingAssessment, "criteria.1.criterion", "Fluency and Coherence"),  # duplicate
    (s.SpeakingAssessment, "corrections", [{"original": "a", "suggestion": "b", "reason": "c", "category": "task"}]),
    (s.SpeakingAssessment, "flags", ["under_length"]),
    (s.SpeakingAssessment, "modality_limitation_note", ""),
    # GeneratedPracticeSet
    (s.GeneratedPracticeSet, "bank_partition", "placement"),
    (s.GeneratedPracticeSet, "source", "self_written"),
    (s.GeneratedPracticeSet, "target_band", 3.5),
    (s.GeneratedPracticeSet, "content.word_count", 599),  # reading < 600
    (s.GeneratedPracticeSet, "content.audio_path", "x.wav"),  # reading must be null
    (s.GeneratedPracticeSet, "question_type", "single_part"),
    (s.GeneratedPracticeSet, "content.questions.2.word_limit", None),  # completion
    (s.GeneratedPracticeSet, "content.questions.0.word_limit", 0),
    (s.GeneratedPracticeSet, "content.questions.0.options", [""]),
    (s.GeneratedPracticeSet, "answer_key.0.accepted_answers", []),
    (s.GeneratedPracticeSet, "answer_key.0.evidence_span", "DEL"),
    (s.GeneratedPracticeSet, "provenance.max_similarity_score", 0.91),
    (s.GeneratedPracticeSet, "provenance.validation_report.regeneration_attempts", 3),
    (s.GeneratedPracticeSet, "provenance.validation_report.layer1_rule_passed", False),
    (s.GeneratedPracticeSet, "provenance.validation_report.layer2_solver_agreement_rate", 0.79),
    (s.GeneratedPracticeSet, "provenance", "DEL"),
    # ReadingListeningAttempt
    (s.ReadingListeningAttempt, "band", 6.0),  # single item must be null
    (s.ReadingListeningAttempt, "total_questions", 0),
    (s.ReadingListeningAttempt, "accuracy_pct", 100.1),
    (s.ReadingListeningAttempt, "question_results", []),
    (s.ReadingListeningAttempt, "skill", "writing"),
    # LearnerWeaknessItem
    (s.LearnerWeaknessItem, "count", 0),
    (s.LearnerWeaknessItem, "status", "fixed"),
    (s.LearnerWeaknessItem, "evidence_list", []),
    (s.LearnerWeaknessItem, "evidence_list.0.quote", ""),
    (s.LearnerWeaknessItem, "evidence_list.0.recorded_at", "not-a-date"),
    (s.LearnerWeaknessItem, "weakness", ""),
    # StudyPlan
    (s.StudyPlan, "weekly_hours_limit", 0),
    (s.StudyPlan, "target_band", 3.5),
    (s.StudyPlan, "approval_status", "draft"),
    (s.StudyPlan, "priority_weakness_ids", ["a", "b", "c", "d"]),
    (s.StudyPlan, "weeks", []),
    (s.StudyPlan, "weeks.0.week_number", 5),
    (s.StudyPlan, "weeks.0.activities", []),
    (s.StudyPlan, "weeks.0.activities.0.duration_hours", 0),
    (s.StudyPlan, "weeks.0.activities.0.targeted_weakness_id", "DEL"),
    # CouncilAssessment
    (s.CouncilAssessment, "resolution_status", "tie"),
    (s.CouncilAssessment, "arbitration_metrics.overall_delta", -0.5),
    (s.CouncilAssessment, "moderator_decision.cited_examiner", "examiner_c"),
    (s.CouncilAssessment, "moderator_decision.cited_quotes", []),
    (s.CouncilAssessment, "final_criteria", [{"criterion": "Task Response", "band": 6.5}]),
    (s.CouncilAssessment, "escalation_reason", "DEL"),
    # WeeklyProgressReport
    (s.WeeklyProgressReport, "publication_status", "draft"),
    (s.WeeklyProgressReport, "summary_stats.plan_completion_rate", 1.1),
    (s.WeeklyProgressReport, "summary_stats.total_attempts", -1),
    (s.WeeklyProgressReport, "recorded_scores.0.band", None),
    (s.WeeklyProgressReport, "recorded_scores.0.score_source", "self"),
    (s.WeeklyProgressReport, "pending_attempt_ids", [""]),
    # ClassWeeklyReport
    (s.ClassWeeklyReport, "common_weaknesses", ["a"] * 6),
    (s.ClassWeeklyReport, "skill_band_averages.writing", 9.1),
    (s.ClassWeeklyReport, "skill_band_averages.speaking", "DEL"),
    (s.ClassWeeklyReport, "active_learners", -1),
    (s.ClassWeeklyReport, "learner_summaries.0.pending_count", -1),
    # AuditLogEntry
    (s.AuditLogEntry, "action", "delete_score"),
    (s.AuditLogEntry, "actor_role", "admin"),
    (s.AuditLogEntry, "old_value", "DEL"),
]


@pytest.mark.parametrize(
    ("model", "path", "value"),
    INVALID,
    ids=[f"{m.__name__}:{p}={v!r}"[:80] for m, p, v in INVALID],
)
def test_invalid_case_rejected(model: type[BaseModel], path: str, value: Any) -> None:
    with pytest.raises(ValidationError):
        model.model_validate(mutate(VALID[model](), path, value))


# ---------------------------------------------------------------------------
# Targeted semantic checks
# ---------------------------------------------------------------------------


def test_band_accepts_boundaries_and_half_steps() -> None:
    for value in (0.0, 0.5, 4.5, 9.0):
        s.WritingAssessment.model_validate(mutate(writing_assessment(), "overall_band", value))


def test_task1_requires_task_achievement() -> None:
    data = mutate(writing_assessment(), "task_type", "task1")
    with pytest.raises(ValidationError):
        s.WritingAssessment.model_validate(data)
    data = mutate(data, "criteria.0.criterion", "Task Achievement")
    s.WritingAssessment.model_validate(data)


def test_practice_item_may_omit_difficulty() -> None:
    data = mutate(bank_item(), "bank_partition", "practice")
    s.BankItemMetadata.model_validate(mutate(data, "difficulty", None))


def test_listening_generated_set_rules() -> None:
    s.GeneratedPracticeSet.model_validate(generated_set("listening"))
    with pytest.raises(ValidationError):  # listening needs audio
        s.GeneratedPracticeSet.model_validate(mutate(generated_set("listening"), "content.audio_path", None))
    with pytest.raises(ValidationError):  # listening word_count <= 700
        s.GeneratedPracticeSet.model_validate(mutate(generated_set("listening"), "content.word_count", 701))
    data = generated_set("listening")
    data["content"]["questions"].append(question(10))
    data["content"]["questions"].append(question(11))
    with pytest.raises(ValidationError):  # listening max 10 questions
        s.GeneratedPracticeSet.model_validate(data)


def test_reading_requires_three_question_types() -> None:
    data = generated_set("reading")
    data["content"]["questions"] = [question(i + 1) for i in range(9)]
    with pytest.raises(ValidationError):
        s.GeneratedPracticeSet.model_validate(data)


def test_generated_question_count_bounds() -> None:
    data = generated_set("reading")
    data["content"]["questions"] = data["content"]["questions"][:7]
    with pytest.raises(ValidationError):
        s.GeneratedPracticeSet.model_validate(data)


def test_completion_allow_number_defaults_false() -> None:
    q = s.GeneratedQuestion.model_validate(question(1, "short_answer"))
    assert q.allow_number is False
    assert s.GeneratedQuestion.model_validate(question(1)).allow_number is None


def test_full_test_requires_band_and_disclaimer() -> None:
    s.ReadingListeningAttempt.model_validate(rl_attempt("full_test"))
    with pytest.raises(ValidationError):
        s.ReadingListeningAttempt.model_validate(mutate(rl_attempt("full_test"), "band", None))
    with pytest.raises(ValidationError):
        s.ReadingListeningAttempt.model_validate(mutate(rl_attempt("full_test"), "disclaimer", None))


def test_council_allows_nulls_for_escalation() -> None:
    data = council()
    data.update(
        examiner_a=None,
        arbitration_metrics=None,
        resolution_status="escalated_to_teacher",
        moderator_decision=None,
        escalation_reason="examiner_failure",
        final_criteria=None,
        final_band=None,
    )
    s.CouncilAssessment.model_validate(data)


def test_class_averages_do_not_require_half_steps() -> None:
    report = s.ClassWeeklyReport.model_validate(class_report())
    assert report.skill_band_averages.reading == pytest.approx(6.33)


def test_study_plan_optional_reason_fields() -> None:
    plan = s.StudyPlan.model_validate(study_plan())
    assert plan.rejection_reason is None and plan.feasibility_warning is None


# ---------------------------------------------------------------------------
# Envelopes and API models
# ---------------------------------------------------------------------------


def test_tool_result_status_enum() -> None:
    s.ToolResult(status="ACCESS_DENIED", error_code="ACCESS_DENIED", message_vi="x")
    with pytest.raises(ValidationError):
        s.ToolResult(status="DENIED")


def test_escalation_blocks_approve_without_band() -> None:
    s.EscalationPayload(
        current_state={"overall_band": 6.0}, attempts_and_diagnostics={}, available_actions=["approve", "reject"]
    )
    with pytest.raises(ValidationError):
        s.EscalationPayload(
            current_state={"overall_band": None}, attempts_and_diagnostics={}, available_actions=["approve"]
        )


def test_api_error_codes() -> None:
    err = s.ApiErrorResponse(error_code="SCORING_FAILED", message_vi="x", details={"attempt_id": "A1"})
    assert err.details["attempt_id"] == "A1"
    assert s.ApiErrorResponse(error_code="NOT_FOUND", message_vi="x").details == {}
    with pytest.raises(ValidationError):
        s.ApiErrorResponse(error_code="TEAPOT", message_vi="x")


VALID_REQUESTS: list[tuple[type[BaseModel], dict[str, Any]]] = [
    (s.SelectAccountRequest, {"user_id": "learner_a1"}),
    (s.GoalsRequest, {"target_band": 7.0, "exam_date": "2027-01-30", "weekly_hours_limit": 6}),
    (s.SubmitStepRequest, {"confirmed": True, "answers": {"1": "A"}}),
    (s.ConfirmRequest, {"confirmed": True}),
    (s.GenerateItemRequest, {"skill": "listening", "topic": "energy", "target_band": 6.0}),
    (s.DraftAttemptRequest, {"item_id": "WT2-001", "elapsed_seconds": 30, "essay_text": "x"}),
    (s.SubmitAttemptRequest, {"item_id": "WT2-001", "confirmed": True, "elapsed_seconds": 30, "grading_mode": "council"}),
    (s.StartSpeakingRequest, {}),
    (s.SpeakingTurnRequest, {"message": "hi", "elapsed_seconds": 5}),
    (s.WeaknessPatchRequest, {"weakness": "x" * 200}),
    (s.PlanDecisionRequest, {"decision": "reject", "confirmed": True, "rejection_reason": "too long"}),
    (s.ActivityToggleRequest, {"completed": True}),
    (s.TeacherReviewRequest, {"decision": "approve", "confirmed": True}),
    (s.ChatRequest, {"message": "hello"}),
]


@pytest.mark.parametrize(("model", "data"), VALID_REQUESTS, ids=lambda x: getattr(x, "__name__", ""))
def test_valid_requests(model: type[BaseModel], data: dict[str, Any]) -> None:
    model.model_validate(data)


INVALID_REQUESTS: list[tuple[type[BaseModel], dict[str, Any]]] = [
    (s.ConfirmRequest, {"confirmed": False}),
    (s.ConfirmRequest, {}),
    (s.SubmitStepRequest, {"confirmed": False}),
    (s.SubmitAttemptRequest, {"item_id": "x", "confirmed": True, "elapsed_seconds": 1, "grading_mode": "fast"}),
    (s.SubmitAttemptRequest, {"item_id": "x", "elapsed_seconds": 1}),
    (s.DraftAttemptRequest, {"item_id": "x", "elapsed_seconds": -1}),
    (s.GoalsRequest, {"target_band": 7.0, "exam_date": "2027-01-30", "weekly_hours_limit": 0}),
    (s.GoalsRequest, {"target_band": 7.2, "exam_date": "2027-01-30", "weekly_hours_limit": 5}),
    (s.GenerateItemRequest, {"skill": "writing", "topic": "x", "target_band": 6.0}),
    (s.WeaknessPatchRequest, {"weakness": ""}),
    (s.WeaknessPatchRequest, {"weakness": "x" * 201}),
    (s.PlanDecisionRequest, {"decision": "maybe", "confirmed": True}),
    (s.TeacherReviewRequest, {"decision": "reject", "confirmed": True}),
    (s.TeacherReviewRequest, {"decision": "override", "confirmed": True, "reason": "  "}),
    (s.TeacherReviewRequest, {"decision": "override", "confirmed": True, "reason": "r"}),
    (s.TeacherReviewRequest,
     {"decision": "override", "confirmed": True, "reason": "r", "criteria_overrides": {"Lexical Resource": 6.3}}),
    (s.ChatRequest, {"message": ""}),
    (s.ChatRequest, {"message": "x", "role": "system"}),  # unknown key
]


@pytest.mark.parametrize(("model", "data"), INVALID_REQUESTS, ids=lambda x: getattr(x, "__name__", ""))
def test_invalid_requests(model: type[BaseModel], data: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        model.model_validate(data)


def test_override_with_reason_and_criteria_passes() -> None:
    s.TeacherReviewRequest(
        decision="override", confirmed=True, reason="r", criteria_overrides={"Lexical Resource": 6.5}
    )


def test_attempt_detail_accepts_redacted_assessment() -> None:
    redacted = {k: v for k, v in writing_assessment().items() if k != "overall_band"}
    detail = s.AttemptDetail(
        attempt_id="A1",
        learner_id="learner_a1",
        uc_type="uc02",
        skill="writing",
        item_id="WT2-001",
        status="pending_review",
        assessment=redacted,
    )
    assert detail.overall_band is None and "overall_band" not in detail.assessment
    assert "submission" not in s.AttemptSummary.model_fields


def test_shared_response_dtos() -> None:
    summary = {"attempt_id": "A1", "learner_id": "l", "uc_type": "uc04", "skill": "reading",
               "item_id": "RP-001", "status": "scored"}
    s.ReviewQueueResponse(pending_count=1, items=[summary])
    with pytest.raises(ValidationError):
        s.ReviewQueueResponse(pending_count=-1, items=[])
    with pytest.raises(ValidationError):
        s.AttemptSummary.model_validate({**summary, "status": "graded"})
    s.RunStatusResponse(run_id="r", uc_type="uc02", status="running",
                        steps=[{"step": "grade", "status": "ok", "latency_ms": 10}], termination_reason=None)
    s.SystemMetricsResponse(tokens_by_uc={"uc02": 100}, tool_failure_rate=0.0, avg_iterations_per_task=1.0,
                            avg_latency_ms_by_uc={"uc02": 50.0}, anomalous_termination_rate=0.0)
    with pytest.raises(ValidationError):
        s.SystemMetricsResponse(tokens_by_uc={}, tool_failure_rate=1.5, avg_iterations_per_task=1.0,
                                avg_latency_ms_by_uc={}, anomalous_termination_rate=0.0)
    item = s.BankItemDetail(item_id="RP-001", bank_partition="practice", skill="reading",
                            question_type="single_passage", topic="t", target_band=6.0, content={"text": "x"})
    assert "answer_key" not in s.BankItemDetail.model_fields and item.content == {"text": "x"}


# ---------------------------------------------------------------------------
# Hardened invariants & AttemptDetail escalation payload (T02 audit fixes)
# ---------------------------------------------------------------------------


def test_attempt_detail_carries_escalation_payload_and_review_fields() -> None:
    payload = s.EscalationPayload(
        current_state={"overall_band": 7.0, "status": "pending_review"},
        attempts_and_diagnostics={"pending_reasons": ["possible_plagiarism"]},
        available_actions=["approve", "override", "reject"],
    )
    detail = s.AttemptDetail(
        attempt_id="ATT-A1-WT2-003",
        learner_id="learner_a1",
        uc_type="uc02",
        skill="writing",
        item_id="WT2-003",
        status="pending_review",
        escalation_payload=payload,
        review_decision=None,
        reviewed_by=None,
        reviewed_at=None,
    )
    assert detail.escalation_payload is not None
    assert detail.escalation_payload.available_actions == ["approve", "override", "reject"]
    assert "escalation_payload" in s.AttemptDetail.model_fields


def test_whitespace_only_strings_rejected() -> None:
    with pytest.raises(ValidationError):
        s.ChatRequest(message="   ")
    with pytest.raises(ValidationError):
        s.WeaknessPatchRequest(weakness="   \t ")
    with pytest.raises(ValidationError):
        s.GenerateItemRequest(skill="reading", topic="   ", target_band=6.0)
    with pytest.raises(ValidationError):
        s.BankItemMetadata.model_validate(mutate(bank_item(), "license", "   "))


def test_writing_evidence_rejects_inverted_offsets() -> None:
    with pytest.raises(ValidationError):
        s.WritingEvidence(quote="abc", start_char=10, end_char=10)
    with pytest.raises(ValidationError):
        s.WritingEvidence(quote="abc", start_char=12, end_char=5)


def test_placement_invariants() -> None:
    dup_skills = placement_result()
    dup_skills["skills"][1]["skill"] = "listening"
    with pytest.raises(ValidationError):
        s.PlacementResult.model_validate(dup_skills)

    bad_range = placement_result()
    bad_range["skills"][0]["band_range"] = [7.0, 5.0]
    with pytest.raises(ValidationError):
        s.PlacementResult.model_validate(bad_range)

    unassessed_with_band = placement_result()
    unassessed_with_band["skills"][3]["assessed"] = False
    unassessed_with_band["overall_estimate"] = None
    with pytest.raises(ValidationError):
        s.PlacementResult.model_validate(unassessed_with_band)

    unassessed_with_overall = placement_result()
    unassessed_with_overall["skills"][3]["assessed"] = False
    unassessed_with_overall["skills"][3]["band_estimate"] = None
    unassessed_with_overall["skills"][3]["band_range"] = [0.0, 9.0]
    unassessed_with_overall["skills"][3]["confidence"] = "low"
    with pytest.raises(ValidationError):
        s.PlacementResult.model_validate(unassessed_with_overall)


def test_speaking_criterion_and_modality_invariants() -> None:
    bad_not_assessed = speaking_assessment()
    bad_not_assessed["criteria"][3]["band"] = 6.0
    with pytest.raises(ValidationError):
        s.SpeakingAssessment.model_validate(bad_not_assessed)

    bad_assessed = speaking_assessment()
    bad_assessed["criteria"][0]["band"] = None
    with pytest.raises(ValidationError):
        s.SpeakingAssessment.model_validate(bad_assessed)

    bad_text_pron = speaking_assessment()
    bad_text_pron["criteria"][3]["status"] = "assessed"
    bad_text_pron["criteria"][3]["band"] = 6.0
    with pytest.raises(ValidationError):
        s.SpeakingAssessment.model_validate(bad_text_pron)


def test_generated_practice_set_invariants() -> None:
    bad_multi = generated_set("reading")
    bad_multi["content"]["questions"][0]["question_type"] = "multiple_choice_multi"
    with pytest.raises(ValidationError):
        s.GeneratedPracticeSet.model_validate(bad_multi)

    bad_len = generated_set("listening")
    bad_len["answer_key"].append({"question_number": 10, "accepted_answers": ["A"], "evidence_span": None})
    with pytest.raises(ValidationError):
        s.GeneratedPracticeSet.model_validate(bad_len)

    bad_qnum = generated_set("reading")
    bad_qnum["answer_key"][-1]["question_number"] = 99
    with pytest.raises(ValidationError):
        s.GeneratedPracticeSet.model_validate(bad_qnum)


def test_rl_attempt_count_and_unique_questions() -> None:
    with pytest.raises(ValidationError):
        s.ReadingListeningAttempt.model_validate(mutate(rl_attempt(), "correct_count", 2))
    with pytest.raises(ValidationError):
        s.ReadingListeningAttempt.model_validate(mutate(rl_attempt(), "total_questions", 5))


def test_study_plan_dates_and_uniqueness() -> None:
    bad_dates = study_plan()
    bad_dates["weeks"][0]["start_date"] = "2026-12-20"
    bad_dates["weeks"][0]["end_date"] = "2026-12-10"
    with pytest.raises(ValidationError):
        s.StudyPlan.model_validate(bad_dates)

    dup_act = study_plan()
    dup_act["weeks"][0]["activities"].append(copy.deepcopy(dup_act["weeks"][0]["activities"][0]))
    with pytest.raises(ValidationError):
        s.StudyPlan.model_validate(dup_act)

    dup_pri = study_plan()
    dup_pri["priority_weakness_ids"] = ["W1", "W1"]
    with pytest.raises(ValidationError):
        s.StudyPlan.model_validate(dup_pri)


def test_council_final_criteria_invariants() -> None:
    dup_crit = council()
    dup_crit["final_criteria"][1]["criterion"] = "Task Response"
    with pytest.raises(ValidationError):
        s.CouncilAssessment.model_validate(dup_crit)

    wrong_task_crit = council()
    wrong_task_crit["final_criteria"][0]["criterion"] = "Task Achievement"  # examiners are task2
    with pytest.raises(ValidationError):
        s.CouncilAssessment.model_validate(wrong_task_crit)


def test_report_period_and_learner_count_invariants() -> None:
    bad_weekly = weekly_report()
    bad_weekly["period_start"] = "2026-12-10"
    bad_weekly["period_end"] = "2026-12-01"
    with pytest.raises(ValidationError):
        s.WeeklyProgressReport.model_validate(bad_weekly)

    bad_class_dates = class_report()
    bad_class_dates["period_start"] = "2026-12-10"
    bad_class_dates["period_end"] = "2026-12-01"
    with pytest.raises(ValidationError):
        s.ClassWeeklyReport.model_validate(bad_class_dates)

    bad_active = class_report()
    bad_active["active_learners"] = bad_active["total_learners"] + 1
    with pytest.raises(ValidationError):
        s.ClassWeeklyReport.model_validate(bad_active)
