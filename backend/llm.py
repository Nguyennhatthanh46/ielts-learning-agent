"""Gemini/Groq LLM, embedding and TTS clients, provider routing and the offline FakeLLMClient."""

from __future__ import annotations

import base64
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Protocol, TypeVar, runtime_checkable
from uuid import uuid4
import wave

import httpx
import numpy as np
from pydantic import BaseModel

from backend.config import Settings, get_settings
from backend.deterministic import canonicalize_text, count_words

TModel = TypeVar("TModel", bound=BaseModel)

# TTS audio constants (Gemini Speech Generation default raw PCM format)
TTS_SAMPLE_RATE = 24_000
TTS_CHANNELS = 1
TTS_SAMPLE_WIDTH = 2  # 16-bit PCM
TTS_MAX_CHUNK_WORDS = 350
TTS_SILENCE_MS = 300
TTS_SINGLE_VOICE = "Kore"
TTS_DUAL_VOICES: tuple[str, str] = ("Kore", "Charon")
TTS_MULTI_VOICES: tuple[str, str, str] = ("Charon", "Kore", "Puck")
EMBED_MAX_BATCH_SIZE = 100

_SENTENCE_BREAK_RE = re.compile(r"(?<=[.!?])\s+")
_WORD_TOKEN_RE = re.compile(r"[a-z0-9']+")


# ---------------------------------------------------------------------------
# Errors, telemetry records & Protocol
# ---------------------------------------------------------------------------


class LLMTransportError(Exception):
    """Raised when an external LLM/Embedding/TTS transport request fails after retries."""


def generate_structured_strict(llm: Any, call_key: str, *args: Any, **kwargs: Any) -> Any:
    """Call `llm.generate_structured` outside BoundedSelfCorrection.

    Providers signal a schema-invalid output with ValueError / pydantic ValidationError (Groq
    `json_validate_failed`, malformed JSON). Callers that have no self-correction loop convert it
    to LLMTransportError so the API maps it to 422 instead of leaking an HTTP 500.
    """
    try:
        return llm.generate_structured(call_key, *args, **kwargs)
    except LLMTransportError:
        raise
    except ValueError as exc:  # pydantic.ValidationError subclasses ValueError
        raise LLMTransportError(f"{call_key}: structured output failed validation: {exc}") from exc


class GroqAPIError(Exception):
    """Non-2xx HTTP response from Groq; `code` mirrors google-genai APIError.code for retry routing."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"Groq HTTP {code}: {message}")
        self.code = code


@dataclass(frozen=True)
class TokenUsage:
    """Token counts and estimated USD cost for a single LLM invocation."""

    tokens_in: int = 0
    tokens_out: int = 0
    cached_tokens: int = 0
    model_id: str = ""
    estimated_cost_usd: float = 0.0


@dataclass(frozen=True)
class LLMCallRecord:
    """Recorded structured-generation call stored on FakeLLMClient.calls."""

    call_key: str
    system_prefix: str
    user_content: str
    response_schema: type[BaseModel]
    temperature: float | None


@runtime_checkable
class LLMClientProtocol(Protocol):
    """Minimal contract shared by GeminiClient and FakeLLMClient."""

    def generate_structured(
        self,
        call_key: str,
        system_prefix: str,
        user_content: str,
        response_schema: type[TModel],
        temperature: float | None = None,
    ) -> tuple[TModel, TokenUsage, int]:
        ...

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        ...

    def synthesize_speech(
        self,
        script_text: str,
        speakers: Sequence[str] | None,
        output_path: str | Path,
    ) -> Path:
        ...


# ---------------------------------------------------------------------------
# Shared audio / vector / TTS chunking helpers
# ---------------------------------------------------------------------------


def _l2_normalize_rows(matrix: np.ndarray) -> np.ndarray:
    """Return L2-normalized float32 rows (zero rows stay zero)."""
    arr = np.asarray(matrix, dtype=np.float32)
    if arr.size == 0:
        return arr
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    safe_norms = np.where(norms > 0.0, norms, 1.0)
    return np.where(norms > 0.0, arr / safe_norms, 0.0).astype(np.float32, copy=False)


def _extract_pcm_bytes(audio_bytes: bytes) -> bytes:
    """Strip WAV/RIFF header when present and return raw 24kHz 16-bit mono PCM bytes."""
    if not audio_bytes:
        raise LLMTransportError("TTS returned empty audio payload.")
    if len(audio_bytes) >= 12 and audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE":
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                return wf.readframes(wf.getnframes())
        except wave.Error:
            return audio_bytes[44:] if len(audio_bytes) > 44 else b""
    return audio_bytes


def _silence_pcm_bytes(duration_ms: int = TTS_SILENCE_MS) -> bytes:
    frames = int(TTS_SAMPLE_RATE * duration_ms / 1000)
    return b"\x00" * (frames * TTS_CHANNELS * TTS_SAMPLE_WIDTH)


def _write_wav_atomic(pcm_bytes: bytes, output_path: str | Path) -> Path:
    """Atomically write raw 24kHz 16-bit mono PCM bytes to a standard .wav file."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.parent / f".{target.name}.{uuid4().hex[:8]}.tmp"
    try:
        with wave.open(str(tmp_path), "wb") as wf:
            wf.setnchannels(TTS_CHANNELS)
            wf.setsampwidth(TTS_SAMPLE_WIDTH)
            wf.setframerate(TTS_SAMPLE_RATE)
            wf.writeframes(pcm_bytes)
        os.replace(tmp_path, target)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return target


