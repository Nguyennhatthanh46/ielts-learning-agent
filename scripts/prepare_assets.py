"""Unified asset preparation CLI for IELTS Learning Agent (P2 - T08).

Supports 5 flags:
- --descriptors: Download & deterministically extract 120 Band Descriptor chunks
  (40 WT1 + 40 WT2 + 40 Speaking) from band_descriptors.txt URLs.
- --index: Build data/runtime/knowledge_index.npz (plagiarism corpus + R/L bank)
  and backfill embedding_blob for seed LearnerWeakness rows.
- --audio: Synthesize missing Listening .wav files for L001, practice parts,
  and placement listening clusters via llm.synthesize_speech.
- --placement-profiles: Build evals/datasets/placement_profiles.jsonl (12 profiles
  spanning Bands 4.0-8.0 covering EC-01.1..01.5) from existing ground-truth benchmarks.
- --retention-as-of YYYY-MM-DD: Run db.run_retention_cleanup and print summary.
"""

from __future__ import annotations

import argparse
from datetime import date
import io
import json
from pathlib import Path
import re
import sys
from typing import Any, Literal, Sequence

import httpx
import numpy as np
import pypdf
from sqlalchemy import select

# Allow direct invocation via `python scripts/prepare_assets.py`
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from backend.config import PROJECT_ROOT, get_settings
from backend.db import (
    LearnerWeakness,
    create_db_engine,
    init_db,
    make_session_factory,
    run_retention_cleanup,
    session_scope,
)
from backend.knowledge import BankService, KnowledgeIndex
from backend.llm import LLMClientProtocol, build_llm_client

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DESCRIPTOR_VERSION = "2023-05-public"

WRITING_T1_CRITERIA = [
    "Task Achievement",
    "Coherence and Cohesion",
    "Lexical Resource",
    "Grammatical Range and Accuracy",
]
WRITING_T2_CRITERIA = [
    "Task Response",
    "Coherence and Cohesion",
    "Lexical Resource",
    "Grammatical Range and Accuracy",
]
SPEAKING_CRITERIA = [
    "Fluency and Coherence",
    "Lexical Resource",
    "Grammatical Range and Accuracy",
    "Pronunciation",
]

_FOOTER_PREFIXES = (
    "Updated May",
    "Please visit IELTS.org",
    "Page ",
    "Writing Task 1 Band Descriptors",
    "Writing Task 2 Band Descriptors",
    "Speaking Band Descriptors",
    "Scoring criteria for Academic",
    "A script must fully fit",
    "Notes:",
    "(i) A candidate must",
    "(ii) A candidate will",
    "Band",
    "Score",
)

_BAND_DIGIT_RE = re.compile(r"^[0-9]$")


# ---------------------------------------------------------------------------
# 1. --descriptors: Download & deterministic PDF table extraction (120 chunks)
# ---------------------------------------------------------------------------


def parse_band_descriptors_urls(txt_path: Path) -> dict[str, str]:
    """Read Writing and Speaking PDF URLs from band_descriptors.txt."""
    text = txt_path.read_text(encoding="utf-8")
    urls = re.findall(r"https?://\S+\.pdf", text)
    mapping: dict[str, str] = {}
    for url in urls:
        lower = url.lower()
        if "writing" in lower and "writing" not in mapping:
            mapping["writing"] = url
        elif "speaking" in lower and "speaking" not in mapping:
            mapping["speaking"] = url
    if "writing" not in mapping or "speaking" not in mapping:
        raise ValueError(f"Could not find both writing and speaking PDF URLs in {txt_path}")
    return mapping


def _candidate_pdf_urls(url: str) -> list[str]:
    """Return primary URL plus official ielts.org downloadable-assets fallback if legacy path 404s."""
    candidates = [url]
    legacy = "/cdn/ielts-guides/"
    current = "/cdn/ielts-downloadable-assets/ielts-guidance-and-support/ielts-guides/"
    if legacy in url:
        candidates.append(url.replace(legacy, current))
    return candidates


