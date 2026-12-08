"""Unit tests for T04 (backend/db.py): SQLite WAL, 11 tables, triggers, seed, retention."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from backend import db, schemas
from backend.config import PROJECT_ROOT

SEED_PATH = PROJECT_ROOT / "data" / "seed" / "demo_seed.json"
VN = ZoneInfo("Asia/Ho_Chi_Minh")

EXPECTED_TABLES = {
    "users", "teacher_classes", "placement_sessions", "speaking_sessions", "attempts",
    "learner_weaknesses", "rl_wrong_tally", "study_plans", "weekly_reports", "audit_logs",
    "execution_traces",
}
EXPECTED_TRIGGERS = {"trg_audit_logs_no_update", "trg_audit_logs_no_delete", "trg_attempts_rejected_immutable"}


@pytest.fixture
def engine(tmp_path: Path):
    eng = db.create_db_engine(f"sqlite:///{(tmp_path / 'runtime' / 'ila.db').as_posix()}")
    db.init_db(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def factory(engine):
    return db.make_session_factory(engine)


@pytest.fixture
def seeded(factory):
    with db.session_scope(factory) as s:
        db.seed_database(s, seed_path=SEED_PATH)
    return factory


def add_learner(s: Session, uid: str = "u1", cls: str = "C1", **kw) -> db.User:
    user = db.User(user_id=uid, display_name=uid, role="learner", class_id=cls,
                   created_at=kw.pop("created_at", datetime(2025, 1, 1)), **kw)
    s.add(user)
    s.flush()
    return user


def add_attempt(s: Session, aid: str, learner: str = "u1", status: str = "scored", item: str = "I1", **kw):
    row = db.Attempt(attempt_id=aid, learner_id=learner, class_id="C1", uc_type="uc02", skill="writing",
                     item_id=item, status=status, **kw)
    s.add(row)
    s.flush()
    return row


# ---------------------------------------------------------------------------
# Engine, schema, triggers
# ---------------------------------------------------------------------------


def test_pragmas_applied_on_every_connection(engine) -> None:
    for _ in range(2):
        with engine.connect() as conn:
            assert conn.exec_driver_sql("PRAGMA journal_mode").scalar().lower() == "wal"
            assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
            assert conn.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000


def test_eleven_tables_and_three_triggers(engine) -> None:
    with engine.connect() as conn:
        tables = {r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'")}
        triggers = {r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='trigger'")}
    assert EXPECTED_TABLES <= tables
    assert set(db.TABLE_NAMES) == EXPECTED_TABLES
    assert triggers == EXPECTED_TRIGGERS


def test_init_db_is_idempotent(engine) -> None:
    db.init_db(engine)
    db.init_db(engine)


def test_audit_logs_cannot_be_updated_or_deleted(factory) -> None:
    with db.session_scope(factory) as s:
        s.add(db.AuditLog(log_id="L1", actor_id="teacher_ha", actor_role="teacher",
                          action="view_submission", target_id="A1"))
    with pytest.raises(DBAPIError, match="audit_logs is immutable"):
        with db.session_scope(factory) as s:
            s.execute(update(db.AuditLog).values(reason="tampered"))
    with pytest.raises(DBAPIError, match="audit_logs is immutable"):
        with db.session_scope(factory) as s:
            s.execute(text("DELETE FROM audit_logs"))
    with db.session_scope(factory) as s:
        assert s.get(db.AuditLog, "L1").reason is None


def test_rejected_attempt_is_immutable(factory) -> None:
    with db.session_scope(factory) as s:
        add_learner(s)
        add_attempt(s, "A1", status="pending_review")
    # Moving into "rejected" is allowed
    with db.session_scope(factory) as s:
        s.execute(update(db.Attempt).where(db.Attempt.attempt_id == "A1").values(status="rejected"))
    # Any change after that is blocked
    with pytest.raises(DBAPIError, match="rejected attempt is immutable"):
        with db.session_scope(factory) as s:
            s.execute(update(db.Attempt).where(db.Attempt.attempt_id == "A1").values(status="scored"))
    with pytest.raises(DBAPIError, match="rejected attempt is immutable"):
        with db.session_scope(factory) as s:
            s.execute(update(db.Attempt).where(db.Attempt.attempt_id == "A1").values(overall_band=9.0))
    with db.session_scope(factory) as s:
        assert s.get(db.Attempt, "A1").status == "rejected"


def test_foreign_keys_enforced(factory) -> None:
    with pytest.raises(IntegrityError):
        with db.session_scope(factory) as s:
            add_attempt(s, "A1", learner="ghost")


def test_single_draft_per_learner_item(factory) -> None:
    with db.session_scope(factory) as s:
        add_learner(s)
        add_attempt(s, "D1", status="draft")
        add_attempt(s, "S1", status="scored")  # non-draft rows do not conflict
        add_attempt(s, "D2", status="draft", item="I2")
    with pytest.raises(IntegrityError):
        with db.session_scope(factory) as s:
            add_attempt(s, "D3", status="draft")


def test_single_open_session_per_learner(factory) -> None:
    with db.session_scope(factory) as s:
        add_learner(s)
        s.add(db.PlacementSession(session_id="P1", learner_id="u1", status="completed", current_phase="done"))
        s.add(db.PlacementSession(session_id="P2", learner_id="u1", status="in_progress", current_phase="reading"))
        s.add(db.SpeakingSession(session_id="K1", learner_id="u1", topic_id="SPK-001", part="abandoned"))
        s.add(db.SpeakingSession(session_id="K2", learner_id="u1", topic_id="SPK-001", part="part2"))
    with pytest.raises(IntegrityError):
        with db.session_scope(factory) as s:
            s.add(db.PlacementSession(session_id="P3", learner_id="u1", status="in_progress", current_phase="reading"))
    with pytest.raises(IntegrityError):
        with db.session_scope(factory) as s:
            s.add(db.SpeakingSession(session_id="K3", learner_id="u1", topic_id="SPK-002", part="part1"))


def test_weekly_report_unique_per_learner_period(factory) -> None:
    def report(rid: str, thread: str) -> db.WeeklyReportRow:
        return db.WeeklyReportRow(report_id=rid, learner_id="u1", class_id="C1", period_start=date(2026, 11, 30),
                                  period_end=date(2026, 12, 6), publication_status="published",
                                  report_json="{}", thread_id=thread)

    with db.session_scope(factory) as s:
        add_learner(s)
        s.add(report("R1", "t1"))
    with pytest.raises(IntegrityError):
        with db.session_scope(factory) as s:
            s.add(report("R2", "t2"))


def test_session_scope_rolls_back_on_error(factory) -> None:
    with pytest.raises(RuntimeError):
        with db.session_scope(factory) as s:
            add_learner(s)
            raise RuntimeError("boom")
    with db.session_scope(factory) as s:
        assert s.get(db.User, "u1") is None


def test_create_db_engine_creates_parent_dir(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "dir" / "x.db"
    eng = db.create_db_engine(f"sqlite:///{target.as_posix()}")
    db.init_db(eng)
    eng.dispose()
    assert target.exists()


def test_helpers_roundtrip() -> None:
    assert db.parse_utc("2026-12-08T10:00:00+07:00") == datetime(2026, 12, 8, 3, 0)
    assert db.parse_utc("2026-12-08T10:00:00Z") == datetime(2026, 12, 8, 10, 0)
    assert db.parse_utc(None) is None
    assert db.loads_json(db.dumps_json({"a": "Việt"})) == {"a": "Việt"}
    assert db.dumps_json(None) is None and db.utc_now().tzinfo is None


# ---------------------------------------------------------------------------
# UC-10 checkpointer
# ---------------------------------------------------------------------------


def test_uc10_checkpointer_uses_separate_wal_file(tmp_path: Path) -> None:
    path = tmp_path / "runtime" / "uc10_checkpoints.db"
    saver = db.create_uc10_checkpointer(path)
    try:
        assert path.exists()
        assert saver.conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert saver.conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        tables = {r[0] for r in saver.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "checkpoints" in tables
    finally:
        saver.conn.close()


# ---------------------------------------------------------------------------
# Seed
# ---------------------------------------------------------------------------


def count(s: Session, model) -> int:
    return s.scalar(select(func.count()).select_from(model))


def test_seed_accounts_and_classes(seeded) -> None:
    with db.session_scope(seeded) as s:
        learners = s.scalars(select(db.User).where(db.User.role == "learner")).all()
        assert {u.user_id: u.class_id for u in learners} == {
            "learner_a1": "CLASS-A", "learner_a2": "CLASS-A", "learner_a3": "CLASS-A",
            "learner_b1": "CLASS-B", "learner_b2": "CLASS-B", "learner_b3": "CLASS-B",
        }
        teachers = {t.teacher_id: t.class_id for t in s.scalars(select(db.TeacherClass))}
        assert teachers == {"teacher_ha": "CLASS-A", "teacher_lan": "CLASS-B"}
        for t in ("teacher_ha", "teacher_lan"):
            assert s.get(db.User, t).role == "teacher" and s.get(db.User, t).class_id is None


def test_seed_is_idempotent(factory) -> None:
    with db.session_scope(factory) as s:
        first = db.seed_database(s, seed_path=SEED_PATH)
    with db.session_scope(factory) as s:
        totals = {m: count(s, m) for m in (db.User, db.TeacherClass, db.Attempt, db.LearnerWeakness,
                                            db.RLWrongTally, db.StudyPlanRow)}
    with db.session_scope(factory) as s:
        second = db.seed_database(s, seed_path=SEED_PATH)
    with db.session_scope(factory) as s:
        assert {m: count(s, m) for m in totals} == totals
    assert first["users"] == 8 and sum(first.values()) > 8
    assert all(v == 0 for v in second.values())


def test_seed_does_not_overwrite_existing_rows(seeded) -> None:
    with db.session_scope(seeded) as s:
        s.get(db.User, "learner_a1").display_name = "Edited"
    with db.session_scope(seeded) as s:
        db.seed_database(s, seed_path=SEED_PATH)
        assert s.get(db.User, "learner_a1").display_name == "Edited"


def week_of(dt: datetime) -> date:
    local = dt.replace(tzinfo=ZoneInfo("UTC")).astimezone(VN).date()
    return local - timedelta(days=local.weekday())


def test_seed_required_scenarios(seeded) -> None:
    with db.session_scope(seeded) as s:
        r001 = s.get(db.Attempt, "ATT-A1-R001")
        assert (r001.learner_id, r001.item_id, r001.status, r001.overall_band) == ("learner_a1", "R001", "scored", 6.5)

        a1 = s.scalars(select(db.Attempt).where(db.Attempt.learner_id == "learner_a1")).all()
        weeks: dict[date, list[db.Attempt]] = {}
        for a in a1:
            weeks.setdefault(week_of(a.submitted_at), []).append(a)
        closed = weeks[date(2026, 11, 30)]
        assert any(a.status == "pending_review" for a in closed)
        assert date(2026, 11, 23) not in weeks  # empty closed week between two active weeks
        assert date(2026, 11, 16) in weeks

        assert count(s, db.LearnerWeakness) >= 1 and count(s, db.StudyPlanRow) >= 1


def test_seed_payloads_match_domain_schemas(seeded) -> None:
    with db.session_scope(seeded) as s:
        attempts = {a.attempt_id: a for a in s.scalars(select(db.Attempt))}
        for a in attempts.values():
            assessment = db.loads_json(a.assessment_json)
            if a.skill == "writing":
                parsed = schemas.WritingAssessment.model_validate(assessment)
                essay = db.loads_json(a.submission_json)["essay_text"]
                for crit in parsed.criteria:
                    for ev in crit.evidence:
                        assert essay[ev.start_char:ev.end_char] == ev.quote
            else:
                parsed = schemas.ReadingListeningAttempt.model_validate(assessment)
                assert parsed.correct_count == sum(r.is_correct for r in parsed.question_results)
            assert (parsed.overall_band if hasattr(parsed, "overall_band") else parsed.band) == a.overall_band
            if a.status == "pending_review":
                assert a.escalation_payload_json is not None
                esc = schemas.EscalationPayload.model_validate(db.loads_json(a.escalation_payload_json))
                assert esc.current_state.get("attempt_id") == a.attempt_id
                assert "override" in esc.available_actions and "reject" in esc.available_actions

        for w in s.scalars(select(db.LearnerWeakness)):
            item = schemas.LearnerWeaknessItem.model_validate({
                "weakness_id": w.weakness_id, "learner_id": w.learner_id, "skill": w.skill,
                "weakness": w.weakness, "evidence_list": db.loads_json(w.evidence_list_json),
                "first_seen": w.first_seen, "last_seen": w.last_seen, "count": w.count, "status": w.status,
            })
            for ev in item.evidence_list:  # evidence must point to a real scored attempt of the same learner
                src = attempts[ev.attempt_id]
                assert src.status == "scored" and src.learner_id == w.learner_id

        for t in s.scalars(select(db.RLWrongTally)):
            assert attempts[t.attempt_id].learner_id == t.learner_id


def test_seed_study_plan_is_valid(seeded) -> None:
    with db.session_scope(seeded) as s:
        for p in s.scalars(select(db.StudyPlanRow)):
            plan = schemas.StudyPlan.model_validate({
                "plan_id": p.plan_id, "learner_id": p.learner_id, "target_band": p.target_band,
                "exam_date": p.exam_date, "weekly_hours_limit": p.weekly_hours_limit,
                "approval_status": p.approval_status, "rejection_reason": p.rejection_reason,
                "feasibility_warning": p.feasibility_warning,
                "priority_weakness_ids": db.loads_json(p.priority_weakness_ids_json),
                "weeks": db.loads_json(p.weeks_json),
            })
            total = targeted = 0.0
            for week in plan.weeks:
                hours = sum(a.duration_hours for a in week.activities)
                assert hours <= plan.weekly_hours_limit
                assert week.end_date < plan.exam_date
                total += hours
                targeted += sum(a.duration_hours for a in week.activities
                                if a.targeted_weakness_id in plan.priority_weakness_ids)
            assert targeted / total >= 0.70
            for wid in plan.priority_weakness_ids:
                assert s.get(db.LearnerWeakness, wid).status == "active"


def test_seed_with_embedder_fills_blobs(factory) -> None:
    def fake_embedder(texts):
        return np.ones((len(texts), 768), dtype=np.float64)

    with db.session_scope(factory) as s:
        db.seed_database(s, embedder=fake_embedder, seed_path=SEED_PATH)
    with db.session_scope(factory) as s:
        for w in s.scalars(select(db.LearnerWeakness)):
            vec = np.frombuffer(w.embedding_blob, dtype=np.float32)
            assert vec.shape == (768,)


def test_seed_without_embedder_leaves_blob_null(seeded) -> None:
    with db.session_scope(seeded) as s:
        assert all(w.embedding_blob is None for w in s.scalars(select(db.LearnerWeakness)))


def test_seed_file_contains_no_real_contacts() -> None:
    raw = SEED_PATH.read_text(encoding="utf-8")
    assert "@" not in raw
    json.loads(raw)


# ---------------------------------------------------------------------------
# Retention cleanup (F05.8)
# ---------------------------------------------------------------------------


def populate_learner_memory(s: Session, uid: str) -> None:
    now = datetime(2025, 1, 1)
    s.add(db.LearnerWeakness(weakness_id=f"W-{uid}", learner_id=uid, skill="writing", scope_key="writing:general",
                             weakness="w", evidence_list_json="[]", first_seen=now, last_seen=now))
    s.add(db.RLWrongTally(id=f"T-{uid}", learner_id=uid, skill="reading", question_type="multiple_choice",
                          attempt_id=f"A-{uid}", question_number=1, quote="q"))
    s.add(db.StudyPlanRow(plan_id=f"P-{uid}", learner_id=uid, target_band=7.0, exam_date=date(2026, 1, 1),
                          weekly_hours_limit=5, approval_status="approved", weeks_json="[]"))
    s.add(db.WeeklyReportRow(report_id=f"R-{uid}", learner_id=uid, class_id="C1", period_start=date(2025, 1, 6),
                             period_end=date(2025, 1, 12), publication_status="published", report_json="{}",
                             thread_id=f"uc10:{uid}:2025-01-06"))
    s.add(db.AuditLog(log_id=f"L-{uid}", actor_id=uid, actor_role="learner", action="access_denied", target_id="x"))
    s.flush()


def remaining(s: Session, uid: str) -> dict[str, int]:
    out = {}
    for model in (db.LearnerWeakness, db.RLWrongTally, db.StudyPlanRow, db.Attempt, db.WeeklyReportRow):
        out[model.__tablename__] = s.scalar(select(func.count()).select_from(model).where(model.learner_id == uid))
    out["audit_logs"] = s.scalar(select(func.count()).select_from(db.AuditLog).where(db.AuditLog.actor_id == uid))
    return out


# last_login 2025-01-01 10:00 UTC == 2025-01-01 17:00 in Asia/Ho_Chi_Minh
LAST_LOGIN = datetime(2025, 1, 1, 10, 0)


@pytest.mark.parametrize(("days_after", "deleted"), [(364, False), (365, True), (366, True)])
def test_retention_boundary(factory, days_after: int, deleted: bool) -> None:
    with db.session_scope(factory) as s:
        add_learner(s, last_login_at=LAST_LOGIN)
        add_attempt(s, "A-u1", submitted_at=datetime(2024, 6, 1))
        populate_learner_memory(s, "u1")
    with db.session_scope(factory) as s:
        report = db.run_retention_cleanup(s, date(2025, 1, 1) + timedelta(days=days_after))
    with db.session_scope(factory) as s:
        left = remaining(s, "u1")
    expected_memory = 0 if deleted else 1
    assert left["learner_weaknesses"] == left["rl_wrong_tally"] == left["study_plans"] == expected_memory
    assert left["attempts"] == left["weekly_reports"] == left["audit_logs"] == 1
    assert (report["inactive_learner_ids"] == ["u1"]) is deleted
    if deleted:
        assert report["deleted"] == {"learner_weaknesses": 1, "rl_wrong_tally": 1, "study_plans": 1}


def test_retention_uses_latest_of_login_and_submission(factory) -> None:
    with db.session_scope(factory) as s:
        add_learner(s, last_login_at=LAST_LOGIN)
        add_attempt(s, "A-u1", submitted_at=datetime(2025, 6, 1, 3, 0))  # newer than last login
        populate_learner_memory(s, "u1")
    with db.session_scope(factory) as s:
        report = db.run_retention_cleanup(s, date(2026, 1, 15))
    assert report["inactive_learner_ids"] == []


def test_retention_uses_vietnam_local_date(factory) -> None:
    # 2025-01-01 20:00 UTC is already 2025-01-02 in Vietnam -> still active on 2026-01-01
    with db.session_scope(factory) as s:
        add_learner(s, last_login_at=datetime(2025, 1, 1, 20, 0))
        add_attempt(s, "A-u1")
        populate_learner_memory(s, "u1")
    with db.session_scope(factory) as s:
        assert db.run_retention_cleanup(s, date(2026, 1, 1))["inactive_learner_ids"] == []
    with db.session_scope(factory) as s:
        assert db.run_retention_cleanup(s, date(2026, 1, 2))["inactive_learner_ids"] == ["u1"]


def test_retention_falls_back_to_created_at_and_skips_teachers(factory) -> None:
    with db.session_scope(factory) as s:
        add_learner(s, uid="never", created_at=datetime(2024, 1, 1))
        s.add(db.User(user_id="t1", display_name="t", role="teacher", created_at=datetime(2020, 1, 1)))
    with db.session_scope(factory) as s:
        report = db.run_retention_cleanup(s, date(2026, 1, 1))
    assert report["inactive_learner_ids"] == ["never"]


def test_retention_on_seed_keeps_active_learners(seeded) -> None:
    with db.session_scope(seeded) as s:
        report = db.run_retention_cleanup(s, date(2026, 12, 8))
    assert "learner_a1" not in report["inactive_learner_ids"]
    with db.session_scope(seeded) as s:
        assert s.get(db.LearnerWeakness, "WK-A1-001") is not None


def test_sqlite_raises_integrity_on_trigger_via_raw_driver(engine) -> None:
    """Triggers also hold for raw sqlite3 connections, not only through the ORM."""
    path = engine.url.database
    conn = sqlite3.connect(path)
    try:
        conn.execute("INSERT INTO audit_logs (log_id, timestamp, actor_id, actor_role, action, target_id) "
                      "VALUES ('L9', '2026-01-01', 'a', 'system', 'access_denied', 't')")
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM audit_logs WHERE log_id = 'L9'")
    finally:
        conn.close()