def _split_long_text_by_words(text: str, max_words: int = TTS_MAX_CHUNK_WORDS) -> list[str]:
    """Split a monologue or single turn into <= max_words chunks along paragraph/sentence bounds."""
    cleaned = canonicalize_text(text).strip()
    if not cleaned:
        return []
    if count_words(cleaned) <= max_words:
        return [cleaned]

    units: list[str] = []
    for para in [p.strip() for p in cleaned.split("\n") if p.strip()]:
        if count_words(para) <= max_words:
            units.append(para)
            continue
        sentences = [s.strip() for s in _SENTENCE_BREAK_RE.split(para) if s.strip()]
        for sent in sentences:
            if count_words(sent) <= max_words:
                units.append(sent)
            else:
                words = sent.split()
                for idx in range(0, len(words), max_words):
                    units.append(" ".join(words[idx : idx + max_words]))

    chunks: list[str] = []
    current: list[str] = []
    current_words = 0
    for unit in units:
        uw = count_words(unit)
        if current and current_words + uw > max_words:
            chunks.append("\n".join(current))
            current = [unit]
            current_words = uw
        else:
            current.append(unit)
            current_words += uw
    if current:
        chunks.append("\n".join(current))
    return chunks


def _parse_speaker_turns(
    script_text: str,
    speakers: Sequence[str],
) -> list[tuple[str, str]]:
    """Parse script lines into (speaker, line_text) turns without speaker prefixes."""
    cleaned = canonicalize_text(script_text).strip()
    if not cleaned:
        return []

    speaker_list = [s.strip() for s in speakers if s and s.strip()]
    escaped = [re.escape(s) for s in speaker_list]
    if escaped:
        prefix_re = re.compile(rf"^[ \t]*({'|'.join(escaped)})\s*:\s*(.*)$", re.IGNORECASE)
        canon_by_lower = {s.lower(): s for s in speaker_list}
    else:
        prefix_re = re.compile(r"^[ \t]*(Speaker\s+\d+)\s*:\s*(.*)$", re.IGNORECASE)
        canon_by_lower = {}

    default_speaker = speaker_list[0] if speaker_list else "Speaker 1"
    turns: list[tuple[str, str]] = []
    current_speaker = default_speaker

    for raw_line in cleaned.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        match = prefix_re.match(line)
        if match:
            matched_name = match.group(1).strip()
            current_speaker = canon_by_lower.get(matched_name.lower(), matched_name)
            body = match.group(2).strip()
        else:
            body = line
        if not body:
            continue
        if turns and turns[-1][0] == current_speaker:
            turns[-1] = (current_speaker, f"{turns[-1][1]}\n{body}")
        else:
            turns.append((current_speaker, body))
    return turns


def _chunk_dual_speaker_turns(
    turns: Sequence[tuple[str, str]],
    max_words: int = TTS_MAX_CHUNK_WORDS,
) -> list[list[tuple[str, str]]]:
    """Group dialogue turns into <= max_words batches preserving speaker attribution."""
    expanded: list[tuple[str, str]] = []
    for spk, body in turns:
        for piece in _split_long_text_by_words(body, max_words=max_words):
            expanded.append((spk, piece))

    batches: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = []
    current_words = 0
    for spk, piece in expanded:
        pw = count_words(piece)
        if current and current_words + pw > max_words:
            batches.append(current)
            current = [(spk, piece)]
            current_words = pw
        else:
            current.append((spk, piece))
            current_words += pw
    if current:
        batches.append(current)
    return batches


def _strip_single_speaker_prefix(script_text: str, speaker_name: str | None) -> str:
    """Strip leading speaker label lines so single-speaker TTS never reads labels aloud."""
    cleaned = canonicalize_text(script_text).strip()
    patterns = [r"Speaker\s+\d+"]
    if speaker_name and speaker_name.strip():
        patterns.append(re.escape(speaker_name.strip()))
    prefix_re = re.compile(rf"^[ \t]*(?:{'|'.join(patterns)})\s*:\s*", re.IGNORECASE | re.MULTILINE)
    return prefix_re.sub("", cleaned).strip()


# ---------------------------------------------------------------------------
# GeminiClient (google-genai SDK)
# ---------------------------------------------------------------------------


def _is_retryable_transport_error(exc: BaseException) -> bool:
    """Return True for transient 429/5xx/timeout/network failures."""
    if isinstance(exc, (TimeoutError, ConnectionError, httpx.TimeoutException, httpx.TransportError)):
        return True
    if isinstance(exc, GroqAPIError):
        return exc.code == 429 or exc.code >= 500
    try:
        from google.genai import errors as genai_errors

        if isinstance(exc, genai_errors.APIError):
            code = getattr(exc, "code", None)
            if code is None:
                return False
            return code == 429 or code >= 500
    except ImportError:
        pass
    return False


