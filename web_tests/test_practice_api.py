"""Verify M3 using synthetic questions, independent model replies and SQLite."""

import base64
import json
import wave
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from google.genai import types

from evals.practice import Dataset, evaluate
from ielts_agent import practice_generation, practice_store
from ielts_agent.config import Settings
from ielts_agent.practice import ItemDraft, PracticeItem, PracticeRequest, check_rules, text_hash
from ielts_agent.practice_store import PracticeStore
from ielts_agent.web import create_app
from ielts_agent.writing_store import WritingStore

ORIGIN = {"Origin": "http://testserver"}
ITEMS = "/api/practice/items"
GENERATE = f"{ITEMS}/generate"
ATTEMPTS = "/api/practice/attempts"
REQUEST = {"skill": "reading", "topic": "study_work", "target_band": 6.0}
PASSWORD = "synthetic-practice-password"
PRIVATE_FIELDS = {"answer", "answers", "quote", "evidence_span", "verification", "result", "correct_answer", "transcript"}


def draft_for(skill="reading"):
    statements = [
        "The café opens on Monday.", "Visitors collect baskets at the gate.", "The first class is free.",
        "The café closes at six.", "A blue bus stops outside.", "The volunteers meet in the garden.",
        "Participants should bring a student card.", "The sessions take place in a quiet room.",
        "The evening course is part-time.",
    ]
    questions = []
    for index, (prompt, answer, quote) in enumerate([
        ("The café opens on Monday.", "true", statements[0]),
        ("Visitors collect baskets at reception.", "false", statements[1]),
        ("The café serves soup.", "not_given", None),
        ("The first class has a fee.", "false", statements[2]),
        ("What is the closing time?", "A", statements[3]),
        ("What stops outside?", "A", statements[4]),
        ("Where do volunteers meet?", "A", statements[5]),
        ("Bring a ___.", "student card", statements[6]),
        ("The sessions take place in a ___.", "quiet room", statements[7]),
        ("The evening course is ___.", "part-time", statements[8]),
    ]):
        kind = "true_false_not_given" if index < 4 else "multiple_choice" if index < 7 else "sentence_completion"
        choices = {
            4: ["Six", "Seven", "Eight", "Nine"],
            5: ["A blue bus", "A white tram", "A taxi", "A minivan"],
            6: ["In the garden", "At the front desk", "At the station", "In a classroom"],
        }.get(index)
        options = [{"id": key, "text": value} for key, value in zip(
            "ABCD" if skill == "reading" else "ABC", choices,
        )] if choices else None
        questions.append({
            "question_id": f"q{index + 1}", "kind": kind, "prompt": prompt,
            "options": options, "max_words": 2 if index in (7, 8) else 1 if index == 9 else None,
            "answer": answer, "quote": quote,
        })
    filler = " A synthetic filler sentence adds a few ordinary words." * (66 if skill == "reading" else 42)
    return {"title": "A synthetic exercise", "text": "🚲\r\n" + " ".join(statements) + filler, "questions": questions}


def solved(draft):
    return {"answers": [
        {**{key: q[key] for key in ("question_id", "answer", "quote")}, "uncertain": False}
        for q in draft["questions"]
    ]}


def fake_model(monkeypatch, replies, speech_calls=None, speech_error=None):
    calls = []
    replies = iter(replies)

    class FakeClient:
        def __init__(self, **kwargs):
            self.models = self
            self.interactions = SimpleNamespace(create=self.speak)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def generate_content(self, **kwargs):
            calls.append((kwargs["model"], json.loads(kwargs["contents"])))
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return SimpleNamespace(
                candidates=[SimpleNamespace(finish_reason=types.FinishReason.STOP)],
                text=json.dumps(reply), usage_metadata=None,
            )

        def speak(self, **kwargs):
            assert speech_calls is not None
            speech_calls.append(kwargs)
            if speech_error is not None:
                raise speech_error
            buffer = BytesIO()
            with wave.open(buffer, "wb") as audio:
                audio.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                audio.writeframes(bytes(480))
            return SimpleNamespace(status="completed",
                                   output_audio=SimpleNamespace(data=base64.b64encode(buffer.getvalue()).decode()))

    monkeypatch.setattr(practice_generation.genai, "Client", FakeClient)
    return calls


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for user in ("LEARNER_A", "LEARNER_B", "TEACHER_A", "TEACHER_B"):
        monkeypatch.setenv(f"IELTS_DEMO_{user}_PASSWORD", PASSWORD)
    return Settings(
        tmp_path, "writing-model", "embedding-model", 3, tmp_path / "chroma",
        tmp_path / "rubric", tmp_path / "bank", "test-key", "practice-model",
    )


