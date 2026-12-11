import json
from pathlib import Path

import pytest

from declat.simulation import Run, load_library, score_rationale, unlocked, update_profile, validate_scenario

ROOT = Path(__file__).resolve().parent.parent
LIB = load_library(str(ROOT / "declat" / "scenarios"))
GOLDEN = json.loads((ROOT / "tests" / "golden_runs.json").read_text())


def test_library_has_flagship_scenarios():
    for sid in ("one-line-requirement", "ai-pr-pile", "holiday-freeze", "stakeholder-wont-sign-off"):
        assert sid in LIB
    assert len(LIB) >= 12


@pytest.mark.parametrize("sid", sorted(LIB))
def test_scenarios_valid(sid):
    assert validate_scenario(LIB[sid]) == []


@pytest.mark.parametrize("sid", sorted(LIB))
def test_every_path_terminates(sid):
    s = LIB[sid]
    steps = {st["id"]: st for st in s["steps"]}

    def walk(step_id, depth=0):
        assert depth < 20, "cycle"
        for c in steps[step_id]["choices"]:
            if c.get("next"):
                walk(c["next"], depth + 1)
    walk(s["start"])


@pytest.mark.parametrize("sid", sorted(LIB))
def test_best_path_beats_worst_path(sid):
    """A scenario must discriminate: the best path scores well above the worst."""
    s = LIB[sid]
    steps = {st["id"]: st for st in s["steps"]}
    results = []

    def explore(step_id, picks):
        for c in steps[step_id]["choices"]:
            p = picks + [c["id"]]
            if c.get("next"):
                explore(c["next"], p)
            else:
                run = Run(s)
                for cid in p:
                    run.choose(cid, "Because rollback is easy and customer risk is low, I will decide and monitor.")
                results.append(run.report()["overall"])
    explore(s["start"], [])
    assert max(results) >= 0.8, f"{sid}: no path reaches day-one ready"
    assert max(results) - min(results) >= 0.3, f"{sid}: weak discrimination"


def test_rationale_heuristic():
    assert score_rationale("ok")["score"] == 0
    r = score_rationale("Because the flag can be rolled back instantly and customer impact is low, I'll decide and monitor errors.")
    assert r["score"] == 1.0 and {"reversibility", "consequence", "ownership"} <= set(r["concepts"])


@pytest.mark.parametrize("g", GOLDEN, ids=[g["scenario"] + ":" + "".join(g["choices"]) for g in GOLDEN])
def test_golden_runs(g):
    run = Run(LIB[g["scenario"]])
    for cid, why in zip(g["choices"], g["rationales"]):
        run.choose(cid, why)
    rep = run.report()
    assert rep["overall"] == g["overall"]
    assert {k: v["score"] for k, v in rep["dimensions"].items()} == g["scores"]


def test_profile_progression():
    prof = {"learner": "t", "level": "L0"}
    for sid, picks in [("one-line-requirement", ["b", "b"]), ("feature-flag-rollout", ["a", "a"]),
                       ("dependency-cve", ["a", "b"])]:
        run = Run(LIB[sid])
        for p in picks:
            run.choose(p, "Because it is reversible and the risk to customers is low, I will decide and monitor.")
        prof = update_profile(prof, run.report())
    assert prof["level"] in ("L1", "L2")
    assert unlocked(LIB["holiday-freeze"], prof["level"])
    assert not unlocked(LIB["schema-migration"], "L0")


def test_simulation_rework_is_labelled_expected():
    """Review finding E: simulated rework is an estimate, never presented as observed."""
    run = Run(LIB["ai-pr-pile"])
    for c in ("b", "a", "a"):
        run.choose(c, "ok")
    prof = update_profile({"learner": "t", "level": "L1"}, run.report())
    assert "reworked" not in prof["record"] and prof["record"]["expected_rework"] > 0
    assert prof["record"]["formal_authority_violations"] == 0
    gaps = " ".join(prof["last_assessment"]["gaps_to_next"])
    assert "rework rate" not in gaps


def test_old_profiles_still_load():
    old = {"learner": "t", "level": "L0", "runs": [{"scenario": "x", "overall": 1, "record": {"decisions": 2, "reworked": 0.5}}]}
    run = Run(LIB["feature-flag-rollout"])
    run.choose("a"); run.choose("a", "Because it is reversible I will decide and monitor the dashboard.")
    prof = update_profile(old, run.report())
    assert prof["record"]["expected_rework"] == 0.6
