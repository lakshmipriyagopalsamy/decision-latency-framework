"""Regenerate the generated files from their sources.

    python tools/make_golden.py          # rewrite them
    python tools/make_golden.py --check  # fail if any is stale; writes nothing

Outputs
  tests/golden_runs.json      48 simulation runs: pins the scoring formula
  tests/parity_fixtures.json  Python results the browser engine must reproduce:
                              the full classifier grid, invalid inputs, routes,
                              decision-log summaries and diagnoses (including
                              edge cases), buckets, CSV parsing and a learner
                              profile progression
  web/scenarios.js            the scenario library for the browser
  web/sample-decisions.json   the synthetic sample log for the browser

tools/check_js_parity.mjs compares web/engine.js with all of these.
Regenerating changes the expected values too, so review the diff of the
JSON files before committing: a released version's fixtures are its reference.
"""
import csv
import io
import itertools
import json
import sys
from pathlib import Path

from declat.criticality import BLAST_RADIUS, DATA_SENSITIVITY, FINANCIAL_EXPOSURE, REVERSIBILITY, classify
from declat.models import Decision, tri_bool
from declat.proxies import bucket, diagnose, summarize
from declat.router import route
from declat.simulation import Run, load_library, update_profile

ROOT = Path(__file__).resolve().parent.parent
LIB = load_library(str(ROOT / "declat" / "scenarios"))

RATIONALES = [
    "",
    "ok fine",
    "Because the change can be rolled back and customer impact is limited, I will decide and monitor the dashboard.",
    "Risk to data is high so I escalate to the owner with evidence from the logs.",
]


def golden_runs():
    out = []
    for sid, s in LIB.items():
        steps = {st["id"]: st for st in s["steps"]}
        paths = []

        def explore(step_id, picks):
            for c in steps[step_id]["choices"]:
                p = picks + [c["id"]]
                if c.get("next"):
                    explore(c["next"], p)
                else:
                    paths.append(p)
        explore(s["start"], [])
        for i, p in enumerate(paths[:4]):
            whys = [RATIONALES[(i + j) % len(RATIONALES)] for j in range(len(p))]
            run = Run(s)
            for cid, w in zip(p, whys):
                run.choose(cid, w)
            rep = run.report()
            out.append({
                "scenario": sid, "choices": p, "rationales": whys, "overall": rep["overall"],
                "scores": {k: v["score"] for k, v in rep["dimensions"].items()},
            })
    return out


