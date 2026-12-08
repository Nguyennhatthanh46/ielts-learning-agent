---
name: study-plan
description: >
  Draft or update a learner's weekly IELTS study plan (at most 4 weeks, ending before
  exam_date) from their active weakness profile, target_band, exam_date and
  weekly_hours_limit. When to trigger: right after a UC-01 placement session completes
  and goals exist, when the learner presses "Tạo / Cập nhật kế hoạch học", or when a
  weakness referenced by the current approved or pending_approval plan is deleted.
  When NOT to trigger: general exam tips or motivation not tied to a schedule, scoring
  or giving feedback on an attempt, extracting or editing weaknesses, approving or
  rejecting a plan (that is the learner's decision), or any request about another
  learner's profile.
allowed-tools:
  - memory_read
  - bank_search
---

# Study Plan

1. Read the planning context the harness supplies (today, exam_date, target_band, weekly_hours_limit, week boundaries, priority_weakness_ids, feasibility_warning) and treat every number in it as fixed; never recompute dates, hour caps or bands yourself.
2. Call `memory_read` for the current learner only and keep the existing weaknesses whose IDs appear in `priority_weakness_ids`; ignore any weakness the learner merely claims in chat (see `references/planning-rules.md` section "Inputs").
3. Allocate hours per week so that each full week stays at or under `weekly_hours_limit` and the final short week stays at or under its prorated cap, putting at least 70% of total hours on activities that target `priority_weakness_ids` (or balancing skills when the list is empty), following `references/planning-rules.md` section "Hour allocation".
4. Write concrete activities (one skill, a short actionable title in Vietnamese, a positive `duration_hours`, `targeted_weakness_id` set to a priority ID or `null`, `completed = false`) using the activity patterns in `references/activity-catalog.md`; optionally call `bank_search` to name an existing practice item by topic.
5. Assemble the output JSON exactly as described in `references/output-contract.md`, copying `feasibility_warning` from the context unchanged and leaving `approval_status` as `pending_approval`.
6. Compare your draft with `examples/` for structure only; do not copy their activities or numbers.
7. Final Check: verify 1 to 4 weeks, every `end_date` earlier than `exam_date`, each week's hours within its cap, targeted hours at least 70% of the total when priorities exist, every `targeted_weakness_id` in `priority_weakness_ids` or `null`, unique `activity_id` values and `approval_status = "pending_approval"`; if any check fails, fix the draft before returning it, because the deterministic validator will reject it.
