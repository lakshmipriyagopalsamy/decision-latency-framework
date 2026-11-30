"""Decision criticality: reversibility x consequence -> tier.

The paper categorises decisions by criticality: reversible, low-consequence
decisions should move fast; irreversible, high-consequence decisions deserve
deeper review. Governance should be "proportionate to consequence severity".

The paper does not prescribe a scoring scheme. This module provides a
transparent, configurable default (documented in docs/METHOD.md). Every
threshold below is a *default*, not a finding of the paper; organisations are
expected to calibrate it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

# Reversibility: how cheaply and quickly can the decision be undone?
REVERSIBILITY = {
    "instant": 0,      # flag flip / config revert, minutes, no residue
    "easy": 1,         # redeploy previous version, hours, little residue
    "costly": 2,       # data backfill, contract change, customer comms needed
    "irreversible": 3, # data destroyed, public/legal commitment, physical harm
}

# Consequence factors, each mapped to 0..3.
BLAST_RADIUS = {"self": 0, "team": 1, "service": 1, "multi_service": 2, "organization": 3, "customers": 3}
DATA_SENSITIVITY = {"none": 0, "internal": 1, "confidential": 2, "regulated": 3}
FINANCIAL_EXPOSURE = {"none": 0, "low": 1, "medium": 2, "high": 3}

# Tier matrix [reversibility][consequence]
DEFAULT_MATRIX = [
    ["T0", "T0", "T1", "T2"],  # instant
    ["T0", "T1", "T1", "T2"],  # easy
    ["T1", "T1", "T2", "T3"],  # costly
    ["T1", "T2", "T3", "T3"],  # irreversible
]

TIERS = ("T0", "T1", "T2", "T3")

TIER_PROFILES: Dict[str, Dict[str, Any]] = {
    "T0": {
        "name": "Automate",
        "route": "policy_as_code",
        "who_decides": "Automated policy checks; the author ships if checks pass",
        "target_latency_hours": 0.25,
        "max_review_loops": 0,
        "guidance": "Reversible and low consequence. Do not add human approval; rely on policy checks and monitoring.",
    },
    "T1": {
        "name": "Owner decides",
        "route": "owner",
        "who_decides": "The accountable owner decides alone and records a one-line rationale",
        "target_latency_hours": 4,
        "max_review_loops": 1,
        "guidance": "Decide now, notify asynchronously, and keep the rollback path ready.",
    },
    "T2": {
        "name": "Consult and decide",
        "route": "peer_review",
        "who_decides": "Owner decides after one consult/review from an affected party",
        "target_latency_hours": 24,
        "max_review_loops": 2,
        "guidance": "Bring a written brief, time-box the review, and decide at the deadline even without consensus.",
    },
    "T3": {
        "name": "Deliberate",
        "route": "review_board",
        "who_decides": "A named accountable approver or review board, with a recorded decision",
        "target_latency_hours": 72,
        "max_review_loops": 3,
        "guidance": "Irreversible or high consequence. Invest in analysis, but cap loops and escalate on a schedule, not on frustration.",
    },
}


@dataclass
class Classification:
    tier: str
    reversibility_score: int
    consequence_score: int
    rationale: List[str] = field(default_factory=list)

    @property
    def profile(self) -> Dict[str, Any]:
        return TIER_PROFILES[self.tier]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tier": self.tier,
            "tier_name": self.profile["name"],
            "route": self.profile["route"],
            "who_decides": self.profile["who_decides"],
            "target_latency_hours": self.profile["target_latency_hours"],
            "max_review_loops": self.profile["max_review_loops"],
            "reversibility_score": self.reversibility_score,
            "consequence_score": self.consequence_score,
            "rationale": self.rationale,
            "guidance": self.profile["guidance"],
        }


def _bump(tier: str, n: int = 1) -> str:
    return TIERS[min(len(TIERS) - 1, TIERS.index(tier) + n)]


def _floor(tier: str, minimum: str) -> str:
    return tier if TIERS.index(tier) >= TIERS.index(minimum) else minimum


def classify(attrs: Dict[str, Any], matrix=None) -> Classification:
    """Classify a decision.

    attrs keys (all optional):
      reversibility: instant|easy|costly|irreversible   (default easy)
      blast_radius: self|team|service|multi_service|organization|customers
      data_sensitivity: none|internal|confidential|regulated
      financial_exposure: none|low|medium|high
      customer_facing: bool
      regulatory: bool        - subject to an external regulator / audit
      safety_critical: bool   - could harm people (e.g. clinical systems)
      change_freeze: bool     - inside a freeze / peak-risk window
      tested_rollback: bool   - rollback has actually been rehearsed
    """
    matrix = matrix or DEFAULT_MATRIX
    why: List[str] = []

    rev_key = str(attrs.get("reversibility", "easy"))
    if rev_key not in REVERSIBILITY:
        raise ValueError(f"unknown reversibility {rev_key!r}; use one of {list(REVERSIBILITY)}")
    r = REVERSIBILITY[rev_key]
    if attrs.get("tested_rollback") is False and r < 2 and rev_key != "instant":
        r += 1
        why.append("Rollback never rehearsed: treated as one step less reversible")
    why.append(f"Reversibility '{rev_key}' -> {r}")

    factors = {
        "blast_radius": BLAST_RADIUS.get(str(attrs.get("blast_radius", "team")), 1),
        "data_sensitivity": DATA_SENSITIVITY.get(str(attrs.get("data_sensitivity", "none")), 0),
        "financial_exposure": FINANCIAL_EXPOSURE.get(str(attrs.get("financial_exposure", "none")), 0),
    }
    c = max(factors.values())
    top = max(factors, key=factors.get)
    why.append(f"Consequence driven by {top} -> {c}")
    if attrs.get("customer_facing") and c < 3:
        c += 1
        why.append("Customer-facing: consequence +1")
    c = min(c, 3)

    tier = matrix[min(r, 3)][c]

    if attrs.get("regulatory"):
        tier = _floor(tier, "T2")
        why.append("Regulatory scope: minimum T2")
    if attrs.get("safety_critical"):
        tier = _floor(tier, "T2" if r <= 1 else "T3")
        why.append("Safety-critical: minimum T2 (T3 if not easily reversible)")
    if attrs.get("change_freeze"):
        before = tier
        tier = _bump(tier)
        if tier != before:
            why.append("Inside a change freeze: one tier stricter")

    return Classification(tier=tier, reversibility_score=r, consequence_score=c, rationale=why)
