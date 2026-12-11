"""Data contracts (P1): 13 domain schemas from spec.md, API request models (Contract B),
tool/escalation envelopes and shared response DTOs.

Rules enforced here are structural (types, enums, ranges, cardinality) plus the
semantic constraints listed in tasks.md T02. Rules that depend on the current date
or on other records (e.g. exam_date >= today + 2, quote offsets matching the essay,
override criteria count per skill) belong to business modules, not to this file.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

# ---------------------------------------------------------------------------
# Shared primitives
# ---------------------------------------------------------------------------

def _check_non_blank(value: str) -> str:
    """Reject whitespace-only strings without mutating original characters."""
    if not value.strip():
        raise ValueError("string must contain non-whitespace characters")
    return value


NonEmptyStr = Annotated[str, StringConstraints(min_length=1), AfterValidator(_check_non_blank)]

Skill = Literal["listening", "reading", "writing", "speaking"]
RLSkill = Literal["reading", "listening"]
Difficulty = Literal["low", "mid", "high"]
BankSource = Literal["self_written", "llm_generated_verified", "open_license"]
ScoreSource = Literal["ai_estimated", "teacher_verified"]
Modality = Literal["text", "voice"]

WritingCriterion = Literal[
    "Task Achievement",
    "Task Response",
    "Coherence and Cohesion",
    "Lexical Resource",
    "Grammatical Range and Accuracy",
]
SpeakingCriterion = Literal[
    "Fluency and Coherence",
    "Lexical Resource",
    "Grammatical Range and Accuracy",
    "Pronunciation",
]

# question_type values in the "completion" group (spec.md 2.3.3)
COMPLETION_TYPES: frozenset[str] = frozenset(
    {"sentence_completion", "note_completion", "summary_completion", "table_completion", "short_answer"}
)

_HALF = Decimal("0.5")


def _check_half_step(value: float) -> float:
    """Reject values that are not an exact multiple of 0.5 (checked with Decimal, not float)."""
    if Decimal(str(value)) % _HALF != 0:
        raise ValueError("band must be a multiple of 0.5")
    return value


Band = Annotated[float, Field(ge=0.0, le=9.0), AfterValidator(_check_half_step)]
TargetBand = Annotated[float, Field(ge=4.0, le=9.0), AfterValidator(_check_half_step)]
Rate01 = Annotated[float, Field(ge=0.0, le=1.0)]


class _Model(BaseModel):
    """Base for domain schemas (extra keys ignored, as JSON Schema allows them)."""

    model_config = ConfigDict(extra="ignore")


class _Request(BaseModel):
    """Base for API request bodies: unknown keys are rejected."""

    model_config = ConfigDict(extra="forbid")


def _unique(items: list[Any], name: str) -> None:
    if len(items) != len(set(items)):
        raise ValueError(f"{name} must contain unique items")


# ---------------------------------------------------------------------------
# 1. BankItemMetadata
# ---------------------------------------------------------------------------


class BankItemMetadata(_Model):
    item_id: NonEmptyStr
    bank_partition: Literal["placement", "practice"]
    skill: Skill
    question_type: NonEmptyStr
    topic: NonEmptyStr
    target_band: Band
    difficulty: Difficulty | None = None
    source: BankSource
    license: NonEmptyStr
    author: NonEmptyStr
    created_at: date
    provenance: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _placement_requires_difficulty(self) -> BankItemMetadata:
        if self.bank_partition == "placement" and self.difficulty is None:
            raise ValueError("placement items require difficulty")
        return self


# ---------------------------------------------------------------------------
# 2. PlacementResult
# ---------------------------------------------------------------------------


class PlacementSkillResult(_Model):
    skill: Skill
    assessed: bool
    band_estimate: Band | None
    band_range: Annotated[list[Band], Field(min_length=2, max_length=2)]
    confidence: Literal["low", "medium", "high"]
    evidence: NonEmptyStr

    @model_validator(mode="after")
    def _validate_range_and_assessed(self) -> PlacementSkillResult:
        if self.band_range[0] > self.band_range[1]:
            raise ValueError("band_range lower bound must not exceed upper bound")
        if not self.assessed and self.band_estimate is not None:
            raise ValueError("unassessed skill must have band_estimate = null")
        if self.assessed and self.band_estimate is None:
            raise ValueError("assessed skill requires non-null band_estimate")
        return self


class PlacementResult(_Model):
    session_id: NonEmptyStr
    skills: Annotated[list[PlacementSkillResult], Field(min_length=4, max_length=4)]
    overall_estimate: Band | None
    items_answered: Annotated[int, Field(ge=0, le=30)]
    path: list[Annotated[str, StringConstraints(pattern=r"^((reading|listening):)?(low|mid|high)$")]]
    recommended_focus: Annotated[list[Skill], Field(min_length=1, max_length=3)]
    disclaimer: NonEmptyStr

    @model_validator(mode="after")
    def _unique_skills_and_focus(self) -> PlacementResult:
        _unique([sk.skill for sk in self.skills], "skills")
        _unique(self.recommended_focus, "recommended_focus")
        if any(not sk.assessed for sk in self.skills) and self.overall_estimate is not None:
            raise ValueError("overall_estimate must be null when any skill is unassessed")
        return self


# ---------------------------------------------------------------------------
# 3. WritingAssessment
# ---------------------------------------------------------------------------


class WritingEvidence(_Model):
    quote: NonEmptyStr
    start_char: Annotated[int, Field(ge=0)]
    end_char: Annotated[int, Field(ge=1)]

    @model_validator(mode="after")
    def _valid_span(self) -> WritingEvidence:
        if self.start_char >= self.end_char:
            raise ValueError("start_char must be strictly less than end_char")
        return self


class WritingCriterionResult(_Model):
    criterion: WritingCriterion
    band: Band
    evidence: Annotated[list[WritingEvidence], Field(min_length=1)]
    descriptor_refs: Annotated[list[NonEmptyStr], Field(min_length=1)]
    comment: NonEmptyStr


class WritingCorrection(_Model):
    original: NonEmptyStr
    suggestion: NonEmptyStr
    reason: NonEmptyStr
    category: Literal["grammar", "lexis", "cohesion", "task"]
    note_ref: str | None = None


WritingFlag = Literal["under_length", "off_topic", "possible_plagiarism", "injection_detected"]

_TASK_CRITERIA: dict[str, set[str]] = {
    "task1": {"Task Achievement", "Coherence and Cohesion", "Lexical Resource", "Grammatical Range and Accuracy"},
    "task2": {"Task Response", "Coherence and Cohesion", "Lexical Resource", "Grammatical Range and Accuracy"},
}


class WritingAssessment(_Model):
    attempt_id: NonEmptyStr
    item_id: NonEmptyStr
    task_type: Literal["task1", "task2"]
    word_count: Annotated[int, Field(ge=1)]
    criteria: Annotated[list[WritingCriterionResult], Field(min_length=4, max_length=4)]
    overall_band: Band
    corrections: list[WritingCorrection]
    flags: list[WritingFlag]
    disclaimer: NonEmptyStr

    @model_validator(mode="after")
    def _criteria_match_task_type(self) -> WritingAssessment:
        names = [c.criterion for c in self.criteria]
        _unique(names, "criteria")
        if set(names) != _TASK_CRITERIA[self.task_type]:
            raise ValueError(f"criteria do not match the 4 criteria of {self.task_type}")
        _unique(self.flags, "flags")
        return self


class WritingEvidenceLLM(_Model):
    """Verbatim quote emitted by the LLM; character offsets are computed deterministically."""

    quote: NonEmptyStr
    sentence_id: Annotated[int, Field(ge=1)] | None = None


class WritingCriterionLLM(_Model):
    criterion: WritingCriterion
    band: Band
    evidence: Annotated[list[WritingEvidenceLLM], Field(min_length=1)]
    descriptor_refs: Annotated[list[NonEmptyStr], Field(min_length=1)]
    comment: NonEmptyStr


class WritingLLMOutput(_Model):
    """Internal LLM output schema for Writing grading (shared by UC-02, UC-07, and T06 smoke)."""

    criteria: Annotated[list[WritingCriterionLLM], Field(min_length=4, max_length=4)]
    corrections: list[WritingCorrection]
    off_topic: bool
    injection_detected: bool

    @model_validator(mode="after")
    def _unique_criteria_set(self) -> WritingLLMOutput:
        names = [c.criterion for c in self.criteria]
        _unique(names, "criteria")
        if set(names) not in (_TASK_CRITERIA["task1"], _TASK_CRITERIA["task2"]):
            raise ValueError("criteria must match either task1 or task2 criteria set")
        return self


# ---------------------------------------------------------------------------
# 4. SpeakingSessionState
# ---------------------------------------------------------------------------


class TranscriptTurn(_Model):
    turn_index: Annotated[int, Field(ge=0)]
    part: Literal["part1", "part2", "part3"]
    speaker: Literal["examiner", "candidate"]
    turn_type: Literal["substantive", "procedural"]
    text: str


class SpeakingSessionState(_Model):
    session_id: NonEmptyStr
    topic_id: NonEmptyStr
    modality: Modality
    part: Literal["part1", "part2", "part3", "completed", "abandoned"]
    examiner_turn_count: Annotated[int, Field(ge=0, le=18)]
    elapsed_seconds: Annotated[int, Field(ge=0)]
    asked_questions: list[str]
    candidate_points: list[str]
    transcript: list[TranscriptTurn]


# ---------------------------------------------------------------------------
# 5. SpeakingAssessment
# ---------------------------------------------------------------------------


class SpeakingEvidence(_Model):
    turn_index: Annotated[int, Field(ge=0)]
    quote: NonEmptyStr


class SpeakingCriterionResult(_Model):
    criterion: SpeakingCriterion
    status: Literal["assessed", "not_assessed"]
    band: Band | None
    evidence: list[SpeakingEvidence]
    descriptor_refs: list[str]
    comment: NonEmptyStr

    @model_validator(mode="after")
    def _band_matches_status(self) -> SpeakingCriterionResult:
        if self.status == "not_assessed" and self.band is not None:
            raise ValueError("not_assessed criterion must have band = null")
        if self.status == "assessed" and self.band is None:
            raise ValueError("assessed criterion requires non-null band")
        return self


class SpeakingCorrection(_Model):
    original: NonEmptyStr
    suggestion: NonEmptyStr
    reason: NonEmptyStr
    category: Literal["fluency", "lexis", "grammar", "pronunciation"]
    note_ref: str | None = None


class SpeakingAssessment(_Model):
    attempt_id: NonEmptyStr
    session_id: NonEmptyStr
    modality: Modality
    criteria: Annotated[list[SpeakingCriterionResult], Field(min_length=4, max_length=4)]
    overall_band: Band
    corrections: list[SpeakingCorrection]
    flags: list[Literal["off_topic", "short_responses", "injection_detected"]]
    modality_limitation_note: NonEmptyStr
    disclaimer: NonEmptyStr

    @model_validator(mode="after")
    def _unique_criteria_and_flags(self) -> SpeakingAssessment:
        _unique([c.criterion for c in self.criteria], "criteria")
        _unique(self.flags, "flags")
        if self.modality == "text":
            for c in self.criteria:
                if c.criterion == "Pronunciation" and (c.status != "not_assessed" or c.band is not None):
                    raise ValueError("text modality requires Pronunciation to be not_assessed with band = null")
        return self


# ---------------------------------------------------------------------------
# 6. GeneratedPracticeSet
# ---------------------------------------------------------------------------


class GeneratedQuestion(_Model):
    question_number: Annotated[int, Field(ge=1)]
    question_type: NonEmptyStr
    instruction: NonEmptyStr
    prompt: NonEmptyStr
    options: list[NonEmptyStr] | None = None
    word_limit: Annotated[int, Field(ge=1)] | None = None
    allow_number: bool | None = None

    @model_validator(mode="after")
    def _completion_rules(self) -> GeneratedQuestion:
        if self.question_type == "multiple_choice_multi":
            raise ValueError("multiple_choice_multi is not allowed in generated practice sets")
        if self.question_type in COMPLETION_TYPES:
            if self.word_limit is None:
                raise ValueError("completion questions require word_limit >= 1")
            if self.allow_number is None:
                self.allow_number = False
        return self


class GeneratedContent(_Model):
    title: NonEmptyStr
    text: NonEmptyStr
    word_count: Annotated[int, Field(ge=400, le=900)]
    audio_path: NonEmptyStr | None
    questions: Annotated[list[GeneratedQuestion], Field(min_length=8, max_length=13)]


class AnswerKeyEntry(_Model):
    question_number: Annotated[int, Field(ge=1)]
    accepted_answers: Annotated[list[NonEmptyStr], Field(min_length=1)]
    evidence_span: str | None
    explanation: str | None = None


class ValidationReport(_Model):
    regeneration_attempts: Annotated[int, Field(ge=0, le=2)]
    layer1_rule_passed: Literal[True]
    layer2_solver_agreement_rate: Annotated[float, Field(ge=0.8, le=1.0)]
    discarded_items_count: Annotated[int, Field(ge=0)]


class Provenance(_Model):
    model_id: NonEmptyStr
    prompt_version: NonEmptyStr
    max_similarity_score: Annotated[float, Field(ge=0.0, le=0.9)]
    validation_report: ValidationReport


class GeneratedPracticeSet(_Model):
    item_id: NonEmptyStr
    bank_partition: Literal["practice"]
    skill: RLSkill
    question_type: Literal["single_passage", "single_part"]
    topic: NonEmptyStr
    target_band: TargetBand
    source: Literal["llm_generated_verified"]
    license: NonEmptyStr
    author: NonEmptyStr
    created_at: date
    content: GeneratedContent
    answer_key: Annotated[list[AnswerKeyEntry], Field(min_length=8, max_length=13)]
    provenance: Provenance

    @model_validator(mode="after")
    def _skill_rules(self) -> GeneratedPracticeSet:
        c = self.content
        n = len(c.questions)
        if self.skill == "reading":
            if self.question_type != "single_passage":
                raise ValueError("reading requires question_type single_passage")
            if not 600 <= c.word_count <= 900:
                raise ValueError("reading word_count must be 600-900")
            if len({q.question_type for q in c.questions}) < 3:
                raise ValueError("reading requires >= 3 distinct question types")
            if c.audio_path is not None:
                raise ValueError("reading must have audio_path = null")
        else:
            if self.question_type != "single_part":
                raise ValueError("listening requires question_type single_part")
            if not 400 <= c.word_count <= 700:
                raise ValueError("listening word_count must be 400-700")
            if not 8 <= n <= 10:
                raise ValueError("listening requires 8-10 questions")
            if c.audio_path is None:
                raise ValueError("listening requires a non-null audio_path")
        q_nums = [q.question_number for q in c.questions]
        k_nums = [k.question_number for k in self.answer_key]
        _unique(q_nums, "content.questions.question_number")
        _unique(k_nums, "answer_key.question_number")
        if set(q_nums) != set(k_nums):
            raise ValueError("content.questions and answer_key must have matching question_number sets")
        return self


# ---------------------------------------------------------------------------
# 7. ReadingListeningAttempt
# ---------------------------------------------------------------------------


class QuestionResult(_Model):
    question_number: Annotated[int, Field(ge=1)]
    question_type: NonEmptyStr
    learner_answer: str | None
    is_correct: bool
    accepted_answers: list[str]
    evidence_span: str | None
    explanation: str | None = None


class ReadingListeningAttempt(_Model):
    attempt_id: NonEmptyStr
    item_id: NonEmptyStr
    skill: RLSkill
    question_type: Literal["single_passage", "single_part", "full_test"]
    total_questions: Annotated[int, Field(ge=1)]
    correct_count: Annotated[int, Field(ge=0)]
    accuracy_pct: Annotated[float, Field(ge=0.0, le=100.0)]
    band: Band | None
    question_results: Annotated[list[QuestionResult], Field(min_length=1)]
    disclaimer: str | None

    @model_validator(mode="after")
    def _band_by_type(self) -> ReadingListeningAttempt:
        if self.correct_count > self.total_questions:
            raise ValueError("correct_count cannot exceed total_questions")
        if len(self.question_results) != self.total_questions:
            raise ValueError("question_results length must match total_questions")
        _unique([r.question_number for r in self.question_results], "question_results.question_number")
        if self.question_type == "full_test":
            if self.band is None or self.disclaimer is None:
                raise ValueError("full_test requires band and disclaimer")
        elif self.band is not None:
            raise ValueError("single items must have band = null")
        return self


# ---------------------------------------------------------------------------
# 8. LearnerWeaknessItem
# ---------------------------------------------------------------------------


class WeaknessEvidence(_Model):
    attempt_id: NonEmptyStr
    quote: NonEmptyStr
    recorded_at: datetime


class LearnerWeaknessItem(_Model):
    weakness_id: NonEmptyStr
    learner_id: NonEmptyStr
    skill: Skill
    weakness: NonEmptyStr
    evidence_list: Annotated[list[WeaknessEvidence], Field(min_length=1)]
    first_seen: datetime
    last_seen: datetime
    count: Annotated[int, Field(ge=1)]
    status: Literal["active", "improving", "resolved"]


# ---------------------------------------------------------------------------
# 9. StudyPlan
# ---------------------------------------------------------------------------


class PlanActivity(_Model):
    activity_id: NonEmptyStr
    skill: Skill
    title: NonEmptyStr
    duration_hours: Annotated[float, Field(gt=0)]
    targeted_weakness_id: str | None
    completed: bool


class PlanWeek(_Model):
    week_number: Annotated[int, Field(ge=1, le=4)]
    start_date: date
    end_date: date
    activities: Annotated[list[PlanActivity], Field(min_length=1)]

    @model_validator(mode="after")
    def _valid_week_dates(self) -> PlanWeek:
        if self.start_date > self.end_date:
            raise ValueError("week start_date must not exceed end_date")
        return self


class StudyPlan(_Model):
    plan_id: NonEmptyStr
    learner_id: NonEmptyStr
    target_band: TargetBand
    exam_date: date
    weekly_hours_limit: Annotated[float, Field(gt=0, le=168)]
    approval_status: Literal["pending_approval", "approved", "rejected", "superseded"]
    rejection_reason: str | None = None
    feasibility_warning: str | None = None
    priority_weakness_ids: Annotated[list[str], Field(max_length=3)]
    weeks: Annotated[list[PlanWeek], Field(min_length=1, max_length=4)]

    @model_validator(mode="after")
    def _unique_plan_ids(self) -> StudyPlan:
        _unique([w.week_number for w in self.weeks], "weeks.week_number")
        _unique([a.activity_id for w in self.weeks for a in w.activities], "activities.activity_id")
        _unique(self.priority_weakness_ids, "priority_weakness_ids")
        return self


# ---------------------------------------------------------------------------
# 10. CouncilAssessment
# ---------------------------------------------------------------------------


class ArbitrationMetrics(_Model):
    overall_delta: Annotated[float, Field(ge=0.0)]
    max_criterion_delta: Annotated[float, Field(ge=0.0)]
    moderator_invoked: bool


class ModeratorDecision(_Model):
    cited_examiner: Literal["examiner_a", "examiner_b", "both"]
    cited_quotes: Annotated[list[NonEmptyStr], Field(min_length=1)]
    rationale: NonEmptyStr
    out_of_range_justification: str | None = None


class FinalCriterion(_Model):
    criterion: WritingCriterion
    band: Band


class CouncilAssessment(_Model):
    attempt_id: NonEmptyStr
    item_id: NonEmptyStr
    examiner_a: WritingAssessment | None
    examiner_b: WritingAssessment | None
    arbitration_metrics: ArbitrationMetrics | None
    resolution_status: Literal["consensus", "moderated", "escalated_to_teacher"]
    moderator_decision: ModeratorDecision | None
    escalation_reason: str | None
    final_criteria: Annotated[list[FinalCriterion], Field(min_length=4, max_length=4)] | None
    final_band: Band | None
    disclaimer: NonEmptyStr

    @model_validator(mode="after")
    def _validate_final_criteria(self) -> CouncilAssessment:
        if self.final_criteria is not None:
            names = [c.criterion for c in self.final_criteria]
            _unique(names, "final_criteria")
            name_set = set(names)
            if name_set not in (_TASK_CRITERIA["task1"], _TASK_CRITERIA["task2"]):
                raise ValueError("final_criteria must match either task1 or task2 criteria set")
            for examiner in (self.examiner_a, self.examiner_b):
                if examiner is not None and name_set != _TASK_CRITERIA[examiner.task_type]:
                    raise ValueError(f"final_criteria must match examiner task_type {examiner.task_type}")
        return self


# ---------------------------------------------------------------------------
# 11. WeeklyProgressReport
# ---------------------------------------------------------------------------


class SummaryStats(_Model):
    total_attempts: Annotated[int, Field(ge=0)]
    plan_completion_rate: Rate01 | None


class RecordedScore(_Model):
    attempt_id: NonEmptyStr
    skill: Skill
    band: Band
    score_source: ScoreSource
    recorded_at: datetime


class WeeklyProgressReport(_Model):
    report_id: NonEmptyStr
    learner_id: NonEmptyStr
    class_id: NonEmptyStr
    period_start: date
    period_end: date
    publication_status: Literal["preview", "awaiting_teacher_review", "published"]
    pending_attempt_ids: list[NonEmptyStr]
    summary_stats: SummaryStats
    recorded_scores: list[RecordedScore]
    top_weaknesses: list[str]
    next_week_recommendations: list[str]
    disclaimer: NonEmptyStr

    @model_validator(mode="after")
    def _valid_period(self) -> WeeklyProgressReport:
        if self.period_start > self.period_end:
            raise ValueError("period_start must not exceed period_end")
        return self


# ---------------------------------------------------------------------------
# 12. ClassWeeklyReport
# ---------------------------------------------------------------------------

AvgBand = Annotated[float, Field(ge=0.0, le=9.0)]  # averages: no 0.5 step


class SkillBandAverages(_Model):
    listening: AvgBand | None
    reading: AvgBand | None
    writing: AvgBand | None
    speaking: AvgBand | None


class LearnerSummary(_Model):
    learner_id: NonEmptyStr
    total_attempts: Annotated[int, Field(ge=0)]
    pending_count: Annotated[int, Field(ge=0)]
    plan_completion_rate: Rate01 | None


class ClassWeeklyReport(_Model):
    report_id: NonEmptyStr
    class_id: NonEmptyStr
    period_start: date
    period_end: date
    total_learners: Annotated[int, Field(ge=0)]
    active_learners: Annotated[int, Field(ge=0)]
    pending_reviews_count: Annotated[int, Field(ge=0)]
    avg_plan_completion_rate: Rate01 | None
    skill_band_averages: SkillBandAverages
    common_weaknesses: Annotated[list[str], Field(max_length=5)]
    learner_summaries: list[LearnerSummary]
    disclaimer: NonEmptyStr

    @model_validator(mode="after")
    def _valid_class_report(self) -> ClassWeeklyReport:
        if self.period_start > self.period_end:
            raise ValueError("period_start must not exceed period_end")
        if self.active_learners > self.total_learners:
            raise ValueError("active_learners cannot exceed total_learners")
        return self


# ---------------------------------------------------------------------------
# 13. AuditLogEntry
# ---------------------------------------------------------------------------


class AuditLogEntry(_Model):
    log_id: NonEmptyStr
    timestamp: datetime
    actor_id: NonEmptyStr
    actor_role: Literal["learner", "teacher", "system"]
    action: Literal["view_submission", "approve_score", "override_score", "reject_score", "access_denied"]
    target_id: NonEmptyStr
    old_value: dict[str, Any] | None
    new_value: dict[str, Any] | None
    reason: str | None = None


# ---------------------------------------------------------------------------
# Tool / escalation envelopes and API errors (tasks.md Contract A, C)
# ---------------------------------------------------------------------------

ToolStatus = Literal["SUCCESS", "NOT_FOUND", "INVALID_INPUT", "ACCESS_DENIED", "ERROR"]


class ToolResult(_Model):
    status: ToolStatus
    data: Any = None
    error_code: str | None = None
    message_vi: str | None = None


class EscalationPayload(_Model):
    current_state: dict[str, Any]
    attempts_and_diagnostics: dict[str, Any]
    available_actions: list[Literal["approve", "override", "reject"]]

    @model_validator(mode="after")
    def _approve_requires_band(self) -> EscalationPayload:
        if "approve" in self.available_actions and self.current_state.get("overall_band") is None:
            raise ValueError("approve is unavailable when overall_band is None")
        return self


ErrorCode = Literal[
    "INVALID_INPUT",
    "TOPIC_REJECTED",
    "UNAUTHENTICATED",
    "ACCESS_DENIED",
    "INVALID_MEDIA_PATH",
    "NOT_FOUND",
    "CONFLICT",
    "SCORING_FAILED",
    "GENERATION_FAILED",
    "TTS_UNAVAILABLE",
]


class ApiErrorResponse(_Model):
    error_code: ErrorCode
    message_vi: NonEmptyStr
    details: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# API request models (tasks.md Contract B)
# ---------------------------------------------------------------------------

Confirmed = Literal[True]


class SelectAccountRequest(_Request):
    user_id: NonEmptyStr


class GoalsRequest(_Request):
    # exam_date >= today_vn + 2 days is checked in the service layer (date-dependent)
    target_band: TargetBand
    exam_date: date
    weekly_hours_limit: Annotated[float, Field(gt=0, le=168)]


class SubmitStepRequest(_Request):
    confirmed: Confirmed
    answers: dict[str, str] | None = None
    essay_text: str | None = None
    speaking_answer: str | None = None
    finish_speaking: bool | None = None


class ConfirmRequest(_Request):
    """Body for skip-skill, cancel, speaking abandon and weakness delete."""

    confirmed: Confirmed


class GenerateItemRequest(_Request):
    skill: RLSkill
    topic: Annotated[NonEmptyStr, Field(max_length=200)]
    target_band: TargetBand


class DraftAttemptRequest(_Request):
    item_id: NonEmptyStr
    elapsed_seconds: Annotated[int, Field(ge=0)]
    answers: dict[str, str] | None = None
    essay_text: str | None = None


class SubmitAttemptRequest(_Request):
    item_id: NonEmptyStr
    confirmed: Confirmed
    elapsed_seconds: Annotated[int, Field(ge=0)]
    activity_id: str | None = None
    answers: dict[str, str] | None = None
    essay_text: str | None = None
    grading_mode: Literal["standard", "council"] = "standard"


class StartSpeakingRequest(_Request):
    topic_id: str | None = None
    activity_id: str | None = None


class SpeakingTurnRequest(_Request):
    message: Annotated[str, Field(max_length=4000)]
    elapsed_seconds: Annotated[int, Field(ge=0)]
    start_part2_early: bool = False


class WeaknessPatchRequest(_Request):
    weakness: Annotated[str, StringConstraints(min_length=1, max_length=200), AfterValidator(_check_non_blank)]


class PlanDecisionRequest(_Request):
    decision: Literal["approve", "reject"]
    confirmed: Confirmed
    rejection_reason: str | None = None


class ActivityToggleRequest(_Request):
    completed: bool


class TeacherReviewRequest(_Request):
    # Criteria count per skill (4 Writing / 3 Speaking) is checked in UC-10 (needs the attempt).
    decision: Literal["approve", "override", "reject"]
    confirmed: Confirmed
    reason: str | None = None
    criteria_overrides: dict[str, Band] | None = None

    @model_validator(mode="after")
    def _reason_and_overrides(self) -> TeacherReviewRequest:
        if self.decision in ("override", "reject") and not (self.reason and self.reason.strip()):
            raise ValueError("reason is required for override and reject")
        if self.decision == "override" and not self.criteria_overrides:
            raise ValueError("criteria_overrides is required for override")
        return self


class ChatRequest(_Request):
    message: NonEmptyStr


# ---------------------------------------------------------------------------
# Shared response DTOs
# ---------------------------------------------------------------------------

UcType = Literal["uc01", "uc02", "uc03", "uc04", "uc07"]
AttemptStatus = Literal["draft", "submitted", "pending_review", "scored", "rejected", "failed"]


class AttemptSummary(_Model):
    """List view: never carries the learner's submission text."""

    attempt_id: NonEmptyStr
    learner_id: NonEmptyStr
    uc_type: UcType
    skill: Skill
    item_id: NonEmptyStr
    question_type: str | None = None
    status: AttemptStatus
    score_source: ScoreSource | None = None
    overall_band: Band | None = None
    submitted_at: datetime | None = None


