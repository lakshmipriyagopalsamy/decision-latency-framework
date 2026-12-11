"""Core data model: a decision and the timestamps that define its latency.

Paper definition (Gopalsamy, 2026): decision latency is the time elapsed from
the moment an event triggers the need for a decision to *verified
implementation*. It is distinct from decision throughput (decisions completed
per unit time).

The paper decomposes latency into sub-stages. This module operationalises them
as five measurable components between six timestamps:

    event_at ──► recognized_at ──► analysis_done_at ──► approved_at ──► implemented_at ──► verified_at
      │ recognition lag │  analysis time  │ coordination +   │ implementation │ verification │
                                            approval queue

Coordination + approval is further split, as the paper recommends, into
*active review* time and *queue wait* time, using the approval steps recorded
on the decision.

Measurement rules:
  * Total latency exists only for *complete* decisions (event, or recognition,
    through verification). Decisions not yet verified are in-progress
    (right-censored) observations: `elapsed_hours` and `stage_reached` describe
    them, and they never enter completed-latency percentiles.
  * Timestamps must run forward and must not mix timezone-aware and naive
    values. Violations are listed by `issues()`; spans that would be negative or
    are not comparable are reported as None, never clamped to zero.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

OUTCOMES = {"approved", "changes_requested", "rejected", "escalated"}
TIER_VALUES = {"T0", "T1", "T2", "T3"}

STAGES = ("event_at", "recognized_at", "analysis_done_at", "approved_at", "implemented_at", "verified_at")

PHASES = (
    "recognition_lag",
    "analysis_time",
    "coordination_approval",
    "implementation_delay",
    "verification_delay",
)


def parse_ts(value: Any) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp (or pass a datetime through). Empty -> None."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip().replace("Z", "+00:00")
    return datetime.fromisoformat(text)


def hours(delta: Optional[timedelta]) -> Optional[float]:
    return None if delta is None else delta.total_seconds() / 3600.0


def span(a: Optional[datetime], b: Optional[datetime]) -> Optional[float]:
    """Hours from a to b; None if either is missing, they are not comparable
    (aware vs naive) or b is before a."""
    if a is None or b is None:
        return None
    if (a.tzinfo is None) != (b.tzinfo is None):
        return None
    h = hours(b - a)
    return h if h >= 0 else None


@dataclass
class ApprovalStep:
    """One hand-off in an approval chain.

    submitted_at  - when the request landed in the approver's queue
    started_at    - when the approver actually began reviewing (queue wait ends)
    completed_at  - when the approver responded
    outcome       - approved | changes_requested | rejected | escalated
    """

    approver: str
    submitted_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    outcome: str = "approved"

    @property
    def queue_hours(self) -> Optional[float]:
        """Waiting time; None (unknown) unless both submitted_at and started_at exist."""
        return span(self.submitted_at, self.started_at)

    @property
    def active_hours(self) -> Optional[float]:
        """Review time; None (unknown) without started_at. Review is never assumed
        to start at submission, which would count queue time as review."""
        return span(self.started_at, self.completed_at)

    @property
    def timed(self) -> bool:
        return self.queue_hours is not None and self.active_hours is not None

    def issues(self) -> List[str]:
        out = []
        seq = [("submitted_at", self.submitted_at), ("started_at", self.started_at), ("completed_at", self.completed_at)]
        seq = [(n, t) for n, t in seq if t is not None]
        for (n1, t1), (n2, t2) in zip(seq, seq[1:]):
            if (t1.tzinfo is None) != (t2.tzinfo is None):
                out.append(f"approval {self.approver}: {n1} and {n2} mix timezone-aware and naive times")
            elif t2 < t1:
                out.append(f"approval {self.approver}: {n2} is before {n1}")
        return out

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ApprovalStep":
        if not isinstance(d, dict):
            raise ValueError(f"approval step must be an object, got {d!r}")
        outcome = str(d.get("outcome", "approved"))
        if outcome not in OUTCOMES:
            raise ValueError(f"approval outcome {outcome!r} must be one of {sorted(OUTCOMES)}")
        return cls(
            approver=str(d.get("approver", "unknown")),
            submitted_at=parse_ts(d.get("submitted_at")),
            started_at=parse_ts(d.get("started_at")),
            completed_at=parse_ts(d.get("completed_at")),
            outcome=outcome,
        )


@dataclass
class Decision:
    """A single organisational decision and its lifecycle record."""

    id: str
    title: str = ""
    decision_type: str = "general"
    team: str = "unassigned"
    tier: Optional[str] = None  # criticality tier (T0..T3), if classified
    event_at: Optional[datetime] = None
    recognized_at: Optional[datetime] = None
    analysis_done_at: Optional[datetime] = None
    approved_at: Optional[datetime] = None
    implemented_at: Optional[datetime] = None
    verified_at: Optional[datetime] = None
    approvals: List[ApprovalStep] = field(default_factory=list)
    escalations: int = 0
    escalation_appropriate: Optional[bool] = None  # judged after the fact
    escalation_needed: Optional[bool] = None  # judged: should it have been escalated?
    reworked: bool = False  # decision reversed/redone after implementation
    rework_hours: float = 0.0
    incident: bool = False  # made under production-incident pressure
    tags: List[str] = field(default_factory=list)
    summary: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    # ---- component latencies (hours) -------------------------------------
    def _span(self, a: Optional[datetime], b: Optional[datetime]) -> Optional[float]:
        return span(a, b)

    @property
    def recognition_lag(self) -> Optional[float]:
        return self._span(self.event_at, self.recognized_at)

    @property
    def analysis_time(self) -> Optional[float]:
        return self._span(self.recognized_at, self.analysis_done_at)

    @property
    def coordination_approval(self) -> Optional[float]:
        return self._span(self.analysis_done_at, self.approved_at)

    @property
    def implementation_delay(self) -> Optional[float]:
        return self._span(self.approved_at, self.implemented_at)

    @property
    def verification_delay(self) -> Optional[float]:
        return self._span(self.implemented_at, self.verified_at)

    @property
    def start_at(self) -> Optional[datetime]:
        """Earliest known start: the event, else recognition (for elapsed time only)."""
        return self.event_at or self.recognized_at

    @property
    def complete(self) -> bool:
        """A fully observed decision: event_at and verified_at both recorded.
        Without event_at the recognition lag is unknown, so starting the clock at
        recognition would understate latency."""
        return self.event_at is not None and self.verified_at is not None

    @property
    def total_latency(self) -> Optional[float]:
        """Event to verified implementation. None unless complete."""
        return self._span(self.event_at, self.verified_at) if self.complete else None

    @property
    def stage_reached(self) -> str:
        for name in ("verified_at", "implemented_at", "approved_at", "analysis_done_at", "recognized_at", "event_at"):
            if getattr(self, name) is not None:
                return name[:-3]
        return "none"

    @property
    def elapsed_hours(self) -> Optional[float]:
        """Start to the last stage reached. For in-progress decisions this is a
        lower bound (censored), not a latency."""
        last = self.verified_at or self.implemented_at or self.approved_at or self.analysis_done_at or self.recognized_at
        return self._span(self.start_at, last)

    @property
    def elapsed_to_date(self) -> Optional[float]:
        """Alias of elapsed_hours: elapsed time to the latest stage observed."""
        return self.elapsed_hours

    def components(self) -> Dict[str, Optional[float]]:
        return {p: getattr(self, p) for p in PHASES}

    def issues(self) -> List[str]:
        """Data-quality problems that make this decision's timings unreliable."""
        out: List[str] = []
        stamps = [(n, getattr(self, n)) for n in STAGES if getattr(self, n) is not None]
        everything = [t for _, t in stamps] + [
            t for a in self.approvals for t in (a.submitted_at, a.started_at, a.completed_at) if t is not None]
        if len({t.tzinfo is None for t in everything}) > 1:
            out.append("mixes timezone-aware and naive timestamps")
            return out
        for (n1, t1), (n2, t2) in zip(stamps, stamps[1:]):
            if t2 < t1:
                out.append(f"{n2} is before {n1}")
        for a in self.approvals:
            out += a.issues()
        return out

    # ---- approval proxies ---------------------------------------------------
    @property
    def approval_timing_known(self) -> bool:
        """True when every approval step has both queue and review times."""
        return bool(self.approvals) and all(a.timed for a in self.approvals)

    @property
    def approval_queue_hours(self) -> Optional[float]:
        return sum(a.queue_hours for a in self.approvals) if self.approval_timing_known else None

    @property
    def approval_active_hours(self) -> Optional[float]:
        return sum(a.active_hours for a in self.approvals) if self.approval_timing_known else None

    @property
    def review_loops(self) -> int:
        """Iterations needed to reach consensus: 1 + number of send-backs."""
        if not self.approvals:
            return 0
        sendbacks = sum(1 for s in self.approvals if s.outcome == "changes_requested")
        return 1 + sendbacks

    @property
    def handoffs(self) -> int:
        return len(self.approvals)

    # ---- serialisation ------------------------------------------------------
    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Decision":
        known = {
            "id", "title", "decision_type", "team", "tier", "event_at", "recognized_at",
            "analysis_done_at", "approved_at", "implemented_at", "verified_at", "approvals",
            "escalations", "escalation_appropriate", "escalation_needed", "reworked", "rework_hours", "incident",
            "tags", "summary",
        }
        tags = d.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.replace(";", ",").split(",") if t.strip()]
        if d.get("id") in (None, ""):
            raise ValueError("every decision needs an 'id'")
        tier = d.get("tier") or None
        if tier is not None and tier not in TIER_VALUES:
            raise ValueError(f"tier {tier!r} must be one of T0, T1, T2, T3")
        try:
            rework_hours = float(d.get("rework_hours") or 0.0)
        except (TypeError, ValueError):
            raise ValueError(f"rework_hours must be a number, got {d.get('rework_hours')!r}") from None
        if not math.isfinite(rework_hours) or rework_hours < 0:
            raise ValueError(f"rework_hours must be finite and non-negative, got {d.get('rework_hours')!r}")
        escalations = _count(d.get("escalations"), "escalations")
        approvals = d.get("approvals") or []
        if not isinstance(approvals, list):
            raise ValueError("approvals must be a list of steps")
        return cls(
            id=str(d["id"]),
            title=str(d.get("title", "")),
            decision_type=str(d.get("decision_type", "general") or "general"),
            team=str(d.get("team", "unassigned") or "unassigned"),
            tier=tier,
            event_at=parse_ts(d.get("event_at")),
            recognized_at=parse_ts(d.get("recognized_at")),
            analysis_done_at=parse_ts(d.get("analysis_done_at")),
            approved_at=parse_ts(d.get("approved_at")),
            implemented_at=parse_ts(d.get("implemented_at")),
            verified_at=parse_ts(d.get("verified_at")),
            approvals=[ApprovalStep.from_dict(a) for a in approvals],
            escalations=escalations,
            escalation_appropriate=tri_bool(d.get("escalation_appropriate"), "escalation_appropriate"),
            escalation_needed=tri_bool(d.get("escalation_needed"), "escalation_needed"),
            reworked=bool(tri_bool(d.get("reworked"), "reworked")),
            rework_hours=rework_hours,
            incident=bool(tri_bool(d.get("incident"), "incident")),
            tags=list(tags),
            summary=str(d.get("summary", "")),
            extra={k: v for k, v in d.items() if k not in known},
        )


def _count(v: Any, name: str) -> int:
    """A non-negative whole number (empty means 0)."""
    if v is None or v == "":
        return 0
    if isinstance(v, bool):
        raise ValueError(f"{name} must be a whole number, got {v!r}")
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a whole number, got {v!r}") from None
    if not math.isfinite(f) or f < 0 or f != int(f):
        raise ValueError(f"{name} must be a non-negative whole number, got {v!r}")
    return int(f)


_TRUE = {"1", "true", "yes", "y"}
_FALSE = {"0", "false", "no", "n"}


def tri_bool(v: Any, name: str = "value") -> Optional[bool]:
    """Strict boolean parsing shared by every loader: True, False, or None when
    empty. Any other value is an error rather than a guess (case-insensitive,
    so CSV "False" is false)."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and v in (0, 1):
        return bool(v)
    t = str(v).strip().lower()
    if t in _TRUE:
        return True
    if t in _FALSE:
        return False
    raise ValueError(f"{name} must be true or false, got {v!r}")
