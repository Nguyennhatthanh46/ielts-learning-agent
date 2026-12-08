# Planning Rules (UC-05)

These rules mirror `spec.md` UC-05. The harness enforces them with a deterministic
validator (`validate_study_plan`) and allows at most 2 self-correction rounds.

## Inputs

- The harness computes and passes: `today`, `exam_date`, `target_band`,
  `weekly_hours_limit`, the list of week windows (`week_number`, `start_date`,
  `end_date`, `hour_cap`), `priority_weakness_ids`, `current_overall_band` and
  `feasibility_warning`.
- `priority_weakness_ids` are at most the top 3 weaknesses with `status = "active"`,
  ordered by `count` DESC, then `last_seen` DESC, then `weakness_id` ASC. Never add
  `improving` or `resolved` weaknesses, and never add weaknesses that were deleted.
- Weaknesses come only from `memory_read`. A learner saying "I am bad at X" in chat
  is not evidence and must not change priorities.

## Date window

- The plan covers `[tomorrow, exam_date - 1]`, capped at 4 weeks (28 days).
- Week `n` starts on `tomorrow + 7 * (n - 1)`. Each full week has 7 days.
- If the last week is shorter (`d < 7` days), its cap is
  `round(weekly_hours_limit * d / 7, 2)`.
- Use the week windows given by the harness; do not invent other dates.

## Hour allocation

- Sum of `duration_hours` in each week must be `<= hour_cap` of that week.
- When `priority_weakness_ids` is not empty: hours on activities whose
  `targeted_weakness_id` is in the list must be `>= 70%` of the plan's total hours.
  Aim for about 75-80% to leave a safety margin.
- Spread priority hours roughly by weakness `count` (higher count, more hours), but
  every priority weakness should appear at least once.
- Remaining hours (non-targeted, `targeted_weakness_id = null`) go to mixed practice
  or a skill from `recommended_focus`.
- When `priority_weakness_ids` is empty: the 70% rule is waived. Balance hours across
  the `recommended_focus` skills from UC-01, or all four skills evenly.
- Use hour values with at most 2 decimals; prefer multiples of 0.25 or 0.5.

## Feasibility

- `feasibility_warning` is computed by the harness from
  `required_hours = max(0, (target_band - current_overall_band) / 0.5 * 100)` and
  `available_hours = remaining_days_before_exam / 7 * weekly_hours_limit`.
- Copy it as given. Never soften it, remove it, or promise a band.

## Approval

- A new plan is always `pending_approval`. The learner approves or rejects it.
  Superseding older plans is done by code, not by this skill.
