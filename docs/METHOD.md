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

- Coordination overhead and approval queues are measured together between `analysis_done_at` and `approved_at`. They are then separated using the **approval steps**: `queue_hours` (submitted → started) and `active_hours` (started → completed). This follows the paper's instruction to "differentiate active reviewing periods and queue waiting time".
- `total_latency` runs from the event to verification, falling back to the last stage reached.
- Throughput is reported separately (`throughput_per_week`).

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

`declat/router.py` combines the four patterns in a fixed order: policy deny → policy allow at tier ≤ T1 (configurable) → escalation tier for the decision type → the actor's authority → owner approval.

## 4. Measurable proxies

| Proxy (paper) | Computation (`declat/proxies.py`) |
|---|---|
| Approval queue time | Median and p90 queue hours per decision; median active review hours; queue share of all approval time; mean hand-offs |
| Review loop count | 1 + the number of `changes_requested` outcomes; mean, max, and share over the tier's loop cap |
| Escalation frequency | Escalations per decision; share judged inappropriate (where rated) |
| Rework churn | Share of decisions reworked; total rework hours |
| Incident decision delay | For incident decisions: median latency, with median analysis (diagnosis) and coordination shown separately |
| Bucketing (the paper's "cluster by decision type, department or risk rating") | `bucket(decisions, by="decision_type" \| "team" \| "tier" \| "tag")` |

`diagnose()` turns a summary into findings. Each finding is linked to the pattern that addresses it, using default thresholds that can be overridden (queue share 0.6, mean loops 2.0, escalations 0.3 per decision, inappropriate escalation 0.25, rework 0.15, SLA breach 0.3, incident coordination share 0.4).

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

The overall score is the mean of the dimensions present. Proficiency is Emerging below 0.5, Developing from 0.5 to 0.8, and Day-one ready at 0.8 or above.

Progressive authority applies to learners too. Each run adds to a track record, assessed over the last five runs with the same ladder logic, using minimum decision counts scaled to simulation volume (3, 6, 9, 11). Scenarios unlock by level.

**Parity.** `tests/golden_runs.json` holds 48 scored runs. The Python tests and `tools/check_js_parity.mjs` both replay them, so the browser and the CLI produce identical scores.

## 6. What this implementation does not claim

- The thresholds and weights are not values from the paper. They are starting points to calibrate.
- Simulation scores have not been validated against job performance; see PLAYBOOK §5.2 (H5) for how to test this.
- The synthetic sample log is not evidence of anything.
