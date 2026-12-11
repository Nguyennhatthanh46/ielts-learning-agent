"""Unit tests for T01 project initialization and configuration (backend/config.py)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
from zoneinfo import ZoneInfo
from pydantic import ValidationError
import pytest

from backend.config import (
    DISCLAIMER_AI,
    DISCLAIMER_TEACHER,
    PROJECT_ROOT,
    TASK_ROUTING,
    Settings,
    get_settings,
)

EXPECTED_TASK_ROUTING: dict[str, tuple[str, float]] = {
    "uc01_writing_diag": ("TIER_1", 0.0),
    "uc01_speaking_diag": ("TIER_1", 0.0),
    "uc02_writing_grade": ("TIER_2", 0.0),
    "uc03_classify_turn": ("TIER_1", 0.0),
    "uc03_next_question": ("TIER_1", 0.2),
    "uc03_speaking_grade": ("TIER_2", 0.0),
    "uc04_topic_safety": ("TIER_1", 0.0),
    "uc04_generate_item": ("TIER_2", 0.3),
    "uc04_blind_solver": ("TIER_2", 0.0),
    "uc05_extract_weaknesses": ("TIER_1", 0.0),
    "uc05_generate_plan": ("TIER_2", 0.0),
    "uc07_examiner_a": ("TIER_2", 0.0),
    "uc07_examiner_b": ("TIER_2", 0.2),
    "uc07_moderator": ("TIER_2", 0.0),
    "uc10_recommendations": ("TIER_1", 0.0),
    "assistant_chat": ("TIER_1", 0.0),
}


def test_default_api_key_is_empty_and_not_hardcoded(clean_config_env: None) -> None:
    """Verify API key defaults to empty string and no secret is hardcoded in source."""
    cfg = Settings(_env_file=None)
    assert cfg.GEMINI_API_KEY == ""

    config_source = (PROJECT_ROOT / "backend" / "config.py").read_text(encoding="utf-8")
    assert "AIza" not in config_source


def test_default_env_example_model_settings(clean_config_env: None) -> None:
    """Verify Settings includes all 9 active keys from .env.example (6 Gemini + 3 provider switches)."""
    cfg = Settings(_env_file=None)

    assert cfg.GEMINI_API_KEY == ""
    assert cfg.TIER_1_MODEL_ID == "gemini-3.5-flash-lite"
    assert cfg.TIER_2_MODEL_ID == "gemini-3.8-flash"
    assert cfg.EMBEDDING_MODEL_ID == "gemini-embedding-2"
    assert cfg.EMBEDDING_DIM == 768
    assert cfg.TTS_MODEL_ID == "gemini-3.8-flash-lite-tts"
    assert (cfg.LLM_PROVIDER, cfg.EMBEDDING_PROVIDER, cfg.TTS_PROVIDER) == ("gemini", "gemini", "gemini")
    assert cfg.GROQ_API_KEY == ""

    env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    env_keys = [
        line.split("=", 1)[0].strip()
        for line in env_example.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert len(env_keys) == 9
    for key in env_keys:
        assert key in Settings.model_fields


def test_default_paths_timezone_and_cors(clean_config_env: None) -> None:
    """Verify default runtime paths, IANA timezone availability, and CORS origins."""
    cfg = Settings(_env_file=None)

    assert cfg.DATABASE_URL.startswith("sqlite:///")
    assert cfg.DATABASE_URL.endswith("data/runtime/ila.db")
    assert Path(cfg.CHECKPOINT_DB_PATH) == PROJECT_ROOT / "data" / "runtime" / "uc10_checkpoints.db"
    assert Path(cfg.KNOWLEDGE_INDEX_PATH) == PROJECT_ROOT / "data" / "runtime" / "knowledge_index.npz"
    assert Path(cfg.BANK_DIR) == PROJECT_ROOT / "data" / "bank"
    assert Path(cfg.KNOWLEDGE_DIR) == PROJECT_ROOT / "data" / "knowledge"
    assert Path(cfg.SEED_DIR) == PROJECT_ROOT / "data" / "seed"
    assert Path(cfg.SKILLS_DIR) == PROJECT_ROOT / "skills"

    assert cfg.APP_TIMEZONE == "Asia/Ho_Chi_Minh"
    tz = ZoneInfo(cfg.APP_TIMEZONE)
    assert tz.key == "Asia/Ho_Chi_Minh"

    assert cfg.CORS_ORIGINS == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]


def test_default_thresholds_timeouts_retries_and_pricing(clean_config_env: None) -> None:
    """Verify business thresholds, harness limits, timeouts, and token pricing."""
    cfg = Settings(_env_file=None)

    assert cfg.PLAGIARISM_THRESHOLD == pytest.approx(0.80)
    assert cfg.BANK_DEDUP_THRESHOLD == pytest.approx(0.90)
    assert cfg.SPEAKING_REPEAT_THRESHOLD == pytest.approx(0.82)
    assert cfg.WEAKNESS_MERGE_THRESHOLD == pytest.approx(0.82)
    assert cfg.CLASS_WEAKNESS_CLUSTER_THRESHOLD == pytest.approx(0.82)
    assert cfg.SCORE_JUMP_THRESHOLD == pytest.approx(1.5)
    assert cfg.HOURS_PER_HALF_BAND == 100
    assert cfg.INACTIVE_RETENTION_DAYS == 365

    assert cfg.MAX_SELF_CORRECTION_RETRIES == 2
    assert cfg.MAX_TRANSPORT_RETRIES == 2
    assert cfg.LLM_TIMEOUT_SECONDS == 45
    assert cfg.TTS_TIMEOUT_SECONDS == 120

    assert cfg.TIER_1_INPUT_PRICE_PER_1M == pytest.approx(0.10)
    assert cfg.TIER_1_OUTPUT_PRICE_PER_1M == pytest.approx(0.40)
    assert cfg.TIER_2_INPUT_PRICE_PER_1M == pytest.approx(0.30)
    assert cfg.TIER_2_OUTPUT_PRICE_PER_1M == pytest.approx(2.50)

    # 500k input + 500k output on TIER_2 -> 0.5 * 0.30 + 0.5 * 2.50 = 1.40 USD
    assert cfg.estimate_cost_usd("uc02_writing_grade", 500_000, 500_000) == pytest.approx(1.40)
    assert cfg.estimate_cost_usd("TIER_1", 1_000_000, 1_000_000) == pytest.approx(0.50)
    assert cfg.estimate_cost_usd(cfg.EMBEDDING_MODEL_ID, 10_000, 0) == pytest.approx(0.0)
    with pytest.raises(KeyError):
        cfg.estimate_cost_usd("unknown_model", 100, 100)


def test_disclaimers_match_spec_and_resist_env_override(
    clean_config_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify mandatory Vietnamese score disclaimers match spec.md and cannot be tampered via env."""
    expected_ai = "Điểm ước lượng do AI chấm, chỉ dùng để luyện tập, không thay thế điểm thi chính thức"
    expected_teacher = "Điểm đã được giáo viên duyệt"

    assert DISCLAIMER_AI == expected_ai
    assert DISCLAIMER_TEACHER == expected_teacher

    monkeypatch.setenv("DISCLAIMER_AI", "tampered")
    monkeypatch.setenv("DISCLAIMER_TEACHER", "tampered")
    cfg = Settings(_env_file=None)
    assert cfg.DISCLAIMER_AI == expected_ai
    assert cfg.DISCLAIMER_TEACHER == expected_teacher


