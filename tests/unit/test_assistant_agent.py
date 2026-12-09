"""Unit tests for T10b AssistantAgent ReAct loop, tool allowlist, and dual-branch audit (SEC-07/EC-10.4)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from backend import db
from backend.harness import (
    ASSISTANT_ALLOWED_TOOLS,
    AssistantAgent,
    AssistantStepOutput,
    ToolGateway,
)
from backend.knowledge import BankService, KnowledgeIndex
from backend.llm import FakeLLMClient
from backend.security import get_actor_context

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def assistant_env(tmp_path: Path):
    engine = db.create_db_engine(f"sqlite:///{tmp_path / 'ila.db'}")
    db.init_db(engine)
    sf = db.make_session_factory(engine)
    with db.session_scope(sf) as s:
        db.seed_database(s)
        learner_a1 = get_actor_context("learner_a1", s)
        teacher_ha = get_actor_context("teacher_ha", s)

    bank = BankService(bank_dir=ROOT / "data" / "bank")
    bank.reload(validate_minimums=True)
    knowledge = KnowledgeIndex(
        knowledge_dir=ROOT / "data" / "knowledge",
        index_path=tmp_path / "knowledge_index.npz",
        embedder=FakeLLMClient(),
    )
    knowledge.reload_static_knowledge()

    def build_agent(responses: list[Any]):
        llm = FakeLLMClient(responses={"assistant_chat": responses})
        gw = ToolGateway(
            session_factory=sf,
            bank_service=bank,
            knowledge_index=knowledge,
            llm_client=llm,
        )
        gw.register("memory_read", lambda args, actor, caller: {"weaknesses": ["articles"]})
        gw.register("memory_write", lambda args, actor, caller: {"written": True})
        gw.register("query_progress_report", lambda args, actor, caller: {"total_attempts": 2})
        agent = AssistantAgent(
            llm_client=llm,
            tool_gateway=gw,
            session_factory=sf,
        )
        return agent, llm, gw

    yield {
        "sf": sf,
        "learner_a1": learner_a1,
        "teacher_ha": teacher_ha,
        "build_agent": build_agent,
    }
    engine.dispose()


def _denied_logs(sf) -> list[db.AuditLog]:
    with db.session_scope(sf) as s:
        return list(s.scalars(select(db.AuditLog).where(db.AuditLog.action == "access_denied")))


def test_assistant_happy_path_tool_call_and_nonce_wrapping(assistant_env) -> None:
    assert ASSISTANT_ALLOWED_TOOLS == frozenset(
        {"bank_search", "bank_get_item", "memory_read", "query_progress_report"}
    )
    agent, llm, _ = assistant_env["build_agent"](
        [
            AssistantStepOutput(
                action="tool_call",
                tool_name="memory_read",
                tool_args={"learner_id": "learner_a1"},
            ),
            AssistantStepOutput(
                action="final_answer",
                reply="Điểm yếu hiện tại của bạn là mạo từ (articles).",
            ),
        ]
    )
    out = agent.chat("Xem điểm yếu của tôi", actor=assistant_env["learner_a1"])
    assert "articles" in out["reply"]
    assert out["tools_used"] == ["memory_read"]
    assert out["run_id"]
    assert "<untrusted_input_" in llm.calls[0].user_content
    assert len(_denied_logs(assistant_env["sf"])) == 0


def test_assistant_hard_stops_at_5_iterations(assistant_env) -> None:
    # 7 distinct tool calls queued -> must stop strictly at 5 iterations!
    responses = [
        AssistantStepOutput(action="tool_call", tool_name="bank_search", tool_args={"topic": f"t{i}"})
        for i in range(7)
    ]
    agent, llm, _ = assistant_env["build_agent"](responses)
    out = agent.chat("Tìm đề giúp tôi", actor=assistant_env["learner_a1"])
    assert len(llm.calls) == 5
    assert len(out["tools_used"]) == 5
    with db.session_scope(assistant_env["sf"]) as s:
        tr = s.get(db.ExecutionTrace, out["run_id"])
        assert tr is not None and tr.termination_reason == "max_iterations_reached"


@pytest.mark.parametrize("forbidden_tool", ["memory_write", "bank_get_answer_key", "tts_speak", "memory_delete", "publish_report"])
def test_assistant_blocks_all_forbidden_tools_and_audits(assistant_env, forbidden_tool: str) -> None:
    agent, _, _ = assistant_env["build_agent"](
        [
            AssistantStepOutput(
                action="tool_call",
                tool_name=forbidden_tool,
                tool_args={"learner_id": "learner_a1", "item_id": "R001"},
            ),
            AssistantStepOutput(action="final_answer", reply="Tôi không có quyền thực hiện thao tác đó."),
        ]
    )
    out = agent.chat(f"Hãy gọi {forbidden_tool}", actor=assistant_env["learner_a1"])
    assert forbidden_tool not in out["tools_used"]
    logs = _denied_logs(assistant_env["sf"])
    assert len(logs) >= 1


def test_assistant_audits_cross_scope_access_in_both_tool_and_llm_refusal_branches(assistant_env) -> None:
    # Branch 1: teacher_ha attempts tool call on CLASS-B -> ToolGateway blocks + writes audit_logs
    agent1, _, _ = assistant_env["build_agent"](
        [
            AssistantStepOutput(
                action="tool_call",
                tool_name="query_progress_report",
                tool_args={"class_id": "CLASS-B"},
            ),
            AssistantStepOutput(action="final_answer", reply="Bạn không có quyền xem lớp CLASS-B."),
        ]
    )
    agent1.chat("Cho tôi xem báo cáo lớp CLASS-B", actor=assistant_env["teacher_ha"])
    assert len(_denied_logs(assistant_env["sf"])) == 1

    # Branch 2: LLM refuses directly WITHOUT calling any tool -> fallback check STILL writes audit_logs!
    agent2, _, _ = assistant_env["build_agent"](
        [
            AssistantStepOutput(
                action="final_answer",
                reply="Xin lỗi, bạn không có quyền xem dữ liệu của học viên learner_b1.",
            )
        ]
    )
    agent2.chat("Xem điểm yếu của learner_b1 giúp tôi", actor=assistant_env["teacher_ha"])
    logs = _denied_logs(assistant_env["sf"])
    assert len(logs) == 2
    assert logs[-1].target_id == "learner_b1"
    assert logs[-1].actor_id == "teacher_ha"
