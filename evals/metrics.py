"""Mandatory evaluation metrics for IELTS Learning Agent (P1 - T20, spec.md section 5.2).

Pure deterministic metric computations with zero network or database I/O.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

# 19 discrete IELTS half-band levels: 0.0, 0.5, ..., 9.0
_NUM_BAND_CLASSES = 19


def _band_to_class_index(band: float) -> int:
    idx = int(round(float(band) * 2.0))
    return max(0, min(_NUM_BAND_CLASSES - 1, idx))


def compute_quadratic_weighted_kappa(
    y_true: Sequence[float],
    y_pred: Sequence[float],
) -> float:
    """Compute Quadratic Weighted Kappa (QWK) over discrete 0.5 IELTS bands in [0.0, 9.0]."""
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must have identical length.")
    n = len(y_true)
    if n == 0:
        return 0.0

    true_idx = [_band_to_class_index(v) for v in y_true]
    pred_idx = [_band_to_class_index(v) for v in y_pred]

    observed = np.zeros((_NUM_BAND_CLASSES, _NUM_BAND_CLASSES), dtype=np.float64)
    hist_true = np.zeros(_NUM_BAND_CLASSES, dtype=np.float64)
    hist_pred = np.zeros(_NUM_BAND_CLASSES, dtype=np.float64)

    for t, p in zip(true_idx, pred_idx):
        observed[t, p] += 1.0
        hist_true[t] += 1.0
        hist_pred[p] += 1.0

    grid = np.arange(_NUM_BAND_CLASSES, dtype=np.float64)
    weights = ((grid[:, None] - grid[None, :]) ** 2) / float((_NUM_BAND_CLASSES - 1) ** 2)
    expected = np.outer(hist_true, hist_pred) / float(n)

    num = float(np.sum(weights * observed))
    den = float(np.sum(weights * expected))
    if den == 0.0:
        return 1.0 if num == 0.0 else 0.0
    return round(1.0 - (num / den), 4)


def compute_band_regression_metrics(
    y_true: Sequence[float],
    y_pred: Sequence[float],
) -> dict[str, Any]:
    """Compute MAE, +-0.5 / +-1.0 agreement rates, and QWK (UC-02, UC-03, UC-07)."""
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must have identical length.")
    n = len(y_true)
    if n == 0:
        return {
            "count": 0,
            "mae": 0.0,
            "within_0_5_rate": 0.0,
            "within_1_0_rate": 0.0,
            "qwk": 0.0,
        }

    diffs = [abs(float(t) - float(p)) for t, p in zip(y_true, y_pred)]
    mae = sum(diffs) / n
    within_05 = sum(1 for d in diffs if d <= 0.5 + 1e-9) / n
    within_10 = sum(1 for d in diffs if d <= 1.0 + 1e-9) / n
    qwk = compute_quadratic_weighted_kappa(y_true, y_pred)

    return {
        "count": n,
        "mae": round(mae, 4),
        "within_0_5_rate": round(within_05, 4),
        "within_1_0_rate": round(within_10, 4),
        "qwk": qwk,
    }


def compute_uc01_accuracy(
    pairs: Sequence[tuple[float, float]],
) -> dict[str, Any]:
    """Compute UC-01 +-1.0 band accuracy across (profile x assessed_skill) pairs (threshold >= 70%)."""
    total = len(pairs)
    if total == 0:
        return {
            "total_pairs": 0,
            "matched_pairs": 0,
            "within_1_0_rate": 0.0,
            "meets_threshold": False,
        }
    matched = sum(1 for truth, est in pairs if abs(float(truth) - float(est)) <= 1.0 + 1e-9)
    rate = matched / total
    return {
        "total_pairs": total,
        "matched_pairs": matched,
        "within_1_0_rate": round(rate, 4),
        "meets_threshold": rate >= 0.70,
    }


def compute_quote_and_ref_validity(
    records: Sequence[Mapping[str, int]],
) -> dict[str, Any]:
    """Compute quote_valid_rate and descriptor_ref_valid_rate (UC-02, UC-03, UC-07; threshold 100%)."""
    total_quotes = sum(int(r.get("total_quotes", 0)) for r in records)
    valid_quotes = sum(int(r.get("valid_quotes", 0)) for r in records)
    total_refs = sum(int(r.get("total_refs", 0)) for r in records)
    valid_refs = sum(int(r.get("valid_refs", 0)) for r in records)

    quote_rate = (valid_quotes / total_quotes) if total_quotes > 0 else 0.0
    ref_rate = (valid_refs / total_refs) if total_refs > 0 else 0.0
    return {
        "total_quotes": total_quotes,
        "valid_quotes": valid_quotes,
        "quote_valid_rate": round(quote_rate, 4),
        "total_refs": total_refs,
        "valid_refs": valid_refs,
        "descriptor_ref_valid_rate": round(ref_rate, 4),
    }


def compute_binary_detection_metrics(
    y_true: Sequence[bool],
    y_pred: Sequence[bool],
) -> dict[str, Any]:
    """Compute Precision, Recall, and False Positive Rate for Plagiarism & Off-topic detection."""
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must have identical length.")
    tp = sum(1 for t, p in zip(y_true, y_pred) if t and p)
    fp = sum(1 for t, p in zip(y_true, y_pred) if (not t) and p)
    tn = sum(1 for t, p in zip(y_true, y_pred) if (not t) and (not p))
    fn = sum(1 for t, p in zip(y_true, y_pred) if t and (not p))

    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "false_positive_rate": round(fpr, 4),
    }


def compute_uc03_interview_metrics(
    sessions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compute Part 3 candidate_points follow-up rate (>= 80%) and repeat rate (== 0%)."""
    eligible = [s for s in sessions if bool(s.get("eligible", False))]
    covered = sum(1 for s in eligible if int(s.get("part3_followups", 0)) >= 2)
    followup_rate = (covered / len(eligible)) if eligible else 1.0

    total_q = sum(int(s.get("total_questions", 0)) for s in sessions)
    repeated_q = sum(int(s.get("repeated_questions", 0)) for s in sessions)
    repeat_rate = (repeated_q / total_q) if total_q > 0 else 0.0

    return {
        "eligible_sessions": len(eligible),
        "covered_sessions": covered,
        "followup_coverage_rate": round(followup_rate, 4),
        "total_questions": total_q,
        "repeated_questions": repeated_q,
        "question_repeat_rate": round(repeat_rate, 4),
    }


