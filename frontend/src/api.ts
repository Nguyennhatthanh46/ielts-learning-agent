export type TaskType = "task1" | "task2";

export interface ItemSummary {
  item_id: string;
  task_type: TaskType;
  label: string;
}

export interface Table {
  columns: string[];
  rows: string[][];
}

export interface Item {
  item_id: string;
  task_type: TaskType;
  question_type: string;
  title: string | null;
  prompt_text: string;
  task_data: Partial<Record<"data" | "table", Table>> | null;
}

export interface Span {
  start_char: number;
  end_char: number;
}

export type PracticeSkill = "reading" | "listening";
export type PracticeKind = "true_false_not_given" | "multiple_choice" | "sentence_completion";

interface PracticeRequest {
  skill: PracticeSkill;
  topic: string;
  target_band: number;
}

export interface PracticeItem extends PracticeRequest {
  item_id: string;
  title: string;
}

export interface PracticeQuestion {
  question_id: string;
  kind: PracticeKind;
  prompt: string;
  options: { id: string; text: string }[] | null;
  max_words: 1 | 2 | null;
}

export interface PracticeResult {
  attempt_id: string;
  transcript?: string;
  correct_count: number;
  total_questions: number;
  results: {
    question_id: string;
    submitted_answer: string | null;
    correct_answer: string;
    is_correct: boolean;
    evidence_span: (Span & { quote: string }) | null;
  }[];
}

interface PracticeAttempt {
  attempt_id: string;
  status: "in_progress" | "submitted";
  item: PracticeItem & { text?: string; questions: PracticeQuestion[] };
  result?: PracticeResult;
}

export const criterionLabels = {
  task_achievement: "Task Achievement",
  task_response: "Task Response",
  coherence_cohesion: "Coherence and Cohesion",
  lexical_resource: "Lexical Resource",
  grammatical_range_accuracy: "Grammatical Range and Accuracy",
};

interface Criterion {
  criterion: keyof typeof criterionLabels;
  band: number;
  evidence: (Span & { quote: string })[];
  descriptor_quotes: { chunk_id: string; quote: string }[];
  comment: string;
}

interface Correction extends Span {
  original: string;
  suggestion: string;
  reason: string;
  category: "grammar" | "lexis";
}

export interface AssessmentPayload {
  assessment: {
    item_id: string;
    task_type: TaskType;
    word_count: number;
    criteria: Criterion[];
    overall_band: number;
    corrections: Correction[];
    disclaimer: string;
  };
  rubric_sources: Record<string, { source_url: string; source_page: number }>;
}

export interface Session {
  id: number;
  username: string;
  role: "learner" | "teacher";
}

export interface Attempt {
  attempt_id: string;
  item_id: string;
  status: "scoring" | "pending_review" | "published" | "failed";
  submitted_at: string;
}

export interface AttemptDetail extends Attempt, Partial<AssessmentPayload> {
  essay_text?: string;
  source?: "AI estimate" | "Teacher reviewed";
}

export interface WeeklyReport {
  week_start: string;
  week_end_exclusive: string;
  attempt_count: number;
  average_band: number | null;
  attempts: { attempt_id: string; item_id: string; date: string; band: number; source: "Teacher reviewed" }[];
}

interface PendingReviewEvent {
  type: "pending_review";
  attempt_id: string;
  status: "pending_review";
}

export type ProgressEvent = { type: "progress" } & (
  | { stage: "retrieving_rubric" }
  | {
      stage: "generating" | "validating" | "repairing";
      phase: "scoring" | "corrections";
      attempt: 1 | 2 | 3;
    }
);

interface ErrorEvent {
  type: "error";
  error: { code: string; message: string };
}

async function checkResponse(response: Response): Promise<void> {
  if (response.ok) return;
  const body = await response.json().catch(() => null);
  throw new Error(body?.error?.message || "The server could not complete the request.");
}

async function get<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal });
  await checkResponse(response);
  return response.json();
}

async function post<T>(path: string, data: object): Promise<T> {
  const response = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  await checkResponse(response);
  return response.json();
}

export function getPracticeItems(signal: AbortSignal) {
  return get<{ items: PracticeItem[]; topics: { id: string; label: string }[] }>("/api/practice/items", signal);
}

export function generatePracticeItem(request: PracticeRequest) {
  return post<PracticeItem>("/api/practice/items/generate", request);
}

