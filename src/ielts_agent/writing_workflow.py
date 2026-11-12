"""Checkpoint Writing assessment and resume it after an authorized approval."""

import logging
import sqlite3
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, StateSnapshot, interrupt

from .config import Settings
from .writing_store import WritingStore

LOGGER = logging.getLogger(__name__)


class ReviewError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


class WritingState(TypedDict):
    attempt_id: str


@dataclass
class ScoringContext:
    assess: Callable[[], dict]


def thread_config(attempt_id: str) -> dict:
    return {"configurable": {"thread_id": attempt_id}}


class WritingWorkflow:
    def __init__(self, store: WritingStore, checkpoint_path: Path, settings: Settings):
        self.store = store
        self.checkpoint_path = checkpoint_path
        self.settings = settings
        self.approval_lock = Lock()
        self.builder = StateGraph(WritingState, context_schema=ScoringContext)
        self.builder.add_node("score", self.score)
        self.builder.add_node("wait_for_approval", self.wait_for_approval)
        self.builder.add_node("publish", self.publish)
        self.builder.add_edge(START, "score")
        self.builder.add_edge("score", "wait_for_approval")
        self.builder.add_edge("wait_for_approval", "publish")
        self.builder.add_edge("publish", END)

    @contextmanager
    def graph(self):
        with SqliteSaver.from_conn_string(str(self.checkpoint_path)) as saver:
            yield self.builder.compile(checkpointer=saver)

    def setup(self) -> None:
        self.store.setup()
        with self.graph() as graph:
            for row in self.store.scoring_attempts():
                attempt_id = row["id"]
                snapshot = graph.get_state(thread_config(attempt_id))
                ready = bool(row["result_json"]) and self.is_waiting(snapshot, attempt_id)
                self.store.finish_scoring(attempt_id, ready=ready)

    @staticmethod
    def is_waiting(snapshot: StateSnapshot, attempt_id: str) -> bool:
        return (snapshot.values.get("attempt_id") == attempt_id
                and snapshot.next == ("wait_for_approval",) and bool(snapshot.interrupts))

    def score(self, state: WritingState, runtime: Runtime[ScoringContext]) -> dict:
        self.store.save_assessment(state["attempt_id"], runtime.context.assess())
        return {}

    def wait_for_approval(self, state: WritingState) -> dict:
        if interrupt({"attempt_id": state["attempt_id"], "status": "pending_review"}) is not True:
            raise ReviewError(409, "review_not_ready")
        row = self.store.attempt(state["attempt_id"])
        if row is None or row["approved_by"] is None:
            raise ReviewError(409, "review_not_ready")
        return {}

    def publish(self, state: WritingState) -> dict:
        self.store.publish(state["attempt_id"])
        return {}

    def run_scoring(self, attempt_id: str, assess: Callable[[], dict]) -> None:
        config = thread_config(attempt_id)
        with self.graph() as graph:
            try:
                graph.invoke({"attempt_id": attempt_id}, config, context=ScoringContext(assess), durability="sync")
            finally:
                ready = self.is_waiting(graph.get_state(config), attempt_id)
                self.store.finish_scoring(attempt_id, ready=ready)
        if not ready:
            raise ReviewError(503, "storage_unavailable")

    def approve_attempt(self, attempt_id: str, teacher: sqlite3.Row) -> None:
        with self.approval_lock:
            row = self.store.attempt(attempt_id)
            if row is None or row["class_id"] != teacher["class_id"]:
                raise ReviewError(404, "attempt_not_found")
            if row["status"] == "published":
                return
            if row["status"] != "pending_review":
                raise ReviewError(409, "review_not_ready")

            config = thread_config(attempt_id)
            try:
                with self.graph() as graph:
                    snapshot = graph.get_state(config)
                    if self.is_waiting(snapshot, attempt_id):
                        self.store.approve(attempt_id, teacher["id"])
                        graph.invoke(Command(resume=True), config, durability="sync")
                    elif row["approved_by"] is not None and snapshot.values.get("attempt_id") == attempt_id:
                        if snapshot.next == ("publish",):
                            graph.invoke(None, config, durability="sync")
                        elif not snapshot.next:
                            # The previous graph could stop after approval with this now-retired node queued.
                            checkpoint = graph.checkpointer.get(config)
                            if checkpoint and "branch:to:write_progress_note" in checkpoint["channel_values"]:
                                graph.update_state(config, {}, as_node="wait_for_approval")
                                graph.invoke(None, config, durability="sync")
            except Exception:
                LOGGER.warning("Could not resume Writing workflow for run %s", attempt_id)
                raise ReviewError(503, "storage_unavailable") from None

            if self.store.attempt(attempt_id)["status"] != "published":
                raise ReviewError(503, "storage_unavailable")
