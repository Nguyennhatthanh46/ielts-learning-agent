"""Unit tests for T06 (backend/llm.py): GeminiClient retry/embed/TTS & thread-safe FakeLLMClient."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
import wave

from google.genai import errors as genai_errors
import httpx
import numpy as np
from pydantic import BaseModel, ValidationError
import pytest

from backend.config import Settings
from backend.llm import (
    CompositeLLMClient,
    GroqClient,
    build_llm_client,
    FakeLLMClient,
    GeminiClient,
    LLMClientProtocol,
    LLMTransportError,
    TTS_CHANNELS,
    TTS_SAMPLE_RATE,
    TTS_SAMPLE_WIDTH,
    TTS_SILENCE_MS,
)
from backend.schemas import WritingLLMOutput


class SimpleEcho(BaseModel):
    answer: str
    score: int


def _make_wav_bytes(pcm_bytes: bytes) -> bytes:
    """Wrap raw 24kHz 16-bit mono PCM bytes inside a standard RIFF WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(TTS_CHANNELS)
        wf.setsampwidth(TTS_SAMPLE_WIDTH)
        wf.setframerate(TTS_SAMPLE_RATE)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _make_tts_response(audio_bytes: bytes) -> Any:
    part = SimpleNamespace(inline_data=SimpleNamespace(data=audio_bytes))
    return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])


def _make_structured_response(
    *,
    parsed: Any = None,
    text: str | None = None,
    tokens_in: int = 120,
    tokens_out: int = 40,
    cached: int = 80,
) -> Any:
    return SimpleNamespace(
        parsed=parsed,
        text=text,
        usage_metadata=SimpleNamespace(
            prompt_token_count=tokens_in,
            candidates_token_count=tokens_out,
            cached_content_token_count=cached,
        ),
    )


class _StubModels:
    def __init__(
        self,
        *,
        generate_fn: Any = None,
        embed_fn: Any = None,
    ) -> None:
        self.generate_calls: list[dict[str, Any]] = []
        self.embed_calls: list[dict[str, Any]] = []
        self._generate_fn = generate_fn
        self._embed_fn = embed_fn

    def generate_content(self, *, model: str, contents: Any, config: Any) -> Any:
        call = {"model": model, "contents": contents, "config": config}
        self.generate_calls.append(call)
        return self._generate_fn(call)

    def embed_content(self, *, model: str, contents: Any, config: Any) -> Any:
        call = {"model": model, "contents": contents, "config": config}
        self.embed_calls.append(call)
        return self._embed_fn(call)


def _stub_sdk(generate_fn: Any = None, embed_fn: Any = None) -> tuple[Any, _StubModels]:
    models = _StubModels(generate_fn=generate_fn, embed_fn=embed_fn)
    return SimpleNamespace(models=models), models


def _sample_writing_llm_output() -> dict[str, Any]:
    criteria_names = [
        "Task Response",
        "Coherence and Cohesion",
        "Lexical Resource",
        "Grammatical Range and Accuracy",
    ]
    return {
        "criteria": [
            {
                "criterion": name,
                "band": 6.5,
                "evidence": [{"quote": "Public transport reduces congestion.", "sentence_id": 1}],
                "descriptor_refs": ["WT2-TR-6"],
                "comment": "Clear position with minor slips.",
            }
            for name in criteria_names
        ],
        "corrections": [
            {
                "original": "reduces congestion",
                "suggestion": "significantly reduces urban congestion",
                "reason": "Stronger academic collocation.",
                "category": "lexis",
                "note_ref": None,
            }
        ],
        "off_topic": False,
        "injection_detected": False,
    }


# ---------------------------------------------------------------------------
# 1. Protocol conformance & structured generation
# ---------------------------------------------------------------------------


def test_clients_satisfy_llm_client_protocol() -> None:
    cfg = Settings(_env_file=None)
    assert isinstance(GeminiClient(settings=cfg), LLMClientProtocol)
    assert isinstance(FakeLLMClient(settings=cfg), LLMClientProtocol)


