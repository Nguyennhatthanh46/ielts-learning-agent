"""SQLite bank and learner-owned Reading and Listening attempts."""

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from threading import Lock
from uuid import uuid4

from .practice import PracticeItem, TEXT_LENGTH, score, supports_listening_audio, text_hash
from .writing_store import WritingStore, utc_now, utc_text

SCHEMA = """
CREATE TABLE IF NOT EXISTS practice_items (
    id TEXT PRIMARY KEY,
    skill TEXT NOT NULL CHECK (skill IN ('reading', 'listening')),
    text_hash TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    UNIQUE (skill, text_hash)
);
CREATE TABLE IF NOT EXISTS practice_attempts (
    id TEXT PRIMARY KEY,
    learner_id INTEGER NOT NULL REFERENCES users(id),
    item_id TEXT NOT NULL REFERENCES practice_items(id),
    created_at TEXT NOT NULL,
    submitted_at TEXT,
    answers_json TEXT,
    result_json TEXT,
    CHECK ((submitted_at IS NULL AND answers_json IS NULL AND result_json IS NULL)
        OR (submitted_at IS NOT NULL AND answers_json IS NOT NULL AND result_json IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS practice_audio (
    item_id TEXT PRIMARY KEY REFERENCES practice_items(id) ON DELETE CASCADE,
    wav BLOB NOT NULL
);
"""


class PracticeError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


