import { useEffect, useRef, useState } from "react";
import { BankItemSummary, DemoAccount, api } from "./api";
import { NavTab, ScoreBadge } from "./components";
import { AgentBot, AgentRole } from "./AgentBots";
import { SkillBento } from "./LandingBento";
import { LandingHeroScene } from "./LandingHeroScene";
import {
  ArrowIcon,
  CursorFollower,
  Magnetic,
  Marquee,
  Reveal,
  ScrollProgress,
  SplitText,
  TypewriterStatus,
  useInView,
  usePointerVars,
  useSpotlight,
} from "./LandingFx";
import { canAnimate, clamp, prefersReducedMotion, subscribeScroll } from "./motion";

/**
 * Landing page (Persuade surface). Presentation only: every action routes through the same
 * callbacks the shell already uses (`onNavigate`, `onOpenAssistant`). The stats strip counts the
 * real practice bank via the existing read-only `api.listBankItems` call and hides itself on error.
 * Effects live in LandingFx / LandingBento / index.css and fall back to static content under
 * reduced motion or where browser APIs are missing.
 */
export interface LandingPageProps {
  activeAccount: DemoAccount | null;
  onNavigate: (tab: NavTab) => void;
  onOpenAssistant?: () => void;
}

const JOURNEY: Array<{ title: string; detail: string; tab: NavTab; action: string }> = [
  {
    title: "Kiểm tra đầu vào",
    detail:
      "30 – 40 phút cho 4 chặng: Reading và Listening định tuyến thích ứng, một bài viết ngắn và phỏng vấn Speaking Part 1.",
    tab: "placement",
    action: "Làm bài đầu vào",
  },
  {
    title: "Luyện từng kỹ năng",
    detail:
      "Đề Reading, Listening từ ngân hàng chuẩn; Writing Task 1 và Task 2; phòng thi thử Speaking đủ 3 phần.",
    tab: "writing",
    action: "Vào phòng luyện",
  },
  {
    title: "Kế hoạch theo điểm yếu",
    detail:
      "Lỗi lặp lại trong bài làm thành hồ sơ điểm yếu. Kế hoạch dành ít nhất 70% thời lượng cho tối đa 3 điểm yếu nặng nhất.",
    tab: "plan",
    action: "Xem kế hoạch",
  },
  {
    title: "Báo cáo tuần",
    detail:
      "Tổng hợp điểm đã ghi nhận, điểm yếu nổi bật và gợi ý cho tuần sau; bài cần giáo viên duyệt được ghi rõ.",
    tab: "plan",
    action: "Xem báo cáo",
  },
];

const CRITERIA: Array<{ name: string; band: string }> = [
  { name: "Task Response", band: "6.5" },
  { name: "Coherence & Cohesion", band: "6.0" },
  { name: "Lexical Resource", band: "6.5" },
  { name: "Grammatical Range & Accuracy", band: "6.0" },
];

/** Stages of the sample standard-scoring run shown in the hero speech bubble. */
const MASCOT_LINES = [
  "Đang đọc bài Task 2",
  "Đang đối chiếu band descriptors",
  "Đang trích bằng chứng từ bài làm",
  "Xong: Band 6.5 · AI ước lượng",
];

/** Question types that exist in the practice bank (data/bank), for the ticker. */
const READING_LISTENING_TYPES = [
  "True / False / Not Given",
  "Yes / No / Not Given",
  "Matching Headings",
  "Matching Features",
  "Matching Information",
  "Sentence Completion",
  "Note Completion",
  "Summary Completion",
  "Table Completion",
  "Multiple Choice",
  "Short Answer",
  "Matching Sentence Endings",
];

const WRITING_SPEAKING_TYPES = [
  "Line graph",
  "Bar chart",
  "Pie chart",
  "Table",
  "Opinion essay",
  "Discussion essay",
  "Problem – Solution",
  "Advantages – Disadvantages",
  "Two-part question",
  "Speaking Part 1",
  "Cue Card Part 2",
  "Speaking Part 3",
];

// ---------------------------------------------------------------------------
// Stats strip (real bank counts)
// ---------------------------------------------------------------------------

