"""Context synthesis: assemble what a decision-maker needs, before they ask.

Pattern from the paper: computational tooling speeds up information gathering
and stakeholder alignment by surfacing related historical decisions and
dependencies, and condensing technical detail into a brief for approvers.

This reference implementation is deterministic and dependency-free: it ranks
prior decisions by token-overlap similarity (TF-IDF cosine) and renders a
Markdown decision brief. A `summarizer` callable can be passed to plug in an
LLM or other summariser; the framework never requires one.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Callable, Dict, List, Optional

from .models import Decision

_STOP = set(
    "a an and are as at be by for from has have in is it its of on or that the this to was were will with "
    "we our you your not but if then than so do does into over under after before".split()
)


def _tokens(text: str) -> List[str]:
    return [t for t in re.findall(r"[a-z0-9][a-z0-9_\-]+", text.lower()) if t not in _STOP]


def _doc(d: Decision) -> str:
    return " ".join([d.title, d.summary, d.decision_type, d.team, " ".join(d.tags)])


def outcome(d: Decision) -> str:
    """Neutral outcome label. Not being marked reworked does not mean a decision
    held: it may be pending or simply unrecorded."""
    if d.reworked:
        return "reworked"
    if d.verified_at is not None:
        return "verified, not reworked"
    if d.extra.get("abandoned") in (True, "true", "True", "yes"):
        return "abandoned"
    if d.implemented_at is not None or d.approved_at is not None:
        return "pending verification"
    return "outcome unknown"


def _as_list(v: Any) -> List[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [t.strip() for t in v.replace(";", ",").split(",") if t.strip()]
    return [str(t) for t in v]


def related(query: str, history: List[Decision], k: int = 5) -> List[Dict[str, Any]]:
    docs = [Counter(_tokens(_doc(d))) for d in history]
    q = Counter(_tokens(query))
    if not docs or not q:
        return []
    df = Counter()
    for c in docs:
        df.update(set(c))
    n = len(docs)

    def vec(c: Counter) -> Dict[str, float]:
        return {t: tf * math.log((n + 1) / (df.get(t, 0) + 1)) + 0.0 for t, tf in c.items()}

    qv = vec(q)
    qn = math.sqrt(sum(v * v for v in qv.values())) or 1.0
    scored = []
    for d, c in zip(history, docs):
        dv = vec(c)
        dn = math.sqrt(sum(v * v for v in dv.values())) or 1.0
        s = sum(qv[t] * dv.get(t, 0.0) for t in qv) / (qn * dn)
        if s > 0:
            scored.append((s, d))
    scored.sort(key=lambda x: -x[0])
    return [
        {
            "id": d.id,
            "title": d.title,
            "similarity": round(s, 3),
            "tier": d.tier,
            "outcome": outcome(d),
            "latency_hours": None if d.total_latency is None else round(d.total_latency, 1),
            "summary": d.summary,
        }
        for s, d in scored[:k]
    ]


def brief(
    request: Dict[str, Any],
    history: List[Decision],
    routing: Optional[Dict[str, Any]] = None,
    summarizer: Optional[Callable[[str], str]] = None,
) -> str:
    """Render a one-page Markdown decision brief."""
    title = request.get("title", "Untitled decision")
    query = " ".join(str(request.get(k, "")) for k in ("title", "summary", "decision_type")) + " " + " ".join(
        _as_list(request.get("tags"))
    )
    rel = related(query, history)

    lines = [f"# Decision brief: {title}", ""]
    if request.get("summary"):
        lines += ["## The decision", request["summary"], ""]
    if routing:
        c = routing.get("criticality", {})
        lines += [
            "## Criticality and route",
            f"- **Tier:** {c.get('tier')} ({c.get('tier_name')}). {c.get('guidance', '')}",
            f"- **Route:** {routing.get('route')}",
            f"- **Accountable:** {routing.get('accountable')}",
            f"- **Target time to decide and verify:** {c.get('target_latency_hours')} h, at most {c.get('max_review_loops')} review loop(s)",
        ]
        for why in c.get("rationale", []):
            lines.append(f"  - {why}")
        pol = routing.get("policy")
        if pol:
            lines.append(f"- **Policy result:** {pol['effect']} ({', '.join(pol['matched_rules']) or 'default'})")
            for ctx in pol.get("context_for_reviewer", []):
                lines.append(f"  - Reviewer needs: {ctx}")
        lines.append("")
    if request.get("options"):
        lines.append("## Options")
        for o in _as_list(request["options"]) if isinstance(request["options"], str) else request["options"]:
            lines.append(f"- {o}")
        lines.append("")
    lines.append("## Related prior decisions")
    if rel:
        reworked = [r for r in rel if r["outcome"] == "reworked"]
        for r in rel:
            lat = f", {r['latency_hours']} h" if r["latency_hours"] is not None else ""
            lines.append(f"- **{r['id']}** {r['title']} (tier {r['tier'] or '?'}, {r['outcome']}{lat}). {r['summary']}")
        if reworked:
            lines += ["", f"> {len(reworked)} similar decision(s) were later reworked: check what went wrong before deciding."]
    else:
        lines.append("- None found. Record this decision so the next one has context.")
    lines += [
        "",
        "## Record (fill in when decided)",
        "- Decision:",
        "- Why (one line):",
        "- Rollback / exit plan:",
        "- How we will know it worked:",
    ]
    text = "\n".join(lines)
    if summarizer:
        # The summarizer's output is untrusted text: it is appended verbatim under
        # its own heading and must be reviewed like any machine-generated content.
        text = text + "\n\n## Summary (machine-generated, unreviewed)\n" + summarizer(text)
    return text
