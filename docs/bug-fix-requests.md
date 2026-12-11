# Yêu cầu sửa lỗi sau đợt kiểm thử toàn diện (dành cho Claude Sonnet)

Ngày kiểm thử: 11/12/2026. Người kiểm thử: Claude Opus (chỉ kiểm thử, không sửa code).
Phạm vi: toàn bộ API backend (FastAPI) và mọi trang frontend (React), chạy trên bản sao cơ sở dữ liệu riêng, **không có khóa API**.

---

## 0. Quy tắc bắt buộc khi sửa

1. Đọc `AGENTS.md`, `constitution.md`, `docs/testing_workflow.md` trước khi sửa. Giữ mọi bất biến trong đó:
   - Route trong `backend/app.py` dùng `def` (cấm `async def`).
   - Không dùng LLM cho phép tính tất định.
   - Đầu vào người học đưa vào prompt phải đi qua `wrap_untrusted`.
   - Không ghi nội dung bài làm vào trace hay log.
2. Làm theo thứ tự **P0 → P1 → P2 → G (Groq)**. Mỗi mục làm theo kiểu Test-First: viết test, chạy để thấy test đỏ, sửa code, chạy lại để thấy test xanh.
3. Chỉ sửa đúng chỗ được mô tả. Không đổi tên hàm, prop hay route ngoài phạm vi. Không đổi giao diện ngoài phạm vi.
4. **Ổ C: gần đầy** (lúc kiểm thử chỉ còn khoảng 24 MB trống). Trước khi chạy `pytest` toàn bộ, nhắc chủ dự án giải phóng ít nhất 2 GB. Test `tests/unit/test_evals.py` copy ngân hàng đề khoảng 136 MB sang thư mục tạm và sẽ lỗi `WinError 112` nếu thiếu chỗ.
5. Không commit, không push. Chủ dự án tự commit.
6. Khi trích dẫn dòng code, số dòng là **xấp xỉ** theo commit `30391ff`. Luôn tìm theo **chuỗi gốc** được trích trong tài liệu này.

### Môi trường đã dùng để tái hiện
- Tài khoản demo:
  - Học viên: `learner_a1`, `learner_a2`, `learner_a3` (CLASS-A) và `learner_b1`, `learner_b2`, `learner_b3` (CLASS-B).
  - Giáo viên: `teacher_ha` (CLASS-A) và `teacher_lan` (CLASS-B).
- Không có tệp `.env`, nên mọi tính năng AI đều trả lỗi. Đây là hành vi đúng khi thiếu khóa. Xem mục G để bật Groq.

### Bảng tổng hợp

| Mã | Mức | Tóm tắt | Tệp chính |
|---|---|---|---|
| BUG-01 | P0 | Trang Reading & Listening trắng màn hình với 8/12 đề | `frontend/src/ReadingListeningPage.tsx`, `App.tsx`, `components.tsx` |
| BUG-02 | P0 | Trang R/L không hiển thị ghi chú, bảng hay tóm tắt dùng chung của nhóm câu | `ReadingListeningPage.tsx`, `PlacementPage.tsx`, `components.tsx` |
| BUG-03 | P0 | Ký hiệu chỗ trống `{{5}}` hiện nguyên văn ở 20 đề | `components.tsx`, `PlacementPage.tsx`, `ReadingListeningPage.tsx` |
| BUG-04 | P0 | Giờ hiển thị lệch 7 tiếng (UTC bị hiểu là giờ địa phương) | `frontend/src/PlanProgressPage.tsx` |
| BUG-05 | P1 | Bằng chứng điểm yếu từ bài đầu vào ghi "Q4: Question 4" | `backend/uc01_placement.py`, `backend/uc05_memory_plan.py` |
| BUG-06 | P1 | Lỗi kỹ thuật thô lộ ra trong thông báo tiếng Việt | `backend/uc01_placement.py` |
| BUG-07 | P1 | Thông báo lỗi hiện ngoài màn hình (ở đầu trang) | `PlacementPage.tsx`, `WritingPage.tsx` |
| BUG-08 | P1 | Lịch sử Writing không cập nhật khi chấm lỗi; trạng thái hiện tiếng Anh | `WritingPage.tsx`, `api.ts`, `PlanProgressPage.tsx` |
| BUG-09 | P1 | Sau khi chấm lỗi, người học sửa bài nhưng "Thử chấm lại" chấm bản cũ | `WritingPage.tsx` |
| BUG-10 | P1 | Mô tả bằng chứng của bài đầu vào bằng tiếng Anh | `backend/uc01_placement.py` |
| BUG-11 | P1 | Bài đầu vào hứa "mở bản ghi lời thoại sau khi nộp" nhưng không bao giờ mở | `components.tsx`, `PlacementPage.tsx` |
| BUG-12 | P1 | Sang cụm câu hỏi mới, trang không cuộn lên đầu | `PlacementPage.tsx` |
| BUG-13 | P1 | Ký tự BOM dính vào tiêu đề bảng số liệu Writing Task 1 | `backend/knowledge.py` |
| BUG-14 | P1 | Thiếu giới hạn độ dài cho `topic` và tin nhắn Speaking | `backend/schemas.py` |
| BUG-15 | P1 | Báo cáo lớp hỏng hoàn toàn khi dịch vụ embedding lỗi | `backend/uc10_report_review.py` |
| P2-01…P2-11 | P2 | Lỗi nhỏ về hiển thị và trải nghiệm | nhiều tệp |
| G-1…G-9 | Tính năng | Thêm nhà cung cấp Groq (ưu tiên) cùng embedding và TTS thay thế | `backend/llm.py`, `backend/config.py`, … |
| DOC-1…DOC-3 | Tài liệu | Cập nhật `AGENTS.md`, `.env.example`, README và `plan.md` | tài liệu |

---

## P0 — Lỗi chặn sử dụng

### BUG-01 (P0) Trang "Reading & Listening" trắng màn hình với 8/12 đề luyện

**Tái hiện**
1. Chọn tài khoản `learner_a1`, mở tab Reading & Listening.
2. Bấm đề `R001` (hoặc `RP-003`, `RP-004`, `RP-005`, `RP-006`; ở bộ lọc Listening là `L001`, `LP-002`, `LP-003`).
3. Toàn bộ ứng dụng trắng màn hình. Console báo `TypeError: a.match is not a function`.

Chỉ 4 đề mở được (`RP-001`, `RP-002`, `LP-001`, `LP-004`), vì chúng không có câu trắc nghiệm.

**Nguyên nhân**
- Trong ngân hàng đề, **toàn bộ 543 lựa chọn** (`options` và `shared_options`) có dạng object `{"key": "A", "text": "..."}`.
- `ReadingListeningPage.tsx` ép kiểu chúng thành `string[]` (khoảng dòng 75, 84, 98, 123), rồi gọi `optionValue(opt)` → `opt.match(...)` trên object (dòng 132–135).
- Ứng dụng không có ErrorBoundary nên một lỗi render làm sập cả ứng dụng.
- Phụ: câu `true_false_not_given` và `yes_no_not_given` không có nút chọn. Người học phải tự gõ "TRUE", trong khi trang đầu vào (`PlacementPage.tsx`, dòng 878–886) đã có nút chọn.

**Sửa — bước 1: thay vùng kiểu dữ liệu và hàm chuẩn hóa trong `frontend/src/ReadingListeningPage.tsx`**

Xóa toàn bộ đoạn từ dòng `interface FlatQuestion {` đến hết hàm `function optionValue(opt: string): string { ... }`, tức là kết thúc ngay trước `export function ReadingListeningPage({`. Thay bằng đoạn sau. Đoạn này đã gồm luôn phần sửa của BUG-02 (thông tin nhóm câu), nên không sửa lại `extractSections` ở BUG-02.

```tsx
interface RLOption {
  key: string;
  text: string;
}

interface FlatQuestion {
  question_number: number;
  question_type: string;
  instruction?: string;
  prompt: string;
  options?: RLOption[] | null;
  word_limit?: number | null;
  allow_number?: boolean | null;
  sectionLabel?: string;
  /** True for the first question of a bank question group, and for every question of a flat set. */
  groupStart: boolean;
  /** Shared notes/table/summary of the group; set only on the group's first question. */
  groupStimulus?: SharedStimulus | null;
}

interface NormalizedSection {
  title: string;
  audioPath: string | null;
  paragraphs: string[];
  questions: FlatQuestion[];
}

/** Same prefix rule as backend/deterministic.py `_OPTION_PREFIX_RE` ("A. text", "ii) text", "3 - text"). */
const OPTION_PREFIX_RE = /^\s*([A-Za-z0-9]+)\s*[.):-]\s+(.*)$/;

/** Bank options are `{key, text}` objects; generated practice sets may use plain strings ("A. text"). */
function normalizeRlOptions(raw: unknown): RLOption[] | null {
  if (!Array.isArray(raw) || raw.length === 0) return null;
  const out: RLOption[] = [];
  for (const item of raw) {
    if (typeof item === "string") {
      const trimmed = item.trim();
      if (!trimmed) continue;
      const m = trimmed.match(OPTION_PREFIX_RE);
      out.push(m ? { key: m[1], text: m[2].trim() || m[1] } : { key: trimmed, text: trimmed });
    } else if (item && typeof item === "object") {
      const obj = item as Record<string, unknown>;
      const key = String(obj.key ?? obj.value ?? "").trim();
      const text = String(obj.text ?? obj.label ?? key).trim();
      if (key) out.push({ key, text });
    }
  }
  return out.length > 0 ? out : null;
}

function asStimulus(raw: unknown): SharedStimulus | null {
  return raw && typeof raw === "object" ? (raw as SharedStimulus) : null;
}

function extractSections(item: BankItemDetail): NormalizedSection[] {
  const content = item.content ?? {};
  const rawSections = (content.passages ?? content.parts) as Array<Record<string, unknown>> | undefined;

  if (Array.isArray(rawSections) && rawSections.length > 0) {
    return rawSections.map((sec, idx) => {
      const label =
        item.skill === "reading"
          ? `Passage ${String(sec.passage_number ?? idx + 1)}`
          : `Part ${String(sec.part_number ?? idx + 1)}`;
      const title = typeof sec.title === "string" && sec.title ? `${label}: ${sec.title}` : label;
      const audioPath = typeof sec.audio_path === "string" ? sec.audio_path : null;

      const paragraphs: string[] = [];
      if (Array.isArray(sec.paragraphs)) {
        for (const p of sec.paragraphs as Array<Record<string, unknown>>) {
          if (typeof p.text === "string" && p.text.trim()) {
            const pLabel = typeof p.label === "string" && p.label ? `${p.label}. ` : "";
            paragraphs.push(`${pLabel}${p.text}`);
          }
        }
      } else if (typeof sec.text === "string" && sec.text.trim()) {
        paragraphs.push(...sec.text.split(/\n{2,}/).map((s) => s.trim()).filter(Boolean));
      }

      const questions: FlatQuestion[] = [];
      if (Array.isArray(sec.question_groups)) {
        for (const grp of sec.question_groups as Array<Record<string, unknown>>) {
          const grpType = String(grp.question_type ?? "");
          const grpInstr = typeof grp.instruction === "string" ? grp.instruction : undefined;
          const grpOpts = normalizeRlOptions(grp.shared_options);
          const grpStimulus = asStimulus(grp.shared_stimulus);
          const grpWl = typeof grp.word_limit === "number" ? grp.word_limit : null;
          const grpAllowNum = typeof grp.allow_number === "boolean" ? grp.allow_number : false;
          const grpQuestions = Array.isArray(grp.questions)
            ? (grp.questions as Array<Record<string, unknown>>)
            : [];
          grpQuestions.forEach((q, qIdx) => {
            questions.push({
              question_number: Number(q.question_number),
              question_type: String(q.question_type ?? grpType),
              instruction: typeof q.instruction === "string" ? q.instruction : grpInstr,
              prompt: String(q.prompt ?? ""),
              options: normalizeRlOptions(q.options) ?? grpOpts,
              word_limit: typeof q.word_limit === "number" ? q.word_limit : grpWl,
              allow_number: typeof q.allow_number === "boolean" ? q.allow_number : grpAllowNum,
              sectionLabel: label,
              groupStart: qIdx === 0,
              groupStimulus: qIdx === 0 ? grpStimulus : null,
            });
          });
        }
      } else if (Array.isArray(sec.questions)) {
        for (const q of sec.questions as Array<Record<string, unknown>>) {
          questions.push({
            question_number: Number(q.question_number),
            question_type: String(q.question_type ?? ""),
            instruction: typeof q.instruction === "string" ? q.instruction : undefined,
            prompt: String(q.prompt ?? ""),
            options: normalizeRlOptions(q.options),
            word_limit: typeof q.word_limit === "number" ? q.word_limit : null,
            allow_number: typeof q.allow_number === "boolean" ? q.allow_number : false,
            sectionLabel: label,
            groupStart: true,
            groupStimulus: null,
          });
        }
      }

      return { title, audioPath, paragraphs, questions };
    });
  }

  // Flat format (GeneratedPracticeSet)
  const title = typeof content.title === "string" && content.title ? content.title : item.topic;
  const audioPath = typeof content.audio_path === "string" ? content.audio_path : null;
  const paragraphs =
    typeof content.text === "string" && content.text.trim()
      ? content.text.split(/\n{2,}/).map((s) => s.trim()).filter(Boolean)
      : [];
  const questions: FlatQuestion[] = Array.isArray(content.questions)
    ? (content.questions as Array<Record<string, unknown>>).map((q) => ({
        question_number: Number(q.question_number),
        question_type: String(q.question_type ?? ""),
        instruction: typeof q.instruction === "string" ? q.instruction : undefined,
        prompt: String(q.prompt ?? ""),
        options: normalizeRlOptions(q.options),
        word_limit: typeof q.word_limit === "number" ? q.word_limit : null,
        allow_number: typeof q.allow_number === "boolean" ? q.allow_number : false,
        groupStart: true,
        groupStimulus: null,
      }))
    : [];

  return [{ title, audioPath, paragraphs, questions }];
}

const FIXED_CHOICES: Record<string, string[]> = {
  true_false_not_given: ["TRUE", "FALSE", "NOT GIVEN"],
  yes_no_not_given: ["YES", "NO", "NOT GIVEN"],
};
```

