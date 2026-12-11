"""Offline unit tests for backend/knowledge.py (P2 - T07).

All tests run on isolated tmp_path fixtures with FakeLLMClient (0 live API quota).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.db import (
    Attempt,
    AuditLog,
    PlacementSession,
    TeacherClass,
    User,
    create_db_engine,
    init_db,
    make_session_factory,
    session_scope,
)
from backend.deterministic import grade_rl_answers
from backend.knowledge import BankService, BankValidationError, KnowledgeIndex
from backend.llm import FakeLLMClient
from backend.security import SecurityError, get_actor_context


# ---------------------------------------------------------------------------
# Synthetic bank & knowledge builders on tmp_path
# ---------------------------------------------------------------------------


def _write_json(path: Path, data: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _make_rl_item(
    *,
    item_id: str,
    partition: str,
    skill: str,
    question_type: str,
    difficulty: str = "mid",
    source: str = "self_written",
    license_str: str = "CC0-1.0",
    audio_path: str | None = None,
) -> dict[str, Any]:
    sec_key = "parts" if skill == "listening" else "passages"
    section: dict[str, Any] = {
        "title": f"Section for {item_id}",
        "paragraphs": [
            {"id": "1", "label": None, "text": f"The ancient river supplied fresh water to {item_id} town."}
        ],
        "question_groups": [
            {
                "group_id": "G1",
                "question_type": "note_completion",
                "word_limit": 2,
                "allow_number": False,
                "instruction": "Write NO MORE THAN TWO WORDS.",
                "questions": [
                    {
                        "question_number": 1,
                        "prompt": "The ancient river supplied _____ to the town.",
                    }
                ],
            }
        ],
    }
    if skill == "listening":
        section["audio_path"] = audio_path or f"{partition}/listening/audio/{item_id}.wav"
        section["speakers"] = ["Speaker 1", "Speaker 2"]

    return {
        "item_id": item_id,
        "bank_partition": partition,
        "skill": skill,
        "question_type": question_type,
        "topic": f"topic_{item_id.lower()}",
        "target_band": 6.0,
        "difficulty": difficulty,
        "total_questions": 1,
        "recommended_minutes": None,
        "source": source,
        "license": license_str,
        "author": "Project Team",
        "created_at": "2026-12-07",
        "provenance": None,
        "content": {
            "title": f"Title {item_id}",
            sec_key: [section],
        },
        "answer_key": [
            {
                "question_number": 1,
                "accepted_answers": ["fresh water"],
                "evidence_span": f"The ancient river supplied fresh water to {item_id} town.",
                "explanation": "Paragraph 1 directly states fresh water.",
            }
        ],
    }


def _populate_minimal_valid_bank(bank_dir: Path) -> None:
    """Create the exact minimum valid bank required to pass BankService Startup Gate."""
    # Placement Reading & Listening: 2 per difficulty (low, mid, high)
    for skill in ("reading", "listening"):
        prefix = "PLC-R" if skill == "reading" else "PLC-L"
        for diff in ("low", "mid", "high"):
            for idx in (1, 2):
                item_id = f"{prefix}-{diff.upper()}-0{idx}"
                _write_json(
                    bank_dir / "placement" / skill / f"{item_id}.json",
                    _make_rl_item(
                        item_id=item_id,
                        partition="placement",
                        skill=skill,
                        question_type="placement_cluster",
                        difficulty=diff,
                    ),
                )

    # Placement Writing & Speaking: >= 1 each
    _write_json(
        bank_dir / "placement" / "writing" / "PLC-W-01.json",
        {
            "item_id": "PLC-W-01",
            "bank_partition": "placement",
            "skill": "writing",
            "task_type": "task2",
            "question_type": "opinion",
            "topic": "online_study",
            "target_band": 6.0,
            "difficulty": "mid",
            "recommended_minutes": None,
            "source": "self_written",
            "license": "CC0-1.0",
            "author": "Project Team",
            "created_at": "2026-12-06",
            "provenance": None,
            "content": {"prompt": "Should courses be online?"},
            "answer_key": None,
        },
    )
    _write_json(
        bank_dir / "placement" / "speaking" / "PLC-S-01.json",
        {
            "item_id": "PLC-S-01",
            "bank_partition": "placement",
            "skill": "speaking",
            "question_type": "part1_interview",
            "topic": "daily_routine",
            "target_band": 6.0,
            "difficulty": "mid",
            "recommended_minutes": None,
            "source": "self_written",
            "license": "CC0-1.0",
            "author": "Project Team",
            "created_at": "2026-12-06",
            "provenance": None,
            "content": {
                "part1_questions": [
                    {"question_number": 1, "prompt": "Do you work or study?"},
                    {"question_number": 2, "prompt": "What do you do in the evening?"},
                ]
            },
            "answer_key": None,
        },
    )

    # Practice Writing Task 1: 10 items (mix writing_task_1 & writing_task1, multi-CSV & chart_image=null)
    for idx in range(1, 11):
        folder_name = "writing_task1" if idx == 10 else "writing_task_1"
        item_dir = bank_dir / "practice" / folder_name / f"WT1-{idx:03d}"
        item_dir.mkdir(parents=True, exist_ok=True)
        (item_dir / "data.csv").write_text("Year,Value\n2020,10\n2025,20\n", encoding="utf-8")
        tables = [{"label": "Primary table", "path": "data.csv"}]
        if idx == 9:
            (item_dir / "table.csv").write_text("City,Speed\nUrban,100\nRural,50\n", encoding="utf-8")
            tables.append({"label": "Secondary table", "path": "table.csv"})
        chart_img = None if idx == 7 else "chart.png"
        _write_json(
            item_dir / "question.json",
            {
                "item_id": f"WT1-{idx:03d}",
                "bank_partition": "practice",
                "skill": "writing",
                "task_type": "task1",
                "question_type": "table" if idx == 7 else "bar_chart",
                "topic": f"wt1_topic_{idx}",
                "target_band": 6.0,
                "difficulty": "mid",
                "recommended_minutes": None,
                "source": "llm_generated_verified",
                "license": "CC0-1.0",
                "author": "Project Team",
                "created_at": "2026-11-01",
                "provenance": None,
                "content": {
                    "title": f"WT1 Chart {idx}",
                    "prompt": "Summarise the main features.",
                    "assets": {"data_tables": tables, "chart_image": chart_img},
                },
                "answer_key": None,
            },
        )

    # Practice Writing Task 2: 10 items covering all 5 question_types
    wt2_types = [
        "opinion",
        "discussion",
        "problem_solution",
        "advantages_disadvantages",
        "two_part_question",
    ]
    for idx in range(1, 11):
        folder_name = "writing_task2" if idx == 10 else "writing_task_2"
        qtype = wt2_types[(idx - 1) % 5]
        _write_json(
            bank_dir / "practice" / folder_name / f"WT2-{idx:03d}" / "question.json",
            {
                "item_id": f"WT2-{idx:03d}",
                "bank_partition": "practice",
                "skill": "writing",
                "task_type": "task2",
                "question_type": qtype,
                "topic": f"wt2_topic_{idx}",
                "target_band": 6.5,
                "difficulty": "mid",
                "recommended_minutes": None,
                "source": "llm_generated_verified",
                "license": "CC0-1.0",
                "author": "Project Team",
                "created_at": "2026-10-27",
                "provenance": None,
                "content": {"prompt": f"Discuss topic {idx}."},
                "answer_key": None,
            },
        )

    # Practice Speaking: 10 items
    for idx in range(1, 11):
        _write_json(
            bank_dir / "practice" / "speaking" / f"SPK-{idx:03d}.json",
            {
                "item_id": f"SPK-{idx:03d}",
                "bank_partition": "practice",
                "skill": "speaking",
                "question_type": "full_3part",
                "topic": f"spk_topic_{idx}",
                "target_band": 6.0,
                "difficulty": "mid",
                "recommended_minutes": None,
                "source": "llm_generated_verified",
                "license": "CC0-1.0",
                "author": "Project Team",
                "created_at": "2026-12-06",
                "provenance": None,
                "content": {
                    "part1_questions": ["Where do you live?", "Do you like music?"],
                    "part2_cue_card": {
                        "topic": "Describe a skill.",
                        "bullets": ["what it is", "when you learned it", "why it helps"],
                        "follow_up_question": "Do you still use it?",
                    },
                    "part3_seed_questions": ["Why do people learn practical skills?"],
                },
                "answer_key": None,
            },
        )

    # Practice Reading: 6 single_passage + 1 full_test
    for idx in range(1, 7):
        _write_json(
            bank_dir / "practice" / "reading" / "passages" / f"RP-{idx:03d}.json",
            _make_rl_item(
                item_id=f"RP-{idx:03d}",
                partition="practice",
                skill="reading",
                question_type="single_passage",
            ),
        )
    _write_json(
        bank_dir / "practice" / "reading" / "full_tests" / "R001.json",
        _make_rl_item(
            item_id="R001",
            partition="practice",
            skill="reading",
            question_type="full_test",
        ),
    )

    # Practice Listening: 4 single_part + 1 full_test
    for idx in range(1, 5):
        _write_json(
            bank_dir / "practice" / "listening" / "parts" / f"LP-{idx:03d}.json",
            _make_rl_item(
                item_id=f"LP-{idx:03d}",
                partition="practice",
                skill="listening",
                question_type="single_part",
                audio_path=f"practice/listening/parts/audio/LP-{idx:03d}.wav",
            ),
        )
    _write_json(
        bank_dir / "practice" / "listening" / "full_tests" / "L001.json",
        _make_rl_item(
            item_id="L001",
            partition="practice",
            skill="listening",
            question_type="full_test",
            audio_path="practice/listening/full_tests/audio/L001_P1.wav",
        ),
    )


def _populate_knowledge_dir(knowledge_dir: Path) -> None:
    """Create synthetic descriptors (120 chunks), vn_error_notes, and plagiarism_corpus."""
    desc_dir = knowledge_dir / "band_descriptors"
    desc_dir.mkdir(parents=True, exist_ok=True)
    part_criteria = {
        "writing_task1": [
            "Task Achievement",
            "Coherence and Cohesion",
            "Lexical Resource",
            "Grammatical Range and Accuracy",
        ],
        "writing_task2": [
            "Task Response",
            "Coherence and Cohesion",
            "Lexical Resource",
            "Grammatical Range and Accuracy",
        ],
        "speaking": [
            "Fluency and Coherence",
            "Lexical Resource",
            "Grammatical Range and Accuracy",
            "Pronunciation",
        ],
    }
    for part, crits in part_criteria.items():
        lines = []
        for crit in crits:
            for band in range(10):
                lines.append(
                    json.dumps(
                        {
                            "descriptor_id": f"{part}:{crit}:B{band}",
                            "test_part": part,
                            "criterion": crit,
                            "band": band,
                            "text": f"Official descriptor for {part} {crit} Band {band}.",
                            "version": "2023-public",
                            "source_url": "https://ielts.org/example.pdf",
                        }
                    )
                )
        (desc_dir / f"{part}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    vn_dir = knowledge_dir / "vn_error_notes"
    vn_dir.mkdir(parents=True, exist_ok=True)
    vn_entries = [
        {
            "note_id": "VN_GRAM_001",
            "skill": "both",
            "category": "grammar",
            "title": "Missing Articles",
            "pattern_summary": "Omitting a/an/the before singular countable nouns.",
        },
        {
            "note_id": "VN_WRIT_001",
            "skill": "writing",
            "category": "cohesion",
            "title": "Informal Contractions in Academic Essays",
            "pattern_summary": "Avoid don't/can't in formal IELTS Writing.",
        },
        {
            "note_id": "VN_SPK_001",
            "skill": "speaking",
            "category": "fluency",
            "title": "Over-short Part 1 Answers",
            "pattern_summary": "Extend answers beyond one phrase with a reason or example.",
        },
    ]
    (vn_dir / "vn_common_errors.jsonl").write_text(
        "\n".join(json.dumps(e) for e in vn_entries) + "\n",
        encoding="utf-8",
    )

    plag_dir = knowledge_dir / "plagiarism_corpus"
    plag_dir.mkdir(parents=True, exist_ok=True)
    corpus_entries = [
        {
            "corpus_id": "CORP-001",
            "item_id": "WT2-001",
            "task_type": "task2",
            "text": (
                "Teaching basic household repair skills equips teenagers with financial independence "
                "and practical confidence in everyday life. When a wooden chair loosens or a bicycle "
                "chain slips, students who understand rudimentary maintenance can fix the issue "
                "immediately rather than paying expensive technicians. Moreover, repairing damaged "
                "textiles and small appliances reduces municipal landfill waste and encourages "
                "sustainable consumption habits across modern cities."
            ),
        },
        {
            "corpus_id": "CORP-002",
            "item_id": "WT2-002",
            "task_type": "task2",
            "text": (
                "Protecting employees from routine after-hours emails safeguards sleep quality, "
                "reduces occupational burnout, and strengthens daytime concentration across offices. "
                "Clear institutional right-to-disconnect rules eliminate informal peer pressure so "
                "junior staff do not feel compelled to answer midnight messages."
            ),
        },
    ]
    (plag_dir / "open_samples.jsonl").write_text(
        "\n".join(json.dumps(e) for e in corpus_entries) + "\n",
        encoding="utf-8",
    )


def _setup_test_db(tmp_path: Path) -> sessionmaker[Session]:
    db_url = f"sqlite:///{(tmp_path / 'test_knowledge.db').as_posix()}"
    engine = create_db_engine(db_url)
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as s:
        s.add_all(
            [
                User(user_id="learner_a1", display_name="A1", role="learner", class_id="CLASS-A"),
                User(user_id="learner_b1", display_name="B1", role="learner", class_id="CLASS-B"),
                User(user_id="teacher_ha", display_name="Ha", role="teacher", class_id=None),
            ]
        )
        s.flush()
        s.add(TeacherClass(teacher_id="teacher_ha", class_id="CLASS-A"))
    return factory


# ---------------------------------------------------------------------------
# 1. BankService Startup Gate & Normalization Tests
# ---------------------------------------------------------------------------


def test_startup_gate_passes_on_valid_minimal_bank(tmp_path: Path) -> None:
    bank_dir = tmp_path / "bank"
    _populate_minimal_valid_bank(bank_dir)

    bank = BankService(bank_dir)
    # 12 placement RL + 1 W + 1 S + 10 WT1 + 10 WT2 + 10 SPK + 7 R + 5 L = 56
    assert bank.count_items() == 56


def test_startup_gate_rejects_missing_license(tmp_path: Path) -> None:
    bank_dir = tmp_path / "bank"
    _populate_minimal_valid_bank(bank_dir)
    target = bank_dir / "practice" / "reading" / "passages" / "RP-001.json"
    data = json.loads(target.read_text(encoding="utf-8"))
    data["license"] = ""
    target.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(BankValidationError, match="license|Startup Gate"):
        BankService(bank_dir)


def test_startup_gate_rejects_invalid_source(tmp_path: Path) -> None:
    bank_dir = tmp_path / "bank"
    _populate_minimal_valid_bank(bank_dir)
    target = bank_dir / "practice" / "reading" / "passages" / "RP-001.json"
    data = json.loads(target.read_text(encoding="utf-8"))
    data["source"] = "scraped_cambridge"
    target.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(BankValidationError, match="Startup Gate"):
        BankService(bank_dir)


def test_startup_gate_rejects_gen_item_without_provenance(tmp_path: Path) -> None:
    bank_dir = tmp_path / "bank"
    _populate_minimal_valid_bank(bank_dir)
    _write_json(
        bank_dir / "practice" / "reading" / "passages" / "GEN-R-001.json",
        _make_rl_item(
            item_id="GEN-R-001",
            partition="practice",
            skill="reading",
            question_type="single_passage",
            source="llm_generated_verified",
        ),
    )

    with pytest.raises(BankValidationError, match="provenance"):
        BankService(bank_dir)


def test_startup_gate_rejects_insufficient_minimums(tmp_path: Path) -> None:
    bank_dir = tmp_path / "bank"
    _populate_minimal_valid_bank(bank_dir)
    (bank_dir / "practice" / "listening" / "full_tests" / "L001.json").unlink()

    with pytest.raises(BankValidationError, match="listening full_test"):
        BankService(bank_dir)


def test_normalization_writing_speaking_rl_and_grading_compat(tmp_path: Path) -> None:
    bank_dir = tmp_path / "bank"
    _populate_minimal_valid_bank(bank_dir)
    bank = BankService(bank_dir)

    # WT1-009 multi-CSV + chart_image converted relative to bank_dir
    wt9 = bank.get_item("WT1-009")
    assert wt9.recommended_minutes == 20
    assert wt9.content["assets"]["chart_image"] == "practice/writing_task_1/WT1-009/chart.png"
    assert len(wt9.content["assets"]["data_tables"]) == 2
    assert wt9.content["assets"]["data_tables"][0]["headers"] == ["Year", "Value"]
    assert "| Urban | 100 |" in wt9.content["assets"]["data_tables"][1]["markdown"]

    # WT1-007 chart_image is null
    wt7 = bank.get_item("WT1-007")
    assert wt7.content["assets"]["chart_image"] is None

    # WT1-010 inside writing_task1 (no underscore) still loaded & normalized
    wt10 = bank.get_item("WT1-010")
    assert wt10.content["assets"]["chart_image"] == "practice/writing_task1/WT1-010/chart.png"

    # Speaking PLC-S-01 object list normalized to list[str]
    plc_s = bank.get_internal_item("PLC-S-01")
    assert plc_s["content"]["part1_questions"] == [
        "Do you work or study?",
        "What do you do in the evening?",
    ]
    assert plc_s["recommended_minutes"] is None

    # Recommended minutes defaults
    assert bank.get_item("R001").recommended_minutes == 60
    assert bank.get_item("L001").recommended_minutes == 30
    assert bank.get_item("RP-001").recommended_minutes == 20
    assert bank.get_item("LP-001").recommended_minutes == 10
    assert bank.get_item("SPK-001").recommended_minutes == 15
    assert bank.get_item("WT2-001").recommended_minutes == 40

    # Compatibility with deterministic.grade_rl_answers
    internal_rp1 = bank.get_internal_item("RP-001")
    results = grade_rl_answers(internal_rp1, {1: "fresh water"})
    assert len(results) == 1
    assert results[0].is_correct is True


# ---------------------------------------------------------------------------
# 2. 3-Way Isolation & Hot Registration Tests
# ---------------------------------------------------------------------------


def test_three_way_isolation_and_audit_logging(tmp_path: Path) -> None:
    bank_dir = tmp_path / "bank"
    _populate_minimal_valid_bank(bank_dir)
    bank = BankService(bank_dir)
    factory = _setup_test_db(tmp_path)

    # 1) search_items hides placement partition and never returns answer_key/content
    all_practice = bank.search_items()
    assert all(item.bank_partition == "practice" for item in all_practice)
    assert all(not item.item_id.startswith("PLC-") for item in all_practice)

    # 2) get_item hides Listening script pre-submit, and always omits answer_key
    lp1_pre = bank.get_item("LP-001")
    assert "answer_key" not in lp1_pre.model_dump()
    assert "paragraphs" not in lp1_pre.content["parts"][0]
    assert lp1_pre.content["parts"][0]["audio_path"] == "practice/listening/parts/audio/LP-001.wav"

    # Prepare DB attempts & placement session
    with session_scope(factory) as s:
        s.add_all(
            [
                Attempt(
                    attempt_id="ATT-DRAFT",
                    learner_id="learner_a1",
                    class_id="CLASS-A",
                    uc_type="uc04",
                    skill="listening",
                    item_id="LP-001",
                    question_type="single_part",
                    status="draft",
                ),
                Attempt(
                    attempt_id="ATT-SCORED",
                    learner_id="learner_a1",
                    class_id="CLASS-A",
                    uc_type="uc04",
                    skill="listening",
                    item_id="LP-001",
                    question_type="single_part",
                    status="scored",
                ),
                PlacementSession(
                    session_id="PLC-SESS-1",
                    learner_id="learner_a1",
                    status="in_progress",
                    current_phase="listening",
                    state_json=json.dumps({"active_item_id": "PLC-L-MID-01"}),
                ),
                PlacementSession(
                    session_id="PLC-SESS-DONE",
                    learner_id="learner_a1",
                    status="completed",
                    current_phase="done",
                    state_json=json.dumps({"used_cluster_ids": ["PLC-L-MID-01"]}),
                ),
            ]
        )

    with session_scope(factory) as s:
        learner_a1 = get_actor_context("learner_a1", s)
        learner_b1 = get_actor_context("learner_b1", s)
        teacher_ha = get_actor_context("teacher_ha", s)

        # Draft attempt still hides Listening script
        lp1_draft = bank.get_item("LP-001", actor=learner_a1, db=s, attempt_id="ATT-DRAFT")
        assert "paragraphs" not in lp1_draft.content["parts"][0]

        # Scored attempt of owner unlocks Practice Listening script
        lp1_post = bank.get_item("LP-001", actor=learner_a1, db=s, attempt_id="ATT-SCORED")
        assert "paragraphs" in lp1_post.content["parts"][0]

        # Other learner cannot unlock learner_a1's script
        lp1_other = bank.get_item("LP-001", actor=learner_b1, db=s, attempt_id="ATT-SCORED")
        assert "paragraphs" not in lp1_other.content["parts"][0]

        # Placement item: blocked without active match; allowed for active cluster (script still hidden)
        with pytest.raises(SecurityError) as exc_info:
            bank.get_item("PLC-L-HIGH-01", actor=learner_a1, db=s)
        assert exc_info.value.error_code == "ACCESS_DENIED"

        plc_active = bank.get_item("PLC-L-MID-01", actor=learner_a1, db=s)
        assert plc_active.item_id == "PLC-L-MID-01"
        assert "paragraphs" not in plc_active.content["parts"][0]

        # get_answer_key: denied for draft, wrong item_id, wrong learner -> records audit_logs
        for kwargs in (
            {"item_id": "LP-001", "actor": learner_a1, "attempt_id": "ATT-DRAFT"},
            {"item_id": "LP-002", "actor": learner_a1, "attempt_id": "ATT-SCORED"},
            {"item_id": "LP-001", "actor": learner_b1, "attempt_id": "ATT-SCORED"},
            # B5: a completed placement session only unlocks keys of items served in that session
            {"item_id": "LP-001", "actor": learner_a1, "placement_session_id": "PLC-SESS-DONE"},
        ):
            with pytest.raises(SecurityError) as exc_info:
                bank.get_answer_key(db=s, session_factory=factory, **kwargs)
            assert exc_info.value.error_code == "ACCESS_DENIED"

        # get_answer_key: allowed for owner & class teacher on scored attempt
        key_owner = bank.get_answer_key(
            "LP-001", actor=learner_a1, db=s, session_factory=factory, attempt_id="ATT-SCORED"
        )
        key_teacher = bank.get_answer_key(
            "LP-001", actor=teacher_ha, db=s, session_factory=factory, attempt_id="ATT-SCORED"
        )
        assert key_owner[0]["accepted_answers"] == ["fresh water"]
        assert key_teacher[0]["accepted_answers"] == ["fresh water"]
        key_placement = bank.get_answer_key(
            "PLC-L-MID-01", actor=learner_a1, db=s, session_factory=factory, placement_session_id="PLC-SESS-DONE"
        )
        assert isinstance(key_placement, list)

    with session_scope(factory) as s:
        audit_rows = s.scalars(select(AuditLog).where(AuditLog.action == "access_denied")).all()
        assert len(audit_rows) == 4


def test_register_generated_item_hot_updates_ram_and_disk(tmp_path: Path) -> None:
    bank_dir = tmp_path / "bank"
    _populate_minimal_valid_bank(bank_dir)
    bank = BankService(bank_dir)

    passage_words = " ".join(["urban"] * 620)
    questions = [
        {
            "question_number": i,
            "question_type": ["true_false_not_given", "multiple_choice", "note_completion"][(i - 1) % 3],
            "instruction": "Answer the question.",
            "prompt": f"Question {i} prompt?",
            "options": ["A", "B"] if (i - 1) % 3 == 1 else None,
            "word_limit": 2 if (i - 1) % 3 == 2 else None,
            "allow_number": False,
        }
        for i in range(1, 9)
    ]
    answer_key = [
        {
            "question_number": i,
            "accepted_answers": ["urban"],
            "evidence_span": "urban urban",
            "explanation": "Matches text.",
        }
        for i in range(1, 9)
    ]
    gen_payload = {
        "item_id": "GEN-R-001",
        "bank_partition": "practice",
        "skill": "reading",
        "question_type": "single_passage",
        "topic": "urban_cooling",
        "target_band": 6.5,
        "source": "llm_generated_verified",
        "license": "CC0-1.0",
        "author": "ILA Generator",
        "created_at": "2026-12-09",
        "content": {
            "title": "Urban Cooling Strategies",
            "text": passage_words,
            "word_count": 620,
            "audio_path": None,
            "questions": questions,
        },
        "answer_key": answer_key,
        "provenance": {
            "model_id": "gemini-3.8-flash",
            "prompt_version": "v1",
            "max_similarity_score": 0.42,
            "validation_report": {
                "regeneration_attempts": 0,
                "layer1_rule_passed": True,
                "layer2_solver_agreement_rate": 1.0,
                "discarded_items_count": 0,
            },
        },
    }

    summary = bank.register_generated_item(gen_payload, persist=True)
    assert summary.item_id == "GEN-R-001"
    assert (bank_dir / "practice" / "reading" / "passages" / "GEN-R-001.json").is_file()
    assert any(s.item_id == "GEN-R-001" for s in bank.search_items(skill="reading"))


# ---------------------------------------------------------------------------
# 3. KnowledgeIndex Tests (Descriptors, VN Notes, .npz, Plagiarism, Dedup)
# ---------------------------------------------------------------------------


def test_knowledge_descriptors_and_vn_notes_filtering(tmp_path: Path) -> None:
    knowledge_dir = tmp_path / "knowledge"
    _populate_knowledge_dir(knowledge_dir)
    idx = KnowledgeIndex(knowledge_dir=knowledge_dir, index_path=tmp_path / "idx.npz")

    # Deterministic 10 bands (0..9) per requested criterion (alias & full name)
    wt1 = idx.retrieve_descriptors("writing_task1", ["TA", "LR"], include_vn_notes=True)
    assert len(wt1["descriptors"]) == 20
    ta_bands = [d["band"] for d in wt1["descriptors"] if d["criterion"] == "Task Achievement"]
    assert ta_bands == list(range(10))

    # VN error notes hard-filtered for writing (both + writing, excludes speaking)
    wt1_note_ids = {n["note_id"] for n in wt1["vn_error_notes"]}
    assert wt1_note_ids == {"VN_GRAM_001", "VN_WRIT_001"}
    assert set(wt1["vn_error_notes"][0].keys()) == {"note_id", "category", "title", "pattern_summary"}

    # Speaking descriptors (FC, LR, GRA = 30 chunks) + speaking VN notes (excludes writing)
    spk = idx.retrieve_descriptors("speaking", ["FC", "LR", "GRA"], include_vn_notes=True)
    assert len(spk["descriptors"]) == 30
    spk_note_ids = {n["note_id"] for n in spk["vn_error_notes"]}
    assert spk_note_ids == {"VN_GRAM_001", "VN_SPK_001"}


def test_knowledge_npz_roundtrip_and_incremental_update(tmp_path: Path) -> None:
    knowledge_dir = tmp_path / "knowledge"
    _populate_knowledge_dir(knowledge_dir)
    index_path = tmp_path / "runtime" / "knowledge_index.npz"
    embedder = FakeLLMClient()

    idx = KnowledgeIndex(knowledge_dir=knowledge_dir, index_path=index_path, embedder=embedder)
    saved = idx.build_index(
        bank_items=[
            ("RP-001", "reading", "Marine geologists studied ancient Roman concrete piers."),
            ("LP-001", "listening", "Speaker 1: Welcome to the community kayak club."),
        ]
    )
    assert saved.is_file()

    # Incremental add for GEN-* item
    idx.add_bank_item_vector("GEN-R-001", "reading", "Solar desalination plants supply coastal towns.")

    # Reload into a fresh KnowledgeIndex instance
    idx2 = KnowledgeIndex(knowledge_dir=knowledge_dir, index_path=index_path, embedder=embedder)
    assert idx2._plag_vectors.dtype == np.float32
    assert idx2._plag_vectors.shape == (2, 768)
    assert idx2._bank_vectors.shape == (3, 768)
    # Verify L2 normalization
    norms = np.linalg.norm(idx2._bank_vectors, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5)

    # Model mismatch detection
    idx_mismatch = KnowledgeIndex(
        knowledge_dir=knowledge_dir,
        index_path=index_path,
        embedding_model_id="different-model",
    )
    assert idx_mismatch._index_model_mismatch is True
    assert idx_mismatch.index_model_mismatch is True
    # Vectors from another embedding space are never compared against fresh queries (B4)
    assert idx_mismatch._plag_vectors.shape[0] == 0
    assert idx_mismatch._bank_vectors.shape[0] == 0


def test_embedding_space_id_differs_between_gemini_and_hash() -> None:
    from backend.config import Settings

    gemini = Settings(_env_file=None, EMBEDDING_PROVIDER="gemini")
    hashed = Settings(_env_file=None, EMBEDDING_PROVIDER="hash")
    assert gemini.embedding_space_id == gemini.EMBEDDING_MODEL_ID
    assert hashed.embedding_space_id != gemini.embedding_space_id


def test_check_plagiarism_separates_verbatim_vs_independent(tmp_path: Path) -> None:
    knowledge_dir = tmp_path / "knowledge"
    _populate_knowledge_dir(knowledge_dir)
    embedder = FakeLLMClient()
    idx = KnowledgeIndex(knowledge_dir=knowledge_dir, index_path=tmp_path / "idx.npz", embedder=embedder)
    idx.build_index()

    # Near-verbatim copy of CORP-001
    copied_essay = (
        "Teaching basic household repair skills equips teenagers with financial independence "
        "and practical confidence in everyday life. When a wooden chair loosens or a bicycle "
        "chain slips, students who understand rudimentary maintenance can fix the issue "
        "immediately rather than paying expensive technicians. Moreover, repairing damaged "
        "textiles and small appliances reduces municipal landfill waste and encourages "
        "sustainable consumption habits across modern cities."
    )
    res_copied = idx.check_plagiarism(copied_essay)
    assert res_copied["possible_plagiarism"] is True
    assert res_copied["max_similarity"] >= 0.80
    assert res_copied["matched_corpus_id"] == "CORP-001"
    assert len(res_copied["matched_spans"]) >= 1

    # Independent essay with completely different wording and content
    independent_essay = (
        "Public libraries in rapidly expanding metropolitan districts face difficult funding "
        "decisions every fiscal year. While digital archives lower storage expenses, physical "
        "reading rooms remain vital for elderly citizens and low-income university applicants "
        "seeking quiet desks, printed reference manuals, and volunteer literacy workshops."
    )
    res_ind = idx.check_plagiarism(independent_essay)
    assert res_ind["possible_plagiarism"] is False
    assert res_ind["max_similarity"] < 0.80


def test_check_bank_similarity_deduplication(tmp_path: Path) -> None:
    knowledge_dir = tmp_path / "knowledge"
    _populate_knowledge_dir(knowledge_dir)
    embedder = FakeLLMClient()
    idx = KnowledgeIndex(knowledge_dir=knowledge_dir, index_path=tmp_path / "idx.npz", embedder=embedder)

    base_text = (
        "Ancient Roman harbour piers survived two millennia of coastal waves because seawater "
        "dissolved volcanic ash minerals and formed interlocking aluminous tobermorite crystals "
        "that arrested microscopic fractures inside the mortar binder."
    )
    idx.build_index(bank_items=[("RP-001", "reading", base_text)])

    dup = idx.check_bank_similarity(base_text, "reading")
    assert dup["is_duplicate"] is True
    assert dup["max_similarity"] > 0.90
    assert dup["matched_item_id"] == "RP-001"

    fresh_text = (
        "Migratory Arctic terns navigate thousands of kilometres across open ocean currents "
        "between polar breeding grounds and southern pack ice using geomagnetic cues."
    )
    non_dup = idx.check_bank_similarity(fresh_text, "reading")
    assert non_dup["is_duplicate"] is False
    assert non_dup["max_similarity"] <= 0.90


def test_writing_task1_csv_headers_have_no_bom() -> None:
    """BUG-13: data.csv files start with a UTF-8 BOM that must not leak into headers."""
    from backend.config import get_settings

    bank = BankService(get_settings().BANK_DIR)
    tables = bank.get_internal_item("WT1-001")["content"]["assets"]["data_tables"]
    assert tables and tables[0]["headers"][0] == "Year"
