import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  AttemptDetail,
  AttemptSummary,
  BankItemDetail,
  ClassWeeklyReport,
  DISCLAIMER_AI,
  DISCLAIMER_TEACHER,
  DemoAccount,
  ReviewQueueResponse,
  SystemMetricsResponse,
  WeeklyProgressReport,
  api,
} from "./api";
import {
  TeacherPage,
  canApproveAttempt,
  computeBandIelts,
  getOverrideCriteriaList,
  inferWritingTaskType,
} from "./TeacherPage";

const TEACHER: DemoAccount = {
  user_id: "teacher_ha",
  display_name: "Cô Hà",
  role: "teacher",
  class_id: null,
  allowed_class_ids: ["CLASS-A"],
  last_login_at: "2026-12-10T08:00:00Z",
};

const LEARNER: DemoAccount = {
  user_id: "learner_a1",
  display_name: "Học viên A1",
  role: "learner",
  class_id: "CLASS-A",
  allowed_class_ids: ["CLASS-A"],
  last_login_at: "2026-12-10T08:00:00Z",
};

const ESCALATED_SUMMARY: AttemptSummary = {
  attempt_id: "ATT-ESC-NULL",
  learner_id: "learner_a1",
  uc_type: "uc07",
  skill: "writing",
  item_id: "WT1-001",
  question_type: "line_graph",
  status: "pending_review",
  score_source: null,
  overall_band: null,
  submitted_at: "2026-12-10T09:00:00Z",
};

const PLAGIARISM_SUMMARY: AttemptSummary = {
  attempt_id: "ATT-A1-WT2-003",
  learner_id: "learner_a1",
  uc_type: "uc02",
  skill: "writing",
  item_id: "WT2-003",
  question_type: "discussion",
  status: "pending_review",
  score_source: "ai_estimated",
  overall_band: 7.0,
  submitted_at: "2026-12-04T13:00:00Z",
};

const SPEAKING_PENDING_SUMMARY: AttemptSummary = {
  attempt_id: "ATT-SPK-PEND",
  learner_id: "learner_a2",
  uc_type: "uc03",
  skill: "speaking",
  item_id: "SPK-001",
  question_type: "full_3part",
  status: "pending_review",
  score_source: "ai_estimated",
  overall_band: 7.5,
  submitted_at: "2026-12-10T10:00:00Z",
};

const ESCALATED_DETAIL: AttemptDetail = {
  ...ESCALATED_SUMMARY,
  submission: {
    essay_text: "The line graph illustrates monthly bike-sharing trips in three cities.",
    word_count: 10,
  },
  assessment: {
    attempt_id: "ATT-ESC-NULL",
    item_id: "WT1-001",
    examiner_a: {
      attempt_id: "ATT-ESC-NULL",
      item_id: "WT1-001",
      task_type: "task1",
      word_count: 10,
      overall_band: 6.0,
      criteria: [
        {
          criterion: "Task Achievement",
          band: 5.0,
          evidence: [{ quote: "monthly bike-sharing trips", start_char: 27, end_char: 53 }],
          descriptor_refs: ["writing_task1:TA:B5"],
          comment: "Nhận diện được chủ đề biểu đồ.",
        },
        {
          criterion: "Coherence and Cohesion",
          band: 6.0,
          evidence: [{ quote: "The line graph illustrates", start_char: 0, end_char: 26 }],
          descriptor_refs: ["writing_task1:CC:B6"],
          comment: "Bố cục rõ.",
        },
        {
          criterion: "Lexical Resource",
          band: 6.5,
          evidence: [{ quote: "bike-sharing trips", start_char: 35, end_char: 53 }],
          descriptor_refs: ["writing_task1:LR:B6"],
          comment: "Từ vựng phù hợp.",
        },
        {
          criterion: "Grammatical Range and Accuracy",
          band: 6.5,
          evidence: [{ quote: "in three cities", start_char: 54, end_char: 69 }],
          descriptor_refs: ["writing_task1:GRA:B6"],
          comment: "Câu đúng ngữ pháp.",
        },
      ],
      corrections: [],
      flags: ["off_topic"],
      disclaimer: DISCLAIMER_AI,
    },
    examiner_b: null,
    arbitration_metrics: null,
    resolution_status: "escalated_to_teacher",
    moderator_decision: null,
    escalation_reason: "examiner_failure",
    final_criteria: null,
    final_band: null,
    disclaimer: DISCLAIMER_AI,
  },
  flags: ["off_topic"],
  pending_reasons: ["escalated_to_teacher"],
  escalation_payload: {
    current_state: {
      attempt_id: "ATT-ESC-NULL",
      learner_id: "learner_a1",
      item_id: "WT1-001",
      skill: "writing",
      uc_type: "uc07",
      status: "pending_review",
      overall_band: null,
    },
    attempts_and_diagnostics: {
      pending_reasons: ["escalated_to_teacher"],
      flags: ["off_topic"],
      resolution_status: "escalated_to_teacher",
      escalation_reason: "examiner_failure",
      examiner_a_retries: 0,
      examiner_b_retries: 2,
      moderator_retries: 0,
    },
    available_actions: ["override", "reject"],
  },
  review_decision: null,
  review_reason: null,
  reviewed_by: null,
  reviewed_at: null,
  elapsed_seconds: 900,
  scored_at: null,
};

