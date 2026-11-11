import type { Span } from "./api.ts";

export function locateEvidence(essay: string, quote: string, { start_char, end_char }: Span) {
  const points = Array.from(essay);
  if (!Number.isInteger(start_char) || !Number.isInteger(end_char)
      || start_char < 0 || start_char >= end_char || end_char > points.length
      || points.slice(start_char, end_char).join("") !== quote) {
    return null;
  }
  return {
    before: points.slice(0, start_char).join(""),
    match: quote,
    after: points.slice(end_char).join(""),
  };
}
