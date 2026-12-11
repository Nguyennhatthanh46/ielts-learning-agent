import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  AttemptSummary,
  DemoAccount,
  LearnerWeaknessItem,
  ProfileGoals,
  StudyPlan,
  WeeklyProgressReport,
  api,
} from "./api";
import {
  PlanProgressPage,
  addDays,
  formatDateTimeVi,
  mondayOf,
  todayVn,
  validateGoals,
  validateWeaknessText,
} from "./PlanProgressPage";

const LEARNER: DemoAccount = {
  user_id: "learner_a1",
  display_name: "Học viên A1",
  role: "learner",
  class_id: "CLASS-A",
  allowed_class_ids: ["CLASS-A"],
  last_login_at: "2026-12-10T08:00:00Z",
};

const TEACHER: DemoAccount = {
  user_id: "teacher_ha",
  display_name: "Cô Hà",
  role: "teacher",
  class_id: null,
  allowed_class_ids: ["CLASS-A"],
  last_login_at: "2026-12-10T08:00:00Z",
};

const GOALS: ProfileGoals = {
  user_id: "learner_a1",
  target_band: 6.5,
  exam_date: "2027-02-15",
  weekly_hours_limit: 6,
};

const WEAKNESS: LearnerWeaknessItem = {
  weakness_id: "WK-1",
  learner_id: "learner_a1",
  skill: "writing",
  weakness: "Subject-verb agreement errors",
  evidence_list: [{ attempt_id: "ATT-1", quote: "this idea have many benefits", recorded_at: "2026-12-01T00:00:00Z" }],
  first_seen: "2026-12-01T00:00:00Z",
  last_seen: "2026-12-05T00:00:00Z",
  count: 3,
  status: "active",
};

function makePlan(planId: string, status: StudyPlan["approval_status"], completed = false): StudyPlan {
  return {
    plan_id: planId,
    learner_id: "learner_a1",
    target_band: 6.5,
    exam_date: "2027-02-15",
    weekly_hours_limit: 6,
    approval_status: status,
    rejection_reason: null,
    feasibility_warning: status === "pending_approval" ? "Quỹ giờ khả dụng thấp hơn mức ước tính." : null,
    priority_weakness_ids: ["WK-1"],
    weeks: [
      {
        week_number: 1,
        start_date: "2026-12-12",
        end_date: "2026-12-18",
        activities: [
          {
            activity_id: `ACT-${planId}-01`,
            skill: "writing",
            title: `Sửa lỗi hòa hợp chủ ngữ ${planId}`,
            duration_hours: 4.8,
            targeted_weakness_id: "WK-1",
            completed,
          },
          {
            activity_id: `ACT-${planId}-02`,
            skill: "reading",
            title: `Luyện tập tổng hợp ${planId}`,
            duration_hours: 1.2,
            targeted_weakness_id: null,
            completed: false,
          },
        ],
      },
    ],
  };
}

function makeReport(status: WeeklyProgressReport["publication_status"]): WeeklyProgressReport {
  return {
    report_id: `RPT-${status}`,
    learner_id: "learner_a1",
    class_id: "CLASS-A",
    period_start: "2026-12-07",
    period_end: "2026-12-13",
    publication_status: status,
    pending_attempt_ids: status === "awaiting_teacher_review" ? ["ATT-PEND"] : [],
    summary_stats: { total_attempts: 3, plan_completion_rate: 0.5 },
    recorded_scores: [
      { attempt_id: "ATT-2", skill: "reading", band: 6.5, score_source: "ai_estimated", recorded_at: "2026-12-08T03:00:00Z" },
    ],
    top_weaknesses: ["Subject-verb agreement errors"],
    next_week_recommendations: ["Luyện thêm 1 bài Task 2"],
    disclaimer: "Điểm ước lượng do AI chấm",
  };
}

