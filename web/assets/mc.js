// Gazettoa: a Monte Carlo simulation (an evidence record of the kind mc, TOA 16.3). The record gives
// the statistics of each metric; its evidence/samples.csv gives the value of each sample. This module
// reads samples.csv, checks it against the SHA-256 of the index and against the statistics the
// record wrote, draws each metric's samples, holds them against the requirements of its test (the
// record writes no yield, so anyone may), and compares the record with others as TOA 16.4 says:
// sample by sample with the records of the same inputs, by statistics, with no conclusion, with the
// others of the same circuit and testbench. The builder gives everything else (views.Model.mc_run);
// this module knows no field of TOA but the columns of samples.csv, which 16.3 defines.
import { t, esc, fmtNum, getBytes, decodeText, fileState, rawUrl, st, short, dash } from "./core.js";

const SHOWN = 1000; // lines of samples.csv put into the table

// the numbers of samples.csv (TOA 16.3): a sample as [1-9][0-9]*; a value as an integer or a
// floating-point number of the table of 3.2.3, rule 9, but not .inf, -.inf or .nan
const SAMPLE = /^[1-9][0-9]*$/;
const VALUE = /^[-+]?((0|[1-9][0-9]{0,17})|(0|[1-9][0-9]*)\.[0-9]+([eE][-+][0-9]+)?)$/;

/** samples.csv: its first line `sample,<metric>…`, then one line per sample, a value left empty when
 *  the sample did not give it; fields separated by `,`, with no spaces and no quotes; lines ending
 *  in LF, the last one too (TOA 16.3). Lines that do not keep the format are counted, not read. */
export function parseSamples(text) {
  const lines = text.split("\n");
  const lf = lines.length > 1 && lines[lines.length - 1] === "";
  if (lf) lines.pop();
  const head = (lines.shift() || "").split(",");
  const out = { ok: head[0] === "sample" && head.slice(1).every(x => /^[a-zA-Z][a-zA-Z0-9_]*$/.test(x)), metrics: head.slice(1), rows: [], bad: 0, lf };
  for (const raw of lines) {
    const cells = raw.split(",");
    const vals = cells.slice(1).map(x => (x === "" ? null : VALUE.test(x) ? Number(x) : NaN));
    if (cells.length !== head.length || !SAMPLE.test(cells[0]) || vals.some(x => x !== null && !Number.isFinite(x))) { out.bad++; continue; }
    out.rows.push({ k: Number(cells[0]), vals });
  }
  return out;
}

/** Whether the lines are one per sample, from first to last in order, and nothing else (TOA 16.3). */
export function inOrder(p, first, last) {
  if (!p || p.bad || !Number.isInteger(first) || !Number.isInteger(last)) return false;
  return p.rows.length === last - first + 1 && p.rows.every((r, i) => r.k === first + i);
}

/** The statistics of one column in the one way of TOA 16.3: binary64 throughout, the values added
 *  in the order of the samples, mean the sum over n, sigma the square root of the sum of the squares
 *  of each value minus mean, added in order, over n − 1; min and max. A step that overflows leaves
 *  them not computed (`overflow`). */
export function statsOf(xs) {
  const v = xs.filter(x => x !== null);
  const n = v.length;
  const r = { n, failed: xs.length - n, mean: null, sigma: null, min: null, max: null, overflow: false };
  if (!n) return r;
  let sum = 0;
  for (const x of v) sum += x;
  r.mean = sum / n;
  r.min = Math.min(...v);
  r.max = Math.max(...v);
  if (n >= 2) {
    let sq = 0;
    for (const x of v) { const d = x - r.mean; sq += d * d; }
    r.sigma = Math.sqrt(sq / (n - 1));
  }
  r.overflow = [r.mean, r.sigma].some(x => x !== null && !Number.isFinite(x));
  return r;
}

const column = (p, metric) => { const i = p.metrics.indexOf(metric); return i < 0 ? null : p.rows.map(r => r.vals[i]); };
// number for number (TOA 16.6, item 9): the same binary64 number, or both left out
const same = (a, b) => (a === null || a === undefined ? b === null || b === undefined : a === b);