const PLAGIARISM_DETAIL: AttemptDetail = {
  ...PLAGIARISM_SUMMARY,
  submission: {
    essay_text: "Public libraries should balance book collections and community events.",
  },
  assessment: {
    attempt_id: "ATT-A1-WT2-003",
    item_id: "WT2-003",
    task_type: "task2",
    word_count: 9,
    overall_band: 7.0,
    criteria: [
      {
        criterion: "Task Response",
        band: 7.0,
        evidence: [{ quote: "balance book collections", start_char: 24, end_char: 48 }],
        descriptor_refs: ["writing_task2:TR:B7"],
        comment: "Quan điểm rõ ràng.",
      },
      {
        criterion: "Coherence and Cohesion",
        band: 7.0,
        evidence: [{ quote: "Public libraries", start_char: 0, end_char: 16 }],
        descriptor_refs: ["writing_task2:CC:B7"],
        comment: "Mạch lạc.",
      },
      {
        criterion: "Lexical Resource",
        band: 7.0,
        evidence: [{ quote: "community events", start_char: 53, end_char: 69 }],
        descriptor_refs: ["writing_task2:LR:B7"],
        comment: "Từ vựng tốt.",
      },
      {
        criterion: "Grammatical Range and Accuracy",
        band: 7.0,
        evidence: [{ quote: "should balance", start_char: 17, end_char: 31 }],
        descriptor_refs: ["writing_task2:GRA:B7"],
        comment: "Chính xác.",
      },
    ],
    corrections: [],
    flags: ["possible_plagiarism"],
    disclaimer: DISCLAIMER_AI,
  },
  flags: ["possible_plagiarism"],
  pending_reasons: ["possible_plagiarism", "score_jump"],
  escalation_payload: {
    current_state: {
      attempt_id: "ATT-A1-WT2-003",
      learner_id: "learner_a1",
      item_id: "WT2-003",
      skill: "writing",
      status: "pending_review",
      overall_band: 7.0,
    },
    attempts_and_diagnostics: {
      pending_reasons: ["possible_plagiarism", "score_jump"],
      flags: ["possible_plagiarism"],
      plagiarism_max_similarity: 0.86,
      plagiarism_matched_corpus_id: "CORP-003",
      score_delta: 1.5,
      self_correction_retries: 0,
    },
    available_actions: ["approve", "override", "reject"],
  },
  review_decision: null,
  review_reason: null,
  reviewed_by: null,
  reviewed_at: null,
  elapsed_seconds: 1800,
  scored_at: null,
};

