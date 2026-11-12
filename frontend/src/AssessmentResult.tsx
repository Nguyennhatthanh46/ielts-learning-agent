import { useRef, useState } from "react";
import { criterionLabels } from "./api.ts";
import type { AssessmentPayload, Span } from "./api.ts";
import { locateEvidence } from "./evidence.ts";

export function AssessmentResult({ result, essay, source }: { result: AssessmentPayload; essay: string; source: string }) {
  const { assessment, rubric_sources } = result;
  const [selected, setSelected] = useState<(Span & { quote: string }) | null>(null);
  const submittedEssay = useRef<HTMLElement>(null);
  const highlighted = selected && locateEvidence(essay, selected.quote, selected);

  function showEvidence(evidence: Span & { quote: string }) {
    setSelected(evidence);
    submittedEssay.current?.focus();
  }

  return (
    <section className="results" aria-labelledby="results-title">
      <header className="panel result-header">
        <div>
          <h2 id="results-title">Writing assessment</h2>
          <p className="muted">{assessment.item_id} · {assessment.word_count} words</p>
          <p className="muted">{source}</p>
          <p>{assessment.disclaimer}</p>
        </div>
        <div className="overall">
          <span>Overall band</span>
          <strong>{assessment.overall_band.toFixed(1)}</strong>
        </div>
      </header>
      <div className="result-grid">
        <div className="feedback">
          {assessment.criteria.map((criterion) => (
            <article className="panel" key={criterion.criterion}>
              <div className="criterion-header">
                <h3>{criterionLabels[criterion.criterion]}</h3>
                <span className="band">Band {criterion.band.toFixed(1)}</span>
              </div>
              <p className="verbatim">{criterion.comment}</p>
              <h4>Essay evidence</h4>
              <ul className="evidence-list">
                {criterion.evidence.map((evidence, index) => (
                  <li key={index}>
                    <button type="button" className="evidence-button" onClick={() => showEvidence(evidence)}>
                      <span className="verbatim">{evidence.quote}</span>
                      <span className="muted">Characters {evidence.start_char}–{evidence.end_char}</span>
                    </button>
                  </li>
                ))}
              </ul>
              <h4>Rubric citations</h4>
              {criterion.descriptor_quotes.map(({ chunk_id, quote }, index) => {
                const source = rubric_sources[chunk_id];
                return (
                  <blockquote key={index}>
                    <p className="verbatim">{quote}</p>
                    <a href={`${source.source_url}#page=${source.source_page}`}
                      target="_blank" rel="noreferrer">
                      IELTS Partners PDF · Page {source.source_page}
                    </a>
                  </blockquote>
                );
              })}
            </article>
          ))}
          <section className="panel" aria-labelledby="corrections-title">
            <h3 id="corrections-title">Suggested corrections</h3>
            {assessment.corrections.length === 0 && <p>No specific corrections suggested.</p>}
            <ul className="corrections-list">
              {assessment.corrections.map((correction) => (
                <li key={`${correction.start_char}-${correction.end_char}`}>
                  <span className="muted correction-category">{correction.category}</span>
                  <p>
                    <button type="button" className="inline-evidence" onClick={() => showEvidence({
                      ...correction, quote: correction.original,
                    })}>{correction.original}</button>
                    {" → "}<strong>{correction.suggestion}</strong>
                  </p>
                  <p className="verbatim">{correction.reason}</p>
                </li>
              ))}
            </ul>
          </section>
        </div>
        <section className="panel submitted" tabIndex={-1} ref={submittedEssay} aria-labelledby="submitted-title">
          <h3 id="submitted-title">Submitted essay</h3>
          <div aria-live="polite">
            {selected && !highlighted && <p role="status">The evidence location does not match. “{selected.quote}”</p>}
            <p className="verbatim">
              {highlighted ? <>{highlighted.before}<mark>{highlighted.match}</mark>{highlighted.after}</> : essay}
            </p>
          </div>
        </section>
      </div>
    </section>
  );
}
