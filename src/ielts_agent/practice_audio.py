"""Render a verified Listening script as WAV using Gemini text-to-speech."""

import base64
import wave
from io import BytesIO
from time import perf_counter

from .config import Settings
from .practice import PracticeItem, SPEAKER_LABEL, supports_listening_audio
from .practice_generation import gemini_client, trace_run


class PracticeAudioError(RuntimeError):
    """The Listening audio could not be generated."""


def speech_request(text: str) -> tuple[list[dict], dict | list[dict]]:
    if not supports_listening_audio(text):
        raise ValueError("Listening scripts support at most two speakers.")
    sections = SPEAKER_LABEL.split(text)
    turns = [(label.strip().casefold(), speech.strip())
             for label, speech in zip(sections[1::2], sections[2::2]) if speech.strip()]
    speakers = list(dict.fromkeys(speaker for speaker, _ in turns))
    if len(speakers) < 2:
        narration = "\n\n".join(part.strip() for part in sections[::2] if part.strip())
        return [{"type": "text", "text": narration}], [{"voice": "Kore"}]

    if sections[0].strip():
        turns.insert(0, (speakers[0], sections[0].strip()))
    content = [
        {"type": "text", "text": speech, "annotations": [{"type": "speech_metadata", "speaker": speaker}]}
        for speaker, speech in turns
    ]
    voices = [{"speaker": speaker, "voice": voice} for speaker, voice in zip(speakers, ("Kore", "Puck"))]
    return content, {"speakers": voices}


def synthesize_listening_audio(item: PracticeItem, settings: Settings) -> bytes:
    trace = trace_run(settings.project_dir / ".local" / "practice_trace.jsonl", item.verification.run_id)
    started = perf_counter()
    model = settings.practice_tts_model_id
    try:
        content, voices = speech_request(item.text)
        with gemini_client(settings) as client:
            interaction = client.interactions.create(
                api_version="v1beta", model=model, store=False,
                input=[{"type": "user_input", "content": content}],
                response_format={"type": "audio", "mime_type": "audio/wav"},
                generation_config={"speech_config": voices},
            )
        if interaction.status != "completed" or not interaction.output_audio or not interaction.output_audio.data:
            raise ValueError("Gemini did not return complete audio.")
        wav = base64.b64decode(interaction.output_audio.data, validate=True)
        with wave.open(BytesIO(wav), "rb") as audio:
            frames = audio.getnframes()
            frame_size = audio.getnchannels() * audio.getsampwidth()
            if not frames or len(audio.readframes(frames)) != frames * frame_size:
                raise ValueError("Gemini returned incomplete WAV data.")
    except Exception as exc:
        trace("audio_error", item_id=item.item_id, model=model, error=type(exc).__name__,
              elapsed_ms=round((perf_counter() - started) * 1000))
        raise PracticeAudioError("Listening audio could not be generated.") from exc
    trace("audio_generated", item_id=item.item_id, model=model, bytes=len(wav),
          elapsed_ms=round((perf_counter() - started) * 1000))
    return wav
