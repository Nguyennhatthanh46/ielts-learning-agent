"""Unit tests for T03 deterministic computations & verifiers (backend/deterministic.py)."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from backend import deterministic as det
from backend import schemas

ROOT = Path(__file__).resolve().parents[2]
PARITY_FIXTURE = ROOT / "tests" / "fixtures" / "text_parity.json"
RL_TRAP_DATASET = ROOT / "evals" / "datasets" / "rl_validator_trap" / "rl_validator_trap.jsonl"
BANK_R001 = ROOT / "data" / "bank" / "practice" / "reading" / "full_tests" / "R001.json"


# ---------------------------------------------------------------------------
# 1. Text canonicalization, word count & Unicode slicing (parity fixture)
# ---------------------------------------------------------------------------


def test_text_parity_canonicalize_cases() -> None:
    fixture = json.loads(PARITY_FIXTURE.read_text(encoding="utf-8"))
    for case in fixture["canonicalize_cases"]:
        assert det.canonicalize_text(case["input"]) == case["expected"], case["id"]


def test_text_parity_word_count_cases() -> None:
    fixture = json.loads(PARITY_FIXTURE.read_text(encoding="utf-8"))
    for case in fixture["word_count_cases"]:
        got = det.count_words(
            case["text"],
            speakers=case["speakers"],
            strip_speaker_prefixes=case["strip_speaker_prefixes"],
        )
        assert got == case["expected"], case["id"]


def test_text_parity_unicode_slicing() -> None:
    fixture = json.loads(PARITY_FIXTURE.read_text(encoding="utf-8"))
    for case in fixture["unicode_slice_cases"]:
        canon = det.canonicalize_text(case["text"])
        start, end = det.locate_and_verify_quote(canon, case["quote"])
        assert (start, end) == (case["start_char"], case["end_char"]), case["id"]
        assert canon[start:end] == case["quote"], case["id"]


def test_check_english_input_boundaries() -> None:
    ok, reason = det.check_english_input("This is a standard academic IELTS essay about public libraries.")
    assert ok is True and reason is None

    # Exact 85% ASCII letters (17 ASCII letters, 3 non-ASCII letters -> 17/20 = 0.85)
    ok_exact, _ = det.check_english_input("abcdefghijklmnopq ắằẳ")
    assert ok_exact is True

    # Below 85% (16/20 = 0.80)
    ok_low, reason_low = det.check_english_input("abcdefghijklmnop ắằẳặ")
    assert ok_low is False and reason_low is not None

    # Empty, punctuation-only, digits-only (0 Unicode letters)
    for bad in ("", "   \n ", "— !!! 😊", "12345 67890"):
        ok_bad, reason_bad = det.check_english_input(bad)
        assert ok_bad is False and reason_bad is not None


# ---------------------------------------------------------------------------
# 2. IELTS half-band rounding & compute_band (Decimal exact boundaries)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (0.0, 0.0),
        (6.0, 6.0),
        (6.249, 6.0),
        (6.25, 6.5),
        (6.5, 6.5),
        (6.749, 6.5),
        (6.75, 7.0),
        (8.75, 9.0),
        (Decimal("5.249999"), 5.0),
        (Decimal("5.250000"), 5.5),
        (Decimal("5.749999"), 5.5),
        (Decimal("5.750000"), 6.0),
    ],
)
def test_round_ielts_half_boundaries(raw: float | Decimal, expected: float) -> None:
    assert det.round_ielts_half(raw) == expected


def test_round_ielts_half_rejects_negative() -> None:
    with pytest.raises(ValueError):
        det.round_ielts_half(-0.1)


def test_compute_band_uses_exact_decimal_mean() -> None:
    # (6.0 + 6.0 + 6.0 + 7.0) / 4 = 6.25 -> 6.5
    assert det.compute_band([6.0, 6.0, 6.0, 7.0]) == 6.5
    # (6.0 + 6.5 + 7.0 + 7.5) / 4 = 6.75 -> 7.0
    assert det.compute_band([6.0, 6.5, 7.0, 7.5]) == 7.0
    # Speaking text modality: 3 criteria (6.0 + 6.5 + 6.5) / 3 = 6.333... -> 6.5
    assert det.compute_band([6.0, 6.5, 6.5]) == 6.5
    with pytest.raises(ValueError):
        det.compute_band([])


# ---------------------------------------------------------------------------
# 3. Reading & Listening 0..40 raw-to-band conversion
# ---------------------------------------------------------------------------


EXPECTED_READING = {
    0: 0.0, 1: 1.0, 2: 2.0, 3: 2.0, 4: 2.5, 5: 2.5, 6: 3.0, 7: 3.0,
    8: 3.5, 9: 3.5, 10: 4.0, 11: 4.0, 12: 4.0, 13: 4.5, 14: 4.5,
    15: 5.0, 16: 5.0, 17: 5.0, 18: 5.0, 19: 5.5, 20: 5.5, 21: 5.5, 22: 5.5,
    23: 6.0, 24: 6.0, 25: 6.0, 26: 6.0, 27: 6.5, 28: 6.5, 29: 6.5,
    30: 7.0, 31: 7.0, 32: 7.0, 33: 7.5, 34: 7.5, 35: 8.0, 36: 8.0,
    37: 8.5, 38: 8.5, 39: 9.0, 40: 9.0,
}

EXPECTED_LISTENING = {
    0: 0.0, 1: 1.0, 2: 2.0, 3: 2.0, 4: 2.5, 5: 2.5, 6: 3.0, 7: 3.0,
    8: 3.5, 9: 3.5, 10: 3.5, 11: 4.0, 12: 4.0, 13: 4.5, 14: 4.5, 15: 4.5,
    16: 5.0, 17: 5.0, 18: 5.5, 19: 5.5, 20: 5.5, 21: 5.5, 22: 5.5,
    23: 6.0, 24: 6.0, 25: 6.0, 26: 6.5, 27: 6.5, 28: 6.5, 29: 6.5,
    30: 7.0, 31: 7.0, 32: 7.5, 33: 7.5, 34: 7.5, 35: 8.0, 36: 8.0,
    37: 8.5, 38: 8.5, 39: 9.0, 40: 9.0,
}


def test_convert_rl_raw_to_band_full_0_to_40() -> None:
    for raw in range(41):
        assert det.convert_rl_raw_to_band("reading", raw) == EXPECTED_READING[raw]
        assert det.convert_rl_raw_to_band("listening", raw) == EXPECTED_LISTENING[raw]
    with pytest.raises(ValueError):
        det.convert_rl_raw_to_band("reading", -1)
    with pytest.raises(ValueError):
        det.convert_rl_raw_to_band("listening", 41)
    with pytest.raises(ValueError):
        det.convert_rl_raw_to_band("writing", 20)


# ---------------------------------------------------------------------------
# 4. Deterministic R/L grading (normalization, completion limits, unordered_group_id)
# ---------------------------------------------------------------------------


def test_grade_rl_answers_normalization_and_completion_rules() -> None:
    item = {
        "questions": [
            {"question_number": 1, "question_type": "sentence_completion", "word_limit": 2, "allow_number": False},
            {"question_number": 2, "question_type": "note_completion", "word_limit": 2, "allow_number": True},
            {"question_number": 3, "question_type": "short_answer", "word_limit": 1, "allow_number": False},
            {"question_number": 4, "question_type": "true_false_not_given"},
        ],
        "answer_key": [
            {"question_number": 1, "accepted_answers": ["well-known"], "evidence_span": "a well-known fact"},
            {"question_number": 2, "accepted_answers": ["1,500 years"], "evidence_span": "for 1,500 years"},
            {"question_number": 3, "accepted_answers": ["25%"], "evidence_span": "up 25%"},
            {"question_number": 4, "accepted_answers": ["NOT GIVEN"], "evidence_span": None},
        ],
    }
    answers = {
        1: '  "Well-known."  ',  # outer punctuation + case normalized -> matches
        2: " 1,500   years! ",   # internal spaces collapsed, allow_number=True -> matches
        3: "25%",                # contains digit while allow_number=False -> WRONG immediately
        4: "not  given.",        # normalized -> matches
    }
    results = det.grade_rl_answers(item, answers)
    assert [r.is_correct for r in results] == [True, True, False, True]

    # Exceeding word_limit even if listed in accepted_answers -> WRONG immediately
    item_over = {
        "questions": [{"question_number": 1, "question_type": "short_answer", "word_limit": 1, "allow_number": False}],
        "answer_key": [{"question_number": 1, "accepted_answers": ["two words"], "evidence_span": "two words"}],
    }
    res_over = det.grade_rl_answers(item_over, {1: "two words"})
    assert res_over[0].is_correct is False


def test_grade_rl_answers_unordered_group_prevents_duplicate_credit() -> None:
    item = {
        "questions": [
            {"question_number": 25, "question_type": "multiple_choice_multi"},
            {"question_number": 26, "question_type": "multiple_choice_multi"},
        ],
        "answer_key": [
            {"question_number": 25, "accepted_answers": ["B"], "evidence_span": "span B", "unordered_group_id": "P2-G3"},
            {"question_number": 26, "accepted_answers": ["D"], "evidence_span": "span D", "unordered_group_id": "P2-G3"},
        ],
    }
    # Reversed order (D, B) -> both correct, shared accepted_answers returned
    rev = det.grade_rl_answers(item, {"25": "d", "26": "B."})
    assert [r.is_correct for r in rev] == [True, True]
    assert rev[0].accepted_answers == ["B", "D"]
    assert rev[1].accepted_answers == ["B", "D"]

    # Duplicate fill (B, B) -> only first gets credit!
    dup = det.grade_rl_answers(item, {25: "B", 26: "B"})
    assert [r.is_correct for r in dup] == [True, False]

    # One valid + one wrong (D, A) -> True, False
    mix = det.grade_rl_answers(item, {25: "D", 26: "A"})
    assert [r.is_correct for r in mix] == [True, False]


def test_grade_rl_answers_supports_hierarchical_bank_item_r001() -> None:
    r001 = json.loads(BANK_R001.read_text(encoding="utf-8"))
    perfect = {entry["question_number"]: entry["accepted_answers"][0] for entry in r001["answer_key"]}
    # Swap Q25 & Q26 (unordered_group_id="P2-G3") and still get 40/40
    perfect[25], perfect[26] = perfect[26], perfect[25]
    results = det.grade_rl_answers(r001, perfect)
    assert len(results) == 40
    assert sum(r.is_correct for r in results) == 40


# ---------------------------------------------------------------------------
# 5. Sentence index & quote localization
# ---------------------------------------------------------------------------


def test_build_sentence_index_and_locate_quote_disambiguation() -> None:
    text = det.canonicalize_text("Cities grow fast. 😊\nCities grow fast when transit improves.")
    sents = det.build_sentence_index(text)
    assert len(sents) >= 2
    for s in sents:
        assert text[s["start_char"]:s["end_char"]] == s["text"]

    # Duplicate quote disambiguated by sentence_id
    s1, e1 = det.locate_and_verify_quote(text, "Cities grow fast", sentence_id=1)
    s2, e2 = det.locate_and_verify_quote(text, "Cities grow fast", sentence_id=2)
    assert s1 == 0 and s2 > s1
    assert text[s1:e1] == "Cities grow fast" and text[s2:e2] == "Cities grow fast"

    # Existing valid offsets kept as-is
    assert det.locate_and_verify_quote(text, "Cities grow fast", start_char=s2, end_char=e2) == (s2, e2)

    # Wrong offsets auto-corrected if quote exists verbatim
    assert det.locate_and_verify_quote(text, "transit improves", start_char=0, end_char=5)[0] > 20

    # Non-verbatim quote raises ValueError
    with pytest.raises(ValueError):
        det.locate_and_verify_quote(text, "non-existent phrase")


# ---------------------------------------------------------------------------
# 6. UC-01 Placement adaptive routing, Anchor-Shift & recommended_focus
# ---------------------------------------------------------------------------


def test_placement_routing_early_stop_and_hard_cap() -> None:
    # Stable mid (0.40 < r < 0.75 twice) -> stops early after cluster 2
    step1 = det.route_placement_cluster([("mid", 0.60)])
    assert step1["should_stop"] is False and step1["next_difficulty"] == "mid"

    step2 = det.route_placement_cluster([("mid", 0.60), ("mid", 0.60)])
    assert step2["should_stop"] is True and step2["next_difficulty"] is None

    # Boundary r=0.75 -> steps up to high, does NOT stop after cluster 2
    up1 = det.route_placement_cluster([("mid", 0.75)])
    assert up1["next_difficulty"] == "high"
    up2 = det.route_placement_cluster([("mid", 0.75), ("high", 0.80)])
    assert up2["should_stop"] is False and up2["next_difficulty"] == "high"
    up3 = det.route_placement_cluster([("mid", 0.75), ("high", 0.80), ("high", 0.80)])
    assert up3["should_stop"] is True and up3["next_difficulty"] is None

    # Boundary r=0.40 -> steps down to low and stays clamped at low
    dn1 = det.route_placement_cluster([("mid", 0.40)])
    assert dn1["next_difficulty"] == "low"
    dn2 = det.route_placement_cluster([("mid", 0.40), ("low", 0.20)])
    assert dn2["should_stop"] is False and dn2["next_difficulty"] == "low"


def test_placement_skill_result_confidence_priority_low_high_medium() -> None:
    # Low confidence: reversal mid -> high -> mid (±1.5)
    low = det.compute_placement_skill_result([("mid", 0.80), ("high", 0.40), ("mid", 0.60)])
    assert low["confidence"] == "low"
    assert low["band_range"] == [max(0.0, low["band_estimate"] - 1.5), min(9.0, low["band_estimate"] + 1.5)]

    # High confidence: same last 2 tiers & |s2 - s3| <= 0.75 (±0.5)
    high = det.compute_placement_skill_result([("mid", 0.80), ("high", 0.80), ("high", 0.60)])
    # s2 = 7.25 + 0.75 = 8.00, s3 = 7.25 + 0.25 = 7.50 -> diff=0.50 <= 0.75, mean=7.75 -> 8.0
    assert high["band_estimate"] == 8.0
    assert high["confidence"] == "high"
    assert high["band_range"] == [7.5, 8.5]

    # Medium confidence: same last 2 tiers but |s2 - s3| > 0.75 (±1.0)
    med = det.compute_placement_skill_result([("mid", 0.80), ("high", 1.00), ("high", 0.60)])
    # s2 = 8.50, s3 = 7.50 -> diff=1.00 > 0.75
    assert med["confidence"] == "medium"
    assert med["band_range"] == [7.0, 9.0]


def test_select_recommended_focus_tiebreak_order() -> None:
    # All 4 skills equal at 5.5 -> tie-break: writing > speaking > reading > listening, max 3
    all_equal = [
        {"skill": sk, "assessed": True, "band_estimate": 5.5}
        for sk in ("listening", "reading", "writing", "speaking")
    ]
    assert det.select_recommended_focus(all_equal) == ["writing", "speaking", "reading"]

    # Mixed bands with one unassessed -> within min + 0.5 only
    mixed = [
        {"skill": "reading", "assessed": True, "band_estimate": 7.0},
        {"skill": "listening", "assessed": True, "band_estimate": 5.5},
        {"skill": "writing", "assessed": True, "band_estimate": 5.0},
        {"skill": "speaking", "assessed": False, "band_estimate": None},
    ]
    assert det.select_recommended_focus(mixed) == ["writing", "listening"]


# ---------------------------------------------------------------------------
# 7. UC-04 Layer 1 validator (including real rl_validator_trap.jsonl)
# ---------------------------------------------------------------------------


def test_validate_generated_item_layer1_on_trap_dataset() -> None:
    lines = [json.loads(ln) for ln in RL_TRAP_DATASET.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) >= 6
    for case in lines:
        report = det.validate_generated_item_layer1(case)
        assert report["item_level_passed"] is True, f"{case['case_set_id']}: {report['item_level_errors']}"
        expected_l1 = {v["question_number"] for v in case["expected_verdicts"] if v["expected_caught_by"] == "layer1"}
        actual_l1 = set(report["failed_questions"].keys())
        assert actual_l1 == expected_l1, f"{case['case_set_id']}: expected L1={expected_l1}, got={actual_l1} ({report['failed_questions']})"


def test_validate_generated_item_layer1_item_level_rejections() -> None:
    short_draft = {
        "skill": "reading",
        "content": {
            "text": "Too short passage.",
            "questions": [
                {"question_number": i, "question_type": "multiple_choice", "options": ["A", "B"]}
                for i in range(1, 9)
            ],
        },
        "answer_key": [
            {"question_number": i, "accepted_answers": ["A"], "evidence_span": "Too short"}
            for i in range(1, 9)
        ],
    }
    rep = det.validate_generated_item_layer1(short_draft)
    assert rep["item_level_passed"] is False
    assert any("word_count" in e for e in rep["item_level_errors"])
    assert any("distinct question types" in e for e in rep["item_level_errors"])


# ---------------------------------------------------------------------------
# 8. UC-05 StudyPlan validator (short final week & 70% priority rule)
# ---------------------------------------------------------------------------


def test_validate_study_plan_short_final_week_and_70_percent_rule() -> None:
    # today=2026-12-06, exam_date=2026-12-17 -> study window 2026-12-07..2026-12-16 (10 days: 7d + 3d)
    # weekly_hours_limit=7.0 -> week 1 cap = 7.0, week 2 cap = round(7.0 * 3 / 7, 2) = 3.0
    plan = {
        "plan_id": "P1",
        "learner_id": "learner_a1",
        "target_band": 6.5,
        "exam_date": "2026-12-17",
        "weekly_hours_limit": 7.0,
        "approval_status": "pending_approval",
        "rejection_reason": None,
        "feasibility_warning": None,
        "priority_weakness_ids": ["WK-1"],
        "weeks": [
            {
                "week_number": 1,
                "start_date": "2026-12-07",
                "end_date": "2026-12-13",
                "activities": [
                    {"activity_id": "A1", "skill": "writing", "title": "Drill 1", "duration_hours": 5.0, "targeted_weakness_id": "WK-1", "completed": False},
                    {"activity_id": "A2", "skill": "reading", "title": "Mixed", "duration_hours": 2.0, "targeted_weakness_id": None, "completed": False},
                ],
            },
            {
                "week_number": 2,
                "start_date": "2026-12-14",
                "end_date": "2026-12-16",
                "activities": [
                    {"activity_id": "A3", "skill": "writing", "title": "Drill 2", "duration_hours": 2.0, "targeted_weakness_id": "WK-1", "completed": False},
                    {"activity_id": "A4", "skill": "speaking", "title": "Mock", "duration_hours": 1.0, "targeted_weakness_id": None, "completed": False},
                ],
            },
        ],
    }
    # Total = 10.0h, targeted = 7.0h (70.0% exact), week 2 = 3.0 <= 3.0 -> PASS
    ok, errs = det.validate_study_plan(plan, today=date(2026, 12, 6), priority_weakness_ids=["WK-1"])
    assert ok is True and errs == []

    # Exceed prorated final week cap (3.25 > 3.00) -> FAIL
    over_cap = json.loads(json.dumps(plan))
    over_cap["weeks"][1]["activities"][1]["duration_hours"] = 1.25
    ok_cap, errs_cap = det.validate_study_plan(over_cap, today=date(2026, 12, 6), priority_weakness_ids=["WK-1"])
    assert ok_cap is False and any("cap" in e for e in errs_cap)

    # Below 70% targeted ratio (6.5 / 10.0 = 65%) -> FAIL
    low_ratio = json.loads(json.dumps(plan))
    low_ratio["weeks"][0]["activities"][0]["duration_hours"] = 4.5
    low_ratio["weeks"][0]["activities"][1]["duration_hours"] = 2.5
    ok_ratio, errs_ratio = det.validate_study_plan(low_ratio, today=date(2026, 12, 6), priority_weakness_ids=["WK-1"])
    assert ok_ratio is False and any("70%" in e for e in errs_ratio)

    # Empty priorities -> 70% rule waived
    no_pri = json.loads(json.dumps(plan))
    no_pri["priority_weakness_ids"] = []
    for w in no_pri["weeks"]:
        for a in w["activities"]:
            a["targeted_weakness_id"] = None
    ok_waived, errs_waived = det.validate_study_plan(no_pri, today=date(2026, 12, 6), priority_weakness_ids=[])
    assert ok_waived is True and errs_waived == []


# ---------------------------------------------------------------------------
# 9. UC-07 Council metrics & UC-10 Report number verification
# ---------------------------------------------------------------------------


def _make_writing(bands: list[float], flags: list[str] | None = None) -> schemas.WritingAssessment:
    names = ["Task Response", "Coherence and Cohesion", "Lexical Resource", "Grammatical Range and Accuracy"]
    return schemas.WritingAssessment.model_validate(
        {
            "attempt_id": "A1",
            "item_id": "WT2-001",
            "task_type": "task2",
            "word_count": 260,
            "criteria": [
                {
                    "criterion": n,
                    "band": b,
                    "evidence": [{"quote": "Sample", "start_char": 0, "end_char": 6}],
                    "descriptor_refs": ["WT2-TR-6"],
                    "comment": "ok",
                }
                for n, b in zip(names, bands)
            ],
            "overall_band": det.compute_band(bands),
            "corrections": [],
            "flags": flags or [],
            "disclaimer": "d",
        }
    )


def test_compute_council_metrics_consensus_vs_moderator() -> None:
    # Consensus: overall_delta = 0.0 <= 0.5 and max_criterion_delta = 0.5 < 1.0
    a = _make_writing([6.0, 6.5, 6.0, 6.5])
    b = _make_writing([6.5, 6.0, 6.0, 6.5])
    m = det.compute_council_metrics(a, b)
    assert m["moderator_invoked"] is False
    assert m["overall_delta"] == 0.0
    assert m["max_criterion_delta"] == 0.5
    assert m["consensus_band"] == 6.5

    # Criterion delta == 1.0 triggers moderator even if overall_delta <= 0.5
    c = _make_writing([7.0, 6.0, 6.0, 6.0])
    d = _make_writing([6.0, 6.5, 6.5, 6.0])
    m2 = det.compute_council_metrics(c, d)
    assert m2["overall_delta"] <= 0.5
    assert m2["max_criterion_delta"] == 1.0
    assert m2["moderator_invoked"] is True
    assert m2["consensus_band"] is None

    # off_topic conflict triggers moderator even with identical bands
    e1 = _make_writing([5.0, 6.0, 6.0, 6.0], flags=["off_topic"])
    e2 = _make_writing([5.0, 6.0, 6.0, 6.0], flags=[])
    m3 = det.compute_council_metrics(e1, e2)
    assert m3["off_topic_conflict"] is True
    assert m3["moderator_invoked"] is True


def test_verify_report_numbers_exempts_fixed_labels() -> None:
    recs = [
        "Tiếp tục luyện Writing Task 1 và Task 2, duy trì Band 6.5 và nâng hoàn thành kế hoạch 75%.",
        "Ôn Speaking Part 1/2/3 sau khi đã hoàn thành 3 bài trong tuần.",
    ]
    ok, bad = det.verify_report_numbers(recs, allowed_numbers=[6.5, 0.75, 3])
    assert ok is True and bad == []

    # Fabricated band 8.5 not in allowed_numbers -> flagged!
    ok_bad, unverified = det.verify_report_numbers(
        ["Bạn đã đạt Band 8.5 ở Task 2."],
        allowed_numbers=[6.5, 3],
    )
    assert ok_bad is False and "8.5" in unverified