def test_gemini_generate_structured_routes_call_key_and_parses_writing_schema() -> None:
    cfg = Settings(_env_file=None)
    payload = _sample_writing_llm_output()
    expected = WritingLLMOutput.model_validate(payload)
    sdk, models = _stub_sdk(
        generate_fn=lambda _c: _make_structured_response(
            parsed=expected, tokens_in=500_000, tokens_out=100_000, cached=200_000
        )
    )
    client = GeminiClient(settings=cfg, client=sdk, sleep_fn=lambda _s: None)

    parsed, usage, latency_ms = client.generate_structured(
        "uc02_writing_grade",
        "STATIC SYSTEM PREFIX",
        "Essay prompt and text",
        WritingLLMOutput,
    )

    assert parsed == expected
    assert latency_ms >= 0
    assert usage.tokens_in == 500_000
    assert usage.tokens_out == 100_000
    assert usage.cached_tokens == 200_000
    assert usage.model_id == cfg.TIER_2_MODEL_ID
    assert usage.estimated_cost_usd == pytest.approx(0.5 * 0.30 + 0.1 * 2.50)

    call = models.generate_calls[0]
    assert call["model"] == cfg.TIER_2_MODEL_ID
    assert call["contents"] == "Essay prompt and text"
    assert call["config"].system_instruction == "STATIC SYSTEM PREFIX"
    assert call["config"].temperature == 0.0
    assert call["config"].response_mime_type == "application/json"
    assert call["config"].response_schema is None
    assert call["config"].response_json_schema == WritingLLMOutput.model_json_schema()
    assert call["config"].http_options.timeout == cfg.LLM_TIMEOUT_SECONDS * 1000


def test_gemini_generate_structured_supports_strict_and_exclusive_minimum_schemas() -> None:
    """Verify StudyPlan (exclusiveMinimum) & StrictSchema (additionalProperties=False) serialize cleanly."""
    from backend.schemas import StudyPlan
    from backend.uc01_placement import SpeakingDiagLLMOutput

    cfg = Settings(_env_file=None)
    diag_json = (
        '{"criteria":['
        '{"criterion":"Fluency and Coherence","band":6.0,"evidence":[{"turn_index":1,"quote":"hi"}],'
        '"descriptor_refs":["speaking:FC:B6"],"comment":"ok"},'
        '{"criterion":"Lexical Resource","band":6.0,"evidence":[{"turn_index":1,"quote":"hi"}],'
        '"descriptor_refs":["speaking:LR:B6"],"comment":"ok"},'
        '{"criterion":"Grammatical Range and Accuracy","band":6.0,"evidence":[{"turn_index":1,"quote":"hi"}],'
        '"descriptor_refs":["speaking:GRA:B6"],"comment":"ok"}],'
        '"corrections":[],"injection_detected":false}'
    )
    sdk, models = _stub_sdk(generate_fn=lambda _c: _make_structured_response(text=diag_json))
    client = GeminiClient(settings=cfg, client=sdk, sleep_fn=lambda _s: None)
    parsed, _u, _ms = client.generate_structured("uc01_speaking_diag", "sys", "usr", SpeakingDiagLLMOutput)
    assert len(parsed.criteria) == 3
    assert models.generate_calls[0]["config"].response_json_schema == SpeakingDiagLLMOutput.model_json_schema()
    assert "exclusiveMinimum" in str(StudyPlan.model_json_schema())


def test_gemini_generate_structured_retries_429_then_succeeds() -> None:
    cfg = Settings(_env_file=None)
    sleeps: list[float] = []
    attempts = 0

    def handler(_call: dict[str, Any]) -> Any:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise genai_errors.APIError(429, {"error": {"message": "rate limit"}})
        return _make_structured_response(text='{"answer": "ok", "score": 7}')

    sdk, _ = _stub_sdk(generate_fn=handler)
    client = GeminiClient(settings=cfg, client=sdk, sleep_fn=sleeps.append, retry_base_delay_seconds=0.5)

    parsed, _usage, _ms = client.generate_structured("assistant_chat", "sys", "hi", SimpleEcho)
    assert parsed == SimpleEcho(answer="ok", score=7)
    assert attempts == 2
    assert sleeps == [0.5]


