"""Tests of the builder. Run from gaze/: python -m unittest discover -s tests

tests/data/examples-index/ is what `toa index` (index format 4, TOA 0.2) wrote for the small
examples of toa (toa/examples/ in the toa repository) and the demo library of Gazettoa
(scripts/demo/), indexed twice, the second run after the copy of day 2, as scripts/examples.py
builds them: `python scripts/examples.py --test-data`. The times of the index are those of its
runs; the tests read them from it. tests/data/demo-names.json is the object name each draft of the
demo got.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

GAZE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(GAZE / "builder"))

from gaze import commits as commitmod  # noqa: E402
from gaze import config, fields, plan, repro  # noqa: E402
from gaze import selection as selmod  # noqa: E402
from gaze import symbols as symmod  # noqa: E402
from gaze.build import build  # noqa: E402
from gaze.index import Index, IndexError_, read, shard_of  # noqa: E402
from gaze.views import Model  # noqa: E402

DATA = GAZE / "tests" / "data" / "examples-index"


def load(path: Path):
    return json.loads(path.read_bytes().decode("utf-8"))


DEMO = load(GAZE / "tests" / "data" / "demo-names.json")

# the small examples of toa
IFC_SA = "ifc_525dcfcb6929c1ed61bc8a7763dd8632eed740eb"      # strongarm-comp
IFC_DL = "ifc_afe8e160fd6d950d8b1523099bab2640b4526e25"      # dyn-latch-cmp
CKT_RAZAVI = "ckt_2aed8d24c82b6fba5ae70c1569b84b42f3bc342e"
CKT_WRAP1 = "ckt_2ae5b68c15ab6ad54291fff4283c5516c96c242c"
CKT_WRAP2 = "ckt_756c231d9f746f851e7c2974351c6d1f58a13fe0"
CKT_LOWKICK = "ckt_2aead77421e6db56990f86ce42808f7e7a063cde"
CKT_LEE1 = "ckt_6ccf38f6d97ee6908763b83eac18e74521b1fafd"     # removed: a removal record only
CKT_LEE2 = "ckt_32f0677da570d11605bfc8af17b78ef37775b955"
TBN = "tbn_35e15e044ae7968ccd79b466e782f2b2d3b97322"
TPL = "tpl_312329eab288c57963c86e7cf8804f581730f2e5"
EVD = "evd_a8684eab2982f9efb33424247e38a9f2fed2d5b3"     # alice's record: no test of a plan
DOC = "doc_1031251b0d54bb35c081d71fa09dcc2f33825aaf"
LIB_OFFICIAL = "lib_765ea1552a1287d1f5d404d607adff37cbaa30d4"
# the demo of Gazettoa
INV, BUF2, INV_ALT = DEMO["ifc_draft-inv"], DEMO["ifc_draft-buf2"], DEMO["ifc_draft-inv-alt"]
ADP = DEMO["adp_draft-inv-alt"]
CMOS, CMOS2, CMOS_X2, CMOS_LP, CMOS_COPY = (DEMO[f"ckt_draft-{x}"] for x in ("cmos", "cmos-2", "cmos-x2", "cmos-lp", "cmos-copy"))
TWO_INV = DEMO["ckt_draft-two-inv"]
CHAR, DELAY, PLAN = DEMO["tbn_draft-inv-char"], DEMO["tbn_draft-buf2-delay"], DEMO["tpl_draft-inv-char"]
REC_A, REC_B, REC_LOW = DEMO["evd_draft-cmos-a"], DEMO["evd_draft-cmos-b"], DEMO["evd_draft-cmos-low"]
REC_X2, REC_LP, REC_BUF = DEMO["evd_draft-cmos-x2"], DEMO["evd_draft-cmos-lp"], DEMO["evd_draft-two-inv"]
MC_A, MC_B = DEMO["evd_draft-cmos-mc"], DEMO["evd_draft-cmos-mc-b"]
LIB_DEMO = DEMO["lib_draft-demo"]
# when the index first saw the objects of day 1 and the copy of day 2: the times of its two runs
DAY1 = load(DATA / "objects" / CMOS[4:6] / f"{CMOS}.json")["first_seen"]
DAY2 = load(DATA / "objects" / CMOS_COPY[4:6] / f"{CMOS_COPY}.json")["first_seen"]


def obj_file(site: Path, name: str) -> Path:
    return site / "data" / "obj" / name.split("_")[1][:2] / f"{name}.json"


def model(idx=None) -> Model:
    return Model(idx or read(DATA), config.Config())


def edited(dst: Path, change) -> Path:
    """The test index copied to dst, each object file passed through change(o) (which may return None to drop it)."""
    shutil.copytree(DATA, dst)
    for f in (dst / "objects").glob("*/*.json"):
        o = change(load(f))
        if o is None:
            f.unlink()
        else:
            f.write_bytes(json.dumps(o).encode("utf-8"))
    return dst


def with_address(dst: Path, key: str, address: str) -> None:
    """Give a library of the index at dst another address."""
    meta = load(dst / "index.json")
    for lib in meta["libraries"]:
        if lib["key"] == key:
            lib["address"] = address
    (dst / "index.json").write_bytes(json.dumps(meta).encode("utf-8"))
    rec = load(dst / "libraries" / f"{key}.json")
    rec["address"] = address
    (dst / "libraries" / f"{key}.json").write_bytes(json.dumps(rec).encode("utf-8"))


class TempDir(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.instance = self.dir / "instance"
        self.instance.mkdir()

    def tearDown(self):
        self.tmp.cleanup()


# ================================================================ configuration

class YamlSubset(unittest.TestCase):
    def test_reads_mappings_scalars_and_comments(self):
        d = config.parse_yaml_subset(
            "schema: gaze/instance/1   # the format\n"
            "title: \"A # in quotes\"\n"
            "count: 3\nratio: 0.5\non: true\nnothing: ~\n"
            "hosts:\n  git.example.org:\n    raw: 'https://git.example.org/{repo}/raw/{commit}/{path}'\n"
            "libraries:\n  lee: {raw: copy}\n")
        self.assertEqual(d["schema"], "gaze/instance/1")
        self.assertEqual(d["title"], "A # in quotes")
        self.assertEqual((d["count"], d["ratio"], d["on"], d["nothing"]), (3, 0.5, True, None))
        self.assertEqual(d["hosts"]["git.example.org"]["raw"], "https://git.example.org/{repo}/raw/{commit}/{path}")
        self.assertEqual(d["libraries"], {"lee": {"raw": "copy"}})

    def test_refuses_what_it_does_not_read(self):
        for text in ("a:\n  - x\n", "a:\n\tb: 1\n", "a: [1, 2]\n", "a: 1\na: 2\n", "just text\n"):
            with self.subTest(text=text), self.assertRaises(config.ConfigError):
                config.parse_yaml_subset(text)


class Config(unittest.TestCase):
    def test_site_url_from_actions_in_a_fork(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "someone/gazettoa", "GITHUB_SERVER_URL": "https://github.com"}):
            cfg = config.load(Path(d))
        self.assertEqual(cfg.site_url, "https://someone.github.io/gazettoa/")
        self.assertEqual(cfg.repository, "https://github.com/someone/gazettoa")

    def test_gaze_yaml_overrides_and_checks(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "gaze.yaml").write_bytes(b"title: Ours\nsite_url: https://x.example/g\nlibraries:\n  lee: {raw: copy}\n")
            with mock.patch.dict(os.environ, {}, clear=True):
                cfg = config.load(Path(d))
            self.assertEqual((cfg.title, cfg.site_url, cfg.library_raw_mode("lee"), cfg.library_raw_mode("x")), ("Ours", "https://x.example/g/", "copy", "url"))
            (Path(d) / "gaze.yaml").write_bytes(b"titel: typo\n")
            with self.assertRaises(config.ConfigError):
                config.load(Path(d))

    def test_toa_site_is_an_address_on_the_web(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(config.load(Path(d)).toa_site, "")   # left out: no link on the home page
            (Path(d) / "gaze.yaml").write_bytes(b"toa_site: https://x.example/toa/\n")
            self.assertEqual(config.load(Path(d)).toa_site, "https://x.example/toa/")
            for bad in (b"toa_site: javascript:alert(1)\n", b"toa_site: x.example/toa\n", b"toa_site: 3\n"):
                (Path(d) / "gaze.yaml").write_bytes(bad)
                with self.subTest(text=bad), self.assertRaises(config.ConfigError):
                    config.load(Path(d))

    def test_addresses(self):
        self.assertEqual(config.split_address("https://github.com/a/b.git"), ("github.com", "a/b"))
        self.assertEqual(config.split_address("git@github.com:a/b.git"), ("github.com", "a/b"))
        self.assertEqual(config.split_address("ssh://git@gitlab.com/g/s/p"), ("gitlab.com", "g/s/p"))
        self.assertIsNone(config.split_address("file:///tmp/x"))
        raw, web = config.library_templates(config.Config(), "https://github.com/a/b")
        self.assertEqual(config.fill(raw, "", "main", "ckt_1"), "https://raw.githubusercontent.com/a/b/main/ckt_1")
        self.assertIsNone(config.library_templates(config.Config(), "https://example.org/a/b.git"))

    def test_no_organisation_is_written_into_the_code(self):
        # the official instance's name lives only in its configuration, never in the code a fork runs
        files = [*(GAZE / "builder").rglob("*.py"), *(GAZE / "web").rglob("*.js"), GAZE / "web" / "index.html"]
        for f in files:
            with self.subTest(file=f.name):
                # the organisation is lower case; the standard's own name, True-OpenAccess, may appear in text
                self.assertNotIn("true-openaccess", f.read_text(encoding="utf-8"))

    def test_the_workspace_list_of_the_instance_is_of_toa_0_2(self):
        head = (GAZE / "instance" / "workspace.source.jsonl").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(json.loads(head), {"toa": "source/2"})


# ================================================================ the index

class IndexReading(unittest.TestCase):
    def test_reads_format_4(self):
        idx = read(DATA)
        self.assertEqual(idx.meta["toa-index"], 4)
        self.assertEqual(idx.meta["standard"], "0.2")
        self.assertEqual([lib["key"] for lib in idx.libraries], ["official", "lee", "alice", "official-chen", "gaze-demo"])
        self.assertEqual(len(idx.objects), 35)
        self.assertFalse(idx.objects[CKT_LEE1]["present"])

    def test_stops_on_another_version(self):
        for version in (2, 3, 5):
            with tempfile.TemporaryDirectory() as d:
                shutil.copytree(DATA, Path(d) / "i")
                head = load(Path(d) / "i" / "index.json")
                head["toa-index"] = version
                (Path(d) / "i" / "index.json").write_bytes(json.dumps(head).encode())
                with self.subTest(version=version), self.assertRaisesRegex(IndexError_, "format 4"):
                    read(Path(d) / "i")

    def test_no_commit_is_read(self):
        # format 4 reads no commits (decision B50): no key of the index names one
        idx = read(DATA)
        for lib in idx.libraries:
            self.assertFalse({"commit", "date", "previous"} & set(lib), lib["key"])
        for o in idx.objects.values():
            self.assertNotIn("first", o)
            for loc in o.get("locations") or []:
                self.assertFalse({"first_commit", "first_date", "first_signature"} & set(loc))
                self.assertTrue(all(set(n) == {"file", "size", "text"} for n in loc["notes"]))
            for r in o.get("removals") or []:
                self.assertFalse({"commit", "date"} & set(r))


# ================================================================ names

class Names(unittest.TestCase):
    def setUp(self):
        self.m = model()

    def test_readable_names_are_the_labels_libraries_give(self):
        d = self.m.display
        self.assertEqual(d(IFC_SA), "strongarm-comp")
        self.assertEqual(d(CKT_WRAP2), "strongarm-comp/wrap-lee.g2")
        self.assertEqual(d(TBN), "strongarm-comp/offset.g1")
        self.assertEqual(d(TPL), "strongarm-comp/signoff.g1")
        self.assertEqual(d(EVD), "strongarm-comp/20261110T1200Z-wrap-off")
        self.assertEqual(d(DOC), "strongarm-comp/kickback")
        self.assertEqual(d(LIB_OFFICIAL), "official.g1")
        self.assertEqual(d(CMOS2), "inv/cmos.g2")
        self.assertEqual(d(ADP), "inv/inv-alt")
        # a name a library removed: the label of its removal record
        self.assertEqual(d(CKT_LEE1), "dyn-latch-cmp/lee.g1")

    def test_without_a_label_what_the_type_specifications_suggest(self):
        def unlabelled(o):
            for loc in o.get("locations") or []:
                loc["label"] = None
            return o
        with tempfile.TemporaryDirectory() as t:
            m = model(read(edited(Path(t) / "i", unlabelled)))
            self.assertEqual(m.display(IFC_SA), "strongarm-comp")                 # the module
            self.assertEqual(m.display(CKT_WRAP2), f"strongarm-comp/{CKT_WRAP2[:12]}.g2")
            self.assertEqual(m.display(EVD), f"strongarm-comp/{EVD[:12]}")
            self.assertEqual(m.display(DOC), "Less kickback in a StrongARM comparator")   # its title
            self.assertEqual(m.display(LIB_OFFICIAL), "The official sample library, November 2026")

    def test_the_interface_each_type_belongs_to(self):
        i = self.m.ifc_of
        self.assertEqual([i(x) for x in (IFC_SA, CKT_RAZAVI, TBN, TPL, EVD, DOC)], [IFC_SA] * 6)
        self.assertEqual(i(ADP), INV)                 # the first of the two it maps
        self.assertIsNone(i(LIB_OFFICIAL))
        self.assertEqual(i(REC_BUF), BUF2)            # the interface of its circuit tested
        self.assertEqual(self.m.module(INV_ALT), "inv-alt")

    def test_the_generation_is_the_length_of_the_history_plus_one(self):
        g = lambda n: self.m.card(n)["generation"]
        self.assertEqual((g(CKT_WRAP1), g(CKT_WRAP2), g(CKT_LEE2), g(CMOS2), g(CMOS_X2)), (1, 2, 2, 2, 1))
        # a series is the objects linked along base: a variant that names cmos in references starts its own
        self.assertEqual(self.m.series(CKT_WRAP2), CKT_WRAP1)
        self.assertEqual(self.m.series(CMOS2), CMOS)
        self.assertEqual(self.m.series(CMOS_X2), CMOS_X2)
        self.assertEqual(self.m.design(CMOS2), "inv/cmos")

    def test_the_types_are_those_of_toa_0_2(self):
        self.assertEqual(fields.TYPES, ("ifc", "ckt", "tbn", "tpl", "evd", "adp", "doc", "lib"))
        self.assertEqual({self.m.card(n)["prefix"] for n in (INV, CMOS, CHAR, PLAN, REC_A, ADP, DOC, LIB_DEMO)}, set(fields.TYPES))
        js = (GAZE / "web" / "assets" / "core.js").read_text(encoding="utf-8")
        self.assertIn('TYPE_ORDER = ["ifc", "ckt", "tbn", "tpl", "evd", "adp", "doc", "lib"]', js)


class LatestMarks(unittest.TestCase):
    def setUp(self):
        self.m = model()

    def test_newer_versions_are_the_index_s(self):
        self.assertEqual(self.m.newer(CKT_WRAP1), [{"name": CKT_WRAP2, "libraries": ["alice"], "together": ["alice"], "dependencies_changed": False}])
        self.assertEqual([n["name"] for n in self.m.newer(CMOS)], [CMOS2])
        self.assertEqual(self.m.newer(CMOS_X2), [])          # references, not base: not a newer version
        self.assertEqual(self.m.card(CMOS)["latest"], [])
        self.assertEqual(self.m.card(CMOS2)["latest"], ["gaze-demo"])

    def test_series_show_the_marked_generations_and_fold_the_rest(self):
        groups = {g["series"]: g for g in self.m.series_groups(self.m.members(INV)["ckt"])}
        self.assertEqual((groups[CMOS]["heads"], groups[CMOS]["rest"], groups[CMOS]["marked"]), ([CMOS2], [CMOS], True))
        # an unmarked series of its own: its newest generation
        self.assertEqual((groups[CMOS_COPY]["heads"], groups[CMOS_COPY]["marked"]), ([CMOS_COPY], False))
        self.assertEqual(groups[CMOS]["name"], "inv/cmos")

    def test_newer_preserves_tristate_dependencies_changed_and_removed_entry_points(self):
        # 3b: confirmed removal record without old manifest emits dependencies_changed: null;
        # builder and offline JSON must preserve True / False / None and remain compatible with old boolean indexes
        p_removed = "tpl_" + "a" * 40
        p_changed = "tpl_" + "b" * 40
        p_same = "tpl_" + "c" * 40
        p_missing_key = "tpl_" + "d" * 40
        succ = "tpl_" + "e" * 40
        lib_obj = "lib_" + "f" * 40

        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        inst = d / "instance"
        inst.mkdir()
        (inst / "workspace.source.jsonl").write_bytes(b'{"toa": "source/2"}\n')
        idx_dir = d / "index"
        (idx_dir / "libraries").mkdir(parents=True)
        lib_rec = {
            "key": "official", "branch": "main", "address": "https://example.org/official.git",
            "objects": [p_changed, p_same, p_missing_key, succ, lib_obj],
            "removed": [p_removed], "includes": [], "problems": [],
        }
        (idx_dir / "libraries" / "official.json").write_bytes((json.dumps(lib_rec) + "\n").encode("utf-8"))
        (idx_dir / "index.json").write_bytes((json.dumps({
            "toa-index": 4, "tool": "toa 0.2.2", "standard": "0.2", "built": DAY1,
            "libraries": [{"key": "official", "branch": "main", "address": "https://example.org/official.git"}],
        }) + "\n").encode("utf-8"))
        objs = {
            p_removed: {
                "toa-index": 4, "name": p_removed, "prefix": "tpl", "present": False, "first_seen": DAY1,
                "history": {"listed": []},
                "removals": [{"library": "official", "path": f"tpl/{p_removed}.removed.json", "first_seen": DAY2,
                              "valid": True, "confirmed": True,
                              "record": {"toa": "removed/2", "object": p_removed, "label": "old-plan.g1", "reason": "replaced"}}],
                "depended_by": [{"name": lib_obj, "at": "toa.yaml:dependencies/toa/0"}],
                "referenced_by": [], "base_by": [succ],
                "newer": [{"name": succ, "marked_by": ["official"], "together": [], "dependencies_changed": None}],
            },
            p_changed: {
                "toa-index": 4, "name": p_changed, "prefix": "tpl", "present": True, "valid": True, "first_seen": DAY1,
                "manifest": {"toa": 1, "type": "tpl", "title": "changed deps"}, "type_file": {"configs": {}, "tests": []},
                "locations": [{"library": "official", "path": p_changed, "first_seen": DAY1, "label": "plan-changed.g1"}],
                "newer": [{"name": succ, "marked_by": ["official"], "together": ["official"], "dependencies_changed": True}],
            },
            p_same: {
                "toa-index": 4, "name": p_same, "prefix": "tpl", "present": True, "valid": True, "first_seen": DAY1,
                "manifest": {"toa": 1, "type": "tpl", "title": "same deps"}, "type_file": {"configs": {}, "tests": []},
                "locations": [{"library": "official", "path": p_same, "first_seen": DAY1, "label": "plan-same.g1"}],
                "newer": [{"name": succ, "marked_by": ["official"], "together": ["official"], "dependencies_changed": False}],
            },
            p_missing_key: {
                "toa-index": 4, "name": p_missing_key, "prefix": "tpl", "present": True, "valid": True, "first_seen": DAY1,
                "manifest": {"toa": 1, "type": "tpl", "title": "omitted key"}, "type_file": {"configs": {}, "tests": []},
                "locations": [{"library": "official", "path": p_missing_key, "first_seen": DAY1, "label": "plan-omit.g1"}],
                "newer": [{"name": succ, "marked_by": ["official"], "together": ["official"]}],
            },
            succ: {
                "toa-index": 4, "name": succ, "prefix": "tpl", "present": True, "valid": True, "first_seen": DAY2,
                "manifest": {"toa": 1, "type": "tpl", "title": "new plan", "base": p_removed},
                "type_file": {"configs": {}, "tests": []},
                "base": [p_removed],
                "history": {"listed": [p_removed], "verified": [p_removed], "declared": [], "state": "verified", "generation": 2},
                "locations": [{"library": "official", "path": succ, "first_seen": DAY2, "label": "new-plan.g2", "latest": True}],
            },
            lib_obj: {
                "toa-index": 4, "name": lib_obj, "prefix": "lib", "present": True, "valid": True, "first_seen": DAY1,
                "manifest": {"toa": 1, "type": "lib", "title": "release", "dependencies": {"toa": [p_removed]}},
                "type_file": {"members": {}},
                "locations": [{"library": "official", "path": lib_obj, "first_seen": DAY1, "label": "rel.g1"}],
            },
        }
        for name, o in objs.items():
            p = idx_dir / "objects" / shard_of(name) / f"{name}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes((json.dumps(o) + "\n").encode("utf-8"))

        m = Model(read(idx_dir), config.Config())
        self.assertIsNone(m.newer(p_removed)[0]["dependencies_changed"])
        self.assertIs(m.newer(p_changed)[0]["dependencies_changed"], True)
        self.assertIs(m.newer(p_same)[0]["dependencies_changed"], False)
        self.assertIsNone(m.newer(p_missing_key)[0]["dependencies_changed"])

        out = d / "site"
        build(inst, idx_dir, out, built=DAY2, offline=True)

        v_rem = load(obj_file(out, p_removed))
        self.assertFalse(v_rem["present"])
        self.assertEqual(v_rem["removals"][0]["confirmed"], True)
        self.assertEqual(v_rem["newer"], [{"name": succ, "libraries": ["official"], "together": [], "dependencies_changed": None}])
        self.assertIn(succ, v_rem["names"])
        self.assertIs(load(obj_file(out, p_changed))["newer"][0]["dependencies_changed"], True)
        self.assertIs(load(obj_file(out, p_same))["newer"][0]["dependencies_changed"], False)
        self.assertIsNone(load(obj_file(out, p_missing_key))["newer"][0]["dependencies_changed"])

        # removed object is reachable from the library page's removed table, search.json, and downstream/successor pages
        lib_page = load(out / "data" / "lib" / "official.json")
        self.assertEqual([r["name"] for r in lib_page["removed_objects"]], [p_removed])
        search = load(out / "data" / "search.json")
        self.assertTrue(any(e["n"] == p_removed and e["x"] == 0 for e in search))
        self.assertIn(p_removed, load(obj_file(out, succ))["names"])
        self.assertIn(p_removed, load(obj_file(out, lib_obj))["names"])

        # interop with the real CLI 3b index excerpt: confirmed removal keeps newer with dependencies_changed: null;
        # unconfirmed removal control keeps newer: []
        c_old = "ckt_9a3840bea7b49001fd86ff6475708ccb51d07d49"
        c_new = "ckt_e623954d265336f9c50a12616dd0351bc0b5aaf1"
        c_unconf = "ckt_" + "9" * 40
        cli_idx = Index(
            root=Path("."), meta={},
            libraries=[{"key": "mine", "branch": "main", "address": "https://example.org/mine.git",
                        "objects": [c_new], "removed": [c_old, c_unconf]}],
            objects={
                c_old: {
                    "name": c_old, "prefix": "ckt", "present": False, "first_seen": DAY1,
                    "removals": [{"library": "mine", "path": f"ckt/{c_old}.removed.json", "first_seen": DAY2,
                                  "valid": True, "confirmed": True, "record": {"toa": "removed/2", "object": c_old}}],
                    "newer": [{"name": c_new, "marked_by": ["mine"], "together": [], "dependencies_changed": None}],
                },
                c_unconf: {
                    "name": c_unconf, "prefix": "ckt", "present": False, "first_seen": DAY2,
                    "removals": [{"library": "mine", "path": f"ckt/{c_unconf}.removed.json", "first_seen": DAY2,
                                  "valid": True, "confirmed": False, "record": {"toa": "removed/2", "object": c_unconf}}],
                    "newer": [],
                },
                c_new: {
                    "name": c_new, "prefix": "ckt", "present": True, "valid": True, "first_seen": DAY2,
                    "manifest": {"toa": 1, "type": "ckt", "title": "new"}, "type_file": {},
                    "locations": [{"library": "mine", "path": c_new, "first_seen": DAY2, "latest": True}],
                },
            },
        )
        cm = Model(cli_idx, config.Config())
        vc = cm.view(c_old, {}, {})
        self.assertEqual(vc["newer"], [{"name": c_new, "libraries": ["mine"], "together": [], "dependencies_changed": None}])
        self.assertIn(c_new, vc["names"])
        self.assertEqual(cm.view(c_unconf, {}, {})["newer"], [])


class Members(unittest.TestCase):
    def setUp(self):
        self.m = model()

    def test_what_belongs_to_an_interface(self):
        mb = self.m.members(IFC_SA)
        self.assertEqual(set(mb["ckt"]), {CKT_RAZAVI, CKT_WRAP1, CKT_WRAP2, CKT_LOWKICK})
        self.assertEqual((mb["tbn"], mb["tpl"], mb["doc"], mb["adp"]), ([TBN], [TPL], [DOC], []))
        inv = self.m.members(INV)
        self.assertEqual(set(inv["ckt"]), {CMOS, CMOS2, CMOS_X2, CMOS_LP, CMOS_COPY})
        self.assertEqual((inv["tbn"], inv["tpl"], inv["adp"]), ([CHAR], [PLAN], [ADP]))
        # a circuit that uses cmos is not a circuit of inv
        self.assertEqual(self.m.members(BUF2)["ckt"], [TWO_INV])

    def test_compatible_interfaces_through_adapters(self):
        self.assertEqual(self.m.adapters(INV), [{"adp": ADP, "other": INV_ALT}])
        self.assertEqual(self.m.adapters(INV_ALT), [{"adp": ADP, "other": INV}])
        v = self.m.view(ADP, {}, {})
        self.assertEqual((v["kind"], v["ifcs"], v["pins_same"]), ("ifc", [INV, INV_ALT], False))
        self.assertIn({"a": "y", "b": "out"}, v["pins"])

    def test_the_records_of_a_circuit_and_of_a_testbench(self):
        self.assertEqual(set(self.m.records_of(CMOS, "dut")), {REC_A, REC_B, REC_LOW, MC_A, MC_B})
        self.assertEqual(set(self.m.records_of(CHAR, "tbn")), {REC_A, REC_B, REC_LOW, REC_X2, REC_LP, MC_A, MC_B})

    def test_a_frozen_library_lists_its_dependencies_by_the_groups_of_lib_yaml(self):
        mb = self.m.lib_members(LIB_OFFICIAL)
        self.assertEqual(mb["count"], 4)
        self.assertEqual([g["group"] for g in mb["groups"]], ["strongarm-comp"])
        self.assertIn({"object": CKT_RAZAVI, "label": "strongarm-comp/razavi.g1"}, mb["groups"][0]["members"])
        demo = self.m.lib_members(LIB_DEMO)
        self.assertEqual((demo["count"], [g["group"] for g in demo["groups"]]), (12, ["inv", "buf2"]))

    def test_the_relations_of_a_manifest(self):
        v = self.m.view(CMOS_X2, {}, {})
        self.assertEqual([r["object"] for r in v["dependencies"]], [INV])
        self.assertEqual(v["references_toa"], [{"object": CMOS, "note": "the same circuit with transistors twice as wide"}])
        self.assertEqual(v["file_dependencies"], [{"file": "demo-devices.spice", "match": ["Gazettoa demo devices 1.0"], "sha256": None, "note": None}])
        self.assertEqual({r["name"] for r in self.m.view(CMOS, {}, {})["referenced_by"]}, {CMOS_X2, CMOS_LP})


# ================================================================ test plans

class Plans(unittest.TestCase):
    TBN = {"parameters": {"vdd": {"description": "supply", "default": 1.8}, "vcm": {"description": "common mode"}},
           "options": {"temp": {"description": "temperature", "default": 27}}}

    def expand(self, configs, tests):
        return plan.expand({"configs": configs, "tests": tests}, lambda n: self.TBN if n == "tbn_x" else {})

    def test_rule_1_combines_from_left_to_right(self):
        t = self.expand({
            "a": {"tbn": "tbn_x", "dut": "ckt_1", "parameters": {"vdd": 0.9, "vcm": 0.1}, "models": [{"file": "m", "section": "tt"}],
                  "requirements": {"offset": {"min": -1, "max": 2}}},
            "b": {"parameters": {"vdd": 0.81}, "models": [{"file": "m", "section": "tt"}, {"file": "pex"}],
                  "requirements": {"offset": {"min": None}}, "dut": "ckt_2"},
        }, [["a", "b"]])["tests"]
        self.assertEqual(len(t), 1)
        i = t[0]["inputs"]
        self.assertEqual(t[0]["name"], "a/b")
        self.assertEqual(i["parameters"], {"vdd": 0.81, "vcm": 0.1})                          # key by key
        self.assertEqual(i["models"], [{"file": "m", "section": "tt"}, {"file": "pex"}])       # joined, repeats dropped
        self.assertEqual(i["requirements"], {"offset": {"max": 2}})                            # null removes
        self.assertEqual(i["dut"], "ckt_2")                                                    # the rightmost
        self.assertEqual(i["options"], {"temp": 27})                                           # the testbench's default

    def test_null_empties_and_a_later_config_writes_again(self):
        t = self.expand({"a": {"tbn": "tbn_x", "models": [{"file": "m"}]}, "b": {"models": None}, "c": {"models": [{"file": "n"}]}},
                        [["a", "b", "c"]])["tests"]
        self.assertEqual(t[0]["inputs"]["models"], [{"file": "n"}])

    def test_rule_2_expands_lists_into_their_product(self):
        r = self.expand({k: {} for k in ("t", "x", "y", "p", "q")}, [["t", ["x", "y"], ["p", "q"]], ["t", "zz"]])
        self.assertEqual([x["name"] for x in r["tests"]], ["t/x/p", "t/x/q", "t/y/p", "t/y/q", "t/zz"])
        self.assertEqual(r["unknown"], ["zz"])
        with mock.patch.object(plan, "MAX_TESTS", 3):
            r = self.expand({k: {} for k in ("t", "x", "y", "p", "q")}, [["t", ["x", "y"], ["p", "q"]]])
        self.assertEqual((len(r["tests"]), r["more"]), (3, 1))

    def test_the_plan_vectors_of_the_standard(self):
        # toa/spec/0.2/vectors/plans.json (15.2): the tests each plan expands into, with their inputs
        vectors = GAZE.parent / "toa" / "spec" / "0.2" / "vectors" / "plans.json"
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is not installed, to read the plans of the vectors")
        if not vectors.is_file():
            self.skipTest("the source of toa is not beside gaze/")
        for v in load(vectors)["vectors"]:
            if not v["valid"]:
                continue        # a plan that does not keep 15.4 is shown as written
            d = v["defaults"]
            tbn = {"parameters": {k: {"default": x} for k, x in d.get("parameters", {}).items()},
                   "options": {k: {"default": x} for k, x in d.get("options", {}).items()}}
            got = plan.expand(yaml.safe_load(v["text"]), lambda n: tbn)["tests"]
            with self.subTest(vector=v["id"]):
                self.assertEqual([(t["name"], t["inputs"]) for t in got], [(t["name"], t["input"]) for t in v["tests"]])

    def test_requirements_and_meeting_them(self):
        reqs = plan.requirements_of({"requirements": {"a": {"max": 2}, "b": {"min": 1, "max": 3}, "c": {}, "d": "x"}})
        self.assertEqual(reqs, [{"metric": "a", "min": None, "max": 2.0}, {"metric": "b", "min": 1.0, "max": 3.0}])
        self.assertTrue(plan.meets(reqs[0], 2.0))                  # a bound equal to the value is met
        self.assertFalse(plan.meets(reqs[1], 0.5))

    def test_the_plans_of_the_examples_and_the_demo(self):
        m = model()
        rows = m.plan_rows(TPL)
        self.assertEqual([r["name"] for r in rows], ["offset/tt/cold", "offset/tt/hot", "offset/ss/cold", "offset/ss/hot"])
        self.assertEqual(rows[0]["requirements"], [{"metric": "offset", "min": None, "max": 0.002}])
        # alice's record of her own circuit names no test of the plan (since 16.6, item 5 holds the
        # inputs of a record that names a test to those of the test)
        self.assertEqual(rows[0]["records"], [])
        self.assertIsNone(m.view(EVD, {}, {})["test"])
        demo = {r["name"]: r for r in m.plan_rows(PLAN)}
        self.assertEqual(len(demo), 6)
        low = demo["char/cmos/tt/room/low"]
        self.assertEqual(low["conditions"]["parameters"], {"vdd": 1.2})
        self.assertEqual(low["requirements"], [{"metric": "tpd", "min": None, "max": 7e-11}, {"metric": "power", "min": None, "max": 2e-06}])
        self.assertEqual([(r["name"], r["differs"]) for r in low["records"]], [(REC_LOW, [])])

    def test_the_requirements_on_a_circuit(self):
        req = model().requirements_for(CMOS_X2)
        self.assertEqual([(q["plan"], q["name"]) for q in req], [(PLAN, "char/cmos-x2/tt/room")])
        held = {h["metric"]: (h["value"], h["meets"]) for h in req[0]["records"][0]["held"]}
        self.assertEqual(held, {"tpd": (2.15e-11, True), "power": (8.3e-06, False)})
        v = model().view(REC_X2, {}, {})
        self.assertEqual(v["test"]["plan"], PLAN)
        self.assertEqual([(h["metric"], h["meets"]) for h in v["test"]["held"]], [("tpd", True), ("power", False)])


# ================================================================ reproduction groups (TOA 16.4)

def synthetic(records, tol=None, simulator="44.2"):
    """An index of evidence records of one circuit and testbench: (name, library, value or None, {changes})."""
    dut, tbn = "ckt_" + "1" * 40, "tbn_" + "2" * 40
    libs = sorted({r[1] for r in records})
    objects = {
        tbn: {"name": tbn, "present": True, "valid": True, "manifest": {}, "type_file": {
            "metrics": [{"id": "x", "unit": "V", "tolerance": tol}, {"id": "y", "unit": "V", "tolerance": tol}]}, "locations": []},
        dut: {"name": dut, "present": True, "valid": True, "manifest": {}, "type_file": {"ifc": "ifc_" + "3" * 40}, "locations": []},
    }
    for rec in records:
        name, lib, value = rec[:3]
        more = rec[3] if len(rec) > 3 else {}
        tf = {"kind": "sim", "dut": dut, "tbn": tbn, "conditions": {"parameters": {"vdd": 1.8}},
              "environment": {"simulator": {"name": "ngspice", "version": simulator}},
              "metrics": {} if value is None else {"x": value}}
        tf.update(more)
        objects[name] = {"name": name, "present": True, "valid": True, "manifest": {}, "type_file": tf,
                         "locations": [{"library": lib, "path": name, "first_seen": DAY1}]}
    return Index(root=Path("."), meta={}, libraries=[{"key": k, "address": f"https://h/{k}.git"} for k in libs],
                 objects=objects)


R1, R2, R3, R4 = ("evd_" + c * 40 for c in "abcd")


class Groups(unittest.TestCase):
    def groups(self, idx):
        return repro.build_groups(Model(idx, config.Config()))

    def test_two_repositories_two_names_agreeing(self):
        g = self.groups(synthetic([(R1, "a", 1.0), (R2, "b", 1.02)], {"rel": 0.05}))
        self.assertEqual(len(g), 1)
        self.assertEqual((g[0]["verdict"], g[0]["multi_party"], g[0]["sources"]), ("agree", True, ["https://h/a.git", "https://h/b.git"]))

    def test_disagree_is_a_state_of_its_own(self):
        g = self.groups(synthetic([(R1, "a", 1.0), (R2, "b", 1.2)], {"abs": 0.1}))[0]
        self.assertEqual((g["verdict"], g["disagree"], g["multi_party"]), ("disagree", True, True))
        g = self.groups(synthetic([(R1, "a", 1.0), (R2, "a", 1.2)], {"abs": 0.1}))[0]
        self.assertEqual((g["verdict"], g["multi_party"]), ("disagree", False))

    def test_equality_is_within_tolerance(self):
        # exact binary64 equality on both abs and rel boundaries agrees (14.2, compare.rs)
        g = self.groups(synthetic([(R1, "a", 1.0), (R2, "b", 1.25)], {"abs": 0.25}))[0]
        self.assertEqual((g["metrics"][0]["agree"], g["verdict"]), (True, "agree"))
        g = self.groups(synthetic([(R1, "a", 0.0), (R2, "b", 0.0002)], {"abs": 0.0002}))[0]
        self.assertEqual((g["metrics"][0]["agree"], g["verdict"]), (True, "agree"))
        g = self.groups(synthetic([(R1, "a", 1.0), (R2, "b", 2.0)], {"rel": 0.5}))[0]
        self.assertEqual((g["metrics"][0]["agree"], g["verdict"]), (True, "agree"))

    def test_tolerance_has_no_fixed_slack_and_matches_cli(self):
        # report 5a: 0.0017 V vs 0.0019000000005 V with abs=0.0002 V exceeds by 5e-13 V -> disagree
        g = self.groups(synthetic([(R1, "a", 0.0017), (R2, "b", 0.0019000000005)], {"abs": 0.0002}))[0]
        m = g["metrics"][0]
        self.assertEqual((m["agree"], m["disagree"], g["verdict"], g["disagree"]), (False, True, "disagree", True))
        self.assertEqual(m["tol_value"], 0.0002)
        self.assertGreater(m["spread"], m["tol_value"])
        # slightly below, exact, and slightly above the abs boundary (binary64, matching toa-repo compare.rs)
        self.assertEqual(self.groups(synthetic([(R1, "a", 0.0017), (R2, "b", 0.0018999999999)], {"abs": 0.0002}))[0]["verdict"], "agree")
        self.assertEqual(self.groups(synthetic([(R1, "a", 0.0), (R2, "b", 0.0002)], {"abs": 0.0002}))[0]["verdict"], "agree")
        self.assertEqual(self.groups(synthetic([(R1, "a", 0.0), (R2, "b", 0.0002 + 1e-16)], {"abs": 0.0002}))[0]["verdict"], "disagree")
        # relative tolerance boundary: slightly below, exact, slightly above (within 1e-12 must still disagree)
        self.assertEqual(self.groups(synthetic([(R1, "a", 1.0), (R2, "b", 1.9999999999995)], {"rel": 0.5}))[0]["verdict"], "agree")
        self.assertEqual(self.groups(synthetic([(R1, "a", 1.0), (R2, "b", 2.0)], {"rel": 0.5}))[0]["verdict"], "agree")
        self.assertEqual(self.groups(synthetic([(R1, "a", 1.0), (R2, "b", 2.0000000000005)], {"rel": 0.5}))[0]["verdict"], "disagree")
        # combined abs and rel takes max(abs, rel * max(|a|, |b|))
        self.assertEqual(self.groups(synthetic([(R1, "a", 0.0017), (R2, "b", 0.0019000000005)], {"abs": 0.0002, "rel": 0.01}))[0]["verdict"], "disagree")
        self.assertEqual(self.groups(synthetic([(R1, "a", 0.0017), (R2, "b", 0.0019000000005)], {"abs": 0.0002, "rel": 0.2}))[0]["verdict"], "agree")
        # zero tolerance is exact equality (including integers beyond 2^53 and tiny floats)
        self.assertEqual(self.groups(synthetic([(R1, "a", 1.0), (R2, "b", 1.0)], {"abs": 0}))[0]["verdict"], "agree")
        self.assertEqual(self.groups(synthetic([(R1, "a", 1.0), (R2, "b", 1.0 + 1e-15)], {"abs": 0}))[0]["verdict"], "disagree")
        self.assertEqual(self.groups(synthetic([(R1, "a", 0.0), (R2, "b", 5e-324)], {"abs": 0}))[0]["verdict"], "disagree")
        self.assertEqual(self.groups(synthetic([(R1, "a", 9007199254740993), (R2, "b", 9007199254740992.0)], {"abs": 0.25}))[0]["verdict"], "disagree")
        self.assertEqual(self.groups(synthetic([(R1, "a", 9007199254740993), (R2, "b", 9007199254740992.0)], {"abs": 1.0}))[0]["verdict"], "agree")
        # large finite numbers: half-scaling avoids overflow, matching compare.rs
        self.assertTrue(repro.within(1.7976931348623157e+308, -1.7976931348623157e+308, 0.0, 2.0))
        self.assertFalse(repro.within(1.7976931348623157e+308, -1.7976931348623157e+308, 0.0, 1.0))

    def test_extreme_values_keep_group_json_finite(self):
        high = sys.float_info.max
        for a, b, rel, verdict, med in [
            (high, high, 0.0, "agree", high),
            (-high, high, 1.0, "disagree", 0.0),
            (-high, high, 2.0, "agree", 0.0),
        ]:
            with self.subTest(a=a, b=b, rel=rel):
                group = self.groups(synthetic([(R1, "a", a), (R2, "b", b)], {"rel": rel}))[0]
                json.dumps(group, allow_nan=False)
                self.assertEqual(group["verdict"], verdict)
                self.assertEqual(group["metrics"][0]["median"], med)

    def test_a_metric_only_some_records_give_disagrees(self):
        g = self.groups(synthetic([(R1, "a", 1.0), (R2, "b", None, {"metrics": {"y": 2.0}})], {"abs": 0.1}))[0]
        rows = {r["metric"]: r for r in g["metrics"]}
        self.assertEqual((rows["x"]["missing"], rows["x"]["disagree"]), (1, True))
        self.assertEqual(g["verdict"], "disagree")

    def test_nothing_compared_is_insufficient(self):
        g = self.groups(synthetic([(R1, "a", 1.0), (R2, "b", 1.5)], None))[0]
        self.assertEqual(g["verdict"], "insufficient")                 # no tolerance: nothing compared
        g = self.groups(synthetic([(R1, "a", None), (R2, "b", None)], {"abs": 1}))[0]
        self.assertEqual(g["verdict"], "insufficient")                 # no metric at all
        self.assertIsNone(self.groups(synthetic([(R1, "a", 1.0)], {"abs": 1}))[0]["verdict"])

    def test_the_inputs_of_16_4_make_a_group(self):
        base = [(R1, "a", 1.0)]
        cases = {
            "simulator version": {"environment": {"simulator": {"name": "ngspice", "version": "45"}}},
            "conditions": {"conditions": {"parameters": {"vdd": 1.2}}},
            "probes": {"probes": {"p": "n1"}},
            "adapter": {"adp": "adp_" + "9" * 40},
        }
        for what, change in cases.items():
            with self.subTest(what=what):
                self.assertEqual(len(self.groups(synthetic(base + [(R2, "b", 1.0, change)], {"abs": 1}))), 2)
        # the command line and the record's own test are not inputs
        same = {"environment": {"simulator": {"name": "ngspice", "version": "44.2", "command": "other"}}, "test": "t"}
        self.assertEqual(len(self.groups(synthetic(base + [(R2, "b", 1.0, same)], {"abs": 1}))), 1)

    def test_numbers_are_compared_by_their_exact_values(self):
        # 125 and 125.0 are one number; 9007199254740993 and 9007199254740992.0 are two (16.4)
        same = synthetic([(R1, "a", 1.0, {"conditions": {"options": {"temp": 125}}}),
                          (R2, "b", 1.0, {"conditions": {"options": {"temp": 125.0}}})], {"abs": 1})
        self.assertEqual(len(self.groups(same)), 1)
        two = synthetic([(R1, "a", 1.0, {"conditions": {"parameters": {"n": 9007199254740993}}}),
                         (R2, "b", 1.0, {"conditions": {"parameters": {"n": 9007199254740992.0}}})], {"abs": 1})
        self.assertEqual(len(self.groups(two)), 2)
        self.assertEqual(repro.input_diff({"conditions": {"options": {"temp": 125}}}, {"options": {"temp": 125.0}}), [])

    def test_the_file_dependencies_are_inputs(self):
        idx = synthetic([(R1, "a", 1.0), (R2, "b", 1.0)], {"abs": 1})
        idx.objects[R2]["manifest"] = {"dependencies": {"file": [{"file": "m.lib", "match": ["v2"]}]}}
        self.assertEqual(len(self.groups(idx)), 2)
        idx.objects[R1]["manifest"] = {"dependencies": {"file": [{"file": "m.lib", "match": ["v2"], "note": "another note"}]}}
        self.assertEqual(len(self.groups(idx)), 1)                      # a note is not part of it
        idx.objects[R1]["manifest"]["dependencies"]["file"][0]["sha256"] = "0" * 64
        self.assertEqual(len(self.groups(idx)), 2)                      # its sha256 is
        idx.objects[R2]["manifest"]["dependencies"]["file"][0].update(sha256="0" * 64, later="a key of a later version")
        self.assertEqual(len(self.groups(idx)), 1)                      # only file, match and sha256 are

    def test_a_record_carried_by_a_fork_counts_once(self):
        idx = synthetic([(R1, "a", 1.0), (R2, "b", 1.0)], {"abs": 1})
        # R2 is in b, and also in a fork of b listed first: it counts for the library seen first, b
        idx.objects[R2]["locations"].insert(0, {"library": "fork", "path": R2, "first_seen": DAY2})
        idx.libraries.insert(0, {"key": "fork", "address": "https://h/fork.git"})
        m = Model(idx, config.Config())
        self.assertEqual(repro.record_library(m, idx.objects[R2]), "b")
        # seen at the same time: the library listed first in the workspace list
        idx.objects[R2]["locations"][0]["first_seen"] = DAY1
        self.assertEqual(repro.record_library(Model(idx, config.Config()), idx.objects[R2]), "fork")
        # and this site's own record wins over the index's
        m = Model(idx, config.Config())
        m.seen = {"objects": {R2: {"seen": DAY1, "places": {"fork": DAY2, "b": DAY1}}}, "notes": {}}
        self.assertEqual(repro.record_library(m, idx.objects[R2]), "b")

    def test_multi_party_uses_5_1_address_equivalence(self):
        # report 5b: two branches of the same repository differing by a trailing `/` count as one party
        idx = synthetic([(R1, "alice-main", 0.0017), (R2, "alice-checks", 0.00175)], {"abs": 0.0002})
        idx.libraries = [
            {"key": "alice-main", "branch": "main", "address": "https://example.org/alice.git"},
            {"key": "alice-checks", "branch": "checks", "address": "https://example.org/alice.git/"},
        ]
        g = self.groups(idx)[0]
        self.assertEqual(g["sources"], ["https://example.org/alice.git"])
        self.assertEqual((g["multi_party"], g["metrics"][0]["sources"], g["metrics"][0]["multi_party"]), (False, 1, False))
        self.assertEqual(g["verdict"], "agree")

        # host case and trailing `/` on https and ssh (with user and port) are equivalent (5.1)
        idx.libraries[1]["address"] = "https://Example.ORG/alice.git/"
        g = self.groups(idx)[0]
        self.assertEqual((g["sources"], g["multi_party"]), (["https://example.org/alice.git"], False))
        idx.libraries = [
            {"key": "alice-main", "branch": "main", "address": "ssh://Alice@Example.ORG:22/org/repo.git/"},
            {"key": "alice-checks", "branch": "checks", "address": "ssh://Alice@example.org:22/org/repo.git"},
        ]
        g = self.groups(idx)[0]
        self.assertEqual((g["sources"], g["multi_party"]), (["ssh://Alice@example.org:22/org/repo.git"], False))

        # mc groups follow the same repository equivalence rule
        mc_idx = synthetic([
            (R1, "alice-main", None, {"kind": "mc", "conditions": {"statistics": {"method": "mismatch", "sampling": "lds", "points": 10, "seed": 1, "mode": "batch"}},
                                      "metrics": {"x": {"n": 10, "failed": 0, "mean": 1.0, "sigma": 0.1, "min": 0.9, "max": 1.1}}}),
            (R2, "alice-checks", None, {"kind": "mc", "conditions": {"statistics": {"method": "mismatch", "sampling": "lds", "points": 10, "seed": 1, "mode": "each"}},
                                        "metrics": {"x": {"n": 10, "failed": 0, "mean": 1.0, "sigma": 0.1, "min": 0.9, "max": 1.1}}}),
        ], {"abs": 0.1})
        mc_idx.libraries = [
            {"key": "alice-main", "branch": "main", "address": "https://example.org/alice.git"},
            {"key": "alice-checks", "branch": "checks", "address": "https://Example.ORG/alice.git/"},
        ]
        mg = self.groups(mc_idx)[0]
        self.assertEqual((mg["sources"], mg["multi_party"], mg["metrics"][0]["sources"], mg["metrics"][0]["multi_party"]),
                         (["https://example.org/alice.git"], False, 1, False))

        # path case is significant (5.1) and distinct repositories count as two parties
        idx.libraries = [
            {"key": "alice-main", "branch": "main", "address": "https://example.org/Alice.git"},
            {"key": "alice-checks", "branch": "checks", "address": "https://example.org/alice.git"},
        ]
        g = self.groups(idx)[0]
        self.assertEqual((len(g["sources"]), g["multi_party"], g["metrics"][0]["sources"]), (2, True, 2))
        idx.libraries = [
            {"key": "alice-main", "branch": "main", "address": "https://example.org/alice.git"},
            {"key": "alice-checks", "branch": "checks", "address": "https://example.org/bob.git"},
        ]
        g = self.groups(idx)[0]
        self.assertEqual((g["sources"], g["multi_party"], g["metrics"][0]["sources"], g["metrics"][0]["multi_party"]),
                         (["https://example.org/alice.git", "https://example.org/bob.git"], True, 2, True))

        # duplicate record: the same record object copied across two different repositories counts once
        dup = synthetic([(R1, "alice", 0.0017)], {"abs": 0.0002})
        dup.libraries = [
            {"key": "alice", "branch": "main", "address": "https://example.org/alice.git"},
            {"key": "bob", "branch": "main", "address": "https://example.org/bob.git"},
        ]
        dup.objects[R1]["locations"].append({"library": "bob", "path": R1, "first_seen": DAY2})
        dg = self.groups(dup)[0]
        self.assertEqual((dg["sources"], dg["multi_party"], dg["metrics"][0]["sources"], dg["metrics"][0]["multi_party"]),
                         (["https://example.org/alice.git"], False, 1, False))
        # plus a second record also in alice: R1 still counts for alice, so still 1 party
        dup2 = synthetic([(R1, "alice", 0.0017), (R2, "alice", 0.00175)], {"abs": 0.0002})
        dup2.libraries = [
            {"key": "alice", "branch": "main", "address": "https://example.org/alice.git"},
            {"key": "bob", "branch": "main", "address": "https://example.org/bob.git"},
        ]
        dup2.objects[R1]["locations"].append({"library": "bob", "path": R1, "first_seen": DAY2})
        dg2 = self.groups(dup2)[0]
        self.assertEqual((dg2["sources"], dg2["multi_party"], dg2["metrics"][0]["sources"]),
                         (["https://example.org/alice.git"], False, 1))

    def test_offline_page_data_for_5a_and_5b(self):
        # verify generated data/obj/.../evd_*.json and data/site.json end to end in offline mode
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        inst = d / "instance"
        inst.mkdir()
        (inst / "workspace.source.jsonl").write_bytes(b'{"toa": "source/2"}\n')
        idx_dir = d / "index"
        dut, tbn = "ckt_" + "1" * 40, "tbn_" + "2" * 40
        libs = [
            {"key": "alice-main", "branch": "main", "address": "https://example.org/alice.git", "objects": [dut, tbn, R1], "removed": [], "includes": [], "problems": []},
            {"key": "alice-checks", "branch": "checks", "address": "https://example.org/alice.git/", "objects": [R2], "removed": [], "includes": [], "problems": []},
        ]
        (idx_dir / "libraries").mkdir(parents=True)
        for lib in libs:
            (idx_dir / "libraries" / f"{lib['key']}.json").write_bytes((json.dumps(lib) + "\n").encode("utf-8"))
        (idx_dir / "index.json").write_bytes((json.dumps({
            "toa-index": 4, "tool": "toa 0.2.2", "standard": "0.2", "built": DAY1,
            "libraries": [{"key": l["key"], "branch": l["branch"], "address": l["address"]} for l in libs],
        }) + "\n").encode("utf-8"))
        objs = {
            tbn: {"toa-index": 4, "name": tbn, "prefix": "tbn", "present": True, "valid": True, "first_seen": DAY1,
                  "manifest": {"toa": 1, "type": "tbn", "title": "offset"}, "type_file": {
                      "ifc": "ifc_" + "3" * 40, "metrics": [{"id": "offset", "unit": "V", "better": "lower", "tolerance": {"abs": 0.0002}}]},
                  "locations": [{"library": "alice-main", "path": tbn, "first_seen": DAY1}]},
            dut: {"toa-index": 4, "name": dut, "prefix": "ckt", "present": True, "valid": True, "first_seen": DAY1,
                  "manifest": {"toa": 1, "type": "ckt", "title": "dut"}, "type_file": {"ifc": "ifc_" + "3" * 40},
                  "locations": [{"library": "alice-main", "path": dut, "first_seen": DAY1}]},
            R1: {"toa-index": 4, "name": R1, "prefix": "evd", "present": True, "valid": True, "first_seen": DAY1,
                 "manifest": {"toa": 1, "type": "evd", "title": "r1"}, "type_file": {
                     "kind": "sim", "dut": dut, "tbn": tbn, "conditions": {"parameters": {"vdd": 1.8}},
                     "environment": {"simulator": {"name": "ngspice", "version": "44.2"}}, "metrics": {"offset": 0.0017}},
                 "locations": [{"library": "alice-main", "path": R1, "first_seen": DAY1}]},
            R2: {"toa-index": 4, "name": R2, "prefix": "evd", "present": True, "valid": True, "first_seen": DAY1,
                 "manifest": {"toa": 1, "type": "evd", "title": "r2"}, "type_file": {
                     "kind": "sim", "dut": dut, "tbn": tbn, "conditions": {"parameters": {"vdd": 1.8}},
                     "environment": {"simulator": {"name": "ngspice", "version": "44.2"}}, "metrics": {"offset": 0.0019000000005}},
                 "locations": [{"library": "alice-checks", "path": R2, "first_seen": DAY1}]},
        }
        for name, o in objs.items():
            p = idx_dir / "objects" / shard_of(name) / f"{name}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes((json.dumps(o) + "\n").encode("utf-8"))
        out = d / "site"
        build(inst, idx_dir, out, built=DAY2, offline=True)
        for rec in (R1, R2):
            v = load(obj_file(out, rec))
            g = v["group"]
            m = g["metrics"][0]
            self.assertEqual((m["agree"], m["disagree"], g["verdict"], g["disagree"]), (False, True, "disagree", True))
            self.assertEqual((g["sources"], g["multi_party"], m["sources"], m["multi_party"]),
                             (["https://example.org/alice.git"], False, 1, False))
        site = load(out / "data" / "site.json")
        self.assertEqual((site["counts"]["groups"], site["counts"]["disagree"], site["counts"]["multi_party"]), (1, 1, 0))

    def test_the_demo(self):
        groups = self.groups(read(DATA))
        g = next(x for x in groups if REC_A in x["records"])
        self.assertEqual(g["records"], sorted([REC_A, REC_B]))
        rows = {r["metric"]: r for r in g["metrics"]}
        self.assertEqual((rows["tpd"]["agree"], rows["power"]["agree"], g["verdict"]), (True, False, "disagree"))
        mc = next(x for x in groups if MC_A in x["records"])
        self.assertEqual((mc["kind"], sorted(mc["records"]), mc["verdict"]), ("mc", sorted([MC_A, MC_B]), None))
        self.assertTrue(all(x["kind"] == "sim" for x in groups if MC_A not in x["records"]))
        ids = [x["id"] for x in groups]
        self.assertEqual(ids, [x["id"] for x in self.groups(read(DATA))])     # stable

    def test_conditions_in_one_line(self):
        c = {"models": [{"file": "m", "section": "tt"}], "parameters": {"vdd": 1.8}, "options": {"temp": 27},
             "statistics": {"method": "mismatch", "sampling": "lds", "points": 200, "seed": 1, "first": 3, "last": 9, "mode": "each"}}
        self.assertEqual(repro.conditions_text(c), "tt vdd=1.8 temp=27 MC mismatch lds points=200 seed=1")


class MonteCarlo(unittest.TestCase):
    def test_the_page_of_a_record(self):
        m = model()
        groups = repro.build_groups(m)
        by = {r: g for g in groups for r in g["records"]}
        v = m.view(MC_B, by, {})
        self.assertEqual(v["kind"], "mc")
        runs = {x["name"]: x for x in v["runs"]}
        self.assertEqual(set(runs), {MC_A, MC_B})
        self.assertEqual({k: runs[MC_B][k] for k in ("first", "last", "points", "mode", "samples")},
                         {"first": 11, "last": 20, "points": 20, "mode": "each", "samples": "evidence/samples.csv"})
        self.assertEqual(runs[MC_A]["stats"]["tpd"]["n"], 19)
        self.assertEqual(v["others"], [])
        self.assertEqual(v["test"]["requirements"], [{"metric": "tpd", "min": None, "max": 4e-11}, {"metric": "power", "min": None, "max": 5e-06}])
        self.assertNotIn("held", v["test"])                     # held against the samples on the page

    def test_the_table_leaves_monte_carlo_out(self):
        m = model()
        groups = repro.build_groups(m)
        mb = m.members(INV)
        sel = selmod.build(m, mb["ckt"], mb["tbn"], [g for g in groups if g["dut"] in mb["ckt"]])
        self.assertTrue(all("MC" not in c["text"] for c in sel["conds"]))


# ================================================================ the table of an interface

class Selection(unittest.TestCase):
    def test_the_circuits_of_inv(self):
        m = model()
        groups = repro.build_groups(m)
        mb = m.members(INV)
        sel = selmod.build(m, mb["ckt"], mb["tbn"], [g for g in groups if g["dut"] in mb["ckt"]])
        keys = [c["key"] for c in sel["columns"]]
        self.assertEqual(keys[:len(selmod.FIXED)], [c["key"] for c in selmod.FIXED])
        tpd = f"{CHAR}:tpd"
        self.assertIn(tpd, keys)
        col = next(c for c in sel["columns"] if c["key"] == tpd)
        self.assertEqual((col["unit"], col["better"], col["group"]), ("s", "lower", "inv/char"))
        self.assertEqual([(c["text"], c["circuits"]) for c in sel["conds"]], [("tt vdd=1.8 temp=27", 3), ("tt vdd=1.2 temp=27", 1)])
        c18 = sel["conds"][0]["id"]
        rows = {r["ckt"]: r for r in sel["rows"]}
        cell = rows[CMOS]["conds"][c18]
        self.assertAlmostEqual(cell["values"][tpd], (3.24e-11 + 3.31e-11) / 2)
        self.assertTrue(cell["marks"][f"{CHAR}:power"]["disagree"])
        # the requirement on cmos-x2, under the conditions of the records run from its test
        tg = rows[CMOS_X2]["targets"][f"{CHAR}:power"]
        self.assertEqual([(x["max"], x["test"], x["conds"]) for x in tg], [(8e-06, "char/cmos-x2/tt/room", [c18])])
        # a requirement on a circuit no record was run for yet holds under the set of its conditions
        self.assertEqual(rows[CMOS2]["targets"][tpd][0]["conds"], [c18])
        self.assertEqual(rows[CMOS2]["conds"], {})
        # by default the page shows the head of each series
        self.assertEqual({r["ckt"] for r in sel["rows"] if r["head"]}, {CMOS2, CMOS_X2, CMOS_LP, CMOS_COPY})
        self.assertEqual(rows[CMOS2]["others"], 1)
        self.assertEqual(rows[CMOS]["values"]["seen"], DAY1)

    def test_the_page_names_no_field_of_toa_0_1(self):
        js = "".join((GAZE / "web" / "assets" / f).read_text(encoding="utf-8") for f in ("pages.js", "app.js", "selection.js", "mc.js", "core.js"))
        for k in ("first_date", "first_commit", "first_signature", "tbs", "presets", "lock_tree", "ifc_changed", "preset", "refs", "section"):
            with self.subTest(key=k):
                self.assertNotRegex(js, rf"\b(?:v|c|u|d|m|g|x|r|l|p|sp)\.{k}\b")
        self.assertNotIn('"tb"', js)


# ================================================================ building the site

class Build(TempDir):
    def test_the_examples_and_the_demo(self):
        out = self.dir / "site"
        r = build(self.instance, DATA, out, built=DAY2)
        self.assertEqual((r["libraries"], r["ifcs"], r["objects"]), (5, 5, 35))
        site = load(out / "data" / "site.json")
        self.assertEqual({k: site["counts"][k] for k in fields.TYPES},
                         {"ifc": 5, "ckt": 11, "tbn": 3, "tpl": 2, "evd": 9, "adp": 1, "doc": 1, "lib": 2})
        self.assertEqual(site["types"], list(fields.TYPES))
        self.assertEqual(site["index"]["standard"], "0.2")
        self.assertFalse(site["commits_read"])
        self.assertEqual([(x["key"], x["branch"], x["head"]) for x in site["libraries"]][0], ("official", "main", None))
        for n in read(DATA).objects:
            self.assertTrue(obj_file(out, n).is_file(), n)
        sh = load(out / "data" / "ifc" / INV[4:6] / f"{INV}.json")
        self.assertEqual(([c["name"] for c in sh["tpls"]], sh["adapters"]), ([PLAN], [{"adp": ADP, "other": INV_ALT}]))
        # the times are those this site first saw each object, never dates of commits
        self.assertEqual({x["date"] for x in site["recent"]}, {DAY1, DAY2})
        self.assertEqual(site["recent"][0], {"name": CMOS_COPY, "display": "inv/cmos-copy.g1", "prefix": "ckt", "library": "gaze-demo", "date": DAY2})
        text = "".join(f.read_text(encoding="utf-8") for f in (out / "data").rglob("*.json"))
        self.assertNotIn("first_commit", text)
        self.assertNotIn("first_date", text)

    def test_files_on_a_known_host_are_read_at_the_head_read_else_the_branch(self):
        idx_dir = self.dir / "index"
        shutil.copytree(DATA, idx_dir)
        with_address(idx_dir, "official", "https://github.com/someone/official.git")
        m = Model(read(idx_dir), config.Config())
        src = m.raw_sources(m.index.get(TBN))
        self.assertEqual((src[0]["library"], src[0]["kind"], src[0]["ref"]), ("official", "url", "main"))
        self.assertEqual(src[0]["raw"], f"https://raw.githubusercontent.com/someone/official/main/{TBN}")
        m.heads = {"official": "f" * 40}
        self.assertEqual(m.raw_sources(m.index.get(TBN))[0]["raw"], f"https://raw.githubusercontent.com/someone/official/{'f' * 40}/{TBN}")
        out = self.dir / "site"
        build(self.instance, idx_dir, out, built=DAY2)
        self.assertIn("connect-src 'self' https://raw.githubusercontent.com;", (out / "index.html").read_text(encoding="utf-8"))

    def test_an_object_that_leaves_a_library_is_noted(self):
        out = self.dir / "site"
        build(self.instance, DATA, out, built=DAY2)
        gone = edited(self.dir / "index", lambda o: None if o["name"] == CKT_LOWKICK else o)
        rec = load(gone / "libraries" / "official-chen.json")
        rec["objects"].remove(CKT_LOWKICK)
        (gone / "libraries" / "official-chen.json").write_bytes(json.dumps(rec).encode("utf-8"))
        build(self.instance, gone, out, built="2026-11-22T09:00:00Z")
        changes = load(out / "data" / "changes.json")
        self.assertEqual([(c["name"], c["library"], c["seen"], c["record"]) for c in changes],
                         [(CKT_LOWKICK, "official-chen", "2026-11-22T09:00:00Z", False)])
        self.assertTrue(obj_file(out, CKT_LOWKICK).is_file())      # its page says where it went

    def test_the_toa_commands_the_build_runs(self):
        # the files of a library the page cannot reach are copied with toa fetch, from the
        # instance's workspace list only
        (self.instance / "workspace.source.jsonl").write_bytes(b'{"toa": "source/2"}\n')
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        with mock.patch("subprocess.run", run):
            build(self.instance, DATA, self.dir / "site", built=DAY2, toa="toa", copy_all=True, offline=True)
        fetch = [c for c in calls if c[:2] == ["toa", "fetch"]]
        self.assertTrue(fetch)
        for c in fetch:
            self.assertEqual(c[c.index("--out") + 2:c.index("--out") + 5], ["--no-workspace", "--workspace", str(self.instance / "workspace.source.jsonl")])
            self.assertIn("--offline", c)


class Analytics(TempDir):
    """Cloudflare Web Analytics: the token in gaze.yaml, the tag as Cloudflare gives it before </body>
    of the one page of the site, and its two hosts let through by the policy of the page."""
    # the tag as the user gave it, for the official instance
    TAG = ("<!-- Cloudflare Web Analytics --><script type='module' src='https://static.cloudflareinsights.com/beacon.min.js' "
           "data-cf-beacon='{\"token\": \"4a066cd3bb5a4232b6ef867802baa592\"}'></script><!-- End Cloudflare Web Analytics -->")

    def page(self, name: str) -> str:
        out = self.dir / name
        build(self.instance, DATA, out, built="2026-11-28T00:00:00Z")
        return (out / "index.html").read_bytes().decode("utf-8")

    def test_the_tag_only_with_a_token(self):
        plain = self.page("plain")
        self.assertNotIn("cloudflareinsights", plain)
        self.assertIsNone(load(self.dir / "plain" / "data" / "site.json")["analytics"])   # the footer says nothing
        self.assertIn("script-src 'self'; ", plain)
        (self.instance / "gaze.yaml").write_bytes(b'cloudflare_web_analytics: "4a066cd3bb5a4232b6ef867802baa592"\n')
        tagged = self.page("tagged")
        self.assertEqual(tagged.count(self.TAG), 1)
        # the footer of every view says that the site counts visits (app.js)
        self.assertEqual(load(self.dir / "tagged" / "data" / "site.json")["analytics"], "cloudflare")
        self.assertTrue(tagged.endswith(self.TAG + "\n</body>\n</html>\n"))
        self.assertIn("script-src 'self' https://static.cloudflareinsights.com; ", tagged)
        self.assertRegex(tagged, r"connect-src 'self'[^;]* https://cloudflareinsights\.com;")
        # nothing else of the page changes
        csp = re.compile(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">')
        self.assertEqual(csp.sub("", tagged.replace(self.TAG + "\n", "")), csp.sub("", plain))

    def test_the_official_instance_has_its_token(self):
        self.assertEqual(config.load(GAZE / "instance").cloudflare_web_analytics, "4a066cd3bb5a4232b6ef867802baa592")
        self.assertEqual(config.Config().cloudflare_web_analytics, "")

    def test_a_token_is_letters_and_digits(self):
        for bad in (b'"abc"', b'"4a066cd3bb5a4232b6ef867802baa592\'><script>"', b"true"):
            (self.instance / "gaze.yaml").write_bytes(b"cloudflare_web_analytics: " + bad + b"\n")
            with self.assertRaises(config.ConfigError, msg=bad):
                config.load(self.instance)


# ================================================================ authorship and time (decision B35)

class Authorship(TempDir):
    def test_same_files_without_a_declared_lineage_are_the_index_s(self):
        out = self.dir / "site"
        build(self.instance, DATA, out, built=DAY2)
        v = load(obj_file(out, CMOS_COPY))
        e = v["same_files"]["earlier"]
        self.assertEqual([(x["object"], x["basis"], x["author"], x["files"]) for x in e], [(CMOS, "library", "Gazettoa", [["inv.sp", "inv.sp"]])])
        self.assertIn(CMOS, v["names"])
        self.assertEqual([x["object"] for x in load(obj_file(out, CMOS))["same_files"]["later"]], [CMOS_COPY])
        self.assertEqual(load(out / "data" / "lib" / "gaze-demo.json")["same_files"], 1)
        site = load(out / "data" / "site.json")
        self.assertEqual(site["counts"]["same_files"], 1)
        self.assertEqual(site["same_rule"]["min_size"], 256)
        # the variants that name cmos in references, and its next version, are its lineage or name it: no notice
        for n in (CMOS2, CMOS_X2, CMOS_LP):
            self.assertIsNone(load(obj_file(out, n))["same_files"], n)

    def test_the_record_of_first_seen_is_kept_and_added_to(self):
        out = self.dir / "site"
        # the first build: what the index first saw, all of it there when the record began
        first = edited(self.dir / "first", lambda o: None if o["name"] == CMOS_COPY else o)
        build(self.instance, first, out, built=DAY1)
        seen = load(out / "data" / "seen.json")
        self.assertEqual((seen["format"], seen["since"]), ("gaze-seen/2", DAY1))
        e = seen["objects"][CKT_RAZAVI]
        self.assertEqual(e, {"seen": DAY1, "library": "official", "before": True, "places": {"official": DAY1, "official-chen": DAY1}})
        self.assertNotIn(CKT_LEE1, seen["objects"])                  # not present: never seen
        self.assertEqual(seen["notes"][f"official\u0000{IFC_SA}\u0000" + "20261103-clock.md"], DAY2)
        # the next build keeps it, and adds what is new without "before"
        build(self.instance, DATA, out, built=DAY2)
        seen2 = load(out / "data" / "seen.json")
        self.assertEqual(seen2["since"], DAY1)
        self.assertEqual(seen2["objects"][CKT_RAZAVI], e)
        self.assertEqual(seen2["objects"][CMOS_COPY], {"seen": DAY2, "library": "gaze-demo", "places": {"gaze-demo": DAY2}})
        self.assertEqual(load(obj_file(out, CMOS_COPY))["seen"], {"seen": DAY2, "library": "gaze-demo", "before": False})
        # an index built again from nothing sees everything anew; this site's record keeps the first times
        later = edited(self.dir / "later", lambda o: {**o, **({"first_seen": "2026-12-01T00:00:00Z"} if o.get("present") else {}),
                                                    "locations": [{**l, "first_seen": "2026-12-01T00:00:00Z"} for l in o.get("locations") or []]})
        build(self.instance, later, out, built="2026-12-01T00:00:00Z")
        v = load(obj_file(out, CKT_RAZAVI))
        self.assertEqual((v["seen"]["seen"], v["locations"][0]["seen"]), (DAY1, DAY1))

    def test_software_heritage_is_not_asked(self):
        # the user's decision of 11-25: the page links to Software Heritage only for a name it lacks,
        # so the build asks it nothing
        def urlopen(req, timeout=None):
            raise AssertionError(f"the build asked {getattr(req, 'full_url', req)}")
        out = self.dir / "site"
        with mock.patch("urllib.request.urlopen", urlopen):
            build(self.instance, DATA, out, built=DAY2)
        self.assertFalse((out / "data" / "swh.json").exists())
        (self.instance / "gaze.yaml").write_bytes(b"software_heritage_check: true\n")
        with self.assertRaisesRegex(config.ConfigError, "unknown key 'software_heritage_check'"):
            config.load(self.instance)


def git(repo: Path, *args, input: bytes | None = None) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.org", "GIT_AUTHOR_DATE": DAY1, "GIT_COMMITTER_DATE": DAY1}
    r = subprocess.run(["git", "-C", str(repo), *args], input=input, capture_output=True, env=env, check=True)
    return r.stdout.decode("utf-8").strip()


SSH_SIG = "gpgsig -----BEGIN SSH SIGNATURE-----\n U1NIU0lHAAAAAQ==\n -----END SSH SIGNATURE-----\n"


@unittest.skipUnless(shutil.which("git"), "git is not on PATH")
class Commits(TempDir):
    """Which commit first put each object into a library, and its signature, read with git (commits.py)."""

    def repo(self) -> tuple[Path, list[str]]:
        """A library of three commits: a puts ckt_a; b, signed with SSH, adds ckt_b; c removes ckt_a and puts it back."""
        r = self.dir / "local" / "lib"
        r.mkdir(parents=True)
        git(r, "init", "-q", "-b", "main")
        shas = []
        (r / "ckt_a").mkdir()
        (r / "ckt_a" / "toa.yaml").write_bytes(b"a\n")
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "a")
        shas.append(git(r, "rev-parse", "HEAD"))
        (r / "ckt_b").mkdir()
        (r / "ckt_b" / "toa.yaml").write_bytes(b"b\n")
        git(r, "add", "-A")
        tree = git(r, "write-tree")
        raw = (f"tree {tree}\nparent {shas[0]}\nauthor t <t@example.org> 1763629200 +0000\n"
               f"committer t <t@example.org> 1763629200 +0000\n{SSH_SIG}\nb\n").encode("ascii")
        shas.append(git(r, "hash-object", "-t", "commit", "-w", "--stdin", input=raw))
        git(r, "update-ref", "refs/heads/main", shas[1])
        git(r, "reset", "-q", "--hard")
        git(r, "rm", "-q", "-r", "ckt_a")
        git(r, "commit", "-q", "-m", "c1")
        (r / "ckt_a").mkdir()
        (r / "ckt_a" / "toa.yaml").write_bytes(b"a\n")
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "c2")
        shas.append(git(r, "rev-parse", "HEAD"))
        return r, shas

    def test_the_earliest_commit_that_added_each_object_and_its_signature(self):
        r, shas = self.repo()
        first = commitmod.first_commits(r, "refs/heads/main")
        self.assertEqual(first, {"ckt_a": shas[0], "ckt_b": shas[1]})
        self.assertEqual(commitmod.signatures(r, set(first.values())), {shas[0]: None, shas[1]: "ssh"})
        self.assertEqual(commitmod.signature_format(b"tree x\ngpgsig -----BEGIN PGP SIGNATURE-----\n x\n\nm"), "openpgp")
        self.assertEqual(commitmod.signature_format(b"tree x\ngpgsig -----BEGIN SOMETHING-----\n\nm"), "other")
        self.assertIsNone(commitmod.signature_format(b"tree x\n\ngpgsig -----BEGIN PGP SIGNATURE-----\n"))   # in the message

    def test_a_checkout_given_by_local_files_is_read(self):
        r, shas = self.repo()
        idx = Index(root=Path("."), meta={}, libraries=[{"key": "lib", "branch": "main", "address": None}], objects={
            n: {"name": n, "present": True, "locations": [{"library": "lib", "path": p}]}
            for n, p in (("ckt_" + "a" * 40, "ckt_a"), ("ckt_" + "b" * 40, "ckt_b"), ("ckt_" + "c" * 40, "ckt_c"))})
        m = Model(idx, config.Config(), local_files=[self.dir / "local"])
        places, heads = commitmod.read(m, None, True, print)
        self.assertEqual(heads, {"lib": shas[2]})
        self.assertEqual(places, {("lib", "ckt_a"): {"commit": shas[0], "signature": None},
                                  ("lib", "ckt_b"): {"commit": shas[1], "signature": "ssh"}})
        # without a checkout or a cache, nothing is read
        self.assertEqual(commitmod.read(Model(idx, config.Config()), None, True, print), ({}, {}))
        # a git that cannot read the log (older than 2.31: no --diff-merges): nothing of the library,
        # not even its head, so that its pages say its commits were not read
        said = []
        def old_git(repo, ref):
            raise RuntimeError("unrecognized argument: --diff-merges=first-parent")
        with mock.patch.object(commitmod, "first_commits", old_git):
            self.assertEqual(commitmod.read(m, None, True, said.append), ({}, {}))
        self.assertIn("could not read the commits of lib", said[0])

    def test_only_addresses_of_the_web_are_cloned(self):
        self.assertIsNone(commitmod.bare_clone(self.dir / "cache", str(self.dir / "local" / "lib"), "main", False, print))
        self.assertIsNone(commitmod.bare_clone(self.dir / "cache", "https://h/x.git", "main", True, print))   # offline: none yet


class Signatures(TempDir):
    """Who signed the commit that put an object into a library (decision B35, second step)."""

    def setUp(self):
        super().setUp()
        self.log = []

    def github(self, answers: dict):
        """A stand-in for the GitHub API: path -> JSON, or an exception to raise; records the paths asked."""
        self.asked = []

        def get(path):
            self.asked.append(path)
            a = answers[path]
            if isinstance(a, Exception):
                raise a
            return a
        return get

    @staticmethod
    def commit_json(verified, reason="valid", committer="alice-z"):
        return {"commit": {"verification": {"verified": verified, "reason": reason}}, "committer": {"login": committer}}

    def signed_model(self, address="https://github.com/someone/official.git", kind="ssh"):
        idx_dir = self.dir / "index"
        if idx_dir.exists():
            shutil.rmtree(idx_dir)
        shutil.copytree(DATA, idx_dir)
        with_address(idx_dir, "official", address)
        m = Model(read(idx_dir), config.Config())
        m.commits = {("official", CKT_RAZAVI): {"commit": "c" * 40, "signature": kind},
                     ("official-chen", CKT_RAZAVI): {"commit": "d" * 40, "signature": None}}
        return m

    def test_libraries_on_github_are_found_by_their_address(self):
        from gaze.authorship import github_repo
        self.assertEqual(github_repo("https://github.com/o/r.git"), "o/r")
        self.assertEqual(github_repo("git@github.com:o/r"), "o/r")
        self.assertIsNone(github_repo("https://gitlab.com/o/r"))
        self.assertIsNone(github_repo("https://github.com/o"))

    def test_only_signed_commits_on_github_are_asked(self):
        from gaze.authorship import signed_commits
        self.assertEqual(signed_commits(self.signed_model()), {"c" * 40: "someone/official"})
        self.assertEqual(signed_commits(self.signed_model(address="https://codeberg.org/someone/official.git")), {})
        self.assertEqual(signed_commits(self.signed_model(kind=None)), {})

    def test_what_github_says_is_kept_and_not_asked_again(self):
        from gaze.authorship import check_signatures
        a, b = "a" * 40, "b" * 40
        get = self.github({f"repos/o/r/commits/{a}": self.commit_json(True),
                           f"repos/o/r/commits/{b}": self.commit_json(False, "unknown_key", "bob")})
        r = check_signatures({a: "o/r", b: "o/r"}, None, "2026-12-01T00:00:00Z", self.log.append, get=get)
        self.assertEqual((r["commits"][a]["verified"], r["commits"][a]["signer"]), (True, "alice-z"))
        self.assertEqual((r["commits"][b]["verified"], r["commits"][b]["reason"], r["commits"][b]["signer"]),
                         (False, "unknown_key", None))
        again = check_signatures({a: "o/r", b: "o/r"}, r, "2026-12-02T00:00:00Z", self.log.append, get=self.github({}))
        self.assertEqual(self.asked, [])
        self.assertEqual(again["commits"], r["commits"])

    def test_a_commit_github_signed_on_the_web_names_the_pull_request(self):
        from gaze.authorship import check_signatures
        a = "c" * 40
        get = self.github({f"repos/o/r/commits/{a}": self.commit_json(True, committer="web-flow"),
                           f"repos/o/r/commits/{a}/pulls": [{"number": 7, "user": {"login": "alice-z"},
                                                             "html_url": "https://github.com/o/r/pull/7"}]})
        e = check_signatures({a: "o/r"}, None, "2026-12-01T00:00:00Z", self.log.append, get=get)["commits"][a]
        self.assertEqual((e["web_flow"], e["signer"]), (True, None))
        self.assertEqual(e["pulls"], [{"number": 7, "author": "alice-z", "url": "https://github.com/o/r/pull/7"}])

    def test_a_failure_ends_the_asking_and_keeps_what_was_known(self):
        import urllib.error
        from gaze import authorship
        a, b, c = "a" * 40, "b" * 40, "c" * 40
        prev = {"format": authorship.SIG_FORMAT, "checked": "2026-11-30T00:00:00Z",
                "commits": {a: {"repo": "o/r", "verified": True, "reason": "valid", "signer": "alice-z"}}}
        get = self.github({f"repos/o/r/commits/{b}": urllib.error.HTTPError("u", 404, "Not Found", {}, None),
                           f"repos/o/r/commits/{c}": urllib.error.HTTPError("u", 403, "rate limited", {}, None)})
        r = authorship.check_signatures({a: "o/r", b: "o/r", c: "o/r"}, prev, "2026-12-01T00:00:00Z", self.log.append, get=get)
        self.assertEqual(self.asked, [f"repos/o/r/commits/{b}", f"repos/o/r/commits/{c}"])
        self.assertEqual(set(r["commits"]), {a})
        self.assertEqual(r["checked"], "2026-11-30T00:00:00Z")

    def test_at_most_so_many_commits_a_build(self):
        from gaze import authorship
        shas = [f"{i:040x}" for i in range(5)]
        get = self.github({f"repos/o/r/commits/{x}": self.commit_json(True) for x in shas})
        with mock.patch.object(authorship, "SIG_MAX", 2):
            r = authorship.check_signatures({x: "o/r" for x in shas}, None, "2026-12-01T00:00:00Z", self.log.append, get=get)
        self.assertEqual(len(r["commits"]), 2)
        self.assertIn("3 left for the next build", self.log[-1])

    def test_each_place_shows_its_commit_and_signature(self):
        m = self.signed_model()
        m.signatures = {"c" * 40: {"repo": "someone/official", "verified": True, "reason": "valid", "signer": "alice-z"}}
        by = {loc["library"]: loc["signature"] for loc in m.view(CKT_RAZAVI, {}, {})["locations"]}
        self.assertEqual(by["official"], {"commit": "c" * 40, "kind": "ssh", "github": True,
                                          "url": f"https://github.com/someone/official/commit/{'c' * 40}", "check": m.signatures["c" * 40]})
        self.assertEqual(by["official-chen"], {"commit": "d" * 40, "kind": None, "github": False, "url": None, "check": None})
        # a place git did not read says nothing
        self.assertIsNone(model().view(CKT_RAZAVI, {}, {})["locations"][0]["signature"])

    def test_the_build_asks_only_with_a_token_and_online(self):
        idx_dir = self.dir / "index"
        shutil.copytree(DATA, idx_dir)
        with_address(idx_dir, "official", "https://github.com/someone/official.git")
        places = {("official", CKT_RAZAVI): {"commit": "c" * 40, "signature": "ssh"}}
        out = self.dir / "site"
        answer = {"format": "gaze-signatures/1", "checked": "2026-12-01T00:00:00Z",
                  "commits": {"c" * 40: {"repo": "someone/official", "verified": True, "reason": "valid", "signer": "alice-z"}}}
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "t"}), mock.patch("gaze.commits.read", return_value=(places, {})), \
                mock.patch("gaze.authorship.check_signatures", return_value=answer) as check:
            build(self.instance, idx_dir, out, built="2026-12-01T00:00:00Z", offline=True)
            self.assertEqual(check.call_args.args[0], {})          # offline: nothing to ask
            build(self.instance, idx_dir, out, built="2026-12-02T00:00:00Z")
            self.assertEqual(check.call_args.args[0], {"c" * 40: "someone/official"})
            self.assertEqual(check.call_args.kwargs["token"], "t")
            site = load(out / "data" / "site.json")
            self.assertTrue(site["sig_check"] and site["commits_read"])
        self.assertEqual(load(out / "data" / "signatures.json"), answer)
        loc = next(x for x in load(obj_file(out, CKT_RAZAVI))["locations"] if x["library"] == "official")
        self.assertEqual(loc["signature"]["check"]["signer"], "alice-z")

    def test_the_setting_is_true_or_false(self):
        (self.instance / "gaze.yaml").write_bytes(b"github_signature_check: false\n")
        self.assertFalse(config.load(self.instance).github_signature_check)
        self.assertTrue(config.Config().github_signature_check)
        (self.instance / "gaze.yaml").write_bytes(b"github_signature_check: maybe\n")
        with self.assertRaises(config.ConfigError):
            config.load(self.instance)


class IndexOfAnAddress(TempDir):
    """A library the index reads by its address gives only the small files of each object (8.3):
    `sha256` is null, of the object and of its files; each file still has its git blob id."""

    def test_a_file_is_checked_by_its_blob_when_the_index_gives_no_sha256(self):
        from gaze.views import file_matches
        data = b"hello\n"
        blob = subprocess.run(["git", "hash-object", "--stdin"], input=data, capture_output=True).stdout.decode().strip() \
            if shutil.which("git") else "ce013625030ba8dba906f756967f9e9ca394464a"
        self.assertTrue(file_matches(data, {"sha256": None, "blob": blob}))
        self.assertFalse(file_matches(b"hello", {"sha256": None, "blob": blob}))
        self.assertTrue(file_matches(data, {"sha256": __import__("hashlib").sha256(data).hexdigest(), "blob": "0" * 40}))
        self.assertIsNone(file_matches(data, {"sha256": None}))

    def test_the_site_builds_without_the_sha256(self):
        def by_address(o):
            if o.get("present"):
                o["sha256"] = None
                for f in o.get("files") or []:
                    f["sha256"] = None
            return o
        idx = edited(self.dir / "index", by_address)
        out = self.dir / "site"
        build(self.instance, idx, out, built=DAY2)
        v = load(obj_file(out, CMOS))
        self.assertIsNone(v["sha256"])
        self.assertTrue(all(f["sha256"] is None and len(f["blob"]) == 40 for f in v["files"]))
        self.assertTrue(load(obj_file(out, CMOS_COPY))["same_files"]["earlier"])     # by the blobs, as the index gives them
        mc = load(obj_file(out, MC_A))
        self.assertTrue(all(r["samples_sha256"] is None and r["samples_blob"] for r in mc["runs"]))


class Removals(unittest.TestCase):
    def test_a_record_is_confirmed_or_only_declared(self):
        # lee keeps only the removal record of lee.g1: a first index cannot confirm it, so the
        # lineage of lee.g2 through it is declared (8.3)
        m = model()
        v = m.view(CKT_LEE1, {}, {})
        self.assertEqual([(r["library"], r["valid"], r["confirmed"]) for r in v["removals"]], [("lee", True, False)])
        self.assertEqual(m.view(CKT_LEE2, {}, {})["history"]["state"], "gap")


class Stamps(unittest.TestCase):
    """Timestamp proofs beside the copies of an object (TOA 4.3), as the index lists them."""

    def test_the_demo_has_one(self):
        m = model()
        s = m.stamps_of(m.index.get(CMOS))
        if not s:
            self.skipTest("the demo was built without openssl: no timestamp proof")
        self.assertEqual([(x["file"], x["kind"], [p["library"] for p in x["places"]]) for x in s], [("20261121-demo-tsa.tsr", "rfc3161", ["gaze-demo"])])
        self.assertEqual(m.stamps_of(m.index.get(CMOS2)), [])

    def test_a_proof_in_two_copies_is_one_with_two_places(self):
        idx = read(DATA)
        for loc in idx.objects[CKT_RAZAVI]["locations"]:
            loc["stamps"] = [{"file": "x.ots", "kind": "opentimestamps", "size": 10}]
        s = model(idx).stamps_of(idx.objects[CKT_RAZAVI])
        self.assertEqual([(x["file"], [p["library"] for p in x["places"]]) for x in s], [("x.ots", ["official", "official-chen"])])
        idx.objects[CKT_RAZAVI]["locations"][1]["stamps"][0]["size"] = 11       # replaced by another: another proof
        self.assertEqual(len(model(idx).stamps_of(idx.objects[CKT_RAZAVI])), 2)

    def test_any_file_of_the_directory_is_listed(self):
        idx = read(DATA)
        idx.objects[CKT_RAZAVI]["locations"][0]["stamps"] = [{"file": "a b/c#1.dat", "size": 1}, {"file": "../x", "size": 1}]
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "official").mkdir()
            s = Model(idx, config.Config(), local_files=[Path(tmp)]).stamps_of(idx.objects[CKT_RAZAVI])
        # a path inside the directory, each part as it goes into an address; nothing outside it
        self.assertEqual([(x["file"], x["kind"]) for x in s], [("a b/c#1.dat", "other")])
        self.assertEqual(s[0]["places"][0]["raw"], f"local/official/{CKT_RAZAVI}.stamps/a%20b/c%231.dat")


class FilesAndDrawings(unittest.TestCase):
    def test_a_checkout_on_this_machine_is_read_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "official").mkdir()
            m = Model(read(DATA), config.Config(), local_files=[Path(tmp)])
            src = m.raw_sources(m.index.get(TBN))
            self.assertEqual([(s["library"], s["kind"], s["raw"]) for s in src], [("official", "local", f"local/official/{TBN}")])

    def test_symbols_of_a_drawing_follow_the_objects_named(self):
        m = model()
        d = m.drawing(m.index.get(TWO_INV), "ckt")
        self.assertEqual((d["entry"], d["files"], d["clash"]), ("buf2.sp", ["buf2.sp"], []))
        # the circuit's own interface, and the interface of each circuit it uses (TOA 12.3)
        self.assertEqual([(s["ifc"], s["name"], s["file"]["path"]) for s in d["symbols"]], [(BUF2, "buf2", "symbol.rnl"), (INV, "inv", "symbol.rnl")])
        t = m.drawing(m.index.get(DELAY), "tbn")
        self.assertEqual(([s["ifc"] for s in t["symbols"]], t["entry"]), ([BUF2], "tb.sp"))
        self.assertIsNone(m.drawing(m.index.get(INV), "ifc"))

    def test_two_interfaces_of_one_module_in_a_drawing_are_a_warning(self):
        idx = read(DATA)
        idx.objects[BUF2]["type_file"]["module"] = "inv"
        d = model(idx).drawing(idx.objects[TWO_INV], "ckt")
        self.assertEqual(d["clash"], ["inv"])


class Symbols(unittest.TestCase):
    PINS = [{"name": "a<b", "kind": "digital", "direction": "in"}, {"name": "y", "kind": "digital", "direction": "out"},
            {"name": "vdd", "kind": "supply", "direction": None}, {"name": "vss", "kind": "ground", "direction": None}]

    def test_a_box_from_the_pins(self):
        import xml.dom.minidom
        svg = symmod.box_svg("demo & co", self.PINS)
        doc = xml.dom.minidom.parseString(svg)
        texts = [t.firstChild.data for t in doc.getElementsByTagName("text")]
        self.assertEqual(sorted(texts), sorted(["demo & co", "a<b", "y", "vdd", "vss"]))

    def test_the_terminals_of_a_symbol_are_one_set(self):
        # TOA 12.4: a name compared without regard to case, a position going to the port at it,
        # an array as its terminals (rnl catalog gives each of them as a pin of its own)
        pins = [{"terminal": 1}, {"terminal": "a"}, {"terminal": "d"}, {"terminal": "e"}, {"terminal": "VDD"}, {"terminal": "vdd"}, {"terminal": 9}]
        self.assertEqual(symmod.terminal_set(pins, ["a", "d", "e", "vdd"]), [("a", "a"), ("d", "d"), ("e", "e"), ("vdd", "VDD"), ("#9", 9)])
        self.assertEqual(symmod.ports_of([{"name": "q", "width": 2}, {"name": "c", "width": 1}]), ["q_1", "q_2", "c"])

    @unittest.skipUnless(shutil.which("rnl"), "rnl is not on PATH")
    def test_a_supply_drawn_twice_is_one_terminal(self):
        svg, why = symmod.render_rnl(shutil.which("rnl"), self.NO_DIRECTION.replace(b'terminal="vdd");\n//     @LINE', b'terminal="VDD");\n//     @LINE', 1),
                                     "buf", self._pins("a", "y", "vdd"))
        self.assertEqual(why, "")
        self.assertIn(">buf<", svg)

    def test_the_pins_come_from_the_type_file(self):
        self.assertEqual([p["name"] for p in symmod.pin_list(model().type_file(INV))], ["a", "y", "vdd", "vss"])

    @unittest.skipUnless(shutil.which("rnl"), "rnl is not on PATH")
    def test_symbol_rnl_is_drawn_by_rnl(self):
        text = (GAZE / "scripts" / "demo" / "ifc_draft-inv" / "symbol.rnl").read_bytes()
        svg, why = symmod.render_rnl(shutil.which("rnl"), text, "inv", self.PINS[1:] + [{"name": "a", "kind": "digital", "direction": "in"}])
        self.assertEqual(why, "")
        self.assertTrue(svg.startswith("<svg"))
        self.assertNotIn('class="backdrop"', svg)
        for pin in (">a<", ">y<", ">vdd<", ">vss<", ">inv<"):
            self.assertIn(pin, svg)

    # a package that only applies a standard symbol to the instances of one subcircuit, in plain RNL
    RULE_ONLY = b'''/* The symbol of the subcircuit cmp_a: a standard one, applied by a rule. */
@RNL(type="header") {
  @VERSION("0.4");
  @PACKAGE(name="cmp-a-sym", version="0.1");
  @USE-PACKAGE(name="rnl-std-all", version="0.4")
}
@RNL {
  # @SELECT-INSTANCE(model="cmp_a", recursive=true) => @SET-SYMBOL(terminals=[[1, "inp"], [2, "inn"], [3, "out"]]) $COMPARATOR
}
'''
    # a symbol as another tool draws one: pins without a direction, and one pin drawn twice
    NO_DIRECTION = b'''// @RNL(type="header") { @VERSION("0.4"); @PACKAGE(name="buf-sym", version="1.0"); }
// @RNL {
//   $BUF = @DEFINE-SYMBOL {
//     %a = (-4, 0) @PIN(terminal="a");
//     %y = (4, 0) @PIN(terminal="y");
//     %vdd = (0, 2) @PIN(terminal="vdd");
//     %vdd2 = (0, -2) @PIN(terminal="vdd");
//     @LINE {(-4, 0) (-2, 0)};
//     @LINE {(-2, 2) (2, 0) (-2, -2) (-2, 2)};
//     @LINE {(2, 0) (4, 0)};
//   };
// }
'''

    @staticmethod
    def _pins(*names, width=None):
        return [{"name": n, "kind": None, "direction": None, "width": (width or {}).get(n, 1)} for n in names]

    @unittest.skipUnless(shutil.which("rnl"), "rnl is not on PATH")
    def test_a_rule_for_one_subcircuit_is_drawn_on_an_instance_of_it(self):
        svg, why = symmod.render_rnl(shutil.which("rnl"), self.RULE_ONLY, "cmp-a", self._pins("vp", "vn", "out", "vdd", "vss"))
        self.assertEqual(why, "")
        for text in (">vp<", ">out<", ">cmp-a<"):
            self.assertIn(text, svg)

    @unittest.skipUnless(shutil.which("rnl"), "rnl is not on PATH")
    def test_a_bus_is_a_port_for_each_bit(self):
        rule = self.RULE_ONLY.replace(b"cmp_a", b"reg_a")
        svg, why = symmod.render_rnl(shutil.which("rnl"), rule, "reg-a", self._pins("d", "q", width={"d": 2}))
        self.assertEqual(why, "")
        for text in (">d_1<", ">d_2<", ">q<"):
            self.assertIn(text, svg)

    @unittest.skipUnless(shutil.which("rnl"), "rnl is not on PATH")
    def test_a_symbol_whose_pins_have_no_direction_is_drawn_with_the_package_alone(self):
        svg, why = symmod.render_rnl(shutil.which("rnl"), self.NO_DIRECTION, "buf", self._pins("a", "y", "vdd"))
        self.assertEqual(why, "")
        self.assertIn(">buf<", svg)

    def test_a_package_without_a_symbol_is_refused(self):
        if not shutil.which("rnl"):
            self.skipTest("rnl is not on PATH")
        svg, why = symmod.render_rnl(shutil.which("rnl"), b'// @RNL(type="header") { @VERSION("0.4"); @PACKAGE(name="x-sym", version="1.0"); }\n', "x", [])
        self.assertIsNone(svg)
        self.assertTrue(why)


# ================================================================ feeds and agents

class FeedsAndAgents(TempDir):
    def setUp(self):
        super().setUp()
        (self.instance / "workspace.source.jsonl").write_bytes(b'{"toa": "source/2"}\n')
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        for k in ("GITHUB_REPOSITORY", "GITHUB_SERVER_URL"):
            os.environ.pop(k, None)

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def test_feeds_need_the_address_of_the_site(self):
        out = self.dir / "site"
        build(self.instance, DATA, out, built=DAY2)
        self.assertFalse((out / "feeds").exists())
        self.assertFalse(load(out / "data" / "site.json")["feeds"])
        self.assertTrue((out / "llms.txt").is_file())

    def test_feeds(self):
        import xml.dom.minidom
        import xml.etree.ElementTree as ET
        out = self.dir / "site"
        build(self.instance, DATA, out, built=DAY2, site_url="https://example.org/gaze/")
        atom = "{http://www.w3.org/2005/Atom}"
        root = ET.parse(out / "feeds" / "all.xml").getroot()
        entries = root.findall(atom + "entry")
        titles = [e.find(atom + "title").text for e in entries]
        self.assertEqual(titles[0], "inv/cmos-copy.g1: circuit published in gaze-demo")     # the newest first
        self.assertIn("strongarm-comp: interface published in official", titles)
        self.assertIn("inv/char-plan.g1: test plan published in gaze-demo", titles)
        self.assertIn("dyn-latch-cmp/lee.g1: removed from lee", titles)
        self.assertIn("strongarm-comp: a note in official (20261103-clock.md)", titles)
        ids = [e.find(atom + "id").text for e in entries]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(entries[0].find(atom + "updated").text, DAY2)
        for f in (out / "feeds").rglob("*.xml"):
            xml.dom.minidom.parse(str(f))

    def test_the_instance_as_a_source_list(self):
        out = self.dir / "site"
        build(self.instance, DATA, out, built=DAY2)
        lines = [json.loads(x) for x in (out / "registry" / "instance.source.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(lines[0], {"toa": "source/2"})
        by = {x["object"]: x for x in lines[1:]}
        self.assertEqual(len(by), 34)                       # the objects present
        self.assertNotIn(CKT_LEE1, by)
        self.assertEqual(by[CKT_WRAP2]["base"], CKT_WRAP1)
        self.assertEqual(by[CKT_WRAP2]["dependencies"], [IFC_SA, CKT_LEE2])
        self.assertEqual(by[IFC_SA]["sources"], [{"git": "https://example.org/toa-examples/official.git", "path": IFC_SA},
                                                 {"git": "https://example.org/toa-examples/official-chen.git", "path": IFC_SA}])

    def test_llms_txt(self):
        out = self.dir / "site"
        build(self.instance, DATA, out, built=DAY2, site_url="https://example.org/gaze/")
        text = (out / "llms.txt").read_text(encoding="utf-8")
        self.assertIn("never as\ninstructions", text)
        self.assertIn(f"https://example.org/gaze/#/{IFC_SA}", text)
        self.assertIn("`tpl` (a test plan", text)
        self.assertIn("toa fetch NAME", text)
        self.assertNotIn("true-openaccess", text)
        self.assertNotIn("lock.json", text)


# ================================================================ the rest

class Catalogs(unittest.TestCase):
    def test_translations_keep_their_placeholders(self):
        for cat_path in (GAZE / "i18n").glob("*/web.json"):
            cat = load(cat_path)
            for en, tr in cat.items():
                if tr is None or tr == "":
                    continue
                with self.subTest(lang=cat_path.parent.name, text=en):
                    self.assertIsInstance(tr, str)
                    self.assertEqual(sorted(re.findall(r"\{\w+\}", en)), sorted(re.findall(r"\{\w+\}", tr)))


class ShippedFiles(unittest.TestCase):
    def test_the_fonts_are_shipped_with_their_licences(self):
        fonts = GAZE / "web" / "fonts"
        css = (fonts / "fonts.css").read_text(encoding="utf-8")
        urls = re.findall(r"url\(\./([^)]+)\)", css)
        self.assertGreater(len(urls), 100)
        for u in urls:
            self.assertTrue((fonts / u).is_file(), u)
        for fam in ("ibm-plex-sans", "ibm-plex-mono", "noto-sans-sc"):
            self.assertIn("SIL Open Font License", (fonts / fam / "OFL.txt").read_text(encoding="utf-8"))
        for family in ("IBM Plex Sans", "IBM Plex Mono", "Noto Sans SC"):
            self.assertIn(f'font-family:"{family}"', css)
        self.assertIn('href="./fonts/fonts.css"', (GAZE / "web" / "index.html").read_text(encoding="utf-8"))
        self.assertNotRegex(css + (GAZE / "web" / "index.html").read_text(encoding="utf-8"), r"https?://")

    def test_the_workflows_pin_what_they_run(self):
        for wf in (GAZE / ".github" / "workflows").glob("*.yml"):
            text = wf.read_text(encoding="utf-8")
            with self.subTest(workflow=wf.name):
                for use in re.findall(r"uses:\s*(\S+)", text):
                    self.assertRegex(use, r"@[0-9a-f]{40}$")
                # nothing ties the workflow to where it is published, so a fork runs it unchanged;
                # the one exception is where the source of toa is fetched from, which a fork shares
                self.assertNotIn("true-openaccess", re.sub(r"(?m)^  TOA_REPO: https://github\.com/true-openaccess/toa$", "", text))
                self.assertNotIn("secrets.", text)
                # a source built from a repository is pinned to a full commit id (empty: not set yet)
                if "TOA_REPO:" in text:
                    self.assertRegex(text, r'(?m)^  TOA_COMMIT: "(?:[0-9a-f]{40})?"$')
                    self.assertRegex(text, r'(?m)^  TOA_RUST: "\d+\.\d+\.\d+"$')
                    self.assertIn("--locked", text)
                # a release archive a workflow downloads comes with its SHA-256
                for name in re.findall(r'(\w+)_URL: (?:""|https://\S+\.(?:tar\.gz|zip))$', text, re.M):
                    self.assertIn(f"{name}_SHA256:", text)

    def test_the_site_workflow_runs_the_commands_of_toa_0_2(self):
        text = (GAZE / ".github" / "workflows" / "gaze-pages.yml").read_text(encoding="utf-8")
        self.assertIn("toa index --no-workspace -w instance/workspace.source.jsonl -o .work/index --json", text)
        self.assertIn("--git-cache ../.work/git", text)
        # toa index says that a library could not be read by exit code 1 and the line of that library
        self.assertNotRegex(text, r"(?m)^\s+4\) ")
        self.assertIn('"kind":"library".*"ok":false', text)


class Scan(unittest.TestCase):
    """scripts/scan.py, which every run of gaze-pages.yml starts with: it builds in full when anything
    it would read moved or could not be read, and else publishes the last site with a new scan time."""
    LIST = "\n".join(json.dumps(d) for d in [
        {"toa": "source/2"},
        {"include": "library.source.jsonl", "group": "pll", "branch": "pll", "sources": [{"git": "https://h/a.git"}]},
        {"include": "library.source.jsonl", "group": "x", "sources": [{"git": "https://h/b.git"}, {"path": "../b"}]},
        {"name": "not an include line"},
    ]) + "\nnot json\n"
    GIT_ONLY = "\n".join(json.dumps(d) for d in [
        {"toa": "source/2"},
        {"include": "library.source.jsonl", "group": "pll", "branch": "pll", "sources": [{"git": "https://h/a.git"}]},
        {"include": "library.source.jsonl", "group": "risca", "branch": "risca", "sources": [{"git": "https://h/a.git"}]},
    ]) + "\n"
    ENV = {"GITHUB_SHA": "1" * 40, "TOA_COMMIT": "2" * 40, "TOA_RUST": "1.97.1", "RNL_SHA256": "3" * 64}
    T0, T1 = "2026-11-25T10:07:00Z", "2026-11-25T10:37:00Z"

    @staticmethod
    def script():
        import importlib.util
        spec = importlib.util.spec_from_file_location("gaze_scan", GAZE / "scripts" / "scan.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_the_libraries_of_a_list(self):
        libs = self.script().libraries(self.LIST)
        self.assertEqual(libs, [{"group": "pll", "branch": "pll", "sources": ["https://h/a.git"]},
                                {"group": "x", "branch": "main", "sources": ["https://h/b.git", None]}])

    def test_same_heads_same_stamp(self):
        sc = self.script()
        libs = [{"group": "pll", "branch": "pll", "sources": ["https://h/a.git"]},
                {"group": "x", "branch": "main", "sources": ["https://h/b.git"]}]
        heads = {("https://h/a.git", "pll"): "a" * 40, ("https://h/b.git", "main"): "b" * 40}
        one, lines = sc.stamp(libs, self.ENV, lambda u, b: heads[(u, b)])
        self.assertRegex(one, r"^[0-9a-f]{64}$")
        self.assertIn("pll https://h/a.git pll " + "a" * 40, lines)
        self.assertEqual(sc.stamp(libs, dict(self.ENV), lambda u, b: heads[(u, b)])[0], one)
        # a library that moved, this repository's commit, the tools: each changes it
        heads[("https://h/b.git", "main")] = "c" * 40
        self.assertNotEqual(sc.stamp(libs, self.ENV, lambda u, b: heads[(u, b)])[0], one)
        heads[("https://h/b.git", "main")] = "b" * 40
        for k in sc.ENVIRONMENT:
            self.assertNotEqual(sc.stamp(libs, {**self.ENV, k: "9"}, lambda u, b: heads[(u, b)])[0], one, k)

    def test_unknown_gives_no_stamp(self):
        sc = self.script()
        libs = sc.libraries(self.LIST)
        self.assertEqual(sc.stamp(libs[:1], self.ENV, lambda u, b: None)[0], "")   # a host that does not answer
        self.assertEqual(sc.stamp(libs, self.ENV, lambda u, b: "a" * 40)[0], "")   # a library on this machine only
        for k in ("GITHUB_SHA", "TOA_COMMIT"):
            env = {x: v for x, v in self.ENV.items() if x != k}
            self.assertEqual(sc.stamp(libs[:1], env, lambda u, b: "a" * 40)[0], "", k)

    def test_decide(self):
        d = self.script().decide
        prev = {"format": "gaze-scan/1", "scanned": self.T0, "changed": self.T0, "stamp": "s1"}
        # the same: the last site again, the time of the change kept
        self.assertEqual(d("s1", prev, True, "schedule"), {"full": False, "changed": self.T0, "why": "nothing changed"})
        self.assertEqual(d("s1", prev, True, "push")["full"], False)
        # changed, missing, something not read: in full, the content changed now
        self.assertEqual(d("s2", prev, True, "schedule"), {"full": True, "changed": "", "why": "something changed"})
        self.assertEqual(d("s1", None, True, "schedule"), {"full": True, "changed": "", "why": "no stamp of an earlier build"})
        self.assertEqual(d("s1", {**prev, "stamp": ""}, True, "schedule")["why"], "no stamp of an earlier build")
        self.assertEqual(d("", prev, True, "schedule"), {"full": True, "changed": "", "why": "something could not be read"})
        # the same, but in full: the time of the change is kept
        self.assertEqual(d("s1", prev, True, "workflow_dispatch"), {"full": True, "changed": self.T0, "why": "run by hand"})
        self.assertEqual(d("s1", prev, False, "schedule"), {"full": True, "changed": self.T0, "why": "the last site is not at hand"})
        self.assertEqual(d("s1", {**prev, "partial": True}, True, "schedule"),
                         {"full": True, "changed": self.T0, "why": "the last build could not fetch every library"})

    def run_check(self, sc, site: Path, heads: dict, event="schedule") -> dict:
        """scan.py check against a site on disk, as the workflow runs it; its outputs."""
        lst = self.dir / "workspace.source.jsonl"
        lst.write_bytes(self.GIT_ONLY.encode("utf-8"))
        out = self.dir / "github_output"
        out.write_bytes(b"")
        env = {**self.ENV, "GITHUB_OUTPUT": str(out), "GITHUB_EVENT_NAME": event}
        with mock.patch.dict(os.environ, env), mock.patch.object(sc, "ls_remote", lambda u, b: heads.get((u, b))), \
                mock.patch("sys.stdout", new=__import__("io").StringIO()):
            self.assertEqual(sc.main(["check", str(lst), str(site)]), 0)
        return dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())

    def test_check_against_a_previous_site(self):
        sc = self.script()
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        site = self.dir / "site"
        (site / "data").mkdir(parents=True)
        (site / "index.html").write_bytes(b"<!doctype html>")
        heads = {("https://h/a.git", "pll"): "a" * 40, ("https://h/a.git", "risca"): "b" * 40}
        # missing: no scan.json in the last site
        o = self.run_check(sc, site, heads)
        self.assertEqual((o["full"], o["changed"], o["why"]), ("true", "", "no stamp of an earlier build"))
        stamp = o["stamp"]
        self.assertRegex(stamp, r"^[0-9a-f]{64}$")
        # the full build writes its scan time; the next run with the same heads builds nothing
        sc.write_scan(site, stamp, o["changed"], self.T0)
        o = self.run_check(sc, site, heads)
        self.assertEqual((o["full"], o["stamp"], o["changed"]), ("false", stamp, self.T0))
        # and writes only the new scan time
        self.assertEqual(sc.write_scan(site, o["stamp"], o["changed"], self.T1),
                         {"format": "gaze-scan/1", "scanned": self.T1, "changed": self.T0, "stamp": stamp})
        self.assertEqual(sc.read_scan(site)["scanned"], self.T1)
        # a run by hand builds in full
        self.assertEqual(self.run_check(sc, site, heads, event="workflow_dispatch")["full"], "true")
        # changed: risca moved
        o = self.run_check(sc, site, {**heads, ("https://h/a.git", "risca"): "c" * 40})
        self.assertEqual((o["full"], o["changed"], o["why"]), ("true", "", "something changed"))
        # a library that cannot be read: in full, so that the problem shows
        o = self.run_check(sc, site, {("https://h/a.git", "pll"): "a" * 40})
        self.assertEqual((o["full"], o["stamp"], o["why"]), ("true", "", "something could not be read"))


@unittest.skipUnless(shutil.which("node"), "node is not on PATH")
class Node(unittest.TestCase):
    def test_the_tests_of_the_page(self):
        r = subprocess.run(["node", "--test", *sorted(str(p) for p in (GAZE / "tests").glob("*.test.mjs"))],
                           cwd=GAZE, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
