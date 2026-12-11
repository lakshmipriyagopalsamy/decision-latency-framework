# Changelog

## 1.0.1 (unreleased)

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