/** How the record's statistics agree with its samples.csv, number for number: the metrics that differ. */
function recordedVsFile(stats, p) {
  const diff = [];
  for (const [metric, s] of Object.entries(stats || {})) {
    const col = column(p, metric);
    if (!col) { diff.push(t("{m}: no column", { m: metric })); continue; }
    const c = statsOf(col);
    if (c.overflow) { diff.push(t("{m}: the statistics cannot be computed: a step overflows", { m: metric })); continue; }
    for (const k of ["n", "failed", "mean", "sigma", "min", "max"]) {
      if (!same(s[k], c[k])) diff.push(`${metric}: ${k} ${String(s[k] ?? "—")} ≠ ${String(c[k] ?? "—")}`);
    }
  }
  return diff;
}

/** Two values of a metric agree within its tolerance (TOA 14.2): |a − b| ≤ max(abs, rel × max(|a|, |b|)).
 *  Matches `toa_repo::compare::within`, with no extra slack. */
export function withinTolerance(a, b, tol) {
  if (a === b) return true;
  const abs = Number((tol || {}).abs) || 0;
  const rel = Number((tol || {}).rel) || 0;
  if (abs === 0 && rel === 0) return false;
  const diff = Math.abs(a - b);
  const mag = Math.max(Math.abs(a), Math.abs(b));
  const bound = rel * mag;
  if (Number.isFinite(diff) && Number.isFinite(bound)) return diff <= Math.max(abs, bound);
  return Math.abs(a * 0.5 - b * 0.5) <= Math.max(abs * 0.5, (rel * 0.5) * mag);
}

/** Two records of the same inputs, sample by sample (TOA 16.4): over the samples both hold, each
 *  metric given by both within its tolerance, one given by one only disagreeing, one given by
 *  neither skipped. They disagree when anything disagrees; they agree when at least one value was
 *  compared; otherwise, as when they have no sample in common, the evidence is insufficient. */
export function compare(a, b, pa, pb, defs) {
  const metrics = [...new Set([...Object.keys(a.stats || {}), ...Object.keys(b.stats || {}), ...((pa && pa.metrics) || []), ...((pb && pb.metrics) || [])])];
  if (!pa || !pb) return { mode: "samples", compared: 0, values: 0, diffs: [], verdict: "unread" };
  const byK = new Map(pb.rows.map(r => [r.k, r]));
  const diffs = [];
  let compared = 0, values = 0;
  for (const ra of pa.rows) {
    const rb = byK.get(ra.k);
    if (!rb) continue;
    compared++;
    for (const m of metrics) {
      const ia = pa.metrics.indexOf(m), ib = pb.metrics.indexOf(m);
      const x = ia < 0 ? null : ra.vals[ia], y = ib < 0 ? null : rb.vals[ib];
      if (x === null && y === null) continue;
      if (x === null || y === null || !withinTolerance(x, y, (defs[m] || {}).tolerance)) diffs.push({ k: ra.k, m, x, y });
      else values++;
    }
  }
  const verdict = diffs.length ? "disagree" : values ? "agree" : "insufficient";
  return { mode: "samples", compared, values, diffs, verdict };
}

/** Two records compared by statistics (TOA 16.4): for each metric, from the samples.csv of both,
 *  n, the fraction that did not give it, the mean and sigma of both, and the second minus the first.
 *  No conclusion is drawn. */
export function byStatistics(pa, pb) {
  if (!pa || !pb) return null;
  const metrics = [...new Set([...pa.metrics, ...pb.metrics])];
  return metrics.map(m => {
    const ca = column(pa, m), cb = column(pb, m);
    const sa = ca ? statsOf(ca) : null, sb = cb ? statsOf(cb) : null;
    const frac = s => (s && s.n + s.failed ? s.failed / (s.n + s.failed) : null);
    const diff = (x, y) => (x === null || y === null || x === undefined || y === undefined ? null : y - x);
    return { m, a: sa, b: sb, fa: frac(sa), fb: frac(sb), dn: diff(sa && sa.n, sb && sb.n), df: diff(frac(sa), frac(sb)),
      dmean: diff(sa && sa.mean, sb && sb.mean), dsigma: diff(sa && sa.sigma, sb && sb.sigma) };
  });
}

