import type { ReactElement } from "react";
import type { NavTab } from "./components";
import { ArrowIcon, Reveal, SplitText, useSpotlight } from "./LandingFx";

/**
 * Skills bento (landing page). Each tile pairs the real feature description with a small,
 * looping illustration of the product screen (sample content, labelled "Minh họa").
 * Illustrations are aria-hidden: the tile text carries the information.
 * Every loop is pure CSS (index.css: .wd-*, .sp-*, .rl-*, .pl-*) and stops under reduced motion.
 */

function DemoTag() {
  return (
    <span className="absolute right-3 top-3 rounded-md bg-white/90 px-2 py-0.5 text-[11px] font-semibold text-muted ring-1 ring-line">
      Minh họa
    </span>
  );
}

function WritingDemo() {
  return (
    <div aria-hidden="true" className="relative grid gap-4 rounded-2xl bg-paper p-5 ring-1 ring-line lg:grid-cols-[1.4fr_1fr]">
      <DemoTag />
      <div>
        <p className="pr-14 text-[14px] leading-relaxed text-ink">
          Many people believe that <span className="wd-hl wd-hl-1">university education should be free</span>. However,{" "}
          <span className="wd-hl wd-hl-2">the cost of tuition fees are</span> rising every year, so governments must
          act.
        </p>
        <div className="relative mt-3 h-[4.5rem]">
          <div className="wd-note wd-note-1">
            <span className="font-semibold text-accent">Task Response</span>
            <span className="text-muted"> · luận điểm rõ, cần thêm ví dụ cụ thể</span>
          </div>
          <div className="wd-note wd-note-2">
            <span className="font-semibold text-[#b4441f]">Grammatical Range & Accuracy</span>
            <span className="text-muted"> · chủ ngữ số ít: “are” → “is”</span>
          </div>
        </div>
      </div>
      <ul className="space-y-2.5 self-center text-[13px] lg:mt-6">
        {[
          ["Task Response", 6.5],
          ["Coherence & Cohesion", 6.0],
          ["Lexical Resource", 6.5],
          ["Grammatical Range & Accuracy", 6.0],
        ].map(([name, band], idx) => (
          <li key={name as string}>
            <div className="flex justify-between gap-2 text-muted">
              <span>{name}</span>
              <span className="font-semibold text-ink tabular-nums">{(band as number).toFixed(1)}</span>
            </div>
            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-white ring-1 ring-line">
              <div
                className="wd-bar h-full rounded-full [background-image:var(--gradient-band)]"
                style={{ width: `${(((band as number) - 4) / 5) * 100}%`, animationDelay: `${idx * 120}ms` }}
              />
            </div>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl bg-white px-4 py-3 ring-1 ring-line lg:col-span-2">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-wide text-muted">Điểm ước lượng</div>
          <div className="text-xl font-extrabold tracking-tight text-ink tabular-nums">Band 6.5</div>
        </div>
        <div className="flex min-w-[10rem] flex-1 items-center gap-2 text-[11px] font-semibold text-muted tabular-nums">
          4.0
          <div className="relative h-2 flex-1 overflow-hidden rounded-full bg-subtle">
            <div
              className="wd-bar h-full rounded-full [background-image:var(--gradient-band)]"
              style={{ width: "50%", backgroundSize: "200% 100%", animationDelay: "500ms" }}
            />
          </div>
          9.0
        </div>
        <span className="rounded-full bg-accent-soft px-2.5 py-1 text-[11px] font-semibold text-accent">AI ước lượng</span>
      </div>
    </div>
  );
}

function SpeakingDemo() {
  return (
    <div aria-hidden="true" className="relative space-y-3 rounded-2xl bg-paper p-5 ring-1 ring-line">
      <DemoTag />
      <div className="flex items-start gap-3 pr-14">
        <svg viewBox="0 0 44 44" className="h-11 w-11 shrink-0 -rotate-90">
          <circle cx="22" cy="22" r="18" fill="none" stroke="#d6e0ee" strokeWidth="4" />
          <circle className="sp-ring" cx="22" cy="22" r="18" fill="none" stroke="#2f7be0" strokeWidth="4" strokeLinecap="round" pathLength={1} />
        </svg>
        <div>
          <div className="text-[12px] font-semibold text-accent">Cue Card · 60 giây chuẩn bị</div>
          <p className="mt-0.5 text-[14px] font-semibold leading-snug text-ink">
            Describe a public space in your city that you often visit.
          </p>
        </div>
      </div>
      <div className="sp-bubble sp-bubble-q max-w-[90%] rounded-2xl rounded-bl-md bg-white px-3.5 py-2 text-[13px] text-ink ring-1 ring-line">
        <span className="font-semibold text-accent">Part 3 · </span>Why do cities need more public spaces?
      </div>
      <div className="sp-bubble sp-bubble-a ml-auto w-fit rounded-2xl rounded-br-md bg-navy px-3.5 py-2.5 text-white">
        <span className="inline-flex gap-1">
          <span className="bot-dot inline-block h-1.5 w-1.5 rounded-full bg-white" />
          <span className="bot-dot bot-dot-2 inline-block h-1.5 w-1.5 rounded-full bg-white" />
          <span className="bot-dot bot-dot-3 inline-block h-1.5 w-1.5 rounded-full bg-white" />
        </span>
      </div>
    </div>
  );
}

function ReadingListeningDemo() {
  return (
    <div aria-hidden="true" className="relative space-y-3 rounded-2xl bg-paper p-5 ring-1 ring-line">
      <DemoTag />
      <div className="flex items-center gap-3 pr-14">
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-navy text-white">
          <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="currentColor">
            <path d="M8 5v14l11-7z" />
          </svg>
        </span>
        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white ring-1 ring-line">
          <div className="rl-audio h-full rounded-full bg-[#2f7be0]" />
        </div>
        <span className="text-[12px] font-semibold text-muted tabular-nums">Part 2</span>
      </div>
      <p className="text-[14px] font-medium leading-snug text-ink">The museum’s digital archive opened before 2019.</p>
      <div className="grid grid-cols-3 gap-2 text-center text-[12px] font-bold">
        <span className="rl-opt rl-opt-1 rounded-lg bg-white py-2 text-muted ring-1 ring-line">TRUE</span>
        <span className="rl-opt rl-opt-2 rounded-lg bg-white py-2 text-muted ring-1 ring-line">FALSE</span>
        <span className="rl-opt rl-opt-3 rounded-lg bg-white py-2 text-muted ring-1 ring-line">NOT GIVEN</span>
      </div>
      <p className="rl-explain text-[12.5px] leading-snug text-muted">
        <span className="font-semibold text-[#15803d]">Đúng · </span>Đoạn văn không nhắc tới năm mở cửa của kho lưu trữ.
      </p>
    </div>
  );
}

function PlanReportDemo() {
  const tasks = [
    "Viết lại thân bài Task 2 · 30 phút",
    "10 câu True / False / Not Given · 20 phút",
    "Trả lời 6 câu Speaking Part 1 · 15 phút",
    "Ôn collocation chủ đề môi trường · 15 phút",
  ];
  const weeks = [
    ["Tuần 1", 5.5],
    ["Tuần 2", 6.0],
    ["Tuần 3", 6.0],
    ["Tuần 4", 6.5],
  ] as const;
  return (
    <div aria-hidden="true" className="relative grid gap-4 rounded-2xl bg-paper p-5 ring-1 ring-line md:grid-cols-[1.25fr_1fr]">
      <DemoTag />
      <div>
        <div className="flex items-center justify-between pr-16 text-[12px] font-semibold text-muted">
          <span>Kế hoạch tuần này</span>
        </div>
        <ul className="mt-2.5 space-y-2">
          {tasks.map((task, idx) => (
            <li key={task} className="flex items-center gap-2.5 text-[13px] text-ink">
              <span className={`pl-box pl-box-${idx + 1} flex h-5 w-5 shrink-0 items-center justify-center rounded-md ring-1 ring-line`}>
                <svg viewBox="0 0 16 16" className="h-3.5 w-3.5">
                  <path className="pl-check" d="M3.5 8.5l3 3 6-7" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" pathLength={1} />
                </svg>
              </span>
              {task}
            </li>
          ))}
        </ul>
        <div className="mt-3 h-2 overflow-hidden rounded-full bg-white ring-1 ring-line">
          <div className="pl-progress h-full w-full origin-left rounded-full [background-image:var(--gradient-action)]" />
        </div>
      </div>
      <div className="rounded-xl bg-white p-3.5 ring-1 ring-line">
        <div className="flex items-center justify-between text-[12px] font-semibold">
          <span className="text-muted">Báo cáo tuần</span>
          <span className="rounded-md bg-accent-soft px-1.5 py-0.5 text-[11px] text-accent">Bản xem trước</span>
        </div>
        <div className="mt-3 flex items-end justify-between gap-2">
          {weeks.map(([label, band], idx) => (
            <div key={label} className="flex flex-1 flex-col items-center gap-1">
              {/* Fixed-height track: bar heights are band / 9, so the chart starts at zero. */}
              <div className="flex h-24 w-full flex-col items-center justify-end gap-1">
                <span className="text-[11px] font-semibold text-ink tabular-nums">{band.toFixed(1)}</span>
                <div
                  className="pl-col w-7 rounded-t-md rounded-b-sm [background-image:var(--gradient-action)]"
                  style={{ height: `${(band / 9) * 75}%`, animationDelay: `${idx * 140}ms` }}
                />
              </div>
              <span className="text-[10.5px] text-muted">{label}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

const TILES: Array<{
  key: string;
  name: string;
  summary: string;
  tab: NavTab;
  action: string;
  span: string;
  demo: () => ReactElement;
}> = [
  {
    key: "writing",
    name: "Writing",
    summary:
      "Chấm theo 4 tiêu chí IELTS, mỗi nhận xét trỏ đúng câu trong bài. Chọn chấm tiêu chuẩn hoặc Hội đồng 2 giám khảo có Moderator; Task 1 có biểu đồ và bảng số liệu đi kèm đề.",
    tab: "writing",
    action: "Luyện Writing",
    span: "md:col-span-2 lg:col-span-2",
    demo: WritingDemo,
  },
  {
    key: "speaking",
    name: "Speaking",
    summary:
      "Phòng thi thử theo đúng 3 phần: Part 1, Cue Card Part 2 với 60 giây chuẩn bị, Part 3 hỏi sâu theo ý bạn vừa trả lời. Hiện trả lời bằng văn bản.",
    tab: "speaking",
    action: "Luyện Speaking",
    span: "",
    demo: SpeakingDemo,
  },
  {
    key: "rl",
    name: "Reading & Listening",
    summary:
      "Đề từ ngân hàng có sẵn hoặc sinh mới qua kiểm duyệt 2 lớp. Listening có âm thanh; lời thoại, đáp án và giải thích mở ra sau khi nộp.",
    tab: "rl",
    action: "Luyện Reading & Listening",
    span: "",
    demo: ReadingListeningDemo,
  },
  {
    key: "plan",
    name: "Kế hoạch và báo cáo tuần",
    summary:
      "Kế hoạch dồn ít nhất 70% thời lượng cho tối đa 3 điểm yếu nặng nhất; báo cáo tuần tổng hợp điểm đã ghi nhận và ghi rõ bài nào đang chờ giáo viên duyệt.",
    tab: "plan",
    action: "Xem kế hoạch học",
    span: "md:col-span-2 lg:col-span-2",
    demo: PlanReportDemo,
  },
];

export function SkillBento({ onNavigate }: { onNavigate: (tab: NavTab) => void }) {
  const gridRef = useSpotlight<HTMLDivElement>();
  return (
    <section aria-labelledby="landing-skills">
      <SplitText
        id="landing-skills"
        text="Phản hồi chỉ ra đúng chỗ cần sửa"
        className="max-w-2xl text-[2rem] font-bold leading-tight tracking-tight text-ink sm:text-[2.4rem]"
      />
      <Reveal>
        <p className="mt-3 max-w-2xl text-base leading-relaxed text-muted">
          Điểm band đi kèm bằng chứng trích từ bài làm, để bạn biết vì sao mình được điểm đó và sửa từ đâu.
        </p>
      </Reveal>
      <div ref={gridRef} className="spot-group mt-10 grid gap-5 md:grid-cols-2 lg:grid-cols-3">
        {TILES.map((tile, idx) => {
          const Demo = tile.demo;
          return (
            <Reveal key={tile.key} delay={(idx % 2) * 120} className={tile.span}>
              <article className="spot bento-tile flex h-full flex-col rounded-3xl border border-line bg-surface p-6 shadow-card sm:p-7">
                <h3 className="text-xl font-bold tracking-tight text-ink">{tile.name}</h3>
                <p className="mt-2 max-w-2xl text-[15px] leading-relaxed text-muted">{tile.summary}</p>
                <div className="mt-5 flex-1">
                  <Demo />
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate(tile.tab)}
                  className="group mt-5 inline-flex min-h-[44px] items-center gap-1.5 self-start text-sm font-semibold text-accent hover:text-accent-hover"
                >
                  {tile.action}
                  <ArrowIcon />
                </button>
              </article>
            </Reveal>
          );
        })}
      </div>
    </section>
  );
}
