# Two-Layer Validation Contract (UC-04)

Every generated draft undergoes two mandatory verification layers before publication:

## Layer 1 — Deterministic Rules (`validate_generated_item_layer1`)

- **Whole-item checks** (violation immediately discards draft and triggers regeneration without calling Layer 2):
  - Passage/script `word_count` within `600-900` (Reading) or `400-700` (Listening).
  - Question count `N_draft` within `8-13` (Reading) or `8-10` (Listening).
  - At least `3` distinct `question_type` values for Reading.
  - Zero `multiple_choice_multi` questions.
- **Per-question checks** (violations added to `I_layer1_failed`):
  - For all 5 `completion` types (`sentence_completion`, `summary_completion`, `note_completion`, `table_completion`, `short_answer`):
    - `word_limit` MUST be an integer `>= 1` (never `null`).
    - Every entry in `accepted_answers` MUST appear verbatim in the source text.
    - Word count of every accepted answer MUST be `<= word_limit`.
    - When `allow_number` is `false` (default), answers MUST NOT contain digits.
  - For `selection` types: accepted answer MUST match one of the declared option labels.
  - For any answer other than `NOT GIVEN`: `evidence_span` MUST be non-empty and appear verbatim in the source text.
  - For `NOT GIVEN` answers: `evidence_span` MUST be `null`.

## Layer 2 — Blind Solver (`uc04_blind_solver`, `TIER_2`)

- Runs only on questions that passed Layer 1, receiving the text and questions with `answer_key` and `evidence_span` completely hidden.
- Questions whose Blind Solver answer disagrees with `answer_key` are added to `I_layer2_mismatch`.

## Filtering vs. Regeneration

- Combined error set: `I_invalid = I_layer1_failed ∪ I_layer2_mismatch`; `invalid_rate = |I_invalid| / N_draft`.
- If `invalid_rate <= 0.20` AND remaining valid count `N_valid = N_draft - |I_invalid|` still satisfies question count and (`>= 3` Reading types) thresholds: discard `I_invalid`, renumber `1..N_valid`, and publish.
- Otherwise regenerate up to `2` times (3 total attempts); if still failing, return `422 GENERATION_FAILED`.
