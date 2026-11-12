"""Verify the Web contract with synthetic rubric text and model replies."""

import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import anyio
import pytest
from fastapi.testclient import TestClient
from google.genai import types
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from ielts_agent import assessment
from ielts_agent import writing_store
from ielts_agent.config import DESCRIPTORS_URL, RUBRIC_VERSION, Settings
from ielts_agent.retrieval import DescriptorContext
from ielts_agent.rubric import DescriptorChunk, descriptor_id
from ielts_agent.schemas import DISCLAIMER, criteria_for_task
from ielts_agent.web import AssessmentStream, create_app
from ielts_agent.writing_store import WritingStore, utc_text
from ielts_agent.writing_workflow import WritingState, thread_config

ROOT = Path(__file__).resolve().parents[1]
ESSAY = "🚲 Hà Nội\r\nPeople uses bicycles.\nThe city needs safer roads. "
QUOTE = "People uses bicycles."
ASSESSMENTS = "/api/writing/assessments"
ATTEMPTS = "/api/writing/attempts"
REPORT = "/api/writing/weekly-report"
ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "synthetic-test-password"


def make_context(task: str) -> DescriptorContext:
    chunks = tuple(
        DescriptorChunk(
            chunk_id=descriptor_id(task, criterion, band),
            test_part=task, criterion=criterion, band=band, version=RUBRIC_VERSION,
            source_url=DESCRIPTORS_URL, source_page=3 if task == "task1" else 7,
            text=f"Synthetic descriptor for {task}, {criterion} and band {band}.",
        )
        for criterion in criteria_for_task(task)
        for band in (5, 6)
    )
    return DescriptorContext(task, RUBRIC_VERSION, chunks, "Synthetic rules.", "Synthetic criteria.")


def draft_for(task: str, quote: str) -> dict:
    context = make_context(task)
    return {"criteria": [
        {
            "criterion": chunk.criterion,
            "band": chunk.band,
            "evidence": [{"quote": quote}],
            "descriptor_refs": [chunk.chunk_id],
            "descriptor_quotes": [{"chunk_id": chunk.chunk_id, "quote": chunk.text}],
            "comment": "Synthetic feedback.",
        }
        for chunk in context.descriptors if chunk.band == 6
    ]}


def fake_generation(monkeypatch, replies):
    calls = []
    pending = iter(replies)

    class FakeClient:
        def __init__(self, **kwargs):
            self.models = self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def generate_content(self, **kwargs):
            calls.append(json.loads(kwargs["contents"]))
            reply = next(pending)
            if isinstance(reply, Exception):
                raise reply
            return SimpleNamespace(
                candidates=[SimpleNamespace(finish_reason=types.FinishReason.STOP)],
                text=json.dumps(reply),
            )

    monkeypatch.setattr(assessment.genai, "Client", FakeClient)
    return calls


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for username in ("learner_a", "teacher_a", "learner_b", "teacher_b"):
        monkeypatch.setenv(f"IELTS_DEMO_{username.upper()}_PASSWORD", PASSWORD)
    return Settings(
        tmp_path, "test-model", "test-embedding", 3, tmp_path / "chroma", tmp_path / "rubric",
        ROOT / "data" / "bank", "test-key",
    )


def login_as(client, username):
    response = client.post("/api/session", json={"username": username, "password": PASSWORD}, headers=ORIGIN)
    assert response.status_code == 200
    assert response.json()["username"] == username
    return response


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        test_client.headers.update(ORIGIN)
        login_as(test_client, "learner_a")
        yield test_client


def events(response):
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/jsonl"
    return [json.loads(line) for line in response.text.splitlines()]


