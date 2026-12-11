# Decision log schema

`declat analyze`, `declat authority` and the browser's *Measure a log* tab accept CSV, JSON (an array, or `{"decisions": [...]}`), JSONL or YAML. Timestamps are ISO 8601 (`2026-03-02T09:10`, with an optional offset or `Z`). Use one convention per log: a decision that mixes offset-bearing and naive timestamps is excluded and reported, not guessed. Unknown columns are kept in `extra` and ignored.

**Validation.** The loader stops on malformed fields and names the file, record and field: a missing or duplicate `id`, a `tier` other than T0–T3, a boolean that is not true/false/yes/no/1/0 (case-insensitive; empty means unknown), negative `rework_hours`, an unknown approval `outcome`, unparseable timestamps or approvals JSON. Decisions whose stages run backwards, or that mix timezone styles, are loaded but excluded from the figures and listed under `excluded_invalid`.

**Completion.** A decision is complete when it has `event_at` and `verified_at`. Only complete decisions enter latency percentiles, SLA rates and component attribution; others are reported as in progress with the stage reached.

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
| `escalations` | whole number ≥ 0 | Number of escalations |
| `escalation_appropriate` | bool / empty | Judged after the fact (ideally by a blind rater). For an escalated decision: was escalating right? For one not escalated: would escalating have been right? |
| `escalation_needed` | bool / empty | Judged after the fact: should this decision have been escalated? Takes precedence for decisions that were not escalated |
| `escalated` | bool | Used by `declat authority` |
| `decided_by`, `actor_level` | string, L0–L4 | Used by `declat authority`, which validates the log like `analyze` (including duplicate ids) and takes each actor's current level from their latest decision |
| `reworked`, `rework_hours` | bool, finite number ≥ 0 | Decision reversed or redone, and the cost |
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

Mark reconstructed timestamps with an `estimated: true` column, then compare `declat analyze LOG` with `declat analyze LOG --exclude-estimated` as a sensitivity analysis. The browser does not apply this filter.
