"""Regression tests for the v1.0.1 correctness review: validation and safe defaults."""
import json

import pytest

from declat.authority import TrackRecord, assess, can_decide
from declat.cli import main
from declat.context import outcome
from declat.io import LogError, load_decisions
from declat.models import Decision
from declat.policy import PolicySet
from declat.proxies import summarize
from declat.rights import RightsRegistry
from declat.router import route
from declat.simulation import Run, validate_scenario

LEAF = {"field": "change.kind", "op": "eq", "value": "x"}


# ---- policy -----------------------------------------------------------------
def test_rule_without_condition_is_rejected():
    with pytest.raises(ValueError, match="must define a 'when'"):
        PolicySet({"rules": [{"id": "accidental-global-allow", "effect": "allow"}]})
    with pytest.raises(ValueError):
        PolicySet({"rules": [{"id": "empty", "effect": "allow", "when": {}}]})
    with pytest.raises(ValueError):
        PolicySet({"rules": [{"id": "null", "effect": "allow", "when": None}]})


def test_explicit_match_all_is_allowed():
    ps = PolicySet({"rules": [{"id": "all-need-review", "match_all": True, "effect": "require_review"}]})
    assert ps.evaluate({}).effect == "require_review"
    with pytest.raises(ValueError):
        PolicySet({"rules": [{"id": "both", "match_all": True, "when": LEAF, "effect": "allow"}]})


@pytest.mark.parametrize("when", [
    {"field": "a", "op": "approx", "value": 1},       # unknown operator
    {"field": "a", "op": "lt", "value": "ten"},        # non-numeric operand
    {"field": "a", "op": "matches", "value": "("},     # invalid regex
    {"field": "a", "op": "in", "value": "x"},          # in needs a list
    {"all": []},                                       # empty list
    {"all": [LEAF], "any": [LEAF]},                    # two combinators
    {"op": "eq", "value": 1},                          # no field
    {"field": "a", "op": "eq"},                        # no value
])
def test_malformed_conditions_rejected(when):
    with pytest.raises(ValueError):
        PolicySet({"rules": [{"id": "r", "effect": "allow", "when": when}]})


def test_policy_document_validation():
    with pytest.raises(ValueError, match="duplicate"):
        PolicySet({"rules": [{"id": "a", "effect": "allow", "when": LEAF}, {"id": "a", "effect": "deny", "when": LEAF}]})
    with pytest.raises(ValueError, match="id"):
        PolicySet({"rules": [{"effect": "allow", "when": LEAF}]})
    with pytest.raises(ValueError, match="unexpected"):
        PolicySet({"rules": [{"id": "a", "effect": "allow", "when": LEAF, "whne": LEAF}]})


def test_conflicting_rules_strictest_wins_and_nested_conditions():
    ps = PolicySet({"rules": [
        {"id": "allow", "effect": "allow", "when": LEAF},
        {"id": "review", "effect": "require_review", "when": {"not": {"field": "checks.ci", "op": "eq", "value": "pass"}}},
        {"id": "deny", "effect": "deny", "when": {"all": [LEAF, {"any": [{"field": "risk", "op": "gt", "value": 5}]}]}},
    ]})
    assert ps.evaluate({"change": {"kind": "x"}, "checks": {"ci": "pass"}}).effect == "allow"
    assert ps.evaluate({"change": {"kind": "x"}}).effect == "require_review"   # missing fact != pass
    assert ps.evaluate({"change": {"kind": "x"}, "risk": 9}).effect == "deny"


def test_non_numeric_fact_in_numeric_rule_is_an_error_not_a_silent_miss():
    ps = PolicySet({"rules": [{"id": "big", "effect": "require_review", "when": {"field": "n", "op": "gt", "value": 5}}]})
    with pytest.raises(ValueError, match="big"):
        ps.evaluate({"n": "lots"})


# ---- decision model and proxies ----------------------------------------------
def _d(**kw):
    return Decision.from_dict({"id": "x", **kw})


def test_missing_review_start_is_unknown_not_active_time():
    d = _d(event_at="2026-01-01T00:00", verified_at="2026-01-03T00:00", approvals=[
        {"approver": "a", "submitted_at": "2026-01-01T00:00", "completed_at": "2026-01-02T00:00"}])
    assert d.approvals[0].active_hours is None and d.approval_active_hours is None
    s = summarize([d])
    assert s["approval_queue_time"]["decisions_with_unknown_timing"] == 1
    assert s["approval_queue_time"]["median_active_review_hours"] is None