def test_lists_items_and_preserves_combined_table_order(client):
    response = client.get("/api/writing/items")
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 20
    assert [item["item_id"] for item in items] == sorted(item["item_id"] for item in items)
    assert items[0]["label"] == "Monthly bike-sharing journeys in three fictional cities"
    assert items[10]["label"] == "education_and_practical_skills"
    combined = client.get("/api/writing/items/WT1-009").json()
    assert combined["question_type"] == "bar_chart_and_table"
    assert combined["title"] == "Broadband access and speed in a fictional province"
    assert list(combined["task_data"]) == ["data", "table"]
    for name, table in combined["task_data"].items():
        original = ROOT / "data/bank/writing_task_1/WT1-009" / ("data.csv" if name == "data" else "table.csv")
        assert table["columns"] == original.read_text(encoding="utf-8-sig").splitlines()[0].split(",")
    assert client.get("/api/writing/items/WT2-001").json()["task_data"] is None


@pytest.mark.parametrize(("payload", "status", "code"), [
    ({"item_id": "WT2-001", "essay_text": " \n\t"}, 422, "invalid_request"),
    ({"item_id": "wt2-001", "essay_text": ESSAY}, 422, "invalid_request"),
    ({"item_id": "WT2-１２３", "essay_text": ESSAY}, 422, "invalid_request"),
    ({"item_id": "WT2-999", "essay_text": ESSAY}, 404, "item_not_found"),
    ({"item_id": "WT2-001", "essay_text": 123}, 422, "invalid_request"),
    ({"item_id": "WT2-001", "essay_text": ESSAY, "task_type": "task1"}, 422, "invalid_request"),
])
def test_rejects_invalid_requests_before_streaming(client, payload, status, code):
    response = client.post(ASSESSMENTS, json=payload)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert ESSAY.strip() not in response.text