**Sửa — bước 2: import trong `ReadingListeningPage.tsx`**
- Dòng 1: `import { useCallback, useEffect, useMemo, useRef, useState } from "react";` thành `import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";`
- Khối import từ `"./components"` (dòng 14–20): thêm `SharedStimulusView`, `formatTopicLabel` và `renderGapText`. Thêm kiểu `SharedStimulus` bằng một dòng riêng `import type { SharedStimulus } from "./components";`. Các tên này được tạo ở BUG-02, BUG-03 và P2-06.

**Sửa — bước 3: phần hiển thị câu hỏi**

Tìm khối bắt đầu bằng `{sec.questions.map((q) => {` (khoảng dòng 647). Sửa như sau:

(a) Ngay sau dòng `const res = resultsByQNum.get(q.question_number);`, thêm:

```tsx
                        const choiceList: RLOption[] | null =
                          q.options && q.options.length > 0
                            ? q.options
                            : FIXED_CHOICES[q.question_type]
                              ? FIXED_CHOICES[q.question_type].map((c) => ({ key: c, text: c }))
                              : null;
```

(b) Thay phần mở đầu của câu `return (`:

```tsx
                        return (
                          <div
                            key={q.question_number}
```

thành:

```tsx
                        return (
                          <Fragment key={q.question_number}>
                          {q.groupStart && (q.instruction || q.groupStimulus) ? (
                            <div className="space-y-2 pt-1">
                              {q.instruction && (
                                <p className="text-xs italic text-muted">{q.instruction}</p>
                              )}
                              {q.groupStimulus && <SharedStimulusView stimulus={q.groupStimulus} />}
                            </div>
                          ) : null}
                          <div
```

Bỏ thuộc tính `key={q.question_number}` khỏi thẻ `<div` này, vì key đã chuyển lên `Fragment`.

(c) Xóa hẳn khối hướng dẫn lặp trong từng câu (khoảng dòng 664–666):

```tsx
                            {q.instruction && (
                              <div className="mb-1 text-xs italic text-muted">{q.instruction}</div>
                            )}
```

(d) Dòng `{q.prompt}` (khoảng dòng 669) thành `{renderGapText(q.prompt)}`.

(e) Thay `{q.options && q.options.length > 0 ? (` thành `{choiceList ? (`.

(f) Thay toàn bộ vòng lặp lựa chọn:

```tsx
                                {q.options.map((opt) => {
                                  const optVal = optionValue(opt);
                                  const checked = val === optVal;
                                  return (
                                    <label
                                      key={opt}
```

thành:

```tsx
                                {choiceList.map((opt) => {
                                  const optVal = opt.key;
                                  const checked = val === optVal;
                                  return (
                                    <label
                                      key={opt.key}
```

Ở cuối nhãn, thay `{opt}` (dòng ngay trước `</label>`) thành:

```tsx
                                      {opt.text === opt.key ? opt.text : `${opt.key}. ${opt.text}`}
```

(g) Thẻ `</div>` đóng thẻ câu hỏi nằm ngay trước `);` và `})}` của vòng `sec.questions.map`. Sau thẻ đó, thêm `</Fragment>`. Kết quả phải là:

```tsx
                            )}
                          </div>
                          </Fragment>
                        );
                      })}
```

**Sửa — bước 4: ErrorBoundary để một trang lỗi không làm sập cả ứng dụng**

Trong `frontend/src/components.tsx` (dòng 1 đã có `import React, ...`), thêm vào cuối tệp:

```tsx
// ---------------------------------------------------------------------------
// PageErrorBoundary: one broken page must never blank the whole app
// ---------------------------------------------------------------------------

interface PageErrorBoundaryProps {
  children: React.ReactNode;
  /** Changing this key (e.g. tab + account) clears a previous error. */
  resetKey?: string;
}

interface PageErrorBoundaryState {
  error: Error | null;
}

export class PageErrorBoundary extends React.Component<PageErrorBoundaryProps, PageErrorBoundaryState> {
  state: PageErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): PageErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error): void {
    console.error("PageErrorBoundary caught a render error:", error);
  }

  componentDidUpdate(prevProps: PageErrorBoundaryProps): void {
    if (prevProps.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  render(): React.ReactNode {
    if (this.state.error) {
      return (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-4 text-sm text-red-900">
          <p className="font-semibold">Trang này gặp lỗi hiển thị.</p>
          <p className="mt-1">Dữ liệu của bạn không bị mất. Hãy bấm "Thử lại" hoặc chuyển sang tab khác.</p>
          <button
            type="button"
            onClick={() => this.setState({ error: null })}
            className="mt-3 rounded-md bg-red-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-red-800"
          >
            Thử lại
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
```

Trong `frontend/src/App.tsx`:
- Dòng 3: `import { AssistantPanel, NavTab, TopBar } from "./components";` thành `import { AssistantPanel, NavTab, PageErrorBoundary, TopBar } from "./components";`
- Bọc biểu thức ba ngôi bắt đầu bằng `{legalDoc ? (` (khoảng dòng 180), kết thúc ở `)}` ngay sau khối `<TeacherPage ... />` (khoảng dòng 215, trước `</div>`):

```tsx
        <PageErrorBoundary resetKey={`${legalDoc ?? "app"}-${activeTab}-${activeAccount?.user_id ?? ""}`}>
        {legalDoc ? (
          ...giữ nguyên...
        )}
        </PageErrorBoundary>
```

`legalDoc` có kiểu `LegalDoc | null`, trong đó `LegalDoc = "terms" | "privacy" | "ai"` (`SiteFooter.tsx` dòng 18), nên `legalDoc ?? "app"` hợp lệ.

**Test mới — tạo `frontend/src/ReadingListeningPage.test.tsx`**

```tsx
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
});
```

Nếu TypeScript báo thiếu hay thừa trường ở `BankItemSummary` hoặc `BankItemDetail`, sửa fixture theo `frontend/src/api.ts`, nhưng **không** sửa `api.ts`. Nếu trang gọi thêm API nào khác lúc mở đề, mock thêm bằng `vi.spyOn(api, "...")`.

Thêm vào `frontend/src/components.test.tsx`:

```tsx
it("PageErrorBoundary shows a Vietnamese fallback instead of a blank screen", () => {
  const Boom = () => {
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
```

Thêm `PageErrorBoundary` vào câu import từ `"./components"` của tệp test.

**Nghiệm thu**
- Mở lần lượt cả 12 đề luyện (`R001`, `RP-001` … `RP-006`, `L001`, `LP-001` … `LP-004`): không đề nào trắng màn hình.
- Câu trắc nghiệm hiện dạng "A. …". Câu TFNG và YNNG có 3 nút chọn.
- Nộp đề `R001` với vài câu chọn đúng: câu chọn đúng được chấm "Đúng". Lý do: giá trị gửi lên là `key`, ví dụ `"B"`.

### BUG-02 (P0) Trang R/L không hiển thị ghi chú, bảng hay tóm tắt dùng chung của nhóm câu

**Hiện tượng.** Có 12 nhóm câu hỏi trong ngân hàng đề luyện có `shared_stimulus`, gồm ghi chú (notes), bảng (table), tóm tắt (summary) và khung câu hỏi chung (prompt_box). Trang R/L không hiển thị phần này, nên người học không biết đang điền vào bảng hay ghi chú nào. Các nhóm bị ảnh hưởng:
- `L001` note_completion
- `LP-001` note_completion
- `LP-003` table_completion
- `LP-004` note_completion
- `R001` multiple_choice_multi, note_completion và summary_completion_box
- `RP-001` table_completion
- `RP-002` note_completion
- `RP-003` summary_completion
- `RP-004` summary_completion_box
- `RP-006` summary_completion_box

Trang đầu vào (`PlacementPage.tsx`) có hàm `renderSharedStimulus` nhưng hàm này là cục bộ.

**Sửa**
1. Trong `frontend/src/PlacementPage.tsx`:
   - Xóa `interface SharedStimulus { ... }` (khoảng dòng 77–82).
   - Xóa toàn bộ hàm `function renderSharedStimulus(stimulus: SharedStimulus | null) { ... }` (khoảng dòng 209–246).
   - Thêm `SharedStimulusView` vào import từ `"./components"`. Thêm dòng `import type { SharedStimulus } from "./components";`.
   - Thay `{renderSharedStimulus(grp.shared_stimulus)}` (khoảng dòng 872) thành `<SharedStimulusView stimulus={grp.shared_stimulus} />`.
2. Trong `frontend/src/components.tsx`, thêm đoạn sau ngay sau phần `AudioPlayer`. Đoạn này dùng `renderGapText` của BUG-03, nên đặt `renderGapText` phía trên nó.