def test_task_routing_has_exact_16_call_keys_tiers_and_temperatures(
    clean_config_env: None,
) -> None:
    """Verify TASK_ROUTING matches all 16 call_keys, tiers, and temperatures in plan.md."""
    assert len(TASK_ROUTING) == 16
    assert set(TASK_ROUTING.keys()) == set(EXPECTED_TASK_ROUTING.keys())

    cfg = Settings(_env_file=None)
    assert cfg.TASK_ROUTING is TASK_ROUTING

    for call_key, (expected_tier, expected_temp) in EXPECTED_TASK_ROUTING.items():
        route = TASK_ROUTING[call_key]
        # Attribute and dict-style access both work for downstream teammates
        assert route.tier == expected_tier
        assert route.temperature == pytest.approx(expected_temp)
        assert route["tier"] == expected_tier
        assert route["temperature"] == pytest.approx(expected_temp)

        model_id, temp = cfg.resolve_task_route(call_key)
        expected_model = (
            cfg.TIER_1_MODEL_ID if expected_tier == "TIER_1" else cfg.TIER_2_MODEL_ID
        )
        assert model_id == expected_model
        assert temp == pytest.approx(expected_temp)

    with pytest.raises((FrozenInstanceError, TypeError)):
        TASK_ROUTING["uc02_writing_grade"].temperature = 0.9  # type: ignore[misc]

    with pytest.raises(TypeError):
        TASK_ROUTING["new_key"] = TASK_ROUTING["uc02_writing_grade"]  # type: ignore[index]

    with pytest.raises(KeyError):
        cfg.resolve_task_route("non_existent_call_key")


