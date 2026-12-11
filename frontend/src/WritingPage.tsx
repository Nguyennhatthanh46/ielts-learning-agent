import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ATTEMPT_STATUS_LABELS,
  ApiError,
  ArbitrationMetrics,
  AttemptDetail,
  AttemptSummary,
  BankItemDetail,
  BankItemSummary,
  CouncilAssessment,
  DataTableAsset,
  DemoAccount,
  WritingAssessment,
  WritingCorrection,
  WritingCriterionResult,
  api,
  createRunId,
} from "./api";
import {
  AgentProgressStepper,
  ConfirmModal,
  DataTableViewer,
  EssaySpanHighlighter,
  displayName,
  HighlightSpan,
  ScoreBadge,
  TimerBar,
} from "./components";
import { canonicalizeText, countWords } from "./textParity";

export interface WritingPageProps {
  activeAccount: DemoAccount | null;
  initialActivityId?: string | null;
  /** Called after a plan-linked submission is accepted, so the app can drop the link banner. */
  onActivitySubmitted?: () => void;
}

type GradingMode = "standard" | "council";
type TaskFilter = "all" | "task1" | "task2";

const FLAG_LABELS: Record<string, string> = {
  under_length: "Chưa đủ số từ tối thiểu",
  off_topic: "Có dấu hiệu lạc đề",
  possible_plagiarism: "Nghi vấn trùng lặp nguồn",
  injection_detected: "Phát hiện nội dung can thiệp hướng dẫn",
};

const RESOLUTION_LABELS: Record<string, string> = {
  consensus: "Đồng thuận trực tiếp (Consensus)",
  moderated: "Đã phân xử bởi Moderator",
  escalated_to_teacher: "Chuyển giáo viên thẩm định",
};

function inferTaskType(item: BankItemSummary | BankItemDetail | null): "task1" | "task2" {
  if (!item) return "task2";
  const upper = item.item_id.toUpperCase();
  if (upper.startsWith("WT1-")) return "task1";
  if (upper.startsWith("WT2-")) return "task2";
  const content = "content" in item ? item.content : null;
  if (content && typeof content === "object" && content.assets) return "task1";
  return "task2";
}

function getMinWords(item: BankItemDetail | null): number {
  const raw = item?.content && typeof item.content === "object" ? item.content.min_words : null;
  if (typeof raw === "number" && raw > 0) return raw;
  return inferTaskType(item) === "task1" ? 150 : 250;
}

function extractTask1Assets(item: BankItemDetail | null): {
  tables: DataTableAsset[];
  chartImage: string | null;
} {
  if (!item?.content || typeof item.content !== "object") {
    return { tables: [], chartImage: null };
  }
  const assets = item.content.assets;
  if (!assets || typeof assets !== "object") {
    return { tables: [], chartImage: null };
  }
  const rec = assets as Record<string, unknown>;
  const tables = Array.isArray(rec.data_tables) ? (rec.data_tables as DataTableAsset[]) : [];
  const chartImage =
    typeof rec.chart_image === "string" && rec.chart_image.trim().length > 0
      ? rec.chart_image
      : null;
  return { tables, chartImage };
}

function isCouncilAssessment(
  assessment: Record<string, unknown> | null,
  ucType?: string,
): assessment is Record<string, unknown> & Partial<CouncilAssessment> {
  if (!assessment) return false;
  return (
    ucType === "uc07" ||
    "examiner_a" in assessment ||
    "examiner_b" in assessment ||
    "resolution_status" in assessment ||
    "final_criteria" in assessment
  );
}

function collectWritingSpans(
  assessment: Record<string, unknown> | null,
  ucType?: string,
): HighlightSpan[] {
  if (!assessment) return [];
  const spans: HighlightSpan[] = [];

  const pushFromCriteria = (criteria: unknown, prefix = "") => {
    if (!Array.isArray(criteria)) return;
    for (const entry of criteria as Array<Partial<WritingCriterionResult>>) {
      const criterionName = typeof entry.criterion === "string" ? entry.criterion : "Tiêu chí";
      if (!Array.isArray(entry.evidence)) continue;
      for (const ev of entry.evidence) {
        if (
          ev &&
          typeof ev.start_char === "number" &&
          typeof ev.end_char === "number" &&
          ev.start_char < ev.end_char
        ) {
          spans.push({
            start_char: ev.start_char,
            end_char: ev.end_char,
            quote: typeof ev.quote === "string" ? ev.quote : undefined,
            label: prefix ? `${prefix} · ${criterionName}` : criterionName,
          });
        }
      }
    }
  };

  if (isCouncilAssessment(assessment, ucType)) {
    const exA = assessment.examiner_a as Partial<WritingAssessment> | null | undefined;
    const exB = assessment.examiner_b as Partial<WritingAssessment> | null | undefined;
    pushFromCriteria(exA?.criteria, "Giám khảo A");
    pushFromCriteria(exB?.criteria, "Giám khảo B");
  } else {
    pushFromCriteria((assessment as Partial<WritingAssessment>).criteria);
  }

  return spans;
}

