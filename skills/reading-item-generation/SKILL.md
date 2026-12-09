---
name: reading-item-generation
description: >
  Generate an original IELTS Academic Reading single passage (600-900 words,
  8-13 questions across at least 3 question types) or Listening single part
  script (400-700 words, 8-10 text-only questions) with verifiable answer keys
  and exact evidence spans for two-layer validation in UC-04. When to trigger:
  when a learner requests a newly generated Reading or Listening practice set in
  UC-04 after topic safety approval, or during a bounded regeneration attempt
  after validator feedback. When NOT to trigger: topic safety screening itself,
  grading submitted Reading/Listening attempts, Writing or Speaking tasks,
  answering general learner chat questions, or synthesizing audio (TTS is
  invoked deterministically by the harness only after validation passes).
allowed-tools:
  - bank_search
  - count_words
---

# Reading and Listening Item Generation

1. Inspect the generation request (`skill`, `topic`, `target_band`) and optionally call `bank_search` to avoid reusing topics or passages already in `PracticeBank` (`similarity <= 0.90`).
2. Compose an original academic text that strictly satisfies word-count bounds verified via `count_words`: `600-900` words for Reading (`single_passage`) or `400-700` words for Listening (`single_part`, 1 monologue speaker or 2 dialogue speakers prefixed `Speaker 1:` / `Speaker 2:` excluded from word count), following `references/generation-rules.md`.
3. Author independent single-slot questions only (never `multiple_choice_multi`): `8-13` questions covering at least `3` distinct `question_type` values for Reading, or `8-10` text-only questions for Listening.
4. Enforce strict completion and selection rules on every question: set integer `word_limit >= 1` (never `null`) and explicit `allow_number` (default `false`) on every completion item, ensure every `accepted_answers` entry for completion appears verbatim in the text within `word_limit`, and ensure every selection answer matches the declared option labels (see `references/validation-contract.md`).
5. Attach an exact verbatim `evidence_span` from the source text and concise `explanation` for every non-`NOT GIVEN` answer key entry, and strictly set `evidence_span = null` for every `NOT GIVEN` answer.
6. Format the draft JSON to match `GeneratedPracticeSet` fields (leaving `audio_path = null` so the harness runs TTS for Listening after validation) and compare structure with `examples/sample_generated_reading_snippet.md` without copying its text.
7. Final Check: verify word count (`600-900` Reading / `400-700` Listening), question count (`8-13` / `8-10`), at least `3` distinct question types for Reading, zero `multiple_choice_multi`, every completion `word_limit >= 1` and verbatim answer within limit, every non-`NOT GIVEN` `evidence_span` verbatim in text, and every `NOT GIVEN` `evidence_span` set to `null`; fix any defect before returning.
