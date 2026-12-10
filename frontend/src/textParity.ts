/**
 * Shared text canonicalization, word counting, and Unicode code-point slicing (P1 - T18).
 * Mirrors backend/deterministic.py 100% against tests/fixtures/text_parity.json.
 */

const DEFAULT_SPEAKER_RE = /^[ \t]*Speaker\s+[12]\s*:\s*/gim;
const ALNUM_RE = /[\p{L}\p{N}]/u;

function escapeRegex(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Normalize CRLF/CR line endings to LF without mutating any other character. */
export function canonicalizeText(text: string): string {
  return text.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
}

/** Strip line-leading Listening speaker labels before counting words. */
export function stripListeningSpeakerPrefixes(
  text: string,
  speakers?: readonly string[] | null,
  stripSpeakerPrefixes = false,
): string {
  const cleaned = canonicalizeText(text);
  if (speakers && speakers.length > 0) {
    const escaped = speakers
      .map((name) => name.trim())
      .filter((name) => name.length > 0)
      .map(escapeRegex);
    const pattern = `^[ \\t]*(?:${["Speaker\\s+[12]", ...escaped].join("|")})\\s*:\\s*`;
    return cleaned.replace(new RegExp(pattern, "gim"), "");
  }
  if (stripSpeakerPrefixes) {
    return cleaned.replace(DEFAULT_SPEAKER_RE, "");
  }
  return cleaned;
}

/**
 * Count words by whitespace splitting and keeping tokens with >= 1 Unicode letter/digit.
 * Hyphenated words, contractions, and formatted numbers each count as 1 word.
 */
export function countWords(
  text: string,
  speakers?: readonly string[] | null,
  stripSpeakerPrefixes = false,
): number {
  const cleaned = stripListeningSpeakerPrefixes(text, speakers, stripSpeakerPrefixes).trim();
  if (!cleaned) {
    return 0;
  }
  let total = 0;
  for (const token of cleaned.split(/\s+/)) {
    if (ALNUM_RE.test(token)) {
      total += 1;
    }
  }
  return total;
}

/** Slice canonicalized text by Python-compatible Unicode code-point offsets. */
export function sliceUnicode(text: string, start: number, end?: number): string {
  return Array.from(canonicalizeText(text)).slice(start, end).join("");
}

/** Count Unicode code points of canonicalized text (matches Python len(canonical_text)). */
export function unicodeLength(text: string): number {
  return Array.from(canonicalizeText(text)).length;
}
