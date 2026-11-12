import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  createPracticeAttempt, generatePracticeItem, getPracticeAttempt, getPracticeAudio, getPracticeItems,
  submitPracticeAttempt,
} from "./api.ts";
import type { PracticeItem, PracticeQuestion, PracticeResult, PracticeSkill } from "./api.ts";
import { locateEvidence } from "./evidence.ts";

const skills = { reading: "Reading", listening: "Listening" };
const factOptions = [
  { id: "true", text: "True" }, { id: "false", text: "False" }, { id: "not_given", text: "Not Given" },
];

function questionOptions(question: PracticeQuestion) {
  return question.kind === "true_false_not_given" ? factOptions : question.options ?? [];
}

function answerLabel(question: PracticeQuestion, answer: string | null) {
  if (answer === null) return "Unanswered";
  const option = questionOptions(question).find(({ id }) => id === answer);
  if (!option) return answer;
  return question.kind === "multiple_choice" ? `${option.id}. ${option.text}` : option.text;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The server could not complete the request.";
}

function PracticeBank() {
  const [bank, setBank] = useState<Awaited<ReturnType<typeof getPracticeItems>> | null>(null);
  const [itemId, setItemId] = useState("");
  const [skill, setSkill] = useState<PracticeSkill>("reading");
  const [topic, setTopic] = useState("");
  const [band, setBand] = useState(6);
  const [busy, setBusy] = useState<"starting" | "generating" | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    getPracticeItems(controller.signal).then((loaded) => {
      setBank(loaded);
      setItemId(loaded.items[0]?.item_id ?? "");
      setTopic(loaded.topics[0]?.id ?? "");
    }).catch((failure) => {
      if (!controller.signal.aborted) setError(errorMessage(failure));
    });
    return () => controller.abort();
  }, []);

  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!itemId || busy) return;
    setBusy("starting");
    setError("");
    try {
      const { attempt_id } = await createPracticeAttempt(itemId);
      if (window.location.hash === "#practice") window.location.hash = `practice/${attempt_id}`;
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(null);
    }
  }

  async function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!topic || busy) return;
    setBusy("generating");
    setError("");
    try {
      const item = await generatePracticeItem({ skill, topic, target_band: band });
      setBank((previous) => previous && { ...previous, items: [...previous.items, item] });
      setItemId(item.item_id);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(null);
    }
  }

  function itemLabel(item: PracticeItem) {
    return `${item.title} · Target band ${item.target_band.toFixed(1)}`;
  }

  if (!bank) {
    return error ? <p role="alert" className="error">{error}</p> : <p role="status">Loading practice exercises…</p>;
  }

  return (
    <>
      <div className="workspace practice-bank">
        <form className="panel question" onSubmit={start}>
          <h2>Choose an exercise</h2>
          <label htmlFor="practice-item">Exercise</label>
          <select id="practice-item" value={itemId} onChange={(event) => setItemId(event.target.value)}
            disabled={busy !== null || !bank.items.length}>
            {!bank.items.length && <option value="">No exercises yet</option>}
            {(Object.keys(skills) as PracticeSkill[]).map((kind) => (
              <optgroup label={skills[kind]} key={kind}>
                {bank.items.filter((item) => item.skill === kind).map((item) => (
                  <option key={item.item_id} value={item.item_id}>{itemLabel(item)}</option>
                ))}
              </optgroup>
            ))}
          </select>
          <button className="primary" disabled={!itemId || busy !== null}>
            {busy === "starting" ? "Opening…" : "Start exercise"}
          </button>
        </form>
        <form className="panel question" onSubmit={generate}>
          <h2>Generate an exercise</h2>
          <label htmlFor="practice-skill">Skill</label>
          <select id="practice-skill" value={skill} disabled={busy !== null}
            onChange={(event) => setSkill(event.target.value as PracticeSkill)}>
            <option value="reading">Reading</option>
            <option value="listening">Listening</option>
          </select>
          <label htmlFor="practice-topic">Topic</label>
          <select id="practice-topic" value={topic} disabled={busy !== null}
            onChange={(event) => setTopic(event.target.value)}>
            {bank.topics.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
          </select>
          <label htmlFor="practice-band">Target band</label>
          <select id="practice-band" value={band} disabled={busy !== null}
            onChange={(event) => setBand(Number(event.target.value))}>
            {Array.from({ length: 19 }, (_, index) => index / 2).map((value) => (
              <option key={value} value={value}>{value.toFixed(1)}</option>
            ))}
          </select>
          <button className="secondary" disabled={!topic || busy !== null}>
            {busy === "generating" ? "Generating…" : "Generate exercise"}
          </button>
          {busy === "generating" && <p role="status">
            {skill === "listening" ? "Generating and verifying the exercise and preparing audio…" :
              "Generating and verifying the exercise…"}
          </p>}
        </form>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
    </>
  );
}

function ListeningPlayer({ id }: { id: string }) {
  const [source, setSource] = useState("");
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let url: string | undefined;
    getPracticeAudio(id, controller.signal).then((audio) => {
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(audio);
      setSource(url);
    }).catch((failure) => {
      if (!controller.signal.aborted) setError(errorMessage(failure));
    });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [id, retry]);

  if (error) return (
    <>
      <p className="error" role="alert">{error}</p>
      <button type="button" className="secondary" onClick={() => {
        setError("");
        setSource("");
        setRetry((count) => count + 1);
      }}>Retry audio</button>
    </>
  );
  if (!source) return <p role="status">Preparing audio…</p>;
  return <audio className="practice-audio" controls src={source} aria-label="Listening audio"
    onError={() => setError("The audio could not be played.")} />;
}