def test_environment_variable_and_dotenv_overrides(
    clean_config_env: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify environment variables and .env files override Settings fields cleanly."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-123")
    monkeypatch.setenv("TIER_1_MODEL_ID", "custom-tier1-model")
    monkeypatch.setenv("EMBEDDING_DIM", "512")
    monkeypatch.setenv("PLAGIARISM_THRESHOLD", "0.85")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "60")
    monkeypatch.setenv("BANK_DIR", str(tmp_path / "custom_bank"))
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000, http://127.0.0.1:3000")

    cfg = Settings(_env_file=None)
    assert cfg.GEMINI_API_KEY == "test-fake-key-123"
    assert cfg.TIER_1_MODEL_ID == "custom-tier1-model"
    assert cfg.EMBEDDING_DIM == 512
    assert cfg.PLAGIARISM_THRESHOLD == pytest.approx(0.85)
    assert cfg.LLM_TIMEOUT_SECONDS == 60
    assert Path(cfg.BANK_DIR) == tmp_path / "custom_bank"
    assert cfg.CORS_ORIGINS == ["http://localhost:3000", "http://127.0.0.1:3000"]
    assert cfg.resolve_task_route("uc01_writing_diag") == ("custom-tier1-model", 0.0)

    # Verify dotenv loading + extra="ignore"
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text(
        "TIER_2_MODEL_ID=dotenv-tier2-model\nUNRELATED_EXTRA_VAR=ignored\n",
        encoding="utf-8",
    )
    cfg_from_dotenv = Settings(_env_file=dotenv_path)
    assert cfg_from_dotenv.TIER_2_MODEL_ID == "dotenv-tier2-model"

    # Verify JSON-array CORS_ORIGINS and CWD-independent defaults
    monkeypatch.setenv("CORS_ORIGINS", '["http://localhost:4173"]')
    monkeypatch.delenv("BANK_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    cfg_from_other_cwd = Settings(_env_file=None)
    assert cfg_from_other_cwd.CORS_ORIGINS == ["http://localhost:4173"]
    assert Path(cfg_from_other_cwd.BANK_DIR) == PROJECT_ROOT / "data" / "bank"

    get_settings.cache_clear()
    cached = get_settings()
    assert cached.GEMINI_API_KEY == "test-fake-key-123"
    assert get_settings() is cached


def test_cors_origins_validation_edge_cases(
    clean_config_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify CORS_ORIGINS handles empty values and rejects non-string or invalid inputs."""
    monkeypatch.setenv("CORS_ORIGINS", "   ")
    assert Settings(_env_file=None).CORS_ORIGINS == []

    monkeypatch.setenv("CORS_ORIGINS", '["http://localhost:5173", null]')
    with pytest.raises(ValidationError):
        Settings(_env_file=None)

    monkeypatch.setenv("CORS_ORIGINS", "[123]")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)

    with pytest.raises(ValidationError):
        Settings(_env_file=None, CORS_ORIGINS=["http://localhost:5173", None])  # type: ignore[list-item]


def test_pytest_live_api_marker_registered(pytestconfig: pytest.Config) -> None:
    """Verify live_api marker is registered in pyproject.toml."""
    markers = pytestconfig.getini("markers")
    assert any(marker.startswith("live_api:") for marker in markers)