_RETRY_IN_SECONDS_RE = re.compile(r"retry in\s+(\d+(?:\.\d+)?)s", re.IGNORECASE)
_RETRY_DELAY_FIELD_RE = re.compile(r"['\"]retryDelay['\"]\s*:\s*['\"](\d+(?:\.\d+)?)s['\"]")


def _extract_retry_delay_seconds(exc: BaseException) -> float | None:
    """Parse server-advised retry delay (seconds) from Gemini 429 RetryInfo payload/message."""
    text = f"{exc} {getattr(exc, 'details', '')}"
    candidates: list[float] = []
    for regex in (_RETRY_IN_SECONDS_RE, _RETRY_DELAY_FIELD_RE):
        for match in regex.finditer(text):
            try:
                candidates.append(float(match.group(1)))
            except ValueError:
                continue
    if not candidates:
        return None
    # Add 1.5s cushion for sliding RPM windows and cap at 90s to bound worst-case wait.
    return min(max(candidates) + 1.5, 90.0)


def _is_non_retryable_api_error(exc: BaseException) -> bool:
    """Return True for 4xx APIError (other than 429) that should fail fast as LLMTransportError."""
    if isinstance(exc, GroqAPIError):
        return exc.code != 429 and exc.code < 500
    try:
        from google.genai import errors as genai_errors

        if isinstance(exc, genai_errors.APIError):
            code = getattr(exc, "code", None)
            return code is not None and code != 429 and code < 500
    except ImportError:
        pass
    return False