def test_t0_loop_cap_is_zero():
    d = _d(tier="T0", event_at="2026-01-01T00:00", verified_at="2026-01-01T01:00", approvals=[
        {"approver": "a", "submitted_at": "2026-01-01T00:00", "started_at": "2026-01-01T00:10",
         "completed_at": "2026-01-01T00:20"}])
    assert summarize([d])["review_loop_count"]["share_over_tier_cap"] == 1


@pytest.mark.parametrize("row,msg", [
    ({"tier": "T9"}, "tier"),
    ({"reworked": "maybe"}, "reworked"),
    ({"escalation_appropriate": "sort of"}, "escalation_appropriate"),
    ({"rework_hours": -2}, "negative"),
    ({"approvals": [{"approver": "a", "outcome": "lgtm"}]}, "outcome"),
])
def test_decision_fields_validated(row, msg):
    with pytest.raises(ValueError, match=msg):
        _d(**row)


def test_csv_false_is_false():
    assert _d(escalation_appropriate="False").escalation_appropriate is False
    assert _d(reworked="FALSE").reworked is False


# ---- file loading -----------------------------------------------------------
def test_loader_errors_name_file_and_record(tmp_path):
    p = tmp_path / "log.json"
    p.write_text(json.dumps({"decisions": [{"id": "a"}, {"id": "b", "tier": "T7"}]}))
    with pytest.raises(LogError, match=r"log.json record 2 \(id 'b'\)"):
        load_decisions(str(p))
    p.write_text(json.dumps({"decisions": [{"id": "a"}, {"id": "a"}]}))
    with pytest.raises(LogError, match="duplicate id"):
        load_decisions(str(p))
    p.write_text(json.dumps({"rows": []}))
    with pytest.raises(LogError, match="decisions"):
        load_decisions(str(p))


def test_csv_bom_and_estimated_filter(tmp_path):
    p = tmp_path / "log.csv"
    p.write_text("﻿id,event_at,verified_at,estimated\nA,2026-01-01T00:00,2026-01-01T05:00,false\n"
                 "B,2026-01-01T00:00,2026-01-01T09:00,true\n", encoding="utf-8")
    assert [d.id for d in load_decisions(str(p))] == ["A", "B"]
    assert [d.id for d in load_decisions(str(p), exclude_estimated=True)] == ["A"]


def test_cli_empty_log_and_bad_input(tmp_path, capsys):
    p = tmp_path / "empty.json"
    p.write_text('{"decisions": []}')
    assert main(["analyze", str(p)]) == 0
    assert "No decisions" in capsys.readouterr().out
    p.write_text('{"decisions": [{"id": "a", "tier": "T5"}]}')
    assert main(["analyze", str(p)]) == 2
    assert "tier" in capsys.readouterr().err


# ---- rights, router, authority ----------------------------------------------
@pytest.mark.parametrize("spec", [
    {"fallback": None, "decision_types": {"a": {"description": "no owner"}}},
    {"fallback": None, "decision_types": {"a": {"owner": "o", "escalate_to": "b", "escalate_at_tier": "T4"}}},
    {"fallback": None, "decision_types": {"a": {"owner": "o", "escalate_at_tier": "T2"}}},   # no escalate_to
    {"fallback": None, "decision_types": {"a": {"owner": "o", "consult": "everyone"}}},      # not a list
    {"fallback": "missing", "decision_types": {"a": {"owner": "o"}}},
    {"decision_types": {}},                                                                   # empty
    {"decision_types": {"a": {"owner": "o"}}},                                                # no general fallback
    {"decision_type": {"general": {"owner": "o"}}},                                           # top-level typo
    {"decision_types": {"general": {"owner": "o", "escalate_to": "  "}}},
    {"decision_types": {"general": {"owner": "o", "escalation_sla_hours": float("nan")}}},
    {"decision_types": {"general": {"owner": "o", "escalation_sla_hours": "soon"}}},
])
def test_rights_registry_validated(spec):
    with pytest.raises(ValueError):
        RightsRegistry(spec)


