import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  ArbitrationMetrics,
  AssistantChatResponse,
  AttemptStatus,
  DISCLAIMER_AI,
  DISCLAIMER_TEACHER,
  DataTableAsset,
  DemoAccount,
  RunStatusResponse,
  ScoreSource,
  api,
  createRunId,
  mediaUrl,
} from "./api";
import { canonicalizeText } from "./textParity";

// ---------------------------------------------------------------------------
// 1. TopBar
// ---------------------------------------------------------------------------

export type NavTab = "placement" | "rl" | "writing" | "speaking" | "plan" | "teacher";

const NAV_ITEMS: Array<{ id: NavTab; label: string; teacherOnly?: boolean }> = [
  { id: "placement", label: "Đầu vào" },
  { id: "rl", label: "Reading & Listening" },
  { id: "writing", label: "Writing" },
  { id: "speaking", label: "Speaking" },
  { id: "plan", label: "Kế hoạch & Tiến độ" },
  { id: "teacher", label: "Giáo viên", teacherOnly: true },
];

export interface TopBarProps {
  accounts: DemoAccount[];
  activeAccount: DemoAccount | null;
  onSelectAccount: (userId: string) => void;
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  pendingReviewCount?: number;
  assistantOpen?: boolean;
  onToggleAssistant?: () => void;
}

