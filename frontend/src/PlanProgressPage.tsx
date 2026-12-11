import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ATTEMPT_STATUS_LABELS,
  ApiError,
  AttemptSummary,
  DemoAccount,
  LearnerWeaknessItem,
  PlanActivity,
  ProfileGoals,
  Skill,
  StudyPlan,
  WeeklyProgressReport,
  api,
  createRunId,
} from "./api";
import { AgentProgressStepper, ConfirmModal } from "./components";

/**
 * T19e - Learner page for UC-05 (goals, weakness memory, study plan) and UC-10 (weekly report,
 * attempt history). All business rules are enforced by the backend; this page only mirrors the
 * cheap input checks (band step, exam date window, 1..200 characters) for faster feedback.
 */

export interface PlanProgressPageProps {
  activeAccount: DemoAccount | null;
  /** "Làm ngay": the shell switches to the practice tab of `activity.skill` carrying `activity_id`. */
  onStartActivity?: (activity: PlanActivity) => void;
}

// ---------------------------------------------------------------------------
// Constants & pure helpers (exported for tests)
// ---------------------------------------------------------------------------

export const APP_TIMEZONE = "Asia/Ho_Chi_Minh";
export const WEAKNESS_MAX_CHARS = 200;
export const TARGET_BAND_OPTIONS: number[] = Array.from({ length: 11 }, (_, i) => 4 + i * 0.5);

export const SKILL_LABELS: Record<Skill, string> = {
  listening: "Listening",
  reading: "Reading",
  writing: "Writing",
  speaking: "Speaking",
};

const WEAKNESS_STATUS: Record<LearnerWeaknessItem["status"], { label: string; className: string }> = {
  active: { label: "Đang mắc", className: "bg-red-100 text-red-900" },
  improving: { label: "Đang cải thiện", className: "bg-amber-100 text-amber-900" },
  resolved: { label: "Đã khắc phục", className: "bg-emerald-100 text-emerald-900" },
};

const PLAN_STATUS: Record<StudyPlan["approval_status"], { label: string; className: string }> = {
  pending_approval: { label: "Chờ bạn duyệt", className: "bg-amber-100 text-amber-900" },
  approved: { label: "Đang áp dụng", className: "bg-emerald-100 text-emerald-900" },
  rejected: { label: "Đã từ chối", className: "bg-red-100 text-red-900" },
  superseded: { label: "Đã thay thế", className: "bg-subtle text-muted" },
};

const REPORT_STATUS: Record<
  WeeklyProgressReport["publication_status"],
  { label: string; className: string; note: string }
> = {
  preview: {
    label: "Bản xem trước",
    className: "bg-accent-soft text-accent",
    note: "Tuần hiện tại chưa kết thúc. Số liệu được tính trực tiếp và có thể thay đổi đến hết Chủ nhật.",
  },
  awaiting_teacher_review: {
    label: "Chờ giáo viên duyệt",
    className: "bg-amber-100 text-amber-900",
    note: "Báo cáo tạm giữ vì còn bài làm đang chờ giáo viên thẩm định. Điểm của các bài này chưa được tính.",
  },
  published: {
    label: "Đã phát hành",
    className: "bg-emerald-100 text-emerald-900",
    note: "Báo cáo tuần đã chốt và phát hành.",
  },
};

const UC_LABELS: Record<AttemptSummary["uc_type"], string> = {
  uc01: "Kiểm tra đầu vào",
  uc02: "Writing tiêu chuẩn",
  uc03: "Speaking thi thử",
  uc04: "Reading / Listening",
  uc07: "Writing hội đồng",
};

/** Today's date in Vietnam as YYYY-MM-DD. */
export function todayVn(now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: APP_TIMEZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(now);
}

/** Add whole days to a YYYY-MM-DD date (calendar arithmetic in UTC, no DST drift). */
export function addDays(isoDate: string, days: number): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + days));
  return dt.toISOString().slice(0, 10);
}

/** Monday of the ISO week that contains `isoDate`. */
export function mondayOf(isoDate: string): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  const weekday = new Date(Date.UTC(y, m - 1, d)).getUTCDay(); // 0 = Sunday
  return addDays(isoDate, weekday === 0 ? -6 : 1 - weekday);
}

export function formatDateVi(isoDate: string | null | undefined): string {
  if (!isoDate) return "—";
  const [y, m, d] = isoDate.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
}

const HAS_TZ_DESIGNATOR_RE = /(Z|[+-]\d{2}:?\d{2})$/i;
const ISO_DATETIME_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;

