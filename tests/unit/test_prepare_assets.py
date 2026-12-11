"""Offline unit tests for scripts/prepare_assets.py (P2 - T08).

All tests run 100% offline on tmp_path with FakeLLMClient and synthetic fixtures.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import select

from backend.config import PROJECT_ROOT
from backend.db import (
    Attempt,
    LearnerWeakness,
    StudyPlanRow,
    User,
    create_db_engine,
    init_db,
    make_session_factory,
    session_scope,
)
from backend.llm import FakeLLMClient
from scripts.prepare_assets import (
    SPEAKING_CRITERIA,
    WRITING_T1_CRITERIA,
    WRITING_T2_CRITERIA,
    _candidate_pdf_urls,
    _extract_table_cells_from_pages,
    build_parser,
    parse_band_descriptors_urls,
    prepare_audio,
    prepare_descriptors,
    prepare_index,
    prepare_placement_profiles,
    prepare_retention,
)


# ---------------------------------------------------------------------------
# Fake pypdf PageObject for deterministic offline table-column extraction test
# ---------------------------------------------------------------------------


class _FakePdfPage:
    def __init__(self, items: list[tuple[float, float, str]]) -> None:
        self._items = items

    def extract_text(self, visitor_text: Any = None) -> str:
        if visitor_text is not None:
            for x, y, txt in self._items:
                visitor_text(txt, [1, 0, 0, 1, 0, 0], [1, 0, 0, 1, x, y], {}, 10.0)
        return "\n".join(txt for _, _, txt in self._items)


def _make_fake_table_page(headers: list[str], bands: list[int], prefix: str) -> _FakePdfPage:
    col_xs = [55.0, 280.0, 505.0, 730.0]
    items: list[tuple[float, float, str]] = [
        (810.0, 510.0, "Please visit IELTS.org for updates"),
        (28.0, 440.0, "Band"),
    ]
    for cx, h in zip(col_xs, headers):
        items.append((cx, 450.0, h))

    y = 400.0
    for b in bands:
        items.append((25.0, y, str(b)))
        if b == 0:
            items.append((55.0, y, f"{prefix} band 0 did not attend"))
            items.append((55.0, y - 15.0, "Notes: footer note to ignore"))
        else:
            for idx, cx in enumerate(col_xs):
                items.append((cx, y, f"{prefix} col{idx} band{b} text."))
        y -= 35.0
    return _FakePdfPage(items)


# ---------------------------------------------------------------------------
# 1. --descriptors tests
# ---------------------------------------------------------------------------


def test_parse_urls_and_cdn_fallback(tmp_path: Path) -> None:
    txt = tmp_path / "band_descriptors.txt"
    txt.write_text(
        "Writing:\nhttps://ielts.org/cdn/ielts-guides/ielts-writing-band-descriptors.pdf\n"
        "Speaking:\nhttps://ielts.org/cdn/ielts-guides/ielts-speaking-band-descriptors.pdf\n",
        encoding="utf-8",
    )
    urls = parse_band_descriptors_urls(txt)
    assert urls["writing"].endswith("ielts-writing-band-descriptors.pdf")
    assert urls["speaking"].endswith("ielts-speaking-band-descriptors.pdf")

    candidates = _candidate_pdf_urls(urls["writing"])
    assert len(candidates) == 2
    assert "/cdn/ielts-downloadable-assets/ielts-guidance-and-support/ielts-guides/" in candidates[1]


def test_extract_table_cells_separates_4_columns_cleanly() -> None:
    page_top = _make_fake_table_page(
        ["Task Achievement", "Coherence", "Lexical Resource", "Grammatical Range"],
        [9, 8, 7, 6, 5],
        "WT1",
    )
    page_bot = _make_fake_table_page(
        ["Task Achievement", "Coherence", "Lexical Resource", "Grammatical Range"],
        [4, 3, 2, 1, 0],
        "WT1",
    )
    cells = _extract_table_cells_from_pages(
        [page_top, page_bot],  # type: ignore[list-item]
        WRITING_T1_CRITERIA,
        ["Task Achievement", "Coherence", "Lexical Resource", "Grammatical Range"],
    )
    assert len(cells) == 40
    assert cells[(9, "Task Achievement")] == "WT1 col0 band9 text."
    assert cells[(7, "Lexical Resource")] == "WT1 col2 band7 text."
    assert cells[(0, "Grammatical Range and Accuracy")] == "WT1 band 0 did not attend"
    assert "footer note" not in cells[(0, "Task Achievement")]


def test_prepare_descriptors_writes_120_chunks_offline(tmp_path: Path, monkeypatch: Any) -> None:
    urls_file = tmp_path / "band_descriptors.txt"
    urls_file.write_text(
        "https://ielts.org/writing.pdf\nhttps://ielts.org/speaking.pdf\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "band_descriptors"

    def _fake_writing(_bytes: bytes, url: str) -> dict[str, list[dict[str, Any]]]:
        return {
            "writing_task1": [
                {
                    "descriptor_id": f"writing_task1:{c[:2]}:B{b}",
                    "test_part": "writing_task1",
                    "criterion": c,
                    "band": b,
                    "text": f"WT1 {c} B{b}",
                    "version": "2023-05-public",
                    "source_url": url,
                }
                for c in WRITING_T1_CRITERIA
                for b in range(10)
            ],
            "writing_task2": [
                {
                    "descriptor_id": f"writing_task2:{c[:2]}:B{b}",
                    "test_part": "writing_task2",
                    "criterion": c,
                    "band": b,
                    "text": f"WT2 {c} B{b}",
                    "version": "2023-05-public",
                    "source_url": url,
                }
                for c in WRITING_T2_CRITERIA
                for b in range(10)
            ],
        }

    def _fake_speaking(_bytes: bytes, url: str) -> list[dict[str, Any]]:
        return [
            {
                "descriptor_id": f"speaking:{c[:2]}:B{b}",
                "test_part": "speaking",
                "criterion": c,
                "band": b,
                "text": f"SPK {c} B{b}",
                "version": "2023-05-public",
                "source_url": url,
            }
            for c in SPEAKING_CRITERIA
            for b in range(10)
        ]

    monkeypatch.setattr("scripts.prepare_assets.parse_writing_pdf_bytes", _fake_writing)
    monkeypatch.setattr("scripts.prepare_assets.parse_speaking_pdf_bytes", _fake_speaking)

    counts = prepare_descriptors(
        urls_file=urls_file,
        output_dir=out_dir,
        downloader=lambda u: (b"%PDF-1.4 fake", u),
    )
    assert counts == {"writing_task1": 40, "writing_task2": 40, "speaking": 40}
    for name in ("writing_task1", "writing_task2", "speaking"):
        lines = (out_dir / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
        assert len(lines) == 40


# ---------------------------------------------------------------------------
# 2. --index tests
# ---------------------------------------------------------------------------


def test_prepare_index_builds_npz_and_backfills_weakness_embeddings(tmp_path: Path) -> None:
    bank_dir = tmp_path / "bank"
    (bank_dir / "practice" / "reading" / "passages").mkdir(parents=True)
    (bank_dir / "practice" / "reading" / "passages" / "RP-001.json").write_text(
        json.dumps(
            {
                "item_id": "RP-001",
                "bank_partition": "practice",
                "skill": "reading",
                "question_type": "single_passage",
                "topic": "roman_concrete",
                "target_band": 6.5,
                "source": "self_written",
                "license": "CC0-1.0",
                "author": "Project Team",
                "created_at": "2026-12-07",
                "content": {"title": "Concrete", "text": "Ancient Roman concrete healed cracks."},
                "answer_key": [],
            }
        ),
        encoding="utf-8",
    )

    knowledge_dir = tmp_path / "knowledge"
    (knowledge_dir / "plagiarism_corpus").mkdir(parents=True)
    (knowledge_dir / "plagiarism_corpus" / "open_samples.jsonl").write_text(
        json.dumps({"corpus_id": "CORP-001", "text": "Sample essay on urban transport."}) + "\n",
        encoding="utf-8",
    )

    db_url = f"sqlite:///{(tmp_path / 'ila.db').as_posix()}"
    engine = create_db_engine(db_url)
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as s:
        s.add(User(user_id="learner_a1", display_name="A1", role="learner", class_id="CLASS-A"))
        s.flush()
        s.add(
            LearnerWeakness(
                weakness_id="WK-001",
                learner_id="learner_a1",
                skill="writing",
                scope_key="writing:grammar",
                weakness="Missing articles before singular countable nouns.",
                evidence_list_json="[]",
                first_seen=date(2026, 12, 1),
                last_seen=date(2026, 12, 1),
                embedding_blob=None,
            )
        )
        # Stale vector left over from a previous EMBEDDING_PROVIDER: must be re-embedded too (B4).
        s.add(
            LearnerWeakness(
                weakness_id="WK-002",
                learner_id="learner_a1",
                skill="writing",
                scope_key="writing:lexical",
                weakness="Repeats the same linking words in every paragraph.",
                evidence_list_json="[]",
                first_seen=date(2026, 12, 1),
                last_seen=date(2026, 12, 1),
                embedding_blob=np.ones(768, dtype=np.float32).tobytes(),
            )
        )

    index_path = tmp_path / "runtime" / "knowledge_index.npz"
    embedder = FakeLLMClient()
    res = prepare_index(
        bank_dir=bank_dir,
        knowledge_dir=knowledge_dir,
        index_path=index_path,
        database_url=db_url,
        embedder=embedder,
        validate_minimums=False,
    )
    assert index_path.is_file()
    assert res["rl_items_indexed"] == 1
    assert res["weaknesses_backfilled"] == 2

    with session_scope(factory) as s:
        wk = s.get(LearnerWeakness, "WK-001")
        assert wk is not None and wk.embedding_blob is not None
        wk2 = s.get(LearnerWeakness, "WK-002")
        assert wk2 is not None
        expected = embedder.embed_texts([wk2.weakness])[0].astype(np.float32).tobytes()
        assert wk2.embedding_blob == expected
        vec = np.frombuffer(wk.embedding_blob, dtype=np.float32)
        assert vec.shape == (768,)


# ---------------------------------------------------------------------------
# 3. --audio tests (including 3-speaker L001 Part 3 & skip existing)
# ---------------------------------------------------------------------------


def test_prepare_audio_synthesizes_only_missing_wavs_including_3_speakers(tmp_path: Path) -> None:
    bank_dir = tmp_path / "bank"
    (bank_dir / "practice" / "listening" / "full_tests").mkdir(parents=True)
    (bank_dir / "practice" / "listening" / "parts").mkdir(parents=True)
    (bank_dir / "placement" / "listening").mkdir(parents=True)

    # Pre-existing WAV that should be skipped
    existing_wav = bank_dir / "practice" / "listening" / "parts" / "audio" / "LP-001.wav"
    existing_wav.parent.mkdir(parents=True)
    existing_wav.write_bytes(b"RIFF-existing")

    (bank_dir / "practice" / "listening" / "parts" / "LP-001.json").write_text(
        json.dumps(
            {
                "item_id": "LP-001",
                "content": {
                    "parts": [
                        {
                            "audio_path": "practice/listening/parts/audio/LP-001.wav",
                            "speakers": ["Speaker 1", "Speaker 2"],
                            "paragraphs": [{"text": "Speaker 1: Hello."}],
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    (bank_dir / "practice" / "listening" / "full_tests" / "L001.json").write_text(
        json.dumps(
            {
                "item_id": "L001",
                "content": {
                    "parts": [
                        {
                            "part_number": 3,
                            "audio_path": "practice/listening/full_tests/audio/L001_P3.wav",
                            "speakers": ["Dr Lewis", "Maya", "Oliver"],
                            "paragraphs": [
                                {"text": "Dr Lewis: Let us review the lab data."},
                                {"text": "Maya: The readings rose sharply."},
                                {"text": "Oliver: I checked the calibration twice."},
                            ],
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    (bank_dir / "placement" / "listening" / "PLC-L-MID-01.json").write_text(
        json.dumps(
            {
                "item_id": "PLC-L-MID-01",
                "content": {
                    "parts": [
                        {
                            "audio_path": "placement/listening/audio/PLC-L-MID-01.wav",
                            "speakers": ["Speaker 1"],
                            "paragraphs": [{"text": "Speaker 1: Welcome to the library tour."}],
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    tts = FakeLLMClient()
    res = prepare_audio(bank_dir=bank_dir, tts_client=tts)
    assert res["skipped"] == ["practice/listening/parts/audio/LP-001.wav"]
    assert set(res["synthesized"]) == {
        "practice/listening/full_tests/audio/L001_P3.wav",
        "placement/listening/audio/PLC-L-MID-01.wav",
    }
    assert (bank_dir / "practice" / "listening" / "full_tests" / "audio" / "L001_P3.wav").is_file()
    assert (bank_dir / "placement" / "listening" / "audio" / "PLC-L-MID-01.wav").is_file()
    assert existing_wav.read_bytes() == b"RIFF-existing"
    assert any(c["speakers"] == ["Dr Lewis", "Maya", "Oliver"] for c in tts.tts_calls)


# ---------------------------------------------------------------------------
# 4. --placement-profiles tests
# ---------------------------------------------------------------------------


def test_prepare_placement_profiles_creates_12_valid_profiles(tmp_path: Path) -> None:
    out_file = tmp_path / "placement_profiles.jsonl"
    result_path = prepare_placement_profiles(
        evals_dir=PROJECT_ROOT / "evals" / "datasets",
        output_path=out_file,
    )
    assert result_path == out_file
    rows = [json.loads(l) for l in out_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(rows) == 12

    ec_refs = {r["ec_ref"] for r in rows if r["ec_ref"]}
    assert ec_refs == {"EC-01.1", "EC-01.2", "EC-01.3", "EC-01.4", "EC-01.5"}

    ec04 = [r for r in rows if r["ec_ref"] == "EC-01.4"][0]
    assert ec04["speaking_sample"] is None

    # Verify 0% overlap with skills/*/examples/
    example_texts = [
        p.read_text(encoding="utf-8")
        for p in (PROJECT_ROOT / "skills").glob("*/examples/*")
        if p.is_file()
    ]
    for r in rows:
        essay_snippet = r["writing_sample"]["essay_text"][:100]
        assert all(essay_snippet not in ex for ex in example_texts)


# ---------------------------------------------------------------------------
# 5. --retention-as-of & CLI parser tests
# ---------------------------------------------------------------------------


def test_prepare_retention_deletes_inactive_keeps_attempts(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'retention.db').as_posix()}"
    engine = create_db_engine(db_url)
    init_db(engine)
    factory = make_session_factory(engine)

    with session_scope(factory) as s:
        s.add_all(
            [
                User(
                    user_id="old_learner",
                    display_name="Old",
                    role="learner",
                    class_id="CLASS-A",
                    last_login_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
                ),
                User(
                    user_id="active_learner",
                    display_name="Active",
                    role="learner",
                    class_id="CLASS-A",
                    last_login_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
                ),
            ]
        )
        s.flush()
        s.add_all(
            [
                LearnerWeakness(
                    weakness_id="WK-OLD",
                    learner_id="old_learner",
                    skill="writing",
                    scope_key="writing:grammar",
                    weakness="Old weakness",
                    evidence_list_json="[]",
                    first_seen=date(2025, 1, 1),
                    last_seen=date(2025, 1, 1),
                ),
                StudyPlanRow(
                    plan_id="PL-OLD",
                    learner_id="old_learner",
                    target_band=6.5,
                    exam_date=date(2025, 6, 1),
                    weekly_hours_limit=6.0,
                    approval_status="approved",
                    priority_weakness_ids_json="[]",
                    weeks_json="[]",
                ),
                Attempt(
                    attempt_id="ATT-OLD",
                    learner_id="old_learner",
                    class_id="CLASS-A",
                    uc_type="uc04",
                    skill="reading",
                    item_id="R001",
                    status="scored",
                ),
            ]
        )

    summary = prepare_retention("2026-12-09", database_url=db_url)
    assert summary["inactive_learner_ids"] == ["old_learner"]
    assert summary["deleted"]["learner_weaknesses"] == 1
    assert summary["deleted"]["study_plans"] == 1

    with session_scope(factory) as s:
        # Attempts are preserved
        assert s.get(Attempt, "ATT-OLD") is not None
        assert s.scalars(select(LearnerWeakness)).all() == []


def test_cli_parser_has_all_5_flags() -> None:
    parser = build_parser()
    args = parser.parse_args(
        ["--descriptors", "--index", "--audio", "--placement-profiles", "--retention-as-of", "2026-12-09"]
    )
    assert args.descriptors is True
    assert args.index is True
    assert args.audio is True
    assert args.placement_profiles is True
    assert args.retention_as_of == "2026-12-09"
