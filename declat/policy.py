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

Missing facts are effect-aware. For require_review and deny rules a missing
fact fails safe: it never satisfies eq/in/comparisons and always satisfies
ne/not_in, so `backup_verified ne true` fires when the fact is absent. For
allow rules a condition that depends on a missing fact is *unknown*, and an
allow rule applies only when its condition is definitely true: a missing fact
can never grant automatic approval. (Unknown values propagate through
all/any/not with three-valued logic.) Skipped allow rules are listed in the
result's reasons.

Every rule must have an explicit `when`. A rule that should match every
request must say so with `match_all: true` (and no `when`); an empty or missing
condition is a load-time error, never an implicit catch-all. The whole policy
document is validated when it is loaded: rule ids, effects, operators, operand
types and regular expressions.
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


OPS = {"eq", "ne", "lt", "lte", "gt", "gte", "in", "not_in", "contains", "matches", "all_match", "any_match", "exists"}
NUMERIC_OPS = {"lt", "lte", "gt", "gte"}
REGEX_OPS = {"matches", "all_match", "any_match"}


def _num(v: Any) -> float:
    if isinstance(v, bool):
        raise ValueError(f"expected a number, got {v!r}")
    try:
        return float(v)
    except (TypeError, ValueError):
        raise ValueError(f"expected a number, got {v!r}") from None


def validate_condition(cond: Any, where: str = "when") -> None:
    """Raise ValueError if a condition is malformed."""
    if not isinstance(cond, dict) or not cond:
        raise ValueError(f"{where}: a condition must be a non-empty mapping")
    combos = [k for k in ("all", "any", "not") if k in cond]
    if len(combos) > 1 or (combos and len(cond) != 1):
        raise ValueError(f"{where}: use exactly one of all / any / not, alone")
    if combos:
        k = combos[0]
        if k == "not":
            validate_condition(cond["not"], f"{where}.not")
            return
        items = cond[k]
        if not isinstance(items, list) or not items:
            raise ValueError(f"{where}.{k}: must be a non-empty list")
        for i, c in enumerate(items):
            validate_condition(c, f"{where}.{k}[{i}]")
        return
    if not isinstance(cond.get("field"), str) or not cond["field"]:
        raise ValueError(f"{where}: a leaf condition needs a 'field'")
    op = cond.get("op", "eq")
    if op not in OPS:
        raise ValueError(f"{where}: unknown operator {op!r}; use one of {sorted(OPS)}")
    unknown = set(cond) - {"field", "op", "value"}
    if unknown:
        raise ValueError(f"{where}: unexpected key(s) {sorted(unknown)}")
    val = cond.get("value")
    if op != "exists" and "value" not in cond:
        raise ValueError(f"{where}: operator {op!r} needs a 'value'")
    if op in NUMERIC_OPS:
        _num(val)
    if op in {"in", "not_in"} and not isinstance(val, list):
        raise ValueError(f"{where}: operator {op!r} needs a list value")
    if op in REGEX_OPS:
        try:
            re.compile(str(val))
        except re.error as e:
            raise ValueError(f"{where}: invalid regular expression {val!r}: {e}") from None


def _leaf(cond: Dict[str, Any], facts: Dict[str, Any], strict: bool = False) -> Optional[bool]:
    op = cond.get("op", "eq")
    actual = get_path(facts, cond["field"])
    expected = cond.get("value")
    if op == "exists":
        return (actual is not _MISSING) == bool(expected if expected is not None else True)
    if actual is _MISSING:
        if strict:  # allow rules: unknown, never a match by default
            return None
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


def evaluate_condition(cond: Optional[Dict[str, Any]], facts: Dict[str, Any], strict: bool = False) -> Optional[bool]:
    """Evaluate a condition. With strict=True (used for allow rules) a leaf on a
    missing fact is None (unknown) and None propagates with three-valued logic;
    otherwise the result is always True or False."""
    if not cond:
        raise ValueError("empty condition: declare match_all: true for an unconditional rule")
    if "all" in cond:
        vals = [evaluate_condition(c, facts, strict) for c in cond["all"]]
        return False if False in vals else (None if None in vals else True)
    if "any" in cond:
        vals = [evaluate_condition(c, facts, strict) for c in cond["any"]]
        return True if True in vals else (None if None in vals else False)
    if "not" in cond:
        v = evaluate_condition(cond["not"], facts, strict)
        return None if v is None else not v
    return _leaf(cond, facts, strict)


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
        rules = spec.get("rules", [])
        if not isinstance(rules, list):
            raise ValueError("'rules' must be a list")
        unknown_top = set(spec) - {"default_effect", "rules", "version", "description"}
        if unknown_top:
            raise ValueError(f"unexpected top-level key(s) {sorted(unknown_top)}")
        self.version = spec.get("version")
        self.rules: List[Dict[str, Any]] = list(rules)
        seen = set()
        for i, r in enumerate(self.rules):
            rid = r.get("id") if isinstance(r, dict) else None
            label = f"rule {rid!r}" if rid else f"rule #{i + 1}"
            if not isinstance(r, dict) or not isinstance(rid, str) or not rid:
                raise ValueError(f"{label}: every rule needs a string 'id'")
            if rid in seen:
                raise ValueError(f"{label}: duplicate id")
            seen.add(rid)
            if r.get("effect") not in EFFECT_RANK:
                raise ValueError(f"{label}: invalid effect {r.get('effect')!r}")
            extra = set(r) - {"id", "description", "when", "match_all", "effect", "reviewers", "context"}
            if extra:
                raise ValueError(f"{label}: unexpected key(s) {sorted(extra)}")
            if r.get("match_all") is True:
                if "when" in r:
                    raise ValueError(f"{label}: use either match_all: true or when, not both")
            else:
                if "match_all" in r:
                    raise ValueError(f"{label}: match_all must be true if present")
                if not r.get("when"):
                    raise ValueError(f"{label}: must define a 'when' condition (or match_all: true)")
                validate_condition(r["when"], f"{label}.when")
            if not isinstance(r.get("reviewers", []), list) or not all(isinstance(x, str) for x in r.get("reviewers", [])):
                raise ValueError(f"{label}: reviewers must be a list of strings")
            if "context" in r and not isinstance(r["context"], str):
                raise ValueError(f"{label}: context must be a string")

    def _matches(self, r: Dict[str, Any], facts: Dict[str, Any]) -> Optional[bool]:
        """True / False, or None for an allow rule whose condition is unknown."""
        if r.get("match_all") is True:
            return True
        try:
            return evaluate_condition(r["when"], facts, strict=r["effect"] == "allow")
        except ValueError as e:
            raise ValueError(f"rule {r['id']!r}: {e}") from None

    def evaluate(self, facts: Dict[str, Any]) -> PolicyResult:
        verdicts = [(r, self._matches(r, facts)) for r in self.rules]
        hits = [r for r, v in verdicts if v is True]
        skipped = [f"[allow not applied] {r['id']}: depends on a fact that was not provided"
                   for r, v in verdicts if v is None]
        if not hits:
            return PolicyResult(
                effect=self.default_effect,
                reasons=[f"No policy matched; default '{self.default_effect}' applies"] + skipped,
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
                if r.get("context") and r["context"] not in res.context:
                    res.context.append(r["context"])
        res.reasons += skipped
        return res
