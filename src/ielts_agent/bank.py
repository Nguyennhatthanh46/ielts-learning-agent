"""Read the existing question.json files and their declared CSV assets."""

import csv
import json
import re
from pathlib import Path

from .schemas import Submission, TaskData, WritingContent, WritingItem


class ItemNotFound(ValueError):
    """The requested item does not exist in the bank."""


def load_item(item_id: str, bank_dir: Path) -> WritingItem:
    match = re.fullmatch(r"WT([12])-\d{3}", item_id)
    if not match:
        raise ValueError("Invalid writing item ID.")
    task_number = match.group(1)
    directory = bank_dir / f"writing_task_{task_number}" / item_id
    path = directory / "question.json"
    if not path.is_file():
        if directory.is_dir():
            raise ValueError(f"Missing question.json for {item_id}.")
        raise ItemNotFound(f"Unknown writing item ID: {item_id}")
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if payload.get("item_id") != item_id:
        raise ValueError("The bank directory and item ID do not match.")
    content = WritingContent.model_validate(payload.get("content"))
    tables = {}
    for name in ("data", "table"):
        if name not in content.assets:
            continue
        asset = (directory / content.assets[name]).resolve()
        if not asset.is_relative_to(directory.resolve()) or asset.suffix.lower() != ".csv":
            raise ValueError("Table assets must be CSV files inside the writing item directory.")
        if not asset.is_file():
            raise ValueError(f"Missing {name} CSV asset for {item_id}.")
        with asset.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        if not rows:
            raise ValueError(f"Empty {name} CSV asset for {item_id}.")
        tables[name] = TaskData(columns=rows[0], rows=rows[1:]).model_dump()
    # Add runtime context without rewriting the bank's question.json format.
    payload |= {"test_part": f"task{task_number}", "task_data": tables or None}
    return WritingItem.model_validate_json(json.dumps(payload))


def load_submission(item_id: str, essay_text: str, bank_dir: Path) -> tuple[WritingItem, Submission]:
    submission = Submission(item_id=item_id, essay_text=essay_text)
    return load_item(item_id, bank_dir), submission