def test_router_validates_inputs_and_separates_authority_from_route():
    req = {"attributes": {"reversibility": "easy", "blast_radius": "service", "data_sensitivity": "none"}}
    with pytest.raises(ValueError):
        route(req, "L9")
    with pytest.raises(ValueError):
        route(req, "L2", auto_approve_max_tier="T5")
    rr = RightsRegistry({"decision_types": {"general": {"owner": "o", "escalate_to": "board", "escalate_at_tier": "T1"}}})
    r = route(req, "L4", rights=rr)
    assert r["actor_may_decide_alone"] is True and r["route_allows_actor_to_decide"] is False


def test_authority_insufficient_evidence_is_not_perfect():
    rec = TrackRecord("new", decisions=6)
    assert rec.escalation_accuracy is None
    a = assess(rec, "L0")
    assert a.action == "promote" and any("insufficient evidence" in r for r in a.reasons)
    with pytest.raises(ValueError):
        can_decide("L7", "T1")
    with pytest.raises(ValueError):
        can_decide("L1", "T8")


# ---- context ----------------------------------------------------------------
def test_outcome_labels_are_neutral():
    assert outcome(_d(reworked=True)) == "reworked"
    assert outcome(_d(event_at="2026-01-01T00:00", verified_at="2026-01-02T00:00")) == "verified, not reworked"
    assert outcome(_d(event_at="2026-01-01T00:00", approved_at="2026-01-02T00:00")) == "pending verification"
    assert outcome(_d()) == "outcome unknown"


# ---- scenario validator -----------------------------------------------------
BASE = {"id": "s", "title": "t", "briefing": "b", "start": "a", "tier": "T1", "time_budget_hours": 2}


def _sc(steps, **kw):
    return validate_scenario({**BASE, "steps": steps, **kw})


def test_scenario_validator_catches_structural_problems():
    ok = [{"id": "a", "choices": [{"id": "x", "label": "l", "effects": {"hours": 1}}]}]
    assert _sc(ok) == []
    assert any("duplicate step" in e for e in _sc(ok + ok))
    assert any("duplicate choice" in e for e in _sc([{"id": "a", "choices": ok[0]["choices"] * 2}]))
    assert any("unlock_level" in e for e in _sc(ok, unlock_level="L9"))
    assert any("non-negative" in e for e in _sc([{"id": "a", "choices": [{"id": "x", "effects": {"hours": -1}}]}]))
    assert any("between 0 and 1" in e for e in _sc([{"id": "a", "choices": [{"id": "x", "effects": {"rework_risk": 2}}]}]))
    assert any("unknown effect" in e for e in _sc([{"id": "a", "choices": [{"id": "x", "effects": {"hourz": 1}}]}]))
    assert any("unreachable" in e for e in _sc(ok + [{"id": "b", "choices": [{"id": "y"}]}]))


def test_report_states_score_coverage():
    s = {**BASE, "steps": [{"id": "a", "choices": [{"id": "x", "label": "l", "effects": {"hours": 1, "rework_risk": 0.2}}]}]}
    run = Run(s)
    run.choose("x")
    rep = run.report()
    assert rep["assessed_dimensions"] == ["drive", "outcome"]
    assert "clarity" in rep["not_assessed"]


# ---- adopted from the author's v1.0.1 patch ----------------------------------
from declat.authority import records_from_decisions  # noqa: E402
from declat.criticality import classify  # noqa: E402

FULL = {"reversibility": "easy", "blast_radius": "service", "data_sensitivity": "none"}


@pytest.mark.parametrize("matrix", [[], [["T0"] * 4] * 3, [["T0", "T0", "T1", "T9"]] * 4, "T0T1"])
def test_custom_matrix_is_validated(matrix):
    with pytest.raises(ValueError, match="4x4"):
        classify(FULL, matrix=matrix)


def test_attributes_must_be_a_mapping():
    with pytest.raises(ValueError):
        classify(["easy"])


def test_escalation_appropriate_on_unescalated_decision_means_needed():
    rows = [{"decided_by": "x", "actor_level": "L3", "tier": "T1", "escalated": False, "escalation_appropriate": True}]
    r = records_from_decisions(rows)["x"]
    assert r.missed_escalations == 1 and r.risk_based_misses == 1 and r.human_assessed == 1


