import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  AttemptDetail,
  BankItemDetail,
  BankItemSummary,
  DemoAccount,
  QuestionResult,
  RLSkill,
  ReadingListeningAttempt,
  api,
  createRunId,
} from "./api";
import {
  AgentProgressStepper,
  AudioPlayer,
  ConfirmModal,
  ScoreBadge,
  SharedStimulusView,
  TimerBar,
  formatTopicLabel,
  renderGapText,
} from "./components";
import type { SharedStimulus } from "./components";

export interface ReadingListeningPageProps {
  activeAccount: DemoAccount | null;
  initialActivityId?: string | null;
  /** Skill of the linked plan activity, so "Làm ngay" on a Listening activity opens Listening. */
  initialSkill?: RLSkill | null;
  /** Called after a plan-linked submission is accepted, so the app can drop the link banner. */
  onActivitySubmitted?: () => void;
}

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

export function ReadingListeningPage({
  activeAccount,
  initialActivityId = null,
  initialSkill = null,
  onActivitySubmitted,
}: ReadingListeningPageProps) {
  const [subTab, setSubTab] = useState<"practice" | "generate">("practice");
  const [skillFilter, setSkillFilter] = useState<RLSkill>(initialSkill ?? "reading");
  // Follow a newly linked plan activity's skill without remounting (which would drop typed answers).
  const linkKey = initialActivityId && initialSkill ? `${initialActivityId}:${initialSkill}` : null;
  const [appliedLinkKey, setAppliedLinkKey] = useState<string | null>(linkKey);
  if (linkKey !== appliedLinkKey) {
    setAppliedLinkKey(linkKey);
    if (linkKey && initialSkill) {
      setSkillFilter(initialSkill);
      setSubTab("practice");
    }
  }
  const [items, setItems] = useState<BankItemSummary[]>([]);
  const [loadingList, setLoadingList] = useState(false);

  // Active solving state
  const [activeItem, setActiveItem] = useState<BankItemDetail | null>(null);
  const [loadingItem, setLoadingItem] = useState(false);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [initialElapsed, setInitialElapsed] = useState(0);
  const elapsedRef = useRef(0);
  const [savingDraft, setSavingDraft] = useState(false);
  const [draftSavedNotice, setDraftSavedNotice] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submittedDetail, setSubmittedDetail] = useState<AttemptDetail | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);

  // UC-04 Generation tab state
  const [genSkill, setGenSkill] = useState<RLSkill>("reading");
  const [genTopic, setGenTopic] = useState("");
  const [genBand, setGenBand] = useState(6.0);
  const [generating, setGenerating] = useState(false);
  const [genRunId, setGenRunId] = useState<string | null>(null);
  const [genError, setGenError] = useState<string | null>(null);
  const [suggestedTopics, setSuggestedTopics] = useState<string[]>([]);

  const isLearner = activeAccount?.role === "learner";
  // Switching the demo account must never carry over the previous learner's open item, answers or
  // unlocked Listening transcript/answer key. Reset during render so no stale frame is painted.
  const currentUserId = activeAccount?.user_id ?? null;
  const [stateOwnerId, setStateOwnerId] = useState<string | null>(currentUserId);
  if (stateOwnerId !== currentUserId) {
    setStateOwnerId(currentUserId);
    setActiveItem(null);
    setSubmittedDetail(null);
    setAnswers({});
    setInitialElapsed(0);
    setDraftSavedNotice(null);
    setConfirmOpen(false);
    setPageError(null);
    setGenRunId(null);
    setGenError(null);
    setSuggestedTopics([]);
  }
  const ownerRef = useRef(currentUserId);
  ownerRef.current = currentUserId;

  const loadBankList = useCallback(async (skill: RLSkill) => {
    setLoadingList(true);
    setPageError(null);
    try {
      const list = await api.listBankItems({ skill });
      setItems(list);
    } catch (err) {
      setPageError(err instanceof ApiError ? err.message_vi : "Không thể tải danh sách đề luyện tập.");
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    void loadBankList(skillFilter);
  }, [skillFilter, activeAccount?.user_id, loadBankList]);

  const openPracticeItem = useCallback(async (itemId: string) => {
    setLoadingItem(true);
    setPageError(null);
    setSubmittedDetail(null);
    setDraftSavedNotice(null);
    setAnswers({});
    setInitialElapsed(0);
    elapsedRef.current = 0;
    const owner = ownerRef.current;

    try {
      const detail = await api.getBankItem(itemId);
      if (ownerRef.current !== owner) return; // account switched while loading
      setActiveItem(detail);
      setSubTab("practice");

      // Restore draft if learner already saved one
      try {
        const drafts = await api.listAttempts({ item_id: itemId, status: "draft" });
        if (drafts.length > 0) {
          const fullDraft = await api.getAttemptDetail(drafts[0].attempt_id);
          if (ownerRef.current !== owner) return;
          const subAnswers = (fullDraft.submission?.answers as Record<string, string>) ?? {};
          setAnswers(subAnswers);
          const savedSecs = Number(fullDraft.elapsed_seconds ?? 0);
          setInitialElapsed(savedSecs);
          elapsedRef.current = savedSecs;
        }
      } catch {
        // Ignore draft lookup error for non-learner accounts
      }
    } catch (err) {
      setPageError(err instanceof ApiError ? err.message_vi : "Không thể tải chi tiết đề bài.");
    } finally {
      setLoadingItem(false);
    }
  }, []);

  const handleSaveDraft = useCallback(
    async (elapsedSeconds?: number) => {
      if (!activeItem || submittedDetail) return;
      setSavingDraft(true);
      setDraftSavedNotice(null);
      try {
        await api.saveAttemptDraft({
          item_id: activeItem.item_id,
          elapsed_seconds: elapsedSeconds ?? elapsedRef.current,
          answers,
        });
        setDraftSavedNotice("Đã lưu bài nháp.");
      } catch (err) {
        setPageError(err instanceof ApiError ? err.message_vi : "Không thể lưu bài nháp.");
      } finally {
        setSavingDraft(false);
      }
    },
    [activeItem, answers, submittedDetail],
  );

  const handleConfirmSubmit = useCallback(async () => {
    if (!activeItem) return;
    const owner = ownerRef.current;
    setSubmitting(true);
    setPageError(null);
    try {
      const result = await api.submitAttempt({
        item_id: activeItem.item_id,
        confirmed: true,
        elapsed_seconds: elapsedRef.current,
        activity_id: initialActivityId,
        answers,
      });
      if (ownerRef.current !== owner) return; // never show a result to the next account
      setSubmittedDetail(result);
      setConfirmOpen(false);
      if (initialActivityId) onActivitySubmitted?.();

      // Re-fetch item with attempt_id so Listening script unlocks post-submit
      if (activeItem.skill === "listening") {
        try {
          const unlocked = await api.getBankItem(activeItem.item_id, result.attempt_id);
          if (ownerRef.current !== owner) return;
          setActiveItem(unlocked);
        } catch {
          // Keep current item if unlock refresh fails
        }
      }
    } catch (err) {
      setConfirmOpen(false);
      setPageError(err instanceof ApiError ? err.message_vi : "Nộp bài thất bại.");
    } finally {
      setSubmitting(false);
    }
  }, [activeItem, answers, initialActivityId, onActivitySubmitted]);

  const handleGenerateItem = useCallback(
    async (topicOverride?: string) => {
      const targetTopic = (topicOverride ?? genTopic).trim();
      if (!targetTopic) {
        setGenError("Vui lòng nhập chủ đề học thuật muốn sinh đề.");
        return;
      }
      setGenerating(true);
      setGenError(null);
      setSuggestedTopics([]);
      const runId = createRunId();
      setGenRunId(runId);

      try {
        const created = await api.generateUc04Item(
          { skill: genSkill, topic: targetTopic, target_band: genBand },
          runId,
        );
        setSkillFilter(created.skill as RLSkill);
        await loadBankList(created.skill as RLSkill);
        setActiveItem(created);
        setSubmittedDetail(null);
        setAnswers({});
        setInitialElapsed(0);
        elapsedRef.current = 0;
        setSubTab("practice");
      } catch (err) {
        if (err instanceof ApiError) {
          setGenError(err.message_vi);
          if (err.error_code === "TOPIC_REJECTED") {
            const suggestions = err.details?.suggested_topics;
            if (Array.isArray(suggestions)) {
              setSuggestedTopics(suggestions.map((s) => String(s)));
            }
          }
        } else {
          setGenError("Không thể sinh đề mới. Vui lòng thử lại.");
        }
      } finally {
        setGenerating(false);
      }
    },
    [genBand, genSkill, genTopic, loadBankList],
  );

  const sections = useMemo(() => (activeItem ? extractSections(activeItem) : []), [activeItem]);
  const unansweredCount = useMemo(() => {
    const total = sections.reduce((n, s) => n + s.questions.length, 0);
    const answered = sections.reduce(
      (n, s) =>
        n + s.questions.filter((q) => (answers[String(q.question_number)] ?? "").trim().length > 0).length,
      0,
    );
    return total - answered;
  }, [sections, answers]);
  const rlAssessment = useMemo(() => {
    if (!submittedDetail?.assessment) return null;
    return submittedDetail.assessment as unknown as ReadingListeningAttempt;
  }, [submittedDetail]);

  const resultsByQNum = useMemo(() => {
    const map = new Map<number, QuestionResult>();
    if (rlAssessment?.question_results) {
      for (const r of rlAssessment.question_results) {
        map.set(r.question_number, r);
      }
    }
    return map;
  }, [rlAssessment]);

  const isSubmitted = Boolean(submittedDetail);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
        <div>
          <h1 className="text-xl font-bold text-ink">Luyện tập &amp; Sinh đề Reading / Listening</h1>
          <p className="mt-1 text-sm text-muted">
            Chọn đề từ PracticeBank hoặc sinh bài luyện mới qua kiểm duyệt 2 lớp kèm âm thanh Listening.
          </p>
        </div>

        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setSubTab("practice")}
            className={`rounded-lg px-4 py-2 text-sm font-semibold ${
              subTab === "practice"
                ? "bg-accent text-white"
                : "border border-line bg-surface text-ink hover:bg-subtle"
            }`}
          >
            Kho đề luyện tập
          </button>
          {activeAccount?.role !== "teacher" && (
          <button
            type="button"
            onClick={() => setSubTab("generate")}
            className={`rounded-lg px-4 py-2 text-sm font-semibold ${
              subTab === "generate"
                ? "bg-accent text-white"
                : "border border-line bg-surface text-ink hover:bg-subtle"
            }`}
          >
            Sinh đề mới (UC-04)
          </button>
          )}
        </div>
      </div>

      {pageError && (
        <div className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900">
          {pageError}
        </div>
      )}

      {subTab === "generate" && activeAccount?.role !== "teacher" ? (
        <section className="rounded-xl border border-line bg-surface p-6 space-y-5">
          <h2 className="text-base font-bold text-ink">Sinh bài luyện Reading / Listening mới</h2>

          <div className="grid gap-4 md:grid-cols-3">
            <div>
              <label htmlFor="uc04-skill" className="block text-xs font-semibold uppercase text-muted">
                Kỹ năng
              </label>
              <select
                id="uc04-skill"
                value={genSkill}
                onChange={(e) => setGenSkill(e.target.value as RLSkill)}
                disabled={generating}
                className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink"
              >
                <option value="reading">Reading (Single Passage · 600 – 900 từ)</option>
                <option value="listening">Listening (Single Part · 400 – 700 từ + TTS)</option>
              </select>
            </div>

            <div>
              <label htmlFor="uc04-band" className="block text-xs font-semibold uppercase text-muted">
                Band mục tiêu
              </label>
              <select
                id="uc04-band"
                value={genBand}
                onChange={(e) => setGenBand(Number(e.target.value))}
                disabled={generating}
                className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink"
              >
                {[4.5, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5, 8.0].map((b) => (
                  <option key={b} value={b}>
                    Band {b.toFixed(1)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="uc04-topic" className="block text-xs font-semibold uppercase text-muted">
                Chủ đề học thuật
              </label>
              <input
                id="uc04-topic"
                type="text"
                value={genTopic}
                maxLength={200}
                onChange={(e) => setGenTopic(e.target.value)}
                disabled={generating}
                placeholder="VD: Urban green roofs, Maritime navigation..."
                className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink"
              />
            </div>
          </div>

          <div className="flex items-center gap-3">
            <button
              type="button"
              disabled={generating}
              onClick={() => void handleGenerateItem()}
              className="rounded-lg bg-accent px-5 py-2 text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
            >
              {generating ? "Đang sinh & kiểm duyệt 2 lớp..." : "Sinh đề kiểm duyệt 2 lớp"}
            </button>
          </div>

          {genRunId && <AgentProgressStepper runId={genRunId} active={generating} />}

          {genError && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
              <p className="font-semibold">{genError}</p>
              {suggestedTopics.length > 0 && (
                <div className="mt-3" data-testid="topic-suggestions">
                  <p className="text-xs font-semibold uppercase text-amber-900">
                    3 chủ đề học thuật thay thế gợi ý:
                  </p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {suggestedTopics.map((suggestion) => (
                      <button
                        key={suggestion}
                        type="button"
                        onClick={() => {
                          setGenTopic(suggestion);
                          setGenError(null);
                          setSuggestedTopics([]);
                        }}
                        className="rounded-full border border-amber-400 bg-white px-3 py-1 text-xs font-medium text-amber-950 hover:bg-amber-100"
                      >
                        {suggestion}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Left catalog */}
          <aside className="space-y-3 lg:col-span-4">
            <div className="flex gap-2">
              {(["reading", "listening"] as RLSkill[]).map((sk) => (
                <button
                  key={sk}
                  type="button"
                  aria-pressed={skillFilter === sk}
                  onClick={() => setSkillFilter(sk)}
                  className={`flex-1 rounded-lg px-3 py-1.5 text-xs font-semibold uppercase ${
                    skillFilter === sk
                      ? "bg-ink text-white"
                      : "border border-line bg-surface text-ink hover:bg-subtle"
                  }`}
                >
                  {sk === "reading" ? "Reading" : "Listening"}
                </button>
              ))}
            </div>

            <div className="max-h-[68vh] space-y-2 overflow-y-auto pr-1">
              {loadingList ? (
                <p className="text-sm text-muted">Đang tải danh sách đề...</p>
              ) : items.length === 0 ? (
                <p className="text-sm text-muted">Chưa có đề luyện tập nào.</p>
              ) : (
                items.map((it) => {
                  const selected = activeItem?.item_id === it.item_id;
                  return (
                    <button
                      key={it.item_id}
                      type="button"
                      onClick={() => void openPracticeItem(it.item_id)}
                      className={`w-full rounded-lg border p-3 text-left transition ${
                        selected
                          ? "border-accent bg-accent/5"
                          : "border-line bg-surface hover:bg-subtle"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-xs font-bold text-ink">{it.item_id}</span>
                        <span className="rounded bg-subtle px-2 py-0.5 text-[11px] font-medium text-muted">
                          {it.question_type === "full_test" ? "Full Test (40 câu)" : "Bài lẻ"}
                        </span>
                      </div>
                      <div className="mt-1 text-sm font-medium text-ink">{formatTopicLabel(it.topic)}</div>
                      <div className="mt-1 flex gap-3 text-xs text-muted">
                        <span>Band ~{it.target_band.toFixed(1)}</span>
                        {it.recommended_minutes && <span>{it.recommended_minutes} phút</span>}
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </aside>

          {/* Right solving & review workspace */}
          <section className="space-y-5 lg:col-span-8">
            {loadingItem ? (
              <div className="rounded-xl border border-line bg-surface p-6 text-sm text-muted">
                Đang nạp đề bài...
              </div>
            ) : !activeItem ? (
              <div className="rounded-xl border border-line bg-surface p-6 text-sm text-muted">
                Chọn một đề ở cột bên trái để bắt đầu luyện tập, hoặc chuyển sang tab{" "}
                <strong>Sinh đề mới (UC-04)</strong>.
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface p-4">
                  <div>
                    <div className="font-mono text-xs font-semibold text-muted">
                      {activeItem.item_id} · {activeItem.skill.toUpperCase()} · {activeItem.question_type}
                    </div>
                    <h2 className="text-lg font-bold text-ink">
                      {String(activeItem.content?.title ?? activeItem.topic)}
                    </h2>
                  </div>
                  {!isSubmitted && isLearner && (
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={savingDraft}
                        onClick={() => void handleSaveDraft()}
                        className="rounded-lg border border-line bg-paper px-3.5 py-2 text-xs font-semibold text-ink hover:bg-subtle disabled:opacity-50"
                      >
                        {savingDraft ? "Đang lưu..." : "Lưu nháp"}
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmOpen(true)}
                        className="rounded-lg bg-accent px-4 py-2 text-xs font-semibold text-white hover:bg-accent-hover"
                      >
                        Nộp bài
                      </button>
                    </div>
                  )}
                </div>

                {draftSavedNotice && (
                  <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
                    {draftSavedNotice}
                  </div>
                )}

                {!isSubmitted && !isLearner && (
                  <div className="rounded-lg border border-line bg-paper px-3 py-2 text-xs text-muted">
                    Giáo viên chỉ xem đề, không lưu nháp hay nộp bài thay học viên.
                  </div>
                )}

                {!isSubmitted && isLearner && (
                  <TimerBar
                    key={`${activeAccount?.user_id ?? "anon"}:${activeItem.item_id}`}
                    recommendedMinutes={activeItem.recommended_minutes}
                    initialElapsedSeconds={initialElapsed}
                    onTick={(sec) => {
                      elapsedRef.current = sec;
                    }}
                    onPause={(sec) => handleSaveDraft(sec)}
                  />
                )}

                {/* Result summary banner after submit */}
                {rlAssessment && (
                  <div
                    data-testid="rl-result-summary"
                    className="rounded-xl border border-emerald-300 bg-emerald-50/70 p-4 space-y-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <div className="text-sm font-bold text-emerald-950">
                          Kết quả: {rlAssessment.correct_count}/{rlAssessment.total_questions} câu đúng (
                          {rlAssessment.accuracy_pct.toFixed(1)}%)
                        </div>
                        {rlAssessment.band === null && (
                          <p className="text-xs text-emerald-900">
                            Bài lẻ chỉ tính tỉ lệ đúng (không quy đổi Band toàn bài).
                          </p>
                        )}
                      </div>
                      {rlAssessment.band !== null && (
                        <ScoreBadge
                          status="scored"
                          band={rlAssessment.band}
                          scoreSource="ai_estimated"
                          disclaimer={rlAssessment.disclaimer}
                          label="Band quy đổi"
                        />
                      )}
                    </div>
                  </div>
                )}

                {/* Sections: Reading passages / Listening audio + Questions */}
                {sections.map((sec, secIdx) => (
                  <div key={`${sec.title}-${secIdx}`} className="space-y-4 rounded-xl border border-line bg-surface p-5">
                    <h3 className="text-base font-bold text-ink">{sec.title}</h3>

                    {activeItem.skill === "listening" ? (
                      <AudioPlayer
                        audioPath={sec.audioPath}
                        title={sec.title}
                        transcript={isSubmitted ? sec.paragraphs.join("\n\n") : null}
                        showTranscript={isSubmitted}
                      />
                    ) : (
                      sec.paragraphs.length > 0 && (
                        <div className="max-h-80 space-y-3 overflow-y-auto rounded-lg border border-line bg-paper p-4 text-sm leading-relaxed text-ink">
                          {sec.paragraphs.map((p, pIdx) => (
                            <p key={pIdx}>{p}</p>
                          ))}
                        </div>
                      )
                    )}

                    <div className="space-y-3">
                      {sec.questions.map((q) => {
                        const qKey = String(q.question_number);
                        const val = answers[qKey] ?? "";
                        const res = resultsByQNum.get(q.question_number);
                        const choiceList: RLOption[] | null =
                          q.options && q.options.length > 0
                            ? q.options
                            : FIXED_CHOICES[q.question_type]
                              ? FIXED_CHOICES[q.question_type].map((c) => ({ key: c, text: c }))
                              : null;
                        // "Choose TWO letters": a letter picked in one selection slot is locked in the sibling slot
                        const siblingAnswers =
                          q.question_type === "multiple_choice_multi"
                            ? sec.questions
                                .filter(
                                  (o) =>
                                    o.question_type === "multiple_choice_multi" &&
                                    o.question_number !== q.question_number &&
                                    o.sectionLabel === q.sectionLabel,
                                )
                                .map((o) => answers[String(o.question_number)])
                            : [];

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
                            className={`rounded-lg border p-3.5 ${
                              res
                                ? res.is_correct
                                  ? "border-emerald-300 bg-emerald-50/50"
                                  : "border-red-300 bg-red-50/50"
                                : "border-line bg-paper"
                            }`}
                          >
                            <div className="text-sm font-medium text-ink">
                              <span className="mr-1.5 font-mono font-bold">Q{q.question_number}.</span>
                              {renderGapText(q.prompt)}
                            </div>

                            {choiceList ? (
                              <div className="mt-2 flex flex-wrap gap-2">
                                {choiceList.map((opt) => {
                                  const optVal = opt.key;
                                  const checked = val === optVal;
                                  return (
                                    <label
                                      key={opt.key}
                                      className={`cursor-pointer rounded-md border px-3 py-1.5 text-xs ${
                                        checked
                                          ? "border-accent bg-accent/10 font-semibold text-ink"
                                          : "border-line bg-surface text-ink hover:bg-subtle"
                                      }`}
                                    >
                                      <input
                                        type="radio"
                                        name={`q-${q.question_number}`}
                                        value={optVal}
                                        checked={checked}
                                        disabled={isSubmitted || siblingAnswers.includes(optVal)}
                                        onChange={() =>
                                          setAnswers((prev) => ({ ...prev, [qKey]: optVal }))
                                        }
                                        className="mr-1.5"
                                      />
                                      {opt.text === opt.key ? opt.text : `${opt.key}. ${opt.text}`}
                                    </label>
                                  );
                                })}
                              </div>
                            ) : (
                              <div className="mt-2">
                                <input
                                  type="text"
                                  value={val}
                                  disabled={isSubmitted}
                                  placeholder={
                                    q.word_limit
                                      ? `Nhập tối đa ${q.word_limit} từ...`
                                      : "Nhập đáp án..."
                                  }
                                  onChange={(e) =>
                                    setAnswers((prev) => ({ ...prev, [qKey]: e.target.value }))
                                  }
                                  className="w-full max-w-md rounded-md border border-line bg-surface px-3 py-1.5 text-sm text-ink disabled:bg-subtle"
                                />
                              </div>
                            )}

                            {/* Post-submit answer explanation & evidence_span */}
                            {res && (
                              <div className="mt-2.5 space-y-1 border-t border-line pt-2 text-xs">
                                <div>
                                  <span
                                    className={`font-bold ${
                                      res.is_correct ? "text-emerald-800" : "text-red-800"
                                    }`}
                                  >
                                    {res.is_correct ? "Đúng" : "Sai"}
                                  </span>
                                  {" · "}
                                  Đáp án chuẩn:{" "}
                                  <span className="font-mono font-semibold">
                                    {res.accepted_answers.join(" / ")}
                                  </span>
                                </div>
                                {res.evidence_span && (
                                  <div className="text-muted">
                                    <strong>Dẫn chứng:</strong> &ldquo;{res.evidence_span}&rdquo;
                                  </div>
                                )}
                                {res.explanation && (
                                  <div className="text-muted">
                                    <strong>Giải thích:</strong> {res.explanation}
                                  </div>
                                )}
                              </div>
                            )}
                          </div>
                          </Fragment>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </>
            )}
          </section>
        </div>
      )}

      <ConfirmModal
        open={confirmOpen}
        title="Xác nhận nộp bài"
        description={`${unansweredCount > 0 ? `Bạn còn ${unansweredCount} câu chưa trả lời. ` : ""}Sau khi nộp bài, hệ thống sẽ chấm điểm, mở khóa đáp án chuẩn và script Listening (nếu có). Bạn có chắc chắn muốn nộp?`}
        confirmLabel="Nộp bài ngay"
        busy={submitting}
        onConfirm={() => void handleConfirmSubmit()}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
}