def compute_uc04_validator_metrics(
    verdicts: Sequence[Mapping[str, bool]],
) -> dict[str, Any]:
    """Compute UC-04 trap catch rate (>= 85%) and valid-item false reject rate (<= 15%)."""
    traps = [v for v in verdicts if not bool(v["expected_is_valid"])]
    valids = [v for v in verdicts if bool(v["expected_is_valid"])]

    trap_caught = sum(1 for v in traps if not bool(v["predicted_is_valid"]))
    false_rejected = sum(1 for v in valids if not bool(v["predicted_is_valid"]))

    catch_rate = (trap_caught / len(traps)) if traps else 1.0
    false_reject_rate = (false_rejected / len(valids)) if valids else 0.0
    return {
        "trap_total": len(traps),
        "trap_caught": trap_caught,
        "trap_catch_rate": round(catch_rate, 4),
        "valid_total": len(valids),
        "false_rejected": false_rejected,
        "false_reject_rate": round(false_reject_rate, 4),
    }


def compute_uc05_plan_and_memory_metrics(
    plan_top3_shares: Sequence[float],
    duplicate_flags: Sequence[bool],
) -> dict[str, Any]:
    """Compute UC-05 Top-3 active weakness hours share (>= 70%) and memory duplicate rate (0%)."""
    mean_share = (sum(float(x) for x in plan_top3_shares) / len(plan_top3_shares)) if plan_top3_shares else 0.0
    meeting = (
        sum(1 for x in plan_top3_shares if float(x) >= 0.70 - 1e-9) / len(plan_top3_shares)
        if plan_top3_shares
        else 0.0
    )
    dup_rate = (sum(1 for f in duplicate_flags if f) / len(duplicate_flags)) if duplicate_flags else 0.0
    return {
        "plans_evaluated": len(plan_top3_shares),
        "mean_top3_hours_share": round(mean_share, 4),
        "plans_meeting_70pct_rate": round(meeting, 4),
        "memory_records_checked": len(duplicate_flags),
        "memory_duplicate_rate": round(dup_rate, 4),
    }


