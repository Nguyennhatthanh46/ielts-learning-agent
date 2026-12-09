"""Contract tests for reusable agent skills (T09).

Generic checks run for every skill folder present under skills/; study-plan
specific checks verify its examples against the StudyPlan schema and the
UC-05 planning rules.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest
import yaml

from backend.deterministic import compute_band, count_words
from backend.schemas import StudyPlan, WritingAssessment

ROOT = Path(__file__).resolve().parents[2]
SKILLS_DIR = ROOT / "skills"
EVAL_DATASETS = ROOT / "evals" / "datasets"
EXPECTED_SKILLS = {"writing-assessment", "reading-item-generation", "speaking-examiner", "study-plan"}
SHINGLE = 8  # words per n-gram for overlap detection
ACTION_VERB = re.compile(r"^[A-Z][a-z]+\b")
SHELL_PATTERN = re.compile(r"```(?:bash|sh|shell|powershell|cmd)|\b(?:rm -rf|curl |wget |subprocess|os\.system)\b")

SKILL_DIRS = sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir()) if SKILLS_DIR.exists() else []


def split_skill(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    assert match, f"{path} must start with YAML frontmatter"
    return yaml.safe_load(match.group(1)), match.group(2)


def numbered_steps(body: str) -> list[str]:
    return [m.group(1) for m in re.finditer(r"^\d+\.\s+(.*)$", body, re.M)]


def words(text: str) -> list[str]:
    return re.findall(r"[a-zà-ỹđ0-9']+", text.lower())


def shingles(text: str) -> set[tuple[str, ...]]:
    w = words(text)
    return {tuple(w[i : i + SHINGLE]) for i in range(len(w) - SHINGLE + 1)}


def eval_shingles() -> set[tuple[str, ...]]:
    out: set[tuple[str, ...]] = set()
    for path in EVAL_DATASETS.rglob("*"):
        if path.is_file() and path.suffix in {".jsonl", ".json", ".txt", ".md"}:
            out |= shingles(path.read_text(encoding="utf-8"))
    return out


def test_skill_folders_are_known():
    names = {p.name for p in SKILL_DIRS}
    assert names == EXPECTED_SKILLS


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=lambda p: p.name)
class TestSkillStructure:
    def test_frontmatter(self, skill_dir):
        meta, _ = split_skill(skill_dir / "SKILL.md")
        assert meta["name"] == skill_dir.name
        desc = meta["description"]
        assert "When to trigger" in desc and "When NOT to trigger" in desc
        tools = meta["allowed-tools"]
        assert isinstance(tools, list) and tools and all(isinstance(t, str) for t in tools)

    def test_steps(self, skill_dir):
        _, body = split_skill(skill_dir / "SKILL.md")
        steps = numbered_steps(body)
        assert 5 <= len(steps) <= 8
        assert steps[-1].startswith("Final Check")
        for step in steps[:-1]:
            assert ACTION_VERB.match(step), f"step must start with a verb: {step[:40]}"

    def test_progressive_disclosure(self, skill_dir):
        _, body = split_skill(skill_dir / "SKILL.md")
        refs = re.findall(r"references/([\w.-]+\.md)", body)
        assert refs, "SKILL.md must point to references/"
        for ref in refs:
            assert (skill_dir / "references" / ref).is_file(), ref
        assert any((skill_dir / "examples").iterdir())

    def test_no_shell_commands(self, skill_dir):
        for path in skill_dir.rglob("*.md"):
            assert not SHELL_PATTERN.search(path.read_text(encoding="utf-8")), path

    def test_examples_do_not_overlap_eval_datasets(self, skill_dir):
        evals = eval_shingles()
        for path in (skill_dir / "examples").rglob("*"):
            if path.is_file():
                common = shingles(path.read_text(encoding="utf-8")) & evals
                assert not common, f"{path.name} overlaps eval data: {next(iter(common))}"


# ---------- study-plan specific ----------

STUDY_PLAN = SKILLS_DIR / "study-plan"


def check_plan(plan: dict, ctx: dict) -> None:
    """Re-implements the UC-05 deterministic rules the examples must satisfy."""
    exam = date.fromisoformat(ctx["exam_date"])
    windows = {w["week_number"]: w for w in ctx["week_windows"]}
    priority = set(ctx["priority_weakness_ids"])
    total = targeted = 0.0
    ids = []
    for week in plan["weeks"]:
        win = windows[week["week_number"]]
        assert (week["start_date"], week["end_date"]) == (win["start_date"], win["end_date"])
        assert date.fromisoformat(week["end_date"]) < exam
        hours = sum(a["duration_hours"] for a in week["activities"])
        assert hours <= win["hour_cap"] + 1e-9
        start, end = date.fromisoformat(win["start_date"]), date.fromisoformat(win["end_date"])
        days = (end - start).days + 1
        assert win["hour_cap"] == round(ctx["weekly_hours_limit"] * days / 7, 2)
        for act in week["activities"]:
            ids.append(act["activity_id"])
            assert act["completed"] is False
            tid = act["targeted_weakness_id"]
            assert tid is None or tid in priority
            total += act["duration_hours"]
            if tid in priority:
                targeted += act["duration_hours"]
    assert len(ids) == len(set(ids))
    if priority:
        assert targeted / total >= 0.70


def test_two_week_example_is_valid_plan():
    ex = json.loads((STUDY_PLAN / "examples" / "two_week_short_window.json").read_text(encoding="utf-8"))
    plan = StudyPlan.model_validate(ex["output"])
    assert plan.approval_status == "pending_approval"
    assert ex["output"]["feasibility_warning"] == ex["context"]["feasibility_warning"]
    check_plan(ex["output"], ex["context"])
    ctx = ex["context"]
    remaining = (date.fromisoformat(ctx["exam_date"]) - date.fromisoformat(ctx["today"])).days - 1
    available = remaining / 7 * ctx["weekly_hours_limit"]
    required = max(0, (ctx["target_band"] - ctx["current_overall_band"]) / 0.5 * 100)
    assert (available < required) == (ctx["feasibility_warning"] is not None)


def test_no_active_example_waives_70_percent_rule():
    ex = json.loads((STUDY_PLAN / "examples" / "no_active_weakness.json").read_text(encoding="utf-8"))
    ctx = ex["context"]
    assert ctx["priority_weakness_ids"] == []
    check_plan({"weeks": ex["output_weeks"]}, ctx)
    skills = {a["skill"] for w in ex["output_weeks"] for a in w["activities"]}
    assert set(ctx["recommended_focus"]) <= skills


def test_check_plan_catches_violations():
    ex = json.loads((STUDY_PLAN / "examples" / "two_week_short_window.json").read_text(encoding="utf-8"))
    bad = json.loads(json.dumps(ex["output"]))
    bad["weeks"][1]["activities"][0]["duration_hours"] = 2.0  # week 2 exceeds 2.29 cap
    with pytest.raises(AssertionError):
        check_plan(bad, ex["context"])
    bad = json.loads(json.dumps(ex["output"]))
    for w in bad["weeks"]:
        for a in w["activities"]:
            a["targeted_weakness_id"] = None
    with pytest.raises(AssertionError):
        check_plan(bad, ex["context"])


def test_study_plan_tools_are_read_only():
    meta, _ = split_skill(STUDY_PLAN / "SKILL.md")
    assert "memory_read" in meta["allowed-tools"]
    assert not {"memory_write", "memory_delete", "tts_speak", "bank_get_answer_key"} & set(meta["allowed-tools"])


# ---------- writing-assessment specific ----------

WRITING_SKILL = SKILLS_DIR / "writing-assessment"


def test_writing_assessment_example_is_valid():
    ex = json.loads((WRITING_SKILL / "examples" / "sample_task2_assessment.json").read_text(encoding="utf-8"))
    text = ex["canonical_text"]
    assessment = WritingAssessment.model_validate(ex["assessment_sample"])

    assert assessment.word_count == count_words(text)
    assert assessment.overall_band == compute_band([c.band for c in assessment.criteria])

    valid_descriptors = {
        json.loads(line)["descriptor_id"]
        for line in (ROOT / "data" / "knowledge" / "band_descriptors" / "writing_task2.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    }
    valid_notes = {
        row["note_id"]
        for row in (
            json.loads(line)
            for line in (ROOT / "data" / "knowledge" / "vn_error_notes" / "vn_common_errors.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        )
        if row["skill"] in {"writing", "both"}
    }

    for crit in assessment.criteria:
        for ev in crit.evidence:
            assert text[ev.start_char : ev.end_char] == ev.quote
        for ref in crit.descriptor_refs:
            assert ref in valid_descriptors

    for corr in assessment.corrections:
        if corr.note_ref is not None:
            assert corr.note_ref in valid_notes


def test_writing_assessment_tools_respect_least_privilege():
    meta, _ = split_skill(WRITING_SKILL / "SKILL.md")
    allowed = set(meta["allowed-tools"])
    assert {"retrieve_descriptors", "check_plagiarism", "count_words", "compute_band"} <= allowed
    assert not {"memory_write", "memory_delete", "tts_speak", "bank_get_answer_key"} & allowed
