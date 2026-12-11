/**
 * Lightweight REST API client and TypeScript contracts for IELTS Learning Agent (P1 - T18).
 * Matches backend/app.py (T17) and backend/schemas.py (T02) Contracts A & B.
 */

export const DISCLAIMER_AI =
  "Điểm ước lượng do AI chấm, chỉ dùng để luyện tập, không thay thế điểm thi chính thức";

export const DISCLAIMER_TEACHER = "Điểm đã được giáo viên duyệt";

// ---------------------------------------------------------------------------
// Core Primitives & Contract A Error Model
// ---------------------------------------------------------------------------

export type Skill = "listening" | "reading" | "writing" | "speaking";
export type RLSkill = "reading" | "listening";
export type Difficulty = "low" | "mid" | "high";
export type ScoreSource = "ai_estimated" | "teacher_verified";
export type UcType = "uc01" | "uc02" | "uc03" | "uc04" | "uc07";
export type AttemptStatus =
  | "draft"
  | "submitted"
  | "pending_review"
  | "scored"
  | "rejected"
  | "failed";

export type ApiErrorCode =
  | "INVALID_INPUT"
  | "TOPIC_REJECTED"
  | "UNAUTHENTICATED"
  | "ACCESS_DENIED"
  | "INVALID_MEDIA_PATH"
  | "NOT_FOUND"
  | "CONFLICT"
  | "SCORING_FAILED"
  | "GENERATION_FAILED"
  | "TTS_UNAVAILABLE";

export interface ApiErrorPayload {
  error_code: ApiErrorCode;
  message_vi: string;
  details: Record<string, unknown>;
}

export class ApiError extends Error {
  readonly status: number;
  readonly error_code: ApiErrorCode;
  readonly message_vi: string;
  readonly details: Record<string, unknown>;

  constructor(
    status: number,
    errorCode: ApiErrorCode,
    messageVi: string,
    details: Record<string, unknown> = {},
  ) {
    super(messageVi);
    this.name = "ApiError";
    this.status = status;
    this.error_code = errorCode;
    this.message_vi = messageVi;
    this.details = details;
  }
}

// ---------------------------------------------------------------------------
// Domain & Endpoint DTOs (Contract B)
// ---------------------------------------------------------------------------

export interface DemoAccount {
  user_id: string;
  display_name: string;
  role: "learner" | "teacher";
  class_id: string | null;
  allowed_class_ids: string[];
  last_login_at: string | null;
}

export interface ProfileGoals {
  user_id: string;
  target_band: number | null;
  exam_date: string | null;
  weekly_hours_limit: number | null;
}

export interface BankItemSummary {
  item_id: string;
  bank_partition: "placement" | "practice";
  skill: Skill;
  question_type: string;
  topic: string;
  target_band: number;
  difficulty: Difficulty | null;
  recommended_minutes: number | null;
}

export interface DataTableAsset {
  label?: string;
  path?: string;
  headers?: string[];
  rows?: string[][];
  csv_text?: string;
  markdown?: string;
}

export interface BankItemDetail extends BankItemSummary {
  content: Record<string, unknown>;
}

export interface WritingEvidence {
  quote: string;
  start_char: number;
  end_char: number;
}

export interface WritingCriterionResult {
  criterion:
    | "Task Achievement"
    | "Task Response"
    | "Coherence and Cohesion"
    | "Lexical Resource"
    | "Grammatical Range and Accuracy";
  band: number;
  evidence: WritingEvidence[];
  descriptor_refs: string[];
  comment: string;
}

export interface WritingCorrection {
  original: string;
  suggestion: string;
  reason: string;
  category: "grammar" | "lexis" | "cohesion" | "task";
  note_ref?: string | null;
}

export interface WritingAssessment {
  attempt_id: string;
  item_id: string;
  task_type: "task1" | "task2";
  word_count: number;
  criteria: WritingCriterionResult[];
  overall_band: number;
  corrections: WritingCorrection[];
  flags: Array<"under_length" | "off_topic" | "possible_plagiarism" | "injection_detected">;
  disclaimer: string;
}

export interface ArbitrationMetrics {
  overall_delta: number;
  max_criterion_delta: number;
  moderator_invoked: boolean;
}

export interface ModeratorDecision {
  cited_examiner: "examiner_a" | "examiner_b" | "both";
  cited_quotes: string[];
  rationale: string;
  out_of_range_justification?: string | null;
}

export interface FinalCriterion {
  criterion: WritingCriterionResult["criterion"];
  band: number;
}