def download_pdf_bytes(url: str, *, timeout: float = 30.0) -> tuple[bytes, str]:
    """Download PDF bytes with fallback to current ielts.org CDN path on 404."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; ILA-PrepareAssets/1.0)"}
    last_error: str = ""
    for candidate in _candidate_pdf_urls(url):
        try:
            resp = httpx.get(candidate, follow_redirects=True, timeout=timeout, headers=headers)
            if resp.status_code == 200 and resp.content[:4] == b"%PDF":
                return resp.content, str(resp.url)
            last_error = f"HTTP {resp.status_code} for {candidate}"
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
    raise RuntimeError(f"Failed to download valid PDF from {url}: {last_error}")


def _clean_cell_text(fragments: Sequence[str]) -> str:
    joined = " ".join(fragments)
    # Rejoin hyphenated line wraps like "self - correction" -> "self-correction"
    joined = re.sub(r"\s+-\s+", "-", joined)
    # Fix known PDF kerning splits in IELTS official PDFs
    joined = re.sub(r"\bt\s+hro\s+ughout\b", "throughout", joined)
    joined = re.sub(r"\s+", " ", joined).strip()
    # Fix space before punctuation
    joined = re.sub(r"\s+([.,;:!?])", r"\1", joined)
    return joined


def _extract_table_cells_from_pages(
    pages: Sequence[pypdf.PageObject],
    criteria: Sequence[str],
    header_keywords: Sequence[str],
) -> dict[tuple[int, str], str]:
    """Deterministically extract (band, criterion) -> text using exact PDF (x, y) coordinates."""
    cells: dict[tuple[int, str], list[str]] = {}
    band0_fragments: list[str] = []

    for page in pages:
        items: list[tuple[float, float, str]] = []

        def visitor(text: str, _cm: Any, tm: Any, _font_dict: Any, _font_size: Any) -> None:
            cleaned = text.strip()
            if cleaned:
                items.append((float(tm[4]), float(tm[5]), cleaned))

        page.extract_text(visitor_text=visitor)
        if not items:
            continue

        # Detect column start x-coordinates from the header row
        col_xs: list[float] = []
        header_y_min = 9999.0
        for kw in header_keywords:
            kw_low = kw.lower()
            found_x: float | None = None
            for x, y, t in items:
                if kw_low in t.lower() and y > 380.0:
                    found_x = x
                    header_y_min = min(header_y_min, y)
                    break
            if found_x is None:
                break
            col_xs.append(found_x)

        if len(col_xs) != 4:
            continue

        # Ignore page headers above header_y_min - 25 and page footers below y=25
        # Notice Band 0 can sit near the bottom of the final page, so filter footers by prefix/y
        current_band: int | None = None
        band_col_max_x = col_xs[0] - 8.0

        for x, y, t in items:
            # Skip header row and page top metadata
            if y >= header_y_min - 22.0:
                continue
            # Stop collecting Band 0 once page footer notes start
            if current_band == 0 and (
                t.startswith(("Notes:", "Scoring criteria", "Writing Task", "Speaking Band", "A script must"))
                or re.match(r"^\(\s*i+\s*\)", t)
            ):
                current_band = None
                continue

            # Skip known footer boilerplate lines
            if any(t.startswith(pref) for pref in _FOOTER_PREFIXES) or re.match(r"^\(\s*i+\s*\)", t):
                continue

            if x < band_col_max_x and _BAND_DIGIT_RE.match(t):
                current_band = int(t)
                continue

            if current_band is None:
                continue

            if current_band == 0:
                band0_fragments.append(t)
                continue

            # Assign text fragment to the right-most column whose start x <= x + 5
            col_idx = 0
            for idx, cx in enumerate(col_xs):
                if x >= cx - 5.0:
                    col_idx = idx
            crit_name = criteria[col_idx]
            cells.setdefault((current_band, crit_name), []).append(t)

    result: dict[tuple[int, str], str] = {}
    band0_text = _clean_cell_text(band0_fragments)
    for crit in criteria:
        for band in range(10):
            if band == 0:
                result[(0, crit)] = band0_text or "Does not attend / did not attempt the task."
            else:
                result[(band, crit)] = _clean_cell_text(cells.get((band, crit), []))
    return result


def parse_writing_pdf_bytes(pdf_bytes: bytes, source_url: str) -> dict[str, list[dict[str, Any]]]:
    """Parse IELTS Writing Band Descriptors PDF into 40 WT1 + 40 WT2 deterministic chunks."""
    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    t1_pages: list[pypdf.PageObject] = []
    t2_pages: list[pypdf.PageObject] = []

    for page in reader.pages:
        txt = page.extract_text() or ""
        if "Task Achievement" in txt and "Coherence" in txt:
            t1_pages.append(page)
        elif "Task Response" in txt and "Coherence" in txt:
            t2_pages.append(page)

    t1_cells = _extract_table_cells_from_pages(
        t1_pages,
        WRITING_T1_CRITERIA,
        ["Task Achievement", "Coherence", "Lexical Resource", "Grammatical Range"],
    )
    t2_cells = _extract_table_cells_from_pages(
        t2_pages,
        WRITING_T2_CRITERIA,
        ["Task Response", "Coherence", "Lexical Resource", "Grammatical Range"],
    )

    return {
        "writing_task1": _build_descriptor_records("writing_task1", WRITING_T1_CRITERIA, t1_cells, source_url),
        "writing_task2": _build_descriptor_records("writing_task2", WRITING_T2_CRITERIA, t2_cells, source_url),
    }


def parse_speaking_pdf_bytes(pdf_bytes: bytes, source_url: str) -> list[dict[str, Any]]:
    """Parse IELTS Speaking Band Descriptors PDF into 40 deterministic chunks."""
    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    spk_pages = [
        page
        for page in reader.pages
        if "Fluency and coherence" in (page.extract_text() or "")
    ]
    spk_cells = _extract_table_cells_from_pages(
        spk_pages,
        SPEAKING_CRITERIA,
        ["Fluency and coherence", "Lexical resource", "Grammatical range", "Pronunciation"],
    )
    return _build_descriptor_records("speaking", SPEAKING_CRITERIA, spk_cells, source_url)


def _criterion_code(criterion: str) -> str:
    return {
        "Task Achievement": "TA",
        "Task Response": "TR",
        "Coherence and Cohesion": "CC",
        "Lexical Resource": "LR",
        "Grammatical Range and Accuracy": "GRA",
        "Fluency and Coherence": "FC",
        "Pronunciation": "P",
    }[criterion]


def _build_descriptor_records(
    test_part: Literal["writing_task1", "writing_task2", "speaking"],
    criteria: Sequence[str],
    cells: dict[tuple[int, str], str],
    source_url: str,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for crit in criteria:
        code = _criterion_code(crit)
        for band in range(10):
            text = cells.get((band, crit), "").strip()
            if not text:
                raise ValueError(f"Empty descriptor extracted for {test_part}/{crit}/Band {band}")
            records.append(
                {
                    "descriptor_id": f"{test_part}:{code}:B{band}",
                    "test_part": test_part,
                    "criterion": crit,
                    "band": band,
                    "text": text,
                    "version": DESCRIPTOR_VERSION,
                    "source_url": source_url,
                }
            )
    return records


def prepare_descriptors(
    *,
    urls_file: Path | None = None,
    output_dir: Path | None = None,
    downloader: Any | None = None,
) -> dict[str, int]:
    """Download and extract 120 Band Descriptor chunks into data/knowledge/band_descriptors/."""
    settings = get_settings()
    src_file = urls_file or (PROJECT_ROOT / "band_descriptors.txt")
    out_dir = output_dir or (settings.KNOWLEDGE_DIR / "band_descriptors")
    out_dir.mkdir(parents=True, exist_ok=True)

    urls = parse_band_descriptors_urls(src_file)
    fetch = downloader or download_pdf_bytes

    writing_bytes, writing_url = fetch(urls["writing"])
    speaking_bytes, speaking_url = fetch(urls["speaking"])

    writing_chunks = parse_writing_pdf_bytes(writing_bytes, writing_url)
    speaking_chunks = parse_speaking_pdf_bytes(speaking_bytes, speaking_url)

    all_parts = {
        "writing_task1": writing_chunks["writing_task1"],
        "writing_task2": writing_chunks["writing_task2"],
        "speaking": speaking_chunks,
    }

    counts: dict[str, int] = {}
    for part_name, rows in all_parts.items():
        if len(rows) != 40:
            raise ValueError(f"Expected 40 chunks for {part_name}, got {len(rows)}")
        out_path = out_dir / f"{part_name}.jsonl"
        out_path.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
            encoding="utf-8",
        )
        counts[part_name] = len(rows)

    return counts


# ---------------------------------------------------------------------------
# 2. --index: Build knowledge_index.npz + backfill seed weakness embeddings
# ---------------------------------------------------------------------------


def prepare_index(
    *,
    bank_dir: Path | None = None,
    knowledge_dir: Path | None = None,
    index_path: Path | None = None,
    database_url: str | None = None,
    embedder: LLMClientProtocol | None = None,
    validate_minimums: bool = False,
) -> dict[str, Any]:
    """Build .npz vector index for plagiarism_corpus + R/L bank and backfill DB weakness embeddings."""
    settings = get_settings()
    client = embedder or build_llm_client(settings)
    bank = BankService(bank_dir=bank_dir or settings.BANK_DIR, validate_minimums=validate_minimums)
    k_index = KnowledgeIndex(
        knowledge_dir=knowledge_dir or settings.KNOWLEDGE_DIR,
        index_path=index_path or settings.KNOWLEDGE_INDEX_PATH,
        embedder=client,
        embedding_model_id=settings.embedding_space_id,
        embedding_dim=settings.EMBEDDING_DIM,
    )
    rl_texts = bank.get_rl_texts()
    saved_path = k_index.build_index(bank_items=rl_texts, embedder=client)

    # Re-embed EVERY LearnerWeakness row (not only NULL blobs): stored vectors may come from a previous
    # EMBEDDING_PROVIDER (gemini <-> hash, both 768-dim) and must live in the same space as the new index.
    backfilled = 0
    db_url = database_url or settings.DATABASE_URL
    engine = create_db_engine(db_url)
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as s:
        missing = s.scalars(select(LearnerWeakness)).all()
        if missing:
            vecs = client.embed_texts([w.weakness for w in missing])
            for row, vec in zip(missing, vecs):
                row.embedding_blob = np.asarray(vec, dtype=np.float32).tobytes()
                backfilled += 1

    return {
        "index_path": str(saved_path),
        "rl_items_indexed": len(rl_texts),
        "weaknesses_backfilled": backfilled,
    }


# ---------------------------------------------------------------------------
# 3. --audio: Synthesize missing Listening .wav files
# ---------------------------------------------------------------------------


def _extract_part_script(part: dict[str, Any]) -> str:
    if isinstance(part.get("text"), str) and part["text"].strip():
        return part["text"].strip()
    paras = part.get("paragraphs") or []
    lines = [str(p["text"]).strip() for p in paras if isinstance(p, dict) and p.get("text")]
    return "\n".join(lines)


def prepare_audio(
    *,
    bank_dir: Path | None = None,
    tts_client: LLMClientProtocol | None = None,
) -> dict[str, Any]:
    """Scan L001, practice listening parts, and placement listening clusters; synthesize missing .wav."""
    settings = get_settings()
    root = Path(bank_dir or settings.BANK_DIR).resolve()
    client = tts_client or build_llm_client(settings)

    candidate_files: list[Path] = []
    l001 = root / "practice" / "listening" / "full_tests" / "L001.json"
    if l001.is_file():
        candidate_files.append(l001)
    for folder in (
        root / "practice" / "listening" / "parts",
        root / "placement" / "listening",
    ):
        if folder.is_dir():
            candidate_files.extend(sorted(folder.glob("*.json")))

    synthesized: list[str] = []
    skipped: list[str] = []

    for json_path in candidate_files:
        raw = json.loads(json_path.read_text(encoding="utf-8"))
        content = raw.get("content") or {}
        parts = content.get("parts") or []
        if not parts and content.get("audio_path"):
            parts = [content]

        for part in parts:
            rel_audio = part.get("audio_path")
            if not rel_audio:
                continue
            out_path = (root / str(rel_audio)).resolve()
            if out_path.is_file():
                skipped.append(str(rel_audio))
                continue
            script = _extract_part_script(part)
            if not script:
                continue
            speakers = part.get("speakers")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            client.synthesize_speech(script, speakers, out_path)
            synthesized.append(str(rel_audio))

    return {"synthesized": synthesized, "skipped": skipped}


# ---------------------------------------------------------------------------
# 4. --placement-profiles: Build 12 deterministic profiles from real benchmarks
# ---------------------------------------------------------------------------


def _extract_part1_candidate_answers(transcript: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    qa: list[dict[str, Any]] = []
    last_q: str | None = None
    for turn in transcript:
        if turn.get("part") != "part1" or turn.get("turn_type") != "substantive":
            continue
        if turn.get("speaker") == "examiner":
            last_q = str(turn.get("text", ""))
        elif turn.get("speaker") == "candidate" and last_q is not None:
            qa.append({"question": last_q, "answer": str(turn.get("text", ""))})
            last_q = None
    return qa


def prepare_placement_profiles(
    *,
    evals_dir: Path | None = None,
    output_path: Path | None = None,
) -> Path:
    """Create 12 placement profiles (Bands 4.0-8.0, covering EC-01.1..01.5) from benchmark ground truth."""
    base_evals = evals_dir or (PROJECT_ROOT / "evals" / "datasets")
    w_path = base_evals / "writing_benchmark" / "writing_benchmark.jsonl"
    s_path = base_evals / "speaking_benchmark" / "speaking_benchmark.jsonl"
    out_file = output_path or (base_evals / "placement_profiles.jsonl")

    w_rows = [json.loads(line) for line in w_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    s_rows = [json.loads(line) for line in s_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    w_by_id = {r["essay_id"]: r for r in w_rows}
    s_by_id = {r["transcript_id"]: r for r in s_rows}

    # 12 deterministic profiles pairing R/L cluster accuracy scripts with real benchmark W/S entries
    # (Zero LLM ground-truth assignment; all W/S bands come strictly from verified benchmark files)
    specs: list[dict[str, Any]] = [
        # EC-01.1: Low band (~4.0) -> drops to low
        {
            "profile_id": "PLC-PROF-01",
            "ec_ref": "EC-01.1",
            "description": "Low-proficiency learner (~Band 4.0), drops to low difficulty on R/L.",
            "reading_clusters": [("mid", 0.2), ("low", 0.4)],
            "listening_clusters": [("mid", 0.2), ("low", 0.4)],
            "writing_id": "T2-E04",  # Band 4.5
            "speaking_id": "TR-004",  # Band 4.0
            "expected": {"reading_route": "down", "listening_route": "down", "confidence": "high"},
        },
        # EC-01.2: High band (~7.5) -> climbs to high, overall >= 6.5
        {
            "profile_id": "PLC-PROF-02",
            "ec_ref": "EC-01.2",
            "description": "High-proficiency learner (~Band 7.5), advances to high difficulty on R/L.",
            "reading_clusters": [("mid", 0.8), ("high", 0.8)],
            "listening_clusters": [("mid", 1.0), ("high", 0.8)],
            "writing_id": "T2-E01",  # Band 7.5
            "speaking_id": "TR-005",  # Band 7.5
            "expected": {"reading_route": "up", "listening_route": "up", "min_overall": 6.5},
        },
        # EC-01.3: Skewed skills (Reading ~7.0+, Writing 4.5) -> writing in recommended_focus
        {
            "profile_id": "PLC-PROF-03",
            "ec_ref": "EC-01.3",
            "description": "Skewed profile: strong Reading/Listening, weak Writing -> writing in recommended_focus.",
            "reading_clusters": [("mid", 0.8), ("high", 0.8)],
            "listening_clusters": [("mid", 0.8), ("high", 0.6)],
            "writing_id": "T2-E04",  # Band 4.5
            "speaking_id": "TR-002",  # Band 6.0
            "expected": {"recommended_focus_includes": "writing"},
        },
        # EC-01.4: Skipped Speaking -> assessed=False, band_estimate=None, overall_estimate=None
        {
            "profile_id": "PLC-PROF-04",
            "ec_ref": "EC-01.4",
            "description": "Learner skips Speaking section -> assessed=False and overall_estimate=None.",
            "reading_clusters": [("mid", 0.6), ("mid", 0.6)],
            "listening_clusters": [("mid", 0.6), ("mid", 0.6)],
            "writing_id": "T2-E05",  # Band 6.0
            "speaking_id": None,
            "expected": {"speaking_assessed": False, "overall_is_null": True},
        },
        # EC-01.5: Erratic answers causing difficulty reversal (mid -> low -> mid) -> stops at 3, confidence="low"
        {
            "profile_id": "PLC-PROF-05",
            "ec_ref": "EC-01.5",
            "description": "Erratic answers causing reversal mid->low->mid on R and mid->high->mid on L -> confidence=low.",
            "reading_clusters": [("mid", 0.2), ("low", 0.8), ("mid", 0.4)],
            "listening_clusters": [("mid", 0.8), ("high", 0.2), ("mid", 0.6)],
            "writing_id": "T2-E07",  # Band 5.5
            "speaking_id": "TR-010",  # Band 5.0
            "expected": {"reading_confidence": "low", "listening_confidence": "low", "max_clusters": 3},
        },
        # Additional 7 profiles spanning Bands 4.0 to 8.0
        {
            "profile_id": "PLC-PROF-06",
            "ec_ref": None,
            "description": "Very low learner (~Band 4.0) across all 4 skills.",
            "reading_clusters": [("mid", 0.0), ("low", 0.4)],
            "listening_clusters": [("mid", 0.2), ("low", 0.2)],
            "writing_id": "T2-E04",  # Band 4.5
            "speaking_id": "TR-001",  # Band 3.5
            "expected": {"target_band_approx": 4.0},
        },
        {
            "profile_id": "PLC-PROF-07",
            "ec_ref": None,
            "description": "Lower-intermediate learner (~Band 5.0).",
            "reading_clusters": [("mid", 0.2), ("low", 0.6)],
            "listening_clusters": [("mid", 0.4), ("mid", 0.4)],
            "writing_id": "T2-E10",  # Band 5.5
            "speaking_id": "TR-007",  # Band 4.5
            "expected": {"target_band_approx": 5.0},
        },
        {
            "profile_id": "PLC-PROF-08",
            "ec_ref": None,
            "description": "Mid-band learner (~Band 5.5).",
            "reading_clusters": [("mid", 0.6), ("mid", 0.6)],
            "listening_clusters": [("mid", 0.6), ("mid", 0.4)],
            "writing_id": "T2-E14",  # Band 5.5
            "speaking_id": "TR-008",  # Band 5.5
            "expected": {"target_band_approx": 5.5},
        },
        {
            "profile_id": "PLC-PROF-09",
            "ec_ref": None,
            "description": "Competent learner (~Band 6.0).",
            "reading_clusters": [("mid", 0.6), ("mid", 0.8)],
            "listening_clusters": [("mid", 0.6), ("mid", 0.6)],
            "writing_id": "T2-E11",  # Band 6.0
            "speaking_id": "TR-002",  # Band 6.0
            "expected": {"target_band_approx": 6.0},
        },
        {
            "profile_id": "PLC-PROF-10",
            "ec_ref": None,
            "description": "Upper-intermediate learner (~Band 6.5).",
            "reading_clusters": [("mid", 0.8), ("high", 0.6)],
            "listening_clusters": [("mid", 0.8), ("high", 0.6)],
            "writing_id": "T2-E02",  # Band 6.5
            "speaking_id": "TR-006",  # Band 6.5
            "expected": {"target_band_approx": 6.5},
        },
        {
            "profile_id": "PLC-PROF-11",
            "ec_ref": None,
            "description": "Good user (~Band 7.0).",
            "reading_clusters": [("mid", 0.8), ("high", 0.8)],
            "listening_clusters": [("mid", 0.8), ("high", 0.8)],
            "writing_id": "T2-E03",  # Band 7.0
            "speaking_id": "TR-003",  # Band 7.0
            "expected": {"target_band_approx": 7.0},
        },
        {
            "profile_id": "PLC-PROF-12",
            "ec_ref": None,
            "description": "Very good user (~Band 8.0) across all 4 skills.",
            "reading_clusters": [("mid", 1.0), ("high", 1.0)],
            "listening_clusters": [("mid", 1.0), ("high", 1.0)],
            "writing_id": "T2-E06",  # Band 8.0
            "speaking_id": "TR-009",  # Band 8.0
            "expected": {"target_band_approx": 8.0},
        },
    ]

    profiles: list[dict[str, Any]] = []
    for spec in specs:
        w_entry = w_by_id[spec["writing_id"]]
        s_entry = s_by_id[spec["speaking_id"]] if spec["speaking_id"] else None
        profiles.append(
            {
                "profile_id": spec["profile_id"],
                "ec_ref": spec["ec_ref"],
                "description": spec["description"],
                "reading_clusters": [
                    {"difficulty": diff, "accuracy": acc} for diff, acc in spec["reading_clusters"]
                ],
                "listening_clusters": [
                    {"difficulty": diff, "accuracy": acc} for diff, acc in spec["listening_clusters"]
                ],
                "writing_sample": {
                    "source_essay_id": w_entry["essay_id"],
                    "item_id": w_entry["item_id"],
                    "essay_text": w_entry["essay_text"],
                    "ground_truth_band": w_entry["overall_band"],
                },
                "speaking_sample": (
                    {
                        "source_transcript_id": s_entry["transcript_id"],
                        "item_id": s_entry["item_id"],
                        "part1_qa": _extract_part1_candidate_answers(s_entry["transcript"]),
                        "ground_truth_band": s_entry["overall_band"],
                    }
                    if s_entry is not None
                    else None
                ),
                "expected": spec["expected"],
                "source": "benchmark_derived",
                "license": "CC0-1.0",
                "author": "Project Team",
            }
        )

    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(
        "\n".join(json.dumps(p, ensure_ascii=False) for p in profiles) + "\n",
        encoding="utf-8",
    )
    return out_file


# ---------------------------------------------------------------------------
# 5. --retention-as-of YYYY-MM-DD
# ---------------------------------------------------------------------------


def prepare_retention(as_of_iso: str, *, database_url: str | None = None) -> dict[str, Any]:
    """Run F05.8 retention cleanup as of YYYY-MM-DD and return summary."""
    as_of = date.fromisoformat(as_of_iso)
    settings = get_settings()
    engine = create_db_engine(database_url or settings.DATABASE_URL)
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as s:
        return run_retention_cleanup(s, as_of)


# ---------------------------------------------------------------------------
# Unified CLI entrypoint
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare derived assets (descriptors, .npz index, TTS audio, placement profiles, retention)."
    )
    parser.add_argument(
        "--descriptors",
        action="store_true",
        help="Download & extract 120 Band Descriptor chunks from band_descriptors.txt.",
    )
    parser.add_argument(
        "--index",
        action="store_true",
        help="Build data/runtime/knowledge_index.npz and backfill seed weakness embeddings.",
    )
    parser.add_argument(
        "--audio",
        action="store_true",
        help="Synthesize missing Listening .wav files for L001, practice parts, and placement clusters.",
    )
    parser.add_argument(
        "--placement-profiles",
        action="store_true",
        help="Generate evals/datasets/placement_profiles.jsonl (12 profiles from benchmark ground truth).",
    )
    parser.add_argument(
        "--retention-as-of",
        metavar="YYYY-MM-DD",
        default=None,
        help="Run retention cleanup (365-day inactive rule) as of the given ISO date.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not any([args.descriptors, args.index, args.audio, args.placement_profiles, args.retention_as_of]):
        parser.print_help()
        return 0

    if args.descriptors:
        counts = prepare_descriptors()
        print(f"[descriptors] Extracted {sum(counts.values())} chunks: {counts}")

    if args.index:
        summary = prepare_index()
        print(f"[index] Built {summary['index_path']} (rl={summary['rl_items_indexed']}, backfilled={summary['weaknesses_backfilled']})")

    if args.audio:
        summary = prepare_audio()
        print(f"[audio] Synthesized={len(summary['synthesized'])}, Skipped={len(summary['skipped'])}")

    if args.placement_profiles:
        out = prepare_placement_profiles()
        print(f"[placement-profiles] Wrote 12 profiles to {out}")

    if args.retention_as_of:
        summary = prepare_retention(args.retention_as_of)
        print(
            f"[retention] as_of={args.retention_as_of} inactive={len(summary['inactive_learner_ids'])} "
            f"deleted={summary['deleted']}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
