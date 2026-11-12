"""Contracts, verification rules and scoring for Reading and Listening."""

import re
from collections import Counter
from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal, Self
from unicodedata import normalize

from pydantic import Field, StringConstraints, model_validator

from .assessment import count_words
from .schemas import Evidence, StrictModel, Text
from .validators import resolve_evidence

Skill = Literal["reading", "listening"]
Topic = Literal["environment", "urban_transport", "study_work"]
Kind = Literal["true_false_not_given", "multiple_choice", "sentence_completion"]
TargetBand = Annotated[float, Field(ge=0, le=9, multiple_of=0.5)]
QuestionId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,32}$")]
TOPICS: dict[Topic, str] = {
    "environment": "Environment",
    "urban_transport": "Urban transport",
    "study_work": "Study and work",
}
KINDS = ("true_false_not_given", "multiple_choice", "sentence_completion")
FACT_ANSWERS = ("true", "false", "not_given")
TEXT_LENGTH = {"reading": (600, 900), "listening": (400, 700)}
CHOICE_IDS = {"reading": ("A", "B", "C", "D"), "listening": ("A", "B", "C")}
ORDERED_KINDS = ("multiple_choice", "sentence_completion")
MAX_LISTENING_SPEAKERS = 2
SPEAKER_LABEL = re.compile(r"^[ \t]*\*{0,2}([A-Za-z][A-Za-z0-9 _'-]{0,30}?)[ \t]*\*{0,2}:\*{0,2}[ \t]*", re.MULTILINE)


class PracticeRequest(StrictModel):
    skill: Skill
    topic: Topic
    target_band: TargetBand


class ItemSummary(PracticeRequest):
    item_id: Text
    title: Text


class Choice(StrictModel):
    id: Literal["A", "B", "C", "D"]
    text: Text


class Question(StrictModel):
    question_id: QuestionId
    kind: Kind
    prompt: Text
    options: list[Choice] | None
    max_words: Literal[1, 2] | None


class QuestionDraft(Question):
    answer: Text
    quote: str | None


class ItemDraft(StrictModel):
    title: Text
    text: Text
    questions: list[QuestionDraft]


class SolverAnswer(StrictModel):
    question_id: QuestionId
    answer: Text | None
    quote: str | None
    uncertain: bool


class SolverOutput(StrictModel):
    answers: list[SolverAnswer]


class VerifiedQuestion(Question):
    answer: Text
    evidence_span: Evidence | None


class QuestionCheck(StrictModel):
    rules: str
    solver: str | None = None


class Verification(StrictModel):
    run_id: Text
    attempt: Annotated[int, Field(ge=1, le=3)]
    questions: dict[QuestionId, QuestionCheck]


class PracticeItem(ItemSummary):
    text: Text
    questions: list[VerifiedQuestion]
    question_type: list[Kind]
    source: Literal["llm_generated_verified"]
    license: Literal["CC0-1.0"]
    author: Text
    created_at: datetime
    generator_model: Text
    solver_model: Text
    prompt_version: Text
    verification: Verification

    @model_validator(mode="after")
    def validate_verified_item(self) -> Self:
        drafts = [
            QuestionDraft(**public_question(q), answer=q.answer,
                          quote=q.evidence_span.quote if q.evidence_span else None)
            for q in self.questions
        ]
        if item_rule_error(self.skill, self.text, drafts):
            raise ValueError("Invalid verified practice item structure.")
        if self.question_type != sorted({q.kind for q in drafts}):
            raise ValueError("Question types must match the verified questions.")
        resolved, _ = check_rules(self.skill, self.text, drafts)
        if resolved != self.questions:
            raise ValueError("Invalid answer or evidence in verified practice item.")
        checks = self.verification.questions
        passed = {qid for qid, check in checks.items() if check.rules == check.solver == "passed"}
        if passed != {q.question_id for q in self.questions} or not can_release(len(checks), resolved):
            raise ValueError("Missing or invalid verification results for the practice item.")
        return self

    def summary(self) -> dict:
        return self.model_dump(include=set(ItemSummary.model_fields))

    def public(self) -> dict:
        result = {**self.summary(), "questions": [public_question(q) for q in self.questions]}
        if self.skill == "reading":
            result["text"] = self.text
        return result


def public_question(question: Question) -> dict:
    return question.model_dump(include=set(Question.model_fields))


def normalize_answer(value: str) -> str:
    return " ".join(normalize("NFC", value).split()).casefold()


def text_hash(text: str) -> str:
    normalized = normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    return sha256(normalized.encode("utf-8")).hexdigest()


def listening_speakers(text: str) -> list[str]:
    return list(dict.fromkeys(label.strip().casefold() for label in SPEAKER_LABEL.findall(text)))


def supports_listening_audio(text: str) -> bool:
    return len(listening_speakers(text)) <= MAX_LISTENING_SPEAKERS


