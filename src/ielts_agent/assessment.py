"""Assess Academic Writing using retrieved descriptors and validated model output."""

import json
import hashlib
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from google import genai
from google.genai import types
from pydantic import ValidationError

from .bank import load_submission
from .config import Settings
from .retrieval import DescriptorContext, retrieve_descriptors
from .schemas import DISCLAIMER, AssessmentDraft, CorrectionsDraft, Submission, WritingAssessment, WritingItem
from .validators import resolve_correction, resolve_evidence, validate_assessment
from .writing_prompts import CORRECTION_INSTRUCTION, build_system_instruction


class AssessmentError(RuntimeError):
    """The application could not produce a complete, validated assessment."""


@dataclass(frozen=True)
class AssessmentProgress:
    stage: Literal["retrieving_rubric", "generating", "validating", "repairing"]
    phase: Literal["scoring", "corrections"] | None = None
    attempt: int | None = None


def count_words(essay_text: str) -> int:
    """Count words, internal apostrophes/hyphens and decimal numbers."""
    return len(re.findall(r"\d+(?:\.\d+)+|[^\W_]+(?:['’\-][^\W_]+)*", essay_text))


def compute_band(bands: Sequence[int]) -> float:
    """Average four integer bands and round half up to the nearest half band."""
    if len(bands) != 4 or any(type(band) is not int or not 0 <= band <= 9 for band in bands):
        raise ValueError("Exactly four integer bands between 0 and 9 are required.")
    average = sum(bands) / 4
    return math.floor(average * 2 + 0.5) / 2


def assemble_assessment(
    draft: AssessmentDraft, essay_text: str, context: DescriptorContext,
    corrections_draft: CorrectionsDraft | None = None,
    *, item_id: str,
) -> WritingAssessment:
    criteria = []
    for criterion_index, criterion in enumerate(draft.criteria):
        data = criterion.model_dump()
        data["evidence"] = []
        for evidence_index, evidence in enumerate(criterion.evidence):
            try:
                resolved = resolve_evidence(evidence.quote, essay_text)
            except ValueError as exc:
                raise ValueError(
                    f"criteria.{criterion_index}.evidence.{evidence_index}.quote: {exc}"
                ) from exc
            data["evidence"].append(resolved.model_dump())
        criteria.append(data)
    corrections = []
    for index, correction in enumerate(corrections_draft.corrections if corrections_draft else []):
        try:
            corrections.append(resolve_correction(correction, essay_text).model_dump())
        except ValueError as exc:
            raise ValueError(f"corrections.{index}: {exc}") from exc
    result = WritingAssessment.model_validate({
        "item_id": item_id,
        "essay_sha256": hashlib.sha256(essay_text.encode("utf-8")).hexdigest(),
        "task_type": context.test_part,
        "word_count": count_words(essay_text),
        "criteria": criteria,
        "overall_band": compute_band([criterion.band for criterion in draft.criteria]),
        "corrections": corrections,
        "disclaimer": DISCLAIMER,
    })
    validate_assessment(result, essay_text, context)
    result.corrections.sort(key=lambda correction: (correction.start_char, correction.end_char))
    return result


def build_prompt(item: WritingItem, essay_text: str, context: DescriptorContext) -> dict:
    """Keep trusted rubric context separate from untrusted submission data."""
    return {
        "task_type": item.test_part,
        "rubric": {
            "reading_rules": context.reading_rules,
            "key_criteria": context.key_criteria,
            "descriptors": [chunk.model_dump() for chunk in context.descriptors],
        },
        "submission_data": {
            "question": item.prompt_text,
            "task_data": {name: table.model_dump() for name, table in (item.task_data or {}).items()},
            "essay_text": essay_text,
            "word_count": count_words(essay_text),
        },
    }


