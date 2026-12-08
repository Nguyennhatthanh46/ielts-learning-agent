"""Pure deterministic calculations and verifiers (P1 — T03).

Zero I/O, zero LLM calls. All floating-point-sensitive band math uses
decimal.Decimal per spec.md 2.3 and plan.md 3.1.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
from typing import Any

from pydantic import ValidationError

from backend.schemas import (
    COMPLETION_TYPES,
    Difficulty,
    PlacementSkillResult,
    QuestionResult,
    StudyPlan,
    WritingAssessment,
)

# ---------------------------------------------------------------------------
# Constants (spec.md 2.3, UC-01, UC-04, UC-05, UC-07, UC-10)
# ---------------------------------------------------------------------------

SELECTION_TYPES: frozenset[str] = frozenset(
    {
        "true_false_not_given",
        "yes_no_not_given",
        "multiple_choice",
        "multiple_choice_multi",
        "matching_headings",
        "matching_features",
        "matching_information",
        "matching_sentence_endings",
        "summary_completion_box",
    }
)

EDGE_PUNCTUATION: str = '.,;:!?"\'“”‘’()[]{}<>'

# Academic Reading 0..40 -> Band (spec.md 2.3.4)
READING_BAND_TABLE: tuple[float, ...] = (
    0.0,  # 0
    1.0,  # 1
    2.0, 2.0,  # 2-3
    2.5, 2.5,  # 4-5
    3.0, 3.0,  # 6-7
    3.5, 3.5,  # 8-9
    4.0, 4.0, 4.0,  # 10-12
    4.5, 4.5,  # 13-14
    5.0, 5.0, 5.0, 5.0,  # 15-18
    5.5, 5.5, 5.5, 5.5,  # 19-22
    6.0, 6.0, 6.0, 6.0,  # 23-26
    6.5, 6.5, 6.5,  # 27-29
    7.0, 7.0, 7.0,  # 30-32
    7.5, 7.5,  # 33-34
    8.0, 8.0,  # 35-36
    8.5, 8.5,  # 37-38
    9.0, 9.0,  # 39-40
)

# Listening 0..40 -> Band (spec.md 2.3.4)
LISTENING_BAND_TABLE: tuple[float, ...] = (
    0.0,  # 0
    1.0,  # 1
    2.0, 2.0,  # 2-3
    2.5, 2.5,  # 4-5
    3.0, 3.0,  # 6-7
    3.5, 3.5, 3.5,  # 8-10
    4.0, 4.0,  # 11-12
    4.5, 4.5, 4.5,  # 13-15
    5.0, 5.0,  # 16-17
    5.5, 5.5, 5.5, 5.5, 5.5,  # 18-22
    6.0, 6.0, 6.0,  # 23-25
    6.5, 6.5, 6.5, 6.5,  # 26-29
    7.0, 7.0,  # 30-31
    7.5, 7.5, 7.5,  # 32-34
    8.0, 8.0,  # 35-36
    8.5, 8.5,  # 37-38
    9.0, 9.0,  # 39-40
)

PLACEMENT_ANCHORS: dict[str, Decimal] = {
    "low": Decimal("4.50"),
    "mid": Decimal("5.75"),
    "high": Decimal("7.25"),
}
_DIFFICULTY_ORDER: tuple[Difficulty, ...] = ("low", "mid", "high")
FOCUS_TIEBREAK_ORDER: tuple[str, ...] = ("writing", "speaking", "reading", "listening")

_DEFAULT_SPEAKER_RE = re.compile(r"^[ \t]*Speaker\s+[12]\s*:\s*", re.IGNORECASE | re.MULTILINE)
_OPTION_PREFIX_RE = re.compile(r"^\s*([A-Za-z0-9]+)\s*[.):\-]\s+")
_FIXED_LABEL_RE = re.compile(
    r"\b(?:Task|Part|Passage|Section|Week|Tuần)\s+\d+(?:\s*[/\-–&,]\s*\d+)*\b",
    re.IGNORECASE,
)
_NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)(%)?(?![A-Za-z0-9_])")
_SENTENCE_SPLIT_RE = re.compile(r'(?<=[.!?])(?:["”’)\]]+)?(?=\s+|$)')


# ---------------------------------------------------------------------------
# 1. Text canonicalization, word count & English input gate
# ---------------------------------------------------------------------------


def canonicalize_text(text: str) -> str:
    """Normalize CRLF/CR line endings to LF without altering any other character."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _strip_listening_speaker_prefixes(
    text: str,
    speakers: Sequence[str] | None = None,
    *,
    strip_speaker_prefixes: bool = False,
) -> str:
    """Remove line-leading speaker labels (Speaker 1/2 or declared speakers)."""
    cleaned = canonicalize_text(text)
    if speakers:
        escaped = [re.escape(name.strip()) for name in speakers if name and name.strip()]
        patterns = [r"Speaker\s+[12]", *escaped]
        speaker_re = re.compile(rf"^[ \t]*(?:{'|'.join(patterns)})\s*:\s*", re.IGNORECASE | re.MULTILINE)
        return speaker_re.sub("", cleaned)
    if strip_speaker_prefixes:
        return _DEFAULT_SPEAKER_RE.sub("", cleaned)
    return cleaned


