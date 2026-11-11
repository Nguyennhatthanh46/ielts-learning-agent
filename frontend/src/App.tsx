import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { getItem, getItems, submitAssessment } from "./api.ts";
import type { Item, ItemSummary, ProgressEvent, ResultEvent, Table, TaskType } from "./api.ts";
import { AssessmentResult } from "./AssessmentResult.tsx";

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

export function App() {
  const [items, setItems] = useState<ItemSummary[]>([]);
  const [itemId, setItemId] = useState("");
  const [item, setItem] = useState<Item | null>(null);
  const [bankError, setBankError] = useState("");
  const [itemError, setItemError] = useState("");
  const [essay, setEssay] = useState("");
  const [pending, setPending] = useState(false);
  const [progress, setProgress] = useState("");
  const [assessmentError, setAssessmentError] = useState("");
  const [completed, setCompleted] = useState<{ result: ResultEvent; essay: string } | null>(null);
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
    setItemId(id);
    setItem(null);
    setItemError("");
    setAssessmentError("");
    setProgress("");
    setCompleted(null);
  }

  async function assess(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (activeSubmission.current || !item || item.item_id !== itemId || !essay.trim()) return;
    const controller = new AbortController();
    activeSubmission.current = controller;
    const submittedEssay = essay;
    setPending(true);
    setProgress("Submitting your essay…");
    setAssessmentError("");
    setCompleted(null);
    try {
      const result = await submitAssessment(itemId, submittedEssay, (event) => {
        setProgress(progressMessage(event));
      }, controller.signal);
      setCompleted({ result, essay: submittedEssay });
      setProgress("Assessment ready.");
    } catch (error) {
      if (!controller.signal.aborted) {
        setProgress("");
        setAssessmentError(error instanceof Error ? error.message : "The assessment could not be completed.");
      }
    } finally {
      activeSubmission.current = null;
      setPending(false);
    }
  }

  return (
    <main className="shell">
      <header className="page-header">
        <h1>IELTS Writing Practice</h1>
      </header>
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
              {item.task_data?.data && <DataTable table={item.task_data.data} caption="Chart data" />}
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
      {completed && <AssessmentResult result={completed.result} essay={completed.essay} />}
    </main>
  );
}
