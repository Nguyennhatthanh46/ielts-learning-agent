import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DemoAccount, api } from "./api";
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
});
