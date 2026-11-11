"""Verify the Web contract with synthetic rubric text and model replies."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import anyio
import pytest
from fastapi.testclient import TestClient
from google.genai import types

from ielts_agent import assessment
from ielts_agent.config import DESCRIPTORS_URL, RUBRIC_VERSION, Settings
from ielts_agent.retrieval import DescriptorContext
from ielts_agent.rubric import DescriptorChunk, descriptor_id
from ielts_agent.schemas import DISCLAIMER, criteria_for_task
from ielts_agent.web import AssessmentStream, create_app

ROOT = Path(__file__).resolve().parents[1]
ESSAY = "🚲 Hà Nội\r\nPeople uses bicycles.\nThe city needs safer roads. "
QUOTE = "People uses bicycles."
ASSESSMENTS = "/api/writing/assessments"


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
def settings(tmp_path):
    return Settings(
        ROOT, "test-model", "test-embedding", 3, tmp_path / "chroma", tmp_path / "rubric",
        ROOT / "data" / "bank", "test-key",
    )


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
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
        missing = client.get("/api/writing/items/WT1-001")
        assert missing.status_code == 503
        assert missing.json()["error"]["code"] == "bank_unavailable"
        (item_dir / "question.json").write_bytes(original.read_bytes())
        response = client.post(ASSESSMENTS, json={"item_id": "WT1-001", "essay_text": ESSAY})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "bank_unavailable"
    with TestClient(create_app(replace(settings, api_key=""))) as client:
        response = client.post(ASSESSMENTS, json={"item_id": "WT2-001", "essay_text": ESSAY})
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
    assert calls[0]["submission_data"]["essay_text"] == calls[-1]["essay_text"] == ESSAY
    assert "repair_data" in calls[1]
    result = stream[-1]
    assert result["type"] == "result"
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
