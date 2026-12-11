import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  DISCLAIMER_AI,
  DISCLAIMER_TEACHER,
  DemoAccount,
  apiFetch,
  setCurrentDemoUser,
} from "./api";
import {
  AgentProgressStepper,
  AssistantPanel,
  AudioPlayer,
  ConfirmModal,
  DataTableViewer,
  EssaySpanHighlighter,
  PageErrorBoundary,
  ScoreBadge,
  TimerBar,
  TopBar,
  renderGapText,
} from "./components";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  setCurrentDemoUser(null);
});

describe("ScoreBadge", () => {
  it("hides 100% of Band numbers and arbitration_metrics when pending_review", () => {
    render(
      <ScoreBadge
        status="pending_review"
        band={7.5}
        scoreSource="ai_estimated"
        arbitrationMetrics={{
          overall_delta: 1.5,
          max_criterion_delta: 2.0,
          moderator_invoked: true,
        }}
      />,
    );

    const badge = screen.getByTestId("score-badge-pending");
    expect(badge).toHaveTextContent("Đang chờ giáo viên thẩm định điểm");
    expect(badge).not.toHaveTextContent("7.5");
    expect(badge).not.toHaveTextContent("Band");
    expect(badge).not.toHaveTextContent("1.50");
    expect(badge).not.toHaveTextContent("2.00");
    expect(screen.queryByTestId("arbitration-metrics")).toBeNull();
  });

  it("displays AI disclaimer and arbitration metrics when scored by AI", () => {
    render(
      <ScoreBadge
        status="scored"
        band={6.5}
        scoreSource="ai_estimated"
        arbitrationMetrics={{
          overall_delta: 0.5,
          max_criterion_delta: 0.5,
          moderator_invoked: false,
        }}
      />,
    );

    const badge = screen.getByTestId("score-badge");
    expect(badge).toHaveTextContent("Band 6.5");
    expect(badge).toHaveTextContent(DISCLAIMER_AI);
    expect(screen.getByTestId("arbitration-metrics")).toHaveTextContent("Chênh lệch tổng: 0.50");
  });

  it("displays teacher disclaimer when scoreSource is teacher_verified", () => {
    render(<ScoreBadge status="scored" band={7.0} scoreSource="teacher_verified" />);

    const badge = screen.getByTestId("score-badge");
    expect(badge).toHaveTextContent("Band 7.0");
    expect(badge).toHaveTextContent(DISCLAIMER_TEACHER);
  });
});

describe("EssaySpanHighlighter", () => {
  it("highlights exact Unicode code-point spans after astral emoji and smart quotes", () => {
    const essay = "Note 😊: “Roman concrete” lasts 2,000 years.";
    render(
      <EssaySpanHighlighter
        essayText={essay}
        spans={[{ start_char: 9, end_char: 23, label: "Lexical Resource" }]}
      />,
    );

    const mark = screen.getByText("Roman concrete");
    expect(mark.tagName).toBe("MARK");
    expect(mark).toHaveAttribute("data-start-char", "9");
    expect(mark).toHaveAttribute("data-end-char", "23");
  });
});

describe("TimerBar", () => {
  it("counts down and passes elapsedSeconds to onPause without auto-submitting", () => {
    vi.useFakeTimers();
    const onPause = vi.fn();

    render(<TimerBar recommendedMinutes={1} initialElapsedSeconds={58} onPause={onPause} />);
    expect(screen.getByTestId("timer-clock")).toHaveTextContent("00:02");

    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(screen.getByTestId("timer-clock")).toHaveTextContent("00:00");
    expect(screen.getByTestId("timer-bar")).toHaveTextContent("Quá giờ tham khảo +00:02");

    fireEvent.click(screen.getByRole("button", { name: "Tạm dừng" }));
    expect(onPause).toHaveBeenCalledWith(62);
    expect(screen.getByRole("button", { name: "Tiếp tục" })).toBeInTheDocument();
  });

  it("keeps ticking while the parent re-renders with a new inline onTick (typing)", () => {
    vi.useFakeTimers();
    const ticks: number[] = [];
    const renderWith = () => (
      <TimerBar countUp initialElapsedSeconds={0} onTick={(sec) => ticks.push(sec)} />
    );
    const { rerender } = render(renderWith());
    // Simulate a keystroke every 400ms for 5s: each re-render passes a brand-new onTick arrow.
    for (let i = 0; i < 12; i += 1) {
      act(() => {
        vi.advanceTimersByTime(400);
      });
      rerender(renderWith());
    }
    expect(screen.getByTestId("timer-clock")).toHaveTextContent("00:04");
    expect(ticks).toEqual([1, 2, 3, 4]);
    vi.useRealTimers();
  });
});

