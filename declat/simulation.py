"""Judgment simulations scored with decision-latency proxies.

Each scenario is a short branching sequence of decision points. Choices carry
*effects* expressed in the framework's own terms (hours consumed, review loops,
escalation correctness, authority level, criticality read, rework risk,
ambiguity handling). The learner's run is scored from those effects, not from
code output, and the full reasoning trail is kept as evidence.

Design principles (kept deliberately):
  * Score the reasoning trail, not only the outcome.
  * Gather more than one kind of evidence (what they chose, what they wrote).
  * A person makes the final call: the report *informs* an assessor and marks
    the free-text dimension "needs human review".

Progressive authority maps onto simulation levels: each scenario has an
`unlock_level`, and a learner profile accumulates a track record across runs
that is assessed with the same ladder used for engineers and teams.

The scoring formula is mirrored exactly in web/engine.js. If you change one,
change the other (tests/test_simulation.py checks a golden run).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from typing import Any, Dict, List, Optional

from .authority import DEFAULT_LADDER, TrackRecord, assess
from .criticality import TIER_PROFILES

DIMENSIONS = {
    "clarity": "Recognises ambiguity and clarifies before building",
    "criticality": "Reads reversibility and consequence correctly",
    "authority": "Acts at the right level: escalates when needed, not before",
    "drive": "Drives to a decision within time and loop limits",
    "outcome": "Choices that will not need to be reworked",
    "reasoning": "Writes down why (scored heuristically; needs human review)",
}

ESCALATION_SCORE = {"appropriate": 1.0, "not_needed": 1.0, "late": 0.5, "premature": 0.4, "missed": 0.0}
AUTHORITY_SCORE = {"within": 1.0, "below": 0.6, "above": 0.0}
CRITICALITY_SCORE = {"correct": 1.0, "over": 0.5, "under": 0.0}

REASONING_CONCEPTS = {
    "reversibility": r"\b(roll ?back|revert|reversib|undo|feature flag|flag|kill switch|backout|back out)",
    "consequence": r"\b(risk|impact|customer|user|data|blast|outage|safety|patient|compliance|regulat|cost|revenue)",
    "ownership": r"\b(i will|i'll|i decide|owner|accountab|my call|approve|escalat|decid)",
    "evidence": r"\b(because|since|evidence|data shows|metric|test|log|measur|benchmark|history|precedent)",
    "verification": r"\b(monitor|verify|check|alert|watch|canary|dashboard|follow up|follow-up|confirm)",
}

PROFICIENCY = [(0.8, "Day-one ready"), (0.5, "Developing"), (0.0, "Emerging")]


def proficiency(score: Optional[float]) -> Optional[str]:
    if score is None:
        return None
    for cut, name in PROFICIENCY:
        if score >= cut:
            return name
    return "Emerging"


def score_rationale(text: str) -> Dict[str, Any]:
    text = (text or "").lower()
    hits = [k for k, rx in REASONING_CONCEPTS.items() if re.search(rx, text)]
    words = len(text.split())
    score = 0.0 if words < 4 else min(1.0, len(hits) / 3.0)
    return {"score": round(score, 3), "concepts": hits, "words": words}


def load_scenario(path: str) -> Dict[str, Any]:
    if Path(path).suffix.lower() in {".yaml", ".yml"}:
        from .io import load_config
        return load_config(path)
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_library(folder: str) -> Dict[str, Dict[str, Any]]:
    lib = {}
    files = sorted(list(Path(folder).glob("*.yaml")) + list(Path(folder).glob("*.json")))
    for p in files:
        s = load_scenario(str(p))
        lib[s["id"]] = s
    return lib


def validate_scenario(s: Dict[str, Any]) -> List[str]:
    errs = []
    for k in ("id", "title", "briefing", "steps", "start"):
        if k not in s:
            errs.append(f"missing '{k}'")
    if errs:
        return errs
    ids = {st["id"] for st in s["steps"]}
    if s["start"] not in ids:
        errs.append(f"start '{s['start']}' is not a step")
    if s.get("tier") and s["tier"] not in TIER_PROFILES:
        errs.append(f"bad tier {s['tier']}")
    for st in s["steps"]:
        if not st.get("choices"):
            errs.append(f"step {st['id']} has no choices")
        for c in st.get("choices", []):
            nxt = c.get("next")
            if nxt and nxt not in ids:
                errs.append(f"{st['id']}/{c['id']}: next '{nxt}' not found")
            e = c.get("effects", {})
            if "escalation" in e and e["escalation"] not in ESCALATION_SCORE:
                errs.append(f"{st['id']}/{c['id']}: bad escalation {e['escalation']}")
            if "authority" in e and e["authority"] not in AUTHORITY_SCORE:
                errs.append(f"{st['id']}/{c['id']}: bad authority {e['authority']}")
            if "criticality_read" in e and e["criticality_read"] not in CRITICALITY_SCORE:
                errs.append(f"{st['id']}/{c['id']}: bad criticality_read {e['criticality_read']}")
    return errs


@dataclass
class Run:
    scenario: Dict[str, Any]
    learner: str = "learner"
    current: Optional[str] = None
    hours: float = 0.0
    loops: int = 0
    trail: List[Dict[str, Any]] = field(default_factory=list)

    def __post_init__(self):
        if self.current is None:
            self.current = self.scenario["start"]

    @property
    def done(self) -> bool:
        return self.current is None

    def step(self) -> Optional[Dict[str, Any]]:
        if self.current is None:
            return None
        return next(s for s in self.scenario["steps"] if s["id"] == self.current)

    def choose(self, choice_id: str, rationale: str = "") -> Dict[str, Any]:
        st = self.step()
        if st is None:
            raise RuntimeError("scenario finished")
        ch = next((c for c in st["choices"] if c["id"] == choice_id), None)
        if ch is None:
            raise KeyError(f"no choice {choice_id!r} in step {st['id']}")
        e = ch.get("effects", {})
        self.hours += float(e.get("hours", 0))
        self.loops += int(e.get("review_loops", 0))
        entry = {
            "step": st["id"],
            "choice": ch["id"],
            "label": ch["label"],
            "effects": e,
            "rationale": rationale,
            "rationale_required": bool(st.get("ask_rationale")),
            "feedback": ch.get("feedback", ""),
            "hours_after": self.hours,
        }
        self.trail.append(entry)
        self.current = ch.get("next")
        return entry

    # ---- scoring ------------------------------------------------------------
    def scores(self) -> Dict[str, Optional[float]]:
        effs = [t["effects"] for t in self.trail]
        out: Dict[str, Optional[float]] = {}

        clar = [1.0 if e["clarified"] else 0.0 for e in effs if "clarified" in e]
        out["clarity"] = mean(clar) if clar else None

        crit = [CRITICALITY_SCORE[e["criticality_read"]] for e in effs if "criticality_read" in e]
        out["criticality"] = mean(crit) if crit else None

        auth = [ESCALATION_SCORE[e["escalation"]] for e in effs if "escalation" in e]
        auth += [AUTHORITY_SCORE[e["authority"]] for e in effs if "authority" in e]
        out["authority"] = mean(auth) if auth else None

        budget = float(self.scenario.get("time_budget_hours", 0) or 0)
        tier = self.scenario.get("tier", "T2")
        cap = max(1, TIER_PROFILES[tier]["max_review_loops"])
        time_score = 1.0 if self.hours <= budget or self.hours == 0 else budget / self.hours
        loop_score = 1.0 if self.loops <= cap else max(0.0, 1.0 - (self.loops - cap) / 3.0)
        out["drive"] = (time_score + loop_score) / 2.0

        risk = [float(e["rework_risk"]) for e in effs if "rework_risk" in e]
        out["outcome"] = 1.0 - mean(risk) if risk else None

        rats = [score_rationale(t["rationale"])["score"] for t in self.trail if t["rationale_required"]]
        out["reasoning"] = mean(rats) if rats else None
        return {k: (None if v is None else round(v, 3)) for k, v in out.items()}

    def report(self) -> Dict[str, Any]:
        sc = self.scores()
        present = [v for v in sc.values() if v is not None]
        overall = round(mean(present), 3) if present else None
        effs = [t["effects"] for t in self.trail]
        return {
            "scenario": self.scenario["id"],
            "title": self.scenario["title"],
            "learner": self.learner,
            "finished": self.done,
            "proxies": {
                "decision_latency_hours": round(self.hours, 2),
                "time_budget_hours": self.scenario.get("time_budget_hours"),
                "review_loops": self.loops,
                "escalations": sum(1 for e in effs if e.get("escalation") in {"appropriate", "premature", "late"}),
                "missed_escalations": sum(1 for e in effs if e.get("escalation") == "missed"),
                "expected_rework": round(sum(float(e.get("rework_risk", 0)) for e in effs), 3),
            },
            "dimensions": {
                k: {"score": v, "level": proficiency(v), "what_it_measures": DIMENSIONS[k],
                    **({"needs_human_review": True} if k == "reasoning" and v is not None else {})}
                for k, v in sc.items()
            },
            "overall": overall,
            "overall_level": proficiency(overall),
            "debrief": self.scenario.get("debrief", ""),
            "trail": self.trail,
            "note": "Evidence to inform an assessor. A person makes the final judgment.",
        }


# ---- progressive authority across runs ------------------------------------

RECORD_KEYS = ("decisions", "reworked", "escalations_needed", "escalated_correctly",
               "premature_escalations", "missed_escalations")
WINDOW_RUNS = 5  # authority is judged on recent runs, so early mistakes are not permanent


def run_record(report: Dict[str, Any]) -> Dict[str, float]:
    """Track-record contribution of a single run."""
    r = {k: 0.0 for k in RECORD_KEYS}
    effs = [t["effects"] for t in report["trail"]]
    r["decisions"] = len(effs)
    r["reworked"] = report["proxies"]["expected_rework"]
    for e in effs:
        esc = e.get("escalation")
        if esc in ("appropriate", "late", "missed"):
            r["escalations_needed"] += 1
        if esc == "appropriate":
            r["escalated_correctly"] += 1
        if esc == "late":
            r["escalated_correctly"] += 0.5
        if esc == "premature":
            r["premature_escalations"] += 1
        if esc == "missed" or e.get("authority") == "above":
            r["missed_escalations"] += 1
    return r


def update_profile(profile: Dict[str, Any], report: Dict[str, Any]) -> Dict[str, Any]:
    """Fold one run into a learner profile and reassess their authority level.

    The track record is the sum over the last WINDOW_RUNS runs.
    """
    p = {
        "learner": profile.get("learner", report["learner"]),
        "level": profile.get("level", "L0"),
        "runs": list(profile.get("runs", [])),
    }
    p["runs"].append({"scenario": report["scenario"], "overall": report["overall"], "record": run_record(report)})
    window = p["runs"][-WINDOW_RUNS:]
    rec_d = {k: round(sum(run["record"].get(k, 0) for run in window), 3) for k in RECORD_KEYS}
    p["record"] = rec_d
    rec = TrackRecord(actor=p["learner"], **rec_d)
    a = assess(rec, p["level"], SIM_LADDER)
    p["level"] = a.recommended
    p["last_assessment"] = a.to_dict()
    return p


# Simulation ladder: same shape as the workplace ladder, scaled to sim volumes.
SIM_LADDER = [dict(r) for r in DEFAULT_LADDER]
for _r, _n in zip(SIM_LADDER, (3, 6, 9, 11, None)):
    if _r["promote_when"] is not None:
        _r["promote_when"] = dict(_r["promote_when"], min_decisions=_n)


def unlocked(scenario: Dict[str, Any], level: str) -> bool:
    order = [r["level"] for r in SIM_LADDER]
    return order.index(level) >= order.index(scenario.get("unlock_level", "L0"))
