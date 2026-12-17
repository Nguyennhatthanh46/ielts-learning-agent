import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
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
import { AgentBot } from "./AgentBots";

// ---------------------------------------------------------------------------
// 1. TopBar
// ---------------------------------------------------------------------------

/** Display label for a demo account: the seed's "(giả lập)" suffix is hidden in the UI only. */
export function displayName(account: Pick<DemoAccount, "display_name">): string {
  return account.display_name.replace(/\s*\(giả lập\)/gi, "").trim();
}

export type NavTab = "home" | "placement" | "rl" | "writing" | "speaking" | "plan" | "teacher";

const NAV_ITEMS: Array<{ id: NavTab; label: string; teacherOnly?: boolean }> = [
  { id: "home", label: "Trang chủ" },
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

/** Stroke icons (24px grid, decorative: every nav button keeps its text label). */
const NAV_ICON_PATHS: Record<NavTab, string> = {
  home: "M4 10.5L12 4l8 6.5V20h-5.5v-6h-5v6H4v-9.5Z",
  placement: "M12 3v4M12 17v4M3 12h4M17 12h4M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z",
  rl: "M4 5.5C6.5 4.5 9.5 4.5 12 6c2.5-1.5 5.5-1.5 8-.5V19c-2.5-1-5.5-1-8 .5-2.5-1.5-5.5-1.5-8-.5V5.5ZM12 6v13.5",
  writing: "M15.5 4.5l4 4L9 19H5v-4L15.5 4.5ZM13.5 6.5l4 4",
  speaking: "M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3ZM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21",
  plan: "M4 19h16M7 15l3-4 3 2 4-6M17 7h2v2",
  teacher: "M3 9l9-5 9 5-9 5-9-5ZM7 11.5V16c1.5 1.5 3 2 5 2s3.5-.5 5-2v-4.5",
};

function NavIcon({ tab }: { tab: NavTab }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-4 w-4 shrink-0"
    >
      <path d={NAV_ICON_PATHS[tab]} />
    </svg>
  );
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

  // Sliding indicator: one navy pill glides from the previous tab to the selected one.
  // Measured before paint; if measuring fails (e.g. no layout in tests) the selected tab paints its own background.
  const navRef = useRef<HTMLElement | null>(null);
  const [pill, setPill] = useState<{ x: number; w: number } | null>(null);
  useLayoutEffect(() => {
    const nav = navRef.current;
    if (!nav) return;
    let alive = true;
    const measure = () => {
      if (!alive) return;
      const selectedButton = nav.querySelector<HTMLElement>('[aria-current="page"]');
      setPill(
        selectedButton && selectedButton.offsetWidth > 0
          ? { x: selectedButton.offsetLeft, w: selectedButton.offsetWidth }
          : null,
      );
    };
    measure();
    window.addEventListener("resize", measure);
    const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    observer?.observe(nav);
    document.fonts?.ready.then(measure).catch(() => undefined);
    return () => {
      alive = false;
      window.removeEventListener("resize", measure);
      observer?.disconnect();
    };
  }, [activeTab, isTeacher, pendingReviewCount]);

  return (
    <>
      {/* One white header row on wide screens: brand | tabs | account; tabs wrap to a second row below xl. */}
      <header className="relative z-30 border-b border-line bg-white text-ink shadow-[0_4px_12px_-8px_rgba(15,37,87,0.18)] lg:sticky lg:top-0">
        <div className="mx-auto flex max-w-[1400px] flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3 sm:px-6 xl:flex-nowrap">
          <div className="flex shrink-0 items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-sun text-[15px] font-extrabold tracking-tight text-navy">
              IL
            </div>
            <div>
              <div className="text-[15px] font-bold tracking-tight text-ink">IELTS Learning Agent</div>
              <div className="text-xs font-medium text-muted">Academic P1 Workbench</div>
            </div>
          </div>

          <div className="flex w-full items-center gap-2 sm:w-auto xl:order-3">
            <label className="sr-only" htmlFor="demo-account-switcher">
              Chọn tài khoản demo
            </label>
            <select
              id="demo-account-switcher"
              value={activeAccount?.user_id ?? ""}
              onChange={(e) => onSelectAccount(e.target.value)}
              disabled={accounts.length === 0}
              className="min-h-[44px] min-w-0 flex-1 rounded-xl border border-line xl:max-w-[15rem] bg-white px-3 py-2 text-sm font-semibold text-ink focus:border-accent focus:outline-none"
            >
              {accounts.length === 0 && <option value="">Đang tải tài khoản...</option>}
              {accounts.map((acc) => (
                <option key={acc.user_id} value={acc.user_id}>
                  {displayName(acc)} ({acc.role === "teacher" ? "Giáo viên" : "Học viên"})
                </option>
              ))}
            </select>

          </div>
          <nav
            ref={navRef}
            aria-label="Điều hướng chính"
            className="relative -mx-1 flex w-full items-center gap-1 overflow-x-auto px-1 [scrollbar-width:none] xl:order-2 xl:w-auto xl:justify-center [&::-webkit-scrollbar]:hidden"
          >
            {pill && (
              <span
                aria-hidden="true"
                className="nav-pill pointer-events-none absolute left-0 top-1/2 h-[44px] rounded-xl bg-navy shadow-[0_8px_18px_-10px_rgba(15,37,87,0.7)]"
                style={{ width: pill.w, transform: `translate(${pill.x}px, -50%)` }}
              />
            )}
            {NAV_ITEMS.filter((item) => !item.teacherOnly || isTeacher).map((item) => {
              const selected = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-current={selected ? "page" : undefined}
                  onClick={() => onSelectTab(item.id)}
                  className={`relative z-10 inline-flex min-h-[44px] shrink-0 items-center gap-2 whitespace-nowrap rounded-xl px-3 py-2 text-sm font-semibold ${
                    selected
                      ? `text-white ${pill ? "" : "bg-navy"}`
                      : "text-muted hover:bg-accent-soft hover:text-accent"
                  }`}
                >
                  <span className="xl:hidden 2xl:inline">
                    <NavIcon tab={item.id} />
                  </span>
                  <span>{item.label}</span>
                  {item.id === "teacher" && pendingReviewCount > 0 && (
                    <span
                      data-testid="teacher-pending-badge"
                      className={`inline-flex min-w-[1.25rem] items-center justify-center rounded-full px-1.5 py-0.5 text-xs font-bold tabular-nums ${
                        selected ? "bg-white text-navy" : "bg-sun text-navy"
                      }`}
                    >
                      {pendingReviewCount}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      {/* Floating assistant button: fixed bottom-right, stays put while the page scrolls.
          Hidden while the panel is open (the panel has its own close button). */}
      {onToggleAssistant && !assistantOpen && (
        <button
          type="button"
          aria-pressed={assistantOpen}
          onClick={onToggleAssistant}
          className="assistant-fab group fixed bottom-5 right-5 z-50 inline-flex min-h-[56px] items-center gap-2.5 whitespace-nowrap rounded-full bg-navy py-1.5 pl-1.5 pr-5 text-sm font-semibold text-white shadow-[0_14px_34px_-10px_rgba(15,37,87,0.65)] ring-1 ring-white/10 hover:-translate-y-0.5 hover:bg-[#16306b] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-accent/40 sm:bottom-6 sm:right-6"
        >
          {/* Chatbot mascot (same assistant robot as the landing page) with an online dot. */}
          <span aria-hidden="true" className="assistant-fab-bot relative flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-white">
            <AgentBot role="assistant" size={36} />
            <span className="absolute right-0 top-0 flex h-3 w-3">
              <span className="assistant-fab-ping absolute inline-flex h-full w-full rounded-full bg-[#22c55e] opacity-70" />
              <span className="relative inline-flex h-3 w-3 rounded-full bg-[#22c55e] ring-2 ring-navy" />
            </span>
          </span>
          Trợ lý AI
        </button>
      )}
    </>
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

const LADDER_MIN = 4;
const LADDER_MAX = 9;

/**
 * Signature element: the IELTS band ladder (4.0 -> 9.0). The fill runs coral -> sun -> teal so
 * each colour stays pinned to its band position; it fills once when a score appears.
 * Labels live in CSS (attr()) and aria-label so the badge's text content stays unchanged.
 */
function BandLadder({ band }: { band: number }) {
  const ratio = Math.min(1, Math.max(0, (band - LADDER_MIN) / (LADDER_MAX - LADDER_MIN)));
  const pct = Math.round(ratio * 1000) / 10;
  return (
    <div
      role="img"
      aria-label={`Thang Band ${LADDER_MIN}.0 đến ${LADDER_MAX}.0, đạt ${band.toFixed(1)}`}
      data-low={`${LADDER_MIN}.0`}
      data-high={`${LADDER_MAX}.0`}
      className="mt-3 flex items-center gap-2 text-[11px] font-semibold text-muted tabular-nums before:content-[attr(data-low)] after:content-[attr(data-high)]"
    >
      <div className="relative h-2 flex-1 overflow-hidden rounded-full bg-subtle">
        {pct > 0 && (
          <div
            className="band-ladder-fill h-full rounded-full [background-image:var(--gradient-band)]"
            style={{ width: `${pct}%`, backgroundSize: `${10000 / pct}% 100%` }}
          />
        )}
        {[5, 6, 7, 8].map((tick) => (
          <span
            key={tick}
            className="absolute top-0 h-full w-px bg-white/80"
            style={{ left: `${((tick - LADDER_MIN) / (LADDER_MAX - LADDER_MIN)) * 100}%` }}
          />
        ))}
      </div>
    </div>
  );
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
        className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-amber-950"
      >
        <div className="flex items-center gap-2 text-sm font-semibold">
          <span className="inline-block h-2.5 w-2.5 animate-pulse rounded-full bg-amber-600" />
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
      className={`rounded-xl border border-line bg-surface ${compact ? "p-3" : "p-4"}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-muted">{label}</div>
          <div
            className={`mt-0.5 font-bold tracking-tight text-ink tabular-nums ${compact ? "text-2xl" : "text-[2rem] leading-tight"}`}
          >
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

      {band !== null && band !== undefined && <BandLadder band={band} />}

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
  // Keep the latest callback in a ref: callers pass inline arrows that change on every render
  // (every keystroke), and restarting the interval on each render would freeze the clock.
  const onTickRef = useRef(onTick);
  onTickRef.current = onTick;

  useEffect(() => {
    setElapsedSeconds(initialElapsedSeconds);
  }, [initialElapsedSeconds]);

  useEffect(() => {
    if (paused) return;
    const id = window.setInterval(() => {
      const next = elapsedRef.current + 1;
      elapsedRef.current = next;
      setElapsedSeconds(next);
      onTickRef.current?.(next);
    }, 1000);
    return () => window.clearInterval(id);
  }, [paused]);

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
      className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-2.5 ${
        isOvertime
          ? "border-amber-400 bg-amber-50 text-amber-950"
          : "border-line bg-surface text-ink"
      }`}
    >
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-xs font-medium uppercase tracking-wide text-muted">{label}</span>
        <span data-testid="timer-clock" className="font-mono text-xl font-semibold tabular-nums tracking-tight">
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
      className="fixed inset-0 z-50 flex items-center justify-center bg-navy/45 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-md animate-scale-in rounded-2xl border border-line bg-surface p-6 shadow-lift">
        <h2 id="confirm-modal-title" className="text-lg font-bold tracking-tight text-ink">
          {title}
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-muted">{description}</p>
        {children && <div className="mt-3">{children}</div>}
        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={onCancel}
            className="min-h-[44px] rounded-xl border border-line bg-surface px-4 py-2 text-sm font-semibold text-ink hover:bg-subtle disabled:opacity-50"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onConfirm}
            className={`min-h-[44px] rounded-xl px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 ${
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
  /** Text shown while the transcript is hidden. */
  hiddenTranscriptNote?: string;
}

export function AudioPlayer({
  audioPath,
  title = "Âm thanh Listening",
  transcript,
  showTranscript,
  hiddenTranscriptNote = "Bản ghi lời thoại được ẩn trong lúc làm bài và sẽ mở sau khi bạn nộp bài.",
}: AudioPlayerProps) {
  const src = audioPath ? mediaUrl("audio", audioPath) : null;

  return (
    <div data-testid="audio-player" className="rounded-xl border border-line bg-surface p-4">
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
        <p className="mt-2 text-xs text-muted">{hiddenTranscriptNote}</p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Gap markers
// ---------------------------------------------------------------------------

const GAP_MARKER_RE = /\{\{\s*(\d+)\s*\}\}/g;

/** Render bank gap markers `{{n}}` as a visible numbered blank instead of raw braces. */
export function renderGapText(text: string | null | undefined): React.ReactNode {
  if (!text) return text ?? null;
  const parts: React.ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(GAP_MARKER_RE)) {
    const start = m.index ?? 0;
    if (start > last) parts.push(text.slice(last, start));
    parts.push(
      <span
        key={`gap-${start}`}
        data-testid="gap-marker"
        className="mx-0.5 inline-block min-w-[3.25rem] border-b-2 border-ink/50 px-1 text-center font-mono text-xs font-bold text-accent"
      >
        ({m[1]})
      </span>,
    );
    last = start + m[0].length;
  }
  if (last === 0) return text;
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

// ---------------------------------------------------------------------------
// Shared question-group stimulus (notes / table / summary / prompt box)
// ---------------------------------------------------------------------------

export interface SharedStimulus {
  format?: string | null;
  title?: string | null;
  body?: string | null;
  table?: { headers?: string[]; rows?: string[][] } | null;
}

export function SharedStimulusView({ stimulus }: { stimulus: SharedStimulus | null }) {
  if (!stimulus) return null;
  const tbl = stimulus.table;
  return (
    <div data-testid="shared-stimulus" className="rounded-md border border-line bg-paper p-3.5 text-sm text-ink">
      {stimulus.title && <div className="mb-1.5 font-semibold text-ink">{stimulus.title}</div>}
      {stimulus.body && (
        <p className="whitespace-pre-wrap leading-relaxed text-ink">{renderGapText(stimulus.body)}</p>
      )}
      {tbl && Array.isArray(tbl.headers) && tbl.headers.length > 0 && (
        <div className="mt-2 overflow-x-auto rounded border border-line bg-surface">
          <table className="min-w-full border-collapse text-left text-xs">
            <thead className="bg-subtle text-ink">
              <tr>
                {tbl.headers.map((h, idx) => (
                  <th key={idx} className="border-b border-line px-3 py-2 font-semibold">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {(tbl.rows ?? []).map((row, rIdx) => (
                <tr key={rIdx}>
                  {tbl.headers!.map((_, cIdx) => (
                    <td key={cIdx} className="px-3 py-2 text-ink">
                      {renderGapText(row[cIdx] ?? "")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** Human-readable topic label from a bank slug ("ice_harvesting_trade" -> "Ice harvesting trade"). */
export function formatTopicLabel(topic: string): string {
  const s = topic.replace(/_/g, " ").trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : topic;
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
    <div data-testid="data-table-viewer" className="space-y-4 rounded-xl border border-line bg-surface p-4">
      <div className="text-sm font-semibold text-ink">{title}</div>

      {chartImage && (
        <div className="overflow-hidden rounded-xl border border-line bg-white p-2">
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
            <div className="overflow-x-auto rounded-xl border border-line">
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
      className="rounded-xl border border-accent/20 bg-accent-soft/60 p-4 text-xs"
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
                        : "animate-pulse bg-accent"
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

  // Which account the panel currently belongs to; replies for a previous account are dropped.
  const ownerRef = useRef<string | null>(activeAccount?.user_id ?? null);
  ownerRef.current = activeAccount?.user_id ?? null;

  // Reset conversation transcript when switching demo accounts so RBAC context stays clean.
  useEffect(() => {
    setMessages([]);
    setSending(false);
  }, [activeAccount?.user_id]);

  if (!open) return null;

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || sending) return;

    const owner = ownerRef.current;
    setMessages((prev) => [...prev, { role: "user", text: trimmed }]);
    setInput("");
    setSending(true);
    try {
      const res = await sendMessage(trimmed, createRunId());
      if (ownerRef.current !== owner) return; // account switched while waiting: never leak the reply
      const reply =
        (typeof res.reply_vi === "string" && res.reply_vi) ||
        (typeof res.reply === "string" && res.reply) ||
        JSON.stringify(res);
      setMessages((prev) => [...prev, { role: "assistant", text: reply }]);
    } catch (err) {
      if (ownerRef.current !== owner) return;
      const text =
        err instanceof ApiError
          ? `${err.message_vi} (${err.error_code})`
          : "Không thể kết nối Trợ lý AI. Vui lòng thử lại.";
      setMessages((prev) => [...prev, { role: "error", text }]);
    } finally {
      if (ownerRef.current === owner) setSending(false);
    }
  };

  return (
    <aside
      aria-label="Trợ lý AI"
      data-testid="assistant-panel"
      className="fixed bottom-0 right-0 top-0 z-40 flex w-full max-w-sm animate-slide-in-right flex-col border-l border-line bg-surface shadow-lift"
    >
      <div className="flex items-center justify-between px-4 py-4 text-white [background-image:var(--gradient-shell)]">
        <div>
          <div className="text-sm font-bold">Trợ lý Hội thoại IELTS</div>
          <div className="text-xs text-[#cfe0ec]">
            {activeAccount
              ? `${displayName(activeAccount)} · ${activeAccount.role === "teacher" ? "Giáo viên" : "Học viên"}`
              : "Chưa chọn tài khoản"}
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="min-h-[36px] rounded-lg border border-white/30 px-3 py-1.5 text-xs font-semibold text-white hover:border-white/60 hover:bg-white/10"
        >
          Đóng
        </button>
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {messages.length === 0 && (
          <div className="rounded-xl border border-dashed border-line bg-paper p-3.5 text-xs leading-relaxed text-muted">
            Hỏi về lịch sử luyện tập, điểm yếu hiện tại, tiến độ kế hoạch học tập hoặc tra cứu bài
            tập trong phạm vi quyền tài khoản hiện tại.
          </div>
        )}
        {messages.map((msg, idx) => (
          <div
            key={idx}
            className={`animate-fade-up rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
              msg.role === "user"
                ? "ml-6 rounded-br-md bg-accent text-white"
                : msg.role === "error"
                  ? "border border-red-300 bg-red-50 text-red-900"
                  : "mr-4 rounded-bl-md border border-line bg-paper text-ink"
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
            className="min-h-[44px] flex-1 rounded-xl border border-line bg-paper px-3 py-2 text-sm text-ink placeholder:text-muted focus:border-accent focus:outline-none disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={sending || !activeAccount || input.trim().length === 0}
            className="min-h-[44px] rounded-xl bg-accent px-4 py-2 text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
          >
            Gửi
          </button>
        </div>
      </form>
    </aside>
  );
}

// ---------------------------------------------------------------------------
// PageErrorBoundary: one broken page must never blank the whole app
// ---------------------------------------------------------------------------

interface PageErrorBoundaryProps {
  children: React.ReactNode;
  /** Changing this key (e.g. tab + account) clears a previous error. */
  resetKey?: string;
}

interface PageErrorBoundaryState {
  error: Error | null;
}

export class PageErrorBoundary extends React.Component<PageErrorBoundaryProps, PageErrorBoundaryState> {
  state: PageErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): PageErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error): void {
    console.error("PageErrorBoundary caught a render error:", error);
  }

  componentDidUpdate(prevProps: PageErrorBoundaryProps): void {
    if (prevProps.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  render(): React.ReactNode {
    if (this.state.error) {
      return (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-4 text-sm text-red-900">
          <p className="font-semibold">Trang này gặp lỗi hiển thị.</p>
          <p className="mt-1">Dữ liệu của bạn không bị mất. Hãy bấm "Thử lại" hoặc chuyển sang tab khác.</p>
          <button
            type="button"
            onClick={() => this.setState({ error: null })}
            className="mt-3 rounded-md bg-red-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-red-800"
          >
            Thử lại
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

// ---------------------------------------------------------------------------
// Browser storage helper (safe across private mode & Node 22+ jsdom stubs)
// ---------------------------------------------------------------------------

const fallbackStorage = new Map<string, string>();

function hasNativeStorage(): boolean {
  try {
    return typeof window !== "undefined" && typeof window.localStorage?.getItem === "function";
  } catch {
    return false;
  }
}

export function readStorage(key: string): string | null {
  if (hasNativeStorage()) {
    try {
      return window.localStorage.getItem(key);
    } catch {
      /* storage blocked */
    }
  }
  return fallbackStorage.get(key) ?? null;
}

export function writeStorage(key: string, value: string): void {
  if (hasNativeStorage()) {
    try {
      window.localStorage.setItem(key, value);
      return;
    } catch {
      /* storage blocked */
    }
  }
  fallbackStorage.set(key, value);
}

export function removeStorage(key: string): void {
  if (hasNativeStorage()) {
    try {
      window.localStorage.removeItem(key);
    } catch {
      /* storage blocked */
    }
  }
  fallbackStorage.delete(key);
}

export function clearStorage(): void {
  if (hasNativeStorage()) {
    try {
      window.localStorage.clear();
    } catch {
      /* storage blocked */
    }
  }
  fallbackStorage.clear();
}

// ---------------------------------------------------------------------------
// Browser Web Speech widgets (0-quota TTS read-aloud & Mic dictation)
// ---------------------------------------------------------------------------

export function SpeakTextButton({
  text,
  label = "Nghe câu hỏi",
}: {
  text: string;
  label?: string;
}) {
  const [speaking, setSpeaking] = useState(false);
  const canSpeak =
    typeof window !== "undefined" &&
    "speechSynthesis" in window &&
    typeof window.SpeechSynthesisUtterance === "function";

  useEffect(() => {
    return () => {
      try {
        window.speechSynthesis?.cancel?.();
      } catch {
        /* ignore */
      }
    };
  }, []);

  const handleToggle = () => {
    if (!canSpeak || !text.trim()) return;
    try {
      if (speaking) {
        window.speechSynthesis.cancel();
        setSpeaking(false);
        return;
      }
      window.speechSynthesis.cancel();
      const utter = new window.SpeechSynthesisUtterance(text.trim());
      utter.lang = "en-GB";
      utter.rate = 0.95;
      utter.onend = () => setSpeaking(false);
      utter.onerror = () => setSpeaking(false);
      setSpeaking(true);
      window.speechSynthesis.speak(utter);
    } catch {
      setSpeaking(false);
    }
  };

  return (
    <button
      type="button"
      data-testid="speak-text-btn"
      disabled={!canSpeak || !text.trim()}
      onClick={handleToggle}
      title={
        canSpeak
          ? "Đọc câu hỏi bằng giọng tiếng Anh trên trình duyệt"
          : "Trình duyệt hiện tại chưa hỗ trợ đọc giọng nói (hãy mở bằng Chrome hoặc Edge)"
      }
      className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[11px] font-semibold transition-colors disabled:opacity-45 ${
        speaking
          ? "border-accent bg-accent text-white"
          : "border-line bg-surface text-ink hover:border-accent hover:text-accent"
      }`}
    >
      <svg aria-hidden="true" viewBox="0 0 24 24" className="h-3.5 w-3.5 fill-none stroke-current stroke-2">
        <path strokeLinecap="round" strokeLinejoin="round" d="M11 5L6 9H3v6h3l5 4V5zm4.5 3.5a5 5 0 010 7m2.8-9.8a9 9 0 010 12.6" />
      </svg>
      <span>{speaking ? "Dừng đọc" : label}</span>
    </button>
  );
}

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  readonly isFinal: boolean;
  readonly length: number;
  [index: number]: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  readonly resultIndex?: number;
  readonly results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: ((ev: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

// shortcut: browser Web Speech API (Chrome/Edge), upgrade to server Whisper/Gemini STT when acoustic Pronunciation scoring is needed
export function VoiceDictationButton({
  value,
  onChange,
  disabled = false,
}: {
  value: string;
  onChange: (next: string) => void;
  disabled?: boolean;
}) {
  const [listening, setListening] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const recRef = useRef<SpeechRecognitionLike | null>(null);
  const baseTextRef = useRef("");
  const finalChunkRef = useRef("");
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  const Ctor = getSpeechRecognitionCtor();

  useEffect(() => {
    if (disabled && recRef.current) {
      try {
        recRef.current.stop();
      } catch {
        /* ignore */
      }
    }
  }, [disabled]);

  useEffect(() => {
    return () => {
      try {
        recRef.current?.stop();
      } catch {
        /* ignore */
      }
      recRef.current = null;
    };
  }, []);

  const handleToggle = () => {
    if (!Ctor || disabled) return;
    if (listening && recRef.current) {
      try {
        recRef.current.stop();
      } catch {
        setListening(false);
      }
      return;
    }

    setVoiceError(null);
    baseTextRef.current = value.trim();
    finalChunkRef.current = "";

    try {
      const rec = new Ctor();
      rec.lang = "en-US";
      rec.continuous = true;
      rec.interimResults = true;
      rec.onresult = (ev: SpeechRecognitionEventLike) => {
        let interim = "";
        const startIdx = typeof ev.resultIndex === "number" ? ev.resultIndex : 0;
        for (let i = startIdx; i < ev.results.length; i += 1) {
          const res = ev.results[i];
          const piece = res?.[0]?.transcript ?? "";
          if (res?.isFinal) {
            finalChunkRef.current = [finalChunkRef.current.trim(), piece.trim()]
              .filter(Boolean)
              .join(" ");
          } else {
            interim = [interim.trim(), piece.trim()].filter(Boolean).join(" ");
          }
        }
        const combined = [baseTextRef.current, finalChunkRef.current, interim]
          .map((s) => s.trim())
          .filter(Boolean)
          .join(" ");
        onChangeRef.current(combined);
      };
      rec.onerror = (ev) => {
        const code = ev?.error ?? "";
        if (code === "not-allowed" || code === "service-not-allowed") {
          setVoiceError("Chưa cấp quyền Micro cho trình duyệt.");
        } else if (code === "no-speech") {
          setVoiceError("Không nghe rõ giọng nói, hãy thử lại.");
        } else if (code !== "aborted") {
          setVoiceError("Thu giọng nói bị gián đoạn, bạn có thể thử lại hoặc gõ trực tiếp.");
        }
        setListening(false);
      };
      rec.onend = () => {
        recRef.current = null;
        setListening(false);
      };
      recRef.current = rec;
      setListening(true);
      rec.start();
    } catch {
      setListening(false);
      setVoiceError("Không thể mở Micro trên trình duyệt này.");
    }
  };

  return (
    <div className="inline-flex flex-wrap items-center gap-2">
      <button
        type="button"
        data-testid="voice-dictation-btn"
        disabled={disabled || !Ctor}
        onClick={handleToggle}
        title={
          Ctor
            ? "Nói tiếng Anh vào Micro để chuyển thành văn bản"
            : "Trình duyệt chưa hỗ trợ nhận giọng nói trực tiếp (hãy mở bằng Chrome hoặc Edge)"
        }
        className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-semibold transition-colors disabled:opacity-45 ${
          listening
            ? "border-red-500 bg-red-50 text-red-800"
            : "border-line bg-paper text-ink hover:border-accent hover:text-accent"
        }`}
      >
        <svg aria-hidden="true" viewBox="0 0 24 24" className="h-3.5 w-3.5 fill-none stroke-current stroke-2">
          <path strokeLinecap="round" strokeLinejoin="round" d="M12 3a3 3 0 00-3 3v5a3 3 0 006 0V6a3 3 0 00-3-3zm-6.5 8a6.5 6.5 0 0013 0M12 17.5V21" />
        </svg>
        <span>{listening ? "Đang nghe... (bấm dừng)" : "Nói bằng Micro"}</span>
      </button>
      {voiceError && (
        <span role="status" className="text-[11px] font-medium text-red-700">
          {voiceError}
        </span>
      )}
    </div>
  );
}