```tsx
// ---------------------------------------------------------------------------
// Shared question-group stimulus (notes / table / summary / prompt box)
// ---------------------------------------------------------------------------

export interface SharedStimulus {
  format?: string | null;
  title?: string | null;
  body?: string | null;
  table?: { headers?: string[]; rows?: string[][] } | null;
}

export function SharedStimulusView({ stimulus }: { stimulus: SharedStimulus | null }) {
  if (!stimulus) return null;
  const tbl = stimulus.table;
  return (
    <div data-testid="shared-stimulus" className="rounded-md border border-line bg-paper p-3.5 text-sm text-ink">
      {stimulus.title && <div className="mb-1.5 font-semibold text-ink">{stimulus.title}</div>}
      {stimulus.body && (
        <p className="whitespace-pre-wrap leading-relaxed text-ink">{renderGapText(stimulus.body)}</p>
      )}
      {tbl && Array.isArray(tbl.headers) && tbl.headers.length > 0 && (
        <div className="mt-2 overflow-x-auto rounded border border-line bg-surface">
          <table className="min-w-full border-collapse text-left text-xs">
            <thead className="bg-subtle text-ink">
              <tr>
                {tbl.headers.map((h, idx) => (
                  <th key={idx} className="border-b border-line px-3 py-2 font-semibold">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {(tbl.rows ?? []).map((row, rIdx) => (
                <tr key={rIdx}>
                  {tbl.headers!.map((_, cIdx) => (
                    <td key={cIdx} className="px-3 py-2 text-ink">
                      {renderGapText(row[cIdx] ?? "")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
```

3. Phần dùng `SharedStimulusView` trong trang R/L đã nằm trong BUG-01, bước 3b.

**Nghiệm thu**
- Mở `LP-003` thấy bảng. Mở `RP-002` thấy ghi chú. Mở `R001` thấy tóm tắt và khung "Which TWO challenges…".
- Tiêu đề hướng dẫn của mỗi nhóm chỉ hiện 1 lần, không lặp ở từng câu (khắc phục luôn lỗi P2 "hướng dẫn lặp lại").
- `PlacementPage.test.tsx` vẫn xanh.

### BUG-03 (P0) Ký hiệu chỗ trống `{{n}}` hiện nguyên văn

**Hiện tượng.** 20 đề có `{{n}}`:
- Đề đầu vào: `PLC-L-HIGH-02`, `PLC-L-LOW-01`, `PLC-L-LOW-02`, `PLC-L-MID-02`, `PLC-R-HIGH-03`, `PLC-R-LOW-01`, `PLC-R-LOW-03`, `PLC-R-MID-01`, `PLC-R-MID-02`, `PLC-R-MID-03`.
- Đề luyện: `L001`, `LP-001`, `LP-003`, `LP-004`, `R001`, `RP-001`, `RP-002`, `RP-003`, `RP-004`, `RP-006`.

Ký hiệu nằm ở 107 `prompt`, 16 `shared_stimulus.body` và 9 ô bảng. Người học thấy ví dụ "Câu 5. Some deep-sea squid rely on {{5}} housed in…".

**Sửa.** Trong `frontend/src/components.tsx`, đặt hàm sau **trước** `SharedStimulusView`:

```tsx
const GAP_MARKER_RE = /\{\{\s*(\d+)\s*\}\}/g;

/** Render bank gap markers `{{n}}` as a visible numbered blank instead of raw braces. */
export function renderGapText(text: string | null | undefined): React.ReactNode {
  if (!text) return text ?? null;
  const parts: React.ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(GAP_MARKER_RE)) {
    const start = m.index ?? 0;
    if (start > last) parts.push(text.slice(last, start));
    parts.push(
      <span
        key={`gap-${start}`}
        data-testid="gap-marker"
        aria-label={`Chỗ trống câu ${m[1]}`}
        className="mx-0.5 inline-block min-w-[3.25rem] border-b-2 border-ink/50 px-1 text-center font-mono text-xs font-bold text-accent"
      >
        ({m[1]})
      </span>,
    );
    last = start + m[0].length;
  }
  if (last === 0) return text;
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}
```

`tsconfig` có `lib: ES2022`, nên `matchAll` dùng được.

Áp dụng:
- `PlacementPage.tsx`: 4 chỗ `<span className="font-bold">Câu {q.question_number}.</span> {q.prompt}` (khoảng dòng 893, 931, 959, 1000). Đổi `{q.prompt}` thành `{renderGapText(q.prompt)}`. Thêm `renderGapText` vào import từ `"./components"`.
- `ReadingListeningPage.tsx`: đã làm ở BUG-01, bước 3d.
- Ô bảng và phần thân ghi chú: đã làm trong `SharedStimulusView` (BUG-02).

**Test.** Thêm vào `components.test.tsx`:

```tsx
it("renderGapText turns {{n}} markers into numbered blanks", () => {
  render(<p>{renderGapText("Crystals called {{3}} and {{ 4 }} formed.")}</p>);
  expect(screen.getAllByTestId("gap-marker").map((el) => el.textContent)).toEqual(["(3)", "(4)"]);
  expect(document.body.textContent).not.toContain("{{");
});
```

**Nghiệm thu.** Không còn chuỗi `{{` ở bất kỳ màn hình làm bài nào.

### BUG-04 (P0) Giờ hiển thị lệch 7 tiếng

**Hiện tượng.** Cùng một bài nộp, tab Kế hoạch hiển thị "06:50" ở lịch sử nhưng "13:50" ở báo cáo tuần. Hàng chờ duyệt của giáo viên hiển thị "13:00" trong khi đúng là "20:00".

**Nguyên nhân.**
- Backend lưu thời gian dạng UTC không kèm múi giờ và trả về chuỗi không có `Z`. Ví dụ `submitted_at: "2026-12-11T06:50:12.345"` ở các trường:
  - `submitted_at` và `scored_at` của AttemptSummary và AttemptDetail
  - `first_seen` và `last_seen` của weakness
  - `submitted_at` của review-queue
- Một số trường khác có `Z`, ví dụ `recorded_at`.
- `new Date("2026-12-11T06:50:12")` hiểu chuỗi không có múi giờ là **giờ máy**, nên hiển thị lệch.

**Sửa.** `frontend/src/PlanProgressPage.tsx`: thay toàn bộ hàm `formatDateTimeVi` (khoảng dòng 125–137) bằng:

```tsx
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
```

Đây là nơi duy nhất trong frontend parse chuỗi thời gian từ API. Đã kiểm tra bằng `grep "new Date("`.

**Test.** Trong `frontend/src/PlanProgressPage.test.tsx`, thêm `formatDateTimeVi` vào khối import từ `"./PlanProgressPage"`, rồi thêm:

```tsx
describe("formatDateTimeVi", () => {
  it("treats naive backend timestamps as UTC (Asia/Ho_Chi_Minh = UTC+7)", () => {
    expect(formatDateTimeVi("2026-12-11T06:50:00")).toBe(formatDateTimeVi("2026-12-11T06:50:00Z"));
    expect(formatDateTimeVi("2026-12-11T06:50:00.123456")).toContain("13:50");
    expect(formatDateTimeVi("2026-12-11T13:50:00+07:00")).toContain("13:50");
    expect(formatDateTimeVi(null)).toBe("—");
    expect(formatDateTimeVi("not-a-date")).toBe("—");
  });
});
```

**Nghiệm thu.** Giờ trong Lịch sử bài làm, báo cáo tuần và hàng chờ giáo viên khớp nhau, và đúng giờ Việt Nam.

---

## P1 — Lỗi logic hoặc trải nghiệm quan trọng

### BUG-05 (P1) Bằng chứng điểm yếu từ bài đầu vào ghi "Q4: Question 4"

**Hiện tượng.** Sau bài đầu vào, điểm yếu R/L có bằng chứng dạng `Q4: Question 4 | Ans: ... | Key: ...`, tức là mất nội dung câu hỏi.

**Nguyên nhân.**
- `_build_uc01_attempt_row` lưu `item_id=f"{session_id}:{skill}"`. Đây là mã tổng hợp, không có trong ngân hàng đề.
- `uc01_placement.py` (dòng 430–434) đánh số lại `question_number` liên tục qua các cụm.
- `MemoryPlanService._question_prompt(item_id, qnum)` vì thế không tra được câu gốc và rơi về `f"Question {question_number}"`.

**Sửa 1.** `backend/uc01_placement.py`, thay:

```python
        for idx, qr in enumerate(graded, start=1):
            entry = qr.model_dump(mode="json")
            entry["question_number"] = q_offset + idx
            rl_skill_state["question_results"].append(entry)
```

bằng:

```python
        for idx, qr in enumerate(graded, start=1):
            entry = qr.model_dump(mode="json")
            # Keep the bank coordinates so UC-05 can quote the real question prompt later.
            entry["source_item_id"] = item_id
            entry["source_question_number"] = int(qr.question_number)
            entry["question_number"] = q_offset + idx
            rl_skill_state["question_results"].append(entry)
```

Các trường thừa không phá schema, vì `_Model` dùng `extra="ignore"` và `assessment_json` lưu dict thô.

**Sửa 2.** `backend/uc05_memory_plan.py`:
- Thêm `import re` vào nhóm import chuẩn, xếp theo thứ tự chữ cái sau `import json`.
- Thêm hằng số ở cấp module, gần các hằng số khác: `_GAP_MARKER_RE = re.compile(r"\{\{\s*\d+\s*\}\}")`.
- Thay hàm `_rl_quote`:

```python
    def _rl_quote(self, item_id: str, result: Mapping[str, Any]) -> str:
        qnum = int(result["question_number"])
        # UC-01 placement attempts store a synthetic item_id and renumbered questions;
        # the original bank coordinates are kept in source_item_id / source_question_number.
        source_item_id = str(result.get("source_item_id") or item_id)
        source_qnum = int(result.get("source_question_number") or qnum)
        prompt = _GAP_MARKER_RE.sub("____", self._question_prompt(source_item_id, source_qnum))
        answer = result.get("learner_answer")
        answer_text = str(answer).strip() if answer not in (None, "") else "(bỏ trống)"
        key = " / ".join(str(a) for a in result.get("accepted_answers") or []) or "(không có)"
        return f"Q{qnum}: {prompt} | Ans: {answer_text} | Key: {key}"
```

**Test.** Thêm vào `tests/integration/test_uc05_memory_plan.py`. Dùng fixture `session_factory` có sẵn trong tệp. Nếu tên fixture khác, dùng đúng fixture tạo `MemoryPlanService` mà tệp đang dùng.

```python
def test_rl_quote_uses_source_coordinates_for_placement_attempts(session_factory) -> None:
    prompts = {("PLC-R-LOW-01", 3): "Crystals called {{3}} formed inside."}
    svc = MemoryPlanService(
        session_factory=session_factory,
        question_prompt_lookup=lambda iid, q: prompts.get((iid, q)),
    )
    quote = svc._rl_quote(
        "PLC-SESSION:reading",
        {
            "question_number": 8,
            "source_item_id": "PLC-R-LOW-01",
            "source_question_number": 3,
            "learner_answer": "fibres",
            "accepted_answers": ["tobermorite"],
        },
    )
    assert quote == "Q8: Crystals called ____ formed inside. | Ans: fibres | Key: tobermorite"
```

**Nghiệm thu.** Làm xong bài đầu vào bằng `learner_b2` với nhiều câu sai, rồi mở tab Kế hoạch. Bằng chứng điểm yếu chứa nội dung câu hỏi thật, không còn "Question N".

### BUG-06 (P1) Lỗi kỹ thuật thô lộ ra trong thông báo tiếng Việt

