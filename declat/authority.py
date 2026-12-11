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
from .models import tri_bool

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

    decisions             - decisions made
    reworked              - decisions reversed or redone; see rework_basis
    rework_basis          - "observed" (actual reversals, from a decision log) or
                            "expected" (sum of estimated rework risk, e.g. in simulations)
    escalations_needed    - decisions that needed escalation
    escalated_correctly   - of those, how many were escalated
    premature_escalations - escalations a person judged unnecessary (or, with no
                            human judgment, escalations of decisions within formal authority)
    missed_escalations    - needed escalations that did not happen (formal or risk-based)

    Evidence breakdown (related but different measurements):
    formal_authority_violations - decided above the authority ladder without escalating
    risk_based_misses           - within formal authority, but a person judged that
                                  escalation was needed (uncertainty, dependency, constraint)
    human_assessed              - escalation verdicts that came from a person
    inferred                    - verdicts inferred from the ladder alone
    """

    actor: str
    decisions: float = 0
    reworked: float = 0
    escalations_needed: float = 0
    escalated_correctly: float = 0
    premature_escalations: float = 0
    missed_escalations: float = 0
    rework_basis: str = "observed"
    formal_authority_violations: float = 0
    risk_based_misses: float = 0
    human_assessed: int = 0
    inferred: int = 0

    @property
    def rework_rate(self) -> float:
        return self.reworked / self.decisions if self.decisions else 0.0

    @property
    def escalation_accuracy(self) -> Optional[float]:
        """Share of escalation calls made correctly, penalising both premature and
        missed. None means insufficient evidence (no escalation calls observed),
        which is not the same as perfect performance."""
        calls = self.escalations_needed + self.premature_escalations
        if calls == 0:
            return None
        return self.escalated_correctly / calls

    def to_dict(self) -> Dict[str, Any]:
        return {
            "actor": self.actor,
            "decisions": self.decisions,
            "rework_rate": round(self.rework_rate, 3),
            "rework_basis": self.rework_basis,
            "formal_authority_violations": self.formal_authority_violations,
            "risk_based_misses": self.risk_based_misses,
            "escalation_evidence": {"human_assessed": self.human_assessed, "inferred_from_ladder": self.inferred},
            "escalation_accuracy": None if self.escalation_accuracy is None else round(self.escalation_accuracy, 3),
            "premature_escalations": self.premature_escalations,
            "missed_escalations": self.missed_escalations,
        }


def _rung(level: str, ladder) -> Dict[str, Any]:
    for r in ladder:
        if r["level"] == level:
            return r
    raise ValueError(f"unknown authority level {level!r}; use one of {[r['level'] for r in ladder]}")


def can_decide(level: str, tier: str, ladder=None) -> bool:
    ladder = ladder or DEFAULT_LADDER
    if tier not in TIERS:
        raise ValueError(f"unknown tier {tier!r}; use one of {list(TIERS)}")
    rung = _rung(level, ladder)
    max_t = rung["max_autonomous_tier"]
    return max_t is not None and TIERS.index(tier) <= TIERS.index(max_t)


def _meets(rec: TrackRecord, crit: Dict[str, Any]) -> List[str]:
    gaps = []
    if rec.decisions < crit.get("min_decisions", 0):
        gaps.append(f"needs {round(crit['min_decisions'] - rec.decisions, 3):g} more recorded decisions")
    if "max_rework_rate" in crit and rec.rework_rate > crit["max_rework_rate"]:
        label = "expected rework risk" if rec.rework_basis == "expected" else "rework rate"
        gaps.append(f"{label} {rec.rework_rate:.0%} > {crit['max_rework_rate']:.0%}")
    # No escalation calls yet: insufficient evidence, reported but not a gap,
    # because people cannot manufacture escalation situations to qualify.
    acc = rec.escalation_accuracy
    if "min_escalation_accuracy" in crit and acc is not None and acc < crit["min_escalation_accuracy"]:
        gaps.append(f"escalation accuracy {acc:.0%} < {crit['min_escalation_accuracy']:.0%}")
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
    idx = ladder.index(_rung(current, ladder))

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
    notes = ["Escalation accuracy: insufficient evidence (no escalation calls yet)"] if rec.escalation_accuracy is None else []
    if not gaps:
        nxt = ladder[idx + 1]
        return AuthorityAssessment(
            rec.actor, current, nxt["level"], "promote",
            reasons=[f"Meets all criteria for {nxt['level']} ({nxt['name']}): autonomous up to {nxt['max_autonomous_tier']}"] + notes,
        )
    return AuthorityAssessment(rec.actor, current, current, "hold", reasons=notes, gaps_to_next=gaps)


def records_from_decisions(rows: Iterable[Dict[str, Any]], ladder=None) -> Dict[str, TrackRecord]:
    """Build track records from decision-log rows.

    Fields used: decided_by, actor_level, tier, escalated / escalations, reworked,
    and two optional human judgments:
      escalation_appropriate - for an escalated decision: was escalating right?
                               For one that was not escalated, read as "escalating
                               would have been appropriate" when escalation_needed
                               is absent.
      escalation_needed      - for any decision: should it have been escalated?
    A person's judgment takes precedence over inference from the ladder, because
    formal authority does not capture uncertainty, unusual dependencies or
    business constraints. Formal violations are still counted separately.
    """
    out: Dict[str, TrackRecord] = {}
    for row in rows:
        actor = row.get("decided_by")
        if not actor:
            continue
        rec = out.setdefault(actor, TrackRecord(actor=actor))
        rec.decisions += 1
        if tri_bool(row.get("reworked"), "reworked"):
            rec.reworked += 1
        tier, level = row.get("tier"), row.get("actor_level")
        escalated = bool(tri_bool(row.get("escalated"), "escalated")) or int(row.get("escalations") or 0) > 0
        formal = (not can_decide(level, tier, ladder)) if (tier and level) else None
        appropriate = tri_bool(row.get("escalation_appropriate"), "escalation_appropriate")
        needed_h = tri_bool(row.get("escalation_needed"), "escalation_needed")
        if not escalated and needed_h is None:
            needed_h = appropriate

        if escalated:
            if appropriate is not None:
                needed, human = appropriate, True
            elif needed_h is not None:
                needed, human = needed_h, True
            elif formal is not None:
                needed, human = formal, False
            else:
                continue  # no evidence either way
            if needed:
                rec.escalations_needed += 1
                rec.escalated_correctly += 1
            else:
                rec.premature_escalations += 1
        else:
            if formal:
                rec.formal_authority_violations += 1
            if needed_h is not None:
                needed, human = needed_h, True
                # Only call it risk-based when formal authority is known to cover it.
                if needed_h and formal is False:
                    rec.risk_based_misses += 1
            elif formal is not None:
                needed, human = formal, False
            else:
                continue
            if needed:
                rec.escalations_needed += 1
                rec.missed_escalations += 1
        if human:
            rec.human_assessed += 1
        else:
            rec.inferred += 1
    return out