def err(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def classify_grid():
    """Every enum combination x every flag combination, as one compact string."""
    flags = ("customer_facing", "regulatory", "safety_critical", "change_freeze")
    cases = []
    for r, b, d, f in itertools.product(REVERSIBILITY, BLAST_RADIUS, DATA_SENSITIVITY, FINANCIAL_EXPOSURE):
        for bits in itertools.product((False, True), repeat=len(flags) + 1):
            a = {"reversibility": r, "blast_radius": b, "data_sensitivity": d, "financial_exposure": f}
            a.update({k: v for k, v in zip(flags, bits) if v})
            if bits[-1]:
                a["tested_rollback"] = False
            cases.append(a)
    tiers = "".join(classify(a).tier[1] for a in cases)
    return {"dimensions": {"reversibility": list(REVERSIBILITY), "blast_radius": list(BLAST_RADIUS),
                           "data_sensitivity": list(DATA_SENSITIVITY), "financial_exposure": list(FINANCIAL_EXPOSURE)},
            "flags": list(flags), "tiers": tiers}


CLASSIFY_SPECIAL = [
    {},
    {"reversibility": "easy"},
    {"reversibility": "instant", "blast_radius": "self"},
    {"blast_radius": "self", "data_sensitivity": "none"},
    {"reversibility": "easy", "blast_radius": "team", "data_sensitivity": "none", "regulatory": "false"},
    {"reversibility": "easy", "blast_radius": "team", "data_sensitivity": "none", "regulatory": "True"},
    {"reversibility": "easy", "blast_radius": "service", "data_sensitivity": "none", "tested_rollback": "no"},
    {"reversibility": "easy", "blast_radius": "global", "data_sensitivity": "secret"},
    {"reversibility": "sort-of", "blast_radius": "team", "data_sensitivity": "none"},
    {"reversibility": "easy", "blast_radius": "team", "data_sensitivity": "none", "financial_exposure": "huge"},
    {"reversibility": "easy", "blast_radius": "team", "data_sensitivity": "none", "change_freeze": "maybe"},
]


def classify_special():
    out = []
    for a in CLASSIFY_SPECIAL:
        try:
            c = classify(a)
            out.append({"attrs": a, "tier": c.tier, "manual_review": c.manual_review, "missing": c.missing, "rationale": c.rationale})
        except ValueError:
            out.append({"attrs": a, "error": True})
    return out


def routes():
    reqs = [{"attributes": a} for a in CLASSIFY_SPECIAL if not err(lambda a=a: classify(a))] + [
        {"attributes": {"reversibility": r, "blast_radius": b, "data_sensitivity": "none"}}
        for r in REVERSIBILITY for b in ("self", "service", "customers")]
    out = []
    for req in reqs:
        for lvl in ("L0", "L1", "L2", "L3", "L4"):
            r = route(req, lvl)
            out.append({"request": req, "level": lvl, "route": r["route"], "actor_may_decide_alone": r["actor_may_decide_alone"],
                        "route_allows_actor_to_decide": r["route_allows_actor_to_decide"], "reasoning": r["reasoning"]})
    return out


A = lambda s, st=None, c=None, o="approved", who="a": {  # noqa: E731
    "approver": who, "submitted_at": s, "started_at": st, "completed_at": c, "outcome": o}
EDGE_LOG = [
    # complete, every component, timed approvals with a send-back
    {"id": "c1", "decision_type": "schema", "team": "data", "tier": "T2", "tags": "db;migration",
     "event_at": "2026-03-02T09:00", "recognized_at": "2026-03-02T10:00", "analysis_done_at": "2026-03-02T15:00",
     "approved_at": "2026-03-04T11:00", "implemented_at": "2026-03-04T16:00", "verified_at": "2026-03-05T09:00",
     "approvals": [A("2026-03-02T15:00", "2026-03-03T10:00", "2026-03-03T11:00", "changes_requested"),
                   A("2026-03-03T12:00", "2026-03-04T09:00", "2026-03-04T11:00")],
     "escalations": 1, "escalation_appropriate": "False", "reworked": "yes", "rework_hours": 6},
    # complete, timezone-aware throughout, incident
    {"id": "c2", "decision_type": "incident", "team": "sre", "tier": "T1", "incident": True,
     "event_at": "2026-03-03T02:00Z", "recognized_at": "2026-03-03T02:10Z", "analysis_done_at": "2026-03-03T02:40Z",
     "approved_at": "2026-03-03T04:10+00:00", "implemented_at": "2026-03-03T04:20Z", "verified_at": "2026-03-03T05:00Z",
     "escalations": 2, "escalation_appropriate": True},
    # complete but missing the recognition stamp: not in the attribution cohort
    {"id": "c3", "decision_type": "schema", "team": "data", "tier": "T0", "tags": ["db"],
     "event_at": "2026-03-09T09:00", "analysis_done_at": "2026-03-09T10:00", "approved_at": "2026-03-09T10:30",
     "implemented_at": "2026-03-09T11:00", "verified_at": "2026-03-09T11:30",
     "approvals": [A("2026-03-09T10:00", "2026-03-09T10:05", "2026-03-09T10:30")]},
    # in progress: approved, over its T1 target already
    {"id": "p1", "decision_type": "config", "team": "sre", "tier": "T1",
     "event_at": "2026-03-10T09:00", "recognized_at": "2026-03-10T09:30", "approved_at": "2026-03-11T09:00"},
    # in progress: only recognised
    {"id": "p2", "decision_type": "config", "team": "web", "event_at": "2026-03-12T09:00", "recognized_at": "2026-03-12T09:20"},
    # approval with no start time: queue/active unknown
    {"id": "u1", "decision_type": "config", "team": "web", "tier": "T2", "event_at": "2026-03-13T09:00",
     "verified_at": "2026-03-14T09:00", "approvals": [A("2026-03-13T10:00", None, "2026-03-13T18:00")]},
    # backwards timestamps: excluded
    {"id": "x1", "decision_type": "config", "team": "web", "event_at": "2026-03-15T09:00", "recognized_at": "2026-03-14T09:00",
     "verified_at": "2026-03-16T09:00"},
    # mixed timezone conventions: excluded
    {"id": "x2", "decision_type": "config", "team": "web", "event_at": "2026-03-15T09:00Z", "verified_at": "2026-03-16T09:00"},
    # approval steps out of order: excluded
    {"id": "x3", "decision_type": "config", "team": "web", "event_at": "2026-03-15T09:00", "verified_at": "2026-03-16T09:00",
     "approvals": [A("2026-03-15T12:00", "2026-03-15T11:00", "2026-03-15T13:00")]},
    # not escalated, judged afterwards: under-escalation evidence
    {"id": "q1", "decision_type": "config", "team": "sre", "tier": "T1", "event_at": "2026-03-17T09:00",
     "verified_at": "2026-03-17T12:00", "escalation_needed": "true"},
    {"id": "q2", "decision_type": "config", "team": "sre", "tier": "T1", "event_at": "2026-03-18T09:00",
     "verified_at": "2026-03-18T10:00", "escalations": 0, "escalation_appropriate": "false"},
    # date-only and space-separated timestamps
    {"id": "d1", "decision_type": "docs", "team": "web", "tier": "T0", "event_at": "2026-03-20", "verified_at": "2026-03-20 06:00",
     "reworked": "FALSE", "escalations": "0"},
]
INVALID_ROWS = [
    {"id": ""}, {"id": "a", "tier": "T9"}, {"id": "a", "reworked": "maybe"}, {"id": "a", "rework_hours": -1},
    {"id": "a", "approvals": [{"approver": "x", "outcome": "lgtm"}]}, {"id": "a", "event_at": "yesterday"},
    {"id": "a", "approvals": "not json"}, {"id": "a", "escalation_appropriate": "sort of"},
    {"id": "a", "rework_hours": "inf"}, {"id": "a", "rework_hours": "nan"}, {"id": "a", "escalations": -1},
    {"id": "a", "escalations": 1.5}, {"id": "a", "escalations": "two"}, {"id": "a", "escalation_needed": "perhaps"},
]


def _check_invalid():
    for r in INVALID_ROWS:
        try:
            Decision.from_dict(r)
        except ValueError:
            continue
        raise SystemExit(f"INVALID_ROWS entry is accepted by Python: {r}")


def log_fixture(rows):
    ds = [Decision.from_dict(r) for r in rows]
    s = summarize(ds)
    return {"summary": s, "diagnose": diagnose(s),
            "buckets": {by: {k: v for k, v in bucket(ds, by).items()} for by in ("decision_type", "team", "tier", "tag")}}


def csv_fixture():
    buf = io.StringIO()
    cols = ["id", "decision_type", "tier", "event_at", "verified_at", "escalations", "escalation_appropriate", "reworked", "approvals"]
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    w.writerow({"id": "r1", "decision_type": "a, b", "tier": "T1", "event_at": "2026-01-01T00:00", "verified_at": "2026-01-01T05:00",
                "escalations": "1", "escalation_appropriate": "False", "reworked": "true",
                "approvals": json.dumps([A("2026-01-01T01:00", "2026-01-01T02:00", "2026-01-01T03:00")])})
    w.writerow({"id": "r2", "decision_type": 'quoted "x"', "tier": "", "event_at": "2026-01-02T00:00", "verified_at": "2026-01-02T09:00",
                "escalations": "", "escalation_appropriate": "", "reworked": "", "approvals": ""})
    text = "﻿" + buf.getvalue()
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    for r in rows:
        r["approvals"] = json.loads(r["approvals"]) if r["approvals"] else ""
    return {"text": text, "summary": summarize([Decision.from_dict(r) for r in rows])}


def profile_progression(golden):
    lib = LIB
    p = {"learner": "parity", "level": "L0"}
    steps = []
    for g in golden:
        run = Run(lib[g["scenario"]])
        for c, w in zip(g["choices"], g["rationales"]):
            run.choose(c, w)
        p = update_profile(p, run.report())
        steps.append({"level": p["level"], "record": p["record"], "assessment": p["last_assessment"]})
    return steps


def build():
    _check_invalid()
    golden = golden_runs()
    sample = json.loads((ROOT / "examples" / "sample-decisions.json").read_text())
    fixtures = {
        "classify_grid": classify_grid(),
        "classify_special": classify_special(),
        "tri_bool": [{"v": v, "out": (None if err(lambda v=v: tri_bool(v)) else tri_bool(v)), "error": err(lambda v=v: tri_bool(v))}
                     for v in [True, False, 0, 1, "", "TRUE", "False", " yes ", "N", "0", "maybe", 2]],
        "routes": routes(),
        "sample_log": log_fixture(sample["decisions"]),
        "edge_log": dict(log_fixture(EDGE_LOG), rows=EDGE_LOG),
        "invalid_rows": INVALID_ROWS,
        "csv": csv_fixture(),
        "profile": profile_progression(golden),
    }
    return {
        "tests/golden_runs.json": json.dumps(golden, indent=1),
        "tests/parity_fixtures.json": json.dumps(fixtures, indent=1),
        "web/scenarios.js": (
            "// Generated by tools/make_golden.py from declat/scenarios/*.yaml. Do not edit by hand.\n"
            "window.DECLAT_SCENARIOS = " + json.dumps(list(LIB.values()), indent=1) + ";\n"
            "window.DECLAT_GOLDEN = " + json.dumps(golden) + ";\n"),
        "web/sample-decisions.json": json.dumps(sample, separators=(",", ":")),
    }


def main(argv):
    outputs = build()
    if "--check" in argv:
        stale = [p for p, text in outputs.items() if not (ROOT / p).exists() or (ROOT / p).read_text() != text]
        for p in stale:
            print(f"stale: {p} (run python tools/make_golden.py)")
        print("generated files are up to date" if not stale else f"{len(stale)} generated file(s) out of date")
        return 1 if stale else 0
    for p, text in outputs.items():
        (ROOT / p).write_text(text)
    print(f"{len(json.loads(outputs['tests/golden_runs.json']))} golden runs, {len(LIB)} scenarios bundled, parity fixtures written")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