**Hiện tượng.** Khi chấm Writing hoặc Speaking của bài đầu vào lúc dịch vụ AI lỗi, người học thấy câu "Lỗi kết nối mô hình khi chấm Writing đầu vào: GEMINI_API_KEY is missing; configure .env before live calls.". Các use case khác trả câu "Dịch vụ AI tạm thời gián đoạn, vui lòng thử lại sau." qua handler chung trong `app.py` (dòng 487–496).

**Sửa.** `backend/uc01_placement.py`:

(a) Khoảng dòng 843–844, thay:

```python
        except LLMTransportError as exc:
            raise SecurityError(422, "SCORING_FAILED", f"Lỗi kết nối mô hình khi chấm Writing đầu vào: {exc}") from exc
```

bằng:

```python
        except LLMTransportError as exc:
            raise SecurityError(
                422,
                "SCORING_FAILED",
                "Dịch vụ AI tạm thời gián đoạn nên chưa chấm được phần Writing đầu vào. "
                "Bài viết của bạn vẫn được giữ, vui lòng thử nộp lại sau ít phút.",
                details={"reason": str(exc)},
            ) from exc
```

(b) Khoảng dòng 956–957: thay tương tự, đổi "Writing" thành "Speaking" và đổi "Bài viết của bạn" thành "Câu trả lời của bạn".

`details["reason"]` cùng quy ước với handler chung. Frontend chỉ hiển thị `message_vi`.

**Test.** Trong `tests/integration/test_uc01_placement.py`, tìm test đang mô phỏng `LLMTransportError` cho `uc01_writing_diag` hoặc `uc01_speaking_diag`. Nếu chưa có, tạo test với `FakeLLMClient(responses={"uc01_writing_diag": [LLMTransportError("upstream timeout")]})` (xem mẫu trong `tests/contract/test_api_routes.py`, khoảng dòng 715). Kiểm tra:
- `error_code == "SCORING_FAILED"`
- `"upstream timeout" not in message_vi`
- `message_vi.startswith("Dịch vụ AI tạm thời gián đoạn")`

### BUG-07 (P1) Thông báo lỗi hiện ngoài màn hình

**Hiện tượng.** Ở bài đầu vào phần Writing/Speaking và ở trang Writing, nút "Nộp bài" nằm cuối trang. Khung lỗi `role="alert"` lại nằm ở **đầu** trang (đo được `top = -1150px`), nên người học bấm nộp rồi không thấy gì.

**Sửa `frontend/src/PlacementPage.tsx`**
1. Sau dòng `const [errorMessage, setErrorMessage] = useState<string | null>(null);` (khoảng dòng 392), thêm:

```tsx
  const errorRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!errorMessage) return;
    // Optional calls: jsdom (Vitest) does not implement scrollIntoView.
    errorRef.current?.scrollIntoView?.({ behavior: "smooth", block: "center" });
    errorRef.current?.focus?.({ preventScroll: true });
  }, [errorMessage]);
```

2. Cả 3 thẻ `<div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900">` (khoảng dòng 592, 611, 711) đổi thành `<div ref={errorRef} tabIndex={-1} role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900">`. Mỗi lần chỉ một nhánh được render, nên dùng chung một ref là an toàn.

**Sửa `frontend/src/WritingPage.tsx`**
1. Sau dòng `const [errorMessage, setErrorMessage] = useState<string | null>(null);` (khoảng dòng 195), thêm đúng khối `errorRef` và `useEffect` như trên.
2. Thẻ `<div role="alert" data-testid="writing-error-banner"` (khoảng dòng 608–611) thêm `ref={errorRef}` và `tabIndex={-1}`.

**Nghiệm thu.** Ở trang Writing, cuộn xuống cuối, nộp bài khi chưa có khóa: trang tự cuộn tới khung lỗi. Toàn bộ test Vitest vẫn xanh.

### BUG-08 (P1) Lịch sử Writing không cập nhật khi chấm lỗi; trạng thái hiện tiếng Anh

**Hiện tượng.** Nộp bài Writing thất bại (422 `SCORING_FAILED`). Server đã lưu attempt ở trạng thái `failed`, nhưng danh sách "Lịch sử" vẫn hiện bản cũ "draft", vì danh sách chỉ được làm mới ở nhánh thành công. Ngoài ra trạng thái hiện thô `draft`, `failed` (dòng 1014).

**Sửa 1 — đưa nhãn trạng thái về `api.ts`**
- Cắt khối `const ATTEMPT_STATUS_LABELS: Record<AttemptSummary["status"], string> = { ... };` (dòng 78–85) ra khỏi `frontend/src/PlanProgressPage.tsx`.
- Dán vào `frontend/src/api.ts` ngay sau phần khai báo `export interface AttemptSummary { ... }`, thêm `export`:

```ts
export const ATTEMPT_STATUS_LABELS: Record<AttemptSummary["status"], string> = {
  draft: "Bản nháp",
  submitted: "Đã nộp, đang chấm",
  pending_review: "Chờ giáo viên duyệt",
  scored: "Đã chấm",
  rejected: "Bị từ chối",
  failed: "Chấm lỗi",
};
```

- Thêm `ATTEMPT_STATUS_LABELS` vào khối import từ `"./api"` của `PlanProgressPage.tsx` (dòng 2–14) và của `WritingPage.tsx` (dòng 2–17).

**Sửa 2 — `WritingPage.tsx`, dòng khoảng 1014**

`<span className="font-medium text-ink">{att.status}</span>` thành `<span className="font-medium text-ink">{ATTEMPT_STATUS_LABELS[att.status] ?? att.status}</span>`

**Sửa 3 — luôn làm mới lịch sử.** Trong `WritingPage.tsx`, ngay trước `const handleConfirmSubmit = async () => {`, thêm:

```tsx
  const refreshAttemptList = useCallback(async (itemId: string | null) => {
    if (!itemId) return;
    try {
      setAttempts(await api.listAttempts({ item_id: itemId }));
    } catch {
      // Keep the previous list; the error banner already explains the failure.
    }
  }, []);
```

- Trong `handleConfirmSubmit`, xóa 2 dòng:

```tsx
      const updatedList = await api.listAttempts({ item_id: selectedItemId });
      setAttempts(updatedList);
```

  Trong khối `finally { setSubmitting(false); }`, thêm `void refreshAttemptList(selectedItemId);` ở dòng trước `setSubmitting(false);`.
- Trong `handleRetryScoring`, xóa khối:

```tsx
      if (selectedItemId) {
        const updatedList = await api.listAttempts({ item_id: selectedItemId });
        setAttempts(updatedList);
      }
```

  Trong `finally`, thêm `void refreshAttemptList(selectedItemId);` trước `setRetrying(false);`.

**Test.** Thêm vào `WritingPage.test.tsx` một test:
- `api.submitAttempt` bị mock reject bằng `new ApiError(422, "SCORING_FAILED", "Dịch vụ AI tạm thời gián đoạn", { attempt_id: "ATT-FAIL" })`. Kiểm tra chữ ký constructor `ApiError` trong `api.ts` và dùng đúng thứ tự tham số.
- Lần gọi `listAttempts` thứ hai trả về một attempt `status: "failed"`.
- Kiểm tra: sau khi nộp, `api.listAttempts` được gọi lại, và màn hình có chữ "Chấm lỗi".

### BUG-09 (P1) Sau khi chấm lỗi, người học sửa bài nhưng "Thử chấm lại" chấm bản cũ

**Hiện tượng.** Sau khi chấm lỗi, ô soạn bài vẫn sửa được. Người học sửa bài rồi bấm "Thử chấm lại", nhưng server chấm **bản đã lưu lúc nộp**, không phải bản vừa sửa. Kết quả gây hiểu nhầm.

**Sửa `WritingPage.tsx`**
1. `<textarea id="writing-essay-textarea"` (khoảng dòng 708): thêm thuộc tính `readOnly={failedAttemptId !== null}` ngay sau `disabled=...`.
2. Trong khung lỗi `data-testid="writing-error-banner"`, thay khối `{failedAttemptId && ( <button ...>Thử chấm lại</button> )}` bằng:

```tsx
          {failedAttemptId && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={retrying}
                onClick={() => void handleRetryScoring(failedAttemptId)}
                className="rounded-md bg-red-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-red-800 disabled:opacity-50"
              >
                {retrying ? "Đang thử chấm lại..." : "Thử chấm lại"}
              </button>
              <button
                type="button"
                disabled={retrying}
                onClick={() => {
                  setFailedAttemptId(null);
                  setErrorMessage(null);
                }}
                className="rounded-md border border-red-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-100 disabled:opacity-50"
              >
                Sửa bài và nộp lần mới
              </button>
            </div>
          )}
```

3. Ngay sau thẻ `</div>` đóng khung lỗi, thêm:

```tsx
      {failedAttemptId && (
        <p className="text-xs text-muted">
          Bài đã được lưu trên máy chủ. "Thử chấm lại" sẽ chấm đúng bản đã nộp. Muốn sửa bài, hãy chọn
          "Sửa bài và nộp lần mới".
        </p>
      )}
```

**Test.** Sau khi nộp lỗi như ở BUG-08, kiểm tra:
- `screen.getByRole("textbox")` (hoặc phần tử có id `writing-essay-textarea`) có thuộc tính `readonly`.
- Bấm "Sửa bài và nộp lần mới" thì textarea sửa được lại.

### BUG-10 (P1) Mô tả bằng chứng của bài đầu vào bằng tiếng Anh

Giao diện là tiếng Việt, nhưng kết quả đầu vào hiện các câu "Completed 3 adaptive reading clusters (14/15 correct; path: mid -> high -> high)." và "Deterministic short writing diagnostic (13 words <= 20 -> Band 1.0).".

**Sửa `backend/uc01_placement.py`**

1. Thêm hằng số ở cấp module, gần các hằng số khác:

```python
_DIFFICULTY_VI = {"low": "dễ", "mid": "trung bình", "high": "khó"}
```

2. Khoảng dòng 462–466, thay:

```python
            "evidence": (
                f"Completed {clusters_done} adaptive {phase} clusters "
                f"({total_correct}/{total_items} correct; path: "
                f"{' -> '.join(h['difficulty'] for h in rl_skill_state['history'])})."
            ),
```

bằng:

```python
            "evidence": (
                f"Hoàn thành {clusters_done} cụm {phase.capitalize()} thích ứng "
                f"({total_correct}/{total_items} câu đúng; lộ trình độ khó: "
                f"{' → '.join(_DIFFICULTY_VI.get(h['difficulty'], h['difficulty']) for h in rl_skill_state['history'])})."
            ),
```

3. Dòng 512:

```python
            evidence_summary = f"Bài viết ngắn ({wc} từ, không quá 20 từ) được chấm tất định Band 1.0."
```

4. Dòng 524–527:

```python
            evidence_summary = (
                f"Writing Task 2 chẩn đoán ({wc} từ; cờ cảnh báo: "
                f"{', '.join(assessment.flags) if assessment.flags else 'không có'})."
            )
```

5. Dòng 706:

```python
            "evidence": f"Speaking Part 1 chẩn đoán ({len(answers)} câu trả lời tiếng Anh hợp lệ; đã đánh giá FC/LR/GRA).",
```

6. Tìm trong `tests/` và `evals/` các chuỗi `"Completed "`, `"adaptive"`, `"Deterministic short writing"`, `"Diagnostic Writing"`, `"Diagnostic Speaking"`. Cập nhật những assert dựa vào chuỗi tiếng Anh (lúc kiểm thử chưa thấy assert nào).

### BUG-11 (P1) Bài đầu vào hứa mở bản ghi lời thoại nhưng không bao giờ mở