class PracticeStore:
    def __init__(self, store: WritingStore):
        self.store = store
        self.audio_lock = Lock()

    def setup(self, bank_dir: Path) -> None:
        with self.store.connect() as db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            for skill in TEXT_LENGTH:
                for path in sorted((bank_dir / skill).glob("*.json")):
                    item = PracticeItem.model_validate_json(path.read_text(encoding="utf-8-sig"))
                    if item.item_id != path.stem or item.skill != skill:
                        raise ValueError(f"Practice seed ID or skill does not match {path.name}.")
                    if item.skill == "listening" and not supports_listening_audio(item.text):
                        continue
                    existing = db.execute("SELECT payload_json FROM practice_items WHERE id = ?",
                                          (item.item_id,)).fetchone()
                    if existing is not None:
                        if PracticeItem.model_validate_json(existing["payload_json"]) != item:
                            raise ValueError(f"Practice seed {item.item_id} differs from the saved item.")
                    elif not self._insert_item(db, item):
                        raise ValueError(f"Practice seed {item.item_id} duplicates a saved text.")

    @staticmethod
    def _insert_item(db: sqlite3.Connection, item: PracticeItem) -> bool:
        return db.execute(
            """INSERT INTO practice_items (id, skill, text_hash, payload_json) VALUES (?, ?, ?, ?)
               ON CONFLICT (skill, text_hash) DO NOTHING""",
            (item.item_id, item.skill, text_hash(item.text), item.model_dump_json()),
        ).rowcount == 1

    def has_listening_text(self, text: str) -> bool:
        with self.store.connect() as db:
            return db.execute(
                "SELECT 1 FROM practice_items WHERE skill = 'listening' AND text_hash = ?", (text_hash(text),),
            ).fetchone() is not None

    def save_item(self, item: PracticeItem, wav: bytes | None = None) -> bool:
        with self.store.connect() as db:
            if not self._insert_item(db, item):
                return False
            if wav is not None:
                db.execute("INSERT INTO practice_audio (item_id, wav) VALUES (?, ?)", (item.item_id, wav))
            return True

    def list_items(self) -> list[dict]:
        with self.store.connect() as db:
            rows = db.execute(
                """SELECT id AS item_id, skill, json_extract(payload_json, '$.title') AS title,
                          json_extract(payload_json, '$.topic') AS topic,
                          json_extract(payload_json, '$.target_band') AS target_band,
                          CASE WHEN skill = 'listening' THEN json_extract(payload_json, '$.text') END AS script
                   FROM practice_items ORDER BY skill, title, id"""
            )
            return [
                {key: row[key] for key in ("item_id", "skill", "title", "topic", "target_band")}
                for row in rows if row["script"] is None or supports_listening_audio(row["script"])
            ]

    def create_attempt(self, learner_id: int, item_id: str) -> dict:
        attempt_id = str(uuid4())
        with self.store.connect() as db:
            row = db.execute("SELECT payload_json FROM practice_items WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                raise PracticeError(404, "practice_item_not_found")
            item = PracticeItem.model_validate_json(row["payload_json"])
            self._require_available(item)
            db.execute(
                "INSERT INTO practice_attempts (id, learner_id, item_id, created_at) VALUES (?, ?, ?, ?)",
                (attempt_id, learner_id, item_id, utc_text(utc_now())),
            )
        return {"attempt_id": attempt_id, "status": "in_progress", "item": item.public()}

    @staticmethod
    def _owned_attempt(db: sqlite3.Connection, learner_id: int, attempt_id: str) -> sqlite3.Row:
        row = db.execute(
            """SELECT submitted_at, answers_json, result_json, payload_json FROM practice_attempts
               JOIN practice_items ON practice_items.id = practice_attempts.item_id
               WHERE practice_attempts.id = ? AND learner_id = ?""",
            (attempt_id, learner_id),
        ).fetchone()
        if row is None:
            raise PracticeError(404, "practice_attempt_not_found")
        return row

    def attempt(self, learner_id: int, attempt_id: str) -> dict:
        with self.store.connect() as db:
            row = self._owned_attempt(db, learner_id, attempt_id)
        item = PracticeItem.model_validate_json(row["payload_json"])
        response = {"attempt_id": attempt_id, "status": "in_progress", "item": item.public()}
        if row["submitted_at"] is not None:
            response.update(status="submitted", result=self._with_transcript(item, json.loads(row["result_json"])))
        else:
            self._require_available(item)
        return response

    @staticmethod
    def _with_transcript(item: PracticeItem, result: dict) -> dict:
        if item.skill == "listening":
            result["transcript"] = item.text
        return result

    @staticmethod
    def _require_available(item: PracticeItem) -> None:
        if item.skill == "listening" and not supports_listening_audio(item.text):
            raise PracticeError(410, "practice_item_retired")

    def _saved_audio(self, item_id: str) -> bytes | None:
        with self.store.connect() as db:
            row = db.execute("SELECT wav FROM practice_audio WHERE item_id = ?", (item_id,)).fetchone()
            return row["wav"] if row else None

    def audio_for_attempt(
        self, learner_id: int, attempt_id: str, render: Callable[[PracticeItem], bytes],
    ) -> bytes:
        with self.store.connect() as db:
            row = self._owned_attempt(db, learner_id, attempt_id)
        item = PracticeItem.model_validate_json(row["payload_json"])
        if item.skill != "listening":
            raise PracticeError(404, "practice_audio_not_found")
        self._require_available(item)
        cached = self._saved_audio(item.item_id)
        if cached is not None:
            return cached
        with self.audio_lock:
            cached = self._saved_audio(item.item_id)
            if cached is not None:
                return cached
            wav = render(item)
            with self.store.connect() as db:
                db.execute(
                    "INSERT INTO practice_audio (item_id, wav) VALUES (?, ?) ON CONFLICT (item_id) DO NOTHING",
                    (item.item_id, wav),
                )
                return db.execute("SELECT wav FROM practice_audio WHERE item_id = ?", (item.item_id,)).fetchone()["wav"]

    def submit(self, learner_id: int, attempt_id: str, answers: dict[str, str]) -> dict:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._owned_attempt(db, learner_id, attempt_id)
            item = PracticeItem.model_validate_json(row["payload_json"])
            if row["submitted_at"] is not None:
                if json.loads(row["answers_json"]) != answers:
                    raise PracticeError(409, "practice_attempt_submitted")
                return self._with_transcript(item, json.loads(row["result_json"]))
            self._require_available(item)
            try:
                result = score(item, attempt_id, answers)
                encoded_answers = json.dumps(answers)
            except ValueError:
                raise PracticeError(422, "invalid_request") from None
            db.execute(
                "UPDATE practice_attempts SET submitted_at = ?, answers_json = ?, result_json = ? WHERE id = ?",
                (utc_text(utc_now()), encoded_answers, json.dumps(result), attempt_id),
            )
            return self._with_transcript(item, result)
