"""Decision rights architecture: who decides what, and when it escalates.

Pattern from the paper: clear ownership boundaries define decision scope,
escalation paths and authority limits; default decision-makers are set for
recurring scenarios so they are not negotiated case by case. The paper's
example: platform teams own infrastructure decisions affecting more than one
service, service teams own implementation details within a bounded interface,
and an architecture review board handles cross-cutting issues outside the
established guardrails.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .criticality import TIERS


@dataclass
class DecisionRight:
    decision_type: str
    owner: str
    description: str = ""
    consult: List[str] = field(default_factory=list)
    inform: List[str] = field(default_factory=list)
    escalate_to: Optional[str] = None
    escalate_at_tier: str = "T3"
    escalation_sla_hours: float = 48.0

    def must_escalate(self, tier: str) -> bool:
        return self.escalate_to is not None and TIERS.index(tier) >= TIERS.index(self.escalate_at_tier)

    def to_dict(self, tier: Optional[str] = None) -> Dict[str, Any]:
        d = {
            "decision_type": self.decision_type,
            "owner": self.owner,
            "description": self.description,
            "consult": self.consult,
            "inform": self.inform,
            "escalate_to": self.escalate_to,
            "escalate_at_tier": self.escalate_at_tier,
            "escalation_sla_hours": self.escalation_sla_hours,
        }
        if tier:
            d["must_escalate"] = self.must_escalate(tier)
            d["accountable"] = self.escalate_to if self.must_escalate(tier) else self.owner
        return d


class RightsRegistry:
    def __init__(self, spec: Dict[str, Any]):
        self.rights: Dict[str, DecisionRight] = {}
        for name, d in (spec.get("decision_types") or {}).items():
            self.rights[name] = DecisionRight(
                decision_type=name,
                owner=d["owner"],
                description=d.get("description", ""),
                consult=list(d.get("consult", [])),
                inform=list(d.get("inform", [])),
                escalate_to=d.get("escalate_to"),
                escalate_at_tier=d.get("escalate_at_tier", "T3"),
                escalation_sla_hours=float(d.get("escalation_sla_hours", 48)),
            )
        self.fallback = spec.get("fallback", "general")

    def lookup(self, decision_type: str) -> DecisionRight:
        if decision_type in self.rights:
            return self.rights[decision_type]
        if self.fallback in self.rights:
            return self.rights[self.fallback]
        raise KeyError(
            f"No decision right for {decision_type!r} and no fallback. "
            "Unowned decision types are a latency source: assign an owner."
        )

    def gaps(self, observed_types: List[str]) -> List[str]:
        """Decision types seen in the log that have no explicit owner."""
        return sorted({t for t in observed_types if t not in self.rights})
