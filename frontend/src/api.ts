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
  prompt_text: string;
  task_data: Partial<Record<"data" | "table", Table>> | null;
}

export interface Span {
  start_char: number;
  end_char: number;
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

export interface ResultEvent {
  type: "result";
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
): Promise<ResultEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let pending = "";
  let terminal: ResultEvent | ErrorEvent | undefined;

  function handleLine(line: string) {
    const event: ProgressEvent | ResultEvent | ErrorEvent = JSON.parse(line);
    if (terminal) throw new Error("The server sent an invalid assessment stream.");
    switch (event.type) {
      case "progress":
        onProgress(event);
        break;
      case "result":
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
    throw new Error("The assessment connection was interrupted. Submit again when ready.");
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }

  if (!terminal || pending.trim()) {
    throw new Error("The assessment connection was interrupted. Submit again when ready.");
  }
  if (terminal.type === "error") throw new Error(terminal.error.message);
  return terminal;
}

export async function submitAssessment(
  id: string,
  essay: string,
  onProgress: (event: ProgressEvent) => void,
  signal: AbortSignal,
): Promise<ResultEvent> {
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
