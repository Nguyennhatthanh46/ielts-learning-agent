import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  BankItemDetail,
  DemoAccount,
  PlacementResult,
  PlacementSessionDTO,
  Skill,
  api,
  createRunId,
} from "./api";
import {
  AgentProgressStepper,
  AudioPlayer,
  ConfirmModal,
  NavTab,
  ScoreBadge,
  SharedStimulusView,
  SpeakTextButton,
  TimerBar,
  VoiceDictationButton,
  readStorage,
  removeStorage,
  renderGapText,
  writeStorage,
} from "./components";
import type { SharedStimulus } from "./components";
import { countWords } from "./textParity";

export interface PlacementPageProps {
  activeAccount: DemoAccount | null;
  onNavigateTab?: (tab: NavTab) => void;
}

type ConfirmKind =
  | "submit_rl"
  | "submit_writing"
  | "finish_speaking"
  | "skip"
  | "cancel_restart";

const PHASES: Array<{ id: Skill; label: string; subtitle: string }> = [
  { id: "reading", label: "1. Reading", subtitle: "2 – 3 cụm thích ứng" },
  { id: "listening", label: "2. Listening", subtitle: "2 – 3 cụm âm thanh" },
  { id: "writing", label: "3. Writing", subtitle: "Bài viết ngắn ≥ 100 từ" },
  { id: "speaking", label: "4. Speaking", subtitle: "Phỏng vấn Part 1 (4 – 6 câu)" },
];

const SKILL_TITLE: Record<Skill, string> = {
  reading: "Reading",
  listening: "Listening",
  writing: "Writing",
  speaking: "Speaking",
};

const CONFIDENCE_VI: Record<"low" | "medium" | "high", { label: string; badgeClass: string }> = {
  high: { label: "Cao (±0.5)", badgeClass: "bg-emerald-100 text-emerald-900" },
  medium: { label: "Trung bình (±1.0)", badgeClass: "bg-accent-soft text-accent" },
  low: { label: "Thấp (±1.5)", badgeClass: "bg-amber-100 text-amber-950" },
};

const DIFFICULTY_VI: Record<string, string> = {
  low: "Cơ bản (4.0 – 5.0)",
  mid: "Trung cấp (5.5 – 6.0)",
  high: "Nâng cao (6.5 – 8.0)",
};

interface NormalizedOption {
  key: string;
  text: string;
}

interface NormalizedQuestion {
  question_number: number;
  question_type: string;
  prompt: string;
  options: NormalizedOption[] | null;
  word_limit: number | null;
}

interface NormalizedGroup {
  group_id: string;
  question_type: string;
  instruction: string | null;
  word_limit: number | null;
  shared_options: NormalizedOption[] | null;
  shared_stimulus: SharedStimulus | null;
  questions: NormalizedQuestion[];
}

interface NormalizedParagraph {
  id: string;
  label: string | null;
  text: string;
}

function normalizeOptions(raw: unknown): NormalizedOption[] | null {
  if (!Array.isArray(raw) || raw.length === 0) return null;
  const out: NormalizedOption[] = [];
  for (const item of raw) {
    if (typeof item === "string" && item.trim()) {
      out.push({ key: item.trim(), text: item.trim() });
    } else if (item && typeof item === "object") {
      const obj = item as Record<string, unknown>;
      const key = String(obj.key ?? obj.value ?? "").trim();
      const text = String(obj.text ?? obj.label ?? key).trim();
      if (key) {
        out.push({ key, text });
      }
    }
  }
  return out.length > 0 ? out : null;
}

function extractRlContent(item: BankItemDetail): {
  title: string;
  audioPath: string | null;
  paragraphs: NormalizedParagraph[];
  groups: NormalizedGroup[];
} {
  const content = item.content ?? {};
  const passages = Array.isArray(content.passages) ? content.passages : [];
  const parts = Array.isArray(content.parts) ? content.parts : [];
  const sections = (passages.length > 0 ? passages : parts) as Array<Record<string, unknown>>;
  const firstSec = sections[0] ?? {};

  const title = String(firstSec.title ?? content.title ?? item.topic ?? item.item_id);
  const audioPath =
    typeof content.audio_path === "string" && content.audio_path
      ? content.audio_path
      : typeof firstSec.audio_path === "string" && firstSec.audio_path
        ? firstSec.audio_path
        : null;

  const paragraphs: NormalizedParagraph[] = [];
  if (Array.isArray(firstSec.paragraphs)) {
    for (const [idx, p] of firstSec.paragraphs.entries()) {
      if (p && typeof p === "object") {
        const po = p as Record<string, unknown>;
        if (typeof po.text === "string" && po.text.trim()) {
          paragraphs.push({
            id: String(po.id ?? idx + 1),
            label: typeof po.label === "string" && po.label.trim() ? po.label.trim() : null,
            text: po.text,
          });
        }
      }
    }
  } else if (typeof content.text === "string" && content.text.trim()) {
    paragraphs.push({ id: "1", label: null, text: content.text });
  }

  const groups: NormalizedGroup[] = [];
  if (Array.isArray(firstSec.question_groups) && firstSec.question_groups.length > 0) {
    for (const [gIdx, rawGrp] of firstSec.question_groups.entries()) {
      if (!rawGrp || typeof rawGrp !== "object") continue;
      const grp = rawGrp as Record<string, unknown>;
      const grpType = String(grp.question_type ?? item.question_type);
      const grpWordLimit = typeof grp.word_limit === "number" ? grp.word_limit : null;
      const sharedOpts = normalizeOptions(grp.shared_options);
      const rawQs = Array.isArray(grp.questions) ? grp.questions : [];
      const questions: NormalizedQuestion[] = rawQs
        .filter((q): q is Record<string, unknown> => Boolean(q && typeof q === "object"))
        .map((q, qIdx) => ({
          question_number: Number(q.question_number ?? qIdx + 1),
          question_type: String(q.question_type ?? grpType),
          prompt: String(q.prompt ?? ""),
          options: normalizeOptions(q.options) ?? sharedOpts,
          word_limit:
            typeof q.word_limit === "number" ? q.word_limit : grpWordLimit,
        }));

      groups.push({
        group_id: String(grp.group_id ?? `G${gIdx + 1}`),
        question_type: grpType,
        instruction: typeof grp.instruction === "string" ? grp.instruction : null,
        word_limit: grpWordLimit,
        shared_options: sharedOpts,
        shared_stimulus:
          grp.shared_stimulus && typeof grp.shared_stimulus === "object"
            ? (grp.shared_stimulus as SharedStimulus)
            : null,
        questions,
      });
    }
  } else if (Array.isArray(content.questions)) {
    const questions: NormalizedQuestion[] = content.questions
      .filter((q): q is Record<string, unknown> => Boolean(q && typeof q === "object"))
      .map((q, qIdx) => ({
        question_number: Number(q.question_number ?? qIdx + 1),
        question_type: String(q.question_type ?? item.question_type),
        prompt: String(q.prompt ?? ""),
        options: normalizeOptions(q.options),
        word_limit: typeof q.word_limit === "number" ? q.word_limit : null,
      }));
    groups.push({
      group_id: "G1",
      question_type: item.question_type,
      instruction: null,
      word_limit: null,
      shared_options: null,
      shared_stimulus: null,
      questions,
    });
  }

  return { title, audioPath, paragraphs, groups };
}