/** Backend serializes naive UTC datetimes without "Z"; treat them as UTC, never as browser-local time. */
export function formatDateTimeVi(iso: string | null | undefined): string {
  if (!iso) return "—";
  const trimmed = iso.trim();
  const normalized =
    ISO_DATETIME_RE.test(trimmed) && !HAS_TZ_DESIGNATOR_RE.test(trimmed) ? `${trimmed}Z` : trimmed;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("vi-VN", {
    timeZone: APP_TIMEZONE,
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function formatHours(hours: number): string {
  return `${Number(hours.toFixed(2)).toLocaleString("vi-VN")} giờ`;
}

export function formatRate(rate: number | null | undefined): string {
  if (rate === null || rate === undefined) return "—";
  return `${Math.round(rate * 100)}%`;
}

export interface GoalsFormValues {
  targetBand: string;
  examDate: string;
  weeklyHours: string;
}

/** Mirrors backend GoalsRequest + `exam_date >= today_vn + 2 days`; returns Vietnamese messages. */
export function validateGoals(values: GoalsFormValues, today: string): string[] {
  const errors: string[] = [];
  const band = Number(values.targetBand);
  if (!values.targetBand || !Number.isFinite(band) || band < 4 || band > 9 || (band * 2) % 1 !== 0) {
    errors.push("Band mục tiêu phải từ 4.0 đến 9.0 theo bước 0.5.");
  }
  const minExam = addDays(today, 2);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(values.examDate)) {
    errors.push("Vui lòng chọn ngày thi.");
  } else if (values.examDate < minExam) {
    errors.push(`Ngày thi phải cách hôm nay ít nhất 2 ngày (từ ${formatDateVi(minExam)} trở đi).`);
  }
  const hours = Number(values.weeklyHours.replace(",", "."));
  if (!values.weeklyHours.trim() || !Number.isFinite(hours) || hours <= 0) {
    errors.push("Số giờ học mỗi tuần phải lớn hơn 0.");
  } else if (hours > 168) {
    errors.push("Số giờ học mỗi tuần không thể vượt quá 168 giờ.");
  }
  return errors;
}

/** Mirrors backend `validate_weakness_edit` (1..200 characters, not blank). */
export function validateWeaknessText(text: string): string | null {
  if (!text.trim()) return "Mô tả điểm yếu không được để trống.";
  if (text.length > WEAKNESS_MAX_CHARS) return `Mô tả điểm yếu tối đa ${WEAKNESS_MAX_CHARS} ký tự.`;
  return null;
}

function errorText(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message_vi : fallback;
}

function Chip({ className, children }: { className: string; children: React.ReactNode }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${className}`}>
      {children}
    </span>
  );
}

function SectionCard({
  title,
  subtitle,
  actions,
  children,
  testId,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
  testId?: string;
}) {
  return (
    <section data-testid={testId} className="rounded-xl border border-line bg-surface p-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-3">
        <div>
          <h2 className="text-base font-bold text-ink">{title}</h2>
          {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
      <div className="mt-4">{children}</div>
    </section>
  );
}

function InlineError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div role="alert" className="mb-3 rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">
      {message}
    </div>
  );
}

const BUTTON_PRIMARY =
  "rounded-md bg-accent px-3.5 py-1.5 text-sm font-semibold text-white hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-50";
const BUTTON_SECONDARY =
  "rounded-md border border-line bg-paper px-3 py-1.5 text-sm font-medium text-ink hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-50";
const BUTTON_DANGER_LINK = "text-sm font-medium text-red-700 hover:underline disabled:opacity-50";

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

type DecisionDraft = { plan: StudyPlan; decision: "approve" | "reject" } | null;

export function PlanProgressPage({ activeAccount, onStartActivity }: PlanProgressPageProps) {
  const isLearner = activeAccount?.role === "learner";
  const today = todayVn();
  const currentMonday = mondayOf(today);

  // Goals
  const [goals, setGoals] = useState<ProfileGoals | null>(null);
  const [goalsForm, setGoalsForm] = useState<GoalsFormValues>({ targetBand: "", examDate: "", weeklyHours: "" });
  const [goalsErrors, setGoalsErrors] = useState<string[]>([]);
  const [goalsSaving, setGoalsSaving] = useState(false);
  const [goalsNotice, setGoalsNotice] = useState<string | null>(null);

  // Weaknesses
  const [weaknesses, setWeaknesses] = useState<LearnerWeaknessItem[]>([]);
  const [weaknessError, setWeaknessError] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [editSaving, setEditSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<LearnerWeaknessItem | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  // Plans
  const [plans, setPlans] = useState<StudyPlan[]>([]);
  const [planError, setPlanError] = useState<string | null>(null);
  const [planNotice, setPlanNotice] = useState<string | null>(null);
  const [generateRunId, setGenerateRunId] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [decision, setDecision] = useState<DecisionDraft>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [decisionBusy, setDecisionBusy] = useState(false);
  const [togglingIds, setTogglingIds] = useState<Set<string>>(new Set());
  const [showPlanHistory, setShowPlanHistory] = useState(false);

  // Report & history
  const [periodStart, setPeriodStart] = useState(currentMonday);
  const [report, setReport] = useState<WeeklyProgressReport | null>(null);
  const [reportLoading, setReportLoading] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);
  const [attempts, setAttempts] = useState<AttemptSummary[]>([]);
  const [attemptsError, setAttemptsError] = useState<string | null>(null);

  const [loading, setLoading] = useState(false);
  // Ignore responses that arrive after the demo account changed.
  const accountRef = useRef<string | null>(null);
  accountRef.current = activeAccount?.user_id ?? null;

  const applyGoals = useCallback((g: ProfileGoals) => {
    setGoals(g);
    setGoalsForm({
      targetBand: g.target_band !== null ? g.target_band.toFixed(1) : "",
      examDate: g.exam_date ?? "",
      weeklyHours: g.weekly_hours_limit !== null ? String(g.weekly_hours_limit) : "",
    });
  }, []);

  const loadWeaknesses = useCallback(async () => {
    const owner = accountRef.current;
    try {
      const list = await api.listWeaknesses();
      if (accountRef.current === owner) {
        setWeaknesses(list);
        setWeaknessError(null);
      }
    } catch (err) {
      if (accountRef.current === owner) setWeaknessError(errorText(err, "Không tải được danh sách điểm yếu."));
    }
  }, []);

  const loadPlans = useCallback(async () => {
    const owner = accountRef.current;
    try {
      const list = await api.listStudyPlans();
      if (accountRef.current === owner) {
        setPlans(list);
        setPlanError(null);
      }
    } catch (err) {
      if (accountRef.current === owner) setPlanError(errorText(err, "Không tải được kế hoạch học."));
    }
  }, []);

  const loadAttempts = useCallback(async () => {
    const owner = accountRef.current;
    try {
      const list = await api.listAttempts();
      if (accountRef.current === owner) {
        setAttempts(list);
        setAttemptsError(null);
      }
    } catch (err) {
      if (accountRef.current === owner) setAttemptsError(errorText(err, "Không tải được lịch sử bài làm."));
    }
  }, []);

  const loadReport = useCallback(async (start: string) => {
    const owner = accountRef.current;
    setReportLoading(true);
    setReportError(null);
    try {
      const data = await api.getWeeklyReport({ period_start: start }, createRunId());
      if (accountRef.current === owner) setReport(data);
    } catch (err) {
      if (accountRef.current === owner) {
        setReport(null);
        setReportError(errorText(err, "Không tải được báo cáo tuần."));
      }
    } finally {
      if (accountRef.current === owner) setReportLoading(false);
    }
  }, []);

  // Full reload whenever the demo account changes.
  useEffect(() => {
    setGoals(null);
    setWeaknesses([]);
    setPlans([]);
    setReport(null);
    setAttempts([]);
    setEditingId(null);
    setDecision(null);
    setGoalsErrors([]);
    setGoalsNotice(null);
    setPlanNotice(null);
    setPeriodStart(currentMonday);
    if (!isLearner) return;

    const owner = activeAccount?.user_id ?? null;
    let cancelled = false;
    const bootstrap = async () => {
      setLoading(true);
      try {
        const g = await api.getProfileGoals();
        if (!cancelled && accountRef.current === owner) applyGoals(g);
      } catch (err) {
        if (!cancelled) setGoalsErrors([errorText(err, "Không tải được mục tiêu học tập.")]);
      }
      await Promise.all([loadWeaknesses(), loadPlans(), loadAttempts(), loadReport(currentMonday)]);
      if (!cancelled) setLoading(false);
    };
    void bootstrap();
    return () => {
      cancelled = true;
    };
    // currentMonday only changes at midnight; reloading on account switch is what matters here.
  }, [activeAccount?.user_id, isLearner]);

  const pendingPlan = useMemo(() => plans.find((p) => p.approval_status === "pending_approval") ?? null, [plans]);
  const approvedPlan = useMemo(() => plans.find((p) => p.approval_status === "approved") ?? null, [plans]);
  const historyPlans = useMemo(
    () => plans.filter((p) => p.approval_status === "rejected" || p.approval_status === "superseded"),
    [plans],
  );
  const weaknessById = useMemo(() => new Map(weaknesses.map((w) => [w.weakness_id, w])), [weaknesses]);
  const goalsComplete = Boolean(goals?.target_band && goals?.exam_date && goals?.weekly_hours_limit);

  // ---------------------------------------------------------------------
  // Handlers
  // ---------------------------------------------------------------------

  const handleSaveGoals = async (event: React.FormEvent) => {
    event.preventDefault();
    setGoalsNotice(null);
    const errors = validateGoals(goalsForm, today);
    setGoalsErrors(errors);
    if (errors.length > 0) return;
    setGoalsSaving(true);
    try {
      const saved = await api.updateProfileGoals({
        target_band: Number(goalsForm.targetBand),
        exam_date: goalsForm.examDate,
        weekly_hours_limit: Number(goalsForm.weeklyHours.replace(",", ".")),
      });
      applyGoals(saved);
      setGoalsNotice("Đã lưu mục tiêu. Bấm \"Tạo / Cập nhật kế hoạch học\" để lập kế hoạch theo mục tiêu mới.");
    } catch (err) {
      setGoalsErrors([errorText(err, "Không lưu được mục tiêu học tập.")]);
    } finally {
      setGoalsSaving(false);
    }
  };

  const startEdit = (w: LearnerWeaknessItem) => {
    setEditingId(w.weakness_id);
    setEditText(w.weakness);
    setWeaknessError(null);
  };

  const handleSaveEdit = async () => {
    if (!editingId) return;
    const problem = validateWeaknessText(editText);
    if (problem) {
      setWeaknessError(problem);
      return;
    }
    setEditSaving(true);
    try {
      const updated = await api.patchWeakness(editingId, editText);
      setWeaknesses((prev) => prev.map((w) => (w.weakness_id === updated.weakness_id ? updated : w)));
      setEditingId(null);
      setWeaknessError(null);
    } catch (err) {
      setWeaknessError(errorText(err, "Không lưu được thay đổi."));
    } finally {
      setEditSaving(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleteBusy(true);
    try {
      const result = await api.deleteWeakness(deleteTarget.weakness_id);
      setDeleteTarget(null);
      setPlanNotice(
        typeof result.proposed_plan_id === "string" && result.proposed_plan_id
          ? "Đã xóa điểm yếu. Hệ thống đã tạo bản đề xuất kế hoạch mới, hãy xem và duyệt bên dưới."
          : "Đã xóa vĩnh viễn điểm yếu.",
      );
      await Promise.all([loadWeaknesses(), loadPlans()]);
    } catch (err) {
      setDeleteTarget(null);
      setWeaknessError(errorText(err, "Không xóa được điểm yếu."));
    } finally {
      setDeleteBusy(false);
    }
  };

  const handleGenerate = async () => {
    const runId = createRunId();
    setGenerateRunId(runId);
    setGenerating(true);
    setPlanError(null);
    setPlanNotice(null);
    try {
      await api.generateStudyPlan(runId);
      setPlanNotice("Đã tạo bản đề xuất kế hoạch mới. Hãy xem và duyệt hoặc từ chối.");
      await loadPlans();
    } catch (err) {
      setPlanError(errorText(err, "Không tạo được kế hoạch học."));
    } finally {
      setGenerating(false);
    }
  };

  const openDecision = (plan: StudyPlan, kind: "approve" | "reject") => {
    setDecision({ plan, decision: kind });
    setRejectReason("");
    setDecisionError(null);
  };

  const handleConfirmDecision = async () => {
    if (!decision) return;
    if (decision.decision === "reject" && !rejectReason.trim()) {
      setDecisionError("Vui lòng nhập lý do từ chối.");
      return;
    }
    setDecisionBusy(true);
    try {
      await api.decideStudyPlan(decision.plan.plan_id, {
        decision: decision.decision,
        confirmed: true,
        rejection_reason: decision.decision === "reject" ? rejectReason.trim() : null,
      });
      setPlanNotice(
        decision.decision === "approve"
          ? "Đã duyệt kế hoạch. Kế hoạch này đang được áp dụng."
          : "Đã từ chối bản đề xuất. Kế hoạch đang áp dụng (nếu có) được giữ nguyên.",
      );
      setDecision(null);
      await loadPlans();
    } catch (err) {
      setDecisionError(errorText(err, "Không gửi được quyết định."));
    } finally {
      setDecisionBusy(false);
    }
  };

  const handleToggle = async (plan: StudyPlan, activity: PlanActivity) => {
    const key = activity.activity_id;
    setTogglingIds((prev) => new Set(prev).add(key));
    setPlanError(null);
    try {
      const updated = await api.togglePlanActivity(plan.plan_id, activity.activity_id, !activity.completed);
      setPlans((prev) => prev.map((p) => (p.plan_id === updated.plan_id ? updated : p)));
    } catch (err) {
      setPlanError(errorText(err, "Không cập nhật được trạng thái hoạt động."));
    } finally {
      setTogglingIds((prev) => {
        const next = new Set(prev);
        next.delete(key);
        return next;
      });
    }
  };

  const changeWeek = (offsetWeeks: number) => {
    const next = addDays(periodStart, offsetWeeks * 7);
    if (next > currentMonday) return;
    setPeriodStart(next);
    void loadReport(next);
  };

  // ---------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------

  if (!activeAccount) {
    return (
      <section className="rounded-xl border border-line bg-surface p-6 text-sm text-muted">
        Đang tải tài khoản demo...
      </section>
    );
  }

  if (!isLearner) {
    return (
      <section data-testid="plan-teacher-note" className="rounded-xl border border-line bg-surface p-6">
        <h1 className="text-xl font-bold text-ink">Kế hoạch & Tiến độ</h1>
        <p className="mt-2 text-sm text-muted">
          Trang này dành cho học viên quản lý mục tiêu, điểm yếu và kế hoạch học của chính mình. Giáo viên xem
          báo cáo lớp và hàng đợi thẩm định ở tab "Giáo viên".
        </p>
      </section>
    );
  }

  const renderPlan = (plan: StudyPlan, mode: "approved" | "pending" | "history") => {
    const allActs = plan.weeks.flatMap((w) => w.activities);
    const doneCount = allActs.filter((a) => a.completed).length;
    const status = PLAN_STATUS[plan.approval_status];
    return (
      <article
        key={plan.plan_id}
        data-testid={`plan-${plan.plan_id}`}
        className="rounded-lg border border-line bg-paper p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Chip className={status.className}>{status.label}</Chip>
            <span className="text-sm text-muted">
              Mục tiêu Band {plan.target_band.toFixed(1)} · Thi ngày {formatDateVi(plan.exam_date)} · Tối đa{" "}
              {formatHours(plan.weekly_hours_limit)}/tuần
            </span>
          </div>
          {mode === "approved" && (
            <span className="text-sm font-medium text-ink tabular-nums">
              Hoàn thành {doneCount}/{allActs.length} hoạt động
            </span>
          )}
        </div>

        {mode === "approved" && allActs.length > 0 && (
          <div
            aria-hidden="true"
            className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-white shadow-inner ring-1 ring-line"
          >
            <div
              className="h-full w-full origin-left rounded-full transition-transform duration-300 ease-out [background-image:var(--gradient-action)]"
              style={{ transform: `scaleX(${doneCount / allActs.length})` }}
            />
          </div>
        )}

        {plan.feasibility_warning && (
          <div className="mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-950">
            <span className="font-semibold">Cảnh báo khả thi: </span>
            {plan.feasibility_warning}
          </div>
        )}
        {plan.rejection_reason && (
          <p className="mt-2 text-sm text-muted">
            <span className="font-semibold text-ink">Lý do từ chối: </span>
            {plan.rejection_reason}
          </p>
        )}

        {plan.priority_weakness_ids.length > 0 && (
          <div className="mt-3 text-sm">
            <div className="font-semibold text-ink">Điểm yếu ưu tiên</div>
            <ul className="mt-1 list-disc pl-5 text-muted">
              {plan.priority_weakness_ids.map((id) => (
                <li key={id}>{weaknessById.get(id)?.weakness ?? `${id} (không còn trong hồ sơ)`}</li>
              ))}
            </ul>
          </div>
        )}

        {mode !== "history" && (
          <div className="mt-4 space-y-4">
            {plan.weeks.map((week) => {
              const total = week.activities.reduce((sum, a) => sum + a.duration_hours, 0);
              return (
                <div key={week.week_number}>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <h3 className="text-sm font-semibold text-ink">
                      Tuần {week.week_number}: {formatDateVi(week.start_date)} – {formatDateVi(week.end_date)}
                    </h3>
                    <span className="text-xs text-muted tabular-nums">Tổng {formatHours(total)}</span>
                  </div>
                  <ul className="mt-2 divide-y divide-line rounded-md border border-line bg-surface">
                    {week.activities.map((act) => {
                      const target = act.targeted_weakness_id ? weaknessById.get(act.targeted_weakness_id) : null;
                      const busy = togglingIds.has(act.activity_id);
                      return (
                        <li
                          key={act.activity_id}
                          data-testid={`activity-${act.activity_id}`}
                          className="flex flex-wrap items-center gap-3 px-3 py-2"
                        >
                          {mode === "approved" ? (
                            <input
                              type="checkbox"
                              aria-label={`Đánh dấu hoàn thành: ${act.title}`}
                              checked={act.completed}
                              disabled={busy}
                              onChange={() => void handleToggle(plan, act)}
                              className="h-4 w-4 accent-[var(--accent-primary)]"
                            />
                          ) : null}
                          <div className="min-w-0 flex-1">
                            <div className={`text-sm ${act.completed ? "text-muted line-through" : "text-ink"}`}>
                              {act.title}
                            </div>
                            <div className="text-xs text-muted">
                              {SKILL_LABELS[act.skill]} · {formatHours(act.duration_hours)}
                              {act.targeted_weakness_id && (
                                <> · Nhắm điểm yếu: {target?.weakness ?? act.targeted_weakness_id}</>
                              )}
                            </div>
                          </div>
                          {mode === "approved" && !act.completed && onStartActivity && (
                            <button
                              type="button"
                              className={BUTTON_SECONDARY}
                              onClick={() => onStartActivity(act)}
                            >
                              Làm ngay
                            </button>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              );
            })}
          </div>
        )}

        {mode === "pending" && (
          <div className="mt-4 flex flex-wrap gap-2">
            <button type="button" className={BUTTON_PRIMARY} onClick={() => openDecision(plan, "approve")}>
              Duyệt kế hoạch
            </button>
            <button type="button" className={BUTTON_SECONDARY} onClick={() => openDecision(plan, "reject")}>
              Từ chối
            </button>
          </div>
        )}
      </article>
    );
  };

  const visibleAttempts = attempts.filter((a) => a.status !== "draft");

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-xl font-bold text-ink">Kế hoạch & Tiến độ</h1>
        <p className="mt-1 text-sm text-muted">
          Đặt mục tiêu, quản lý điểm yếu được ghi nhận từ bài làm, duyệt kế hoạch học và xem báo cáo tuần.
        </p>
        {loading && <p className="mt-2 text-xs text-muted">Đang tải dữ liệu...</p>}
      </header>

      {/* 1. Goals */}
      <SectionCard
        testId="goals-section"
        title="Mục tiêu học tập"
        subtitle="Dùng để tính cảnh báo khả thi và lập kế hoạch tối đa 4 tuần trước ngày thi."
      >
        <form onSubmit={(e) => void handleSaveGoals(e)} noValidate className="grid gap-4 sm:grid-cols-3">
          <label className="text-sm">
            <span className="font-medium text-ink">Band mục tiêu</span>
            <select
              aria-label="Band mục tiêu"
              value={goalsForm.targetBand}
              onChange={(e) => setGoalsForm((f) => ({ ...f, targetBand: e.target.value }))}
              className="mt-1 w-full rounded-md border border-line bg-paper px-2 py-1.5"
            >
              <option value="">Chọn band</option>
              {TARGET_BAND_OPTIONS.map((b) => (
                <option key={b} value={b.toFixed(1)}>
                  {b.toFixed(1)}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            <span className="font-medium text-ink">Ngày thi</span>
            <input
              aria-label="Ngày thi"
              type="date"
              min={addDays(today, 2)}
              value={goalsForm.examDate}
              onChange={(e) => setGoalsForm((f) => ({ ...f, examDate: e.target.value }))}
              className="mt-1 w-full rounded-md border border-line bg-paper px-2 py-1.5"
            />
          </label>
          <label className="text-sm">
            <span className="font-medium text-ink">Số giờ học mỗi tuần</span>
            <input
              aria-label="Số giờ học mỗi tuần"
              type="number"
              inputMode="decimal"
              min={0.5}
              step={0.5}
              value={goalsForm.weeklyHours}
              onChange={(e) => setGoalsForm((f) => ({ ...f, weeklyHours: e.target.value }))}
              className="mt-1 w-full rounded-md border border-line bg-paper px-2 py-1.5"
            />
          </label>
          <div className="sm:col-span-3">
            {goalsErrors.length > 0 && (
              <ul role="alert" className="mb-3 list-disc rounded-md border border-red-300 bg-red-50 py-2 pl-8 pr-3 text-sm text-red-900">
                {goalsErrors.map((msg) => (
                  <li key={msg}>{msg}</li>
                ))}
              </ul>
            )}
            {goalsNotice && <p className="mb-3 text-sm text-emerald-800">{goalsNotice}</p>}
            <button type="submit" className={BUTTON_PRIMARY} disabled={goalsSaving}>
              {goalsSaving ? "Đang lưu..." : "Lưu mục tiêu"}
            </button>
          </div>
        </form>
      </SectionCard>

      {/* 2. Weaknesses */}
      <SectionCard
        testId="weakness-section"
        title="Hồ sơ điểm yếu"
        subtitle="Hệ thống tự ghi nhận từ bài làm đã chấm, kèm bằng chứng trích dẫn. Bạn có thể sửa mô tả hoặc xóa vĩnh viễn."
      >
        <InlineError message={weaknessError} />
        {weaknesses.length === 0 ? (
          <p className="text-sm text-muted">
            Chưa có điểm yếu nào được ghi nhận. Hãy làm bài luyện tập để hệ thống phân tích.
          </p>
        ) : (
          <ul className="divide-y divide-line">
            {weaknesses.map((w) => {
              const status = WEAKNESS_STATUS[w.status];
              const editing = editingId === w.weakness_id;
              return (
                <li key={w.weakness_id} data-testid={`weakness-${w.weakness_id}`} className="py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Chip className={status.className}>{status.label}</Chip>
                    <span className="text-xs font-medium text-muted">{SKILL_LABELS[w.skill]}</span>
                    <span className="text-xs text-muted tabular-nums">
                      Mắc {w.count} lần · Gần nhất {formatDateTimeVi(w.last_seen)}
                    </span>
                  </div>
                  {editing ? (
                    <div className="mt-2">
                      <textarea
                        aria-label="Mô tả điểm yếu"
                        value={editText}
                        onChange={(e) => setEditText(e.target.value)}
                        rows={2}
                        className="w-full rounded-md border border-line bg-paper px-2 py-1.5 text-sm"
                      />
                      <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
                        <span
                          className={`text-xs tabular-nums ${
                            editText.length > WEAKNESS_MAX_CHARS ? "text-red-700" : "text-muted"
                          }`}
                        >
                          {editText.length}/{WEAKNESS_MAX_CHARS} ký tự
                        </span>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            className={BUTTON_SECONDARY}
                            disabled={editSaving}
                            onClick={() => {
                              setEditingId(null);
                              setWeaknessError(null);
                            }}
                          >
                            Hủy
                          </button>
                          <button
                            type="button"
                            className={BUTTON_PRIMARY}
                            disabled={editSaving || validateWeaknessText(editText) !== null}
                            onClick={() => void handleSaveEdit()}
                          >
                            {editSaving ? "Đang lưu..." : "Lưu"}
                          </button>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <p className="mt-1 text-sm text-ink">{w.weakness}</p>
                  )}
                  <details className="mt-1 text-xs text-muted">
                    <summary className="cursor-pointer select-none">
                      Bằng chứng ({w.evidence_list.length})
                    </summary>
                    <ul className="mt-1 space-y-1 pl-4">
                      {w.evidence_list.map((e, idx) => (
                        <li key={`${e.attempt_id}-${idx}`}>
                          <span className="font-mono">{e.attempt_id}</span>: “{e.quote}”
                        </li>
                      ))}
                    </ul>
                  </details>
                  {!editing && (
                    <div className="mt-2 flex gap-4">
                      <button type="button" className="text-sm font-medium text-accent hover:underline" onClick={() => startEdit(w)}>
                        Sửa mô tả
                      </button>
                      <button type="button" className={BUTTON_DANGER_LINK} onClick={() => setDeleteTarget(w)}>
                        Xóa
                      </button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </SectionCard>

      {/* 3. Study plan */}
      <SectionCard
        testId="plan-section"
        title="Kế hoạch học"
        subtitle="Ít nhất 70% thời lượng dành cho tối đa 3 điểm yếu đang mắc nhiều nhất."
        actions={
          <button
            type="button"
            className={BUTTON_PRIMARY}
            disabled={generating || !goalsComplete}
            title={goalsComplete ? undefined : "Cần lưu mục tiêu học tập trước"}
            onClick={() => void handleGenerate()}
          >
            {generating ? "Đang tạo..." : "Tạo / Cập nhật kế hoạch học"}
          </button>
        }
      >
        <InlineError message={planError} />
        {planNotice && <p className="mb-3 text-sm text-emerald-800">{planNotice}</p>}
        {!goalsComplete && (
          <p className="mb-3 text-sm text-muted">Hãy lưu mục tiêu học tập ở trên trước khi tạo kế hoạch.</p>
        )}
        {generating && generateRunId && (
          <div className="mb-3">
            <AgentProgressStepper runId={generateRunId} active={generating} />
          </div>
        )}

        <div className="space-y-4">
          {pendingPlan && (
            <div>
              <h3 className="mb-2 text-sm font-semibold text-ink">Bản đề xuất mới</h3>
              {renderPlan(pendingPlan, "pending")}
            </div>
          )}
          {approvedPlan ? (
            <div>
              <h3 className="mb-2 text-sm font-semibold text-ink">Kế hoạch đang áp dụng</h3>
              {renderPlan(approvedPlan, "approved")}
            </div>
          ) : (
            !pendingPlan && <p className="text-sm text-muted">Bạn chưa có kế hoạch học nào.</p>
          )}
          {historyPlans.length > 0 && (
            <div>
              <button
                type="button"
                className="text-sm font-medium text-accent hover:underline"
                onClick={() => setShowPlanHistory((v) => !v)}
              >
                {showPlanHistory ? "Ẩn" : "Xem"} lịch sử kế hoạch ({historyPlans.length})
              </button>
              {showPlanHistory && <div className="mt-2 space-y-2">{historyPlans.map((p) => renderPlan(p, "history"))}</div>}
            </div>
          )}
        </div>
      </SectionCard>

      {/* 4. Weekly report */}
      <SectionCard
        testId="report-section"
        title="Báo cáo tuần"
        subtitle={`Tuần ${formatDateVi(periodStart)} – ${formatDateVi(addDays(periodStart, 6))}`}
        actions={
          <>
            <button type="button" className={BUTTON_SECONDARY} onClick={() => changeWeek(-1)} disabled={reportLoading}>
              Tuần trước
            </button>
            <button
              type="button"
              className={BUTTON_SECONDARY}
              onClick={() => changeWeek(1)}
              disabled={reportLoading || periodStart >= currentMonday}
            >
              Tuần sau
            </button>
          </>
        }
      >
        <InlineError message={reportError} />
        {reportLoading && <p className="text-sm text-muted">Đang tải báo cáo...</p>}
        {!reportLoading && report && (
          <div data-testid="weekly-report" className="space-y-4 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Chip className={REPORT_STATUS[report.publication_status].className}>
                {REPORT_STATUS[report.publication_status].label}
              </Chip>
              <span className="text-muted">{REPORT_STATUS[report.publication_status].note}</span>
            </div>
            {report.publication_status === "awaiting_teacher_review" && report.pending_attempt_ids.length > 0 && (
              <p className="text-amber-900">
                Còn {report.pending_attempt_ids.length} bài đang chờ duyệt:{" "}
                <span className="font-mono">{report.pending_attempt_ids.join(", ")}</span>
              </p>
            )}
            <dl className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-md bg-paper p-3">
                <dt className="text-xs text-muted">Số bài đã làm</dt>
                <dd className="text-lg font-bold text-ink tabular-nums">{report.summary_stats.total_attempts}</dd>
              </div>
              <div className="rounded-md bg-paper p-3">
                <dt className="text-xs text-muted">Tỉ lệ hoàn thành kế hoạch</dt>
                <dd className="text-lg font-bold text-ink tabular-nums">
                  {formatRate(report.summary_stats.plan_completion_rate)}
                </dd>
              </div>
            </dl>
            <div>
              <h3 className="font-semibold text-ink">Điểm đã ghi nhận</h3>
              {report.recorded_scores.length === 0 ? (
                <p className="mt-1 text-muted">Chưa có điểm nào trong tuần này.</p>
              ) : (
                <table className="mt-2 w-full text-left">
                  <thead className="text-xs text-muted">
                    <tr>
                      <th className="py-1 pr-2 font-medium">Kỹ năng</th>
                      <th className="py-1 pr-2 font-medium">Band</th>
                      <th className="py-1 pr-2 font-medium">Nguồn điểm</th>
                      <th className="py-1 font-medium">Thời điểm</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {report.recorded_scores.map((s) => (
                      <tr key={s.attempt_id}>
                        <td className="py-1 pr-2">{SKILL_LABELS[s.skill]}</td>
                        <td className="py-1 pr-2 font-semibold tabular-nums">{s.band.toFixed(1)}</td>
                        <td className="py-1 pr-2">
                          {s.score_source === "teacher_verified" ? "Giáo viên đã duyệt" : "AI ước lượng"}
                        </td>
                        <td className="py-1 tabular-nums">{formatDateTimeVi(s.recorded_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
            {report.top_weaknesses.length > 0 && (
              <div>
                <h3 className="font-semibold text-ink">Điểm yếu nổi bật</h3>
                <ul className="mt-1 list-disc pl-5 text-muted">
                  {report.top_weaknesses.map((t) => (
                    <li key={t}>{t}</li>
                  ))}
                </ul>
              </div>
            )}
            {report.next_week_recommendations.length > 0 && (
              <div>
                <h3 className="font-semibold text-ink">Gợi ý cho tuần tới</h3>
                <ul className="mt-1 list-disc pl-5 text-muted">
                  {report.next_week_recommendations.map((t) => (
                    <li key={t}>{t}</li>
                  ))}
                </ul>
              </div>
            )}
            <p className="text-xs text-muted">{report.disclaimer}</p>
          </div>
        )}
      </SectionCard>

      {/* 5. Attempt history */}
      <SectionCard testId="history-section" title="Lịch sử bài làm">
        <InlineError message={attemptsError} />
        {visibleAttempts.length === 0 ? (
          <p className="text-sm text-muted">Chưa có bài làm nào.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-muted">
                <tr>
                  <th className="py-1 pr-3 font-medium">Thời điểm nộp</th>
                  <th className="py-1 pr-3 font-medium">Kỹ năng</th>
                  <th className="py-1 pr-3 font-medium">Loại bài</th>
                  <th className="py-1 pr-3 font-medium">Đề</th>
                  <th className="py-1 pr-3 font-medium">Trạng thái</th>
                  <th className="py-1 font-medium">Band</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {visibleAttempts.map((a) => (
                  <tr key={a.attempt_id} data-testid={`attempt-${a.attempt_id}`}>
                    <td className="py-1.5 pr-3 tabular-nums">{formatDateTimeVi(a.submitted_at)}</td>
                    <td className="py-1.5 pr-3">{SKILL_LABELS[a.skill]}</td>
                    <td className="py-1.5 pr-3">{UC_LABELS[a.uc_type]}</td>
                    <td className="py-1.5 pr-3 font-mono text-xs">{a.item_id}</td>
                    <td className="py-1.5 pr-3">{ATTEMPT_STATUS_LABELS[a.status]}</td>
                    <td className="py-1.5 tabular-nums">
                      {a.status === "pending_review" ? (
                        <span className="text-amber-900">Ẩn đến khi duyệt</span>
                      ) : a.overall_band !== null ? (
                        <>
                          <span className="font-semibold">{a.overall_band.toFixed(1)}</span>{" "}
                          <span className="text-xs text-muted">
                            ({a.score_source === "teacher_verified" ? "GV duyệt" : "AI"})
                          </span>
                        </>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      {/* Modals */}
      <ConfirmModal
        open={deleteTarget !== null}
        title="Xóa vĩnh viễn điểm yếu?"
        description="Bản ghi, toàn bộ bằng chứng và số lần mắc sẽ bị xóa và không thể khôi phục. Nếu điểm yếu đang nằm trong kế hoạch học, hệ thống sẽ gỡ nó ra và đề xuất kế hoạch mới."
        confirmLabel="Xóa vĩnh viễn"
        danger
        busy={deleteBusy}
        onConfirm={() => void handleConfirmDelete()}
        onCancel={() => setDeleteTarget(null)}
      >
        {deleteTarget && <p className="rounded-md bg-subtle px-3 py-2 text-sm text-ink">{deleteTarget.weakness}</p>}
      </ConfirmModal>

      <ConfirmModal
        open={decision !== null}
        title={decision?.decision === "approve" ? "Duyệt kế hoạch học này?" : "Từ chối bản đề xuất?"}
        description={
          decision?.decision === "approve"
            ? "Kế hoạch này sẽ được áp dụng và thay thế kế hoạch đang dùng (nếu có)."
            : "Kế hoạch đang áp dụng (nếu có) được giữ nguyên. Vui lòng cho biết lý do để hệ thống điều chỉnh lần sau."
        }
        confirmLabel={decision?.decision === "approve" ? "Duyệt" : "Từ chối"}
        danger={decision?.decision === "reject"}
        busy={decisionBusy}
        onConfirm={() => void handleConfirmDecision()}
        onCancel={() => setDecision(null)}
      >
        {decision?.decision === "reject" && (
          <label className="block text-sm">
            <span className="font-medium text-ink">Lý do từ chối</span>
            <textarea
              aria-label="Lý do từ chối"
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              rows={3}
              className="mt-1 w-full rounded-md border border-line bg-paper px-2 py-1.5"
            />
          </label>
        )}
        {decisionError && (
          <p role="alert" className="mt-2 text-sm text-red-800">
            {decisionError}
          </p>
        )}
      </ConfirmModal>
    </div>
  );
}

export default PlanProgressPage;