def assess_writing(
    item_id: str, essay_text: str, settings: Settings,
    progress: Callable[[str], None] = print,
) -> WritingAssessment:
    progress("Checking submission and question.")
    item, submission = load_submission(item_id, essay_text, settings.bank_dir)

    def report(event: AssessmentProgress) -> None:
        if event.stage == "retrieving_rubric":
            progress(f"Counted {count_words(submission.essay_text)} words. Retrieving rubric.")
            return
        name = "assessment" if event.phase == "scoring" else "corrections"
        if event.stage == "repairing":
            progress(f"Repairing {name} ({event.attempt - 1}/2).")
        else:
            progress(f"{event.stage.capitalize()} {name}.")

    result, _ = assess_submission(item, submission, settings, report)
    progress("Assessment completed.")
    return result


def assess_submission(
    item: WritingItem, submission: Submission, settings: Settings,
    progress: Callable[[AssessmentProgress], None],
) -> tuple[WritingAssessment, DescriptorContext]:
    """Assess a loaded submission and return the exact context used to validate it."""
    if not settings.api_key:
        raise AssessmentError("GEMINI_API_KEY is required to assess writing.")
    progress(AssessmentProgress("retrieving_rubric"))
    context = retrieve_descriptors(item.test_part, settings)
    payload = build_prompt(item, submission.essay_text, context)
    with genai.Client(
        api_key=settings.api_key,
        http_options=types.HttpOptions(timeout=120000, retry_options=types.HttpRetryOptions(attempts=1)),
    ) as client:
        def generate_validated(phase: Literal["scoring", "corrections"], instruction, schema, request, validate):
            name = "assessment" if phase == "scoring" else "corrections"
            config = types.GenerateContentConfig(
                system_instruction=instruction, response_mime_type="application/json",
                response_json_schema=schema.model_json_schema(), max_output_tokens=8192,
            )
            for attempt in range(1, 4):
                progress(AssessmentProgress("generating" if attempt == 1 else "repairing", phase, attempt))
                try:
                    response = client.models.generate_content(
                        model=settings.model_id, contents=json.dumps(request, ensure_ascii=True), config=config,
                    )
                except Exception as exc:
                    raise AssessmentError(
                        f"Gemini request failed ({type(exc).__name__}). Check model access, quota and network."
                    ) from exc
                candidates = response.candidates or []
                if not candidates or candidates[0].finish_reason != types.FinishReason.STOP:
                    reason = candidates[0].finish_reason if candidates else "NO_CANDIDATE"
                    raise AssessmentError(f"Gemini did not return a complete {name} ({reason}).")
                raw = response.text
                if not raw or not raw.strip():
                    raise AssessmentError(f"Gemini returned an empty {name}.")
                progress(AssessmentProgress("validating", phase, attempt))
                try:
                    draft = schema.model_validate_json(raw, strict=True)
                    return validate(draft)
                except (ValidationError, ValueError) as exc:
                    if isinstance(exc, ValidationError):
                        errors = [
                            {"field": ".".join(map(str, error["loc"])), "message": error["msg"]}
                            for error in exc.errors(include_input=False, include_context=False, include_url=False)
                        ]
                    else:
                        errors = [{"field": name, "message": str(exc)}]
                    request["repair_data"] = {"previous_draft": raw, "validation_errors": errors}
                    if attempt == 3:
                        detail = "; ".join(f"{error['field']}: {error['message']}" for error in errors)
                        raise AssessmentError(f"{name.capitalize()} validation failed after two repair attempts. {detail}") from exc
            raise AssertionError("The bounded generation loop must return or raise.")

        def validate_scoring(draft):
            assemble_assessment(draft, submission.essay_text, context, item_id=item.item_id)
            return draft

        draft = generate_validated(
            "scoring", build_system_instruction(item.test_part), AssessmentDraft, payload,
            validate_scoring,
        )
        result = generate_validated(
            "corrections", CORRECTION_INSTRUCTION, CorrectionsDraft,
            {"essay_text": submission.essay_text},
            lambda corrections: assemble_assessment(draft, submission.essay_text, context, corrections, item_id=item.item_id),
        )
        return result, context
