"""Environment configuration resolved against an explicit project directory."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

RUBRIC_VERSION = "2023-05"
COLLECTION_NAME = "academic_writing_descriptors"
DEFAULT_PRACTICE_MODEL = "gemini-3.8-flash"
DEFAULT_PRACTICE_TTS_MODEL = "gemini-3.8-flash-lite-tts"
DESCRIPTORS_URL = "https://ielts.org/cdn/ielts-guides/ielts-writing-band-descriptors.pdf"
CRITERIA_URL = "https://ielts.org/cdn/ielts-guides/ielts-writing-key-assessment-criteria.pdf"


@dataclass(frozen=True)
class Settings:
    project_dir: Path
    model_id: str
    embedding_model: str
    embedding_dimensions: int
    vector_dir: Path
    rubric_dir: Path
    bank_dir: Path
    api_key: str = field(repr=False)
    practice_model_id: str = DEFAULT_PRACTICE_MODEL
    practice_tts_model_id: str = DEFAULT_PRACTICE_TTS_MODEL

    @classmethod
    def from_env(cls, project_dir: Path | None = None) -> "Settings":
        root = (project_dir or Path.cwd()).resolve()
        load_dotenv(root / ".env", override=False, encoding="utf-8-sig")

        def path(key: str, default: str) -> Path:
            value = Path(os.getenv(key, default))
            return (root / value).resolve()

        dimensions = int(os.getenv("IELTS_EMBEDDING_DIMENSIONS", "3072"))
        if not 1 <= dimensions <= 3072:
            raise ValueError("Embedding dimensions must be between 1 and 3072.")
        model = os.getenv("IELTS_MODEL_ID", "gemini-3.1-flash-lite").strip()
        practice_model = os.getenv("IELTS_PRACTICE_MODEL_ID", "").strip() or DEFAULT_PRACTICE_MODEL
        embedding = os.getenv("IELTS_EMBEDDING_MODEL", "gemini-embedding-2").strip()
        if not model or not embedding:
            raise ValueError("Generation and embedding model IDs must not be empty.")
        return cls(
            project_dir=root, model_id=model, embedding_model=embedding,
            embedding_dimensions=dimensions,
            vector_dir=path("IELTS_VECTOR_DIR", ".local/chroma"),
            rubric_dir=path("IELTS_RUBRIC_DIR", ".local/rubric"),
            bank_dir=path("IELTS_BANK_DIR", "data/bank"),
            api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            practice_model_id=practice_model,
            practice_tts_model_id=os.getenv("IELTS_PRACTICE_TTS_MODEL_ID", "").strip() or DEFAULT_PRACTICE_TTS_MODEL,
        )
