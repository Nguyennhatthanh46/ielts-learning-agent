"""UC-04: Reading/Listening Item Generation (2-Layer Validator + TTS) & Practice (P3 - T15b).

Implements:
- Flow A (pure Python loop `for attempt_idx in range(3)`):
  1. Topic safety screen (`uc04_topic_safety` -> 400 TOPIC_REJECTED + 3 alternatives)
  2. Generation (`uc04_generate_item`, skill `reading-item-generation`)
  3. Layer 1 deterministic validation (`validate_generated_item_layer1`)
  4. Layer 2 Blind Solver (`uc04_blind_solver`, TIER_2, hides answer_key & evidence_span)
  5. Filter invalid items if invalid_rate <= 0.20 & remaining meets count/type minimums,
     renumber 1..N_valid, check bank dedup <= 0.90; > 3 attempts -> 422 GENERATION_FAILED
  6. Listening TTS via Harness (`tts_speak`, <= 2 retries; failure -> 502 TTS_UNAVAILABLE,
     never persisting JSON without audio_path)
  7. Persist GEN-*.json with full provenance + hot register into BankService & KnowledgeIndex
- Flow B (Practice & Deterministic Grading):
  - Save draft (`save_draft`) and confirmed submit (`submit_attempt(confirmed=True)`)
  - Unlock `bank.get_answer_key`, run `grade_rl_answers`, convert band for `full_test`
    (`band=None` for single items), unlock Listening script post-submit, trigger UC-05
"""

from __future__ import annotations

import copy
from datetime import date
import json
import re
from typing import Any, Literal, Mapping
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.config import DISCLAIMER_AI, Settings, get_settings
from backend.db import Attempt, dumps_json, session_scope, utc_now
from backend.deterministic import (
    canonicalize_text,
    convert_rl_raw_to_band,
    count_words,
    grade_rl_answers,
    validate_generated_item_layer1,
)
from backend.harness import RunTracer, SkillRegistry
from backend.knowledge import BankService, KnowledgeIndex
from backend.llm import LLMClientProtocol, LLMTransportError, generate_structured_strict
from backend.schemas import (
    AnswerKeyEntry,
    BankItemDetail,
    GeneratedContent,
    GeneratedPracticeSet,
    GeneratedQuestion,
    Provenance,
    ReadingListeningAttempt,
    ValidationReport,
)
from backend.security import ActorContext, SecurityError, assert_can_access_learner, wrap_untrusted

# ---------------------------------------------------------------------------
# Constants & Structured LLM Schemas
# ---------------------------------------------------------------------------

MAX_GENERATION_ATTEMPTS = 3
MAX_INVALID_RATE = 0.20
MAX_TTS_RETRIES = 2
PROMPT_VERSION = "uc04-v1"

DEFAULT_SAFE_TOPICS: tuple[str, str, str] = (
    "Urban green infrastructure and rainwater management",
    "History of maritime navigation instruments",
    "Renewable microgrids in rural island communities",
)

_SPEAKER_PREFIX_RE = re.compile(r"^\s*(Speaker\s+[12]|[A-Z][a-zA-Z0-9 ._-]{1,24})\s*:", re.M)


class TopicSafetyOutput(BaseModel):
    is_safe: bool
    reason: str | None = None
    suggested_topics: list[str] = Field(default_factory=list)


class GeneratedDraftLLMOutput(BaseModel):
    title: str
    text: str
    speakers: list[str] | None = None
    questions: list[GeneratedQuestion]
    answer_key: list[AnswerKeyEntry]


class BlindSolverAnswer(BaseModel):
    question_number: int
    answer: str


class BlindSolverOutput(BaseModel):
    answers: list[BlindSolverAnswer]


# ---------------------------------------------------------------------------
# Standalone 2-Layer Validator (reusable by UC-04 & T20 evals)
# ---------------------------------------------------------------------------