def test_gemini_honors_429_server_retry_delay_hint() -> None:
    cfg = Settings(_env_file=None)
    sleeps: list[float] = []
    attempts = 0

    def handler(_call: dict[str, Any]) -> Any:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise genai_errors.APIError(
                429,
                {
                    "error": {
                        "code": 429,
                        "message": "Quota exceeded. Please retry in 29.2s.",
                        "details": [
                            {
                                "@type": "type.googleapis.com/google.rpc.RetryInfo",
                                "retryDelay": "29s",
                            }
                        ],
                    }
                },
            )
        return _make_structured_response(text='{"answer": "ok", "score": 8}')

    sdk, _ = _stub_sdk(generate_fn=handler)
    client = GeminiClient(settings=cfg, client=sdk, sleep_fn=sleeps.append, retry_base_delay_seconds=1.0)

    parsed, _usage, _ms = client.generate_structured("assistant_chat", "sys", "hi", SimpleEcho)
    assert parsed == SimpleEcho(answer="ok", score=8)
    assert attempts == 2
    assert len(sleeps) == 1 and sleeps[0] >= 29.2


@pytest.mark.parametrize(
    "exc_factory",
    [
        lambda: genai_errors.APIError(429, {"error": {"message": "quota"}}),
        lambda: genai_errors.APIError(503, {"error": {"message": "unavailable"}}),
        lambda: TimeoutError("request timed out"),
    ],
)
def test_gemini_generate_structured_raises_transport_error_after_two_retries(exc_factory: Any) -> None:
    cfg = Settings(_env_file=None)
    sleeps: list[float] = []
    attempts = 0

    def handler(_call: dict[str, Any]) -> Any:
        nonlocal attempts
        attempts += 1
        raise exc_factory()

    sdk, _ = _stub_sdk(generate_fn=handler)
    client = GeminiClient(settings=cfg, client=sdk, sleep_fn=sleeps.append, retry_base_delay_seconds=1.0)

    with pytest.raises(LLMTransportError):
        client.generate_structured("assistant_chat", "sys", "hi", SimpleEcho)

    assert attempts == cfg.MAX_TRANSPORT_RETRIES + 1 == 3
    assert sleeps == [1.0, 2.0]


def test_gemini_generate_structured_fails_fast_on_400_and_does_not_retry_schema_error() -> None:
    cfg = Settings(_env_file=None)
    sleeps: list[float] = []

    # 400 Bad Request -> immediate LLMTransportError without retries
    sdk_400, models_400 = _stub_sdk(
        generate_fn=lambda _c: (_ for _ in ()).throw(genai_errors.APIError(400, {"error": {"message": "bad"}}))
    )
    client_400 = GeminiClient(settings=cfg, client=sdk_400, sleep_fn=sleeps.append)
    with pytest.raises(LLMTransportError):
        client_400.generate_structured("assistant_chat", "sys", "hi", SimpleEcho)
    assert len(models_400.generate_calls) == 1
    assert sleeps == []

    # Invalid JSON against schema -> Pydantic ValidationError (not wrapped as transport error, 0 retries)
    sdk_bad, models_bad = _stub_sdk(
        generate_fn=lambda _c: _make_structured_response(text='{"answer": "ok", "score": "not-an-int"}')
    )
    client_bad = GeminiClient(settings=cfg, client=sdk_bad, sleep_fn=sleeps.append)
    with pytest.raises(ValidationError):
        client_bad.generate_structured("assistant_chat", "sys", "hi", SimpleEcho)
    assert len(models_bad.generate_calls) == 1
    assert sleeps == []


# ---------------------------------------------------------------------------
# 2. Embeddings (768-dim L2 normalized, no task_type)
# ---------------------------------------------------------------------------


def test_gemini_embed_texts_returns_l2_normalized_768_without_task_type() -> None:
    cfg = Settings(_env_file=None)

    def embed_fn(call: dict[str, Any]) -> Any:
        batch = call["contents"]
        embs = [
            SimpleNamespace(values=[float((i + 1) * ((j % 5) + 1)) for j in range(cfg.EMBEDDING_DIM)])
            for i in range(len(batch))
        ]
        return SimpleNamespace(embeddings=embs)

    sdk, models = _stub_sdk(embed_fn=embed_fn)
    client = GeminiClient(settings=cfg, client=sdk, sleep_fn=lambda _s: None)

    empty = client.embed_texts([])
    assert empty.shape == (0, 768)
    assert empty.dtype == np.float32
    assert len(models.embed_calls) == 0

    vecs = client.embed_texts(["first essay", "second essay"])
    assert vecs.shape == (2, 768)
    assert vecs.dtype == np.float32
    assert np.allclose(np.linalg.norm(vecs, axis=1), 1.0, atol=1e-5)

    embed_call = models.embed_calls[0]
    assert embed_call["model"] == cfg.EMBEDDING_MODEL_ID
    assert embed_call["config"].output_dimensionality == 768
    assert embed_call["config"].task_type is None
    assert len(embed_call["contents"]) == 2
    assert all(getattr(item, "parts", None) for item in embed_call["contents"])


