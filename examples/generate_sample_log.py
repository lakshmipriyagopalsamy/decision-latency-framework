"""Generate a SYNTHETIC decision log for demos and tests.

The data is random and fictional. It is shaped so that the analysis shows
typical findings (queue-dominated approvals, a few loop-heavy decisions,
some missed escalations), and it is not evidence of anything.

    python examples/generate_sample_log.py > examples/sample-decisions.json
"""
import json
import random
import sys
from datetime import datetime, timedelta

random.seed(int(sys.argv[1]) if len(sys.argv) > 1 else 7)

TYPES = {
    "service_implementation": ("T0", "T1", "T1", "T2"),
    "shared_infrastructure": ("T1", "T2", "T2", "T3"),
    "data_schema": ("T2", "T3"),
    "security_policy": ("T1", "T2", "T3"),
    "release": ("T1", "T2"),
    "incident_mitigation": ("T1", "T2"),
}
TEAMS = ["payments", "search", "platform", "identity", "growth"]
PEOPLE = {
    "ana": "L1", "ben": "L2", "chen": "L2", "dee": "L3", "eli": "L1", "fay": "L3", "gus": "L0", "hal": "L2",
}
TOPICS = {
    "service_implementation": ["cache layer for product lookups", "retry policy for payment client", "pagination for order history", "replace date library"],
    "shared_infrastructure": ["gateway timeout change", "upgrade service mesh", "new region for queue cluster", "shared redis eviction policy"],
    "data_schema": ["drop deprecated customer column", "add index to orders table", "split addresses table", "partition events table"],
    "security_policy": ["rotate signing keys", "service identity for CI agent", "tighten session timeout", "new secrets store"],
    "release": ["freeze exception for promo bug", "move release train to daily", "canary policy for mobile api"],
    "incident_mitigation": ["roll back checkout deploy", "disable recommendations flag", "fail over search cluster"],
}
QUEUE = {"T0": (0, 0.2), "T1": (1, 8), "T2": (8, 72), "T3": (24, 240)}
ACTIVE = {"T0": (0, 0.1), "T1": (0.2, 1.5), "T2": (0.5, 4), "T3": (1, 8)}
CAN = {"L0": -1, "L1": 0, "L2": 1, "L3": 2, "L4": 3}

start = datetime(2026, 6, 1, 9, 0)
rows = []
for i in range(160):
    dtype = random.choice(list(TYPES))
    tier = random.choice(TYPES[dtype])
    incident = dtype == "incident_mitigation"
    who = random.choice(list(PEOPLE))
    level = PEOPLE[who]
    t = start + timedelta(hours=random.uniform(0, 24 * 120))
    ev = t
    rec = ev + timedelta(hours=random.uniform(0.05, 0.5) if incident else random.expovariate(1 / 12))
    ana = rec + timedelta(hours=random.uniform(0.2, 2) if incident else random.uniform(1, 6 * (int(tier[1]) + 1)))
    approvals = []
    cur = ana
    needs_esc = CAN[level] < int(tier[1])
    escalated = needs_esc and random.random() < 0.8
    premature = (not needs_esc) and random.random() < 0.15
    loops = 0
    if tier != "T0":
        steps = 1 + (1 if tier in ("T2", "T3") else 0) + (1 if escalated or premature else 0)
        for s in range(steps):
            q = random.uniform(*QUEUE[tier]) * (0.1 if incident else 1)
            a = random.uniform(*ACTIVE[tier])
            outcome = "approved"
            if loops < 3 and random.random() < (0.35 if tier in ("T2", "T3") else 0.1):
                outcome = "changes_requested"
                loops += 1
            sub = cur
            st = sub + timedelta(hours=q)
            done = st + timedelta(hours=a)
            approvals.append({"approver": f"approver-{s}", "submitted_at": sub.isoformat(),
                              "started_at": st.isoformat(), "completed_at": done.isoformat(), "outcome": outcome})
            cur = done
            if outcome == "changes_requested":
                rework = done + timedelta(hours=random.uniform(2, 16))
                approvals.append({"approver": f"approver-{s}", "submitted_at": rework.isoformat(),
                                  "started_at": (rework + timedelta(hours=q / 2)).isoformat(),
                                  "completed_at": (rework + timedelta(hours=q / 2 + a)).isoformat(), "outcome": "approved"})
                cur = rework + timedelta(hours=q / 2 + a)
    appr = cur
    impl = appr + timedelta(hours=random.uniform(0.1, 1) if incident else random.uniform(0.5, 24))
    ver = impl + timedelta(hours=random.uniform(0.1, 1) if incident else random.uniform(0.5, 48))
    reworked = random.random() < (0.35 if (needs_esc and not escalated) else 0.08)
    topic = random.choice(TOPICS[dtype])
    rows.append({
        "id": f"D-{1000 + i}",
        "title": topic.capitalize(),
        "summary": f"{topic} for the {random.choice(TEAMS)} area",
        "decision_type": dtype,
        "team": random.choice(TEAMS),
        "tier": tier,
        "decided_by": who,
        "actor_level": level,
        "event_at": ev.isoformat(),
        "recognized_at": rec.isoformat(),
        "analysis_done_at": ana.isoformat(),
        "approved_at": appr.isoformat(),
        "implemented_at": impl.isoformat(),
        "verified_at": ver.isoformat(),
        "approvals": approvals,
        "escalations": 1 if (escalated or premature) else 0,
        "escalated": escalated or premature,
        "escalation_appropriate": (True if escalated else (False if premature else None)),
        "reworked": reworked,
        "rework_hours": round(random.uniform(4, 40), 1) if reworked else 0,
        "incident": incident,
        "tags": topic.split()[:2],
    })

json.dump({"synthetic": True, "note": "Randomly generated demo data. Not real.", "decisions": rows}, sys.stdout, indent=1)
