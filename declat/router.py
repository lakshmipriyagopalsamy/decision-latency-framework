"""Decision router: the four patterns working together on one decision.

Given a decision request and who is making it, the router answers:
  1. How critical is it?             (criticality tier)
  2. Can policy approve it outright? (policy-as-code)
  3. Who owns it, who is consulted?  (decision rights)
  4. May this person decide alone?   (progressive authority)
and returns a route plus the target latency and loop cap for that tier.

The route is a recommendation. This module does not enforce it against a
deployment system or approval service; integrations must do that.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from .authority import DEFAULT_LADDER, can_decide
from .criticality import TIERS, classify
from .policy import PolicySet
from .rights import RightsRegistry

ROUTES = {
    "auto_approve": "Ship: automated policy checks passed; no human approval needed",
    "decide": "Decide now: within your authority; record a one-line rationale",
    "decide_after_consult": "Consult the listed parties (time-boxed), then decide",
    "owner_approval": "Send to the accountable owner with the brief",
    "escalate": "Escalate to the named authority with the brief and a decide-by date",
    "blocked": "Blocked by policy: change the proposal or request an exception",
}


def route(
    request: Dict[str, Any],
    actor_level: str = "L2",
    policies: Optional[PolicySet] = None,
    rights: Optional[RightsRegistry] = None,
    ladder=None,
    auto_approve_max_tier: str = "T1",
) -> Dict[str, Any]:
    ladder = ladder or DEFAULT_LADDER
    if auto_approve_max_tier not in TIERS:
        raise ValueError(f"auto_approve_max_tier {auto_approve_max_tier!r} must be one of {list(TIERS)}")
    if actor_level not in [r["level"] for r in ladder]:
        raise ValueError(f"unknown actor level {actor_level!r}; use one of {[r['level'] for r in ladder]}")
    cls = classify(request.get("attributes", {}))
    tier = cls.tier
    facts = dict(request)
    facts["tier"] = tier

    pol = policies.evaluate(facts) if policies else None
    right = rights.lookup(request.get("decision_type", "general")) if rights else None
    autonomous = can_decide(actor_level, tier, ladder)
    steps = []

    # Precedence (strictest first): policy deny > decision-rights escalation >
    # manual review of an incomplete classification > policy auto-approval >
    # the actor's own authority. A rights rule is never bypassed by an allow rule.
    if pol and pol.effect == "deny":
        r = "blocked"
        steps.append("Policy denies this change as proposed")
    elif right and right.must_escalate(tier):
        r = "escalate"
        steps.append(f"{tier} is at or above the escalation tier ({right.escalate_at_tier}) for '{right.decision_type}'")
    elif cls.manual_review:
        r = "owner_approval"
        steps.append(f"Classification incomplete (missing: {', '.join(cls.missing)}): the owner must confirm the tier")
    elif pol and pol.auto_approved and TIERS.index(tier) <= TIERS.index(auto_approve_max_tier):
        r = "auto_approve"
        steps.append(f"{tier} (<= {auto_approve_max_tier}) and policy-compliant: automated approval")
    elif autonomous:
        r = "decide_after_consult" if tier == "T2" or (pol and pol.effect == "require_review") else "decide"
        steps.append(f"Actor level {actor_level} may decide {tier} autonomously")
    else:
        r = "owner_approval"
        steps.append(f"Actor level {actor_level} may not decide {tier} alone")

    accountable = None
    if right:
        accountable = right.escalate_to if r == "escalate" else right.owner
    reviewers = list(pol.reviewers) if pol else []
    if right and r in {"decide_after_consult", "owner_approval", "escalate"}:
        for c in right.consult:
            if c not in reviewers:
                reviewers.append(c)

    return {
        "route": r,
        "route_description": ROUTES[r],
        "accountable": accountable,
        "consult": reviewers,
        "inform": right.inform if right else [],
        "actor_level": actor_level,
        # Ladder only: the actor's formal authority for this tier.
        "actor_may_decide_alone": autonomous,
        # Final outcome: does this route let the actor go ahead without anyone else?
        "route_allows_actor_to_decide": r in {"auto_approve", "decide", "decide_after_consult"},
        "criticality": cls.to_dict(),
        "policy": pol.to_dict() if pol else None,
        "decision_right": right.to_dict(tier) if right else None,
        "reasoning": steps,
    }