# ---------------------------------------------------------------------------
# 3. TTS synthesis (1/2/3 speakers, >350 words chunking, RIFF strip, atomic WAV)
# ---------------------------------------------------------------------------


def _read_wav_info(path: Path) -> tuple[int, int, int, bytes]:
    with wave.open(str(path), "rb") as wf:
        return wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.readframes(wf.getnframes())


def test_gemini_tts_single_and_dual_short_scripts(tmp_path: Path) -> None:
    cfg = Settings(_env_file=None)
    pcm = b"\x01\x02" * 200
    sdk, models = _stub_sdk(generate_fn=lambda _c: _make_tts_response(pcm))
    client = GeminiClient(settings=cfg, client=sdk, sleep_fn=lambda _s: None)

    # Single speaker <= 350 words (Kore, prefix stripped)
    out1 = client.synthesize_speech(
        "Speaker 1: Welcome to the campus orientation tour today.",
        ["Speaker 1"],
        tmp_path / "single.wav",
    )
    assert _read_wav_info(out1) == (TTS_CHANNELS, TTS_SAMPLE_WIDTH, TTS_SAMPLE_RATE, pcm)
    c1 = models.generate_calls[0]
    assert c1["model"] == cfg.TTS_MODEL_ID
    assert c1["config"].http_options.api_version == "v1beta"
    assert c1["config"].http_options.timeout == cfg.TTS_TIMEOUT_SECONDS * 1000
    assert c1["config"].speech_config.voice_config.prebuilt_voice_config.voice_name == "Kore"
    c1_texts = [p.text for p in c1["contents"].parts]
    assert all("Speaker 1:" not in t for t in c1_texts)

    # Two speakers <= 350 words (MultiSpeakerVoiceConfig Kore/Charon + SpeechMetadata speaker parts)
    out2 = client.synthesize_speech(
        "Ben: Good morning.\nAnna: Hello, I want to book a course.",
        ["Ben", "Anna"],
        tmp_path / "dual.wav",
    )
    assert _read_wav_info(out2) == (TTS_CHANNELS, TTS_SAMPLE_WIDTH, TTS_SAMPLE_RATE, pcm)
    c2 = models.generate_calls[1]
    spk_cfgs = c2["config"].speech_config.multi_speaker_voice_config.speaker_voice_configs
    assert [(s.speaker, s.voice_config.prebuilt_voice_config.voice_name) for s in spk_cfgs] == [
        ("Ben", "Kore"),
        ("Anna", "Charon"),
    ]
    assert [(p.speech_metadata.speaker, p.text) for p in c2["contents"].parts] == [
        ("Ben", "Good morning."),
        ("Anna", "Hello, I want to book a course."),
    ]


def test_gemini_tts_three_speakers_strips_riff_and_stitches_silence(tmp_path: Path) -> None:
    cfg = Settings(_env_file=None)
    seg_pcm = b"\x11\x22" * 100
    call_idx = 0

    def handler(_call: dict[str, Any]) -> Any:
        nonlocal call_idx
        call_idx += 1
        # Mix WAV-wrapped response (44-byte RIFF header) and raw PCM response
        payload = _make_wav_bytes(seg_pcm) if call_idx % 2 == 1 else seg_pcm
        return _make_tts_response(payload)

    sdk, models = _stub_sdk(generate_fn=handler)
    client = GeminiClient(settings=cfg, client=sdk, sleep_fn=lambda _s: None)

    script = (
        "Dr Lewis: Let's review your fieldwork proposal.\n"
        "Maya: We focused on coastal wetland surveys.\n"
        "Oliver: And I compiled the rainfall charts."
    )
    out = client.synthesize_speech(script, ["Dr Lewis", "Maya", "Oliver"], tmp_path / "three.wav")

    channels, width, rate, frames = _read_wav_info(out)
    assert (channels, width, rate) == (TTS_CHANNELS, TTS_SAMPLE_WIDTH, TTS_SAMPLE_RATE)
    silence_len = int(TTS_SAMPLE_RATE * TTS_SILENCE_MS / 1000) * TTS_SAMPLE_WIDTH
    assert len(frames) == 3 * len(seg_pcm) + 2 * silence_len

    voices = [
        c["config"].speech_config.voice_config.prebuilt_voice_config.voice_name
        for c in models.generate_calls
    ]
    assert voices == ["Charon", "Kore", "Puck"]
    for call in models.generate_calls:
        part_text = " ".join(p.text for p in call["contents"].parts)
        assert "Dr Lewis:" not in part_text
        assert "Maya:" not in part_text
        assert "Oliver:" not in part_text


