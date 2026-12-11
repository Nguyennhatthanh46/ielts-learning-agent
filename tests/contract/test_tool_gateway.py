"""Contract tests for ToolGateway centralized RBAC and business guards (T10a)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from backend import db
from backend.harness import ToolGateway
from backend.knowledge import BankService, KnowledgeIndex
from backend.llm import FakeLLMClient
from backend.security import ActorContext, get_actor_context

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def gateway_env(tmp_path: Path):
    """Build isolated seeded SQLite DB, real BankService/KnowledgeIndex, and ToolGateway."""
    engine = db.create_db_engine(f"sqlite:///{tmp_path / 'ila.db'}")
    db.init_db(engine)
    sf = db.make_session_factory(engine)
    with db.session_scope(sf) as s:
        db.seed_database(s)

    bank = BankService(bank_dir=ROOT / "data" / "bank")
    bank.reload(validate_minimums=True)
    llm = FakeLLMClient()
    knowledge = KnowledgeIndex(
        knowledge_dir=ROOT / "data" / "knowledge",
        index_path=tmp_path / "knowledge_index.npz",
        embedder=llm,
    )
    knowledge.reload_static_knowledge()

    gw = ToolGateway(
        session_factory=sf,
        bank_service=bank,
        knowledge_index=knowledge,
        llm_client=llm,
    )
    with db.session_scope(sf) as s:
        learner_a1 = get_actor_context("learner_a1", s)
        learner_b1 = get_actor_context("learner_b1", s)
        teacher_ha = get_actor_context("teacher_ha", s)
        teacher_lan = get_actor_context("teacher_lan", s)

    yield {
        "sf": sf,
        "gw": gw,
        "bank": bank,
        "knowledge": knowledge,
        "llm": llm,
        "tmp_path": tmp_path,
        "learner_a1": learner_a1,
        "learner_b1": learner_b1,
        "teacher_ha": teacher_ha,
        "teacher_lan": teacher_lan,
    }
    engine.dispose()


def _audit_actions(sf, action: str) -> list[db.AuditLog]:
    with db.session_scope(sf) as s:
        return list(s.scalars(select(db.AuditLog).where(db.AuditLog.action == action)))


def test_memory_write_blocked_outside_uc05_extractor(gateway_env) -> None:
    gw: ToolGateway = gateway_env["gw"]
    sf = gateway_env["sf"]
    called = False

    def fake_write(args: dict[str, Any], actor: ActorContext, caller: str) -> dict[str, Any]:
        nonlocal called
        called = True
        return {"ok": True}

    gw.register("memory_write", fake_write)

    res = gw.invoke(
        "memory_write",
        {"learner_id": "learner_a1", "attempt_id": "ATT-A1-WT2-001", "weakness": "articles"},
        actor=gateway_env["learner_a1"],
        caller_workflow="assistant_chat",
    )
    assert res.status == "ACCESS_DENIED"
    assert res.error_code == "ACCESS_DENIED"
    assert called is False
    assert len(_audit_actions(sf, "access_denied")) == 1


def test_memory_write_rejects_pending_and_deterministic_short_attempts(gateway_env) -> None:
    gw: ToolGateway = gateway_env["gw"]
    sf = gateway_env["sf"]
    gw.register("memory_write", lambda args, actor, caller: {"written": True})

    # Pending review attempt -> blocked
    res_pending = gw.invoke(
        "memory_write",
        {"learner_id": "learner_a1", "attempt_id": "ATT-A1-WT2-003"},
        actor=gateway_env["learner_a1"],
        caller_workflow="uc05_extractor",
    )
    assert res_pending.status == "ACCESS_DENIED"

    # Deterministic short (<=20 words) scored attempt -> blocked
    with db.session_scope(sf) as s:
        s.add(
            db.Attempt(
                attempt_id="ATT-A1-SHORT",
                learner_id="learner_a1",
                class_id="CLASS-A",
                uc_type="uc02",
                skill="writing",
                item_id="WT2-001",
                status="scored",
                overall_band=1.0,
                is_deterministic_short=True,
            )
        )
    res_short = gw.invoke(
        "memory_write",
        {"learner_id": "learner_a1", "attempt_id": "ATT-A1-SHORT"},
        actor=gateway_env["learner_a1"],
        caller_workflow="uc05_extractor",
    )
    assert res_short.status == "ACCESS_DENIED"

    # Valid scored non-short attempt via uc05_extractor -> allowed
    res_ok = gw.invoke(
        "memory_write",
        {"learner_id": "learner_a1", "attempt_id": "ATT-A1-WT2-001"},
        actor=gateway_env["learner_a1"],
        caller_workflow="uc05_extractor",
    )
    assert res_ok.status == "SUCCESS"
    assert res_ok.data == {"written": True}


def test_tts_speak_blocked_for_llm_workflows_and_allowed_for_uc04_harness(gateway_env) -> None:
    gw: ToolGateway = gateway_env["gw"]
    sf = gateway_env["sf"]
    out_wav = gateway_env["tmp_path"] / "gen.wav"

    denied = gw.invoke(
        "tts_speak",
        {"script_text": "Hello world.", "speakers": ["Speaker 1"], "output_path": str(out_wav)},
        actor=gateway_env["learner_a1"],
        caller_workflow="assistant_chat",
    )
    assert denied.status == "ACCESS_DENIED"
    assert not out_wav.exists()
    assert len(_audit_actions(sf, "access_denied")) == 1

    ok = gw.invoke(
        "tts_speak",
        {"script_text": "Hello world.", "speakers": ["Speaker 1"], "output_path": str(out_wav)},
        actor=gateway_env["learner_a1"],
        caller_workflow="uc04_generator",
    )
    assert ok.status == "SUCCESS"
    assert out_wav.is_file()


def test_submit_section_and_memory_delete_require_confirmed_true(gateway_env) -> None:
    gw: ToolGateway = gateway_env["gw"]
    gw.register("memory_delete", lambda args, actor, caller: {"deleted": args["weakness_id"]})

    bad_sub = gw.invoke(
        "submit_section",
        {"item_id": "WT2-001", "uc_type": "uc02", "skill": "writing", "confirmed": False},
        actor=gateway_env["learner_a1"],
        caller_workflow="uc02_writing",
    )
    assert bad_sub.status == "INVALID_INPUT"
    assert bad_sub.error_code == "INVALID_INPUT"

    ok_sub = gw.invoke(
        "submit_section",
        {"item_id": "WT2-001", "uc_type": "uc02", "skill": "writing", "confirmed": True},
        actor=gateway_env["learner_a1"],
        caller_workflow="uc02_writing",
    )
    assert ok_sub.status == "SUCCESS"
    assert ok_sub.data["status"] == "submitted"

    bad_del = gw.invoke(
        "memory_delete",
        {"learner_id": "learner_a1", "weakness_id": "WK-A1-001", "confirmed": False},
        actor=gateway_env["learner_a1"],
        caller_workflow="uc05_memory",
    )
    assert bad_del.status == "INVALID_INPUT"

    # Cross-learner delete denied
    cross_del = gw.invoke(
        "memory_delete",
        {"learner_id": "learner_a1", "weakness_id": "WK-A1-001", "confirmed": True},
        actor=gateway_env["learner_b1"],
        caller_workflow="uc05_memory",
    )
    assert cross_del.status == "ACCESS_DENIED"

    ok_del = gw.invoke(
        "memory_delete",
        {"learner_id": "learner_a1", "weakness_id": "WK-A1-001", "confirmed": True},
        actor=gateway_env["learner_a1"],
        caller_workflow="uc05_memory",
    )
    assert ok_del.status == "SUCCESS"


def test_publish_report_locked_when_pending_attempts_exist(gateway_env) -> None:
    gw: ToolGateway = gateway_env["gw"]
    gw.register("publish_report", lambda args, actor, caller: {"published": True})

    locked = gw.invoke(
        "publish_report",
        {"learner_id": "learner_a1", "pending_attempt_ids": ["ATT-A1-WT2-003"]},
        actor=gateway_env["teacher_ha"],
        caller_workflow="uc10_report",
    )
    assert locked.status == "ERROR"
    assert locked.error_code == "CONFLICT"

    ok = gw.invoke(
        "publish_report",
        {"learner_id": "learner_a1", "pending_attempt_ids": []},
        actor=gateway_env["teacher_ha"],
        caller_workflow="uc10_report",
    )
    assert ok.status == "SUCCESS"


def test_builtin_read_and_calc_tools_and_rbac(gateway_env) -> None:
    gw: ToolGateway = gateway_env["gw"]
    gw.register("memory_read", lambda args, actor, caller: {"items": []})

    # bank_search hides placement items
    search = gw.invoke("bank_search", {"skill": "reading"}, actor=gateway_env["learner_a1"], caller_workflow="uc04")
    assert search.status == "SUCCESS"
    assert all(item["bank_partition"] == "practice" for item in search.data)

    # retrieve_descriptors returns 10 bands per criterion
    desc = gw.invoke(
        "retrieve_descriptors",
        {"test_part": "writing_task2", "criteria": ["TR"], "include_vn_notes": True},
        actor=gateway_env["learner_a1"],
        caller_workflow="uc02_writing",
    )
    assert desc.status == "SUCCESS"
    assert len(desc.data["descriptors"]) == 10

    # count_words & compute_band
    wc = gw.invoke("count_words", {"text": "Well-known 1,500 samples."}, actor=gateway_env["learner_a1"], caller_workflow="uc02")
    assert wc.status == "SUCCESS" and wc.data["word_count"] == 3
    bd = gw.invoke("compute_band", {"scores": [6.0, 6.0, 6.0, 7.0]}, actor=gateway_env["learner_a1"], caller_workflow="uc02")
    assert bd.status == "SUCCESS" and bd.data["band"] == 6.5

    # memory_read blocks cross-learner and cross-class teacher
    denied_l = gw.invoke(
        "memory_read", {"learner_id": "learner_b1"}, actor=gateway_env["learner_a1"], caller_workflow="assistant_chat"
    )
    assert denied_l.status == "ACCESS_DENIED"
    denied_t = gw.invoke(
        "memory_read", {"learner_id": "learner_b1"}, actor=gateway_env["teacher_ha"], caller_workflow="assistant_chat"
    )
    assert denied_t.status == "ACCESS_DENIED"
    ok_t = gw.invoke(
        "memory_read", {"learner_id": "learner_a1"}, actor=gateway_env["teacher_ha"], caller_workflow="assistant_chat"
    )
    assert ok_t.status == "SUCCESS"


def test_save_attempt_cannot_overwrite_another_learners_attempt(gateway_env) -> None:
    """B5: an existing attempt_id is authorised against its real owner, not the optional learner_id arg."""
    gw: ToolGateway = gateway_env["gw"]
    sf = gateway_env["sf"]
    with db.session_scope(sf) as s:
        learner_a2 = get_actor_context("learner_a2", s)
        before = s.get(db.Attempt, "ATT-A1-R001")
        assert before is not None and before.learner_id == "learner_a1"
        before_band = before.overall_band

    res = gw.invoke(
        "save_attempt",
        {"attempt_id": "ATT-A1-R001", "uc_type": "uc04", "skill": "reading", "item_id": "R001",
         "status": "scored", "overall_band": 1.0},
        actor=learner_a2,
        caller_workflow="uc04",
    )
    assert res.status == "ACCESS_DENIED"
    with db.session_scope(sf) as s:
        after = s.get(db.Attempt, "ATT-A1-R001")
        assert after is not None and after.overall_band == before_band

    # The owner can still update their own attempt.
    ok = gw.invoke(
        "save_attempt",
        {"attempt_id": "ATT-A1-R001", "uc_type": "uc04", "skill": "reading", "item_id": "R001",
         "elapsed_seconds": 1234},
        actor=gateway_env["learner_a1"],
        caller_workflow="uc04",
    )
    assert ok.status == "SUCCESS"
