import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DemoAccount, StudyPlan, api } from "./api";
import { App } from "./App";

const LEARNER: DemoAccount = {
  user_id: "learner_a1",
  display_name: "Học viên A1",
  role: "learner",
  class_id: "CLASS-A",
  allowed_class_ids: ["CLASS-A"],
  last_login_at: null,
};

const APPROVED: StudyPlan = {
  plan_id: "P1",
  learner_id: "learner_a1",
  target_band: 6.5,
  exam_date: "2027-02-15",
  weekly_hours_limit: 6,
  approval_status: "approved",
  rejection_reason: null,
  feasibility_warning: null,
  priority_weakness_ids: [],
  weeks: [
    {
      week_number: 1,
      start_date: "2026-12-12",
      end_date: "2026-12-18",
      activities: [
        {
          activity_id: "ACT-W1-01",
          skill: "speaking",
          title: "Ghi âm trả lời 6 câu Part 1",
          duration_hours: 1,
          targeted_weakness_id: null,
          completed: false,
        },
      ],
    },
  ],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("App - 'Làm ngay' from the study plan (T19e)", () => {
  it("switches to the practice tab of the activity skill, shows the link banner and detaches on manual navigation", async () => {
    vi.spyOn(api, "listDemoAccounts").mockResolvedValue([LEARNER]);
    vi.spyOn(api, "selectDemoAccount").mockResolvedValue(LEARNER);
    vi.spyOn(api, "getProfileGoals").mockResolvedValue({
      user_id: "learner_a1", target_band: 6.5, exam_date: "2027-02-15", weekly_hours_limit: 6,
    });
    vi.spyOn(api, "listWeaknesses").mockResolvedValue([]);
    vi.spyOn(api, "listStudyPlans").mockResolvedValue([APPROVED]);
    vi.spyOn(api, "listAttempts").mockResolvedValue([]);
    vi.spyOn(api, "listBankItems").mockResolvedValue([
      {
        item_id: "SPK-001", bank_partition: "practice", skill: "speaking", question_type: "speaking_mock",
        topic: "hometown", target_band: 6.5, difficulty: null, recommended_minutes: null,
      },
    ]);
    const startSpeaking = vi.spyOn(api, "startSpeaking").mockRejectedValue(new Error("stop here"));
    vi.spyOn(api, "getActiveSpeaking").mockResolvedValue(null);
    vi.spyOn(api, "getWeeklyReport").mockRejectedValue(new Error("offline"));

    render(<App />);
    await waitFor(() => expect(api.selectDemoAccount).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "Kế hoạch & Tiến độ" }));

    const row = await screen.findByTestId("activity-ACT-W1-01");
    fireEvent.click(within(row).getByRole("button", { name: "Làm ngay" }));

    const banner = await screen.findByTestId("plan-activity-banner");
    expect(banner).toHaveTextContent("Ghi âm trả lời 6 câu Part 1");
    expect(await screen.findByText("Phòng thi thử Speaking 3 phần (UC-03)")).toBeInTheDocument();

    // The linked activity_id is sent with the next submission/session start.
    const start = await screen.findByRole("button", { name: "Bắt đầu thi thử Speaking" });
    await waitFor(() => expect(start).toBeEnabled());
    fireEvent.click(start);
    await waitFor(() =>
      expect(startSpeaking).toHaveBeenCalledWith(
        expect.objectContaining({ activity_id: "ACT-W1-01" }),
        expect.any(String),
      ),
    );

    // Manual tab navigation detaches the activity so unrelated work is not counted.
    fireEvent.click(screen.getByRole("button", { name: "Writing" }));
    await waitFor(() => expect(screen.queryByTestId("plan-activity-banner")).toBeNull());
  });
});
