/* Decision Latency Framework: browser engine.
 * A port of declat/criticality.py, authority.py (assess), simulation.py,
 * models.py + proxies.py (validation, summary, diagnosis) and router.py without
 * policy or rights files. tools/check_js_parity.mjs compares this file with
 * Python on every output in tests/golden_runs.json; policy-as-code, decision
 * rights and context briefs exist only in Python.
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

  const REQUIRED = ["reversibility", "blast_radius", "data_sensitivity"];
  const WORST = { reversibility: "irreversible", blast_radius: "customers", data_sensitivity: "regulated" };
  const SCALES = { reversibility: REVERSIBILITY, blast_radius: BLAST_RADIUS, data_sensitivity: DATA_SENSITIVITY, financial_exposure: FINANCIAL_EXPOSURE };
  const FLAGS = ["customer_facing", "regulatory", "safety_critical", "change_freeze", "tested_rollback"];
  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  // Strict boolean shared by every input path (mirrors declat.models.tri_bool):
  // true / false / null when empty; anything else is an error, never a guess.
  function triBool(v, name = "value") {
    if (v === undefined || v === null || v === "") return null;
    if (typeof v === "boolean") return v;
    if (typeof v === "number" && (v === 0 || v === 1)) return v === 1;
    const t = String(v).trim().toLowerCase();
    if (["1", "true", "yes", "y"].includes(t)) return true;
    if (["0", "false", "no", "n"].includes(t)) return false;
    throw new Error(`${name} must be true or false, got ${JSON.stringify(v)}`);
  }

  function classify(a) {
    if (!a || typeof a !== "object" || Array.isArray(a)) throw new Error("attributes must be a mapping");
    const why = [], missing = [], vals = {};
    for (const name of Object.keys(SCALES)) {
      const raw = a[name];
      if (raw === undefined || raw === null || raw === "") {
        if (REQUIRED.includes(name)) {
          missing.push(name); vals[name] = WORST[name];
          why.push(`${name} not provided: assumed worst case '${WORST[name]}'; confirm manually`);
        } else vals[name] = "none";
        continue;
      }
      const key = String(raw).trim();
      if (!has(SCALES[name], key)) throw new Error(`unknown ${name} '${raw}'; use one of ${Object.keys(SCALES[name]).join(", ")}`);
      vals[name] = key;
    }
    const fl = Object.fromEntries(FLAGS.map((f) => [f, triBool(a[f], f)]));
    const rev = vals.reversibility;
    let r = REVERSIBILITY[rev];
    if (fl.tested_rollback === false && r < 2 && rev !== "instant") { r += 1; why.push("Rollback never rehearsed: treated as one step less reversible"); }
    why.push(`Reversibility '${rev}' -> ${r}`);
    const f = {
      blast_radius: BLAST_RADIUS[vals.blast_radius],
      data_sensitivity: DATA_SENSITIVITY[vals.data_sensitivity],
      financial_exposure: FINANCIAL_EXPOSURE[vals.financial_exposure],
    };
    let c = Math.max(...Object.values(f));
    const top = Object.keys(f).find((k) => f[k] === c);
    why.push(`Consequence driven by ${top} -> ${c}`);
    if (fl.customer_facing && c < 3) { c += 1; why.push("Customer-facing: consequence +1"); }
    c = Math.min(c, 3);
    let tier = MATRIX[Math.min(r, 3)][c];
    if (fl.regulatory) { tier = floor(tier, "T2"); why.push("Regulatory scope: minimum T2"); }
    if (fl.safety_critical) { tier = floor(tier, r <= 1 ? "T2" : "T3"); why.push("Safety-critical: minimum T2 (T3 if not easily reversible)"); }
    if (fl.change_freeze) { const b = tier; tier = bump(tier); if (tier !== b) why.push("Inside a change freeze: one tier stricter"); }
    return { tier, r, c, rationale: why, manual_review: missing.length > 0, missing, profile: TIER_PROFILES[tier] };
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
  const rung = (level, ladder) => {
    const r = ladder.find((x) => x.level === level);
    if (!r) throw new Error(`unknown authority level '${level}'`);
    return r;
  };
  const canDecide = (level, tier, ladder = LADDER) => {
    if (!TIERS.includes(tier)) throw new Error(`unknown tier '${tier}'`);
    const m = rung(level, ladder).max;
    return m !== null && TIERS.indexOf(tier) <= TIERS.indexOf(m);
  };
  // Python-compatible number formatting: round() / f"{x:.nf}" round the exact binary
  // value, half-to-even on exact ties. A tie at n decimals is exactly when x*2^(n+1)
  // is an odd integer; otherwise toFixed already rounds the exact value correctly.
  function rn(x, n) {
    if (x == null) return null;
    const m = x * 2 ** (n + 1), p = 10 ** n;
    if (Number.isInteger(m) && m % 2 !== 0) { const f = Math.floor(x * p); return (f % 2 === 0 ? f : f + 1) / p; }
    return Number(x.toFixed(n));
  }
  const fmtF = (x, n) => rn(x, n).toFixed(n);
  const pct = (x) => rn(x * 100, 0) + "%";                         // f"{x:.0%}"
  const pyNum = (x) => (Number.isInteger(x) ? x.toFixed(1) : String(x)); // str() of a Python float
  const pyG = (x) => String(Number(x.toPrecision(6)));             // f"{x:g}" for small values
  function assess(rec, current, ladder = LADDER) {
    const idx = ladder.indexOf(rung(current, ladder));
    const rw = rec.decisions ? rec.reworked / rec.decisions : 0;
    const calls = rec.escalations_needed + rec.premature_escalations;
    const acc = calls === 0 ? null : rec.escalated_correctly / calls;  // null = insufficient evidence
    if (idx > 0 && (rec.missed_escalations >= 2 || (rec.decisions >= 5 && rw > 0.5)))
      return { actor: rec.actor, current, recommended: ladder[idx - 1].level, action: "demote", reasons: ["Repeated missed escalations or high rework: narrow autonomy and add review temporarily"], gaps_to_next: [] };
    const c = ladder[idx].promote;
    if (!c) return { actor: rec.actor, current, recommended: current, action: "hold", reasons: ["Top of ladder"], gaps_to_next: [] };
    const gaps = [];
    if (rec.decisions < c.min_decisions) gaps.push(`needs ${pyG(rn(c.min_decisions - rec.decisions, 3))} more recorded decisions`);
    const label = rec.rework_basis === "expected" ? "expected rework risk" : "rework rate";
    if (rw > c.max_rework_rate) gaps.push(`${label} ${pct(rw)} > ${pct(c.max_rework_rate)}`);
    if (acc !== null && acc < c.min_escalation_accuracy) gaps.push(`escalation accuracy ${pct(acc)} < ${pct(c.min_escalation_accuracy)}`);
    if (rec.missed_escalations > c.max_missed_escalations) gaps.push(`${rec.floats ? pyNum(rec.missed_escalations) : rec.missed_escalations} missed escalation(s); allowed ${c.max_missed_escalations}`);
    const notes = acc === null ? ["Escalation accuracy: insufficient evidence (no escalation calls yet)"] : [];
    if (!gaps.length) { const n = ladder[idx + 1]; return { actor: rec.actor, current, recommended: n.level, action: "promote", reasons: [`Meets all criteria for ${n.level} (${n.name}): autonomous up to ${n.max}`, ...notes], gaps_to_next: [] }; }
    return { actor: rec.actor, current, recommended: current, action: "hold", reasons: notes, gaps_to_next: gaps };
  }

  /* Recommendation only (mirrors declat.router.route with no policy file or rights
   * registry loaded): the browser has no policy-as-code or decision-rights input. */
  const ROUTES = {
    blocked: "Blocked by policy. Change the proposal or request an exception.",
    escalate: "Escalate to the accountable approver named in decision rights.",
    auto_approve: "Automated approval: conforming, low-criticality change.",
    decide: "Actor decides now and records a one-line rationale.",
    decide_after_consult: "Actor decides after a time-boxed consult with the listed parties.",
    owner_approval: "Send to the accountable owner with a decision brief.",
  };
  function route(request, actorLevel = "L2", ladder = LADDER) {
    rung(actorLevel, ladder);
    const cls = classify(request.attributes || {}), tier = cls.tier;
    const autonomous = canDecide(actorLevel, tier, ladder);
    let r, step;
    if (cls.manual_review) { r = "owner_approval"; step = `Classification incomplete (missing: ${cls.missing.join(", ")}): the owner must confirm the tier`; }
    else if (autonomous) { r = tier === "T2" ? "decide_after_consult" : "decide"; step = `Actor level ${actorLevel} may decide ${tier} autonomously`; }
    else { r = "owner_approval"; step = `Actor level ${actorLevel} may not decide ${tier} alone`; }
    return { route: r, route_description: ROUTES[r], actor_level: actorLevel, actor_may_decide_alone: autonomous,
      route_allows_actor_to_decide: ["auto_approve", "decide", "decide_after_consult"].includes(r), tier, manual_review: cls.manual_review, reasoning: [step] };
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
  const r3 = (x) => rn(x, 3);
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
      const cap = TIER_PROFILES[this.s.tier || "T2"].loops;  // as configured: T0 allows none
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
        dimensions: dims, overall, overall_level: proficiency(overall),
        assessed_dimensions: Object.keys(sc).filter((k) => sc[k] != null),
        not_assessed: Object.keys(sc).filter((k) => sc[k] == null),
        overall_basis: "unweighted mean of the assessed dimensions only",
        debrief: this.s.debrief || "",
        trail: this.trail, note: "Evidence to inform an assessor. A person makes the final judgment.",
      };
    }
  }

  // Simulated rework is an estimate (sum of rework risk), never observed rework.
  const KEYS = ["decisions", "expected_rework", "escalations_needed", "escalated_correctly", "premature_escalations", "missed_escalations", "formal_authority_violations"];
  function runRecord(rep) {
    const r = Object.fromEntries(KEYS.map((k) => [k, 0]));
    const effs = rep.trail.map((t) => t.effects);
    r.decisions = effs.length; r.expected_rework = rep.proxies.expected_rework;
    for (const e of effs) {
      if (["appropriate", "late", "missed"].includes(e.escalation)) r.escalations_needed++;
      if (e.escalation === "appropriate") r.escalated_correctly++;
      if (e.escalation === "late") r.escalated_correctly += 0.5;
      if (e.escalation === "premature") r.premature_escalations++;
      if (e.escalation === "missed" || e.authority === "above") r.missed_escalations++;
      if (e.authority === "above") r.formal_authority_violations++;
    }
    return r;
  }
  function updateProfile(profile, rep) {
    const p = { learner: profile.learner || rep.learner, level: profile.level || "L0", runs: (profile.runs || []).slice() };
    p.runs.push({ scenario: rep.scenario, overall: rep.overall, record: runRecord(rep) });
    const win = p.runs.slice(-5);
    // profiles saved before 1.0.1 stored expected rework as "reworked"
    const val = (x, k) => { const rr = x.record || {}; return k === "expected_rework" ? (rr.expected_rework ?? rr.reworked ?? 0) : (rr[k] || 0); };
    p.record = Object.fromEntries(KEYS.map((k) => [k, r3(win.reduce((s, x) => s + val(x, k), 0))]));
    const a = assess({ ...p.record, actor: p.learner, reworked: p.record.expected_rework, rework_basis: "expected", floats: true }, p.level, SIM_LADDER);
    p.level = a.recommended; p.last_assessment = a;
    return p;
  }
  // Repair a profile read from browser storage: anything malformed starts over at L0.
  const isObj = (v) => !!v && typeof v === "object" && !Array.isArray(v);
  const strList = (v) => Array.isArray(v) && v.every((s) => typeof s === "string");
  function normalizeProfile(x) {
    const fresh = { learner: (isObj(x) && typeof x.learner === "string" && x.learner) || "", level: "L0", runs: [] };
    if (!isObj(x) || (x.learner !== undefined && typeof x.learner !== "string")) return fresh;
    if (!SIM_LADDER.some((r) => r.level === x.level) || !Array.isArray(x.runs)) return fresh;
    const runOk = (r) => isObj(r) && typeof r.scenario === "string" && (r.overall === null || typeof r.overall === "number")
      && isObj(r.record) && Object.values(r.record).every((v) => typeof v === "number" && Number.isFinite(v));
    if (!x.runs.every(runOk)) return fresh;
    const a = x.last_assessment;
    if (a !== undefined && !(isObj(a) && typeof a.action === "string" && strList(a.reasons) && strList(a.gaps_to_next))) return fresh;
    return x;
  }
  const unlocked = (s, level) => SIM_LADDER.findIndex((r) => r.level === level) >= SIM_LADDER.findIndex((r) => r.level === (s.unlock_level || "L0"));

  /* ---------------- proxies over a decision log ----------------
   * Mirrors declat.models + declat.proxies: same validation, the same three
   * populations (complete / in progress / excluded) and the same output keys. */
  const PHASES = ["recognition_lag", "analysis_time", "coordination_approval", "implementation_delay", "verification_delay"];
  const STAGES = ["event_at", "recognized_at", "analysis_done_at", "approved_at", "implemented_at", "verified_at"];
  const OUTCOMES = ["approved", "changes_requested", "rejected", "escalated"];
  const AWARE = /(Z|[+-]\d\d:?\d\d)$/i;
  // Timestamps keep their convention: aware (Z / +hh:mm) or naive. Naive values are
  // read as wall-clock times (no local timezone or DST is applied), like Python.
  function parseTs(v) {
    if (v === undefined || v === null || v === "") return null;
    let t = String(v).trim().replace(" ", "T");
    if (/^\d{4}-\d\d-\d\d$/.test(t)) t += "T00:00";
    const aware = AWARE.test(t);
    const ms = Date.parse(aware ? t : t + "Z");
    if (Number.isNaN(ms)) throw new Error(`invalid timestamp '${v}'`);
    return { ms, aware };
  }
  const span = (a, b) => {
    if (!a || !b || a.aware !== b.aware) return null;
    const h = (b.ms - a.ms) / 3.6e6;
    return h >= 0 ? h : null;
  };
  function parseApproval(x) {
    if (!x || typeof x !== "object" || Array.isArray(x)) throw new Error(`approval step must be an object`);
    const outcome = String(x.outcome ?? "approved");
    if (!OUTCOMES.includes(outcome)) throw new Error(`approval outcome '${outcome}' must be one of ${[...OUTCOMES].sort().join(", ")}`);
    const a = { approver: String(x.approver ?? "unknown"), submitted_at: parseTs(x.submitted_at), started_at: parseTs(x.started_at), completed_at: parseTs(x.completed_at), outcome };
    a.queue = span(a.submitted_at, a.started_at);
    a.active = span(a.started_at, a.completed_at);  // unknown without started_at; never assumed
    a.timed = a.queue != null && a.active != null;
    return a;
  }
  function approvalIssues(a) {
    const out = [], seq = [["submitted_at", a.submitted_at], ["started_at", a.started_at], ["completed_at", a.completed_at]].filter(([, t]) => t);
    for (let i = 1; i < seq.length; i++) {
      const [n1, t1] = seq[i - 1], [n2, t2] = seq[i];
      if (t1.aware !== t2.aware) out.push(`approval ${a.approver}: ${n1} and ${n2} mix timezone-aware and naive times`);
      else if (t2.ms < t1.ms) out.push(`approval ${a.approver}: ${n2} is before ${n1}`);
    }
    return out;
  }
  function parseDecision(d) {
    if (!d || typeof d !== "object") throw new Error("a decision must be an object");
    if (d.id === undefined || d.id === null || d.id === "") throw new Error("every decision needs an 'id'");
    const tier = d.tier || null;
    if (tier !== null && !TIERS.includes(tier)) throw new Error(`tier '${tier}' must be one of T0, T1, T2, T3`);
    const reworkH = typeof d.rework_hours === "boolean" ? NaN : Number(d.rework_hours || 0);
    if (!Number.isFinite(reworkH) || reworkH < 0) throw new Error(`rework_hours must be finite and non-negative, got ${JSON.stringify(d.rework_hours)}`);
    const escN = d.escalations === undefined || d.escalations === null || d.escalations === "" ? 0 : typeof d.escalations === "boolean" ? NaN : Number(d.escalations);
    if (!Number.isFinite(escN) || escN < 0 || !Number.isInteger(escN)) throw new Error(`escalations must be a non-negative whole number, got ${JSON.stringify(d.escalations)}`);
    let ap = d.approvals || [];
    if (typeof ap === "string") { try { ap = JSON.parse(ap); } catch (e) { throw new Error(`approvals is not valid JSON: ${e.message}`); } }
    if (!Array.isArray(ap)) throw new Error("approvals must be a list of steps");
    let tags = d.tags || [];
    if (typeof tags === "string") tags = tags.replace(/;/g, ",").split(",").map((t) => t.trim()).filter(Boolean);
    const x = { id: String(d.id), decision_type: String(d.decision_type || "general"), team: String(d.team || "unassigned"), tier, tags: tags.map(String),
      approvals: ap.map(parseApproval), escalations: escN,
      escalation_appropriate: triBool(d.escalation_appropriate, "escalation_appropriate"),
      escalation_needed: triBool(d.escalation_needed, "escalation_needed"),
      reworked: !!triBool(d.reworked, "reworked"), rework_hours: reworkH, incident: !!triBool(d.incident, "incident") };
    for (const s of STAGES) x[s] = parseTs(d[s]);
    x.start = x.event_at || x.recognized_at;
    x.complete = !!(x.event_at && x.verified_at);  // the clock starts at the event
    x.recognition_lag = span(x.event_at, x.recognized_at); x.analysis_time = span(x.recognized_at, x.analysis_done_at);
    x.coordination_approval = span(x.analysis_done_at, x.approved_at); x.implementation_delay = span(x.approved_at, x.implemented_at);
    x.verification_delay = span(x.implemented_at, x.verified_at);
    x.total = x.complete ? span(x.event_at, x.verified_at) : null;
    x.stage = ([...STAGES].reverse().find((s) => x[s]) || "none_at").slice(0, -3);
    x.elapsed = span(x.start, x.verified_at || x.implemented_at || x.approved_at || x.analysis_done_at || x.recognized_at);
    x.timingKnown = x.approvals.length > 0 && x.approvals.every((a) => a.timed);
    x.queue = x.timingKnown ? x.approvals.reduce((s, a) => s + a.queue, 0) : null;
    x.active = x.timingKnown ? x.approvals.reduce((s, a) => s + a.active, 0) : null;
    x.loops = x.approvals.length ? 1 + x.approvals.filter((a) => a.outcome === "changes_requested").length : 0;
    // data-quality issues
    const iss = [], stamps = STAGES.filter((s) => x[s]).map((s) => [s, x[s]]);
    const every = stamps.map(([, t]) => t).concat(x.approvals.flatMap((a) => [a.submitted_at, a.started_at, a.completed_at].filter(Boolean)));
    if (new Set(every.map((t) => t.aware)).size > 1) iss.push("mixes timezone-aware and naive timestamps");
    else {
      for (let i = 1; i < stamps.length; i++) if (stamps[i][1].ms < stamps[i - 1][1].ms) iss.push(`${stamps[i][0]} is before ${stamps[i - 1][0]}`);
      for (const a of x.approvals) iss.push(...approvalIssues(a));
    }
    x.issues = iss;
    return x;
  }
  // Validate a whole log the way declat.io.load_decisions does: errors name the record.
  function loadDecisions(rows) {
    if (!Array.isArray(rows)) throw new Error("expected a list of decisions or an object with a 'decisions' list");
    if (rows.length && rows.every((r) => r && Array.isArray(r.issues) && "complete" in r)) return rows;  // already loaded
    const seen = new Map();
    return rows.map((r, i) => {
      let d;
      try { d = parseDecision(r); } catch (e) { throw new Error(`record ${i + 1} (id ${JSON.stringify(r && r.id)}): ${e.message}`); }
      if (seen.has(d.id)) throw new Error(`record ${i + 1}: duplicate id '${d.id}' (first seen in record ${seen.get(d.id)})`);
      seen.set(d.id, i + 1);
      return d;
    });
  }
  function pctl(v, p) {
    const a = v.filter((x) => x != null).sort((x, y) => x - y);
    if (!a.length) return null;
    const k = (a.length - 1) * p, lo = Math.floor(k), hi = Math.min(lo + 1, a.length - 1);
    return a[lo] + (a[hi] - a[lo]) * (k - lo);
  }
  const r2 = (x) => rn(x, 2);
  const sum = (a) => a.reduce((s, v) => s + v, 0);
  function summarize(input) {
    const ds = loadDecisions(input), n = ds.length;
    if (!n) return { decisions: 0 };
    const excluded = ds.filter((d) => d.issues.length), valid = ds.filter((d) => !d.issues.length);
    const complete = valid.filter((d) => d.complete), open = valid.filter((d) => !d.complete);
    const totals = complete.map((d) => d.total);
    const obs = Object.fromEntries(PHASES.map((p) => [p, valid.map((d) => d[p]).filter((v) => v != null)]));
    const comp = Object.fromEntries(PHASES.map((p) => [p, pctl(obs[p], 0.5)]));
    // shares: mean of per-decision proportions (primary) and summed-time (alongside)
    const cohort = complete.filter((d) => d.total && PHASES.every((p) => d[p] != null));
    const ct = sum(cohort.map((d) => d.total)), C = cohort.length;
    const share = Object.fromEntries(PHASES.map((p) => [p, C ? r3(mean(cohort.map((d) => d[p] / d.total))) : null]));
    const shareTw = Object.fromEntries(PHASES.map((p) => [p, C ? r3(sum(cohort.map((d) => d[p])) / ct) : null]));
    const dominant = C ? PHASES.reduce((a, b) => ((share[b] || 0) > (share[a] || 0) ? b : a)) : null;
    const wa = valid.filter((d) => d.approvals.length), timed = wa.filter((d) => d.timingKnown);
    const q = timed.map((d) => d.queue), a = timed.map((d) => d.active);
    const qShare = sum(q) + sum(a) ? sum(q) / (sum(q) + sum(a)) : null;
    const loops = wa.map((d) => d.loops);
    const over = wa.filter((d) => TIER_PROFILES[d.tier] && d.loops > TIER_PROFILES[d.tier].loops);
    const judged = valid.filter((d) => d.escalations && d.escalation_appropriate !== null);
    const bad = judged.filter((d) => d.escalation_appropriate === false);
    const needed = (d) => (d.escalation_needed !== null ? d.escalation_needed : d.escalation_appropriate);
    const quiet = valid.filter((d) => !d.escalations && needed(d) !== null), missed = quiet.filter((d) => needed(d));
    const reworked = valid.filter((d) => d.reworked);
    const tiered = valid.filter((d) => TIER_PROFILES[d.tier]), target = (d) => TIER_PROFILES[d.tier].target;
    const slaDone = tiered.filter((d) => d.complete), slaOpen = tiered.filter((d) => !d.complete && (d.elapsed || 0) > target(d));
    const slaEval = slaDone.length + slaOpen.length, breaches = slaDone.filter((d) => d.total > target(d)).length + slaOpen.length;
    const inc = valid.filter((d) => d.incident), incDone = inc.filter((d) => d.complete);
    const incCohort = incDone.filter((d) => d.coordination_approval != null && d.total);
    const vt = complete.map((d) => d.verified_at), comparable = new Set(vt.map((t) => t.aware)).size <= 1;
    const times = comparable ? vt.map((t) => t.ms).sort((x, y) => x - y) : [];
    const windowWeeks = times.length > 1 ? (times[times.length - 1] - times[0]) / (7 * 24 * 3.6e6) : 0;
    const weeks = Math.max(1, windowWeeks);
    const stages = {};
    for (const d of open) stages[d.stage] = (stages[d.stage] || 0) + 1;
    return {
      decisions: n,
      complete: complete.length,
      excluded_invalid: { count: excluded.length, examples: excluded.slice(0, 10).map((d) => ({ id: d.id, issues: d.issues })) },
      in_progress: { count: open.length, by_stage_reached: Object.fromEntries(Object.keys(stages).sort().map((k) => [k, stages[k]])),
        median_elapsed_hours_so_far: r2(pctl(open.map((d) => d.elapsed), 0.5)),
        note: "Censored: not yet verified, so not part of decision latency percentiles" },
      throughput_per_week: comparable ? r2(times.length / weeks) : null,
      throughput: { verified_decisions: complete.length, observation_window_days: comparable ? r2(windowWeeks * 7) : null,
        basis: "verified decisions / max(1 week, first-to-last verification window)", short_window: comparable && windowWeeks < 1 },
      decision_latency_hours: { basis: `${complete.length} complete decisions`, median: r2(pctl(totals, 0.5)), p75: r2(pctl(totals, 0.75)), p90: r2(pctl(totals, 0.9)) },
      components_median_hours: Object.fromEntries(PHASES.map((p) => [p, r2(comp[p])])),
      components_sample_sizes: Object.fromEntries(PHASES.map((p) => [p, obs[p].length])),
      attribution_cohort: cohort.length,
      components_share: share,
      components_share_time_weighted: shareTw,
      share_basis: "components_share: mean of per-decision proportions; time_weighted: summed component time / summed latency",
      dominant_component: dominant,
      approval_queue_time: {
        median_queue_hours: r2(pctl(q, 0.5)), p90_queue_hours: r2(pctl(q, 0.9)), median_active_review_hours: r2(pctl(a, 0.5)),
        queue_share_of_approval_time: rn(qShare, 3),
        basis: "time-weighted over decisions whose approval steps all have submitted, started and completed times",
        decisions_with_timing: timed.length, decisions_with_unknown_timing: wa.length - timed.length,
        mean_handoffs: wa.length ? r2(mean(wa.map((d) => d.approvals.length))) : null,
      },
      review_loop_count: { mean: loops.length ? r2(mean(loops)) : null, max: loops.length ? Math.max(...loops) : null,
        share_over_tier_cap: wa.length ? r3(over.length / wa.length) : null },
      escalation_frequency: { per_decision: valid.length ? r3(sum(valid.map((d) => d.escalations)) / valid.length) : null,
        basis: "per_decision counts escalation events; share_inappropriate is over escalated decisions a person judged; share_missed is over non-escalated decisions a person judged. Kept separate on purpose",
        judged: judged.length, share_inappropriate: judged.length ? r3(bad.length / judged.length) : null,
        judged_not_escalated: quiet.length, share_missed: quiet.length ? r3(missed.length / quiet.length) : null },
      rework_churn: { rate: valid.length ? r3(reworked.length / valid.length) : null, hours: r2(sum(reworked.map((d) => d.rework_hours))) },
      tier_sla: { evaluated: slaEval, breach_rate: slaEval ? r3(breaches / slaEval) : null },
      incident_decisions: { count: inc.length, complete: incDone.length, median_latency_hours: r2(pctl(incDone.map((d) => d.total), 0.5)),
        median_diagnosis_hours: r2(pctl(inc.map((d) => d.analysis_time).filter((v) => v != null), 0.5)),
        median_coordination_hours: r2(pctl(inc.map((d) => d.coordination_approval).filter((v) => v != null), 0.5)),
        coordination_share: incCohort.length ? r3(mean(incCohort.map((d) => d.coordination_approval / d.total))) : null },
    };
  }
  const PATTERN_FOR = {
    recognition_lag: "Improve detection: alerts, ownership of signals, and a clear trigger for 'a decision is needed'",
    analysis_time: "Context synthesis: pre-assembled briefs, prior decisions and dependency maps",
    coordination_approval: "Decision rights + policy-as-code: fewer hand-offs, automated approval of conforming changes",
    implementation_delay: "Delivery automation: deploy pipelines and pre-approved change templates",
    verification_delay: "Automated verification: canaries, health checks and post-deploy tests",
  };
  const THRESHOLDS = { queue_share: 0.6, loops_mean: 2.0, escalation_per_decision: 0.3, inappropriate_escalation: 0.25, missed_escalation: 0.1, rework_rate: 0.15, sla_breach: 0.3, incident_coord_share: 0.4 };
  function diagnose(s, thresholds = {}) {
    const t = { ...THRESHOLDS, ...thresholds }, out = [];
    if (!s.decisions) return out;
    const dom = s.dominant_component;
    if (dom) {
      const sh = s.components_share[dom];
      out.push({ signal: sh ? `Largest latency component: ${dom.replace(/_/g, " ")} (${pct(sh)} of a typical decision's time, ${s.attribution_cohort} fully observed decisions)` : `Largest component: ${dom}`,
        pattern: PATTERN_FOR[dom], severity: sh && sh > 0.5 ? "high" : "medium" });
    }
    const aq = s.approval_queue_time.queue_share_of_approval_time;
    if (aq != null && aq > t.queue_share) out.push({ signal: `${pct(aq)} of approval time is waiting in queues, not reviewing`, pattern: "Policy-as-code for conforming changes; set default deciders so requests do not wait for availability", severity: "high" });
    const rl = s.review_loop_count.mean;
    if (rl != null && rl > t.loops_mean) out.push({ signal: `Mean review loops ${pyNum(rl)} (decisions are going round, not forward)`, pattern: "Context synthesis (decision briefs up front) and a loop cap per tier with a decide-by date", severity: "medium" });
    const ef = s.escalation_frequency;
    if (ef.per_decision != null && ef.per_decision > t.escalation_per_decision) out.push({ signal: `${fmtF(ef.per_decision, 2)} escalations per decision`, pattern: "Decision rights: authority sits too high for the risk; push routine calls down", severity: "medium" });
    if (ef.share_inappropriate != null && ef.share_inappropriate > t.inappropriate_escalation) out.push({ signal: `${pct(ef.share_inappropriate)} of escalations judged unnecessary or late`, pattern: "Progressive authority: calibrate who can decide what from track record", severity: "medium" });
    if (ef.share_missed != null && ef.share_missed > t.missed_escalation) out.push({ signal: `${pct(ef.share_missed)} of non-escalated decisions were judged to need escalation`, pattern: "Progressive authority and decision rights: make escalation triggers explicit for novel or uncertain calls", severity: "high" });
    const rc = s.rework_churn.rate;
    if (rc != null && rc > t.rework_rate) out.push({ signal: `Rework churn ${pct(rc)}`, pattern: "Criticality mismatch: decisions are moving faster than their consequence allows; re-tier or improve context", severity: "high" });
    const sb = s.tier_sla.breach_rate;
    if (sb != null && sb > t.sla_breach) out.push({ signal: `${pct(sb)} of classified decisions exceeded their tier's target latency`, pattern: "Review depth exceeds criticality: apply tier routing and automate T0", severity: "medium" });
    const ic = s.incident_decisions.coordination_share;
    if (ic != null && ic > t.incident_coord_share) out.push({ signal: `Incidents: ${pct(ic)} of a typical incident decision's time is coordination, not diagnosis`, pattern: "Pre-delegated incident authority (incident commander may roll back without approval)", severity: "high" });
    const ex = s.excluded_invalid.count;
    if (ex) out.push({ signal: `${ex} decision(s) excluded: timestamps run backwards or mix timezone styles`, pattern: "Fix the source data (see excluded_invalid.examples) before relying on these figures", severity: "medium" });
    return out;
  }
  function bucket(rows, by = "decision_type") {
    const ds = loadDecisions(rows), g = {};
    for (const d of ds) {
      const keys = by === "tag" ? (d.tags.length ? d.tags : ["(untagged)"]) : [String(d[by] || "(none)")];
      for (const k of keys) (g[k] = g[k] || []).push(d);
    }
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
    // strip a byte-order mark from spreadsheet exports
    const cols = head.map((h, i) => (i === 0 ? h.replace(/^\uFEFF/, "") : h).trim());
    return body.filter((r) => r.length > 1).map((r) => Object.fromEntries(cols.map((h, i) => [h, r[i]])));
  }

  root.Declat = { TIERS, TIER_PROFILES, LADDER, SIM_LADDER, DIMENSIONS, PHASES, THRESHOLDS, classify, triBool, pct, canDecide, assess, route,
    Run, scoreRationale, updateProfile, normalizeProfile, unlocked, proficiency, loadDecisions, summarize, diagnose, bucket, parseCSV };
})(typeof window !== "undefined" ? window : globalThis);