/* ------------------------------------------------------------------ drawing */

const meets = (x, v) => v !== null && (x.min === null || x.min === undefined || v >= x.min) && (x.max === null || x.max === undefined || v <= x.max);
const boundText = x => (x.min !== null && x.max !== null ? `${fmtNum(x.min)} – ${fmtNum(x.max)}` : x.min !== null ? `≥ ${fmtNum(x.min)}` : `≤ ${fmtNum(x.max)}`);

/** The samples of one metric: a bar per value when there are few values (a decision of 0 or 1), else
 *  a histogram; the mean and mean ± sigma, and each requirement, marked. */
function histogram(xs, s, targets, unit) {
  const v = xs.filter(x => x !== null);
  if (!v.length) return `<p class="empty">${esc(t("No sample gave this metric."))}</p>`;
  const W = 360, H = 170, L = 8, R = 8, T = 10, B = 34;
  const distinct = [...new Set(v)].sort((a, b) => a - b);
  let lo = Math.min(...v, ...targets.flatMap(x => [x.min, x.max]).filter(x => x !== null && x !== undefined));
  let hi = Math.max(...v, ...targets.flatMap(x => [x.min, x.max]).filter(x => x !== null && x !== undefined));
  const pad = (hi - lo || Math.abs(hi) || 1) * 0.06;
  lo -= pad; hi += pad;
  const fx = x => L + ((x - lo) / (hi - lo)) * (W - L - R);
  let bins;
  if (distinct.length <= 6) {
    const w = Math.min(28, (W - L - R) / (distinct.length * 2));
    bins = distinct.map(x => ({ x0: x, x1: x, c: v.filter(y => y === x).length, w }));
  } else {
    const nb = Math.max(6, Math.min(30, Math.ceil(Math.sqrt(v.length))));
    const a = Math.min(...v), b = Math.max(...v), step = (b - a) / nb || 1;
    bins = Array.from({ length: nb }, (_, i) => ({ x0: a + i * step, x1: a + (i + 1) * step, c: 0 }));
    for (const x of v) bins[Math.min(nb - 1, Math.floor((x - a) / step))].c++;
  }
  const top = Math.max(...bins.map(b => b.c));
  const fy = c => H - B - (c / top) * (H - T - B);
  const bars = bins.map(b => {
    const x = b.w ? fx(b.x0) - b.w / 2 : fx(b.x0) + 0.5;
    const w = b.w || Math.max(1, fx(b.x1) - fx(b.x0) - 1);
    const tip = b.w ? `${fmtNum(b.x0)}: ${b.c}` : `${fmtNum(b.x0)} – ${fmtNum(b.x1)}: ${b.c}`;
    return `<rect class="mc-bar" x="${x}" y="${fy(b.c)}" width="${w}" height="${H - B - fy(b.c)}"><title>${esc(tip)}</title></rect>`;
  }).join("");
  const marks = [];
  if (s.mean !== null) marks.push(`<line class="mc-mean" x1="${fx(s.mean)}" x2="${fx(s.mean)}" y1="${T}" y2="${H - B}"><title>${esc(t("mean {v}", { v: fmtNum(s.mean) }))}</title></line>`);
  if (s.sigma !== null && distinct.length > 6) for (const x of [s.mean - s.sigma, s.mean + s.sigma]) marks.push(`<line class="mc-sigma" x1="${fx(x)}" x2="${fx(x)}" y1="${T}" y2="${H - B}"/>`);
  for (const x of targets) for (const b of [x.min, x.max]) if (b !== null && b !== undefined) marks.push(`<line class="mc-tgt" x1="${fx(b)}" x2="${fx(b)}" y1="${T}" y2="${H - B}"><title>${esc(t("requirement {b}", { b: boundText(x) }))}</title></line>`);
  const ticks = distinct.length <= 6 ? distinct : [lo + pad, (lo + hi) / 2, hi - pad];
  // the outer labels of a histogram lean inwards, so that they stay inside the drawing
  const anchor = i => (distinct.length <= 6 ? "middle" : i === 0 ? "start" : i === ticks.length - 1 ? "end" : "middle");
  const axis = ticks.map((x, i) => `<text class="sc-tick" x="${fx(x)}" y="${H - B + 14}" text-anchor="${anchor(i)}">${esc(fmtNum(x))}</text>`).join("");
  return `<svg class="mc-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t("Samples"))}">${bars}${marks.join("")}<line class="sc-axis" x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}"/>${axis}<text class="sc-label" x="${W / 2}" y="${H - 4}" text-anchor="middle">${esc(unit && unit !== "1" ? unit : "")}</text></svg>`;
}

