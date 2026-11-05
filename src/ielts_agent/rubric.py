"""Extract the pinned May 2023 tables without mixing columns or task types."""

from pathlib import Path
from typing import Annotated, Literal, Self

import pdfplumber
from pydantic import Field, model_validator

from .config import CRITERIA_URL, DESCRIPTORS_URL, RUBRIC_VERSION
from .schemas import Band, Criterion, StrictModel, TaskType, Text, criteria_for_task


def descriptor_id(task: str, criterion: str, band: int, version: str = RUBRIC_VERSION) -> str:
    return f"writing-{version}-{task}-{criterion}-band-{band}"


class DescriptorChunk(StrictModel):
    chunk_id: Text
    test_part: TaskType
    criterion: Criterion
    band: Band
    version: Literal["2023-05"]
    source_url: Text
    source_page: Annotated[int, Field(ge=1)]
    text: Text

    @model_validator(mode="after")
    def check_identity(self) -> Self:
        if self.criterion not in criteria_for_task(self.test_part):
            raise ValueError("Descriptor criterion does not match its Task.")
        if self.chunk_id != descriptor_id(self.test_part, self.criterion, self.band, self.version):
            raise ValueError("Descriptor ID does not match its metadata.")
        return self

    def metadata(self) -> dict:
        return self.model_dump(exclude={"text"})


class RubricBundle(StrictModel):
    version: Literal["2023-05"]
    source_url: Text
    criteria_source_url: Text
    attribution: Text
    reading_rules: dict[TaskType, Text]
    key_criteria: dict[TaskType, Text]
    descriptors: list[DescriptorChunk]

    @model_validator(mode="after")
    def check_coverage(self) -> Self:
        expected = {
            descriptor_id(task, criterion, band)
            for task in ("task1", "task2")
            for criterion in criteria_for_task(task) for band in range(10)
        }
        actual = [chunk.chunk_id for chunk in self.descriptors]
        if len(actual) != 80 or set(actual) != expected:
            raise ValueError("Rubric must contain exactly 80 distinct descriptor cells.")
        if set(self.reading_rules) != {"task1", "task2"} or set(self.key_criteria) != {"task1", "task2"}:
            raise ValueError("Reading rules and assessment guidance are required for both Tasks.")
        if any("General Training" in chunk.text for chunk in self.descriptors):
            raise ValueError("General Training-only paragraphs must be excluded.")
        return self


def _paragraphs(page, box: tuple[float, float, float, float]) -> list[str]:
    """Join wrapped lines while retaining paragraph boundaries."""
    left, top, right, bottom = box
    # A crop clips overlapping glyphs from adjacent rows into the current cell.
    # Select whole glyphs by centre instead, especially on Task 2 page 9.
    cell = page.filter(lambda obj: obj.get("object_type") == "char"
                       and left <= (obj["x0"] + obj["x1"]) / 2 < right
                       and top <= (obj["top"] + obj["bottom"]) / 2 < bottom)
    lines = cell.extract_text_lines(x_tolerance=1, y_tolerance=3)
    groups: list[list[dict]] = []
    for line in lines:
        if not groups or line["top"] - groups[-1][-1]["bottom"] > 5:
            groups.append([])
        groups[-1].append(line)
    return [" ".join(line["text"] for line in group).strip() for group in groups]


def _body(page) -> str:
    """Exclude page furniture from the portrait key-criteria document."""
    return page.crop((0, 35, page.width, page.height - 55)).extract_text(x_tolerance=1) or ""


def extract_rubric(descriptor_pdf: Path, criteria_pdf: Path) -> RubricBundle:
    chunks = []
    reading_rules = {}
    with pdfplumber.open(descriptor_pdf) as pdf:
        if len(pdf.pages) != 9 or "Updated May 2023" not in (pdf.pages[0].extract_text() or ""):
            raise ValueError("Expected the nine-page Writing Band Descriptors updated May 2023.")
        for task, indices in (("task1", (2, 3, 4)), ("task2", (6, 7, 8))):
            first_page = pdf.pages[indices[0]]
            reading_rules[task] = " ".join(_paragraphs(first_page, (12, 66, 944, 79)))
            if not reading_rules[task] or "negative features" not in reading_rules[task]:
                raise ValueError("The rubric reading rule is missing.")
            for page_index in indices:
                page = pdf.pages[page_index]
                headers = sorted(
                    [r for r in page.rects if 78 < r["top"] < 80 and r["x0"] > 49],
                    key=lambda r: r["x0"],
                )
                rows = sorted(
                    [r for r in page.rects if 12 < r["x0"] < 14 and r["top"] > 118],
                    key=lambda r: r["top"],
                )
                if len(headers) != 4 or len(rows) not in (2, 3, 5):
                    raise ValueError(f"Unexpected descriptor table layout on page {page_index + 1}.")
                for row in rows:
                    top, bottom = row["top"] + 0.5, min(row["bottom"], page.height) - 0.5
                    label = page.crop((13, top, 49, bottom)).extract_text()
                    if label is None or label.strip() not in set(map(str, range(10))):
                        raise ValueError("Unable to identify a descriptor band row.")
                    band = int(label.strip())
                    for criterion, header in zip(criteria_for_task(task), headers, strict=True):
                        # Band 0 is one merged rule, deliberately copied to all four criteria.
                        left, right = (50, 943) if band == 0 else (header["x0"] + 1, header["x1"] - 1)
                        paragraphs = _paragraphs(page, (left, top, right, bottom))
                        if task == "task1":
                            paragraphs = [text for text in paragraphs if not text.startswith("(General Training)")]
                        text = "\n\n".join(paragraphs)
                        chunks.append(DescriptorChunk(
                            chunk_id=descriptor_id(task, criterion, band), test_part=task,
                            criterion=criterion, band=band, version=RUBRIC_VERSION,
                            source_url=DESCRIPTORS_URL, source_page=page_index + 1,
                            text=text,
                        ))
    with pdfplumber.open(criteria_pdf) as pdf:
        if len(pdf.pages) != 4:
            raise ValueError("Expected the four-page Writing Key Assessment Criteria document.")
        pages = [_body(page) for page in pdf.pages]
        if "IELTS Writing Key Assessment Criteria" not in pages[0]:
            raise ValueError("Unexpected key assessment criteria document.")
        # The Academic and General Training Task 1 sections share page 2.
        academic, remaining = pages[1].split("General Training Writing Task 1", 1)
        task2_intro = remaining.split("Task 2\n", 1)[1]
        task2_detail, shared = pages[2].split("Task 1 and Task 2", 1)
        common = "Task 1 and Task 2" + shared + "\n\n" + pages[3]
        guidance = {
            "task1": pages[0] + "\n\n" + academic.strip() + "\n\n" + common,
            "task2": pages[0].split("\nTask 1\n", 1)[0] + "\n\nTask 2\n" + task2_intro + "\n\n" + task2_detail + "\n\n" + common,
        }
    return RubricBundle(
        version=RUBRIC_VERSION, source_url=DESCRIPTORS_URL,
        criteria_source_url=CRITERIA_URL,
        attribution="Copyright IELTS Partners: British Council, IDP IELTS, and Cambridge University Press & Assessment. Local personal non-commercial practice use; not licensed for republication.",
        reading_rules=reading_rules, key_criteria=guidance,
        descriptors=sorted(chunks, key=lambda c: (c.test_part, c.criterion, c.band)),
    )


def read_bundle(path: Path) -> RubricBundle:
    return RubricBundle.model_validate_json(path.read_text(encoding="utf-8"))