describe("ConfirmModal", () => {
  it("requires explicit user confirmation", () => {
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    render(
      <ConfirmModal
        open={true}
        title="Xác nhận nộp bài"
        description="Sau khi nộp bài bạn không thể chỉnh sửa."
        confirmLabel="Nộp bài"
        onConfirm={onConfirm}
        onCancel={onCancel}
      />,
    );

    expect(onConfirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Nộp bài" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });
});

describe("AudioPlayer & DataTableViewer", () => {
  it("hides Listening transcript before submit and reveals after submit", () => {
    const secretScript = "Speaker 1: The answer is 28 Cedar Street.";
    const { rerender } = render(
      <AudioPlayer
        audioPath="practice/listening/parts/audio/LP-001.wav"
        transcript={secretScript}
        showTranscript={false}
      />,
    );

    expect(screen.queryByTestId("listening-transcript")).toBeNull();
    expect(screen.getByTestId("audio-player")).not.toHaveTextContent("28 Cedar Street");

    rerender(
      <AudioPlayer
        audioPath="practice/listening/parts/audio/LP-001.wav"
        transcript={secretScript}
        showTranscript={true}
      />,
    );
    expect(screen.getByTestId("listening-transcript")).toHaveTextContent("28 Cedar Street");
  });

  it("renders CSV table cleanly even when chartImage is null", () => {
    render(
      <DataTableViewer
        chartImage={null}
        tables={[
          {
            label: "Bike journeys",
            headers: ["Year", "An Loc"],
            rows: [
              ["2016", "12"],
              ["2024", "60"],
            ],
          },
        ]}
      />,
    );

    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.getByText("An Loc")).toBeInTheDocument();
    expect(screen.getByText("60")).toBeInTheDocument();
  });
});

describe("AssistantPanel account switch", () => {
  it("drops a reply that arrives after the demo account changed", async () => {
    const a1: DemoAccount = {
      user_id: "learner_a1", display_name: "A1", role: "learner", class_id: "CLASS-A",
      allowed_class_ids: ["CLASS-A"], last_login_at: null,
    };
    const b1: DemoAccount = { ...a1, user_id: "learner_b1", display_name: "B1", class_id: "CLASS-B" };
    let resolveReply: (v: { reply: string; run_id: string; tools_used: string[] }) => void = () => {};
    const sendMessage = vi.fn().mockReturnValue(
      new Promise((resolve) => {
        resolveReply = resolve;
      }),
    );
    const { rerender } = render(
      <AssistantPanel open={true} onClose={vi.fn()} activeAccount={a1} sendMessage={sendMessage} />,
    );
    fireEvent.change(screen.getByPlaceholderText(/Nhập câu hỏi/i), { target: { value: "Điểm của tôi?" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi" }));

    rerender(<AssistantPanel open={true} onClose={vi.fn()} activeAccount={b1} sendMessage={sendMessage} />);
    await act(async () => {
      resolveReply({ reply: "Band Writing của A1 là 6.5", run_id: "r1", tools_used: [] });
      await Promise.resolve();
    });
    expect(screen.getByTestId("assistant-panel")).not.toHaveTextContent("Band Writing của A1");
    expect(screen.getByRole("button", { name: "Gửi" })).toBeInTheDocument();
  });
});

describe("AgentProgressStepper, TopBar, AssistantPanel & apiFetch", () => {
  it("polls /api/runs/{id} every 800ms until completed", async () => {
    vi.useFakeTimers();
    const fetchRunStatus = vi
      .fn()
      .mockResolvedValueOnce({
        run_id: "run-1",
        uc_type: "uc07",
        status: "running",
        steps: [{ step: "examiner_a", status: "completed", latency_ms: 120, error_detail: null }],
        termination_reason: null,
      })
      .mockResolvedValueOnce({
        run_id: "run-1",
        uc_type: "uc07",
        status: "completed",
        steps: [
          { step: "examiner_a", status: "completed", latency_ms: 120, error_detail: null },
          { step: "moderator", status: "completed", latency_ms: 210, error_detail: null },
        ],
        termination_reason: "completed",
      });
    const onComplete = vi.fn();

    render(
      <AgentProgressStepper
        runId="run-1"
        pollIntervalMs={800}
        fetchRunStatus={fetchRunStatus}
        onComplete={onComplete}
      />,
    );

    await act(async () => {
      await Promise.resolve();
    });
    expect(fetchRunStatus).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("agent-progress-stepper")).toHaveTextContent("examiner_a");

    await act(async () => {
      vi.advanceTimersByTime(800);
      await Promise.resolve();
    });
    expect(fetchRunStatus).toHaveBeenCalledTimes(2);
    expect(onComplete).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("agent-progress-stepper")).toHaveTextContent("moderator");
  });

  it("renders TopBar pending badge for teacher and surfaces RBAC error in AssistantPanel", async () => {
    const teacher: DemoAccount = {
      user_id: "teacher_a",
      display_name: "Cô Lan",
      role: "teacher",
      class_id: null,
      allowed_class_ids: ["class_a"],
      last_login_at: null,
    };
    const onSelectTab = vi.fn();
    render(
      <TopBar
        accounts={[teacher]}
        activeAccount={teacher}
        onSelectAccount={vi.fn()}
        activeTab="teacher"
        onSelectTab={onSelectTab}
        pendingReviewCount={3}
      />,
    );
    expect(screen.getByTestId("teacher-pending-badge")).toHaveTextContent("3");

    const sendMessage = vi
      .fn()
      .mockRejectedValueOnce(new ApiError(403, "ACCESS_DENIED", "Không có quyền truy cập lớp khác."));
    render(
      <AssistantPanel
        open={true}
        onClose={vi.fn()}
        activeAccount={teacher}
        sendMessage={sendMessage}
      />,
    );

    fireEvent.change(screen.getByPlaceholderText(/Nhập câu hỏi/i), {
      target: { value: "Xem điểm lớp B" },
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
      await Promise.resolve();
    });
    expect(screen.getByTestId("assistant-panel")).toHaveTextContent(
      "Không có quyền truy cập lớp khác. (ACCESS_DENIED)",
    );
  });

  it("attaches X-Demo-User and X-Run-Id headers and maps Contract A errors", async () => {
    setCurrentDemoUser("learner_a1");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error_code: "SCORING_FAILED",
          message_vi: "Chấm bài thất bại.",
          details: { attempt_id: "ATT-999" },
        }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    );

    let caught: unknown = null;
    try {
      await apiFetch("/api/attempts/submit", { method: "POST", body: {}, runId: "run-abc" });
    } catch (err) {
      caught = err;
    }

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/attempts/submit",
      expect.objectContaining({
        headers: expect.objectContaining({
          "X-Demo-User": "learner_a1",
          "X-Run-Id": "run-abc",
        }),
      }),
    );
    expect(caught).toBeInstanceOf(ApiError);
    const apiErr = caught as ApiError;
    expect(apiErr.status).toBe(422);
    expect(apiErr.error_code).toBe("SCORING_FAILED");
    expect(apiErr.details.attempt_id).toBe("ATT-999");
  });
});

describe("page helpers", () => {
  it("PageErrorBoundary shows a Vietnamese fallback instead of a blank screen", () => {
    const Boom = (): JSX.Element => {
      throw new Error("boom");
    };
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    render(
      <PageErrorBoundary resetKey="a">
        <Boom />
      </PageErrorBoundary>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Trang này gặp lỗi hiển thị.");
    spy.mockRestore();
  });

  it("renderGapText turns {{n}} markers into numbered blanks", () => {
    render(<p>{renderGapText("Crystals called {{3}} and {{ 4 }} formed.")}</p>);
    expect(screen.getAllByTestId("gap-marker").map((el) => el.textContent)).toEqual(["(3)", "(4)"]);
    expect(document.body.textContent).not.toContain("{{");
  });
});
