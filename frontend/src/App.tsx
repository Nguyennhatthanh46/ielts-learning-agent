import { useCallback, useEffect, useState } from "react";
import { ApiError, DemoAccount, PlanActivity, Skill, api, setCurrentDemoUser } from "./api";
import { AssistantPanel, NavTab, TopBar } from "./components";
import { PlacementPage } from "./PlacementPage";
import { PlanProgressPage } from "./PlanProgressPage";
import { ReadingListeningPage } from "./ReadingListeningPage";
import { SpeakingPage } from "./SpeakingPage";
import { WritingPage } from "./WritingPage";

/** Practice tab that handles each plan activity skill ("Làm ngay" from T19e). */
const ACTIVITY_TAB: Record<Skill, NavTab> = {
  reading: "rl",
  listening: "rl",
  writing: "writing",
  speaking: "speaking",
};

const TAB_PLACEHOLDERS: Record<NavTab, { title: string; uc: string; summary: string }> = {
  placement: {
    title: "Kiểm tra đầu vào thích ứng (Placement)",
    uc: "UC-01 · T19a",
    summary: "Đánh giá nhanh 4 kỹ năng Reading, Listening, Writing và Speaking với lộ trình Anchor-Shift.",
  },
  rl: {
    title: "Luyện tập & Sinh đề Reading / Listening",
    uc: "UC-04 · T19b",
    summary: "Luyện đề từ ngân hàng chuẩn hoặc sinh bài luyện mới qua kiểm định 2 lớp kèm âm thanh Listening.",
  },
  writing: {
    title: "Chấm điểm & Phản hồi Writing",
    uc: "UC-02 & UC-07 · T19c",
    summary: "Luyện Task 1 / Task 2 theo chế độ Chấm tiêu chuẩn hoặc Hội đồng 2 giám khảo + Moderator.",
  },
  speaking: {
    title: "Phòng thi thử Speaking 3 phần",
    uc: "UC-03 · T19d",
    summary: "Mô phỏng Part 1, Cue Card Part 2 (60s chuẩn bị) và Part 3 bám sát ý thí sinh.",
  },
  plan: {
    title: "Bộ nhớ điểm yếu, Kế hoạch học & Báo cáo tuần",
    uc: "UC-05 & UC-10 · T19e",
    summary: "Quản lý mục tiêu Band, chỉnh sửa điểm yếu cá nhân, duyệt kế hoạch học và xem báo cáo tuần.",
  },
  teacher: {
    title: "Hàng đợi thẩm định điểm & Báo cáo lớp",
    uc: "UC-10 & Metrics · T19f",
    summary: "Duyệt / điều chỉnh / từ chối các bài chờ thẩm định, xem tổng hợp lớp và chỉ số hệ thống.",
  },
};