def count_words(
    text: str,
    speakers: Sequence[str] | None = None,
    *,
    strip_speaker_prefixes: bool = False,
) -> int:
    """Count words by whitespace splitting and keeping tokens with >= 1 alphanumeric char.

    Hyphenated words (well-known), contractions (don't), and formatted numbers
    (1,500, 25%, $4,500) each count as 1 word (spec.md 2.3.1).
    """
    cleaned = _strip_listening_speaker_prefixes(
        text, speakers=speakers, strip_speaker_prefixes=strip_speaker_prefixes
    )
    return sum(1 for token in cleaned.split() if any(ch.isalnum() for ch in token))


def check_english_input(text: str, *, min_ascii_ratio: float = 0.85) -> tuple[bool, str | None]:
    """Validate that input has words, Unicode letters, and >= 85% ASCII letters."""
    if count_words(text) == 0:
        return False, "Input text is empty or contains no words."
    unicode_letters = sum(1 for ch in text if ch.isalpha())
    if unicode_letters == 0:
        return False, "Input text contains no alphabetic characters."
    ascii_letters = sum(1 for ch in text if ("a" <= ch <= "z") or ("A" <= ch <= "Z"))
    ratio = Decimal(ascii_letters) / Decimal(unicode_letters)
    if ratio < Decimal(str(min_ascii_ratio)):
        return False, f"ASCII letter ratio {float(ratio):.2%} is below minimum {min_ascii_ratio:.0%}."
    return True, None


# ---------------------------------------------------------------------------
# 2. Exact Decimal IELTS half-band rounding & band average
# ---------------------------------------------------------------------------


def round_ielts_half(value: float | int | Decimal) -> float:
    """Round a non-negative score to the nearest 0.5 using official IELTS thresholds.

    f < 0.25 -> floor + 0.0; 0.25 <= f < 0.75 -> floor + 0.5; f >= 0.75 -> floor + 1.0.
    """
    x = value if isinstance(value, Decimal) else Decimal(str(value))
    if x < Decimal("0"):
        raise ValueError("Band score must be non-negative.")
    floor_val = int(x.to_integral_value(rounding=ROUND_FLOOR))
    frac = x - Decimal(floor_val)
    if frac < Decimal("0.25"):
        return float(floor_val)
    if frac < Decimal("0.75"):
        return float(floor_val) + 0.5
    return float(floor_val + 1)


def compute_band(scores: Sequence[float | int | Decimal]) -> float:
    """Compute exact Decimal mean of criterion/skill scores and round to IELTS 0.5 step."""
    if not scores:
        raise ValueError("scores must be non-empty.")
    dec_scores = [s if isinstance(s, Decimal) else Decimal(str(s)) for s in scores]
    mean = sum(dec_scores, Decimal("0")) / Decimal(len(dec_scores))
    return round_ielts_half(mean)


# ---------------------------------------------------------------------------
# 3. Reading / Listening raw-to-band & deterministic answer grading
# ---------------------------------------------------------------------------


def convert_rl_raw_to_band(skill: str, correct_count: int) -> float:
    """Convert raw 0..40 Reading or Listening correct count to IELTS band."""
    if not isinstance(correct_count, int) or not 0 <= correct_count <= 40:
        raise ValueError("correct_count must be an integer between 0 and 40.")
    if skill == "reading":
        return READING_BAND_TABLE[correct_count]
    if skill == "listening":
        return LISTENING_BAND_TABLE[correct_count]
    raise ValueError(f"Unsupported R/L skill: {skill!r}")


def normalize_rl_answer(answer: str | None) -> str:
    """Normalize learner/key answer per spec.md 2.3.3.

    Lowercases, collapses internal whitespace, and strips outer edge punctuation
    while preserving internal hyphens, apostrophes, and number commas.
    """
    if answer is None:
        return ""
    s = re.sub(r"\s+", " ", answer.lower()).strip()
    while s:
        stripped = s.strip(EDGE_PUNCTUATION).strip()
        if stripped == s:
            break
        s = stripped
    return s


