import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  DISCLAIMER_AI,
  DemoAccount,
  PlacementSessionDTO,
  api,
} from "./api";
import { clearStorage } from "./components";
import { PlacementPage } from "./PlacementPage";

const LEARNER_ACCOUNT: DemoAccount = {
  user_id: "learner_a1",
  display_name: "Học viên A1",
  role: "learner",
  class_id: "CLASS-A",
  allowed_class_ids: ["CLASS-A"],
  last_login_at: "2026-12-10T08:00:00Z",
};

const TEACHER_ACCOUNT: DemoAccount = {
  user_id: "teacher_ha",
  display_name: "Cô Hà",
  role: "teacher",
  class_id: null,
  allowed_class_ids: ["CLASS-A"],
  last_login_at: "2026-12-10T08:00:00Z",
};

const READING_SESSION: PlacementSessionDTO = {
  session_id: "PLC-TEST-001",
  status: "in_progress",
  current_phase: "reading",
  speaking_state: null,
  result: null,
  current_item: {
    item_id: "PLC-R-LOW-01",
    bank_partition: "placement",
    skill: "reading",
    question_type: "placement_cluster",
    topic: "community_toy_library",
    target_band: 4.5,
    difficulty: "low",
    recommended_minutes: null,
    content: {
      title: "The Bellford Toy Library",
      passages: [
        {
          passage_number: 1,
          title: "The Bellford Toy Library",
          paragraphs: [
            {
              id: "A",
              label: "A",
              text: "On Saturday mornings, families borrow wooden puzzles from the public library.",
            },
          ],
          question_groups: [
            {
              group_id: "G1",
              question_type: "true_false_not_given",
              instruction: "Write TRUE, FALSE or NOT GIVEN.",
              questions: [
                {
                  question_number: 1,
                  question_type: "true_false_not_given",
                  prompt: "Families can borrow puzzles on Saturdays.",
                  options: null,
                  word_limit: null,
                },
              ],
            },
            {
              group_id: "G2",
              question_type: "sentence_completion",
              instruction: "Complete the sentence. Use ONE WORD ONLY.",
              word_limit: 1,
              questions: [
                {
                  question_number: 2,
                  question_type: "sentence_completion",
                  prompt: "Volunteers check every {{2}} before shelving.",
                  options: null,
                  word_limit: 1,
                },
              ],
            },
          ],
        },
      ],
    },
  },
};

const LISTENING_SESSION: PlacementSessionDTO = {
  session_id: "PLC-TEST-001",
  status: "in_progress",
  current_phase: "listening",
  speaking_state: null,
  result: null,
  current_item: {
    item_id: "PLC-L-MID-01",
    bank_partition: "placement",
    skill: "listening",
    question_type: "placement_cluster",
    topic: "garden_orientation",
    target_band: 5.5,
    difficulty: "mid",
    recommended_minutes: null,
    content: {
      title: "Volunteer Orientation",
      parts: [
        {
          part_number: 1,
          title: "Volunteer Orientation",
          audio_path: "placement/listening/audio/PLC-L-MID-01.wav",
          question_groups: [
            {
              group_id: "G1",
              question_type: "multiple_choice",
              instruction: "Choose the correct letter, A, B or C.",
              questions: [
                {
                  question_number: 1,
                  question_type: "multiple_choice",
                  prompt: "What is the main autumn priority?",
                  options: [
                    { key: "A", text: "building a shelter" },
                    { key: "B", text: "restoring wildflower soil" },
                  ],
                  word_limit: null,
                },
              ],
            },
          ],
        },
      ],
    },
  },
};

const WRITING_SESSION: PlacementSessionDTO = {
  session_id: "PLC-TEST-001",
  status: "in_progress",
  current_phase: "writing",
  speaking_state: null,
  result: null,
  current_item: {
    item_id: "PLC-W-01",
    bank_partition: "placement",
    skill: "writing",
    question_type: "opinion",
    topic: "university_online_courses",
    target_band: 6.0,
    difficulty: "mid",
    recommended_minutes: null,
    content: {
      prompt: "Universities should offer most courses online. To what extent do you agree or disagree?",
    },
  },
};

