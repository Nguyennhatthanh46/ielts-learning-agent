import type { NavTab } from "./components";
import { prefersReducedMotion } from "./motion";

function scrollToTopSmooth() {
  try {
    window.scrollTo({ top: 0, behavior: prefersReducedMotion() ? "auto" : "smooth" });
  } catch {
    // Non-browser environments (tests) have no scrolling.
  }
}

/**
 * Site footer and the legal pages it links to. Presentation only. Every statement in the
 * legal copy mirrors how the P1 system actually behaves (spec.md, README.md); there is no
 * invented company name, address or registration number: this is a course project.
 */

export type LegalDoc = "terms" | "privacy" | "ai";

const LEGAL_TITLES: Record<LegalDoc, string> = {
  terms: "Điều khoản sử dụng",
  privacy: "Chính sách quyền riêng tư",
  ai: "Chính sách sử dụng AI",
};

const PRACTICE_LINKS: Array<{ tab: NavTab; label: string }> = [
  { tab: "placement", label: "Kiểm tra đầu vào" },
  { tab: "rl", label: "Luyện Reading & Listening" },
  { tab: "writing", label: "Luyện Writing" },
  { tab: "speaking", label: "Luyện Speaking" },
  { tab: "plan", label: "Kế hoạch học và báo cáo tuần" },
];

const LINK_CLASS =
  "inline-flex min-h-[36px] items-center text-left text-sm text-[#cfe0ec] underline-offset-4 hover:text-white hover:underline";

export interface SiteFooterProps {
  onNavigate: (tab: NavTab) => void;
  onOpenLegal: (doc: LegalDoc) => void;
  onToggleAssistant: () => void;
}

