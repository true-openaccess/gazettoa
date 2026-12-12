"""Reproduction groups, multi-party verification and results that disagree (TOA 16.4).

A group is the evidence records of one testbench that have the same inputs, as 16.4 says: the
same `dut`, `adp` and `probes`; the same conditions (the models in the same order, and of
`statistics` only `first`, `last` and `mode` may differ); each file of `dependencies.file`
written the same way; and simulators of the same name and full version. Records of the kind `sim`
and of the kind `mc` are never in one group. Within a group of `sim`, for each metric:

- **Agree or disagree** (16.4): two values a and b agree when |a - b| <= max(abs, rel * max(|a|,
  |b|)), an abs or rel not written counting as 0; it is enough to compare the largest and the
  smallest. A metric given by some records of the group and not by others disagrees. The group
  disagrees when one of its metrics does; otherwise it agrees when at least one metric was
  compared; otherwise the evidence is insufficient. "Disagree" is a state of its own (user
  2026-11-23), never a problem.
- **Multi-party verified** (user, 2026-11-23): values from records of at least two repositories,
  the records' object names differing. Which repository a record counts for is decided in one
  place, `record_library`. Records are counted by name, so the same record in two repositories
  counts once.

A group of `mc` gives the statistics of each metric per record and is multi-party verified as a
group of `sim` is; its records are compared sample by sample on the page, from their
samples.csv (16.4), which the index does not hold.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from fractions import Fraction
from statistics import median

from .fields import COND, DEPENDENCIES, ENV, EVD, MCSTAT, METRIC, REL, STAT, TBN, kind_of


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return f if math.isfinite(f) else None
    return None


def _exact_num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and math.isfinite(v):
        return v
    return None


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def norm(v):
    """A value with its numbers by their exact values (TOA 16.4): an integer and a floating-point
    number are not told apart, so 125 and 125.0 are one; 9007199254740993 and 9007199254740992.0
    are two, as a float is never rounded to compare."""
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        # an integral float as the integer it is exactly; any other float as it is
        return int(v) if v.is_integer() else v
    if isinstance(v, list):
        return [norm(x) for x in v]
    if isinstance(v, dict):
        return {str(k): norm(x) for k, x in v.items()}
    return v


def input_diff(tf: dict, inputs: dict) -> list[str]:
    """What an evidence record ran that is not the combined test of its plan (TOA 16.6, item 5):
    the keys that differ, `dut`, `tbn`, `adp`, `probes` or a slot of the conditions."""
    out = []
    for k in (EVD.DUT, EVD.TBN, EVD.ADP, EVD.PROBES):
        if norm(tf.get(k) or None) != norm(inputs.get(k) or None):
            out.append(k)
    rc = tf.get(EVD.CONDITIONS) if isinstance(tf.get(EVD.CONDITIONS), dict) else {}
    for slot in COND.SLOTS:
        if norm(rc.get(slot) or None) != norm(inputs.get(slot) or None):
            out.append(slot)
    if norm(shared_statistics(rc)) != norm(shared_statistics(inputs)):
        out.append(COND.STATISTICS)
    return out


def shared_statistics(conds) -> dict | None:
    """`statistics` of a Monte Carlo simulation without what says which samples were run and how
    (`first`, `last`, `mode`): what two records of the same inputs share (16.4)."""
    st = conds.get(COND.STATISTICS) if isinstance(conds, dict) else None
    return {k: x for k, x in st.items() if k not in STAT.OF_THE_RUN} if isinstance(st, dict) else None


def file_dependencies(manifest: dict) -> list[dict]:
    """`dependencies.file` of a manifest, each item as a mapping (TOA 3.3.1): its `file`, `match`,
    `sha256` and `note`, the keys 0.2 defines."""
    deps = manifest.get(DEPENDENCIES) if isinstance(manifest.get(DEPENDENCIES), dict) else {}
    out = []
    for x in deps.get(REL.FILE) or []:
        if isinstance(x, str):
            out.append({"file": x})
        elif isinstance(x, dict) and isinstance(x.get("file"), str):
            out.append({k: x[k] for k in ("file", REL.MATCH, REL.SHA256, REL.NOTE) if k in x})
    return out


def simulator_of(tf: dict) -> dict:
    env = tf.get(EVD.ENVIRONMENT) if isinstance(tf.get(EVD.ENVIRONMENT), dict) else {}
    return env.get(ENV.SIMULATOR) if isinstance(env.get(ENV.SIMULATOR), dict) else {}


def group_key(manifest: dict, tf: dict) -> tuple:
    """The inputs of a record that 16.4 compares, as a key."""
    conds = tf.get(EVD.CONDITIONS) if isinstance(tf.get(EVD.CONDITIONS), dict) else {}
    slots = {k: conds.get(k) for k in COND.SLOTS if k in conds}
    if tf.get(EVD.KIND) == EVD.MC:
        # the fourth slot is in the key, so a group of mc is never one of sim
        slots[COND.STATISTICS] = shared_statistics(conds)
    # each file by its `file`, `match` and `sha256`; its `note` is not compared (16.4)
    files = sorted(canonical(norm({k: f[k] for k in ("file", REL.MATCH, REL.SHA256) if k in f})) for f in file_dependencies(manifest))
    sim = simulator_of(tf)
    probes = tf.get(EVD.PROBES) if isinstance(tf.get(EVD.PROBES), dict) and tf.get(EVD.PROBES) else None
    return (
        tf.get(EVD.TBN) or "",
        tf.get(EVD.DUT) or "",
        tf.get(EVD.ADP) or "",
        canonical(norm(slots)),
        canonical(norm(probes)) if probes else "",
        canonical(files),
        canonical(norm([sim.get(ENV.NAME), sim.get(ENV.VERSION)])),
    )


def _short(v) -> str:
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, list):
        return "[" + ",".join(_short(x) for x in v) + "]"
    return str(v)


def conditions_text(c: dict | None) -> str:
    """The conditions of a record in one short line: the sections of its model files, then its
    parameters and options as `name=value`; for a Monte Carlo simulation, then `MC` and its
    statistics but which samples were run and how."""
    if not isinstance(c, dict):
        return ""
    parts = []
    for mf in c.get(COND.MODELS) or []:
        sec = mf.get(COND.MODEL_SECTION) if isinstance(mf, dict) else None
        if sec is not None:
            parts.append(_short(sec))
        elif isinstance(mf, dict) and mf.get(COND.MODEL_FILE):
            parts.append(_short(mf[COND.MODEL_FILE]))
    for slot in (COND.PARAMETERS, COND.OPTIONS):
        vals = c.get(slot)
        for k, v in (vals.items() if isinstance(vals, dict) else ()):
            parts.append(f"{k}={_short(v)}")
    st = shared_statistics(c)
    if st is not None:
        parts.append("MC")
        for k in (STAT.METHOD, STAT.SAMPLING):
            if st.get(k) is not None:
                parts.append(_short(st[k]))
        parts.extend(f"{k}={_short(v)}" for k, v in st.items() if k not in (STAT.METHOD, STAT.SAMPLING))
    return " ".join(parts)


def _tol_parts(tol: dict | None) -> tuple[float, float] | None:
    if not isinstance(tol, dict):
        return None
    a = _num(tol.get(METRIC.TOLERANCE_ABS))
    r = _num(tol.get(METRIC.TOLERANCE_REL))
    if a is None and r is None:
        return None
    return (a or 0.0, r or 0.0)


def tolerance(tol: dict | None, ref: float) -> float | None:
    parts = _tol_parts(tol)
    if parts is None:
        return None
    return max(parts[0], parts[1] * abs(ref))


def within(a, b, abs_tol: float, rel_tol: float) -> bool:
    """Whether `|a - b| <= max(abs_tol, rel_tol * max(|a|, |b|))` (TOA 14.2), matching
    `toa_repo::compare::within` and `within_num`, with no extra slack."""
    if isinstance(a, float) and isinstance(b, float):
        if a == b:
            return True
        if abs_tol == 0.0 and rel_tol == 0.0:
            return False
        diff = abs(a - b)
        bound = rel_tol * max(abs(a), abs(b))
        if math.isfinite(diff) and math.isfinite(bound):
            return diff <= max(abs_tol, bound)
        diff = abs(a * 0.5 - b * 0.5)
        return diff <= max(abs_tol * 0.5, (rel_tol * 0.5) * max(abs(a), abs(b)))
    fa, fb = Fraction(a), Fraction(b)
    if fa == fb:
        return True
    if abs_tol == 0.0 and rel_tol == 0.0:
        return False
    return abs(fa - fb) <= max(Fraction(abs_tol), Fraction(rel_tol) * max(abs(fa), abs(fb)))


def metric_defs(model, tbn: str | None) -> dict[str, dict]:
    """Metric id -> its definition, from the testbench when the index has it."""
    out: dict[str, dict] = {}
    for md in model.type_file(tbn).get(TBN.METRICS) or [] if tbn else []:
        if isinstance(md, dict) and isinstance(md.get(METRIC.ID), str):
            out.setdefault(md[METRIC.ID], md)
    return out


def _when(s) -> float:
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return float("inf")
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def record_library(model, rec: dict) -> str:
    """The library an evidence record counts for when multi-party verification is judged.

    Decided by the user (2026-11-23): by the earliest time. A record counts for the library where
    this site first saw it, of its places the one seen first (`Model.place_seen`: this site's own
    record, else the index's `first_seen`). A copy into another library is seen later there, so it
    counts for the library it was seen in first. A fork that this site reads from the start is seen
    at the same time as its original: the tie goes to the library listed first in the workspace
    list, and every record seen in one run goes to the same library, so a fork of a whole library
    makes no multi-party verification."""
    order = model.order
    locs = rec.get("locations") or []
    if not locs:
        return ""
    best = min(locs, key=lambda l: (_when(model.place_seen(rec["name"], l)), order.get(l["library"], 1 << 30), l["library"]))
    return best["library"]


_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def canonical_address(address: str) -> str:
    """Canonical form of a git address for equivalence (TOA 5.1): host in ASCII lower case and
    a trailing `/` removed, matching `toa_core::source::same_address`."""
    a = address[:-1] if address.endswith("/") else address
    if "://" not in a:
        return a
    scheme, rest = a.split("://", 1)
    auth, _, path = rest.partition("/")
    if "@" in auth:
        user, hp = auth.rsplit("@", 1)
        auth = f"{user}@{hp.translate(_ASCII_LOWER)}"
    else:
        auth = auth.translate(_ASCII_LOWER)
    return f"{scheme}://{auth}/{path}"


def source_of(model, rec: dict) -> str:
    """The repository a record counts for: the canonical address (TOA 5.1) of its `record_library`,
    else its key."""
    key = record_library(model, rec)
    lib = model.index.library(key) if key else None
    addr = (lib or {}).get("address")
    return canonical_address(addr) if isinstance(addr, str) and addr else (key or "")


def build_groups(model) -> list[dict]:
    index = model.index
    buckets: dict[tuple, list[dict]] = {}
    for o in index.objects.values():
        if kind_of(o["name"]) != "evd" or not o.get("present") or not o.get("valid"):
            continue
        tf = model.type_file(o["name"])
        if tf.get(EVD.KIND) not in EVD.KINDS or not tf.get(EVD.DUT) or not tf.get(EVD.TBN):
            continue  # only simulations are compared; other kinds of evidence are shown as they are
        buckets.setdefault(group_key(o.get("manifest") or {}, tf), []).append(o)
    groups = []
    for key, recs in buckets.items():
        recs.sort(key=lambda r: r["name"])
        tf0 = model.type_file(recs[0]["name"])
        tbn, dut, adp = key[0], key[1], key[2]
        kind = tf0.get(EVD.KIND)
        defs = metric_defs(model, tbn)
        sources = {r["name"]: source_of(model, r) for r in recs}
        libraries = {r["name"]: record_library(model, r) for r in recs}
        names = [r["name"] for r in recs]
        mets = {r["name"]: (model.type_file(r["name"]).get(EVD.METRICS) or {}) for r in recs}
        mets = {n: x if isinstance(x, dict) else {} for n, x in mets.items()}
        # the metrics of the testbench in its order, then any other a record gives
        metric_names = [m for m in defs if any(m in x for x in mets.values())]
        metric_names += sorted({k for x in mets.values() for k in x} - set(metric_names))
        metrics = []
        for mid in metric_names if kind == EVD.MC else ():
            md = defs.get(mid) or {}
            vals = []
            for n in names:
                st = mets[n].get(mid)
                if isinstance(st, dict):
                    vals.append({"record": n, "source": sources[n], "library": libraries[n],
                                 **{k: _num(st.get(k)) for k in MCSTAT.ALL}})
            n_sources = len({v["source"] for v in vals})
            metrics.append({"metric": mid, "unit": md.get(METRIC.UNIT), "better": md.get(METRIC.BETTER),
                            "tolerance": md.get(METRIC.TOLERANCE), "stats": vals, "n": len(vals),
                            "sources": n_sources, "multi_party": n_sources >= 2, "agree": None, "disagree": False})
        for mid in metric_names if kind != EVD.MC else ():
            vals = []
            for n in names:
                v = _exact_num(mets[n].get(mid))
                if v is not None:
                    vals.append({"record": n, "value": v, "source": sources[n], "library": libraries[n]})
            md = defs.get(mid) or {}
            n_sources = len({v["source"] for v in vals})
            row = {
                "metric": mid,
                "unit": md.get(METRIC.UNIT),
                "better": md.get(METRIC.BETTER),
                "tolerance": md.get(METRIC.TOLERANCE),
                "values": vals,
                "n": len(vals),
                "sources": n_sources,
                # records are distinct object names, so two sources are two names
                "multi_party": n_sources >= 2,
                "agree": None,
                "disagree": False,
                # given by some records of the group and not by the others: a disagreement (16.4)
                "missing": len(names) - len(vals) if len(names) >= 2 and vals else 0,
            }
            if vals:
                xs = [v["value"] for v in vals]
                lo, hi = min(xs), max(xs)
                med = median(xs)
                if not math.isfinite(med):
                    # The sum of two finite middle values can overflow before division.
                    med = median(x * 0.5 for x in xs) * 2
                spread = hi - lo if type(lo) is type(hi) else float(Fraction(hi) - Fraction(lo))
                parts = _tol_parts(md.get(METRIC.TOLERANCE))
                tol = max(parts[0], parts[1] * max(abs(lo), abs(hi))) if parts is not None else None
                # Display fields can exceed binary64. Keep the JSON valid and decide
                # agreement from the original inputs, never from rounded summaries.
                row.update(median=med, min=lo, max=hi,
                           spread=spread if math.isfinite(spread) else None,
                           tol_value=tol if tol is not None and math.isfinite(tol) else None)
                if len(names) >= 2:
                    if row["missing"]:
                        row["agree"], row["disagree"] = False, True
                    elif parts is not None and len(vals) >= 2:
                        row["agree"] = within(lo, hi, parts[0], parts[1])
                        row["disagree"] = not row["agree"]
            metrics.append(row)
        verdict = None
        if kind != EVD.MC and len(names) >= 2:
            verdict = ("disagree" if any(r["disagree"] for r in metrics)
                       else "agree" if any(r["agree"] for r in metrics) else "insufficient")
        conds = tf0.get(EVD.CONDITIONS) if isinstance(tf0.get(EVD.CONDITIONS), dict) else {}
        sim = simulator_of(tf0)
        groups.append({
            "key": "|".join(key),
            "kind": kind,
            "tbn": tbn,
            "dut": dut,
            "adp": adp or None,
            "conditions": conds,
            "probes": tf0.get(EVD.PROBES) if key[4] else None,
            "cond_text": conditions_text(conds),
            "simulator": " ".join(str(sim[k]) for k in (ENV.NAME, ENV.VERSION) if sim.get(k) is not None) or None,
            "records": names,
            "sources": sorted(set(sources.values())),
            "multi_party": any(r["multi_party"] for r in metrics),
            "disagree": verdict == "disagree",
            "verdict": verdict,
            "metrics": metrics,
        })
    groups.sort(key=lambda g: (g["dut"], g["tbn"], g["key"]))
    for g in groups:
        # stable from one build to the next: the same records under the same key keep their id
        g["id"] = hashlib.sha256(g["key"].encode("utf-8")).hexdigest()[:12]
    return groups
