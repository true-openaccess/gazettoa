// Page rendering regressions (web/assets/pages.js): tri-state dependencies_changed on newer
// versions (including absent/removed objects with confirmed removal records), and 5a/5b group views.
// Run from gaze/: node --test tests/pages.test.mjs (test_builder.py runs it when node is on PATH).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { S } from "../web/assets/core.js";
import { pageObject } from "../web/assets/pages.js";

const ZH = JSON.parse(readFileSync(new URL("../i18n/zh/web.json", import.meta.url), "utf8"));

async function withObjFetch(map, fn) {
  const orig = globalThis.fetch;
  globalThis.fetch = async url => {
    const key = String(url).split("?")[0];
    if (!(key in map)) return { ok: false, status: 404, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => map[key] };
  };
  try {
    return await fn();
  } finally {
    globalThis.fetch = orig;
  }
}

function tplView(name, succ, depChanged, { present = true, removals = [] } = {}) {
  return {
    name,
    prefix: "tpl",
    display: present ? "plan.g1" : "old-plan.g1",
    present,
    valid: present,
    problems: [],
    locations: present ? [{ library: "official", path: name, seen: "2026-11-20T09:00:00Z" }] : [],
    files: [],
    raw_sources: [],
    tests: [],
    configs: [],
    rows: [],
    removals,
    changes: [],
    dependencies: [],
    file_dependencies: [],
    references_toa: [],
    file_references: [],
    other_columns: {},
    depended_by: [],
    referenced_by: [],
    base: [],
    history: { listed: [] },
    base_by: [succ],
    newer: [{ name: succ, libraries: ["official"], together: present ? ["official"] : [], dependencies_changed: depChanged }],
    names: {
      [name]: [present ? "plan.g1" : "old-plan.g1", "tpl", present ? 1 : 0],
      [succ]: ["new-plan.g2", "tpl", 1],
    },
  };
}

test("newer versions render tri-state dependencies_changed in English and Chinese (3b)", async () => {
  const succ = "tpl_" + "e".repeat(40);
  const oTrue = "tpl_" + "1".repeat(40);
  const oFalse = "tpl_" + "2".repeat(40);
  const oNull = "tpl_" + "3".repeat(40);
  const oTrueZh = "tpl_" + "4".repeat(40);
  const oNullZh = "tpl_" + "5".repeat(40);
  const oFalseZh = "tpl_" + "6".repeat(40);
  const fixtures = {
    [`data/obj/11/${oTrue}.json`]: tplView(oTrue, succ, true),
    [`data/obj/22/${oFalse}.json`]: tplView(oFalse, succ, false),
    [`data/obj/33/${oNull}.json`]: tplView(oNull, succ, null),
    [`data/obj/44/${oTrueZh}.json`]: tplView(oTrueZh, succ, true),
    [`data/obj/55/${oNullZh}.json`]: tplView(oNullZh, succ, null),
    [`data/obj/66/${oFalseZh}.json`]: tplView(oFalseZh, succ, false),
  };

  await withObjFetch(fixtures, async () => {
    S.lang = "en";
    S.catalog = {};

    const rTrue = await pageObject(oTrue);
    assert.match(rTrue.html, new RegExp(`#/${succ}`));
    assert.match(rTrue.html, /other dependencies/);
    assert.doesNotMatch(rTrue.html, /cannot tell if dependencies changed/);

    const rFalse = await pageObject(oFalse);
    assert.match(rFalse.html, new RegExp(`#/${succ}`));
    assert.doesNotMatch(rFalse.html, /other dependencies/);
    assert.doesNotMatch(rFalse.html, /cannot tell if dependencies changed/);

    const rNull = await pageObject(oNull);
    assert.match(rNull.html, new RegExp(`#/${succ}`));
    assert.match(rNull.html, /latest/);
    assert.match(rNull.html, /cannot tell if dependencies changed/);
    assert.doesNotMatch(rNull.html, /other dependencies/);

    S.lang = "zh";
    S.catalog = ZH;
    try {
      const zhTrue = await pageObject(oTrueZh);
      assert.match(zhTrue.html, /依赖不同/);
      assert.doesNotMatch(zhTrue.html, /无法判断依赖是否变化/);

      const zhFalse = await pageObject(oFalseZh);
      assert.doesNotMatch(zhFalse.html, /依赖不同/);
      assert.doesNotMatch(zhFalse.html, /无法判断依赖是否变化/);

      const zhNull = await pageObject(oNullZh);
      assert.match(zhNull.html, new RegExp(`#/${succ}`));
      assert.match(zhNull.html, /无法判断依赖是否变化/);
      assert.doesNotMatch(zhNull.html, /依赖不同/);
    } finally {
      S.lang = "en";
      S.catalog = {};
    }
  });
});