export function App() {
  const [accounts, setAccounts] = useState<DemoAccount[]>([]);
  const [activeAccount, setActiveAccount] = useState<DemoAccount | null>(null);
  const [activeTab, setActiveTab] = useState<NavTab>("writing");
  const [pendingReviewCount, setPendingReviewCount] = useState(0);
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  // Plan activity being practised: its activity_id is attached to the next submission.
  const [planActivity, setPlanActivity] = useState<PlanActivity | null>(null);

  // Manual navigation always detaches the plan activity so unrelated work is not counted.
  const navigateTab = useCallback((tab: NavTab) => {
    setPlanActivity(null);
    setActiveTab(tab);
  }, []);

  const handleStartActivity = useCallback((activity: PlanActivity) => {
    setPlanActivity(activity);
    setActiveTab(ACTIVITY_TAB[activity.skill]);
  }, []);

  const refreshPendingQueue = useCallback(async (account: DemoAccount) => {
    if (account.role !== "teacher") {
      setPendingReviewCount(0);
      return;
    }
    try {
      const queue = await api.getTeacherReviewQueue();
      setPendingReviewCount(queue.pending_count);
    } catch {
      setPendingReviewCount(0);
    }
  }, []);

  const handleSelectAccount = useCallback(
    async (userId: string) => {
      if (!userId) return;
      setErrorMessage(null);
      try {
        const selected = await api.selectDemoAccount(userId);
        setCurrentDemoUser(selected.user_id);
        setActiveAccount(selected);
        setPlanActivity(null);
        if (selected.role === "teacher") {
          setActiveTab("teacher");
        } else if (activeTab === "teacher") {
          setActiveTab("writing");
        }
        await refreshPendingQueue(selected);
      } catch (err) {
        setErrorMessage(
          err instanceof ApiError ? err.message_vi : "Không thể chuyển tài khoản demo.",
        );
      }
    },
    [activeTab, refreshPendingQueue],
  );

  useEffect(() => {
    let active = true;
    const bootstrap = async () => {
      try {
        const list = await api.listDemoAccounts();
        if (!active || list.length === 0) return;
        setAccounts(list);
        const initial = list.find((acc) => acc.role === "learner") ?? list[0];
        const selected = await api.selectDemoAccount(initial.user_id);
        if (!active) return;
        setCurrentDemoUser(selected.user_id);
        setActiveAccount(selected);
        await refreshPendingQueue(selected);
      } catch (err) {
        if (!active) return;
        setErrorMessage(
          err instanceof ApiError
            ? err.message_vi
            : "Chưa kết nối được API backend (http://127.0.0.1:8000).",
        );
      }
    };
    void bootstrap();
    return () => {
      active = false;
    };
  }, [refreshPendingQueue]);

  const currentSection = TAB_PLACEHOLDERS[activeTab];
  const linkedActivityId =
    planActivity && ACTIVITY_TAB[planActivity.skill] === activeTab ? planActivity.activity_id : null;

  return (
    <div className="min-h-screen bg-paper text-ink">
      <TopBar
        accounts={accounts}
        activeAccount={activeAccount}
        onSelectAccount={(id) => void handleSelectAccount(id)}
        activeTab={activeTab}
        onSelectTab={navigateTab}
        pendingReviewCount={pendingReviewCount}
        assistantOpen={assistantOpen}
        onToggleAssistant={() => setAssistantOpen((prev) => !prev)}
      />

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {errorMessage && (
          <div className="mb-4 rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900">
            {errorMessage}
          </div>
        )}

        {planActivity && linkedActivityId && (
          <div
            data-testid="plan-activity-banner"
            className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-accent-soft px-4 py-3 text-sm text-ink"
          >
            <span>
              Đang làm hoạt động trong kế hoạch học: <strong>{planActivity.title}</strong>. Bài nộp tiếp
              theo sẽ được đánh dấu hoàn thành cho hoạt động này.
            </span>
            <button
              type="button"
              onClick={() => setPlanActivity(null)}
              className="rounded-md border border-line bg-surface px-3 py-1 text-xs font-medium text-ink hover:bg-subtle"
            >
              Bỏ liên kết
            </button>
          </div>
        )}

        {activeTab === "placement" ? (
          <PlacementPage activeAccount={activeAccount} onNavigateTab={navigateTab} />
        ) : activeTab === "rl" ? (
          <ReadingListeningPage
            key={`rl-${linkedActivityId ?? "free"}`}
            activeAccount={activeAccount}
            initialActivityId={linkedActivityId}
          />
        ) : activeTab === "writing" ? (
          <WritingPage
            key={`writing-${linkedActivityId ?? "free"}`}
            activeAccount={activeAccount}
            initialActivityId={linkedActivityId}
          />
        ) : activeTab === "speaking" ? (
          <SpeakingPage
            key={`speaking-${linkedActivityId ?? "free"}`}
            activeAccount={activeAccount}
            initialActivityId={linkedActivityId}
          />
        ) : activeTab === "plan" ? (
          <PlanProgressPage activeAccount={activeAccount} onStartActivity={handleStartActivity} />
        ) : (
          <section className="rounded-xl border border-line bg-surface p-6">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-4">
              <h1 className="text-xl font-bold text-ink">{currentSection.title}</h1>
              <span className="rounded-md bg-subtle px-2.5 py-1 font-mono text-xs font-medium text-muted">
                {currentSection.uc}
              </span>
            </div>
            <p className="mt-4 max-w-2xl text-sm leading-relaxed text-muted">
              {currentSection.summary}
            </p>
          </section>
        )}
      </main>

      <AssistantPanel
        open={assistantOpen}
        onClose={() => setAssistantOpen(false)}
        activeAccount={activeAccount}
      />
    </div>
  );
}

export default App;