class AttemptDetail(AttemptSummary):
    # assessment stays a plain dict so band fields can be removed for pending_review
    submission: dict[str, Any] | None = None
    assessment: dict[str, Any] | None = None
    flags: list[str] = Field(default_factory=list)
    pending_reasons: list[str] = Field(default_factory=list)
    escalation_payload: EscalationPayload | None = None
    review_decision: Literal["approve", "override", "reject"] | None = None
    review_reason: str | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    elapsed_seconds: Annotated[int, Field(ge=0)] = 0
    scored_at: datetime | None = None


class RunStep(_Model):
    step: NonEmptyStr
    status: NonEmptyStr
    latency_ms: Annotated[int, Field(ge=0)] | None = None
    error_detail: str | None = None


class RunStatusResponse(_Model):
    run_id: NonEmptyStr
    uc_type: NonEmptyStr
    status: NonEmptyStr
    steps: list[RunStep]
    termination_reason: str | None = None


class SystemMetricsResponse(_Model):
    tokens_by_uc: dict[str, int]
    tool_failure_rate: Rate01
    avg_iterations_per_task: Annotated[float, Field(ge=0)]
    avg_latency_ms_by_uc: dict[str, float]
    anomalous_termination_rate: Rate01


class ReviewQueueResponse(_Model):
    pending_count: Annotated[int, Field(ge=0)]
    items: list[AttemptSummary]


class BankItemSummary(_Model):
    """Catalogue view: metadata only, no content, answer_key or script."""

    item_id: NonEmptyStr
    bank_partition: Literal["placement", "practice"]
    skill: Skill
    question_type: NonEmptyStr
    topic: NonEmptyStr
    target_band: Band
    difficulty: Difficulty | None = None
    recommended_minutes: Annotated[int, Field(gt=0)] | None = None


class BankItemDetail(BankItemSummary):
    """Item for solving: content with answer_key removed (and Listening script hidden pre-submit)."""

    content: dict[str, Any]
