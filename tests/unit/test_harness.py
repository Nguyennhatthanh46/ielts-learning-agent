"""Unit tests for T10a harness core: LoopDetector, RunTracer, BoundedSelfCorrection, SkillRegistry, ContextBuilder, AttemptService."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select

from backend import db, schemas
from backend.harness import (
    AttemptService,
    BoundedSelfCorrection,
    ContextBuilder,
    LoopDetector,
    RunTracer,
    SkillRegistry,
    compute_system_metrics,
    get_run_status,
)
from backend.llm import LLMTransportError, TokenUsage
from backend.security import get_actor_context

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def seeded_sf(tmp_path: Path):
    engine = db.create_db_engine(f"sqlite:///{tmp_path / 'ila.db'}")
    db.init_db(engine)
    sf = db.make_session_factory(engine)
    with db.session_scope(sf) as s:
        db.seed_database(s)
    yield sf
    engine.dispose()


def test_loop_detector_blocks_third_repeat_and_stall() -> None:
    ld = LoopDetector(window_size=6, max_repeats=2, max_stall=4)

    # Same tool + args allowed twice, blocked on the 3rd repeat
    assert ld.record_tool_call("bank_search", {"skill": "reading", "topic": "water"}) == (True, None)
    assert ld.record_tool_call("bank_search", {"topic": "water", "skill": "reading"}) == (True, None)
    ok3, reason3 = ld.record_tool_call("bank_search", {"skill": "reading", "topic": "water"})
    assert ok3 is False and reason3 == "loop_detected"

    # Stall detection triggers after 4 consecutive unchanged progress observations
    ld_stall = LoopDetector(window_size=6, max_repeats=2, max_stall=4)
    assert ld_stall.record_progress(0) == (True, None)  # initial baseline
    for _ in range(3):
        assert ld_stall.record_progress(0) == (True, None)
    ok_s, reason_s = ld_stall.record_progress(0)
    assert ok_s is False and reason_s == "stall_detected"


def test_run_tracer_ram_live_poll_and_single_sqlite_write_with_sanitization(seeded_sf) -> None:
    active_runs: dict = {}
    tracer = RunTracer(
        run_id="RUN-TEST-001",
        uc_type="uc02",
        actor_id="learner_a1",
        session_factory=seeded_sf,
        active_runs=active_runs,
    )
    tracer.add_step("preprocess", status="completed", latency_ms=5)
    tracer.record_tool_call(
        "check_plagiarism",
        {"essay_text": "My private essay text contact me at test@example.com"},
        status="SUCCESS",
        latency_ms=12,
    )
    tracer.record_llm_usage(TokenUsage(tokens_in=500, tokens_out=200, model_id="m", estimated_cost_usd=0.001))
    tracer.record_skill("writing-assessment")
    tracer.record_descriptor_refs(["writing_task2:TR:B6"])

    # While running: readable from RAM, ZERO rows written to SQLite yet
    live = get_run_status("RUN-TEST-001", session_factory=seeded_sf, active_runs=active_runs)
    assert live is not None and live.status == "running" and len(live.steps) == 1
    with db.session_scope(seeded_sf) as s:
        assert s.scalar(select(func.count(db.ExecutionTrace.run_id))) == 0

    # On finish: exactly 1 row written to SQLite, essay_text & email redacted
    tracer.finish(status="completed", termination_reason="completed")
    assert "RUN-TEST-001" not in active_runs
    with db.session_scope(seeded_sf) as s:
        rows = list(s.scalars(select(db.ExecutionTrace)))
        assert len(rows) == 1
        row = rows[0]
        assert row.tokens_in == 500 and row.tokens_out == 200
        assert "My private essay text" not in row.tool_calls_json
        assert "test@example.com" not in row.tool_calls_json
        metrics = compute_system_metrics(s)
        assert metrics.tokens_by_uc["uc02"] == 700
        assert metrics.tool_failure_rate == 0.0
        assert metrics.anomalous_termination_rate == 0.0

    # After finish: get_run_status falls back to SQLite seamlessly
    finished = get_run_status("RUN-TEST-001", session_factory=seeded_sf, active_runs=active_runs)
    assert finished is not None and finished.status == "completed"


def test_bounded_self_correction_retries_and_propagates_transport_error() -> None:
    bsc = BoundedSelfCorrection(max_retries=2)
    seen_errors: list[list[str]] = []

    def gen(prev_errors: list[str], attempt_idx: int) -> dict:
        seen_errors.append(list(prev_errors))
        return {"attempt": attempt_idx}

    def verify(val: dict) -> tuple[bool, list[str]]:
        if val["attempt"] < 2:
            return False, [f"bad_at_{val['attempt']}"]
        return True, []

    out = bsc.run(gen, verify)
    assert out.succeeded is True and out.retries_used == 2 and out.value == {"attempt": 2}
    assert seen_errors == [[], ["bad_at_0"], ["bad_at_1"]]

    # Exhausting max_retries stops cleanly
    out_fail = bsc.run(lambda errs, idx: idx, lambda v: (False, ["still_invalid"]))
    assert out_fail.succeeded is False and out_fail.retries_used == 2 and out_fail.termination_reason is not None

    # LLMTransportError must propagate immediately without self-correction retry
    calls = 0

    def broken_gen(errs: list[str], idx: int) -> dict:
        nonlocal calls
        calls += 1
        raise LLMTransportError("timeout")

    with pytest.raises(LLMTransportError):
        bsc.run(broken_gen, lambda v: (True, []))
    assert calls == 1


def test_skill_registry_progressive_disclosure_and_context_builder() -> None:
    reg = SkillRegistry(skills_dir=ROOT / "skills")
    meta = reg.get_metadata("writing-assessment")
    assert meta.name == "writing-assessment"
    assert "retrieve_descriptors" in meta.allowed_tools

    loaded = reg.load_skill("writing-assessment")
    assert "# Writing Assessment" in loaded.body
    assert "grading-rules.md" in loaded.references
    assert loaded.examples

    cb = ContextBuilder()
    prefix = cb.build_static_prefix(
        "System prompt",
        skill=loaded,
        descriptors=[{"descriptor_id": "writing_task2:TR:B6", "band": 6, "text": "Addresses all parts."}],
        vn_error_notes=[{"note_id": "VN_GRAM_004", "title": "Double conjunctions", "pattern_summary": "Although...but"}],
    )
    assert prefix.startswith("System prompt")
    assert "writing_task2:TR:B6" in prefix and "VN_GRAM_004" in prefix

    user_ctx = cb.build_user_content(
        "Write about cities.",
        untrusted_text="Line one.\r\nLine two.",
        include_sentence_index=True,
        reference_data_tables=[{"label": "Table 1", "csv": "year,val\n2020,10"}],
    )
    assert "<reference_data_tables>" in user_ctx
    assert "<sentence_index>" in user_ctx
    assert "<untrusted_input_" in user_ctx
    assert "Line one.\nLine two." in user_ctx


def test_attempt_service_pending_review_escalation_and_uc07_redaction(seeded_sf) -> None:
    svc = AttemptService()

    # Baseline for learner_a1 writing is ATT-A1-WT2-001 (5.5); jump to 7.0 -> delta 1.5 -> pending_review
    with db.session_scope(seeded_sf) as s:
        reasons = svc.evaluate_pending_review(
            s,
            learner_id="learner_a1",
            skill="writing",
            uc_type="uc02",
            new_band=7.0,
            flags=["possible_plagiarism"],
            exclude_attempt_id="ATT-NEW",
        )
        assert set(reasons) == {"possible_plagiarism", "score_jump"}

        # Deterministic short (<=20 words) Band 1.0 exempt from pending_review
        reasons_short = svc.evaluate_pending_review(
            s,
            learner_id="learner_a1",
            skill="writing",
            uc_type="uc02",
            new_band=1.0,
            flags=["under_length"],
            is_deterministic_short=True,
        )
        assert reasons_short == []

        # UC-07 escalation with band=None locks out "approve" in EscalationPayload
        council_assessment = {
            "attempt_id": "ATT-COUNCIL-1",
            "item_id": "WT2-001",
            "examiner_a": {
                "attempt_id": "ATT-COUNCIL-1",
                "item_id": "WT2-001",
                "task_type": "task2",
                "word_count": 260,
                "criteria": [
                    {
                        "criterion": c,
                        "band": 6.5,
                        "evidence": [{"quote": "Sample", "start_char": 0, "end_char": 6}],
                        "descriptor_refs": ["writing_task2:TR:B6"],
                        "comment": f"Comment A on {c}",
                    }
                    for c in (
                        "Task Response",
                        "Coherence and Cohesion",
                        "Lexical Resource",
                        "Grammatical Range and Accuracy",
                    )
                ],
                "overall_band": 6.5,
                "corrections": [
                    {"original": "a", "suggestion": "b", "reason": "r", "category": "grammar", "note_ref": None}
                ],
                "flags": ["off_topic"],
                "disclaimer": "d",
            },
            "examiner_b": None,
            "arbitration_metrics": {"overall_delta": 1.0, "max_criterion_delta": 1.5, "moderator_invoked": True},
            "resolution_status": "escalated_to_teacher",
            "moderator_decision": None,
            "escalation_reason": "off_topic_conflict",
            "final_criteria": None,
            "final_band": None,
            "disclaimer": "d",
        }
        attempt = db.Attempt(
            attempt_id="ATT-COUNCIL-1",
            learner_id="learner_a1",
            class_id="CLASS-A",
            uc_type="uc07",
            skill="writing",
            item_id="WT2-001",
            status="pending_review",
            score_source=None,
            overall_band=None,
            assessment_json=db.dumps_json(council_assessment),
            flags_json=db.dumps_json(["off_topic"]),
            pending_reasons_json=db.dumps_json(["escalated_to_teacher"]),
        )
        esc = svc.build_escalation_payload(attempt, diagnostics={"escalation_reason": "off_topic_conflict"})
        assert "approve" not in esc.available_actions
        assert esc.available_actions == ["override", "reject"]
        attempt.escalation_payload_json = db.dumps_json(esc.model_dump(mode="json"))

        learner_a1 = get_actor_context("learner_a1", s)
        teacher_ha = get_actor_context("teacher_ha", s)

        # Learner view: ALL band fields & arbitration_metrics stripped, comments & corrections preserved!
        redacted = svc.redact_attempt_for_actor(attempt, learner_a1)
        assert isinstance(redacted, schemas.AttemptDetail)
        assert redacted.overall_band is None
        assert redacted.escalation_payload is None
        assert redacted.assessment is not None
        assert "final_band" not in redacted.assessment
        assert "arbitration_metrics" not in redacted.assessment
        ex_a = redacted.assessment["examiner_a"]
        assert "overall_band" not in ex_a
        assert all("band" not in c for c in ex_a["criteria"])
        assert ex_a["criteria"][0]["comment"] == "Comment A on Task Response"
        assert len(ex_a["corrections"]) == 1

        # Teacher view: retains escalation_payload and unredacted assessment
        teacher_view = svc.redact_attempt_for_actor(attempt, teacher_ha)
        assert teacher_view.escalation_payload is not None
        assert teacher_view.assessment is not None
        assert teacher_view.assessment["arbitration_metrics"]["overall_delta"] == 1.0


def test_run_tracer_add_step_accepts_optional_metadata(seeded_sf) -> None:
    """RunTracer.add_step accepts optional metadata (used by UC-03/UC-04) and sanitizes forbidden keys."""
    active_runs: dict = {}
    tracer = RunTracer(
        run_id="RUN-META-001",
        uc_type="uc04",
        actor_id="learner_a1",
        session_factory=seeded_sf,
        active_runs=active_runs,
    )
    tracer.add_step(
        "uc04_grade_rl",
        status="completed",
        metadata={"item_id": "R001", "essay_text": "super secret essay text"},
    )
    live = tracer.get_status()
    assert len(live.steps) == 1
    assert live.steps[0].step == "uc04_grade_rl"
    row = tracer.finish(status="completed", termination_reason="completed")
    assert "super secret essay text" not in row.steps_json
