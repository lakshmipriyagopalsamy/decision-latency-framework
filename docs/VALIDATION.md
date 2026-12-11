# Validation protocol

**Status: draft for review (v0.1).** This protocol has not yet been run. It describes how the framework should be tested, not results.

The central question:

> Can another engineering organization independently use this framework, obtain consistent measurements, and show that the four patterns improve decision-making outcomes?

The framework makes two different kinds of claim, so they are validated separately:

| Contribution | Claim to test | Study |
|---|---|---|
| Operational: measuring decision latency | The measurements are reliable and reproducible across people, tools and organizations | **A. Measurement reliability** |
| Operational: the four design patterns | Introducing a pattern improves the targeted proxy without degrading quality | **B. Intervention effectiveness** (H1–H4) |
| Educational: judgment simulations | Scenario scores reflect expert judgment and relate to later on-the-job judgment | **C. Simulation validity** (H5) |

Study A comes first: an effect cannot be shown on a measure that is not yet reliable. Studies B and C are independent of each other.

The thresholds below are conventional benchmarks from the methods literature (see [References](#references)) or explicitly marked as suggested defaults. Adjust them in the pre-registration, not after seeing the data.

---

## 0. Before any study

### 0.1 Freeze the instrument

Record, and cite in every report:

- the toolkit **version DOI** (for example v1.0.2: `10.5281/zenodo.25079125`), never "latest";
- the tier matrix, tier targets and loop caps, authority ladder criteria and `diagnose()` thresholds, if changed from the defaults (keep the changed config files with the data);
- which component-share measure is reported: `components_share` (mean per-decision proportion) or `components_share_time_weighted`. They answer different questions; choose one as primary.

Do not upgrade the toolkit during a study. If a fix is essential, re-run all periods with the new version and report both.

### 0.2 Define the decision population

Write down, before extraction:

- **Unit of analysis:** a decision with a trigger event, an owner and a verifiable outcome.
- **Inclusion:** which decision types, teams and systems are in scope (for example "all production changes and architecture decisions recorded in the change tracker for teams X, Y, Z").
- **Exclusion:** what is out, and how abandoned decisions are recorded (they are counted separately, never deleted; see the survivorship threat in PLAYBOOK §5.3).
- **Period:** the calendar window, and how decisions straddling its edges are handled (the toolkit treats unverified decisions as censored).

### 0.3 Write the extraction mapping

One row per field, kept with the data:

| Field | Source system | Exact rule | Fallback if missing | Marked `estimated`? |
|---|---|---|---|---|
| `event_at` | Incident tool / ticket | First alert, or ticket creation for planned work | none: leave empty | no |
| `recognized_at` | Ticket | First assignment to an owner | first comment by owner | yes, if fallback used |
| `analysis_done_at` | Ticket / design doc | Status → "ready for review" | design doc marked final | yes, if fallback used |
| `approved_at` | Review tool | Final approval event | — | no |
| `implemented_at` | Deploy pipeline | Production deploy completed | — | no |
| `verified_at` | Monitoring / ticket | Post-deploy check passed, or ticket closed with confirmation | — | no |
| approvals | Review tool | One step per reviewer request: requested / first action / decision | — | no |

Use one timezone convention for the whole log (offsets on every timestamp, or none). Mixed conventions are excluded by the toolkit, by design.

### 0.4 Ethics and data protection

- **Pseudonymize actors** (`decided_by`) before analysis; keep the key separately with restricted access.
- **No individual consequences.** Authority track records and simulation scores produced during a study must not be used for performance evaluation, promotion or hiring. Say so in the information given to participants.
- Follow local requirements (ethics review, works council, consent), minimize fields, and agree retention in advance.
- Publish summaries or de-identified logs only; check for re-identification through small teams or rare decision types.

---

## Study A. Measurement reliability

**Question:** do different people, extracting the same decisions with the same mapping, produce the same measurements, and are the measurements stable when nothing changes?

### A1. Extraction reproducibility

1. Draw a random sample of **at least 50 decisions**, stratified by tier.
2. Two analysts extract all six timestamps and the approval steps **independently** from source systems, using the mapping (0.3).
3. Compare:
   - per timestamp: median absolute difference and the share of differences over 1 hour;
   - per component duration and total latency: **ICC(2,1)** (two-way random effects, absolute agreement, single rater).
4. Benchmarks for ICC (Koo & Li, 2016): below 0.50 poor, 0.50–0.75 moderate, 0.75–0.90 good, above 0.90 excellent. **Suggested target: ≥ 0.75 for total latency and for the coordination component.**
5. If a component falls short, tighten its mapping rule and repeat on a fresh sample. Recognition lag is the usual weak point; report it even when the others pass.

### A2. Classification agreement

1. Two raters independently record the criticality attributes (reversibility, blast radius, data sensitivity, financial exposure, flags) for the same sample, then run `declat classify` on each set.
2. Report **quadratically weighted Cohen's kappa** for the resulting tiers (ordinal) and unweighted kappa for each attribute.
3. Benchmarks (Landis & Koch, 1977): 0.41–0.60 moderate, 0.61–0.80 substantial, above 0.80 almost perfect. **Suggested target: ≥ 0.61 for the tier.**
4. Report how often attributes were missing, which makes the toolkit assume the worst case (`manual_review`).

### A3. Human judgments

The ratings `reworked`, `escalation_appropriate` and `escalation_needed` carry much of the research weight.

1. Record them **at least 30 days after implementation**, by someone not involved in the decision.
2. A second rater, **blind** to the first rating, rates at least 20% of decisions, and at least 50.
3. Report Cohen's kappa **and** raw percent agreement and prevalence. When one answer dominates (for example most escalations judged appropriate), kappa can be low despite high agreement; also report Gwet's AC1 (Gwet, 2008).
4. **Suggested target: kappa or AC1 ≥ 0.61.** Below that, revise the rating guide with worked examples and re-rate.
5. Report how many authority verdicts were human-assessed versus inferred from the ladder (`declat authority --json`, `escalation_evidence`).

### A4. Computational reproducibility

1. Run the analysis with the pinned version on the frozen log:
   ```bash
   declat analyze decisions.csv --json > summary.json
   declat analyze decisions.csv --exclude-estimated --json > summary-no-estimated.json
   declat authority decisions.csv --json > authority.json
   ```
2. A second person re-runs the same commands from the replication package (section D) on another machine; the JSON outputs must be identical.
3. The browser playground and the CLI use the same rules (`tools/check_js_parity.mjs`), but report CLI results in research.

### A5. Data quality gate

From `summary.json`, report: decisions, complete, in progress (by stage), excluded (with reasons), estimated rows, and the latency results with and without estimated rows.

**Suggested stopping rule:** if more than 20% of decisions are excluded, or the estimated-row sensitivity analysis changes the median latency by more than 20%, fix the data before going further.

### A6. Stability without intervention

Run the full pipeline on **two adjacent periods with no planned change** (for example two consecutive 8-week windows).

- Report the period-to-period change in each primary proxy and the week-to-week variation.
- This baseline variability is the noise that Study B must exceed: use it to compute the minimum detectable effect (B5).
- Large unexplained swings mean the measure is not ready to evaluate interventions.

**Study A is passed** when A1–A3 meet their targets (or shortfalls are explained and accepted in writing), A4 reproduces exactly, and A5 passes the gate.

---

## Study B. Intervention effectiveness

**Question:** does introducing a design pattern improve its targeted proxy, without degrading decision quality?

### B1. Hypotheses, outcomes and guardrails

Pre-specify **one primary outcome per hypothesis**. Everything else is secondary.

| Hypothesis | Intervention | Primary outcome | Guardrail (must not get worse) |
|---|---|---|---|
| H1 (descriptive) | none | Coordination share of decision time is the largest component | — |
| H2 | Policy-as-code auto-approval for conforming T0/T1 changes | Median approval queue time, T0/T1 | Rework rate; incident rate |
| H3 | Progressive authority ladder | Escalations per decision | Under-escalation rate (`share_missed`); rework rate |
| H4 | Context-synthesis briefs for T2/T3 | Mean review loops, T2/T3 | Decision latency; rework rate |

**Guardrails are tested for non-inferiority**, with a margin fixed in advance (suggested: rework rate may not rise by more than 3 percentage points). A faster process that fails its guardrail is not an improvement: this is the main defence against Goodhart effects.

### B2. Design

In order of preference:

1. **Stepped-wedge cluster design.** Teams adopt the pattern in a randomized order, a few at a time. Every team contributes control and intervention periods, and calendar effects are separated from the intervention.
2. **Difference-in-differences** with comparison teams that do not adopt the pattern during the study, chosen before the baseline is examined.
3. **Interrupted time series** in one organization, with weekly measurements: at least 8 points before and 8 after (a common rule of thumb; more is better), with seasonality noted.

Avoid choosing teams *because* their numbers are worst (regression to the mean), and avoid launching other process changes at the same time (record any that happen).

### B3. Timeline

| Phase | Suggested length | Notes |
|---|---|---|
| Study A | 4–6 weeks | Can overlap the baseline |
| Baseline | 8–12 weeks | Same extraction and toolkit version throughout |
| Intervention | 8–12 weeks per step | Allow a short ramp-up; analyse it separately |
| Follow-up | +30 days after the last implementation | So rework can be recorded |

### B4. Analysis

- **Latency is skewed and censored.** Compare medians, model log-latency, or use quantile regression; for time-to-verification, use survival methods (Kaplan–Meier curves, Cox models) in which unverified decisions are censored, consistent with how the toolkit treats them.
- **Clustering.** Decisions within a team are not independent: use mixed-effects models with a team random effect, or cluster-robust standard errors.
- **Adjust** for tier and decision type (or analyse within tier), since the mix of decisions changes over time.
- **Multiplicity.** One primary outcome per hypothesis at α = 0.05; correct secondary outcomes with the Holm method.
- Report effect sizes with confidence intervals, not only p-values.

The toolkit produces the descriptive summaries. Per-decision components come from the decision log itself (or the Python API, `Decision.components()`), and inferential models are run in standard statistical software on that log.

### B5. Sample size

Use the baseline variability from A6 to compute the minimum detectable effect for each primary outcome at 80% power, accounting for clustering (design effect = 1 + (m − 1) × ICC, where m is decisions per team). Write the result in the pre-registration. If the detectable effect is larger than a plausible one, extend the study or pool organizations rather than run an underpowered test.

### B6. Pre-registration

Register before the intervention starts (for example on OSF or AsPredicted): hypotheses, primary and guardrail outcomes, margins, design, population, exclusion rules, analysis models, sample size reasoning, and the toolkit version DOI. Report every deviation.

---

## Study C. Simulation validity

**Question:** do scenario scores reflect expert judgment, and do they relate to later on-the-job judgment?

Until Study C is complete, simulation scores are **exploratory educational feedback**, not a measure of competency.

### C1. Content validity: expert panel

1. Recruit **at least 6 experienced engineering leaders** who did not author the scenarios, from more than one organization if possible.
2. For each step of each scenario, every expert independently rates every choice for appropriateness (1 = clearly wrong, 5 = clearly right), without seeing the scoring effects.
3. Compute:
   - agreement among experts: ICC(2,k) per scenario;
   - the item-level content validity index: the share of experts rating the scenario's intended best choice 4 or 5. With 6 or more experts, an I-CVI of at least 0.78 is the usual benchmark (Lynn, 1986);
   - agreement between the expert ranking of choices and the toolkit's scoring: Spearman correlation per step.
4. Revise or drop steps where experts disagree among themselves, or where the expert ranking contradicts the scoring. Keep a log of changes and re-run the golden-run regeneration (`tools/make_golden.py`), reviewing the diff.

### C2. Response process

Run think-aloud sessions with 5–8 early-career engineers. Check that they read each choice as intended, that the rationale prompt elicits reasoning rather than keywords, and that the time and loop feedback is understood.

### C3. A common assessment form

Scenarios assess different dimensions (`assessed_dimensions` in each report), so overall scores from different scenarios are not comparable. For research:

- define a fixed **form**: a set of scenarios that together assess all six dimensions, each dimension with at least two independent observations;
- compare learners only on the same form, by dimension first and overall second;
- score the reasoning dimension by trained human raters (with A3-style agreement checks), not only the keyword heuristic.

### C4. Relation to on-the-job judgment (H5)

1. Participants complete the form before or early in their first role.
2. Managers, **blind to the scores**, rate on-the-job judgment at 3 and 6 months using a short structured rubric that mirrors the six dimensions.
3. Test the correlation between form scores and manager ratings. To detect a correlation of r = 0.3 with 80% power at α = 0.05 (two-sided) requires roughly **85 participants**; smaller samples can only detect larger correlations and should be reported as pilot evidence.
4. Report correlations per dimension as well as overall, with confidence intervals.

### C5. Consequences

Do not use scores for hiring, promotion or placement decisions while validity is being established. Report any adverse impact across groups if scores are later used operationally.

---

## D. Replication package

Publish, or deposit with restricted access when data cannot be public:

- the toolkit **version DOI** and any changed configuration files;
- the extraction mapping (0.3) and rating guides (A3, C1, C4);
- the de-identified decision log, or, if it cannot be shared, the per-decision component table with pseudonymized teams;
- the exact commands and their JSON outputs (A4);
- analysis scripts for Study B and C models;
- the pre-registration link and a list of deviations.

## E. Reporting checklist

- [ ] Toolkit version DOI, configuration, and which share measure is primary
- [ ] Population, period, inclusion and exclusion rules; abandoned decisions counted separately
- [ ] Data quality: complete, in progress, excluded (with reasons), estimated; sensitivity with and without estimated rows
- [ ] Reliability: ICC for durations (A1), kappa for tiers (A2), kappa or AC1 plus agreement and prevalence for human ratings (A3)
- [ ] Human-assessed versus inferred authority verdicts
- [ ] Design, pre-registration link, deviations
- [ ] Primary outcomes with effect sizes and confidence intervals; guardrails with non-inferiority margins
- [ ] Clustering and censoring handled in the models
- [ ] Threats to validity addressed (PLAYBOOK §5.3) and any co-interventions
- [ ] Synthetic sample data not used as evidence

## References

- Gwet, K. L. (2008). Computing inter-rater reliability and its variance in the presence of high agreement. *British Journal of Mathematical and Statistical Psychology*, 61(1), 29–48.
- Koo, T. K., & Li, M. Y. (2016). A guideline of selecting and reporting intraclass correlation coefficients for reliability research. *Journal of Chiropractic Medicine*, 15(2), 155–163.
- Landis, J. R., & Koch, G. G. (1977). The measurement of observer agreement for categorical data. *Biometrics*, 33(1), 159–174.
- Lynn, M. R. (1986). Determination and quantification of content validity. *Nursing Research*, 35(6), 382–385.