const SPEAKING_SESSION_CAN_FINISH: PlacementSessionDTO = {
  session_id: "PLC-TEST-001",
  status: "in_progress",
  current_phase: "speaking",
  current_item: null,
  result: null,
  speaking_state: {
    item_id: "PLC-S-01",
    total_questions: 6,
    current_question_index: 4,
    current_question: "How do you usually spend your evenings after a busy day?",
    valid_answers_count: 4,
    skipped_questions_count: 0,
    invalid_attempts_for_current_question: 0,
    can_finish_early: true,
    warning_vi: null,
    answers: [
      { question_index: 0, question: "Do you work or study?", answer: "I am a university student." },
    ],
  },
};

const COMPLETED_SESSION: PlacementSessionDTO = {
  session_id: "PLC-TEST-001",
  status: "completed",
  current_phase: "completed",
  current_item: null,
  speaking_state: null,
  result: {
    session_id: "PLC-TEST-001",
    overall_estimate: 6.0,
    items_answered: 20,
    path: ["reading:mid", "reading:high", "listening:mid", "listening:mid"],
    recommended_focus: ["writing", "speaking"],
    disclaimer: DISCLAIMER_AI,
    skills: [
      {
        skill: "listening",
        assessed: true,
        band_estimate: 6.0,
        band_range: [5.5, 6.5],
        confidence: "high",
        evidence: "Completed 2 adaptive listening clusters.",
      },
      {
        skill: "reading",
        assessed: true,
        band_estimate: 6.5,
        band_range: [5.5, 7.5],
        confidence: "medium",
        evidence: "Completed 2 adaptive reading clusters.",
      },
      {
        skill: "writing",
        assessed: true,
        band_estimate: 5.5,
        band_range: [4.5, 6.5],
        confidence: "medium",
        evidence: "Diagnostic Writing Task 2 (128 words).",
      },
      {
        skill: "speaking",
        assessed: true,
        band_estimate: 5.5,
        band_range: [4.5, 6.5],
        confidence: "medium",
        evidence: "Diagnostic Speaking Part 1 (4/6 questions).",
      },
    ],
  },
};

afterEach(() => {
  cleanup();
  clearStorage();
  vi.restoreAllMocks();
});

