# Decision log schema

`declat analyze`, `declat authority` and the browser's *Measure a log* tab accept CSV, JSON (an array, or `{"decisions": [...]}`), JSONL or YAML. Timestamps are ISO 8601 (`2026-03-02T09:10`, with an optional offset or `Z`). Unknown columns are kept in `extra` and ignored.

| Field | Type | Meaning |
|---|---|---|
| `id` | string | **Required.** Unique decision id |
| `title`, `summary` | string | Used by context synthesis (`declat brief`) |
| `decision_type` | string | Key into the decision-rights registry; used for bucketing |
| `team` | string | Bucketing |
| `tier` | T0–T3 | Criticality tier at decision time; enables SLA and loop-cap checks |
| `event_at` | timestamp | The event that made the decision necessary |
| `recognized_at` | timestamp | Someone recognized that a decision was needed |
| `analysis_done_at` | timestamp | Options evaluated; proposal ready |
| `approved_at` | timestamp | Final approval or decision |
| `implemented_at` | timestamp | Change deployed or enacted |
| `verified_at` | timestamp | Outcome confirmed |
| `approvals` | list (JSON string in CSV) | One object per hand-off: `approver`, `submitted_at`, `started_at`, `completed_at`, `outcome` (`approved`, `changes_requested`, `rejected` or `escalated`) |
| `escalations` | int | Number of escalations |
| `escalation_appropriate` | bool / empty | Judged after the fact (ideally by a blind rater) |
| `escalated` | bool | Used by `declat authority` |
| `decided_by`, `actor_level` | string, L0–L4 | Used by `declat authority` |
| `reworked`, `rework_hours` | bool, number | Decision reversed or redone, and the cost |
| `incident` | bool | Made under production-incident pressure |
| `tags` | list or comma-separated | Bucketing (`--by tag`) and context synthesis |

## Minimal CSV

```csv
id,title,decision_type,team,tier,event_at,recognized_at,analysis_done_at,approved_at,implemented_at,verified_at,approvals,reworked
D-1,Raise gateway timeout,shared_infrastructure,platform,T2,2026-03-02T09:00,2026-03-02T10:00,2026-03-02T15:00,2026-03-05T11:00,2026-03-05T12:00,2026-03-05T16:00,"[{""approver"":""platform"",""submitted_at"":""2026-03-02T15:00"",""started_at"":""2026-03-05T09:00"",""completed_at"":""2026-03-05T11:00"",""outcome"":""approved""}]",false
```

## Where the timestamps usually come from

| Stage | Typical source |
|---|---|
| event_at | Alert fired, customer ticket opened, request filed |
| recognized_at | Ticket triaged, incident declared, design doc started |
| analysis_done_at | RFC or PR marked ready for review |
| approvals | PR review requests and reviews, change-board tickets, approval steps in chat or workflow tools |
| approved_at | Final approval or merge |
| implemented_at | Deploy event |
| verified_at | Post-deploy check passed, canary promoted, ticket closed with confirmation |

Mark reconstructed timestamps (for example with an `estimated: true` column) so they can be excluded in sensitivity analysis.