def test_gemini_tts_chunks_long_one_and_two_speaker_scripts_over_350_words(tmp_path: Path) -> None:
    cfg = Settings(_env_file=None)
    seg_pcm = b"\x05\x06" * 60
    sdk, models = _stub_sdk(generate_fn=lambda _c: _make_tts_response(_make_wav_bytes(seg_pcm)))
    client = GeminiClient(settings=cfg, client=sdk, sleep_fn=lambda _s: None)

    # 1-speaker monologue ~800 words (like L001 Part 2/4)
    long_mono = "\n".join(f"Paragraph {i}: " + " ".join(["academic"] * 95) + "." for i in range(8))
    out_mono = client.synthesize_speech(long_mono, ["Dr Shaw"], tmp_path / "long_mono.wav")
    mono_calls = len(models.generate_calls)
    assert mono_calls >= 3
    silence_len = int(TTS_SAMPLE_RATE * TTS_SILENCE_MS / 1000) * TTS_SAMPLE_WIDTH
    _, _, _, mono_frames = _read_wav_info(out_mono)
    assert len(mono_frames) == mono_calls * len(seg_pcm) + (mono_calls - 1) * silence_len

    # 2-speaker dialogue ~780 words (like L001 Part 1)
    models.generate_calls.clear()
    turns = []
    for i in range(16):
        spk = "Ben" if i % 2 == 0 else "Anna"
        turns.append(f"{spk}: " + " ".join(["cycle"] * 48) + ".")
    out_dual = client.synthesize_speech("\n".join(turns), ["Ben", "Anna"], tmp_path / "long_dual.wav")
    dual_calls = len(models.generate_calls)
    assert dual_calls >= 3
    _, _, _, dual_frames = _read_wav_info(out_dual)
    assert len(dual_frames) == dual_calls * len(seg_pcm) + (dual_calls - 1) * silence_len


def test_gemini_tts_transport_failure_writes_no_output_file(tmp_path: Path) -> None:
    cfg = Settings(_env_file=None)
    sdk, _ = _stub_sdk(
        generate_fn=lambda _c: (_ for _ in ()).throw(genai_errors.APIError(503, {"error": {"message": "down"}}))
    )
    client = GeminiClient(settings=cfg, client=sdk, sleep_fn=lambda _s: None)
    target = tmp_path / "failed.wav"

    with pytest.raises(LLMTransportError):
        client.synthesize_speech("Hello world.", ["Speaker 1"], target)
    assert not target.exists()
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------------------
# 4. FakeLLMClient (Contract C: queue, callable, exception, thread-safety, embed, WAV)
# ---------------------------------------------------------------------------


