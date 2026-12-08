"""Shared offline pytest fixtures for IELTS Learning Agent (P1).

Keep T01 fixtures decoupled from downstream modules (db, llm, app) that are
implemented in later tasks.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
import pytest

from backend.config import Settings, get_settings


@pytest.fixture
def clean_config_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Clear all Settings env vars and reset get_settings() cache around each test."""
    for key in Settings.model_fields:
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    try:
        yield
    finally:
        get_settings.cache_clear()


@pytest.fixture
def tmp_runtime_paths(tmp_path: Path) -> dict[str, Path | str]:
    """Create isolated temporary directories and SQLite paths for offline tests."""
    runtime_dir = tmp_path / "data" / "runtime"
    bank_dir = tmp_path / "data" / "bank"
    knowledge_dir = tmp_path / "data" / "knowledge"
    seed_dir = tmp_path / "data" / "seed"
    skills_dir = tmp_path / "skills"

    for folder in (runtime_dir, bank_dir, knowledge_dir, seed_dir, skills_dir):
        folder.mkdir(parents=True, exist_ok=True)

    db_file = runtime_dir / "ila.db"
    return {
        "DATABASE_URL": f"sqlite:///{db_file.as_posix()}",
        "CHECKPOINT_DB_PATH": runtime_dir / "uc10_checkpoints.db",
        "KNOWLEDGE_INDEX_PATH": runtime_dir / "knowledge_index.npz",
        "BANK_DIR": bank_dir,
        "KNOWLEDGE_DIR": knowledge_dir,
        "SEED_DIR": seed_dir,
        "SKILLS_DIR": skills_dir,
    }
