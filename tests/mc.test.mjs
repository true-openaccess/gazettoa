// A Monte Carlo simulation on the page (web/assets/mc.js, TOA 16.3, 16.4): samples.csv read, its
// statistics computed, and two records compared sample by sample or by statistics.
// Run from gaze/: node --test tests/mc.test.mjs (test_builder.py runs it when node is on PATH).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parseSamples, statsOf, compare, byStatistics, runText, inOrder } from "../web/assets/mc.js";

const CSV = "sample,d,t\n1,0.0,1.0e-10\n2,1.0,1.2e-10\n3,,\n4,1.0,1.1e-10\n";
const DEFS = { "d": { tolerance: { abs: 0.25 } }, "t": { tolerance: { abs: 1e-12 } } };

test("samples.csv: the metrics of its first line, a value left empty when the sample gave none", () => {
  const p = parseSamples(CSV);
  assert.equal(p.ok, true);
  assert.deepEqual(p.metrics, ["d", "t"]);
  assert.deepEqual(p.rows.map(r => r.k), [1, 2, 3, 4]);
  assert.deepEqual(p.rows[2].vals, [null, null]);
  assert.equal(p.bad, 0);
  assert.equal(parseSamples("n,a\n1,2\n").ok, false);
  assert.equal(parseSamples("sample,a\n1,x\n2,3\n").bad, 1);
  assert.equal(p.lf, true);
  assert.equal(parseSamples("sample,a\n1,2").lf, false);
});

test("samples.csv keeps the numbers of TOA 16.3: [1-9][0-9]* for a sample, rule 9 of 3.2.3 for a value", () => {
  const bad = ["01,1.0", "1.0,1.0", "+1,1.0", "1,1e-9", "1,1.e-9", "1,.inf", "1,nan", "1, 1.0", "1,\"1.0\"", "1,1.0e9"];
  for (const line of bad) assert.equal(parseSamples(`sample,a\n${line}\n`).bad, 1, line);
  const good = parseSamples("sample,a\n1,1.0e-9\n2,-3\n3,0.5\n4,7.25E+3\n");
  assert.equal(good.bad, 0);
  assert.deepEqual(good.rows.map(r => r.vals[0]), [1.0e-9, -3, 0.5, 7250]);
});

test("one line per sample, from first to last in order, and nothing else", () => {
  const p = parseSamples("sample,a\n3,1.0\n4,2.0\n5,\n");
  assert.equal(inOrder(p, 3, 5), true);
  assert.equal(inOrder(p, 1, 5), false);
  assert.equal(inOrder(parseSamples("sample,a\n4,1.0\n3,2.0\n"), 3, 4), false);
});

test("the statistics of a column in the one way of TOA 16.3: n and failed, sigma with n - 1", () => {
  const s = statsOf([1, 2, null, 3]);
  assert.deepEqual([s.n, s.failed, s.mean, s.min, s.max], [3, 1, 2, 1, 3]);
  assert.equal(s.sigma, 1);
  assert.equal(statsOf([5]).sigma, null);
  assert.equal(statsOf([null]).mean, null);
  // added in the order of the samples: (0.1 + 0.2) + 0.3, not 0.1 + (0.2 + 0.3)
  assert.equal(statsOf([0.1, 0.2, 0.3]).mean, (0.1 + 0.2 + 0.3) / 3);
  assert.notEqual(statsOf([0.1, 0.2, 0.3]).mean, (0.1 + (0.2 + 0.3)) / 3);
  // a step that overflows: the statistics cannot be computed
  assert.equal(statsOf([1.7e308, 1.7e308]).overflow, true);
});

const run = (over = {}) => ({ name: "evd_a", first: 1, last: 4, points: 4, mode: "batch", sampling: "lds", simulator: "spectre 21.1", stats: {}, ...over });

test("two records of the same inputs, sample by sample over the samples both hold (TOA 16.4)", () => {
  const a = parseSamples(CSV);
  const b = parseSamples("sample,d,t\n1,0.0,1.005e-10\n2,1.0,1.2e-10\n");
  const r = compare(run(), run({ name: "evd_b", last: 2, mode: "each" }), a, b, DEFS);
  assert.equal(r.mode, "samples");
  assert.equal(r.compared, 2);
  assert.equal(r.verdict, "agree");
  // a value out of tolerance, or given by one record only, disagrees
  const c = parseSamples("sample,d,t\n1,1.0,1.0e-10\n2,1.0,\n");
  const d = compare(run(), run({ name: "evd_c", last: 2 }), a, c, DEFS);
  assert.equal(d.verdict, "disagree");
  assert.deepEqual(d.diffs.map(x => [x.k, x.m]), [[1, "d"], [2, "t"]]);
});

