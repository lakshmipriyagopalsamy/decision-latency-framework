# Method: from the paper to the implementation

This document traces each concept in Gopalsamy (2026) to the code that implements it. It also separates **what the paper states** from **what this implementation chooses** (defaults that make the concepts executable).

## 1. Decision latency

**Paper.** Decision latency is the time elapsed from the event that triggers recognition of a decision to verified implementation. It is distinct from decision throughput (decisions completed per unit time). The paper decomposes it into recognition lag, analysis time, coordination overhead, approval queues, and implementation and verification delay.

**Implementation** (`declat/models.py`). There are six timestamps and five components:

```
event_at → recognized_at → analysis_done_at → approved_at → implemented_at → verified_at
   recognition    analysis      coordination +     implementation   verification
       lag          time         approval
```

- Coordination overhead and approval queues are measured together between `analysis_done_at` and `approved_at`. They are then separated using the **approval steps**: `queue_hours` (submitted → started) and `active_hours` (started → completed). This follows the paper's instruction to "differentiate active reviewing periods and queue waiting time". A step without `started_at` has *unknown* queue and review time: review is never assumed to start at submission. The queue share uses only decisions whose approval steps are all fully timed, so queue and review time come from the same decisions.
- Throughput is reported separately (`throughput_per_week`): verified decisions per week.

**Measurement rules (v1.0.1).**

