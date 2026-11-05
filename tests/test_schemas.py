"""Check schema boundaries before connecting the grading model."""

from copy import deepcopy
import csv
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ielts_agent.bank import load_item, load_submission
from ielts_agent.config import Settings
from ielts_agent.schemas import (
    DISCLAIMER, AssessmentDraft, WritingAssessment, WritingItem, criteria_for_task,
)

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "data/bank"


def draft_payload(task="task1"):
    return {
        "criteria": [
            {
                "criterion": criterion, "band": 6, "evidence": [{"quote": "A sample."}],
                "descriptor_refs": [f"descriptor-{criterion}"],
                "descriptor_quotes": [{"chunk_id": f"descriptor-{criterion}", "quote": "Source passage."}],
                "comment": "The evidence supports the selected practice band.",
            } for criterion in criteria_for_task(task)
        ],
        "corrections": [],
    }


@pytest.mark.parametrize("task", ["task1", "task2"])
def test_draft_and_final_contract(task):
    payload = draft_payload(task)
    assert len(AssessmentDraft.model_validate(payload).criteria) == 4
    for criterion in payload["criteria"]:
        criterion["evidence"][0] |= {"start_char": 0, "end_char": 9}
    final = WritingAssessment.model_validate(payload | {
        "task_type": task, "word_count": 2, "overall_band": 6.0, "disclaimer": DISCLAIMER,
    })
    assert final.task_type == task


@pytest.mark.parametrize("value", ["6", 6.5, True, -1, 10])
def test_bands_reject_coercion_and_out_of_range(value):
    payload = draft_payload()
    payload["criteria"][0]["band"] = value
    with pytest.raises(ValidationError):
        AssessmentDraft.model_validate(payload)


@pytest.mark.parametrize("mutation", [
    "extra_flags", "missing_corrections", "duplicate_criterion", "wrong_task_criterion",
    "blank_comment", "empty_evidence", "duplicate_reference", "unmatched_quote_id",
    "unchanged_correction", "empty_reason", "draft_offsets",
])
def test_invalid_drafts_are_rejected(mutation):
    payload = draft_payload()
    criterion = payload["criteria"][0]
    if mutation == "extra_flags":
        payload["flags"] = []
    elif mutation == "missing_corrections":
        del payload["corrections"]
    elif mutation == "duplicate_criterion":
        payload["criteria"][1] = deepcopy(criterion)
    elif mutation == "wrong_task_criterion":
        payload["criteria"][1]["criterion"] = "task_response"
    elif mutation == "blank_comment":
        criterion["comment"] = " \n "
    elif mutation == "empty_evidence":
        criterion["evidence"] = []
    elif mutation == "duplicate_reference":
        criterion["descriptor_refs"] *= 2
    elif mutation == "unmatched_quote_id":
        criterion["descriptor_quotes"][0]["chunk_id"] = "another-source"
    elif mutation == "draft_offsets":
        criterion["evidence"][0]["start_char"] = 0
    else:
        payload["corrections"] = [{
            "original": "A", "suggestion": "A" if mutation == "unchanged_correction" else "B",
            "reason": " " if mutation == "empty_reason" else "A concrete reason.", "category": "lexis",
        }]
    with pytest.raises(ValidationError):
        AssessmentDraft.model_validate(payload)


def test_final_requires_task_match_disclaimer_and_valid_span():
    payload = draft_payload()
    for criterion in payload["criteria"]:
        criterion["evidence"][0] |= {"start_char": 0, "end_char": 9}
    payload |= {"task_type": "task1", "word_count": 2, "overall_band": 6.0, "disclaimer": DISCLAIMER}
    for changes in ({"task_type": "task2"}, {"disclaimer": "Official score"}, {"overall_band": 6.25}, {"flags": []}):
        with pytest.raises(ValidationError):
            WritingAssessment.model_validate(payload | changes)
    payload["criteria"][0]["evidence"][0]["end_char"] = 8
    with pytest.raises(ValidationError):
        WritingAssessment.model_validate(payload)