class GeminiClient:
    """Production/live client backed by Google GenAI SDK (google-genai)."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: Any = None,
        *,
        sleep_fn: Callable[[float], None] = time.sleep,
        retry_base_delay_seconds: float = 1.0,
    ) -> None:
        self.settings = settings or get_settings()
        self._client = client
        self._sleep_fn = sleep_fn
        self._retry_base_delay = retry_base_delay_seconds

    def _get_sdk_client(self) -> Any:
        if self._client is not None:
            return self._client
        api_key = self.settings.GEMINI_API_KEY.strip()
        if not api_key:
            raise LLMTransportError("GEMINI_API_KEY is missing; configure .env before live calls.")
        from google import genai
        from google.genai import types

        # Disable hidden SDK retries so MAX_TRANSPORT_RETRIES controls retry count deterministically.
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        return self._client

    def _call_with_retry(self, fn: Callable[[], Any], *, label: str) -> Any:
        max_retries = self.settings.MAX_TRANSPORT_RETRIES
        last_exc: BaseException | None = None
        for attempt in range(max_retries + 1):
            try:
                return fn()
            except BaseException as exc:
                if _is_retryable_transport_error(exc):
                    last_exc = exc
                    if attempt < max_retries:
                        delay = self._retry_base_delay * (2**attempt)
                        hinted = _extract_retry_delay_seconds(exc)
                        if hinted is not None and hinted > delay:
                            delay = hinted
                        self._sleep_fn(delay)
                        continue
                    raise LLMTransportError(
                        f"{label} failed after {max_retries + 1} attempts: {exc}"
                    ) from exc
                if _is_non_retryable_api_error(exc):
                    raise LLMTransportError(f"{label} API error: {exc}") from exc
                raise
        raise LLMTransportError(f"{label} failed: {last_exc}")

    def generate_structured(
        self,
        call_key: str,
        system_prefix: str,
        user_content: str,
        response_schema: type[TModel],
        temperature: float | None = None,
    ) -> tuple[TModel, TokenUsage, int]:
        """Generate structured JSON validated against response_schema with Prompt Caching prefix."""
        from google.genai import types

        model_id, default_temp = self.settings.resolve_task_route(call_key)
        effective_temp = default_temp if temperature is None else temperature
        sdk_client = self._get_sdk_client()

        config = types.GenerateContentConfig(
            system_instruction=system_prefix,
            temperature=effective_temp,
            response_mime_type="application/json",
            response_json_schema=response_schema.model_json_schema(),
            http_options=types.HttpOptions(timeout=self.settings.LLM_TIMEOUT_SECONDS * 1000),
        )

        t0 = time.perf_counter()
        response = self._call_with_retry(
            lambda: sdk_client.models.generate_content(
                model=model_id,
                contents=user_content,
                config=config,
            ),
            label=f"generate_structured({call_key})",
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)

        parsed = self._parse_structured_response(response, response_schema)
        usage = self._extract_usage(response, call_key=call_key, model_id=model_id)
        return parsed, usage, latency_ms

    @staticmethod
    def _parse_structured_response(response: Any, response_schema: type[TModel]) -> TModel:
        parsed_obj = getattr(response, "parsed", None)
        if isinstance(parsed_obj, response_schema):
            return parsed_obj
        if isinstance(parsed_obj, dict):
            return response_schema.model_validate(parsed_obj)
        raw_text = getattr(response, "text", None)
        if isinstance(raw_text, str) and raw_text.strip():
            return response_schema.model_validate_json(raw_text)
        raise ValueError("LLM returned empty response for structured output.")

    def _extract_usage(self, response: Any, *, call_key: str, model_id: str) -> TokenUsage:
        meta = getattr(response, "usage_metadata", None)
        tokens_in = int(getattr(meta, "prompt_token_count", 0) or 0)
        tokens_out = int(getattr(meta, "candidates_token_count", 0) or 0)
        cached_tokens = int(getattr(meta, "cached_content_token_count", 0) or 0)
        cost = self.settings.estimate_cost_usd(call_key, tokens_in, tokens_out)
        return TokenUsage(
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cached_tokens=cached_tokens,
            model_id=model_id,
            estimated_cost_usd=cost,
        )

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        """Embed texts with EMBEDDING_MODEL_ID (dim=768, no task_type) and L2-normalize rows."""
        from google.genai import types

        dim = self.settings.EMBEDDING_DIM
        if not texts:
            return np.zeros((0, dim), dtype=np.float32)

        sdk_client = self._get_sdk_client()
        config = types.EmbedContentConfig(
            output_dimensionality=dim,
            http_options=types.HttpOptions(timeout=self.settings.LLM_TIMEOUT_SECONDS * 1000),
        )

        vectors: list[list[float]] = []
        text_list = list(texts)
        for start in range(0, len(text_list), EMBED_MAX_BATCH_SIZE):
            batch = text_list[start : start + EMBED_MAX_BATCH_SIZE]
            # Wrap each string in its own Content so multimodal embedding models
            # (gemini-embedding-2) return 1 vector per text instead of 1 combined vector.
            batch_contents = [types.Content(parts=[types.Part(text=item)]) for item in batch]
            response = self._call_with_retry(
                lambda c=batch_contents: sdk_client.models.embed_content(
                    model=self.settings.EMBEDDING_MODEL_ID,
                    contents=c,
                    config=config,
                ),
                label="embed_texts",
            )
            embeddings = getattr(response, "embeddings", None) or []
            if len(embeddings) != len(batch):
                raise LLMTransportError(
                    f"embed_texts expected {len(batch)} embeddings, got {len(embeddings)}."
                )
            for emb in embeddings:
                vals = list(getattr(emb, "values", None) or [])
                if len(vals) != dim:
                    raise LLMTransportError(f"Expected embedding dim {dim}, got {len(vals)}.")
                vectors.append(vals)

        return _l2_normalize_rows(np.asarray(vectors, dtype=np.float32))

    def _call_tts_single(self, text: str, voice_name: str) -> bytes:
        from google.genai import types

        sdk_client = self._get_sdk_client()
        config = types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
                )
            ),
            http_options=types.HttpOptions(
                api_version="v1beta",
                timeout=self.settings.TTS_TIMEOUT_SECONDS * 1000,
            ),
        )
        content = types.Content(
            parts=[
                types.Part(
                    text=text,
                    speech_metadata=types.SpeechMetadata(
                        style="Clear, natural IELTS Academic Listening narrator"
                    ),
                )
            ]
        )
        response = self._call_with_retry(
            lambda: sdk_client.models.generate_content(
                model=self.settings.TTS_MODEL_ID,
                contents=content,
                config=config,
            ),
            label=f"synthesize_speech(single:{voice_name})",
        )
        return _extract_pcm_bytes(self._extract_audio_bytes(response))

    def _call_tts_dual(
        self,
        turns: Sequence[tuple[str, str]],
        speaker_voices: Sequence[tuple[str, str]],
    ) -> bytes:
        from google.genai import types

        sdk_client = self._get_sdk_client()
        config = types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                multi_speaker_voice_config=types.MultiSpeakerVoiceConfig(
                    speaker_voice_configs=[
                        types.SpeakerVoiceConfig(
                            speaker=spk,
                            voice_config=types.VoiceConfig(
                                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                            ),
                        )
                        for spk, voice in speaker_voices
                    ]
                )
            ),
            http_options=types.HttpOptions(
                api_version="v1beta",
                timeout=self.settings.TTS_TIMEOUT_SECONDS * 1000,
            ),
        )
        # gemini-3.8-flash-lite-tts requires speech_metadata.speaker on every text Part.
        content = types.Content(
            parts=[
                types.Part(
                    text=body,
                    speech_metadata=types.SpeechMetadata(
                        speaker=spk,
                        style="Clear, natural IELTS Academic Listening dialogue",
                    ),
                )
                for spk, body in turns
            ]
        )
        response = self._call_with_retry(
            lambda: sdk_client.models.generate_content(
                model=self.settings.TTS_MODEL_ID,
                contents=content,
                config=config,
            ),
            label="synthesize_speech(dual)",
        )
        return _extract_pcm_bytes(self._extract_audio_bytes(response))

    @staticmethod
    def _extract_audio_bytes(response: Any) -> bytes:
        candidates = getattr(response, "candidates", None) or []
        for cand in candidates:
            content = getattr(cand, "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                inline = getattr(part, "inline_data", None)
                data = getattr(inline, "data", None) if inline is not None else None
                if isinstance(data, (bytes, bytearray)) and data:
                    return bytes(data)
                if isinstance(data, str) and data:
                    return base64.b64decode(data)
        raise LLMTransportError("TTS response did not include inline audio data.")

    def synthesize_speech(
        self,
        script_text: str,
        speakers: Sequence[str] | None,
        output_path: str | Path,
    ) -> Path:
        """Synthesize Listening audio to WAV (24kHz 16-bit mono), chunking >350 words or >=3 speakers."""
        cleaned = canonicalize_text(script_text).strip()
        if not cleaned:
            raise ValueError("script_text must be non-empty.")

        speaker_list = [s.strip() for s in (speakers or []) if s and s.strip()]
        # Deduplicate speakers preserving order
        unique_speakers = list(dict.fromkeys(speaker_list))
        word_count = count_words(cleaned, speakers=unique_speakers or None, strip_speaker_prefixes=True)
        silence = _silence_pcm_bytes(TTS_SILENCE_MS)

        pcm_segments: list[bytes] = []

        if len(unique_speakers) >= 3:
            # 3+ speakers: split by speaker turn, map to Charon/Kore/Puck, synthesize per turn
            voice_map = {
                spk: TTS_MULTI_VOICES[idx % len(TTS_MULTI_VOICES)]
                for idx, spk in enumerate(unique_speakers)
            }
            turns = _parse_speaker_turns(cleaned, unique_speakers)
            for spk, body in turns:
                voice = voice_map.get(spk, TTS_SINGLE_VOICE)
                for chunk in _split_long_text_by_words(body, max_words=TTS_MAX_CHUNK_WORDS):
                    pcm_segments.append(self._call_tts_single(chunk, voice))

        elif len(unique_speakers) == 2:
            speaker_voices = [
                (unique_speakers[0], TTS_DUAL_VOICES[0]),
                (unique_speakers[1], TTS_DUAL_VOICES[1]),
            ]
            voice_by_speaker = dict(speaker_voices)
            turns = _parse_speaker_turns(cleaned, unique_speakers)
            batches = (
                [turns]
                if word_count <= TTS_MAX_CHUNK_WORDS
                else _chunk_dual_speaker_turns(turns, max_words=TTS_MAX_CHUNK_WORDS)
            )
            for batch in batches:
                if not batch:
                    continue
                batch_speakers = {spk for spk, _ in batch}
                if len(batch_speakers) == 1:
                    only_spk = next(iter(batch_speakers))
                    only_text = "\n".join(body for _, body in batch)
                    pcm_segments.append(self._call_tts_single(only_text, voice_by_speaker[only_spk]))
                else:
                    pcm_segments.append(self._call_tts_dual(batch, speaker_voices))

        else:
            # 0 or 1 speaker
            only_speaker = unique_speakers[0] if unique_speakers else None
            stripped = _strip_single_speaker_prefix(cleaned, only_speaker)
            for chunk in _split_long_text_by_words(stripped, max_words=TTS_MAX_CHUNK_WORDS):
                pcm_segments.append(self._call_tts_single(chunk, TTS_SINGLE_VOICE))

        if not pcm_segments:
            raise ValueError("No speakable content found in script_text.")

        stitched = silence.join(pcm_segments)
        return _write_wav_atomic(stitched, output_path)


# ---------------------------------------------------------------------------
# GroqClient (OpenAI-compatible REST via httpx)
# ---------------------------------------------------------------------------

_GROQ_SCHEMA_NAME_RE = re.compile(r"[^A-Za-z0-9_-]")
# Groq's Orpheus TTS (`canopylabs/orpheus-v1-english`) accepts at most 200 characters per request;
# keep a safety margin for whitespace normalisation on the provider side.
GROQ_TTS_MAX_CHARS = 190
_CLAUSE_BREAK_RE = re.compile(r"(?<=[,;:])\s+")


def _split_text_by_chars(text: str, max_chars: int = GROQ_TTS_MAX_CHARS) -> list[str]:
    """Split text into chunks of <= max_chars, preferring sentence, then clause, then word boundaries."""
    cleaned = " ".join(canonicalize_text(text).split())
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    units: list[str] = []
    for sent in (x.strip() for x in _SENTENCE_BREAK_RE.split(cleaned)):
        if not sent:
            continue
        if len(sent) <= max_chars:
            units.append(sent)
            continue
        for clause in (c.strip() for c in _CLAUSE_BREAK_RE.split(sent)):
            if not clause:
                continue
            if len(clause) <= max_chars:
                units.append(clause)
                continue
            for word in clause.split():
                # A single token longer than the limit (e.g. a URL) is hard-cut.
                units.extend(word[i : i + max_chars] for i in range(0, len(word), max_chars))

    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current} {unit}" if current else unit
        if len(candidate) <= max_chars:
            current = candidate
        else:
            chunks.append(current)
            current = unit
    if current:
        chunks.append(current)
    return chunks


def _groq_wav_to_pcm(audio_bytes: bytes) -> bytes:
    """Return raw PCM frames from a Groq WAV payload, enforcing the app's 24kHz/16-bit/mono format."""
    if not audio_bytes:
        raise LLMTransportError("Groq TTS returned empty audio payload.")
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            params = (wf.getnchannels(), wf.getsampwidth(), wf.getframerate())
            frames = wf.readframes(wf.getnframes())
    except (wave.Error, EOFError) as exc:
        raise LLMTransportError(f"Groq TTS did not return a readable WAV file: {exc}") from exc
    expected = (TTS_CHANNELS, TTS_SAMPLE_WIDTH, TTS_SAMPLE_RATE)
    if params != expected:
        raise LLMTransportError(
            f"Groq TTS WAV format {params} differs from required {expected}; resampling is not implemented."
        )
    if not frames and len(audio_bytes) > 44:
        frames = audio_bytes[44:]
    return frames


