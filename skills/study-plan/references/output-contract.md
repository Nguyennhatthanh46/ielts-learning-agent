# Output Contract

Return one JSON object that validates against `StudyPlan` in `backend/schemas.py`.
`plan_id` and `learner_id` are filled by the harness; echo the values you were given.

```json
{
  "plan_id": "<from context>",
  "learner_id": "<from context>",
  "target_band": 6.5,
  "exam_date": "YYYY-MM-DD",
  "weekly_hours_limit": 6,
  "approval_status": "pending_approval",
  "rejection_reason": null,
  "feasibility_warning": "<copied from context or null>",
  "priority_weakness_ids": ["<up to 3 ids from context>"],
  "weeks": [
    {
      "week_number": 1,
      "start_date": "YYYY-MM-DD",
      "end_date": "YYYY-MM-DD",
      "activities": [
        {
          "activity_id": "ACT-W1-01",
          "skill": "writing",
          "title": "<Vietnamese, actionable>",
          "duration_hours": 1.5,
          "targeted_weakness_id": "<priority id or null>",
          "completed": false
        }
      ]
    }
  ]
}
```

Constraints checked by code:
- `weeks`: 1-4 items, `week_number` 1..n in order, dates equal to the given windows.
- Each week has at least 1 activity; `duration_hours > 0`.
- `skill` is one of `listening`, `reading`, `writing`, `speaking`.
- No extra keys, no comments, no Markdown around the JSON.
