from pathlib import Path

import pytest

from declat.authority import TrackRecord, assess, can_decide, records_from_decisions
from declat.context import related
from declat.criticality import classify
from declat.io import load_config, load_decisions
from declat.models import Decision
from declat.policy import PolicySet
from declat.proxies import bucket, diagnose, summarize
from declat.rights import RightsRegistry
from declat.router import route

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "examples"


def test_components_sum_to_total():
    d = Decision.from_dict({
        "id": "x",
        "event_at": "2026-01-01T00:00:00",
        "recognized_at": "2026-01-01T02:00:00",
        "analysis_done_at": "2026-01-01T05:00:00",
        "approved_at": "2026-01-02T05:00:00",
        "implemented_at": "2026-01-02T06:00:00",
        "verified_at": "2026-01-02T08:00:00",
        "approvals": [
            {"approver": "a", "submitted_at": "2026-01-01T05:00:00", "started_at": "2026-01-01T20:00:00",
             "completed_at": "2026-01-01T21:00:00", "outcome": "changes_requested"},
            {"approver": "a", "submitted_at": "2026-01-02T00:00:00", "started_at": "2026-01-02T04:00:00",
             "completed_at": "2026-01-02T05:00:00", "outcome": "approved"},
        ],
    })
    c = d.components()
    assert c == {"recognition_lag": 2, "analysis_time": 3, "coordination_approval": 24,
                 "implementation_delay": 1, "verification_delay": 2}
    assert d.total_latency == 32 == sum(c.values())
    assert d.approval_queue_hours == 19
    assert d.approval_active_hours == 2
    assert d.review_loops == 2


@pytest.mark.parametrize("attrs,tier", [
    ({"reversibility": "instant", "blast_radius": "self"}, "T0"),
    ({"reversibility": "easy", "blast_radius": "service"}, "T1"),
    ({"reversibility": "costly", "blast_radius": "multi_service"}, "T2"),
    ({"reversibility": "irreversible", "data_sensitivity": "regulated"}, "T3"),
    ({"reversibility": "instant", "blast_radius": "team", "regulatory": True}, "T2"),
    ({"reversibility": "easy", "blast_radius": "team", "change_freeze": True}, "T2"),
    ({"reversibility": "costly", "blast_radius": "team", "safety_critical": True}, "T3"),
])
def test_classify(attrs, tier):
    assert classify(attrs).tier == tier


def test_classify_untested_rollback_is_less_reversible():
    assert classify({"reversibility": "easy", "blast_radius": "service", "tested_rollback": False}).tier == "T1"
    assert classify({"reversibility": "easy", "blast_radius": "multi_service", "tested_rollback": False}).tier == "T2"


def test_classify_rejects_unknown():
    with pytest.raises(ValueError):
        classify({"reversibility": "sort-of"})


def test_policy_combination_and_default():
    ps = PolicySet(load_config(EX / "policies.yaml"))
    r = ps.evaluate({"change": {"kind": "dependency_bump", "semver": "patch"}, "checks": {"ci": "pass"}})
    assert r.effect == "allow" and r.matched == ["security-patch-bump"]
    r = ps.evaluate({"change": {"kind": "schema_migration", "destructive": True}, "checks": {}})
    assert r.effect == "deny" and "data-platform" in r.reviewers
    r = ps.evaluate({"change": {"kind": "something_new"}})
    assert r.effect == "require_review" and r.defaulted


def test_policy_auth_paths_need_review_even_if_docs_rule_fails():
    ps = PolicySet(load_config(EX / "policies.yaml"))
    r = ps.evaluate({"change": {"paths": ["docs/a.md", "src/auth/login.py"]}, "checks": {"ci": "pass"}})
    assert r.effect == "require_review" and r.matched == ["touches-auth"]


def test_router_paths():
    ps = PolicySet(load_config(EX / "policies.yaml"))
    rr = RightsRegistry(load_config(EX / "rights.yaml"))
    assert route(load_config(EX / "request-patch-bump.yaml"), "L1", ps, rr)["route"] == "auto_approve"
    assert route(load_config(EX / "request-schema-drop.yaml"), "L3", ps, rr)["route"] == "blocked"
    req = load_config(EX / "request-schema-drop.yaml")
    req["checks"]["backup_verified"] = True
    r = route(req, "L3", ps, rr)
    assert r["route"] == "escalate" and r["accountable"] == "data-governance"
    small = {"decision_type": "service_implementation", "attributes": {"reversibility": "easy", "blast_radius": "service"},
             "change": {"kind": "code_deploy"}}
    assert route(small, "L2", ps, rr)["route"] == "decide_after_consult"  # default require_review
    assert route(small, "L0", ps, rr)["route"] == "owner_approval"


def test_rights_gaps_and_fallback():
    rr = RightsRegistry(load_config(EX / "rights.yaml"))
    assert rr.lookup("unknown_thing").owner == "service-team"
    assert rr.gaps(["data_schema", "ml_model"]) == ["ml_model"]


def test_authority_ladder():
    assert not can_decide("L0", "T0")
    assert can_decide("L1", "T0") and not can_decide("L1", "T1")
    assert can_decide("L3", "T2") and not can_decide("L3", "T3")
    good = TrackRecord("a", decisions=20, reworked=1, escalations_needed=4, escalated_correctly=4)
    assert assess(good, "L1").action == "promote"
    bad = TrackRecord("b", decisions=20, reworked=2, missed_escalations=3)
    assert assess(bad, "L2").action == "demote"
    new = TrackRecord("c", decisions=2)
    a = assess(new, "L0")
    assert a.action == "hold" and a.gaps_to_next


def test_records_from_rows():
    rows = [
        {"decided_by": "x", "actor_level": "L1", "tier": "T2", "escalated": False},  # missed
        {"decided_by": "x", "actor_level": "L1", "tier": "T2", "escalated": True},   # correct
        {"decided_by": "x", "actor_level": "L1", "tier": "T0", "escalated": True},   # premature
    ]
    r = records_from_decisions(rows)["x"]
    assert (r.missed_escalations, r.escalated_correctly, r.premature_escalations) == (1, 1, 1)


def test_summary_and_diagnosis_on_sample():
    ds = load_decisions(EX / "sample-decisions.json")
    s = summarize(ds)
    assert s["decisions"] == len(ds) > 100
    assert s["dominant_component"] == "coordination_approval"
    signals = " ".join(f["signal"] for f in diagnose(s))
    assert "queues" in signals
    b = bucket(ds, "tier")
    assert set(b) <= {"T0", "T1", "T2", "T3"}
    assert sum(v["decisions"] for v in b.values()) == len(ds)


def test_summary_empty():
    assert summarize([]) == {"decisions": 0}
    assert diagnose({"decisions": 0}) == []


def test_context_related():
    ds = load_decisions(EX / "sample-decisions.json")
    rel = related("drop deprecated customer column", ds, k=3)
    assert rel and "column" in rel[0]["title"].lower()