export interface CouncilAssessment {
  attempt_id: string;
  item_id: string;
  examiner_a: WritingAssessment | null;
  examiner_b: WritingAssessment | null;
  arbitration_metrics: ArbitrationMetrics | null;
  resolution_status: "consensus" | "moderated" | "escalated_to_teacher";
  moderator_decision: ModeratorDecision | null;
  escalation_reason: string | null;
  final_criteria: FinalCriterion[] | null;
  final_band: number | null;
  disclaimer: string;
}

export interface EscalationPayload {
  current_state: Record<string, unknown>;
  attempts_and_diagnostics: Record<string, unknown>;
  available_actions: Array<"approve" | "override" | "reject">;
}

export interface AttemptSummary {
  attempt_id: string;
  learner_id: string;
  uc_type: UcType;
  skill: Skill;
  item_id: string;
  question_type: string | null;
  status: AttemptStatus;
  score_source: ScoreSource | null;
  overall_band: number | null;
  submitted_at: string | null;
}

export const ATTEMPT_STATUS_LABELS: Record<AttemptSummary["status"], string> = {
  draft: "Bản nháp",
  submitted: "Đã nộp, đang chấm",
  pending_review: "Chờ giáo viên duyệt",
  scored: "Đã chấm",
  rejected: "Bị từ chối",
  failed: "Chấm lỗi",
};

export interface AttemptDetail extends AttemptSummary {
  submission: Record<string, unknown> | null;
  assessment: Record<string, unknown> | null;
  flags: string[];
  pending_reasons: string[];
  escalation_payload: EscalationPayload | null;
  review_decision: "approve" | "override" | "reject" | null;
  review_reason: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  elapsed_seconds: number;
  scored_at: string | null;
}

export interface PlacementSkillResult {
  skill: Skill;
  assessed: boolean;
  band_estimate: number | null;
  band_range: [number, number];
  confidence: "low" | "medium" | "high";
  evidence: string;
}

export interface PlacementResult {
  session_id: string;
  skills: PlacementSkillResult[];
  overall_estimate: number | null;
  items_answered: number;
  path: string[];
  recommended_focus: Skill[];
  disclaimer: string;
}

export interface PlacementSpeakingState {
  item_id: string;
  total_questions: number;
  current_question_index: number;
  current_question: string | null;
  valid_answers_count: number;
  skipped_questions_count: number;
  invalid_attempts_for_current_question: number;
  can_finish_early: boolean;
  warning_vi: string | null;
  answers: Array<Record<string, unknown>>;
}

export interface PlacementSessionDTO {
  session_id: string;
  status: "in_progress" | "completed" | "cancelled";
  current_phase: "reading" | "listening" | "writing" | "speaking" | "completed" | "cancelled";
  current_item: BankItemDetail | null;
  speaking_state: PlacementSpeakingState | null;
  result: PlacementResult | null;
}

export interface TranscriptTurn {
  turn_index: number;
  part: "part1" | "part2" | "part3";
  speaker: "examiner" | "candidate";
  turn_type: "substantive" | "procedural";
  text: string;
}

export interface SpeakingSessionDTO {
  session_id: string;
  topic_id: string;
  modality: "text" | "voice";
  part: "part1" | "part2" | "part3" | "completed" | "abandoned";
  examiner_turn_count: number;
  elapsed_seconds: number;
  asked_questions: string[];
  candidate_points: string[];
  transcript: TranscriptTurn[];
  prep_seconds_remaining: number | null;
  cue_card: Record<string, unknown> | null;
  attempt_id: string | null;
  attempt_status: string | null;
  assessment: Record<string, unknown> | null;
}

export interface QuestionResult {
  question_number: number;
  question_type: string;
  learner_answer: string | null;
  is_correct: boolean;
  accepted_answers: string[];
  evidence_span: string | null;
  explanation?: string | null;
}

export interface ReadingListeningAttempt {
  attempt_id: string;
  item_id: string;
  skill: RLSkill;
  question_type: "single_passage" | "single_part" | "full_test";
  total_questions: number;
  correct_count: number;
  accuracy_pct: number;
  band: number | null;
  question_results: QuestionResult[];
  disclaimer: string | null;
}

export interface WeaknessEvidence {
  attempt_id: string;
  quote: string;
  recorded_at: string;
}

export interface LearnerWeaknessItem {
  weakness_id: string;
  learner_id: string;
  skill: Skill;
  weakness: string;
  evidence_list: WeaknessEvidence[];
  first_seen: string;
  last_seen: string;
  count: number;
  status: "active" | "improving" | "resolved";
}

export interface PlanActivity {
  activity_id: string;
  skill: Skill;
  title: string;
  duration_hours: number;
  targeted_weakness_id: string | null;
  completed: boolean;
}