export function TopBar({
  accounts,
  activeAccount,
  onSelectAccount,
  activeTab,
  onSelectTab,
  pendingReviewCount = 0,
  assistantOpen = false,
  onToggleAssistant,
}: TopBarProps) {
  const isTeacher = activeAccount?.role === "teacher";

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-surface/95 backdrop-blur-sm">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-md bg-accent text-sm font-bold text-white">
            IL
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-ink">IELTS Learning Agent</div>
            <div className="text-xs text-muted">Academic P1 Workbench</div>
          </div>
        </div>

        <nav aria-label="Điều hướng chính" className="flex flex-wrap items-center gap-1">
          {NAV_ITEMS.filter((item) => !item.teacherOnly || isTeacher).map((item) => {
            const selected = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectTab(item.id)}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                  selected
                    ? "bg-accent text-white"
                    : "text-muted hover:bg-subtle hover:text-ink"
                }`}
              >
                <span>{item.label}</span>
                {item.id === "teacher" && pendingReviewCount > 0 && (
                  <span
                    data-testid="teacher-pending-badge"
                    className={`inline-flex min-w-[1.25rem] items-center justify-center rounded-full px-1.5 py-0.5 text-xs font-semibold tabular-nums ${
                      selected ? "bg-white text-accent" : "bg-amber-700 text-white"
                    }`}
                  >
                    {pendingReviewCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="flex items-center gap-2">
          <label className="sr-only" htmlFor="demo-account-switcher">
            Chọn tài khoản demo
          </label>
          <select
            id="demo-account-switcher"
            value={activeAccount?.user_id ?? ""}
            onChange={(e) => onSelectAccount(e.target.value)}
            disabled={accounts.length === 0}
            className="rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm font-medium text-ink focus:border-accent focus:outline-none"
          >
            {accounts.length === 0 && <option value="">Đang tải tài khoản...</option>}
            {accounts.map((acc) => (
              <option key={acc.user_id} value={acc.user_id}>
                {acc.display_name} ({acc.role === "teacher" ? "Giáo viên" : "Học viên"})
              </option>
            ))}
          </select>

          {onToggleAssistant && (
            <button
              type="button"
              onClick={onToggleAssistant}
              className={`rounded-md border px-3 py-1.5 text-sm font-medium transition-colors ${
                assistantOpen
                  ? "border-accent bg-accent-soft text-accent"
                  : "border-line bg-surface text-ink hover:bg-subtle"
              }`}
            >
              Trợ lý AI
            </button>
          )}
        </div>
      </div>
    </header>
  );
}

// ---------------------------------------------------------------------------
// 2. ScoreBadge
// ---------------------------------------------------------------------------

export interface ScoreBadgeProps {
  status?: AttemptStatus | string;
  band?: number | null;
  scoreSource?: ScoreSource | null;
  disclaimer?: string | null;
  arbitrationMetrics?: ArbitrationMetrics | null;
  label?: string;
  compact?: boolean;
}

export function ScoreBadge({
  status,
  band,
  scoreSource,
  disclaimer,
  arbitrationMetrics,
  label = "Điểm ước lượng",
  compact = false,
}: ScoreBadgeProps) {
  // Mandatory redaction rule: pending_review hides 100% of Band numbers and arbitration_metrics.
  if (status === "pending_review") {
    return (
      <div
        data-testid="score-badge-pending"
        className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-amber-950"
      >
        <div className="flex items-center gap-2 text-sm font-semibold">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-amber-600" />
          <span>Đang chờ giáo viên thẩm định điểm</span>
        </div>
        <p className="mt-1 text-xs text-amber-900">
          Bài làm đã được chuyển sang hàng đợi thẩm định. Điểm số chi tiết sẽ hiển thị sau khi giáo
          viên hoàn tất duyệt.
        </p>
      </div>
    );
  }

  const isTeacherVerified = scoreSource === "teacher_verified";
  const resolvedDisclaimer =
    disclaimer && disclaimer.trim().length > 0
      ? disclaimer
      : isTeacherVerified
        ? DISCLAIMER_TEACHER
        : DISCLAIMER_AI;

  return (
    <div
      data-testid="score-badge"
      className={`rounded-lg border border-line bg-surface ${compact ? "p-3" : "p-4"}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-muted">{label}</div>
          <div className="mt-0.5 text-2xl font-bold text-ink tabular-nums">
            {band !== null && band !== undefined ? `Band ${band.toFixed(1)}` : "Chưa có điểm"}
          </div>
        </div>
        <span
          className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-semibold ${
            isTeacherVerified
              ? "bg-emerald-100 text-emerald-900"
              : "bg-accent-soft text-accent"
          }`}
        >
          {isTeacherVerified ? "Giáo viên đã duyệt" : "AI ước lượng"}
        </span>
      </div>

      <p className="mt-2 text-xs leading-relaxed text-muted">{resolvedDisclaimer}</p>

      {arbitrationMetrics && (
        <div
          data-testid="arbitration-metrics"
          className="mt-3 flex flex-wrap gap-3 border-t border-line pt-2 text-xs text-muted tabular-nums"
        >
          <span>Chênh lệch tổng: {arbitrationMetrics.overall_delta.toFixed(2)}</span>
          <span>
            Chênh lệch tiêu chí lớn nhất: {arbitrationMetrics.max_criterion_delta.toFixed(2)}
          </span>
          <span>
            Moderator: {arbitrationMetrics.moderator_invoked ? "Đã kích hoạt" : "Đồng thuận trực tiếp"}
          </span>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 3. EssaySpanHighlighter
// ---------------------------------------------------------------------------

export interface HighlightSpan {
  start_char: number;
  end_char: number;
  quote?: string;
  label?: string;
}

export interface EssaySpanHighlighterProps {
  essayText: string;
  spans: HighlightSpan[];
  activeSpanIndex?: number | null;
  onSelectSpan?: (index: number) => void;
}

interface TextSegment {
  text: string;
  spanIndex: number | null;
  label?: string;
  startChar: number;
  endChar: number;
}

export function EssaySpanHighlighter({
  essayText,
  spans,
  activeSpanIndex = null,
  onSelectSpan,
}: EssaySpanHighlighterProps) {
  const segments = useMemo<TextSegment[]>(() => {
    const canonical = canonicalizeText(essayText);
    const chars = Array.from(canonical);
    const total = chars.length;

    const normalized = spans
      .map((span, originalIndex) => ({
        originalIndex,
        start: Math.max(0, Math.min(total, span.start_char)),
        end: Math.max(0, Math.min(total, span.end_char)),
        label: span.label,
      }))
      .filter((s) => s.start < s.end)
      .sort((a, b) => a.start - b.start || a.end - b.end);

    const out: TextSegment[] = [];
    let cursor = 0;

    for (const item of normalized) {
      const safeStart = Math.max(cursor, item.start);
      if (safeStart > cursor) {
        out.push({
          text: chars.slice(cursor, safeStart).join(""),
          spanIndex: null,
          startChar: cursor,
          endChar: safeStart,
        });
      }
      if (item.end > safeStart) {
        out.push({
          text: chars.slice(safeStart, item.end).join(""),
          spanIndex: item.originalIndex,
          label: item.label,
          startChar: safeStart,
          endChar: item.end,
        });
        cursor = item.end;
      }
    }

    if (cursor < total) {
      out.push({
        text: chars.slice(cursor).join(""),
        spanIndex: null,
        startChar: cursor,
        endChar: total,
      });
    }

    return out;
  }, [essayText, spans]);

  return (
    <div
      data-testid="essay-span-highlighter"
      className="whitespace-pre-wrap rounded-lg border border-line bg-surface p-4 text-sm leading-7 text-ink"
    >
      {segments.map((seg, idx) =>
        seg.spanIndex === null ? (
          <React.Fragment key={`txt-${idx}`}>{seg.text}</React.Fragment>
        ) : (
          <mark
            key={`span-${idx}`}
            data-start-char={seg.startChar}
            data-end-char={seg.endChar}
            title={seg.label}
            onClick={onSelectSpan ? () => onSelectSpan(seg.spanIndex!) : undefined}
            className={`rounded px-0.5 transition-colors ${
              onSelectSpan ? "cursor-pointer" : ""
            } ${
              activeSpanIndex === seg.spanIndex
                ? "bg-amber-300 text-ink ring-1 ring-amber-600"
                : "bg-amber-100 text-ink hover:bg-amber-200"
            }`}
          >
            {seg.text}
          </mark>
        ),
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 4. TimerBar
// ---------------------------------------------------------------------------

export interface TimerBarProps {
  recommendedMinutes?: number | null;
  initialElapsedSeconds?: number;
  countUp?: boolean;
  onTick?: (elapsedSeconds: number) => void;
  onPause?: (elapsedSeconds: number) => void | Promise<void>;
  onResume?: () => void;
  label?: string;
}

function formatClock(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function TimerBar({
  recommendedMinutes = null,
  initialElapsedSeconds = 0,
  countUp = false,
  onTick,
  onPause,
  onResume,
  label = "Thời gian tham khảo",
}: TimerBarProps) {
  const [elapsedSeconds, setElapsedSeconds] = useState(initialElapsedSeconds);
  const [paused, setPaused] = useState(false);
  const elapsedRef = useRef(elapsedSeconds);
  elapsedRef.current = elapsedSeconds;

  useEffect(() => {
    setElapsedSeconds(initialElapsedSeconds);
  }, [initialElapsedSeconds]);

  useEffect(() => {
    if (paused) return;
    const id = window.setInterval(() => {
      setElapsedSeconds((prev) => {
        const next = prev + 1;
        onTick?.(next);
        return next;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [paused, onTick]);

  const useCountdown = !countUp && recommendedMinutes !== null && recommendedMinutes > 0;
  const totalBudget = useCountdown ? recommendedMinutes * 60 : 0;
  const isOvertime = useCountdown && elapsedSeconds > totalBudget;
  const displayClock = useCountdown
    ? formatClock(Math.max(0, totalBudget - elapsedSeconds))
    : formatClock(elapsedSeconds);

  const handleTogglePause = () => {
    if (paused) {
      setPaused(false);
      onResume?.();
    } else {
      setPaused(true);
      void onPause?.(elapsedRef.current);
    }
  };

  return (
    <div
      data-testid="timer-bar"
      className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-2.5 ${
        isOvertime
          ? "border-amber-400 bg-amber-50 text-amber-950"
          : "border-line bg-surface text-ink"
      }`}
    >
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-xs font-medium uppercase tracking-wide text-muted">{label}</span>
        <span data-testid="timer-clock" className="font-mono text-lg font-semibold tabular-nums">
          {displayClock}
        </span>
        {isOvertime && (
          <span className="rounded bg-amber-200 px-2 py-0.5 text-xs font-medium text-amber-950 tabular-nums">
            Quá giờ tham khảo +{formatClock(elapsedSeconds - totalBudget)} (không tự động nộp bài)
          </span>
        )}
        {paused && (
          <span className="rounded bg-subtle px-2 py-0.5 text-xs font-medium text-muted">
            Đang tạm dừng
          </span>
        )}
      </div>

      <button
        type="button"
        onClick={handleTogglePause}
        className="rounded-md border border-line bg-paper px-3 py-1 text-xs font-semibold text-ink hover:bg-subtle"
      >
        {paused ? "Tiếp tục" : "Tạm dừng"}
      </button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 5. ConfirmModal
// ---------------------------------------------------------------------------

export interface ConfirmModalProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  children?: React.ReactNode;
}

