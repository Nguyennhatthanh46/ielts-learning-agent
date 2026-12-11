import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  ArbitrationMetrics,
  AttemptDetail,
  AttemptSummary,
  BankItemDetail,
  ClassWeeklyReport,
  CouncilAssessment,
  DISCLAIMER_TEACHER,
  DataTableAsset,
  DemoAccount,
  EscalationPayload,
  ReviewQueueResponse,
  Skill,
  SystemMetricsResponse,
  TranscriptTurn,
  WeeklyProgressReport,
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
  HighlightSpan,
  ScoreBadge,
} from "./components";
import {
  SKILL_LABELS,
  addDays,
  formatDateTimeVi,
  formatDateVi,
  formatRate,
  mondayOf,
  todayVn,
} from "./PlanProgressPage";

export interface TeacherPageProps {
  activeAccount: DemoAccount | null;
  onPendingCountChange?: (count: number) => void;
}

// ---------------------------------------------------------------------------
// Constants & deterministic helpers (exported for unit tests)
// ---------------------------------------------------------------------------

export const BAND_OPTIONS: number[] = Array.from({ length: 19 }, (_, idx) => idx * 0.5);

export const WRITING_TASK1_CRITERIA = [
  "Task Achievement",
  "Coherence and Cohesion",
  "Lexical Resource",
  "Grammatical Range and Accuracy",
] as const;

export const WRITING_TASK2_CRITERIA = [
  "Task Response",
  "Coherence and Cohesion",
  "Lexical Resource",
  "Grammatical Range and Accuracy",
] as const;

export const SPEAKING_TEXT_CRITERIA = [
  "Fluency and Coherence",
  "Lexical Resource",
  "Grammatical Range and Accuracy",
] as const;

const TASK1_QUESTION_SUBTYPES = new Set([
  "task1",
  "line_graph",
  "bar_chart",
  "pie_chart",
  "table",
  "bar_chart_and_table",
  "process",
  "map",
  "diagram",
  "mixed_charts",
]);

const PENDING_REASON_LABELS: Record<string, string> = {
  escalated_to_teacher: "Hội đồng chuyển tiếp giáo viên",
  possible_plagiarism: "Nghi vấn đạo văn (≥ 0.80)",
  score_jump: "Điểm nhảy bất thường (≥ 1.5 band)",
};

const FLAG_LABELS: Record<string, string> = {
  under_length: "Chưa đủ số từ tối thiểu",
  off_topic: "Có dấu hiệu lạc đề",
  possible_plagiarism: "Nghi vấn trùng lặp nguồn",
  injection_detected: "Phát hiện can thiệp hướng dẫn",
  short_responses: "Nhiều lượt trả lời quá ngắn",
};

const UC_LABELS: Record<string, string> = {
  uc01: "UC-01 · Đầu vào",
  uc02: "UC-02 · Writing chuẩn",
  uc03: "UC-03 · Speaking 3 phần",
  uc04: "UC-04 · Reading / Listening",
  uc07: "UC-07 · Writing Hội đồng",
  uc05: "UC-05 · Bộ nhớ & Kế hoạch",
  uc10: "UC-10 · Báo cáo & Duyệt điểm",
  assistant_chat: "Chat · Trợ lý AI",
};

const ATTEMPT_STATUS_VI: Record<AttemptSummary["status"], string> = {
  draft: "Bản nháp",
  submitted: "Đang chấm",
  pending_review: "Chờ thẩm định",
  scored: "Đã chấm",
  rejected: "Đã từ chối",
  failed: "Chấm lỗi",
};

const REPORT_STATUS_VI: Record<
  WeeklyProgressReport["publication_status"],
  { label: string; className: string }
> = {
  preview: { label: "Bản xem trước", className: "bg-accent-soft text-accent" },
  awaiting_teacher_review: { label: "Chờ giáo viên duyệt", className: "bg-amber-100 text-amber-900" },
  published: { label: "Đã phát hành", className: "bg-emerald-100 text-emerald-900" },
};

/** Exact integer half-band rounding matching backend/deterministic.py::compute_band. */
export function computeBandIelts(scores: number[]): number {
  if (scores.length === 0) return 0;
  const n = scores.length;
  const doubleSum = scores.reduce((acc, val) => acc + Math.round(val * 2), 0);
  const floorVal = Math.floor(doubleSum / (2 * n));
  const rem = doubleSum - 2 * n * floorVal;
  if (2 * rem < n) return floorVal;
  if (2 * rem < 3 * n) return floorVal + 0.5;
  return floorVal + 1;
}

/** Infer Task 1 vs Task 2 across UC-02, UC-07 (including both-examiner failure), and seed items. */
export function inferWritingTaskType(
  detail: AttemptDetail,
  bankItem?: BankItemDetail | null,
): "task1" | "task2" {
  const assessment = detail.assessment;
  if (assessment && typeof assessment === "object") {
    const exA =
      assessment.examiner_a && typeof assessment.examiner_a === "object"
        ? (assessment.examiner_a as Record<string, unknown>)
        : null;
    const exB =
      assessment.examiner_b && typeof assessment.examiner_b === "object"
        ? (assessment.examiner_b as Record<string, unknown>)
        : null;

    for (const src of [assessment, exA, exB]) {
      if (src?.task_type === "task1" || src?.task_type === "task2") {
        return src.task_type;
      }
    }

    for (const list of [
      assessment.criteria,
      assessment.final_criteria,
      exA?.criteria,
      exB?.criteria,
    ]) {
      if (Array.isArray(list)) {
        const names = new Set(
          list
            .filter((c): c is Record<string, unknown> => Boolean(c && typeof c === "object"))
            .map((c) => String(c.criterion ?? "")),
        );
        if (names.has("Task Achievement")) return "task1";
        if (names.has("Task Response")) return "task2";
      }
    }
  }

  const qtype = (detail.question_type ?? "").trim().toLowerCase();
  if (TASK1_QUESTION_SUBTYPES.has(qtype)) return "task1";
  if (qtype === "task2") return "task2";
  if (detail.item_id.toUpperCase().startsWith("WT1")) return "task1";
  if (bankItem?.content && typeof bankItem.content === "object" && bankItem.content.assets) {
    return "task1";
  }
  return "task2";
}

export function getOverrideCriteriaList(
  detail: AttemptDetail,
  bankItem?: BankItemDetail | null,
): string[] {
  if (detail.skill === "speaking") {
    return [...SPEAKING_TEXT_CRITERIA];
  }
  return inferWritingTaskType(detail, bankItem) === "task1"
    ? [...WRITING_TASK1_CRITERIA]
    : [...WRITING_TASK2_CRITERIA];
}

/** Hard-lock Approve when overall_band is null or excluded from EscalationPayload.available_actions. */
export function canApproveAttempt(detail: AttemptDetail | null): boolean {
  if (!detail || detail.status !== "pending_review") return false;
  if (detail.overall_band === null || detail.overall_band === undefined) return false;
  if (
    detail.escalation_payload &&
    !detail.escalation_payload.available_actions.includes("approve")
  ) {
    return false;
  }
  return true;
}