export interface PlanWeek {
  week_number: number;
  start_date: string;
  end_date: string;
  activities: PlanActivity[];
}

export interface StudyPlan {
  plan_id: string;
  learner_id: string;
  target_band: number;
  exam_date: string;
  weekly_hours_limit: number;
  approval_status: "pending_approval" | "approved" | "rejected" | "superseded";
  rejection_reason: string | null;
  feasibility_warning: string | null;
  priority_weakness_ids: string[];
  weeks: PlanWeek[];
}

export interface WeeklyProgressReport {
  report_id: string;
  learner_id: string;
  class_id: string;
  period_start: string;
  period_end: string;
  publication_status: "preview" | "awaiting_teacher_review" | "published";
  pending_attempt_ids: string[];
  summary_stats: {
    total_attempts: number;
    plan_completion_rate: number | null;
  };
  recorded_scores: Array<{
    attempt_id: string;
    skill: Skill;
    band: number;
    score_source: ScoreSource;
    recorded_at: string;
  }>;
  top_weaknesses: string[];
  next_week_recommendations: string[];
  disclaimer: string;
}

export interface ClassWeeklyReport {
  report_id: string;
  class_id: string;
  period_start: string;
  period_end: string;
  total_learners: number;
  active_learners: number;
  pending_reviews_count: number;
  avg_plan_completion_rate: number | null;
  skill_band_averages: Record<Skill, number | null>;
  common_weaknesses: string[];
  learner_summaries: Array<{
    learner_id: string;
    total_attempts: number;
    pending_count: number;
    plan_completion_rate: number | null;
  }>;
  disclaimer: string;
}

export interface ReviewQueueResponse {
  pending_count: number;
  items: AttemptSummary[];
}

export interface RunStep {
  step: string;
  status: string;
  latency_ms: number | null;
  error_detail: string | null;
}

export interface RunStatusResponse {
  run_id: string;
  uc_type: string;
  status: string;
  steps: RunStep[];
  termination_reason: string | null;
}

export interface SystemMetricsResponse {
  tokens_by_uc: Record<string, number>;
  tool_failure_rate: number;
  avg_iterations_per_task: number;
  avg_latency_ms_by_uc: Record<string, number>;
  anomalous_termination_rate: number;
}