export function ConfirmModal({
  open,
  title,
  description,
  confirmLabel = "Xác nhận",
  cancelLabel = "Hủy",
  danger = false,
  busy = false,
  onConfirm,
  onCancel,
  children,
}: ConfirmModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) {
        onCancel();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, busy, onCancel]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
    >
      <div className="w-full max-w-md rounded-xl border border-line bg-surface p-5 shadow-lg">
        <h2 id="confirm-modal-title" className="text-base font-bold text-ink">
          {title}
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-muted">{description}</p>
        {children && <div className="mt-3">{children}</div>}
        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={onCancel}
            className="rounded-md border border-line bg-paper px-3.5 py-1.5 text-sm font-medium text-ink hover:bg-subtle disabled:opacity-50"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onConfirm}
            className={`rounded-md px-3.5 py-1.5 text-sm font-semibold text-white disabled:opacity-50 ${
              danger ? "bg-red-700 hover:bg-red-800" : "bg-accent hover:bg-accent-hover"
            }`}
          >
            {busy ? "Đang xử lý..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 6. AudioPlayer
// ---------------------------------------------------------------------------

export interface AudioPlayerProps {
  audioPath?: string | null;
  title?: string;
  transcript?: string | null;
  showTranscript: boolean;
}

export function AudioPlayer({
  audioPath,
  title = "Âm thanh Listening",
  transcript,
  showTranscript,
}: AudioPlayerProps) {
  const src = audioPath ? mediaUrl("audio", audioPath) : null;

  return (
    <div data-testid="audio-player" className="rounded-lg border border-line bg-surface p-4">
      <div className="text-sm font-semibold text-ink">{title}</div>
      {src ? (
        <audio controls preload="metadata" src={src} className="mt-2 w-full">
          Trình duyệt của bạn không hỗ trợ phát âm thanh.
        </audio>
      ) : (
        <p className="mt-2 text-xs text-muted">Không có tệp âm thanh cho mục này.</p>
      )}

      {showTranscript ? (
        transcript && transcript.trim().length > 0 ? (
          <details open className="mt-3 rounded-md border border-line bg-paper p-3">
            <summary className="cursor-pointer text-xs font-semibold text-ink">
              Bản ghi lời thoại (Listening Transcript)
            </summary>
            <div
              data-testid="listening-transcript"
              className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-ink"
            >
              {transcript}
            </div>
          </details>
        ) : null
      ) : (
        <p className="mt-2 text-xs text-muted">
          Bản ghi lời thoại được ẩn trong lúc làm bài và sẽ mở sau khi bạn nộp bài.
        </p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 7. DataTableViewer
// ---------------------------------------------------------------------------

export interface DataTableViewerProps {
  tables?: DataTableAsset[];
  chartImage?: string | null;
  title?: string;
}

function parseCsvFallback(csvText: string): { headers: string[]; rows: string[][] } {
  const lines = canonicalizeText(csvText)
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
  if (lines.length === 0) return { headers: [], rows: [] };
  const splitLine = (line: string): string[] => {
    const cells: string[] = [];
    let current = "";
    let inQuotes = false;
    for (let i = 0; i < line.length; i += 1) {
      const ch = line[i];
      if (ch === '"') {
        if (inQuotes && line[i + 1] === '"') {
          current += '"';
          i += 1;
        } else {
          inQuotes = !inQuotes;
        }
      } else if (ch === "," && !inQuotes) {
        cells.push(current.trim());
        current = "";
      } else {
        current += ch;
      }
    }
    cells.push(current.trim());
    return cells;
  };
  const parsed = lines.map(splitLine);
  return { headers: parsed[0], rows: parsed.slice(1) };
}

export function DataTableViewer({
  tables = [],
  chartImage = null,
  title = "Dữ liệu biểu đồ (Task 1)",
}: DataTableViewerProps) {
  if (!chartImage && tables.length === 0) {
    return null;
  }

  return (
    <div data-testid="data-table-viewer" className="space-y-4 rounded-lg border border-line bg-surface p-4">
      <div className="text-sm font-semibold text-ink">{title}</div>

      {chartImage && (
        <div className="overflow-hidden rounded-md border border-line bg-paper p-2">
          <img
            src={mediaUrl("chart", chartImage)}
            alt={title}
            className="mx-auto max-h-80 w-auto object-contain"
          />
        </div>
      )}

      {tables.map((tbl, idx) => {
        const resolved =
          tbl.headers && tbl.headers.length > 0
            ? { headers: tbl.headers, rows: tbl.rows ?? [] }
            : tbl.csv_text
              ? parseCsvFallback(tbl.csv_text)
              : { headers: [], rows: [] };

        if (resolved.headers.length === 0) return null;

        return (
          <div key={tbl.path ?? tbl.label ?? idx} className="space-y-1.5">
            {tbl.label && <div className="text-xs font-semibold text-muted">{tbl.label}</div>}
            <div className="overflow-x-auto rounded-md border border-line">
              <table className="min-w-full border-collapse text-left text-xs">
                <thead className="bg-subtle text-ink">
                  <tr>
                    {resolved.headers.map((header, hIdx) => (
                      <th key={hIdx} className="border-b border-line px-3 py-2 font-semibold">
                        {header}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line bg-surface tabular-nums">
                  {resolved.rows.map((row, rIdx) => (
                    <tr key={rIdx} className="hover:bg-paper">
                      {resolved.headers.map((_, cIdx) => (
                        <td key={cIdx} className="px-3 py-1.5 text-ink">
                          {row[cIdx] ?? ""}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 8. AgentProgressStepper
// ---------------------------------------------------------------------------

export interface AgentProgressStepperProps {
  runId: string | null;
  active?: boolean;
  pollIntervalMs?: number;
  onComplete?: (status: RunStatusResponse) => void;
  fetchRunStatus?: (runId: string) => Promise<RunStatusResponse>;
}

const TERMINAL_RUN_STATES = new Set(["completed", "failed"]);

export function AgentProgressStepper({
  runId,
  active = true,
  pollIntervalMs = 800,
  onComplete,
  fetchRunStatus = api.getRunStatus,
}: AgentProgressStepperProps) {
  const [runStatus, setRunStatus] = useState<RunStatusResponse | null>(null);

  useEffect(() => {
    if (!runId || !active) return;

    let cancelled = false;
    let timerId: number | null = null;

    const poll = async () => {
      try {
        const res = await fetchRunStatus(runId);
        if (cancelled) return;
        setRunStatus(res);
        if (TERMINAL_RUN_STATES.has(res.status)) {
          onComplete?.(res);
          return;
        }
      } catch {
        // Ignore transient 404 while the backend registers the run on startup.
      }
      if (!cancelled) {
        timerId = window.setTimeout(() => void poll(), pollIntervalMs);
      }
    };

    void poll();
    return () => {
      cancelled = true;
      if (timerId !== null) {
        window.clearTimeout(timerId);
      }
    };
  }, [runId, active, pollIntervalMs, onComplete, fetchRunStatus]);

  if (!runId) return null;

  return (
    <div
      data-testid="agent-progress-stepper"
      className="rounded-lg border border-line bg-surface p-3.5 text-xs"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold text-ink">Tiến trình xử lý Agent</span>
        <span className="font-mono text-[11px] text-muted">
          {runStatus ? `${runStatus.uc_type.toUpperCase()} · ${runStatus.status}` : "Đang khởi tạo..."}
        </span>
      </div>

      {runStatus && runStatus.steps.length > 0 && (
        <ol className="mt-2.5 space-y-1.5">
          {runStatus.steps.map((step, idx) => (
            <li key={`${step.step}-${idx}`} className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span
                  className={`inline-block h-2 w-2 rounded-full ${
                    step.status === "failed"
                      ? "bg-red-600"
                      : step.status === "completed" || step.status === "ok"
                        ? "bg-emerald-600"
                        : "bg-accent"
                  }`}
                />
                <span className="font-medium text-ink">{step.step}</span>
              </div>
              <span className="font-mono text-muted tabular-nums">
                {step.latency_ms !== null ? `${step.latency_ms} ms` : step.status}
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 9. AssistantPanel
// ---------------------------------------------------------------------------

interface ChatMessage {
  role: "user" | "assistant" | "error";
  text: string;
}

export interface AssistantPanelProps {
  open: boolean;
  onClose: () => void;
  activeAccount: DemoAccount | null;
  sendMessage?: (message: string, runId: string) => Promise<AssistantChatResponse>;
}

export function AssistantPanel({
  open,
  onClose,
  activeAccount,
  sendMessage = api.assistantChat,
}: AssistantPanelProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);

  // Reset conversation transcript when switching demo accounts so RBAC context stays clean.
  useEffect(() => {
    setMessages([]);
  }, [activeAccount?.user_id]);

  if (!open) return null;

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || sending) return;

    setMessages((prev) => [...prev, { role: "user", text: trimmed }]);
    setInput("");
    setSending(true);
    try {
      const res = await sendMessage(trimmed, createRunId());
      const reply =
        (typeof res.reply_vi === "string" && res.reply_vi) ||
        (typeof res.reply === "string" && res.reply) ||
        JSON.stringify(res);
      setMessages((prev) => [...prev, { role: "assistant", text: reply }]);
    } catch (err) {
      const text =
        err instanceof ApiError
          ? `${err.message_vi} (${err.error_code})`
          : "Không thể kết nối Trợ lý AI. Vui lòng thử lại.";
      setMessages((prev) => [...prev, { role: "error", text }]);
    } finally {
      setSending(false);
    }
  };

  return (
    <aside
      aria-label="Trợ lý AI"
      data-testid="assistant-panel"
      className="fixed bottom-0 right-0 top-[61px] z-40 flex w-full max-w-sm flex-col border-l border-line bg-surface shadow-xl"
    >
      <div className="flex items-center justify-between border-b border-line px-4 py-3">
        <div>
          <div className="text-sm font-bold text-ink">Trợ lý Hội thoại IELTS</div>
          <div className="text-xs text-muted">
            {activeAccount
              ? `${activeAccount.display_name} · ${activeAccount.role === "teacher" ? "Giáo viên" : "Học viên"}`
              : "Chưa chọn tài khoản"}
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-line px-2.5 py-1 text-xs font-medium text-muted hover:bg-subtle hover:text-ink"
        >
          Đóng
        </button>
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {messages.length === 0 && (
          <div className="rounded-lg border border-dashed border-line bg-paper p-3 text-xs leading-relaxed text-muted">
            Hỏi về lịch sử luyện tập, điểm yếu hiện tại, tiến độ kế hoạch học tập hoặc tra cứu bài
            tập trong phạm vi quyền tài khoản hiện tại.
          </div>
        )}
        {messages.map((msg, idx) => (
          <div
            key={idx}
            className={`rounded-lg px-3 py-2 text-sm leading-relaxed ${
              msg.role === "user"
                ? "ml-6 bg-accent text-white"
                : msg.role === "error"
                  ? "border border-red-300 bg-red-50 text-red-900"
                  : "mr-4 border border-line bg-paper text-ink"
            }`}
          >
            {msg.text}
          </div>
        ))}
      </div>

      <form onSubmit={handleSubmit} className="border-t border-line p-3">
        <div className="flex gap-2">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Nhập câu hỏi tiếng Việt hoặc tiếng Anh..."
            disabled={sending || !activeAccount}
            className="flex-1 rounded-md border border-line bg-paper px-3 py-2 text-sm text-ink placeholder:text-muted focus:border-accent focus:outline-none disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={sending || !activeAccount || input.trim().length === 0}
            className="rounded-md bg-accent px-3.5 py-2 text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
          >
            Gửi
          </button>
        </div>
      </form>
    </aside>
  );
}
