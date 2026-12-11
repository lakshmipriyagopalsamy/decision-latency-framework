# Changelog

## Unreleased

- Draft validation protocol (`docs/VALIDATION.md`, PLAYBOOK §5.4): measurement reliability, intervention effectiveness and simulation validity studies, with a replication package and reporting checklist.

## 1.0.2 (2026-12-10)

Fixes from a third code review.

- Policy: a missing fact can no longer make an allow rule apply (three-valued logic for allow rules; review and deny rules still fail safe). Skipped allow rules are listed.
- Authority: a risk-based miss is recorded only when formal authority is known; the authority CLI uses the same validated loader as `analyze` (duplicate ids rejected) and orders each actor's decisions in UTC, reporting an indeterminate level when an actor's records mix timezone styles.
- Decision log: `rework_hours` must be finite; `escalations` must be a non-negative whole number; `escalation_needed` is a first-class field.
- Decision rights: the whole document is validated (top-level keys, non-empty types, defined fallback or `fallback: null`, `escalate_to`, finite SLAs).
- Scenario validator: checks the full structure first and returns messages instead of crashing; rejects boolean rework risk and fractional review loops; the library loader names a file with no id.
- Summary: separate under-escalation rate (`share_missed`) alongside over-escalation, with their own denominators and a finding; per-component sample sizes; throughput reports its verified count and observation window and flags short windows.
- Browser: the same changes; stored learner profiles are fully validated before use; footer shows the version; percentages round the same way as the CLI.
- Docs: simulation scores are labelled exploratory; DOI guide reflects the live Zenodo setup. CI adds Python 3.9.

## 1.0.1 (2026-12-10)

Correctness and measurement-integrity release, from two external code reviews
and the author's own corrections. No new modules.

Governance safety
- Policy rules must have an explicit `when`; unconditional rules must say `match_all: true`. Whole policy documents are validated on load (ids, effects, operators, operand types, regular expressions).
- Router precedence: deny > decision-rights escalation > manual review > policy auto-approval > actor authority. An allow rule can no longer bypass a mandatory escalation. Routes are labelled as recommendations.
- Criticality rejects unknown values and ambiguous booleans; missing required attributes assume the worst case and set `manual_review`. Custom matrices are validated.
- Decision-rights registries, actor levels and tiers are validated.

Measurement integrity
- Completed latency is event to verification only; in-progress decisions are censored and reported separately with `elapsed_to_date`.
- Backwards and mixed-timezone timestamps are excluded and reported instead of clamped or crashing.
- A missing review start makes queue and review time unknown instead of counting queue as review.
- Component shares are the mean of per-decision proportions over one fully observed cohort, with time-weighted shares alongside.
- T0's zero review-loop cap is respected; throughput counts verified decisions; SLA uses complete decisions plus known breaches.
- Authority evidence separates formal violations, risk-based misses, premature escalations and human versus inferred verdicts; human judgments take precedence; no escalation evidence is "insufficient", not 100%.
- Simulated rework is `expected_rework` (an estimate), not observed rework. Reports list the dimensions they assessed.

Inputs, CLI and browser
- Loader errors name the file, record and field; duplicate ids, CSV byte-order marks and `--exclude-estimated` are handled. Empty logs, unknown scenarios and bad profiles give friendly CLI errors; profiles are written atomically.
- The scenario validator checks duplicate ids, unlock levels, effect ranges and unreachable steps.
- The browser engine was brought in line with all of the above; parity now covers 12,500+ comparisons (full classifier grid, routes, log summaries and edge cases, CSV import, profile progression). `make_golden.py --check` detects stale generated files.
- Example YAML/JSON files are explicitly MIT licensed.

## 1.0.0 (2026-11-30)

First public release.

- Decision latency model: five components, queue vs active review split.
- Proxies: approval queue time, review loop count, escalation frequency, rework churn, incident decision delay; bucketing; findings mapped to patterns.
- Criticality classifier (T0–T3) with regulatory, safety and freeze modifiers.
- Policy-as-code engine, decision-rights registry, decision router.
- Context synthesis: related decisions and Markdown decision briefs.
- Progressive authority ladder (L0–L4) for people, teams, AI agents and learners.
- Twelve judgment simulations; six-dimension scoring; rolling-window authority progression.
- Static browser playground with a JS engine kept in parity with Python through golden runs.
- Playbook for organizations, educators and researchers; DOI and citation metadata.
