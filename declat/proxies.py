"""Measurable proxies for decision latency and decision quality.

The paper names four lightweight proxies plus incident decision delay:

  * approval queue time   - submission to final acceptance, separating active
                            review from queue waiting (process inefficiency vs
                            capacity constraint)
  * review loop count     - iterations needed to reach consensus
  * escalation frequency  - tests whether decision rights match capability and
                            risk tolerance
  * rework churn          - decisions reversed or redone (decision quality)
  * incident decision delay - responsiveness under pressure; separates
                            diagnosis time from coordination overhead

It also recommends bucketing decisions (by type, department, risk rating) to
find where latency concentrates. This module computes all of the above and
maps each finding to the design pattern that addresses it.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional

from .criticality import TIER_PROFILES
from .models import PHASES, Decision

PATTERN_FOR = {
    "recognition_lag": "Improve detection: alerts, ownership of signals, and a clear trigger for 'a decision is needed'",
    "analysis_time": "Context synthesis: pre-assembled briefs, prior decisions and dependency maps",
    "coordination_approval": "Decision rights + policy-as-code: fewer hand-offs, automated approval of conforming changes",
    "implementation_delay": "Delivery automation: deploy pipelines and pre-approved change templates",
    "verification_delay": "Automated verification: canaries, health checks and post-deploy tests",
}


def percentile(values: List[float], p: float) -> Optional[float]:
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    k = (len(vals) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)


def _r(x: Optional[float], n: int = 2) -> Optional[float]:
    return None if x is None else round(x, n)


def summarize(decisions: List[Decision]) -> Dict[str, Any]:
    """Summarise a decision log.

    Populations, kept separate on purpose:
      * excluded    - decisions whose timestamps fail `Decision.issues()`
      * complete    - reached verified implementation: the only ones in
                      completed-latency percentiles, SLA compliance and attribution
      * in_progress - not yet verified (censored): counted, with elapsed time
                      so far, but never mixed into completed latency
    Component attribution uses one cohort: complete decisions with all five
    components observed and a non-zero latency. `components_share` is the mean
    of each decision's own component-to-total proportions (decision-weighted:
    the typical decision's journey). `components_share_time_weighted` is summed
    component time over summed latency (where organisational decision time
    goes; long decisions weigh more). Both sum to 1. Per-component medians are
    reported separately and are not added together.
    """
    n = len(decisions)
    if n == 0:
        return {"decisions": 0}

    bad = [(d, d.issues()) for d in decisions]
    excluded = [(d, i) for d, i in bad if i]
    valid = [d for d, i in bad if not i]
    complete = [d for d in valid if d.complete]
    open_ = [d for d in valid if not d.complete]

    totals = [d.total_latency for d in complete]
    # Medians use every valid decision that observed the component (in-progress
    # ones included), so each has its own sample size, reported alongside.
    comp_obs = {p: [getattr(d, p) for d in valid if getattr(d, p) is not None] for p in PHASES}
    comp_medians = {p: percentile(v, 0.5) for p, v in comp_obs.items()}

    cohort = [d for d in complete if d.total_latency and all(getattr(d, p) is not None for p in PHASES)]
    cohort_total = sum(d.total_latency for d in cohort)
    comp_share = {p: (_r(mean(getattr(d, p) / d.total_latency for d in cohort), 3) if cohort else None) for p in PHASES}
    comp_share_tw = {p: (_r(sum(getattr(d, p) for d in cohort) / cohort_total, 3) if cohort else None) for p in PHASES}
    dominant = max(PHASES, key=lambda p: comp_share[p] or 0) if cohort else None

    with_approvals = [d for d in valid if d.approvals]
    timed = [d for d in with_approvals if d.approval_timing_known]
    q = [d.approval_queue_hours for d in timed]
    a = [d.approval_active_hours for d in timed]
    # Time-weighted: total queue hours / total approval hours across timed decisions.
    q_share = (sum(q) / (sum(q) + sum(a))) if (sum(q) + sum(a)) else None

    loops = [d.review_loops for d in with_approvals]
    # The tier's configured cap is respected as is: T0 allows zero review loops.
    over_loop_cap = [
        d for d in with_approvals
        if d.tier in TIER_PROFILES and d.review_loops > TIER_PROFILES[d.tier]["max_review_loops"]
    ]

    esc_total = sum(d.escalations for d in valid)
    # Two separate judged populations, never combined:
    #  * escalated decisions a person rated -> share inappropriate (over-escalation)
    #  * non-escalated decisions a person rated -> share missed (under-escalation);
    #    escalation_needed, else escalation_appropriate read as "would have been right"
    judged = [d for d in valid if d.escalations and d.escalation_appropriate is not None]
    inappropriate = [d for d in judged if d.escalation_appropriate is False]

    def _needed(d):
        return d.escalation_needed if d.escalation_needed is not None else d.escalation_appropriate
    judged_quiet = [d for d in valid if not d.escalations and _needed(d) is not None]
    missed = [d for d in judged_quiet if _needed(d)]

    reworked = [d for d in valid if d.reworked]

    # SLA: complete decisions are judged on total latency; an in-progress decision
    # whose elapsed time already exceeds its target is a known breach; the other
    # in-progress decisions have unknown status and are left out of the rate.
    tiered = [d for d in valid if d.tier in TIER_PROFILES]
    target = lambda d: TIER_PROFILES[d.tier]["target_latency_hours"]  # noqa: E731
    sla_done = [d for d in tiered if d.complete]
    sla_open_breached = [d for d in tiered if not d.complete and (d.elapsed_hours or 0) > target(d)]
    sla_eval = sla_done + sla_open_breached
    breaches = [d for d in sla_done if d.total_latency > target(d)] + sla_open_breached

    incidents = [d for d in valid if d.incident]
    inc_done = [d for d in incidents if d.complete]
    inc_cohort = [d for d in inc_done if d.coordination_approval is not None and d.total_latency]

    # Throughput needs one timestamp convention across the log; aware and naive
    # verified times from different decisions cannot be ordered, so it is then unknown.
    times = [d.verified_at for d in complete]
    comparable = len({t.tzinfo is None for t in times}) <= 1
    times = sorted(times) if comparable else []
    window_weeks = (times[-1] - times[0]) / timedelta(weeks=1) if len(times) > 1 else 0.0
    # Convention: the rate's denominator is at least one week, so a burst of
    # decisions on one day is not extrapolated. The window and count are reported.
    weeks = max(1.0, window_weeks)

    stages = defaultdict(int)
    for d in open_:
        stages[d.stage_reached] += 1

    return {
        "decisions": n,
        "complete": len(complete),
        "excluded_invalid": {
            "count": len(excluded),
            "examples": [{"id": d.id, "issues": i} for d, i in excluded[:10]],
        },
        "in_progress": {
            "count": len(open_),
            "by_stage_reached": dict(sorted(stages.items())),
            "median_elapsed_hours_so_far": _r(percentile([d.elapsed_hours for d in open_], 0.5)),
            "note": "Censored: not yet verified, so not part of decision latency percentiles",
        },
        "throughput_per_week": _r(len(times) / weeks) if comparable else None,
        "throughput": {
            "verified_decisions": len(complete),
            "observation_window_days": _r(window_weeks * 7) if comparable else None,
            "basis": "verified decisions / max(1 week, first-to-last verification window)",
            "short_window": comparable and window_weeks < 1.0,
        },
        "decision_latency_hours": {
            "basis": f"{len(complete)} complete decisions",
            "median": _r(percentile(totals, 0.5)),
            "p75": _r(percentile(totals, 0.75)),
            "p90": _r(percentile(totals, 0.9)),
        },
        "components_median_hours": {p: _r(v) for p, v in comp_medians.items()},
        "components_sample_sizes": {p: len(v) for p, v in comp_obs.items()},
        "attribution_cohort": len(cohort),
        "components_share": comp_share,
        "components_share_time_weighted": comp_share_tw,
        "share_basis": "components_share: mean of per-decision proportions; time_weighted: summed component time / summed latency",
        "dominant_component": dominant,
        "approval_queue_time": {
            "median_queue_hours": _r(percentile(q, 0.5)),
            "p90_queue_hours": _r(percentile(q, 0.9)),
            "median_active_review_hours": _r(percentile(a, 0.5)),
            "queue_share_of_approval_time": _r(q_share, 3),
            "basis": "time-weighted over decisions whose approval steps all have submitted, started and completed times",
            "decisions_with_timing": len(timed),
            "decisions_with_unknown_timing": len(with_approvals) - len(timed),
            "mean_handoffs": _r(mean(d.handoffs for d in with_approvals)) if with_approvals else None,
        },
        "review_loop_count": {
            "mean": _r(mean(loops)) if loops else None,
            "max": max(loops) if loops else None,
            "share_over_tier_cap": _r(len(over_loop_cap) / len(with_approvals), 3) if with_approvals else None,
        },
        "escalation_frequency": {
            "per_decision": _r(esc_total / len(valid), 3) if valid else None,
            "basis": ("per_decision counts escalation events; share_inappropriate is over escalated decisions a person "
                      "judged; share_missed is over non-escalated decisions a person judged. Kept separate on purpose"),
            "judged": len(judged),
            "share_inappropriate": _r(len(inappropriate) / len(judged), 3) if judged else None,
            "judged_not_escalated": len(judged_quiet),
            "share_missed": _r(len(missed) / len(judged_quiet), 3) if judged_quiet else None,
        },
        "rework_churn": {
            "rate": _r(len(reworked) / len(valid), 3) if valid else None,
            "hours": _r(sum(d.rework_hours for d in reworked)),
        },
        "tier_sla": {
            "evaluated": len(sla_eval),
            "breach_rate": _r(len(breaches) / len(sla_eval), 3) if sla_eval else None,
        },
        "incident_decisions": {
            "count": len(incidents),
            "complete": len(inc_done),
            "median_latency_hours": _r(percentile([d.total_latency for d in inc_done], 0.5)),
            "median_diagnosis_hours": _r(percentile([d.analysis_time for d in incidents if d.analysis_time is not None], 0.5)),
            "median_coordination_hours": _r(percentile([d.coordination_approval for d in incidents if d.coordination_approval is not None], 0.5)),
            "coordination_share": _r(mean(d.coordination_approval / d.total_latency for d in inc_cohort), 3) if inc_cohort else None,
        },
    }


def bucket(decisions: Iterable[Decision], by: str = "decision_type") -> Dict[str, Dict[str, Any]]:
    groups: Dict[str, List[Decision]] = defaultdict(list)
    for d in decisions:
        key = getattr(d, by, None) if by != "tag" else None
        if by == "tag":
            for t in d.tags or ["(untagged)"]:
                groups[t].append(d)
            continue
        groups[str(key or "(none)")].append(d)
    return {k: summarize(v) for k, v in sorted(groups.items())}


def diagnose(summary: Dict[str, Any], thresholds: Optional[Dict[str, float]] = None) -> List[Dict[str, str]]:
    """Turn a summary into findings, each linked to a design pattern.

    Thresholds are defaults for a first pass; calibrate against your baseline.
    """
    t = {
        "queue_share": 0.6,
        "loops_mean": 2.0,
        "escalation_per_decision": 0.3,
        "inappropriate_escalation": 0.25,
        "missed_escalation": 0.1,
        "rework_rate": 0.15,
        "sla_breach": 0.3,
        "incident_coord_share": 0.4,
    }
    t.update(thresholds or {})
    out: List[Dict[str, str]] = []
    if summary.get("decisions", 0) == 0:
        return out

    dom = summary.get("dominant_component")
    if dom:
        share = summary["components_share"].get(dom)
        out.append({
            "signal": (f"Largest latency component: {dom.replace('_', ' ')} ({share:.0%} of a typical decision's time,"
                       f" {summary['attribution_cohort']} fully observed decisions)") if share else f"Largest component: {dom}",
            "pattern": PATTERN_FOR[dom],
            "severity": "high" if share and share > 0.5 else "medium",
        })

    aq = summary["approval_queue_time"]
    if aq["queue_share_of_approval_time"] is not None and aq["queue_share_of_approval_time"] > t["queue_share"]:
        out.append({
            "signal": f"{aq['queue_share_of_approval_time']:.0%} of approval time is waiting in queues, not reviewing",
            "pattern": "Policy-as-code for conforming changes; set default deciders so requests do not wait for availability",
            "severity": "high",
        })

    rl = summary["review_loop_count"]
    if rl["mean"] is not None and rl["mean"] > t["loops_mean"]:
        out.append({
            "signal": f"Mean review loops {rl['mean']} (decisions are going round, not forward)",
            "pattern": "Context synthesis (decision briefs up front) and a loop cap per tier with a decide-by date",
            "severity": "medium",
        })

    ef = summary["escalation_frequency"]
    if ef["per_decision"] is not None and ef["per_decision"] > t["escalation_per_decision"]:
        out.append({
            "signal": f"{ef['per_decision']:.2f} escalations per decision",
            "pattern": "Decision rights: authority sits too high for the risk; push routine calls down",
            "severity": "medium",
        })
    if ef["share_inappropriate"] is not None and ef["share_inappropriate"] > t["inappropriate_escalation"]:
        out.append({
            "signal": f"{ef['share_inappropriate']:.0%} of escalations judged unnecessary or late",
            "pattern": "Progressive authority: calibrate who can decide what from track record",
            "severity": "medium",
        })

    if ef.get("share_missed") is not None and ef["share_missed"] > t["missed_escalation"]:
        out.append({
            "signal": f"{ef['share_missed']:.0%} of non-escalated decisions were judged to need escalation",
            "pattern": "Progressive authority and decision rights: make escalation triggers explicit for novel or uncertain calls",
            "severity": "high",
        })

    rc = summary["rework_churn"]
    if rc["rate"] is not None and rc["rate"] > t["rework_rate"]:
        out.append({
            "signal": f"Rework churn {rc['rate']:.0%}",
            "pattern": "Criticality mismatch: decisions are moving faster than their consequence allows; re-tier or improve context",
            "severity": "high",
        })

    sla = summary["tier_sla"]
    if sla["breach_rate"] is not None and sla["breach_rate"] > t["sla_breach"]:
        out.append({
            "signal": f"{sla['breach_rate']:.0%} of classified decisions exceeded their tier's target latency",
            "pattern": "Review depth exceeds criticality: apply tier routing and automate T0",
            "severity": "medium",
        })

    inc = summary["incident_decisions"]
    if inc["coordination_share"] is not None and inc["coordination_share"] > t["incident_coord_share"]:
        out.append({
            "signal": f"Incidents: {inc['coordination_share']:.0%} of a typical incident decision's time is coordination, not diagnosis",
            "pattern": "Pre-delegated incident authority (incident commander may roll back without approval)",
            "severity": "high",
        })
    ex = summary["excluded_invalid"]["count"]
    if ex:
        out.append({
            "signal": f"{ex} decision(s) excluded: timestamps run backwards or mix timezone styles",
            "pattern": "Fix the source data (see excluded_invalid.examples) before relying on these figures",
            "severity": "medium",
        })
    return out
