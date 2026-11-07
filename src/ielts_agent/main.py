"""Submit an Academic Writing essay and display the validated assessment."""

import argparse
import sys
from uuid import uuid4
from pathlib import Path

from pydantic import ValidationError

from .assessment import AssessmentError, assess_writing
from .config import Settings
from .retrieval import RubricError
from .schemas import WritingAssessment


def display_assessment(result: WritingAssessment) -> None:
    print(f"\n{result.disclaimer}")
    print(f"Task: {result.task_type} | Words: {result.word_count} | Overall: {result.overall_band:.1f}")
    for criterion in result.criteria:
        print(f"\n{criterion.criterion}: {criterion.band:.1f}\n{criterion.comment}")
        for evidence in criterion.evidence:
            print(f"  Evidence [{evidence.start_char}:{evidence.end_char}]: {evidence.quote}")
        for quote in criterion.descriptor_quotes:
            print(f"  Descriptor [{quote.chunk_id}]: {quote.quote}")
    print("\nCorrections:")
    for correction in result.corrections:
        print(
            f"  [{correction.category}] [{correction.start_char}:{correction.end_char}] "
            f"{correction.original}\n  → {correction.suggestion}\n  {correction.reason}"
        )
    if not result.corrections:
        print("  No specific corrections suggested.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--item-id", required=True, help="Writing question ID, such as WT1-001.")
    parser.add_argument("--essay-file", required=True, type=Path, help="UTF-8 essay file.")
    parser.add_argument("--project-dir", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        settings = Settings.from_env(args.project_dir)
        output = settings.project_dir / "output" / f"assessment-{uuid4().hex}.json"
        # Disable newline conversion so offsets refer to the actual essay text.
        with args.essay_file.open(encoding="utf-8-sig", newline="") as stream:
            essay = stream.read()
        result = assess_writing(args.item_id, essay, settings)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        display_assessment(result)
        print(f"\nSaved validated assessment to {output}.")
        return 0
    except ValidationError as exc:
        # Pydantic's default representation may include private essay text.
        messages = "; ".join(error["msg"] for error in exc.errors(include_input=False))
        print(f"Error: Invalid submission or question. {messages}", file=sys.stderr)
    except (AssessmentError, RubricError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
