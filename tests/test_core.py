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


N = {"data_sensitivity": "none"}


@pytest.mark.parametrize("attrs,tier", [
    ({"reversibility": "instant", "blast_radius": "self", **N}, "T0"),
    ({"reversibility": "easy", "blast_radius": "service", **N}, "T1"),
    ({"reversibility": "costly", "blast_radius": "multi_service", **N}, "T2"),
    ({"reversibility": "irreversible", "blast_radius": "self", "data_sensitivity": "regulated"}, "T3"),
    ({"reversibility": "instant", "blast_radius": "team", "regulatory": True, **N}, "T2"),
    ({"reversibility": "easy", "blast_radius": "team", "change_freeze": True, **N}, "T2"),
    ({"reversibility": "costly", "blast_radius": "team", "safety_critical": True, **N}, "T3"),
])
def test_classify(attrs, tier):
    c = classify(attrs)
    assert c.tier == tier and not c.manual_review


def test_classify_untested_rollback_is_less_reversible():
    assert classify({"reversibility": "easy", "blast_radius": "service", "tested_rollback": False, **N}).tier == "T1"
    assert classify({"reversibility": "easy", "blast_radius": "multi_service", "tested_rollback": False, **N}).tier == "T2"
    # the string "false" is a real false, not a truthy string
    assert classify({"reversibility": "easy", "blast_radius": "multi_service", "tested_rollback": "false", **N}).tier == "T2"


@pytest.mark.parametrize("attrs", [
    {"reversibility": "sort-of", "blast_radius": "team", **N},
    {"reversibility": "easy", "blast_radius": "global", "data_sensitivity": "none"},   # review finding A
    {"reversibility": "easy", "blast_radius": "team", "data_sensitivity": "secret"},
    {"reversibility": "easy", "blast_radius": "team", "financial_exposure": "huge", **N},
    {"reversibility": "easy", "blast_radius": "team", "regulatory": "maybe", **N},
])
def test_classify_rejects_unknown_values(attrs):
    with pytest.raises(ValueError):
        classify(attrs)


