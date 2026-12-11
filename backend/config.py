"""Central application configuration, business thresholds, and model routing (P1)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Any, ClassVar, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent

DISCLAIMER_AI: str = (
    "Điểm ước lượng do AI chấm, chỉ dùng để luyện tập, không thay thế điểm thi chính thức"
)
DISCLAIMER_TEACHER: str = "Điểm đã được giáo viên duyệt"

TierName = Literal["TIER_1", "TIER_2"]


@dataclass(frozen=True)
class TaskRoute(Mapping[str, Any]):
    """Immutable routing entry supporting both attribute and dict-style access."""

    tier: TierName
    temperature: float

    def __getitem__(self, key: str) -> Any:
        if key == "tier":
            return self.tier
        if key == "temperature":
            return self.temperature
        raise KeyError(key)

    def __iter__(self) -> Iterator[str]:
        yield "tier"
        yield "temperature"

    def __len__(self) -> int:
        return 2


TASK_ROUTING: Mapping[str, TaskRoute] = MappingProxyType(
    {
        "uc01_writing_diag": TaskRoute("TIER_1", 0.0),
        "uc01_speaking_diag": TaskRoute("TIER_1", 0.0),
        "uc02_writing_grade": TaskRoute("TIER_2", 0.0),
        "uc03_classify_turn": TaskRoute("TIER_1", 0.0),
        "uc03_next_question": TaskRoute("TIER_1", 0.2),
        "uc03_speaking_grade": TaskRoute("TIER_2", 0.0),
        "uc04_topic_safety": TaskRoute("TIER_1", 0.0),
        "uc04_generate_item": TaskRoute("TIER_2", 0.3),
        "uc04_blind_solver": TaskRoute("TIER_2", 0.0),
        "uc05_extract_weaknesses": TaskRoute("TIER_1", 0.0),
        "uc05_generate_plan": TaskRoute("TIER_2", 0.0),
        "uc07_examiner_a": TaskRoute("TIER_2", 0.0),
        "uc07_examiner_b": TaskRoute("TIER_2", 0.2),
        "uc07_moderator": TaskRoute("TIER_2", 0.0),
        "uc10_recommendations": TaskRoute("TIER_1", 0.0),
        "assistant_chat": TaskRoute("TIER_1", 0.0),
    }
)


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or repository .env."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Immutable score disclaimers and routing table (spec.md section 2.2, plan.md section 1.3)
    DISCLAIMER_AI: ClassVar[str] = DISCLAIMER_AI
    DISCLAIMER_TEACHER: ClassVar[str] = DISCLAIMER_TEACHER
    TASK_ROUTING: ClassVar[Mapping[str, TaskRoute]] = TASK_ROUTING

    # 6 core variables from .env.example
    GEMINI_API_KEY: str = ""
    TIER_1_MODEL_ID: str = "gemini-3.5-flash-lite"
    TIER_2_MODEL_ID: str = "gemini-3.8-flash"
    EMBEDDING_MODEL_ID: str = "gemini-embedding-2"
    EMBEDDING_DIM: int = 768
    TTS_MODEL_ID: str = "gemini-3.8-flash-lite-tts"
    # Provider routing (Groq support). Text generation, embeddings and TTS are routed independently.
    LLM_PROVIDER: Literal["gemini", "groq"] = "gemini"
    EMBEDDING_PROVIDER: Literal["gemini", "hash"] = "gemini"
    TTS_PROVIDER: Literal["gemini", "groq"] = "gemini"
    GROQ_API_KEY: str = ""
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    GROQ_RESPONSE_FORMAT: Literal["json_schema", "json_object"] = "json_schema"
    GROQ_TTS_MODEL_ID: str = "canopylabs/orpheus-v1-english"
    GROQ_TTS_VOICES: str = "troy,hannah,austin"

    # Paths, timezone, and CORS
    DATABASE_URL: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'runtime' / 'ila.db').as_posix()}"
    CHECKPOINT_DB_PATH: Path = PROJECT_ROOT / "data" / "runtime" / "uc10_checkpoints.db"
    KNOWLEDGE_INDEX_PATH: Path = PROJECT_ROOT / "data" / "runtime" / "knowledge_index.npz"
    BANK_DIR: Path = PROJECT_ROOT / "data" / "bank"
    KNOWLEDGE_DIR: Path = PROJECT_ROOT / "data" / "knowledge"
    SEED_DIR: Path = PROJECT_ROOT / "data" / "seed"
    SKILLS_DIR: Path = PROJECT_ROOT / "skills"
    APP_TIMEZONE: str = "Asia/Ho_Chi_Minh"
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Business thresholds
    PLAGIARISM_THRESHOLD: float = 0.80
    BANK_DEDUP_THRESHOLD: float = 0.90
    SPEAKING_REPEAT_THRESHOLD: float = 0.82
    WEAKNESS_MERGE_THRESHOLD: float = 0.82
    CLASS_WEAKNESS_CLUSTER_THRESHOLD: float = 0.82
    SCORE_JUMP_THRESHOLD: float = 1.5
    HOURS_PER_HALF_BAND: int = 100
    INACTIVE_RETENTION_DAYS: int = 365

    # Harness limits, timeouts, and token pricing (USD per 1M tokens)
    MAX_SELF_CORRECTION_RETRIES: int = 2
    MAX_TRANSPORT_RETRIES: int = 2
    LLM_TIMEOUT_SECONDS: int = 45
    TTS_TIMEOUT_SECONDS: int = 120
    TIER_1_INPUT_PRICE_PER_1M: float = 0.10
    TIER_1_OUTPUT_PRICE_PER_1M: float = 0.40
    TIER_2_INPUT_PRICE_PER_1M: float = 0.30
    TIER_2_OUTPUT_PRICE_PER_1M: float = 2.50

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list of origin URLs.")
                return cls._validate_origin_items(parsed)
            return [item.strip() for item in stripped.split(",") if item.strip()]
        if isinstance(value, (list, tuple)):
            return cls._validate_origin_items(value)
        raise ValueError("CORS_ORIGINS must be a list of origin URLs or a comma-separated string.")

    @staticmethod
    def _validate_origin_items(items: list[Any] | tuple[Any, ...]) -> list[str]:
        origins: list[str] = []
        for item in items:
            if not isinstance(item, str):
                raise ValueError("CORS_ORIGINS entries must be strings.")
            cleaned = item.strip()
            if cleaned:
                origins.append(cleaned)
        return origins

    @property
    def embedding_space_id(self) -> str:
        """Identifier of the vector space produced by the active embedding provider.

        Stored in knowledge_index.npz so that switching EMBEDDING_PROVIDER (gemini <-> hash) is
        detected: both produce 768-dim vectors, but they are not comparable with each other.
        """
        if self.EMBEDDING_PROVIDER == "hash":
            return f"hash-ngram-v1/{self.EMBEDDING_DIM}"
        return self.EMBEDDING_MODEL_ID

    def resolve_task_route(self, call_key: str) -> tuple[str, float]:
        """Return (model_id, temperature) for one of the 16 registered call_keys."""
        route = TASK_ROUTING[call_key]
        model_id = self.TIER_1_MODEL_ID if route.tier == "TIER_1" else self.TIER_2_MODEL_ID
        return model_id, route.temperature

    def estimate_cost_usd(
        self,
        tier_or_call_key: str,
        tokens_in: int,
        tokens_out: int,
    ) -> float:
        """Estimate USD token cost by tier name, call_key, or configured model ID."""
        if tier_or_call_key in TASK_ROUTING:
            tier = TASK_ROUTING[tier_or_call_key].tier
        elif tier_or_call_key in ("TIER_1", self.TIER_1_MODEL_ID):
            tier = "TIER_1"
        elif tier_or_call_key in ("TIER_2", self.TIER_2_MODEL_ID):
            tier = "TIER_2"
        elif tier_or_call_key in ("EMBEDDING", "TTS", self.EMBEDDING_MODEL_ID, self.TTS_MODEL_ID):
            return 0.0
        else:
            raise KeyError(f"Unknown tier or call_key: {tier_or_call_key}")

        in_price = (
            self.TIER_1_INPUT_PRICE_PER_1M
            if tier == "TIER_1"
            else self.TIER_2_INPUT_PRICE_PER_1M
        )
        out_price = (
            self.TIER_1_OUTPUT_PRICE_PER_1M
            if tier == "TIER_1"
            else self.TIER_2_OUTPUT_PRICE_PER_1M
        )
        return (tokens_in * in_price + tokens_out * out_price) / 1_000_000.0


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance (call get_settings.cache_clear() in tests after env edits)."""
    return Settings()