def test_malformed_json_and_unknown_item(client):
    response = client.post(ASSESSMENTS, content=b"{", headers={"Content-Type": "application/json"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"
    assert client.get("/api/writing/items/WT2-999").status_code == 404
    assert client.get("/api/writing/items/WT3-001").status_code == 422


def test_unavailable_bank_and_missing_key(settings, tmp_path):
    item_dir = tmp_path / "writing_task_1" / "WT1-001"
    item_dir.mkdir(parents=True)
    original = settings.bank_dir / "writing_task_1" / "WT1-001" / "question.json"
    with TestClient(create_app(replace(settings, bank_dir=tmp_path))) as client:
        login_as(client, "learner_a")
        missing = client.get("/api/writing/items/WT1-001")
        assert missing.status_code == 503
        assert missing.json()["error"]["code"] == "bank_unavailable"
        (item_dir / "question.json").write_bytes(original.read_bytes())
        response = client.post(ASSESSMENTS, json={"item_id": "WT1-001", "essay_text": ESSAY}, headers=ORIGIN)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "bank_unavailable"
    with TestClient(create_app(replace(settings, api_key=""))) as client:
        login_as(client, "learner_a")
        response = client.post(ASSESSMENTS, json={"item_id": "WT2-001", "essay_text": ESSAY}, headers=ORIGIN)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "assessment_unavailable"


def test_missing_index_never_calls_model(client, monkeypatch):
    calls = fake_generation(monkeypatch, [])
    stream = events(client.post(ASSESSMENTS, json={"item_id": "WT2-001", "essay_text": ESSAY}))
    assert [event["type"] for event in stream] == ["progress", "error"]
    assert stream[-1]["error"]["code"] == "rubric_unavailable"
    assert not calls


def test_model_failure_is_terminal_and_redacts_details(client, monkeypatch):
    monkeypatch.setattr(assessment, "retrieve_descriptors", lambda task, _: make_context(task))
    calls = fake_generation(monkeypatch, [RuntimeError("Private provider response and credentials")])
    stream = events(client.post(ASSESSMENTS, json={"item_id": "WT2-001", "essay_text": ESSAY}))
    assert [event["type"] for event in stream] == ["progress", "progress", "error"]
    assert stream[-1]["error"]["code"] == "assessment_failed"
    assert "Private" not in json.dumps(stream)
    assert len(calls) == 1
    [failed] = client.get(ATTEMPTS).json()["attempts"]
    assert failed["status"] == "failed"
    assert "assessment" not in client.get(f"{ATTEMPTS}/{failed['attempt_id']}").json()


@pytest.mark.parametrize(("item_id", "task", "page"), [("WT1-001", "task1", 3), ("WT2-001", "task2", 7)])
def test_validated_assessment_keeps_exact_evidence_and_retrieved_sources(client, monkeypatch, item_id, task, page):
    monkeypatch.setattr(assessment, "retrieve_descriptors", lambda task, _: make_context(task))
    calls = fake_generation(monkeypatch, [
        draft_for(task, "Not a quote in this essay."),
        draft_for(task, QUOTE),
        {"corrections": [{
            "original": "uses", "suggestion": "use", "reason": "Use the plural verb form.",
            "category": "grammar", "context": QUOTE,
        }]},
    ])
    stream = events(client.post(ASSESSMENTS, json={"item_id": item_id, "essay_text": ESSAY}))
    assert [(event["stage"], event.get("phase"), event.get("attempt")) for event in stream[:-1]] == [
        ("retrieving_rubric", None, None),
        ("generating", "scoring", 1), ("validating", "scoring", 1),
        ("repairing", "scoring", 2), ("validating", "scoring", 2),
        ("generating", "corrections", 1), ("validating", "corrections", 1),
    ]
    assert calls[0]["submission_data"]["essay_text"] == calls[2]["essay_text"] == ESSAY
    assert "repair_data" in calls[1]
    attempt_id = stream[-1]["attempt_id"]
    assert stream[-1] == {"type": "pending_review", "attempt_id": attempt_id, "status": "pending_review"}
    path = f"{ATTEMPTS}/{attempt_id}"
    waiting = client.get(path).json()
    assert waiting["status"] == "pending_review"
    assert {"assessment", "essay_text", "rubric_sources"}.isdisjoint(waiting)
    assert client.get(REPORT).json()["attempt_count"] == 0
    login_as(client, "teacher_a")
    assert client.get(path).json()["source"] == "AI estimate"
    assert client.post(f"{path}/approve").status_code == 200
    login_as(client, "learner_a")
    result = client.get(path).json()
    assert result["source"] == "Teacher reviewed"
    assert result["essay_text"] == ESSAY
    answer = result["assessment"]
    assert answer["task_type"] == task
    assert answer["item_id"] == item_id
    assert answer["essay_sha256"] == hashlib.sha256(ESSAY.encode()).hexdigest()
    assert answer["overall_band"] == 6 and answer["disclaimer"] == DISCLAIMER
    assert {criterion["criterion"] for criterion in answer["criteria"]} == set(criteria_for_task(task))
    references = set()
    for criterion in answer["criteria"]:
        [evidence] = criterion["evidence"]
        assert evidence["start_char"] == ESSAY.index(QUOTE)
        assert evidence["quote"] == ESSAY[evidence["start_char"]:evidence["end_char"]] == QUOTE
        references.update(criterion["descriptor_refs"])
    assert result["rubric_sources"] == {
        chunk_id: {"source_url": DESCRIPTORS_URL, "source_page": page} for chunk_id in references
    }
    [correction] = answer["corrections"]
    assert ESSAY[correction["start_char"]:correction["end_char"]] == "uses"


def submit_sample(client):
    return events(client.post(ASSESSMENTS, json={"item_id": "WT2-001", "essay_text": ESSAY}, headers=ORIGIN))[-1][
        "attempt_id"
    ]


def test_session_and_origin(settings):
    with TestClient(create_app(settings)) as client:
        assert client.get(ATTEMPTS).status_code == 401
        bad = {"username": "learner_a", "password": "wrong"}
        assert client.post("/api/session", json=bad).status_code == 403
        assert client.post("/api/session", json=bad, headers=ORIGIN).status_code == 401
        session = login_as(client, "learner_a")
        assert "HttpOnly" in session.headers["set-cookie"] and "SameSite=lax" in session.headers["set-cookie"]
        token = client.cookies.get("ielts_session")
        assert client.get("/api/session").headers["cache-control"] == "no-store"
        assert client.post(ASSESSMENTS, json={"item_id": "WT2-001", "essay_text": ESSAY},
                           headers={"Origin": "https://other.example"}).status_code == 403
        assert client.delete("/api/session", headers=ORIGIN).status_code == 204
        client.cookies.set("ielts_session", token)
        assert client.get("/api/session").status_code == 401
        with WritingStore(settings.project_dir / ".local/m2.sqlite3").connect() as db:
            hashes = [row[0] for row in db.execute("SELECT password_hash FROM users")]
            assert len(set(hashes)) == 4 and all(PASSWORD not in value for value in hashes)


def test_checkpoint_recovery_scope_and_repeated_approval(settings, monkeypatch):
    monkeypatch.setattr(assessment, "retrieve_descriptors", lambda task, _: make_context(task))
    calls = fake_generation(monkeypatch, [draft_for("task2", QUOTE), {"corrections": []}])
    store = WritingStore(settings.project_dir / ".local/m2.sqlite3")
    with TestClient(create_app(settings)) as client:
        login_as(client, "learner_a")
        attempt_id = submit_sample(client)
        path = f"{ATTEMPTS}/{attempt_id}"
        assert client.post(f"{path}/approve", headers=ORIGIN).status_code == 403
        # Simulate a crash after saving the interrupt and before updating the attempt status.
        with store.connect() as db:
            db.execute("UPDATE writing_attempts SET status = 'scoring' WHERE id = ?", (attempt_id,))
        session_token = client.cookies.get("ielts_session")

    with TestClient(create_app(settings)) as client:
        client.cookies.set("ielts_session", session_token)
        assert client.get(path).json()["status"] == "pending_review"
        client.cookies.clear()
        login_as(client, "learner_b")
        assert client.get(path).status_code == 404
        assert client.get(ATTEMPTS).json()["attempts"] == []
        login_as(client, "teacher_b")
        assert client.get(ATTEMPTS).json()["attempts"] == []
        assert client.get(path).status_code == 404
        assert client.post(f"{path}/approve", headers=ORIGIN).status_code == 404
        assert client.post(ASSESSMENTS, json={"item_id": "WT2-001", "essay_text": ESSAY}, headers=ORIGIN).status_code == 403
        login_as(client, "teacher_a")
        assert [row["attempt_id"] for row in client.get(ATTEMPTS).json()["attempts"]] == [attempt_id]

        def approve(_):
            return client.post(f"{path}/approve", headers=ORIGIN)

        with ThreadPoolExecutor(max_workers=2) as workers:
            for response in workers.map(approve, range(2)):
                assert response.status_code == 200
                assert response.json() == {"attempt_id": attempt_id, "status": "published"}
        assert client.get(ATTEMPTS).json()["attempts"] == []
        login_as(client, "learner_a")
        report = client.get(REPORT).json()
        assert report["attempt_count"] == 1 and report["average_band"] == 6
        assert report["attempts"][0]["attempt_id"] == attempt_id

    assert len(calls) == 2
    with store.connect() as db:
        assert [tuple(row) for row in db.execute("SELECT action, actor_id FROM writing_audit ORDER BY id")] == [
            ("approved", store.attempt(attempt_id)["approved_by"]), ("published", store.attempt(attempt_id)["approved_by"]),
        ]


def test_resume_after_publication_failure_reuses_decision(settings, monkeypatch):
    monkeypatch.setattr(assessment, "retrieve_descriptors", lambda task, _: make_context(task))
    calls = fake_generation(monkeypatch, [draft_for("task2", QUOTE), {"corrections": []}])
    with TestClient(create_app(settings)) as client:
        login_as(client, "learner_a")
        attempt_id = submit_sample(client)
        login_as(client, "teacher_a")
        with monkeypatch.context() as patch:
            def interrupted(*args):
                raise OSError("Synthetic interruption before publication")

            patch.setattr(WritingStore, "publish", interrupted)
            assert client.post(f"{ATTEMPTS}/{attempt_id}/approve", headers=ORIGIN).status_code == 503

    with TestClient(create_app(settings)) as client:
        login_as(client, "teacher_a")
        assert client.post(f"{ATTEMPTS}/{attempt_id}/approve", headers=ORIGIN).status_code == 200
    assert len(calls) == 2
    with WritingStore(settings.project_dir / ".local/m2.sqlite3").connect() as db:
        assert [row["action"] for row in db.execute("SELECT action FROM writing_audit ORDER BY id")] == ["approved", "published"]


def test_missing_checkpoint_keeps_result_unpublished_and_interrupted_scoring_fails(settings, monkeypatch):
    monkeypatch.setattr(assessment, "retrieve_descriptors", lambda task, _: make_context(task))
    calls = fake_generation(monkeypatch, [draft_for("task2", QUOTE), {"corrections": []}])
    local = settings.project_dir / ".local"
    store = WritingStore(local / "m2.sqlite3")
    with TestClient(create_app(settings)) as client:
        login_as(client, "learner_a")
        attempt_id = submit_sample(client)
        learner = store.user_for_token(client.cookies.get("ielts_session"))
        interrupted_id = store.create_attempt(learner, "WT2-001", ESSAY)
    with sqlite3.connect(local / "m2_checkpoints.sqlite3") as db:
        db.execute("DELETE FROM checkpoints WHERE thread_id = ?", (attempt_id,))

    with TestClient(create_app(settings)) as client:
        login_as(client, "teacher_a")
        assert client.post(f"{ATTEMPTS}/{attempt_id}/approve", headers=ORIGIN).status_code == 503
        login_as(client, "learner_a")
        waiting = client.get(f"{ATTEMPTS}/{attempt_id}").json()
        assert waiting["status"] == "pending_review" and "assessment" not in waiting
        assert client.get(f"{ATTEMPTS}/{interrupted_id}").json()["status"] == "failed"
        assert client.get(REPORT).json()["attempt_count"] == 0
    assert len(calls) == 2
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM writing_audit").fetchone()[0] == 0


def test_approval_resumes_checkpoint_before_retired_node(settings, monkeypatch):
    monkeypatch.setattr(assessment, "retrieve_descriptors", lambda task, _: make_context(task))
    calls = fake_generation(monkeypatch, [draft_for("task2", QUOTE), {"corrections": []}])
    local = settings.project_dir / ".local"
    store = WritingStore(local / "m2.sqlite3")
    with TestClient(create_app(settings)) as client:
        login_as(client, "learner_a")
        attempt_id = submit_sample(client)

    # Save an approval and a checkpoint from the old graph, interrupted before the removed step.
    with store.connect() as db:
        teacher_id = db.execute("SELECT id FROM users WHERE username = 'teacher_a'").fetchone()[0]
    store.approve(attempt_id, teacher_id)
    config = thread_config(attempt_id)
    builder = StateGraph(WritingState)
    for node in ("wait_for_approval", "write_progress_note", "publish"):
        builder.add_node(node, lambda state: {})
    builder.add_edge(START, "wait_for_approval")
    builder.add_edge("wait_for_approval", "write_progress_note")
    builder.add_edge("write_progress_note", "publish")
    builder.add_edge("publish", END)
    with SqliteSaver.from_conn_string(str(local / "m2_checkpoints.sqlite3")) as saver:
        old_graph = builder.compile(checkpointer=saver)
        old_graph.update_state(config, {}, as_node="wait_for_approval")
        assert old_graph.get_state(config).next == ("write_progress_note",)

    with TestClient(create_app(settings)) as client:
        login_as(client, "teacher_a")
        response = client.post(f"{ATTEMPTS}/{attempt_id}/approve", headers=ORIGIN)
        assert response.status_code == 200
        assert response.json() == {
            "attempt_id": attempt_id, "status": "published",
        }
    assert len(calls) == 2
    with store.connect() as db:
        assert [row["action"] for row in db.execute("SELECT action FROM writing_audit ORDER BY id")] == ["approved", "published"]


def test_week_boundaries_and_report_without_gemini_after_restart(settings, monkeypatch):
    now = datetime(2026, 11, 11, tzinfo=UTC)
    monkeypatch.setattr(writing_store, "utc_now", lambda: now)
    monkeypatch.setattr(assessment, "retrieve_descriptors", lambda task, _: make_context(task))
    fake_generation(monkeypatch, [draft_for("task2", QUOTE), {"corrections": []}])
    store = WritingStore(settings.project_dir / ".local/m2.sqlite3")
    with TestClient(create_app(settings)) as client:
        login_as(client, "learner_a")
        attempt_id = submit_sample(client)
        assert client.get(REPORT).json() == {
            "week_start": "2026-11-09", "week_end_exclusive": "2026-11-16", "attempt_count": 0,
            "average_band": None, "attempts": [],
        }
        source = store.attempt(attempt_id)
        with store.connect() as db:
            db.execute("ALTER TABLE writing_attempts ADD COLUMN progress_note TEXT")
            learner_b = db.execute("SELECT id FROM users WHERE username = 'learner_b'").fetchone()[0]
            teacher = db.execute("SELECT id FROM users WHERE username = 'teacher_a'").fetchone()[0]
            rows = [
                (source["learner_id"], datetime(2026, 11, 8, 16, 59, 59, tzinfo=UTC)),
                *[(source["learner_id"], datetime(2026, 11, 8, 17, i, tzinfo=UTC)) for i in range(6)],
                (learner_b, now),
                (source["learner_id"], datetime(2026, 11, 15, 17, tzinfo=UTC)),
            ]
            for index, (learner_id, date) in enumerate(rows):
                stamp = utc_text(date)
                db.execute("""INSERT INTO writing_attempts
                           (id, learner_id, class_id, item_id, essay_text, submitted_at, status,
                            result_json, approved_by, approved_at, published_at, progress_note)
                           VALUES (?, ?, 'a', 'WT2-001', ?, ?, 'published', ?, ?, ?, ?, 'Legacy note')""",
                           (f"history-{index}", learner_id, ESSAY, stamp, source["result_json"], teacher, stamp, stamp))

    def unexpected_gemini_call(**kwargs):
        pytest.fail("Approval and weekly reporting must not initialize Gemini.")

    monkeypatch.setattr(assessment.genai, "Client", unexpected_gemini_call)
    with TestClient(create_app(replace(settings, api_key=""))) as client:
        login_as(client, "teacher_a")
        assert client.post(f"{ATTEMPTS}/{attempt_id}/approve", headers=ORIGIN).status_code == 200
        login_as(client, "learner_a")
        report = client.get(REPORT).json()
        assert report["attempt_count"] == 7 and report["average_band"] == 6
        assert {row["source"] for row in report["attempts"]} == {"Teacher reviewed"}
        assert set(report) == {"week_start", "week_end_exclusive", "attempt_count", "average_band", "attempts"}
        assert {entry["attempt_id"] for entry in report["attempts"]} == {attempt_id, *(f"history-{i}" for i in range(1, 7))}


def test_disconnected_stream_stops_before_next_model_call():
    allow_worker_to_continue = Event()
    worker_finished = Event()
    model_calls = []

    def worker(emit):
        try:
            model_calls.append("scoring")
            emit({"type": "progress", "stage": "generating", "phase": "scoring", "attempt": 1})
            assert allow_worker_to_continue.wait(timeout=5)
            emit({"type": "progress", "stage": "generating", "phase": "corrections", "attempt": 1})
            model_calls.append("corrections")
        finally:
            worker_finished.set()

    async def disconnect_after_progress():
        received_progress = anyio.Event()

        async def send(message):
            if message["type"] == "http.response.body" and message["body"]:
                received_progress.set()

        async def receive():
            await received_progress.wait()
            return {"type": "http.disconnect"}

        with anyio.fail_after(5):
            await AssessmentStream(worker)({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send)
            allow_worker_to_continue.set()
            assert await anyio.to_thread.run_sync(worker_finished.wait, 5)

    anyio.run(disconnect_after_progress)
    assert model_calls == ["scoring"]