`AudioPlayer` luôn ghi "Bản ghi lời thoại được ẩn trong lúc làm bài và sẽ mở sau khi bạn nộp bài.". Bài đầu vào không bao giờ mở bản ghi, và điều đó là đúng theo quy định cô lập đề đầu vào.

**Sửa `frontend/src/components.tsx`**
- Trong `export interface AudioPlayerProps`, thêm dòng `hiddenTranscriptNote?: string;`.
- Trong `export function AudioPlayer({`, thêm tham số `hiddenTranscriptNote = "Bản ghi lời thoại được ẩn trong lúc làm bài và sẽ mở sau khi bạn nộp bài.",` sau `showTranscript,`.
- Thay đoạn chữ cố định trong thẻ `<p className="mt-2 text-xs text-muted">` cuối hàm bằng `{hiddenTranscriptNote}`.

**Sửa `frontend/src/PlacementPage.tsx`** (khoảng dòng 838): thêm prop vào `<AudioPlayer`:

```tsx
              hiddenTranscriptNote="Bài kiểm tra đầu vào không hiển thị bản ghi lời thoại. Hãy nghe kỹ để trả lời các câu hỏi bên dưới."
```

### BUG-12 (P1) Sang cụm câu hỏi mới, trang không cuộn lên đầu

Sau khi nộp một cụm Reading/Listening, cụm tiếp theo hiện ra nhưng trang vẫn ở vị trí cũ (`scrollY = 1325`). Người học phải tự cuộn lên tìm đoạn văn mới.

**Sửa `PlacementPage.tsx`**
1. Trên `useEffect` "Reset per-step inputs" (khoảng dòng 406), thêm:

```tsx
  const pageTopRef = useRef<HTMLDivElement | null>(null);
  const lastStepKeyRef = useRef<string | null>(null);
```

2. Thay `useEffect` đó bằng:

```tsx
  // Reset per-step inputs whenever active item or phase changes, and bring the new step into view
  useEffect(() => {
    setAnswers({});
    setEssayText("");
    setSpeakingInput("");
    const stepKey = session
      ? `${session.session_id}:${session.current_phase}:${session.current_item?.item_id ?? ""}`
      : null;
    if (lastStepKeyRef.current !== null && stepKey !== null && stepKey !== lastStepKeyRef.current) {
      pageTopRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    }
    lastStepKeyRef.current = stepKey;
  }, [session?.session_id, session?.current_phase, session?.current_item?.item_id]);
```

Nếu ESLint cảnh báo `react-hooks/exhaustive-deps` vì dùng `session` bên trong, giữ nguyên dependency list như cũ và thêm dòng `// eslint-disable-next-line react-hooks/exhaustive-deps` ngay trên dòng dependency. Không thêm `session` vào list, vì làm vậy sẽ xóa câu trả lời mỗi lần polling.

3. Gắn `ref={pageTopRef}` vào thẻ `<div className="space-y-4">` ngoài cùng của màn hình phiên đang làm (khoảng dòng 708, thẻ bao khung lỗi và tiêu đề "Kiểm tra đầu vào thích ứng · …").

### BUG-13 (P1) Ký tự BOM dính vào tiêu đề bảng số liệu Writing Task 1

Mọi tệp `data/bank/practice/writing_task_1/*/data.csv` bắt đầu bằng BOM (EF BB BF). `knowledge.py` đọc bằng `encoding="utf-8"`, nên tiêu đề cột đầu tiên là `"﻿Year"`. Ký tự này có thể hiện thành ký tự lạ, và làm sai mọi so khớp tên cột.

**Sửa `backend/knowledge.py`** (khoảng dòng 427): `raw_csv = csv_path.read_text(encoding="utf-8").strip()` thành `raw_csv = csv_path.read_text(encoding="utf-8-sig").strip()`.

**Test** (`tests/unit/test_knowledge.py`):

```python
def test_writing_task1_csv_headers_have_no_bom() -> None:
    from backend.config import get_settings

    bank = BankService(get_settings().BANK_DIR)
    tables = bank.get_internal_item("WT1-001")["content"]["assets"]["data_tables"]
    assert tables and tables[0]["headers"][0] == "Year"
```

Kiểm tra trước khi sửa: header đầu đang là `'﻿Year'`. Nếu `BankService` cần thêm tham số trong test, dùng mẫu khởi tạo sẵn có trong tệp.

### BUG-14 (P1) Thiếu giới hạn độ dài đầu vào

`GenerateItemRequest.topic` và `SpeakingTurnRequest.message` không giới hạn độ dài. Người dùng có thể gửi chuỗi rất dài vào prompt, gây tốn token và rủi ro prompt injection quy mô lớn.

**Sửa `backend/schemas.py`**
- Dòng 776: `    topic: NonEmptyStr` thành `    topic: Annotated[NonEmptyStr, Field(max_length=200)]`
- Dòng 803: `    message: str` thành `    message: Annotated[str, Field(max_length=4000)]`

**Test** (`tests/contract/test_api_routes.py`):
- POST `/api/uc04/generate` với `topic = "a" * 201` phải trả 400 và `error_code == "INVALID_INPUT"`.
- POST lượt Speaking với `message = "a" * 4001` phải trả 400.

Thêm vào `frontend/src/ReadingListeningPage.tsx`: ô nhập chủ đề thêm `maxLength={200}`. Tìm `value={genTopic}`.

> **Chỉ làm khi chủ dự án đồng ý (không tự làm):** `uc04_reading_listening.generate_item` không kiểm tra vai trò, nên giáo viên cũng sinh đề được. Đặc tả không nói rõ. Nếu chủ dự án chốt "chỉ học viên", thêm ở đầu hàm `if actor.role != "learner": raise SecurityError(403, "ACCESS_DENIED", "Chỉ học viên được sinh bài luyện.")`, cùng mẫu với dòng 504 trong tệp đó.

### BUG-15 (P1) Báo cáo lớp hỏng hoàn toàn khi dịch vụ embedding lỗi

**Hiện tượng.** Khi giáo viên mở Báo cáo lớp lúc không có khóa hoặc embedding lỗi, toàn trang báo lỗi "Dịch vụ AI tạm thời gián đoạn". Các số liệu tất định (số bài, điểm trung bình…) vẫn tính được, nhưng bị mất theo.

**Nguyên nhân.** `_cluster_class_weaknesses` (`backend/uc10_report_review.py`, khoảng dòng 1167–1171) gọi `self._llm.embed_texts(...)` không có `try`. Phần gợi ý (`uc10_recommendations`) đã có fallback.

**Sửa.** Thay:

```python
        missing_texts = [r.weakness for r in rows if r.embedding_blob is None]
        missing_vecs = (
            np.asarray(self._llm.embed_texts(missing_texts), dtype=np.float32)
            if missing_texts
            else None
        )
```

bằng:

```python
        missing_texts = [r.weakness for r in rows if r.embedding_blob is None]
        try:
            missing_vecs = (
                np.asarray(self._llm.embed_texts(missing_texts), dtype=np.float32)
                if missing_texts
                else None
            )
        except LLMTransportError:
            # Degrade gracefully: group identical texts (case/space-insensitive) when embeddings are down.
            grouped: dict[tuple[str, str], tuple[set[str], str]] = {}
            for r in rows:
                norm_key = (r.skill, " ".join(r.weakness.lower().split()))
                learners, _text = grouped.setdefault(norm_key, (set(), r.weakness))
                learners.add(r.learner_id)
            ranked = sorted(
                ((len(learners), skill, text) for (skill, _), (learners, text) in grouped.items()),
                key=lambda c: (-c[0], c[1], c[2]),
            )
            return [f"[{skill}] {text}" for _, skill, text in ranked[:5]]
```

`LLMTransportError` đã được import ở dòng 34.

**Test** (`tests/integration/test_uc10_report_review.py`). Dùng `FakeLLMClient` có `embed_texts` ném `LLMTransportError`, bằng cách tạo một lớp con hoặc monkeypatch:

```python
monkeypatch.setattr(llm, "embed_texts", lambda texts: (_ for _ in ()).throw(LLMTransportError("down")))
```

Tạo 2 học viên cùng lớp có weakness giống hệt nhau, `embedding_blob=None`. Gọi `get_class_weekly_report`. Kiểm tra:
- Không ném lỗi.
- `common_weaknesses` chứa đúng chuỗi `[<skill>] <text>`.

---

## P2 — Lỗi nhỏ (làm sau P0 và P1)

