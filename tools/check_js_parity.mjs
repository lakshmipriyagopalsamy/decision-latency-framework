// Replays tests/golden_runs.json through web/engine.js; fails on any mismatch with Python.
//   node tools/check_js_parity.mjs
import { readFileSync } from "node:fs";
import vm from "node:vm";

const root = new URL("..", import.meta.url);
const ctx = { window: {} };
vm.createContext(ctx);
vm.runInContext(readFileSync(new URL("web/engine.js", root), "utf8"), ctx);
vm.runInContext(readFileSync(new URL("web/scenarios.js", root), "utf8"), ctx);
const { Declat, DECLAT_SCENARIOS, DECLAT_GOLDEN } = ctx.window;
const lib = Object.fromEntries(DECLAT_SCENARIOS.map((s) => [s.id, s]));

let bad = 0;
for (const g of DECLAT_GOLDEN) {
  const run = new Declat.Run(lib[g.scenario]);
  g.choices.forEach((c, i) => run.choose(c, g.rationales[i]));
  const rep = run.report();
  const scores = Object.fromEntries(Object.entries(rep.dimensions).map(([k, v]) => [k, v.score]));
  const same = rep.overall === g.overall && JSON.stringify(scores) === JSON.stringify(g.scores);
  if (!same) { bad++; console.log("MISMATCH", g.scenario, g.choices.join(""), { js: scores, py: g.scores, jsO: rep.overall, pyO: g.overall }); }
}
// classifier spot checks (same cases as tests/test_core.py)
const cases = [
  [{ reversibility: "instant", blast_radius: "self" }, "T0"],
  [{ reversibility: "easy", blast_radius: "service" }, "T1"],
  [{ reversibility: "costly", blast_radius: "multi_service" }, "T2"],
  [{ reversibility: "irreversible", data_sensitivity: "regulated" }, "T3"],
  [{ reversibility: "instant", blast_radius: "team", regulatory: true }, "T2"],
  [{ reversibility: "easy", blast_radius: "team", change_freeze: true }, "T2"],
  [{ reversibility: "costly", blast_radius: "team", safety_critical: true }, "T3"],
];
for (const [a, t] of cases) if (Declat.classify(a).tier !== t) { bad++; console.log("CLASSIFY MISMATCH", a, Declat.classify(a).tier, t); }
console.log(`${DECLAT_GOLDEN.length} golden runs + ${cases.length} classifier cases checked, ${bad} mismatches`);
process.exit(bad ? 1 : 0);