class GroqClient:
    """Live client for Groq chat completions (structured JSON) and Orpheus TTS.

    Groq has no embeddings endpoint: embed_texts raises LLMTransportError, so
    build_llm_client() pairs GroqClient with GeminiClient or HashEmbeddingClient for vectors.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.Client | None = None,
        *,
        sleep_fn: Callable[[float], None] = time.sleep,
        retry_base_delay_seconds: float = 1.0,
    ) -> None:
        self.settings = settings or get_settings()
        self._http = http_client
        self._sleep_fn = sleep_fn
        self._retry_base_delay = retry_base_delay_seconds

    # Same bounded retry policy as GeminiClient (it only touches settings/_sleep_fn/_retry_base_delay).
    _call_with_retry = GeminiClient._call_with_retry

    def _get_http(self) -> httpx.Client:
        if self._http is not None:
            return self._http
        api_key = self.settings.GROQ_API_KEY.strip()
        if not api_key:
            raise LLMTransportError("GROQ_API_KEY is missing; configure .env before live calls.")
        self._http = httpx.Client(
            base_url=self.settings.GROQ_BASE_URL.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx.Timeout(float(self.settings.LLM_TIMEOUT_SECONDS), connect=10.0),
        )
        return self._http

    @staticmethod
    def _raise_for_status(resp: httpx.Response) -> None:
        if resp.status_code < 400:
            return
        try:
            body = resp.json()
            err = body.get("error") if isinstance(body, dict) else None
        except ValueError:
            err = None
        err = err if isinstance(err, dict) else {}
        code_name = str(err.get("code") or "")
        message = str(err.get("message") or resp.text[:300])
        if resp.status_code == 400 and code_name == "json_validate_failed":
            # Output did not match the schema: BoundedSelfCorrection retries ValueError with feedback.
            raise ValueError(f"Groq structured output failed validation: {message}")
        retry_after = resp.headers.get("retry-after")
        if retry_after:
            # Parsed by _extract_retry_delay_seconds ("retry in Ns").
            message = f"{message} (retry in {retry_after}s)"
        raise GroqAPIError(resp.status_code, message)

    def generate_structured(
        self,
        call_key: str,
        system_prefix: str,
        user_content: str,
        response_schema: type[TModel],
        temperature: float | None = None,
    ) -> tuple[TModel, TokenUsage, int]:
        """Generate JSON validated against response_schema via Groq chat completions."""
        model_id, default_temp = self.settings.resolve_task_route(call_key)
        effective_temp = default_temp if temperature is None else temperature
        http = self._get_http()
        schema = response_schema.model_json_schema()

        if self.settings.GROQ_RESPONSE_FORMAT == "json_object":
            system_text = (
                f"{system_prefix}\n\nReturn exactly one JSON object that validates against this JSON Schema:\n"
                f"{json.dumps(schema, ensure_ascii=False)}"
            )
            response_format: dict[str, Any] = {"type": "json_object"}
        else:
            system_text = system_prefix
            response_format = {
                "type": "json_schema",
                "json_schema": {
                    "name": _GROQ_SCHEMA_NAME_RE.sub("_", response_schema.__name__)[:64] or "response",
                    "strict": False,
                    "schema": schema,
                },
            }

        payload: dict[str, Any] = {
            "model": model_id,
            "messages": [
                {"role": "system", "content": system_text},
                {"role": "user", "content": user_content},
            ],
            "temperature": effective_temp,
            "response_format": response_format,
        }

        def _post() -> dict[str, Any]:
            resp = http.post("/chat/completions", json=payload)
            self._raise_for_status(resp)
            return resp.json()

        t0 = time.perf_counter()
        data = self._call_with_retry(_post, label=f"generate_structured({call_key})")
        latency_ms = int((time.perf_counter() - t0) * 1000)

        choices = data.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("LLM returned empty response for structured output.")
        parsed = response_schema.model_validate_json(content)

        usage_raw = data.get("usage") or {}
        tokens_in = int(usage_raw.get("prompt_tokens") or 0)
        tokens_out = int(usage_raw.get("completion_tokens") or 0)
        cached_tokens = int((usage_raw.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
        usage = TokenUsage(
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cached_tokens=cached_tokens,
            model_id=model_id,
            estimated_cost_usd=self.settings.estimate_cost_usd(call_key, tokens_in, tokens_out),
        )
        return parsed, usage, latency_ms

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        raise LLMTransportError(
            "Groq has no embeddings API; set EMBEDDING_PROVIDER=gemini or EMBEDDING_PROVIDER=hash."
        )

    def _call_tts(self, text: str, voice: str) -> bytes:
        http = self._get_http()
        payload = {
            "model": self.settings.GROQ_TTS_MODEL_ID,
            "voice": voice,
            "input": text,
            "response_format": "wav",
        }

        def _post() -> bytes:
            resp = http.post("/audio/speech", json=payload, timeout=float(self.settings.TTS_TIMEOUT_SECONDS))
            self._raise_for_status(resp)
            return resp.content

        return _groq_wav_to_pcm(self._call_with_retry(_post, label="synthesize_speech(groq)"))

    def synthesize_speech(
        self,
        script_text: str,
        speakers: Sequence[str] | None,
        output_path: str | Path,
    ) -> Path:
        """Synthesize Listening audio per speaker turn (Groq has no multi-speaker request)."""
        cleaned = canonicalize_text(script_text).strip()
        if not cleaned:
            raise ValueError("script_text must be non-empty.")
        voices = [v.strip() for v in self.settings.GROQ_TTS_VOICES.split(",") if v.strip()] or ["troy"]
        speaker_list = list(dict.fromkeys(s.strip() for s in (speakers or []) if s and s.strip()))

        segments: list[tuple[str, str]] = []
        if len(speaker_list) >= 2:
            voice_map = {spk: voices[idx % len(voices)] for idx, spk in enumerate(speaker_list)}
            for spk, body in _parse_speaker_turns(cleaned, speaker_list):
                segments.append((voice_map.get(spk, voices[0]), body))
        else:
            only_speaker = speaker_list[0] if speaker_list else None
            segments.append((voices[0], _strip_single_speaker_prefix(cleaned, only_speaker)))

        pcm_segments: list[bytes] = []
        for voice, body in segments:
            for piece in _split_text_by_chars(body, max_chars=GROQ_TTS_MAX_CHARS):
                pcm_segments.append(self._call_tts(piece, voice))

        if not pcm_segments:
            raise ValueError("No speakable content found in script_text.")
        return _write_wav_atomic(_silence_pcm_bytes(TTS_SILENCE_MS).join(pcm_segments), output_path)


# ---------------------------------------------------------------------------
# FakeLLMClient (offline tests & evals --mock, Contract C)
# ---------------------------------------------------------------------------


def _hash_ngram_embedding(text: str, dim: int) -> np.ndarray:
    """Deterministic signed feature-hashing vector from word and char n-grams."""
    vec = np.zeros(dim, dtype=np.float32)
    normalized = canonicalize_text(text).lower().strip()
    if not normalized:
        return vec

    features: list[str] = []
    words = _WORD_TOKEN_RE.findall(normalized)
    for w in words:
        features.append(f"w:{w}")
        if len(w) >= 3:
            for i in range(len(w) - 2):
                features.append(f"c3:{w[i : i + 3]}")
    for i in range(len(words) - 1):
        features.append(f"bg:{words[i]}_{words[i + 1]}")
    if not features:
        features.append(f"raw:{normalized}")

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "little")
        idx = (val >> 1) % dim
        sign = 1.0 if (val & 1) else -1.0
        vec[idx] += sign

    norm = float(np.linalg.norm(vec))
    if norm > 0.0:
        vec /= norm
    return vec


class FakeLLMClient:
    """Thread-safe offline fake LLM client implementing Contract C (tasks.md)."""

    def __init__(
        self,
        responses: dict[str, list[Any] | Callable[..., Any]] | None = None,
        *,
        settings: Settings | None = None,
        tts_error: Exception | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._lock = threading.Lock()
        self._responses: dict[str, deque[Any] | Callable[..., Any]] = {}
        for key, val in (responses or {}).items():
            if callable(val):
                self._responses[key] = val
            else:
                self._responses[key] = deque(val)
        self._tts_error = tts_error
        self.calls: list[LLMCallRecord] = []
        self.tts_calls: list[dict[str, Any]] = []

    def generate_structured(
        self,
        call_key: str,
        system_prefix: str,
        user_content: str,
        response_schema: type[TModel],
        temperature: float | None = None,
    ) -> tuple[TModel, TokenUsage, int]:
        """Pop the next queued response (or call handler) for call_key under threading.Lock."""
        model_id, default_temp = self.settings.resolve_task_route(call_key)
        effective_temp = default_temp if temperature is None else temperature

        with self._lock:
            self.calls.append(
                LLMCallRecord(
                    call_key=call_key,
                    system_prefix=system_prefix,
                    user_content=user_content,
                    response_schema=response_schema,
                    temperature=effective_temp,
                )
            )
            entry = self._responses.get(call_key)
            if entry is None:
                raise KeyError(f"No fake response registered for call_key={call_key!r}")
            if callable(entry):
                handler = entry
                popped = None
            else:
                if not entry:
                    raise IndexError(f"Fake response queue exhausted for call_key={call_key!r}")
                handler = None
                popped = entry.popleft()

        raw = (
            handler(call_key, system_prefix, user_content, response_schema)
            if handler is not None
            else popped
        )

        if isinstance(raw, BaseException):
            raise raw
        if isinstance(raw, type) and issubclass(raw, BaseException):
            raise raw()

        if isinstance(raw, response_schema):
            parsed = raw
        elif isinstance(raw, str):
            parsed = response_schema.model_validate_json(raw)
        else:
            parsed = response_schema.model_validate(raw)

        tokens_in = max(1, count_words(system_prefix) + count_words(user_content))
        tokens_out = max(1, count_words(parsed.model_dump_json()))
        usage = TokenUsage(
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cached_tokens=0,
            model_id=model_id,
            estimated_cost_usd=self.settings.estimate_cost_usd(call_key, tokens_in, tokens_out),
        )
        return parsed, usage, 1

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        """Return deterministic L2-normalized float32 embeddings of shape (len(texts), EMBEDDING_DIM)."""
        dim = self.settings.EMBEDDING_DIM
        if not texts:
            return np.zeros((0, dim), dtype=np.float32)
        rows = [_hash_ngram_embedding(t, dim) for t in texts]
        return np.vstack(rows).astype(np.float32, copy=False)

    def synthesize_speech(
        self,
        script_text: str,
        speakers: Sequence[str] | None,
        output_path: str | Path,
    ) -> Path:
        """Write a valid silent 24kHz 16-bit mono WAV file (or raise configured error)."""
        with self._lock:
            self.tts_calls.append(
                {
                    "script_text": script_text,
                    "speakers": list(speakers) if speakers is not None else None,
                    "output_path": str(output_path),
                }
            )
            queued = self._responses.get("tts_speak")
            action: Any = None
            if callable(queued):
                action = queued
            elif isinstance(queued, deque) and queued:
                action = queued.popleft()

        if callable(action):
            action = action(script_text, speakers, output_path)
        if isinstance(action, BaseException):
            raise action
        if isinstance(action, type) and issubclass(action, BaseException):
            raise action()
        if self._tts_error is not None:
            raise self._tts_error

        pcm = _silence_pcm_bytes(500)
        return _write_wav_atomic(pcm, output_path)


# ---------------------------------------------------------------------------
# Provider routing: HashEmbeddingClient, CompositeLLMClient, build_llm_client
# ---------------------------------------------------------------------------


class HashEmbeddingClient:
    """Offline deterministic lexical embeddings (no API key). Only embed_texts is supported.

    Thresholds (plagiarism 0.80, dedup 0.90, weakness merge 0.82) were calibrated on Gemini
    embeddings; hash vectors still catch near-verbatim copies but merge fewer paraphrases.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def generate_structured(
        self,
        call_key: str,
        system_prefix: str,
        user_content: str,
        response_schema: type[TModel],
        temperature: float | None = None,
    ) -> tuple[TModel, TokenUsage, int]:
        raise LLMTransportError("HashEmbeddingClient cannot generate text; configure LLM_PROVIDER.")

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        dim = self.settings.EMBEDDING_DIM
        if not texts:
            return np.zeros((0, dim), dtype=np.float32)
        return np.vstack([_hash_ngram_embedding(t, dim) for t in texts]).astype(np.float32, copy=False)

    def synthesize_speech(
        self,
        script_text: str,
        speakers: Sequence[str] | None,
        output_path: str | Path,
    ) -> Path:
        raise LLMTransportError("HashEmbeddingClient cannot synthesize speech; configure TTS_PROVIDER.")