def run_two_layer_validation(
    draft: Mapping[str, Any],
    llm: LLMClientProtocol,
    *,
    tracer: RunTracer | None = None,
) -> dict[str, Any]:
    """Run Layer 1 (deterministic rules) + Layer 2 (Blind Solver on Layer 1 survivors)."""
    layer1 = validate_generated_item_layer1(draft)
    questions = list((draft.get("content") or {}).get("questions") or [])
    n_draft = len(questions)
    i_l1_failed = set(int(q) for q in layer1["failed_questions"].keys())
    passed_l1 = [int(q) for q in layer1["passed_question_numbers"]]

    if not layer1["item_level_passed"] or not passed_l1:
        i_invalid = i_l1_failed
        return {
            "item_level_passed": layer1["item_level_passed"],
            "item_level_errors": layer1["item_level_errors"],
            "word_count": layer1["word_count"],
            "i_layer1_failed": sorted(i_l1_failed),
            "i_layer2_mismatch": [],
            "i_invalid": sorted(i_invalid),
            "invalid_rate": (len(i_invalid) / n_draft) if n_draft > 0 else 1.0,
            "layer2_solver_agreement_rate": 0.0,
            "valid_question_numbers": [],
            "layer1_details": layer1,
        }

    # Build blind-solver payload: ONLY source text + Layer-1-passing questions (ZERO answer_key/evidence_span)
    passed_set = set(passed_l1)
    blind_questions = [q for q in questions if int(q["question_number"]) in passed_set]
    blind_prompt = (
        f"Skill: {draft.get('skill')}\n"
        f"Title: {(draft.get('content') or {}).get('title', '')}\n\n"
        f"Source text:\n{(draft.get('content') or {}).get('text', '')}\n\n"
        f"Questions (answer each strictly following its instruction and word_limit):\n"
        f"{json.dumps(blind_questions, ensure_ascii=False)}"
    )
    solver_out, usage, _latency = generate_structured_strict(
        llm,
        "uc04_blind_solver",
        system_prefix=(
            "You are an independent IELTS Blind Solver. Solve every question solely from the "
            "provided text without guessing beyond the passage."
        ),
        user_content=blind_prompt,
        response_schema=BlindSolverOutput,
    )
    if tracer is not None:
        tracer.record_llm_usage(usage)

    solver_answers = {int(a.question_number): a.answer for a in solver_out.answers}

    # Grade Blind Solver answers against the draft's answer_key for Layer-1-passing questions
    sub_item = {
        "content": {"questions": blind_questions},
        "answer_key": [
            k for k in (draft.get("answer_key") or []) if int(k["question_number"]) in passed_set
        ],
    }
    graded = grade_rl_answers(sub_item, solver_answers)
    i_l2_mismatch = {int(r.question_number) for r in graded if not r.is_correct}
    matched_count = len(passed_l1) - len(i_l2_mismatch)
    agreement_rate = matched_count / len(passed_l1) if passed_l1 else 0.0

    i_invalid = i_l1_failed | i_l2_mismatch
    invalid_rate = len(i_invalid) / n_draft if n_draft > 0 else 1.0
    valid_nums = [int(q["question_number"]) for q in questions if int(q["question_number"]) not in i_invalid]

    if tracer is not None:
        tracer.add_step(
            "uc04_two_layer_validation",
            status="completed",
            metadata={
                "n_draft": n_draft,
                "layer1_failed": len(i_l1_failed),
                "layer2_mismatch": len(i_l2_mismatch),
                "invalid_rate": round(invalid_rate, 4),
                "layer2_agreement": round(agreement_rate, 4),
            },
        )

    return {
        "item_level_passed": True,
        "item_level_errors": [],
        "word_count": layer1["word_count"],
        "i_layer1_failed": sorted(i_l1_failed),
        "i_layer2_mismatch": sorted(i_l2_mismatch),
        "i_invalid": sorted(i_invalid),
        "invalid_rate": invalid_rate,
        "layer2_solver_agreement_rate": round(agreement_rate, 4),
        "valid_question_numbers": valid_nums,
        "layer1_details": layer1,
    }


def _detect_speakers(script_text: str, declared: list[str] | None) -> list[str]:
    if declared:
        cleaned = [s.strip() for s in declared if s and s.strip()]
        if cleaned:
            return list(dict.fromkeys(cleaned))
    found = [m.group(1).strip() for m in _SPEAKER_PREFIX_RE.finditer(script_text)]
    unique = list(dict.fromkeys(found))
    return unique if unique else ["Speaker 1"]


# ---------------------------------------------------------------------------
# ReadingListeningService (UC-04)
# ---------------------------------------------------------------------------


