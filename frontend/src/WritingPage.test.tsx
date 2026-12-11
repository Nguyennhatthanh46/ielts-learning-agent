import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  AttemptDetail,
  AttemptSummary,
  BankItemDetail,
  BankItemSummary,
  DISCLAIMER_AI,
  DemoAccount,
  api,
} from "./api";
import { WritingPage } from "./WritingPage";

const LEARNER: DemoAccount = {
  user_id: "learner_a1",
  display_name: "Nguyễn An",
  role: "learner",
  class_id: "CLASS-A",
  allowed_class_ids: ["CLASS-A"],
  last_login_at: null,
};

const TASK1_SUMMARY: BankItemSummary = {
  item_id: "WT1-001",
  bank_partition: "practice",
  skill: "writing",
  question_type: "line_graph",
  topic: "bike_sharing_use",
  target_band: 6.0,
  difficulty: "mid",
  recommended_minutes: 20,
};

const TASK1_DETAIL: BankItemDetail = {
  ...TASK1_SUMMARY,
  content: {
    title: "Monthly bike-sharing journeys",
    prompt: "The line graph shows average bike-sharing journeys in three cities.",
    min_words: 150,
    assets: {
      chart_image: "practice/writing_task_1/WT1-001/chart.png",
      data_tables: [
        {
          label: "Bike journeys",
          headers: ["Year", "An Loc", "Cam Ha"],
          rows: [
            ["2016", "12", "8"],
            ["2024", "60", "65"],
          ],
        },
      ],
    },
  },
};