const SPEAKING_PENDING_DETAIL: AttemptDetail = {
  ...SPEAKING_PENDING_SUMMARY,
  submission: {
    session_id: "SPK-SESS-1",
    transcript: [
      {
        turn_index: 0,
        part: "part1",
        speaker: "examiner",
        turn_type: "substantive",
        text: "Do you enjoy reading books?",
      },
      {
        turn_index: 1,
        part: "part1",
        speaker: "candidate",
        turn_type: "substantive",
        text: "Yes, I read academic history books every evening.",
      },
    ],
  },
  assessment: {
    attempt_id: "ATT-SPK-PEND",
    session_id: "SPK-SESS-1",
    modality: "text",
    overall_band: 7.5,
    criteria: [
      {
        criterion: "Fluency and Coherence",
        status: "assessed",
        band: 7.5,
        evidence: [{ turn_index: 1, quote: "I read academic history books" }],
        descriptor_refs: ["speaking:FC:B7"],
        comment: "Trôi chảy.",
      },
      {
        criterion: "Lexical Resource",
        status: "assessed",
        band: 7.5,
        evidence: [{ turn_index: 1, quote: "academic history books" }],
        descriptor_refs: ["speaking:LR:B7"],
        comment: "Từ vựng tốt.",
      },
      {
        criterion: "Grammatical Range and Accuracy",
        status: "assessed",
        band: 7.5,
        evidence: [{ turn_index: 1, quote: "every evening" }],
        descriptor_refs: ["speaking:GRA:B7"],
        comment: "Chính xác.",
      },
      {
        criterion: "Pronunciation",
        status: "not_assessed",
        band: null,
        evidence: [],
        descriptor_refs: [],
        comment: "Chế độ văn bản.",
      },
    ],
    corrections: [],
    flags: [],
    modality_limitation_note: "Không chấm phát âm ở chế độ văn bản.",
    disclaimer: DISCLAIMER_AI,
  },
  flags: [],
  pending_reasons: ["score_jump"],
  escalation_payload: {
    current_state: {
      attempt_id: "ATT-SPK-PEND",
      learner_id: "learner_a2",
      item_id: "SPK-001",
      skill: "speaking",
      uc_type: "uc03",
      status: "pending_review",
      overall_band: 7.5,
    },
    attempts_and_diagnostics: {
      pending_reasons: ["score_jump"],
      flags: [],
    },
    available_actions: ["approve", "override", "reject"],
  },
  review_decision: null,
  review_reason: null,
  reviewed_by: null,
  reviewed_at: null,
  elapsed_seconds: 600,
  scored_at: null,
};

const BANK_WT1: BankItemDetail = {
  item_id: "WT1-001",
  bank_partition: "practice",
  skill: "writing",
  question_type: "line_graph",
  topic: "bike_sharing_use",
  target_band: 6.0,
  difficulty: "mid",
  recommended_minutes: 20,
  content: {
    title: "Monthly bike-sharing journeys",
    prompt: "Summarise the main features of the line graph.",
    assets: {
      chart_image: "practice/writing_task_1/WT1-001/chart.png",
      data_tables: [
        {
          label: "Bike trips",
          headers: ["Year", "An Loc"],
          rows: [["2024", "60"]],
        },
      ],
    },
  },
};

const CLASS_REPORT: ClassWeeklyReport = {
  report_id: "CLS-CLASS-A-2026-12-07",
  class_id: "CLASS-A",
  period_start: "2026-12-07",
  period_end: "2026-12-13",
  total_learners: 3,
  active_learners: 2,
  pending_reviews_count: 2,
  avg_plan_completion_rate: 0.625,
  skill_band_averages: {
    listening: null,
    reading: 6.5,
    writing: 6.25,
    speaking: 7.0,
  },
  common_weaknesses: ["[writing] Subject-verb agreement errors", "[reading] False vs Not Given confusion"],
  learner_summaries: [
    { learner_id: "learner_a1", total_attempts: 3, pending_count: 1, plan_completion_rate: 0.75 },
    { learner_id: "learner_a2", total_attempts: 1, pending_count: 1, plan_completion_rate: 0.5 },
    { learner_id: "learner_a3", total_attempts: 0, pending_count: 0, plan_completion_rate: null },
  ],
  disclaimer: DISCLAIMER_AI,
};