function PracticeExercise({ id }: { id: string }) {
  const [attempt, setAttempt] = useState<Awaited<ReturnType<typeof getPracticeAttempt>> | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<PracticeResult>();
  const [selectedEvidence, setSelectedEvidence] = useState<PracticeResult["results"][number]["evidence_span"]>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    getPracticeAttempt(id, controller.signal).then((loaded) => {
      setAttempt(loaded);
      setResult(loaded.result);
    }).catch((failure) => {
      if (!controller.signal.aborted) setError(errorMessage(failure));
    });
    return () => controller.abort();
  }, [id]);

  async function submit() {
    if (!confirming || busy) return;
    setBusy(true);
    setError("");
    try {
      setResult(await submitPracticeAttempt(id, Object.fromEntries(
        Object.entries(answers).filter(([, value]) => value.trim()),
      )));
      setConfirming(false);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  if (!attempt) {
    return error ? <p className="error" role="alert">{error}</p> : <p role="status">Loading exercise…</p>;
  }
  const { item } = attempt;
  const text = item.text ?? result?.transcript;
  const highlight = text && selectedEvidence && locateEvidence(text, selectedEvidence.quote, selectedEvidence);
  return (
    <>
      <header className="workspace-heading">
        <h1>{item.title}</h1>
        <p>{skills[item.skill]} · Target band {item.target_band.toFixed(1)}</p>
      </header>
      <div className="workspace">
        <section className="panel question" aria-labelledby="practice-title">
          <h2 id="practice-title">
            {item.skill === "reading" ? "Reading passage" : result ? "Listening transcript" : "Listening audio"}
          </h2>
          {item.skill === "listening" && !result && <ListeningPlayer id={id} />}
          {text && <p className="verbatim">
            {highlight ? <>{highlight.before}<mark>{highlight.match}</mark>{highlight.after}</> : text}
          </p>}
        </section>
        <section className="panel editor" aria-labelledby="practice-questions">
          <h2 id="practice-questions">{result ? "Results" : "Questions"}</h2>
          {result && <p className="practice-score" role="status">
            <strong>{result.correct_count} / {result.total_questions}</strong> correct
          </p>}
          {item.questions.map((question, index) => {
            const qid = question.question_id;
            const row = result?.results.find(({ question_id }) => question_id === qid);
            return (
              <fieldset key={qid} className="practice-question" disabled={confirming || busy}>
                <legend>{index + 1}. {question.prompt}</legend>
                {row ? (
                  <>
                    <p className={row.is_correct ? "answer-correct" : "answer-incorrect"}>
                      <strong>{row.is_correct ? "Correct" : "Incorrect"}</strong>
                    </p>
                    <p>Your answer · {answerLabel(question, row.submitted_answer)}</p>
                    <p>Correct answer · {answerLabel(question, row.correct_answer)}</p>
                    {row.evidence_span && (
                      <button type="button" className="evidence-button"
                        aria-pressed={selectedEvidence === row.evidence_span}
                        onClick={() => setSelectedEvidence(row.evidence_span)}>
                        <span className="muted">Show in text</span>
                        <span className="verbatim">{row.evidence_span.quote}</span>
                      </button>
                    )}
                  </>
                ) : question.kind === "sentence_completion" ? (
                  <label className="field">
                    {question.max_words === 1 ? "No more than one word" : "No more than two words"}
                    <input value={answers[qid] ?? ""}
                      onChange={(event) => setAnswers({ ...answers, [qid]: event.target.value })} />
                  </label>
                ) : questionOptions(question).map(({ id, text }) => (
                  <label className="practice-choice" key={id}>
                    <input type="radio" name={qid} value={id} checked={answers[qid] === id}
                      onChange={() => setAnswers({ ...answers, [qid]: id })} />
                    {question.kind === "multiple_choice" ? `${id}. ${text}` : text}
                  </label>
                ))}
              </fieldset>
            );
          })}
          {!result && (confirming ? (
            <>
              <p>Submit these answers? Unanswered questions count as incorrect. You cannot edit answers after submission.</p>
              <div className="submit-row">
                <button type="button" className="primary" disabled={busy} onClick={submit}>
                  {busy ? "Submitting…" : "Confirm submission"}
                </button>
                <button type="button" className="secondary" disabled={busy} onClick={() => setConfirming(false)}>
                  Keep working
                </button>
              </div>
            </>
          ) : <button type="button" className="primary" onClick={() => setConfirming(true)}>Review and submit</button>)}
          {error && <p className="error" role="alert">{error}</p>}
        </section>
      </div>
    </>
  );
}

export function PracticePanel({ attemptId }: { attemptId?: string }) {
  if (!attemptId) return <PracticeBank />;
  return (
    <>
      <p className="practice-back"><a href="#practice">← Back to exercises</a></p>
      <PracticeExercise key={attemptId} id={attemptId} />
    </>
  );
}
