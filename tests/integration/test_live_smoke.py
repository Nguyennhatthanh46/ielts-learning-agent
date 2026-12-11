"""Live Gemini API smoke tests (T06 early verification milestone, @pytest.mark.live_api)."""

from __future__ import annotations

import json
from pathlib import Path
import wave

import numpy as np
from pydantic import BaseModel
import pytest

from backend.config import PROJECT_ROOT, Settings
from backend.llm import (
    TTS_CHANNELS,
    TTS_SAMPLE_RATE,
    TTS_SAMPLE_WIDTH,
    LLMClientProtocol,
    build_llm_client,
)
from backend.schemas import WritingLLMOutput

pytestmark = pytest.mark.live_api


class _TopicCheck(BaseModel):
    is_safe: bool
    reason: str


@pytest.fixture(scope="module")
def live_cfg() -> Settings:
    return Settings()


def _key_for(cfg: Settings, provider: str) -> str:
    return (cfg.GROQ_API_KEY if provider == "groq" else cfg.GEMINI_API_KEY).strip()


@pytest.fixture(scope="module")
def live_client(live_cfg: Settings) -> LLMClientProtocol:
    if not _key_for(live_cfg, live_cfg.LLM_PROVIDER):
        pytest.skip(f"No API key configured in .env for LLM_PROVIDER={live_cfg.LLM_PROVIDER}")
    return build_llm_client(live_cfg)


def _assert_valid_wav(path: Path) -> None:
    assert path.is_file()
    with wave.open(str(path), "rb") as wf:
        assert wf.getnchannels() == TTS_CHANNELS
        assert wf.getsampwidth() == TTS_SAMPLE_WIDTH
        assert wf.getframerate() == TTS_SAMPLE_RATE
        assert wf.getnframes() > 0


def test_live_tier1_and_tier2_writing_schema(live_client: LLMClientProtocol) -> None:
    topic_res, usage1, _ = live_client.generate_structured(
        "uc04_topic_safety",
        "You verify whether an IELTS academic topic is safe and neutral. Return valid JSON.",
        "Topic: Urban public libraries and digital literacy.",
        _TopicCheck,
    )
    assert topic_res.is_safe is True
    assert usage1.tokens_in > 0 and usage1.tokens_out > 0

    essay = (
        "Public transport should receive greater government funding because it reduces traffic "
        "congestion and lowers carbon emissions. Many commuters rely on buses every day."
    )
    writing_res, usage2, _ = live_client.generate_structured(
        "uc02_writing_grade",
        (
            "You are an IELTS Academic Writing Task 2 examiner. Return strict JSON matching the schema. "
            "Use descriptor_refs like WT2-TR-6, WT2-CC-6, WT2-LR-6, WT2-GRA-6 and verbatim quotes from the essay."
        ),
        f"Task 2 prompt: Should governments invest more in public transport?\n\nSentence 1: {essay}",
        WritingLLMOutput,
    )
    assert len(writing_res.criteria) == 4
    assert usage2.tokens_in > 0 and usage2.tokens_out > 0


def test_live_embed_texts_768(live_client: LLMClientProtocol, live_cfg: Settings) -> None:
    if live_cfg.EMBEDDING_PROVIDER != "gemini" or not live_cfg.GEMINI_API_KEY.strip():
        pytest.skip("Live embedding check needs EMBEDDING_PROVIDER=gemini and GEMINI_API_KEY")
    vecs = live_client.embed_texts(
        [
            "Renewable energy reduces greenhouse gas emissions in cities.",
            "Clean power sources lower urban carbon pollution.",
            "Ancient pottery techniques in coastal archaeological sites.",
        ]
    )
    assert vecs.shape == (3, 768)
    assert vecs.dtype == np.float32
    assert np.allclose(np.linalg.norm(vecs, axis=1), 1.0, atol=1e-4)
    assert float(np.dot(vecs[0], vecs[1])) > float(np.dot(vecs[0], vecs[2]))


def test_live_tts_1_2_3_speakers_and_l001_long_part(
    live_client: LLMClientProtocol, live_cfg: Settings, tmp_path: Path
) -> None:
    if not _key_for(live_cfg, live_cfg.TTS_PROVIDER):
        pytest.skip(f"No API key configured in .env for TTS_PROVIDER={live_cfg.TTS_PROVIDER}")
    p1 = live_client.synthesize_speech(
        "Speaker 1: Good morning, and welcome to the university library orientation.",
        ["Speaker 1"],
        tmp_path / "one.wav",
    )
    _assert_valid_wav(p1)

    p2 = live_client.synthesize_speech(
        "Ben: Good morning, Riverside Cycle Centre.\nAnna: Hello, I would like to book the Tuesday course.",
        ["Ben", "Anna"],
        tmp_path / "two.wav",
    )
    _assert_valid_wav(p2)

    p3 = live_client.synthesize_speech(
        "Dr Lewis: Let's review your field survey plan.\n"
        "Maya: We selected three wetland sites.\n"
        "Oliver: I have already drafted the rainfall chart.",
        ["Dr Lewis", "Maya", "Oliver"],
        tmp_path / "three.wav",
    )
    _assert_valid_wav(p3)

    l001 = json.loads(
        (PROJECT_ROOT / "data" / "bank" / "practice" / "listening" / "full_tests" / "L001.json").read_text(
            encoding="utf-8"
        )
    )
    part1 = l001["content"]["parts"][0]
    script_p1 = "\n".join(par["text"] for par in part1["paragraphs"])
    p_long = live_client.synthesize_speech(script_p1, part1["speakers"], tmp_path / "L001_P1.wav")
    _assert_valid_wav(p_long)
