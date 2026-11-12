import assert from "node:assert/strict";
import test from "node:test";
import { readAssessment } from "../src/api.ts";
import { locateEvidence } from "../src/evidence.ts";

function stream(...events) {
  const encoder = new TextEncoder();
  const bytes = encoder.encode(events.map((event) => JSON.stringify(event) + "\n").join(""));
  return new ReadableStream({
    start(controller) {
      for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    },
  });
}

test("decodes progress and UTF-8 content split across network chunks", async () => {
  const progress = { type: "progress", stage: "retrieving_rubric" };
  const result = { type: "pending_review", status: "pending_review", attempt_id: "test-attempt" };
  const received = [];
  assert.deepEqual(await readAssessment(stream(progress, result), (event) => received.push(event)), result);
  assert.deepEqual(received, [progress]);
  const error = { type: "error", error: { code: "assessment_failed", message: "Bài viết 🚲" } };
  await assert.rejects(readAssessment(stream(progress, error), () => {}), /Bài viết 🚲/);
});

test("reports interruption when the response ends before the terminal event", async () => {
  await assert.rejects(
    readAssessment(stream({ type: "progress", stage: "retrieving_rubric" }), () => {}),
    /connection was interrupted/,
  );
});

test("reports the API error and rejects events after a terminal result", async () => {
  const error = { type: "error", error: { code: "assessment_failed", message: "Could not assess." } };
  await assert.rejects(readAssessment(stream(error), () => {}), /Could not assess/);
  await assert.rejects(readAssessment(stream({ type: "pending_review" }, error), () => {}), /interrupted/);
});

test("locates Python code-point offsets with emoji and CRLF", () => {
  const essay = "🚲 Hà Nội\r\nA city.\nEnd.";
  const span = { start_char: 10, end_char: 17 };
  assert.deepEqual(locateEvidence(essay, "A city.", span), {
    before: "🚲 Hà Nội\r\n",
    match: "A city.",
    after: "\nEnd.",
  });
  assert.equal(locateEvidence(essay, "A city.", { ...span, start_char: 11 }), null);
});