| Mã | Vấn đề | Sửa chính xác |
|---|---|---|
| P2-01 | `weekly_hours_limit` nhận 200 giờ/tuần, trong khi một tuần chỉ có 168 giờ | `backend/schemas.py` dòng 531 và 757: `Annotated[float, Field(gt=0)]` thành `Annotated[float, Field(gt=0, le=168)]`. `frontend/src/PlanProgressPage.tsx` dòng 168, sau điều kiện `hours <= 0`: thêm nhánh `if (hours > 168)` trả lỗi "Số giờ học mỗi tuần không thể vượt quá 168 giờ." (cùng cấu trúc với lỗi hiện có của trường này). Thêm test cho `validateGoals`. |
| P2-02 | Tải lại trang thì tài khoản demo quay về `learner_a1` | `App.tsx`: trong `handleSelectAccount`, sau `setActiveAccount(selected);` thêm `try { window.localStorage.setItem("ila.demoUser", selected.user_id); } catch { /* storage disabled */ }`. Trong `bootstrap`, thay `const initial = list.find((acc) => acc.role === "learner") ?? list[0];` bằng: `let saved: string \| null = null; try { saved = window.localStorage.getItem("ila.demoUser"); } catch { saved = null; }`, rồi `const initial = list.find((acc) => acc.user_id === saved) ?? list.find((acc) => acc.role === "learner") ?? list[0];` (bỏ dấu `\` khi viết code). |
| P2-03 | "Mức độ hiện tại" vẫn hiện ở phần Writing/Speaking của bài đầu vào | `PlacementPage.tsx` dòng 747: đổi `{session.current_item?.difficulty ? (` thành `{session.current_item?.difficulty && (session.current_phase === "reading" \|\| session.current_phase === "listening") ? (` (bỏ dấu `\`). |
| P2-04 | Lịch sử Speaking hiện enum thô "PART1 · #0" và "procedural" | `SpeakingPage.tsx`: thêm `TranscriptTurn` vào import từ `"./api"`. Thêm hằng `const PART_LABEL_VI: Record<TranscriptTurn["part"], string> = { part1: "Part 1", part2: "Part 2", part3: "Part 3" };` và `const TURN_TYPE_VI: Record<TranscriptTurn["turn_type"], string> = { substantive: "Trả lời nội dung", procedural: "Lượt thủ tục" };`. Dòng 438–441: `{turn.part.toUpperCase()} · #{turn.turn_index}` thành `{PART_LABEL_VI[turn.part]} · Lượt {turn.turn_index + 1}`; `<span>{turn.turn_type}</span>` thành `<span>{TURN_TYPE_VI[turn.turn_type]}</span>`. Bỏ class `uppercase` của thẻ `div` cha (dòng 436) để "Lượt" không bị viết hoa toàn bộ. |
| P2-05 | Xem trước điểm điều chỉnh của giáo viên ghi "(Điểm đã được giáo viên duyệt)" khi chưa lưu | `TeacherPage.tsx` dòng 1362: `({DISCLAIMER_TEACHER})` thành `(xem trước, chưa lưu)`. `DISCLAIMER_TEACHER` vẫn dùng ở dòng 1837 và 1839, nên giữ import. |
| P2-06 | Chủ đề hiện dạng slug "ice_harvesting_trade" | `components.tsx`: thêm `export function formatTopicLabel(topic: string): string { const s = topic.replace(/_/g, " ").trim(); return s ? s.charAt(0).toUpperCase() + s.slice(1) : topic; }`. `ReadingListeningPage.tsx` dòng 522: `{it.topic}` thành `{formatTopicLabel(it.topic)}`. Grep `.topic}` trong `WritingPage.tsx`, `SpeakingPage.tsx`, `PlanProgressPage.tsx` và `TeacherPage.tsx`; áp dụng ở chỗ hiển thị slug cho người dùng (không áp dụng cho giá trị gửi API). |
| P2-07 | Hộp xác nhận nộp bài R/L không cảnh báo câu chưa trả lời | `ReadingListeningPage.tsx`, sau `const sections = useMemo(...)` (dòng 318): thêm `const unansweredCount = useMemo(() => { const total = sections.reduce((n, s) => n + s.questions.length, 0); const answered = sections.reduce((n, s) => n + s.questions.filter((q) => (answers[String(q.question_number)] ?? "").trim().length > 0).length, 0); return total - answered; }, [sections, answers]);`. `ConfirmModal` (dòng 766): `description={\`${unansweredCount > 0 ? \`Bạn còn ${unansweredCount} câu chưa trả lời. \` : ""}Sau khi nộp bài, hệ thống sẽ chấm điểm, mở khóa đáp án chuẩn và script Listening (nếu có). Bạn có chắc chắn muốn nộp?\`}` (bỏ dấu `\` khi viết code). |
| P2-08 | Câu `multiple_choice_multi` (R001 câu 25–26, "Choose TWO letters") cho chọn cùng một chữ ở cả 2 câu | Trong vòng render lựa chọn của trang R/L: với `q.question_type === "multiple_choice_multi"`, tính `const siblingAnswers = sec.questions.filter((o) => o.question_type === "multiple_choice_multi" && o.question_number !== q.question_number && o.sectionLabel === q.sectionLabel).map((o) => answers[String(o.question_number)]);`. Disable radio có `optVal` nằm trong `siblingAnswers` (thêm `\|\| siblingAnswers.includes(optVal)` vào `disabled`). Giữ cách chấm không thứ tự của backend. |
| P2-09 | Sửa điểm yếu (PATCH) báo `SCORING_FAILED` khi không có embedding | Không sửa code. Sẽ chạy được khi bật `EMBEDDING_PROVIDER=hash` hoặc `gemini` (mục G). Ghi chú vào README. |
| P2-10 | Nút Trợ lý AI nổi che nội dung cuối trang trên màn hình 375 px | `App.tsx` dòng 149: `className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 sm:py-8"` thành `className="mx-auto w-full max-w-7xl flex-1 px-4 pb-24 pt-6 sm:px-6 sm:py-8"`. |
| P2-11 | UC-05: nếu LLM lỗi lúc giáo viên duyệt (`uc10_report_review.py` dòng 735–738), phần trích xuất điểm yếu thất bại im lặng và không được thử lại | Tối thiểu: khi `extract_and_update_weaknesses` trả `status == "failed"`, ghi một dòng `record_audit_log(..., action="weakness_extraction_failed", target_id=attempt_id, reason=<reason>)`, không ghi nội dung bài. Cơ chế thử lại tự động là việc riêng, cần chủ dự án quyết định. |

---

## G — Thêm nhà cung cấp Groq (ưu tiên) cùng embedding và TTS thay thế

### Bối cảnh và dữ kiện đã kiểm tra trên tài liệu chính thức của Groq (11/12/2026)

- Chat: `POST https://api.groq.com/openai/v1/chat/completions`, header `Authorization: Bearer <GROQ_API_KEY>`, định dạng tương thích OpenAI.
- Structured output: `response_format = {"type": "json_schema", "json_schema": {"name": ..., "strict": true|false, "schema": {...}}}`.
  - `strict: true` chỉ dùng với `openai/gpt-oss-20b`, `openai/gpt-oss-120b` và một số model preview. Chế độ này yêu cầu mọi thuộc tính phải nằm trong `required` và mọi object có `additionalProperties: false`. Schema Pydantic của dự án có trường mặc định, nên **dùng `strict: false`** (best-effort) rồi validate bằng Pydantic.
  - Structured output không dùng chung được với streaming hay tool use.
  - Khi đầu ra sai schema, Groq trả **HTTP 400** với `error.code = "json_validate_failed"`.
- Model production gợi ý:
  - Tier 1: `openai/gpt-oss-20b` (0,17 USD vào / 0,36 USD ra cho 1 triệu token, theo trang models lúc kiểm tra).
  - Tier 2: `openai/gpt-oss-120b` (0,33 / 0,71 USD).
  - Đổi giá trong `.env` nếu Groq thay đổi.
- **Groq không có API embeddings.** Cần giữ Gemini cho embedding, hoặc dùng embedding băm cục bộ (`hash`), không cần khóa.
- TTS: `POST /openai/v1/audio/speech`, body `{"model": "canopylabs/orpheus-v1-english", "voice": "troy", "input": "...", "response_format": "wav"}`.
  - Giọng trong tài liệu: `troy`, `hannah`, `austin`.
  - Giới hạn khoảng 4.000 ký tự mỗi yêu cầu. Giá 22 USD cho 1 triệu ký tự.
  - Chỉ cần TTS khi **sinh bài Listening mới (UC-04)**. File nghe của ngân hàng đề đã có sẵn.

### G-1. `backend/config.py` — thêm cấu hình

Ngay sau dòng `TTS_MODEL_ID: str = "gemini-3.8-flash-lite-tts"` (dòng 91), thêm:

```python
    # Provider routing (Groq support). Text generation, embeddings and TTS are routed independently.
    LLM_PROVIDER: Literal["gemini", "groq"] = "gemini"
    EMBEDDING_PROVIDER: Literal["gemini", "hash"] = "gemini"
    TTS_PROVIDER: Literal["gemini", "groq"] = "gemini"
    GROQ_API_KEY: str = ""
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    GROQ_RESPONSE_FORMAT: Literal["json_schema", "json_object"] = "json_schema"
    GROQ_TTS_MODEL_ID: str = "canopylabs/orpheus-v1-english"
    GROQ_TTS_VOICES: str = "troy,hannah,austin"
```

`Literal` đã được import ở dòng 11. **Không** thêm trường model riêng cho Groq: người dùng đặt `TIER_1_MODEL_ID` và `TIER_2_MODEL_ID` thành ID của Groq trong `.env`. Nhờ vậy `resolve_task_route` và `estimate_cost_usd` giữ nguyên.

### G-2. `backend/llm.py` — lớp lỗi Groq và phân loại retry

1. Ngay sau `class LLMTransportError(Exception): ...` (dòng 49–50), thêm:

```python
class GroqAPIError(Exception):
    """Non-2xx HTTP response from Groq; `code` mirrors google-genai APIError.code for retry routing."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"Groq HTTP {code}: {message}")
        self.code = code
```

2. Trong `_is_retryable_transport_error` (dòng 276), ngay sau khối `if isinstance(exc, (TimeoutError, ...)): return True`, thêm:

```python
    if isinstance(exc, GroqAPIError):
        return exc.code == 429 or exc.code >= 500
```

3. Trong `_is_non_retryable_api_error` (dòng 313), ở đầu thân hàm, thêm:

```python
    if isinstance(exc, GroqAPIError):
        return exc.code != 429 and exc.code < 500
```

### G-3. `backend/llm.py` — lớp `GroqClient`

Đặt ngay sau lớp `GeminiClient` (trước phần `_hash_ngram_embedding`):

```python
# ---------------------------------------------------------------------------
# GroqClient (OpenAI-compatible REST via httpx)
# ---------------------------------------------------------------------------

_GROQ_SCHEMA_NAME_RE = re.compile(r"[^A-Za-z0-9_-]")
GROQ_TTS_MAX_CHUNK_WORDS = 300
GROQ_TTS_MAX_CHARS = 3800


def _groq_wav_to_pcm(audio_bytes: bytes) -> bytes:
    """Return raw PCM frames from a Groq WAV payload, enforcing the app's 24kHz/16-bit/mono format."""
    if not audio_bytes:
        raise LLMTransportError("Groq TTS returned empty audio payload.")
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            params = (wf.getnchannels(), wf.getsampwidth(), wf.getframerate())
            frames = wf.readframes(wf.getnframes())
    except (wave.Error, EOFError) as exc:
        raise LLMTransportError(f"Groq TTS did not return a readable WAV file: {exc}") from exc
    expected = (TTS_CHANNELS, TTS_SAMPLE_WIDTH, TTS_SAMPLE_RATE)
    if params != expected:
        raise LLMTransportError(
            f"Groq TTS WAV format {params} differs from required {expected}; resampling is not implemented."
        )
    if not frames and len(audio_bytes) > 44:
        frames = audio_bytes[44:]
    return frames


class GroqClient:
    """Live client for Groq chat completions (structured JSON) and Orpheus TTS.

    Groq has no embeddings endpoint: embed_texts raises LLMTransportError, so
    build_llm_client() pairs GroqClient with GeminiClient or HashEmbeddingClient for vectors.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.Client | None = None,
        *,
        sleep_fn: Callable[[float], None] = time.sleep,
        retry_base_delay_seconds: float = 1.0,
    ) -> None:
        self.settings = settings or get_settings()
        self._http = http_client
        self._sleep_fn = sleep_fn
        self._retry_base_delay = retry_base_delay_seconds

    # Same bounded retry policy as GeminiClient (it only touches settings/_sleep_fn/_retry_base_delay).
    _call_with_retry = GeminiClient._call_with_retry

    def _get_http(self) -> httpx.Client:
        if self._http is not None:
            return self._http
        api_key = self.settings.GROQ_API_KEY.strip()
        if not api_key:
            raise LLMTransportError("GROQ_API_KEY is missing; configure .env before live calls.")
        self._http = httpx.Client(
            base_url=self.settings.GROQ_BASE_URL.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx.Timeout(float(self.settings.LLM_TIMEOUT_SECONDS), connect=10.0),
        )
        return self._http

    @staticmethod
    def _raise_for_status(resp: httpx.Response) -> None:
        if resp.status_code < 400:
            return
        try:
            body = resp.json()
            err = body.get("error") if isinstance(body, dict) else None
        except ValueError:
            err = None
        err = err if isinstance(err, dict) else {}
        code_name = str(err.get("code") or "")
        message = str(err.get("message") or resp.text[:300])
        if resp.status_code == 400 and code_name == "json_validate_failed":
            # Output did not match the schema: BoundedSelfCorrection retries ValueError with feedback.
            raise ValueError(f"Groq structured output failed validation: {message}")
        retry_after = resp.headers.get("retry-after")
        if retry_after:
            # Parsed by _extract_retry_delay_seconds ("retry in Ns").
            message = f"{message} (retry in {retry_after}s)"
        raise GroqAPIError(resp.status_code, message)

    def generate_structured(
        self,
        call_key: str,
        system_prefix: str,
        user_content: str,
        response_schema: type[TModel],
        temperature: float | None = None,
    ) -> tuple[TModel, TokenUsage, int]:
        """Generate JSON validated against response_schema via Groq chat completions."""
        model_id, default_temp = self.settings.resolve_task_route(call_key)
        effective_temp = default_temp if temperature is None else temperature
        http = self._get_http()
        schema = response_schema.model_json_schema()

        if self.settings.GROQ_RESPONSE_FORMAT == "json_object":
            system_text = (
                f"{system_prefix}\n\nReturn exactly one JSON object that validates against this JSON Schema:\n"
                f"{json.dumps(schema, ensure_ascii=False)}"
            )
            response_format: dict[str, Any] = {"type": "json_object"}
        else:
            system_text = system_prefix
            response_format = {
                "type": "json_schema",
                "json_schema": {
                    "name": _GROQ_SCHEMA_NAME_RE.sub("_", response_schema.__name__)[:64] or "response",
                    "strict": False,
                    "schema": schema,
                },
            }

        payload: dict[str, Any] = {
            "model": model_id,
            "messages": [
                {"role": "system", "content": system_text},
                {"role": "user", "content": user_content},
            ],
            "temperature": effective_temp,
            "response_format": response_format,
        }

        def _post() -> dict[str, Any]:
            resp = http.post("/chat/completions", json=payload)
            self._raise_for_status(resp)
            return resp.json()

        t0 = time.perf_counter()
        data = self._call_with_retry(_post, label=f"generate_structured({call_key})")
        latency_ms = int((time.perf_counter() - t0) * 1000)

        choices = data.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("LLM returned empty response for structured output.")
        parsed = response_schema.model_validate_json(content)

        usage_raw = data.get("usage") or {}
        tokens_in = int(usage_raw.get("prompt_tokens") or 0)
        tokens_out = int(usage_raw.get("completion_tokens") or 0)
        cached_tokens = int((usage_raw.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
        usage = TokenUsage(
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cached_tokens=cached_tokens,
            model_id=model_id,
            estimated_cost_usd=self.settings.estimate_cost_usd(call_key, tokens_in, tokens_out),
        )
        return parsed, usage, latency_ms

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        raise LLMTransportError(
            "Groq has no embeddings API; set EMBEDDING_PROVIDER=gemini or EMBEDDING_PROVIDER=hash."
        )

    def _call_tts(self, text: str, voice: str) -> bytes:
        http = self._get_http()
        payload = {
            "model": self.settings.GROQ_TTS_MODEL_ID,
            "voice": voice,
            "input": text,
            "response_format": "wav",
        }

        def _post() -> bytes:
            resp = http.post("/audio/speech", json=payload, timeout=float(self.settings.TTS_TIMEOUT_SECONDS))
            self._raise_for_status(resp)
            return resp.content

        return _groq_wav_to_pcm(self._call_with_retry(_post, label="synthesize_speech(groq)"))

    def synthesize_speech(
        self,
        script_text: str,
        speakers: Sequence[str] | None,
        output_path: str | Path,
    ) -> Path:
        """Synthesize Listening audio per speaker turn (Groq has no multi-speaker request)."""
        cleaned = canonicalize_text(script_text).strip()
        if not cleaned:
            raise ValueError("script_text must be non-empty.")
        voices = [v.strip() for v in self.settings.GROQ_TTS_VOICES.split(",") if v.strip()] or ["troy"]
        speaker_list = list(dict.fromkeys(s.strip() for s in (speakers or []) if s and s.strip()))

        segments: list[tuple[str, str]] = []
        if len(speaker_list) >= 2:
            voice_map = {spk: voices[idx % len(voices)] for idx, spk in enumerate(speaker_list)}
            for spk, body in _parse_speaker_turns(cleaned, speaker_list):
                segments.append((voice_map.get(spk, voices[0]), body))
        else:
            only_speaker = speaker_list[0] if speaker_list else None
            segments.append((voices[0], _strip_single_speaker_prefix(cleaned, only_speaker)))

        pcm_segments: list[bytes] = []
        for voice, body in segments:
            for chunk in _split_long_text_by_words(body, max_words=GROQ_TTS_MAX_CHUNK_WORDS):
                pieces = (
                    [chunk]
                    if len(chunk) <= GROQ_TTS_MAX_CHARS
                    else _split_long_text_by_words(chunk, max_words=GROQ_TTS_MAX_CHUNK_WORDS // 3)
                )
                for piece in pieces:
                    if piece.strip():
                        pcm_segments.append(self._call_tts(piece, voice))

        if not pcm_segments:
            raise ValueError("No speakable content found in script_text.")
        return _write_wav_atomic(_silence_pcm_bytes(TTS_SILENCE_MS).join(pcm_segments), output_path)
```

Thêm `import json` vào khối import chuẩn của `llm.py`, đặt sau `import io` theo thứ tự chữ cái. `httpx`, `wave`, `io`, `re`, `time` và `numpy` đã được import sẵn.

### G-4. `backend/llm.py` — embedding cục bộ, client tổng hợp và hàm dựng

Đặt sau lớp `FakeLLMClient`, ở cuối tệp:

```python
# ---------------------------------------------------------------------------
# Provider routing: HashEmbeddingClient, CompositeLLMClient, build_llm_client
# ---------------------------------------------------------------------------


class HashEmbeddingClient:
    """Offline deterministic lexical embeddings (no API key). Only embed_texts is supported.

    Thresholds (plagiarism 0.80, dedup 0.90, weakness merge 0.82) were calibrated on Gemini
    embeddings; hash vectors still catch near-verbatim copies but merge fewer paraphrases.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def generate_structured(
        self,
        call_key: str,
        system_prefix: str,
        user_content: str,
        response_schema: type[TModel],
        temperature: float | None = None,
    ) -> tuple[TModel, TokenUsage, int]:
        raise LLMTransportError("HashEmbeddingClient cannot generate text; configure LLM_PROVIDER.")

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        dim = self.settings.EMBEDDING_DIM
        if not texts:
            return np.zeros((0, dim), dtype=np.float32)
        return np.vstack([_hash_ngram_embedding(t, dim) for t in texts]).astype(np.float32, copy=False)

    def synthesize_speech(
        self,
        script_text: str,
        speakers: Sequence[str] | None,
        output_path: str | Path,
    ) -> Path:
        raise LLMTransportError("HashEmbeddingClient cannot synthesize speech; configure TTS_PROVIDER.")


class CompositeLLMClient:
    """Routes each capability (text / embeddings / TTS) to its configured provider."""

    def __init__(
        self,
        *,
        text: LLMClientProtocol,
        embed: LLMClientProtocol,
        tts: LLMClientProtocol,
    ) -> None:
        self._text = text
        self._embed = embed
        self._tts = tts

    def generate_structured(
        self,
        call_key: str,
        system_prefix: str,
        user_content: str,
        response_schema: type[TModel],
        temperature: float | None = None,
    ) -> tuple[TModel, TokenUsage, int]:
        return self._text.generate_structured(
            call_key, system_prefix, user_content, response_schema, temperature
        )

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        return self._embed.embed_texts(texts)

    def synthesize_speech(
        self,
        script_text: str,
        speakers: Sequence[str] | None,
        output_path: str | Path,
    ) -> Path:
        return self._tts.synthesize_speech(script_text, speakers, output_path)


def build_llm_client(settings: Settings | None = None) -> LLMClientProtocol:
    """Build the live client from LLM_PROVIDER / EMBEDDING_PROVIDER / TTS_PROVIDER (keys checked lazily)."""
    cfg = settings or get_settings()
    if (cfg.LLM_PROVIDER, cfg.EMBEDDING_PROVIDER, cfg.TTS_PROVIDER) == ("gemini", "gemini", "gemini"):
        return GeminiClient(settings=cfg)
    gemini = GeminiClient(settings=cfg)
    groq = GroqClient(settings=cfg)
    text: LLMClientProtocol = groq if cfg.LLM_PROVIDER == "groq" else gemini
    embed: LLMClientProtocol = HashEmbeddingClient(settings=cfg) if cfg.EMBEDDING_PROVIDER == "hash" else gemini
    tts: LLMClientProtocol = groq if cfg.TTS_PROVIDER == "groq" else gemini
    return CompositeLLMClient(text=text, embed=embed, tts=tts)
```

`GeminiClient` và `GroqClient` chỉ kiểm tra khóa ở lần gọi đầu tiên, nên khởi tạo khi không dùng đến vẫn an toàn.

Cập nhật docstring dòng 1 của tệp thành `"""Gemini/Groq LLM, embedding and TTS clients, provider routing and the offline FakeLLMClient."""`.

### G-5. Nối dây ở các nơi tạo client

| Tệp | Hiện tại | Thay bằng |
|---|---|---|
| `backend/app.py` dòng 58 | `from backend.llm import GeminiClient, LLMClientProtocol, LLMTransportError` | `from backend.llm import LLMClientProtocol, LLMTransportError, build_llm_client` |
| `backend/app.py` dòng 321 | `... else GeminiClient(settings=cfg)` | `... else build_llm_client(cfg)` |
| `scripts/prepare_assets.py` dòng 46 | `from backend.llm import GeminiClient, LLMClientProtocol` | `from backend.llm import LLMClientProtocol, build_llm_client` |
| `scripts/prepare_assets.py` dòng 382 | `client = embedder or GeminiClient(settings=settings)` | `client = embedder or build_llm_client(settings)` |
| `scripts/prepare_assets.py` dòng 436 | `client = tts_client or GeminiClient(settings=settings)` | `client = tts_client or build_llm_client(settings)` |
| `evals/run_all.py` dòng 58 | import `GeminiClient` | thêm `build_llm_client` vào import; bỏ `GeminiClient` nếu không còn dùng |
| `evals/run_all.py` dòng 1846 | `GeminiClient(settings=cfg) if live else ...` | `build_llm_client(cfg) if live else ...` |
| `evals/run_all.py` dòng 2045 | `GeminiClient(settings=sec_cfg),` | `build_llm_client(sec_cfg),` |
| `tests/integration/test_live_smoke.py` dòng 30–35 | chỉ kiểm tra `GEMINI_API_KEY` | nếu `cfg.LLM_PROVIDER == "groq"`: skip khi `GROQ_API_KEY` rỗng, rồi `return build_llm_client(cfg)`. Ngược lại giữ logic cũ. Đổi kiểu trả về của fixture thành `LLMClientProtocol`. Các test embedding/TTS trong tệp phải skip đúng theo `EMBEDDING_PROVIDER` và `TTS_PROVIDER` (ví dụ không test TTS Gemini khi `TTS_PROVIDER=groq` mà thiếu `GEMINI_API_KEY`). |

Sau khi sửa, `grep -rn "GeminiClient(" backend scripts evals` chỉ còn kết quả trong `backend/llm.py`.

### G-6. Test cho Groq (`tests/unit/test_llm.py`, không gọi mạng thật)

Thêm vào import: `import json`, `import httpx`, cùng `GroqClient`, `GroqAPIError`, `HashEmbeddingClient`, `CompositeLLMClient` và `build_llm_client` từ `backend.llm`.

```python
class _GroqOut(BaseModel):
    band: float
    note: str


def _groq_cfg(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "_env_file": None,
        "LLM_PROVIDER": "groq",
        "GROQ_API_KEY": "gsk_test_key",
        "TIER_1_MODEL_ID": "openai/gpt-oss-20b",
        "TIER_2_MODEL_ID": "openai/gpt-oss-120b",
    }
    base.update(overrides)
    return Settings(**base)


def _groq_client(cfg: Settings, handler: Any, sleeps: list[float] | None = None) -> GroqClient:
    http = httpx.Client(
        base_url=cfg.GROQ_BASE_URL,
        headers={"Authorization": f"Bearer {cfg.GROQ_API_KEY}"},
        transport=httpx.MockTransport(handler),
    )
    return GroqClient(
        settings=cfg,
        http_client=http,
        sleep_fn=(sleeps.append if sleeps is not None else (lambda _s: None)),
        retry_base_delay_seconds=0.5,
    )


def _ok(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        },
    )


def test_groq_generate_structured_sends_json_schema_and_parses_usage() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return _ok('{"band": 6.5, "note": "ok"}')

    cfg = _groq_cfg()
    out, usage, _lat = _groq_client(cfg, handler).generate_structured("uc01_writing_diag", "SYS", "USER", _GroqOut)
    assert out == _GroqOut(band=6.5, note="ok")
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer gsk_test_key"
    assert seen["body"]["model"] == "openai/gpt-oss-20b"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "SYS"}
    rf = seen["body"]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["name"] == "_GroqOut"
    assert rf["json_schema"]["strict"] is False
    assert (usage.tokens_in, usage.tokens_out, usage.model_id) == (100, 20, "openai/gpt-oss-20b")


def test_groq_retries_429_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "2"}, json={"error": {"message": "rate limited"}})
        return _ok('{"band": 7.0, "note": "x"}')

    sleeps: list[float] = []
    out, _u, _l = _groq_client(_groq_cfg(), handler, sleeps).generate_structured(
        "uc01_writing_diag", "S", "U", _GroqOut
    )
    assert out.band == 7.0 and calls["n"] == 2 and len(sleeps) == 1 and sleeps[0] >= 2.0


def test_groq_401_fails_fast_without_leaking_key() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, json={"error": {"message": "Invalid API Key", "code": "invalid_api_key"}})

    with pytest.raises(LLMTransportError) as excinfo:
        _groq_client(_groq_cfg(), handler).generate_structured("uc01_writing_diag", "S", "U", _GroqOut)
    assert calls["n"] == 1
    assert "401" in str(excinfo.value) and "gsk_test_key" not in str(excinfo.value)


def test_groq_json_validate_failed_raises_value_error_for_self_correction() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "bad json", "code": "json_validate_failed"}})

    with pytest.raises(ValueError):
        _groq_client(_groq_cfg(), handler).generate_structured("uc01_writing_diag", "S", "U", _GroqOut)


def test_groq_missing_key_raises_transport_error() -> None:
    with pytest.raises(LLMTransportError, match="GROQ_API_KEY is missing"):
        GroqClient(settings=_groq_cfg(GROQ_API_KEY="")).generate_structured("uc01_writing_diag", "S", "U", _GroqOut)


def test_build_llm_client_routes_providers() -> None:
    default = build_llm_client(Settings(_env_file=None))
    assert type(default).__name__ == "GeminiClient"

    cfg = _groq_cfg(EMBEDDING_PROVIDER="hash")
    client = build_llm_client(cfg)
    assert isinstance(client, CompositeLLMClient)
    assert isinstance(client, LLMClientProtocol)
    vecs = client.embed_texts(["the cat sat", ""])
    assert vecs.shape == (2, cfg.EMBEDDING_DIM)
    assert abs(float(np.linalg.norm(vecs[0])) - 1.0) < 1e-5


def test_groq_tts_uses_one_voice_per_speaker_and_writes_24k_wav(tmp_path: Path) -> None:
    voices: list[str] = []

    def wav_bytes() -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24_000)
            wf.writeframes(b"\x00\x01" * 240)
        return buf.getvalue()

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path.endswith("/audio/speech") and body["response_format"] == "wav"
        voices.append(body["voice"])
        return httpx.Response(200, content=wav_bytes(), headers={"content-type": "audio/wav"})

    out = _groq_client(_groq_cfg(TTS_PROVIDER="groq"), handler).synthesize_speech(
        "Speaker 1: Hello there.\nSpeaker 2: Hi, how can I help?", ["Speaker 1", "Speaker 2"], tmp_path / "o.wav"
    )
    assert voices == ["troy", "hannah"]
    with wave.open(str(out), "rb") as wf:
        assert (wf.getnchannels(), wf.getsampwidth(), wf.getframerate()) == (1, 2, 24_000)
```

Nếu `Settings(**base)` không nhận `_env_file` trong dict, dùng `Settings(_env_file=None, **{k: v for k, v in base.items() if k != "_env_file"})`.

### G-7. Cập nhật lời giới thiệu chính sách AI (frontend)

- `frontend/src/SiteFooter.tsx` dòng 208–209, thay 2 câu bằng:
  - `"Ứng dụng dùng mô hình ngôn ngữ lớn của bên thứ ba (Google Gemini hoặc Groq, tùy cấu hình máy chủ) để chấm Writing và Speaking, sinh đề luyện, tạo âm thanh Listening và trả lời trong Trợ lý hội thoại.",`
  - `"Khi ứng dụng được cấu hình khóa API, nội dung bài làm cần chấm được gửi tới nhà cung cấp mô hình đã cấu hình (Google Gemini hoặc Groq) để xử lý.",`
- `frontend/src/LandingPage.tsx` dòng 510: `"Các mô hình Google Gemini, chạy sau …"` thành `"Các mô hình ngôn ngữ lớn (Google Gemini hoặc Groq, tùy cấu hình), chạy sau …"`. Giữ nguyên phần còn lại của câu.

### G-8. `.env.example` — thay toàn bộ nội dung bằng

```dotenv
# ---- Chọn nhà cung cấp -------------------------------------------------
# LLM_PROVIDER: gemini | groq          (chấm bài, sinh đề, trợ lý)
# EMBEDDING_PROVIDER: gemini | hash    (Groq không có embeddings; "hash" chạy offline, không cần khóa)
# TTS_PROVIDER: gemini | groq          (chỉ cần khi sinh bài Listening mới ở UC-04)
LLM_PROVIDER=gemini
EMBEDDING_PROVIDER=gemini
TTS_PROVIDER=gemini

# ---- Google Gemini -----------------------------------------------------
GEMINI_API_KEY=
TIER_1_MODEL_ID=gemini-3.5-flash-lite
TIER_2_MODEL_ID=gemini-3.8-flash
EMBEDDING_MODEL_ID=gemini-embedding-2
EMBEDDING_DIM=768
TTS_MODEL_ID=gemini-3.8-flash-lite-tts

# ---- Groq (bỏ dấu # để dùng) ------------------------------------------
# GROQ_API_KEY=
# LLM_PROVIDER=groq
# TIER_1_MODEL_ID=openai/gpt-oss-20b
# TIER_2_MODEL_ID=openai/gpt-oss-120b
# TIER_1_INPUT_PRICE_PER_1M=0.17
# TIER_1_OUTPUT_PRICE_PER_1M=0.36
# TIER_2_INPUT_PRICE_PER_1M=0.33
# TIER_2_OUTPUT_PRICE_PER_1M=0.71
# GROQ_RESPONSE_FORMAT=json_schema     # đổi sang json_object nếu Groq từ chối schema
# TTS_PROVIDER=groq
# GROQ_TTS_MODEL_ID=canopylabs/orpheus-v1-english
# GROQ_TTS_VOICES=troy,hannah,austin

# ---- Embedding offline (không cần khóa) -------------------------------
# EMBEDDING_PROVIDER=hash
# EMBEDDING_MODEL_ID=hash-ngram-v1     # phải đổi để chỉ mục knowledge_index.npz được đánh dấu đúng
```

Không đặt giá trị khóa thật vào tệp mẫu. `.env` đã có trong `.gitignore`.

### G-9. Nghiệm thu phần Groq

1. `pytest tests/unit/test_llm.py -q` xanh, không có lời gọi mạng thật.
2. `pytest -m "not live_api"` xanh. Chỉ chạy sau khi ổ C: còn đủ chỗ trống.
3. Có `.env` với `LLM_PROVIDER=groq`, `EMBEDDING_PROVIDER=hash`, `EMBEDDING_MODEL_ID=hash-ngram-v1` và khóa Groq thật. Chạy `python scripts/prepare_assets.py --index`, khởi động backend, rồi thử:
   - Chấm một bài Writing (UC-02).
   - Chấm hội đồng (UC-07).
   - Một lượt Speaking (UC-03).
   - Sinh đề Reading (UC-04).
   - Báo cáo lớp của `teacher_ha`.
   - Trợ lý hội thoại.

   Tất cả phải trả kết quả, không báo "Dịch vụ AI tạm thời gián đoạn".
4. Nếu Groq trả 400 liên quan đến schema (không phải `json_validate_failed`), đặt `GROQ_RESPONSE_FORMAT=json_object` và thử lại.
5. Sinh đề Listening chỉ chạy khi có TTS: `TTS_PROVIDER=groq`, hoặc `gemini` kèm `GEMINI_API_KEY`. Nếu Groq trả WAV khác 24 kHz/16-bit/mono, lỗi sẽ ghi rõ định dạng nhận được. Khi đó báo lại cho chủ dự án, không tự viết bộ chuyển mẫu.

---

## DOC — Cập nhật tài liệu (bắt buộc theo `constitution.md` khi lệch đặc tả)

- **DOC-1 `AGENTS.md` dòng 24 và 28–29:**
  - Sửa "kết nối … Google Gemini API (`google-genai`)" thành "kết nối Google Gemini API (`google-genai`) hoặc Groq (REST tương thích OpenAI qua `httpx`), chọn bằng `LLM_PROVIDER` / `EMBEDDING_PROVIDER` / `TTS_PROVIDER`".
  - Danh sách `frontend/src/` hiện ghi "`11` tệp phẳng". Cập nhật thành danh sách thực tế: `main.tsx`, `App.tsx`, `api.ts`, `textParity.ts`, `components.tsx`, `motion.ts`, `PlacementPage.tsx`, `ReadingListeningPage.tsx`, `WritingPage.tsx`, `SpeakingPage.tsx`, `PlanProgressPage.tsx`, `TeacherPage.tsx`, `LandingPage.tsx`, `LandingBento.tsx`, `LandingFx.tsx`, `LandingHeroScene.tsx`, `AgentBots.tsx`, `SiteFooter.tsx`, kèm các tệp `*.test.ts(x)`.
  - Mục `llm.py` trong chuỗi DAG thêm `GroqClient`, `HashEmbeddingClient`, `CompositeLLMClient` và `build_llm_client`.
- **DOC-2 `plan.md` mục 3.3** ("Khách hàng Gemini & TTS"): thêm tiểu mục "GroqClient" tóm tắt G-1 đến G-5. Ghi rõ:
  - Groq không có embeddings.
  - Ngưỡng tương đồng hiệu chỉnh trên Gemini, nên chế độ `hash` chỉ bắt được sao chép gần nguyên văn.
- **DOC-3 `README.md`:**
  - Mục yêu cầu môi trường hiện nói chỉ cần `GEMINI_API_KEY`. Thêm hướng dẫn Groq ngắn gọn, giống mục G-8.
  - Thêm câu "Sau khi đổi `EMBEDDING_PROVIDER` hoặc `EMBEDDING_MODEL_ID`, chạy lại `python scripts/prepare_assets.py --index`".

---

## Lệnh kiểm tra cuối (chạy sau khi đã giải phóng ổ C:)

```powershell
.venv\Scripts\python -m pytest -m "not live_api" -q
```

```powershell
cd frontend; npx tsc --noEmit; npx vitest run; npm run build; cd ..
```

```powershell
.venv\Scripts\python -m evals.run_all --version v2 --compare v1 --output-dir evals/reports --mock
```

Mốc trước khi sửa (đã chạy lúc kiểm thử):
- `pytest tests/unit --deselect tests/unit/test_evals.py`: 162 passed.
- Vitest: 46 passed / 7 files.
- Lần chạy pytest đầy đủ trước đó: 470 passed, 4 skipped. Test `test_run_all_cli_mock_generates_v1_vs_v2_reports_and_7_sanitized_traces` lỗi do **hết dung lượng ổ đĩa**, không phải lỗi code.

Sau khi sửa, mọi số liệu trên phải giữ nguyên hoặc tăng, tức là thêm test mới, không có test đỏ.