def item_rule_error(skill: Skill, text: str, questions: list[QuestionDraft]) -> str | None:
    lower, upper = TEXT_LENGTH[skill]
    if not lower <= count_words(text) <= upper:
        return "text_length"
    if not 8 <= len(questions) <= 13:
        return "question_count"
    if len({q.question_id for q in questions}) != len(questions):
        return "duplicate_question_id"
    return None


def check_answer(question: Question, text: str, answer: str, quote: str | None) -> Evidence | None:
    if question.kind == "true_false_not_given":
        if answer not in FACT_ANSWERS:
            raise ValueError("answer_choice")
        if answer == "not_given":
            if quote is not None:
                raise ValueError("not_given_evidence")
            return None
    if question.kind == "multiple_choice" and answer not in {option.id for option in question.options or []}:
        raise ValueError("answer_choice")
    try:
        span = resolve_evidence(quote or "", text)
    except ValueError:
        raise ValueError("evidence_quote") from None
    if question.kind == "sentence_completion":
        whole_words = r"(?<!\w)(?<!\w[-'’])" + re.escape(answer) + r"(?!\w|[-'’]\w)"
        match = re.compile(whole_words).search(text, span.start_char)
        if not 1 <= count_words(answer) <= question.max_words or match is None or match.end() > span.end_char:
            raise ValueError("completion_answer")
    return span


def check_question(skill: Skill, text: str, question: QuestionDraft) -> VerifiedQuestion:
    if question.kind == "multiple_choice":
        options = question.options or []
        if tuple(option.id for option in options) != CHOICE_IDS[skill] or len({
            normalize_answer(option.text) for option in options
        }) != len(options):
            raise ValueError("options")
    elif question.options is not None:
        raise ValueError("unexpected_options")
    if question.kind == "sentence_completion":
        if question.max_words is None or len(re.findall(r"_{3,}", question.prompt)) != 1:
            raise ValueError("completion_prompt")
    elif question.max_words is not None:
        raise ValueError("unexpected_word_limit")
    span = check_answer(question, text, question.answer, question.quote)
    return VerifiedQuestion(**public_question(question), answer=question.answer, evidence_span=span)


def check_rules(skill: Skill, text: str, questions: list[QuestionDraft]) -> tuple[
    list[VerifiedQuestion], dict[str, QuestionCheck]
]:
    verified = []
    checks = {}
    previous: dict[Kind, int] = {}
    for question in questions:
        try:
            result = check_question(skill, text, question)
            if result.kind in ORDERED_KINDS:
                assert result.evidence_span is not None
                position = result.evidence_span.start_char
                if position < previous.get(result.kind, -1):
                    raise ValueError("evidence_order")
                previous[result.kind] = position
        except ValueError as exc:
            checks[question.question_id] = QuestionCheck(rules=str(exc))
        else:
            checks[question.question_id] = QuestionCheck(rules="passed")
            verified.append(result)
    return verified, checks


def check_solver(text: str, questions: list[VerifiedQuestion], output: SolverOutput) -> dict[str, str]:
    counts = Counter(answer.question_id for answer in output.answers)
    answers = {answer.question_id: answer for answer in output.answers}
    outcomes = {}
    for question in questions:
        qid = question.question_id
        answer = answers.get(qid)
        if answer is None:
            outcomes[qid] = "missing_answer"
        elif counts[qid] != 1:
            outcomes[qid] = "duplicate_answer"
        elif answer.uncertain or answer.answer is None:
            outcomes[qid] = "uncertain"
        elif answer.answer != question.answer:
            outcomes[qid] = "answer_mismatch"
        else:
            try:
                check_answer(question, text, answer.answer, answer.quote)
            except ValueError as exc:
                outcomes[qid] = str(exc)
            else:
                outcomes[qid] = "passed"
    return outcomes


def can_release(total: int, questions: list[VerifiedQuestion]) -> bool:
    return (
        8 <= len(questions) <= total <= 13
        and (total - len(questions)) * 5 <= total
        and {q.kind for q in questions} == set(KINDS)
    )


def score(item: PracticeItem, attempt_id: str, answers: dict[str, str]) -> dict:
    questions = {q.question_id: q for q in item.questions}
    if answers.keys() - questions.keys():
        raise ValueError("Unknown question ID.")
    results = []
    for qid, question in questions.items():
        answer = answers.get(qid)
        correct = False
        if answer is not None:
            if question.kind == "sentence_completion":
                correct = normalize_answer(answer) == normalize_answer(question.answer)
            else:
                options = FACT_ANSWERS if question.kind == "true_false_not_given" else [
                    option.id for option in question.options or []
                ]
                if answer not in options:
                    raise ValueError("Invalid answer choice.")
                correct = answer == question.answer
        results.append({
            "question_id": qid, "submitted_answer": answer, "correct_answer": question.answer,
            "is_correct": correct, "evidence_span": question.evidence_span.model_dump() if question.evidence_span else None,
        })
    return {
        "attempt_id": attempt_id, "correct_count": sum(row["is_correct"] for row in results),
        "total_questions": len(questions), "results": results,
    }