def test_classify_missing_required_is_worst_case_and_flagged():
    c = classify({"reversibility": "easy"})
    assert c.manual_review and set(c.missing) == {"blast_radius", "data_sensitivity"}
    assert c.tier == "T2"  # easy x worst consequence, never the low-risk default
    assert classify({}).tier == "T3"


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
    small = {"decision_type": "service_implementation",
             "attributes": {"reversibility": "easy", "blast_radius": "service", "data_sensitivity": "none"},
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


def test_router_rights_escalation_beats_policy_allow():
    """Review finding G: an allow rule must not bypass a decision-rights escalation."""
    ps = PolicySet({"rules": [{"id": "ok", "when": {"field": "change.kind", "op": "eq", "value": "x"}, "effect": "allow"}]})
    rr = RightsRegistry({"fallback": None, "decision_types": {"sec": {"owner": "o", "escalate_to": "ciso", "escalate_at_tier": "T1"}}})
    req = {"decision_type": "sec", "change": {"kind": "x"},
           "attributes": {"reversibility": "easy", "blast_radius": "service", "data_sensitivity": "none"}}
    r = route(req, "L2", ps, rr)
    assert r["route"] == "escalate" and r["accountable"] == "ciso"


def test_router_incomplete_classification_never_auto_approves():
    ps = PolicySet({"rules": [{"id": "ok", "when": {"field": "change.kind", "op": "eq", "value": "x"}, "effect": "allow"}]})
    r = route({"change": {"kind": "x"}, "attributes": {"reversibility": "instant"}}, "L4", ps)
    assert r["route"] == "owner_approval" and r["criticality"]["manual_review"]


def _d(**kw):
    base = {"id": kw.pop("id", "x")}
    base.update(kw)
    return Decision.from_dict(base)


def test_incomplete_decisions_are_censored_not_mixed_in():
    """Review finding B."""
    done = _d(id="a", event_at="2026-01-01T00:00", verified_at="2026-01-01T20:00")
    open_ = _d(id="b", event_at="2026-01-01T00:00", approved_at="2026-01-02T06:00")
    assert open_.total_latency is None and open_.elapsed_hours == 30 and open_.stage_reached == "approved"
    s = summarize([done, open_])
    assert s["decision_latency_hours"]["median"] == 20
    assert s["in_progress"]["count"] == 1 and s["in_progress"]["by_stage_reached"] == {"approved": 1}


def test_attribution_uses_one_cohort_and_sums_to_one():
    """Review finding C: shares come from summed time in one cohort, not separate medians."""
    rows = [
        _d(id="a", event_at="2026-01-01T00:00", recognized_at="2026-01-01T01:00", analysis_done_at="2026-01-01T02:00",
           approved_at="2026-01-01T23:00", implemented_at="2026-01-02T00:00", verified_at="2026-01-02T01:00"),
        _d(id="b", event_at="2026-01-01T00:00", recognized_at="2026-01-01T10:00", analysis_done_at="2026-01-01T11:00",
           approved_at="2026-01-01T12:00", implemented_at="2026-01-01T13:00", verified_at="2026-01-01T14:00"),
        _d(id="c", event_at="2026-01-01T00:00", recognized_at="2026-01-01T05:00"),  # partial: not in cohort
    ]
    s = summarize(rows)
    assert s["attribution_cohort"] == 2
    assert abs(sum(s["components_share"].values()) - 1) < 0.01
    assert s["dominant_component"] == "coordination_approval"  # 22 h + 1 h of 39 h total


def test_timestamp_validation():
    """Review finding D: backwards and mixed-timezone timestamps are reported, never clamped or crashed on."""
    back = _d(id="back", event_at="2026-01-02T00:00", recognized_at="2026-01-01T00:00", verified_at="2026-01-03T00:00")
    assert back.recognition_lag is None and "recognized_at is before event_at" in back.issues()
    tz = _d(id="tz", event_at="2026-01-01T00:00Z", verified_at="2026-01-02T00:00")
    assert tz.total_latency is None and tz.issues()
    ok = _d(id="ok", event_at="2026-01-01T00:00", verified_at="2026-01-01T05:00")
    s = summarize([back, tz, ok])
    assert s["excluded_invalid"]["count"] == 2 and s["complete"] == 1
    assert any("excluded" in f["signal"] for f in diagnose(s))


def test_approval_step_order_validated():
    d = _d(id="ap", event_at="2026-01-01T00:00", verified_at="2026-01-02T00:00", approvals=[
        {"approver": "a", "submitted_at": "2026-01-01T05:00", "started_at": "2026-01-01T04:00", "completed_at": "2026-01-01T06:00"}])
    assert d.issues() == ["approval a: started_at is before submitted_at"]


def test_authority_uses_human_judgment():
    """Review finding F: a person's verdict overrides inference from the ladder."""
    rows = [
        # within formal authority, but a person says escalating was right
        {"decided_by": "x", "actor_level": "L3", "tier": "T1", "escalated": True, "escalation_appropriate": True},
        # within formal authority, not escalated, but a person says it should have been (risk-based)
        {"decided_by": "x", "actor_level": "L3", "tier": "T1", "escalated": False, "escalation_needed": True},
        # above formal authority, not escalated: formal violation and (inferred) miss
        {"decided_by": "x", "actor_level": "L1", "tier": "T2", "escalated": False},
        # above formal authority, person judges escalation was not needed: violation recorded, no miss
        {"decided_by": "x", "actor_level": "L1", "tier": "T2", "escalated": False, "escalation_needed": False},
    ]
    r = records_from_decisions(rows)["x"]
    assert r.premature_escalations == 0 and r.escalated_correctly == 1
    assert r.risk_based_misses == 1 and r.formal_authority_violations == 2
    assert r.missed_escalations == 2
    assert (r.human_assessed, r.inferred) == (3, 1)