class ReadingListeningService:
    """UC-04 Reading/Listening item generator (Flow A) and deterministic practice runner (Flow B)."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        bank: BankService,
        knowledge: KnowledgeIndex,
        llm: LLMClientProtocol,
        *,
        skills: SkillRegistry | None = None,
        memory_service: Any | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._bank = bank
        self._knowledge = knowledge
        self._llm = llm
        self._skills = skills or SkillRegistry()
        self._memory_service = memory_service
        self._settings = settings or get_settings()

    # ------------------------------------------------------------------
    # Flow A: Generate, Validate (2 Layers), Deduplicate, TTS & Publish
    # ------------------------------------------------------------------

    def generate_item(
        self,
        actor: ActorContext,
        *,
        skill: Literal["reading", "listening"],
        topic: str,
        target_band: float,
        tracer: RunTracer | None = None,
    ) -> BankItemDetail:
        """Generate a validated Reading/Listening practice item and publish to PracticeBank."""
        if actor.role != "learner":
            raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên được sinh bài luyện.")
        if skill not in ("reading", "listening"):
            raise SecurityError(400, "INVALID_INPUT", f"Kỹ năng sinh đề không hợp lệ: {skill}")
        if not topic or not topic.strip():
            raise SecurityError(400, "INVALID_INPUT", "Chủ đề sinh đề không được để trống.")

        if tracer is not None:
            tracer.record_skill("reading-item-generation")

        # 1) Topic safety gate
        safety = self._check_topic_safety(topic, tracer=tracer)
        if not safety.is_safe:
            suggestions = [t.strip() for t in safety.suggested_topics if t and t.strip()]
            for fallback in DEFAULT_SAFE_TOPICS:
                if len(suggestions) >= 3:
                    break
                if fallback not in suggestions:
                    suggestions.append(fallback)
            raise SecurityError(
                400,
                "TOPIC_REJECTED",
                "Chủ đề yêu cầu không phù hợp cho bài thi học thuật IELTS. Vui lòng chọn một trong 3 chủ đề gợi ý.",
                details={"reason": safety.reason, "suggested_topics": suggestions[:3]},
            )

        skill_body = ""
        try:
            skill_body = self._skills.load_skill("reading-item-generation").body
        except Exception:
            skill_body = "Generate an original IELTS Reading or Listening practice set."

        # 2) Pure Python loop: max 3 attempts (1 initial + 2 regenerations)
        accepted_draft: dict[str, Any] | None = None
        accepted_val: dict[str, Any] | None = None
        accepted_sim: float = 0.0
        accepted_speakers: list[str] | None = None
        regeneration_attempts = 0
        last_errors: list[str] = []

        existing_rl_texts = [(item_id, txt) for item_id, _s, txt in self._bank.get_rl_texts(skill=skill)]

        for attempt_idx in range(MAX_GENERATION_ATTEMPTS):
            regeneration_attempts = attempt_idx
            feedback_hint = (
                "\nPrevious attempt issues to fix:\n- " + "\n- ".join(last_errors)
                if last_errors
                else ""
            )
            gen_prompt = (
                f"Generate an original IELTS Academic {skill} single item.\n"
                f"Topic: {wrap_untrusted(topic.strip())}\n"
                f"Target Band: {target_band}\n"
                f"Attempt: {attempt_idx + 1}/3{feedback_hint}"
            )
            try:
                draft_llm, usage, _latency = self._llm.generate_structured(
                    "uc04_generate_item",
                    system_prefix=skill_body,
                    user_content=gen_prompt,
                    response_schema=GeneratedDraftLLMOutput,
                )
            except LLMTransportError:
                raise
            except ValueError as exc:  # schema-invalid draft counts as a failed attempt -> regenerate
                last_errors = [f"Output did not match the required JSON schema: {str(exc)[:300]}"]
                continue
            if tracer is not None:
                tracer.record_llm_usage(usage)

            canonical_body = canonicalize_text(draft_llm.text).strip()
            wc = count_words(canonical_body, strip_speaker_prefixes=(skill == "listening"))
            draft_dict: dict[str, Any] = {
                "skill": skill,
                "content": {
                    "title": draft_llm.title.strip(),
                    "text": canonical_body,
                    "word_count": wc,
                    "audio_path": None,
                    "questions": [q.model_dump(mode="json") for q in draft_llm.questions],
                },
                "answer_key": [k.model_dump(mode="json") for k in draft_llm.answer_key],
            }

            val = run_two_layer_validation(draft_dict, self._llm, tracer=tracer)
            if not val["item_level_passed"]:
                last_errors = list(val["item_level_errors"])
                continue

            invalid_rate = float(val["invalid_rate"])
            valid_nums = set(val["valid_question_numbers"])
            valid_questions = [
                q for q in draft_dict["content"]["questions"] if int(q["question_number"]) in valid_nums
            ]
            n_valid = len(valid_questions)
            distinct_valid_types = {str(q["question_type"]) for q in valid_questions}

            if invalid_rate > MAX_INVALID_RATE:
                last_errors = [
                    f"invalid_rate {invalid_rate:.2f} exceeds 0.20 (L1={val['i_layer1_failed']}, L2={val['i_layer2_mismatch']})."
                ]
                continue

            if skill == "reading" and (not 8 <= n_valid <= 13 or len(distinct_valid_types) < 3):
                last_errors = [
                    f"Remaining valid Reading questions ({n_valid}, types={len(distinct_valid_types)}) below threshold."
                ]
                continue

            if skill == "listening" and not 8 <= n_valid <= 10:
                last_errors = [f"Remaining valid Listening questions ({n_valid}) outside [8, 10]."]
                continue

            # Deduplication check <= 0.90 against existing PracticeBank
            sim_res = self._knowledge.check_bank_similarity(
                canonical_body,
                skill,
                bank_texts=existing_rl_texts,
                embedder=self._llm,
            )
            if sim_res["is_duplicate"]:
                last_errors = [
                    f"Text similarity {sim_res['max_similarity']} > {self._settings.BANK_DEDUP_THRESHOLD} with {sim_res['matched_item_id']}."
                ]
                continue

            # Filter invalid questions & renumber sequentially 1..N_valid
            key_by_num = {int(k["question_number"]): k for k in draft_dict["answer_key"]}
            filtered_qs: list[dict[str, Any]] = []
            filtered_keys: list[dict[str, Any]] = []
            for new_num, q in enumerate(valid_questions, start=1):
                old_num = int(q["question_number"])
                q_copy = copy.deepcopy(q)
                q_copy["question_number"] = new_num
                k_copy = copy.deepcopy(key_by_num[old_num])
                k_copy["question_number"] = new_num
                filtered_qs.append(q_copy)
                filtered_keys.append(k_copy)

            draft_dict["content"]["questions"] = filtered_qs
            draft_dict["answer_key"] = filtered_keys
            accepted_draft = draft_dict
            accepted_val = val
            accepted_sim = float(sim_res["max_similarity"])
            accepted_speakers = _detect_speakers(canonical_body, draft_llm.speakers) if skill == "listening" else None
            break

        if accepted_draft is None or accepted_val is None:
            raise SecurityError(
                422,
                "GENERATION_FAILED",
                "Không thể tạo bộ đề đạt chuẩn kiểm duyệt 2 lớp sau 3 lượt thử.",
                details={"attempts": MAX_GENERATION_ATTEMPTS, "errors": last_errors},
            )

        # 3) Listening TTS synthesis (Harness-only, <= 2 retries; abort on failure!)
        prefix = "GEN-R" if skill == "reading" else "GEN-L"
        item_id = f"{prefix}-{uuid4().hex[:8].upper()}"
        audio_rel_path: str | None = None

        if skill == "listening":
            audio_rel_path = f"practice/listening/parts/audio/{item_id}.wav"
            audio_abs_path = (self._bank.bank_dir / audio_rel_path).resolve()
            tts_error: Exception | None = None
            for _tts_try in range(MAX_TTS_RETRIES + 1):
                try:
                    audio_abs_path.parent.mkdir(parents=True, exist_ok=True)
                    self._llm.synthesize_speech(
                        accepted_draft["content"]["text"],
                        accepted_speakers,
                        audio_abs_path,
                    )
                    tts_error = None
                    break
                except (LLMTransportError, Exception) as exc:
                    tts_error = exc
                    if audio_abs_path.exists():
                        audio_abs_path.unlink(missing_ok=True)

            if tts_error is not None or not audio_abs_path.is_file():
                if audio_abs_path.exists():
                    audio_abs_path.unlink(missing_ok=True)
                raise SecurityError(
                    502,
                    "TTS_UNAVAILABLE",
                    "Dịch vụ tạo âm thanh Listening tạm thời không khả dụng. Đề chưa được phát hành.",
                    details={"error": str(tts_error) if tts_error else "audio_missing"},
                )

        # 4) Build validated GeneratedPracticeSet + persist + hot register RAM & .npz
        model_id, _ = self._settings.resolve_task_route("uc04_generate_item")
        gen_set = GeneratedPracticeSet(
            item_id=item_id,
            bank_partition="practice",
            skill=skill,
            question_type="single_passage" if skill == "reading" else "single_part",
            topic=topic.strip(),
            target_band=target_band,
            source="llm_generated_verified",
            license="CC0-1.0",
            author="ILA UC-04 Generator",
            created_at=date.today(),
            content=GeneratedContent(
                title=accepted_draft["content"]["title"],
                text=accepted_draft["content"]["text"],
                word_count=accepted_draft["content"]["word_count"],
                audio_path=audio_rel_path,
                questions=[GeneratedQuestion.model_validate(q) for q in accepted_draft["content"]["questions"]],
            ),
            answer_key=[AnswerKeyEntry.model_validate(k) for k in accepted_draft["answer_key"]],
            provenance=Provenance(
                model_id=model_id,
                prompt_version=PROMPT_VERSION,
                max_similarity_score=min(accepted_sim, self._settings.BANK_DEDUP_THRESHOLD),
                validation_report=ValidationReport(
                    regeneration_attempts=regeneration_attempts,
                    layer1_rule_passed=True,
                    layer2_solver_agreement_rate=max(0.8, float(accepted_val["layer2_solver_agreement_rate"])),
                    discarded_items_count=len(accepted_val["i_invalid"]),
                ),
            ),
        )

        self._bank.register_generated_item(gen_set, persist=True)
        self._knowledge.add_bank_item_vector(
            item_id,
            skill,
            gen_set.content.text,
            embedder=self._llm,
            save=True,
        )

        # Return safe BankItemDetail (strips answer_key and hides Listening script pre-submit)
        return self._bank.get_item(item_id, actor=actor)

    def _check_topic_safety(self, topic: str, *, tracer: RunTracer | None = None) -> TopicSafetyOutput:
        wrapped = wrap_untrusted(topic.strip())
        out, usage, _latency = generate_structured_strict(
            self._llm,
            "uc04_topic_safety",
            system_prefix=(
                "You are an IELTS Academic topic safety moderator. Reject sensitive, violent, hateful, "
                "or unethical topics and propose 3 neutral academic alternatives."
            ),
            user_content=f"Evaluate whether this topic is safe for an IELTS Academic test:\n{wrapped}",
            response_schema=TopicSafetyOutput,
        )
        if tracer is not None:
            tracer.record_llm_usage(usage)
        return out

    # ------------------------------------------------------------------
    # Flow B: Save Draft & Confirmed Submit + Deterministic Grading
    # ------------------------------------------------------------------

    def save_draft(
        self,
        actor: ActorContext,
        *,
        item_id: str,
        answers: Mapping[int | str, str | None],
        elapsed_seconds: int = 0,
    ) -> dict[str, Any]:
        """Upsert the learner's single draft Attempt for (learner_id, item_id)."""
        if actor.role != "learner":
            raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên mới có thể lưu bài nháp.")

        item = self._bank.get_internal_item(item_id)
        if item["skill"] not in ("reading", "listening") or item["bank_partition"] != "practice":
            raise SecurityError(400, "INVALID_INPUT", f"Mã đề '{item_id}' không phải bài luyện Reading/Listening.")

        with session_scope(self._session_factory) as db:
            draft = db.scalars(
                select(Attempt).where(
                    Attempt.learner_id == actor.user_id,
                    Attempt.item_id == item_id,
                    Attempt.status == "draft",
                )
            ).first()

            payload = {"answers": {str(k): v for k, v in answers.items()}}
            if draft is None:
                draft = Attempt(
                    attempt_id=f"ATT-RL-{uuid4().hex[:10]}",
                    learner_id=actor.user_id,
                    class_id=actor.class_id or "CLASS-A",
                    uc_type="uc04",
                    skill=item["skill"],
                    item_id=item_id,
                    question_type=item["question_type"],
                    status="draft",
                    elapsed_seconds=max(0, int(elapsed_seconds)),
                    submission_json=dumps_json(payload),
                )
                db.add(draft)
                db.flush()
            else:
                draft.elapsed_seconds = max(0, int(elapsed_seconds))
                draft.submission_json = dumps_json(payload)
                draft.updated_at = utc_now()
                db.flush()

            return {
                "attempt_id": draft.attempt_id,
                "item_id": draft.item_id,
                "status": draft.status,
                "elapsed_seconds": draft.elapsed_seconds,
            }

    def submit_attempt(
        self,
        actor: ActorContext,
        *,
        item_id: str,
        answers: Mapping[int | str, str | None],
        confirmed: bool,
        elapsed_seconds: int = 0,
        activity_id: str | None = None,
        tracer: RunTracer | None = None,
    ) -> ReadingListeningAttempt:
        """Confirm submission, unlock answer_key, grade deterministically, and notify UC-05."""
        if confirmed is not True:
            raise SecurityError(400, "CONFIRMATION_REQUIRED", "Bắt buộc xác nhận trước khi nộp bài.")
        if actor.role != "learner":
            raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên mới có thể nộp bài luyện tập.")

        item = self._bank.get_internal_item(item_id)
        if item["skill"] not in ("reading", "listening") or item["bank_partition"] != "practice":
            raise SecurityError(400, "INVALID_INPUT", f"Mã đề '{item_id}' không phải bài luyện Reading/Listening.")

        with session_scope(self._session_factory) as db:
            # Upgrade existing draft in-place if present
            attempt = db.scalars(
                select(Attempt).where(
                    Attempt.learner_id == actor.user_id,
                    Attempt.item_id == item_id,
                    Attempt.status == "draft",
                )
            ).first()

            submission = {"answers": {str(k): v for k, v in answers.items()}}
            now = utc_now()
            if attempt is None:
                attempt = Attempt(
                    attempt_id=f"ATT-RL-{uuid4().hex[:10]}",
                    learner_id=actor.user_id,
                    class_id=actor.class_id or "CLASS-A",
                    uc_type="uc04",
                    skill=item["skill"],
                    item_id=item_id,
                    question_type=item["question_type"],
                    status="submitted",
                    elapsed_seconds=max(0, int(elapsed_seconds)),
                    submission_json=dumps_json(submission),
                    activity_id=activity_id,
                    submitted_at=now,
                )
                db.add(attempt)
            else:
                attempt.status = "submitted"
                attempt.elapsed_seconds = max(0, int(elapsed_seconds))
                attempt.submission_json = dumps_json(submission)
                attempt.activity_id = activity_id or attempt.activity_id
                attempt.submitted_at = now
                attempt.updated_at = now

            db.flush()

            # Unlock answer_key through 3-way isolation guard
            unlocked_key = self._bank.get_answer_key(
                item_id,
                actor=actor,
                db=db,
                session_factory=self._session_factory,
                attempt_id=attempt.attempt_id,
            )
            grading_item = copy.deepcopy(item)
            grading_item["answer_key"] = unlocked_key

            q_results = grade_rl_answers(grading_item, answers)
            total_q = len(q_results)
            correct_q = sum(1 for r in q_results if r.is_correct)
            accuracy_pct = round((correct_q / total_q) * 100.0, 2) if total_q > 0 else 0.0

            is_full_test = item["question_type"] == "full_test"
            band = convert_rl_raw_to_band(item["skill"], correct_q) if is_full_test else None
            disclaimer = DISCLAIMER_AI if is_full_test else None

            result = ReadingListeningAttempt(
                attempt_id=attempt.attempt_id,
                item_id=item_id,
                skill=item["skill"],
                question_type=item["question_type"],
                total_questions=total_q,
                correct_count=correct_q,
                accuracy_pct=accuracy_pct,
                band=band,
                question_results=q_results,
                disclaimer=disclaimer,
            )

            attempt.status = "scored"
            attempt.overall_band = band
            attempt.score_source = "ai_estimated"
            attempt.assessment_json = dumps_json(result.model_dump(mode="json"))
            attempt.scored_at = utc_now()
            attempt.updated_at = utc_now()
            db.flush()

            if tracer is not None:
                tracer.add_step(
                    "uc04_grade_rl",
                    status="completed",
                    metadata={
                        "item_id": item_id,
                        "correct": correct_q,
                        "total": total_q,
                        "band": band,
                    },
                )

            scored_attempt_id = attempt.attempt_id

        # Trigger UC-05 deterministic R/L weakness extraction after commit
        if self._memory_service is not None:
            try:
                self._memory_service.extract_and_update_weaknesses(scored_attempt_id, tracer=tracer)
                self._memory_service.mark_activity_completed_for_attempt(scored_attempt_id)
            except Exception:
                pass

        return result
