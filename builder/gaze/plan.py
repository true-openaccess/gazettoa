"""Test plans (type tpl, TOA 15): the tests a plan expands into, each with its combined inputs.

A test plan has named configs and rows of config names. A row is combined from left to right
(rule 1): mappings key by key all the way down, lists joined with exact repeats dropped, single
values the rightmost, and a value written as `null` removes its key; the parameters and options of
the testbench that no config writes take its defaults. A position that holds a list of config
names makes one test for each (rule 2), several such positions their Cartesian product. A test is
named by its configs joined with `/`.

Only the shown is computed here: the plan was checked when it was sealed (15.4), and a plan that
cannot be expanded is shown as it is written. Requirements are bounds `{min, max}` on the metrics of
the testbench, closed, one side unbounded when not written; a Monte Carlo simulation is judged
sample by sample, by the page.
"""

from __future__ import annotations

import copy
import itertools

from .fields import COND, PARAM, REQ, TBN, TPL

MAX_TESTS = 2000    # tests expanded from one plan; the rest are counted, not listed


def _same(key: str):
    """What makes two items of a list the same when lists are joined: models by their `file` and
    optional `section` only, extension fields ignored (15.2 rule 1); any other item as a whole."""
    if key == TPL.MODELS:
        return lambda x: (x.get("file"), "section" in x, x.get("section")) if isinstance(x, dict) else ("", False, repr(x))
    return lambda x: x


def _merge(acc: dict, add: dict) -> dict:
    """Rule 1 for one config onto the combination so far."""
    out = dict(acc)
    for k, v in add.items():
        if v is None:
            out.pop(k, None)
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        elif isinstance(v, dict):
            out[k] = _merge({}, v)
        elif isinstance(v, list):
            same = _same(k)
            joined = list(out[k]) if isinstance(out.get(k), list) else []
            seen = [same(x) for x in joined]
            for x in v:
                if same(x) not in seen:
                    seen.append(same(x))
                    joined.append(copy.deepcopy(x))
            out[k] = joined
        else:
            out[k] = v
    return out


def _defaults(spec) -> dict:
    """The defaults a testbench declares for its parameters or options."""
    out = {}
    for k, x in (spec.items() if isinstance(spec, dict) else ()):
        if isinstance(x, dict) and PARAM.DEFAULT in x and x[PARAM.DEFAULT] is not None:
            out[str(k)] = x[PARAM.DEFAULT]
    return out


def expand(tf: dict | None, tbn_type_file=None) -> dict:
    """The tests of a plan: {"tests": [{name, configs, inputs}], "more": n, "unknown": [config names
    a row uses that are not defined]}. `tbn_type_file(name)` gives the type file of a testbench, for
    its defaults; without it, or when the testbench is not at hand, no default is added."""
    tf = tf if isinstance(tf, dict) else {}
    configs = tf.get(TPL.CONFIGS) if isinstance(tf.get(TPL.CONFIGS), dict) else {}
    rows = tf.get(TPL.TESTS) if isinstance(tf.get(TPL.TESTS), list) else []
    tests: list[dict] = []
    unknown: list[str] = []
    more = 0
    for row in rows:
        if not isinstance(row, list):
            continue
        choices = [[x] if isinstance(x, str) else [y for y in x if isinstance(y, str)] if isinstance(x, list) else [] for x in row]
        for combo in itertools.product(*choices):
            if len(tests) >= MAX_TESTS:
                more += 1
                continue
            inputs: dict = {}
            for c in combo:
                cfg = configs.get(c)
                if not isinstance(cfg, dict):
                    if c not in unknown:
                        unknown.append(c)
                    continue
                inputs = _merge(inputs, cfg)
            t = inputs.get(TPL.TBN)
            tbn = tbn_type_file(t) if tbn_type_file and isinstance(t, str) else None
            if isinstance(tbn, dict):
                # the defaults of the testbench lie at the very bottom
                for slot, spec in ((TPL.PARAMETERS, tbn.get(TBN.PARAMETERS)), (TPL.OPTIONS, tbn.get(TBN.OPTIONS))):
                    d = _defaults(spec)
                    if d:
                        given = inputs.get(slot) if isinstance(inputs.get(slot), dict) else {}
                        inputs[slot] = {**d, **given}
            tests.append({"name": "/".join(combo), "configs": list(combo), "inputs": inputs})
    return {"tests": tests, "more": more, "unknown": unknown}


def conditions_of(inputs: dict) -> dict:
    """The conditions of a combined test, in the slots an evidence record writes them (16.2)."""
    out = {}
    for slot in (COND.PARAMETERS, COND.OPTIONS, COND.MODELS, COND.STATISTICS):
        if inputs.get(slot) is not None:
            out[slot] = inputs[slot]
    return out


def requirements_of(inputs: dict) -> list[dict]:
    """The requirements of a combined test: [{metric, min, max}], in the order written; an entry
    with neither bound is left out."""
    req = inputs.get(TPL.REQUIREMENTS)
    out = []
    for metric, b in (req.items() if isinstance(req, dict) else ()):
        if not isinstance(b, dict):
            continue
        lo, hi = _num(b.get(REQ.MIN)), _num(b.get(REQ.MAX))
        if lo is None and hi is None:
            continue
        out.append({"metric": str(metric), "min": lo, "max": hi})
    return out


def _num(v) -> float | None:
    if isinstance(v, bool):
        return None
    return float(v) if isinstance(v, (int, float)) else None


def meets(req: dict, value: float) -> bool:
    """Whether a value meets a requirement: a closed interval, a bound equal to the value met."""
    return (req["min"] is None or value >= req["min"]) and (req["max"] is None or value <= req["max"])