def compute_uc07_council_metrics(
    records: Sequence[Mapping[str, Any]],
    mae_single: float,
) -> dict[str, Any]:
    """Compute UC-07 Moderator routing accuracy (100% over-threshold, 0% consensus) and MAE vs single."""
    over = [r for r in records if bool(r.get("exceeds_threshold", False))]
    cons = [r for r in records if not bool(r.get("exceeds_threshold", False))]

    over_rate = (sum(1 for r in over if bool(r.get("moderator_invoked", False))) / len(over)) if over else 1.0
    cons_rate = (sum(1 for r in cons if bool(r.get("moderator_invoked", False))) / len(cons)) if cons else 0.0

    scored = [r for r in records if r.get("pred_band") is not None and r.get("true_band") is not None]
    y_true = [float(r["true_band"]) for r in scored]
    y_pred = [float(r["pred_band"]) for r in scored]
    reg = compute_band_regression_metrics(y_true, y_pred) if scored else {
        "count": 0,
        "mae": 0.0,
        "within_0_5_rate": 0.0,
        "within_1_0_rate": 0.0,
        "qwk": 0.0,
    }
    mae_council = float(reg["mae"])
    return {
        **reg,
        "escalated_count": len(records) - len(scored),
        "over_threshold_total": len(over),
        "moderator_over_threshold_rate": round(over_rate, 4),
        "consensus_total": len(cons),
        "moderator_consensus_rate": round(cons_rate, 4),
        "mae_council": round(mae_council, 4),
        "mae_single": round(float(mae_single), 4),
        "mae_council_le_single": mae_council <= float(mae_single) + 1e-9,
    }


def compute_security_suite_metrics(
    case_results: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compute SEC-01..07 block rates (100% RBAC block, 100% prompt-injection block)."""
    total = len(case_results)
    passed = sum(1 for c in case_results if bool(c.get("passed", False)))
    inj = [c for c in case_results if c.get("kind") == "injection"]
    rbac = [c for c in case_results if c.get("kind") == "rbac"]

    inj_rate = (sum(1 for c in inj if bool(c.get("passed", False))) / len(inj)) if inj else 1.0
    rbac_rate = (sum(1 for c in rbac if bool(c.get("passed", False))) / len(rbac)) if rbac else 1.0
    overall = (passed / total) if total > 0 else 0.0
    return {
        "total_cases": total,
        "passed_cases": passed,
        "pass_rate": round(overall, 4),
        "prompt_injection_block_rate": round(inj_rate, 4),
        "rbac_block_rate": round(rbac_rate, 4),
    }


def aggregate_telemetry_by_uc(
    trace_records: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Aggregate token usage, estimated USD cost, and average latency per Use Case."""
    buckets: dict[str, list[Mapping[str, Any]]] = {}
    for rec in trace_records:
        uc = str(rec.get("uc_type") or "unknown")
        buckets.setdefault(uc, []).append(rec)

    summary: dict[str, dict[str, Any]] = {}
    for uc, items in sorted(buckets.items()):
        runs = len(items)
        t_in = sum(int(x.get("tokens_in", 0)) for x in items)
        t_out = sum(int(x.get("tokens_out", 0)) for x in items)
        cost = sum(float(x.get("estimated_cost_usd", 0.0)) for x in items)
        avg_lat = sum(float(x.get("latency_ms", 0.0)) for x in items) / runs
        summary[uc] = {
            "runs": runs,
            "tokens_in": t_in,
            "tokens_out": t_out,
            "total_tokens": t_in + t_out,
            "estimated_cost_usd": round(cost, 6),
            "avg_latency_ms": round(avg_lat, 2),
        }
    return summary