function collectCorrections(
  assessment: Record<string, unknown> | null,
  ucType?: string,
): WritingCorrection[] {
  if (!assessment) return [];
  if (isCouncilAssessment(assessment, ucType)) {
    const exA = assessment.examiner_a as Partial<WritingAssessment> | null | undefined;
    const exB = assessment.examiner_b as Partial<WritingAssessment> | null | undefined;
    const combined = [...(exA?.corrections ?? []), ...(exB?.corrections ?? [])];
    const seen = new Set<string>();
    return combined.filter((c) => {
      const key = `${c.original}=>${c.suggestion}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }
  const single = assessment as Partial<WritingAssessment>;
  return Array.isArray(single.corrections) ? single.corrections : [];
}

function formatBandCell(band: number | null | undefined): string {
  return typeof band === "number" ? band.toFixed(1) : "—";
}

export function WritingPage({
  activeAccount,
  initialActivityId = null,
  onActivitySubmitted,
}: WritingPageProps) {
  const isLearner = activeAccount?.role === "learner";

  const [items, setItems] = useState<BankItemSummary[]>([]);
  const [taskFilter, setTaskFilter] = useState<TaskFilter>("all");
  const [selectedItemId, setSelectedItemId] = useState<string>("");
  const [itemDetail, setItemDetail] = useState<BankItemDetail | null>(null);
  const [gradingMode, setGradingMode] = useState<GradingMode>("standard");

  const [essayText, setEssayText] = useState("");
  const [initialElapsedSeconds, setInitialElapsedSeconds] = useState(0);
  const elapsedRef = useRef(0);

  const [attempts, setAttempts] = useState<AttemptSummary[]>([]);
  const [activeAttempt, setActiveAttempt] = useState<AttemptDetail | null>(null);
  const [failedAttemptId, setFailedAttemptId] = useState<string | null>(null);

  const [loadingItems, setLoadingItems] = useState(false);
  const [loadingItemDetail, setLoadingItemDetail] = useState(false);
  const [savingDraft, setSavingDraft] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [activeSpanIndex, setActiveSpanIndex] = useState<number | null>(null);
  const [draftNotice, setDraftNotice] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const errorRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!errorMessage) return;
    // Optional calls: jsdom (Vitest) does not implement scrollIntoView.
    errorRef.current?.scrollIntoView?.({ behavior: "smooth", block: "center" });
    errorRef.current?.focus?.({ preventScroll: true });
  }, [errorMessage]);

  const filteredItems = useMemo(() => {
    if (taskFilter === "all") return items;
    return items.filter((item) => inferTaskType(item) === taskFilter);
  }, [items, taskFilter]);

  const liveWordCount = useMemo(() => countWords(essayText), [essayText]);
  const minWords = useMemo(() => getMinWords(itemDetail), [itemDetail]);
  const taskType = useMemo(() => inferTaskType(itemDetail), [itemDetail]);
  const task1Assets = useMemo(() => extractTask1Assets(itemDetail), [itemDetail]);

  const loadAttemptsForItem = useCallback(
    async (itemId: string) => {
      if (!activeAccount || !itemId) return;
      try {
        const list = await api.listAttempts({ item_id: itemId });
        setAttempts(list);

        if (activeAccount.role === "learner") {
          const draftSummary = list.find((a) => a.status === "draft");
          if (draftSummary) {
            const detail = await api.getAttemptDetail(draftSummary.attempt_id);
            const savedText =
              detail.submission && typeof detail.submission.essay_text === "string"
                ? detail.submission.essay_text
                : "";
            setEssayText(savedText);
            setInitialElapsedSeconds(detail.elapsed_seconds ?? 0);
            elapsedRef.current = detail.elapsed_seconds ?? 0;
            setDraftNotice("Đã khôi phục bài nháp gần nhất.");
            return;
          }
        }
        setEssayText("");
        setInitialElapsedSeconds(0);
        elapsedRef.current = 0;
      } catch {
        setAttempts([]);
      }
    },
    [activeAccount],
  );

  // Load Writing bank items whenever activeAccount changes.
  useEffect(() => {
    if (!activeAccount) return;
    let mounted = true;
    const fetchItems = async () => {
      setLoadingItems(true);
      setErrorMessage(null);
      setActiveAttempt(null);
      setFailedAttemptId(null);
      setDraftNotice(null);
      try {
        const list = await api.listBankItems({ skill: "writing" });
        if (!mounted) return;
        setItems(list);
        if (list.length > 0) {
          setSelectedItemId((prev) =>
            prev && list.some((it) => it.item_id === prev) ? prev : list[0].item_id,
          );
        } else {
          setSelectedItemId("");
          setItemDetail(null);
        }
      } catch (err) {
        if (!mounted) return;
        setErrorMessage(
          err instanceof ApiError ? err.message_vi : "Không thể tải danh sách đề Writing.",
        );
      } finally {
        if (mounted) setLoadingItems(false);
      }
    };
    void fetchItems();
    return () => {
      mounted = false;
    };
  }, [activeAccount?.user_id]);

  // Load item detail and existing draft/attempts whenever selectedItemId changes.
  useEffect(() => {
    if (!activeAccount || !selectedItemId) return;
    let mounted = true;
    const fetchDetail = async () => {
      setLoadingItemDetail(true);
      setErrorMessage(null);
      setDraftNotice(null);
      setActiveAttempt(null);
      setFailedAttemptId(null);
      setActiveSpanIndex(null);
      try {
        const detail = await api.getBankItem(selectedItemId);
        if (!mounted) return;
        setItemDetail(detail);
        await loadAttemptsForItem(selectedItemId);
      } catch (err) {
        if (!mounted) return;
        setErrorMessage(
          err instanceof ApiError ? err.message_vi : "Không thể tải chi tiết đề Writing.",
        );
      } finally {
        if (mounted) setLoadingItemDetail(false);
      }
    };
    void fetchDetail();
    return () => {
      mounted = false;
    };
  }, [activeAccount, selectedItemId, loadAttemptsForItem]);

  const handleSaveDraft = useCallback(
    async (elapsedOverride?: number) => {
      if (!isLearner || !selectedItemId || savingDraft) return;
      const elapsed = elapsedOverride ?? elapsedRef.current;
      setSavingDraft(true);
      setErrorMessage(null);
      try {
        await api.saveAttemptDraft({
          item_id: selectedItemId,
          elapsed_seconds: elapsed,
          essay_text: canonicalizeText(essayText),
        });
        setDraftNotice(`Đã lưu nháp (${countWords(essayText)} từ).`);
        const updatedList = await api.listAttempts({ item_id: selectedItemId });
        setAttempts(updatedList);
      } catch (err) {
        setErrorMessage(err instanceof ApiError ? err.message_vi : "Không thể lưu bài nháp.");
      } finally {
        setSavingDraft(false);
      }
    },
    [isLearner, selectedItemId, savingDraft, essayText],
  );

  const refreshAttemptList = useCallback(async (itemId: string | null) => {
    if (!itemId) return;
    try {
      setAttempts(await api.listAttempts({ item_id: itemId }));
    } catch {
      // Keep the previous list; the error banner already explains the failure.
    }
  }, []);

  const handleConfirmSubmit = async () => {
    if (!isLearner || !selectedItemId || submitting) return;
    setConfirmOpen(false);
    setSubmitting(true);
    setErrorMessage(null);
    setDraftNotice(null);
    setFailedAttemptId(null);
    setActiveSpanIndex(null);

    const runId = createRunId();
    setActiveRunId(runId);

    try {
      const detail = await api.submitAttempt(
        {
          item_id: selectedItemId,
          confirmed: true,
          elapsed_seconds: elapsedRef.current,
          activity_id: initialActivityId,
          essay_text: canonicalizeText(essayText),
          grading_mode: gradingMode,
        },
        runId,
      );
      setActiveAttempt(detail);
      if (detail.status === "failed") {
        setFailedAttemptId(detail.attempt_id);
      } else if (initialActivityId) {
        onActivitySubmitted?.();
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.message_vi);
        if (
          err.error_code === "SCORING_FAILED" &&
          typeof err.details.attempt_id === "string" &&
          err.details.attempt_id.length > 0
        ) {
          setFailedAttemptId(err.details.attempt_id);
        }
      } else {
        setErrorMessage("Nộp bài thất bại. Vui lòng thử lại.");
      }
    } finally {
      void refreshAttemptList(selectedItemId);
      setSubmitting(false);
    }
  };

  const handleRetryScoring = async (attemptId: string) => {
    if (!attemptId || retrying) return;
    setRetrying(true);
    setErrorMessage(null);
    setActiveSpanIndex(null);

    const runId = createRunId();
    setActiveRunId(runId);

    try {
      const detail = await api.retryAttemptScoring(attemptId, runId);
      setActiveAttempt(detail);
      setFailedAttemptId(detail.status === "failed" ? detail.attempt_id : null);
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.message_vi);
        if (
          err.error_code === "SCORING_FAILED" &&
          typeof err.details.attempt_id === "string" &&
          err.details.attempt_id.length > 0
        ) {
          setFailedAttemptId(err.details.attempt_id);
        }
      } else {
        setErrorMessage("Thử chấm lại thất bại. Vui lòng thử lại sau.");
      }
    } finally {
      void refreshAttemptList(selectedItemId);
      setRetrying(false);
    }
  };

  const handleOpenAttempt = async (attemptId: string) => {
    setErrorMessage(null);
    setActiveSpanIndex(null);
    try {
      const detail = await api.getAttemptDetail(attemptId);
      setActiveAttempt(detail);
      setFailedAttemptId(
        detail.status === "failed" || detail.status === "submitted" ? detail.attempt_id : null,
      );
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message_vi : "Không thể tải chi tiết bài nộp.");
    }
  };

  const submittedEssayText = useMemo(() => {
    if (activeAttempt?.submission && typeof activeAttempt.submission.essay_text === "string") {
      return activeAttempt.submission.essay_text;
    }
    return essayText;
  }, [activeAttempt, essayText]);

  const highlightSpans = useMemo(
    () => collectWritingSpans(activeAttempt?.assessment ?? null, activeAttempt?.uc_type),
    [activeAttempt],
  );

  const corrections = useMemo(
    () => collectCorrections(activeAttempt?.assessment ?? null, activeAttempt?.uc_type),
    [activeAttempt],
  );

  const isPendingReview = activeAttempt?.status === "pending_review";
  const councilData =
    activeAttempt && isCouncilAssessment(activeAttempt.assessment, activeAttempt.uc_type)
      ? activeAttempt.assessment
      : null;
  const singleData =
    activeAttempt && activeAttempt.assessment && !councilData
      ? (activeAttempt.assessment as Partial<WritingAssessment>)
      : null;

  const arbitrationMetrics: ArbitrationMetrics | null =
    !isPendingReview && councilData?.arbitration_metrics
      ? (councilData.arbitration_metrics as ArbitrationMetrics)
      : null;

  const promptText =
    itemDetail?.content && typeof itemDetail.content.prompt === "string"
      ? itemDetail.content.prompt
      : "";
  const itemTitle =
    itemDetail?.content && typeof itemDetail.content.title === "string"
      ? itemDetail.content.title
      : itemDetail?.topic ?? "";

  // Build unified criterion rows for Council A / B / Moderator comparison table.
  const councilComparisonRows = useMemo(() => {
    if (!councilData) return [];
    const exA = councilData.examiner_a as Partial<WritingAssessment> | null | undefined;
    const exB = councilData.examiner_b as Partial<WritingAssessment> | null | undefined;
    const finalCriteria = Array.isArray(councilData.final_criteria)
      ? councilData.final_criteria
      : [];

    const names: string[] = [];
    const register = (name?: string) => {
      if (name && !names.includes(name)) names.push(name);
    };
    exA?.criteria?.forEach((c) => register(c.criterion));
    exB?.criteria?.forEach((c) => register(c.criterion));
    finalCriteria.forEach((c) => register(c.criterion));

    return names.map((name) => {
      const a = exA?.criteria?.find((c) => c.criterion === name) ?? null;
      const b = exB?.criteria?.find((c) => c.criterion === name) ?? null;
      const f = finalCriteria.find((c) => c.criterion === name) ?? null;
      return { criterion: name, a, b, finalBand: f?.band ?? null };
    });
  }, [councilData]);

  return (
    <div className="space-y-6">
      {/* Header & Item Selector */}
      <section className="rounded-xl border border-line bg-surface p-5">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-line pb-4">
          <div>
            <h1 className="text-xl font-bold text-ink">Luyện & Chấm điểm Writing Academic</h1>
            <p className="mt-1 text-sm text-muted">
              Hỗ trợ Chấm tiêu chuẩn (UC-02) và Hội đồng 2 giám khảo + Moderator (UC-07) với trích
              dẫn bằng chứng chính xác theo từng ký tự Unicode.
            </p>
          </div>

          {/* Grading Mode Toggle */}
          <div className="flex flex-col gap-1.5">
            <span className="text-xs font-semibold uppercase tracking-wide text-muted">
              Chế độ chấm bài
            </span>
            <div
              role="group"
              aria-label="Chế độ chấm Writing"
              className="inline-flex rounded-lg border border-line bg-paper p-1"
            >
              <button
                type="button"
                onClick={() => setGradingMode("standard")}
                disabled={submitting || retrying}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                  gradingMode === "standard"
                    ? "bg-accent text-white"
                    : "text-muted hover:text-ink"
                }`}
              >
                Chấm tiêu chuẩn (UC-02)
              </button>
              <button
                type="button"
                onClick={() => setGradingMode("council")}
                disabled={submitting || retrying}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                  gradingMode === "council"
                    ? "bg-accent text-white"
                    : "text-muted hover:text-ink"
                }`}
              >
                Chấm Hội đồng (UC-07)
              </button>
            </div>
          </div>
        </div>

        {/* Filter & Bank Item Selector */}
        <div className="mt-4 flex flex-wrap items-end gap-3">
          <div>
            <label htmlFor="writing-task-filter" className="block text-xs font-semibold text-muted">
              Lọc loại đề
            </label>
            <select
              id="writing-task-filter"
              value={taskFilter}
              onChange={(e) => {
                const nextFilter = e.target.value as TaskFilter;
                setTaskFilter(nextFilter);
                const nextList =
                  nextFilter === "all"
                    ? items
                    : items.filter((it) => inferTaskType(it) === nextFilter);
                if (nextList.length > 0 && !nextList.some((it) => it.item_id === selectedItemId)) {
                  setSelectedItemId(nextList[0].item_id);
                }
              }}
              className="mt-1 rounded-md border border-line bg-paper px-3 py-1.5 text-sm text-ink focus:border-accent focus:outline-none"
            >
              <option value="all">Tất cả ({items.length})</option>
              <option value="task1">Task 1 (Biểu đồ / Bảng số liệu)</option>
              <option value="task2">Task 2 (Bài luận)</option>
            </select>
          </div>

          <div className="min-w-[260px] flex-1">
            <label htmlFor="writing-item-select" className="block text-xs font-semibold text-muted">
              Chọn đề trong ngân hàng
            </label>
            <select
              id="writing-item-select"
              value={selectedItemId}
              onChange={(e) => setSelectedItemId(e.target.value)}
              disabled={loadingItems || filteredItems.length === 0}
              className="mt-1 w-full rounded-md border border-line bg-paper px-3 py-1.5 text-sm text-ink focus:border-accent focus:outline-none"
            >
              {filteredItems.length === 0 && (
                <option value="">{loadingItems ? "Đang tải đề..." : "Không có đề phù hợp"}</option>
              )}
              {filteredItems.map((it) => (
                <option key={it.item_id} value={it.item_id}>
                  [{it.item_id}] {it.topic.replace(/_/g, " ")} · {it.question_type} (Band{" "}
                  {it.target_band.toFixed(1)})
                </option>
              ))}
            </select>
          </div>
        </div>
      </section>

      {!isLearner && activeAccount && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950">
          Bạn đang đăng nhập bằng tài khoản Giáo viên ({displayName(activeAccount)}). Bạn có thể xem
          đề mẫu và lịch sử bài làm của học viên trong lớp; thao tác lưu nháp và nộp bài luyện tập
          chỉ dành cho Học viên.
        </div>
      )}

      {/* Error Banner + Retry-Scoring Button on 422 SCORING_FAILED */}
      {errorMessage && (
        <div
          ref={errorRef}
          tabIndex={-1}
          role="alert"
          data-testid="writing-error-banner"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900"
        >
          <span>{errorMessage}</span>
          {failedAttemptId && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={retrying}
                onClick={() => void handleRetryScoring(failedAttemptId)}
                className="rounded-md bg-red-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-red-800 disabled:opacity-50"
              >
                {retrying ? "Đang thử chấm lại..." : "Thử chấm lại"}
              </button>
              <button
                type="button"
                disabled={retrying}
                onClick={() => {
                  setFailedAttemptId(null);
                  setErrorMessage(null);
                }}
                className="rounded-md border border-red-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-100 disabled:opacity-50"
              >
                Sửa bài và nộp lần mới
              </button>
            </div>
          )}
        </div>
      )}
      {failedAttemptId && (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-xs text-muted">
            Bài đã được lưu trên máy chủ. "Thử chấm lại" sẽ chấm đúng bản đã nộp. Muốn sửa bài, hãy chọn
            "Sửa bài và nộp lần mới".
          </p>
          {/* Reopened from history: no error banner, so offer the unlock action here (the retry
              button lives in the results panel). */}
          {!errorMessage && (
            <button
              type="button"
              disabled={retrying}
              onClick={() => setFailedAttemptId(null)}
              className="rounded-md border border-line bg-surface px-3 py-1.5 text-xs font-semibold text-ink hover:bg-subtle disabled:opacity-50"
            >
              Sửa bài và nộp lần mới
            </button>
          )}
        </div>
      )}

      {activeRunId && (submitting || retrying) && (
        <AgentProgressStepper runId={activeRunId} active={submitting || retrying} />
      )}

      {/* Main Two-Column Workbench */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left Column: Prompt, Task 1 DataTableViewer & Essay Editor */}
        <div className="space-y-4 lg:col-span-7">
          {loadingItemDetail ? (
            <div className="rounded-xl border border-line bg-surface p-6 text-sm text-muted">
              Đang tải đề bài...
            </div>
          ) : itemDetail ? (
            <>
              <section className="rounded-xl border border-line bg-surface p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="rounded bg-accent-soft px-2 py-0.5 font-mono text-xs font-semibold text-accent">
                    {taskType === "task1" ? "Writing Task 1" : "Writing Task 2"} ·{" "}
                    {itemDetail.item_id}
                  </span>
                  <span className="text-xs text-muted tabular-nums">
                    Tối thiểu {minWords} từ · Thời gian tham khảo{" "}
                    {itemDetail.recommended_minutes ?? (taskType === "task1" ? 20 : 40)} phút
                  </span>
                </div>
                {itemTitle && <h2 className="mt-2 text-base font-bold text-ink">{itemTitle}</h2>}
                <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-ink">
                  {promptText}
                </p>
              </section>

              {taskType === "task1" &&
                (task1Assets.tables.length > 0 || task1Assets.chartImage) && (
                  <DataTableViewer
                    tables={task1Assets.tables}
                    chartImage={task1Assets.chartImage}
                    title={`Số liệu & Biểu đồ · ${itemDetail.item_id}`}
                  />
                )}

              {isLearner && (
                <TimerBar
                  key={`${activeAccount?.user_id ?? "anon"}:${selectedItemId}`}
                  recommendedMinutes={
                    itemDetail.recommended_minutes ?? (taskType === "task1" ? 20 : 40)
                  }
                  initialElapsedSeconds={initialElapsedSeconds}
                  onTick={(sec) => {
                    elapsedRef.current = sec;
                  }}
                  onPause={(sec) => {
                    elapsedRef.current = sec;
                    return handleSaveDraft(sec);
                  }}
                  label="Đồng hồ Writing (tham khảo)"
                />
              )}

              {/* Essay Editor */}
              <section className="rounded-xl border border-line bg-surface p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label htmlFor="writing-essay-textarea" className="text-sm font-semibold text-ink">
                    Bài viết của bạn (Tiếng Anh)
                  </label>
                  <div className="flex items-center gap-2 text-xs tabular-nums">
                    <span
                      data-testid="live-word-count"
                      className={`rounded-full px-2.5 py-0.5 font-semibold ${
                        liveWordCount >= minWords
                          ? "bg-emerald-100 text-emerald-900"
                          : "bg-subtle text-ink"
                      }`}
                    >
                      {liveWordCount} / {minWords} từ
                    </span>
                    {liveWordCount > 0 && liveWordCount < minWords && (
                      <span className="text-amber-800">Dưới ngưỡng khuyến nghị</span>
                    )}
                  </div>
                </div>

                <textarea
                  id="writing-essay-textarea"
                  rows={14}
                  value={essayText}
                  onChange={(e) => setEssayText(e.target.value)}
                  disabled={!isLearner || submitting || retrying}
                  readOnly={failedAttemptId !== null}
                  placeholder="Write your IELTS Academic essay in English here..."
                  className="mt-3 w-full rounded-lg border border-line bg-paper p-3.5 font-sans text-sm leading-7 text-ink placeholder:text-muted focus:border-accent focus:outline-none disabled:opacity-60"
                />

                <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="text-xs text-muted">
                    {draftNotice ?? "Nhấn Tạm dừng hoặc Lưu nháp để giữ bài viết và thời gian."}
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={!isLearner || savingDraft || submitting || retrying}
                      onClick={() => void handleSaveDraft()}
                      className="rounded-md border border-line bg-paper px-3.5 py-2 text-xs font-semibold text-ink hover:bg-subtle disabled:opacity-50"
                    >
                      {savingDraft ? "Đang lưu..." : "Lưu nháp"}
                    </button>
                    <button
                      type="button"
                      disabled={
                        !isLearner || submitting || retrying || liveWordCount === 0
                      }
                      onClick={() => setConfirmOpen(true)}
                      className="rounded-md bg-accent px-4 py-2 text-xs font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
                    >
                      {submitting
                        ? "Đang chấm bài..."
                        : gradingMode === "council"
                          ? "Nộp bài (Chấm Hội đồng)"
                          : "Nộp bài (Chấm tiêu chuẩn)"}
                    </button>
                  </div>
                </div>
              </section>
            </>
          ) : null}
        </div>

        {/* Right Column: Assessment Results, Highlighted Essay, Council Table & History */}
        <div className="space-y-4 lg:col-span-5">
          {activeAttempt ? (
            <section className="space-y-4 rounded-xl border border-line bg-surface p-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
                <div>
                  <h2 className="text-base font-bold text-ink">
                    Kết quả chấm ({activeAttempt.uc_type === "uc07" ? "Hội đồng UC-07" : "Tiêu chuẩn UC-02"})
                  </h2>
                  <div className="font-mono text-xs text-muted">{activeAttempt.attempt_id}</div>
                </div>
                {(activeAttempt.status === "failed" || activeAttempt.status === "submitted") && (
                  <button
                    type="button"
                    disabled={retrying}
                    onClick={() => void handleRetryScoring(activeAttempt.attempt_id)}
                    className="rounded-md bg-red-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-800 disabled:opacity-50"
                  >
                    {retrying ? "Đang thử chấm lại..." : "Thử chấm lại"}
                  </button>
                )}
              </div>

              <ScoreBadge
                status={activeAttempt.status}
                band={activeAttempt.overall_band}
                scoreSource={activeAttempt.score_source}
                disclaimer={
                  typeof activeAttempt.assessment?.disclaimer === "string"
                    ? activeAttempt.assessment.disclaimer
                    : undefined
                }
                arbitrationMetrics={arbitrationMetrics}
                label="Overall Writing Band"
              />

              {/* Flags */}
              {activeAttempt.flags.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {activeAttempt.flags.map((flag) => (
                    <span
                      key={flag}
                      className="rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-950"
                    >
                      {FLAG_LABELS[flag] ?? flag}
                    </span>
                  ))}
                </div>
              )}

              {/* Highlighted Essay Evidence View */}
              {submittedEssayText.trim().length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">
                      Bài viết & Trích dẫn bằng chứng ({highlightSpans.length} đoạn)
                    </h3>
                    {activeSpanIndex !== null && (
                      <button
                        type="button"
                        onClick={() => setActiveSpanIndex(null)}
                        className="text-xs font-medium text-accent hover:underline"
                      >
                        Bỏ chọn trích dẫn
                      </button>
                    )}
                  </div>
                  <EssaySpanHighlighter
                    essayText={submittedEssayText}
                    spans={highlightSpans}
                    activeSpanIndex={activeSpanIndex}
                    onSelectSpan={setActiveSpanIndex}
                  />
                </div>
              )}

              {/* UC-07 Council Comparison Table: Examiner A / Examiner B / Moderator */}
              {councilData && (
                <div data-testid="council-comparison" className="space-y-3 border-t border-line pt-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-bold text-ink">
                      Bảng so sánh Giám khảo A / Giám khảo B / Moderator
                    </h3>
                    {typeof councilData.resolution_status === "string" && (
                      <span className="rounded bg-subtle px-2 py-0.5 text-xs font-semibold text-ink">
                        {RESOLUTION_LABELS[councilData.resolution_status] ??
                          councilData.resolution_status}
                      </span>
                    )}
                  </div>

                  {isPendingReview ? (
                    <p
                      data-testid="council-pending-hidden-notice"
                      className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950"
                    >
                      Bảng điểm chi tiết của Giám khảo A, Giám khảo B, Moderator và chỉ số phân xử
                      được ẩn cho đến khi giáo viên hoàn tất thẩm định.
                    </p>
                  ) : (
                    <>
                      <div className="overflow-x-auto rounded-md border border-line">
                        <table className="min-w-full border-collapse text-left text-xs">
                          <thead className="bg-subtle text-ink">
                            <tr>
                              <th className="border-b border-line px-3 py-2 font-semibold">Tiêu chí</th>
                              <th className="border-b border-line px-3 py-2 font-semibold">Giám khảo A</th>
                              <th className="border-b border-line px-3 py-2 font-semibold">Giám khảo B</th>
                              <th className="border-b border-line px-3 py-2 font-semibold">Moderator / Cuối</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line tabular-nums">
                            {councilComparisonRows.map((row) => (
                              <tr key={row.criterion}>
                                <td className="px-3 py-2 font-medium text-ink">{row.criterion}</td>
                                <td className="px-3 py-2 text-ink">{formatBandCell(row.a?.band)}</td>
                                <td className="px-3 py-2 text-ink">{formatBandCell(row.b?.band)}</td>
                                <td className="px-3 py-2 font-semibold text-accent">
                                  {formatBandCell(row.finalBand)}
                                </td>
                              </tr>
                            ))}
                            <tr className="bg-paper font-bold">
                              <td className="px-3 py-2 text-ink">Overall Band</td>
                              <td className="px-3 py-2 text-ink">
                                {formatBandCell(
                                  (councilData.examiner_a as Partial<WritingAssessment> | null)
                                    ?.overall_band,
                                )}
                              </td>
                              <td className="px-3 py-2 text-ink">
                                {formatBandCell(
                                  (councilData.examiner_b as Partial<WritingAssessment> | null)
                                    ?.overall_band,
                                )}
                              </td>
                              <td className="px-3 py-2 text-accent">
                                {formatBandCell(
                                  typeof councilData.final_band === "number"
                                    ? councilData.final_band
                                    : activeAttempt.overall_band,
                                )}
                              </td>
                            </tr>
                          </tbody>
                        </table>
                      </div>

                      {councilData.moderator_decision && (
                        <div className="rounded-lg border border-line bg-paper p-3 text-xs leading-relaxed">
                          <div className="font-semibold text-ink">
                            Quyết định Moderator (Tham chiếu:{" "}
                            {councilData.moderator_decision.cited_examiner})
                          </div>
                          <p className="mt-1 text-ink">{councilData.moderator_decision.rationale}</p>
                          {councilData.moderator_decision.out_of_range_justification && (
                            <p className="mt-1 text-amber-900">
                              Giải trình ngoài khoảng A–B:{" "}
                              {councilData.moderator_decision.out_of_range_justification}
                            </p>
                          )}
                          {councilData.moderator_decision.cited_quotes?.length > 0 && (
                            <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-muted">
                              {councilData.moderator_decision.cited_quotes.map((q, idx) => (
                                <li key={idx}>“{q}”</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}

              {/* UC-02 Single-Examiner Criteria Breakdown */}
              {singleData && Array.isArray(singleData.criteria) && singleData.criteria.length > 0 && (
                <div className="space-y-2.5 border-t border-line pt-3">
                  <h3 className="text-sm font-bold text-ink">Nhận xét theo 4 tiêu chí IELTS</h3>
                  {singleData.criteria.map((crit) => (
                    <div
                      key={crit.criterion}
                      className="rounded-lg border border-line bg-paper p-3 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-ink">{crit.criterion}</span>
                        {!isPendingReview && typeof crit.band === "number" && (
                          <span className="rounded bg-accent-soft px-2 py-0.5 font-mono font-bold text-accent tabular-nums">
                            Band {crit.band.toFixed(1)}
                          </span>
                        )}
                      </div>
                      <p className="mt-1.5 leading-relaxed text-ink">{crit.comment}</p>
                      {crit.descriptor_refs?.length > 0 && (
                        <div className="mt-1.5 flex flex-wrap gap-1">
                          {crit.descriptor_refs.map((ref) => (
                            <span
                              key={ref}
                              className="rounded bg-subtle px-1.5 py-0.5 font-mono text-[11px] text-muted"
                            >
                              {ref}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {/* Corrections */}
              {corrections.length > 0 && (
                <div className="space-y-2 border-t border-line pt-3">
                  <h3 className="text-sm font-bold text-ink">Gợi ý chỉnh sửa ({corrections.length})</h3>
                  <ul className="space-y-2">
                    {corrections.map((c, idx) => (
                      <li
                        key={idx}
                        className="rounded-lg border border-line bg-paper p-3 text-xs leading-relaxed"
                      >
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="rounded bg-subtle px-1.5 py-0.5 font-mono text-[11px] uppercase text-muted">
                            {c.category}
                          </span>
                          {c.note_ref && (
                            <span className="font-mono text-[11px] text-accent">{c.note_ref}</span>
                          )}
                        </div>
                        <div className="mt-1">
                          <span className="line-through text-red-800">{c.original}</span>{" "}
                          <span className="font-semibold text-emerald-900">→ {c.suggestion}</span>
                        </div>
                        <p className="mt-1 text-muted">{c.reason}</p>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          ) : (
            <section className="rounded-xl border border-dashed border-line bg-surface p-5 text-sm text-muted">
              Chọn chế độ chấm và nộp bài để xem điểm Band, phân tích 4 tiêu chí IELTS, highlight
              bằng chứng trực tiếp trên bài viết hoặc bảng so sánh Hội đồng A / B / Moderator.
            </section>
          )}

          {/* Attempt History for Selected Item */}
          <section className="rounded-xl border border-line bg-surface p-5">
            <h3 className="text-sm font-bold text-ink">Lịch sử bài làm cho đề này</h3>
            {attempts.length === 0 ? (
              <p className="mt-2 text-xs text-muted">Chưa có bài nộp nào cho đề này.</p>
            ) : (
              <ul className="mt-3 space-y-2">
                {attempts.map((att) => (
                  <li
                    key={att.attempt_id}
                    className="flex items-center justify-between gap-2 rounded-lg border border-line bg-paper px-3 py-2 text-xs"
                  >
                    <div>
                      <div className="font-mono font-semibold text-ink">{att.attempt_id}</div>
                      <div className="text-muted">
                        {att.uc_type === "uc07" ? "Hội đồng" : "Tiêu chuẩn"} · Trạng thái:{" "}
                        <span className="font-medium text-ink">{ATTEMPT_STATUS_LABELS[att.status] ?? att.status}</span>
                        {att.status !== "pending_review" && att.overall_band !== null
                          ? ` · Band ${att.overall_band.toFixed(1)}`
                          : ""}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleOpenAttempt(att.attempt_id)}
                      className="rounded-md border border-line bg-surface px-2.5 py-1 font-semibold text-ink hover:bg-subtle"
                    >
                      Xem
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>

      {/* Explicit Submission Confirmation Modal */}
      <ConfirmModal
        open={confirmOpen}
        title="Xác nhận nộp bài Writing"
        description={
          gradingMode === "council"
            ? `Nộp bài (${liveWordCount} từ) để chấm bằng Hội đồng 2 giám khảo + Moderator (UC-07)? Sau khi nộp bài sẽ được khóa và gửi tới hệ thống chấm điểm.`
            : `Nộp bài (${liveWordCount} từ) để chấm tiêu chuẩn (UC-02)? Sau khi nộp bài sẽ được khóa và gửi tới hệ thống chấm điểm.`
        }
        confirmLabel="Xác nhận nộp bài"
        cancelLabel="Quay lại sửa"
        busy={submitting}
        onConfirm={() => void handleConfirmSubmit()}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
}

export default WritingPage;
