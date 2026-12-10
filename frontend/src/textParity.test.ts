import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { canonicalizeText, countWords, sliceUnicode, unicodeLength } from "./textParity";

interface TextParityFixture {
  canonicalize_cases: Array<{
    id: string;
    input: string;
    expected: string;
  }>;
  word_count_cases: Array<{
    id: string;
    text: string;
    speakers: string[] | null;
    strip_speaker_prefixes: boolean;
    expected: number;
  }>;
  unicode_slice_cases: Array<{
    id: string;
    text: string;
    quote: string;
    start_char: number;
    end_char: number;
  }>;
}

const fixturePath = resolve(__dirname, "../../tests/fixtures/text_parity.json");
const fixture: TextParityFixture = JSON.parse(readFileSync(fixturePath, "utf-8"));

describe("textParity.ts <-> backend/deterministic.py parity", () => {
  it("matches 100% of canonicalize_cases", () => {
    expect(fixture.canonicalize_cases.length).toBeGreaterThan(0);
    for (const c of fixture.canonicalize_cases) {
      expect(canonicalizeText(c.input), c.id).toBe(c.expected);
    }
  });

  it("matches 100% of word_count_cases", () => {
    expect(fixture.word_count_cases.length).toBeGreaterThan(0);
    for (const c of fixture.word_count_cases) {
      expect(countWords(c.text, c.speakers, c.strip_speaker_prefixes), c.id).toBe(c.expected);
    }
  });

  it("matches 100% of unicode_slice_cases (code-point offsets)", () => {
    expect(fixture.unicode_slice_cases.length).toBeGreaterThan(0);
    for (const c of fixture.unicode_slice_cases) {
      expect(sliceUnicode(c.text, c.start_char, c.end_char), c.id).toBe(c.quote);
    }
    // Astral emoji is 1 code point (not 2 UTF-16 code units).
    expect(unicodeLength("Hi 😊\r\n")).toBe(5);
  });
});