export function createPracticeAttempt(item_id: string) {
  return post<PracticeAttempt>("/api/practice/attempts", { item_id });
}

export function getPracticeAttempt(id: string, signal: AbortSignal) {
  return get<PracticeAttempt>(`/api/practice/attempts/${encodeURIComponent(id)}`, signal);
}

export async function getPracticeAudio(id: string, signal: AbortSignal): Promise<Blob> {
  const response = await fetch(`/api/practice/attempts/${encodeURIComponent(id)}/audio`, {
    method: "POST", signal,
  });
  await checkResponse(response);
  return response.blob();
}

export function submitPracticeAttempt(id: string, answers: Record<string, string>) {
  return post<PracticeResult>(`/api/practice/attempts/${encodeURIComponent(id)}/submit`, { answers });
}

export async function getSession(signal: AbortSignal): Promise<Session | null> {
  const response = await fetch("/api/session", { signal });
  if (response.status === 401) return null;
  await checkResponse(response);
  return response.json();
}

export async function login(username: string, password: string): Promise<Session> {
  const response = await fetch("/api/session", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username, password }),
  });
  await checkResponse(response);
  return response.json();
}

export async function logout(): Promise<void> {
  const response = await fetch("/api/session", { method: "DELETE" });
  if (response.status !== 401) await checkResponse(response);
}

export async function getAttempts(signal: AbortSignal): Promise<Attempt[]> {
  const { attempts } = await get<{ attempts: Attempt[] }>("/api/writing/attempts", signal);
  return attempts;
}

export function getAttempt(id: string, signal: AbortSignal): Promise<AttemptDetail> {
  return get<AttemptDetail>(`/api/writing/attempts/${encodeURIComponent(id)}`, signal);
}

export async function approveAttempt(id: string): Promise<void> {
  const response = await fetch(`/api/writing/attempts/${encodeURIComponent(id)}/approve`, { method: "POST" });
  await checkResponse(response);
}

export function getWeeklyReport(signal: AbortSignal): Promise<WeeklyReport> {
  return get<WeeklyReport>("/api/writing/weekly-report", signal);
}

export async function getItems(signal: AbortSignal): Promise<ItemSummary[]> {
  const { items } = await get<{ items: ItemSummary[] }>("/api/writing/items", signal);
  return items;
}

export function getItem(id: string, signal: AbortSignal): Promise<Item> {
  return get<Item>(`/api/writing/items/${encodeURIComponent(id)}`, signal);
}

export async function readAssessment(
  body: ReadableStream<Uint8Array>,
  onProgress: (event: ProgressEvent) => void,
): Promise<PendingReviewEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let pending = "";
  let terminal: PendingReviewEvent | ErrorEvent | undefined;

  function handleLine(line: string) {
    const event: ProgressEvent | PendingReviewEvent | ErrorEvent = JSON.parse(line);
    if (terminal) throw new Error("The server sent an invalid assessment stream.");
    switch (event.type) {
      case "progress":
        onProgress(event);
        break;
      case "pending_review":
      case "error":
        terminal = event;
        break;
      default:
        throw new Error("The server sent an invalid assessment stream.");
    }
  }

  try {
    for (;;) {
      const { done, value } = await reader.read();
      pending += decoder.decode(value, { stream: !done });
      const lines = pending.split("\n");
      pending = lines.pop() ?? "";
      for (const line of lines) {
        if (line.trim()) handleLine(line);
      }
      if (done) break;
    }
  } catch {
    throw new Error("The assessment connection was interrupted. Check your writing history before submitting again.");
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }

  if (!terminal || pending.trim()) {
    throw new Error("The assessment connection was interrupted. Check your writing history before submitting again.");
  }
  if (terminal.type === "error") throw new Error(terminal.error.message);
  return terminal;
}

export async function submitAssessment(
  id: string,
  essay: string,
  onProgress: (event: ProgressEvent) => void,
  signal: AbortSignal,
): Promise<PendingReviewEvent> {
  const response = await fetch("/api/writing/assessments", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ item_id: id, essay_text: essay }),
    signal,
  });
  await checkResponse(response);
  if (!response.body || !response.headers.get("content-type")?.startsWith("application/jsonl")) {
    throw new Error("The server did not return an assessment stream.");
  }
  return readAssessment(response.body, onProgress);
}
