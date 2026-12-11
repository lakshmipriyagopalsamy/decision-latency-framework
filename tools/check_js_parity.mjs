// Compares web/engine.js with the Python implementation on everything the browser does.
//   node tools/check_js_parity.mjs
// Expected values come from tools/make_golden.py (tests/golden_runs.json and
// tests/parity_fixtures.json). Policy-as-code, decision rights and context briefs
// are Python-only and are not part of the browser engine.
import { readFileSync } from "node:fs";
import vm from "node:vm";

const root = new URL("..", import.meta.url);
const ctx = { window: {} };
vm.createContext(ctx);
vm.runInContext(readFileSync(new URL("web/engine.js", root), "utf8"), ctx);
vm.runInContext(readFileSync(new URL("web/scenarios.js", root), "utf8"), ctx);
const { Declat: D, DECLAT_SCENARIOS, DECLAT_GOLDEN } = ctx.window;
const F = JSON.parse(readFileSync(new URL("tests/parity_fixtures.json", root), "utf8"));
const lib = Object.fromEntries(DECLAT_SCENARIOS.map((s) => [s.id, s]));
// Objects built inside the vm have their own prototypes; round-trip through JSON
// so comparisons see plain data.
const plain = (x) => JSON.parse(JSON.stringify(x));

function diff(js, py, path = "") {
  if (py === null || typeof py !== "object") return js === py ? null : `${path}: js=${JSON.stringify(js)} py=${JSON.stringify(py)}`;
  if (js === null || typeof js !== "object" || Array.isArray(js) !== Array.isArray(py)) return `${path}: js=${JSON.stringify(js)} py=<${typeof py}>`;
  const keys = new Set([...Object.keys(py), ...Object.keys(js)]);
  for (const k of keys) { const d = diff(js[k], py[k], `${path}.${k}`); if (d) return d; }
  return null;
}
const counts = {};
let bad = 0;
function check(area, js, py, label = "") {
  counts[area] = (counts[area] || 0) + 1;
  const d = diff(plain(js), py);
  if (d) { bad++; if (bad <= 25) console.log(`MISMATCH [${area}] ${label} ${d}`); }
}
const throws = (fn) => { try { fn(); return false; } catch { return true; } };

// 1. simulation scores
for (const g of DECLAT_GOLDEN) {
  const run = new D.Run(lib[g.scenario]);
  g.choices.forEach((c, i) => run.choose(c, g.rationales[i]));
  const rep = run.report();
  check("simulation runs", { overall: rep.overall, scores: Object.fromEntries(Object.entries(rep.dimensions).map(([k, v]) => [k, v.score])) },
    { overall: g.overall, scores: g.scores }, `${g.scenario} ${g.choices.join("")}`);
}

// 2. learner profile progression (record, level and assessment text after every run)
let p = { learner: "parity", level: "L0" };
DECLAT_GOLDEN.forEach((g, i) => {
  const run = new D.Run(lib[g.scenario]);
  g.choices.forEach((c, j) => run.choose(c, g.rationales[j]));
  p = D.updateProfile(p, run.report());
  const a = p.last_assessment;
  check("profile steps", { level: p.level, record: p.record, assessment: { actor: a.actor, current: a.current, recommended: a.recommended, action: a.action, reasons: a.reasons, gaps_to_next: a.gaps_to_next } },
    F.profile[i], `step ${i + 1}`);
});

// 3. classifier: full grid, special cases, invalid input
const G = F.classify_grid, dims = G.dimensions;
let i = 0;
for (const r of dims.reversibility) for (const b of dims.blast_radius) for (const d of dims.data_sensitivity) for (const f of dims.financial_exposure)
  for (let bits = 0; bits < 32; bits++) {
    const a = { reversibility: r, blast_radius: b, data_sensitivity: d, financial_exposure: f };
    // itertools.product order: the first flag is the most significant bit
    G.flags.forEach((fl, k) => { if (bits & (1 << (4 - k))) a[fl] = true; });
    if (bits & 1) a.tested_rollback = false;
    check("classifier grid", D.classify(a).tier[1], G.tiers[i++], JSON.stringify(a));
  }