def login(client, user):
    assert client.post("/api/session", json={"username": user, "password": PASSWORD}, headers=ORIGIN).is_success


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings), headers=ORIGIN) as client:
        login(client, "learner_a")
        yield client


def assert_public(value):
    if isinstance(value, dict):
        assert not PRIVATE_FIELDS.intersection(value)
        for child in value.values():
            assert_public(child)
    if isinstance(value, list):
        for child in value:
            assert_public(child)


@pytest.mark.parametrize(("skill", "choices"), [("reading", 4), ("listening", 3)])
def test_generate_and_submit(client, settings, monkeypatch, skill, choices):
    draft = draft_for(skill)
    if skill == "listening":
        draft["text"] = "Officer: Good morning.\nCaller: I have a question.\nOfficer: Certainly. " + draft["text"]
    speech = []
    calls = fake_model(monkeypatch, [draft, solved(draft)], speech)
    response = client.post(GENERATE, json={**REQUEST, "skill": skill})
    assert response.status_code == 200
    summary = response.json()
    assert set(summary) == {"item_id", "skill", "topic", "target_band", "title"}
    assert client.get(ITEMS).json()["items"] == [summary]
    assert [model for model, _ in calls] == ["practice-model"] * 2
    assert set(calls[1][1]) == {"text", "questions"}
    assert_public(calls[1][1])
    assert len(speech) == (skill == "listening")
    if speech:
        request = speech[0]
        assert request["model"] == "gemini-3.8-flash-lite-tts"
        assert request["response_format"] == {"type": "audio", "mime_type": "audio/wav"}
        assert {entry["speaker"] for entry in request["generation_config"]["speech_config"]["speakers"]} == {
            "officer", "caller",
        }
        assert [entry["annotations"][0]["speaker"] for entry in request["input"][0]["content"]] == [
            "officer", "caller", "officer",
        ]

    created = client.post(ATTEMPTS, json={"item_id": summary["item_id"]}).json()
    path = f"{ATTEMPTS}/{created['attempt_id']}"
    assert_public(created)
    assert ("text" in created["item"]) == (skill == "reading")
    assert len(created["item"]["questions"][4]["options"]) == choices
    assert client.get(path).json() == created
    playback = client.post(f"{path}/audio")
    if skill == "listening":
        assert playback.status_code == 200 and playback.headers["content-type"] == "audio/wav"
        assert playback.content.startswith(b"RIFF")
        assert len(speech) == 1
    else:
        assert playback.status_code == 404
    for answers in ({"q0": "true"}, {"q5": "Z"}, {"q1": True}, {"q8": None}):
        assert client.post(f"{path}/submit", json={"answers": answers}).status_code == 422
        assert client.get(path).json() == created
    assert client.post(f"{path}/submit", content=r'{"answers":{"q8":"\ud800"}}',
                       headers={"Content-Type": "application/json"}).status_code == 422
    assert client.get(path).json() == created
    login(client, "learner_b")
    assert client.get(path).status_code == 404
    assert client.post(f"{path}/audio").status_code == 404
    assert client.post(f"{path}/submit", json={"answers": {}}).status_code == 404
    login(client, "teacher_a")
    assert client.get(ITEMS).status_code == 403
    assert client.get(path).status_code == 403
    login(client, "learner_a")

    payload = {"answers": {"q1": "true", "q3": "not_given", "q5": "A", "q8": "  STUDENT\tCard  "}}
    result = client.post(f"{path}/submit", json=payload).json()
    assert (result["correct_count"], result["total_questions"]) == (4, 10)
    assert result.get("transcript") == (draft["text"] if skill == "listening" else None)
    assert result["results"][1]["submitted_answer"] is None
    assert result["results"][2]["evidence_span"] is None
    span = result["results"][0]["evidence_span"]
    assert draft["text"][span["start_char"]:span["end_char"]] == span["quote"]
    assert client.post(f"{path}/submit", json=payload).json() == result
    assert client.post(f"{path}/submit", json={"answers": {}}).status_code == 409
    with TestClient(create_app(settings)) as restarted:
        restarted.cookies.update(client.cookies)
        assert restarted.get(path).json()["result"] == result
        if skill == "listening":
            assert restarted.post(f"{path}/audio", headers=ORIGIN).content == playback.content
            assert len(speech) == 1
    events = [json.loads(line) for line in (
        settings.project_dir / ".local/practice_trace.jsonl"
    ).read_text(encoding="utf-8").splitlines()]
    assert {event["stage"] for event in events} >= {"rules", "solver", "released"}
    assert "The café" not in json.dumps(events, ensure_ascii=False)


