"""The table of the circuits of an interface (the page's tab "Implementations", with its scatter plot).

One row per circuit; the columns are a few fixed ones from the circuit's card, then one per metric of
the testbenches of the interface. A metric keeps its meaning within the generations of one
testbench (TOA 14.2), so a column is a metric `id` of one series of testbenches, keyed
`<series>:<id>`. A circuit's metrics are kept per set of conditions it was simulated under (`conds`,
by an id of the set; `conds` of the table lists the sets, the one with the most circuits first): a
metric cell is the median of the values the reproduction groups of that circuit and those
conditions hold, with the two labels of the groups, multi-party verified and disagree (repro.py).
The page shows one set of conditions at a time.

The test plans that test a circuit set requirements on its metrics (TOA 15.2; views.Model.
requirements_for): each row lists them by metric column, with the ids of the sets of conditions
each holds under (those of the records run from its test, and any set of the same conditions), and
the page shows a requirement beside the value under the conditions chosen.

By default the page shows the head of each series, the generations a library marks latest or else
the newest (TOA 3.4, 5.2; views.Model.series_groups), and the others on request.

This module is the only place that says what the table shows: the fixed columns are read from the
cards of the circuits (views.Model.card), and the metric columns from the testbenches through
fields.py. The page draws whatever columns it is given, by their kind, and knows no field of TOA. A
label is English and translated on the page (scripts/i18n_keys.py collects the labels written here).
"""

from __future__ import annotations

from collections import Counter
from statistics import median

from . import plan as planmod
from .fields import EVD, METRIC, TBN
from .repro import canonical, conditions_text, norm, shared_statistics

# The fixed columns, in order: `card` is the key of the circuit's card the value comes from; a
# column `hidden` is left out until the reader chooses it. The kinds: text, number, date, latest (the
# libraries that mark it latest), libraries (where it is), and metric for the columns after these.
FIXED = [
    {"key": "form", "label": "Form", "kind": "text", "card": "form"},
    {"key": "process", "label": "Process", "kind": "text", "card": "process"},
    {"key": "latest", "label": "Latest", "kind": "latest", "card": "latest"},
    {"key": "libraries", "label": "Libraries", "kind": "libraries", "card": "libraries"},
    {"key": "seen", "label": "First seen", "kind": "date", "card": "seen"},
    {"key": "author", "label": "Author", "kind": "text", "card": "author", "hidden": True},
    {"key": "generation", "label": "Generation", "kind": "number", "card": "generation", "hidden": True},
]


def cond_key(c) -> str:
    """The key of a set of conditions: its three slots, and the statistics of a Monte Carlo
    simulation but which samples and how, as data."""
    c = c if isinstance(c, dict) else {}
    k = {s: c.get(s) for s in ("parameters", "options", "models") if s in c}
    st = shared_statistics(c)
    if st is not None:
        k["statistics"] = st
    return canonical(norm(k))


def column_key(model, tbn: str, metric: str) -> str:
    return f"{model.series(tbn)}:{metric}"


def metric_columns(model, tbns: list[str], groups: list[dict]) -> list[dict]:
    cols: dict[str, dict] = {}

    def add(tbn, md):
        key = column_key(model, tbn, md[METRIC.ID])
        group = model.design(model.series(tbn)) or model.design(tbn) or model.display(tbn)
        cols.setdefault(key, {"key": key, "label": str(md[METRIC.ID]), "group": group, "kind": "metric",
                              "unit": md.get(METRIC.UNIT), "better": md.get(METRIC.BETTER)})

    for n in tbns:
        for md in model.type_file(n).get(TBN.METRICS) or []:
            if isinstance(md, dict) and isinstance(md.get(METRIC.ID), str):
                add(n, md)
    # a metric of a record whose testbench is not of this interface still gets a column
    for g in groups:
        for r in g.get("metrics") or []:
            key = column_key(model, g["tbn"], r["metric"])
            if key not in cols:
                cols[key] = {"key": key, "label": r["metric"], "group": model.display(g["tbn"]), "kind": "metric",
                             "unit": r.get("unit"), "better": r.get("better")}
    # the columns of one testbench together, for the page's header over them
    order = {g: i for i, g in enumerate(dict.fromkeys(c["group"] for c in cols.values()))}
    return sorted(cols.values(), key=lambda c: order[c["group"]])