const ATTEMPTS: AttemptSummary[] = [
  {
    attempt_id: "ATT-PEND", learner_id: "learner_a1", uc_type: "uc02", skill: "writing", item_id: "WT2-003",
    question_type: null, status: "pending_review", score_source: null, overall_band: null,
    submitted_at: "2026-12-08T03:00:00Z",
  },
  {
    attempt_id: "ATT-2", learner_id: "learner_a1", uc_type: "uc04", skill: "reading", item_id: "R001",
    question_type: "full_test", status: "scored", score_source: "ai_estimated", overall_band: 6.5,
    submitted_at: "2026-12-08T03:00:00Z",
  },
  {
    attempt_id: "ATT-DRAFT", learner_id: "learner_a1", uc_type: "uc02", skill: "writing", item_id: "WT2-009",
    question_type: null, status: "draft", score_source: null, overall_band: null, submitted_at: null,
  },
];

function mockApi(overrides: { plans?: StudyPlan[]; report?: WeeklyProgressReport; goals?: ProfileGoals } = {}) {
  return {
    goals: vi.spyOn(api, "getProfileGoals").mockResolvedValue(overrides.goals ?? GOALS),
    weaknesses: vi.spyOn(api, "listWeaknesses").mockResolvedValue([WEAKNESS]),
    plans: vi.spyOn(api, "listStudyPlans").mockResolvedValue(overrides.plans ?? []),
    attempts: vi.spyOn(api, "listAttempts").mockResolvedValue(ATTEMPTS),
    report: vi.spyOn(api, "getWeeklyReport").mockResolvedValue(overrides.report ?? makeReport("preview")),
    runStatus: vi.spyOn(api, "getRunStatus").mockResolvedValue({
      run_id: "r", uc_type: "uc05", status: "completed", steps: [], termination_reason: null,
    }),
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

// ---------------------------------------------------------------------------
// Pure helpers
// ---------------------------------------------------------------------------

describe("helpers", () => {
  it("computes Vietnam dates and Monday of a week", () => {
    expect(todayVn(new Date("2026-12-10T18:30:00Z"))).toBe("2026-12-11"); // 01:30 next day in UTC+7
    expect(addDays("2026-12-30", 3)).toBe("2027-01-02");
    expect(mondayOf("2026-12-13")).toBe("2026-12-07"); // Sunday
    expect(mondayOf("2026-12-07")).toBe("2026-12-07"); // Monday
  });

  it("validates goals like the backend (band step, exam >= today + 2, hours > 0)", () => {
    const ok = { targetBand: "6.5", examDate: "2026-12-13", weeklyHours: "6" };
    expect(validateGoals(ok, "2026-12-11")).toEqual([]);
    expect(validateGoals({ ...ok, examDate: "2026-12-12" }, "2026-12-11")).toHaveLength(1);
    expect(validateGoals({ ...ok, targetBand: "6.3" }, "2026-12-11")).toHaveLength(1);
    expect(validateGoals({ ...ok, targetBand: "3.5" }, "2026-12-11")).toHaveLength(1);
    expect(validateGoals({ ...ok, weeklyHours: "0" }, "2026-12-11")).toHaveLength(1);
    expect(validateGoals({ ...ok, weeklyHours: "2,5" }, "2026-12-11")).toEqual([]);
    expect(validateGoals({ ...ok, weeklyHours: "168" }, "2026-12-11")).toEqual([]);
    expect(validateGoals({ ...ok, weeklyHours: "169" }, "2026-12-11")).toEqual([
      "Số giờ học mỗi tuần không thể vượt quá 168 giờ.",
    ]);
  });

  it("validates weakness text 1..200 characters", () => {
    expect(validateWeaknessText("   ")).not.toBeNull();
    expect(validateWeaknessText("x".repeat(201))).not.toBeNull();
    expect(validateWeaknessText("x".repeat(200))).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

describe("PlanProgressPage", () => {
  it("shows an explanatory note for teachers without calling learner APIs", () => {
    const spies = mockApi();
    render(<PlanProgressPage activeAccount={TEACHER} />);
    expect(screen.getByTestId("plan-teacher-note")).toBeInTheDocument();
    expect(spies.goals).not.toHaveBeenCalled();
    expect(spies.plans).not.toHaveBeenCalled();
  });

  it("loads goals, weaknesses and history; hides pending_review band and drafts", async () => {
    mockApi();
    render(<PlanProgressPage activeAccount={LEARNER} />);
    expect(await screen.findByText("Subject-verb agreement errors", { selector: "p" })).toBeInTheDocument();
    expect(screen.getByLabelText("Band mục tiêu")).toHaveValue("6.5");
    expect(screen.getByLabelText("Ngày thi")).toHaveValue("2027-02-15");

    const pendingRow = await screen.findByTestId("attempt-ATT-PEND");
    expect(within(pendingRow).getByText("Ẩn đến khi duyệt")).toBeInTheDocument();
    expect(within(screen.getByTestId("attempt-ATT-2")).getByText("6.5")).toBeInTheDocument();
    expect(screen.queryByTestId("attempt-ATT-DRAFT")).not.toBeInTheDocument();
  });

  it("blocks invalid goals client-side and saves valid ones", async () => {
    mockApi();
    const save = vi.spyOn(api, "updateProfileGoals").mockResolvedValue({ ...GOALS, target_band: 7 });
    render(<PlanProgressPage activeAccount={LEARNER} />);
    await screen.findByDisplayValue("2027-02-15");

    fireEvent.change(screen.getByLabelText("Ngày thi"), { target: { value: todayVn() } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu mục tiêu" }));
    expect(await screen.findByText(/Ngày thi phải cách hôm nay ít nhất 2 ngày/)).toBeInTheDocument();
    expect(save).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Ngày thi"), { target: { value: "2027-03-01" } });
    fireEvent.change(screen.getByLabelText("Band mục tiêu"), { target: { value: "7.0" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu mục tiêu" }));
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith({ target_band: 7, exam_date: "2027-03-01", weekly_hours_limit: 6 }),
    );
  });

  it("edits a weakness and enforces the 200-character limit", async () => {
    mockApi();
    const patch = vi.spyOn(api, "patchWeakness").mockResolvedValue({ ...WEAKNESS, weakness: "Sai hòa hợp chủ ngữ" });
    render(<PlanProgressPage activeAccount={LEARNER} />);
    fireEvent.click(await screen.findByRole("button", { name: "Sửa mô tả" }));
    const box = screen.getByLabelText("Mô tả điểm yếu");

    fireEvent.change(box, { target: { value: "y".repeat(201) } });
    expect(screen.getByRole("button", { name: "Lưu" })).toBeDisabled();

    fireEvent.change(box, { target: { value: "Sai hòa hợp chủ ngữ" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("WK-1", "Sai hòa hợp chủ ngữ"));
    expect(await screen.findByText("Sai hòa hợp chủ ngữ")).toBeInTheDocument();
  });

  it("deletes a weakness only after ConfirmModal and announces the proposed plan", async () => {
    const spies = mockApi();
    const del = vi.spyOn(api, "deleteWeakness").mockResolvedValue({
      deleted_weakness_id: "WK-1",
      proposed_plan_id: "PLAN-NEW",
    });
    render(<PlanProgressPage activeAccount={LEARNER} />);
    fireEvent.click(await screen.findByRole("button", { name: "Xóa" }));
    const dialog = screen.getByRole("dialog");
    expect(del).not.toHaveBeenCalled();

    spies.weaknesses.mockResolvedValue([]);
    fireEvent.click(within(dialog).getByRole("button", { name: "Xóa vĩnh viễn" }));
    await waitFor(() => expect(del).toHaveBeenCalledWith("WK-1"));
    expect(await screen.findByText(/đã tạo bản đề xuất kế hoạch mới/)).toBeInTheDocument();
    expect(spies.plans).toHaveBeenCalledTimes(2);
  });

  it("generates a plan, approves it, and keeps the approved plan when a new proposal is rejected", async () => {
    const spies = mockApi();
    const generate = vi.spyOn(api, "generateStudyPlan").mockResolvedValue(makePlan("P1", "pending_approval"));
    const decide = vi.spyOn(api, "decideStudyPlan");
    render(<PlanProgressPage activeAccount={LEARNER} />);
    await screen.findByDisplayValue("2027-02-15");

    // Generate -> pending proposal with feasibility warning
    spies.plans.mockResolvedValue([makePlan("P1", "pending_approval")]);
    fireEvent.click(screen.getByRole("button", { name: "Tạo / Cập nhật kế hoạch học" }));
    await waitFor(() => expect(generate).toHaveBeenCalledTimes(1));
    const pending = await screen.findByTestId("plan-P1");
    expect(within(pending).getByText(/Cảnh báo khả thi/)).toBeInTheDocument();
    expect(within(pending).queryByRole("checkbox")).not.toBeInTheDocument();

    // Approve via ConfirmModal
    decide.mockResolvedValueOnce(makePlan("P1", "approved"));
    spies.plans.mockResolvedValue([makePlan("P1", "approved")]);
    fireEvent.click(within(pending).getByRole("button", { name: "Duyệt kế hoạch" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Duyệt" }));
    await waitFor(() =>
      expect(decide).toHaveBeenCalledWith("P1", { decision: "approve", confirmed: true, rejection_reason: null }),
    );
    expect(await screen.findByText("Kế hoạch đang áp dụng")).toBeInTheDocument();

    // New proposal P2 -> reject requires a reason
    spies.plans.mockResolvedValue([makePlan("P2", "pending_approval"), makePlan("P1", "approved")]);
    fireEvent.click(screen.getByRole("button", { name: "Tạo / Cập nhật kế hoạch học" }));
    const p2 = await screen.findByTestId("plan-P2");
    fireEvent.click(within(p2).getByRole("button", { name: "Từ chối" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Từ chối" }));
    expect(await within(dialog).findByText("Vui lòng nhập lý do từ chối.")).toBeInTheDocument();
    expect(decide).toHaveBeenCalledTimes(1);

    decide.mockResolvedValueOnce({ ...makePlan("P2", "rejected"), rejection_reason: "Bận đi làm" });
    spies.plans.mockResolvedValue([
      { ...makePlan("P2", "rejected"), rejection_reason: "Bận đi làm" },
      makePlan("P1", "approved"),
    ]);
    fireEvent.change(within(dialog).getByLabelText("Lý do từ chối"), { target: { value: "  Bận đi làm " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Từ chối" }));
    await waitFor(() =>
      expect(decide).toHaveBeenLastCalledWith("P2", { decision: "reject", confirmed: true, rejection_reason: "Bận đi làm" }),
    );
    await waitFor(() => expect(screen.queryByTestId("plan-P2")).not.toBeInTheDocument());
    expect(screen.getByTestId("plan-P1")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /lịch sử kế hoạch \(1\)/ })).toBeInTheDocument();
  });

  it("toggles activity completion both ways and offers 'Làm ngay' only for unfinished activities", async () => {
    mockApi({ plans: [makePlan("P1", "approved")] });
    const toggle = vi
      .spyOn(api, "togglePlanActivity")
      .mockResolvedValueOnce(makePlan("P1", "approved", true))
      .mockResolvedValueOnce(makePlan("P1", "approved", false));
    const onStart = vi.fn();
    render(<PlanProgressPage activeAccount={LEARNER} onStartActivity={onStart} />);

    const row = await screen.findByTestId("activity-ACT-P1-01");
    fireEvent.click(within(row).getByRole("button", { name: "Làm ngay" }));
    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({ activity_id: "ACT-P1-01", skill: "writing" }));

    fireEvent.click(within(row).getByRole("checkbox"));
    await waitFor(() => expect(toggle).toHaveBeenCalledWith("P1", "ACT-P1-01", true));
    await waitFor(() => expect(within(screen.getByTestId("activity-ACT-P1-01")).getByRole("checkbox")).toBeChecked());
    expect(within(screen.getByTestId("activity-ACT-P1-01")).queryByRole("button", { name: "Làm ngay" })).toBeNull();
    expect(screen.getByText("Hoàn thành 1/2 hoạt động")).toBeInTheDocument();

    fireEvent.click(within(screen.getByTestId("activity-ACT-P1-01")).getByRole("checkbox"));
    await waitFor(() => expect(toggle).toHaveBeenLastCalledWith("P1", "ACT-P1-01", false));
    await waitFor(() =>
      expect(within(screen.getByTestId("activity-ACT-P1-01")).getByRole("checkbox")).not.toBeChecked(),
    );
  });

  it("shows API errors from toggling without losing the plan", async () => {
    mockApi({ plans: [makePlan("P1", "approved")] });
    vi.spyOn(api, "togglePlanActivity").mockRejectedValue(
      new ApiError(409, "CONFLICT", "Chỉ cập nhật tiến độ trên kế hoạch đã được duyệt."),
    );
    render(<PlanProgressPage activeAccount={LEARNER} />);
    fireEvent.click(within(await screen.findByTestId("activity-ACT-P1-01")).getByRole("checkbox"));
    expect(await screen.findByText("Chỉ cập nhật tiến độ trên kế hoạch đã được duyệt.")).toBeInTheDocument();
    expect(screen.getByTestId("plan-P1")).toBeInTheDocument();
  });

  it.each([
    ["preview", "Bản xem trước"],
    ["awaiting_teacher_review", "Chờ giáo viên duyệt"],
    ["published", "Đã phát hành"],
  ] as const)("renders the weekly report in %s state", async (status, label) => {
    mockApi({ report: makeReport(status) });
    render(<PlanProgressPage activeAccount={LEARNER} />);
    const report = await screen.findByTestId("weekly-report");
    expect(within(report).getByText(label)).toBeInTheDocument();
    expect(within(report).getByText("50%")).toBeInTheDocument();
    if (status === "awaiting_teacher_review") {
      expect(within(report).getByText(/Còn 1 bài đang chờ duyệt/)).toBeInTheDocument();
    } else {
      expect(within(report).queryByText(/đang chờ duyệt:/)).toBeNull();
    }
  });

  it("navigates to previous weeks and never past the current week", async () => {
    const spies = mockApi();
    render(<PlanProgressPage activeAccount={LEARNER} />);
    await screen.findByTestId("weekly-report");
    const current = mondayOf(todayVn());
    expect(spies.report).toHaveBeenLastCalledWith({ period_start: current }, expect.any(String));
    expect(screen.getByRole("button", { name: "Tuần sau" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Tuần trước" }));
    await waitFor(() =>
      expect(spies.report).toHaveBeenLastCalledWith({ period_start: addDays(current, -7) }, expect.any(String)),
    );
    await waitFor(() => expect(screen.getByRole("button", { name: "Tuần sau" })).toBeEnabled());
  });

  it("disables plan generation until goals are saved", async () => {
    mockApi({ goals: { user_id: "learner_a1", target_band: null, exam_date: null, weekly_hours_limit: null } });
    render(<PlanProgressPage activeAccount={LEARNER} />);
    expect(await screen.findByText(/Hãy lưu mục tiêu học tập ở trên/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tạo / Cập nhật kế hoạch học" })).toBeDisabled();
  });
});

describe("formatDateTimeVi", () => {
  it("treats naive backend timestamps as UTC (Asia/Ho_Chi_Minh = UTC+7)", () => {
    expect(formatDateTimeVi("2026-12-11T06:50:00")).toBe(formatDateTimeVi("2026-12-11T06:50:00Z"));
    expect(formatDateTimeVi("2026-12-11T06:50:00.123456")).toContain("13:50");
    expect(formatDateTimeVi("2026-12-11T13:50:00+07:00")).toContain("13:50");
    expect(formatDateTimeVi(null)).toBe("—");
    expect(formatDateTimeVi("not-a-date")).toBe("—");
  });
});
