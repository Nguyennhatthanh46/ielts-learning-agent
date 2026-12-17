import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  BankItemSummary,
  DemoAccount,
  SpeakingSessionDTO,
  TranscriptTurn,
  api,
  createRunId,
} from "./api";
import {
  AgentProgressStepper,
  ConfirmModal,
  ScoreBadge,
  SpeakTextButton,
  TimerBar,
  VoiceDictationButton,
  formatTopicLabel,
  readStorage,
  removeStorage,
  writeStorage,
} from "./components";
import { countWords } from "./textParity";

export interface SpeakingPageProps {
  activeAccount: DemoAccount | null;
  initialActivityId?: string | null;
  /** Called once a plan-linked session has been submitted for scoring, so the app can drop the link banner. */
  onActivitySubmitted?: () => void;
}

interface SpeakingCriterionView {
  criterion: string;
  status: "assessed" | "not_assessed";
  band: number | null;
  evidence: Array<{ turn_index: number; quote: string }>;
  descriptor_refs: string[];
  comment: string;
}

interface SpeakingCorrectionView {
  original: string;
  suggestion: string;
  reason: string;
  category: string;
  note_ref?: string | null;
}

interface SpeakingAssessmentView {
  overall_band?: number | null;
  criteria?: SpeakingCriterionView[];
  corrections?: SpeakingCorrectionView[];
  flags?: string[];
  modality_limitation_note?: string;
  disclaimer?: string;
}

const PART_LABEL_VI: Record<TranscriptTurn["part"], string> = {
  part1: "Part 1",
  part2: "Part 2",
  part3: "Part 3",
};

const TURN_TYPE_VI: Record<TranscriptTurn["turn_type"], string> = {
  substantive: "Trả lời nội dung",
  procedural: "Lượt thủ tục",
};

const PART_LABELS: Record<string, string> = {
  part1: "Part 1 — Phỏng vấn",
  part2: "Part 2 — Cue Card",
  part3: "Part 3 — Thảo luận đào sâu",
  completed: "Hoàn tất",
  abandoned: "Đã hủy",
};

