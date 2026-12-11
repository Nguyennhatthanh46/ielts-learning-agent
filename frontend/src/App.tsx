import { useCallback, useEffect, useState } from "react";
import { ApiError, DemoAccount, PlanActivity, Skill, api, setCurrentDemoUser } from "./api";
import { AssistantPanel, NavTab, TopBar } from "./components";
import { PlacementPage } from "./PlacementPage";
import { PlanProgressPage } from "./PlanProgressPage";
import { ReadingListeningPage } from "./ReadingListeningPage";
import { SpeakingPage } from "./SpeakingPage";
import { TeacherPage } from "./TeacherPage";
import { WritingPage } from "./WritingPage";

/** Practice tab that handles each plan activity skill ("Làm ngay" from T19e). */
const ACTIVITY_TAB: Record<Skill, NavTab> = {
  reading: "rl",
  listening: "rl",
  writing: "writing",
  speaking: "speaking",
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
          <TeacherPage
            activeAccount={activeAccount}
            onPendingCountChange={setPendingReviewCount}
          />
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