for (const c of F.classify_special) {
  if (c.error) { check("classifier special", throws(() => D.classify(c.attrs)), true, JSON.stringify(c.attrs)); continue; }
  const j = D.classify(c.attrs);
  check("classifier special", { tier: j.tier, manual_review: j.manual_review, missing: j.missing, rationale: j.rationale },
    { tier: c.tier, manual_review: c.manual_review, missing: c.missing, rationale: c.rationale }, JSON.stringify(c.attrs));
}
for (const t of F.tri_bool) check("boolean parsing", t.error ? throws(() => D.triBool(t.v)) : D.triBool(t.v), t.error ? true : t.out, JSON.stringify(t.v));

// 4. routes (no policy or rights files)
for (const r of F.routes) {
  const j = D.route(r.request, r.level);
  check("routes", { route: j.route, actor_may_decide_alone: j.actor_may_decide_alone, route_allows_actor_to_decide: j.route_allows_actor_to_decide, reasoning: j.reasoning },
    { route: r.route, actor_may_decide_alone: r.actor_may_decide_alone, route_allows_actor_to_decide: r.route_allows_actor_to_decide, reasoning: r.reasoning },
    `${r.level} ${JSON.stringify(r.request.attributes)}`);
}

// 5. decision-log measurement: sample log and edge cases
const sample = JSON.parse(readFileSync(new URL("web/sample-decisions.json", root), "utf8")).decisions;
for (const [name, rows, fx] of [["sample log", sample, F.sample_log], ["edge-case log", F.edge_log.rows, F.edge_log]]) {
  const s = D.summarize(rows);
  check(name, s, fx.summary, "summary");
  check(name, D.diagnose(s), fx.diagnose, "diagnose");
  for (const by of Object.keys(fx.buckets))
    check(name, Object.fromEntries(D.bucket(rows, by).map(({ key, s: x }) => [key, x])), fx.buckets[by], `bucket by ${by}`);
}
for (const row of F.invalid_rows) check("invalid rows", throws(() => D.loadDecisions([row])), true, JSON.stringify(row));
check("invalid rows", throws(() => D.loadDecisions([{ id: "a" }, { id: "a" }])), true, "duplicate id");

// 7. browser-only: stored learner profiles are repaired, never trusted
const good = D.updateProfile({ learner: "p", level: "L0" }, (() => { const r = new D.Run(lib[DECLAT_GOLDEN[0].scenario]); DECLAT_GOLDEN[0].choices.forEach((c) => r.choose(c)); return r.report(); })());
check("profile repair", D.normalizeProfile(plain(good)) === null ? "reset" : D.normalizeProfile(plain(good)).level, good.level, "valid profile kept");
for (const badP of [null, 7, "x", { level: "L9", runs: [] }, { level: "L1", runs: "x" }, { level: "L1", runs: [null] },
  { level: "L1", runs: [{ scenario: "s", overall: 1, record: { decisions: "3" } }] },
  { level: "L1", runs: [], last_assessment: { action: "hold", reasons: [], gaps_to_next: null } },
  { level: "L1", runs: [], last_assessment: "x" }, { learner: 5, level: "L1", runs: [] }])
  check("profile repair", (() => { const n = D.normalizeProfile(badP); return n.level === "L0" && n.runs.length === 0; })(), true, JSON.stringify(badP));

// 6. CSV import (byte-order mark, quoting, JSON approvals, CSV booleans)
check("csv import", D.summarize(D.parseCSV(F.csv.text)), F.csv.summary);

for (const [k, n] of Object.entries(counts)) console.log(`${String(n).padStart(6)}  ${k}`);
console.log(`${Object.values(counts).reduce((a, b) => a + b, 0)} comparisons, ${bad} mismatches`);
process.exit(bad ? 1 : 0);
