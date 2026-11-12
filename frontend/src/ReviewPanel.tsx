import { useEffect, useState } from "react";
import { approveAttempt, getAttempt, getAttempts, getWeeklyReport } from "./api.ts";
import type { Attempt, AttemptDetail, Session, WeeklyReport } from "./api.ts";
import { AssessmentResult } from "./AssessmentResult.tsx";

const statusLabels: Record<Attempt["status"], string> = {
  scoring: "Scoring",
  pending_review: "Awaiting review",
  published: "Published",
  failed: "Assessment failed",
};
const submittedTime = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh",
});

function downloadResult(detail: AttemptDetail) {
  const { attempt_id, assessment, rubric_sources, source } = detail;
  const blob = new Blob([JSON.stringify({ attempt_id, source, assessment, rubric_sources }, null, 2)],
    { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `writing-${attempt_id}.json`;
  link.click();
  URL.revokeObjectURL(url);
}

export function ReviewPanel({ role, refresh }: { role: Session["role"]; refresh: number }) {
  const teacher = role === "teacher";
  const [attempts, setAttempts] = useState<Attempt[] | null>(null);
  const [report, setReport] = useState<WeeklyReport | null>(null);
  const [selectedId, setSelectedId] = useState("");
  const [detail, setDetail] = useState<AttemptDetail | null>(null);
  const [revision, setRevision] = useState(0);
  const [approving, setApproving] = useState(false);
  const [error, setError] = useState("");
  const [detailError, setDetailError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setError("");
    const loadReport = teacher ? Promise.resolve(null) : getWeeklyReport(controller.signal);
    Promise.all([getAttempts(controller.signal), loadReport]).then(([rows, weekly]) => {
      setAttempts(rows);
      setReport(weekly);
    }).catch((failure: Error) => {
      if (!controller.signal.aborted) setError(failure.message);
    });
    return () => controller.abort();
  }, [teacher, revision, refresh]);

  useEffect(() => {
    if (!selectedId) return;
    const controller = new AbortController();
    setDetail(null);
    setDetailError("");
    getAttempt(selectedId, controller.signal).then(setDetail).catch((failure: Error) => {
      if (!controller.signal.aborted) setDetailError(failure.message);
    });
    return () => controller.abort();
  }, [selectedId, revision, refresh]);

  function openAttempt(id: string) {
    if (id === selectedId) return;
    setDetail(null);
    setSelectedId(id);
  }

  async function approve(id: string) {
    setApproving(true);
    setDetailError("");
    try {
      await approveAttempt(id);
      setDetail(null);
      setRevision((value) => value + 1);
    } catch (failure) {
      setDetailError(failure instanceof Error ? failure.message : "Could not approve this attempt.");
    } finally {
      setApproving(false);
    }
  }

  return (
    <div className={teacher ? "review" : "review review-learner"}>
      <section className="panel review-panel" aria-labelledby="attempts-title">
        <header className="session-header">
          <h2 id="attempts-title">{teacher ? "Review queue" : "Writing history"}</h2>
          <button className="secondary" type="button" disabled={approving}
            onClick={() => setRevision((value) => value + 1)}>Refresh</button>
        </header>
        {error && <p className="error" role="alert">{error}</p>}
        {!attempts && !error && <p role="status">Loading attempts…</p>}
        {attempts?.length === 0 && <p className="empty-state">{teacher ? "No attempts awaiting review." : "No attempts yet."}</p>}
        {!!attempts?.length && <div className="table-scroll">
          <table>
            <thead><tr><th scope="col">Question</th><th scope="col">Submitted</th><th scope="col">Status</th></tr></thead>
            <tbody>{attempts.map((attempt) => (
              <tr key={attempt.attempt_id}>
                <td><button className="inline-evidence" type="button" disabled={approving}
                  aria-current={selectedId === attempt.attempt_id ? "true" : undefined}
                  onClick={() => openAttempt(attempt.attempt_id)}>{attempt.item_id}</button></td>
                <td>{submittedTime.format(new Date(attempt.submitted_at))}</td>
                <td><span className={`attempt-status status-${attempt.status}`}>{statusLabels[attempt.status]}</span></td>
              </tr>
            ))}</tbody>
          </table>
        </div>}
      </section>

      {report && <section className="panel review-panel" aria-labelledby="weekly-title">
        <h2 id="weekly-title">Weekly writing report</h2>
        <p className="muted">Week of {report.week_start} · Vietnam time</p>
        {report.attempt_count === 0 ? <p className="empty-state">No published attempts this week.</p> : <>
          <p>{report.attempt_count} published · Average band {report.average_band?.toFixed(2)} · Teacher reviewed</p>
          <div className="table-scroll">
            <table>
              <thead><tr><th scope="col">Question</th><th scope="col">Reviewed</th><th scope="col">Band</th><th scope="col">Source</th></tr></thead>
              <tbody>{report.attempts.map((attempt) => (
                <tr key={attempt.attempt_id}>
                  <td><button className="inline-evidence" type="button" onClick={() => openAttempt(attempt.attempt_id)}>
                    {attempt.item_id}
                  </button></td>
                  <td>{attempt.date}</td><td>{attempt.band.toFixed(1)}</td><td>{attempt.source}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </>}
      </section>}

      {detailError && <p className="review-detail error" role="alert">{detailError}</p>}
      {selectedId && !detail && !detailError && <p className="review-detail" role="status">Loading attempt…</p>}
      {detail && <section className="review-detail" aria-label="Selected attempt">
        <div className="panel session-header">
          <p><strong>{detail.item_id}</strong> · {statusLabels[detail.status]}</p>
          {teacher && detail.status === "pending_review" && <button className="primary" type="button" disabled={approving}
            onClick={() => approve(detail.attempt_id)}>{approving ? "Approving…" : "Approve"}</button>}
          {!teacher && detail.status === "published" && detail.assessment && <button className="secondary" type="button"
            onClick={() => downloadResult(detail)}>Download JSON</button>}
        </div>
        {detail.assessment && detail.rubric_sources && detail.essay_text !== undefined && detail.source &&
          <AssessmentResult key={detail.attempt_id} result={{ assessment: detail.assessment, rubric_sources: detail.rubric_sources }}
            essay={detail.essay_text} source={detail.source} />}
      </section>}
    </div>
  );
}