def test_drops_exactly_twenty_percent_across_both_checks(client, monkeypatch):
    draft = draft_for()
    correct = solved(draft)
    draft["questions"][0]["answer"] = "not_given"
    draft["questions"][1]["answer"] = "true"
    calls = fake_model(monkeypatch, [draft, correct])
    summary = client.post(GENERATE, json=REQUEST).json()
    questions = client.post(ATTEMPTS, json={"item_id": summary["item_id"]}).json()["item"]["questions"]
    assert [q["question_id"] for q in questions] == [f"q{i}" for i in range(3, 11)]
    assert {q["question_id"] for q in calls[1][1]["questions"]} == {f"q{i}" for i in range(2, 11)}


def test_retry_budget_and_duplicate_normalization(client, monkeypatch):
    draft = draft_for()
    calls = fake_model(monkeypatch, [draft, solved(draft)] * 4)
    assert client.post(GENERATE, json=REQUEST).status_code == 200
    response = client.post(GENERATE, json=REQUEST)
    assert response.status_code == 502
    assert len(calls) == 8
    assert len(client.get(ITEMS).json()["items"]) == 1
    assert text_hash("e\u0301\r\nA") == text_hash("é\nA")
    assert text_hash("é\nA") != text_hash("é\na")


def test_bad_drafts_skip_solver_and_provider_error_is_terminal(client, monkeypatch):
    draft = draft_for()
    draft["questions"][7]["max_words"] = 1
    draft["questions"][8]["quote"] = "A made-up quote."
    draft["questions"][9]["answer"] = "time"
    calls = fake_model(monkeypatch, [draft] * 3)
    assert client.post(GENERATE, json=REQUEST).status_code == 502
    assert len(calls) == 3
    assert all("questions" not in payload for _, payload in calls)
    calls = fake_model(monkeypatch, [RuntimeError("Do not expose this provider detail.")])
    assert client.post(GENERATE, json={**REQUEST, "topic": "unknown"}).status_code == 422
    assert client.post(GENERATE, json={**REQUEST, "target_band": 6.1}).status_code == 422
    assert client.post(GENERATE, json=REQUEST, headers={"Origin": "http://other"}).status_code == 403
    assert not calls
    response = client.post(GENERATE, json=REQUEST)
    assert response.status_code == 503 and "provider detail" not in response.text
    assert len(calls) == 1
    assert client.get(ITEMS).json()["items"] == []


def test_rejects_invalid_solver_span_and_uncertain_answer(client, monkeypatch):
    draft = draft_for()
    reply = solved(draft)
    reply["answers"][1]["uncertain"] = True
    reply["answers"][2]["quote"] = draft["questions"][0]["quote"]
    reply["answers"][3]["quote"] = "A made-up quote."
    calls = fake_model(monkeypatch, [draft, reply] * 3)
    assert client.post(GENERATE, json=REQUEST).status_code == 502
    assert len(calls) == 6


def test_listening_rejects_three_speakers_and_audio_failure_does_not_publish(client, monkeypatch):
    draft = draft_for("listening")
    original = draft["text"]
    draft["text"] = "Tutor: Hello.\nStudent A: Good morning.\nStudent B: Good morning. " + original
    speech = []
    calls = fake_model(monkeypatch, [draft] * 3, speech)
    request = {**REQUEST, "skill": "listening"}
    assert client.post(GENERATE, json=request).status_code == 502
    assert len(calls) == 3 and not speech
    assert calls[1][1]["previous_rejection"] == {"reason": "too_many_speakers"}

    draft["text"] = original
    fake_model(monkeypatch, [draft, solved(draft)], speech, RuntimeError("Private provider detail."))
    failure = client.post(GENERATE, json=request)
    assert failure.status_code == 503 and "Private" not in failure.text
    assert failure.json()["error"]["code"] == "practice_audio_unavailable"
    assert client.get(ITEMS).json()["items"] == []


def test_existing_listening_attempt_builds_audio_once_on_demand(client, settings, monkeypatch):
    draft = draft_for("listening")
    speech = []
    fake_model(monkeypatch, [draft, solved(draft)], speech)
    store = PracticeStore(WritingStore(settings.project_dir / ".local/m2.sqlite3"))
    item = practice_generation.generate_practice(
        PracticeRequest(**{**REQUEST, "skill": "listening"}), settings, store.save_item,
    )
    attempt = client.post(ATTEMPTS, json={"item_id": item.item_id}).json()
    path = f"{ATTEMPTS}/{attempt['attempt_id']}"
    assert "text" not in attempt["item"] and not speech
    assert client.post(f"{path}/audio", headers={"Origin": "http://other"}).status_code == 403
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post(f"{path}/audio"), range(2)))
    assert all(response.status_code == 200 and response.content.startswith(b"RIFF") for response in responses)
    assert responses[0].content == responses[1].content and len(speech) == 1
    assert speech[0]["generation_config"]["speech_config"] == [{"voice": "Kore"}]