const METRICS: SystemMetricsResponse = {
  tokens_by_uc: { uc02: 14500, uc07: 31200, uc10: 1800 },
  tool_failure_rate: 0.025,
  avg_iterations_per_task: 2.35,
  avg_latency_ms_by_uc: { uc02: 1240.5, uc07: 2510.0, uc10: 410.2 },
  anomalous_termination_rate: 0.05,
};

function setupDashboardMocks(queueItems: AttemptSummary[] = [ESCALATED_SUMMARY, PLAGIARISM_SUMMARY]) {
  const queueRes: ReviewQueueResponse = {
    pending_count: queueItems.length,
    items: queueItems,
  };
  return {
    queueSpy: vi.spyOn(api, "getTeacherReviewQueue").mockResolvedValue(queueRes),
    classSpy: vi.spyOn(api, "getTeacherClassReport").mockResolvedValue(CLASS_REPORT),
    metricsSpy: vi.spyOn(api, "getSystemMetrics").mockResolvedValue(METRICS),
    detailSpy: vi.spyOn(api, "getAttemptDetail"),
    bankSpy: vi.spyOn(api, "getBankItem").mockResolvedValue(BANK_WT1),
    runSpy: vi.spyOn(api, "getRunStatus").mockResolvedValue({
      run_id: "run-1",
      uc_type: "uc10",
      status: "completed",
      steps: [],
      termination_reason: "completed",
    }),
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

// ---------------------------------------------------------------------------
// 1. Deterministic Helpers
// ---------------------------------------------------------------------------

describe("TeacherPage deterministic helpers", () => {
  it("computes exact IELTS half-band rounding for 4-criterion Writing and 3-criterion Speaking", () => {
    expect(computeBandIelts([6.0, 6.5, 6.0, 6.0])).toBe(6.0); // 6.125 -> 6.0
    expect(computeBandIelts([6.5, 6.5, 6.0, 6.0])).toBe(6.5); // 6.25 -> 6.5
    expect(computeBandIelts([7.0, 7.0, 6.5, 6.5])).toBe(7.0); // 6.75 -> 7.0
    expect(computeBandIelts([6.0, 6.0, 6.5])).toBe(6.0); // 6.166 -> 6.0
    expect(computeBandIelts([6.0, 6.5, 6.5])).toBe(6.5); // 6.333 -> 6.5
    expect(computeBandIelts([6.5, 7.0, 7.0])).toBe(7.0); // 6.833 -> 7.0
  });

  it("infers Task 1 vs Task 2 and Speaking criterion sets accurately even when council examiners fail", () => {
    const bothFailedWt1: AttemptDetail = {
      ...ESCALATED_DETAIL,
      assessment: {
        ...ESCALATED_DETAIL.assessment,
        examiner_a: null,
        examiner_b: null,
      },
    };
    expect(inferWritingTaskType(bothFailedWt1)).toBe("task1");
    expect(getOverrideCriteriaList(bothFailedWt1)).toContain("Task Achievement");
    expect(getOverrideCriteriaList(PLAGIARISM_DETAIL)).toContain("Task Response");
    expect(getOverrideCriteriaList(SPEAKING_PENDING_DETAIL)).toEqual([
      "Fluency and Coherence",
      "Lexical Resource",
      "Grammatical Range and Accuracy",
    ]);
    expect(canApproveAttempt(ESCALATED_DETAIL)).toBe(false);
    expect(canApproveAttempt(PLAGIARISM_DETAIL)).toBe(true);
  });
});

// ---------------------------------------------------------------------------
// 2. TeacherPage UI & Contract Tests
// ---------------------------------------------------------------------------

describe("TeacherPage (T19f - UC-10 & System Metrics)", () => {
  it("blocks non-teacher accounts on UI without calling teacher-only APIs", () => {
    const spies = setupDashboardMocks();
    render(<TeacherPage activeAccount={LEARNER} />);

    expect(screen.getByTestId("teacher-only-notice")).toBeInTheDocument();
    expect(spies.queueSpy).not.toHaveBeenCalled();
    expect(spies.classSpy).not.toHaveBeenCalled();
    expect(spies.metricsSpy).not.toHaveBeenCalled();
  });

  it("does not auto-open attempt detail on mount, hard-locks Approve when band === null, and submits Task 1 Override", async () => {
    const spies = setupDashboardMocks([ESCALATED_SUMMARY]);
    spies.detailSpy.mockResolvedValue(ESCALATED_DETAIL);

    const onPendingCountChange = vi.fn();
    render(<TeacherPage activeAccount={TEACHER} onPendingCountChange={onPendingCountChange} />);

    await waitFor(() => expect(onPendingCountChange).toHaveBeenCalledWith(1));
    // Verify view_submission is NOT triggered until teacher explicitly clicks the queue item
    expect(spies.detailSpy).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("queue-item-ATT-ESC-NULL"));
    await waitFor(() => expect(spies.detailSpy).toHaveBeenCalledWith("ATT-ESC-NULL"));

    // Verify 3-part Escalation Handoff is rendered
    expect(await screen.findByTestId("escalation-handoff")).toBeInTheDocument();
    expect(screen.getByTestId("handoff-current-state")).toHaveTextContent("null (Chưa có điểm cuối)");
    expect(screen.getByTestId("handoff-diagnostics")).toHaveTextContent("examiner_failure");
    expect(screen.getByTestId("handoff-actions")).toHaveTextContent("override");

    // Verify Approve button is HARD-LOCKED when overall_band === null
    const approveBtn = screen.getByTestId("approve-attempt-btn");
    expect(approveBtn).toBeDisabled();
    expect(screen.getByTestId("approve-locked-reason")).toBeInTheDocument();

    // Override without reason -> blocked client-side before ConfirmModal
    fireEvent.click(screen.getByTestId("override-attempt-btn"));
    expect(await screen.findByRole("alert")).toHaveTextContent(/lý do sửa điểm/i);
    expect(screen.queryByRole("dialog")).toBeNull();

    // Adjust Task 1 criteria (Task Achievement -> 6.5, CC -> 6.5, LR -> 6.5, GRA -> 6.5) + reason
    fireEvent.change(screen.getByLabelText("Điểm Task Achievement"), { target: { value: "6.5" } });
    fireEvent.change(screen.getByLabelText("Điểm Coherence and Cohesion"), { target: { value: "6.5" } });
    expect(screen.getByTestId("override-computed-band")).toHaveTextContent("Band 6.5");

    fireEvent.change(screen.getByLabelText("Lý do sửa điểm"), {
      target: { value: "  Đối chiếu chính xác bảng số liệu Task 1.  " },
    });
    fireEvent.click(screen.getByTestId("override-attempt-btn"));

    const dialog = await screen.findByRole("dialog");
    const reviewSpy = vi.spyOn(api, "reviewTeacherAttempt").mockResolvedValueOnce({
      ...ESCALATED_DETAIL,
      status: "scored",
      score_source: "teacher_verified",
      overall_band: 6.5,
      review_decision: "override",
      review_reason: "Đối chiếu chính xác bảng số liệu Task 1.",
      assessment: {
        ...ESCALATED_DETAIL.assessment,
        final_band: 6.5,
        disclaimer: DISCLAIMER_TEACHER,
      },
    });
    spies.queueSpy.mockResolvedValueOnce({ pending_count: 0, items: [] });

    fireEvent.click(within(dialog).getByRole("button", { name: "Lưu điểm sửa đổi" }));

    await waitFor(() => {
      expect(reviewSpy).toHaveBeenCalledWith(
        "ATT-ESC-NULL",
        {
          decision: "override",
          confirmed: true,
          reason: "Đối chiếu chính xác bảng số liệu Task 1.",
          criteria_overrides: {
            "Task Achievement": 6.5,
            "Coherence and Cohesion": 6.5,
            "Lexical Resource": 6.5,
            "Grammatical Range and Accuracy": 6.5,
          },
        },
        expect.any(String),
      );
    });

    expect(await screen.findByTestId("score-badge")).toHaveTextContent("Band 6.5");
    expect(screen.getByTestId("score-badge")).toHaveTextContent(DISCLAIMER_TEACHER);
    expect(onPendingCountChange).toHaveBeenLastCalledWith(0);
  });

  it("enables Approve when valid AI band exists and enforces mandatory reason on Reject via ConfirmModal", async () => {
    const spies = setupDashboardMocks([PLAGIARISM_SUMMARY, SPEAKING_PENDING_SUMMARY]);
    spies.detailSpy
      .mockResolvedValueOnce(PLAGIARISM_DETAIL)
      .mockResolvedValueOnce(SPEAKING_PENDING_DETAIL);

    render(<TeacherPage activeAccount={TEACHER} />);
    await screen.findByTestId("queue-item-ATT-A1-WT2-003");

    // 1. Approve flow on ATT-A1-WT2-003 (overall_band = 7.0)
    fireEvent.click(screen.getByTestId("queue-item-ATT-A1-WT2-003"));
    const approveBtn = await screen.findByTestId("approve-attempt-btn");
    expect(approveBtn).toBeEnabled();

    const reviewSpy = vi
      .spyOn(api, "reviewTeacherAttempt")
      .mockResolvedValueOnce({
        ...PLAGIARISM_DETAIL,
        status: "scored",
        score_source: "teacher_verified",
        review_decision: "approve",
        assessment: { ...PLAGIARISM_DETAIL.assessment, disclaimer: DISCLAIMER_TEACHER },
      })
      .mockResolvedValueOnce({
        ...SPEAKING_PENDING_DETAIL,
        status: "rejected",
        review_decision: "reject",
        review_reason: "Bản ghi không hợp lệ, yêu cầu thi lại.",
      });

    fireEvent.click(approveBtn);
    const approveDialog = await screen.findByRole("dialog");
    fireEvent.click(within(approveDialog).getByRole("button", { name: "Xác nhận duyệt điểm" }));

    await waitFor(() =>
      expect(reviewSpy).toHaveBeenCalledWith(
        "ATT-A1-WT2-003",
        {
          decision: "approve",
          confirmed: true,
          reason: null,
          criteria_overrides: null,
        },
        expect.any(String),
      ),
    );

    // 2. Reject flow via ConfirmModal on Speaking attempt (also verifies 3 criteria + not_assessed Pronunciation)
    fireEvent.click(screen.getByTestId("queue-item-ATT-SPK-PEND"));
    await waitFor(() => expect(spies.detailSpy).toHaveBeenCalledWith("ATT-SPK-PEND"));
    expect(screen.getByTestId("override-form")).toHaveTextContent("not_assessed");
    expect(screen.queryByLabelText("Điểm Pronunciation")).toBeNull();

    fireEvent.click(screen.getByTestId("reject-attempt-btn"));
    const rejectDialog = await screen.findByRole("dialog");

    // Submitting empty reason inside ConfirmModal must show validation error
    fireEvent.click(within(rejectDialog).getByRole("button", { name: "Từ chối bài làm" }));
    expect(await within(rejectDialog).findByRole("alert")).toHaveTextContent(/lý do từ chối/i);
    expect(reviewSpy).toHaveBeenCalledTimes(1);

    fireEvent.change(within(rejectDialog).getByLabelText("Lý do từ chối bài làm"), {
      target: { value: "  Bản ghi không hợp lệ, yêu cầu thi lại. " },
    });
    fireEvent.click(within(rejectDialog).getByRole("button", { name: "Từ chối bài làm" }));

    await waitFor(() =>
      expect(reviewSpy).toHaveBeenLastCalledWith(
        "ATT-SPK-PEND",
        {
          decision: "reject",
          confirmed: true,
          reason: "Bản ghi không hợp lệ, yêu cầu thi lại.",
          criteria_overrides: null,
        },
        expect.any(String),
      ),
    );
  });

  it("renders ClassWeeklyReport, supports learner drill-down, and displays all 5 System Metrics", async () => {
    setupDashboardMocks([]);
    const learnerWeekly: WeeklyProgressReport = {
      report_id: "RPT-A1",
      learner_id: "learner_a1",
      class_id: "CLASS-A",
      period_start: "2026-12-07",
      period_end: "2026-12-13",
      publication_status: "preview",
      pending_attempt_ids: [],
      summary_stats: { total_attempts: 3, plan_completion_rate: 0.75 },
      recorded_scores: [
        {
          attempt_id: "ATT-A1-R001",
          skill: "reading",
          band: 6.5,
          score_source: "ai_estimated",
          recorded_at: "2026-12-08T03:00:00Z",
        },
      ],
      top_weaknesses: ["[writing] Subject-verb agreement errors"],
      next_week_recommendations: [],
      disclaimer: DISCLAIMER_AI,
    };
    const weeklySpy = vi.spyOn(api, "getWeeklyReport").mockResolvedValue(learnerWeekly);
    const listAttSpy = vi.spyOn(api, "listAttempts").mockResolvedValue([
      {
        attempt_id: "ATT-A1-R001",
        learner_id: "learner_a1",
        uc_type: "uc04",
        skill: "reading",
        item_id: "R001",
        question_type: "full_test",
        status: "scored",
        score_source: "ai_estimated",
        overall_band: 6.5,
        submitted_at: "2026-12-08T03:00:00Z",
      },
    ]);

    render(<TeacherPage activeAccount={TEACHER} />);

    // Class Weekly Report assertions
    const classSection = await screen.findByTestId("class-report-section");
    expect(within(classSection).getByText("2 / 3")).toBeInTheDocument();
    expect(within(classSection).getByText("6.25")).toBeInTheDocument();
    expect(within(classSection).getByText("[writing] Subject-verb agreement errors")).toBeInTheDocument();

    // Drill-down into learner_a1
    fireEvent.click(screen.getByTestId("inspect-learner-learner_a1"));
    await waitFor(() => {
      expect(weeklySpy).toHaveBeenCalledWith(
        expect.objectContaining({ learner_id: "learner_a1" }),
        expect.any(String),
      );
      expect(listAttSpy).toHaveBeenCalledWith({ learner_id: "learner_a1" });
    });
    const drilldown = await screen.findByTestId("learner-drilldown-panel");
    expect(within(drilldown).getByText(/ATT-A1-R001 · R001/)).toBeInTheDocument();

    // 5 System Observability Metrics assertions
    const metricsSection = screen.getByTestId("system-metrics-section");
    expect(within(metricsSection).getByTestId("metric-tool-failure-rate")).toHaveTextContent("2.50%");
    expect(within(metricsSection).getByTestId("metric-avg-iterations")).toHaveTextContent("2.35");
    expect(within(metricsSection).getByTestId("metric-anomalous-rate")).toHaveTextContent("5.00%");
    expect(within(metricsSection).getByTestId("metric-row-uc07")).toHaveTextContent("31,200");
    expect(within(metricsSection).getByTestId("metric-row-uc07")).toHaveTextContent("2510.0 ms");
  });
});
