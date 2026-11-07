"""Strict contracts for model drafts, application results and writing prompts."""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

TaskType = Literal["task1", "task2"]
Criterion = Literal[
    "task_achievement", "task_response", "coherence_cohesion",
    "lexical_resource", "grammatical_range_accuracy",
]
Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
Band = Annotated[int, Field(ge=0, le=9)]
DISCLAIMER = (
    "AI-estimated score for practice only. "
    "This does not replace an official IELTS test score."
)
SHARED_CRITERIA = (
    "coherence_cohesion", "lexical_resource", "grammatical_range_accuracy",
)


def criteria_for_task(task: TaskType) -> tuple[str, ...]:
    if task not in ("task1", "task2"):
        raise ValueError("Only Academic task1 and task2 are supported.")
    return ("task_achievement" if task == "task1" else "task_response", *SHARED_CRITERIA)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class EvidenceDraft(StrictModel):
    quote: Text


class Evidence(EvidenceDraft):
    start_char: Annotated[int, Field(ge=0)]
    end_char: Annotated[int, Field(gt=0)]

    @model_validator(mode="after")
    def check_span(self) -> Self:
        if self.end_char - self.start_char != len(self.quote):
            raise ValueError("Evidence offsets must span the complete quote.")
        return self


class DescriptorQuote(StrictModel):
    chunk_id: Text
    quote: Text


class CriterionDraft(StrictModel):
    criterion: Criterion
    band: Band
    evidence: Annotated[list[EvidenceDraft], Field(min_length=1)]
    descriptor_refs: Annotated[list[Text], Field(min_length=1)]
    descriptor_quotes: Annotated[list[DescriptorQuote], Field(min_length=1)]
    comment: Text

    @model_validator(mode="after")
    def check_reference_sets(self) -> Self:
        # Ensure no duplicate descriptor_refs
        if len(set(self.descriptor_refs)) != len(self.descriptor_refs):
            raise ValueError("Descriptor references must be unique.")
        if set(self.descriptor_refs) != {q.chunk_id for q in self.descriptor_quotes}:
            raise ValueError("Descriptor quote IDs must match descriptor references.")
        return self


class CriterionAssessment(CriterionDraft):
    evidence: Annotated[list[Evidence], Field(min_length=1)]


class Correction(StrictModel):
    original: Text
    suggestion: Text
    reason: Text
    category: Literal["grammar", "lexis"]

    @model_validator(mode="after")
    def check_change(self) -> Self:
        if self.original == self.suggestion:
            raise ValueError("A correction must change the original text.")
        return self


class CorrectionDraft(Correction):
    context: Text


class CorrectionsDraft(StrictModel):
    corrections: list[CorrectionDraft]


class CorrectionAssessment(Correction):
    start_char: Annotated[int, Field(ge=0)]
    end_char: Annotated[int, Field(gt=0)]

    @model_validator(mode="after")
    def check_span(self) -> Self:
        if self.end_char - self.start_char != len(self.original):
            raise ValueError("Correction offsets must span the complete original text.")
        return self


def check_criteria(criteria: list[CriterionDraft], task: TaskType | None = None) -> None:
    actual = [c.criterion for c in criteria]
    valid = [set(criteria_for_task(t)) for t in ("task1", "task2")]
    if len(actual) != 4 or len(set(actual)) != 4 or set(actual) not in valid:
        raise ValueError("Exactly four distinct criteria for one Task are required.")
    if task is not None and set(actual) != set(criteria_for_task(task)):
        raise ValueError("Criteria do not match the selected Task.")


class AssessmentDraft(StrictModel):
    criteria: Annotated[list[CriterionDraft], Field(min_length=4, max_length=4)]

    @model_validator(mode="after")
    def check_task_criteria(self) -> Self:
        check_criteria(self.criteria)
        return self


class WritingAssessment(StrictModel):
    item_id: Annotated[str, StringConstraints(pattern=r"^WT[12]-\d{3}$")]
    essay_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    task_type: TaskType
    word_count: Annotated[int, Field(ge=0)]
    criteria: Annotated[list[CriterionAssessment], Field(min_length=4, max_length=4)]
    overall_band: Annotated[float, Field(ge=0, le=9, multiple_of=0.5)]
    corrections: list[CorrectionAssessment]
    disclaimer: Literal[DISCLAIMER]

    @model_validator(mode="after")
    def check_task_criteria(self) -> Self:
        check_criteria(self.criteria, self.task_type)
        if not self.item_id.startswith("WT1-" if self.task_type == "task1" else "WT2-"):
            raise ValueError("The item ID does not match the assessment Task.")
        return self


class TaskData(StrictModel):
    columns: Annotated[list[Text], Field(min_length=2)]
    rows: Annotated[list[list[Text]], Field(min_length=1)]

    @model_validator(mode="after")
    def check_table(self) -> Self:
        if len(set(self.columns)) != len(self.columns):
            raise ValueError("Table columns must be unique.")
        if any(len(row) != len(self.columns) for row in self.rows):
            raise ValueError("Table rows must match the column count.")
        return self


class WritingContent(StrictModel):
    prompt: Text
    title: Text | None = None
    assets: dict[Literal["data", "table", "chart"], Text] = Field(default_factory=dict)


class WritingItem(StrictModel):
    item_id: Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]*$")]
    skill: Literal["writing"]
    test_part: TaskType
    question_type: Text
    topic: Text
    target_band: Annotated[float, Field(ge=0, le=9, multiple_of=0.5)]
    source: Literal["self_written", "llm_generated_verified", "open_license"]
    license: Text
    author: Text
    created_at: date
    content: WritingContent
    task_data: dict[Literal["data", "table"], TaskData] | None

    @property
    def prompt_text(self) -> str:
        return self.content.prompt

    @model_validator(mode="after")
    def check_task_data(self) -> Self:
        prefix = "WT1-" if self.test_part == "task1" else "WT2-"
        if not self.item_id.startswith(prefix):
            raise ValueError("The item ID does not match its Task.")
        declared = set(self.content.assets) & {"data", "table"}
        if self.test_part == "task1":
            if not self.task_data or set(self.task_data) != declared:
                raise ValueError("Task 1 requires every declared data and table asset.")
            if self.question_type == "bar_chart_and_table" and declared != {"data", "table"}:
                raise ValueError("A combined chart and table requires both CSV assets.")
        elif self.task_data is not None or declared:
            raise ValueError("Task 2 must not contain Task 1 table data.")
        return self


class Submission(StrictModel):
    item_id: Text
    essay_text: Text
