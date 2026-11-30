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
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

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
    def queue_hours(self) -> float:
        if self.submitted_at and self.started_at:
            return max(0.0, hours(self.started_at - self.submitted_at))
        return 0.0

    @property
    def active_hours(self) -> float:
        start = self.started_at or self.submitted_at
        if start and self.completed_at:
            return max(0.0, hours(self.completed_at - start))
        return 0.0

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ApprovalStep":
        return cls(
            approver=str(d.get("approver", "unknown")),
            submitted_at=parse_ts(d.get("submitted_at")),
            started_at=parse_ts(d.get("started_at")),
            completed_at=parse_ts(d.get("completed_at")),
            outcome=str(d.get("outcome", "approved")),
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
    reworked: bool = False  # decision reversed/redone after implementation
    rework_hours: float = 0.0
    incident: bool = False  # made under production-incident pressure
    tags: List[str] = field(default_factory=list)
    summary: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    # ---- component latencies (hours) -------------------------------------
    def _span(self, a: Optional[datetime], b: Optional[datetime]) -> Optional[float]:
        if a is None or b is None:
            return None
        return max(0.0, hours(b - a))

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
    def total_latency(self) -> Optional[float]:
        """Event to verified implementation. Falls back to the last known stage."""
        end = self.verified_at or self.implemented_at or self.approved_at
        start = self.event_at or self.recognized_at
        return self._span(start, end)

    @property
    def complete(self) -> bool:
        return self.event_at is not None and self.verified_at is not None

    def components(self) -> Dict[str, Optional[float]]:
        return {p: getattr(self, p) for p in PHASES}

    # ---- approval proxies ---------------------------------------------------
    @property
    def approval_queue_hours(self) -> float:
        return sum(s.queue_hours for s in self.approvals)

    @property
    def approval_active_hours(self) -> float:
        return sum(s.active_hours for s in self.approvals)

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
            "escalations", "escalation_appropriate", "reworked", "rework_hours", "incident",
            "tags", "summary",
        }
        tags = d.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.replace(";", ",").split(",") if t.strip()]
        esc_ok = d.get("escalation_appropriate")
        if isinstance(esc_ok, str):
            esc_ok = {"true": True, "false": False, "": None}.get(esc_ok.strip().lower())
        return cls(
            id=str(d["id"]),
            title=str(d.get("title", "")),
            decision_type=str(d.get("decision_type", "general") or "general"),
            team=str(d.get("team", "unassigned") or "unassigned"),
            tier=(d.get("tier") or None),
            event_at=parse_ts(d.get("event_at")),
            recognized_at=parse_ts(d.get("recognized_at")),
            analysis_done_at=parse_ts(d.get("analysis_done_at")),
            approved_at=parse_ts(d.get("approved_at")),
            implemented_at=parse_ts(d.get("implemented_at")),
            verified_at=parse_ts(d.get("verified_at")),
            approvals=[ApprovalStep.from_dict(a) for a in (d.get("approvals") or [])],
            escalations=int(d.get("escalations") or 0),
            escalation_appropriate=esc_ok,
            reworked=_truthy(d.get("reworked")),
            rework_hours=float(d.get("rework_hours") or 0.0),
            incident=_truthy(d.get("incident")),
            tags=list(tags),
            summary=str(d.get("summary", "")),
            extra={k: v for k, v in d.items() if k not in known},
        )


def _truthy(v: Any) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in {"1", "true", "yes", "y"}
    return bool(v)
