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
    n = len(decisions)
    if n == 0:
        return {"decisions": 0}

    totals = [d.total_latency for d in decisions if d.total_latency is not None]
    comp_medians = {p: percentile([getattr(d, p) for d in decisions if getattr(d, p) is not None], 0.5) for p in PHASES}
    comp_sum = sum(v for v in comp_medians.values() if v) or 0.0
    comp_share = {p: (_r((v or 0) / comp_sum, 3) if comp_sum else None) for p, v in comp_medians.items()}

    with_approvals = [d for d in decisions if d.approvals]
    q = [d.approval_queue_hours for d in with_approvals]
    a = [d.approval_active_hours for d in with_approvals]
    q_share = (sum(q) / (sum(q) + sum(a))) if (sum(q) + sum(a)) else None

    loops = [d.review_loops for d in with_approvals]
    over_loop_cap = [
        d for d in with_approvals
        if d.tier in TIER_PROFILES and d.review_loops > max(1, TIER_PROFILES[d.tier]["max_review_loops"])
    ]

    esc_total = sum(d.escalations for d in decisions)
    judged = [d for d in decisions if d.escalations and d.escalation_appropriate is not None]
    inappropriate = [d for d in judged if d.escalation_appropriate is False]

    reworked = [d for d in decisions if d.reworked]

    sla = [d for d in decisions if d.tier in TIER_PROFILES and d.total_latency is not None]
    breaches = [d for d in sla if d.total_latency > TIER_PROFILES[d.tier]["target_latency_hours"]]

    incidents = [d for d in decisions if d.incident]
    inc_totals = [d.total_latency for d in incidents if d.total_latency is not None]
    inc_coord = [d.coordination_approval for d in incidents if d.coordination_approval is not None]
    inc_diag = [d.analysis_time for d in incidents if d.analysis_time is not None]

    times = sorted(d.verified_at or d.implemented_at for d in decisions if (d.verified_at or d.implemented_at))
    weeks = max(1.0, (times[-1] - times[0]) / timedelta(weeks=1)) if len(times) > 1 else 1.0

    return {
        "decisions": n,
        "complete": sum(1 for d in decisions if d.complete),
        "throughput_per_week": _r(len(times) / weeks),
        "decision_latency_hours": {
            "median": _r(percentile(totals, 0.5)),
            "p75": _r(percentile(totals, 0.75)),
            "p90": _r(percentile(totals, 0.9)),
        },
        "components_median_hours": {p: _r(v) for p, v in comp_medians.items()},
        "components_share": comp_share,
        "dominant_component": max(comp_medians, key=lambda p: comp_medians[p] or 0) if comp_sum else None,
        "approval_queue_time": {
            "median_queue_hours": _r(percentile(q, 0.5)),
            "p90_queue_hours": _r(percentile(q, 0.9)),
            "median_active_review_hours": _r(percentile(a, 0.5)),
            "queue_share_of_approval_time": _r(q_share, 3),
            "mean_handoffs": _r(mean(d.handoffs for d in with_approvals)) if with_approvals else None,
        },
        "review_loop_count": {
            "mean": _r(mean(loops)) if loops else None,
            "max": max(loops) if loops else None,
            "share_over_tier_cap": _r(len(over_loop_cap) / len(with_approvals), 3) if with_approvals else None,
        },
        "escalation_frequency": {
            "per_decision": _r(esc_total / n, 3),
            "share_inappropriate": _r(len(inappropriate) / len(judged), 3) if judged else None,
        },
        "rework_churn": {
            "rate": _r(len(reworked) / n, 3),
            "hours": _r(sum(d.rework_hours for d in reworked)),
        },
        "tier_sla": {
            "evaluated": len(sla),
            "breach_rate": _r(len(breaches) / len(sla), 3) if sla else None,
        },
        "incident_decisions": {
            "count": len(incidents),
            "median_latency_hours": _r(percentile(inc_totals, 0.5)),
            "median_diagnosis_hours": _r(percentile(inc_diag, 0.5)),
            "median_coordination_hours": _r(percentile(inc_coord, 0.5)),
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
            "signal": f"Largest latency component: {dom.replace('_', ' ')} ({share:.0%} of median path)" if share else f"Largest component: {dom}",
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
    if ef["per_decision"] > t["escalation_per_decision"]:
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

    rc = summary["rework_churn"]
    if rc["rate"] > t["rework_rate"]:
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
    if inc["count"] and inc["median_latency_hours"]:
        coord = inc["median_coordination_hours"] or 0
        if coord / inc["median_latency_hours"] > t["incident_coord_share"]:
            out.append({
                "signal": f"Incidents: {coord:.1f}h of {inc['median_latency_hours']:.1f}h median is coordination, not diagnosis",
                "pattern": "Pre-delegated incident authority (incident commander may roll back without approval)",
                "severity": "high",
            })
    return out
