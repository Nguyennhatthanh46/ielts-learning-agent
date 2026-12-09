# Speaking Assessment Output Contract (UC-03)

## Criteria and Scoring Rules

- Retrieve all `10` bands (`0..9`) for `Fluency and Coherence` (`FC`), `Lexical Resource` (`LR`), and `Grammatical Range and Accuracy` (`GRA`) via `retrieve_descriptors("speaking", ["FC", "LR", "GRA"], include_vn_notes=True)`.
- Score each assessed criterion on a `0.5` step scale in `[0.0, 9.0]`.
- In `modality = "text"`, ALWAYS force:
  - `criterion = "Pronunciation"`
  - `status = "not_assessed"`
  - `band = null`
  - `evidence = []`
  - `descriptor_refs = []`
- Compute `overall_band` deterministically as the IELTS 0.5-rounded mean of `[FC, LR, GRA]` (`compute_band`).

## Verbatim Evidence and Corrections

- Every `evidence` item must specify `turn_index` and `quote` where:
  1. `transcript[turn_index].speaker == "candidate"`.
  2. `quote` appears verbatim as a substring of `transcript[turn_index].text`.
- Every `descriptor_refs` entry must belong to the retrieved Speaking Band Descriptors.
- Every non-null `corrections[].note_ref` must belong to the retrieved `vn_error_notes` (`skill in {"speaking", "both"}`).
- Allowed `flags`: `["off_topic", "short_responses", "injection_detected"]` (unique items).
- Always populate non-empty `modality_limitation_note` explaining that pronunciation and acoustic fluency were not assessed in text mode, plus the standard AI `disclaimer`.
