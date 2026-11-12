"""Measure UC-04 answer verification against a human-reviewed dataset."""

import argparse
import json
from pathlib import Path
from uuid import uuid4

from ielts_agent.config import Settings
from ielts_agent.practice import QuestionDraft, Skill, check_rules, check_solver
from ielts_agent.practice_generation import PROMPT_VERSION, gemini_client, solve, trace_run
from ielts_agent.schemas import StrictModel, Text


class Case(StrictModel):
    question: QuestionDraft
    expected_answer: Text
    rationale: Text


class Exercise(StrictModel):
    skill: Skill
    text: Text
    cases: list[Case]


class Dataset(StrictModel):
    version: Text
    reviewed_by: Text
    exercises: list[Exercise]


def evaluate(dataset: Dataset, settings: Settings, output: Path) -> dict:
    cases = [case for exercise in dataset.exercises for case in exercise.cases]
    wrong = sum(case.question.answer != case.expected_answer for case in cases)
    valid = len(cases) - wrong
    if len(cases) < 40 or not wrong or not valid:
        raise ValueError("Supply at least 40 human-reviewed cases with both correct and incorrect answer keys.")
    for exercise in dataset.exercises:
        ids = {case.question.question_id for case in exercise.cases}
        if not ids or len(ids) != len(exercise.cases):
            raise ValueError("Each exercise must have cases with unique question IDs.")

    run_id = str(uuid4())
    model_id = settings.practice_model_id
    trace = trace_run(output.with_suffix(".trace.jsonl"), run_id)
    rows = []
    with gemini_client(settings) as client:
        for index, exercise in enumerate(dataset.exercises, 1):
            questions, checks = check_rules(exercise.skill, exercise.text, [case.question for case in exercise.cases])
            solver = {}
            if questions:
                reply = solve(client, model_id, exercise.text, questions, trace, index)
                if reply is None:
                    raise ValueError(f"Solver returned an invalid response for exercise {index}.")
                solver = check_solver(exercise.text, questions, reply)
            for case in exercise.cases:
                qid = case.question.question_id
                rule_result = checks[qid].rules
                solver_result = solver.get(qid)
                rows.append({
                    "exercise": index, "question_id": qid, "skill": exercise.skill,
                    "answer_is_wrong": case.question.answer != case.expected_answer,
                    "rules": rule_result, "solver": solver_result,
                    "rejected": rule_result != "passed" or solver_result != "passed",
                })
    detected = sum(row["answer_is_wrong"] and row["rejected"] for row in rows)
    false_rejections = sum(not row["answer_is_wrong"] and row["rejected"] for row in rows)
    return {
        "run_id": run_id, "dataset_version": dataset.version, "reviewed_by": dataset.reviewed_by,
        "model": model_id, "prompt_version": PROMPT_VERSION, "total_questions": len(cases),
        "wrong_answers": wrong, "wrong_answers_detected": detected, "detection_rate": detected / wrong,
        "valid_answers": valid, "valid_answers_rejected": false_rejections,
        "false_rejection_rate": false_rejections / valid,
        "passed": detected * 100 >= wrong * 85 and false_rejections * 100 <= valid * 15,
        "cases": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        dataset = Dataset.model_validate_json(args.dataset.read_text(encoding="utf-8-sig"))
        report = evaluate(dataset, Settings.from_env(), args.output)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(2, f"Evaluation failed: {exc}\n")
    print(f"Detected {report['wrong_answers_detected']}/{report['wrong_answers']} wrong keys. "
          f"Rejected {report['valid_answers_rejected']}/{report['valid_answers']} valid keys.")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
