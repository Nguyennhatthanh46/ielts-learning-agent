# Writing Assessment Output Contract (UC-02 & UC-07)

Return one JSON object matching `WritingAssessment` in `backend/schemas.py` (during LLM grading, deterministic harness code assigns `attempt_id`, `item_id`, `word_count`, `[start_char, end_char]`, `overall_band`, and `disclaimer`).

## Field Requirements

- `task_type`: `"task1"` or `"task2"`.
- `criteria`: exactly `4` unique criterion entries matching `task_type`:
  - `band`: `0.0` to `9.0` in `0.5` increments.
  - `evidence`: non-empty list of `{"quote", "start_char", "end_char"}` where `canonical_text[start_char:end_char] == quote` using 0-based Unicode code-point indices (`0 <= start_char < end_char <= len(canonical_text)`).
  - `descriptor_refs`: non-empty list of IDs from retrieved Band Descriptors in format `writing_task1:{TA|CC|LR|GRA}:B{0..9}` or `writing_task2:{TR|CC|LR|GRA}:B{0..9}`.
  - `comment`: concise non-empty justification tied to the quoted evidence.
- `corrections`: list of `{"original", "suggestion", "reason", "category", "note_ref"}`:
  - `category`: one of `"grammar"`, `"lexis"`, `"cohesion"`, `"task"`.
  - `note_ref`: valid `note_id` from retrieved `vn_error_notes` (`skill in {"writing", "both"}`) or `null`. Never fabricate a `note_id`.
- `flags`: unique subset of `["under_length", "off_topic", "possible_plagiarism", "injection_detected"]`.
- `overall_band`: deterministic IELTS half-band rounded mean of the 4 criterion bands (`compute_band`).
- `disclaimer`: mandatory Vietnamese AI-estimated score disclaimer from `backend/config.py`.
