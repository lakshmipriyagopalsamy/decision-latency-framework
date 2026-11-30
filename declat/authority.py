"""Progressive authority: autonomy widens as judgment is demonstrated.

Pattern from the paper: newer teams work under stricter approval standards,
mature teams have greater autonomy, and every team escalates decisions beyond
a specified limit. Oversight is concentrated where uncertainty is greatest;
speed is granted where the track record warrants trust.

The ladder, criteria and thresholds below are configurable defaults, applied
to an individual engineer, a team, or a simulation learner alike.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from .criticality import TIERS

DEFAULT_LADDER: List[Dict[str, Any]] = [
    {
        "level": "L0", "name": "Supervised",
        "max_autonomous_tier": None,
        "description": "Every decision is confirmed with a mentor; automated policy checks still run.",
        "promote_when": {"min_decisions": 5, "max_rework_rate": 0.4, "min_escalation_accuracy": 0.5,
                          "max_missed_escalations": 1},
    },
    {
        "level": "L1", "name": "Guided",
        "max_autonomous_tier": "T0",
        "description": "Ships policy-compliant, reversible changes alone.",
        "promote_when": {"min_decisions": 15, "max_rework_rate": 0.25, "min_escalation_accuracy": 0.7,
                          "max_missed_escalations": 1},
    },
    {
        "level": "L2", "name": "Trusted",
        "max_autonomous_tier": "T1",
        "description": "Owns reversible decisions in their area and records the rationale.",
        "promote_when": {"min_decisions": 30, "max_rework_rate": 0.15, "min_escalation_accuracy": 0.8,
                          "max_missed_escalations": 0},
    },
    {
        "level": "L3", "name": "Owner",
        "max_autonomous_tier": "T2",
        "description": "Decides consult-level calls; can review others' T2 decisions.",
        "promote_when": {"min_decisions": 60, "max_rework_rate": 0.1, "min_escalation_accuracy": 0.9,
                          "max_missed_escalations": 0},
    },
    {
        "level": "L4", "name": "Steward",
        "max_autonomous_tier": "T3",
        "description": "Can act as the named accountable approver for irreversible decisions.",
        "promote_when": None,
    },
]

# Evaluate over a rolling window (e.g. the last quarter), not a lifetime.
DEMOTE_WHEN = {"missed_escalations_at_least": 2, "rework_rate_above": 0.5}


@dataclass
class TrackRecord:
    """Evidence about one actor's judgment.

    decisions            - decisions made
    reworked             - decisions later reversed or redone
    escalations_needed   - decisions that genuinely needed escalation
    escalated_correctly  - of those, how many were escalated (on time)
    premature_escalations- escalations of decisions the actor could have made
    missed_escalations   - decisions made above the actor's authority that should have been escalated
    """

    actor: str
    decisions: int = 0
    reworked: int = 0
    escalations_needed: int = 0
    escalated_correctly: int = 0
    premature_escalations: int = 0
    missed_escalations: int = 0

    @property
    def rework_rate(self) -> float:
        return self.reworked / self.decisions if self.decisions else 0.0

    @property
    def escalation_accuracy(self) -> float:
        """Share of escalation calls made correctly, penalising both premature and missed."""
        calls = self.escalations_needed + self.premature_escalations
        if calls == 0:
            return 1.0
        return self.escalated_correctly / calls

    def to_dict(self) -> Dict[str, Any]:
        return {
            "actor": self.actor,
            "decisions": self.decisions,
            "rework_rate": round(self.rework_rate, 3),
            "escalation_accuracy": round(self.escalation_accuracy, 3),
            "premature_escalations": self.premature_escalations,
            "missed_escalations": self.missed_escalations,
        }


def can_decide(level: str, tier: str, ladder=None) -> bool:
    ladder = ladder or DEFAULT_LADDER
    rung = next(r for r in ladder if r["level"] == level)
    max_t = rung["max_autonomous_tier"]
    return max_t is not None and TIERS.index(tier) <= TIERS.index(max_t)


def _meets(rec: TrackRecord, crit: Dict[str, Any]) -> List[str]:
    gaps = []
    if rec.decisions < crit.get("min_decisions", 0):
        gaps.append(f"needs {crit['min_decisions'] - rec.decisions} more recorded decisions")
    if "max_rework_rate" in crit and rec.rework_rate > crit["max_rework_rate"]:
        gaps.append(f"rework rate {rec.rework_rate:.0%} > {crit['max_rework_rate']:.0%}")
    if "min_escalation_accuracy" in crit and rec.escalation_accuracy < crit["min_escalation_accuracy"]:
        gaps.append(f"escalation accuracy {rec.escalation_accuracy:.0%} < {crit['min_escalation_accuracy']:.0%}")
    if "max_missed_escalations" in crit and rec.missed_escalations > crit["max_missed_escalations"]:
        gaps.append(f"{rec.missed_escalations} missed escalation(s); allowed {crit['max_missed_escalations']}")
    return gaps


@dataclass
class AuthorityAssessment:
    actor: str
    current: str
    recommended: str
    action: str  # promote | hold | demote
    reasons: List[str] = field(default_factory=list)
    gaps_to_next: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


def assess(rec: TrackRecord, current: str = "L0", ladder=None, demote_when=None) -> AuthorityAssessment:
    ladder = ladder or DEFAULT_LADDER
    demote_when = demote_when or DEMOTE_WHEN
    idx = next(i for i, r in enumerate(ladder) if r["level"] == current)

    if idx > 0 and (
        rec.missed_escalations >= demote_when["missed_escalations_at_least"]
        or (rec.decisions >= 5 and rec.rework_rate > demote_when["rework_rate_above"])
    ):
        return AuthorityAssessment(
            rec.actor, current, ladder[idx - 1]["level"], "demote",
            reasons=["Repeated missed escalations or high rework: narrow autonomy and add review temporarily"],
        )

    crit = ladder[idx]["promote_when"]
    if crit is None:
        return AuthorityAssessment(rec.actor, current, current, "hold", reasons=["Top of ladder"])
    gaps = _meets(rec, crit)
    if not gaps:
        nxt = ladder[idx + 1]
        return AuthorityAssessment(
            rec.actor, current, nxt["level"], "promote",
            reasons=[f"Meets all criteria for {nxt['level']} ({nxt['name']}): autonomous up to {nxt['max_autonomous_tier']}"],
        )
    return AuthorityAssessment(rec.actor, current, current, "hold", gaps_to_next=gaps)


def records_from_decisions(rows: Iterable[Dict[str, Any]], ladder=None) -> Dict[str, TrackRecord]:
    """Build track records from decision-log rows with fields:
    decided_by, actor_level, tier, escalated (bool), reworked (bool), escalation_appropriate.
    """
    out: Dict[str, TrackRecord] = {}
    for row in rows:
        actor = row.get("decided_by")
        if not actor:
            continue
        rec = out.setdefault(actor, TrackRecord(actor=actor))
        rec.decisions += 1
        if _b(row.get("reworked")):
            rec.reworked += 1
        tier = row.get("tier")
        level = row.get("actor_level")
        escalated = _b(row.get("escalated")) or int(row.get("escalations") or 0) > 0
        if tier and level:
            needed = not can_decide(level, tier, ladder)
            if needed:
                rec.escalations_needed += 1
                if escalated:
                    rec.escalated_correctly += 1
                else:
                    rec.missed_escalations += 1
            elif escalated:
                rec.premature_escalations += 1
    return out


def _b(v: Optional[Any]) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in {"1", "true", "yes", "y"}
    return bool(v)