export interface AssistantChatResponse {
  reply_vi?: string;
  reply?: string;
  run_id?: string;
  tool_calls?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

// ---------------------------------------------------------------------------
// Active Demo Actor & HTTP Transport
// ---------------------------------------------------------------------------

let currentDemoUser: string | null = null;

export function setCurrentDemoUser(userId: string | null): void {
  currentDemoUser = userId;
}

export function getCurrentDemoUser(): string | null {
  return currentDemoUser;
}

/** Generate a client-side X-Run-Id for live /api/runs/{id} polling. */
export function createRunId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `run-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

/** Build a safe media URL for <audio> or <img> elements served by /api/media/{kind}/{rel_path}. */
export function mediaUrl(kind: "audio" | "chart", relPath: string): string {
  const normalized = relPath.replace(/\\/g, "/").replace(/^\/+/, "");
  return `/api/media/${kind}/${normalized}`;
}

export interface ApiFetchOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  demoUser?: string | null;
  runId?: string | null;
  signal?: AbortSignal;
}

function fallbackErrorCode(status: number): ApiErrorCode {
  if (status === 401) return "UNAUTHENTICATED";
  if (status === 403) return "ACCESS_DENIED";
  if (status === 404) return "NOT_FOUND";
  if (status === 409) return "CONFLICT";
  if (status === 422) return "SCORING_FAILED";
  if (status === 502) return "TTS_UNAVAILABLE";
  return "INVALID_INPUT";
}

function buildQuery(params?: Record<string, string | number | undefined | null>): string {
  if (!params) return "";
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const userHeader = options.demoUser !== undefined ? options.demoUser : currentDemoUser;
  if (userHeader) {
    headers["X-Demo-User"] = userHeader;
  }
  if (options.runId) {
    headers["X-Run-Id"] = options.runId;
  }
  let body: string | undefined;
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  const response = await fetch(path, {
    method: options.method ?? "GET",
    headers,
    body,
    signal: options.signal,
  });

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }

  if (!response.ok) {
    const obj = parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : {};
    const code =
      typeof obj.error_code === "string"
        ? (obj.error_code as ApiErrorCode)
        : fallbackErrorCode(response.status);
    const messageVi =
      typeof obj.message_vi === "string" && obj.message_vi.trim().length > 0
        ? obj.message_vi
        : `Yêu cầu thất bại (HTTP ${response.status}).`;
    const details =
      obj.details && typeof obj.details === "object"
        ? (obj.details as Record<string, unknown>)
        : {};
    throw new ApiError(response.status, code, messageVi, details);
  }

  return parsed as T;
}

// ---------------------------------------------------------------------------
// Typed Endpoint Helpers (aligned 1-to-1 with backend/app.py)
// ---------------------------------------------------------------------------

export const api = {
  // System, Demo Auth, Runs & Metrics
  health: () => apiFetch<{ status: string }>("/api/health"),
  listDemoAccounts: () => apiFetch<DemoAccount[]>("/api/demo/accounts"),
  selectDemoAccount: (userId: string) =>
    apiFetch<DemoAccount>("/api/demo/select-account", {
      method: "POST",
      body: { user_id: userId },
    }),
  getRunStatus: (runId: string) => apiFetch<RunStatusResponse>(`/api/runs/${encodeURIComponent(runId)}`),
  getSystemMetrics: () => apiFetch<SystemMetricsResponse>("/api/system/metrics"),

  // Bank & Learner Profile Goals
  listBankItems: (filters?: {
    skill?: Skill;
    question_type?: string;
    topic?: string;
    difficulty?: Difficulty;
    target_band?: number;
  }) => apiFetch<BankItemSummary[]>(`/api/bank/items${buildQuery(filters)}`),
  getBankItem: (itemId: string, attemptId?: string) =>
    apiFetch<BankItemDetail>(
      `/api/bank/items/${encodeURIComponent(itemId)}${buildQuery({ attempt_id: attemptId })}`,
    ),
  getProfileGoals: () => apiFetch<ProfileGoals>("/api/profile/goals"),
  updateProfileGoals: (body: { target_band: number; exam_date: string; weekly_hours_limit: number }) =>
    apiFetch<ProfileGoals>("/api/profile/goals", { method: "PUT", body }),

  // UC-01 Placement
  startPlacement: (runId?: string) =>
    apiFetch<PlacementSessionDTO>("/api/placement/sessions", { method: "POST", runId }),
  getActivePlacement: () => apiFetch<PlacementSessionDTO | null>("/api/placement/sessions/active"),
  getPlacementSession: (sessionId: string) =>
    apiFetch<PlacementSessionDTO>(`/api/placement/sessions/${encodeURIComponent(sessionId)}`),
  submitPlacementStep: (
    sessionId: string,
    body: {
      confirmed: true;
      answers?: Record<string, string>;
      essay_text?: string;
      speaking_answer?: string;
      finish_speaking?: boolean;
    },
    runId?: string,
  ) =>
    apiFetch<PlacementSessionDTO>(
      `/api/placement/sessions/${encodeURIComponent(sessionId)}/submit-step`,
      { method: "POST", body, runId },
    ),
  skipPlacementSkill: (sessionId: string, runId?: string) =>
    apiFetch<PlacementSessionDTO>(
      `/api/placement/sessions/${encodeURIComponent(sessionId)}/skip-skill`,
      { method: "POST", body: { confirmed: true }, runId },
    ),
  cancelPlacementSession: (sessionId: string, runId?: string) =>
    apiFetch<PlacementSessionDTO>(
      `/api/placement/sessions/${encodeURIComponent(sessionId)}/cancel`,
      { method: "POST", body: { confirmed: true }, runId },
    ),

  // UC-04 Generation & Attempts (UC-02 / UC-04 / UC-07 / UC-03 retry)
  generateUc04Item: (
    body: { skill: RLSkill; topic: string; target_band: number },
    runId?: string,
  ) => apiFetch<BankItemDetail>("/api/uc04/generate", { method: "POST", body, runId }),
  saveAttemptDraft: (body: {
    item_id: string;
    elapsed_seconds: number;
    answers?: Record<string, string>;
    essay_text?: string;
  }) =>
    apiFetch<{ attempt_id: string; status: string; elapsed_seconds: number }>("/api/attempts/draft", {
      method: "PUT",
      body,
    }),
  submitAttempt: (
    body: {
      item_id: string;
      confirmed: true;
      elapsed_seconds: number;
      activity_id?: string | null;
      answers?: Record<string, string>;
      essay_text?: string;
      grading_mode?: "standard" | "council";
    },
    runId?: string,
  ) => apiFetch<AttemptDetail>("/api/attempts/submit", { method: "POST", body, runId }),
  retryAttemptScoring: (attemptId: string, runId?: string) =>
    apiFetch<AttemptDetail>(`/api/attempts/${encodeURIComponent(attemptId)}/retry-scoring`, {
      method: "POST",
      runId,
    }),
  listAttempts: (filters?: { item_id?: string; status?: AttemptStatus; learner_id?: string }) =>
    apiFetch<AttemptSummary[]>(`/api/attempts${buildQuery(filters)}`),
  getAttemptDetail: (attemptId: string) =>
    apiFetch<AttemptDetail>(`/api/attempts/${encodeURIComponent(attemptId)}`),

  // UC-03 Speaking
  startSpeaking: (body?: { topic_id?: string | null; activity_id?: string | null }, runId?: string) =>
    apiFetch<SpeakingSessionDTO>("/api/speaking/sessions", {
      method: "POST",
      body: body ?? {},
      runId,
    }),
  getActiveSpeaking: () => apiFetch<SpeakingSessionDTO | null>("/api/speaking/sessions/active"),
  getSpeakingSession: (sessionId: string) =>
    apiFetch<SpeakingSessionDTO>(`/api/speaking/sessions/${encodeURIComponent(sessionId)}`),
  submitSpeakingTurn: (
    sessionId: string,
    body: { message: string; elapsed_seconds: number; start_part2_early?: boolean },
    runId?: string,
  ) =>
    apiFetch<SpeakingSessionDTO>(`/api/speaking/sessions/${encodeURIComponent(sessionId)}/turn`, {
      method: "POST",
      body,
      runId,
    }),
  abandonSpeaking: (sessionId: string) =>
    apiFetch<SpeakingSessionDTO>(
      `/api/speaking/sessions/${encodeURIComponent(sessionId)}/abandon`,
      { method: "POST", body: { confirmed: true } },
    ),

  // UC-05 Weaknesses & Study Plans
  listWeaknesses: (learnerId?: string) =>
    apiFetch<LearnerWeaknessItem[]>(`/api/weaknesses${buildQuery({ learner_id: learnerId })}`),
  patchWeakness: (weaknessId: string, weakness: string) =>
    apiFetch<LearnerWeaknessItem>(`/api/weaknesses/${encodeURIComponent(weaknessId)}`, {
      method: "PATCH",
      body: { weakness },
    }),
  deleteWeakness: (weaknessId: string) =>
    apiFetch<Record<string, unknown>>(`/api/weaknesses/${encodeURIComponent(weaknessId)}`, {
      method: "DELETE",
      body: { confirmed: true },
    }),
  listStudyPlans: (learnerId?: string) =>
    apiFetch<StudyPlan[]>(`/api/study-plans${buildQuery({ learner_id: learnerId })}`),
  generateStudyPlan: (runId?: string) =>
    apiFetch<StudyPlan>("/api/study-plans/generate", { method: "POST", runId }),
  decideStudyPlan: (
    planId: string,
    body: { decision: "approve" | "reject"; confirmed: true; rejection_reason?: string | null },
  ) =>
    apiFetch<StudyPlan>(`/api/study-plans/${encodeURIComponent(planId)}/decision`, {
      method: "POST",
      body,
    }),
  togglePlanActivity: (planId: string, activityId: string, completed: boolean) =>
    apiFetch<StudyPlan>(
      `/api/study-plans/${encodeURIComponent(planId)}/activities/${encodeURIComponent(activityId)}`,
      { method: "PATCH", body: { completed } },
    ),

  // UC-10 Reports, Teacher Review & Assistant Chat
  getWeeklyReport: (params?: { learner_id?: string; period_start?: string }, runId?: string) =>
    apiFetch<WeeklyProgressReport>(`/api/reports/weekly${buildQuery(params)}`, { runId }),
  getTeacherReviewQueue: () => apiFetch<ReviewQueueResponse>("/api/teacher/review-queue"),
  reviewTeacherAttempt: (
    attemptId: string,
    body: {
      decision: "approve" | "override" | "reject";
      confirmed: true;
      reason?: string | null;
      criteria_overrides?: Record<string, number> | null;
    },
    runId?: string,
  ) =>
    apiFetch<AttemptDetail>(`/api/teacher/reviews/${encodeURIComponent(attemptId)}`, {
      method: "POST",
      body,
      runId,
    }),
  getTeacherClassReport: (params?: { class_id?: string; period_start?: string }) =>
    apiFetch<ClassWeeklyReport>(`/api/teacher/class-report${buildQuery(params)}`),
  assistantChat: (message: string, runId?: string) =>
    apiFetch<AssistantChatResponse>("/api/assistant/chat", {
      method: "POST",
      body: { message },
      runId,
    }),
};
