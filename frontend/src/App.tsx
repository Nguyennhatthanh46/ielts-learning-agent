import { useCallback, useEffect, useState } from "react";
import { ApiError, DemoAccount, PlanActivity, Skill, api, setCurrentDemoUser } from "./api";
import {
  AssistantPanel,
  NavTab,
  PageErrorBoundary,
  TopBar,
  readStorage,
  writeStorage,
} from "./components";
import { LandingPage } from "./LandingPage";
import { PlacementPage } from "./PlacementPage";
import { PlanProgressPage } from "./PlanProgressPage";
import { ReadingListeningPage } from "./ReadingListeningPage";
import { SpeakingPage } from "./SpeakingPage";
import { TeacherPage } from "./TeacherPage";
import { WritingPage } from "./WritingPage";
import { LegalDoc, LegalPage, SiteFooter } from "./SiteFooter";

/** Footer links land at the top of the page they open. */
function scrollToTop() {
  try {
    window.scrollTo({ top: 0 });
  } catch {
    // Non-browser environments (tests) have no scrolling.
  }
}

/** Practice tab that handles each plan activity skill ("Làm ngay" from T19e). */
const ACTIVITY_TAB: Record<Skill, NavTab> = {
  reading: "rl",
  listening: "rl",
  writing: "writing",
  speaking: "speaking",
};

const VALID_TABS: ReadonlySet<NavTab> = new Set([
  "home",
  "placement",
  "rl",
  "writing",
  "speaking",
  "plan",
  "teacher",
]);

export function App() {
  const [accounts, setAccounts] = useState<DemoAccount[]>([]);
  const [activeAccount, setActiveAccount] = useState<DemoAccount | null>(null);
  const [activeTab, setActiveTab] = useState<NavTab>(() => {
    const saved = readStorage("ila.activeTab") as NavTab | null;
    return saved && VALID_TABS.has(saved) ? saved : "home";
  });
  const [pendingReviewCount, setPendingReviewCount] = useState(0);
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  // Plan activity being practised: its activity_id is attached to the next submission.
  const [planActivity, setPlanActivity] = useState<PlanActivity | null>(null);
  // Legal page opened from the footer; any tab navigation closes it.
  const [legalDoc, setLegalDoc] = useState<LegalDoc | null>(null);

  // Manual navigation always detaches the plan activity so unrelated work is not counted.
  const navigateTab = useCallback((tab: NavTab) => {
    setPlanActivity(null);
    setLegalDoc(null);
    setActiveTab(tab);
  }, []);

  // Footer links and Landing CTAs sit at the bottom of a long page: land at the top of the new view.
  const navigateAndScrollTop = useCallback(
    (tab: NavTab) => {
      navigateTab(tab);
      scrollToTop();
    },
    [navigateTab],
  );

  const openLegal = useCallback((doc: LegalDoc) => {
    setLegalDoc(doc);
    scrollToTop();
  }, []);

  // A plan-linked submission was accepted: the activity is recorded server-side, drop the banner.
  const handleActivitySubmitted = useCallback(() => setPlanActivity(null), []);

  const handleStartActivity = useCallback((activity: PlanActivity) => {
    setLegalDoc(null);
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
        writeStorage("ila.demoUser", selected.user_id);
        setPlanActivity(null);
        setLegalDoc(null);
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
        const saved = readStorage("ila.demoUser");
        const initial =
          list.find((acc) => acc.user_id === saved) ??
          list.find((acc) => acc.role === "learner") ??
          list[0];
        const selected = await api.selectDemoAccount(initial.user_id);
        if (!active) return;
        setCurrentDemoUser(selected.user_id);
        setActiveAccount(selected);
        if (selected.role === "teacher") {
          setActiveTab("teacher");
        } else {
          setActiveTab((prev) => (prev === "teacher" ? "home" : prev));
        }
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

  useEffect(() => {
    writeStorage("ila.activeTab", activeTab);
  }, [activeTab]);

  const linkedActivityId =
    planActivity && ACTIVITY_TAB[planActivity.skill] === activeTab ? planActivity.activity_id : null;
  const linkedRlSkill =
    linkedActivityId && planActivity && (planActivity.skill === "reading" || planActivity.skill === "listening")
      ? planActivity.skill
      : null;

  return (
    <div className="app-ground flex min-h-screen flex-col text-ink">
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

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 pb-24 pt-6 sm:px-6 sm:py-8">
        {errorMessage && (
          <div
            role="alert"
            className="mb-4 rounded-xl border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900"
          >
            {errorMessage}
          </div>
        )}

        {planActivity && linkedActivityId && (
          <div
            data-testid="plan-activity-banner"
            className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-accent/25 bg-accent-soft px-4 py-3 text-sm text-ink"
          >
            <span>
              Đang làm hoạt động trong kế hoạch học: <strong>{planActivity.title}</strong>. Bài nộp tiếp
              theo sẽ được đánh dấu hoàn thành cho hoạt động này.
            </span>
            <button
              type="button"
              onClick={() => setPlanActivity(null)}
              className="min-h-[44px] rounded-xl border border-line bg-surface px-3.5 py-2 text-xs font-semibold text-ink hover:border-accent hover:text-accent"
            >
              Bỏ liên kết
            </button>
          </div>
        )}

        {/* Keyed by view so each tab fades in; every branch below already mounts its own page. */}
        <div key={legalDoc ?? activeTab} className="page-enter">
        <PageErrorBoundary resetKey={`${legalDoc ?? "app"}-${activeTab}-${activeAccount?.user_id ?? ""}`}>
        {legalDoc ? (
          <LegalPage doc={legalDoc} onSwitch={openLegal} onBack={() => setLegalDoc(null)} />
        ) : activeTab === "home" ? (
          <LandingPage
            activeAccount={activeAccount}
            onNavigate={navigateAndScrollTop}
            onOpenAssistant={() => setAssistantOpen(true)}
          />
        ) : activeTab === "placement" ? (
          <PlacementPage activeAccount={activeAccount} onNavigateTab={navigateTab} />
        ) : activeTab === "rl" ? (
          <ReadingListeningPage
            activeAccount={activeAccount}
            initialActivityId={linkedActivityId}
            initialSkill={linkedRlSkill}
            onActivitySubmitted={handleActivitySubmitted}
          />
        ) : activeTab === "writing" ? (
          <WritingPage
            activeAccount={activeAccount}
            initialActivityId={linkedActivityId}
            onActivitySubmitted={handleActivitySubmitted}
          />
        ) : activeTab === "speaking" ? (
          <SpeakingPage
            activeAccount={activeAccount}
            initialActivityId={linkedActivityId}
            onActivitySubmitted={handleActivitySubmitted}
          />
        ) : activeTab === "plan" ? (
          <PlanProgressPage activeAccount={activeAccount} onStartActivity={handleStartActivity} />
        ) : (
          <TeacherPage
            activeAccount={activeAccount}
            onPendingCountChange={setPendingReviewCount}
          />
        )}
        </PageErrorBoundary>
        </div>
      </main>

      <SiteFooter
        onNavigate={navigateAndScrollTop}
        onOpenLegal={openLegal}
        onToggleAssistant={() => setAssistantOpen((prev) => !prev)}
      />

      <AssistantPanel
        open={assistantOpen}
        onClose={() => setAssistantOpen(false)}
        activeAccount={activeAccount}
      />
    </div>
  );
}

export default App;