@pytest.mark.parametrize("task_number,number", [(task, n) for task in (1, 2) for n in range(1, 11)])
def test_existing_bank_items_preserve_content_metadata_and_all_csv_tables(task_number, number):
    item_id = f"WT{task_number}-{number:03}"
    directory = BANK / f"writing_task_{task_number}" / item_id
    raw = json.loads((directory / "question.json").read_text(encoding="utf-8"))
    item = load_item(item_id, BANK)
    assert item.test_part == f"task{task_number}"
    for name in ("item_id", "skill", "question_type", "topic", "target_band", "source", "license", "author", "created_at"):
        assert item.model_dump(mode="json")[name] == raw[name]
    assert item.prompt_text == item.content.prompt == raw["content"]["prompt"]
    assert item.content.title == raw["content"].get("title")
    assert item.content.assets == raw["content"].get("assets", {})
    expected = {name for name in raw["content"].get("assets", {}) if name in ("data", "table")}
    assert set(item.task_data or {}) == expected
    for name in expected:
        with (directory / raw["content"]["assets"][name]).open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        assert item.task_data[name].columns == rows[0]
        assert item.task_data[name].rows == rows[1:]


@pytest.mark.parametrize("item_id", ["../secret", "MISSING", "WT1-999", "UC02-T1-001"])
def test_invalid_and_unknown_items_are_rejected(item_id):
    with pytest.raises(ValueError):
        load_item(item_id, BANK)


def test_submission_preserves_unicode_and_rejects_empty_text():
    essay = "Café grows.\nA learner’s example. 🙂"
    _, submission = load_submission("WT1-001", essay, BANK)
    assert submission.essay_text == essay
    with pytest.raises(ValidationError):
        load_submission("WT1-001", " \n", BANK)


def test_task1_requires_consistent_table():
    payload = load_item("WT1-001", BANK).model_dump()
    with pytest.raises(ValidationError):
        WritingItem.model_validate(payload | {"task_data": None})
    payload["task_data"]["data"]["rows"][0].pop()
    with pytest.raises(ValidationError):
        WritingItem.model_validate(payload)


@pytest.fixture
def combined_item_bank(tmp_path):
    directory = tmp_path / "writing_task_1/WT1-009"
    directory.mkdir(parents=True)
    source = BANK / "writing_task_1/WT1-009"
    for name in ("question.json", "data.csv", "table.csv"):
        (directory / name).write_bytes((source / name).read_bytes())
    return tmp_path, directory


@pytest.mark.parametrize("problem", [
    "missing_source", "missing_license", "empty_prompt", "wrong_id", "missing_csv",
    "empty_csv", "invalid_csv", "outside_asset", "missing_combined_table",
])
def test_invalid_bank_records_are_rejected(combined_item_bank, problem):
    bank, directory = combined_item_bank
    path = directory / "question.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    if problem in ("missing_source", "missing_license"):
        del raw[problem.removeprefix("missing_")]
    elif problem == "empty_prompt":
        raw["content"]["prompt"] = " \n"
    elif problem == "wrong_id":
        raw["item_id"] = "WT2-009"
    elif problem == "missing_csv":
        raw["content"]["assets"]["table"] = "missing.csv"
    elif problem == "outside_asset":
        raw["content"]["assets"]["table"] = "../outside.csv"
    elif problem == "missing_combined_table":
        del raw["content"]["assets"]["table"]
    else:
        (directory / "table.csv").write_text("" if problem == "empty_csv" else "A,B\nonly-one-value\n", encoding="utf-8")
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError):
        load_item("WT1-009", bank)


def test_default_bank_directory_is_existing_bank_root(tmp_path, monkeypatch):
    monkeypatch.delenv("IELTS_BANK_DIR", raising=False)
    assert Settings.from_env(tmp_path).bank_dir == tmp_path / "data/bank"
