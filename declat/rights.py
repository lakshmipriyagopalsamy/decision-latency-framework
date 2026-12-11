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

import math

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


def _strs(v: Any, where: str) -> List[str]:
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
        raise ValueError(f"{where} must be a list of names")
    return list(v)


class RightsRegistry:
    """Decision-rights registry, validated when loaded.

    escalation_sla_hours is informational metadata: the toolkit reports it in
    routes and briefs but does not enforce escalation deadlines.

    The fallback decision type (default "general") must be defined, so an
    unknown decision type is caught at load time rather than at routing. Set
    `fallback: null` to disable the fallback: unknown types then raise.
    """

    def __init__(self, spec: Dict[str, Any]):
        self.rights: Dict[str, DecisionRight] = {}
        if not isinstance(spec, dict):
            raise ValueError("the rights document must be a mapping")
        unknown_top = set(spec) - {"decision_types", "fallback", "version", "description"}
        if unknown_top:
            raise ValueError(f"unexpected top-level key(s) {sorted(unknown_top)}; expected decision_types, fallback")
        types = spec.get("decision_types")
        if not isinstance(types, dict) or not types:
            raise ValueError("decision_types must be a non-empty mapping")
        for name, d in types.items():
            where = f"decision type {name!r}"
            if not isinstance(d, dict):
                raise ValueError(f"{where}: must be a mapping")
            if not isinstance(d.get("owner"), str) or not d["owner"]:
                raise ValueError(f"{where}: needs an 'owner'")
            esc_tier = d.get("escalate_at_tier", "T3")
            if esc_tier not in TIERS:
                raise ValueError(f"{where}: escalate_at_tier {esc_tier!r} must be one of {list(TIERS)}")
            esc_to = d.get("escalate_to")
            if esc_to is not None and (not isinstance(esc_to, str) or not esc_to.strip()):
                raise ValueError(f"{where}: escalate_to must be a non-empty name")
            if d.get("escalate_at_tier") and not esc_to:
                raise ValueError(f"{where}: escalate_at_tier is set but escalate_to is missing")
            raw_sla = d.get("escalation_sla_hours", 48)
            try:
                sla = float(raw_sla) if not isinstance(raw_sla, bool) else float("nan")
            except (TypeError, ValueError):
                sla = float("nan")
            if not math.isfinite(sla) or sla <= 0:
                raise ValueError(f"{where}: escalation_sla_hours must be a positive number, got {raw_sla!r}")
            extra = set(d) - {"owner", "description", "consult", "inform", "escalate_to", "escalate_at_tier", "escalation_sla_hours"}
            if extra:
                raise ValueError(f"{where}: unexpected key(s) {sorted(extra)}")
            self.rights[name] = DecisionRight(
                decision_type=name,
                owner=d["owner"],
                description=d.get("description", ""),
                consult=_strs(d.get("consult"), f"{where}: consult"),
                inform=_strs(d.get("inform"), f"{where}: inform"),
                escalate_to=d.get("escalate_to"),
                escalate_at_tier=esc_tier,
                escalation_sla_hours=sla,
            )
        self.fallback = spec.get("fallback", "general")
        if self.fallback is not None and self.fallback not in self.rights:
            raise ValueError(f"fallback {self.fallback!r} is not a defined decision type; "
                             "define it, or set fallback: null to reject unknown decision types")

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
