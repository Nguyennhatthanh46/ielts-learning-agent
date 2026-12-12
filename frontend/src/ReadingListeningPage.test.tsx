import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BankItemDetail, BankItemSummary, DemoAccount, api } from "./api";
import { ReadingListeningPage } from "./ReadingListeningPage";

const LEARNER: DemoAccount = {
  user_id: "learner_a1",
  display_name: "Nguyễn An",
  role: "learner",
  class_id: "CLASS-A",
  allowed_class_ids: ["CLASS-A"],
  last_login_at: null,
};

const SUMMARY: BankItemSummary = {
  item_id: "RP-TEST",
  bank_partition: "practice",
  skill: "reading",
  question_type: "single_passage",
  topic: "roman_concrete",
  target_band: 6.5,
  difficulty: "mid",
  recommended_minutes: 20,
};

const DETAIL: BankItemDetail = {
  ...SUMMARY,
  content: {
    passages: [
      {
        passage_number: 1,
        title: "Roman concrete",
        paragraphs: [{ id: "1", label: "A", text: "Roman harbour concrete grew stronger in seawater." }],
        question_groups: [
          {
            group_id: "G1",
            question_type: "true_false_not_given",
            instruction: "Do the following statements agree with the information given in the passage?",
            shared_options: null,
            shared_stimulus: null,
            questions: [
              {
                question_number: 1,
                question_type: "true_false_not_given",
                prompt: "The dome uses steel bars.",
                options: null,
                word_limit: null,
              },
            ],
          },
          {
            group_id: "G2",
            question_type: "multiple_choice",
            instruction: "Choose the correct letter, A, B or C.",
            shared_options: null,
            shared_stimulus: null,
            questions: [
              {
                question_number: 2,
                question_type: "multiple_choice",
                prompt: "Why did the piers get stronger?",
                options: [
                  { key: "A", text: "Steel reinforcement" },
                  { key: "B", text: "Crystal growth" },
                  { key: "C", text: "Regular repairs" },
                ],
                word_limit: null,
              },
            ],
          },
          {
            group_id: "G3",
            question_type: "note_completion",
            instruction: "Complete the notes. Write ONE WORD ONLY.",
            shared_options: null,
            shared_stimulus: {
              format: "notes",
              title: "Harbour piers",
              body: "Crystals called {{3}} formed inside.",
              table: null,
            },
            questions: [
              {
                question_number: 3,
                question_type: "note_completion",
                prompt: "Crystals called {{3}} formed inside.",
                options: null,
                word_limit: 1,
              },
            ],
          },
        ],
      },
    ],
  },
};

beforeEach(() => {
  vi.spyOn(api, "listBankItems").mockResolvedValue([SUMMARY]);
  vi.spyOn(api, "getBankItem").mockResolvedValue(DETAIL);
  vi.spyOn(api, "listAttempts").mockResolvedValue([]);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

async function openItem() {
  render(<ReadingListeningPage activeAccount={LEARNER} />);
  fireEvent.click(await screen.findByText("RP-TEST"));
  await screen.findByText(/Why did the piers get stronger\?/);
}

describe("ReadingListeningPage (UC-04 practice)", () => {
  it("renders {key, text} options without crashing and stores the key as the answer", async () => {
    await openItem();
    const radio = screen.getByRole("radio", { name: "B. Crystal growth" });
    fireEvent.click(radio);
    expect(radio).toBeChecked();
  });

  it("offers TRUE / FALSE / NOT GIVEN choices for TFNG questions", async () => {
    await openItem();
    expect(screen.getByRole("radio", { name: "TRUE" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "FALSE" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "NOT GIVEN" })).toBeInTheDocument();
  });

  it("shows the group's shared stimulus once and never prints raw {{n}} gap markers", async () => {
    await openItem();
    expect(screen.getByText("Harbour piers")).toBeInTheDocument();
    expect(screen.getAllByText("Complete the notes. Write ONE WORD ONLY.")).toHaveLength(1);
    expect(document.body.textContent ?? "").not.toMatch(/\{\{\s*\d+\s*\}\}/);
    expect(screen.getAllByTestId("gap-marker").length).toBeGreaterThanOrEqual(2);
  });

  it("drops the previous learner's open item and answers when the account switches", async () => {
    const { rerender } = render(<ReadingListeningPage activeAccount={LEARNER} />);
    fireEvent.click(await screen.findByText("RP-TEST"));
    await screen.findByText(/Why did the piers get stronger\?/);
    fireEvent.click(screen.getByRole("radio", { name: "B. Crystal growth" }));

    const otherLearner: DemoAccount = { ...LEARNER, user_id: "learner_a2", display_name: "Trần Bình" };
    rerender(<ReadingListeningPage activeAccount={otherLearner} />);
    await screen.findByText("RP-TEST");
    expect(screen.queryByText(/Why did the piers get stronger\?/)).toBeNull();
    expect(screen.queryByRole("radio", { name: "B. Crystal growth" })).toBeNull();
  });
});

describe("ReadingListeningPage plan link", () => {
  it("opens the Listening list when the linked plan activity is a Listening activity", async () => {
    render(
      <ReadingListeningPage activeAccount={LEARNER} initialActivityId="ACT-L-01" initialSkill="listening" />,
    );
    await screen.findByText("RP-TEST");
    expect(api.listBankItems).toHaveBeenCalledWith({ skill: "listening" });
    expect(screen.getByRole("button", { name: "Listening" })).toHaveAttribute("aria-pressed", "true");
  });
});

describe("ReadingListeningPage teacher view", () => {
  it("hides the UC-04 generate tab for teachers", async () => {
    const teacher: DemoAccount = { ...LEARNER, user_id: "teacher_ha", role: "teacher" };
    render(<ReadingListeningPage activeAccount={teacher} />);
    await screen.findByText("RP-TEST");
    expect(screen.queryByRole("button", { name: /Sinh đề mới/ })).toBeNull();
  });

  it("lets teachers read an item but hides draft / submit actions", async () => {
    const teacher: DemoAccount = { ...LEARNER, user_id: "teacher_ha", role: "teacher" };
    render(<ReadingListeningPage activeAccount={teacher} />);
    fireEvent.click(await screen.findByText("RP-TEST"));
    await screen.findByText(/Why did the piers get stronger\?/);
    expect(screen.queryByRole("button", { name: "Lưu nháp" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Nộp bài" })).toBeNull();
    expect(screen.getByText(/Giáo viên chỉ xem đề/)).toBeInTheDocument();
  });
});