def test_completed_latency_needs_event_at():
    d = _d(recognized_at="2026-01-01T02:00", verified_at="2026-01-01T05:00")
    assert not d.complete and d.total_latency is None and d.elapsed_to_date == 3


def test_shares_are_per_decision_with_time_weighted_alongside():
    # a: 1 h of 2 h coordination (50%); b: 1 h of 10 h coordination (10%)
    a = _d(id="a", event_at="2026-01-01T00:00", recognized_at="2026-01-01T00:15", analysis_done_at="2026-01-01T00:30",
           approved_at="2026-01-01T01:30", implemented_at="2026-01-01T01:45", verified_at="2026-01-01T02:00")
    b = _d(id="b", event_at="2026-01-01T00:00", recognized_at="2026-01-01T03:00", analysis_done_at="2026-01-01T06:00",
           approved_at="2026-01-01T07:00", implemented_at="2026-01-01T08:00", verified_at="2026-01-01T10:00")
    s = summarize([a, b])
    assert s["components_share"]["coordination_approval"] == 0.3            # mean(0.5, 0.1)
    assert s["components_share_time_weighted"]["coordination_approval"] == 0.167  # 2 h / 12 h
    assert abs(sum(s["components_share"].values()) - 1) < 0.01


# ---- third review ------------------------------------------------------------
NOT_DELETE = {"field": "change.kind", "op": "not_in", "value": ["delete"]}


@pytest.mark.parametrize("effect,expected", [("allow", "require_review"), ("require_review", "require_review"), ("deny", "deny")])
def test_missing_fact_never_auto_allows(effect, expected):
    """A missing fact fails safe for review/deny rules and never grants an allow."""
    ps = PolicySet({"default_effect": "require_review", "rules": [{"id": "r", "effect": effect, "when": NOT_DELETE}]})
    res = ps.evaluate({})
    assert res.effect == expected
    if effect == "allow":
        assert any("allow not applied" in x for x in res.reasons)
    # with the fact present, each rule applies normally
    assert ps.evaluate({"change": {"kind": "patch"}}).effect == effect


@pytest.mark.parametrize("when", [
    {"not": {"field": "change.kind", "op": "eq", "value": "delete"}},
    {"any": [{"field": "a", "op": "eq", "value": 9}, {"field": "missing", "op": "ne", "value": 2}]},
    {"all": [{"field": "a", "op": "eq", "value": 1}, {"field": "missing", "op": "lt", "value": 5}]},
])
def test_unknown_propagates_through_combinators_for_allow(when):
    ps = PolicySet({"rules": [{"id": "r", "effect": "allow", "when": when}]})
    assert ps.evaluate({"a": 1}).effect == "require_review"


def test_allow_rule_can_require_a_fact_explicitly():
    ps = PolicySet({"rules": [{"id": "r", "effect": "allow", "when": {"any": [
        {"field": "a", "op": "eq", "value": 1}, {"field": "missing", "op": "exists", "value": True}]}}]})
    assert ps.evaluate({"a": 1}).effect == "allow"   # any() is definitely true


def test_risk_based_miss_needs_known_formal_authority():
    rows = [{"decided_by": "a", "escalation_needed": "true", "tier": "T1", "actor_level": None, "escalated": "false"}]
    r = records_from_decisions(rows)["a"]
    assert r.missed_escalations == 1 and r.risk_based_misses == 0


@pytest.mark.parametrize("row", [
    {"rework_hours": "nan"}, {"rework_hours": "inf"}, {"rework_hours": float("inf")},
    {"escalations": -1}, {"escalations": 1.5}, {"escalations": "two"}, {"escalations": True},
])
def test_counts_and_hours_must_be_finite_and_non_negative(row):
    with pytest.raises(ValueError):
        _d(**row)


def test_fallback_null_disables_fallback():
    rr = RightsRegistry({"fallback": None, "decision_types": {"a": {"owner": "o"}}})
    with pytest.raises(KeyError):
        rr.lookup("b")