/** Counts from 0 to `target` (ease-out, 1.2 s) once `run` turns true. */
function useCountUp(target: number, run: boolean): number {
  const [value, setValue] = useState(0);
  useEffect(() => {
    if (!run) return;
    if (prefersReducedMotion() || typeof window.requestAnimationFrame !== "function") {
      setValue(target);
      return;
    }
    let raf = 0;
    const startAt = performance.now();
    const tick = (now: number) => {
      const p = Math.min(1, (now - startAt) / 1200);
      setValue(Math.round(target * (1 - Math.pow(1 - p, 3))));
      if (p < 1) raf = window.requestAnimationFrame(tick);
    };
    raf = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(raf);
  }, [target, run]);
  return value;
}

function Stat({ value, label, run }: { value: number; label: string; run: boolean }) {
  const shown = useCountUp(value, run);
  return (
    <div className="flex flex-col-reverse">
      <dt className="mt-1 text-sm text-[#cfe0ec]">{label}</dt>
      <dd className="text-3xl font-extrabold tracking-tight text-white tabular-nums sm:text-[2.6rem]">{shown}</dd>
    </div>
  );
}

/** Real counts from the practice bank (read-only). Hidden until loaded and on error. */
function BankStats({ activeAccount }: { activeAccount: DemoAccount | null }) {
  const [items, setItems] = useState<BankItemSummary[] | null>(null);
  const [failed, setFailed] = useState(false);
  const { ref, inView } = useInView<HTMLDListElement>(0.3);
  const userId = activeAccount?.user_id ?? null;

  useEffect(() => {
    if (!userId) return;
    let alive = true;
    api
      .listBankItems()
      .then((list) => {
        if (alive) setItems(list);
      })
      .catch(() => {
        if (alive) setFailed(true);
      });
    return () => {
      alive = false;
    };
  }, [userId]);

  const practice = (items ?? []).filter((i) => i.bank_partition === "practice");
  if (failed || (items !== null && practice.length === 0)) return null;
  const count = (skill: string) => practice.filter((i) => i.skill === skill).length;
  const stats = [
    { value: practice.length, label: "đề luyện trong ngân hàng" },
    { value: count("writing"), label: "đề Writing Task 1 & 2" },
    { value: count("speaking"), label: "bộ chủ đề Speaking" },
    { value: count("reading") + count("listening"), label: "bài Reading & Listening" },
  ];

  return (
    <dl
      ref={ref}
      className={`mx-auto grid max-w-7xl grid-cols-2 gap-x-6 gap-y-6 px-4 py-8 sm:px-6 lg:grid-cols-4 ${
        items ? "" : "invisible"
      }`}
    >
      {stats.map((s) => (
        <Stat key={s.label} value={s.value} label={s.label} run={inView && items !== null} />
      ))}
    </dl>
  );
}

// ---------------------------------------------------------------------------
// Agent council pipeline (scroll-driven) and crew
// ---------------------------------------------------------------------------

const CREW: Array<{ role: AgentRole; name: string; job: string }> = [
  {
    role: "speaking",
    name: "Giám khảo Speaking",
    job: "Hỏi Part 1, đưa Cue Card Part 2 và hỏi sâu Part 3 dựa trên chính ý bạn vừa trả lời.",
  },
  {
    role: "generator",
    name: "Agent sinh đề và kiểm duyệt",
    job: "Sinh bài Reading, Listening mới; bài chỉ đến tay bạn khi đã qua kiểm duyệt 2 lớp.",
  },
  {
    role: "planner",
    name: "Agent lập kế hoạch",
    job: "Gom lỗi lặp lại thành hồ sơ điểm yếu, đề xuất kế hoạch theo band mục tiêu và ngày thi.",
  },
  {
    role: "assistant",
    name: "Trợ lý hội thoại",
    job: "Trả lời về lịch sử luyện tập, điểm yếu và tiến độ trong phạm vi quyền tài khoản của bạn.",
  },
  {
    role: "reporter",
    name: "Agent báo cáo tuần",
    job: "Tổng hợp điểm, điểm yếu nổi bật và gợi ý cho tuần sau; bài cần giáo viên duyệt được ghi rõ.",
  },
];

const STAGES: Array<{ title: string; sub: string; busy: string; done: string }> = [
  { title: "Bài bạn nộp", sub: "Task 1 hoặc Task 2", busy: "Đang gửi", done: "Đã nộp" },
  { title: "Giám khảo A và B", sub: "chấm độc lập 4 tiêu chí", busy: "Đang chấm", done: "Đã chấm" },
  { title: "Moderator", sub: "phân xử khi điểm lệch", busy: "Đang đối chiếu", done: "Đã đối chiếu" },
  { title: "Điểm và bằng chứng", sub: "trích đúng câu trong bài", busy: "Đang tổng hợp", done: "Có kết quả" },
];