| Rule | Behaviour |
|---|---|
| Completion | A decision is *complete* when it has `event_at` and `verified_at`. `total_latency` is defined only for complete decisions. |
| Censoring | Decisions not yet verified are *in progress*. They are counted, with the stage reached and `elapsed_to_date` (a lower bound), but never enter latency percentiles, SLA rates or attribution. An in-progress decision already past its tier target counts as a known SLA breach. |
| Chronology | Stages must not run backwards, and approval steps must run submitted → started → completed. Violations are never clamped to zero. |
| Timezones | A decision whose timestamps mix offset-bearing (`Z`, `+05:30`) and naive values is flagged. Naive values are not silently assumed to be UTC, because a naive local time read as UTC shifts the measurement by hours. |
| Invalid records | Decisions failing chronology or timezone checks are *excluded* and listed (`excluded_invalid`), with a finding, rather than failing the whole log. Malformed fields (unknown tier, ambiguous boolean, negative rework hours, unknown approval outcome, duplicate id) stop the load with the file, record and field named. |
| Attribution | One cohort: complete decisions with all five components and non-zero latency. `components_share` is the **mean of each decision's own component-to-total proportions** (the typical decision's journey); `components_share_time_weighted` is summed component time over summed latency (where the organisation's decision time goes). Both sum to 1. Component medians are reported separately and are not added together. |

## 2. Decision criticality

**Paper.** Decisions are classified as irreversible and high-consequence, or reversible and low-consequence. Governance should be proportionate to the severity of consequences.

**Implementation** (`declat/criticality.py`). *Choices made by this implementation:*

- Reversibility on a scale of 0–3: instant, easy, costly, irreversible. A never-rehearsed rollback counts one step less reversible.
- Consequence on a scale of 0–3: the maximum of blast radius, data sensitivity and financial exposure, plus 1 if customer-facing.
- A 4 × 4 matrix maps these to tiers T0–T3.
- Floors and modifiers: regulatory scope sets a minimum of T2; safety-critical sets a minimum of T2 (T3 if not easily reversible); a change freeze moves one tier stricter.
- Each tier has a profile: who decides, a target latency (0.25 h, 4 h, 24 h, 72 h) and a review-loop cap (0, 1, 2, 3).

## 3. Design patterns

| Pattern (paper) | Paper's description | Implementation |
|---|---|---|
| Decision rights architecture | Clear ownership boundaries, escalation and authority limits; default deciders for recurring scenarios. Platform owns multi-service infrastructure, service teams own details inside their interface, and an architecture board takes cross-cutting issues | `declat/rights.py`: a registry of decision types with owner, consult, inform, escalate-to, escalation tier and SLA; a fallback type; `gaps()` reports unowned decision types found in the log |
| Policy-as-code | Declarative policies verify conforming changes without manual inspection; non-conforming changes trigger human review, with context provided | `declat/policy.py`: a condition DSL (`all`/`any`/`not` over field operators). Effects are allow, require_review and deny, with the strictest winning. The default is require_review. Reviewers and reviewer context are attached. A missing fact is treated as "not equal", so deny rules fail safe |
| Context synthesis | Computational tooling relates historical decisions and dependencies and condenses technical detail into briefings | `declat/context.py`: TF-IDF similarity over past decisions and a Markdown brief (criticality, route, policy context, options, related decisions and their outcomes, a record section). A summarizer can be plugged in but is not required |
| Progressive authority | Newer teams work under stricter approval and mature teams have more autonomy, with escalation beyond a set limit; oversight goes where uncertainty is greatest | `declat/authority.py`: a ladder L0–L4 mapping to the maximum autonomous tier. Promotion criteria cover decisions made, rework rate, escalation accuracy and missed escalations; demotion is triggered by repeated missed escalations or high rework. Records can be built from decision logs |

`declat/router.py` combines the four patterns in a fixed order, strictest first: policy deny → mandatory decision-rights escalation → manual review when the classification was incomplete → policy allow at tier ≤ T1 (configurable) → the actor's authority → owner approval. A policy allow rule never bypasses a decision-rights escalation. The route is a **recommendation**: the toolkit records and explains it but does not enforce it against deployment or approval systems.

**Input safety.**

- *Criticality* rejects unknown attribute values and ambiguous booleans (`"maybe"`); `"true"`/`"false"` strings from CSV or YAML are read strictly. A missing required attribute (`reversibility`, `blast_radius`, `data_sensitivity`) is assumed to take its worst value and the result is flagged `manual_review`. Custom matrices must be 4 × 4 tiers.
- *Policy* documents are validated on load: every rule needs a unique `id`, a valid effect and an explicit `when`; an unconditional rule must say `match_all: true`. Operators, operand types and regular expressions are checked. Missing facts are effect-aware. For `require_review` and `deny` rules a missing fact fails safe: it never satisfies `eq`, `in` or comparisons, and always satisfies `ne`/`not_in`, so "backup not verified" fires when the fact is absent. For `allow` rules a condition that depends on a missing fact is *unknown* (three-valued logic through `all`/`any`/`not`), and an allow rule applies only when its condition is definitely true. A missing fact can never grant automatic approval; skipped allow rules are listed in the result. To let an allow rule depend on a fact's absence, say so with an `exists` condition (`op: exists`, `value: false`).
- *Decision rights* documents are validated on load: known top-level keys, a non-empty `decision_types`, owners, tiers, `escalate_to`, finite positive SLAs, and a defined fallback type (default `general`; `fallback: null` disables it so unknown types are rejected). `escalation_sla_hours` is informational: it is reported, not enforced.
- *Authority* evidence keeps different measurements apart: formal authority violations (decided above the ladder without escalating), risk-based misses (within formal authority, but a person judged escalation was needed), premature escalations, and how many verdicts came from a person versus the ladder. A person's judgment (`escalation_appropriate`, `escalation_needed`) takes precedence over inference. A risk-based miss is recorded only when formal authority is known to have covered the decision; with no actor level or tier the miss is still counted, but not classified. With no escalation calls observed, escalation accuracy is *insufficient evidence*, not 100%.

## 4. Measurable proxies

| Proxy (paper) | Computation (`declat/proxies.py`) |
|---|---|
| Approval queue time | Median and p90 queue hours per decision; median active review hours; queue share of all approval time (time-weighted, fully timed decisions only); mean hand-offs |
| Review loop count | 1 + the number of `changes_requested` outcomes; mean, max, and share over the tier's loop cap (T0's cap is 0) |
| Escalation frequency | Escalation events per decision |
| Escalation quality | Two separate rates, each with its own denominator, never combined: **over-escalation** (`share_inappropriate`: escalated decisions a person judged unnecessary, over escalated decisions judged) and **under-escalation** (`share_missed`: non-escalated decisions a person judged to need escalation, over non-escalated decisions judged) |
| Rework churn | Share of decisions reworked; total rework hours |
| Incident decision delay | For complete incident decisions: median latency and the mean per-decision share of coordination; median diagnosis and coordination shown separately |
| Throughput | Verified decisions per week. Convention: the denominator is at least one week, so a burst within a day is not extrapolated; the verified count and the observation window are reported with it, and a window under a week is flagged |
| Bucketing (the paper's "cluster by decision type, department or risk rating") | `bucket(decisions, by="decision_type" \| "team" \| "tier" \| "tag")` |

Component medians use every valid decision that observed that component, including in-progress ones, so each has its own sample size (`components_sample_sizes`); they are descriptive and do not come from one population. Attribution shares use the single complete cohort described above.

`diagnose()` turns a summary into findings. Each finding is linked to the pattern that addresses it, using default thresholds that can be overridden (queue share 0.6, mean loops 2.0, escalations 0.3 per decision, inappropriate escalation 0.25, missed escalation 0.1, rework 0.15, SLA breach 0.3, incident coordination share 0.4).

## 5. Simulations (education extension)

The paper's proxies become scoring signals for judgment (`declat/simulation.py`, mirrored in `web/engine.js`):

| Dimension | Score |
|---|---|
| clarity | Mean of `clarified` (1 or 0) |
| criticality | Mean of correct = 1, over = 0.5, under = 0 |
| authority | Mean of escalation scores (appropriate or not needed = 1, late = 0.5, premature = 0.4, missed = 0) and authority scores (within = 1, below = 0.6, above = 0) |
| drive | Average of the time score (1 if within budget, otherwise budget/hours) and the loop score (1 if within the tier cap, otherwise minus 1/3 per extra loop) |
| outcome | 1 − mean rework risk |
| reasoning | Mean rationale score: concepts hit / 3, capped at 1; 0 if fewer than 4 words; flagged *needs human review* |

**The scores are exploratory educational feedback, not a validated measure of engineering judgment.** The overall score is the unweighted mean of the dimensions a scenario assesses; each report lists `assessed_dimensions` and `not_assessed`. Scenarios supply different signals, so compare overall scores between runs of the same scenario, not across scenarios. A common assessment blueprint for cross-scenario comparison is future work.

Simulated rework is the sum of each choice's estimated rework risk. It is stored as `expected_rework` and assessed with `rework_basis = "expected"`, never presented as observed rework. Simulation levels are practice feedback, not workplace authority. Proficiency is Emerging below 0.5, Developing from 0.5 to 0.8, and Day-one ready at 0.8 or above.

Progressive authority applies to learners too. Each run adds to a track record, assessed over the last five runs with the same ladder logic, using minimum decision counts scaled to simulation volume (3, 6, 9, 11). Scenarios unlock by level.

**Parity.** The browser engine (`web/engine.js`) reimplements classification, the authority ladder, simulation scoring and profiles, decision-log validation, summaries, diagnoses and buckets, and routing *without* policy or rights files. `tools/make_golden.py` records Python's results in `tests/golden_runs.json` (48 scored runs) and `tests/parity_fixtures.json` (the full classifier grid of 12,288 input combinations, invalid inputs, 95 routes, the sample and an edge-case log, CSV import and a 48-step learner profile). `tools/check_js_parity.mjs` compares the browser engine with all of them. Policy-as-code, decision rights and context briefs exist only in Python. Regenerating the fixtures changes the expected values too, so treat each release's fixtures as its reviewed reference; `make_golden.py --check` fails CI when they are stale.

## 6. What this implementation does not claim

- The thresholds and weights are not values from the paper. They are starting points to calibrate.
- Simulation scores have not been validated against job performance; see PLAYBOOK §5.2 (H5) for how to test this.
- The synthetic sample log is not evidence of anything.