test("removed object with confirmed removal record displays newer successor and unknown dependencies (3b)", async () => {
  const succ = "ckt_e623954d265336f9c50a12616dd0351bc0b5aaf1";
  const removed = "ckt_9a3840bea7b49001fd86ff6475708ccb51d07d49";
  const unconf = "ckt_" + "7".repeat(40);
  const v = {
    ...tplView(removed, succ, null, {
      present: false,
      removals: [{ library: "mine", path: `ckt/${removed}.removed.json`, seen: "2026-11-21T09:00:00Z", valid: true, confirmed: true, reason: "replaced" }],
    }),
    prefix: "ckt",
    newer: [{ name: succ, libraries: ["mine"], together: [], dependencies_changed: null }],
    names: { [removed]: ["old-ckt.g1", "ckt", 0], [succ]: ["new-ckt.g2", "ckt", 1] },
  };
  const vUnconf = {
    ...tplView(unconf, succ, null, {
      present: false,
      removals: [{ library: "mine", path: `ckt/${unconf}.removed.json`, seen: "2026-11-21T09:00:00Z", valid: true, confirmed: false, reason: "replaced" }],
    }),
    prefix: "ckt",
    base_by: [],
    newer: [],
    names: { [unconf]: ["unconf-ckt.g1", "ckt", 0] },
  };
  await withObjFetch({ [`data/obj/9a/${removed}.json`]: v, [`data/obj/77/${unconf}.json`]: vUnconf }, async () => {
    S.lang = "en";
    S.catalog = {};
    const page = await pageObject(removed);
    assert.match(page.html, /Not in the libraries of this instance/);
    assert.match(page.html, /confirmed/);
    assert.match(page.html, /Newer versions/);
    assert.match(page.html, new RegExp(`#/${succ}`));
    assert.match(page.html, /marked by .*mine/);
    assert.match(page.html, /cannot tell if dependencies changed/);
    assert.doesNotMatch(page.html, /other dependencies/);

    const pageUnconf = await pageObject(unconf);
    assert.match(pageUnconf.html, /not confirmed/);
    assert.doesNotMatch(pageUnconf.html, /Newer versions/);
  });
});

test("evidence page renders disagree and single-repository count for 5a and 5b data", async () => {
  const r1 = "evd_" + "8".repeat(40);
  const r2 = "evd_" + "9".repeat(40);
  const dut = "ckt_" + "1".repeat(40);
  const tbn = "tbn_" + "2".repeat(40);
  const v = {
    name: r1,
    prefix: "evd",
    display: "r1",
    present: true,
    valid: true,
    known_kind: true,
    kind: "sim",
    dut,
    tbn,
    metrics: { offset: 0.0017 },
    metric_defs: { offset: { unit: "V", better: "lower", tolerance: { abs: 0.0002 } } },
    conditions: [],
    environment: {},
    simulator: { name: "ngspice", version: "44.2" },
    evidence: [],
    counts_for: "alice-main",
    locations: [{ library: "alice-main", path: r1, seen: "2026-11-20T09:00:00Z" }],
    files: [],
    raw_sources: [],
    removals: [],
    changes: [],
    dependencies: [],
    file_dependencies: [],
    references_toa: [],
    file_references: [],
    other_columns: {},
    depended_by: [],
    referenced_by: [],
    base: [],
    history: {},
    base_by: [],
    newer: [],
    group: {
      id: "0123456789ab",
      kind: "sim",
      dut,
      tbn,
      records: [r1, r2],
      sources: ["https://example.org/alice.git"],
      multi_party: false,
      disagree: true,
      verdict: "disagree",
      metrics: [{
        metric: "offset", unit: "V", tolerance: { abs: 0.0002 },
        n: 2, sources: 1, multi_party: false, agree: false, disagree: true, missing: 0,
        median: 0.00180000000025, min: 0.0017, max: 0.0019000000005,
        spread: 0.0002000000005000001, tol_value: 0.0002,
      }],
    },
    names: { [r1]: ["r1", "evd", 1], [r2]: ["r2", "evd", 1], [dut]: ["dut", "ckt", 1], [tbn]: ["tbn", "tbn", 1] },
  };
  await withObjFetch({ [`data/obj/88/${r1}.json`]: v }, async () => {
    S.lang = "en";
    S.catalog = {};
    const page = await pageObject(r1);
    assert.match(page.html, /class="st disputed"[^>]*>disagree</);
    assert.match(page.html, /spread 0[.]0002000000005000001 (?:&gt;|>) tolerance 0[.]0002/);
    assert.doesNotMatch(page.html, /class="st multi"[^>]*>Multi-party verified</);
    assert.match(page.html, /https:\/\/example\.org\/alice\.git/);
  });
});