def test_fake_llm_client_queue_callable_exception_and_thread_safety(tmp_path: Path) -> None:
    cfg = Settings(_env_file=None)
    fake = FakeLLMClient(
        {
            "uc07_examiner_a": [
                {"answer": "A1", "score": 6},
                {"answer": "A2", "score": 7},
                LLMTransportError("simulated outage"),
            ],
            "uc07_examiner_b": lambda key, sys_p, usr, _schema: {
                "answer": f"{key}:{len(usr)}",
                "score": 8,
            },
        },
        settings=cfg,
    )

    def run_a(idx: int) -> SimpleEcho:
        parsed, _usage, _ms = fake.generate_structured("uc07_examiner_a", "sysA", f"essay-{idx}", SimpleEcho)
        return parsed

    def run_b(idx: int) -> SimpleEcho:
        parsed, _usage, _ms = fake.generate_structured("uc07_examiner_b", "sysB", f"essay-{idx}", SimpleEcho)
        return parsed

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(run_a, 1), pool.submit(run_a, 2), pool.submit(run_b, 1), pool.submit(run_b, 2)]
        results = [f.result() for f in futs]

    a_answers = {r.answer for r in results[:2]}
    assert a_answers == {"A1", "A2"}
    assert results[2].score == 8
    assert results[3].score == 8
    assert len(fake.calls) == 4

    with pytest.raises(LLMTransportError, match="simulated outage"):
        fake.generate_structured("uc07_examiner_a", "sysA", "essay-3", SimpleEcho)

    # Embeddings: deterministic, L2 normalized, shape == (n, 768)
    vecs = fake.embed_texts(
        [
            "Public libraries provide free access to books and study spaces.",
            "Public libraries offer free access to books and study spaces.",
            "Volcanic eruptions reshape oceanic tectonic plates over millennia.",
        ]
    )
    assert vecs.shape == (3, 768)
    assert vecs.dtype == np.float32
    assert np.allclose(np.linalg.norm(vecs, axis=1), 1.0, atol=1e-5)
    sim_close = float(np.dot(vecs[0], vecs[1]))
    sim_far = float(np.dot(vecs[0], vecs[2]))
    assert sim_close > sim_far

    # Silent WAV synthesis + forced error mode
    wav_path = fake.synthesize_speech("Speaker 1: Hello.", ["Speaker 1"], tmp_path / "fake.wav")
    ch, sw, rate, frames = _read_wav_info(wav_path)
    assert (ch, sw, rate) == (TTS_CHANNELS, TTS_SAMPLE_WIDTH, TTS_SAMPLE_RATE)
    assert len(frames) > 0

    failing_fake = FakeLLMClient(settings=cfg, tts_error=LLMTransportError("tts down"))
    with pytest.raises(LLMTransportError, match="tts down"):
        failing_fake.synthesize_speech("Speaker 1: Hello.", ["Speaker 1"], tmp_path / "fail.wav")


# ---------------------------------------------------------------------------
# Groq provider (mocked HTTP transport, no network)
# ---------------------------------------------------------------------------


class _GroqOut(BaseModel):
    band: float
    note: str


def _groq_cfg(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "_env_file": None,
        "LLM_PROVIDER": "groq",
        "GROQ_API_KEY": "gsk_test_key",
        "TIER_1_MODEL_ID": "openai/gpt-oss-20b",
        "TIER_2_MODEL_ID": "openai/gpt-oss-120b",
    }
    base.update(overrides)
    return Settings(**base)


def _groq_client(cfg: Settings, handler: Any, sleeps: list[float] | None = None) -> GroqClient:
    http = httpx.Client(
        base_url=cfg.GROQ_BASE_URL,
        headers={"Authorization": f"Bearer {cfg.GROQ_API_KEY}"},
        transport=httpx.MockTransport(handler),
    )
    return GroqClient(
        settings=cfg,
        http_client=http,
        sleep_fn=(sleeps.append if sleeps is not None else (lambda _s: None)),
        retry_base_delay_seconds=0.5,
    )


def _ok(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        },
    )


def test_groq_generate_structured_sends_json_schema_and_parses_usage() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return _ok('{"band": 6.5, "note": "ok"}')

    cfg = _groq_cfg()
    out, usage, _lat = _groq_client(cfg, handler).generate_structured("uc01_writing_diag", "SYS", "USER", _GroqOut)
    assert out == _GroqOut(band=6.5, note="ok")
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer gsk_test_key"
    assert seen["body"]["model"] == "openai/gpt-oss-20b"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "SYS"}
    rf = seen["body"]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["name"] == "_GroqOut"
    assert rf["json_schema"]["strict"] is False
    assert (usage.tokens_in, usage.tokens_out, usage.model_id) == (100, 20, "openai/gpt-oss-20b")


def test_groq_retries_429_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "2"}, json={"error": {"message": "rate limited"}})
        return _ok('{"band": 7.0, "note": "x"}')

    sleeps: list[float] = []
    out, _u, _l = _groq_client(_groq_cfg(), handler, sleeps).generate_structured(
        "uc01_writing_diag", "S", "U", _GroqOut
    )
    assert out.band == 7.0 and calls["n"] == 2 and len(sleeps) == 1 and sleeps[0] >= 2.0