def _extract_flat_questions(normalized_item: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Extract question dicts from flat or hierarchical bank item with group inheritance."""
    if "questions" in normalized_item and isinstance(normalized_item["questions"], list):
        return [dict(q) for q in normalized_item["questions"]]

    content = normalized_item.get("content") or {}
    if isinstance(content.get("questions"), list):
        return [dict(q) for q in content["questions"]]

    sections = content.get("passages") or content.get("parts") or []
    flat: list[dict[str, Any]] = []
    for sec in sections:
        for grp in sec.get("question_groups") or []:
            grp_type = grp.get("question_type")
            grp_wl = grp.get("word_limit")
            grp_allow_num = grp.get("allow_number")
            grp_opts = grp.get("shared_options")
            grp_instr = grp.get("instruction")
            for q in grp.get("questions") or []:
                merged = dict(q)
                if merged.get("question_type") is None:
                    merged["question_type"] = grp_type
                if merged.get("word_limit") is None:
                    merged["word_limit"] = grp_wl
                if merged.get("allow_number") is None:
                    merged["allow_number"] = grp_allow_num
                if merged.get("options") is None and grp_opts is not None:
                    merged["options"] = grp_opts
                if merged.get("instruction") is None and grp_instr is not None:
                    merged["instruction"] = grp_instr
                if merged.get("allow_number") is None:
                    merged["allow_number"] = False
                flat.append(merged)
    return flat


def _lookup_learner_answer(learner_answers: Mapping[int | str, str | None], qnum: int) -> str | None:
    if qnum in learner_answers:
        return learner_answers[qnum]
    s_key = str(qnum)
    if s_key in learner_answers:
        return learner_answers[s_key]
    return None


def grade_rl_answers(
    normalized_item: Mapping[str, Any],
    learner_answers: Mapping[int | str, str | None],
) -> list[QuestionResult]:
    """Deterministically grade Reading/Listening answers per spec.md 2.3.3."""
    questions = _extract_flat_questions(normalized_item)
    answer_key_list = normalized_item.get("answer_key") or []
    q_by_num = {int(q["question_number"]): q for q in questions}
    k_by_num = {int(k["question_number"]): k for k in answer_key_list}

    ordered_nums = sorted(k_by_num.keys())

    # Identify unordered_group_id clusters (multiple_choice_multi)
    unordered_groups: dict[str, list[int]] = {}
    for qnum in ordered_nums:
        key_entry = k_by_num[qnum]
        q_entry = q_by_num.get(qnum, {})
        gid = key_entry.get("unordered_group_id") or q_entry.get("unordered_group_id")
        if gid:
            unordered_groups.setdefault(str(gid), []).append(qnum)

    # Pre-evaluate unordered groups using seen + remaining sets in ascending question order
    unordered_results: dict[int, tuple[bool, list[str]]] = {}
    for gid, qnums in unordered_groups.items():
        combined_display: list[str] = []
        seen_display_norm: set[str] = set()
        remaining: set[str] = set()
        for qn in qnums:
            for ans in k_by_num[qn].get("accepted_answers") or []:
                norm = normalize_rl_answer(ans)
                if norm:
                    remaining.add(norm)
                    if norm not in seen_display_norm:
                        seen_display_norm.add(norm)
                        combined_display.append(ans)
        seen: set[str] = set()
        for qn in sorted(qnums):
            norm_learner = normalize_rl_answer(_lookup_learner_answer(learner_answers, qn))
            is_ok = bool(norm_learner) and (norm_learner not in seen) and (norm_learner in remaining)
            if is_ok:
                seen.add(norm_learner)
                remaining.remove(norm_learner)
            unordered_results[qn] = (is_ok, list(combined_display))

    results: list[QuestionResult] = []
    for qnum in ordered_nums:
        q_entry = q_by_num.get(qnum, {})
        key_entry = k_by_num[qnum]
        qtype = str(q_entry.get("question_type") or key_entry.get("question_type") or "unknown")
        raw_ans = _lookup_learner_answer(learner_answers, qnum)
        norm_ans = normalize_rl_answer(raw_ans)
        accepted = list(key_entry.get("accepted_answers") or [])

        if qnum in unordered_results:
            is_correct, display_accepted = unordered_results[qnum]
        elif qtype in COMPLETION_TYPES:
            word_limit = q_entry.get("word_limit")
            if word_limit is None or int(word_limit) < 1:
                raise ValueError(f"Completion question {qnum} requires word_limit >= 1.")
            allow_number = bool(q_entry.get("allow_number") or False)
            if not norm_ans:
                is_correct = False
            elif count_words(norm_ans) > int(word_limit):
                is_correct = False
            elif not allow_number and any(ch.isdigit() for ch in norm_ans):
                is_correct = False
            else:
                accepted_norms = {normalize_rl_answer(a) for a in accepted}
                is_correct = norm_ans in accepted_norms
            display_accepted = accepted
        else:
            accepted_norms = {normalize_rl_answer(a) for a in accepted}
            is_correct = bool(norm_ans) and (norm_ans in accepted_norms)
            display_accepted = accepted

        results.append(
            QuestionResult(
                question_number=qnum,
                question_type=qtype,
                learner_answer=raw_ans,
                is_correct=is_correct,
                accepted_answers=display_accepted,
                evidence_span=key_entry.get("evidence_span"),
                explanation=key_entry.get("explanation"),
            )
        )
    return results


# ---------------------------------------------------------------------------
# 4. Sentence indexing & Unicode code-point quote localization
# ---------------------------------------------------------------------------


def build_sentence_index(canonical_text: str) -> list[dict[str, Any]]:
    """Split canonical_text into 1-based sentences with exact Unicode code-point spans."""
    text = canonicalize_text(canonical_text)
    sentences: list[dict[str, Any]] = []
    pos = 0
    length = len(text)
    sid = 1

    # Split paragraph by paragraph first so paragraph breaks always start new sentences
    while pos < length:
        nl = text.find("\n", pos)
        para_end = length if nl == -1 else nl
        para = text[pos:para_end]
        if para.strip():
            # Split inside paragraph on sentence-ending punctuation followed by whitespace
            cursor = 0
            for match in _SENTENCE_SPLIT_RE.finditer(para):
                end_in_para = match.end()
                segment = para[cursor:end_in_para]
                stripped_left = len(segment) - len(segment.lstrip())
                stripped_right = len(segment) - len(segment.rstrip())
                seg_start = pos + cursor + stripped_left
                seg_end = pos + end_in_para - stripped_right
                if seg_start < seg_end and any(ch.isalnum() for ch in text[seg_start:seg_end]):
                    sentences.append(
                        {
                            "sentence_id": sid,
                            "start_char": seg_start,
                            "end_char": seg_end,
                            "text": text[seg_start:seg_end],
                        }
                    )
                    sid += 1
                cursor = end_in_para
            if cursor < len(para):
                tail = para[cursor:]
                if tail.strip():
                    stripped_left = len(tail) - len(tail.lstrip())
                    stripped_right = len(tail) - len(tail.rstrip())
                    seg_start = pos + cursor + stripped_left
                    seg_end = para_end - stripped_right
                    if seg_start < seg_end and any(ch.isalnum() for ch in text[seg_start:seg_end]):
                        sentences.append(
                            {
                                "sentence_id": sid,
                                "start_char": seg_start,
                                "end_char": seg_end,
                                "text": text[seg_start:seg_end],
                            }
                        )
                        sid += 1
        pos = length if nl == -1 else nl + 1

    return sentences


def locate_and_verify_quote(
    canonical_text: str,
    quote: str,
    start_char: int | None = None,
    end_char: int | None = None,
    sentence_id: int | None = None,
) -> tuple[int, int]:
    """Verify or deterministically locate a verbatim quote in Unicode code-point offsets."""
    if not quote:
        raise ValueError("quote must be non-empty.")

    # Fast path: caller provided valid exact offsets
    if (
        start_char is not None
        and end_char is not None
        and 0 <= start_char < end_char <= len(canonical_text)
        and canonical_text[start_char:end_char] == quote
    ):
        return start_char, end_char

    # Collect all verbatim occurrences
    positions: list[int] = []
    search_from = 0
    while True:
        idx = canonical_text.find(quote, search_from)
        if idx == -1:
            break
        positions.append(idx)
        search_from = idx + 1

    if not positions:
        raise ValueError("quote not found verbatim in canonical_text.")
    if len(positions) == 1:
        p = positions[0]
        return p, p + len(quote)

    # Disambiguate multiple occurrences via sentence_id first
    if sentence_id is not None:
        for sent in build_sentence_index(canonical_text):
            if sent["sentence_id"] == sentence_id:
                for p in positions:
                    if sent["start_char"] <= p and (p + len(quote)) <= sent["end_char"]:
                        return p, p + len(quote)
                break

    # Next disambiguate by proximity to hinted start_char
    if start_char is not None:
        p = min(positions, key=lambda cand: abs(cand - start_char))
        return p, p + len(quote)

    p = positions[0]
    return p, p + len(quote)


# ---------------------------------------------------------------------------
# 5. UC-01 Adaptive placement routing, Anchor-Shift & recommended_focus
# ---------------------------------------------------------------------------


def _unpack_cluster(entry: tuple[str, float] | Mapping[str, Any]) -> tuple[str, Decimal]:
    if isinstance(entry, Mapping):
        diff = str(entry["difficulty"])
        acc = entry["accuracy"]
    else:
        diff, acc = str(entry[0]), entry[1]
    if diff not in PLACEMENT_ANCHORS:
        raise ValueError(f"Invalid placement difficulty: {diff!r}")
    acc_dec = acc if isinstance(acc, Decimal) else Decimal(str(acc))
    if not Decimal("0") <= acc_dec <= Decimal("1"):
        raise ValueError(f"Cluster accuracy must be in [0, 1], got {acc}")
    return diff, acc_dec


def _step_difficulty(current: str, accuracy: Decimal) -> Difficulty:
    idx = _DIFFICULTY_ORDER.index(current)  # type: ignore[arg-type]
    if accuracy >= Decimal("0.75"):
        return _DIFFICULTY_ORDER[min(idx + 1, 2)]
    if accuracy <= Decimal("0.40"):
        return _DIFFICULTY_ORDER[max(idx - 1, 0)]
    return _DIFFICULTY_ORDER[idx]


def compute_cluster_score(difficulty: str, accuracy: float | Decimal) -> Decimal:
    """Compute Anchor-Shift cluster score s_k = C(diff_k) + 2.5 * (r_k - 0.5)."""
    diff, acc_dec = _unpack_cluster((difficulty, float(accuracy)))
    return PLACEMENT_ANCHORS[diff] + Decimal("2.5") * (acc_dec - Decimal("0.5"))


def route_placement_cluster(
    history: Sequence[tuple[str, float] | Mapping[str, Any]],
) -> dict[str, Any]:
    """Determine next placement cluster difficulty and stopping condition (spec.md UC-01)."""
    if not history:
        return {"should_stop": False, "next_difficulty": "mid", "cluster_scores": []}

    parsed = [_unpack_cluster(h) for h in history]
    scores = [PLACEMENT_ANCHORS[d] + Decimal("2.5") * (r - Decimal("0.5")) for d, r in parsed]

    if len(parsed) >= 3:
        return {
            "should_stop": True,
            "next_difficulty": None,
            "cluster_scores": [float(s) for s in scores],
        }

    if len(parsed) == 2:
        (d1, r1), (d2, r2) = parsed
        stable_mid = (
            d1 == "mid"
            and d2 == "mid"
            and Decimal("0.40") < r1 < Decimal("0.75")
            and Decimal("0.40") < r2 < Decimal("0.75")
        )
        if stable_mid:
            return {
                "should_stop": True,
                "next_difficulty": None,
                "cluster_scores": [float(s) for s in scores],
            }

    last_diff, last_acc = parsed[-1]
    return {
        "should_stop": False,
        "next_difficulty": _step_difficulty(last_diff, last_acc),
        "cluster_scores": [float(s) for s in scores],
    }


def compute_placement_skill_result(
    history: Sequence[tuple[str, float] | Mapping[str, Any]],
) -> dict[str, Any]:
    """Compute final UC-01 band_estimate, confidence (low->high->medium), and band_range."""
    if len(history) not in (2, 3):
        raise ValueError("Placement skill estimation requires 2 or 3 completed clusters.")

    parsed = [_unpack_cluster(h) for h in history]
    diffs = [d for d, _ in parsed]
    scores = [PLACEMENT_ANCHORS[d] + Decimal("2.5") * (r - Decimal("0.5")) for d, r in parsed]

    raw_est = (scores[-2] + scores[-1]) / Decimal("2")
    clamped = min(Decimal("9.0"), max(Decimal("0.0"), raw_est))
    band_estimate = round_ielts_half(clamped)

    # Priority order: low -> high -> medium (spec.md UC-01)
    is_reversal = len(diffs) == 3 and tuple(diffs) in (("mid", "high", "mid"), ("mid", "low", "mid"))
    if is_reversal:
        confidence = "low"
        margin = 1.5
    elif diffs[-2] == diffs[-1] and abs(scores[-2] - scores[-1]) <= Decimal("0.75"):
        confidence = "high"
        margin = 0.5
    else:
        confidence = "medium"
        margin = 1.0

    low_bound = max(0.0, band_estimate - margin)
    high_bound = min(9.0, band_estimate + margin)
    return {
        "band_estimate": band_estimate,
        "confidence": confidence,
        "band_range": [low_bound, high_bound],
        "cluster_scores": [float(s) for s in scores],
    }


def select_recommended_focus(
    skill_results: Sequence[PlacementSkillResult | Mapping[str, Any]],
) -> list[str]:
    """Select up to 3 weakest assessed skills within min_band + 0.5.

    Tie-break order: writing > speaking > reading > listening (spec.md UC-01).
    """
    assessed: list[tuple[str, float]] = []
    for item in skill_results:
        if isinstance(item, PlacementSkillResult):
            if item.assessed and item.band_estimate is not None:
                assessed.append((item.skill, item.band_estimate))
        else:
            if item.get("assessed") and item.get("band_estimate") is not None:
                assessed.append((str(item["skill"]), float(item["band_estimate"])))

    if not assessed:
        return []

    min_band = min(b for _, b in assessed)
    candidates = [
        (sk, b)
        for sk, b in assessed
        if Decimal(str(b)) <= Decimal(str(min_band)) + Decimal("0.5")
    ]
    candidates.sort(key=lambda pair: (pair[1], FOCUS_TIEBREAK_ORDER.index(pair[0])))
    return [sk for sk, _ in candidates[:3]]


# ---------------------------------------------------------------------------
# 6. UC-04 Layer 1 deterministic validator for generated items
# ---------------------------------------------------------------------------


def _extract_valid_option_labels(question: Mapping[str, Any]) -> set[str]:
    qtype = str(question.get("question_type") or "")
    labels: set[str] = set()
    if qtype == "true_false_not_given":
        labels.update({"true", "false", "not given"})
    elif qtype == "yes_no_not_given":
        labels.update({"yes", "no", "not given"})

    for opt in question.get("options") or []:
        if isinstance(opt, Mapping) and opt.get("key") is not None:
            labels.add(normalize_rl_answer(str(opt["key"])))
        elif isinstance(opt, str):
            labels.add(normalize_rl_answer(opt))
            m = _OPTION_PREFIX_RE.match(opt)
            if m:
                labels.add(normalize_rl_answer(m.group(1)))
    return labels


def _contains_verbatim_phrase(haystack: str, needle: str) -> bool:
    """Case-insensitive verbatim phrase check with alphanumeric boundary guards."""
    h = re.sub(r"\s+", " ", haystack).strip().lower()
    n = re.sub(r"\s+", " ", needle).strip().lower()
    if not n:
        return False
    prefix = r"(?<!\w)" if n[0].isalnum() else ""
    suffix = r"(?!\w)" if n[-1].isalnum() else ""
    return re.search(prefix + re.escape(n) + suffix, h) is not None


def validate_generated_item_layer1(draft: Mapping[str, Any]) -> dict[str, Any]:
    """Run UC-04 Layer 1 deterministic checks at item level and question level."""
    skill = str(draft.get("skill") or "")
    content = draft.get("content") or {}
    text = canonicalize_text(str(content.get("text") or ""))
    questions = list(content.get("questions") or [])
    answer_key = list(draft.get("answer_key") or [])

    item_errors: list[str] = []
    if skill not in ("reading", "listening"):
        item_errors.append(f"Invalid skill for UC-04: {skill!r}.")

    wc = count_words(text, strip_speaker_prefixes=(skill == "listening"))
    n_draft = len(questions)
    distinct_types = {str(q.get("question_type") or "") for q in questions}

    if skill == "reading":
        if not 600 <= wc <= 900:
            item_errors.append(f"Reading word_count {wc} outside [600, 900].")
        if not 8 <= n_draft <= 13:
            item_errors.append(f"Reading question count {n_draft} outside [8, 13].")
        if len(distinct_types) < 3:
            item_errors.append(f"Reading requires >= 3 distinct question types, got {len(distinct_types)}.")
    elif skill == "listening":
        if not 400 <= wc <= 700:
            item_errors.append(f"Listening word_count {wc} outside [400, 700].")
        if not 8 <= n_draft <= 10:
            item_errors.append(f"Listening question count {n_draft} outside [8, 10].")

    key_by_num = {int(k["question_number"]): k for k in answer_key if "question_number" in k}
    stripped_source = _strip_listening_speaker_prefixes(text, strip_speaker_prefixes=(skill == "listening"))
    collapsed_source = re.sub(r"\s+", " ", text).strip()
    collapsed_stripped = re.sub(r"\s+", " ", stripped_source).strip()

    failed_questions: dict[int, list[str]] = {}
    passed_nums: list[int] = []

    for q in questions:
        qnum = int(q["question_number"])
        qtype = str(q.get("question_type") or "")
        q_errs: list[str] = []

        if qtype == "multiple_choice_multi":
            q_errs.append("multiple_choice_multi is disallowed in UC-04 generated items.")

        key_entry = key_by_num.get(qnum)
        if not key_entry:
            q_errs.append("Missing answer_key entry.")
            failed_questions[qnum] = q_errs
            continue

        accepted = list(key_entry.get("accepted_answers") or [])
        if not accepted:
            q_errs.append("answer_key.accepted_answers is empty.")

        if qtype in COMPLETION_TYPES:
            wl = q.get("word_limit")
            if wl is None or not isinstance(wl, int) or wl < 1:
                q_errs.append("Completion question requires word_limit >= 1.")
            else:
                allow_num = bool(q.get("allow_number") or False)
                for ans in accepted:
                    if count_words(ans) > wl:
                        q_errs.append(f"Completion answer {ans!r} exceeds word_limit={wl}.")
                    if not allow_num and any(ch.isdigit() for ch in ans):
                        q_errs.append(f"Completion answer {ans!r} contains digits when allow_number=False.")
                    if not _contains_verbatim_phrase(stripped_source, ans):
                        q_errs.append(f"Completion answer {ans!r} does not appear verbatim in source text.")
        elif qtype in SELECTION_TYPES:
            valid_labels = _extract_valid_option_labels(q)
            if valid_labels:
                for ans in accepted:
                    if normalize_rl_answer(ans) not in valid_labels:
                        q_errs.append(f"Selection answer {ans!r} is not in valid option labels.")
        else:
            q_errs.append(f"Unknown question_type: {qtype!r}.")

        # Evidence span rules (spec.md UC-04)
        span = key_entry.get("evidence_span")
        is_not_given = any(normalize_rl_answer(a) == "not given" for a in accepted)
        if is_not_given:
            if span is not None:
                q_errs.append("NOT GIVEN answer must have evidence_span = null.")
        else:
            if not isinstance(span, str) or not span.strip():
                q_errs.append("Non-NOT GIVEN answer requires a non-empty evidence_span.")
            else:
                norm_span = re.sub(r"\s+", " ", canonicalize_text(span)).strip()
                if (
                    span not in text
                    and norm_span not in collapsed_source
                    and norm_span not in collapsed_stripped
                ):
                    q_errs.append("evidence_span does not appear verbatim in source text.")

        if q_errs:
            failed_questions[qnum] = q_errs
        else:
            passed_nums.append(qnum)

    return {
        "item_level_passed": len(item_errors) == 0,
        "item_level_errors": item_errors,
        "word_count": wc,
        "failed_questions": failed_questions,
        "passed_question_numbers": passed_nums,
        "layer1_passed": len(item_errors) == 0 and len(failed_questions) == 0,
    }


# ---------------------------------------------------------------------------
# 7. UC-05 StudyPlan deterministic validator
# ---------------------------------------------------------------------------


def validate_study_plan(
    plan: StudyPlan | Mapping[str, Any],
    *,
    today: date,
    priority_weakness_ids: Sequence[str] | None = None,
    expected_exam_date: date | None = None,
    expected_weekly_hours_limit: float | None = None,
) -> tuple[bool, list[str]]:
    """Validate StudyPlan against UC-05 date windows, prorated week caps, and >=70% rule."""
    errors: list[str] = []
    if isinstance(plan, StudyPlan):
        parsed = plan
    else:
        try:
            parsed = StudyPlan.model_validate(plan)
        except ValidationError as exc:
            return False, [str(exc)]

    if parsed.exam_date < today + timedelta(days=2):
        errors.append("exam_date must be at least today + 2 days.")
    if expected_exam_date is not None and parsed.exam_date != expected_exam_date:
        errors.append(f"exam_date {parsed.exam_date} does not match expected {expected_exam_date}.")
    if (
        expected_weekly_hours_limit is not None
        and abs(parsed.weekly_hours_limit - expected_weekly_hours_limit) > 1e-9
    ):
        errors.append(
            f"weekly_hours_limit {parsed.weekly_hours_limit} does not match expected {expected_weekly_hours_limit}."
        )

    # Expected week windows: [today + 1, min(today + 28, exam_date - 1)]
    tomorrow = today + timedelta(days=1)
    last_study_day = min(tomorrow + timedelta(days=27), parsed.exam_date - timedelta(days=1))
    expected_windows: list[tuple[int, date, date, float]] = []
    cur = tomorrow
    wk_num = 1
    while cur <= last_study_day and wk_num <= 4:
        wk_end = min(cur + timedelta(days=6), last_study_day)
        days = (wk_end - cur).days + 1
        cap = (
            round(parsed.weekly_hours_limit * days / 7, 2)
            if days < 7
            else parsed.weekly_hours_limit
        )
        expected_windows.append((wk_num, cur, wk_end, cap))
        cur = wk_end + timedelta(days=1)
        wk_num += 1

    if len(parsed.weeks) != len(expected_windows):
        errors.append(f"Expected {len(expected_windows)} weeks, got {len(parsed.weeks)}.")

    priorities = (
        list(priority_weakness_ids)
        if priority_weakness_ids is not None
        else list(parsed.priority_weakness_ids)
    )
    priority_set = set(priorities)
    if priority_weakness_ids is not None and set(parsed.priority_weakness_ids) != priority_set:
        errors.append("plan.priority_weakness_ids does not match active priority weaknesses.")

    total_hours = Decimal("0")
    targeted_hours = Decimal("0")

    for idx, week in enumerate(parsed.weeks):
        if week.end_date >= parsed.exam_date:
            errors.append(f"Week {week.week_number} end_date {week.end_date} is not earlier than exam_date.")
        if idx < len(expected_windows):
            exp_num, exp_start, exp_end, exp_cap = expected_windows[idx]
            if week.week_number != exp_num:
                errors.append(f"Week at index {idx} has week_number {week.week_number}, expected {exp_num}.")
            if week.start_date != exp_start or week.end_date != exp_end:
                errors.append(
                    f"Week {week.week_number} window {week.start_date}..{week.end_date} "
                    f"does not match expected {exp_start}..{exp_end}."
                )
            week_hours = sum((Decimal(str(a.duration_hours)) for a in week.activities), Decimal("0"))
            if week_hours > Decimal(str(exp_cap)) + Decimal("1e-9"):
                errors.append(
                    f"Week {week.week_number} total hours {float(week_hours)} exceeds cap {exp_cap}."
                )

        for act in week.activities:
            hrs = Decimal(str(act.duration_hours))
            total_hours += hrs
            if act.targeted_weakness_id is not None:
                if act.targeted_weakness_id not in priority_set:
                    errors.append(
                        f"Activity {act.activity_id} targets unknown/non-priority weakness {act.targeted_weakness_id!r}."
                    )
                else:
                    targeted_hours += hrs

    if priority_set and total_hours > Decimal("0"):
        ratio = targeted_hours / total_hours
        if ratio < Decimal("0.70") - Decimal("1e-9"):
            errors.append(
                f"Targeted priority hours ratio {float(ratio):.2%} is below mandatory 70% threshold."
            )

    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# 8. UC-07 Council arbitration metrics
# ---------------------------------------------------------------------------


def compute_council_metrics(
    examiner_a: WritingAssessment | Mapping[str, Any],
    examiner_b: WritingAssessment | Mapping[str, Any],
) -> dict[str, Any]:
    """Compute overall_delta, max_criterion_delta, moderator routing, and consensus scores."""
    a = examiner_a if isinstance(examiner_a, WritingAssessment) else WritingAssessment.model_validate(examiner_a)
    b = examiner_b if isinstance(examiner_b, WritingAssessment) else WritingAssessment.model_validate(examiner_b)

    if a.task_type != b.task_type:
        raise ValueError(f"Examiner task_type mismatch: {a.task_type} vs {b.task_type}.")

    a_map = {c.criterion: Decimal(str(c.band)) for c in a.criteria}
    b_map = {c.criterion: Decimal(str(c.band)) for c in b.criteria}

    overall_delta = abs(Decimal(str(a.overall_band)) - Decimal(str(b.overall_band)))
    max_crit_delta = max(abs(a_map[name] - b_map[name]) for name in a_map)
    off_topic_conflict = ("off_topic" in a.flags) != ("off_topic" in b.flags)

    moderator_invoked = (
        off_topic_conflict
        or overall_delta > Decimal("0.5")
        or max_crit_delta >= Decimal("1.0")
    )

    consensus_criteria: list[dict[str, Any]] | None = None
    consensus_band: float | None = None
    if not moderator_invoked:
        consensus_criteria = [
            {
                "criterion": c.criterion,
                "band": round_ielts_half((a_map[c.criterion] + b_map[c.criterion]) / Decimal("2")),
            }
            for c in a.criteria
        ]
        consensus_band = compute_band([item["band"] for item in consensus_criteria])

    return {
        "overall_delta": float(overall_delta),
        "max_criterion_delta": float(max_crit_delta),
        "off_topic_conflict": off_topic_conflict,
        "moderator_invoked": moderator_invoked,
        "consensus_criteria": consensus_criteria,
        "consensus_band": consensus_band,
    }


# ---------------------------------------------------------------------------
# 9. UC-10 Report recommendation number cross-checker
# ---------------------------------------------------------------------------


def _to_decimal_set(values: Iterable[int | float | Decimal | str]) -> set[Decimal]:
    out: set[Decimal] = set()
    for v in values:
        if v is None:
            continue
        raw = str(v).strip()
        is_pct = raw.endswith("%")
        if is_pct:
            raw = raw[:-1].strip()
        try:
            d = Decimal(raw).normalize()
        except InvalidOperation:
            continue
        out.add(d)
        if is_pct:
            out.add((d / Decimal("100")).normalize())
        elif Decimal("0") <= d <= Decimal("1"):
            # Allow fractional rate (e.g. 0.75) to match displayed percentage (75%)
            out.add((d * Decimal("100")).normalize())
    return out


def verify_report_numbers(
    recommendations: Sequence[str],
    allowed_numbers: Iterable[int | float | Decimal | str],
) -> tuple[bool, list[str]]:
    """Verify every number in next_week_recommendations matches verified report metrics.

    Exempts fixed IELTS structural labels such as 'Task 1', 'Task 2', 'Part 1/2/3'.
    """
    allowed = _to_decimal_set(allowed_numbers)
    unverified: list[str] = []

    for rec in recommendations:
        cleaned = _FIXED_LABEL_RE.sub(" ", rec)
        for match in _NUMBER_TOKEN_RE.finditer(cleaned):
            num_str, pct_sign = match.group(1), match.group(2)
            token = f"{num_str}{pct_sign or ''}"
            val = Decimal(num_str).normalize()
            candidates = {val}
            if pct_sign:
                candidates.add((val / Decimal("100")).normalize())
            if not (candidates & allowed):
                unverified.append(token)

    return len(unverified) == 0, unverified