/* ------------------------------------------------------------------ mounting */

async function readSamples(run) {
  const url = rawUrl(run.raw, run.samples);
  if (!url) throw new Error(t("no place to read it from"));
  const bytes = await getBytes(url);
  const state = await fileState(bytes, { sha256: run.samples_sha256, blob: run.samples_blob });
  const text = decodeText(bytes);
  if (text === null) throw new Error(t("not text"));
  return { url, state, parsed: state === "bad" ? null : parseSamples(text) };
}

const checkMark = state => (state === "ok" ? st("multi", t("matches the index"))
  : state === "bad" ? st("disputed", t("differs from the index"), t("This is not the object's file: the place it was read from holds something else."))
  : st("none", t("not checked"), t("This page cannot compute SHA-256 here (it needs https or this machine).")));

function samplesHtml(d, r) {
  const me = d.runs.find(x => x.name === d.self) || {};
  const p = r.parsed;
  if (!p || !p.ok) return `<p class="faint">${esc(t("samples.csv does not keep the format of TOA 16.3: its first line is not sample followed by the metrics."))}</p>`;
  const diff = recordedVsFile(me.stats, p);
  if (!inOrder(p, me.first ?? 1, me.last ?? me.points)) diff.unshift(t("the lines are not one per sample from {a} to {b} in order", { a: me.first ?? 1, b: me.last ?? me.points ?? "?" }));
  if (!p.lf) diff.unshift(t("the last line does not end with LF"));
  // its columns are the metrics of the testbench in their order (TOA 16.3), when the testbench is here
  const ids = Object.keys(d.defs || {});
  if (ids.length && p.metrics.join(",") !== ids.join(",")) diff.unshift(t("its columns are not the metrics of the testbench in their order: {m}", { m: ids.join(", ") }));
  const head = `<div class="file-head"><b class="mono">${esc(me.samples)}</b><span class="faint">${esc(t("{n} samples", { n: p.rows.length }))}</span>${checkMark(r.state)}`
    + (diff.length ? st("disputed", t("statistics differ from the samples"), diff.slice(0, 6).join("; ")) : st("multi", t("statistics agree with the samples"), t("n, failed, mean, sigma, min and max of every metric, computed from samples.csv in the one way of TOA 16.3, are the numbers the record wrote, number for number")))
    + (p.bad ? st("warn", t("{n} lines not read", { n: p.bad })) : "")
    + `<span class="right"><a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(t("Raw"))} ↗</a></span></div>`;
  const cards = p.metrics.map((m, i) => {
    const xs = p.rows.map(row => row.vals[i]);
    const s = statsOf(xs);
    const def = d.defs[m] || {};
    const tg = d.targets.filter(x => x.metric === m);
    const held = tg.map(x => {
      const k = xs.filter(v => meets(x, v)).length;
      return `<div class="${k === xs.length ? "tgt-ok" : "tgt-miss"}">${esc(t("Requirement {b} of its test: {k} of {n} samples meet it", { b: boundText(x), k, n: xs.length }))}</div>`;
    }).join("");
    return `<div class="mc-card"><div class="mc-card-head"><b class="mono">${esc(m)}</b> <span class="faint">${esc(t("mean {m}, sigma {s}", { m: fmtNum(s.mean), s: fmtNum(s.sigma) }))}${def.unit && def.unit !== "1" ? ` ${esc(def.unit)}` : ""}</span></div>${histogram(xs, s, tg, def.unit)}${held}</div>`;
  }).join("");
  const legend = `<p class="faint mc-legend"><i class="mc-key-mean"></i>${esc(t("mean"))} <i class="mc-key-sigma"></i>${esc(t("mean ± sigma"))}${d.targets.length ? ` <i class="mc-key-tgt"></i>${esc(t("requirement of its test"))}` : ""}</p>`;
  const rows = p.rows.slice(0, SHOWN).map(row => `<tr><td class="r num">${row.k}</td>${row.vals.map(x => `<td class="r num">${x === null ? dash : esc(fmtNum(x))}</td>`).join("")}</tr>`).join("");
  const tableHtml = `<details class="fold"><summary>${esc(t("Every sample"))} <span class="hint">${esc(t("{n} lines", { n: p.rows.length }))}</span></summary><div class="body"><div class="scroll mc-table"><table><thead><tr><th class="r">${esc(t("Sample"))}</th>${p.metrics.map(m => `<th class="r mono">${esc(m)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>${p.rows.length > SHOWN ? `<p class="faint">${esc(t("The first {n} lines are shown; open the raw file for all of it.", { n: SHOWN }))}</p>` : ""}</div></details>`;
  return head + `<div class="mc-grid">${cards}</div>` + legend + tableHtml;
}

/** Which samples a record ran and how, in words (TOA 16.3: first to last, of points). */
export function runText(x) {
  const last = x.last ?? x.points;
  const how = x.mode === "batch" ? t("all in one simulation") : x.mode === "each" ? t("each in a simulation of its own") : String(x.mode ?? "");
  const samples = t("samples {a} to {b} of {n}", { a: x.first ?? 1, b: last ?? "?", n: x.points ?? "?" });
  return how ? t("{samples}, {how}", { samples, how }) : samples;
}

const VERDICT = { agree: ["multi", "agree"], disagree: ["disputed", "disagree"], insufficient: ["none", "insufficient evidence"] };

function compareHtml(d, me, results) {
  const rows = d.runs.filter(x => x.name !== d.self).map(x => {
    const r = results.get(x.name);
    const link = `<a href="#/${esc(x.name)}" class="mono" title="${esc(x.name)}">${esc(short(x.name))}</a>`;
    let res = `<span class="faint">${esc(t("Loading {file}…", { file: x.samples || "" }))}</span>`;
    if (r && r.error) res = `<span class="faint">${esc(r.error)}</span>`;
    else if (r && r.verdict === "unread") res = `<span class="faint">${esc(t("samples.csv could not be read"))}</span>`;
    else if (r) {
      const [cls, label] = VERDICT[r.verdict];
      const detail = r.verdict === "disagree"
        ? `${esc(t("{d} of {n} samples in both differ", { d: new Set(r.diffs.map(q => q.k)).size, n: r.compared }))}; ${esc(r.diffs.slice(0, 3).map(q => t("sample {k} {m}: {x} and {y}", { k: q.k, m: q.m, x: q.x === null ? "—" : fmtNum(q.x), y: q.y === null ? "—" : fmtNum(q.y) })).join("; "))}`
        : r.verdict === "agree" ? esc(t("{n} samples in both, every metric within its tolerance", { n: r.compared })) : esc(r.compared ? t("no value compared") : t("no sample in both"));
      res = `${st(cls, t(label))} <span class="faint">${detail}</span>`;
    }
    return [link, esc(runText(x)), res];
  });
  return `<div class="scroll"><table><thead><tr><th>${esc(t("Record"))}</th><th>${esc(t("Samples"))}</th><th>${esc(t("Result"))}</th></tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
    + `<p class="faint">${esc(t("This record runs {r}.", { r: runText(me) }))} ${esc(t("Records of the same inputs are compared sample by sample over the samples both hold, each metric within its tolerance; a metric given by only one disagrees (TOA 16.4)."))}</p>`;
}

function othersHtml(d, me, results) {
  const blocks = d.others.map(x => {
    const r = results.get(x.name);
    const head = `<h3><a href="#/${esc(x.name)}" class="mono" title="${esc(x.name)}">${esc(short(x.name))}</a> <span class="faint">${esc(runText(x))}${x.simulator ? ` · ${esc(x.simulator)}` : ""}</span></h3>`;
    if (!r) return head + `<p class="faint">${esc(t("Loading {file}…", { file: x.samples || "" }))}</p>`;
    if (r.error || !r.rows) return head + `<p class="faint">${esc(r.error || t("samples.csv could not be read"))}</p>`;
    const n = v => (v === null || v === undefined ? dash : esc(fmtNum(v)));
    const pct = v => (v === null || v === undefined ? dash : esc(fmtNum(Math.round(v * 10000) / 100) + "%"));
    const rows = r.rows.map(q => `<tr><td class="mono">${esc(q.m)}</td><td class="r num">${n(q.a && q.a.n)}</td><td class="r num">${n(q.b && q.b.n)}</td><td class="r num">${pct(q.fa)}</td><td class="r num">${pct(q.fb)}</td><td class="r num">${n(q.a && q.a.mean)}</td><td class="r num">${n(q.b && q.b.mean)}</td><td class="r num">${n(q.dmean)}</td><td class="r num">${n(q.a && q.a.sigma)}</td><td class="r num">${n(q.b && q.b.sigma)}</td><td class="r num">${n(q.dsigma)}</td></tr>`).join("");
    return head + `<div class="scroll"><table><thead><tr><th>${esc(t("Metric"))}</th><th class="r">n ${esc(t("(this)"))}</th><th class="r">n ${esc(t("(other)"))}</th><th class="r">${esc(t("failed (this)"))}</th><th class="r">${esc(t("failed (other)"))}</th><th class="r">${esc(t("mean (this)"))}</th><th class="r">${esc(t("mean (other)"))}</th><th class="r">${esc(t("difference"))}</th><th class="r">σ ${esc(t("(this)"))}</th><th class="r">σ ${esc(t("(other)"))}</th><th class="r">${esc(t("difference"))}</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }).join("");
  return blocks + `<p class="faint">${esc(t("Records with other inputs, such as another simulator or other models, are compared by their statistics, computed again from both samples.csv: the difference is the other's value minus this one's. It concludes neither that they agree nor that they disagree; whether a difference is a real one is for you to judge (TOA 16.4)."))}</p>`;
}

/** Fill a record's samples panel and its comparisons: sample by sample with the records of the same
 *  inputs, by statistics with the others of the same circuit and testbench. */
export function mountMc(box, d) {
  const me = d.runs.find(x => x.name === d.self);
  const samplesBox = box.querySelector("[data-mc=samples]");
  const cmpBox = box.querySelector("[data-mc=compare]");
  const othersBox = box.querySelector("[data-mc=others]");
  if (!me || !me.samples) { if (samplesBox) samplesBox.innerHTML = `<p class="faint">${esc(t("This record has no evidence/samples.csv."))}</p>`; return; }
  const results = new Map(), stats = new Map();
  const paintCmp = () => { if (cmpBox) cmpBox.innerHTML = compareHtml(d, me, results); };
  const paintOthers = () => { if (othersBox) othersBox.innerHTML = othersHtml(d, me, stats); };
  paintCmp();
  paintOthers();
  const mine = readSamples(me);
  mine.then(r => { if (samplesBox) samplesBox.innerHTML = samplesHtml(d, r); })
    .catch(e => { if (samplesBox) samplesBox.innerHTML = `<p class="faint">${esc(t("Could not fetch {file} from its library ({e}).", { file: me.samples, e: e.message }))}</p>`; });
  for (const x of d.runs.filter(y => y.name !== d.self)) {
    Promise.all([mine.catch(() => null), x.samples ? readSamples(x).catch(() => null) : null]).then(([a, b]) => {
      results.set(x.name, compare(me, x, a && a.parsed, b && b.parsed, d.defs));
      paintCmp();
    }).catch(e => { results.set(x.name, { error: e.message }); paintCmp(); });
  }
  for (const x of d.others || []) {
    Promise.all([mine.catch(() => null), x.samples ? readSamples(x).catch(() => null) : null]).then(([a, b]) => {
      stats.set(x.name, { rows: byStatistics(a && a.parsed, b && b.parsed) });
      paintOthers();
    }).catch(e => { stats.set(x.name, { error: e.message }); paintOthers(); });
  }
}