type StageState = "idle" | "busy" | "done";

function DocIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 48 56" className="h-16 w-14">
      <path d="M6 4h26l10 10v38H6z" fill="#fff" stroke="#0f2557" strokeWidth="3" strokeLinejoin="round" />
      <path d="M32 4v10h10" fill="none" stroke="#0f2557" strokeWidth="3" strokeLinejoin="round" />
      <path d="M13 24h22M13 31h22M13 38h15" stroke="#c3cfe2" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

function StageChip({ state, busy, done }: { state: StageState; busy: string; done: string }) {
  if (state === "idle") {
    return <span className="pipe-chip mt-2 bg-subtle text-muted">Chờ</span>;
  }
  if (state === "busy") {
    return (
      <span className="pipe-chip mt-2 bg-accent-soft text-accent">
        <span aria-hidden="true" className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
        {busy}
      </span>
    );
  }
  return (
    <span className="pipe-chip mt-2 bg-[#e3f6ec] text-[#15803d]">
      <svg aria-hidden="true" viewBox="0 0 16 16" className="h-3 w-3">
        <path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {done}
    </span>
  );
}

/**
 * The Writing council run, told by scrolling: connectors fill and each agent switches from
 * waiting to working to done as the card moves up the viewport. Static (all done) under
 * reduced motion or without IntersectionObserver.
 */