def test_groq_401_fails_fast_without_leaking_key() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, json={"error": {"message": "Invalid API Key", "code": "invalid_api_key"}})

    with pytest.raises(LLMTransportError) as excinfo:
        _groq_client(_groq_cfg(), handler).generate_structured("uc01_writing_diag", "S", "U", _GroqOut)
    assert calls["n"] == 1
    assert "401" in str(excinfo.value) and "gsk_test_key" not in str(excinfo.value)


def test_groq_json_validate_failed_raises_value_error_for_self_correction() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "bad json", "code": "json_validate_failed"}})

    with pytest.raises(ValueError):
        _groq_client(_groq_cfg(), handler).generate_structured("uc01_writing_diag", "S", "U", _GroqOut)


def test_groq_missing_key_raises_transport_error() -> None:
    with pytest.raises(LLMTransportError, match="GROQ_API_KEY is missing"):
        GroqClient(settings=_groq_cfg(GROQ_API_KEY="")).generate_structured("uc01_writing_diag", "S", "U", _GroqOut)


def test_build_llm_client_routes_providers() -> None:
    default = build_llm_client(Settings(_env_file=None))
    assert type(default).__name__ == "GeminiClient"

    cfg = _groq_cfg(EMBEDDING_PROVIDER="hash")
    client = build_llm_client(cfg)
    assert isinstance(client, CompositeLLMClient)
    assert isinstance(client, LLMClientProtocol)
    vecs = client.embed_texts(["the cat sat", ""])
    assert vecs.shape == (2, cfg.EMBEDDING_DIM)
    assert abs(float(np.linalg.norm(vecs[0])) - 1.0) < 1e-5


def test_groq_tts_uses_one_voice_per_speaker_and_writes_24k_wav(tmp_path: Path) -> None:
    voices: list[str] = []

    def wav_bytes() -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24_000)
            wf.writeframes(b"\x00\x01" * 240)
        return buf.getvalue()

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path.endswith("/audio/speech") and body["response_format"] == "wav"
        voices.append(body["voice"])
        return httpx.Response(200, content=wav_bytes(), headers={"content-type": "audio/wav"})

    out = _groq_client(_groq_cfg(TTS_PROVIDER="groq"), handler).synthesize_speech(
        "Speaker 1: Hello there.\nSpeaker 2: Hi, how can I help?", ["Speaker 1", "Speaker 2"], tmp_path / "o.wav"
    )
    assert voices == ["troy", "hannah"]
    with wave.open(str(out), "rb") as wf:
        assert (wf.getnchannels(), wf.getsampwidth(), wf.getframerate()) == (1, 2, 24_000)


def test_groq_tts_chunks_never_exceed_orpheus_200_char_limit(tmp_path: Path) -> None:
    """Orpheus TTS on Groq rejects inputs over 200 characters; a 400-word script must be split safely."""
    from backend.llm import GROQ_TTS_MAX_CHARS, _split_text_by_chars

    sent_inputs: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent_inputs.append(body["input"])
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24_000)
            wf.writeframes(b"\x00\x01" * 24)
        return httpx.Response(200, content=buf.getvalue(), headers={"content-type": "audio/wav"})

    sentence = (
        "The museum's new wing, which opened last spring after years of careful planning and fundraising, "
        "houses more than two hundred artefacts from the coastal settlements of the region. "
    )
    script = (sentence * 12) + "x" * 450  # long sentences plus one unbreakable token
    out = _groq_client(_groq_cfg(TTS_PROVIDER="groq"), handler).synthesize_speech(script, ["Dr Shaw"], tmp_path / "long.wav")

    assert out.is_file()
    assert sent_inputs and max(len(t) for t in sent_inputs) <= GROQ_TTS_MAX_CHARS <= 200
    # No text lost: the chunks contain every non-space character of the script, in order.
    assert "".join(sent_inputs).replace(" ", "") == script.replace(" ", "")
    assert all(not t.startswith(" ") and not t.endswith(" ") for t in sent_inputs)
    assert _split_text_by_chars("Short line.") == ["Short line."]
    assert _split_text_by_chars("   ") == []