@pytest.mark.parametrize("steps", [
    [None],
    [{"id": ["a"], "choices": [{"id": "x"}]}],
    [{"id": "a", "choices": [None]}],
    [{"id": "a", "choices": [{"id": {"x": 1}}]}],
    [{"id": "a", "choices": "x"}],
    [{"id": "a", "choices": [{"id": "x", "effects": [1]}]}],
    [{"id": "a", "choices": [{"id": "x", "next": ["b"]}]}],
])
def test_scenario_validator_never_crashes(steps):
    errs = _sc(steps)
    assert errs and all(isinstance(e, str) for e in errs)


@pytest.mark.parametrize("effects,msg", [
    ({"rework_risk": True}, "rework_risk"),
    ({"review_loops": 1.5}, "whole number"),
    ({"hours": float("nan")}, "hours"),
    ({"escalation": ["missed"]}, "escalation"),
])
def test_scenario_effect_types(effects, msg):
    assert any(msg in e for e in _sc([{"id": "a", "choices": [{"id": "x", "effects": effects}]}]))


def test_validator_handles_non_mapping_and_bad_ids():
    assert validate_scenario(None) == ["a scenario must be a mapping"]
    assert any("'id'" in e for e in validate_scenario({**BASE, "id": ["s"], "steps": [{"id": "a", "choices": [{"id": "x"}]}]}))


def test_load_library_reports_missing_id(tmp_path):
    from declat.simulation import load_library
    (tmp_path / "bad.json").write_text('{"title": "no id"}')
    with pytest.raises(ValueError, match="bad.json"):
        load_library(str(tmp_path))


def test_over_and_under_escalation_are_separate():
    rows = [
        _d(id="a", escalations=1, escalation_appropriate=False),
        _d(id="b", escalations=1, escalation_appropriate=True),
        _d(id="c", escalations=0, escalation_needed=True),
        _d(id="d", escalations=0, escalation_appropriate=True),    # read as "would have been right"
        _d(id="e", escalations=0, escalation_needed=False),
        _d(id="f", escalations=0),                                  # not judged
    ]
    ef = summarize(rows)["escalation_frequency"]
    assert (ef["judged"], ef["share_inappropriate"]) == (2, 0.5)
    assert (ef["judged_not_escalated"], ef["share_missed"]) == (3, 0.667)


def test_component_sample_sizes_and_throughput_window():
    a = _d(id="a", event_at="2026-01-01T00:00", recognized_at="2026-01-01T01:00", verified_at="2026-01-01T05:00")
    b = _d(id="b", event_at="2026-01-01T00:00", verified_at="2026-01-02T00:00")
    c = _d(id="c", event_at="2026-01-01T00:00", recognized_at="2026-01-01T02:00")  # in progress
    s = summarize([a, b, c])
    assert s["components_sample_sizes"]["recognition_lag"] == 2
    assert s["components_sample_sizes"]["verification_delay"] == 0
    t = s["throughput"]
    assert t["verified_decisions"] == 2 and t["observation_window_days"] == 0.79 and t["short_window"]
    assert s["throughput_per_week"] == 2


def _log(tmp_path, rows):
    p = tmp_path / "log.json"
    p.write_text(json.dumps({"decisions": rows}))
    return str(p)


def test_authority_cli_validates_and_rejects_duplicates(tmp_path, capsys):
    assert main(["authority", _log(tmp_path, [{"id": "a", "decided_by": "x"}, {"id": "a", "decided_by": "x"}])]) == 2
    assert "duplicate id" in capsys.readouterr().err


def test_current_level_ordering_uses_utc_and_flags_mixed(tmp_path):
    from declat.cli import current_levels
    from declat.io import load_validated
    # 10:00+02:00 is 08:00 UTC, earlier than 09:30Z: the L2 row is the latest
    rows = [{"id": "1", "decided_by": "x", "actor_level": "L3", "event_at": "2026-01-01T10:00+02:00"},
            {"id": "2", "decided_by": "x", "actor_level": "L2", "event_at": "2026-01-01T09:30Z"},
            {"id": "3", "decided_by": "y", "actor_level": "L1", "event_at": "2026-01-01T09:00"},
            {"id": "4", "decided_by": "y", "actor_level": "L2", "event_at": "2026-01-01T10:00Z"}]
    lv = current_levels(load_validated(_log(tmp_path, rows)))
    assert lv == {"x": "L2", "y": None}