function CouncilPipeline() {
  const ref = useRef<HTMLDivElement | null>(null);
  const fills = useRef<Array<HTMLSpanElement | null>>([]);
  const animated = typeof IntersectionObserver !== "undefined" && canAnimate();
  const [stage, setStage] = useState(animated ? 0 : STAGES.length);

  useEffect(() => {
    const el = ref.current;
    if (!el || !animated) return;
    let last = -1;
    return subscribeScroll(() => {
      const r = el.getBoundingClientRect();
      const vh = window.innerHeight || 1;
      const p = clamp((vh * 0.82 - r.top) / (vh * 0.5));
      fills.current.forEach((fill, i) => {
        if (fill) fill.style.transform = `scaleX(${clamp((p - (0.08 + i * 0.3)) / 0.22)})`;
      });
      const next = p <= 0.02 ? 0 : p < 0.3 ? 1 : p < 0.6 ? 2 : p < 0.9 ? 3 : 4;
      if (next !== last) {
        last = next;
        setStage(next);
      }
    });
  }, [animated]);

  const stateOf = (i: number): StageState =>
    i >= stage ? "idle" : stage === STAGES.length || i < stage - 1 ? "done" : "busy";

  const visuals = [
    <DocIcon key="doc" />,
    <div key="exam" className="flex gap-2">
      <AgentBot role="examiner" size={108} />
      <AgentBot role="examiner" size={108} delay={-900} />
    </div>,
    <AgentBot key="mod" role="moderator" size={116} delay={-400} />,
    <div key="band" className="rounded-2xl bg-accent-soft px-5 py-3">
      <div className="text-2xl font-extrabold tracking-tight text-ink tabular-nums">Band 6.5</div>
      <div className="mt-1 h-1.5 w-28 overflow-hidden rounded-full bg-white">
        <div className="pipe-band h-full w-1/2 origin-left rounded-full [background-image:var(--gradient-band)] [background-size:200%_100%]" />
      </div>
    </div>,
  ];

  return (
    <div ref={ref} className="pipeline relative mt-8 overflow-hidden rounded-[2rem] border border-line bg-surface p-6 shadow-card sm:p-8">
      <div aria-hidden="true" className="pipeline-grid" />
      <div className="relative flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-base font-bold text-ink">Chấm Writing chế độ Hội đồng</h3>
        <span className="text-xs font-semibold text-muted tabular-nums">
          {Math.min(stage, STAGES.length)}/{STAGES.length} bước
        </span>
      </div>
      <div className="relative mt-6 flex flex-col items-center gap-4 lg:flex-row lg:items-start lg:gap-4">
        {STAGES.map((s, i) => {
          const state = stateOf(i);
          return (
            <div key={s.title} className="contents">
              <div
                data-state={state}
                className={`pipe-node flex flex-col items-center text-center ${i === 0 ? "lg:w-36" : i === 3 ? "lg:w-44" : ""}`}
              >
                <div className="flex min-h-[7rem] items-center">{visuals[i]}</div>
                <span className="mt-1 text-sm font-semibold text-ink">{s.title}</span>
                <span className="text-xs text-muted">{s.sub}</span>
                <StageChip state={state} busy={s.busy} done={s.done} />
              </div>
              {i < STAGES.length - 1 && (
                <>
                  <div aria-hidden="true" className="mt-14 hidden h-1.5 min-w-[2.5rem] flex-1 overflow-hidden rounded-full bg-line lg:block">
                    <span
                      ref={(el) => {
                        fills.current[i] = el;
                      }}
                      className="pipe-fill block h-full w-full origin-left rounded-full"
                      style={{ transform: `scaleX(${animated ? 0 : 1})` }}
                    />
                  </div>
                  <svg
                    aria-hidden="true"
                    viewBox="0 0 24 24"
                    className={`h-6 w-6 transition-colors duration-500 lg:hidden ${stage > i + 1 ? "text-[#f5a64b]" : "text-line"}`}
                    fill="none"
                    stroke="currentColor"
                    strokeWidth={2.4}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M12 5v14M6 13l6 6 6-6" />
                  </svg>
                </>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function AgentTeam() {
  return (
    <section aria-labelledby="landing-agents">
      <SplitText
        id="landing-agents"
        text="Một đội agent AI làm việc trên từng bài của bạn"
        highlight="agent AI"
        className="max-w-3xl text-[2rem] font-bold leading-tight tracking-tight text-ink sm:text-[2.4rem]"
      />
      <Reveal>
        <p className="mt-3 max-w-2xl text-base leading-relaxed text-muted">
          Mỗi agent làm một việc rồi chuyển kết quả cho agent tiếp theo. Phép tính điểm và kiểm tra quyền chạy bằng
          code, không để mô hình tự quyết. Cuộn xuống để xem một bài Writing đi qua Hội đồng chấm.
        </p>
      </Reveal>

      <CouncilPipeline />

      {/* Flex-wrap + justify-center: an incomplete last row sits centred under the row above. */}
      <ul className="mt-12 flex flex-wrap justify-center gap-x-10 gap-y-9">
        {CREW.map((agent, idx) => (
          <li key={agent.role} className="w-full sm:w-[calc((100%-2.5rem)/2)] lg:w-[calc((100%-5rem)/3)]">
            <Reveal delay={Math.min(idx, 3) * 100} className="crew-item flex items-start gap-4">
              <div className="shrink-0">
                <AgentBot role={agent.role} size={112} delay={-idx * 650} />
              </div>
              <div>
                <h3 className="text-base font-bold text-ink">{agent.name}</h3>
                <p className="mt-1 text-[15px] leading-relaxed text-muted">{agent.job}</p>
              </div>
            </Reveal>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Hero pieces
// ---------------------------------------------------------------------------

/** The product's scoring screen, as live HTML. */
function ScoringPreview() {
  return (
    <div className="rounded-2xl border border-white/20 bg-surface text-ink shadow-[0_30px_70px_-24px_rgba(0,0,0,0.65)]">
      <div className="flex items-center justify-between gap-2 rounded-t-2xl px-5 py-3 text-white [background-image:var(--gradient-shell)]">
        <span className="text-sm font-semibold">Writing Task 2 · Chấm tiêu chuẩn</span>
        <span className="rounded-md bg-white/15 px-2 py-0.5 text-xs font-medium text-[#dbe8f1]">Bài mẫu</span>
      </div>
      <div className="grid gap-4 p-5">
        <p className="text-[15px] leading-relaxed text-ink">
          Many people believe that university education should be free for everyone.{" "}
          <mark className="hero-mark rounded px-0.5 text-ink">The cost of tuition fees are</mark> rising every year, so
          governments should take responsibility for higher education.
        </p>
        <div className="hero-note rounded-xl border border-[#f5c58f] bg-[#fff6ec] px-4 py-3 text-sm text-[#7a3b0c]">
          <span className="font-semibold">Grammatical Range & Accuracy:</span> chủ ngữ “The cost” số ít, động từ
          cần là “is”.
        </div>
        <table className="w-full text-sm tabular-nums">
          <tbody>
            {CRITERIA.map((c) => (
              <tr key={c.name} className="even:bg-paper">
                <td className="rounded-l-lg px-3 py-2 text-muted">{c.name}</td>
                <td className="rounded-r-lg px-3 py-2 text-right font-semibold text-ink">{c.band}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <ScoreBadge band={6.5} scoreSource="ai_estimated" compact />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Trust band and FAQ
// ---------------------------------------------------------------------------

const TRUST: Array<{ title: string; body: string; icon: string[] }> = [
  {
    title: "Chuyển giáo viên thẩm định",
    body: "Bài cần xem lại vào hàng đợi của giáo viên; điểm chi tiết hiện ra sau khi giáo viên duyệt.",
    icon: ["M9 4h6v3H9z", "M7 5.5H5.5v15h13v-15H17", "M9 14l2 2 4-4.5"],
  },
  {
    title: "Bạn giữ quyền với hồ sơ",
    body: "Tự sửa mô tả hoặc xóa điểm yếu, duyệt hay từ chối kế hoạch trước khi áp dụng.",
    icon: ["M10 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z", "M3.5 20c.6-3.4 3.2-5.5 6.5-5.5 1.3 0 2.5.3 3.5.9", "M15 20l1-3 4-4 2 2-4 4z"],
  },
  {
    title: "Trợ lý theo quyền tài khoản",
    body: "Hỏi về lịch sử luyện tập và tiến độ trong phạm vi dữ liệu tài khoản của bạn.",
    icon: ["M4 5h16v10H9l-5 4z", "M10.5 10.5h3v2.5h-3z", "M11 10.5V9.4a1 1 0 0 1 2 0v1.1"],
  },
  {
    title: "Báo cáo minh bạch",
    body: "Báo cáo tuần ghi rõ trạng thái: bản xem trước, chờ giáo viên duyệt hoặc đã phát hành.",
    icon: ["M6 3h9l3 3v15H6z", "M9 9h6M9 13h6", "M9 17l1.5 1.5L13 16"],
  },
];

function TrustIcon({ paths }: { paths: string[] }) {
  return (
    <span className="trust-icon flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-white/10 ring-1 ring-white/15">
      <svg aria-hidden="true" viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="#f5a64b" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round">
        {paths.map((d) => (
          <path key={d} d={d} pathLength={1} />
        ))}
      </svg>
    </span>
  );
}

const FAQ: Array<{ q: string; a: string }> = [
  {
    q: "Điểm do AI chấm có thay thế điểm thi thật không?",
    a: "Không. Điểm AI là ước lượng để luyện tập và luôn được ghi rõ như vậy. Bài cần xem lại được chuyển vào hàng đợi của giáo viên; khi đó điểm chi tiết chỉ hiện ra sau khi giáo viên duyệt.",
  },
  {
    q: "Speaking có ghi âm giọng nói không?",
    a: "Ở phiên bản hiện tại, phòng thi thử Speaking nhận câu trả lời bằng văn bản và vẫn đi đúng trình tự Part 1, Cue Card Part 2 với 60 giây chuẩn bị, Part 3. Vì vậy điểm Speaking tính từ Fluency and Coherence, Lexical Resource, Grammatical Range and Accuracy; Pronunciation chưa được chấm.",
  },
  {
    q: "Đề luyện được lấy từ đâu?",
    a: "Đề do nhóm tự viết, tạo bằng AI rồi kiểm duyệt thủ công, hoặc lấy từ nguồn mở hợp lệ; không dùng đề thương mại hay đề rò rỉ. Mỗi mục trong ngân hàng đề đều ghi nguồn và giấy phép.",
  },
  {
    q: "Kế hoạch học được lập như thế nào?",
    a: "Lỗi lặp lại trong bài làm được gom thành hồ sơ điểm yếu. Agent lập kế hoạch dành ít nhất 70% thời lượng cho tối đa 3 điểm yếu nặng nhất, theo band mục tiêu, ngày thi và số giờ học mỗi tuần. Bạn duyệt hoặc từ chối kế hoạch trước khi áp dụng.",
  },
  {
    q: "Dữ liệu của tôi được lưu ở đâu?",
    a: "Trong cơ sở dữ liệu SQLite trên máy chạy ứng dụng. Log và trace được ẩn danh; tài khoản không hoạt động 12 tháng sẽ được xóa hồ sơ điểm yếu và kế hoạch học.",
  },
  {
    q: "AI nào đang chấm bài của tôi?",
    a: "Các mô hình ngôn ngữ lớn (Google Gemini hoặc Groq, tùy cấu hình), chạy sau một lớp kiểm soát bằng code: phép tính điểm, kiểm tra quyền và các bộ kiểm chứng được thực hiện tất định, không để mô hình tự quyết.",
  },
];

function FaqSection({ onOpenAssistant }: { onOpenAssistant?: () => void }) {
  const [open, setOpen] = useState<number | null>(0);
  return (
    <section aria-labelledby="landing-faq" className="grid gap-10 lg:grid-cols-[0.85fr_1.15fr] lg:gap-16">
      <div>
        <SplitText
          id="landing-faq"
          text="Câu hỏi thường gặp"
          className="text-[2rem] font-bold leading-tight tracking-tight text-ink sm:text-[2.4rem]"
        />
        <Reveal>
          <p className="mt-3 max-w-md text-base leading-relaxed text-muted">
            Những điều người học hay hỏi trước khi bắt đầu. Cần hỏi riêng về tài khoản của bạn thì Trợ lý AI trả lời
            trong phạm vi quyền của tài khoản.
          </p>
          <div className="mt-6 flex items-center gap-4">
            <AgentBot role="assistant" size={104} />
            {onOpenAssistant && (
              <button
                type="button"
                onClick={onOpenAssistant}
                className="group inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-accent px-5 py-2.5 text-sm font-semibold text-white"
              >
                Hỏi Trợ lý AI
                <ArrowIcon />
              </button>
            )}
          </div>
        </Reveal>
      </div>
      <Reveal delay={100}>
        <div className="divide-y divide-line rounded-[1.75rem] border border-line bg-surface px-6 shadow-card sm:px-8">
          {FAQ.map((item, i) => {
            const isOpen = open === i;
            return (
              <div key={item.q}>
                <h3>
                  <button
                    type="button"
                    id={`faq-q-${i}`}
                    aria-expanded={isOpen}
                    aria-controls={`faq-a-${i}`}
                    onClick={() => setOpen(isOpen ? null : i)}
                    className="faq-q flex min-h-[44px] w-full items-center justify-between gap-4 py-5 text-left text-base font-semibold text-ink hover:text-accent"
                  >
                    {item.q}
                    <span aria-hidden="true" className={`faq-icon${isOpen ? " is-open" : ""}`} />
                  </button>
                </h3>
                <div
                  id={`faq-a-${i}`}
                  role="region"
                  aria-labelledby={`faq-q-${i}`}
                  aria-hidden={!isOpen}
                  className={`faq-panel${isOpen ? " is-open" : ""}`}
                >
                  <div className="overflow-hidden">
                    <p className="pb-5 pr-8 text-[15px] leading-relaxed text-muted">{item.a}</p>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </Reveal>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export function LandingPage({ activeAccount, onNavigate, onOpenAssistant }: LandingPageProps) {
  const isTeacher = activeAccount?.role === "teacher";
  const heroRef = usePointerVars<HTMLElement>();
  const journeyRef = useSpotlight<HTMLOListElement>();

  return (
    <>
      <ScrollProgress />
      <CursorFollower />

      <div className="space-y-24 pb-8 sm:space-y-32">
        {/* Hero: generated scene + mesh + grain + pointer spotlight behind the copy and the product screen. */}
        <section
          ref={heroRef}
          className="hero relative left-1/2 -mt-6 w-screen -translate-x-1/2 overflow-hidden text-white sm:-mt-8 [background-image:linear-gradient(125deg,#0a1a40_0%,#0f2557_50%,#14367a_100%)]"
        >
          <div className="relative">
            <div aria-hidden="true" className="hero-mesh" />
            <LandingHeroScene className="absolute inset-0 h-full w-full" />
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 bg-gradient-to-r from-[#0a1a40]/95 via-[#0a1a40]/60 to-[#0a1a40]/10"
            />
            <div aria-hidden="true" className="hero-dots" />
            <div aria-hidden="true" className="hero-spot" />
            <div aria-hidden="true" className="grain" />

            <div className="relative mx-auto grid max-w-7xl items-center gap-10 px-4 py-16 sm:px-6 lg:min-h-[calc(100vh-14rem)] lg:grid-cols-[1.05fr_1fr] lg:gap-14 lg:py-20 [&>*]:min-w-0">
              <div>
                <SplitText
                  as="h1"
                  onMount
                  text="Luyện IELTS Academic 4 kỹ năng, chấm theo tiêu chí band"
                  highlight="chấm theo tiêu chí band"
                  className="max-w-xl !text-[2.3rem] !font-extrabold !leading-[1.1] !tracking-tight !text-white sm:!text-[3.2rem]"
                />
                <p className="hero-rise mt-6 max-w-xl text-lg leading-relaxed text-[#d7e6f0] [--rise-delay:550ms]">
                  Làm bài đầu vào để biết band hiện tại, luyện Reading, Listening, Writing, Speaking và nhận kế hoạch
                  học dựa trên chính những lỗi bạn hay mắc.
                </p>
                <dl className="hero-rise mt-7 flex flex-wrap gap-x-8 gap-y-3 text-sm [--rise-delay:700ms]">
                  <div>
                    <dt className="text-[#b9cfdf]">Bài đầu vào</dt>
                    <dd className="text-lg font-bold tabular-nums">30 – 40 phút</dd>
                  </div>
                  <div>
                    <dt className="text-[#b9cfdf]">Thang điểm</dt>
                    <dd className="text-lg font-bold tabular-nums">Band 4.0 – 9.0</dd>
                  </div>
                  <div>
                    <dt className="text-[#b9cfdf]">Writing</dt>
                    <dd className="text-lg font-bold">4 tiêu chí IELTS</dd>
                  </div>
                </dl>
                <div className="hero-rise mt-9 flex flex-wrap gap-3 [--rise-delay:850ms]">
                  <Magnetic>
                    <button
                      type="button"
                      onClick={() => onNavigate(isTeacher ? "teacher" : "placement")}
                      className="btn-shine group inline-flex min-h-[52px] items-center gap-2 rounded-xl bg-sun px-7 py-3 text-base font-bold text-navy shadow-[0_14px_30px_-12px_rgba(245,166,75,0.8)] hover:bg-[#f7b76a]"
                    >
                      {isTeacher ? "Mở hàng đợi thẩm định" : "Làm bài kiểm tra đầu vào"}
                      <ArrowIcon />
                    </button>
                  </Magnetic>
                  <Magnetic>
                    <button
                      type="button"
                      onClick={() => onNavigate("writing")}
                      className="min-h-[52px] rounded-xl border border-white/40 px-7 py-3 text-base font-semibold text-white backdrop-blur-sm hover:border-white/80 hover:bg-white/10"
                    >
                      Vào phòng luyện Writing
                    </button>
                  </Magnetic>
                </div>
              </div>

              <div className="hero-rise [--rise-delay:300ms]">
                <div className="parallax-far">
                  <div className="mb-3 flex items-end gap-3">
                    <div className="parallax-near shrink-0 [&_svg]:h-auto [&_svg]:w-24 sm:[&_svg]:w-32">
                      <AgentBot role="examiner" size={128} />
                    </div>
                    <div className="mb-6 min-w-0 flex-1 rounded-2xl rounded-bl-md bg-white px-4 py-2.5 text-sm font-semibold text-ink shadow-lift sm:min-w-[15.5rem] sm:flex-none">
                      <span className="sr-only">Giám khảo AI đang chấm bài mẫu Task 2</span>
                      <span aria-hidden="true">
                        <TypewriterStatus lines={MASCOT_LINES} />
                      </span>
                    </div>
                  </div>
                  <ScoringPreview />
                </div>
              </div>
            </div>
          </div>
          <div className="relative border-t border-white/10 bg-[#081636]/60">
            <BankStats activeAccount={activeAccount} />
          </div>
        </section>

        {/* Ticker of question types that exist in the bank. */}
        <div
          aria-hidden="true"
          className="ticker relative left-1/2 !mt-0 w-screen -translate-x-1/2 space-y-3 border-b border-line bg-white py-6"
        >
          <Marquee items={READING_LISTENING_TYPES} seconds={56} />
          <Marquee items={WRITING_SPEAKING_TYPES} reverse seconds={64} />
        </div>

        <AgentTeam />

        {/* Journey: the order matters, so the steps are numbered. */}
        <section aria-labelledby="landing-journey">
          <SplitText
            id="landing-journey"
            text="Lộ trình từ bài đầu vào đến ngày thi"
            className="max-w-2xl text-[2rem] font-bold leading-tight tracking-tight text-ink sm:text-[2.4rem]"
          />
          <Reveal>
            <p className="mt-3 max-w-2xl text-base leading-relaxed text-muted">
              Mỗi bước dùng kết quả của bước trước, nên kế hoạch luôn bám theo bài làm gần nhất của bạn.
            </p>
          </Reveal>
          {/* Four step boxes: hovering (or focusing) one dims the other three. */}
          <ol ref={journeyRef} className="journey-steps spot-group mt-10 grid gap-5 md:grid-cols-2 xl:grid-cols-4">
            {JOURNEY.map((step, idx) => (
              <li key={step.title} className="journey-step">
                <Reveal delay={Math.min(idx, 3) * 110} className="h-full">
                  <div className="spot flex h-full flex-col rounded-2xl border border-line bg-surface p-6 shadow-card">
                    <span className="journey-num flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-accent-soft text-base font-bold text-accent tabular-nums">
                      {idx + 1}
                    </span>
                    <h3 className="mt-4 text-lg font-bold text-ink">{step.title}</h3>
                    <p className="mt-2 text-[15px] leading-relaxed text-muted">{step.detail}</p>
                    <button
                      type="button"
                      onClick={() => onNavigate(step.tab)}
                      className="group mt-auto inline-flex min-h-[44px] items-center gap-1.5 self-start pt-3 text-sm font-semibold text-accent hover:text-accent-hover"
                    >
                      {step.action}
                      <ArrowIcon />
                    </button>
                  </div>
                </Reveal>
              </li>
            ))}
          </ol>
        </section>

        <SkillBento onNavigate={onNavigate} />

        {/* Trust band: how scores are produced and when a teacher steps in. */}
        <section
          aria-labelledby="landing-trust"
          className="relative overflow-hidden rounded-[2rem] px-6 py-14 text-white sm:px-12 sm:py-16 [background-image:var(--gradient-shell)]"
        >
          <div aria-hidden="true" className="trust-mesh" />
          <div aria-hidden="true" className="grain" />
          <div className="relative grid gap-10 lg:grid-cols-[1fr_1.2fr] lg:gap-16">
            <div>
              <SplitText
                id="landing-trust"
                text="Điểm AI là ước lượng, giáo viên duyệt khi cần"
                className="text-[2rem] font-bold leading-tight tracking-tight sm:text-[2.4rem]"
              />
              <Reveal>
                <p className="mt-3 text-base leading-relaxed text-[#cfe0ec]">
                  Mọi điểm do AI chấm đều ghi rõ là ước lượng, chỉ dùng để luyện tập và không thay thế điểm thi chính
                  thức.
                </p>
              </Reveal>
            </div>
            <ul className="grid gap-x-8 gap-y-8 sm:grid-cols-2">
              {TRUST.map((item, idx) => (
                <li key={item.title}>
                  <Reveal delay={idx * 100} className="flex gap-4">
                    <TrustIcon paths={item.icon} />
                    <div>
                      <h3 className="text-base font-semibold">{item.title}</h3>
                      <p className="mt-1.5 text-[15px] leading-relaxed text-[#cfe0ec]">{item.body}</p>
                    </div>
                  </Reveal>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <FaqSection onOpenAssistant={onOpenAssistant} />

        {/* Close: one action, flanked by two agents. */}
        <section
          aria-labelledby="landing-close"
          className="relative overflow-hidden rounded-[2rem] bg-surface px-6 py-16 text-center shadow-card ring-1 ring-line sm:px-12 sm:py-20"
        >
          <div aria-hidden="true" className="close-glow" />
          <div aria-hidden="true" className="pointer-events-none absolute -bottom-2 left-6 hidden md:block">
            <AgentBot role="examiner" size={132} delay={-300} />
          </div>
          <div aria-hidden="true" className="pointer-events-none absolute -bottom-2 right-6 hidden md:block">
            <AgentBot role="assistant" size={132} delay={-1200} />
          </div>
          <div className="relative">
            <SplitText
              id="landing-close"
              text="Biết band hiện tại của bạn sau một buổi làm bài"
              highlight="band hiện tại"
              className="mx-auto max-w-3xl text-[2.2rem] font-extrabold leading-[1.1] tracking-tight text-ink sm:text-[3rem]"
            />
            <Reveal>
              <p className="mx-auto mt-4 max-w-xl text-base leading-relaxed text-muted">
                Bài đầu vào đếm thời gian để tham khảo, không khóa hay tự thu bài.
              </p>
              <div className="mt-8">
                <Magnetic>
                  <button
                    type="button"
                    onClick={() => onNavigate(isTeacher ? "teacher" : "placement")}
                    className="btn-shine group inline-flex min-h-[52px] items-center gap-2 rounded-xl bg-accent px-7 py-3 text-base font-semibold text-white"
                  >
                    {isTeacher ? "Mở hàng đợi thẩm định" : "Bắt đầu bài đầu vào"}
                    <ArrowIcon />
                  </button>
                </Magnetic>
              </div>
            </Reveal>
          </div>
        </section>
      </div>
    </>
  );
}
