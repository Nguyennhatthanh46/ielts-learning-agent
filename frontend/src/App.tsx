import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { getItem, getItems, getSession, login, logout, submitAssessment } from "./api.ts";
import type { Item, ItemSummary, ProgressEvent, Session, Table, TaskType } from "./api.ts";
import { PracticePanel } from "./PracticePanel.tsx";
import { ReviewPanel } from "./ReviewPanel.tsx";
import { WritingChart } from "./WritingChart.tsx";

const tasks: Record<TaskType, string> = { task1: "Task 1", task2: "Task 2" };

function progressMessage(event: ProgressEvent): string {
  if (event.stage === "retrieving_rubric") return "Retrieving the writing rubric…";
  const phase = event.phase === "scoring" ? "assessment" : "suggested corrections";
  if (event.stage === "repairing") return `Repairing ${phase} (attempt ${event.attempt} of 3)…`;
  if (event.stage === "validating") return `Checking ${phase}…`;
  return event.phase === "scoring" ? "Assessing your essay…" : "Preparing suggested corrections…";
}

function DataTable({ table, caption }: { table: Table; caption: string }) {
  return (
    <div className="table-scroll" tabIndex={0} role="region" aria-label={caption}>
      <table>
        <caption>{caption}</caption>
        <thead>
          <tr>{table.columns.map((column) => <th scope="col" key={column}>{column}</th>)}</tr>
        </thead>
        <tbody>
          {table.rows.map((row, index) => (
            <tr key={index}>{row.map((cell, col) => <td key={col}>{cell}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function WritingForm({ onFinished }: { onFinished: () => void }) {
  const [items, setItems] = useState<ItemSummary[]>([]);
  const [itemId, setItemId] = useState("");
  const [item, setItem] = useState<Item | null>(null);
  const [bankError, setBankError] = useState("");
  const [itemError, setItemError] = useState("");
  const [essay, setEssay] = useState("");
  const [pending, setPending] = useState(false);
  const [progress, setProgress] = useState("");
  const [assessmentError, setAssessmentError] = useState("");
  const activeSubmission = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    getItems(controller.signal).then((bank) => {
      setItems(bank);
      setItemId(bank[0]?.item_id ?? "");
    }).catch((error: Error) => {
      if (!controller.signal.aborted) setBankError(error.message);
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!itemId) return;
    const controller = new AbortController();
    getItem(itemId, controller.signal).then(setItem).catch((error: Error) => {
      if (!controller.signal.aborted) setItemError(error.message);
    });
    return () => controller.abort();
  }, [itemId]);

  useEffect(() => () => activeSubmission.current?.abort(), []);

  function selectItem(id: string) {
    if (id === itemId) return;
    setItemId(id);
    setItem(null);
    setItemError("");
    setAssessmentError("");
    setProgress("");
  }

  async function assess(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (activeSubmission.current || !item || item.item_id !== itemId || !essay.trim()) return;
    const controller = new AbortController();
    activeSubmission.current = controller;
    setPending(true);
    setProgress("Submitting your essay…");
    setAssessmentError("");
    try {
      await submitAssessment(itemId, essay, (event) => {
        setProgress(progressMessage(event));
      }, controller.signal);
      setEssay("");
      setProgress("Submitted for teacher review.");
    } catch (error) {
      if (!controller.signal.aborted) {
        setProgress("");
        setAssessmentError(error instanceof Error ? error.message : "The assessment could not be completed.");
      }
    } finally {
      activeSubmission.current = null;
      if (!controller.signal.aborted) {
        setPending(false);
        onFinished();
      }
    }
  }

  return (
    <div className="workspace">
        <section className="panel question" aria-labelledby="question-title">
          <h2 id="question-title">Question</h2>
          <label htmlFor="item">Choose a writing question</label>
          <select id="item" value={itemId} onChange={(event) => selectItem(event.target.value)}
            disabled={!items.length || pending}>
            {!items.length && <option value="">{bankError ? "Questions unavailable" : "Loading questions…"}</option>}
            {(["task1", "task2"] as const).map((task) => (
              <optgroup key={task} label={tasks[task]}>
                {items.filter(({ task_type }) => task_type === task).map(({ item_id, label }) => (
                  <option key={item_id} value={item_id}>{item_id} · {label}</option>
                ))}
              </optgroup>
            ))}
          </select>
          {bankError && <p className="error" role="alert">{bankError}</p>}
          {itemError && <p className="error" role="alert">{itemError}</p>}
          {itemId && !item && !itemError && <p role="status">Loading question…</p>}
          {item && (
            <>
              <p className="prompt">{item.prompt_text}</p>
              {item.task_data?.data && (
                <WritingChart table={item.task_data.data} questionType={item.question_type} title={item.title}>
                  <DataTable table={item.task_data.data} caption="Chart data" />
                </WritingChart>
              )}
              {item.task_data?.table && <DataTable table={item.task_data.table} caption="Table data" />}
            </>
          )}
        </section>
        <form className="panel editor" onSubmit={assess} aria-labelledby="essay-title">
          <h2 id="essay-title"><label htmlFor="essay">Your essay</label></h2>
          <textarea id="essay" value={essay} onChange={(event) => setEssay(event.target.value)}
            readOnly={pending} placeholder="Type or paste your essay here." required />
          <div className="submit-row">
            <button className="primary" type="submit" disabled={!item || !essay.trim() || pending}>
              {pending ? "Assessing…" : "Assess essay"}
            </button>
            <span role="status">{progress}</span>
          </div>
          {assessmentError && <p className="error" role="alert">{assessmentError}</p>}
        </form>
    </div>
  );
}

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [hash, setHash] = useState(window.location.hash);
  const practice = session?.role === "learner" && /^#practice(?:\/[^/]+)?$/.test(hash);
  const practiceAttemptId = practice ? hash.split("/")[1] : undefined;

  useEffect(() => {
    const updateHash = () => setHash(window.location.hash);
    window.addEventListener("hashchange", updateHash);
    return () => window.removeEventListener("hashchange", updateHash);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    getSession(controller.signal).then(setSession).catch((failure: Error) => {
      if (!controller.signal.aborted) setError(failure.message);
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      setSession(await login(String(form.get("username")), String(form.get("password"))));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not sign in.");
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    setBusy(true);
    setError("");
    try {
      await logout();
      setSession(null);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not sign out.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <header className="site-header">
        <div className="shell topbar">
          <div className="brand">
            <span className="brand-mark" aria-hidden="true">IA</span>
            <span>IELTS Learning Agent</span>
          </div>
          {session?.role === "learner" && (
            <nav className="practice-nav" aria-label="Learner workspace">
              <a href="#writing" aria-current={practice ? undefined : "page"}>Writing</a>
              <a href="#practice" aria-current={practice ? "page" : undefined}>Practice</a>
            </nav>
          )}
          {session && <div className="account">
            <span>{session.username}</span>
            <button type="button" className="secondary" disabled={busy} onClick={signOut}>Sign out</button>
          </div>}
        </div>
      </header>
      <main className="shell main-content">
        {session && error && <p className="error" role="alert">{error}</p>}
        {loading ? <p role="status">Checking session…</p> : session ? (
          <div key={session.id}>
            {!practiceAttemptId && <header className="workspace-heading">
              <h1>{practice ? "Reading & Listening" : session.role === "learner" ? "Writing practice" : "Writing review"}</h1>
              {practice ? <p>Choose an exercise from the bank or generate one by topic and target band.</p>
                : session.role === "learner" ? <p>Choose a question and submit your essay for teacher review.</p>
                  : <p>Review submissions from your class before publishing their results.</p>}
            </header>}
            {practice ? <PracticePanel attemptId={practiceAttemptId} /> : (
              <>
                {session.role === "learner" && <WritingForm onFinished={() => setRefresh((value) => value + 1)} />}
                <ReviewPanel role={session.role} refresh={refresh} />
              </>
            )}
          </div>
        ) : (
          <form className="panel login" onSubmit={signIn}>
            <header className="workspace-heading">
              <h1>Sign in</h1>
              <p>Use your learner or teacher account.</p>
            </header>
            {error && <p className="error" role="alert">{error}</p>}
            <div className="field">
              <label htmlFor="username">Username</label>
              <input id="username" name="username" autoComplete="username" required />
            </div>
            <div className="field">
              <label htmlFor="password">Password</label>
              <input id="password" name="password" type="password" autoComplete="current-password" required />
            </div>
            <button className="primary" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
          </form>
        )}
      </main>
    </>
  );
}
