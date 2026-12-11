# Decision Latency Playbook

**How to measure, redesign and teach decision-making in AI-native engineering organizations.**

Companion to: Gopalsamy, L. P. (2026). *Decision Latency as a First-Class Performance Metric in AI-Native Engineering Organizations.* Journal of Information Systems Engineering and Management, 11(2s), 445–453. https://doi.org/10.52783/jisem.v11i2s.14423

Licence: CC BY 4.0. You may use, adapt and share this playbook, including commercially, provided you credit the author and link to the paper and this toolkit (see [How to cite](#8-how-to-cite-and-attribute)).

---

## Contents

1. [The idea in one page](#1-the-idea-in-one-page)
2. [Choose your path](#2-choose-your-path)
3. [Engineering organizations: a 90-day adoption plan](#3-engineering-organizations-a-90-day-adoption-plan)
4. [Educators and simulation designers](#4-educators-and-simulation-designers)
5. [Researchers](#5-researchers)
6. [Templates](#6-templates)
7. [Anti-patterns and guardrails](#7-anti-patterns-and-guardrails)
8. [How to cite and attribute](#8-how-to-cite-and-attribute)

---

## 1. The idea in one page

AI code generation has compressed technical work from hours to minutes. Organizational throughput has not kept pace, because approvals, reviews, coordination and authorization were designed for a slower rate of execution. DORA's 2021 research reports very large gaps between elite and low performers in deployment frequency and lead time. The paper argues that most of that gap comes from **how quickly and how well decisions are made**, not from technical capability.

**Decision latency** is the time from the event that makes a decision necessary to *verified implementation*. It has five measurable components:

| Component | From → to | Typical cause of delay |
|---|---|---|
| Recognition lag | event → "a decision is needed" | No one owns the signal |
| Analysis time | recognized → options evaluated | Context is scattered |
| Coordination and approval | analysed → approved | Hand-offs and queues (active review vs **waiting**) |
| Implementation delay | approved → deployed | Manual delivery |
| Verification delay | deployed → confirmed working | Manual checking |

**Decision criticality** sets how much process a decision deserves. Reversible, low-consequence decisions should move fast. Irreversible, high-consequence decisions deserve deeper review. This toolkit encodes criticality as four tiers:

| Tier | Name | Who decides | Default target | Max review loops |
|---|---|---|---|---|
| T0 | Automate | Policy checks; the author ships | 15 min | 0 |
| T1 | Owner decides | Accountable owner, one-line rationale | 4 h | 1 |
| T2 | Consult and decide | Owner after one time-boxed consult | 24 h | 2 |
| T3 | Deliberate | Named accountable approver or board | 72 h | 3 |

**Four design patterns** reduce latency without weakening governance:

1. **Decision rights.** Named owners, consult lists and escalation limits for recurring decisions, so they are not negotiated case by case.
2. **Policy-as-code.** Conforming changes are approved by declarative checks. Non-conforming changes go to a human reviewer, who receives the context automatically.
3. **Context synthesis.** Related past decisions, dependencies and a one-page brief, assembled before anyone asks.
4. **Progressive authority.** Autonomy widens as judgment is demonstrated, and narrows when it is not.

**Five proxies** make latency measurable without heavy instrumentation: approval queue time, review loop count, escalation frequency, rework churn, and incident decision delay.

> The tiers, targets, loop caps and ladder thresholds in this playbook and toolkit are **configurable defaults**. They operationalize the paper's concepts, and they are not empirical values reported in it. Calibrate them to your own baseline.

---

## 2. Choose your path

| You are… | Start with | Time |
|---|---|---|
| An engineering leader | [§3](#3-engineering-organizations-a-90-day-adoption-plan), then `declat analyze` on a sample of your decisions | 1 hour to a first finding |
| An engineer or tech lead | `declat route` on your next three decisions; play the simulations | 15 minutes |
| An educator, bootcamp or university | [§4](#4-educators-and-simulation-designers) and the [browser playground](https://lakshmipriyagopalsamy.github.io/decision-latency-framework/) | One 60-minute session |
| A simulation or assessment designer | [§4.5 Authoring scenarios](#45-authoring-new-scenarios) | Half a day per scenario |
| A researcher | [§5](#5-researchers) and [docs/DATA_SCHEMA.md](docs/DATA_SCHEMA.md) | Varies |

Install the toolkit:

```bash
pip install .            # from the repository root; Python 3.9+, PyYAML
declat --help
```

---

## 3. Engineering organizations: a 90-day adoption plan

### Days 1–15: baseline

**Goal:** a defensible measure of where decision time goes today.

1. **Pick a slice.** Choose one or two teams and 30–60 recent decisions with real consequence: deploy approvals, schema changes, freeze exceptions, security exceptions, architecture choices, incident mitigations.
2. **Reconstruct timestamps** from tools you already have (ticket created, PR opened, first review, approval, merge, deploy, verification check). Only the timestamps you can find are needed; `declat` handles missing stages. Use the [decision log template](#61-decision-log-row) and the schema in [docs/DATA_SCHEMA.md](docs/DATA_SCHEMA.md).
3. **Record approvals as steps**, with `submitted_at`, `started_at` and `completed_at`. That one detail separates *waiting* from *reviewing*, which the paper identifies as the key distinction between process inefficiency and capacity constraint.
4. **Run the baseline.**

   ```bash
   declat analyze decisions.csv --by decision_type --rights rights.yaml
   ```

5. **Write down three numbers:** median decision latency (complete decisions only), the queue share of approval time, and the rework rate. Note how many decisions were in progress or excluded for bad timestamps: the three numbers describe only the complete ones. These are your before-picture.

### Days 16–30: diagnose

Read the **Findings → pattern** section of the output. Each finding names the design pattern that addresses it:

| If you see… | It usually means… | Apply |
|---|---|---|
| Coordination and approval is the largest component | Too many hand-offs | Decision rights + policy-as-code |
| More than 60% of approval time is queue | Reviewers are a bottleneck, not a safeguard | Policy-as-code; default deciders |
| Mean review loops above 2 | Decisions go round instead of forward | Context synthesis; loop caps; decide-by dates |
| Escalations above 0.3 per decision | Authority sits too high for the risk | Decision rights; push routine calls down |
| Rework churn above 15% | Decisions move faster than their consequence allows | Re-tier; improve context |
| Incident time is mostly coordination | Responders lack pre-delegated authority | Incident authority in runbooks |
| Decision types with no owner | Negotiated case by case | Add them to the rights registry |

Use `--by team`, `--by tier` and `--by tag` to find where latency concentrates. The paper recommends bucketing by decision type, department and risk rating.

### Days 31–60: design

Run four short workshops (60–90 minutes each) with the people who make and approve the decisions.

**Workshop A: Tier calibration.** List the 15 most frequent decision types. For each one, agree on reversibility and consequence, then run `declat classify` and challenge the result. Adjust the matrix in `declat/criticality.py` (or your own copy) until the tiers match your risk appetite. Record any disagreements: they show where the risk appetite is unclear.

**Workshop B: Decision rights.** Fill in the [decision-rights template](#62-decision-rights-registry-entry) for each recurring decision type: owner, consult, inform, escalate-to and escalation tier. Rule of thumb: *one owner per decision type, at the lowest level that can see the consequence*. Write the result to `rights.yaml`.

**Workshop C: Policy-as-code candidates.** Take the approvals that are almost always granted. If an approval is granted more than 90% of the time with no changes, it is a policy candidate. Write the condition under which approval is automatic, and the context a reviewer needs when it is not. Start with 3–5 rules in `policies.yaml`. Keep `default_effect: require_review` so new kinds of change still reach a human.

**Workshop D: Progressive authority.** Agree on the levels (L0–L4) and promotion criteria, and set how often authority is reviewed (we suggest quarterly, over a rolling window). Include AI agents as actors on the same ladder.

### Days 61–90: pilot and measure

1. Route every new decision in the pilot teams with `declat route` (or the same logic built into your tooling), and generate a brief for T2 and T3 decisions with `declat brief`.
2. Keep logging decisions in the same schema.
3. At day 90, rerun `declat analyze` and compare with the baseline. Report **latency and quality together**: a drop in latency with a rise in rework is not an improvement.
4. Run `declat authority decisions.json` to propose promotions and demotions. A person makes each final call.

### Ongoing governance

- Review the rights registry and policies quarterly, and retire rules that never fire.
- Every escalation should carry a brief and a decide-by date ([template](#64-escalation-brief)).
- Watch counter-metrics: rework churn, incident rate and missed escalations. If they rise, slow down.
- Keep accountability with humans: policy-as-code changes *who* checks, not *who answers for* the outcome.

---

## 4. Educators and simulation designers

### 4.1 Why this matters for early-career engineers

With AI writing much of the code, what sets engineers apart is **judgment, ownership and decision-making**. New engineers meet this gap on day one, and schools rarely teach it. The framework makes judgment teachable and measurable:

- **It names the skill.** Recognizing ambiguity, weighing reversibility, acting at the right level of authority, and driving to a decision.
- **It makes judgment measurable.** Review loops, escalation timing, rework and approval handling are concrete, defensible signals for scoring, instead of scoring code output.
- **It is grounded in real work.** Scenarios mirror what early-career engineers actually face: reversible and irreversible calls, approval bottlenecks, stakeholder coordination.
- **It gives scoring a research basis.** It rests on a peer-reviewed framework built on DORA research.
- **It mirrors how engineers grow.** Progressive authority maps onto simulation levels: learners unlock larger decisions as they demonstrate judgment.

### 4.2 The scenario library

| Scenario | Unlocks | Tier | What it develops and measures |
|---|---|---|---|
| The one-line requirement | L0 | T1 | Recognizing ambiguity and clarifying before building |
| A pile of AI-written PRs | L0 | T1 | Deciding what automated checks can cover and what needs human review |
| Rolling out behind a flag | L0 | T0 | Moving at machine speed on reversible work; earning the next step |
| A critical vulnerability | L0 | T1 | Policy-as-code for routine fixes; reversible mitigations first |
| Ship or review in a holiday freeze | L1 | T2 | Weighing reversible against irreversible risk; acting at the right authority |
| The stakeholder who won't sign off | L1 | T2 | Driving to a decision without endless loops or premature escalation |
| The 2 a.m. incident | L1 | T1 | Pre-delegated authority; diagnosis vs coordination under pressure |
| A shared gateway across time zones | L1 | T2 | Asynchronous coordination; silence vs veto (cloud infrastructure) |
| Dropping a column for good | L2 | T3 | Turning irreversible work into reversible steps; required approvals |
| A faster path through compliance | L2 | T3 | Removing waiting without removing controls (financial services) |
| Alert fatigue in clinical decision support | L2 | T3 | Safety-critical decisions; what is already delegated (healthcare) |
| Should the AI agent merge to production? | L2 | T3 | Progressive authority and decision rights for AI actors |

The finance, cloud and healthcare scenarios follow the three enterprise contexts the paper discusses. All organizations in the scenarios are fictional.

### 4.3 How a run is scored

Every choice carries **effects** in the framework's own terms. A run is scored on six dimensions, each from 0 to 1:

| Dimension | Evidence | Proxy it reflects |
|---|---|---|
| Clarity | Clarified before building? | Recognition lag, rework |
| Criticality | Read reversibility and consequence correctly (under-reacting scores 0, over-reacting 0.5) | Criticality tier |
| Authority | Escalated when needed (1), late (0.5), prematurely (0.4) or never (0); acted within (1), below (0.6) or above (0) authority | Escalation frequency |
| Drive | Hours used vs the time budget; review loops vs the tier's cap | Decision latency, review loop count |
| Outcome | 1 − mean rework risk of choices | Rework churn |
| Reasoning | The written rationale covers reversibility, consequence, ownership, evidence and verification (any 3 of 5 = full marks) | Decision record quality |

Proficiency levels: **Emerging** (< 0.5), **Developing** (0.5–0.8), **Day-one ready** (≥ 0.8). These labels are practice feedback from authored scenarios, not a validated competency measure: until scores are tested against independent expert judgment (§5.2, H5), use them to start a conversation with an assessor, never as a hiring or promotion criterion on their own.

Three design principles are built in:

1. **Score the reasoning trail, not only the outcome.** The evidence report keeps every choice, its rationale and its feedback. A right answer for the wrong reason is a risk.
2. **Gather more than one kind of evidence.** The report includes what learners chose, what they wrote and what it cost in time.
3. **A person makes the final call.** The reasoning score is a keyword heuristic, marked *needs human review*. Reports inform assessors and never replace them.

### 4.4 Running a 60-minute session

| Minutes | Activity |
|---|---|
| 0–10 | Frame it: "AI writes the code. What's left is judgment." Show the five components and the tier table (§1). |
| 10–25 | Everyone plays *The one-line requirement* and *A pile of AI-written PRs* alone in the playground. |
| 25–35 | Pairs compare their decision clocks: who spent the most time, and was it worth it? |
| 35–50 | Groups play *Ship or review in a holiday freeze*. Each group defends its choice and rationale to the room. |
| 50–60 | Debrief with the four questions: Was it reversible? Whose decision was it? What would have made it faster? What would have made it safer? |

For a course, run one scenario per week in unlock order and collect the copied evidence reports (JSON). Use the CLI with `--profile` to track each learner's authority level across the term.

**Assessor rubric for the free-text rationale** (0–2 each, which you can use alongside the heuristic):

- Names whether the decision is reversible and how it would be undone.
- Names who is affected and how badly.
- Names who owns the decision, and why the learner did or did not escalate.
- Cites evidence (data, logs, precedent) rather than assertion.
- States how the outcome will be verified.

**Fairness checks.** Before using scores for anything consequential:

- Review rationale scores by hand for non-native English writers; the keyword heuristic favours certain phrasings.
- Compare dimension scores across cohorts and backgrounds.
- Let learners see their full report and contest it.
- Never use simulation scores alone for hiring decisions.

### 4.5 Authoring new scenarios

Scenarios are YAML files in `declat/scenarios/`. The minimal shape:

```yaml
id: my-scenario
title: Short, specific title
unlock_level: L1          # progressive authority gate
tier: T2                  # sets the review-loop cap
time_budget_hours: 8      # sets the drive score
domain: Where this happens
briefing: >
  Two to four sentences. Real constraints, a deadline, who owns what.
artifacts:                # optional: tickets, policies, logs
  - {name: Runbook, body: "…"}
start: s1
steps:
  - id: s1
    prompt: What do you do?
    ask_rationale: true   # collect a written "why"
    choices:
      - id: a
        label: The tempting fast option
        effects: {hours: 0.5, criticality_read: under, rework_risk: 0.6}
        feedback: What happened, and why, in one or two sentences.
        next: s2          # omit to end the scenario
```

Effect vocabulary:

| Effect | Values |
|---|---|
| `hours` | Hours this choice adds to the decision clock |
| `review_loops` | Review rounds this choice adds |
| `clarified` | `true` / `false` |
| `criticality_read` | `correct`, `over`, `under` |
| `escalation` | `appropriate`, `not_needed`, `late`, `premature`, `missed` |
| `authority` | `within`, `below`, `above` |
| `rework_risk` | 0–1 probability the choice must be redone |

Design rules that the test suite enforces or encourages:

- **Each step offers at least one choice of each kind:** too fast (under-reacts), too slow (over-processes or escalates prematurely), and calibrated.
- **The best path must reach Day-one ready, and the best and worst paths must differ by at least 0.3** (`tests/test_simulation.py`).
- Write feedback that explains *why*, in the framework's vocabulary.
- Keep organizations fictional. Do not base scenarios on any real employer's internal systems.

Then:

```bash
declat scenarios --validate
python tools/make_golden.py        # rebundles web/scenarios.js
pytest && node tools/check_js_parity.mjs
```

---

## 5. Researchers

### 5.1 Measurement protocol

1. **Unit of analysis:** a decision with a trigger event and a verified outcome. Exclude decisions abandoned before approval, but record them separately: the paper notes that much decision effort never reaches implementation.
2. **Timestamps:** take each one from a system of record where possible (tickets, VCS, CI/CD, chat). Use one timezone convention per log. Mark reconstructed rows `estimated: true` and report results with and without them (`--exclude-estimated`).
3. **Completion and censoring:** latency is reported for complete decisions only (`event_at` and `verified_at`). Report the in-progress and excluded counts alongside every latency figure, and analyse in-progress decisions as censored observations, not as short latencies.
4. **Approvals:** one row per hand-off, with `submitted_at`, `started_at` and `completed_at` so waiting and reviewing can be separated.
5. **Quality:** record `reworked` at least 30 days after implementation, and record `escalation_appropriate` / `escalation_needed` by blind second rating. Report how many authority verdicts were human-assessed versus inferred from the ladder.
6. **Attribution:** state which share you report: the mean per-decision share (`components_share`, the typical decision) or the time-weighted share (where total time goes). They answer different questions and can differ widely.
7. **Tiering:** classify at decision time with `declat classify` and keep the inputs, so tiering can be audited.

### 5.2 Hypotheses the toolkit supports testing

- H1: Coordination and approval is the largest component of decision latency in AI-augmented teams.
- H2: Policy-as-code reduces queue time for T0/T1 decisions without increasing rework.
- H3: Teams under progressive authority show lower escalation frequency and stable or lower rework than teams with fixed authority.
- H4: Decision briefs (context synthesis) reduce review loop count for T2/T3 decisions.
- H5: Simulation dimension scores correlate with early-career on-the-job judgment, as rated by managers at three and six months.

### 5.3 Threats to validity

- **Goodhart effects.** Once latency is a target, people may skip review. Always report rework and incident rates alongside latency.
- **Survivorship.** Decisions never made, or abandoned, are invisible in tool logs.
- **Timestamp reconstruction bias**, especially for recognition lag.
- **Construct validity of simulations.** Choices are authored, so test them against expert panels and real performance.
- **Synthetic data.** `examples/sample-decisions.json` is randomly generated and must never be cited as evidence.

### 5.4 Validation protocol

The question that matters for adoption is whether *another* organization can apply the framework, get consistent measurements, and show that the patterns improve outcomes. [docs/VALIDATION.md](docs/VALIDATION.md) sets out how to test that, in three separate studies:

| Study | Question | Core evidence |
|---|---|---|
| A. Measurement reliability | Do different analysts get the same numbers from the same decisions, and are they stable when nothing changes? | ICC for durations, weighted kappa for tiers, kappa or AC1 for human ratings, exact re-runs at a pinned version DOI, a data-quality gate |
| B. Intervention effectiveness | Does each pattern improve its target proxy without degrading quality (H1–H4)? | Pre-registered stepped-wedge or difference-in-differences design, one primary outcome per hypothesis, non-inferiority guardrails on rework, censoring and clustering handled |
| C. Simulation validity | Do scenario scores reflect expert judgment and predict on-the-job judgment (H5)? | Expert panel content validity, think-aloud checks, a common assessment form, blind manager ratings at 3 and 6 months |

Run Study A first: an effect cannot be shown on a measure that is not yet reliable. Until Study C is complete, treat simulation scores as practice feedback only.

---

## 6. Templates

### 6.1 Decision log row

| Field | Example | Required |
|---|---|---|
| id | D-1042 | yes |
| title | Drop legacy_address column | yes |
| decision_type | data_schema | yes |
| team | identity | recommended |
| tier | T3 | recommended |
| decided_by / actor_level | dee / L3 | for authority analysis |
| event_at | 2026-03-02T09:10 | yes |
| recognized_at | 2026-03-02T11:00 | recommended |
| analysis_done_at | 2026-03-03T16:00 | recommended |
| approved_at | 2026-03-10T10:00 | recommended |
| implemented_at | 2026-03-10T14:00 | recommended |
| verified_at | 2026-03-11T09:00 | yes |
| approvals | JSON list of steps | for queue analysis |
| escalations / escalation_appropriate | 1 / true | recommended |
| reworked / rework_hours | false / 0 | recommended |
| incident | false | optional |

Full schema: [docs/DATA_SCHEMA.md](docs/DATA_SCHEMA.md).

### 6.2 Decision-rights registry entry

```yaml
shared_infrastructure:
  owner: platform-team                 # one owner
  description: Infrastructure affecting more than one service
  consult: [affected-service-owners]   # time-boxed input, not a veto
  inform: [sre]
  escalate_to: architecture-board
  escalate_at_tier: T3
  escalation_sla_hours: 48
```

### 6.3 Policy-as-code rule

```yaml
- id: security-patch-bump
  description: Patch-level dependency updates with passing tests merge automatically
  when:
    all:
      - {field: change.kind, op: eq, value: dependency_bump}
      - {field: change.semver, op: eq, value: patch}
      - {field: checks.ci, op: eq, value: pass}
  effect: allow            # allow | require_review | deny
```

Operators: `eq ne lt lte gt gte in not_in contains matches all_match any_match exists`. Combine conditions with `all`, `any` and `not`. When rules conflict, the strictest effect wins (deny > require_review > allow). If a fact is missing, negative operators treat it as "not equal", so deny rules fail safe.

### 6.4 Escalation brief

```text
Decision needed:      one sentence
Decide by:            date and time, and what happens if we miss it
Tier and why:         T_ (reversibility, consequence)
Options:              2–3, each with cost, risk and how it is undone
Recommendation:       mine, and why
Disagreement:         who disagrees and their strongest argument
What I need from you: approve / choose / unblock
```

`declat brief request.yaml --history decisions.json` drafts this for you with related past decisions.

### 6.5 Decision record

```text
Decision:             …
Why (one line):       …
Tier / route:         T_ / decide | consult | escalate
Rollback / exit plan: …
How we will know it worked: metric, threshold, date
Dissent recorded:     …
```

---

## 7. Anti-patterns and guardrails

| Anti-pattern | Why it hurts | Do instead |
|---|---|---|
| Treating every change as T3 | Queues grow, and people route around the process | Calibrate tiers; automate T0 |
| Treating speed as the goal | Rework and incidents rise | Report latency together with rework churn |
| Consensus as a requirement | Silence becomes a veto, and loops never end | Owners decide; consulted parties advise, time-boxed |
| Escalating out of frustration | Moves work upward and teaches nothing | Escalate on a schedule, with a brief |
| Policy rules nobody owns | Rules drift and get bypassed | One owner per rule; review quarterly |
| AI actors with human credentials | Accountability and audit are lost | Service identities, scoped and on the authority ladder |
| Using simulation scores to hire | Not validated for that purpose; fairness risk | Use for learning and practice; a human judges |

The principle behind all of these: **reduce latency without compromising accountability and risk management in proportion to the severity of consequences.**

---

## 8. How to cite and attribute

If you use the framework, toolkit, scenarios or this playbook, please cite **both** the paper and the software:

> Gopalsamy, L. P. (2026). Decision Latency as a First-Class Performance Metric in AI-Native Engineering Organizations. *Journal of Information Systems Engineering and Management*, 11(2s), 445–453. https://doi.org/10.52783/jisem.v11i2s.14423

> Gopalsamy, L. P. (2026). *Decision Latency Framework toolkit and playbook* (Version 1.0.2) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25079125

To cite whichever version is newest, use the concept DOI https://doi.org/10.5281/zenodo.25078155. To make results reproducible, cite the exact version you used; version DOIs are listed in [docs/DOI.md](docs/DOI.md) (v1.0.2: 10.5281/zenodo.25079125). GitHub's "Cite this repository" button reads `CITATION.cff`.

When you adapt the playbook or scenarios (CC BY 4.0), keep the attribution and say what you changed. When you use the code (MIT), keep the copyright notice.
