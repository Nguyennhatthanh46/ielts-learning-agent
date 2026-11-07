"""Check essay evidence and citations against the exact assessment context."""

import re

from .retrieval import DescriptorContext
from .schemas import CorrectionAssessment, CorrectionDraft, Evidence, WritingAssessment


def resolve_evidence(quote: str, essay_text: str) -> Evidence:
    """Use the first exact occurrence, preserving the original essay offsets."""
    start = essay_text.find(quote)
    if not quote.strip() or start < 0:
        raise ValueError(
            "Evidence quote must occur verbatim in the essay. "
            "Do not join passages with ellipses; use separate evidence entries."
        )
    return Evidence(quote=quote, start_char=start, end_char=start + len(quote))


def correction_positions(original: str, essay_text: str) -> list[int]:
    """Find exact spans without matching a word fragment inside a longer word."""
    left = r"(?<!\w)" if original[0].isalnum() or original[0] == "_" else ""
    right = r"(?!\w)" if original[-1].isalnum() or original[-1] == "_" else ""
    pattern = f"(?={left}{re.escape(original)}{right})"
    return [match.start() for match in re.finditer(pattern, essay_text)]


def resolve_correction(correction: CorrectionDraft, essay_text: str) -> CorrectionAssessment:
    """Locate a unique original inside a unique verbatim context."""
    contexts = [m.start() for m in re.finditer(f"(?={re.escape(correction.context)})", essay_text)]
    if len(contexts) != 1:
        raise ValueError(
            "Correction context must occur exactly once verbatim in the essay; "
            "provide a longer unique context when needed."
        )
    positions = correction_positions(correction.original, correction.context)
    if len(positions) != 1:
        raise ValueError("Correction original must occur exactly once at word boundaries within context.")
    start = contexts[0] + positions[0]
    if start not in correction_positions(correction.original, essay_text):
        raise ValueError("Correction must not target a fragment inside a longer word.")
    return CorrectionAssessment.model_validate(
        correction.model_dump(exclude={"context"})
        | {"start_char": start, "end_char": start + len(correction.original)}
    )


def validate_assessment(
    assessment: WritingAssessment, essay_text: str, context: DescriptorContext,
) -> None:
    """Reject unsupported evidence, descriptor references and corrections."""
    if assessment.task_type != context.test_part:
        raise ValueError("The assessment Task does not match the retrieved rubric.")
    descriptors = context.by_id
    for criterion_index, criterion in enumerate(assessment.criteria):
        for evidence in criterion.evidence:
            if not 0 <= evidence.start_char < evidence.end_char <= len(essay_text):
                raise ValueError(f"{criterion.criterion}: evidence offsets are outside the essay.")
            if essay_text[evidence.start_char:evidence.end_char] != evidence.quote:
                raise ValueError(f"{criterion.criterion}: evidence quote does not match its offsets.")

        matching_band = False
        for reference in criterion.descriptor_refs:
            chunk = descriptors.get(reference)
            if chunk is None:
                raise ValueError(f"{criterion.criterion}: descriptor reference is not in this context.")
            if (chunk.test_part != assessment.task_type
                    or chunk.criterion != criterion.criterion or chunk.version != context.version):
                raise ValueError(f"{criterion.criterion}: descriptor Task, criterion or version is incorrect.")
            matching_band |= chunk.band == criterion.band
        if not matching_band:
            raise ValueError(f"{criterion.criterion}: cite a descriptor for the assigned band.")
        for quote_index, quote in enumerate(criterion.descriptor_quotes):
            if quote.quote not in descriptors[quote.chunk_id].text:
                raise ValueError(
                    f"criteria.{criterion_index}.descriptor_quotes.{quote_index}.quote: "
                    f"copy a continuous, verbatim passage from {quote.chunk_id}, preserving "
                    "its punctuation and whitespace. Use separate entries for separate passages."
                )

    correction_spans = set()
    for index, correction in enumerate(assessment.corrections):
        start, end = correction.start_char, correction.end_char
        if not 0 <= start < end <= len(essay_text):
            raise ValueError(f"corrections.{index}: correction offsets are outside the essay.")
        if essay_text[start:end] != correction.original:
            raise ValueError(f"corrections.{index}: correction original does not match its offsets.")
        if start not in correction_positions(correction.original, essay_text):
            raise ValueError(f"corrections.{index}: correction must not target a fragment inside a longer word.")
        if (start, end) in correction_spans:
            raise ValueError(
                f"corrections.{index}: duplicate correction location. Combine changes at the same "
                "location; use distinct contexts for repeated errors."
            )
        correction_spans.add((start, end))