export function SpeakingPage({
  activeAccount,
  initialActivityId = null,
  onActivitySubmitted,
}: SpeakingPageProps) {
  const isTeacher = activeAccount?.role === "teacher";
  const [topics, setTopics] = useState<BankItemSummary[]>([]);
  const [selectedTopicId, setSelectedTopicId] = useState<string>("");
  const [session, setSession] = useState<SpeakingSessionDTO | null>(null);
  const [loading, setLoading] = useState(true);

  // Active turn & Part 2 countdown
  const [message, setMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [prepRemaining, setPrepRemaining] = useState<number | null>(null);
  const elapsedRef = useRef(0);

  const spkDraftKey =
    activeAccount?.user_id && session?.session_id
      ? `ila.speaking.draft.${activeAccount.user_id}.${session.session_id}:${session.examiner_turn_count}`
      : null;

  const [loadedDraftKey, setLoadedDraftKey] = useState<string | null>(null);
  if (loadedDraftKey !== spkDraftKey) {
    setLoadedDraftKey(spkDraftKey);
    setMessage(spkDraftKey ? readStorage(spkDraftKey) ?? "" : "");
  }

  useEffect(() => {
    if (!spkDraftKey) return;
    writeStorage(spkDraftKey, message);
  }, [message, spkDraftKey]);

  // Abandon & Retry-scoring states
  const [abandonOpen, setAbandonOpen] = useState(false);
  const [abandoning, setAbandoning] = useState(false);
  const [failedAttemptId, setFailedAttemptId] = useState<string | null>(null);
  const [retryingScore, setRetryingScore] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const syncFromSession = useCallback((dto: SpeakingSessionDTO | null) => {
    setSession(dto);
    if (dto) {
      elapsedRef.current = dto.elapsed_seconds;
      setPrepRemaining(dto.part === "part2" ? dto.prep_seconds_remaining : null);
      if (dto.attempt_status === "failed" && dto.attempt_id) {
        setFailedAttemptId(dto.attempt_id);
      } else if (dto.attempt_status === "scored" || dto.attempt_status === "pending_review") {
        setFailedAttemptId(null);
      }
    } else {
      setPrepRemaining(null);
      setFailedAttemptId(null);
    }
  }, []);

  // Load active session (reload recovery!) and topic catalog
  useEffect(() => {
    let active = true;
    const bootstrap = async () => {
      setLoading(true);
      setErrorMessage(null);
      try {
        const [activeSess, bankTopics] = await Promise.all([
          api.getActiveSpeaking().catch(() => null),
          api.listBankItems({ skill: "speaking" }).catch(() => []),
        ]);
        if (!active) return;
        setTopics(bankTopics);
        if (bankTopics.length > 0) {
          setSelectedTopicId((prev) => prev || bankTopics[0].item_id);
        }
        syncFromSession(activeSess);
      } catch (err) {
        if (!active) return;
        setErrorMessage(
          err instanceof ApiError ? err.message_vi : "Không thể tải trạng thái phòng thi Speaking.",
        );
      } finally {
        if (active) setLoading(false);
      }
    };
    void bootstrap();
    return () => {
      active = false;
    };
  }, [activeAccount?.user_id, syncFromSession]);

  // A plan-linked session that reached scoring (scored or awaiting teacher review) completes the link.
  const sessionDone =
    session?.part === "completed" &&
    (session.attempt_status === "scored" || session.attempt_status === "pending_review");
  useEffect(() => {
    if (sessionDone && initialActivityId) onActivitySubmitted?.();
  }, [sessionDone, initialActivityId, onActivitySubmitted]);

  // Tick Part 2 prep countdown locally while > 0 (server remains source of truth on reload)
  useEffect(() => {
    if (session?.part !== "part2" || prepRemaining === null || prepRemaining <= 0) return;
    const id = window.setInterval(() => {
      setPrepRemaining((prev) => (prev !== null && prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(id);
  }, [session?.part, prepRemaining]);

  const handleStartSession = useCallback(async () => {
    setSubmitting(true);
    setErrorMessage(null);
    setFailedAttemptId(null);
    const runId = createRunId();
    setActiveRunId(runId);
    try {
      const dto = await api.startSpeaking(
        { topic_id: selectedTopicId || null, activity_id: initialActivityId },
        runId,
      );
      syncFromSession(dto);
      setMessage("");
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message_vi : "Không thể bắt đầu phiên thi Speaking.",
      );
    } finally {
      setSubmitting(false);
    }
  }, [initialActivityId, selectedTopicId, syncFromSession]);

  const handleStartPart2Early = useCallback(async () => {
    if (!session || session.part !== "part2") return;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const dto = await api.submitSpeakingTurn(session.session_id, {
        message: "",
        elapsed_seconds: elapsedRef.current,
        start_part2_early: true,
      });
      syncFromSession(dto);
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message_vi : "Không thể bỏ qua thời gian chuẩn bị.",
      );
    } finally {
      setSubmitting(false);
    }
  }, [session, syncFromSession]);

  const handleSendTurn = useCallback(async () => {
    if (!session || !message.trim()) return;
    setSubmitting(true);
    setErrorMessage(null);
    const runId = createRunId();
    setActiveRunId(runId);
    try {
      const prevDraft = spkDraftKey;
      const dto = await api.submitSpeakingTurn(
        session.session_id,
        {
          message: message.trim(),
          elapsed_seconds: elapsedRef.current,
          start_part2_early: session.part === "part2" && (prepRemaining ?? 0) > 0,
        },
        runId,
      );
      if (prevDraft) removeStorage(prevDraft);
      syncFromSession(dto);
      setMessage("");
    } catch (err) {
      if (err instanceof ApiError && err.error_code === "SCORING_FAILED") {
        setErrorMessage(err.message_vi);
        const attId = typeof err.details?.attempt_id === "string" ? err.details.attempt_id : null;
        if (attId) setFailedAttemptId(attId);
        // Refresh session so completed transcript remains visible
        try {
          const latest = await api.getSpeakingSession(session.session_id);
          syncFromSession(latest);
        } catch {
          // keep current view
        }
      } else {
        setErrorMessage(
          err instanceof ApiError ? err.message_vi : "Không thể gửi lượt trả lời.",
        );
      }
    } finally {
      setSubmitting(false);
    }
  }, [message, prepRemaining, session, syncFromSession]);

  const handleAbandon = useCallback(async () => {
    if (!session) return;
    setAbandoning(true);
    setErrorMessage(null);
    try {
      const prevDraft = spkDraftKey;
      const dto = await api.abandonSpeaking(session.session_id);
      if (prevDraft) removeStorage(prevDraft);
      syncFromSession(dto);
      setAbandonOpen(false);
      setMessage("");
    } catch (err) {
      setAbandonOpen(false);
      setErrorMessage(err instanceof ApiError ? err.message_vi : "Không thể hủy phiên thi.");
    } finally {
      setAbandoning(false);
    }
  }, [session, syncFromSession]);

  const handleRetryScoring = useCallback(async () => {
    if (!failedAttemptId || !session) return;
    setRetryingScore(true);
    setErrorMessage(null);
    const runId = createRunId();
    setActiveRunId(runId);
    try {
      await api.retryAttemptScoring(failedAttemptId, runId);
      const updated = await api.getSpeakingSession(session.session_id);
      syncFromSession(updated);
      setFailedAttemptId(null);
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message_vi : "Thử chấm lại chưa thành công. Vui lòng thử lại.",
      );
    } finally {
      setRetryingScore(false);
    }
  }, [failedAttemptId, session, syncFromSession]);

  const isOpenSession = Boolean(
    session && (session.part === "part1" || session.part === "part2" || session.part === "part3"),
  );
  const assessment = (session?.assessment ?? null) as SpeakingAssessmentView | null;
  const cueTopic = typeof session?.cue_card?.topic === "string" ? session.cue_card.topic : null;
  const cueBullets = Array.isArray(session?.cue_card?.bullets)
    ? (session.cue_card.bullets as string[])
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
        <div>
          <h1 className="text-xl font-bold text-ink">Phòng thi thử Speaking 3 phần (UC-03)</h1>
          <p className="mt-1 text-sm text-muted">
            Mô phỏng Part 1, Cue Card Part 2 (60s chuẩn bị) và Part 3 đào sâu theo ý thí sinh (chế độ văn bản).
          </p>
        </div>

        {isOpenSession && (
          <button
            type="button"
            onClick={() => setAbandonOpen(true)}
            className="rounded-lg border border-red-300 bg-red-50 px-3.5 py-2 text-xs font-semibold text-red-900 hover:bg-red-100"
          >
            Hủy &amp; Làm lại
          </button>
        )}
      </div>

      {errorMessage && (
        <div className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span>{errorMessage}</span>
            {failedAttemptId && (
              <button
                type="button"
                disabled={retryingScore}
                onClick={() => void handleRetryScoring()}
                className="rounded-md bg-red-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-red-800 disabled:opacity-50"
              >
                {retryingScore ? "Đang chấm lại..." : "Thử chấm lại"}
              </button>
            )}
          </div>
        </div>
      )}

      {loading ? (
        <div className="rounded-xl border border-line bg-surface p-6 text-sm text-muted">
          Đang kiểm tra phiên Speaking đang mở...
        </div>
      ) : !session || session.part === "abandoned" ? (
        <section className="rounded-xl border border-line bg-surface p-6 space-y-4">
          {session?.part === "abandoned" && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950">
              Phiên thi trước đã được hủy (không chấm điểm và không ghi nhận điểm yếu).
            </div>
          )}

          <h2 className="text-base font-bold text-ink">Bắt đầu phiên thi thử mới</h2>
          <div className="max-w-md">
            <label htmlFor="spk-topic" className="block text-xs font-semibold uppercase text-muted">
              Chọn bộ chủ đề (PracticeBank)
            </label>
            <select
              id="spk-topic"
              value={selectedTopicId}
              onChange={(e) => setSelectedTopicId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink"
            >
              {topics.map((t) => (
                <option key={t.item_id} value={t.item_id}>
                  {t.item_id} — {formatTopicLabel(t.topic)} (Band ~{t.target_band.toFixed(1)})
                </option>
              ))}
            </select>
          </div>

          {isTeacher ? (
            <p className="text-sm text-muted">
              Giáo viên không làm bài thi thử. Bài Speaking của học viên được xem và duyệt ở trang Giáo viên.
            </p>
          ) : (
            <button
              type="button"
              disabled={submitting || topics.length === 0}
              onClick={() => void handleStartSession()}
              className="rounded-lg bg-accent px-5 py-2.5 text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
            >
              {submitting ? "Đang mở phiên..." : "Bắt đầu thi thử Speaking"}
            </button>
          )}
        </section>
      ) : (
        <div className="space-y-5">
          {/* Status bar & Part progression */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface p-4">
            <div className="flex flex-wrap items-center gap-2">
              {(["part1", "part2", "part3"] as const).map((p) => (
                <span
                  key={p}
                  className={`rounded-full px-3 py-1 text-xs font-semibold ${
                    session.part === p
                      ? "bg-accent text-white"
                      : "border border-line bg-paper text-muted"
                  }`}
                >
                  {PART_LABELS[p]}
                </span>
              ))}
            </div>
            <div className="font-mono text-xs text-muted">
              Lượt giám khảo: <strong>{session.examiner_turn_count}/18</strong> · Đề:{" "}
              <strong>{session.topic_id}</strong>
            </div>
          </div>

          {isOpenSession && (
            <TimerBar
              key={session.session_id}
              countUp
              initialElapsedSeconds={session.elapsed_seconds}
              label="Thời gian phiên thi"
              onTick={(sec) => {
                elapsedRef.current = sec;
              }}
            />
          )}

          {/* Part 2 Cue Card & 60s countdown */}
          {session.part === "part2" && cueTopic && (
            <div
              data-testid="part2-cue-card"
              className="rounded-xl border-2 border-accent/40 bg-accent/5 p-5 space-y-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-bold uppercase tracking-wide text-accent">
                  Part 2 Cue Card
                </span>
                <div className="flex items-center gap-3">
                  <span
                    data-testid="part2-prep-countdown"
                    className="rounded-md bg-surface px-2.5 py-1 font-mono text-xs font-bold text-ink"
                  >
                    Chuẩn bị: {prepRemaining ?? 0}s
                  </span>
                  {(prepRemaining ?? 0) > 0 && (
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleStartPart2Early()}
                      className="rounded-md bg-accent px-3 py-1 text-xs font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
                    >
                      Bắt đầu nói sớm
                    </button>
                  )}
                </div>
              </div>
              <p className="text-sm font-bold text-ink">{cueTopic}</p>
              {cueBullets.length > 0 && (
                <ul className="list-disc space-y-1 pl-5 text-sm text-ink">
                  {cueBullets.map((b, i) => (
                    <li key={i}>{b}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Transcript stream */}
          <div className="space-y-3 rounded-xl border border-line bg-surface p-5">
            <h2 className="text-sm font-bold uppercase tracking-wide text-muted">
              Hội thoại phòng thi ({session.transcript.length} lượt)
            </h2>
            <div className="max-h-[46vh] space-y-3 overflow-y-auto pr-1">
              {session.transcript.map((turn) => {
                const isExaminer = turn.speaker === "examiner";
                return (
                  <div
                    key={turn.turn_index}
                    className={`rounded-lg border p-3.5 text-sm ${
                      isExaminer
                        ? "border-line bg-paper text-ink"
                        : "ml-6 border-accent/30 bg-accent/5 text-ink"
                    }`}
                  >
                    <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-[11px] font-semibold text-muted">
                      <span>
                        {isExaminer ? "Giám khảo" : "Thí sinh"} · {PART_LABEL_VI[turn.part]} · Lượt{" "}
                        {turn.turn_index + 1}
                      </span>
                      <div className="flex items-center gap-2">
                        <span>{TURN_TYPE_VI[turn.turn_type]}</span>
                        {isExaminer && <SpeakTextButton text={turn.text} />}
                      </div>
                    </div>
                    <p className="whitespace-pre-line leading-relaxed">{turn.text}</p>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Candidate response composer */}
          {isOpenSession && (
            <div className="rounded-xl border border-line bg-surface p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                <span>Nhập hoặc nói câu trả lời bằng tiếng Anh</span>
                <div className="flex flex-wrap items-center gap-2.5">
                  <VoiceDictationButton
                    value={message}
                    onChange={setMessage}
                    disabled={submitting}
                  />
                  <span className="font-mono font-semibold">{countWords(message)} từ</span>
                </div>
              </div>
              <textarea
                rows={session.part === "part2" ? 5 : 3}
                value={message}
                disabled={submitting}
                onChange={(e) => setMessage(e.target.value)}
                placeholder={
                  session.part === "part2"
                    ? "Trình bày bài nói dài Part 2 (khuyến nghị >= 50 từ)..."
                    : "Nhập câu trả lời của bạn..."
                }
                className="w-full rounded-lg border border-line bg-paper p-3 text-sm text-ink"
              />
              <div className="flex justify-end">
                <button
                  type="button"
                  disabled={submitting || !message.trim()}
                  onClick={() => void handleSendTurn()}
                  className="rounded-lg bg-accent px-5 py-2 text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
                >
                  {submitting ? "Đang gửi..." : "Gửi câu trả lời"}
                </button>
              </div>
            </div>
          )}

          {activeRunId && (submitting || retryingScore) && (
            <AgentProgressStepper runId={activeRunId} active={submitting || retryingScore} />
          )}

          {/* Completed assessment view */}
          {session.part === "completed" && (
            <section className="space-y-4 rounded-xl border border-line bg-surface p-5">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
                <div>
                  <h2 className="text-base font-bold text-ink">Kết quả chấm Speaking trên Transcript</h2>
                  {assessment?.modality_limitation_note && (
                    <p className="mt-1 text-xs text-muted">{assessment.modality_limitation_note}</p>
                  )}
                </div>

                {session.attempt_status === "failed" && failedAttemptId ? (
                  <button
                    type="button"
                    disabled={retryingScore}
                    onClick={() => void handleRetryScoring()}
                    className="rounded-lg bg-red-700 px-4 py-2 text-xs font-semibold text-white hover:bg-red-800 disabled:opacity-50"
                  >
                    {retryingScore ? "Đang chấm lại..." : "Thử chấm lại"}
                  </button>
                ) : (
                  <ScoreBadge
                    status={session.attempt_status ?? "scored"}
                    band={assessment?.overall_band ?? null}
                    scoreSource="ai_estimated"
                    disclaimer={assessment?.disclaimer ?? null}
                    label="Speaking Band"
                  />
                )}
              </div>

              {assessment?.flags && assessment.flags.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {assessment.flags.map((flag) => (
                    <span
                      key={flag}
                      className="rounded-full bg-amber-100 px-2.5 py-0.5 font-mono text-xs font-semibold text-amber-950"
                    >
                      {flag}
                    </span>
                  ))}
                </div>
              )}

              {assessment?.criteria && (
                <div className="grid gap-3 md:grid-cols-2">
                  {assessment.criteria.map((c) => (
                    <div
                      key={c.criterion}
                      className="rounded-lg border border-line bg-paper p-4 space-y-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-bold text-ink">{c.criterion}</span>
                        {c.status === "not_assessed" ? (
                          <span
                            data-testid="pronunciation-not-assessed"
                            className="rounded bg-subtle px-2 py-0.5 font-mono text-xs font-semibold text-muted"
                          >
                            not_assessed
                          </span>
                        ) : (
                          <span className="rounded bg-accent/10 px-2 py-0.5 font-mono text-xs font-bold text-accent">
                            {typeof c.band === "number" ? `Band ${c.band.toFixed(1)}` : "Chờ giáo viên duyệt"}
                          </span>
                        )}
                      </div>
                      <p className="text-xs leading-relaxed text-ink">{c.comment}</p>
                      {c.evidence && c.evidence.length > 0 && (
                        <div className="space-y-1 border-t border-line pt-2 text-xs text-muted">
                          {c.evidence.map((ev, idx) => (
                            <div key={idx}>
                              <span className="font-mono font-semibold">[Lượt #{ev.turn_index}]</span>{" "}
                              &ldquo;{ev.quote}&rdquo;
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {assessment?.corrections && assessment.corrections.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-bold uppercase text-muted">Gợi ý cải thiện</h3>
                  {assessment.corrections.map((corr, idx) => (
                    <div key={idx} className="rounded-lg border border-line bg-paper p-3 text-xs space-y-1">
                      <div>
                        <span className="line-through text-red-700">{corr.original}</span> →{" "}
                        <span className="font-semibold text-emerald-800">{corr.suggestion}</span>
                        {corr.note_ref && (
                          <span className="ml-2 rounded bg-subtle px-1.5 py-0.5 font-mono text-[10px]">
                            {corr.note_ref}
                          </span>
                        )}
                      </div>
                      <div className="text-muted">{corr.reason}</div>
                    </div>
                  ))}
                </div>
              )}

              <div className="pt-2">
                <button
                  type="button"
                  onClick={() => syncFromSession(null)}
                  className="rounded-lg border border-line bg-paper px-4 py-2 text-xs font-semibold text-ink hover:bg-subtle"
                >
                  Thi thử phiên mới
                </button>
              </div>
            </section>
          )}
        </div>
      )}

      <ConfirmModal
        open={abandonOpen}
        title="Hủy & Làm lại phiên Speaking?"
        description="Phiên thi hiện tại sẽ bị đánh dấu là đã hủy, không chấm điểm và không ghi nhận vào bộ nhớ điểm yếu."
        confirmLabel="Xác nhận hủy"
        danger
        busy={abandoning}
        onConfirm={() => void handleAbandon()}
        onCancel={() => setAbandonOpen(false)}
      />
    </div>
  );
}
