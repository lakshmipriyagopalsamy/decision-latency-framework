"""Decision router: the four patterns working together on one decision.

Given a decision request and who is making it, the router answers:
  1. How critical is it?             (criticality tier)
  2. Can policy approve it outright? (policy-as-code)
  3. Who owns it, who is consulted?  (decision rights)
  4. May this person decide alone?   (progressive authority)
and returns a route plus the target latency and loop cap for that tier.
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
    cls = classify(request.get("attributes", {}))
    tier = cls.tier
    facts = dict(request)
    facts["tier"] = tier

    pol = policies.evaluate(facts) if policies else None
    right = rights.lookup(request.get("decision_type", "general")) if rights else None
    autonomous = can_decide(actor_level, tier, ladder)
    steps = []

    if pol and pol.effect == "deny":
        r = "blocked"
        steps.append("Policy denies this change as proposed")
    elif pol and pol.auto_approved and TIERS.index(tier) <= TIERS.index(auto_approve_max_tier):
        r = "auto_approve"
        steps.append(f"{tier} (<= {auto_approve_max_tier}) and policy-compliant: automated approval")
    elif right and right.must_escalate(tier):
        r = "escalate"
        steps.append(f"{tier} is at or above the escalation tier ({right.escalate_at_tier}) for '{right.decision_type}'")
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
        "actor_may_decide_alone": autonomous,
        "criticality": cls.to_dict(),
        "policy": pol.to_dict() if pol else None,
        "decision_right": right.to_dict(tier) if right else None,
        "reasoning": steps,
    }
