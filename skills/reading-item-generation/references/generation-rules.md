# Reading & Listening Generation Rules (UC-04)

## Scope and Word-Count Bounds

- **Reading (`question_type = "single_passage"`):**
  - Academic prose passage of `600-900` words.
  - `8-13` independent questions covering at least `3` distinct `question_type` values.
  - Permitted types: `true_false_not_given`, `yes_no_not_given`, `multiple_choice`, `matching_headings`, `matching_information`, `matching_features`, `matching_sentence_endings`, `sentence_completion`, `summary_completion`, `note_completion`, `table_completion`, `short_answer`.
  - Forbidden in UC-04 generation: `multiple_choice_multi` (multi-slot paired answers).
- **Listening (`question_type = "single_part"`):**
  - Spoken script of `400-700` words (excluding speaker prefixes `Speaker 1:` / `Speaker 2:`).
  - Either `1` monologue speaker or `2` dialogue speakers using consistent `Speaker 1:` / `Speaker 2:` line prefixes.
  - `8-10` text-only questions (no map/diagram image dependency, no `multiple_choice_multi`).
  - Do NOT call `tts_speak`; the harness synthesizes audio deterministically after 2-layer validation passes.

## Originality and Topic Safety

- Content must be 100% original academic material (zero copyrighted Cambridge or commercial test text).
- Avoid sensitive, violent, hateful, or unethical topics (handled upstream by `uc04_topic_safety`, which returns `400 TOPIC_REJECTED` + 3 academic alternatives).
- Bank deduplication threshold: `max(cosine_sim, word_5gram_containment) <= 0.90` against existing `PracticeBank` items of the same skill.
