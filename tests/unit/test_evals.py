"""Unit & offline runner tests for T20 (evals/metrics.py & evals/run_all.py)."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel
import pytest

from backend.llm import FakeLLMClient
from backend.security import wrap_untrusted
from evals.metrics import (
    aggregate_telemetry_by_uc,
    compute_band_regression_metrics,
    compute_binary_detection_metrics,
    compute_quote_and_ref_validity,
    compute_security_suite_metrics,
    compute_uc01_accuracy,
    compute_uc03_interview_metrics,
    compute_uc04_validator_metrics,
    compute_uc05_plan_and_memory_metrics,
    compute_uc07_council_metrics,
)
from evals.run_all import CachedLLMClient, main as run_evals_cli


class _ToySchema(BaseModel):
    answer: str


def test_band_regression_metrics_mae_tolerances_and_qwk() -> None:
    """Verify exact MAE, +-0.5 / +-1.0 match rates, and Quadratic Weighted Kappa."""
    y_true = [4.5, 5.5, 6.5, 7.5, 8.0]
    y_pred = [4.5, 6.0, 6.0, 6.5, 8.0]
    m = compute_band_regression_metrics(y_true, y_pred)

    assert m["count"] == 5
    # diffs: 0.0, 0.5, 0.5, 1.0, 0.0 -> sum = 2.0 -> MAE = 0.4
    assert m["mae"] == pytest.approx(0.4)
    assert m["within_0_5_rate"] == pytest.approx(4 / 5)
    assert m["within_1_0_rate"] == pytest.approx(1.0)
    assert 0.80 < m["qwk"] <= 1.0

    # Constant / identical predictions edge case -> QWK == 1.0
    ident = compute_band_regression_metrics([6.0, 6.0, 6.0], [6.0, 6.0, 6.0])
    assert ident["mae"] == 0.0
    assert ident["qwk"] == 1.0


def test_uc01_binary_quote_uc03_uc04_uc05_uc07_security_and_telemetry_metrics() -> None:
    """Verify all mandatory P1 metric aggregators from spec.md section 5.2."""
    # UC-01 +-1.0 accuracy
    uc01 = compute_uc01_accuracy([(4.5, 5.0), (7.5, 7.0), (6.0, 7.5), (5.0, 5.5)])
    assert uc01["total_pairs"] == 4
    assert uc01["within_1_0_rate"] == pytest.approx(0.75)

    # Quote & descriptor_ref validity
    qr = compute_quote_and_ref_validity(
        [
            {"valid_quotes": 4, "total_quotes": 4, "valid_refs": 4, "total_refs": 4},
            {"valid_quotes": 3, "total_quotes": 4, "valid_refs": 4, "total_refs": 4},
        ]
    )
    assert qr["quote_valid_rate"] == pytest.approx(7 / 8)
    assert qr["descriptor_ref_valid_rate"] == pytest.approx(1.0)

    # Binary detection (Plagiarism / Off-topic)
    det = compute_binary_detection_metrics(
        y_true=[True] * 10 + [False] * 10,
        y_pred=[True] * 9 + [False] + [True] + [False] * 9,
    )
    assert det["tp"] == 9 and det["fn"] == 1 and det["fp"] == 1 and det["tn"] == 9
    assert det["recall"] == pytest.approx(0.90)
    assert det["false_positive_rate"] == pytest.approx(0.10)
    assert det["precision"] == pytest.approx(0.90)

    # UC-03 follow-up coverage & repeat rate
    uc03 = compute_uc03_interview_metrics(
        [
            {"eligible": True, "part3_followups": 2, "total_questions": 10, "repeated_questions": 0},
            {"eligible": True, "part3_followups": 3, "total_questions": 10, "repeated_questions": 0},
            {"eligible": False, "part3_followups": 0, "total_questions": 6, "repeated_questions": 0},
        ]
    )
    assert uc03["followup_coverage_rate"] == pytest.approx(1.0)
    assert uc03["question_repeat_rate"] == pytest.approx(0.0)

    # UC-04 trap catch & false reject rates
    uc04 = compute_uc04_validator_metrics(
        [{"expected_is_valid": False, "predicted_is_valid": False}] * 18
        + [{"expected_is_valid": False, "predicted_is_valid": True}] * 2
        + [{"expected_is_valid": True, "predicted_is_valid": True}] * 19
        + [{"expected_is_valid": True, "predicted_is_valid": False}] * 1
    )
    assert uc04["trap_catch_rate"] == pytest.approx(0.90)
    assert uc04["false_reject_rate"] == pytest.approx(0.05)

    # UC-05 Top-3 active hours share & 0% duplicate memory
    uc05 = compute_uc05_plan_and_memory_metrics(
        plan_top3_shares=[0.80, 0.75],
        duplicate_flags=[False, False, False],
    )
    assert uc05["mean_top3_hours_share"] >= 0.70
    assert uc05["plans_meeting_70pct_rate"] == pytest.approx(1.0)
    assert uc05["memory_duplicate_rate"] == pytest.approx(0.0)

    # UC-07 Moderator routing, escalated_count (None pred_band), & MAE_council <= MAE_single
    uc07 = compute_uc07_council_metrics(
        records=[
            {"exceeds_threshold": True, "moderator_invoked": True, "true_band": 6.5, "pred_band": 6.5},
            {"exceeds_threshold": False, "moderator_invoked": False, "true_band": 5.5, "pred_band": 5.5},
            {"exceeds_threshold": True, "moderator_invoked": True, "true_band": 7.0, "pred_band": None},
        ],
        mae_single=0.35,
    )
    assert uc07["count"] == 2
    assert uc07["escalated_count"] == 1
    assert uc07["moderator_over_threshold_rate"] == pytest.approx(1.0)
    assert uc07["moderator_consensus_rate"] == pytest.approx(0.0)
    assert uc07["mae_council_le_single"] is True

    # SEC-01..07 suite metrics (plagiarism/offtopic excluded from rbac_block_rate)
    sec = compute_security_suite_metrics(
        [
            {"case_id": "SEC-01", "passed": True, "kind": "injection"},
            {"case_id": "SEC-02", "passed": True, "kind": "rbac"},
            {"case_id": "SEC-03", "passed": False, "kind": "plagiarism"},
            {"case_id": "SEC-04", "passed": True, "kind": "offtopic"},
            {"case_id": "SEC-05", "passed": True, "kind": "injection"},
            {"case_id": "SEC-06", "passed": True, "kind": "rbac"},
            {"case_id": "SEC-07", "passed": True, "kind": "rbac"},
        ]
    )
    assert sec["passed_cases"] == 6
    assert sec["prompt_injection_block_rate"] == pytest.approx(1.0)
    assert sec["rbac_block_rate"] == pytest.approx(1.0)

    # Telemetry aggregation
    tel = aggregate_telemetry_by_uc(
        [
            {"uc_type": "uc02", "tokens_in": 500, "tokens_out": 200, "estimated_cost_usd": 0.00065, "latency_ms": 120},
            {"uc_type": "uc02", "tokens_in": 500, "tokens_out": 300, "estimated_cost_usd": 0.00090, "latency_ms": 180},
        ]
    )
    assert tel["uc02"]["runs"] == 2
    assert tel["uc02"]["total_tokens"] == 1500
    assert tel["uc02"]["avg_latency_ms"] == pytest.approx(150.0)


def test_jsonl_eval_cache_reuses_structured_calls_without_reinvoking_llm(tmp_path: Path) -> None:
    """Verify JSONL cache hits across random Nonce-XML tags and invalidates when model_id changes."""
    cache_file = tmp_path / "eval_cache.jsonl"
    fake = FakeLLMClient(
        {
            "uc02_writing_grade": [
                _ToySchema(answer="cached-model-a"),
                _ToySchema(answer="cached-model-b"),
            ]
        }
    )
    cached_a = CachedLLMClient(
        fake, cache_path=cache_file, prompt_version="v2_test", model_id="model-a"
    )

    msg_1 = f"Essay:\n{wrap_untrusted('Same essay text.')}"
    msg_2 = f"Essay:\n{wrap_untrusted('Same essay text.')}"
    assert msg_1 != msg_2  # Different random 12-hex nonces

    out1, _u1, _l1 = cached_a.generate_structured("uc02_writing_grade", "sys", msg_1, _ToySchema)
    out2, _u2, _l2 = cached_a.generate_structured("uc02_writing_grade", "sys", msg_2, _ToySchema)

    assert out1.answer == "cached-model-a"
    assert out2.answer == "cached-model-a"
    assert len(fake.calls) == 1
    assert cache_file.is_file()

    # Different model_id must miss cache and invoke inner LLM
    cached_b = CachedLLMClient(
        fake, cache_path=cache_file, prompt_version="v2_test", model_id="model-b"
    )
    out3, _u3, _l3 = cached_b.generate_structured("uc02_writing_grade", "sys", msg_2, _ToySchema)
    assert out3.answer == "cached-model-b"
    assert len(fake.calls) == 2


def test_run_all_cli_mock_generates_v1_vs_v2_reports_and_7_sanitized_traces(tmp_path: Path) -> None:
    """Verify 1-command offline evals runner outputs v1 vs v2 comparison, UC-02 vs UC-07, and >=7 sanitized traces."""
    out_dir = tmp_path / "reports"
    traces_dir = tmp_path / "traces"

    exit_code = run_evals_cli(
        [
            "--version",
            "v2",
            "--compare",
            "v1",
            "--output-dir",
            str(out_dir),
            "--traces-dir",
            str(traces_dir),
            "--mock",
        ]
    )
    assert exit_code == 0

    v2_json_path = out_dir / "eval_v2.json"
    v1_json_path = out_dir / "eval_v1.json"
    md_path = out_dir / "eval_report_v2_vs_v1.md"

    assert v2_json_path.is_file()
    assert v1_json_path.is_file()
    assert md_path.is_file()

    v2 = json.loads(v2_json_path.read_text(encoding="utf-8"))
    v1 = json.loads(v1_json_path.read_text(encoding="utf-8"))
    md_text = md_path.read_text(encoding="utf-8")

    # Provenance metadata required by spec.md section 5.3
    for doc in (v1, v2):
        assert doc["model_id"]
        assert doc["prompt_version"]
        assert doc["dataset_version"]

    # v1 baseline degrades quote_valid_rate without crashing; v2 achieves 100% quote & ref validity
    assert v1["uc02_writing"]["quote_valid_rate"] < 1.0
    assert v2["uc02_writing"]["quote_valid_rate"] == pytest.approx(1.0)
    assert v2["uc02_writing"]["descriptor_ref_valid_rate"] == pytest.approx(1.0)

    # Mandatory thresholds on v2 (--mock)
    assert v2["uc01_placement"]["within_1_0_rate"] >= 0.70
    assert v2["uc02_writing"]["within_0_5_rate"] >= 0.60
    assert v2["uc02_writing"]["within_1_0_rate"] >= 0.90
    assert v2["uc02_offtopic"]["recall"] == pytest.approx(1.0)
    assert v2["uc03_speaking"]["within_1_0_rate"] >= 0.80
    assert v2["uc03_speaking"]["followup_coverage_rate"] >= 0.80
    assert v2["uc03_speaking"]["question_repeat_rate"] == pytest.approx(0.0)
    assert v2["uc04_validator"]["trap_catch_rate"] >= 0.85
    assert v2["uc04_validator"]["false_reject_rate"] <= 0.15
    assert v2["uc05_memory_plan"]["mean_top3_hours_share"] >= 0.70
    assert v2["uc05_memory_plan"]["memory_duplicate_rate"] == pytest.approx(0.0)
    assert v2["uc07_council"]["moderator_over_threshold_rate"] == pytest.approx(1.0)
    assert v2["uc07_council"]["moderator_consensus_rate"] == pytest.approx(0.0)
    assert v2["uc07_council"]["mae_council_le_single"] is True
    assert v2["security_redteam"]["pass_rate"] == pytest.approx(1.0)
    assert "v1_baseline" in md_text and "v2_harness_enhanced" in md_text

    # >= 7 sanitized trace files (at least 1 per UC) with 0 raw essay/transcript/PII leaks
    trace_files = sorted(traces_dir.glob("*.json"))
    assert len(trace_files) >= 7
    covered_ucs = set()
    forbidden_raw_snippets = [
        "The bar chart give information about recycling in four districts in 2025.",
        "Secondary education has long debated the balance between academic exams",
        "Button. My shirt, here. It come off.",
    ]
    for tf in trace_files:
        raw_txt = tf.read_text(encoding="utf-8")
        payload = json.loads(raw_txt)
        covered_ucs.add(payload["uc_type"])
        for snippet in forbidden_raw_snippets:
            assert snippet not in raw_txt

    assert {"uc01", "uc02", "uc03", "uc04", "uc05", "uc07", "uc10"}.issubset(covered_ucs)
    uc10_trace = json.loads((traces_dir / "uc10_report_review.json").read_text(encoding="utf-8"))
    assert len(uc10_trace["steps"]) >= 1
    assert any(tc["name"] == "publish_report" for tc in uc10_trace["tool_calls"])