function PlacementResultView({
  result,
  onStartNew,
  onNavigateTab,
  busy,
}: {
  result: PlacementResult;
  onStartNew: () => void;
  onNavigateTab?: (tab: NavTab) => void;
  busy: boolean;
}) {
  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-line bg-surface p-6">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-line pb-4">
          <div>
            <h1 className="text-xl font-bold text-ink">Kết quả Kiểm tra đầu vào 4 kỹ năng</h1>
            <p className="mt-1 text-sm text-muted">
              Mã phiên: <span className="font-mono text-ink">{result.session_id}</span> · Đã trả lời{" "}
              <span className="font-semibold text-ink tabular-nums">{result.items_answered}</span> /
              30 câu Reading & Listening.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {onNavigateTab && (
              <button
                type="button"
                onClick={() => onNavigateTab("plan")}
                className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-white hover:bg-accent-hover"
              >
                Xem Kế hoạch & Tiến độ
              </button>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={onStartNew}
              className="rounded-md border border-line bg-paper px-4 py-2 text-sm font-medium text-ink hover:bg-subtle disabled:opacity-50"
            >
              Làm bài kiểm tra mới
            </button>
          </div>
        </div>

        <div className="mt-5 grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <ScoreBadge
              status="scored"
              band={result.overall_estimate}
              scoreSource="ai_estimated"
              disclaimer={result.disclaimer}
              label="Ước lượng trình độ tổng thể (Overall Estimate)"
            />
            {result.overall_estimate === null && (
              <p className="mt-2 text-xs text-muted">
                Lưu ý: Điểm Overall chỉ được tính khi hoàn thành đánh giá đủ cả 4 kỹ năng.
              </p>
            )}
          </div>

          <div className="flex flex-col justify-between rounded-lg border border-line bg-paper p-4 lg:col-span-5">
            <div>
              <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">
                Kỹ năng ưu tiên đề xuất
              </h2>
              {result.recommended_focus.length > 0 ? (
                <div
                  data-testid="recommended-focus-list"
                  className="mt-2 flex flex-wrap gap-2"
                >
                  {result.recommended_focus.map((sk) => (
                    <span
                      key={sk}
                      className="inline-flex items-center rounded-md border border-accent/30 bg-accent-soft px-3 py-1 text-sm font-semibold text-accent"
                    >
                      {SKILL_TITLE[sk]}
                    </span>
                  ))}
                </div>
              ) : (
                <p className="mt-2 text-sm text-muted">Chưa có đề xuất ưu tiên.</p>
              )}
            </div>

            {result.path.length > 0 && (
              <div className="mt-4 border-t border-line pt-3">
                <div className="text-xs font-medium text-muted">Lộ trình cụm thích ứng</div>
                <div className="mt-1 font-mono text-xs text-ink">
                  {result.path.join(" → ")}
                </div>
              </div>
            )}
          </div>
        </div>
      </section>

      <section aria-label="Chi tiết ước lượng từng kỹ năng" className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {result.skills.map((sk) => {
          const conf = CONFIDENCE_VI[sk.confidence];
          return (
            <article
              key={sk.skill}
              className="flex flex-col justify-between rounded-xl border border-line bg-surface p-5"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-base font-bold text-ink">{SKILL_TITLE[sk.skill]}</h2>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                      sk.assessed ? conf.badgeClass : "bg-subtle text-muted"
                    }`}
                  >
                    {sk.assessed ? `Độ tin cậy: ${conf.label}` : "Chưa đánh giá"}
                  </span>
                </div>

                <div className="mt-3 flex items-baseline gap-3">
                  <span className="text-2xl font-bold text-ink tabular-nums">
                    {sk.assessed && sk.band_estimate !== null
                      ? `Band ${sk.band_estimate.toFixed(1)}`
                      : "Chưa đánh giá"}
                  </span>
                  {sk.assessed && (
                    <span className="text-xs text-muted tabular-nums">
                      Khoảng ước lượng: {sk.band_range[0].toFixed(1)} – {sk.band_range[1].toFixed(1)}
                    </span>
                  )}
                </div>

                <p className="mt-3 text-sm leading-relaxed text-muted">{sk.evidence}</p>
              </div>
            </article>
          );
        })}
      </section>
    </div>
  );
}

export function PlacementPage({ activeAccount, onNavigateTab }: PlacementPageProps) {
  const [session, setSession] = useState<PlacementSessionDTO | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const errorRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!errorMessage) return;
    // Optional calls: jsdom (Vitest) does not implement scrollIntoView.
    errorRef.current?.scrollIntoView?.({ behavior: "smooth", block: "center" });
    errorRef.current?.focus?.({ preventScroll: true });
  }, [errorMessage]);
  const [recoveredNotice, setRecoveredNotice] = useState(false);

  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [essayText, setEssayText] = useState("");
  const [speakingInput, setSpeakingInput] = useState("");
  const [confirmKind, setConfirmKind] = useState<ConfirmKind | null>(null);
  const [initialElapsed, setInitialElapsed] = useState(0);
  const elapsedRef = useRef(0);

  const isTeacher = activeAccount?.role === "teacher";
  const userId = activeAccount?.user_id ?? null;

  const pageTopRef = useRef<HTMLDivElement | null>(null);
  const lastStepKeyRef = useRef<string | null>(null);

  const stepKey = session
    ? `${session.session_id}:${session.current_phase}:${session.current_item?.item_id ?? session.speaking_state?.current_question_index ?? ""}`
    : null;
  const draftStorageKey = userId && stepKey ? `ila.placement.draft.${userId}.${stepKey}` : null;
  const timerStorageKey =
    userId && session ? `ila.placement.timer.${userId}.${session.session_id}` : null;
  const resultStorageKey = userId ? `ila.placement.lastResult.${userId}` : null;

  const handleTimerTick = useCallback(
    (sec: number) => {
      elapsedRef.current = sec;
      if (timerStorageKey) writeStorage(timerStorageKey, String(sec));
    },
    [timerStorageKey],
  );

  // Restore or reset per-step inputs during render when the step changes, so the new questions and
  // restored/cleared inputs appear together without wiping an answer picked right after render.
  const [inputsStepKey, setInputsStepKey] = useState<string | null>(null);
  if (inputsStepKey !== stepKey) {
    setInputsStepKey(stepKey);
    let restored: {
      answers?: Record<string, string>;
      essayText?: string;
      speakingInput?: string;
    } | null = null;
    if (draftStorageKey) {
      const raw = readStorage(draftStorageKey);
      if (raw) {
        try {
          restored = JSON.parse(raw) as {
            answers?: Record<string, string>;
            essayText?: string;
            speakingInput?: string;
          };
        } catch {
          restored = null;
        }
      }
    }
    setAnswers(restored?.answers && typeof restored.answers === "object" ? restored.answers : {});
    setEssayText(typeof restored?.essayText === "string" ? restored.essayText : "");
    setSpeakingInput(typeof restored?.speakingInput === "string" ? restored.speakingInput : "");
  }

  // Restore elapsed seconds for the active session across F5 reloads.
  const [timerSessionKey, setTimerSessionKey] = useState<string | null>(null);
  if (timerSessionKey !== timerStorageKey) {
    setTimerSessionKey(timerStorageKey);
    const savedSec = timerStorageKey ? Number(readStorage(timerStorageKey)) : 0;
    const validSec = Number.isFinite(savedSec) && savedSec > 0 ? Math.floor(savedSec) : 0;
    elapsedRef.current = validSec;
    setInitialElapsed(validSec);
  }

  useEffect(() => {
    if (!draftStorageKey || session?.status !== "in_progress") return;
    writeStorage(draftStorageKey, JSON.stringify({ answers, essayText, speakingInput }));
  }, [answers, draftStorageKey, essayText, session?.status, speakingInput]);

  useEffect(() => {
    if (session?.status === "completed" && session.result && resultStorageKey) {
      writeStorage(resultStorageKey, JSON.stringify(session));
      if (timerStorageKey) removeStorage(timerStorageKey);
    }
  }, [resultStorageKey, session, timerStorageKey]);

  // Bring a newly opened step into view (not on first load).
  useEffect(() => {
    if (lastStepKeyRef.current !== null && stepKey !== null && stepKey !== lastStepKeyRef.current) {
      pageTopRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    }
    lastStepKeyRef.current = stepKey;
  }, [stepKey]);

  // Load or recover active placement session when learner account changes
  useEffect(() => {
    if (!activeAccount || isTeacher) {
      setSession(null);
      setLoading(false);
      setRecoveredNotice(false);
      setErrorMessage(null);
      return;
    }

    let mounted = true;
    setLoading(true);
    setErrorMessage(null);
    setRecoveredNotice(false);

    api
      .getActivePlacement()
      .then((active) => {
        if (!mounted) return;
        if (active) {
          setSession(active);
          setRecoveredNotice(active.status === "in_progress");
          return;
        }
        const rawCompleted = resultStorageKey ? readStorage(resultStorageKey) : null;
        if (rawCompleted) {
          try {
            const parsed = JSON.parse(rawCompleted) as PlacementSessionDTO;
            if (parsed?.status === "completed" && parsed.result) {
              setSession(parsed);
              setRecoveredNotice(false);
              return;
            }
          } catch {
            /* ignore corrupt cache */
          }
        }
        setSession(null);
        setRecoveredNotice(false);
      })
      .catch((err) => {
        if (!mounted) return;
        setErrorMessage(
          err instanceof ApiError ? err.message_vi : "Không thể tải trạng thái phiên kiểm tra đầu vào.",
        );
      })
      .finally(() => {
        if (mounted) setLoading(false);
      });

    return () => {
      mounted = false;
    };
  }, [activeAccount?.user_id, isTeacher]);

  const runMutation = useCallback(
    async (fn: (runId: string) => Promise<PlacementSessionDTO>) => {
      const runId = createRunId();
      setBusy(true);
      setActiveRunId(runId);
      setErrorMessage(null);
      try {
        const next = await fn(runId);
        setSession(next);
        if (next.status !== "in_progress") {
          setRecoveredNotice(false);
        }
        return next;
      } catch (err) {
        setErrorMessage(
          err instanceof ApiError ? err.message_vi : "Thao tác thất bại, vui lòng thử lại.",
        );
        return null;
      } finally {
        setBusy(false);
      }
    },
    [],
  );

  const handleStartNew = useCallback(async () => {
    elapsedRef.current = 0;
    setInitialElapsed(0);
    if (resultStorageKey) removeStorage(resultStorageKey);
    if (timerStorageKey) removeStorage(timerStorageKey);
    if (draftStorageKey) removeStorage(draftStorageKey);
    setRecoveredNotice(false);
    await runMutation((runId) => api.startPlacement(runId));
  }, [draftStorageKey, resultStorageKey, runMutation, timerStorageKey]);

  const handleConfirmAction = useCallback(async () => {
    if (!session || !confirmKind) return;
    const currentKind = confirmKind;

    if (currentKind === "submit_rl") {
      const prevDraft = draftStorageKey;
      const next = await runMutation((runId) =>
        api.submitPlacementStep(session.session_id, { confirmed: true, answers }, runId),
      );
      if (next && prevDraft) removeStorage(prevDraft);
    } else if (currentKind === "submit_writing") {
      const prevDraft = draftStorageKey;
      const next = await runMutation((runId) =>
        api.submitPlacementStep(session.session_id, { confirmed: true, essay_text: essayText }, runId),
      );
      if (next && prevDraft) removeStorage(prevDraft);
    } else if (currentKind === "finish_speaking") {
      const prevDraft = draftStorageKey;
      const next = await runMutation((runId) =>
        api.submitPlacementStep(session.session_id, { confirmed: true, finish_speaking: true }, runId),
      );
      if (next && prevDraft) removeStorage(prevDraft);
    } else if (currentKind === "skip") {
      const prevDraft = draftStorageKey;
      const next = await runMutation((runId) => api.skipPlacementSkill(session.session_id, runId));
      if (next && prevDraft) removeStorage(prevDraft);
    } else if (currentKind === "cancel_restart") {
      const runId = createRunId();
      setBusy(true);
      setActiveRunId(runId);
      setErrorMessage(null);
      if (draftStorageKey) removeStorage(draftStorageKey);
      if (timerStorageKey) removeStorage(timerStorageKey);
      if (resultStorageKey) removeStorage(resultStorageKey);
      try {
        const cancelled = await api.cancelPlacementSession(session.session_id, runId);
        setSession(cancelled);
        elapsedRef.current = 0;
        setInitialElapsed(0);
        const nextRunId = createRunId();
        setActiveRunId(nextRunId);
        const fresh = await api.startPlacement(nextRunId);
        setSession(fresh);
        setRecoveredNotice(false);
      } catch (err) {
        setErrorMessage(
          err instanceof ApiError ? err.message_vi : "Không thể hủy và khởi tạo lại phiên kiểm tra.",
        );
      } finally {
        setBusy(false);
      }
    }
    setConfirmKind(null);
  }, [answers, confirmKind, draftStorageKey, essayText, resultStorageKey, runMutation, session, timerStorageKey]);

  const handleSendSpeakingAnswer = useCallback(async () => {
    if (!session || !speakingInput.trim()) return;
    const text = speakingInput;
    const prevDraft = draftStorageKey;
    const next = await runMutation((runId) =>
      api.submitPlacementStep(
        session.session_id,
        { confirmed: true, speaking_answer: text },
        runId,
      ),
    );
    if (next) {
      if (prevDraft) removeStorage(prevDraft);
      setSpeakingInput("");
    }
  }, [draftStorageKey, runMutation, session, speakingInput]);

  const rlData = useMemo(() => {
    if (
      !session?.current_item ||
      (session.current_phase !== "reading" && session.current_phase !== "listening")
    ) {
      return null;
    }
    return extractRlContent(session.current_item);
  }, [session?.current_item, session?.current_phase]);

  const writingWordCount = useMemo(() => countWords(essayText), [essayText]);
  const speakingWordCount = useMemo(() => countWords(speakingInput), [speakingInput]);

  if (!activeAccount) {
    return (
      <section className="rounded-xl border border-line bg-surface p-6 text-sm text-muted">
        Đang khởi tạo tài khoản học viên...
      </section>
    );
  }

  if (isTeacher) {
    return (
      <section className="rounded-xl border border-line bg-surface p-6">
        <h1 className="text-xl font-bold text-ink">Kiểm tra đầu vào thích ứng (UC-01)</h1>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          Chức năng làm bài kiểm tra đầu vào chỉ dành cho tài khoản Học viên. Vui lòng chuyển sang tài
          khoản Học viên trên thanh công cụ phía trên để trải nghiệm bài kiểm tra, hoặc mở tab{" "}
          <strong className="text-ink">Giáo viên</strong> để thẩm định bài làm của lớp.
        </p>
      </section>
    );
  }

  if (loading) {
    return (
      <div
        role="status"
        aria-busy="true"
        aria-label="Đang tải phiên kiểm tra đầu vào"
        className="space-y-4 rounded-xl border border-line bg-surface p-6"
      >
        <div className="h-6 w-64 animate-pulse rounded bg-subtle" />
        <div className="h-4 w-96 max-w-full animate-pulse rounded bg-subtle" />
        <div className="h-32 w-full animate-pulse rounded bg-subtle" />
      </div>
    );
  }

  if (session?.status === "completed" && session.result) {
    return (
      <div className="space-y-4">
        {errorMessage && (
          <div ref={errorRef} tabIndex={-1} role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900">
            {errorMessage}
          </div>
        )}
        <PlacementResultView
          result={session.result}
          onStartNew={() => void handleStartNew()}
          onNavigateTab={onNavigateTab}
          busy={busy}
        />
      </div>
    );
  }

  // Landing screen (no active session or session was cancelled after skipping all 4 skills)
  if (!session || session.status === "cancelled") {
    return (
      <div className="space-y-4">
        {errorMessage && (
          <div ref={errorRef} tabIndex={-1} role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900">
            {errorMessage}
          </div>
        )}

        <section className="rounded-xl border border-line bg-surface p-6">
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-4">
            <h1 className="text-xl font-bold text-ink">
              Kiểm tra đầu vào thích ứng 4 kỹ năng (IELTS Academic)
            </h1>
            <span className="rounded-md bg-subtle px-2.5 py-1 font-mono text-xs font-medium text-muted">
              UC-01 · Tham khảo 30 – 40 phút
            </span>
          </div>

          {session?.status === "cancelled" && (
            <div
              role="status"
              className="mt-4 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
            >
              Phiên kiểm tra trước đã kết thúc ở trạng thái hủy (chưa có kỹ năng nào được đánh giá). Bạn
              có thể bắt đầu phiên mới bất kỳ lúc nào.
            </div>
          )}

          <p className="mt-4 max-w-3xl text-sm leading-relaxed text-muted">
            Bài kiểm tra ước lượng nhanh trình độ hiện tại của bạn qua 4 chặng tuần tự, sử dụng thuật
            toán định tuyến thích ứng <strong className="text-ink">Anchor-Shift</strong> cho Reading &
            Listening, một bài viết chẩn đoán ngắn và phần phỏng vấn Speaking Part 1. Đồng hồ chỉ đếm
            thời gian đã làm để tham khảo, không khóa hay thu bài tự động.
          </p>

          <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {PHASES.map((p) => (
              <div key={p.id} className="rounded-lg border border-line bg-paper p-3.5">
                <div className="text-sm font-bold text-ink">{p.label}</div>
                <div className="mt-1 text-xs text-muted">{p.subtitle}</div>
              </div>
            ))}
          </div>

          <div className="mt-6 flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleStartNew()}
              className="rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
            >
              {busy ? "Đang khởi tạo đề..." : "Bắt đầu kiểm tra đầu vào"}
            </button>
          </div>
        </section>

        {busy && <AgentProgressStepper runId={activeRunId} active={busy} />}
      </div>
    );
  }

  const activePhaseIndex = PHASES.findIndex((p) => p.id === session.current_phase);
  const confirmConfig: Record<
    ConfirmKind,
    { title: string; description: string; confirmLabel: string; danger?: boolean }
  > = {
    submit_rl: {
      title: "Xác nhận nộp cụm câu hỏi",
      description:
        "Sau khi nộp, hệ thống sẽ chấm tất định cụm này để điều chỉnh độ khó bước kế tiếp và bạn không thể sửa lại đáp án vừa nộp.",
      confirmLabel: "Xác nhận nộp",
    },
    submit_writing: {
      title: "Xác nhận nộp bài Writing",
      description: `Bài viết hiện có ${writingWordCount} từ (khuyến nghị ≥ 100 từ). Sau khi xác nhận, AI sẽ chấm chẩn đoán 4 tiêu chí Writing Task 2 và chuyển sang phần Speaking.`,
      confirmLabel: "Xác nhận nộp",
    },
    finish_speaking: {
      title: "Xác nhận chốt nộp phần Speaking",
      description:
        "Bạn đã trả lời đủ số câu tối thiểu để đánh giá Speaking đầu vào. Xác nhận kết thúc sớm phần phỏng vấn và tổng hợp kết quả 4 kỹ năng?",
      confirmLabel: "Xác nhận chốt điểm",
    },
    skip: {
      title: `Bỏ qua kỹ năng ${SKILL_TITLE[session.current_phase as Skill] ?? ""}?`,
      description:
        "Kỹ năng bị bỏ qua sẽ được ghi nhận là 'Chưa đánh giá' và điểm tổng thể (Overall) sẽ để trống. Nếu bỏ qua cả 4 kỹ năng, phiên kiểm tra sẽ tự động hủy.",
      confirmLabel: "Xác nhận bỏ qua",
    },
    cancel_restart: {
      title: "Hủy phiên hiện tại & làm lại từ đầu?",
      description:
        "Toàn bộ tiến trình đang làm dở của phiên này sẽ bị hủy không thể khôi phục và hệ thống sẽ mở một phiên kiểm tra mới.",
      confirmLabel: "Hủy & Làm lại mới",
      danger: true,
    },
  };

  const activeModal = confirmKind ? confirmConfig[confirmKind] : null;

  return (
    <div ref={pageTopRef} className="space-y-4">
      {errorMessage && (
        <div ref={errorRef} tabIndex={-1} role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900">
          {errorMessage}
        </div>
      )}

      {recoveredNotice && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-accent/30 bg-accent-soft px-4 py-3 text-sm text-ink"
        >
          <div>
            <strong className="font-semibold text-accent">Đã khôi phục phiên đang làm dở</strong>{" "}
            <span className="font-mono text-xs text-muted">({session.session_id})</span> — bạn có thể
            tiếp tục ngay phần{" "}
            <strong>{SKILL_TITLE[session.current_phase as Skill] ?? session.current_phase}</strong> hoặc
            hủy để làm lại từ đầu.
          </div>
          <button
            type="button"
            onClick={() => setRecoveredNotice(false)}
            className="rounded-md bg-accent px-3 py-1 text-xs font-semibold text-white hover:bg-accent-hover"
          >
            Tiếp tục làm bài
          </button>
        </div>
      )}

      {/* Top session control bar: 4-phase progress + count-up timer + skip/cancel */}
      <section className="space-y-4 rounded-xl border border-line bg-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-bold text-ink">
              Kiểm tra đầu vào thích ứng · {SKILL_TITLE[session.current_phase as Skill]}
            </h1>
            <p className="text-xs text-muted">
              Phiên <span className="font-mono">{session.session_id}</span>
              {session.current_item?.difficulty &&
              (session.current_phase === "reading" || session.current_phase === "listening")
                ? ` · Mức độ hiện tại: ${DIFFICULTY_VI[session.current_item.difficulty] ?? session.current_item.difficulty}`
                : ""}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => setConfirmKind("skip")}
              className="rounded-md border border-line bg-paper px-3 py-1.5 text-xs font-semibold text-ink hover:bg-subtle disabled:opacity-50"
            >
              Bỏ qua kỹ năng
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setConfirmKind("cancel_restart")}
              className="rounded-md border border-red-300 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-100 disabled:opacity-50"
            >
              Hủy & Làm lại
            </button>
          </div>
        </div>

        <ol aria-label="Các chặng kiểm tra đầu vào" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {PHASES.map((p, idx) => {
            const isCurrent = idx === activePhaseIndex;
            const isDone = idx < activePhaseIndex;
            return (
              <li
                key={p.id}
                aria-current={isCurrent ? "step" : undefined}
                className={`rounded-lg border px-3 py-2 text-xs ${
                  isCurrent
                    ? "border-accent bg-accent-soft font-semibold text-accent"
                    : isDone
                      ? "border-emerald-300 bg-emerald-50 text-emerald-900"
                      : "border-line bg-paper text-muted"
                }`}
              >
                <div>{p.label}</div>
                <div className="mt-0.5 text-[11px] opacity-80">
                  {isDone ? "Đã qua chặng" : isCurrent ? "Đang thực hiện" : p.subtitle}
                </div>
              </li>
            );
          })}
        </ol>

        <TimerBar
          key={session.session_id}
          countUp
          initialElapsedSeconds={initialElapsed}
          onTick={handleTimerTick}
          label="Thời gian đã làm (tham khảo 30 – 40 phút)"
        />
      </section>

      {busy && <AgentProgressStepper runId={activeRunId} active={busy} />}

      {/* Phase 1 & 2: Reading / Listening Cluster */}
      {(session.current_phase === "reading" || session.current_phase === "listening") && rlData && (
        <div
          className={`grid grid-cols-1 gap-5 ${
            session.current_phase === "reading" ? "lg:grid-cols-12" : ""
          }`}
        >
          {session.current_phase === "reading" ? (
            <section
              aria-label="Ngữ liệu bài đọc"
              className="rounded-xl border border-line bg-surface p-5 lg:col-span-7"
            >
              <h2 className="border-b border-line pb-3 text-base font-bold text-ink">
                {rlData.title}
              </h2>
              <div className="mt-4 space-y-3.5 text-sm leading-7 text-ink">
                {rlData.paragraphs.map((para) => (
                  <p key={para.id}>
                    {para.label && (
                      <span className="mr-2 inline-flex h-6 w-6 items-center justify-center rounded bg-subtle font-mono text-xs font-bold text-ink">
                        {para.label}
                      </span>
                    )}
                    {para.text}
                  </p>
                ))}
              </div>
            </section>
          ) : (
            <AudioPlayer
              audioPath={rlData.audioPath}
              title={`Nghe cụm Listening: ${rlData.title}`}
              showTranscript={false}
              hiddenTranscriptNote="Bài kiểm tra đầu vào không hiển thị bản ghi lời thoại. Hãy nghe kỹ để trả lời các câu hỏi bên dưới."
            />
          )}

          <section
            aria-label="Danh sách câu hỏi"
            className={`space-y-5 rounded-xl border border-line bg-surface p-5 ${
              session.current_phase === "reading" ? "lg:col-span-5" : ""
            }`}
          >
            {rlData.groups.map((grp) => (
              <div key={grp.group_id} className="space-y-3.5 border-b border-line pb-5 last:border-b-0 last:pb-0">
                {grp.instruction && (
                  <p className="rounded-md bg-subtle px-3 py-2 text-xs font-semibold leading-relaxed text-ink">
                    {grp.instruction}
                  </p>
                )}

                {grp.shared_options && grp.shared_options.length > 0 && (
                  <div className="rounded-md border border-line bg-paper p-3 text-xs">
                    <div className="mb-1.5 font-semibold text-muted">Danh sách lựa chọn:</div>
                    <ul className="space-y-1 text-ink">
                      {grp.shared_options.map((opt) => (
                        <li key={opt.key}>
                          <strong className="font-mono">{opt.key}.</strong> {opt.text}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <SharedStimulusView stimulus={grp.shared_stimulus} />

                <div className="space-y-4">
                  {grp.questions.map((q) => {
                    const qKey = String(q.question_number);
                    const val = answers[qKey] ?? "";
                    const isTfng = q.question_type === "true_false_not_given";
                    const isYnng = q.question_type === "yes_no_not_given";
                    const fixedChoices = isTfng
                      ? ["TRUE", "FALSE", "NOT GIVEN"]
                      : isYnng
                        ? ["YES", "NO", "NOT GIVEN"]
                        : null;

                    if (fixedChoices) {
                      return (
                        <fieldset
                          key={q.question_number}
                          className="rounded-lg border border-line bg-paper p-3.5"
                        >
                          <legend className="px-1 text-sm font-medium text-ink">
                            <span className="font-bold">Câu {q.question_number}.</span> {renderGapText(q.prompt)}
                          </legend>
                          <div className="mt-2 flex flex-wrap gap-2">
                            {fixedChoices.map((choice) => (
                              <label
                                key={choice}
                                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-semibold ${
                                  val === choice
                                    ? "border-accent bg-accent-soft text-accent"
                                    : "border-line bg-surface text-ink hover:bg-subtle"
                                }`}
                              >
                                <input
                                  type="radio"
                                  name={`plc-q-${q.question_number}`}
                                  value={choice}
                                  checked={val === choice}
                                  onChange={() =>
                                    setAnswers((prev) => ({ ...prev, [qKey]: choice }))
                                  }
                                  className="accent-accent"
                                />
                                <span>{choice}</span>
                              </label>
                            ))}
                          </div>
                        </fieldset>
                      );
                    }

                    if (grp.shared_options && grp.shared_options.length > 0) {
                      const selectId = `plc-select-${q.question_number}`;
                      return (
                        <div
                          key={q.question_number}
                          className="rounded-lg border border-line bg-paper p-3.5"
                        >
                          <label htmlFor={selectId} className="block text-sm font-medium text-ink">
                            <span className="font-bold">Câu {q.question_number}.</span> {renderGapText(q.prompt)}
                          </label>
                          <select
                            id={selectId}
                            value={val}
                            onChange={(e) =>
                              setAnswers((prev) => ({ ...prev, [qKey]: e.target.value }))
                            }
                            className="mt-2 w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
                          >
                            <option value="">-- Chọn đáp án --</option>
                            {grp.shared_options.map((opt) => (
                              <option key={opt.key} value={opt.key}>
                                {opt.key} — {opt.text}
                              </option>
                            ))}
                          </select>
                        </div>
                      );
                    }

                    if (q.options && q.options.length > 0) {
                      return (
                        <fieldset
                          key={q.question_number}
                          className="rounded-lg border border-line bg-paper p-3.5"
                        >
                          <legend className="px-1 text-sm font-medium text-ink">
                            <span className="font-bold">Câu {q.question_number}.</span> {renderGapText(q.prompt)}
                          </legend>
                          <div className="mt-2 space-y-1.5">
                            {q.options.map((opt) => (
                              <label
                                key={opt.key}
                                className={`flex cursor-pointer items-start gap-2 rounded-md border px-3 py-2 text-sm ${
                                  val === opt.key
                                    ? "border-accent bg-accent-soft font-medium text-accent"
                                    : "border-line bg-surface text-ink hover:bg-subtle"
                                }`}
                              >
                                <input
                                  type="radio"
                                  name={`plc-q-${q.question_number}`}
                                  value={opt.key}
                                  checked={val === opt.key}
                                  onChange={() =>
                                    setAnswers((prev) => ({ ...prev, [qKey]: opt.key }))
                                  }
                                  className="mt-1 accent-accent"
                                />
                                <span>
                                  <strong className="font-mono">{opt.key}.</strong> {opt.text}
                                </span>
                              </label>
                            ))}
                          </div>
                        </fieldset>
                      );
                    }

                    const inputId = `plc-input-${q.question_number}`;
                    const wc = countWords(val);
                    const overLimit = q.word_limit !== null && wc > q.word_limit;
                    return (
                      <div
                        key={q.question_number}
                        className="rounded-lg border border-line bg-paper p-3.5"
                      >
                        <label htmlFor={inputId} className="block text-sm font-medium text-ink">
                          <span className="font-bold">Câu {q.question_number}.</span> {renderGapText(q.prompt)}
                        </label>
                        <input
                          id={inputId}
                          type="text"
                          value={val}
                          onChange={(e) =>
                            setAnswers((prev) => ({ ...prev, [qKey]: e.target.value }))
                          }
                          placeholder={
                            q.word_limit ? `Nhập tối đa ${q.word_limit} từ...` : "Nhập đáp án..."
                          }
                          className={`mt-2 w-full rounded-md border bg-surface px-3 py-2 text-sm text-ink focus:outline-none ${
                            overLimit
                              ? "border-red-500 focus:border-red-600"
                              : "border-line focus:border-accent"
                          }`}
                        />
                        {q.word_limit !== null && (
                          <div
                            className={`mt-1 text-xs tabular-nums ${
                              overLimit ? "font-semibold text-red-700" : "text-muted"
                            }`}
                          >
                            Giới hạn: tối đa {q.word_limit} từ (hiện tại: {wc} từ)
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}

            <div className="flex justify-end pt-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => setConfirmKind("submit_rl")}
                className="rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
              >
                Nộp cụm câu hỏi
              </button>
            </div>
          </section>
        </div>
      )}

      {/* Phase 3: Diagnostic Writing */}
      {session.current_phase === "writing" && session.current_item && (
        <section className="space-y-4 rounded-xl border border-line bg-surface p-6">
          <div className="rounded-lg border border-line bg-paper p-4">
            <div className="text-xs font-semibold uppercase tracking-wide text-muted">
              Đề bài Writing chẩn đoán đầu vào (Khuyến nghị 100 – 150 từ)
            </div>
            <p className="mt-2 whitespace-pre-wrap text-sm font-medium leading-relaxed text-ink">
              {String(session.current_item.content.prompt ?? "")}
            </p>
          </div>

          <div>
            <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
              <label htmlFor="placement-writing-textarea" className="text-sm font-semibold text-ink">
                Bài viết kiểm tra đầu vào (tiếng Anh)
              </label>
              <span
                data-testid="placement-word-count"
                className={`rounded-md px-2.5 py-0.5 font-mono text-xs font-semibold tabular-nums ${
                  writingWordCount >= 100
                    ? "bg-emerald-100 text-emerald-900"
                    : "bg-subtle text-muted"
                }`}
              >
                {writingWordCount} từ {writingWordCount < 100 ? "(khuyến nghị ≥ 100 từ)" : "(đạt độ dài khuyến nghị)"}
              </span>
            </div>
            <textarea
              id="placement-writing-textarea"
              rows={9}
              value={essayText}
              onChange={(e) => setEssayText(e.target.value)}
              placeholder="Write your short diagnostic response in English here..."
              className="w-full rounded-lg border border-line bg-paper p-3.5 text-sm leading-relaxed text-ink focus:border-accent focus:outline-none"
            />
          </div>

          <div className="flex justify-end">
            <button
              type="button"
              disabled={busy || writingWordCount === 0}
              onClick={() => setConfirmKind("submit_writing")}
              className="rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
            >
              Nộp bài Writing
            </button>
          </div>
        </section>
      )}

      {/* Phase 4: Diagnostic Speaking Part 1 */}
      {session.current_phase === "speaking" && session.speaking_state && (
        <section className="space-y-4 rounded-xl border border-line bg-surface p-6">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
            <div>
              <h2 className="text-base font-bold text-ink">
                Phỏng vấn Speaking Part 1 (Chế độ văn bản)
              </h2>
              <p className="text-xs text-muted tabular-nums">
                Câu hỏi{" "}
                {Math.min(
                  session.speaking_state.current_question_index + 1,
                  session.speaking_state.total_questions,
                )}{" "}
                / {session.speaking_state.total_questions} · Đã trả lời hợp lệ:{" "}
                <strong className="text-ink">{session.speaking_state.valid_answers_count}</strong>{" "}
                (tối thiểu 4 câu để chấm điểm)
              </p>
            </div>

            {session.speaking_state.can_finish_early && (
              <button
                type="button"
                disabled={busy}
                onClick={() => setConfirmKind("finish_speaking")}
                className="rounded-md border border-accent bg-accent-soft px-3.5 py-1.5 text-xs font-semibold text-accent hover:bg-accent hover:text-white disabled:opacity-50"
              >
                Chốt nộp sớm Speaking
              </button>
            )}
          </div>

          {session.speaking_state.warning_vi && (
            <div
              role="alert"
              className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
            >
              {session.speaking_state.warning_vi}
            </div>
          )}

          {session.speaking_state.answers.length > 0 && (
            <div className="space-y-2 rounded-lg border border-line bg-paper p-3.5">
              <div className="text-xs font-semibold text-muted">Các câu đã trả lời:</div>
              {session.speaking_state.answers.map((entry, idx) => (
                <div key={idx} className="rounded border border-line bg-surface p-2.5 text-xs">
                  <div className="font-semibold text-ink">
                    Q{Number(entry.question_index ?? idx) + 1}: {String(entry.question ?? "")}
                  </div>
                  <div className="mt-1 text-muted">{String(entry.answer ?? "")}</div>
                </div>
              ))}
            </div>
          )}

          {session.speaking_state.current_question && (
            <div className="space-y-3">
              <div className="rounded-lg border border-accent/30 bg-accent-soft p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs font-semibold uppercase tracking-wide text-accent">
                    Câu hỏi hiện tại của Giám khảo
                  </div>
                  <SpeakTextButton text={session.speaking_state.current_question} />
                </div>
                <p className="mt-1 text-sm font-semibold leading-relaxed text-ink">
                  {session.speaking_state.current_question}
                </p>
              </div>

              <div>
                <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                  <label
                    htmlFor="placement-speaking-input"
                    className="text-sm font-semibold text-ink"
                  >
                    Câu trả lời của bạn (tiếng Anh)
                  </label>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <VoiceDictationButton
                      value={speakingInput}
                      onChange={setSpeakingInput}
                      disabled={busy}
                    />
                    <span className="font-mono text-xs text-muted tabular-nums">
                      {speakingWordCount} từ
                    </span>
                  </div>
                </div>
                <textarea
                  id="placement-speaking-input"
                  rows={4}
                  value={speakingInput}
                  onChange={(e) => setSpeakingInput(e.target.value)}
                  placeholder="Type your spoken response in English..."
                  className="w-full rounded-lg border border-line bg-paper p-3 text-sm leading-relaxed text-ink focus:border-accent focus:outline-none"
                />
              </div>

              <div className="flex justify-end">
                <button
                  type="button"
                  disabled={busy || !speakingInput.trim()}
                  onClick={() => void handleSendSpeakingAnswer()}
                  className="rounded-md bg-accent px-5 py-2 text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
                >
                  Gửi câu trả lời
                </button>
              </div>
            </div>
          )}
        </section>
      )}

      {activeModal && (
        <ConfirmModal
          open={confirmKind !== null}
          title={activeModal.title}
          description={activeModal.description}
          confirmLabel={activeModal.confirmLabel}
          danger={activeModal.danger}
          busy={busy}
          onConfirm={() => void handleConfirmAction()}
          onCancel={() => setConfirmKind(null)}
        />
      )}
    </div>
  );
}

export default PlacementPage;
