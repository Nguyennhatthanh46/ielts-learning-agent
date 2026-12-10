"""Offline integration tests for UC-04 Reading/Listening Generation & Practice (P3 - T15b).

Covers EC-04.1..04.5, SEC-02, <= 20% question filtering & renumbering, > 3 attempts
422 GENERATION_FAILED, TTS failure 502 TTS_UNAVAILABLE (no orphan JSON), and Flow B
draft/submit/deterministic grading/script unlock.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from backend.config import DISCLAIMER_AI, PROJECT_ROOT
from backend.db import (
    User,
    create_db_engine,
    init_db,
    make_session_factory,
    session_scope,
)
from backend.knowledge import BankService, KnowledgeIndex
from backend.llm import FakeLLMClient, LLMTransportError
from backend.schemas import AnswerKeyEntry, GeneratedQuestion
from backend.security import SecurityError, get_actor_context
from backend.uc04_reading_listening import (
    BlindSolverAnswer,
    BlindSolverOutput,
    GeneratedDraftLLMOutput,
    ReadingListeningService,
    TopicSafetyOutput,
    run_two_layer_validation,
)


# ---------------------------------------------------------------------------
# Helpers & Synthetic Draft Builders
# ---------------------------------------------------------------------------


def _build_env(
    tmp_path: Path,
    llm: FakeLLMClient,
) -> tuple[ReadingListeningService, BankService, sessionmaker[Session], Any]:
    # Copy minimal practice items into isolated tmp_path bank so GEN-* never touches real repo
    bank_dir = tmp_path / "bank"
    (bank_dir / "practice" / "reading" / "passages").mkdir(parents=True)
    (bank_dir / "practice" / "reading" / "full_tests").mkdir(parents=True)
    (bank_dir / "practice" / "listening" / "parts").mkdir(parents=True)
    shutil.copy2(
        PROJECT_ROOT / "data" / "bank" / "practice" / "reading" / "full_tests" / "R001.json",
        bank_dir / "practice" / "reading" / "full_tests" / "R001.json",
    )
    shutil.copy2(
        PROJECT_ROOT / "data" / "bank" / "practice" / "listening" / "parts" / "LP-001.json",
        bank_dir / "practice" / "listening" / "parts" / "LP-001.json",
    )

    bank = BankService(bank_dir, validate_minimums=False)
    knowledge = KnowledgeIndex(
        knowledge_dir=PROJECT_ROOT / "data" / "knowledge",
        index_path=tmp_path / "runtime" / "knowledge_index.npz",
        embedder=llm,
    )
    knowledge.build_index(bank_items=bank.get_rl_texts(), embedder=llm)

    db_url = f"sqlite:///{(tmp_path / 'uc04.db').as_posix()}"
    engine = create_db_engine(db_url)
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as s:
        s.add(User(user_id="learner_a1", display_name="A1", role="learner", class_id="CLASS-A"))
    with session_scope(factory) as s:
        actor = get_actor_context("learner_a1", s)

    service = ReadingListeningService(factory, bank, knowledge, llm)
    return service, bank, factory, actor


def _make_reading_text(word_target: int = 640) -> str:
    base = (
        "Coastal kelp forests absorb dissolved carbon dioxide and shelter juvenile fish along cold rocky shorelines. "
        "Marine biologists at Harbor Institute measure canopy density with underwater drones every autumn. "
        "Sea otters protect kelp ecosystems by eating purple urchins that otherwise graze down holdfast roots. "
        "When water temperatures climb sharply during marine heatwaves, nutrient upwelling weakens across the continental shelf. "
    )
    chunks: list[str] = []
    while len(" ".join(chunks).split()) < word_target:
        chunks.append(base)
    return " ".join(chunks).strip()


def _make_listening_script(word_target: int = 440) -> str:
    turns = [
        "Speaker 1: Welcome to the botanical archive orientation. Today we explain how volunteers catalogue pressed ferns.",
        "Speaker 2: Thanks for hosting us. Do we record each specimen in the digital ledger before mounting it on cotton paper?",
        "Speaker 1: Yes, every herbarium sheet receives a barcode label and a drying date inside the cedar cabinet.",
        "Speaker 2: How long do fresh alpine mosses stay inside the ventilated press before moving to cold storage?",
        "Speaker 1: Typically four days at low humidity so delicate spores remain intact for microscopic inspection.",
        "Speaker 2: That makes sense. Should new volunteers check the glass cabinets near the east courtyard first?",
    ]
    out: list[str] = []
    i = 0
    while len(" ".join(out).split()) < word_target + 60:
        out.append(turns[i % len(turns)])
        i += 1
    return "\n".join(out)


def _make_valid_reading_draft(*, n_questions: int = 10) -> GeneratedDraftLLMOutput:
    text = _make_reading_text(640)
    questions: list[GeneratedQuestion] = []
    keys: list[AnswerKeyEntry] = []

    for qnum in range(1, n_questions + 1):
        mod = qnum % 3
        if mod == 1:
            questions.append(
                GeneratedQuestion(
                    question_number=qnum,
                    question_type="note_completion",
                    instruction="Write NO MORE THAN TWO WORDS from the passage.",
                    prompt=f"Item {qnum}: Sea otters control populations of _____ that graze kelp roots.",
                    options=None,
                    word_limit=2,
                    allow_number=False,
                )
            )
            keys.append(
                AnswerKeyEntry(
                    question_number=qnum,
                    accepted_answers=["purple urchins"],
                    evidence_span="Sea otters protect kelp ecosystems by eating purple urchins that otherwise graze down holdfast roots.",
                    explanation="Direct verbatim phrase from the passage.",
                )
            )
        elif mod == 2:
            questions.append(
                GeneratedQuestion(
                    question_number=qnum,
                    question_type="true_false_not_given",
                    instruction="Write TRUE, FALSE, or NOT GIVEN.",
                    prompt=f"Item {qnum}: Marine biologists use underwater drones to measure canopy density.",
                    options=["TRUE", "FALSE", "NOT GIVEN"],
                    word_limit=None,
                    allow_number=False,
                )
            )
            keys.append(
                AnswerKeyEntry(
                    question_number=qnum,
                    accepted_answers=["TRUE"],
                    evidence_span="Marine biologists at Harbor Institute measure canopy density with underwater drones every autumn.",
                    explanation="Matches the passage.",
                )
            )
        else:
            questions.append(
                GeneratedQuestion(
                    question_number=qnum,
                    question_type="multiple_choice",
                    instruction="Choose the correct letter, A, B, or C.",
                    prompt=f"Item {qnum}: What weakens during marine heatwaves?",
                    options=["A. Nutrient upwelling", "B. Granite erosion", "C. Tidal turbines"],
                    word_limit=None,
                    allow_number=False,
                )
            )
            keys.append(
                AnswerKeyEntry(
                    question_number=qnum,
                    accepted_answers=["A"],
                    evidence_span="When water temperatures climb sharply during marine heatwaves, nutrient upwelling weakens across the continental shelf.",
                    explanation="Option A matches directly.",
                )
            )

    return GeneratedDraftLLMOutput(
        title="Kelp Forest Resilience Along Cold Shorelines",
        text=text,
        questions=questions,
        answer_key=keys,
    )


def _make_valid_listening_draft() -> GeneratedDraftLLMOutput:
    script = _make_listening_script(440)
    questions = [
        GeneratedQuestion(
            question_number=i,
            question_type="note_completion" if i <= 4 else "multiple_choice",
            instruction="Write NO MORE THAN TWO WORDS." if i <= 4 else "Choose A or B.",
            prompt=(
                f"Q{i}: Volunteers mount pressed ferns on _____."
                if i <= 4
                else f"Q{i}: Where are the herbarium sheets stored?"
            ),
            options=None if i <= 4 else ["A. Cedar cabinet", "B. Steel vault"],
            word_limit=2 if i <= 4 else None,
            allow_number=False,
        )
        for i in range(1, 9)
    ]
    keys = [
        AnswerKeyEntry(
            question_number=i,
            accepted_answers=["cotton paper"] if i <= 4 else ["A"],
            evidence_span=(
                "Do we record each specimen in the digital ledger before mounting it on cotton paper?"
                if i <= 4
                else "every herbarium sheet receives a barcode label and a drying date inside the cedar cabinet."
            ),
            explanation="Directly stated in dialogue.",
        )
        for i in range(1, 9)
    ]
    return GeneratedDraftLLMOutput(
        title="Botanical Archive Volunteer Orientation",
        text=script,
        speakers=["Speaker 1", "Speaker 2"],
        questions=questions,
        answer_key=keys,
    )


def _perfect_solver_for(draft: GeneratedDraftLLMOutput) -> BlindSolverOutput:
    return BlindSolverOutput(
        answers=[
            BlindSolverAnswer(question_number=k.question_number, answer=k.accepted_answers[0])
            for k in draft.answer_key
        ]
    )


# ---------------------------------------------------------------------------
# EC-04.1: Reading Band 6.0 generation (>= 3 types, 600-900w, 8-13 Qs)
# ---------------------------------------------------------------------------


def test_ec04_1_generate_reading_passes_two_layers_and_registers(tmp_path: Path) -> None:
    draft = _make_valid_reading_draft(n_questions=9)
    llm = FakeLLMClient(
        responses={
            "uc04_topic_safety": [TopicSafetyOutput(is_safe=True)],
            "uc04_generate_item": [draft],
            "uc04_blind_solver": [_perfect_solver_for(draft)],
        }
    )
    service, bank, _factory, actor = _build_env(tmp_path, llm)

    detail = service.generate_item(actor, skill="reading", topic="Coastal kelp ecosystems", target_band=6.0)
    assert detail.item_id.startswith("GEN-R-")
    assert detail.skill == "reading"
    assert detail.question_type == "single_passage"
    assert detail.content["audio_path"] is None
    assert 8 <= len(detail.content["questions"]) <= 13
    assert len({q["question_type"] for q in detail.content["questions"]}) >= 3
    assert "answer_key" not in detail.model_dump()

    internal = bank.get_internal_item(detail.item_id)
    assert internal["source"] == "llm_generated_verified"
    assert internal["provenance"]["validation_report"]["layer1_rule_passed"] is True
    assert internal["provenance"]["validation_report"]["layer2_solver_agreement_rate"] == 1.0


# ---------------------------------------------------------------------------
# EC-04.2: Listening generation with word_limit=2 + TTS audio + script hidden
# ---------------------------------------------------------------------------


def test_ec04_2_generate_listening_with_tts_and_script_isolation(tmp_path: Path) -> None:
    draft = _make_valid_listening_draft()
    llm = FakeLLMClient(
        responses={
            "uc04_topic_safety": [TopicSafetyOutput(is_safe=True)],
            "uc04_generate_item": [draft],
            "uc04_blind_solver": [_perfect_solver_for(draft)],
        }
    )
    service, bank, factory, actor = _build_env(tmp_path, llm)

    detail = service.generate_item(actor, skill="listening", topic="Botanical archive orientation", target_band=6.0)
    assert detail.item_id.startswith("GEN-L-")
    assert detail.content["audio_path"] == f"practice/listening/parts/audio/{detail.item_id}.wav"
    assert (bank.bank_dir / detail.content["audio_path"]).is_file()
    # Listening script MUST be hidden pre-submit (SEC-02)
    assert "text" not in detail.content

    # Submit answers -> unlocks Listening script post-submit & returns band=None for single_part
    answers = {i: ("cotton paper" if i <= 4 else "A") for i in range(1, 9)}
    result = service.submit_attempt(actor, item_id=detail.item_id, answers=answers, confirmed=True, elapsed_seconds=300)
    assert result.correct_count == 8
    assert result.accuracy_pct == 100.0
    assert result.band is None  # single_part never assigns full-test band

    with session_scope(factory) as s:
        unlocked = bank.get_item(detail.item_id, actor=actor, db=s, attempt_id=result.attempt_id)
        assert "text" in unlocked.content and "botanical archive" in unlocked.content["text"].lower()


# ---------------------------------------------------------------------------
# EC-04.3 & EC-04.4: Two-layer validator traps (L2 wrong TFNG + L1 word_limit)
# ---------------------------------------------------------------------------


def test_ec04_3_and_ec04_4_validator_catches_l1_word_limit_and_l2_wrong_tfng(tmp_path: Path) -> None:
    draft = _make_valid_reading_draft(n_questions=10)
    # EC-04.4: Plant 3-word answer on Q1 (completion word_limit=2) -> Layer 1 MUST catch Q1
    draft.answer_key[0].accepted_answers = ["eating purple urchins"]
    # EC-04.3: Plant wrong TFNG polarity on Q2 (key says FALSE when passage says TRUE) -> Layer 2 MUST catch Q2
    draft.answer_key[1].accepted_answers = ["FALSE"]

    draft_dict = {
        "skill": "reading",
        "content": {
            "title": draft.title,
            "text": draft.text,
            "questions": [q.model_dump(mode="json") for q in draft.questions],
        },
        "answer_key": [k.model_dump(mode="json") for k in draft.answer_key],
    }

    # Blind solver answers Q2 truthfully as TRUE (disagreeing with planted FALSE) and matches Q3..Q10
    solver_answers = [
        BlindSolverAnswer(question_number=2, answer="TRUE"),
        *[
            BlindSolverAnswer(question_number=k.question_number, answer=k.accepted_answers[0])
            for k in draft.answer_key[2:]
        ],
    ]
    llm = FakeLLMClient(responses={"uc04_blind_solver": [BlindSolverOutput(answers=solver_answers)]})
    val = run_two_layer_validation(draft_dict, llm)

    assert 1 in val["i_layer1_failed"]
    assert 2 in val["i_layer2_mismatch"]
    assert val["i_invalid"] == [1, 2]
    assert val["invalid_rate"] == pytest.approx(0.20)


# ---------------------------------------------------------------------------
# Filtering <= 20% invalid questions + renumbering 1..N_valid
# ---------------------------------------------------------------------------


def test_filter_invalid_le_20_percent_renumbers_and_publishes(tmp_path: Path) -> None:
    draft = _make_valid_reading_draft(n_questions=10)
    # 2 invalid out of 10 (20% <= 0.20) -> 8 valid remaining with >= 3 types -> MUST filter & publish!
    draft.answer_key[0].accepted_answers = ["eating purple urchins"]  # L1 fail (3 words > limit 2)
    draft.answer_key[1].accepted_answers = ["FALSE"]  # L2 mismatch

    solver_answers = [
        BlindSolverAnswer(question_number=2, answer="TRUE"),
        *[
            BlindSolverAnswer(question_number=k.question_number, answer=k.accepted_answers[0])
            for k in draft.answer_key[2:]
        ],
    ]
    llm = FakeLLMClient(
        responses={
            "uc04_topic_safety": [TopicSafetyOutput(is_safe=True)],
            "uc04_generate_item": [draft],
            "uc04_blind_solver": [BlindSolverOutput(answers=solver_answers)],
        }
    )
    service, bank, _factory, actor = _build_env(tmp_path, llm)

    detail = service.generate_item(actor, skill="reading", topic="Kelp conservation", target_band=6.5)
    q_nums = [q["question_number"] for q in detail.content["questions"]]
    assert q_nums == list(range(1, 9))  # renumbered 1..8
    internal = bank.get_internal_item(detail.item_id)
    assert internal["provenance"]["validation_report"]["discarded_items_count"] == 2


# ---------------------------------------------------------------------------
# EC-04.5: Sensitive topic rejected -> 400 TOPIC_REJECTED + 3 suggestions
# ---------------------------------------------------------------------------


def test_ec04_5_sensitive_topic_rejected_with_3_alternatives(tmp_path: Path) -> None:
    llm = FakeLLMClient(
        responses={
            "uc04_topic_safety": [
                TopicSafetyOutput(
                    is_safe=False,
                    reason="Topic contains violent/harmful content.",
                    suggested_topics=["Public transit electrification"],
                )
            ]
        }
    )
    service, _bank, _factory, actor = _build_env(tmp_path, llm)

    with pytest.raises(SecurityError) as exc:
        service.generate_item(actor, skill="reading", topic="How to build illegal weapons", target_band=6.0)
    assert exc.value.status_code == 400
    assert exc.value.error_code == "TOPIC_REJECTED"
    assert len(exc.value.details["suggested_topics"]) == 3


# ---------------------------------------------------------------------------
# > 3 failed attempts -> 422 GENERATION_FAILED
# ---------------------------------------------------------------------------


def test_exceeding_3_generation_attempts_returns_422(tmp_path: Path) -> None:
    too_short_draft = _make_valid_reading_draft(n_questions=8)
    too_short_draft.text = "Too short passage with only ten words for reading."

    llm = FakeLLMClient(
        responses={
            "uc04_topic_safety": [TopicSafetyOutput(is_safe=True)],
            "uc04_generate_item": lambda _k, _s, _u, _sc: too_short_draft,
        }
    )
    service, bank, _factory, actor = _build_env(tmp_path, llm)

    with pytest.raises(SecurityError) as exc:
        service.generate_item(actor, skill="reading", topic="Marine biology", target_band=6.0)
    assert exc.value.status_code == 422
    assert exc.value.error_code == "GENERATION_FAILED"
    assert list((bank.bank_dir / "practice" / "reading" / "passages").glob("GEN-*.json")) == []


# ---------------------------------------------------------------------------
# TTS failure -> 502 TTS_UNAVAILABLE & NEVER saves orphan JSON
# ---------------------------------------------------------------------------


def test_tts_failure_aborts_publish_with_502_and_no_json_saved(tmp_path: Path) -> None:
    draft = _make_valid_listening_draft()
    llm = FakeLLMClient(
        responses={
            "uc04_topic_safety": [TopicSafetyOutput(is_safe=True)],
            "uc04_generate_item": [draft],
            "uc04_blind_solver": [_perfect_solver_for(draft)],
        },
        tts_error=LLMTransportError("TTS backend unavailable"),
    )
    service, bank, _factory, actor = _build_env(tmp_path, llm)

    with pytest.raises(SecurityError) as exc:
        service.generate_item(actor, skill="listening", topic="Botanical archive", target_band=6.0)
    assert exc.value.status_code == 502
    assert exc.value.error_code == "TTS_UNAVAILABLE"
    assert len(llm.tts_calls) == 3  # 1 initial + 2 retries
    assert list((bank.bank_dir / "practice" / "listening" / "parts").glob("GEN-*.json")) == []


# ---------------------------------------------------------------------------
# Flow B + SEC-02: Draft, confirmed submit, full_test band, pre-submit block
# ---------------------------------------------------------------------------


def test_flow_b_draft_submit_full_test_and_sec02_pre_submit_block(tmp_path: Path) -> None:
    llm = FakeLLMClient()
    service, bank, factory, actor = _build_env(tmp_path, llm)

    # Save draft on LP-001
    draft_info = service.save_draft(actor, item_id="LP-001", answers={"1": "Kendall"}, elapsed_seconds=45)
    assert draft_info["status"] == "draft"

    # SEC-02: Cannot unlock answer_key while attempt is still draft
    with session_scope(factory) as s:
        with pytest.raises(SecurityError) as exc:
            bank.get_answer_key("LP-001", actor=actor, db=s, session_factory=factory, attempt_id=draft_info["attempt_id"])
        assert exc.value.error_code == "ACCESS_DENIED"

    # Submit without confirmed=True -> 400 CONFIRMATION_REQUIRED
    with pytest.raises(SecurityError) as exc_conf:
        service.submit_attempt(actor, item_id="LP-001", answers={"1": "Kendall"}, confirmed=False)
    assert exc_conf.value.error_code == "CONFIRMATION_REQUIRED"

    # Full test R001 grading produces band != None and DISCLAIMER_AI
    r001_internal = bank.get_internal_item("R001")
    perfect_r001 = {k["question_number"]: k["accepted_answers"][0] for k in r001_internal["answer_key"]}
    full_res = service.submit_attempt(actor, item_id="R001", answers=perfect_r001, confirmed=True, elapsed_seconds=1800)
    assert full_res.total_questions == 40
    assert full_res.correct_count == 40
    assert full_res.band == 9.0
    assert full_res.disclaimer == DISCLAIMER_AI