def _cells(model, gs: list[dict]) -> tuple[dict, dict]:
    values, marks = {}, {}
    by: dict[str, list[dict]] = {}
    for g in gs:
        for r in g.get("metrics") or []:
            by.setdefault(column_key(model, g["tbn"], r["metric"]), []).append(r)
    for key, rs in by.items():
        xs = [v["value"] for r in rs for v in r.get("values") or []]
        if not xs:
            continue
        values[key] = median(xs)
        marks[key] = {"n": len(xs), "multi": any(r.get("multi_party") for r in rs),
                      "disagree": any(r.get("disagree") for r in rs)}
    return values, marks


def build(model, ckts: list[str], tbns: list[str], groups: list[dict]) -> dict:
    # a Monte Carlo simulation gives statistics, not one value: its groups are on the circuit's
    # page, not in this table (TOA 16.3)
    groups = [g for g in groups if g.get("kind") != EVD.MC]
    metrics = metric_columns(model, tbns, groups)
    by_dut: dict[str, list[dict]] = {}
    for g in groups:
        by_dut.setdefault(g["dut"], []).append(g)
    # the head of each series, and on its first head how many other generations there are
    place: dict[str, dict] = {}
    for s in model.series_groups(ckts):
        for i, n in enumerate(s["heads"]):
            place[n] = {"head": True, "others": len(s["rest"]) if i == 0 else 0, "unmarked": not s["marked"]}
        for n in s["rest"]:
            place[n] = {"head": False, "others": 0, "unmarked": not s["marked"]}
    # the sets of conditions, by the canonical form of the slots, each with an id
    ids: dict[str, str] = {}
    texts: dict[str, str] = {}
    count: Counter = Counter()
    rows = []
    record_cond: dict[str, str] = {}
    for ckt in ckts:
        card = model.card(ckt)
        sets: dict[str, list[dict]] = {}
        for g in by_dut.get(ckt, []):
            sets.setdefault(cond_key(g.get("conditions")), []).append(g)
        conds = {}
        for key, gs in sets.items():
            cid = ids.setdefault(key, f"c{len(ids)}")
            texts[cid] = conditions_text(gs[0].get("conditions"))
            count[cid] += 1
            values, marks = _cells(model, gs)
            conds[cid] = {"values": values, "marks": marks, "groups": [g["id"] for g in gs]}
            for g in gs:
                for r in g["records"]:
                    record_cond[r] = cid
        p = place.get(ckt, {"head": True, "others": 0, "unmarked": True})
        rows.append({"ckt": ckt, "summary": card.get("summary"), **p,
                     # a library of this instance marks a later generation of its series latest (TOA 7.5)
                     "newer": bool(card.get("newer")), "valid": card.get("valid"),
                     "values": {c["key"]: card.get(c["card"]) for c in FIXED}, "conds": conds})
    # the requirements on each circuit, with the sets of conditions (by id) each holds under: those of
    # the records run from its test, and the set of the same conditions; a set no record of this
    # interface was run under has no id, as the page cannot show it
    for r in rows:
        tg: dict[str, list] = {}
        for q in model.requirements_for(r["ckt"]):
            if not isinstance(q["tbn"], str):
                continue
            cids = {record_cond[x["name"]] for x in q["records"] if x["name"] in record_cond}
            same = ids.get(cond_key(q["conditions"]))
            if same:
                cids.add(same)
            for b in q["requirements"]:
                tg.setdefault(column_key(model, q["tbn"], b["metric"]), []).append(
                    {"min": b["min"], "max": b["max"], "test": q["name"], "plan": q["plan"], "conds": sorted(cids)})
        if tg:
            r["targets"] = tg
    order = sorted(count, key=lambda c: (-count[c], texts[c]))
    fixed = [{k: c[k] for k in ("key", "label", "kind", "hidden") if k in c} for c in FIXED]
    return {"columns": fixed + metrics, "rows": rows,
            "conds": [{"id": c, "text": texts[c], "circuits": count[c]} for c in order]}


meets = planmod.meets
