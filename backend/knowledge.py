"""BankService and KnowledgeIndex (P2 - T07).

Provides:
- BankService: startup gate validation, multi-format bank normalization, 3-way
  isolation (search_items, get_item, get_answer_key), and hot registration for
  runtime UC-04 generated items.
- KnowledgeIndex: deterministic Band Descriptor retrieval (0..9), Vietnamese
  common error notes filtering, L2-normalized float32 .npz vector cache with
  atomic saves, plagiarism detection, and bank similarity deduplication.
"""

from __future__ import annotations

import copy
import csv
import json
import logging
import os
from pathlib import Path
import re
import threading
from typing import Any, Literal, Sequence

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.config import get_settings
from backend.db import Attempt, PlacementSession, loads_json
from backend.llm import LLMClientProtocol
from backend.schemas import (
    BankItemDetail,
    BankItemMetadata,
    BankItemSummary,
    GeneratedPracticeSet,
    Provenance,
)
from backend.security import (
    ActorContext,
    SecurityError,
    assert_can_access_learner,
    record_audit_log,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Errors & Constants
# ---------------------------------------------------------------------------


class BankValidationError(ValueError):
    """Raised when BankService Startup Gate detects missing or invalid items."""


WRITING_TASK2_REQUIRED_TYPES: frozenset[str] = frozenset(
    {
        "opinion",
        "discussion",
        "problem_solution",
        "advantages_disadvantages",
        "two_part_question",
    }
)

CRITERION_ALIASES: dict[str, dict[str, str]] = {
    "writing_task1": {
        "TA": "Task Achievement",
        "TASK ACHIEVEMENT": "Task Achievement",
        "CC": "Coherence and Cohesion",
        "COHERENCE AND COHESION": "Coherence and Cohesion",
        "LR": "Lexical Resource",
        "LEXICAL RESOURCE": "Lexical Resource",
        "GRA": "Grammatical Range and Accuracy",
        "GRAMMATICAL RANGE AND ACCURACY": "Grammatical Range and Accuracy",
    },
    "writing_task2": {
        "TR": "Task Response",
        "TASK RESPONSE": "Task Response",
        "CC": "Coherence and Cohesion",
        "COHERENCE AND COHESION": "Coherence and Cohesion",
        "LR": "Lexical Resource",
        "LEXICAL RESOURCE": "Lexical Resource",
        "GRA": "Grammatical Range and Accuracy",
        "GRAMMATICAL RANGE AND ACCURACY": "Grammatical Range and Accuracy",
    },
    "speaking": {
        "FC": "Fluency and Coherence",
        "FLUENCY AND COHERENCE": "Fluency and Coherence",
        "LR": "Lexical Resource",
        "LEXICAL RESOURCE": "Lexical Resource",
        "GRA": "Grammatical Range and Accuracy",
        "GRAMMATICAL RANGE AND ACCURACY": "Grammatical Range and Accuracy",
        "P": "Pronunciation",
        "PR": "Pronunciation",
        "PRONUNCIATION": "Pronunciation",
    },
}

_STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "an", "the", "and", "or", "but", "if", "then", "else", "when", "while",
        "for", "of", "to", "in", "on", "at", "by", "from", "with", "about", "as",
        "into", "like", "through", "after", "over", "between", "out", "against",
        "during", "without", "before", "under", "around", "among", "is", "am", "are",
        "was", "were", "be", "been", "being", "have", "has", "had", "do", "does",
        "did", "will", "would", "shall", "should", "can", "could", "may", "might",
        "must", "that", "this", "these", "those", "it", "its", "they", "them",
        "their", "theirs", "we", "us", "our", "ours", "you", "your", "yours", "he",
        "him", "his", "she", "her", "hers", "i", "me", "my", "mine", "who", "whom",
        "which", "what", "whose", "where", "why", "how", "all", "any", "both",
        "each", "few", "more", "most", "other", "some", "such", "no", "nor", "not",
        "only", "own", "same", "so", "than", "too", "very", "just", "also", "there",
        "here", "up", "down", "off", "again", "further", "once",
    }
)

_WORD_RE = re.compile(r"[a-z0-9]+(?:'[a-z0-9]+)?")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


# ---------------------------------------------------------------------------
# Pure lexical helpers (CPU-only)
# ---------------------------------------------------------------------------