function buildInitialOverrides(
  detail: AttemptDetail,
  criteriaList: string[],
): Record<string, string> {
  const out: Record<string, string> = {};
  const assessment = detail.assessment;

  const findBand = (list: unknown, criterion: string): number | null => {
    if (!Array.isArray(list)) return null;
    const hit = (list as Array<Record<string, unknown>>).find((c) => c?.criterion === criterion);
    return hit && typeof hit.band === "number" ? hit.band : null;
  };

  const exA =
    assessment && typeof assessment.examiner_a === "object" && assessment.examiner_a !== null
      ? (assessment.examiner_a as Record<string, unknown>)
      : null;
  const exB =
    assessment && typeof assessment.examiner_b === "object" && assessment.examiner_b !== null
      ? (assessment.examiner_b as Record<string, unknown>)
      : null;

  for (const crit of criteriaList) {
    const direct =
      findBand(assessment?.criteria, crit) ?? findBand(assessment?.final_criteria, crit);
    if (direct !== null) {
      out[crit] = direct.toFixed(1);
      continue;
    }
    const bandA = findBand(exA?.criteria, crit);
    const bandB = findBand(exB?.criteria, crit);
    if (bandA !== null && bandB !== null) {
      out[crit] = computeBandIelts([bandA, bandB]).toFixed(1);
    } else if (bandA !== null) {
      out[crit] = bandA.toFixed(1);
    } else if (bandB !== null) {
      out[crit] = bandB.toFixed(1);
    } else {
      out[crit] = "6.0";
    }
  }
  return out;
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
    "resolution_status" in assessment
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
      const name = typeof entry.criterion === "string" ? entry.criterion : "Tiêu chí";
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
            label: prefix ? `${prefix} · ${name}` : name,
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

function errorMessageOf(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message_vi : fallback;
}

function formatPct(rate: number): string {
  return `${(rate * 100).toFixed(2)}%`;
}

// ---------------------------------------------------------------------------
// TeacherPage (T19f - UC-10 Review Queue, Class Report & 5 System Metrics)
// ---------------------------------------------------------------------------

type PendingModalDecision = "approve" | "override" | "reject" | null;

export function TeacherPage({ activeAccount, onPendingCountChange }: TeacherPageProps) {
  const isTeacher = activeAccount?.role === "teacher";
  const currentMonday = mondayOf(todayVn());

  // 1. Review Queue & Selected Attempt Detail
  const [queue, setQueue] = useState<ReviewQueueResponse>({ pending_count: 0, items: [] });
  const [queueLoading, setQueueLoading] = useState(false);
  const [queueError, setQueueError] = useState<string | null>(null);

  const [selectedAttemptId, setSelectedAttemptId] = useState<string | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<AttemptDetail | null>(null);
  const [selectedBankItem, setSelectedBankItem] = useState<BankItemDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [activeSpanIndex, setActiveSpanIndex] = useState<number | null>(null);

  // Review Decision Form & ConfirmModal state
  const [overrideBands, setOverrideBands] = useState<Record<string, string>>({});
  const [overrideReason, setOverrideReason] = useState("");
  const [approveNote, setApproveNote] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [modalDecision, setModalDecision] = useState<PendingModalDecision>(null);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [reviewNotice, setReviewNotice] = useState<string | null>(null);
  const [reviewBusy, setReviewBusy] = useState(false);
  const [reviewRunId, setReviewRunId] = useState<string | null>(null);

  // 2. Class Weekly Report & Individual Learner Drill-down
  const [selectedClassId, setSelectedClassId] = useState<string>("");
  const [periodStart, setPeriodStart] = useState<string>(currentMonday);
  const [classReport, setClassReport] = useState<ClassWeeklyReport | null>(null);
  const [classLoading, setClassLoading] = useState(false);
  const [classError, setClassError] = useState<string | null>(null);

  const [inspectedLearnerId, setInspectedLearnerId] = useState<string | null>(null);
  const [learnerReport, setLearnerReport] = useState<WeeklyProgressReport | null>(null);
  const [learnerAttempts, setLearnerAttempts] = useState<AttemptSummary[]>([]);
  const [learnerLoading, setLearnerLoading] = useState(false);
  const [learnerError, setLearnerError] = useState<string | null>(null);

  // 3. System Observability Metrics (5 KPIs)
  const [metrics, setMetrics] = useState<SystemMetricsResponse | null>(null);
  const [metricsLoading, setMetricsLoading] = useState(false);
  const [metricsError, setMetricsError] = useState<string | null>(null);

  const accountRef = useRef<string | null>(null);
  accountRef.current = activeAccount?.user_id ?? null;

  const loadQueue = useCallback(async () => {
    const owner = accountRef.current;
    setQueueLoading(true);
    setQueueError(null);
    try {
      const data = await api.getTeacherReviewQueue();
      if (accountRef.current === owner) {
        setQueue(data);
        onPendingCountChange?.(data.pending_count);
      }
    } catch (err) {
      if (accountRef.current === owner) {
        setQueueError(errorMessageOf(err, "Không thể tải hàng đợi thẩm định."));
      }
    } finally {
      if (accountRef.current === owner) setQueueLoading(false);
    }
  }, [onPendingCountChange]);

  const loadClassReport = useCallback(async (classId: string, weekStart: string) => {
    if (!classId) return;
    const owner = accountRef.current;
    setClassLoading(true);
    setClassError(null);
    try {
      const data = await api.getTeacherClassReport({ class_id: classId, period_start: weekStart });
      if (accountRef.current === owner) {
        setClassReport(data);
      }
    } catch (err) {
      if (accountRef.current === owner) {
        setClassReport(null);
        setClassError(errorMessageOf(err, "Không thể tải báo cáo tổng hợp lớp."));
      }
    } finally {
      if (accountRef.current === owner) setClassLoading(false);
    }
  }, []);

  const loadMetrics = useCallback(async () => {
    const owner = accountRef.current;
    setMetricsLoading(true);
    setMetricsError(null);
    try {
      const data = await api.getSystemMetrics();
      if (accountRef.current === owner) {
        setMetrics(data);
      }
    } catch (err) {
      if (accountRef.current === owner) {
        setMetricsError(errorMessageOf(err, "Không thể tải chỉ số hệ thống."));
      }
    } finally {
      if (accountRef.current === owner) setMetricsLoading(false);
    }
  }, []);

  const loadLearnerDrilldown = useCallback(async (learnerId: string, weekStart: string) => {
    const owner = accountRef.current;
    setLearnerLoading(true);
    setLearnerError(null);
    try {
      const [rep, attList] = await Promise.all([
        api.getWeeklyReport({ learner_id: learnerId, period_start: weekStart }, createRunId()),
        api.listAttempts({ learner_id: learnerId }),
      ]);
      if (accountRef.current === owner) {
        setLearnerReport(rep);
        setLearnerAttempts(attList.filter((a) => a.status !== "draft"));
      }
    } catch (err) {
      if (accountRef.current === owner) {
        setLearnerReport(null);
        setLearnerAttempts([]);
        setLearnerError(errorMessageOf(err, "Không thể tải dữ liệu học viên."));
      }
    } finally {
      if (accountRef.current === owner) setLearnerLoading(false);
    }
  }, []);

  // Reset and load teacher dashboard whenever activeAccount changes.
  // Deliberately does NOT auto-open any attempt detail so view_submission audit logs only fire on explicit teacher clicks.
  useEffect(() => {
    setQueue({ pending_count: 0, items: [] });
    setSelectedAttemptId(null);
    setSelectedDetail(null);
    setSelectedBankItem(null);
    setModalDecision(null);
    setDecisionError(null);
    setReviewNotice(null);
    setClassReport(null);
    setInspectedLearnerId(null);
    setLearnerReport(null);
    setLearnerAttempts([]);
    setMetrics(null);
    setPeriodStart(currentMonday);

    if (!isTeacher || !activeAccount) return;

    const initialClass = activeAccount.allowed_class_ids[0] ?? "";
    setSelectedClassId(initialClass);
    void Promise.all([
      loadQueue(),
      initialClass ? loadClassReport(initialClass, currentMonday) : Promise.resolve(),
      loadMetrics(),
    ]);
  }, [activeAccount?.user_id, isTeacher, currentMonday, loadQueue, loadClassReport, loadMetrics]);

  // Open an attempt detail only when the teacher explicitly selects it.
  const handleSelectAttempt = useCallback(async (attemptId: string) => {
    const owner = accountRef.current;
    setSelectedAttemptId(attemptId);
    setDetailLoading(true);
    setDetailError(null);
    setDecisionError(null);
    setReviewNotice(null);
    setActiveSpanIndex(null);

    try {
      const detail = await api.getAttemptDetail(attemptId);
      if (accountRef.current !== owner) return;

      const bankItem = await api.getBankItem(detail.item_id, detail.attempt_id).catch(() => null);
      if (accountRef.current !== owner) return;

      const criteria = getOverrideCriteriaList(detail, bankItem);
      setSelectedDetail(detail);
      setSelectedBankItem(bankItem);
      setOverrideBands(buildInitialOverrides(detail, criteria));
      setOverrideReason("");
      setApproveNote("");
      setRejectReason("");
    } catch (err) {
      if (accountRef.current === owner) {
        setSelectedDetail(null);
        setSelectedBankItem(null);
        setDetailError(errorMessageOf(err, "Không thể tải chi tiết bài nộp."));
      }
    } finally {
      if (accountRef.current === owner) setDetailLoading(false);
    }
  }, []);

  const criteriaList = useMemo(
    () => (selectedDetail ? getOverrideCriteriaList(selectedDetail, selectedBankItem) : []),
    [selectedDetail, selectedBankItem],
  );

  const parsedOverrideScores = useMemo(() => {
    if (criteriaList.length === 0) return null;
    const nums: number[] = [];
    for (const crit of criteriaList) {
      const val = Number(overrideBands[crit]);
      if (!Number.isFinite(val) || val < 0 || val > 9 || (val * 2) % 1 !== 0) {
        return null;
      }
      nums.push(val);
    }
    return nums;
  }, [criteriaList, overrideBands]);

  const previewOverrideBand = useMemo(
    () => (parsedOverrideScores ? computeBandIelts(parsedOverrideScores) : null),
    [parsedOverrideScores],
  );

  const canApprove = useMemo(() => canApproveAttempt(selectedDetail), [selectedDetail]);

  const handleOpenOverrideModal = () => {
    setDecisionError(null);
    if (!parsedOverrideScores) {
      setDecisionError("Vui lòng chọn điểm hợp lệ (0.0–9.0, bước 0.5) cho tất cả tiêu chí.");
      return;
    }
    if (!overrideReason.trim()) {
      setDecisionError("Vui lòng nhập lý do sửa điểm (Override) trước khi xác nhận.");
      return;
    }
    setModalDecision("override");
  };

  const handleConfirmReview = async () => {
    if (!selectedDetail || !modalDecision || reviewBusy) return;

    if (modalDecision === "approve" && !canApprove) {
      setDecisionError("Không thể duyệt nguyên điểm khi bài chưa có điểm Band AI hợp lệ.");
      return;
    }
    if (modalDecision === "override" && (!parsedOverrideScores || !overrideReason.trim())) {
      setDecisionError("Vui lòng nhập đủ điểm từng tiêu chí và lý do sửa điểm.");
      return;
    }
    if (modalDecision === "reject" && !rejectReason.trim()) {
      setDecisionError("Vui lòng nhập lý do từ chối bài làm.");
      return;
    }

    const overridesPayload: Record<string, number> | null =
      modalDecision === "override"
        ? Object.fromEntries(criteriaList.map((crit) => [crit, Number(overrideBands[crit])]))
        : null;

    const reasonPayload =
      modalDecision === "override"
        ? overrideReason.trim()
        : modalDecision === "reject"
          ? rejectReason.trim()
          : approveNote.trim() || null;

    const runId = createRunId();
    setReviewRunId(runId);
    setReviewBusy(true);
    setDecisionError(null);

    try {
      const updated = await api.reviewTeacherAttempt(
        selectedDetail.attempt_id,
        {
          decision: modalDecision,
          confirmed: true,
          reason: reasonPayload,
          criteria_overrides: overridesPayload,
        },
        runId,
      );
      setSelectedDetail(updated);
      setModalDecision(null);
      setReviewNotice(
        modalDecision === "approve"
          ? `Đã duyệt giữ nguyên điểm Band ${updated.overall_band?.toFixed(1) ?? "—"} cho bài ${updated.attempt_id}.`
          : modalDecision === "override"
            ? `Đã cập nhật điểm sửa đổi Band ${updated.overall_band?.toFixed(1) ?? "—"} cho bài ${updated.attempt_id}.`
            : `Đã từ chối bài làm ${updated.attempt_id} (trạng thái khóa bất biến rejected).`,
      );

      await Promise.all([
        loadQueue(),
        selectedClassId ? loadClassReport(selectedClassId, periodStart) : Promise.resolve(),
        loadMetrics(),
        inspectedLearnerId ? loadLearnerDrilldown(inspectedLearnerId, periodStart) : Promise.resolve(),
      ]);
    } catch (err) {
      setDecisionError(errorMessageOf(err, "Không thể thực hiện quyết định thẩm định."));
    } finally {
      setReviewBusy(false);
    }
  };

  const handleChangeClass = (nextClassId: string) => {
    setSelectedClassId(nextClassId);
    setInspectedLearnerId(null);
    setLearnerReport(null);
    setLearnerAttempts([]);
    void loadClassReport(nextClassId, periodStart);
  };

  const handleShiftWeek = (offsetWeeks: number) => {
    const nextMonday = addDays(periodStart, offsetWeeks * 7);
    if (nextMonday > currentMonday) return;
    setPeriodStart(nextMonday);
    if (selectedClassId) {
      void loadClassReport(selectedClassId, nextMonday);
    }
    if (inspectedLearnerId) {
      void loadLearnerDrilldown(inspectedLearnerId, nextMonday);
    }
  };

  const handleInspectLearner = (learnerId: string) => {
    if (inspectedLearnerId === learnerId) {
      setInspectedLearnerId(null);
      setLearnerReport(null);
      setLearnerAttempts([]);
      return;
    }
    setInspectedLearnerId(learnerId);
    void loadLearnerDrilldown(learnerId, periodStart);
  };

  const handleRefreshAll = () => {
    void Promise.all([
      loadQueue(),
      selectedClassId ? loadClassReport(selectedClassId, periodStart) : Promise.resolve(),
      loadMetrics(),
      inspectedLearnerId ? loadLearnerDrilldown(inspectedLearnerId, periodStart) : Promise.resolve(),
    ]);
  };

  // Derived data for selected attempt inspection
  const handoff = useMemo<EscalationPayload | null>(() => {
    if (!selectedDetail) return null;
    if (selectedDetail.escalation_payload) {
      return selectedDetail.escalation_payload;
    }
    return {
      current_state: {
        attempt_id: selectedDetail.attempt_id,
        learner_id: selectedDetail.learner_id,
        item_id: selectedDetail.item_id,
        skill: selectedDetail.skill,
        uc_type: selectedDetail.uc_type,
        status: selectedDetail.status,
        overall_band: selectedDetail.overall_band,
      },
      attempts_and_diagnostics: {
        pending_reasons: selectedDetail.pending_reasons,
        flags: selectedDetail.flags,
      },
      available_actions:
        selectedDetail.status !== "pending_review"
          ? []
          : selectedDetail.overall_band !== null
            ? ["approve", "override", "reject"]
            : ["override", "reject"],
    };
  }, [selectedDetail]);

  const highlightSpans = useMemo(
    () => collectWritingSpans(selectedDetail?.assessment ?? null, selectedDetail?.uc_type),
    [selectedDetail],
  );

  const task1Assets = useMemo(() => extractTask1Assets(selectedBankItem), [selectedBankItem]);

  const councilAssessment =
    selectedDetail && isCouncilAssessment(selectedDetail.assessment, selectedDetail.uc_type)
      ? selectedDetail.assessment
      : null;

  const councilRows = useMemo(() => {
    if (!councilAssessment) return [];
    const exA = councilAssessment.examiner_a as Partial<WritingAssessment> | null | undefined;
    const exB = councilAssessment.examiner_b as Partial<WritingAssessment> | null | undefined;
    const finalList = Array.isArray(councilAssessment.final_criteria)
      ? councilAssessment.final_criteria
      : [];
    const names: string[] = [];
    const addName = (n?: string) => {
      if (n && !names.includes(n)) names.push(n);
    };
    exA?.criteria?.forEach((c) => addName(c.criterion));
    exB?.criteria?.forEach((c) => addName(c.criterion));
    finalList.forEach((c) => addName(c.criterion));
    if (names.length === 0 && criteriaList.length > 0) {
      criteriaList.forEach(addName);
    }
    return names.map((criterion) => ({
      criterion,
      bandA: exA?.criteria?.find((c) => c.criterion === criterion)?.band ?? null,
      bandB: exB?.criteria?.find((c) => c.criterion === criterion)?.band ?? null,
      finalBand: finalList.find((c) => c.criterion === criterion)?.band ?? null,
      commentA: exA?.criteria?.find((c) => c.criterion === criterion)?.comment ?? null,
      commentB: exB?.criteria?.find((c) => c.criterion === criterion)?.comment ?? null,
    }));
  }, [councilAssessment, criteriaList]);

  const metricUcKeys = useMemo(() => {
    if (!metrics) return [];
    const keys = new Set([
      ...Object.keys(metrics.tokens_by_uc),
      ...Object.keys(metrics.avg_latency_ms_by_uc),
    ]);
    return Array.from(keys).sort();
  }, [metrics]);

  if (!activeAccount) {
    return (
      <section className="rounded-xl border border-line bg-surface p-6 text-sm text-muted">
        Đang tải tài khoản demo...
      </section>
    );
  }

  if (!isTeacher) {
    return (
      <section
        data-testid="teacher-only-notice"
        className="rounded-xl border border-amber-300 bg-amber-50 p-6 text-sm text-amber-950"
      >
        <h1 className="text-lg font-bold">Không gian Giáo viên (UC-10 &amp; Metrics)</h1>
        <p className="mt-1">
          Chức năng Hàng đợi thẩm định điểm, Báo cáo tổng hợp lớp và Chỉ số vận hành hệ thống chỉ dành
          cho tài khoản Giáo viên.
        </p>
      </section>
    );
  }

  const essayText =
    selectedDetail?.submission && typeof selectedDetail.submission.essay_text === "string"
      ? selectedDetail.submission.essay_text
      : "";
  const transcriptTurns: TranscriptTurn[] =
    selectedDetail?.submission && Array.isArray(selectedDetail.submission.transcript)
      ? (selectedDetail.submission.transcript as TranscriptTurn[])
      : [];

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <header className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface p-5">
        <div>
          <h1 className="text-xl font-bold text-ink">
            Không gian Giáo viên — Thẩm định điểm, Báo cáo lớp &amp; Quan sát hệ thống
          </h1>
          <p className="mt-1 text-sm text-muted">
            Phụ trách lớp:{" "}
            <strong className="font-mono text-ink">
              {activeAccount.allowed_class_ids.join(", ") || "Chưa phân lớp"}
            </strong>{" "}
            · Mọi thao tác xem bài và duyệt điểm đều được ghi vào Nhật ký kiểm toán bất biến (Audit Log).
          </p>
        </div>
        <button
          type="button"
          onClick={handleRefreshAll}
          disabled={queueLoading || classLoading || metricsLoading}
          className="rounded-md border border-line bg-paper px-3.5 py-2 text-xs font-semibold text-ink hover:bg-subtle disabled:opacity-50"
        >
          Làm mới dữ liệu
        </button>
      </header>

      {/* =================================================================== */}
      {/* 1. UC-10 Teacher Review Queue & 3-Part Handoff Workspace            */}
      {/* =================================================================== */}
      <section
        data-testid="review-queue-section"
        className="rounded-xl border border-line bg-surface p-5 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
          <div className="flex items-center gap-2.5">
            <h2 className="text-base font-bold text-ink">Hàng đợi thẩm định điểm (UC-10)</h2>
            <span
              data-testid="queue-pending-count"
              className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold tabular-nums ${
                queue.pending_count > 0
                  ? "bg-amber-100 text-amber-950"
                  : "bg-emerald-100 text-emerald-900"
              }`}
            >
              {queue.pending_count} bài chờ duyệt
            </span>
          </div>
          <span className="text-xs text-muted">
            Bấm chọn một bài bên trái để mở chi tiết (ghi nhận <code>view_submission</code>).
          </span>
        </div>

        {queueError && (
          <div role="alert" className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">
            {queueError}
          </div>
        )}
        {reviewNotice && (
          <div
            data-testid="review-success-notice"
            className="rounded-md border border-emerald-300 bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-950"
          >
            {reviewNotice}
          </div>
        )}

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {/* Queue List (Left) */}
          <div className="space-y-2.5 lg:col-span-4">
            {queueLoading ? (
              <p className="text-sm text-muted">Đang tải hàng đợi thẩm định...</p>
            ) : queue.items.length === 0 ? (
              <div className="rounded-lg border border-dashed border-line bg-paper p-4 text-sm text-muted">
                Hiện không có bài làm nào đang chờ thẩm định trong lớp bạn phụ trách.
              </div>
            ) : (
              <ul className="space-y-2">
                {queue.items.map((item) => {
                  const active = selectedAttemptId === item.attempt_id;
                  return (
                    <li key={item.attempt_id}>
                      <button
                        type="button"
                        data-testid={`queue-item-${item.attempt_id}`}
                        onClick={() => void handleSelectAttempt(item.attempt_id)}
                        className={`w-full rounded-lg border p-3 text-left transition-colors ${
                          active
                            ? "border-accent bg-accent-soft/60"
                            : "border-line bg-paper hover:bg-subtle"
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-1.5">
                          <span className="font-mono text-xs font-bold text-ink">{item.attempt_id}</span>
                          <span
                            className={`rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums ${
                              item.overall_band !== null
                                ? "bg-accent-soft text-accent"
                                : "bg-red-100 text-red-900"
                            }`}
                          >
                            {item.overall_band !== null
                              ? `AI Band ${item.overall_band.toFixed(1)}`
                              : "Band null (Escalated)"}
                          </span>
                        </div>
                        <div className="mt-1 text-xs font-semibold text-ink">
                          Học viên: <span className="font-mono">{item.learner_id}</span> · Đề:{" "}
                          <span className="font-mono">{item.item_id}</span>
                        </div>
                        <div className="mt-0.5 text-xs text-muted">
                          {SKILL_LABELS[item.skill]} · {UC_LABELS[item.uc_type] ?? item.uc_type} · Nộp:{" "}
                          {formatDateTimeVi(item.submitted_at)}
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          {/* Selected Attempt Workspace (Right) */}
          <div className="space-y-4 lg:col-span-8">
            {detailLoading ? (
              <div className="rounded-lg border border-line bg-paper p-6 text-sm text-muted">
                Đang tải chi tiết bài làm và gói bàn giao...
              </div>
            ) : detailError ? (
              <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-4 text-sm text-red-900">
                {detailError}
              </div>
            ) : !selectedDetail || !handoff ? (
              <div className="rounded-lg border border-dashed border-line bg-paper p-6 text-sm text-muted">
                Chọn một bài trong hàng đợi bên trái (hoặc từ lịch sử học viên bên dưới) để xem đề bài,
                bài làm, gói bàn giao 3 phần và đưa ra quyết định thẩm định.
              </div>
            ) : (
              <div data-testid="review-detail-panel" className="space-y-4">
                {/* 3-Part Escalation Handoff Package */}
                <div
                  data-testid="escalation-handoff"
                  className="rounded-xl border border-amber-300 bg-amber-50/60 p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-bold text-ink">
                      Gói bàn giao thẩm định 3 phần (Escalation Handoff)
                    </h3>
                    <span className="rounded-full bg-surface px-2.5 py-0.5 font-mono text-xs font-semibold text-ink">
                      {ATTEMPT_STATUS_VI[selectedDetail.status]}
                    </span>
                  </div>

                  <div className="grid gap-3 md:grid-cols-3 text-xs">
                    {/* Part 1: Current State */}
                    <div
                      data-testid="handoff-current-state"
                      className="rounded-lg border border-line bg-surface p-3 space-y-1"
                    >
                      <div className="font-bold text-ink">1. Trạng thái bài làm (current_state)</div>
                      <div>
                        Mã bài: <span className="font-mono font-semibold">{selectedDetail.attempt_id}</span>
                      </div>
                      <div>
                        Học viên: <span className="font-mono">{selectedDetail.learner_id}</span>
                      </div>
                      <div>
                        Đề: <span className="font-mono">{selectedDetail.item_id}</span> (
                        {SKILL_LABELS[selectedDetail.skill]} · {selectedDetail.uc_type.toUpperCase()})
                      </div>
                      <div>
                        Điểm AI hiện tại:{" "}
                        <strong className="tabular-nums">
                          {selectedDetail.overall_band !== null
                            ? `Band ${selectedDetail.overall_band.toFixed(1)}`
                            : "null (Chưa có điểm cuối)"}
                        </strong>
                      </div>
                    </div>

                    {/* Part 2: Attempts & Diagnostics */}
                    <div
                      data-testid="handoff-diagnostics"
                      className="rounded-lg border border-line bg-surface p-3 space-y-1.5"
                    >
                      <div className="font-bold text-ink">
                        2. Chẩn đoán &amp; Thử lại (attempts_and_diagnostics)
                      </div>
                      {selectedDetail.pending_reasons.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {selectedDetail.pending_reasons.map((r) => (
                            <span
                              key={r}
                              className="rounded bg-amber-100 px-1.5 py-0.5 font-medium text-amber-950"
                            >
                              {PENDING_REASON_LABELS[r] ?? r}
                            </span>
                          ))}
                        </div>
                      )}
                      {selectedDetail.flags.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {selectedDetail.flags.map((f) => (
                            <span
                              key={f}
                              className="rounded bg-red-100 px-1.5 py-0.5 font-medium text-red-900"
                            >
                              {FLAG_LABELS[f] ?? f}
                            </span>
                          ))}
                        </div>
                      )}
                      <ul className="space-y-0.5 text-muted tabular-nums">
                        {typeof handoff.attempts_and_diagnostics.escalation_reason === "string" && (
                          <li>
                            Lý do chuyển tiếp:{" "}
                            <strong className="font-mono text-ink">
                              {handoff.attempts_and_diagnostics.escalation_reason}
                            </strong>
                          </li>
                        )}
                        {typeof handoff.attempts_and_diagnostics.self_correction_retries === "number" && (
                          <li>
                            Số lần tự sửa (Self-correction):{" "}
                            <strong className="text-ink">
                              {handoff.attempts_and_diagnostics.self_correction_retries}
                            </strong>
                          </li>
                        )}
                        {(typeof handoff.attempts_and_diagnostics.examiner_a_retries === "number" ||
                          typeof handoff.attempts_and_diagnostics.examiner_b_retries === "number") && (
                          <li>
                            Retry A / B / Mod:{" "}
                            <strong className="text-ink">
                              {String(handoff.attempts_and_diagnostics.examiner_a_retries ?? 0)} /{" "}
                              {String(handoff.attempts_and_diagnostics.examiner_b_retries ?? 0)} /{" "}
                              {String(handoff.attempts_and_diagnostics.moderator_retries ?? 0)}
                            </strong>
                          </li>
                        )}
                        {typeof handoff.attempts_and_diagnostics.plagiarism_max_similarity === "number" && (
                          <li>
                            Độ tương đồng đạo văn:{" "}
                            <strong className="text-ink">
                              {(handoff.attempts_and_diagnostics.plagiarism_max_similarity * 100).toFixed(1)}%
                            </strong>
                            {typeof handoff.attempts_and_diagnostics.plagiarism_matched_corpus_id ===
                              "string" && (
                              <> ({handoff.attempts_and_diagnostics.plagiarism_matched_corpus_id})</>
                            )}
                          </li>
                        )}
                        {typeof handoff.attempts_and_diagnostics.score_delta === "number" && (
                          <li>
                            Độ lệch so với TB gần nhất:{" "}
                            <strong className="text-ink">
                              {handoff.attempts_and_diagnostics.score_delta.toFixed(2)} band
                            </strong>
                          </li>
                        )}
                      </ul>
                    </div>

                    {/* Part 3: Available Closing Actions */}
                    <div
                      data-testid="handoff-actions"
                      className="rounded-lg border border-line bg-surface p-3 space-y-1.5"
                    >
                      <div className="font-bold text-ink">3. Hành động đóng (available_actions)</div>
                      <div className="flex flex-wrap gap-1.5">
                        {(["approve", "override", "reject"] as const).map((act) => {
                          const enabled =
                            act === "approve"
                              ? canApprove
                              : selectedDetail.status === "pending_review";
                          return (
                            <span
                              key={act}
                              className={`rounded-full px-2 py-0.5 font-mono font-semibold ${
                                enabled
                                  ? "bg-emerald-100 text-emerald-900"
                                  : "bg-subtle text-muted line-through"
                              }`}
                            >
                              {act}
                            </span>
                          );
                        })}
                      </div>
                      {selectedDetail.status === "pending_review" && !canApprove && (
                        <p
                          data-testid="approve-locked-reason"
                          className="text-[11px] leading-snug text-red-800"
                        >
                          Khóa cứng <strong>Approve</strong> vì bài chưa có điểm Band AI hợp lệ (
                          <code>overall_band = null</code>). Chỉ cho phép <strong>Override</strong> hoặc{" "}
                          <strong>Reject</strong>.
                        </p>
                      )}
                    </div>
                  </div>
                </div>

                {/* Finalized Banner when already reviewed */}
                {selectedDetail.status !== "pending_review" && (
                  <div className="space-y-2">
                    {selectedDetail.status === "rejected" ? (
                      <div className="rounded-lg border border-red-300 bg-red-50 p-3.5 text-xs text-red-950">
                        <div className="font-bold">Bài làm đã bị từ chối (khóa bất biến rejected)</div>
                        {selectedDetail.review_reason && (
                          <p className="mt-1">Lý do: {selectedDetail.review_reason}</p>
                        )}
                      </div>
                    ) : (
                      <ScoreBadge
                        status={selectedDetail.status}
                        band={selectedDetail.overall_band}
                        scoreSource={selectedDetail.score_source}
                        disclaimer={
                          typeof selectedDetail.assessment?.disclaimer === "string"
                            ? selectedDetail.assessment.disclaimer
                            : undefined
                        }
                        arbitrationMetrics={
                          (councilAssessment?.arbitration_metrics as ArbitrationMetrics | null) ?? null
                        }
                        label="Kết quả điểm hiện hành"
                      />
                    )}
                  </div>
                )}

                {/* Prompt & Reference Assets */}
                {selectedBankItem && (
                  <div className="rounded-lg border border-line bg-paper p-4 space-y-2 text-xs">
                    <div className="font-mono font-semibold text-accent">
                      Đề bài · {selectedBankItem.item_id} ({selectedBankItem.question_type})
                    </div>
                    {typeof selectedBankItem.content?.title === "string" && (
                      <div className="text-sm font-bold text-ink">{selectedBankItem.content.title}</div>
                    )}
                    {typeof selectedBankItem.content?.prompt === "string" && (
                      <p className="whitespace-pre-wrap leading-relaxed text-ink">
                        {selectedBankItem.content.prompt}
                      </p>
                    )}
                    {(task1Assets.tables.length > 0 || task1Assets.chartImage) && (
                      <DataTableViewer
                        tables={task1Assets.tables}
                        chartImage={task1Assets.chartImage}
                        title={`Dữ liệu đối chiếu Task 1 · ${selectedBankItem.item_id}`}
                      />
                    )}
                  </div>
                )}

                {/* Submission Body (Writing Essay with Highlighting OR Speaking Transcript) */}
                {selectedDetail.skill === "writing" && essayText && (
                  <div className="space-y-2">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-bold uppercase tracking-wide text-muted">
                        Bài viết học viên ({highlightSpans.length} trích dẫn AI)
                      </span>
                      {typeof selectedDetail.assessment?.word_count === "number" && (
                        <span className="font-mono text-muted">
                          {selectedDetail.assessment.word_count} từ
                        </span>
                      )}
                    </div>
                    <EssaySpanHighlighter
                      essayText={essayText}
                      spans={highlightSpans}
                      activeSpanIndex={activeSpanIndex}
                      onSelectSpan={setActiveSpanIndex}
                    />
                  </div>
                )}

                {selectedDetail.skill === "speaking" && transcriptTurns.length > 0 && (
                  <div className="rounded-lg border border-line bg-paper p-4 space-y-2">
                    <div className="text-xs font-bold uppercase tracking-wide text-muted">
                      Bản ghi hội thoại Speaking ({transcriptTurns.length} lượt)
                    </div>
                    <div className="max-h-64 space-y-2 overflow-y-auto pr-1 text-xs">
                      {transcriptTurns.map((turn) => (
                        <div
                          key={turn.turn_index}
                          className={`rounded border p-2.5 ${
                            turn.speaker === "examiner"
                              ? "border-line bg-surface"
                              : "ml-4 border-accent/30 bg-accent-soft/40"
                          }`}
                        >
                          <div className="font-mono text-[11px] font-semibold text-muted">
                            #{turn.turn_index} · {turn.part.toUpperCase()} ·{" "}
                            {turn.speaker === "examiner" ? "Giám khảo" : "Thí sinh"} ({turn.turn_type})
                          </div>
                          <p className="mt-1 whitespace-pre-wrap text-ink">{turn.text}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* AI Assessment Details (Council Table OR Single Criteria) */}
                {councilAssessment ? (
                  <div className="rounded-lg border border-line bg-paper p-4 space-y-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-bold text-ink">
                        Đánh giá Hội đồng UC-07 (Giám khảo A / Giám khảo B / Moderator)
                      </span>
                      {councilAssessment.arbitration_metrics && (
                        <span className="font-mono text-muted tabular-nums">
                          Δ tổng: {councilAssessment.arbitration_metrics.overall_delta.toFixed(2)} · Δ tiêu
                          chí: {councilAssessment.arbitration_metrics.max_criterion_delta.toFixed(2)}
                        </span>
                      )}
                    </div>
                    {councilRows.length > 0 && (
                      <div className="overflow-x-auto rounded border border-line bg-surface">
                        <table className="min-w-full border-collapse text-left text-xs">
                          <thead className="bg-subtle text-ink">
                            <tr>
                              <th className="border-b border-line px-3 py-2 font-semibold">Tiêu chí</th>
                              <th className="border-b border-line px-3 py-2 font-semibold">GK A</th>
                              <th className="border-b border-line px-3 py-2 font-semibold">GK B</th>
                              <th className="border-b border-line px-3 py-2 font-semibold">Cuối</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line tabular-nums">
                            {councilRows.map((r) => (
                              <tr key={r.criterion}>
                                <td className="px-3 py-1.5 font-medium text-ink">{r.criterion}</td>
                                <td className="px-3 py-1.5">
                                  {r.bandA !== null ? r.bandA.toFixed(1) : "—"}
                                </td>
                                <td className="px-3 py-1.5">
                                  {r.bandB !== null ? r.bandB.toFixed(1) : "—"}
                                </td>
                                <td className="px-3 py-1.5 font-semibold text-accent">
                                  {r.finalBand !== null ? r.finalBand.toFixed(1) : "—"}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                    {councilAssessment.moderator_decision && (
                      <div className="rounded border border-line bg-surface p-2.5">
                        <div className="font-semibold text-ink">
                          Phán quyết Moderator ({councilAssessment.moderator_decision.cited_examiner}):
                        </div>
                        <p className="mt-1 text-ink">{councilAssessment.moderator_decision.rationale}</p>
                      </div>
                    )}
                  </div>
                ) : (
                  Array.isArray(selectedDetail.assessment?.criteria) && (
                    <div className="rounded-lg border border-line bg-paper p-4 space-y-2 text-xs">
                      <div className="text-sm font-bold text-ink">Nhận xét &amp; Điểm thành phần của AI</div>
                      <div className="grid gap-2 sm:grid-cols-2">
                        {(
                          selectedDetail.assessment.criteria as Array<{
                            criterion: string;
                            band?: number | null;
                            status?: string;
                            comment?: string;
                          }>
                        ).map((c) => (
                          <div key={c.criterion} className="rounded border border-line bg-surface p-2.5">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-ink">{c.criterion}</span>
                              <span className="rounded bg-accent-soft px-2 py-0.5 font-mono font-bold text-accent tabular-nums">
                                {c.status === "not_assessed"
                                  ? "not_assessed"
                                  : typeof c.band === "number"
                                    ? `Band ${c.band.toFixed(1)}`
                                    : "—"}
                              </span>
                            </div>
                            {c.comment && <p className="mt-1 text-muted">{c.comment}</p>}
                          </div>
                        ))}
                      </div>
                      {Array.isArray(selectedDetail.assessment?.corrections) &&
                        (selectedDetail.assessment.corrections as WritingCorrection[]).length > 0 && (
                          <div className="pt-1">
                            <div className="font-semibold text-ink">
                              Gợi ý sửa lỗi ({(selectedDetail.assessment.corrections as unknown[]).length}):
                            </div>
                            <ul className="mt-1 space-y-1">
                              {(selectedDetail.assessment.corrections as WritingCorrection[]).map(
                                (corr, idx) => (
                                  <li key={idx} className="rounded bg-surface px-2.5 py-1.5">
                                    <span className="line-through text-red-800">{corr.original}</span> →{" "}
                                    <strong className="text-emerald-900">{corr.suggestion}</strong>{" "}
                                    <span className="text-muted">({corr.reason})</span>
                                  </li>
                                ),
                              )}
                            </ul>
                          </div>
                        )}
                    </div>
                  )
                )}

                {/* Teacher Decision Controls (Approve / Override / Reject) */}
                {selectedDetail.status === "pending_review" && (
                  <div className="rounded-xl border border-line bg-paper p-4 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-3">
                      <div>
                        <h3 className="text-sm font-bold text-ink">Quyết định thẩm định của Giáo viên</h3>
                        <p className="text-xs text-muted">
                          Mọi quyết định đều yêu cầu xác nhận tường minh và ghi vết vào{" "}
                          <code>audit_logs</code>.
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          data-testid="approve-attempt-btn"
                          disabled={!canApprove || reviewBusy}
                          onClick={() => {
                            setDecisionError(null);
                            setModalDecision("approve");
                          }}
                          className="rounded-md bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          Duyệt nguyên điểm AI (Approve)
                        </button>
                        <button
                          type="button"
                          data-testid="reject-attempt-btn"
                          disabled={reviewBusy}
                          onClick={() => {
                            setDecisionError(null);
                            setModalDecision("reject");
                          }}
                          className="rounded-md bg-red-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-red-800 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          Từ chối bài làm (Reject)
                        </button>
                      </div>
                    </div>

                    {decisionError && !modalDecision && (
                      <div
                        role="alert"
                        className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-900"
                      >
                        {decisionError}
                      </div>
                    )}

                    {/* Criterion-by-criterion Override Form */}
                    <div data-testid="override-form" className="space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-xs font-bold uppercase tracking-wide text-ink">
                          Sửa điểm theo từng tiêu chí (Override)
                        </div>
                        <div
                          data-testid="override-computed-band"
                          className="rounded-md bg-accent-soft px-2.5 py-1 font-mono text-xs font-bold text-accent tabular-nums"
                        >
                          Điểm tổng tính lại:{" "}
                          {previewOverrideBand !== null ? `Band ${previewOverrideBand.toFixed(1)}` : "—"}{" "}
                          ({DISCLAIMER_TEACHER})
                        </div>
                      </div>

                      <div className="grid gap-3 sm:grid-cols-2">
                        {criteriaList.map((crit) => (
                          <label key={crit} className="block text-xs">
                            <span className="font-semibold text-ink">{crit}</span>
                            <select
                              aria-label={`Điểm ${crit}`}
                              value={overrideBands[crit] ?? "6.0"}
                              disabled={reviewBusy}
                              onChange={(e) =>
                                setOverrideBands((prev) => ({ ...prev, [crit]: e.target.value }))
                              }
                              className="mt-1 w-full rounded-md border border-line bg-surface px-2.5 py-1.5 text-sm font-medium text-ink tabular-nums"
                            >
                              {BAND_OPTIONS.map((b) => (
                                <option key={b} value={b.toFixed(1)}>
                                  Band {b.toFixed(1)}
                                </option>
                              ))}
                            </select>
                          </label>
                        ))}
                        {selectedDetail.skill === "speaking" && (
                          <div className="rounded-md border border-dashed border-line bg-surface px-3 py-2 text-xs text-muted">
                            <div className="font-semibold text-ink">Pronunciation</div>
                            <div className="mt-1 font-mono">not_assessed (chế độ văn bản P1)</div>
                          </div>
                        )}
                      </div>

                      <label className="block text-xs">
                        <span className="font-semibold text-ink">
                          Lý do sửa điểm (bắt buộc khi Override)
                        </span>
                        <textarea
                          aria-label="Lý do sửa điểm"
                          rows={2}
                          value={overrideReason}
                          disabled={reviewBusy}
                          onChange={(e) => setOverrideReason(e.target.value)}
                          placeholder="Nhập nhận xét hoặc căn cứ điều chỉnh điểm từng tiêu chí..."
                          className="mt-1 w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink"
                        />
                      </label>

                      <div className="flex justify-end">
                        <button
                          type="button"
                          data-testid="override-attempt-btn"
                          disabled={reviewBusy}
                          onClick={handleOpenOverrideModal}
                          className="rounded-md bg-accent px-4 py-2 text-xs font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
                        >
                          Xác nhận sửa điểm (Override)
                        </button>
                      </div>
                    </div>

                    {reviewBusy && reviewRunId && (
                      <AgentProgressStepper runId={reviewRunId} active={reviewBusy} />
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </section>

      {/* =================================================================== */}
      {/* 2. UC-10 Class Weekly Report & Individual Learner Drill-down        */}
      {/* =================================================================== */}
      <section
        data-testid="class-report-section"
        className="rounded-xl border border-line bg-surface p-5 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-3">
          <div>
            <h2 className="text-base font-bold text-ink">Báo cáo tổng hợp lớp theo tuần (UC-10)</h2>
            <p className="text-xs text-muted">
              Tuần {formatDateVi(periodStart)} – {formatDateVi(addDays(periodStart, 6))} (UTC+7) · Không bị
              khóa bởi các bài đang <code>pending_review</code>.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label className="sr-only" htmlFor="teacher-class-select">
              Chọn lớp phụ trách
            </label>
            <select
              id="teacher-class-select"
              aria-label="Chọn lớp phụ trách"
              value={selectedClassId}
              onChange={(e) => handleChangeClass(e.target.value)}
              disabled={activeAccount.allowed_class_ids.length === 0 || classLoading}
              className="rounded-md border border-line bg-paper px-2.5 py-1.5 text-xs font-semibold text-ink"
            >
              {activeAccount.allowed_class_ids.map((cid) => (
                <option key={cid} value={cid}>
                  Lớp {cid}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => handleShiftWeek(-1)}
              disabled={classLoading}
              className="rounded-md border border-line bg-paper px-3 py-1.5 text-xs font-medium text-ink hover:bg-subtle disabled:opacity-50"
            >
              Tuần trước
            </button>
            <button
              type="button"
              onClick={() => handleShiftWeek(1)}
              disabled={classLoading || periodStart >= currentMonday}
              className="rounded-md border border-line bg-paper px-3 py-1.5 text-xs font-medium text-ink hover:bg-subtle disabled:opacity-50"
            >
              Tuần sau
            </button>
          </div>
        </div>

        {classError && (
          <div role="alert" className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">
            {classError}
          </div>
        )}

        {classLoading ? (
          <p className="text-sm text-muted">Đang tải báo cáo lớp...</p>
        ) : classReport ? (
          <div className="space-y-4 text-sm">
            {/* Top Summary KPI Cards */}
            <dl className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-lg border border-line bg-paper p-3">
                <dt className="text-xs text-muted">Học viên có hoạt động</dt>
                <dd className="mt-0.5 text-lg font-bold text-ink tabular-nums">
                  {classReport.active_learners} / {classReport.total_learners}
                </dd>
              </div>
              <div className="rounded-lg border border-line bg-paper p-3">
                <dt className="text-xs text-muted">Bài chờ duyệt trong kỳ</dt>
                <dd className="mt-0.5 text-lg font-bold text-ink tabular-nums">
                  {classReport.pending_reviews_count}
                </dd>
              </div>
              <div className="rounded-lg border border-line bg-paper p-3">
                <dt className="text-xs text-muted">Tỉ lệ hoàn thành kế hoạch TB</dt>
                <dd className="mt-0.5 text-lg font-bold text-ink tabular-nums">
                  {formatRate(classReport.avg_plan_completion_rate)}
                </dd>
              </div>
            </dl>

            {/* Skill Band Averages */}
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wide text-muted">
                Điểm Band trung bình theo kỹ năng trong kỳ
              </h3>
              <div className="mt-2 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                {(["listening", "reading", "writing", "speaking"] as Skill[]).map((sk) => {
                  const avg = classReport.skill_band_averages[sk];
                  return (
                    <div key={sk} className="rounded-lg border border-line bg-paper px-3 py-2">
                      <div className="text-xs text-muted">{SKILL_LABELS[sk]}</div>
                      <div className="mt-0.5 font-mono text-base font-bold text-ink tabular-nums">
                        {avg !== null && avg !== undefined ? avg.toFixed(2) : "—"}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Common Class Weaknesses */}
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wide text-muted">
                Điểm yếu phổ biến của lớp (Top 5 gom cụm ngữ nghĩa)
              </h3>
              {classReport.common_weaknesses.length === 0 ? (
                <p className="mt-1 text-xs text-muted">Chưa ghi nhận nhóm điểm yếu đang mắc nào.</p>
              ) : (
                <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs text-ink">
                  {classReport.common_weaknesses.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              )}
            </div>

            {/* Learner Summaries Table */}
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wide text-muted">
                 Tiến độ từng học viên trong lớp
              </h3>
              <div className="mt-2 overflow-x-auto rounded-lg border border-line">
                <table className="min-w-full border-collapse text-left text-xs">
                  <thead className="bg-subtle text-ink">
                    <tr>
                      <th className="border-b border-line px-3 py-2 font-semibold">Học viên</th>
                      <th className="border-b border-line px-3 py-2 font-semibold">Số bài nộp</th>
                      <th className="border-b border-line px-3 py-2 font-semibold">Chờ duyệt</th>
                      <th className="border-b border-line px-3 py-2 font-semibold">Hoàn thành KH</th>
                      <th className="border-b border-line px-3 py-2 font-semibold">Chi tiết</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line bg-surface tabular-nums">
                    {classReport.learner_summaries.map((ls) => {
                      const opened = inspectedLearnerId === ls.learner_id;
                      return (
                        <tr key={ls.learner_id} className={opened ? "bg-accent-soft/40" : ""}>
                          <td className="px-3 py-2 font-mono font-semibold text-ink">{ls.learner_id}</td>
                          <td className="px-3 py-2">{ls.total_attempts}</td>
                          <td className="px-3 py-2">{ls.pending_count}</td>
                          <td className="px-3 py-2">{formatRate(ls.plan_completion_rate)}</td>
                          <td className="px-3 py-2">
                            <button
                              type="button"
                              data-testid={`inspect-learner-${ls.learner_id}`}
                              onClick={() => handleInspectLearner(ls.learner_id)}
                              className="rounded border border-line bg-paper px-2.5 py-1 font-semibold text-ink hover:bg-subtle"
                            >
                              {opened ? "Đóng" : "Xem báo cáo & lịch sử"}
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Individual Learner Drill-down Panel (spec.md §1.3 & UC-10 RBAC) */}
            {inspectedLearnerId && (
              <div
                data-testid="learner-drilldown-panel"
                className="rounded-xl border border-accent/40 bg-paper p-4 space-y-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
                  <div className="text-sm font-bold text-ink">
                    Hồ sơ tuần &amp; Lịch sử bài làm:{" "}
                    <span className="font-mono text-accent">{inspectedLearnerId}</span>
                  </div>
                  {learnerReport && (
                    <span
                      className={`rounded-full px-2.5 py-0.5 font-semibold ${
                        REPORT_STATUS_VI[learnerReport.publication_status].className
                      }`}
                    >
                      {REPORT_STATUS_VI[learnerReport.publication_status].label}
                    </span>
                  )}
                </div>

                {learnerError && (
                  <p role="alert" className="text-red-800">
                    {learnerError}
                  </p>
                )}

                {learnerLoading ? (
                  <p className="text-muted">Đang tải báo cáo và lịch sử học viên...</p>
                ) : (
                  <div className="grid gap-4 lg:grid-cols-2">
                    {/* Individual Weekly Report */}
                    <div className="space-y-2 rounded-lg border border-line bg-surface p-3">
                      <div className="font-bold text-ink">Báo cáo tiến độ tuần cá nhân</div>
                      {learnerReport ? (
                        <>
                          <div className="text-muted">
                            Tổng bài làm: <strong className="text-ink">{learnerReport.summary_stats.total_attempts}</strong>{" "}
                            · Hoàn thành kế hoạch:{" "}
                            <strong className="text-ink">
                              {formatRate(learnerReport.summary_stats.plan_completion_rate)}
                            </strong>
                          </div>
                          {learnerReport.recorded_scores.length > 0 ? (
                            <ul className="space-y-1">
                              {learnerReport.recorded_scores.map((sc) => (
                                <li key={sc.attempt_id} className="flex justify-between tabular-nums">
                                  <span>
                                    {SKILL_LABELS[sc.skill]} (<span className="font-mono">{sc.attempt_id}</span>)
                                  </span>
                                  <span>
                                    <strong>Band {sc.band.toFixed(1)}</strong> (
                                    {sc.score_source === "teacher_verified" ? "GV duyệt" : "AI"})
                                  </span>
                                </li>
                              ))}
                            </ul>
                          ) : (
                            <p className="text-muted">Chưa có điểm ghi nhận trong kỳ tuần này.</p>
                          )}
                          {learnerReport.top_weaknesses.length > 0 && (
                            <div>
                              <div className="font-semibold text-ink">Điểm yếu nổi bật:</div>
                              <ul className="list-disc pl-4 text-muted">
                                {learnerReport.top_weaknesses.map((w) => (
                                  <li key={w}>{w}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </>
                      ) : (
                        <p className="text-muted">Không có dữ liệu báo cáo tuần.</p>
                      )}
                    </div>

                    {/* Individual Attempt History */}
                    <div className="space-y-2 rounded-lg border border-line bg-surface p-3">
                      <div className="font-bold text-ink">
                        Lịch sử bài làm ({learnerAttempts.length})
                      </div>
                      {learnerAttempts.length === 0 ? (
                        <p className="text-muted">Học viên chưa có bài nộp nào.</p>
                      ) : (
                        <ul className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                          {learnerAttempts.map((att) => (
                            <li
                              key={att.attempt_id}
                              className="flex items-center justify-between gap-2 rounded border border-line bg-paper px-2.5 py-1.5"
                            >
                              <div>
                                <div className="font-mono font-semibold text-ink">
                                  {att.attempt_id} · {att.item_id}
                                </div>
                                <div className="text-muted tabular-nums">
                                  {SKILL_LABELS[att.skill]} · {ATTEMPT_STATUS_VI[att.status]}
                                  {att.overall_band !== null ? ` · Band ${att.overall_band.toFixed(1)}` : ""}
                                </div>
                              </div>
                              <button
                                type="button"
                                onClick={() => void handleSelectAttempt(att.attempt_id)}
                                className="rounded border border-line bg-surface px-2 py-1 font-semibold text-ink hover:bg-subtle"
                              >
                                Mở bài
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}

            <p className="text-xs text-muted">{classReport.disclaimer}</p>
          </div>
        ) : null}
      </section>

      {/* =================================================================== */}
      {/* 3. System Observability Metrics (5 KPIs - spec.md §2.6.3)           */}
      {/* =================================================================== */}
      <section
        data-testid="system-metrics-section"
        className="rounded-xl border border-line bg-surface p-5 space-y-4"
      >
        <div className="border-b border-line pb-3">
          <h2 className="text-base font-bold text-ink">Bảng 5 chỉ số quan sát hệ thống (Observability KPIs)</h2>
          <p className="text-xs text-muted">
            Tổng hợp trực tiếp từ nhật ký thực thi đã ẩn danh hóa (<code>execution_traces</code>).
          </p>
        </div>

        {metricsError && (
          <div role="alert" className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">
            {metricsError}
          </div>
        )}

        {metricsLoading ? (
          <p className="text-sm text-muted">Đang tải chỉ số vận hành...</p>
        ) : metrics ? (
          <div className="space-y-4">
            {/* KPI 1, 2, 3 */}
            <dl className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-lg border border-line bg-paper p-3.5">
                <dt className="text-xs text-muted">1. Tỉ lệ lỗi gọi công cụ (tool_failure_rate)</dt>
                <dd
                  data-testid="metric-tool-failure-rate"
                  className="mt-1 font-mono text-lg font-bold text-ink tabular-nums"
                >
                  {formatPct(metrics.tool_failure_rate)}
                </dd>
              </div>
              <div className="rounded-lg border border-line bg-paper p-3.5">
                <dt className="text-xs text-muted">
                  2. Số bước lặp TB / tác vụ (avg_iterations_per_task)
                </dt>
                <dd
                  data-testid="metric-avg-iterations"
                  className="mt-1 font-mono text-lg font-bold text-ink tabular-nums"
                >
                  {metrics.avg_iterations_per_task.toFixed(2)}
                </dd>
              </div>
              <div className="rounded-lg border border-line bg-paper p-3.5">
                <dt className="text-xs text-muted">
                  3. Tỉ lệ dừng bất thường (anomalous_termination_rate)
                </dt>
                <dd
                  data-testid="metric-anomalous-rate"
                  className="mt-1 font-mono text-lg font-bold text-ink tabular-nums"
                >
                  {formatPct(metrics.anomalous_termination_rate)}
                </dd>
              </div>
            </dl>

            {/* KPI 4 (tokens_by_uc) & KPI 5 (avg_latency_ms_by_uc) */}
            <div className="overflow-x-auto rounded-lg border border-line">
              <table className="min-w-full border-collapse text-left text-xs">
                <thead className="bg-subtle text-ink">
                  <tr>
                    <th className="border-b border-line px-3 py-2 font-semibold">Use Case</th>
                    <th className="border-b border-line px-3 py-2 font-semibold">
                      4. Tổng Token tiêu thụ (tokens_by_uc)
                    </th>
                    <th className="border-b border-line px-3 py-2 font-semibold">
                      5. Độ trễ đầu-cuối TB (avg_latency_ms_by_uc)
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line bg-surface tabular-nums">
                  {metricUcKeys.length === 0 ? (
                    <tr>
                      <td colSpan={3} className="px-3 py-3 text-muted">
                        Chưa có phiên thực thi nào được ghi nhận trong <code>execution_traces</code>.
                      </td>
                    </tr>
                  ) : (
                    metricUcKeys.map((uc) => (
                      <tr key={uc} data-testid={`metric-row-${uc}`}>
                        <td className="px-3 py-2 font-semibold text-ink">
                          {UC_LABELS[uc] ?? uc.toUpperCase()}
                        </td>
                        <td className="px-3 py-2 font-mono">
                          {(metrics.tokens_by_uc[uc] ?? 0).toLocaleString("en-US")}
                        </td>
                        <td className="px-3 py-2 font-mono">
                          {metrics.avg_latency_ms_by_uc[uc] !== undefined
                            ? `${metrics.avg_latency_ms_by_uc[uc].toFixed(1)} ms`
                            : "—"}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
      </section>

      {/* Confirmation Modal for Approve / Override / Reject */}
      <ConfirmModal
        open={modalDecision !== null}
        title={
          modalDecision === "approve"
            ? "Xác nhận duyệt giữ nguyên điểm AI?"
            : modalDecision === "override"
              ? "Xác nhận sửa điểm theo tiêu chí (Override)?"
              : "Xác nhận từ chối bài làm (Reject)?"
        }
        description={
          modalDecision === "approve"
            ? `Bài ${selectedDetail?.attempt_id ?? ""} sẽ được chốt ở mức Band ${selectedDetail?.overall_band?.toFixed(1) ?? "—"} với nhãn "${DISCLAIMER_TEACHER}", ghi nhận điểm yếu vào UC-05 và cập nhật báo cáo tuần.`
            : modalDecision === "override"
              ? `Bài ${selectedDetail?.attempt_id ?? ""} sẽ được chốt ở mức điểm tổng tính lại Band ${previewOverrideBand?.toFixed(1) ?? "—"} với nhãn "${DISCLAIMER_TEACHER}", ghi vết cũ/mới vào Audit Log và cập nhật báo cáo tuần.`
              : `Bài ${selectedDetail?.attempt_id ?? ""} sẽ chuyển sang trạng thái rejected bất biến (không thể sửa lại, loại khỏi thống kê điểm và hủy trích điểm yếu UC-05).`
        }
        confirmLabel={
          modalDecision === "approve"
            ? "Xác nhận duyệt điểm"
            : modalDecision === "override"
              ? "Lưu điểm sửa đổi"
              : "Từ chối bài làm"
        }
        danger={modalDecision === "reject"}
        busy={reviewBusy}
        onConfirm={() => void handleConfirmReview()}
        onCancel={() => {
          setModalDecision(null);
          setDecisionError(null);
        }}
      >
        {modalDecision === "approve" && (
          <label className="block text-xs">
            <span className="font-semibold text-ink">Ghi chú thẩm định (tùy chọn)</span>
            <input
              type="text"
              aria-label="Ghi chú thẩm định"
              value={approveNote}
              onChange={(e) => setApproveNote(e.target.value)}
              placeholder="VD: Đồng ý với nhận xét và dẫn chứng của AI..."
              className="mt-1 w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm text-ink"
            />
          </label>
        )}

        {modalDecision === "override" && (
          <div className="rounded-md border border-line bg-paper p-2.5 text-xs space-y-1">
            {criteriaList.map((crit) => (
              <div key={crit} className="flex justify-between tabular-nums">
                <span>{crit}</span>
                <strong>Band {overrideBands[crit]}</strong>
              </div>
            ))}
            <div className="border-t border-line pt-1 text-muted">
              Lý do: <span className="text-ink">{overrideReason.trim()}</span>
            </div>
          </div>
        )}

        {modalDecision === "reject" && (
          <label className="block text-xs">
            <span className="font-semibold text-ink">Lý do từ chối bài làm (bắt buộc)</span>
            <textarea
              aria-label="Lý do từ chối bài làm"
              rows={3}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="Nhập lý do từ chối để học viên xem và nộp lại lượt mới..."
              className="mt-1 w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm text-ink"
            />
          </label>
        )}

        {decisionError && (
          <p role="alert" className="mt-2 text-xs font-medium text-red-800">
            {decisionError}
          </p>
        )}
      </ConfirmModal>
    </div>
  );
}

export default TeacherPage;