describe("PlacementPage (T19a - UC-01)", () => {
  it("guards teacher accounts from starting learner-only placement sessions", async () => {
    const getActiveSpy = vi.spyOn(api, "getActivePlacement").mockResolvedValue(null);

    render(<PlacementPage activeAccount={TEACHER_ACCOUNT} />);

    expect(await screen.findByText(/chỉ dành cho tài khoản Học viên/i)).toBeInTheDocument();
    expect(getActiveSpy).not.toHaveBeenCalled();
  });

  it("recovers an active session with count-up timer, submits Reading via ConfirmModal, and hides Listening transcript", async () => {
    vi.spyOn(api, "getActivePlacement").mockResolvedValue(READING_SESSION);
    const submitSpy = vi.spyOn(api, "submitPlacementStep").mockResolvedValue(LISTENING_SESSION);
    const skipSpy = vi.spyOn(api, "skipPlacementSkill").mockResolvedValue(WRITING_SESSION);

    render(<PlacementPage activeAccount={LEARNER_ACCOUNT} />);

    expect(await screen.findByText("The Bellford Toy Library")).toBeInTheDocument();
    expect(screen.getByTestId("timer-bar")).toBeInTheDocument();

    // Select TRUE for Q1 and type completion answer for Q2
    fireEvent.click(screen.getByRole("radio", { name: "TRUE" }));
    fireEvent.change(screen.getByLabelText(/Câu 2/i), { target: { value: "box" } });

    // Submit opens ConfirmModal first (does not call API before confirm)
    fireEvent.click(screen.getByRole("button", { name: /Nộp cụm câu hỏi/i }));
    const dialog = screen.getByRole("dialog");
    expect(submitSpy).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole("button", { name: /Xác nhận nộp/i }));

    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledWith(
        "PLC-TEST-001",
        {
          confirmed: true,
          answers: { "1": "TRUE", "2": "box" },
        },
        expect.any(String),
      );
    });

    // Now on Listening phase: AudioPlayer renders without transcript
    expect(await screen.findByTestId("audio-player")).toBeInTheDocument();
    expect(screen.queryByTestId("listening-transcript")).toBeNull();

    // Skip Listening via ConfirmModal -> advances to Writing
    fireEvent.click(screen.getByRole("button", { name: /Bỏ qua kỹ năng/i }));
    const skipDialog = screen.getByRole("dialog");
    fireEvent.click(within(skipDialog).getByRole("button", { name: /Xác nhận bỏ qua/i }));

    await waitFor(() => {
      expect(skipSpy).toHaveBeenCalledWith("PLC-TEST-001", expect.any(String));
    });
    expect(await screen.findByText(/Universities should offer most courses online/i)).toBeInTheDocument();
  });

  it("counts Writing words live, supports early Speaking finish via ConfirmModal, and displays PlacementResult with disclaimer", async () => {
    vi.spyOn(api, "getActivePlacement").mockResolvedValue(WRITING_SESSION);
    const submitSpy = vi
      .spyOn(api, "submitPlacementStep")
      .mockResolvedValueOnce(SPEAKING_SESSION_CAN_FINISH)
      .mockResolvedValueOnce(COMPLETED_SESSION);
    const onNavigateTab = vi.fn();

    render(<PlacementPage activeAccount={LEARNER_ACCOUNT} onNavigateTab={onNavigateTab} />);

    const textarea = await screen.findByLabelText(/Bài viết kiểm tra đầu vào/i);
    fireEvent.change(textarea, {
      target: { value: "Online courses expand university access for working adults across rural regions." },
    });
    expect(screen.getByTestId("placement-word-count")).toHaveTextContent("11 từ");

    // Confirm Writing submission -> moves to Speaking with can_finish_early=true
    fireEvent.click(screen.getByRole("button", { name: /Nộp bài Writing/i }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /Xác nhận nộp/i }));

    expect(
      await screen.findByText("How do you usually spend your evenings after a busy day?"),
    ).toBeInTheDocument();

    // Finish Speaking early via ConfirmModal -> Completed PlacementResult
    fireEvent.click(screen.getByRole("button", { name: /Chốt nộp sớm Speaking/i }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /Xác nhận chốt điểm/i }));

    await waitFor(() => {
      expect(submitSpy).toHaveBeenLastCalledWith(
        "PLC-TEST-001",
        { confirmed: true, finish_speaking: true },
        expect.any(String),
      );
    });

    // Verify PlacementResult summary, recommended_focus, and AI disclaimer
    expect(await screen.findByTestId("score-badge")).toHaveTextContent("Band 6.0");
    expect(screen.getByTestId("score-badge")).toHaveTextContent(DISCLAIMER_AI);
    expect(screen.getByTestId("recommended-focus-list")).toHaveTextContent("Writing");
    expect(screen.getByTestId("recommended-focus-list")).toHaveTextContent("Speaking");

    fireEvent.click(screen.getByRole("button", { name: /Xem Kế hoạch & Tiến độ/i }));
    expect(onNavigateTab).toHaveBeenCalledWith("plan");
  });

  it("cancels and restarts an active placement session through ConfirmModal", async () => {
    vi.spyOn(api, "getActivePlacement").mockResolvedValue(READING_SESSION);
    const cancelSpy = vi.spyOn(api, "cancelPlacementSession").mockResolvedValue({
      ...READING_SESSION,
      status: "cancelled",
      current_phase: "cancelled",
      current_item: null,
    });
    const startSpy = vi.spyOn(api, "startPlacement").mockResolvedValue(READING_SESSION);

    render(<PlacementPage activeAccount={LEARNER_ACCOUNT} />);
    await screen.findByText("The Bellford Toy Library");

    fireEvent.click(screen.getByRole("button", { name: /Hủy & Làm lại/i }));
    const dialog = screen.getByRole("dialog");
    expect(cancelSpy).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole("button", { name: /Hủy & Làm lại mới/i }));

    await waitFor(() => {
      expect(cancelSpy).toHaveBeenCalledWith("PLC-TEST-001", expect.any(String));
      expect(startSpy).toHaveBeenCalledWith(expect.any(String));
    });
  });

  it("keeps the count-up timer ticking across keystrokes and preserves cancelled state if restart fails", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.spyOn(api, "getActivePlacement").mockResolvedValue(WRITING_SESSION);
      vi.spyOn(api, "cancelPlacementSession").mockResolvedValue({
        ...WRITING_SESSION,
        status: "cancelled",
        current_phase: "cancelled",
        current_item: null,
      });
      vi.spyOn(api, "startPlacement").mockRejectedValue(
        new ApiError(500, "CONFLICT", "Khởi tạo phiên mới thất bại."),
      );

      render(<PlacementPage activeAccount={LEARNER_ACCOUNT} />);
      const textarea = await screen.findByLabelText(/Bài viết kiểm tra đầu vào/i);

      // Type every 400ms across 1.2s — a non-memoized onTick would reset setInterval and stay at 00:00
      act(() => {
        vi.advanceTimersByTime(400);
      });
      fireEvent.change(textarea, { target: { value: "Online" } });
      act(() => {
        vi.advanceTimersByTime(400);
      });
      fireEvent.change(textarea, { target: { value: "Online courses" } });
      act(() => {
        vi.advanceTimersByTime(400);
      });
      expect(screen.getByTestId("timer-clock")).toHaveTextContent("00:01");

      // Cancel succeeds, restart fails -> UI transitions to cancelled landing screen with error alert
      fireEvent.click(screen.getByRole("button", { name: /Hủy & Làm lại/i }));
      fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /Hủy & Làm lại mới/i }));

      expect(await screen.findByText(/Khởi tạo phiên mới thất bại/i)).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Bắt đầu kiểm tra đầu vào/i })).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("persists unsent answers, elapsed timer, and completed PlacementResult across F5 reloads", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const getActiveSpy = vi.spyOn(api, "getActivePlacement").mockResolvedValue(READING_SESSION);

      const first = render(<PlacementPage activeAccount={LEARNER_ACCOUNT} />);
      expect(await screen.findByText("The Bellford Toy Library")).toBeInTheDocument();

      fireEvent.click(screen.getByRole("radio", { name: "TRUE" }));
      fireEvent.change(screen.getByLabelText(/Câu 2/i), { target: { value: "puzzle" } });
      act(() => {
        vi.advanceTimersByTime(3000);
      });
      expect(screen.getByTestId("timer-clock")).toHaveTextContent("00:03");

      // Simulate F5 while still in the middle of the Reading cluster
      first.unmount();

      const second = render(<PlacementPage activeAccount={LEARNER_ACCOUNT} />);
      expect(await screen.findByText("The Bellford Toy Library")).toBeInTheDocument();
      expect(screen.getByRole("radio", { name: "TRUE" })).toBeChecked();
      expect(screen.getByLabelText(/Câu 2/i)).toHaveValue("puzzle");
      expect(screen.getByTestId("timer-clock")).toHaveTextContent("00:03");

      // Finish placement -> result is cached so F5 on the result screen still shows it
      vi.spyOn(api, "submitPlacementStep").mockResolvedValueOnce(COMPLETED_SESSION);
      fireEvent.click(screen.getByRole("button", { name: /Nộp cụm câu hỏi/i }));
      fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /Xác nhận nộp/i }));
      expect(await screen.findByTestId("score-badge")).toHaveTextContent("Band 6.0");

      second.unmount();
      getActiveSpy.mockResolvedValueOnce(null);

      render(<PlacementPage activeAccount={LEARNER_ACCOUNT} />);
      expect(await screen.findByTestId("score-badge")).toHaveTextContent("Band 6.0");
    } finally {
      vi.useRealTimers();
    }
  });
});