export function SiteFooter({ onNavigate, onOpenLegal, onToggleAssistant }: SiteFooterProps) {
  return (
    <footer className="mt-16 text-white [background-image:var(--gradient-shell)]">
      <div className="mx-auto grid max-w-7xl gap-10 px-4 py-12 sm:px-6 md:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1fr_1fr]">
        <div>
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-sun text-[15px] font-extrabold text-navy">
              IL
            </div>
            <div className="text-base font-bold">IELTS Learning Agent</div>
          </div>
          <p className="mt-4 max-w-sm text-sm leading-relaxed text-[#cfe0ec]">
            Ứng dụng tự luyện IELTS Academic 4 kỹ năng: kiểm tra đầu vào, chấm theo tiêu chí band, kế hoạch học
            theo điểm yếu và báo cáo tuần.
          </p>
          <p className="mt-3 max-w-sm text-xs leading-relaxed text-[#b9cfdf]">
            Điểm do AI chấm là ước lượng để luyện tập, không thay thế điểm thi IELTS chính thức.
          </p>
        </div>

        <nav aria-label="Luyện tập">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-white">Luyện tập</h2>
          <ul className="mt-3 space-y-1">
            {PRACTICE_LINKS.map((l) => (
              <li key={l.tab}>
                <button type="button" onClick={() => onNavigate(l.tab)} className={LINK_CLASS}>
                  {l.label}
                </button>
              </li>
            ))}
          </ul>
        </nav>

        <nav aria-label="Hỗ trợ">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-white">Hỗ trợ</h2>
          <ul className="mt-3 space-y-1">
            <li>
              <button type="button" onClick={() => onNavigate("home")} className={LINK_CLASS}>
                Trang chủ
              </button>
            </li>
            <li>
              <button type="button" onClick={onToggleAssistant} className={LINK_CLASS}>
                Hỏi Trợ lý AI
              </button>
            </li>
            <li>
              <button type="button" onClick={() => onOpenLegal("ai")} className={LINK_CLASS}>
                Điểm AI được chấm thế nào
              </button>
            </li>
          </ul>
        </nav>

        <nav aria-label="Pháp lý">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-white">Pháp lý</h2>
          <ul className="mt-3 space-y-1">
            {(Object.keys(LEGAL_TITLES) as LegalDoc[]).map((doc) => (
              <li key={doc}>
                <button type="button" onClick={() => onOpenLegal(doc)} className={LINK_CLASS}>
                  {LEGAL_TITLES[doc]}
                </button>
              </li>
            ))}
          </ul>
        </nav>
      </div>

      <div className="border-t border-white/10">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-5 text-xs text-[#b9cfdf] sm:px-6">
          <span>© 2026 Nhóm 45 · Đồ án môn SE373 (Agentic AI) · Phạm vi P1</span>
          <span>Đề luyện do nhóm tự biên soạn hoặc lấy từ nguồn mở hợp lệ.</span>
          <button
            type="button"
            onClick={scrollToTopSmooth}
            className="group inline-flex min-h-[40px] items-center gap-2 rounded-xl border border-white/25 px-3.5 py-2 text-xs font-semibold text-white hover:border-white/60 hover:bg-white/10"
          >
            Lên đầu trang
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              className="h-4 w-4 transition-transform duration-200 group-hover:-translate-y-0.5"
            >
              <path d="M12 19V5M6 11l6-6 6 6" />
            </svg>
          </button>
        </div>
      </div>
    </footer>
  );
}

// ---------------------------------------------------------------------------
// Legal pages
// ---------------------------------------------------------------------------

const LEGAL_SECTIONS: Record<LegalDoc, Array<{ heading: string; body: string[] }>> = {
  terms: [
    {
      heading: "Phạm vi dịch vụ",
      body: [
        "IELTS Learning Agent là đồ án môn SE373 (Agentic AI), phiên bản phạm vi P1, chạy trên máy cá nhân để luyện IELTS Academic 4 kỹ năng.",
        "Bản trình diễn dùng các tài khoản giả lập (học viên và giáo viên). Ứng dụng không phải sản phẩm thương mại và không liên kết với tổ chức khảo thí IELTS.",
      ],
    },
    {
      heading: "Điểm số và kết quả",
      body: [
        "Điểm band do AI chấm là ước lượng, chỉ dùng để luyện tập và không thay thế điểm thi chính thức.",
        "Bài làm cần xem lại được chuyển vào hàng đợi thẩm định của giáo viên; điểm chi tiết chỉ hiển thị sau khi giáo viên duyệt.",
      ],
    },
    {
      heading: "Tài khoản và phân quyền",
      body: [
        "Học viên chỉ xem được dữ liệu của chính mình. Giáo viên chỉ xem được dữ liệu của lớp mình phụ trách.",
        "Quyền được kiểm tra lại ở máy chủ trên từng yêu cầu; mọi thao tác được ghi vào nhật ký kiểm toán.",
      ],
    },
    {
      heading: "Nội dung luyện tập",
      body: [
        "Đề luyện do nhóm tự viết, tạo bằng AI rồi kiểm duyệt thủ công, hoặc lấy từ nguồn mở hợp lệ; không dùng đề thương mại hay đề rò rỉ.",
        "Người dùng không gửi nội dung vi phạm pháp luật, xúc phạm người khác hoặc dữ liệu cá nhân của người thứ ba vào bài làm.",
      ],
    },
  ],
  privacy: [
    {
      heading: "Dữ liệu được lưu",
      body: [
        "Hồ sơ mục tiêu, bài làm, điểm số, hồ sơ điểm yếu, kế hoạch học và báo cáo tuần được lưu trong cơ sở dữ liệu SQLite trên máy chạy ứng dụng.",
        "Ở phạm vi P1 chỉ dùng hồ sơ giả lập, hoặc tình nguyện viên có văn bản đồng ý; hệ thống chỉ lưu mã đồng ý, bản quét được giữ ngoài kho mã nguồn.",
      ],
    },
    {
      heading: "Nhật ký và ẩn danh",
      body: [
        "Log và trace không chứa văn bản bài làm, lời thoại hay thông tin định danh ở dạng rõ; các nội dung này được thay bằng mã bài làm hoặc được che trước khi ghi.",
        "Nhật ký kiểm toán chỉ được ghi thêm, không thể sửa hay xóa.",
      ],
    },
    {
      heading: "Thời hạn lưu trữ",
      body: [
        "Tài khoản không đăng nhập và không nộp bài liên tục 12 tháng (365 ngày) sẽ được tự động xóa hồ sơ điểm yếu và kế hoạch học.",
        "Lịch sử bài làm, báo cáo đã phát hành và nhật ký kiểm toán được giữ lại.",
      ],
    },
    {
      heading: "Quyền của bạn",
      body: [
        "Bạn có thể tự sửa mô tả hoặc xóa vĩnh viễn từng điểm yếu, và duyệt hay từ chối kế hoạch học trước khi áp dụng.",
      ],
    },
  ],
  ai: [
    {
      heading: "AI được dùng ở đâu",
      body: [
        "Ứng dụng dùng mô hình ngôn ngữ lớn của bên thứ ba (Google Gemini hoặc Groq, tùy cấu hình máy chủ) để chấm Writing và Speaking, sinh đề luyện, tạo âm thanh Listening và trả lời trong Trợ lý hội thoại.",
        "Khi ứng dụng được cấu hình khóa API, nội dung bài làm cần chấm được gửi tới nhà cung cấp mô hình đã cấu hình (Google Gemini hoặc Groq) để xử lý.",
      ],
    },
    {
      heading: "Lớp kiểm soát bằng code",
      body: [
        "Các phép tính điểm và bộ kiểm chứng được thực hiện bằng code tất định, tách khỏi mô hình ngôn ngữ, để hạn chế việc AI tính sai hoặc truy cập vượt quyền.",
        "Đề do AI sinh mới phải qua kiểm duyệt 2 lớp trước khi đến người học.",
      ],
    },
    {
      heading: "Giới hạn của điểm AI",
      body: [
        "Điểm AI là ước lượng. Ở chế độ Hội đồng, 2 giám khảo AI chấm độc lập và Moderator phân xử khi điểm lệch nhau.",
        "Bài cần xem lại được chuyển cho giáo viên thẩm định; khi đó điểm được ẩn cho đến lúc giáo viên duyệt.",
      ],
    },
  ],
};

export interface LegalPageProps {
  doc: LegalDoc;
  onSwitch: (doc: LegalDoc) => void;
  onBack: () => void;
}

export function LegalPage({ doc, onSwitch, onBack }: LegalPageProps) {
  return (
    <div className="grid gap-10 lg:grid-cols-[14rem_1fr]">
      <nav aria-label="Tài liệu pháp lý" className="lg:sticky lg:top-24 lg:self-start">
        <ul className="flex flex-wrap gap-2 lg:flex-col lg:gap-1">
          {(Object.keys(LEGAL_TITLES) as LegalDoc[]).map((d) => (
            <li key={d}>
              <button
                type="button"
                aria-current={d === doc ? "page" : undefined}
                onClick={() => onSwitch(d)}
                className={`min-h-[44px] w-full rounded-xl px-3.5 py-2 text-left text-sm font-semibold ${
                  d === doc ? "bg-accent-soft text-accent" : "text-muted hover:bg-subtle hover:text-ink"
                }`}
              >
                {LEGAL_TITLES[d]}
              </button>
            </li>
          ))}
        </ul>
      </nav>

      <article className="max-w-3xl">
        <h1>{LEGAL_TITLES[doc]}</h1>
        <p className="mt-2 text-sm text-muted">
          Áp dụng cho bản trình diễn IELTS Learning Agent, phạm vi P1. Cập nhật tháng 12/2026.
        </p>
        <div className="mt-8 space-y-8">
          {LEGAL_SECTIONS[doc].map((section) => (
            <section key={section.heading}>
              <h2 className="text-lg font-bold text-ink">{section.heading}</h2>
              <div className="mt-2 space-y-2">
                {section.body.map((para) => (
                  <p key={para} className="text-[15px] leading-relaxed text-ink">
                    {para}
                  </p>
                ))}
              </div>
            </section>
          ))}
        </div>
        <button
          type="button"
          onClick={onBack}
          className="mt-10 min-h-[44px] rounded-xl border border-line bg-surface px-4 py-2 text-sm font-semibold text-ink hover:border-accent hover:text-accent"
        >
          Quay lại trang đang xem
        </button>
      </article>
    </div>
  );
}