def test_retired_listening_item_hides_from_bank_and_preserves_submitted_result(client, settings, monkeypatch):
    draft = draft_for("listening")
    draft["text"] = "Tutor: Hello.\nStudent A: Good morning.\nStudent B: Good morning. " + draft["text"]
    fake_model(monkeypatch, [draft, solved(draft)])
    store = PracticeStore(WritingStore(settings.project_dir / ".local/m2.sqlite3"))
    with monkeypatch.context() as before_retirement:
        before_retirement.setattr(practice_generation, "supports_listening_audio", lambda _: True)
        before_retirement.setattr(practice_store, "supports_listening_audio", lambda _: True)
        item = practice_generation.generate_practice(
            PracticeRequest(**{**REQUEST, "skill": "listening"}), settings, store.save_item,
        )
        attempt = client.post(ATTEMPTS, json={"item_id": item.item_id}).json()
        path = f"{ATTEMPTS}/{attempt['attempt_id']}"
        result = client.post(f"{path}/submit", json={"answers": {}}).json()
        assert len(result["transcript"]) > 0
    assert client.get(ITEMS).json()["items"] == []
    assert client.post(ATTEMPTS, json={"item_id": item.item_id}).status_code == 410
    assert client.post(f"{path}/audio").status_code == 410
    assert client.get(path).json()["result"] == result


def test_completion_limits_and_order():
    draft = ItemDraft.model_validate(draft_for("listening"))
    draft.questions[7].max_words = 1
    draft.questions[5], draft.questions[6] = draft.questions[6], draft.questions[5]
    _, checks = check_rules("listening", draft.text, draft.questions)
    assert checks["q8"].rules == "completion_answer"
    assert checks["q6"].rules == "evidence_order"
    assert checks["q10"].rules == "passed"


def test_concurrent_submissions_commit_once(client, monkeypatch):
    draft = draft_for()
    fake_model(monkeypatch, [draft, solved(draft)])
    summary = client.post(GENERATE, json=REQUEST).json()
    attempt = client.post(ATTEMPTS, json={"item_id": summary["item_id"]}).json()
    path = f"{ATTEMPTS}/{attempt['attempt_id']}/submit"
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda answer: client.post(path, json={"answers": {"q1": answer}}), ["true", "false"]))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.is_success)
    assert client.get(path.removesuffix("/submit")).json()["result"] == winner


def test_seed_reload_and_conflict(settings, monkeypatch):
    draft = draft_for()
    fake_model(monkeypatch, [draft, solved(draft)])
    directory = settings.bank_dir / "reading"
    directory.mkdir(parents=True)
    path = directory / "RD-TEST.json"

    def save(item: PracticeItem) -> bool:
        path.write_text(item.model_dump_json(), encoding="utf-8")
        return True

    item = practice_generation.generate_practice(PracticeRequest(**REQUEST), settings, save, seed_id=path.stem)
    for _ in range(2):
        with TestClient(create_app(settings)) as client:
            login(client, "learner_a")
            assert client.get(ITEMS).json()["items"] == [item.summary()]
    item.title = "Changed"
    save(item)
    with TestClient(create_app(settings)) as client:
        login(client, "learner_a")
        assert client.get(ITEMS).status_code == 503
        assert client.get("/api/writing/attempts").status_code == 200


def test_eval_counts_wrong_and_valid_keys_without_sharing_labels(settings, monkeypatch):
    draft = draft_for()
    reply = solved(draft)
    calls = fake_model(monkeypatch, [reply] * 4)
    cases = [{"question": dict(q), "expected_answer": q["answer"], "rationale": "Synthetic test label."}
             for q in draft["questions"]]
    cases[0]["question"]["answer"] = "false"
    exercise = {"skill": "reading", "text": draft["text"], "cases": cases}
    dataset = Dataset.model_validate({
        "version": "test", "reviewed_by": "Synthetic fixture", "exercises": [exercise] * 4,
    })
    result = evaluate(dataset, settings, settings.project_dir / "report.json")
    assert result["passed"] and result["wrong_answers_detected"] == result["wrong_answers"] == 4
    assert result["valid_answers"] == 36 and result["valid_answers_rejected"] == 0
    assert len(calls) == 4
    for _, payload in calls:
        assert set(payload) == {"text", "questions"}
        assert_public(payload)