test("sample-by-sample tolerance has no fixed slack and matches TOA 14.2", () => {
  const defs = {
    v: { tolerance: { abs: 0.0002 } },
    r: { tolerance: { rel: 0.5 } },
    z: { tolerance: { abs: 0 } },
  };
  const a = parseSamples("sample,v,r,z\n1,0.0017,1.0,0.0\n2,0.0,1.0,1.0\n");
  // slightly below and exact boundary agree
  const ok = parseSamples("sample,v,r,z\n1,0.0018999999999,2.0,0.0\n2,0.0002,1.9999999999995,1.0\n");
  assert.equal(compare(run(), run({ name: "evd_ok" }), a, ok, defs).verdict, "agree");
  // report 5a value: 0.0017 vs 0.0019000000005 with abs=0.0002 disagrees
  const over = parseSamples("sample,v,r,z\n1,0.0019000000005,2.0,0.0\n");
  const rOver = compare(run(), run({ name: "evd_over" }), a, over, defs);
  assert.equal(rOver.verdict, "disagree");
  assert.deepEqual(rOver.diffs.map(x => [x.k, x.m]), [[1, "v"]]);
  // zero tolerance rejects subnormal difference (previously masked by +1e-300)
  const sub = parseSamples("sample,v,r,z\n1,0.0017,1.0,5.0e-324\n");
  const rSub = compare(run(), run({ name: "evd_sub" }), a, sub, defs);
  assert.equal(rSub.verdict, "disagree");
  assert.deepEqual(rSub.diffs.map(x => [x.k, x.m]), [[1, "z"]]);
});

test("no sample in common, or no value compared, is insufficient evidence", () => {
  const a = parseSamples(CSV);
  const far = parseSamples("sample,d,t\n7,0.0,1.0e-10\n");
  assert.deepEqual([compare(run(), run({ name: "evd_b" }), a, far, DEFS).verdict, compare(run(), run({ name: "evd_b" }), a, far, DEFS).compared], ["insufficient", 0]);
  const empty = parseSamples("sample,d,t\n3,,\n");
  assert.equal(compare(run(), run({ name: "evd_c" }), a, empty, DEFS).verdict, "insufficient");
  assert.equal(compare(run(), run({ name: "evd_d" }), a, null, DEFS).verdict, "unread");
});

test("records of other inputs are compared by statistics, with no conclusion", () => {
  const a = parseSamples(CSV);
  const b = parseSamples("sample,d,t\n1,1.0,2.0e-10\n2,1.0,2.0e-10\n");
  const rows = byStatistics(a, b);
  const d = rows.find(x => x.m === "d");
  assert.deepEqual([d.a.n, d.b.n, d.fa, d.fb], [3, 2, 0.25, 0]);
  assert.ok(Math.abs(d.dmean - (1 - 2 / 3)) < 1e-12);       // the other's minus this one's
  assert.equal(d.dsigma, 0 - d.a.sigma);
  assert.equal("ok" in d || "verdict" in d, false);
  assert.equal(byStatistics(a, null), null);
});

// the vectors of the standard (toa/spec/0.2/vectors/samples.json, 16.3), when the source of toa is beside
const vectors = (() => {
  try { return JSON.parse(readFileSync(new URL("../../toa/spec/0.2/vectors/samples.json", import.meta.url), "utf8")).vectors; } catch (e) { return null; }
})();

test("the sample vectors of the standard", t => {
  if (!vectors) { t.skip("toa/spec/0.2/vectors/samples.json is not beside gaze/"); return; }
  for (const v of vectors) {
    const p = parseSamples(v.text);
    const keeps = p.ok && !p.bad && p.lf && inOrder(p, v.first, v.last) && p.metrics.join(",") === v.metrics.join(",");
    const stats = Object.fromEntries(p.metrics.map((m, i) => [m, statsOf(p.rows.map(r => r.vals[i]))]));
    const overflow = Object.values(stats).some(s => s.overflow);
    if (v.valid) {
      assert.ok(keeps && !overflow, v.id);
      for (const [m, want] of Object.entries(v.statistics)) {
        // the two zeros are equal (16.3): compared with ===, not Object.is
        for (const k of ["n", "failed", "mean", "sigma", "min", "max"]) assert.ok(stats[m][k] === (want[k] ?? null), `${v.id} ${m} ${k}: ${stats[m][k]}`);
      }
    } else if (v.broken === "overflow") {
      assert.ok(keeps && overflow, v.id);
    } else {
      assert.ok(!keeps, v.id);
    }
  }
});

test("which samples a record ran, in words", () => {
  assert.equal(runText({ first: 11, last: 20, points: 20, mode: "each" }), "samples 11 to 20 of 20, each in a simulation of its own");
  assert.equal(runText({ first: 1, points: 200, mode: "batch" }), "samples 1 to 200 of 200, all in one simulation");
});
