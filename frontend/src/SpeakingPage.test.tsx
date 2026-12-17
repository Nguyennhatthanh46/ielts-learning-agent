import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DemoAccount, SpeakingSessionDTO, api } from "./api";
import { clearStorage } from "./components";
import { SpeakingPage } from "./SpeakingPage";

const TEACHER: DemoAccount = {
  user_id: "teacher_ha",
  display_name: "Cô Hà",
  role: "teacher",
  class_id: null,
  allowed_class_ids: ["CLASS-A"],
  last_login_at: null,
};

afterEach(() => {
  cleanup();
  clearStorage();
  delete (window as unknown as Record<string, unknown>).SpeechRecognition;
  delete (window as unknown as Record<string, unknown>).webkitSpeechRecognition;
  delete (window as unknown as Record<string, unknown>).speechSynthesis;
  delete (window as unknown as Record<string, unknown>).SpeechSynthesisUtterance;
  vi.restoreAllMocks();
});

describe("SpeakingPage role guard", () => {
  it("does not offer a mock test to teachers (the API would answer 403)", async () => {
    vi.spyOn(api, "getActiveSpeaking").mockResolvedValue(null);
    vi.spyOn(api, "listBankItems").mockResolvedValue([
      {
        item_id: "SPK-001", bank_partition: "practice", skill: "speaking", question_type: "speaking_mock",
        topic: "hometown", target_band: 6.5, difficulty: null, recommended_minutes: null,
      },
    ]);
    const start = vi.spyOn(api, "startSpeaking");
    render(<SpeakingPage activeAccount={TEACHER} />);
    expect(await screen.findByText(/Giáo viên không làm bài thi thử/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Bắt đầu thi thử Speaking" })).toBeNull();
    expect(start).not.toHaveBeenCalled();
  });

  it("reads examiner questions aloud and appends microphone dictation into the answer box", async () => {
    const learner: DemoAccount = {
      user_id: "learner_a1",
      display_name: "Học viên A1",
      role: "learner",
      class_id: "CLASS-A",
      allowed_class_ids: ["CLASS-A"],
      last_login_at: null,
    };
    const activeSession: SpeakingSessionDTO = {
      session_id: "SPK-SESS-1",
      topic_id: "SPK-001",
      part: "part1",
      modality: "text",
      asked_questions: ["Where is your hometown?"],
      candidate_points: [],
      examiner_turn_count: 1,
      prep_seconds_remaining: null,
      elapsed_seconds: 5,
      cue_card: null,
      attempt_id: null,
      attempt_status: null,
      assessment: null,
      transcript: [
        {
          turn_index: 0,
          part: "part1",
          speaker: "examiner",
          turn_type: "substantive",
          text: "Where is your hometown?",
        },
      ],
    };

    const speakMock = vi.fn();
    const cancelMock = vi.fn();
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: { speak: speakMock, cancel: cancelMock, speaking: false },
    });
    Object.defineProperty(window, "SpeechSynthesisUtterance", {
      configurable: true,
      value: class {
        text: string;
        lang = "";
        rate = 1;
        onend: (() => void) | null = null;
        onerror: (() => void) | null = null;
        constructor(t: string) {
          this.text = t;
        }
      },
    });

    const recInstances: FakeSpeechRecognition[] = [];
    class FakeSpeechRecognition {
      lang = "";
      continuous = false;
      interimResults = false;
      onresult: ((ev: unknown) => void) | null = null;
      onerror: ((ev: unknown) => void) | null = null;
      onend: (() => void) | null = null;
      start = vi.fn();
      stop = vi.fn(() => this.onend?.());
      constructor() {
        recInstances.push(this);
      }
    }
    Object.defineProperty(window, "SpeechRecognition", {
      configurable: true,
      value: FakeSpeechRecognition,
    });

    vi.spyOn(api, "getActiveSpeaking").mockResolvedValue(activeSession);
    vi.spyOn(api, "listBankItems").mockResolvedValue([]);

    render(<SpeakingPage activeAccount={learner} />);
    expect(await screen.findByText("Where is your hometown?")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("speak-text-btn"));
    expect(speakMock).toHaveBeenCalledTimes(1);
    expect(speakMock.mock.calls[0][0].text).toBe("Where is your hometown?");

    fireEvent.click(screen.getByTestId("voice-dictation-btn"));
    expect(recInstances[0]?.start).toHaveBeenCalledTimes(1);

    act(() => {
      recInstances[0]?.onresult?.({
        resultIndex: 0,
        results: [
          Object.assign([{ transcript: "My hometown is Da Nang city." }], { isFinal: true }),
        ],
      });
    });

    expect(screen.getByPlaceholderText(/Nhập câu trả lời của bạn/i)).toHaveValue(
      "My hometown is Da Nang city.",
    );
  });
});