class CompositeLLMClient:
    """Routes each capability (text / embeddings / TTS) to its configured provider."""

    def __init__(
        self,
        *,
        text: LLMClientProtocol,
        embed: LLMClientProtocol,
        tts: LLMClientProtocol,
    ) -> None:
        self._text = text
        self._embed = embed
        self._tts = tts

    def generate_structured(
        self,
        call_key: str,
        system_prefix: str,
        user_content: str,
        response_schema: type[TModel],
        temperature: float | None = None,
    ) -> tuple[TModel, TokenUsage, int]:
        return self._text.generate_structured(
            call_key, system_prefix, user_content, response_schema, temperature
        )

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        return self._embed.embed_texts(texts)

    def synthesize_speech(
        self,
        script_text: str,
        speakers: Sequence[str] | None,
        output_path: str | Path,
    ) -> Path:
        return self._tts.synthesize_speech(script_text, speakers, output_path)


def build_llm_client(settings: Settings | None = None) -> LLMClientProtocol:
    """Build the live client from LLM_PROVIDER / EMBEDDING_PROVIDER / TTS_PROVIDER (keys checked lazily)."""
    cfg = settings or get_settings()
    if (cfg.LLM_PROVIDER, cfg.EMBEDDING_PROVIDER, cfg.TTS_PROVIDER) == ("gemini", "gemini", "gemini"):
        return GeminiClient(settings=cfg)
    gemini = GeminiClient(settings=cfg)
    groq = GroqClient(settings=cfg)
    text: LLMClientProtocol = groq if cfg.LLM_PROVIDER == "groq" else gemini
    embed: LLMClientProtocol = HashEmbeddingClient(settings=cfg) if cfg.EMBEDDING_PROVIDER == "hash" else gemini
    tts: LLMClientProtocol = groq if cfg.TTS_PROVIDER == "groq" else gemini
    return CompositeLLMClient(text=text, embed=embed, tts=tts)