def _tokenize_words(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def _ngram_containment(source_tokens: Sequence[str], target_tokens: Sequence[str], n: int) -> float:
    """Compute fraction of source n-grams contained in target n-grams."""
    if len(source_tokens) < n or len(target_tokens) < n:
        return 0.0
    src_ngrams = {tuple(source_tokens[i : i + n]) for i in range(len(source_tokens) - n + 1)}
    tgt_ngrams = {tuple(target_tokens[i : i + n]) for i in range(len(target_tokens) - n + 1)}
    if not src_ngrams:
        return 0.0
    return len(src_ngrams & tgt_ngrams) / len(src_ngrams)


def _split_sentences(text: str, *, min_words: int = 6) -> list[str]:
    sentences: list[str] = []
    for raw in _SENTENCE_SPLIT_RE.split(text.strip()):
        cleaned = raw.strip()
        if cleaned and len(_tokenize_words(cleaned)) >= min_words:
            sentences.append(cleaned)
    return sentences


def _content_word_set(sentence: str) -> set[str]:
    return {w for w in _tokenize_words(sentence) if w not in _STOPWORDS and len(w) > 1}


def _mean_top_sentence_jaccard(essay_text: str, corpus_text: str) -> tuple[float, list[str]]:
    """Compute mean of best content-word Jaccard per essay sentence (>= 6 words)."""
    essay_sents = _split_sentences(essay_text, min_words=6)
    corpus_sents = _split_sentences(corpus_text, min_words=6)
    if not essay_sents or not corpus_sents:
        return 0.0, []

    corpus_sets = [_content_word_set(s) for s in corpus_sents]
    best_scores: list[float] = []
    matched_spans: list[str] = []

    for sent in essay_sents:
        e_set = _content_word_set(sent)
        if not e_set:
            continue
        best = 0.0
        for c_set in corpus_sets:
            if not c_set:
                continue
            union = len(e_set | c_set)
            if union > 0:
                score = len(e_set & c_set) / union
                if score > best:
                    best = score
        best_scores.append(best)
        if best >= 0.45:
            matched_spans.append(sent)

    if not best_scores:
        return 0.0, []
    return sum(best_scores) / len(best_scores), matched_spans


def _l2_normalize_matrix(matrix: np.ndarray) -> np.ndarray:
    arr = np.asarray(matrix, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    if arr.shape[0] == 0:
        return arr
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return (arr / norms).astype(np.float32)


def _csv_to_markdown(headers: list[str], rows: list[list[str]]) -> str:
    if not headers:
        return ""
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        padded = row + [""] * max(0, len(headers) - len(row))
        lines.append("| " + " | ".join(padded[: len(headers)]) + " |")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# BankService
# ---------------------------------------------------------------------------


class BankService:
    """In-memory indexed question bank with Startup Gate and 3-way isolation."""

    def __init__(
        self,
        bank_dir: str | Path | None = None,
        *,
        validate_minimums: bool = True,
    ) -> None:
        settings = get_settings()
        self.bank_dir: Path = Path(bank_dir if bank_dir is not None else settings.BANK_DIR).resolve()
        self._lock = threading.RLock()
        self._items: dict[str, dict[str, Any]] = {}
        self._paths: dict[str, Path] = {}
        self.reload(validate_minimums=validate_minimums)

    def reload(self, *, validate_minimums: bool = True) -> None:
        """Scan BANK_DIR recursively, validate metadata, normalize, and check Startup Gate."""
        if not self.bank_dir.is_dir():
            raise BankValidationError(f"BANK_DIR does not exist: {self.bank_dir}")

        loaded: dict[str, dict[str, Any]] = {}
        paths: dict[str, Path] = {}
        json_files = sorted(self.bank_dir.rglob("*.json"))

        for file_path in json_files:
            try:
                raw = json.loads(file_path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise BankValidationError(f"Invalid JSON in {file_path}: {exc}") from exc

            if not isinstance(raw, dict):
                raise BankValidationError(f"Bank item must be a JSON object: {file_path}")

            normalized = self._validate_and_normalize(raw, file_path)
            item_id = normalized["item_id"]
            if item_id in loaded:
                raise BankValidationError(f"Duplicate item_id '{item_id}' in {file_path}")
            loaded[item_id] = normalized
            paths[item_id] = file_path

        if validate_minimums:
            self._check_startup_minimums(loaded)

        with self._lock:
            self._items = loaded
            self._paths = paths

    def _validate_and_normalize(self, raw: dict[str, Any], file_path: Path | None) -> dict[str, Any]:
        """Validate BankItemMetadata (+ Provenance for GEN-*) and normalize content."""
        try:
            meta = BankItemMetadata.model_validate(raw)
        except Exception as exc:
            raise BankValidationError(
                f"Startup Gate metadata validation failed for {file_path or raw.get('item_id')}: {exc}"
            ) from exc

        if meta.item_id.startswith("GEN-"):
            if not raw.get("provenance"):
                raise BankValidationError(
                    f"Generated item '{meta.item_id}' requires non-null provenance."
                )
            try:
                Provenance.model_validate(raw["provenance"])
            except Exception as exc:
                raise BankValidationError(
                    f"Generated item '{meta.item_id}' has invalid provenance: {exc}"
                ) from exc

        item = copy.deepcopy(raw)
        item["item_id"] = meta.item_id
        item["bank_partition"] = meta.bank_partition
        item["skill"] = meta.skill
        item["question_type"] = meta.question_type
        item["topic"] = meta.topic
        item["target_band"] = meta.target_band
        item["difficulty"] = meta.difficulty
        item["source"] = meta.source
        item["license"] = meta.license
        item["author"] = meta.author
        item["created_at"] = meta.created_at.isoformat()

        # Infer task_type for writing items if omitted
        if meta.skill == "writing" and not item.get("task_type"):
            item["task_type"] = self._infer_writing_task_type(meta.item_id, file_path)

        # Default recommended_minutes
        if item.get("recommended_minutes") is None:
            item["recommended_minutes"] = self._default_recommended_minutes(item)

        content = item.get("content")
        if not isinstance(content, dict):
            content = {}
            item["content"] = content

        if meta.skill in ("reading", "listening"):
            self._normalize_rl_content(content, file_path)
        elif meta.skill == "writing":
            self._normalize_writing_content(content, file_path)
        elif meta.skill == "speaking":
            self._normalize_speaking_content(content)

        return item

    def _infer_writing_task_type(self, item_id: str, file_path: Path | None) -> str | None:
        upper_id = item_id.upper()
        if upper_id.startswith("WT1-"):
            return "task1"
        if upper_id.startswith("WT2-") or upper_id.startswith("PLC-W-"):
            return "task2"
        if file_path is not None:
            parts_lower = [p.lower() for p in file_path.parts]
            if "writing_task_1" in parts_lower or "writing_task1" in parts_lower:
                return "task1"
            if "writing_task_2" in parts_lower or "writing_task2" in parts_lower:
                return "task2"
        return None

    @staticmethod
    def _default_recommended_minutes(item: dict[str, Any]) -> int | None:
        if item.get("bank_partition") == "placement":
            return None
        skill = item.get("skill")
        qtype = item.get("question_type")
        if skill == "writing":
            return 20 if item.get("task_type") == "task1" else 40
        if skill == "reading":
            return 60 if qtype == "full_test" else 20
        if skill == "listening":
            return 30 if qtype == "full_test" else 10
        if skill == "speaking":
            return 15
        return None

    def _to_bank_relative_posix(self, rel_or_local: str | None, file_path: Path | None) -> str | None:
        if not rel_or_local:
            return None
        cleaned = rel_or_local.replace("\\", "/").lstrip("/")
        # If already a valid path rooted at bank_dir (e.g., "practice/..." or "placement/..."), keep it.
        if cleaned.startswith(("practice/", "placement/")):
            return cleaned
        if file_path is not None:
            candidate = (file_path.parent / cleaned).resolve()
            if candidate.is_relative_to(self.bank_dir):
                return candidate.relative_to(self.bank_dir).as_posix()
        return cleaned

    def _normalize_rl_content(self, content: dict[str, Any], file_path: Path | None) -> None:
        if content.get("audio_path"):
            content["audio_path"] = self._to_bank_relative_posix(content["audio_path"], file_path)

        # Flat questions
        if isinstance(content.get("questions"), list):
            for q in content["questions"]:
                if isinstance(q, dict) and q.get("allow_number") is None:
                    q["allow_number"] = False

        # Hierarchical passages / parts
        for section_key in ("passages", "parts"):
            sections = content.get(section_key)
            if not isinstance(sections, list):
                continue
            for sec in sections:
                if not isinstance(sec, dict):
                    continue
                if sec.get("audio_path"):
                    sec["audio_path"] = self._to_bank_relative_posix(sec["audio_path"], file_path)
                for grp in sec.get("question_groups") or []:
                    if not isinstance(grp, dict):
                        continue
                    grp_type = grp.get("question_type")
                    grp_wl = grp.get("word_limit")
                    grp_allow_num = grp.get("allow_number")
                    grp_opts = grp.get("shared_options")
                    grp_instr = grp.get("instruction")
                    grp_unordered = grp.get("unordered_group_id")
                    for q in grp.get("questions") or []:
                        if not isinstance(q, dict):
                            continue
                        if q.get("question_type") is None and grp_type is not None:
                            q["question_type"] = grp_type
                        if q.get("word_limit") is None and grp_wl is not None:
                            q["word_limit"] = grp_wl
                        if q.get("allow_number") is None:
                            q["allow_number"] = False if grp_allow_num is None else grp_allow_num
                        if q.get("options") is None and grp_opts is not None:
                            q["options"] = copy.deepcopy(grp_opts)
                        if q.get("instruction") is None and grp_instr is not None:
                            q["instruction"] = grp_instr
                        if q.get("unordered_group_id") is None and grp_unordered is not None:
                            q["unordered_group_id"] = grp_unordered

    def _normalize_writing_content(self, content: dict[str, Any], file_path: Path | None) -> None:
        assets = content.get("assets")
        if not isinstance(assets, dict):
            return

        if assets.get("chart_image"):
            assets["chart_image"] = self._to_bank_relative_posix(assets["chart_image"], file_path)

        tables = assets.get("data_tables")
        if not isinstance(tables, list) or file_path is None:
            return

        for tbl in tables:
            if not isinstance(tbl, dict) or not tbl.get("path"):
                continue
            csv_path = (file_path.parent / str(tbl["path"])).resolve()
            if not csv_path.is_file():
                continue
            raw_csv = csv_path.read_text(encoding="utf-8-sig").strip()
            parsed_rows = list(csv.reader(raw_csv.splitlines()))
            headers = parsed_rows[0] if parsed_rows else []
            rows = parsed_rows[1:] if len(parsed_rows) > 1 else []
            tbl["headers"] = headers
            tbl["rows"] = rows
            tbl["csv_text"] = raw_csv
            tbl["markdown"] = _csv_to_markdown(headers, rows)

    @staticmethod
    def _normalize_speaking_content(content: dict[str, Any]) -> None:
        p1 = content.get("part1_questions")
        if not isinstance(p1, list):
            return
        normalized_p1: list[str] = []
        for entry in p1:
            if isinstance(entry, str):
                normalized_p1.append(entry)
            elif isinstance(entry, dict) and entry.get("prompt"):
                normalized_p1.append(str(entry["prompt"]))
        content["part1_questions"] = normalized_p1

    @staticmethod
    def _check_startup_minimums(items: dict[str, dict[str, Any]]) -> None:
        # Placement minimums
        plc_rl: dict[tuple[str, str], int] = {
            (skill, diff): 0
            for skill in ("reading", "listening")
            for diff in ("low", "mid", "high")
        }
        plc_w = 0
        plc_s = 0

        # Practice minimums
        prac_wt1 = 0
        prac_wt2 = 0
        prac_wt2_types: set[str] = set()
        prac_spk = 0
        prac_r_single = 0
        prac_r_full = 0
        prac_l_single = 0
        prac_l_full = 0

        for it in items.values():
            part = it["bank_partition"]
            skill = it["skill"]
            qtype = it["question_type"]
            diff = it.get("difficulty")

            if part == "placement":
                if skill in ("reading", "listening") and diff in ("low", "mid", "high"):
                    plc_rl[(skill, diff)] += 1
                elif skill == "writing":
                    plc_w += 1
                elif skill == "speaking":
                    plc_s += 1
            else:
                if skill == "writing":
                    if it.get("task_type") == "task1":
                        prac_wt1 += 1
                    elif it.get("task_type") == "task2":
                        prac_wt2 += 1
                        prac_wt2_types.add(qtype)
                elif skill == "speaking":
                    prac_spk += 1
                elif skill == "reading":
                    if qtype == "full_test":
                        prac_r_full += 1
                    elif qtype == "single_passage":
                        prac_r_single += 1
                elif skill == "listening":
                    if qtype == "full_test":
                        prac_l_full += 1
                    elif qtype == "single_part":
                        prac_l_single += 1

        errors: list[str] = []
        for (skill, diff), cnt in plc_rl.items():
            if cnt < 2:
                errors.append(f"Placement {skill}/{diff} requires >= 2 items, found {cnt}")
        if plc_w < 1:
            errors.append(f"Placement writing requires >= 1 item, found {plc_w}")
        if plc_s < 1:
            errors.append(f"Placement speaking requires >= 1 item, found {plc_s}")
        if prac_wt1 < 10:
            errors.append(f"Practice writing task1 requires >= 10 items, found {prac_wt1}")
        if prac_wt2 < 10:
            errors.append(f"Practice writing task2 requires >= 10 items, found {prac_wt2}")
        missing_wt2_types = WRITING_TASK2_REQUIRED_TYPES - prac_wt2_types
        if missing_wt2_types:
            errors.append(f"Practice writing task2 missing question_types: {sorted(missing_wt2_types)}")
        if prac_spk < 10:
            errors.append(f"Practice speaking requires >= 10 items, found {prac_spk}")
        if prac_r_single < 6:
            errors.append(f"Practice reading single_passage requires >= 6 items, found {prac_r_single}")
        if prac_r_full < 1:
            errors.append(f"Practice reading full_test requires >= 1 item, found {prac_r_full}")
        if prac_l_single < 4:
            errors.append(f"Practice listening single_part requires >= 4 items, found {prac_l_single}")
        if prac_l_full < 1:
            errors.append(f"Practice listening full_test requires >= 1 item, found {prac_l_full}")

        if errors:
            raise BankValidationError("Startup Gate minimum check failed: " + "; ".join(errors))

    # ------------------------------------------------------------------
    # 3-Way Isolation API
    # ------------------------------------------------------------------

    @staticmethod
    def _to_summary(item: dict[str, Any]) -> BankItemSummary:
        return BankItemSummary(
            item_id=item["item_id"],
            bank_partition=item["bank_partition"],
            skill=item["skill"],
            question_type=item["question_type"],
            topic=item["topic"],
            target_band=item["target_band"],
            difficulty=item.get("difficulty"),
            recommended_minutes=item.get("recommended_minutes"),
        )

    def search_items(
        self,
        *,
        skill: str | None = None,
        difficulty: str | None = None,
        question_type: str | None = None,
        topic: str | None = None,
        include_placement: bool = False,
    ) -> list[BankItemSummary]:
        """Search bank metadata; hides placement partition, answer_key, and Listening scripts."""
        results: list[BankItemSummary] = []
        topic_lower = topic.lower().strip() if topic else None
        with self._lock:
            for item in self._items.values():
                if not include_placement and item["bank_partition"] == "placement":
                    continue
                if skill and item["skill"] != skill:
                    continue
                if difficulty and item.get("difficulty") != difficulty:
                    continue
                if question_type and item["question_type"] != question_type:
                    continue
                if topic_lower and topic_lower not in item["topic"].lower():
                    continue
                results.append(self._to_summary(item))
        results.sort(key=lambda s: s.item_id)
        return results

    @staticmethod
    def _extract_active_placement_item_ids(state_json: str | None) -> set[str]:
        if not state_json:
            return set()
        try:
            state = json.loads(state_json)
        except Exception:
            return set()
        if not isinstance(state, dict):
            return set()

        ids: set[str] = set()
        for key in (
            "active_item_id",
            "current_item_id",
            "reading_item_id",
            "listening_item_id",
            "writing_item_id",
            "speaking_item_id",
        ):
            val = state.get(key)
            if isinstance(val, str) and val:
                ids.add(val)

        for list_key in ("active_item_ids", "active_clusters", "assigned_items"):
            val = state.get(list_key)
            if isinstance(val, list):
                for entry in val:
                    if isinstance(entry, str) and entry:
                        ids.add(entry)
                    elif isinstance(entry, dict) and isinstance(entry.get("item_id"), str):
                        ids.add(entry["item_id"])
            elif isinstance(val, dict):
                for entry in val.values():
                    if isinstance(entry, str) and entry:
                        ids.add(entry)
                    elif isinstance(entry, dict) and isinstance(entry.get("item_id"), str):
                        ids.add(entry["item_id"])
        return ids

    @staticmethod
    def _strip_listening_script(content: dict[str, Any]) -> None:
        content.pop("text", None)
        content.pop("transcript", None)
        content.pop("dialogue", None)
        for sec_key in ("parts", "passages"):
            sections = content.get(sec_key)
            if not isinstance(sections, list):
                continue
            for sec in sections:
                if not isinstance(sec, dict):
                    continue
                sec.pop("text", None)
                sec.pop("paragraphs", None)
                sec.pop("transcript", None)
                sec.pop("dialogue", None)

    def _can_unlock_listening_script(
        self,
        item_id: str,
        actor: ActorContext | None,
        db: Session | None,
        attempt_id: str | None,
    ) -> bool:
        if not attempt_id or actor is None or db is None:
            return False
        attempt = db.get(Attempt, attempt_id)
        if attempt is None or attempt.item_id != item_id:
            return False
        if attempt.status not in ("submitted", "scored", "pending_review"):
            return False
        try:
            assert_can_access_learner(actor, attempt.learner_id, attempt.class_id, db)
        except SecurityError:
            return False
        return True

    def get_item(
        self,
        item_id: str,
        *,
        actor: ActorContext | None = None,
        db: Session | None = None,
        attempt_id: str | None = None,
        placement_session_id: str | None = None,
        internal: bool = False,
    ) -> BankItemDetail:
        """Return item content for solving (always strips answer_key; guards placement & Listening script)."""
        with self._lock:
            raw = self._items.get(item_id)
            if raw is None:
                raise SecurityError(404, "NOT_FOUND", f"Không tìm thấy mục đề '{item_id}'.")
            item = copy.deepcopy(raw)

        # Placement isolation: only open active cluster in learner's in_progress placement session
        if item["bank_partition"] == "placement" and not internal:
            if actor is None or db is None:
                raise SecurityError(403, "ACCESS_DENIED", "Không được phép truy cập trực tiếp đề đầu vào.")

            if placement_session_id:
                session = db.get(PlacementSession, placement_session_id)
            else:
                session = db.scalars(
                    select(PlacementSession).where(
                        PlacementSession.learner_id == actor.user_id,
                        PlacementSession.status == "in_progress",
                    )
                ).first()

            if session is None or session.status != "in_progress":
                raise SecurityError(403, "ACCESS_DENIED", "Không có phiên kiểm tra đầu vào đang hoạt động.")

            assert_can_access_learner(actor, session.learner_id, None, db)
            active_ids = self._extract_active_placement_item_ids(session.state_json)
            if item_id not in active_ids:
                raise SecurityError(
                    403,
                    "ACCESS_DENIED",
                    "Mục đề đầu vào này không thuộc cụm đang mở của phiên hiện tại.",
                )

        content = copy.deepcopy(item["content"])

        # Listening script isolation: placement always hides; practice unlocks only after valid submit
        if item["skill"] == "listening" and not internal:
            unlock = (
                item["bank_partition"] != "placement"
                and self._can_unlock_listening_script(item_id, actor, db, attempt_id)
            )
            if not unlock:
                self._strip_listening_script(content)

        return BankItemDetail(
            item_id=item["item_id"],
            bank_partition=item["bank_partition"],
            skill=item["skill"],
            question_type=item["question_type"],
            topic=item["topic"],
            target_band=item["target_band"],
            difficulty=item.get("difficulty"),
            recommended_minutes=item.get("recommended_minutes"),
            content=content,
        )

    def get_answer_key(
        self,
        item_id: str,
        *,
        actor: ActorContext,
        db: Session,
        session_factory: sessionmaker[Session] | None = None,
        attempt_id: str | None = None,
        placement_session_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Unlock answer_key only when attempt/session exists, matches item_id, is owned, and submitted/scored."""
        with self._lock:
            raw = self._items.get(item_id)
            if raw is None:
                raise SecurityError(404, "NOT_FOUND", f"Không tìm thấy mục đề '{item_id}'.")
            answer_key = copy.deepcopy(raw.get("answer_key"))

        def _deny(target: str, reason: str) -> None:
            if session_factory is not None:
                record_audit_log(
                    session_factory,
                    actor_id=actor.user_id,
                    actor_role=actor.role,
                    action="access_denied",
                    target_id=target,
                    reason=reason,
                )
            raise SecurityError(403, "ACCESS_DENIED", "Không đủ điều kiện mở khóa đáp án.")

        if attempt_id:
            attempt = db.get(Attempt, attempt_id)
            if attempt is None:
                _deny(attempt_id, "attempt_not_found")
            if attempt.item_id != item_id:
                _deny(attempt_id, f"item_id_mismatch:{attempt.item_id}!={item_id}")
            try:
                assert_can_access_learner(actor, attempt.learner_id, attempt.class_id, db)
            except SecurityError:
                _deny(attempt_id, "rbac_denied")
            if attempt.status not in ("submitted", "scored"):
                _deny(attempt_id, f"invalid_attempt_status:{attempt.status}")
            return answer_key or []

        if placement_session_id:
            session = db.get(PlacementSession, placement_session_id)
            if session is None:
                _deny(placement_session_id, "placement_session_not_found")
            try:
                assert_can_access_learner(actor, session.learner_id, None, db)
            except SecurityError:
                _deny(placement_session_id, "rbac_denied")
            if session.status != "completed":
                _deny(placement_session_id, f"placement_not_completed:{session.status}")
            state = loads_json(session.state_json) or {}
            served = {str(x) for x in (state.get("used_cluster_ids") or [])}
            if item_id not in served:
                _deny(placement_session_id, f"item_not_in_placement_session:{item_id}")
            return answer_key or []

        _deny(item_id, "missing_attempt_or_session_id")
        return []  # unreachable

    def get_internal_item(self, item_id: str) -> dict[str, Any]:
        """Return full normalized item dict (including answer_key and full text) for internal harness use."""
        with self._lock:
            raw = self._items.get(item_id)
            if raw is None:
                raise SecurityError(404, "NOT_FOUND", f"Không tìm thấy mục đề '{item_id}'.")
            return copy.deepcopy(raw)

    def register_generated_item(
        self,
        item_data: dict[str, Any] | GeneratedPracticeSet,
        *,
        file_path: Path | None = None,
        persist: bool = False,
    ) -> BankItemSummary:
        """Validate and register a newly generated UC-04 item into the RAM index (and optionally disk)."""
        if isinstance(item_data, GeneratedPracticeSet):
            validated = item_data
        else:
            validated = GeneratedPracticeSet.model_validate(item_data)

        raw = validated.model_dump(mode="json")

        target_path = file_path
        if persist and target_path is None:
            if validated.skill == "reading":
                target_path = self.bank_dir / "practice" / "reading" / "passages" / f"{validated.item_id}.json"
            else:
                target_path = self.bank_dir / "practice" / "listening" / "parts" / f"{validated.item_id}.json"

        normalized = self._validate_and_normalize(raw, target_path)

        with self._lock:
            if persist and target_path is not None:
                target_path.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = target_path.with_suffix(".tmp.json")
                tmp_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(tmp_path, target_path)
            self._items[normalized["item_id"]] = normalized
            if target_path is not None:
                self._paths[normalized["item_id"]] = target_path

        return self._to_summary(normalized)

    @staticmethod
    def extract_item_text(item: dict[str, Any]) -> str:
        """Concatenate full passage/transcript text for similarity indexing."""
        content = item.get("content") or {}
        parts: list[str] = []
        if isinstance(content.get("text"), str) and content["text"].strip():
            parts.append(content["text"].strip())
        for sec_key in ("passages", "parts"):
            for sec in content.get(sec_key) or []:
                if not isinstance(sec, dict):
                    continue
                if isinstance(sec.get("text"), str) and sec["text"].strip():
                    parts.append(sec["text"].strip())
                for para in sec.get("paragraphs") or []:
                    if isinstance(para, dict) and isinstance(para.get("text"), str):
                        parts.append(para["text"].strip())
        return "\n".join(parts)

    def get_rl_texts(self, skill: Literal["reading", "listening"] | None = None) -> list[tuple[str, str, str]]:
        """Return (item_id, skill, full_text) for practice R/L items."""
        out: list[tuple[str, str, str]] = []
        with self._lock:
            for item_id, item in sorted(self._items.items()):
                if item["bank_partition"] != "practice":
                    continue
                if item["skill"] not in ("reading", "listening"):
                    continue
                if skill is not None and item["skill"] != skill:
                    continue
                text = self.extract_item_text(item)
                if text:
                    out.append((item_id, item["skill"], text))
        return out

    def count_items(self) -> int:
        with self._lock:
            return len(self._items)


# ---------------------------------------------------------------------------
# KnowledgeIndex
# ---------------------------------------------------------------------------


class KnowledgeIndex:
    """RAG retrieval (Band Descriptors + VN Error Notes) and .npz vector index."""

    def __init__(
        self,
        knowledge_dir: str | Path | None = None,
        index_path: str | Path | None = None,
        embedder: LLMClientProtocol | None = None,
        *,
        embedding_model_id: str | None = None,
        embedding_dim: int | None = None,
    ) -> None:
        settings = get_settings()
        self.knowledge_dir: Path = Path(
            knowledge_dir if knowledge_dir is not None else settings.KNOWLEDGE_DIR
        ).resolve()
        self.index_path: Path = Path(
            index_path if index_path is not None else settings.KNOWLEDGE_INDEX_PATH
        ).resolve()
        self._embedder = embedder
        self.embedding_model_id: str = embedding_model_id or settings.embedding_space_id
        self.embedding_dim: int = int(embedding_dim or settings.EMBEDDING_DIM)
        self._lock = threading.RLock()

        self._descriptors: dict[str, list[dict[str, Any]]] = {
            "writing_task1": [],
            "writing_task2": [],
            "speaking": [],
        }
        self._vn_notes: list[dict[str, Any]] = []
        self._plagiarism_corpus: list[dict[str, Any]] = []

        # Vector matrices stored in RAM (L2-normalized float32)
        self._plag_ids: list[str] = []
        self._plag_vectors: np.ndarray = np.zeros((0, self.embedding_dim), dtype=np.float32)
        self._bank_ids: list[str] = []
        self._bank_skills: list[str] = []
        self._bank_texts: dict[str, str] = {}
        self._bank_vectors: np.ndarray = np.zeros((0, self.embedding_dim), dtype=np.float32)
        self._index_model_mismatch: bool = False

        self.reload_static_knowledge()
        if self.index_path.is_file():
            self.load_index()

    @staticmethod
    def _read_jsonl(path: Path) -> list[dict[str, Any]]:
        if not path.is_file():
            return []
        rows: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped:
                rows.append(json.loads(stripped))
        return rows

    def reload_static_knowledge(self) -> None:
        """Load Band Descriptors, vn_error_notes, and plagiarism_corpus from disk."""
        desc_dir = self.knowledge_dir / "band_descriptors"
        descriptors: dict[str, list[dict[str, Any]]] = {}
        for part in ("writing_task1", "writing_task2", "speaking"):
            descriptors[part] = self._read_jsonl(desc_dir / f"{part}.jsonl")

        vn_notes = self._read_jsonl(self.knowledge_dir / "vn_error_notes" / "vn_common_errors.jsonl")
        plag_corpus = self._read_jsonl(self.knowledge_dir / "plagiarism_corpus" / "open_samples.jsonl")

        with self._lock:
            self._descriptors = descriptors
            self._vn_notes = vn_notes
            self._plagiarism_corpus = plag_corpus

    # ------------------------------------------------------------------
    # Deterministic Band Descriptors & VN Error Notes retrieval
    # ------------------------------------------------------------------

    @staticmethod
    def _canonicalize_criterion(test_part: str, criterion: str) -> str:
        aliases = CRITERION_ALIASES.get(test_part, {})
        key = criterion.strip().upper()
        return aliases.get(key, criterion.strip())

    def list_vn_error_notes(
        self,
        target_skill: Literal["writing", "speaking"],
    ) -> list[dict[str, str]]:
        """Hard-filter Vietnamese error notes by skill in (target_skill, 'both') as compact dicts."""
        with self._lock:
            filtered = [
                {
                    "note_id": str(note["note_id"]),
                    "category": str(note.get("category", "")),
                    "title": str(note.get("title", "")),
                    "pattern_summary": str(note.get("pattern_summary", "")),
                }
                for note in self._vn_notes
                if note.get("skill") in (target_skill, "both")
            ]
        return filtered

    def retrieve_descriptors(
        self,
        test_part: Literal["writing_task1", "writing_task2", "speaking"],
        criteria: Sequence[str] | str | None = None,
        *,
        include_vn_notes: bool = False,
    ) -> dict[str, Any]:
        """Deterministically return all 10 bands (0..9) per requested criterion (+ optional vn_error_notes)."""
        if test_part not in self._descriptors:
            raise SecurityError(400, "INVALID_INPUT", f"test_part không hợp lệ: {test_part}")

        if isinstance(criteria, str):
            criteria_list: list[str] | None = [criteria]
        elif criteria is not None:
            criteria_list = list(criteria)
        else:
            criteria_list = None

        wanted: set[str] | None = None
        if criteria_list is not None:
            wanted = {self._canonicalize_criterion(test_part, c) for c in criteria_list}

        with self._lock:
            pool = list(self._descriptors[test_part])

        matched = [
            chunk
            for chunk in pool
            if wanted is None or chunk.get("criterion") in wanted
        ]
        matched.sort(key=lambda c: (str(c.get("criterion", "")), int(c.get("band", 0))))

        result: dict[str, Any] = {"descriptors": matched}
        if include_vn_notes:
            target_skill: Literal["writing", "speaking"] = (
                "speaking" if test_part == "speaking" else "writing"
            )
            result["vn_error_notes"] = self.list_vn_error_notes(target_skill)
        else:
            result["vn_error_notes"] = []
        return result

    # ------------------------------------------------------------------
    # .npz Vector Index Management (atomic save + threading.Lock)
    # ------------------------------------------------------------------

    def build_index(
        self,
        bank_items: Sequence[tuple[str, str, str]] = (),
        *,
        embedder: LLMClientProtocol | None = None,
    ) -> Path:
        """Embed plagiarism_corpus and R/L bank items and atomically save .npz."""
        client = embedder or self._embedder
        if client is None:
            raise ValueError("An embedder (LLMClientProtocol) is required to build the vector index.")

        with self._lock:
            plag_ids = [str(row["corpus_id"]) for row in self._plagiarism_corpus]
            plag_texts = [str(row["text"]) for row in self._plagiarism_corpus]

        if plag_texts:
            plag_vecs = _l2_normalize_matrix(client.embed_texts(plag_texts))
        else:
            plag_vecs = np.zeros((0, self.embedding_dim), dtype=np.float32)

        bank_ids = [item_id for item_id, _, _ in bank_items]
        bank_skills = [skill for _, skill, _ in bank_items]
        bank_texts_list = [txt for _, _, txt in bank_items]
        if bank_texts_list:
            bank_vecs = _l2_normalize_matrix(client.embed_texts(bank_texts_list))
        else:
            bank_vecs = np.zeros((0, self.embedding_dim), dtype=np.float32)

        with self._lock:
            self._plag_ids = plag_ids
            self._plag_vectors = plag_vecs
            self._bank_ids = bank_ids
            self._bank_skills = bank_skills
            self._bank_texts = {item_id: txt for item_id, _, txt in bank_items}
            self._bank_vectors = bank_vecs
            self._index_model_mismatch = False
            self.save_index()
        return self.index_path

    def save_index(self) -> Path:
        """Atomically persist L2-normalized float32 matrices and metadata to .npz."""
        with self._lock:
            self.index_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.index_path.with_name(self.index_path.stem + ".tmp.npz")
            np.savez(
                tmp_path,
                meta_model_id=np.array(self.embedding_model_id),
                meta_dim=np.array(self.embedding_dim, dtype=np.int32),
                plag_ids=np.array(self._plag_ids, dtype=object),
                plag_vectors=self._plag_vectors.astype(np.float32),
                bank_ids=np.array(self._bank_ids, dtype=object),
                bank_skills=np.array(self._bank_skills, dtype=object),
                bank_vectors=self._bank_vectors.astype(np.float32),
            )
            os.replace(tmp_path, self.index_path)
            return self.index_path

    def load_index(self) -> bool:
        """Load vector matrices from .npz; warn if model_id or dim mismatches current config."""
        if not self.index_path.is_file():
            return False

        with np.load(self.index_path, allow_pickle=True) as data:
            saved_model = str(data["meta_model_id"].item()) if "meta_model_id" in data else ""
            saved_dim = int(data["meta_dim"].item()) if "meta_dim" in data else 0
            mismatch = (saved_model != self.embedding_model_id) or (saved_dim != self.embedding_dim)
            if mismatch:
                # Vectors from another embedding space (e.g. gemini vs hash, both 768-dim) must never be
                # compared with fresh query vectors: drop them and fall back to lexical / on-the-fly embedding.
                logger.warning(
                    "knowledge_index.npz metadata mismatch (saved=%s/%s, expected=%s/%s); "
                    "stale vectors ignored, run `python scripts/prepare_assets.py --index`.",
                    saved_model,
                    saved_dim,
                    self.embedding_model_id,
                    self.embedding_dim,
                )
                with self._lock:
                    self._plag_ids = []
                    self._plag_vectors = np.zeros((0, self.embedding_dim), dtype=np.float32)
                    self._bank_ids = []
                    self._bank_skills = []
                    self._bank_vectors = np.zeros((0, self.embedding_dim), dtype=np.float32)
                    self._index_model_mismatch = True
                return True

            plag_ids = [str(x) for x in data["plag_ids"].tolist()] if "plag_ids" in data else []
            plag_vecs = (
                _l2_normalize_matrix(data["plag_vectors"])
                if "plag_vectors" in data and data["plag_vectors"].size > 0
                else np.zeros((0, self.embedding_dim), dtype=np.float32)
            )
            bank_ids = [str(x) for x in data["bank_ids"].tolist()] if "bank_ids" in data else []
            bank_skills = [str(x) for x in data["bank_skills"].tolist()] if "bank_skills" in data else []
            bank_vecs = (
                _l2_normalize_matrix(data["bank_vectors"])
                if "bank_vectors" in data and data["bank_vectors"].size > 0
                else np.zeros((0, self.embedding_dim), dtype=np.float32)
            )

        with self._lock:
            self._plag_ids = plag_ids
            self._plag_vectors = plag_vecs
            self._bank_ids = bank_ids
            self._bank_skills = bank_skills
            self._bank_vectors = bank_vecs
            self._index_model_mismatch = mismatch
        return True

    @property
    def index_model_mismatch(self) -> bool:
        """True when the .npz on disk was built with a different embedding space than the current config."""
        return self._index_model_mismatch

    def add_bank_item_vector(
        self,
        item_id: str,
        skill: str,
        text: str,
        *,
        embedder: LLMClientProtocol | None = None,
        save: bool = True,
    ) -> None:
        """Thread-safely register or update a single R/L bank item vector and atomically persist."""
        client = embedder or self._embedder
        vec: np.ndarray | None = None
        if client is not None:
            vec = _l2_normalize_matrix(client.embed_texts([text]))

        with self._lock:
            self._bank_texts[item_id] = text
            if vec is not None:
                if item_id in self._bank_ids:
                    idx = self._bank_ids.index(item_id)
                    self._bank_skills[idx] = skill
                    self._bank_vectors[idx] = vec[0]
                else:
                    self._bank_ids.append(item_id)
                    self._bank_skills.append(skill)
                    if self._bank_vectors.shape[0] == 0:
                        self._bank_vectors = vec
                    else:
                        self._bank_vectors = np.vstack([self._bank_vectors, vec]).astype(np.float32)
                if save:
                    self.save_index()

    # ------------------------------------------------------------------
    # Plagiarism check & Bank deduplication
    # ------------------------------------------------------------------

    def check_plagiarism(
        self,
        essay_text: str,
        *,
        threshold: float | None = None,
        embedder: LLMClientProtocol | None = None,
    ) -> dict[str, Any]:
        """Check essay against plagiarism_corpus using max(0.5*dense + 0.5*lexical, lexical)."""
        thresh = get_settings().PLAGIARISM_THRESHOLD if threshold is None else threshold
        client = embedder or self._embedder

        with self._lock:
            corpus = list(self._plagiarism_corpus)
            plag_ids = list(self._plag_ids)
            plag_vecs = self._plag_vectors.copy()

        if not corpus or not essay_text.strip():
            return {
                "possible_plagiarism": False,
                "threshold": thresh,
                "max_similarity": 0.0,
                "matched_corpus_id": None,
                "matched_spans": [],
            }

        # Compute dense similarity if embeddings are available
        dense_by_id: dict[str, float] = {}
        if client is not None:
            if len(plag_ids) != len(corpus) or plag_vecs.shape[0] != len(corpus):
                plag_ids = [str(r["corpus_id"]) for r in corpus]
                plag_vecs = _l2_normalize_matrix(client.embed_texts([str(r["text"]) for r in corpus]))
            q_vec = _l2_normalize_matrix(client.embed_texts([essay_text]))[0]
            if plag_vecs.shape[0] > 0 and plag_vecs.shape[1] == q_vec.shape[0]:
                sims = np.clip(plag_vecs @ q_vec, 0.0, 1.0)
                for cid, sim_val in zip(plag_ids, sims.tolist()):
                    dense_by_id[cid] = float(sim_val)

        essay_tokens = _tokenize_words(essay_text)
        best_sim = 0.0
        best_id: str | None = None
        best_spans: list[str] = []

        for entry in corpus:
            cid = str(entry["corpus_id"])
            ctext = str(entry["text"])
            c_tokens = _tokenize_words(ctext)

            ngram4 = _ngram_containment(essay_tokens, c_tokens, 4)
            sent_jaccard, spans = _mean_top_sentence_jaccard(essay_text, ctext)
            lexical_sim = max(ngram4, sent_jaccard)
            dense_sim = dense_by_id.get(cid, 0.0)
            combined = max(0.5 * dense_sim + 0.5 * lexical_sim, lexical_sim)

            if combined > best_sim:
                best_sim = combined
                best_id = cid
                best_spans = spans

        return {
            "possible_plagiarism": best_sim >= thresh,
            "threshold": thresh,
            "max_similarity": round(best_sim, 4),
            "matched_corpus_id": best_id,
            "matched_spans": best_spans,
        }

    def check_bank_similarity(
        self,
        text: str,
        skill: Literal["reading", "listening"],
        *,
        threshold: float | None = None,
        bank_texts: Sequence[tuple[str, str]] | None = None,
        embedder: LLMClientProtocol | None = None,
    ) -> dict[str, Any]:
        """Compute max(cosine_sim, word_5gram_containment) against existing items of the same skill."""
        thresh = get_settings().BANK_DEDUP_THRESHOLD if threshold is None else threshold
        client = embedder or self._embedder

        if not text.strip():
            return {
                "is_duplicate": False,
                "threshold": thresh,
                "max_similarity": 0.0,
                "matched_item_id": None,
            }

        with self._lock:
            cached_ids = list(self._bank_ids)
            cached_skills = list(self._bank_skills)
            cached_vecs = self._bank_vectors.copy()
            cached_texts = dict(self._bank_texts)

        # Collect candidate texts for lexical 5-gram containment
        candidate_texts: dict[str, str] = {}
        if bank_texts is not None:
            for item_id, item_text in bank_texts:
                candidate_texts[item_id] = item_text
        else:
            for item_id, s in zip(cached_ids, cached_skills):
                if s == skill and item_id in cached_texts:
                    candidate_texts[item_id] = cached_texts[item_id]

        # Dense cosine similarity
        cosine_by_id: dict[str, float] = {}
        if client is not None:
            q_vec = _l2_normalize_matrix(client.embed_texts([text]))[0]
            skill_indices = [i for i, s in enumerate(cached_skills) if s == skill]
            if skill_indices and cached_vecs.shape[0] == len(cached_ids) and cached_vecs.shape[1] == q_vec.shape[0]:
                sub_vecs = cached_vecs[skill_indices]
                sims = np.clip(sub_vecs @ q_vec, 0.0, 1.0)
                for idx, sim_val in zip(skill_indices, sims.tolist()):
                    cosine_by_id[cached_ids[idx]] = float(sim_val)
            elif candidate_texts:
                ids_list = list(candidate_texts.keys())
                vecs = _l2_normalize_matrix(client.embed_texts([candidate_texts[k] for k in ids_list]))
                if vecs.shape[0] > 0 and vecs.shape[1] == q_vec.shape[0]:
                    sims = np.clip(vecs @ q_vec, 0.0, 1.0)
                    for item_id, sim_val in zip(ids_list, sims.tolist()):
                        cosine_by_id[item_id] = float(sim_val)

        query_tokens = _tokenize_words(text)
        all_ids = set(candidate_texts.keys()) | set(cosine_by_id.keys())
        best_sim = 0.0
        best_id: str | None = None

        for item_id in sorted(all_ids):
            cos_sim = cosine_by_id.get(item_id, 0.0)
            lex_5gram = (
                _ngram_containment(query_tokens, _tokenize_words(candidate_texts[item_id]), 5)
                if item_id in candidate_texts
                else 0.0
            )
            sim = max(cos_sim, lex_5gram)
            if sim > best_sim:
                best_sim = sim
                best_id = item_id

        return {
            "is_duplicate": best_sim > thresh,
            "threshold": thresh,
            "max_similarity": round(best_sim, 4),
            "matched_item_id": best_id,
        }
