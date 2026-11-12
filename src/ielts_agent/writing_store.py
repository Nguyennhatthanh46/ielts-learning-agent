"""SQLite accounts, sessions and Writing attempts for the local Web demo."""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, time, timedelta, timezone
from hashlib import pbkdf2_hmac, sha256
from pathlib import Path
from secrets import compare_digest, token_bytes, token_urlsafe
from uuid import uuid4

SESSION_SECONDS = 8 * 60 * 60
VIETNAM_TIME = timezone(timedelta(hours=7))
TEACHER_REVIEWED = "Teacher reviewed"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('learner', 'teacher')),
    class_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS writing_attempts (
    id TEXT PRIMARY KEY,
    learner_id INTEGER NOT NULL REFERENCES users(id),
    class_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    essay_text TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('scoring', 'pending_review', 'published', 'failed')),
    result_json TEXT,
    approved_by INTEGER REFERENCES users(id),
    approved_at TEXT,
    published_at TEXT,
    CHECK (status != 'published' OR (
        result_json IS NOT NULL AND approved_by IS NOT NULL AND
        approved_at IS NOT NULL AND published_at IS NOT NULL
    ))
);
CREATE TABLE IF NOT EXISTS writing_audit (
    id INTEGER PRIMARY KEY,
    attempt_id TEXT NOT NULL REFERENCES writing_attempts(id),
    actor_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL CHECK (action IN ('approved', 'published')),
    occurred_at TEXT NOT NULL,
    UNIQUE (attempt_id, action)
);
"""


class DemoConfigurationError(ValueError):
    pass


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_text(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def week_bounds(value: datetime) -> tuple[datetime, datetime]:
    date = value.astimezone(VIETNAM_TIME).date()
    monday = date - timedelta(days=date.weekday())
    start = datetime.combine(monday, time.min, tzinfo=VIETNAM_TIME)
    return start, start + timedelta(days=7)


def password_digest(password: str, salt: bytes) -> bytes:
    return pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)


def session_digest(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def attempt_summary(row: sqlite3.Row) -> dict:
    return {
        "attempt_id": row["id"], "item_id": row["item_id"],
        "status": row["status"], "submitted_at": row["submitted_at"],
    }


class WritingStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            yield connection

    def setup(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript(SCHEMA)
            if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                return
            for class_id in ("a", "b"):
                for role in ("learner", "teacher"):
                    username = f"{role}_{class_id}"
                    key = f"IELTS_DEMO_{username.upper()}_PASSWORD"
                    password = os.getenv(key, "")
                    if not password.strip():
                        raise DemoConfigurationError(f"Set {key} before starting the Web demo.")
                    salt = token_bytes(16)
                    encoded = f"{salt.hex()}:{password_digest(password, salt).hex()}"
                    db.execute(
                        "INSERT INTO users (username, password_hash, role, class_id) VALUES (?, ?, ?, ?)",
                        (username, encoded, role, class_id),
                    )

    def login(self, username: str, password: str, previous: str | None) -> tuple[sqlite3.Row, str] | None:
        with self.connect() as db:
            user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            stored = user["password_hash"] if user else f"{'00' * 16}:{'00' * 32}"
            salt, expected = map(bytes.fromhex, stored.split(":"))
            if not compare_digest(password_digest(password, salt), expected) or user is None:
                return None
            token = token_urlsafe(32)
            now = utc_now()
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (utc_text(now),))
            if previous:
                db.execute("DELETE FROM sessions WHERE token_hash = ?", (session_digest(previous),))
            db.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                (session_digest(token), user["id"], utc_text(now + timedelta(seconds=SESSION_SECONDS))),
            )
            return user, token

    def user_for_token(self, token: str | None) -> sqlite3.Row | None:
        if not token:
            return None
        with self.connect() as db:
            return db.execute(
                """SELECT users.id, username, role, class_id FROM sessions JOIN users ON users.id = user_id
                   WHERE token_hash = ? AND expires_at > ?""",
                (session_digest(token), utc_text(utc_now())),
            ).fetchone()

    def logout(self, token: str) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (session_digest(token),))

    def create_attempt(self, learner: sqlite3.Row, item_id: str, essay_text: str) -> str:
        attempt_id = str(uuid4())
        with self.connect() as db:
            db.execute(
                """INSERT INTO writing_attempts (id, learner_id, class_id, item_id, essay_text, submitted_at, status)
                   VALUES (?, ?, ?, ?, ?, ?, 'scoring')""",
                (attempt_id, learner["id"], learner["class_id"], item_id, essay_text, utc_text(utc_now())),
            )
        return attempt_id

    def attempt(self, attempt_id: str) -> sqlite3.Row | None:
        with self.connect() as db:
            return db.execute("SELECT * FROM writing_attempts WHERE id = ?", (attempt_id,)).fetchone()

    def list_attempts(self, user: sqlite3.Row) -> list[dict]:
        with self.connect() as db:
            query = "SELECT id, item_id, status, submitted_at FROM writing_attempts"
            if user["role"] == "teacher":
                rows = db.execute(
                    query + " WHERE class_id = ? AND status = 'pending_review' ORDER BY submitted_at, id",
                    (user["class_id"],),
                )
            else:
                rows = db.execute(
                    query + " WHERE learner_id = ? ORDER BY submitted_at DESC, id DESC", (user["id"],),
                )
            return [attempt_summary(row) for row in rows]

    def scoring_attempts(self) -> list[sqlite3.Row]:
        with self.connect() as db:
            return db.execute("SELECT id, result_json FROM writing_attempts WHERE status = 'scoring'").fetchall()

    def save_assessment(self, attempt_id: str, result: dict) -> None:
        with self.connect() as db:
            db.execute("UPDATE writing_attempts SET result_json = ? WHERE id = ? AND status = 'scoring'",
                       (json.dumps(result, ensure_ascii=False), attempt_id))

    def finish_scoring(self, attempt_id: str, *, ready: bool) -> None:
        status = "pending_review" if ready else "failed"
        with self.connect() as db:
            db.execute("UPDATE writing_attempts SET status = ? WHERE id = ? AND status = 'scoring'",
                       (status, attempt_id))

    def approve(self, attempt_id: str, teacher_id: int) -> None:
        now = utc_text(utc_now())
        with self.connect() as db:
            updated = db.execute(
                """UPDATE writing_attempts SET approved_by = ?, approved_at = ?
                   WHERE id = ? AND status = 'pending_review' AND approved_by IS NULL AND result_json IS NOT NULL""",
                (teacher_id, now, attempt_id),
            )
            if updated.rowcount:
                db.execute("INSERT INTO writing_audit (attempt_id, actor_id, action, occurred_at) VALUES (?, ?, ?, ?)",
                           (attempt_id, teacher_id, "approved", now))

    def publish(self, attempt_id: str) -> None:
        now = utc_text(utc_now())
        with self.connect() as db:
            updated = db.execute(
                """UPDATE writing_attempts SET status = 'published', published_at = ?
                   WHERE id = ? AND status = 'pending_review' AND approved_by IS NOT NULL AND result_json IS NOT NULL
                   RETURNING approved_by""",
                (now, attempt_id),
            ).fetchone()
            if updated:
                db.execute("INSERT INTO writing_audit (attempt_id, actor_id, action, occurred_at) VALUES (?, ?, ?, ?)",
                           (attempt_id, updated["approved_by"], "published", now))

    def published_in_week(self, learner_id: int, start: datetime, end: datetime) -> list[sqlite3.Row]:
        with self.connect() as db:
            return db.execute(
                """SELECT id, item_id, result_json, approved_at FROM writing_attempts
                   WHERE learner_id = ? AND status = 'published' AND approved_at >= ? AND approved_at < ?
                   ORDER BY published_at, id""",
                (learner_id, utc_text(start), utc_text(end)),
            ).fetchall()

    def weekly_report(self, learner_id: int) -> dict:
        start, end = week_bounds(utc_now())
        rows = self.published_in_week(learner_id, start, end)
        attempts = [
            {
                "attempt_id": row["id"], "item_id": row["item_id"],
                "date": datetime.fromisoformat(row["approved_at"]).astimezone(VIETNAM_TIME).date().isoformat(),
                "band": json.loads(row["result_json"])["assessment"]["overall_band"], "source": TEACHER_REVIEWED,
            }
            for row in rows
        ]
        return {
            "week_start": start.date().isoformat(), "week_end_exclusive": end.date().isoformat(),
            "attempt_count": len(attempts),
            "average_band": sum(attempt["band"] for attempt in attempts) / len(attempts) if attempts else None,
            "attempts": attempts,
        }
