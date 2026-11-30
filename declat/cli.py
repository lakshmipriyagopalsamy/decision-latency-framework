"""Command-line interface: `declat <command>`.

  declat analyze  LOG [--by decision_type|team|tier|tag] [--rights rights.yaml] [--json]
  declat classify REQUEST.yaml
  declat route    REQUEST.yaml --level L2 [--policies p.yaml] [--rights r.yaml]
  declat brief    REQUEST.yaml --history LOG [--policies ..] [--rights ..]
  declat authority LOG [--levels levels.yaml]
  declat simulate [SCENARIO_ID] [--library scenarios/] [--profile me.json]
  declat scenarios [--library scenarios/] [--validate]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

from . import __version__
from .authority import assess, records_from_decisions
from .context import brief as make_brief
from .criticality import classify
from .io import load_config, load_decisions, load_rows
from .policy import PolicySet
from .proxies import bucket, diagnose, summarize
from .rights import RightsRegistry
from .router import route
from .simulation import DIMENSIONS, Run, load_library, unlocked, update_profile, validate_scenario

DEFAULT_LIBRARY = Path(__file__).resolve().parent / "scenarios"


def _print(obj: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(obj, indent=2, default=str))


def _h(x) -> str:
    if x is None:
        return "n/a"
    if x < 1:
        return f"{x * 60:.0f} min"
    if x < 48:
        return f"{x:.1f} h"
    return f"{x / 24:.1f} d"


def cmd_analyze(a) -> int:
    ds = load_decisions(a.log)
    s = summarize(ds)
    findings = diagnose(s)
    out: Dict[str, Any] = {"summary": s, "findings": findings}
    if a.by:
        out["buckets"] = bucket(ds, a.by)
    if a.rights:
        reg = RightsRegistry(load_config(a.rights))
        out["unowned_decision_types"] = reg.gaps([d.decision_type for d in ds])
    if a.json:
        _print(out, True)
        return 0
    L = s["decision_latency_hours"]
    print(f"Decisions: {s['decisions']} ({s['complete']} complete)   throughput: {s['throughput_per_week']}/week")
    print(f"Decision latency  median {_h(L['median'])}   p75 {_h(L['p75'])}   p90 {_h(L['p90'])}")
    print("\nWhere the time goes (median per component):")
    for k, v in s["components_median_hours"].items():
        share = s["components_share"].get(k) or 0
        bar = "#" * int(round(share * 40))
        print(f"  {k.replace('_', ' '):<24} {_h(v):>9}  {bar} {share:.0%}")
    aq, rl, ef, rc = s["approval_queue_time"], s["review_loop_count"], s["escalation_frequency"], s["rework_churn"]
    print("\nProxies:")
    print(f"  approval queue time     median {_h(aq['median_queue_hours'])} waiting vs {_h(aq['median_active_review_hours'])} reviewing"
          f" ({(aq['queue_share_of_approval_time'] or 0):.0%} of approval time is queue)")
    print(f"  review loop count       mean {rl['mean']}  max {rl['max']}")
    print(f"  escalation frequency    {ef['per_decision']} per decision"
          + (f"  ({ef['share_inappropriate']:.0%} judged unnecessary)" if ef["share_inappropriate"] is not None else ""))
    print(f"  rework churn            {rc['rate']:.0%} of decisions, {rc['hours']} h")
    inc = s["incident_decisions"]
    if inc["count"]:
        print(f"  incident decisions      {inc['count']}  median {_h(inc['median_latency_hours'])}"
              f" (diagnosis {_h(inc['median_diagnosis_hours'])}, coordination {_h(inc['median_coordination_hours'])})")
    print("\nFindings -> pattern:")
    for f in findings:
        print(f"  [{f['severity']}] {f['signal']}\n         -> {f['pattern']}")
    if a.by:
        print(f"\nBy {a.by}:")
        print(f"  {'bucket':<26}{'n':>4}{'median':>10}{'p90':>10}{'queue%':>8}{'loops':>7}{'rework':>8}")
        for k, b in out["buckets"].items():
            print(f"  {k:<26}{b['decisions']:>4}{_h(b['decision_latency_hours']['median']):>10}"
                  f"{_h(b['decision_latency_hours']['p90']):>10}"
                  f"{(b['approval_queue_time']['queue_share_of_approval_time'] or 0):>8.0%}"
                  f"{(b['review_loop_count']['mean'] or 0):>7}{b['rework_churn']['rate']:>8.0%}")
    if a.rights and out["unowned_decision_types"]:
        print("\nDecision types with no explicit owner:", ", ".join(out["unowned_decision_types"]))
    return 0


def _maybe(path, cls):
    return cls(load_config(path)) if path else None


def cmd_classify(a) -> int:
    req = load_config(a.request)
    c = classify(req.get("attributes", req)).to_dict()
    if a.json:
        _print(c, True)
    else:
        print(f"{c['tier']} - {c['tier_name']}: {c['who_decides']}")
        print(f"Target: decide and verify within {_h(c['target_latency_hours'])}, at most {c['max_review_loops']} review loop(s)")
        for r in c["rationale"]:
            print(f"  - {r}")
        print(c["guidance"])
    return 0


def cmd_route(a) -> int:
    req = load_config(a.request)
    r = route(req, a.level, _maybe(a.policies, PolicySet), _maybe(a.rights, RightsRegistry))
    if a.json:
        _print(r, True)
        return 0
    c = r["criticality"]
    print(f"ROUTE: {r['route'].upper()} - {r['route_description']}")
    print(f"Tier {c['tier']} ({c['tier_name']}); accountable: {r['accountable'] or 'n/a'}; consult: {', '.join(r['consult']) or 'none'}")
    print(f"Target {_h(c['target_latency_hours'])}, max {c['max_review_loops']} loop(s)")
    for s in r["reasoning"] + c["rationale"]:
        print(f"  - {s}")
    if r["policy"]:
        for s in r["policy"]["reasons"]:
            print(f"  - policy {s}")
        for s in r["policy"]["context_for_reviewer"]:
            print(f"  - reviewer needs: {s}")
    return 0


def cmd_brief(a) -> int:
    req = load_config(a.request)
    history = load_decisions(a.history) if a.history else []
    r = route(req, a.level, _maybe(a.policies, PolicySet), _maybe(a.rights, RightsRegistry))
    print(make_brief(req, history, r))
    return 0


def cmd_authority(a) -> int:
    rows = load_rows(a.log)
    recs = records_from_decisions(rows)
    current = {r.get("decided_by"): r.get("actor_level") for r in rows if r.get("decided_by")}
    out = []
    for actor, rec in sorted(recs.items()):
        res = assess(rec, current.get(actor) or "L0")
        out.append({"record": rec.to_dict(), "assessment": res.to_dict()})
    if a.json:
        _print(out, True)
        return 0
    print(f"{'actor':<10}{'level':>6}{'n':>5}{'rework':>8}{'esc.acc':>9}{'missed':>8}  action")
    for o in out:
        r, s = o["record"], o["assessment"]
        act = s["action"] + (f" -> {s['recommended']}" if s["action"] != "hold" else "")
        print(f"{r['actor']:<10}{s['current']:>6}{r['decisions']:>5}{r['rework_rate']:>8.0%}{r['escalation_accuracy']:>9.0%}"
              f"{r['missed_escalations']:>8}  {act}")
        for g in s["gaps_to_next"][:2]:
            print(f"{'':<16}gap: {g}")
    return 0


def cmd_scenarios(a) -> int:
    lib = load_library(a.library)
    bad = 0
    for sid, s in lib.items():
        errs = validate_scenario(s) if a.validate else []
        bad += bool(errs)
        print(f"{sid:<28} {s.get('unlock_level', 'L0')}  {s.get('tier', '?')}  {s['title']}" + (f"  ERR {errs}" if errs else ""))
    return 1 if bad else 0


def cmd_simulate(a) -> int:
    lib = load_library(a.library)
    profile = {}
    if a.profile and Path(a.profile).exists():
        profile = json.loads(Path(a.profile).read_text())
    level = profile.get("level", "L0")
    if not a.scenario:
        print(f"Your authority level: {level}. Scenarios:")
        for sid, s in lib.items():
            lock = "" if unlocked(s, level) else f"  (locked: needs {s['unlock_level']})"
            print(f"  {sid:<28} {s['title']}{lock}")
        return 0
    s = lib[a.scenario]
    if not unlocked(s, level) and not a.force:
        print(f"Locked: '{s['title']}' needs authority {s['unlock_level']}; you are {level}. Use --force to practise anyway.")
        return 2
    run = Run(s, learner=profile.get("learner", a.learner))
    print(f"\n== {s['title']} ==  (tier {s.get('tier')}, time budget {_h(s.get('time_budget_hours'))})\n")
    print(s["briefing"].strip(), "\n")
    for art in s.get("artifacts", []):
        print(f"[{art['name']}]\n{art['body'].rstrip()}\n")
    while not run.done:
        st = run.step()
        print(f"-- {st['prompt'].strip()}")
        for c in st["choices"]:
            print(f"   {c['id']}) {c['label']}")
        ids = [c["id"] for c in st["choices"]]
        pick = ""
        while pick not in ids:
            pick = input(f"Choose [{'/'.join(ids)}]: ").strip().lower()
        why = input("Why? (one or two sentences): ").strip() if st.get("ask_rationale") else ""
        e = run.choose(pick, why)
        print(f"   > {e['feedback']}   [clock: {_h(run.hours)}]\n")
    rep = run.report()
    print("== Debrief ==\n" + rep["debrief"].strip() + "\n")
    for k, d in rep["dimensions"].items():
        if d["score"] is not None:
            flag = "  (needs human review)" if d.get("needs_human_review") else ""
            print(f"  {k:<12} {d['score']:.2f}  {d['level']}{flag}   - {DIMENSIONS[k]}")
    print(f"  overall      {rep['overall']:.2f}  {rep['overall_level']}")
    print(f"\nProxies: {rep['proxies']}")
    print(rep["note"])
    if a.profile:
        newp = update_profile(profile or {"learner": a.learner}, rep)
        Path(a.profile).write_text(json.dumps(newp, indent=2))
        la = newp["last_assessment"]
        print(f"\nAuthority: {la['current']} -> {la['recommended']} ({la['action']})")
        for g in la["gaps_to_next"]:
            print(f"  gap: {g}")
    if a.report:
        Path(a.report).write_text(json.dumps(rep, indent=2))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="declat", description="Decision Latency Framework toolkit")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("analyze", help="Measure decision latency and proxies from a decision log")
    s.add_argument("log")
    s.add_argument("--by", choices=["decision_type", "team", "tier", "tag"])
    s.add_argument("--rights")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_analyze)

    s = sub.add_parser("classify", help="Classify a decision's criticality tier")
    s.add_argument("request")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_classify)

    for name, fn, hlp in (("route", cmd_route, "Route a decision through all four patterns"),
                          ("brief", cmd_brief, "Generate a decision brief (context synthesis)")):
        s = sub.add_parser(name, help=hlp)
        s.add_argument("request")
        s.add_argument("--level", default="L2")
        s.add_argument("--policies")
        s.add_argument("--rights")
        if name == "brief":
            s.add_argument("--history")
        else:
            s.add_argument("--json", action="store_true")
        s.set_defaults(fn=fn)

    s = sub.add_parser("authority", help="Progressive-authority assessment per actor from a decision log")
    s.add_argument("log")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_authority)

    s = sub.add_parser("scenarios", help="List (and validate) simulation scenarios")
    s.add_argument("--library", default=str(DEFAULT_LIBRARY))
    s.add_argument("--validate", action="store_true")
    s.set_defaults(fn=cmd_scenarios)

    s = sub.add_parser("simulate", help="Play a judgment simulation in the terminal")
    s.add_argument("scenario", nargs="?")
    s.add_argument("--library", default=str(DEFAULT_LIBRARY))
    s.add_argument("--profile", help="JSON file that tracks your authority level across runs")
    s.add_argument("--learner", default="learner")
    s.add_argument("--report", help="Write the full JSON evidence report here")
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_simulate)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