beforeEach(() => {
  vi.spyOn(api, "listBankItems").mockResolvedValue([TASK1_SUMMARY]);
  vi.spyOn(api, "getBankItem").mockResolvedValue(TASK1_DETAIL);
  vi.spyOn(api, "listAttempts").mockResolvedValue([]);
  vi.spyOn(api, "getRunStatus").mockResolvedValue({
    run_id: "run-test",
    uc_type: "uc02",
    status: "completed",
    steps: [],
    termination_reason: "completed",
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("WritingPage (T19c - UC-02 & UC-07)", () => {
  it("renders Task 1 CSV + chart.png, counts words via textParity, and saves draft", async () => {
    const saveDraftSpy = vi.spyOn(api, "saveAttemptDraft").mockResolvedValue({
      attempt_id: "ATT-DRAFT-1",
      status: "draft",
      elapsed_seconds: 0,
    });

    render(<WritingPage activeAccount={LEARNER} />);

    await waitFor(() => {
      expect(screen.getByTestId("data-table-viewer")).toBeInTheDocument();
    });
    expect(screen.getByText("An Loc")).toBeInTheDocument();
    expect(screen.getByRole("img")).toHaveAttribute(
      "src",
      "/api/media/chart/practice/writing_task_1/WT1-001/chart.png",
    );

    const textarea = screen.getByLabelText(/Bài viết của bạn/i);
    fireEvent.change(textarea, {
      target: { value: "“Hot mixing” — well-known — raised 30% 😊" },
    });
    // Parity check: 5 words ("“Hot", "mixing”", "well-known", "raised", "30%")
    expect(screen.getByTestId("live-word-count")).toHaveTextContent("5 / 150 từ");

    fireEvent.click(screen.getByRole("button", { name: "Lưu nháp" }));
    await waitFor(() => {
      expect(saveDraftSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          item_id: "WT1-001",
          essay_text: "“Hot mixing” — well-known — raised 30% 😊",
        }),
      );
    });
  });

  it("submits UC-02 standard grading and highlights exact Unicode spans", async () => {
    const essay = "Note 😊: “Roman concrete” lasts 2,000 years.";
    const scoredDetail: AttemptDetail = {
      attempt_id: "ATT-W-100",
      learner_id: "learner_a1",
      uc_type: "uc02",
      skill: "writing",
      item_id: "WT1-001",
      question_type: "line_graph",
      status: "scored",
      score_source: "ai_estimated",
      overall_band: 6.5,
      submitted_at: "2026-12-10T10:00:00Z",
      submission: { essay_text: essay, word_count: 6 },
      assessment: {
        attempt_id: "ATT-W-100",
        item_id: "WT1-001",
        task_type: "task1",
        word_count: 6,
        overall_band: 6.5,
        disclaimer: DISCLAIMER_AI,
        flags: ["under_length"],
        criteria: [
          {
            criterion: "Lexical Resource",
            band: 6.5,
            evidence: [{ quote: "Roman concrete", start_char: 9, end_char: 23 }],
            descriptor_refs: ["writing_task1:LR:B6"],
            comment: "Từ vựng phù hợp chủ đề.",
          },
        ],
        corrections: [
          {
            original: "lasts",
            suggestion: "has endured for",
            reason: "Tự nhiên hơn trong văn phong học thuật.",
            category: "lexis",
          },
        ],
      },
      flags: ["under_length"],
      pending_reasons: [],
      escalation_payload: null,
      review_decision: null,
      review_reason: null,
      reviewed_by: null,
      reviewed_at: null,
      elapsed_seconds: 12,
      scored_at: "2026-12-10T10:00:05Z",
    };

    const submitSpy = vi.spyOn(api, "submitAttempt").mockResolvedValue(scoredDetail);
    render(<WritingPage activeAccount={LEARNER} />);

    await waitFor(() => expect(screen.getByLabelText(/Bài viết của bạn/i)).toBeEnabled());
    fireEvent.change(screen.getByLabelText(/Bài viết của bạn/i), { target: { value: essay } });
    fireEvent.click(screen.getByRole("button", { name: /Nộp bài \(Chấm tiêu chuẩn\)/i }));
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận nộp bài" }));

    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          item_id: "WT1-001",
          confirmed: true,
          grading_mode: "standard",
          essay_text: essay,
        }),
        expect.any(String),
      );
    });

    await waitFor(() => {
      expect(screen.getByTestId("score-badge")).toHaveTextContent("Band 6.5");
    });
    const mark = screen.getByText("Roman concrete");
    expect(mark.tagName).toBe("MARK");
    expect(mark).toHaveAttribute("data-start-char", "9");
    expect(mark).toHaveAttribute("data-end-char", "23");
  });

  it("renders UC-07 council comparison when scored and hides all bands when pending_review", async () => {
    const scoredCouncil: AttemptDetail = {
      attempt_id: "ATT-C-200",
      learner_id: "learner_a1",
      uc_type: "uc07",
      skill: "writing",
      item_id: "WT1-001",
      question_type: "line_graph",
      status: "scored",
      score_source: "ai_estimated",
      overall_band: 7.0,
      submitted_at: "2026-12-10T10:05:00Z",
      submission: { essay_text: "Bike usage rose sharply across three cities.", word_count: 7 },
      assessment: {
        attempt_id: "ATT-C-200",
        item_id: "WT1-001",
        resolution_status: "moderated",
        arbitration_metrics: {
          overall_delta: 1.0,
          max_criterion_delta: 1.5,
          moderator_invoked: true,
        },
        examiner_a: {
          overall_band: 6.5,
          criteria: [
            {
              criterion: "Task Achievement",
              band: 6.5,
              evidence: [{ quote: "rose sharply", start_char: 11, end_char: 23 }],
              descriptor_refs: ["writing_task1:TA:B6"],
              comment: "A comment",
            },
          ],
          corrections: [],
        },
        examiner_b: {
          overall_band: 7.5,
          criteria: [
            {
              criterion: "Task Achievement",
              band: 7.5,
              evidence: [{ quote: "three cities", start_char: 31, end_char: 43 }],
              descriptor_refs: ["writing_task1:TA:B7"],
              comment: "B comment",
            },
          ],
          corrections: [],
        },
        final_criteria: [{ criterion: "Task Achievement", band: 7.0 }],
        final_band: 7.0,
        moderator_decision: {
          cited_examiner: "both",
          cited_quotes: ["rose sharply"],
          rationale: "Tổng hợp bằng chứng từ hai giám khảo.",
        },
        disclaimer: DISCLAIMER_AI,
      },
      flags: [],
      pending_reasons: [],
      escalation_payload: null,
      review_decision: null,
      review_reason: null,
      reviewed_by: null,
      reviewed_at: null,
      elapsed_seconds: 25,
      scored_at: "2026-12-10T10:05:10Z",
    };

    const pendingCouncil: AttemptDetail = {
      ...scoredCouncil,
      attempt_id: "ATT-C-201",
      status: "pending_review",
      score_source: null,
      overall_band: null,
      pending_reasons: ["escalated_to_teacher"],
      assessment: {
        ...scoredCouncil.assessment,
        resolution_status: "escalated_to_teacher",
      },
    };

    const submitSpy = vi
      .spyOn(api, "submitAttempt")
      .mockResolvedValueOnce(scoredCouncil)
      .mockResolvedValueOnce(pendingCouncil);

    render(<WritingPage activeAccount={LEARNER} />);
    await waitFor(() => expect(screen.getByLabelText(/Bài viết của bạn/i)).toBeEnabled());

    fireEvent.click(screen.getByRole("button", { name: /Chấm Hội đồng \(UC-07\)/i }));
    fireEvent.change(screen.getByLabelText(/Bài viết của bạn/i), {
      target: { value: "Bike usage rose sharply across three cities." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Nộp bài \(Chấm Hội đồng\)/i }));
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận nộp bài" }));

    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledWith(
        expect.objectContaining({ grading_mode: "council" }),
        expect.any(String),
      );
      expect(screen.getByTestId("council-comparison")).toHaveTextContent("Task Achievement");
    });
    expect(screen.getByTestId("council-comparison")).toHaveTextContent("6.5");
    expect(screen.getByTestId("council-comparison")).toHaveTextContent("7.5");
    expect(screen.getByTestId("council-comparison")).toHaveTextContent("7.0");
    expect(screen.getByTestId("arbitration-metrics")).toHaveTextContent("1.00");

    // Second submit returns pending_review: all Band scores and arbitration_metrics must be hidden.
    fireEvent.click(screen.getByRole("button", { name: /Nộp bài \(Chấm Hội đồng\)/i }));
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận nộp bài" }));

    await waitFor(() => {
      expect(screen.getByTestId("score-badge-pending")).toBeInTheDocument();
      expect(screen.getByTestId("council-pending-hidden-notice")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("arbitration-metrics")).toBeNull();
    expect(screen.getByTestId("council-comparison")).not.toHaveTextContent("6.5");
    expect(screen.getByTestId("council-comparison")).not.toHaveTextContent("7.5");
  });

  it("shows Thử chấm lại button on 422 SCORING_FAILED and invokes retryAttemptScoring", async () => {
    vi.spyOn(api, "submitAttempt").mockRejectedValueOnce(
      new ApiError(422, "SCORING_FAILED", "Chấm bài thất bại tạm thời.", {
        attempt_id: "ATT-FAIL-422",
      }),
    );

    const recovered: AttemptDetail = {
      attempt_id: "ATT-FAIL-422",
      learner_id: "learner_a1",
      uc_type: "uc02",
      skill: "writing",
      item_id: "WT1-001",
      question_type: "line_graph",
      status: "scored",
      score_source: "ai_estimated",
      overall_band: 6.0,
      submitted_at: "2026-12-10T10:10:00Z",
      submission: { essay_text: "A valid academic paragraph for retry.", word_count: 6 },
      assessment: {
        overall_band: 6.0,
        disclaimer: DISCLAIMER_AI,
        criteria: [],
        corrections: [],
      },
      flags: [],
      pending_reasons: [],
      escalation_payload: null,
      review_decision: null,
      review_reason: null,
      reviewed_by: null,
      reviewed_at: null,
      elapsed_seconds: 10,
      scored_at: "2026-12-10T10:10:20Z",
    };

    const retrySpy = vi.spyOn(api, "retryAttemptScoring").mockResolvedValueOnce(recovered);

    render(<WritingPage activeAccount={LEARNER} />);
    await waitFor(() => expect(screen.getByLabelText(/Bài viết của bạn/i)).toBeEnabled());

    fireEvent.change(screen.getByLabelText(/Bài viết của bạn/i), {
      target: { value: "A valid academic paragraph for retry." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Nộp bài/i }));
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận nộp bài" }));

    await waitFor(() => {
      expect(screen.getByTestId("writing-error-banner")).toHaveTextContent(
        "Chấm bài thất bại tạm thời.",
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Thử chấm lại" }));

    await waitFor(() => {
      expect(retrySpy).toHaveBeenCalledWith("ATT-FAIL-422", expect.any(String));
      expect(screen.getByTestId("score-badge")).toHaveTextContent("Band 6.0");
    });
  });

  it("refreshes history after a failed submit, shows Vietnamese status and locks the essay until the learner opts to edit", async () => {
    vi.spyOn(api, "submitAttempt").mockRejectedValueOnce(
      new ApiError(422, "SCORING_FAILED", "Dịch vụ AI tạm thời gián đoạn", { attempt_id: "ATT-FAIL" }),
    );
    const listSpy = vi
      .spyOn(api, "listAttempts")
      .mockResolvedValueOnce([])
      .mockResolvedValue([
        {
          attempt_id: "ATT-FAIL",
          learner_id: "learner_a1",
          uc_type: "uc02",
          skill: "writing",
          item_id: "WT1-001",
          question_type: "line_graph",
          status: "failed",
          score_source: "ai_estimated",
          overall_band: null,
          submitted_at: "2026-12-10T10:10:00",
          scored_at: null,
        } as unknown as AttemptSummary,
      ]);

    render(<WritingPage activeAccount={LEARNER} />);
    const textarea = () => screen.getByLabelText(/Bài viết của bạn/i);
    await waitFor(() => expect(textarea()).toBeEnabled());
    fireEvent.change(textarea(), { target: { value: "A valid academic paragraph for retry." } });
    fireEvent.click(screen.getByRole("button", { name: /Nộp bài/i }));
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận nộp bài" }));

    await waitFor(() => expect(screen.getByText("Chấm lỗi")).toBeInTheDocument());
    expect(listSpy.mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(textarea()).toHaveAttribute("readonly");

    fireEvent.click(screen.getByRole("button", { name: "Sửa bài và nộp lần mới" }));
    expect(textarea()).not.toHaveAttribute("readonly");
  });

  it("reopening a failed attempt from history shows retry and edit actions instead of a dead lock", async () => {
    vi.spyOn(api, "listAttempts").mockResolvedValue([
      {
        attempt_id: "ATT-OLD-FAIL",
        learner_id: "learner_a1",
        uc_type: "uc02",
        skill: "writing",
        item_id: "WT1-001",
        question_type: "line_graph",
        status: "failed",
        score_source: "ai_estimated",
        overall_band: null,
        submitted_at: "2026-12-09T09:00:00",
        scored_at: null,
      } as unknown as AttemptSummary,
    ]);
    vi.spyOn(api, "getAttemptDetail").mockResolvedValue({
      attempt_id: "ATT-OLD-FAIL",
      learner_id: "learner_a1",
      uc_type: "uc02",
      skill: "writing",
      item_id: "WT1-001",
      question_type: "line_graph",
      status: "failed",
      score_source: "ai_estimated",
      overall_band: null,
      submitted_at: "2026-12-09T09:00:00Z",
      submission: { essay_text: "Old essay that failed scoring.", word_count: 5 },
      assessment: null,
      flags: [],
      pending_reasons: [],
      escalation_payload: null,
      review_decision: null,
      review_reason: null,
      reviewed_by: null,
      reviewed_at: null,
      elapsed_seconds: 30,
      scored_at: null,
    } as AttemptDetail);

    render(<WritingPage activeAccount={LEARNER} />);
    const textarea = () => screen.getByLabelText(/Bài viết của bạn/i);
    await waitFor(() => expect(screen.getByRole("button", { name: "Xem" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Xem" }));

    await waitFor(() => expect(textarea()).toHaveAttribute("readonly"));
    expect(screen.getAllByRole("button", { name: "Thử chấm lại" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Sửa bài và nộp lần mới" }));
    expect(textarea()).not.toHaveAttribute("readonly");
  });
});
