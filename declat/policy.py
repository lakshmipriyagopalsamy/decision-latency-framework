"""Policy-as-code: replace routine human approvals with declarative checks.

Pattern from the paper: conforming changes are verified against declarative
policies without manual inspection; *non-conforming* changes trigger human
review, and the reviewer receives the context automatically.

A policy file (YAML or JSON) looks like:

    default_effect: require_review
    rules:
      - id: docs-only
        description: Documentation-only changes ship on green CI
        when:
          all:
            - {field: change.paths_touched, op: all_match, value: "^docs/"}
            - {field: checks.ci, op: eq, value: pass}
        effect: allow
      - id: prod-db-migration
        when: {field: change.kind, op: eq, value: schema_migration}
        effect: require_review
        reviewers: [data-platform]
        context: Attach the migration plan and backfill/rollback steps.

Effects are combined by severity: deny > require_review > allow.
If no rule matches, `default_effect` applies (require_review is the safe default).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

EFFECT_RANK = {"allow": 0, "require_review": 1, "deny": 2}

_MISSING = object()


def get_path(obj: Any, path: str) -> Any:
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return _MISSING
    return cur


def _num(v: Any) -> float:
    return float(v)


def _leaf(cond: Dict[str, Any], facts: Dict[str, Any]) -> bool:
    op = cond.get("op", "eq")
    actual = get_path(facts, cond["field"])
    expected = cond.get("value")
    if op == "exists":
        return (actual is not _MISSING) == bool(expected if expected is not None else True)
    if actual is _MISSING:
        # A missing fact is "not equal" to anything: rules like
        # `backup_verified ne true` must fire (fail safe) when the fact is absent.
        return op in ("ne", "not_in")
    if op == "eq":
        return actual == expected
    if op == "ne":
        return actual != expected
    if op == "lt":
        return _num(actual) < _num(expected)
    if op == "lte":
        return _num(actual) <= _num(expected)
    if op == "gt":
        return _num(actual) > _num(expected)
    if op == "gte":
        return _num(actual) >= _num(expected)
    if op == "in":
        return actual in (expected or [])
    if op == "not_in":
        return actual not in (expected or [])
    if op == "contains":
        return expected in (actual or [])
    if op == "matches":
        return re.search(str(expected), str(actual)) is not None
    if op == "all_match":  # every item of a list matches the regex
        items = actual if isinstance(actual, list) else [actual]
        return bool(items) and all(re.search(str(expected), str(i)) for i in items)
    if op == "any_match":
        items = actual if isinstance(actual, list) else [actual]
        return any(re.search(str(expected), str(i)) for i in items)
    raise ValueError(f"unknown operator {op!r}")


def evaluate_condition(cond: Optional[Dict[str, Any]], facts: Dict[str, Any]) -> bool:
    if not cond:
        return True
    if "all" in cond:
        return all(evaluate_condition(c, facts) for c in cond["all"])
    if "any" in cond:
        return any(evaluate_condition(c, facts) for c in cond["any"])
    if "not" in cond:
        return not evaluate_condition(cond["not"], facts)
    return _leaf(cond, facts)


@dataclass
class PolicyResult:
    effect: str
    matched: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)
    reviewers: List[str] = field(default_factory=list)
    context: List[str] = field(default_factory=list)
    defaulted: bool = False

    @property
    def auto_approved(self) -> bool:
        return self.effect == "allow"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "effect": self.effect,
            "auto_approved": self.auto_approved,
            "matched_rules": self.matched,
            "reasons": self.reasons,
            "reviewers": self.reviewers,
            "context_for_reviewer": self.context,
            "defaulted": self.defaulted,
        }


class PolicySet:
    def __init__(self, spec: Dict[str, Any]):
        self.default_effect = spec.get("default_effect", "require_review")
        if self.default_effect not in EFFECT_RANK:
            raise ValueError(f"bad default_effect {self.default_effect!r}")
        self.rules: List[Dict[str, Any]] = list(spec.get("rules", []))
        for r in self.rules:
            if r.get("effect") not in EFFECT_RANK:
                raise ValueError(f"rule {r.get('id')!r} has invalid effect {r.get('effect')!r}")

    def evaluate(self, facts: Dict[str, Any]) -> PolicyResult:
        hits = [r for r in self.rules if evaluate_condition(r.get("when"), facts)]
        if not hits:
            return PolicyResult(
                effect=self.default_effect,
                reasons=[f"No policy matched; default '{self.default_effect}' applies"],
                defaulted=True,
            )
        effect = max((r["effect"] for r in hits), key=EFFECT_RANK.get)
        res = PolicyResult(effect=effect)
        for r in hits:
            res.matched.append(r.get("id", "?"))
            res.reasons.append(f"[{r['effect']}] {r.get('id', '?')}: {r.get('description', '')}".rstrip(": "))
            if r["effect"] != "allow":
                for rv in r.get("reviewers", []):
                    if rv not in res.reviewers:
                        res.reviewers.append(rv)
                if r.get("context"):
                    res.context.append(r["context"])
        return res
