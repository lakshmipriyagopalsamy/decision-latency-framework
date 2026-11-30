/* Decision Latency Framework: browser engine.
 * A faithful port of declat/criticality.py, authority.py, simulation.py and
 * proxies.py (summary + diagnosis). Scoring must match Python exactly:
 * tools/check_js_parity.mjs replays tests/golden_runs.json against this file.
 */
(function (root) {
  "use strict";
  const TIERS = ["T0", "T1", "T2", "T3"];
  const REVERSIBILITY = { instant: 0, easy: 1, costly: 2, irreversible: 3 };
  const BLAST_RADIUS = { self: 0, team: 1, service: 1, multi_service: 2, organization: 3, customers: 3 };
  const DATA_SENSITIVITY = { none: 0, internal: 1, confidential: 2, regulated: 3 };
  const FINANCIAL_EXPOSURE = { none: 0, low: 1, medium: 2, high: 3 };
  const MATRIX = [["T0", "T0", "T1", "T2"], ["T0", "T1", "T1", "T2"], ["T1", "T1", "T2", "T3"], ["T1", "T2", "T3", "T3"]];
  const TIER_PROFILES = {
    T0: { name: "Automate", who: "Automated policy checks; the author ships if checks pass", target: 0.25, loops: 0,
      guidance: "Reversible and low consequence. Do not add human approval; rely on policy checks and monitoring." },
    T1: { name: "Owner decides", who: "The accountable owner decides alone and records a one-line rationale", target: 4, loops: 1,
      guidance: "Decide now, notify asynchronously, and keep the rollback path ready." },
    T2: { name: "Consult and decide", who: "Owner decides after one consult/review from an affected party", target: 24, loops: 2,
      guidance: "Bring a written brief, time-box the review, and decide at the deadline even without consensus." },
    T3: { name: "Deliberate", who: "A named accountable approver or review board, with a recorded decision", target: 72, loops: 3,
      guidance: "Irreversible or high consequence. Invest in analysis, but cap loops and escalate on a schedule, not on frustration." },
  };
  const bump = (t) => TIERS[Math.min(3, TIERS.indexOf(t) + 1)];
  const floor = (t, m) => (TIERS.indexOf(t) >= TIERS.indexOf(m) ? t : m);

  function classify(a) {
    const why = [];
    const rev = a.reversibility || "easy";
    let r = REVERSIBILITY[rev];
    if (r === undefined) throw new Error("unknown reversibility " + rev);
    if (a.tested_rollback === false && r < 2 && rev !== "instant") { r += 1; why.push("Rollback never rehearsed: treated as one step less reversible"); }
    why.push(`Reversibility '${rev}' -> ${r}`);
    const f = {
      blast_radius: BLAST_RADIUS[a.blast_radius || "team"] ?? 1,
      data_sensitivity: DATA_SENSITIVITY[a.data_sensitivity || "none"] ?? 0,
      financial_exposure: FINANCIAL_EXPOSURE[a.financial_exposure || "none"] ?? 0,
    };
    let c = Math.max(...Object.values(f));
    const top = Object.keys(f).find((k) => f[k] === c);
    why.push(`Consequence driven by ${top} -> ${c}`);
    if (a.customer_facing && c < 3) { c += 1; why.push("Customer-facing: consequence +1"); }
    c = Math.min(c, 3);
    let tier = MATRIX[Math.min(r, 3)][c];
    if (a.regulatory) { tier = floor(tier, "T2"); why.push("Regulatory scope: minimum T2"); }
    if (a.safety_critical) { tier = floor(tier, r <= 1 ? "T2" : "T3"); why.push("Safety-critical: minimum T2 (T3 if not easily reversible)"); }
    if (a.change_freeze) { const b = tier; tier = bump(tier); if (tier !== b) why.push("Inside a change freeze: one tier stricter"); }
    return { tier, r, c, rationale: why, profile: TIER_PROFILES[tier] };
  }

  /* ---------------- progressive authority ---------------- */
  const LADDER = [
    { level: "L0", name: "Supervised", max: null, desc: "Every decision is confirmed with a mentor.", promote: { min_decisions: 5, max_rework_rate: 0.4, min_escalation_accuracy: 0.5, max_missed_escalations: 1 } },
    { level: "L1", name: "Guided", max: "T0", desc: "Ships policy-compliant, reversible changes alone.", promote: { min_decisions: 15, max_rework_rate: 0.25, min_escalation_accuracy: 0.7, max_missed_escalations: 1 } },
    { level: "L2", name: "Trusted", max: "T1", desc: "Owns reversible decisions in their area.", promote: { min_decisions: 30, max_rework_rate: 0.15, min_escalation_accuracy: 0.8, max_missed_escalations: 0 } },
    { level: "L3", name: "Owner", max: "T2", desc: "Decides consult-level calls; reviews others' T2.", promote: { min_decisions: 60, max_rework_rate: 0.1, min_escalation_accuracy: 0.9, max_missed_escalations: 0 } },
    { level: "L4", name: "Steward", max: "T3", desc: "Can be the named approver for irreversible decisions.", promote: null },
  ];
  const SIM_LADDER = LADDER.map((r, i) => ({ ...r, promote: r.promote ? { ...r.promote, min_decisions: [3, 6, 9, 11][i] } : null }));
  const canDecide = (level, tier, ladder = LADDER) => {
    const m = ladder.find((r) => r.level === level).max;
    return m !== null && TIERS.indexOf(tier) <= TIERS.indexOf(m);
  };
  const pct = (x) => Math.round(x * 100) + "%";
  function assess(rec, current, ladder = LADDER) {
    const idx = ladder.findIndex((r) => r.level === current);
    const rw = rec.decisions ? rec.reworked / rec.decisions : 0;
    const calls = rec.escalations_needed + rec.premature_escalations;
    const acc = calls === 0 ? 1 : rec.escalated_correctly / calls;
    if (idx > 0 && (rec.missed_escalations >= 2 || (rec.decisions >= 5 && rw > 0.5)))
      return { current, recommended: ladder[idx - 1].level, action: "demote", reasons: ["Repeated missed escalations or high rework: narrow autonomy and add review temporarily"], gaps_to_next: [] };
    const c = ladder[idx].promote;
    if (!c) return { current, recommended: current, action: "hold", reasons: ["Top of ladder"], gaps_to_next: [] };
    const gaps = [];
    if (rec.decisions < c.min_decisions) gaps.push(`needs ${+(c.min_decisions - rec.decisions).toFixed(3)} more recorded decisions`);
    if (rw > c.max_rework_rate) gaps.push(`rework rate ${pct(rw)} > ${pct(c.max_rework_rate)}`);
    if (acc < c.min_escalation_accuracy) gaps.push(`escalation accuracy ${pct(acc)} < ${pct(c.min_escalation_accuracy)}`);
    if (rec.missed_escalations > c.max_missed_escalations) gaps.push(`${rec.missed_escalations} missed escalation(s); allowed ${c.max_missed_escalations}`);
    if (!gaps.length) { const n = ladder[idx + 1]; return { current, recommended: n.level, action: "promote", reasons: [`Meets all criteria for ${n.level} (${n.name})`], gaps_to_next: [] }; }
    return { current, recommended: current, action: "hold", reasons: [], gaps_to_next: gaps };
  }

  /* ---------------- simulation scoring ---------------- */
  const DIMENSIONS = {
    clarity: "Recognises ambiguity and clarifies before building",
    criticality: "Reads reversibility and consequence correctly",
    authority: "Acts at the right level: escalates when needed, not before",
    drive: "Drives to a decision within time and loop limits",
    outcome: "Choices that will not need to be reworked",
    reasoning: "Writes down why (scored heuristically; needs human review)",
  };
  const ESC = { appropriate: 1, not_needed: 1, late: 0.5, premature: 0.4, missed: 0 };
  const AUTH = { within: 1, below: 0.6, above: 0 };
  const CRIT = { correct: 1, over: 0.5, under: 0 };
  const CONCEPTS = {
    reversibility: /\b(roll ?back|revert|reversib|undo|feature flag|flag|kill switch|backout|back out)/,
    consequence: /\b(risk|impact|customer|user|data|blast|outage|safety|patient|compliance|regulat|cost|revenue)/,
    ownership: /\b(i will|i'll|i decide|owner|accountab|my call|approve|escalat|decid)/,
    evidence: /\b(because|since|evidence|data shows|metric|test|log|measur|benchmark|history|precedent)/,
    verification: /\b(monitor|verify|check|alert|watch|canary|dashboard|follow up|follow-up|confirm)/,
  };
  // Python's round(x, 3): correctly rounded on the exact binary value, half-to-even on
  // exact ties. toFixed also rounds the exact value; exact ties at 3 decimals only occur
  // when x*16 is an odd integer (x = m/16), where toFixed rounds up instead of to even.
  const r3 = (x) => {
    const m = x * 16;
    if (Number.isInteger(m) && m % 2 !== 0) { const f = Math.floor(x * 1000); return (f % 2 === 0 ? f : f + 1) / 1000; }
    return Number(x.toFixed(3));
  };
  const mean = (a) => a.reduce((s, v) => s + v, 0) / a.length;
  const proficiency = (s) => (s == null ? null : s >= 0.8 ? "Day-one ready" : s >= 0.5 ? "Developing" : "Emerging");

  function scoreRationale(text) {
    const t = (text || "").toLowerCase();
    const hits = Object.keys(CONCEPTS).filter((k) => CONCEPTS[k].test(t));
    const words = t.split(/\s+/).filter(Boolean).length;
    return { score: words < 4 ? 0 : r3(Math.min(1, hits.length / 3)), concepts: hits, words };
  }

  class Run {
    constructor(scenario, learner = "learner") {
      this.s = scenario; this.learner = learner; this.current = scenario.start;
      this.hours = 0; this.loops = 0; this.trail = [];
    }
    get done() { return this.current == null; }
    step() { return this.done ? null : this.s.steps.find((x) => x.id === this.current); }
    choose(id, rationale = "") {
      const st = this.step();
      const ch = st.choices.find((c) => c.id === id);
      if (!ch) throw new Error("no choice " + id);
      const e = ch.effects || {};
      this.hours += Number(e.hours || 0);
      this.loops += Number(e.review_loops || 0);
      const entry = { step: st.id, choice: ch.id, label: ch.label, effects: e, rationale,
        rationale_required: !!st.ask_rationale, feedback: ch.feedback || "", hours_after: this.hours };
      this.trail.push(entry);
      this.current = ch.next || null;
      return entry;
    }
    scores() {
      const effs = this.trail.map((t) => t.effects), o = {};
      const clar = effs.filter((e) => "clarified" in e).map((e) => (e.clarified ? 1 : 0));
      o.clarity = clar.length ? mean(clar) : null;
      const crit = effs.filter((e) => "criticality_read" in e).map((e) => CRIT[e.criticality_read]);
      o.criticality = crit.length ? mean(crit) : null;
      const auth = effs.filter((e) => "escalation" in e).map((e) => ESC[e.escalation])
        .concat(effs.filter((e) => "authority" in e).map((e) => AUTH[e.authority]));
      o.authority = auth.length ? mean(auth) : null;
      const budget = Number(this.s.time_budget_hours || 0);
      const cap = Math.max(1, TIER_PROFILES[this.s.tier || "T2"].loops);
      const ts = this.hours <= budget || this.hours === 0 ? 1 : budget / this.hours;
      const ls = this.loops <= cap ? 1 : Math.max(0, 1 - (this.loops - cap) / 3);
      o.drive = (ts + ls) / 2;
      const risk = effs.filter((e) => "rework_risk" in e).map((e) => Number(e.rework_risk));
      o.outcome = risk.length ? 1 - mean(risk) : null;
      const rats = this.trail.filter((t) => t.rationale_required).map((t) => scoreRationale(t.rationale).score);
      o.reasoning = rats.length ? mean(rats) : null;
      for (const k in o) o[k] = o[k] == null ? null : r3(o[k]);
      return o;
    }
    report() {
      const sc = this.scores();
      const present = Object.values(sc).filter((v) => v != null);
      const overall = present.length ? r3(mean(present)) : null;
      const effs = this.trail.map((t) => t.effects);
      const dims = {};
      for (const k in sc) dims[k] = { score: sc[k], level: proficiency(sc[k]), what_it_measures: DIMENSIONS[k], ...(k === "reasoning" && sc[k] != null ? { needs_human_review: true } : {}) };
      return {
        scenario: this.s.id, title: this.s.title, learner: this.learner, finished: this.done,
        proxies: {
          decision_latency_hours: Math.round(this.hours * 100) / 100, time_budget_hours: this.s.time_budget_hours,
          review_loops: this.loops,
          escalations: effs.filter((e) => ["appropriate", "premature", "late"].includes(e.escalation)).length,
          missed_escalations: effs.filter((e) => e.escalation === "missed").length,
          expected_rework: r3(effs.reduce((s, e) => s + Number(e.rework_risk || 0), 0)),
        },
        dimensions: dims, overall, overall_level: proficiency(overall), debrief: this.s.debrief || "",
        trail: this.trail, note: "Evidence to inform an assessor. A person makes the final judgment.",
      };
    }
  }

  const KEYS = ["decisions", "reworked", "escalations_needed", "escalated_correctly", "premature_escalations", "missed_escalations"];
  function runRecord(rep) {
    const r = Object.fromEntries(KEYS.map((k) => [k, 0]));
    const effs = rep.trail.map((t) => t.effects);
    r.decisions = effs.length; r.reworked = rep.proxies.expected_rework;
    for (const e of effs) {
      if (["appropriate", "late", "missed"].includes(e.escalation)) r.escalations_needed++;
      if (e.escalation === "appropriate") r.escalated_correctly++;
      if (e.escalation === "late") r.escalated_correctly += 0.5;
      if (e.escalation === "premature") r.premature_escalations++;
      if (e.escalation === "missed" || e.authority === "above") r.missed_escalations++;
    }
    return r;
  }
  function updateProfile(profile, rep) {
    const p = { learner: profile.learner || rep.learner, level: profile.level || "L0", runs: (profile.runs || []).slice() };
    p.runs.push({ scenario: rep.scenario, overall: rep.overall, record: runRecord(rep) });
    const win = p.runs.slice(-5);
    p.record = Object.fromEntries(KEYS.map((k) => [k, r3(win.reduce((s, x) => s + (x.record[k] || 0), 0))]));
    const a = assess(p.record, p.level, SIM_LADDER);
    p.level = a.recommended; p.last_assessment = a;
    return p;
  }
  const unlocked = (s, level) => SIM_LADDER.findIndex((r) => r.level === level) >= SIM_LADDER.findIndex((r) => r.level === (s.unlock_level || "L0"));

  /* ---------------- proxies over a decision log ---------------- */
  const PHASES = ["recognition_lag", "analysis_time", "coordination_approval", "implementation_delay", "verification_delay"];
  const H = (a, b) => (a && b ? Math.max(0, (new Date(b) - new Date(a)) / 3.6e6) : null);
  function pctl(v, p) {
    const a = v.filter((x) => x != null).sort((x, y) => x - y);
    if (!a.length) return null;
    const k = (a.length - 1) * p, lo = Math.floor(k), hi = Math.min(lo + 1, a.length - 1);
    return a[lo] + (a[hi] - a[lo]) * (k - lo);
  }
  const truthy = (v) => (typeof v === "string" ? ["1", "true", "yes", "y"].includes(v.trim().toLowerCase()) : !!v);
  function enrich(d) {
    const ap = (typeof d.approvals === "string" && d.approvals ? JSON.parse(d.approvals) : d.approvals) || [];
    const q = ap.reduce((s, x) => s + (x.started_at ? H(x.submitted_at, x.started_at) : 0), 0);
    const act = ap.reduce((s, x) => s + (H(x.started_at || x.submitted_at, x.completed_at) || 0), 0);
    const end = d.verified_at || d.implemented_at || d.approved_at, start = d.event_at || d.recognized_at;
    return {
      raw: d, tier: d.tier, type: d.decision_type || "general", team: d.team || "unassigned", incident: truthy(d.incident),
      recognition_lag: H(d.event_at, d.recognized_at), analysis_time: H(d.recognized_at, d.analysis_done_at),
      coordination_approval: H(d.analysis_done_at, d.approved_at), implementation_delay: H(d.approved_at, d.implemented_at),
      verification_delay: H(d.implemented_at, d.verified_at), total: H(start, end),
      hasAp: ap.length > 0, queue: q, active: act, handoffs: ap.length,
      loops: ap.length ? 1 + ap.filter((x) => x.outcome === "changes_requested").length : 0,
      esc: Number(d.escalations || 0), escOk: d.escalation_appropriate === "" ? null : d.escalation_appropriate,
      reworked: truthy(d.reworked), reworkH: Number(d.rework_hours || 0),
    };
  }
  function summarize(rows) {
    const ds = rows.map(enrich), n = ds.length;
    if (!n) return { decisions: 0 };
    const med = Object.fromEntries(PHASES.map((p) => [p, pctl(ds.map((d) => d[p]), 0.5)]));
    const sum = PHASES.reduce((s, p) => s + (med[p] || 0), 0);
    const share = Object.fromEntries(PHASES.map((p) => [p, sum ? (med[p] || 0) / sum : null]));
    const wa = ds.filter((d) => d.hasAp);
    const qs = wa.reduce((s, d) => s + d.queue, 0), as = wa.reduce((s, d) => s + d.active, 0);
    const over = wa.filter((d) => TIER_PROFILES[d.tier] && d.loops > Math.max(1, TIER_PROFILES[d.tier].loops));
    const judged = ds.filter((d) => d.esc && d.escOk != null && d.escOk !== undefined);
    const bad = judged.filter((d) => d.escOk === false || d.escOk === "false");
    const sla = ds.filter((d) => TIER_PROFILES[d.tier] && d.total != null);
    const inc = ds.filter((d) => d.incident);
    return {
      decisions: n,
      latency: { median: pctl(ds.map((d) => d.total), 0.5), p75: pctl(ds.map((d) => d.total), 0.75), p90: pctl(ds.map((d) => d.total), 0.9) },
      components: med, share, dominant: sum ? PHASES.reduce((a, b) => ((med[b] || 0) > (med[a] || 0) ? b : a)) : null,
      queue: { median: pctl(wa.map((d) => d.queue), 0.5), active: pctl(wa.map((d) => d.active), 0.5), share: qs + as ? qs / (qs + as) : null,
        handoffs: wa.length ? mean(wa.map((d) => d.handoffs)) : null },
      loops: { mean: wa.length ? mean(wa.map((d) => d.loops)) : null, max: wa.length ? Math.max(...wa.map((d) => d.loops)) : null, overCap: wa.length ? over.length / wa.length : null },
      escalation: { perDecision: ds.reduce((s, d) => s + d.esc, 0) / n, inappropriate: judged.length ? bad.length / judged.length : null },
      rework: { rate: ds.filter((d) => d.reworked).length / n, hours: ds.reduce((s, d) => s + (d.reworked ? d.reworkH : 0), 0) },
      sla: { evaluated: sla.length, breach: sla.length ? sla.filter((d) => d.total > TIER_PROFILES[d.tier].target).length / sla.length : null },
      incidents: { count: inc.length, median: pctl(inc.map((d) => d.total), 0.5), diagnosis: pctl(inc.map((d) => d.analysis_time), 0.5), coordination: pctl(inc.map((d) => d.coordination_approval), 0.5) },
    };
  }
  const PATTERN_FOR = {
    recognition_lag: "Improve detection: alerts, ownership of signals, and a clear trigger for 'a decision is needed'",
    analysis_time: "Context synthesis: pre-assembled briefs, prior decisions and dependency maps",
    coordination_approval: "Decision rights + policy-as-code: fewer hand-offs, automated approval of conforming changes",
    implementation_delay: "Delivery automation: deploy pipelines and pre-approved change templates",
    verification_delay: "Automated verification: canaries, health checks and post-deploy tests",
  };
  function diagnose(s) {
    const out = [];
    if (!s.decisions) return out;
    if (s.dominant) out.push({ severity: s.share[s.dominant] > 0.5 ? "high" : "medium", signal: `Largest latency component: ${s.dominant.replace(/_/g, " ")} (${pct(s.share[s.dominant])} of median path)`, pattern: PATTERN_FOR[s.dominant] });
    if (s.queue.share != null && s.queue.share > 0.6) out.push({ severity: "high", signal: `${pct(s.queue.share)} of approval time is waiting in queues, not reviewing`, pattern: "Policy-as-code for conforming changes; set default deciders so requests do not wait for availability" });
    if (s.loops.mean != null && s.loops.mean > 2) out.push({ severity: "medium", signal: `Mean review loops ${s.loops.mean.toFixed(2)}`, pattern: "Context synthesis (decision briefs up front) and a loop cap per tier with a decide-by date" });
    if (s.escalation.perDecision > 0.3) out.push({ severity: "medium", signal: `${s.escalation.perDecision.toFixed(2)} escalations per decision`, pattern: "Decision rights: authority sits too high for the risk; push routine calls down" });
    if (s.escalation.inappropriate != null && s.escalation.inappropriate > 0.25) out.push({ severity: "medium", signal: `${pct(s.escalation.inappropriate)} of escalations judged unnecessary or late`, pattern: "Progressive authority: calibrate who can decide what from track record" });
    if (s.rework.rate > 0.15) out.push({ severity: "high", signal: `Rework churn ${pct(s.rework.rate)}`, pattern: "Criticality mismatch: decisions move faster than their consequence allows; re-tier or improve context" });
    if (s.sla.breach != null && s.sla.breach > 0.3) out.push({ severity: "medium", signal: `${pct(s.sla.breach)} of classified decisions exceeded their tier's target latency`, pattern: "Review depth exceeds criticality: apply tier routing and automate T0" });
    if (s.incidents.count && s.incidents.median && (s.incidents.coordination || 0) / s.incidents.median > 0.4) out.push({ severity: "high", signal: `Incidents: ${s.incidents.coordination.toFixed(1)} h of ${s.incidents.median.toFixed(1)} h median is coordination, not diagnosis`, pattern: "Pre-delegated incident authority (incident commander may roll back without approval)" });
    return out;
  }
  function bucket(rows, key) {
    const g = {};
    for (const r of rows) { const k = String(r[key] || "(none)"); (g[k] = g[k] || []).push(r); }
    return Object.keys(g).sort().map((k) => ({ key: k, s: summarize(g[k]) }));
  }
  function parseCSV(text) {
    const rows = [], re = /("([^"]|"")*"|[^,\r\n]*)(,|\r?\n|$)/g;
    let row = [], m;
    while ((m = re.exec(text)) && m[0] !== "") {
      let v = m[1]; if (v.startsWith('"')) v = v.slice(1, -1).replace(/""/g, '"');
      row.push(v);
      if (m[3] !== ",") { rows.push(row); row = []; }
    }
    const [head, ...body] = rows;
    return body.filter((r) => r.length > 1).map((r) => Object.fromEntries(head.map((h, i) => [h.trim(), r[i]])));
  }

  root.Declat = { TIERS, TIER_PROFILES, LADDER, SIM_LADDER, DIMENSIONS, PHASES, classify, canDecide, assess,
    Run, scoreRationale, updateProfile, unlocked, proficiency, summarize, diagnose, bucket, parseCSV };
})(typeof window !== "undefined" ? window : globalThis);
