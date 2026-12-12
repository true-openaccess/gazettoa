"""From the index to what the pages show: names for people, cards for lists, views for pages.

Every field of a manifest or a type file is read through `fields`; the views use Gazettoa's own
keys, so the pages never depend on a field's name in TOA.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from . import config as cfgmod
from . import plan as planmod
from . import repro
from .fields import (ADP, ANALYZE, AUTHOR, CKT, COND, DEPENDENCIES, DESCRIPTION, EVD, EVIDENCE, HISTORY, IFC, INDEX, LIB,
                     LICENSE, MCSTAT, METRIC, PARAM, PIN, PROBE, REFERENCES, REL, REMOVAL, SIM, STAT, TAGS, TBN, TITLE, TPL,
                     kind_of)

SHORT = 12  # "the first 12 characters of the object name", in a readable name of an object not labelled
_GEN = re.compile(r"\.g\d+$")


def one_line(s) -> str | None:
    """The first line of a text, for a list."""
    if not isinstance(s, str):
        return None
    line = next((x.strip() for x in s.splitlines() if x.strip()), "")
    return line or None


def title_of(o: dict) -> str | None:
    """The title to show: the index's `title` (the manifest's), else the manifest's own."""
    t = o.get("title")
    if not isinstance(t, str) or not t:
        t = (o.get("manifest") or {}).get(TITLE)
    return t if isinstance(t, str) and t else None


def history_of(o: dict) -> dict:
    h = o.get(INDEX.HISTORY)
    return h if isinstance(h, dict) else {}


def base_of(o: dict) -> list[str]:
    """`base` as the object writes it (one name at most, TOA 3.4): the index's copy, else the manifest's."""
    b = o.get(INDEX.BASE)
    if isinstance(b, list):
        return [x for x in b if isinstance(x, str)][:1]
    b = (o.get("manifest") or {}).get("base")
    return [b] if isinstance(b, str) else []


def generation(o: dict) -> int | None:
    """The generation of an object (TOA 3.4): the length of its history plus one, as the index
    gives it. None when the object was not read."""
    if not o.get("present"):
        return None
    g = history_of(o).get(HISTORY.GENERATION)
    if isinstance(g, int) and not isinstance(g, bool) and g >= 1:
        return g
    return len(history_of(o).get(HISTORY.LISTED) or []) + 1


def parse_date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def date_key(s: str | None) -> float:
    d = parse_date(s)
    return d.timestamp() if d else 0.0


# the kinds of timestamp proofs the page knows how to check, by extension; any other is "other"
STAMP_KINDS = {".ots": "opentimestamps", ".tsr": "rfc3161"}


def stamp_kind(file: str) -> str:
    """The kind of a timestamp proof as a hint from its extension, as the index of toa gives it."""
    name = file.rsplit("/", 1)[-1]
    return STAMP_KINDS.get(name[name.rfind("."):].lower(), "other") if "." in name else "other"


def prefix_of(name: str) -> str:
    """The type of an object, the prefix of its name."""
    return kind_of(name)


def _dict(x) -> dict:
    return x if isinstance(x, dict) else {}


def _list(x) -> list:
    return x if isinstance(x, list) else []


def column(manifest: dict, field: str, col: str) -> list:
    """A column of `dependencies` or `references` (TOA 3.3.1), as written."""
    return _list(_dict(manifest.get(field)).get(col))


def objects_of(manifest: dict, field: str) -> list[dict]:
    """The objects of `dependencies.toa` or `references.toa`: [{object, note}]."""
    out = []
    for x in column(manifest, field, REL.TOA):
        if isinstance(x, str):
            out.append({"object": x, "note": None})
        elif isinstance(x, dict) and isinstance(x.get(REL.OBJECT), str):
            out.append({"object": x[REL.OBJECT], "note": x.get(REL.NOTE) if isinstance(x.get(REL.NOTE), str) else None})
    return out


def files_of(manifest: dict, field: str) -> list[dict]:
    """The files of `dependencies.file` or `references.file`: [{file, match, sha256, note}]."""
    out = []
    for x in column(manifest, field, REL.FILE):
        if isinstance(x, str):
            out.append({"file": x, "match": None, "sha256": None, "note": None})
        elif isinstance(x, dict) and isinstance(x.get("file"), str):
            m = x.get(REL.MATCH)
            out.append({"file": x["file"], "match": [str(y) for y in m] if isinstance(m, list) else None,
                        "sha256": x.get(REL.SHA256) if isinstance(x.get(REL.SHA256), str) else None,
                        "note": x.get(REL.NOTE) if isinstance(x.get(REL.NOTE), str) else None})
    return out


def other_columns(manifest: dict, field: str) -> dict:
    """The columns of `dependencies` or `references` that 0.2 does not define, as written (3.3.1)."""
    return {k: x for k, x in _dict(manifest.get(field)).items() if k not in (REL.TOA, REL.FILE)}


def file_matches(b: bytes, f: dict) -> bool | None:
    """Whether bytes are the file of an object the index lists: by its SHA-256, or where the index
    gives none (a library read by its address gives only the small files, index-format.md 5) by its
    git blob id, which the index takes from git's listing. None when it gives neither."""
    sha = f.get("sha256")
    if isinstance(sha, str) and sha:
        return hashlib.sha256(b).hexdigest() == sha
    blob = f.get("blob")
    if isinstance(blob, str) and len(blob) in (40, 64):
        h = hashlib.sha1 if len(blob) == 40 else hashlib.sha256
        return h(b"blob %d\0" % len(b) + b).hexdigest() == blob
    return None


def metric_view(md: dict) -> dict:
    """A metric of a testbench, with Gazettoa's keys."""
    return {"id": md.get(METRIC.ID), "unit": md.get(METRIC.UNIT), "better": md.get(METRIC.BETTER),
            "tolerance": md.get(METRIC.TOLERANCE), "description": md.get(METRIC.DESCRIPTION)}


def declared(spec) -> list[dict]:
    """The parameters or options a testbench declares: [{name, unit, description, default}]."""
    out = []
    for k, x in _dict(spec).items():
        x = _dict(x)
        out.append({"name": str(k), "unit": x.get(PARAM.UNIT), "description": x.get(PARAM.DESCRIPTION),
                    "default": x.get(PARAM.DEFAULT), "has_default": PARAM.DEFAULT in x})
    return out


# files of a circuit or a testbench that a netlist may include and that the RNL viewer is given with
# it: other netlists, RNL packages, Verilog-A (TOA 13.2: they are not listed again)
_DRAWN = re.compile(r"\.(sp|spi|spice|cir|net|scs|inc|include|rnl|va|vams|ckt)$", re.I)
DRAWN_MAX = 40


class Model:
    def __init__(self, index, cfg, copied: set[str] | None = None, local_files: list[Path] | None = None):
        self.index = index
        self.cfg = cfg
        self.copied = copied or set()
        self.local_files = [Path(d) for d in local_files or []]
        self.order = {lib["key"]: i for i, lib in enumerate(index.libraries)}
        self.templates: dict[str, tuple[str, str] | None] = {}
        for lib in index.libraries:
            self.templates[lib["key"]] = cfgmod.library_templates(cfg, lib.get("address"))
        self._display: dict[str, str] = {}
        self._tests: dict[str, dict] = {}
        # this site's own record of when it first saw each object and place (authorship.py), set by the build
        self.seen: dict = {"objects": {}, "notes": {}}
        # name -> same files, lineage not declared (8.3), as the index computed them; only the objects concerned
        self.same: dict[str, dict] = {}
        for n, o in index.objects.items():
            s = o.get(INDEX.SAME_FILES)
            if isinstance(s, dict) and (s.get("earlier") or s.get("later") or s.get("common")):
                self.same[n] = s
        # read with git by the build (commits.py): (library, path) -> {commit, signature}; library -> the head read
        self.commits: dict[tuple[str, str], dict] = {}
        self.heads: dict[str, str] = {}
        self.signatures: dict[str, dict] = {}  # commit -> what GitHub says of its signature

    # ------------------------------------------------------------ the index, read

    def manifest(self, name: str | None) -> dict:
        o = self.index.get(name)
        return _dict((o or {}).get("manifest"))

    def type_file(self, name: str | None) -> dict:
        o = self.index.get(name)
        return _dict((o or {}).get(INDEX.TYPE_FILE))

    def dependents(self, name: str | None, prefix: str | None = None) -> list[str]:
        """The objects that list `name` in their dependencies.toa (8.2), of the type `prefix` when given."""
        out = []
        for r in (self.index.get(name) or {}).get(INDEX.DEPENDED_BY) or []:
            n = r.get("name") if isinstance(r, dict) else None
            if isinstance(n, str) and (prefix is None or prefix_of(n) == prefix) and n not in out:
                out.append(n)
        return out

    def referrers(self, name: str | None, prefix: str | None = None) -> list[str]:
        """The objects that list `name` in their references.toa (8.2), of the type `prefix` when given."""
        out = []
        for r in (self.index.get(name) or {}).get(INDEX.REFERENCED_BY) or []:
            n = r.get("name") if isinstance(r, dict) else None
            if isinstance(n, str) and (prefix is None or prefix_of(n) == prefix) and n not in out:
                out.append(n)
        return out

    # ------------------------------------------------------------ names for people

    def label(self, o: dict) -> str | None:
        """The readable name a library gives an object (TOA 6.2): the label of its line in the
        library list, of the first place in the order of the workspace list; for a name only a
        removal record holds, the record's."""
        for loc in self.sorted_locations(o):
            if isinstance(loc.get(INDEX.LABEL), str) and loc[INDEX.LABEL]:
                return loc[INDEX.LABEL]
        for rem in o.get(INDEX.REMOVALS) or []:
            lab = _dict(rem.get("record")).get(REMOVAL.LABEL)
            if isinstance(lab, str) and lab:
                return lab
        return None

    def module(self, ifc: str | None) -> str | None:
        """The `module` of an interface (TOA 12.2)."""
        m = self.type_file(ifc).get(IFC.MODULE) if ifc else None
        return m if isinstance(m, str) and m else None

    def ifc_name(self, ifc: str | None) -> str:
        """The name of an interface for people: its module, else its label, else the start of its object name."""
        if not ifc:
            return "?"
        return self.module(ifc) or self.label(self.index.get(ifc) or {}) or ifc[:SHORT]

    def ifc_of(self, name: str | None) -> str | None:
        """The interface an object belongs to: its own name; the `ifc` of a circuit or a testbench;
        for an evidence record its `dut`'s; for a test plan the interface of the circuit of its first
        test; for an adapter the first of the two it maps; for a document the first interface it
        refers to. A frozen library has none."""
        if not name:
            return None
        p = prefix_of(name)
        if p == "ifc":
            return name
        tf = self.type_file(name)
        if p in ("ckt", "tbn"):
            ifc = tf.get(CKT.IFC)
            return ifc if isinstance(ifc, str) else None
        if p == "evd":
            dut = tf.get(EVD.DUT)
            ifc = self.type_file(dut).get(CKT.IFC) if isinstance(dut, str) else None
            if not isinstance(ifc, str):
                tbn = tf.get(EVD.TBN)
                ifc = self.type_file(tbn).get(TBN.IFC) if isinstance(tbn, str) else None
            return ifc if isinstance(ifc, str) else None
        if p == "tpl":
            for t in self.tests(name)["tests"]:
                dut = t["inputs"].get(TPL.DUT)
                ifc = self.type_file(dut).get(CKT.IFC) if isinstance(dut, str) else None
                if isinstance(ifc, str):
                    return ifc
            return None
        if p == "adp":
            ifcs = [x for x in _list(tf.get(ADP.IFC)) if isinstance(x, str)]
            return ifcs[0] if ifcs else None
        if p == "doc":
            return next((r["object"] for r in objects_of(self.manifest(name), REFERENCES) if prefix_of(r["object"]) == "ifc"), None)
        return None

    def design(self, name: str | None) -> str | None:
        """The readable name of an object without its generation (`inv/cmos.g2` -> `inv/cmos`), as
        the name of its series."""
        lab = self.label(self.index.get(name) or {}) if name else None
        return _GEN.sub("", lab) if lab else None

    def display(self, name: str | None) -> str:
        if not name:
            return ""
        if name not in self._display:
            self._display[name] = self._make_display(name)
        return self._display[name]

    def _make_display(self, name: str) -> str:
        """The readable name (TOA 6.2): the label a library gives it; else what the type
        specification suggests, with the start of the object name for the short name the author
        would have chosen."""
        o = self.index.get(name)
        short = name[:SHORT]
        if not o:
            return short + "…"
        lab = self.label(o)
        if lab:
            return lab
        if not o.get("present"):
            return short + "…"
        p = prefix_of(name)
        if p == "ifc":
            return self.module(name) or short
        if p in ("doc", "lib"):
            return title_of(o) or short
        ifc = self.ifc_of(name)
        mod = self.ifc_name(ifc) if ifc else None
        tail = f"{short}.g{generation(o) or 1}" if p in ("ckt", "tbn", "tpl") else short
        return f"{mod}/{tail}" if mod else tail

    def names(self, names) -> dict[str, list]:
        """name -> [display, prefix, present]: what a page needs to show the names it links to."""
        out = {}
        for n in names:
            if not n or n in out or not isinstance(n, str):
                continue
            o = self.index.get(n)
            out[n] = [self.display(n), prefix_of(n), 1 if (o and o.get("present")) else 0]
        return out

    # ------------------------------------------------------------ series, latest marks, newer versions

    def series(self, name: str) -> str:
        """The series of an object (TOA 3.4): the objects linked along `base`, named by the
        earliest generation its history gives."""
        listed = [x for x in history_of(self.index.get(name) or {}).get(HISTORY.LISTED) or [] if isinstance(x, str)]
        return listed[-1] if listed else name

    def latest_in(self, o: dict) -> list[str]:
        """The libraries whose library list marks the object `latest` (TOA 5.2), in the order of the
        workspace list. A mark is that library's word, not the object's."""
        out = []
        for loc in self.sorted_locations(o):
            if loc.get(INDEX.LATEST) is True and loc["library"] not in out:
                out.append(loc["library"])
        return out

    def newer(self, name: str) -> list[dict]:
        """The newer versions of an object (TOA 7.5), as the index gives them: valid objects that a
        library marks `latest`, whose verified history holds it. Each with the libraries that mark
        it, those that hold both, and whether its dependencies differ (True, False, or None when
        unknown, as for a confirmed removal record whose own manifest is not in the index); the
        newest generation first."""
        out = []
        for e in (self.index.get(name) or {}).get(INDEX.NEWER) or []:
            if not isinstance(e, dict) or not isinstance(e.get("name"), str):
                continue
            strs = lambda k: [x for x in e.get(k) or [] if isinstance(x, str)]
            dc = e.get(INDEX.DEPS_CHANGED)
            out.append({"name": e["name"], "libraries": strs(INDEX.MARKED_BY), "together": strs(INDEX.TOGETHER),
                        "dependencies_changed": dc if isinstance(dc, bool) else None})
        out.sort(key=lambda e: (-(generation(self.index.get(e["name"]) or {}) or 0), e["name"]))
        return out

    def series_groups(self, names: list[str]) -> list[dict]:
        """The objects of one list by series, in the order of the list: in each, the generations
        some library marks `latest`, every library's word shown (TOA 5.2); without a mark, the
        newest generation. The other generations are `rest`, for the page to fold."""
        by: dict[str, list[str]] = {}
        for n in names:
            by.setdefault(self.series(n), []).append(n)
        out = []
        for key, members in by.items():
            marked = [n for n in members if self.latest_in(self.index.get(n) or {})]
            if marked:
                heads = marked
            else:
                heads = [max(members, key=lambda n: (generation(self.index.get(n) or {}) or 0, self.object_seen(n) or "", n))]
            out.append({"series": key, "name": self.design(heads[0]), "marked": bool(marked),
                        "heads": heads, "rest": [n for n in members if n not in heads]})
        return out

    # ------------------------------------------------------------ when this site first saw it

    def object_seen(self, name: str) -> str | None:
        """When this site first saw the object: its own record (authorship.py), else the index's."""
        e = self.seen["objects"].get(name)
        if isinstance(e, dict) and isinstance(e.get("seen"), str):
            return e["seen"]
        s = (self.index.get(name) or {}).get(INDEX.FIRST_SEEN)
        return s if isinstance(s, str) else None

    def place_seen(self, name: str, loc: dict) -> str | None:
        """When this site first saw the object in that library: its own record, else the index's."""
        e = self.seen["objects"].get(name)
        t = _dict(_dict(e).get("places")).get(loc.get("library"))
        if isinstance(t, str):
            return t
        s = loc.get(INDEX.FIRST_SEEN)
        return s if isinstance(s, str) else None

    def note_seen(self, key: str, path: str, file: str) -> str | None:
        t = self.seen["notes"].get(f"{key}\u0000{path}\u0000{file}")
        return t if isinstance(t, str) else None

    # ------------------------------------------------------------ places and files

    def sorted_locations(self, o: dict) -> list[dict]:
        return sorted(o.get(INDEX.LOCATIONS) or [], key=lambda l: (self.order.get(l["library"], 1 << 30), l["path"]))

    def libraries_of(self, o: dict) -> list[str]:
        seen = []
        for loc in self.sorted_locations(o):
            if loc["library"] not in seen:
                seen.append(loc["library"])
        return seen

    def local_dir(self, key: str) -> Path | None:
        """A checkout of the library on this machine (`--local-files`), for a preview."""
        for d in self.local_files:
            if (d / key).is_dir():
                return d / key
        return None

    def library_ref(self, key: str) -> str | None:
        """What the page reads a library's files at on its host: the head of its branch that this
        build read with git (commits.py), else the branch itself. Objects never change at a path, and
        the page checks every file against the index."""
        lib = self.index.library(key) or {}
        return self.heads.get(key) or lib.get("branch") or None

    def library_mode(self, key: str) -> str:
        """How the page reaches the files of a library: `url` (its host), `local` (a checkout on
        this machine, through scripts/serve.py) or `copy` (copied into the site)."""
        if self.local_dir(key):
            return "local"
        if self.cfg.library_raw_mode(key) == "copy":
            return "copy"
        lib = self.index.library(key) or {}
        if self.templates.get(key) and self.library_ref(key) and lib.get("readable", True):
            return "url"
        return "copy"

    def library_file(self, key: str, path: str) -> str | None:
        """The address of a path of a library, for the page; None when only a copy reaches it."""
        mode = self.library_mode(key)
        if mode == "local":
            return f"local/{quote(key)}/{path}"
        if mode == "url":
            return cfgmod.fill(self.templates[key][0], "", self.library_ref(key), path)
        return None

    def raw_sources(self, o: dict) -> list[dict]:
        """Where the page can fetch an object's files, one entry per place: the site's copy first,
        then each library that holds it, in the order of the workspace list."""
        out = []
        if o["name"] in self.copied:
            out.append({"library": None, "raw": f"raw/{o['name']}", "kind": "copy"})
        for loc in self.sorted_locations(o):
            url = self.library_file(loc["library"], loc["path"])
            if url:
                out.append({"library": loc["library"], "raw": url, "kind": self.library_mode(loc["library"]),
                            "ref": self.library_ref(loc["library"])})
        return out

    def raw_prefix(self, o: dict) -> str | None:
        srcs = self.raw_sources(o)
        return srcs[0]["raw"] if srcs else None

    def web_url(self, key: str, path: str) -> str | None:
        tpl = self.templates.get(key)
        ref = self.library_ref(key)
        if not tpl or not tpl[1] or not ref:
            return None
        return cfgmod.fill(tpl[1], "", ref, path)

    def commit_url(self, key: str, commit: str | None) -> str | None:
        """The page of a commit on the host of a library, for github.com, gitlab.com and codeberg.org."""
        hr = cfgmod.split_address((self.index.library(key) or {}).get("address"))
        if not hr or not isinstance(commit, str) or not re.match(r"^[0-9a-f]{40}$", commit):
            return None
        host, repo = hr
        return {"github.com": f"https://github.com/{repo}/commit/{commit}", "gitlab.com": f"https://gitlab.com/{repo}/-/commit/{commit}",
                "codeberg.org": f"https://codeberg.org/{repo}/commit/{commit}"}.get(host)

    def location_view(self, o: dict, loc: dict) -> dict:
        key = loc["library"]
        notes = []
        for n in loc.get(INDEX.NOTES) or []:
            if not isinstance(n, dict) or not isinstance(n.get("file"), str):
                continue
            nv = {"file": n["file"], "size": n.get("size"), "text": n.get("text"),
                  "seen": self.note_seen(key, loc["path"], n["file"])}
            if n.get("text") is None:
                nv["raw"] = self.library_file(key, f"{loc['path']}.notes/{n['file']}")
            notes.append(nv)
        return {
            "library": key,
            "path": loc["path"],
            "seen": self.place_seen(o["name"], loc),
            "label": loc.get(INDEX.LABEL),
            "signature": self.signature_of(key, loc["path"]),
            "latest": loc.get(INDEX.LATEST) is True,
            "source_list": loc.get("source_list"),
            "notes": notes,
            "web": self.web_url(key, loc["path"]),
        }

    def stamps_of(self, o: dict) -> list[dict]:
        """The timestamp proofs of an object (TOA 4.3), from the stamps directories beside its copies:
        one entry per proof, the same file name, kind and size in several places being one proof,
        with each place that holds it (library, where the page fetches it). A proof is of the object
        name, so it holds for every copy. Nothing here checks it.

        TOA does not say what the directory holds (decision of 11-25): a file may be in a
        subdirectory (`file` holds `/`), and its kind is a hint from its extension."""
        out: dict[tuple, dict] = {}
        for loc in self.sorted_locations(o):
            for s in loc.get(INDEX.STAMPS) or []:
                if not isinstance(s, dict) or not isinstance(s.get("file"), str):
                    continue
                parts = s["file"].split("/")
                if any(x in ("", ".", "..") for x in parts):   # a path inside the directory, nothing else
                    continue
                kind = s.get("kind") if isinstance(s.get("kind"), str) and s.get("kind") else stamp_kind(s["file"])
                # each part of the path as it goes into an address: a file name may hold any character
                path = f"{loc['path']}{INDEX.STAMPS_DIR}/" + "/".join(quote(x, safe="") for x in parts)
                e = out.setdefault((s["file"], kind, s.get("size")),
                                   {"file": s["file"], "kind": kind, "size": s.get("size"), "places": []})
                e["places"].append({"library": loc["library"], "raw": self.library_file(loc["library"], path),
                                    "web": self.web_url(loc["library"], path)})
        return sorted(out.values(), key=lambda e: e["file"])

    def signature_of(self, key: str, path: str) -> dict | None:
        """The commit that first put an object at this path of a library, and its signature, read
        with git by the build (commits.py): None when it was not read; else the commit, the format
        of its signature (None when not signed), whether the library is on github.com and what
        GitHub said."""
        c = self.commits.get((key, path))
        if not isinstance(c, dict) or not c.get("commit"):
            return None
        kind = c.get("signature") if isinstance(c.get("signature"), str) and c.get("signature") else None
        hr = cfgmod.split_address((self.index.library(key) or {}).get("address"))
        return {"commit": c["commit"], "kind": kind, "github": bool(hr and hr[0] == "github.com"),
                "url": self.commit_url(key, c["commit"]), "check": self.signatures.get(c["commit"]) if kind else None}

    # ------------------------------------------------------------ relations by type

    def members(self, ifc: str) -> dict[str, list[str]]:
        """What belongs to an interface: its circuits and testbenches (whose `ifc` it is), the test
        plans that test them, the adapters that map it, and the documents about it. Circuits and
        testbenches by series, each by generation, then by when this site first saw them."""
        def order(n):
            s = self.series(n)
            return (self.design(s) or self.design(n) or "~", s, generation(self.index.get(n) or {}) or 0, self.object_seen(n) or "", n)
        ckts = [n for n in self.dependents(ifc, "ckt") if self.type_file(n).get(CKT.IFC) == ifc]
        tbns = [n for n in self.dependents(ifc, "tbn") if self.type_file(n).get(TBN.IFC) == ifc]
        adps = [n for n in self.dependents(ifc, "adp") if ifc in _list(self.type_file(n).get(ADP.IFC))]
        docs = self.referrers(ifc, "doc") + [n for n in self.dependents(ifc, "doc") if n not in self.referrers(ifc, "doc")]
        tpls: list[str] = []
        for x in ckts + tbns:
            for t in self.dependents(x, "tpl"):
                if t not in tpls:
                    tpls.append(t)
        ckts.sort(key=order)
        tbns.sort(key=order)
        tpls.sort(key=order)
        docs.sort(key=lambda n: (self.object_seen(n) or "", n), reverse=True)
        return {"ckt": ckts, "tbn": tbns, "tpl": tpls, "adp": adps, "doc": docs}

    def records_of(self, name: str, field: str) -> list[str]:
        """The evidence records whose `dut` or `tbn` (field) is this object."""
        return [n for n in self.dependents(name, "evd") if self.type_file(n).get(field) == name]

    def adapters(self, ifc: str) -> list[dict]:
        """The adapters that map this interface to another (TOA 17.3), with the other."""
        out = []
        for a in self.dependents(ifc, "adp"):
            ifcs = [x for x in _list(self.type_file(a).get(ADP.IFC)) if isinstance(x, str)]
            if ifc in ifcs and len(ifcs) == 2:
                out.append({"adp": a, "other": ifcs[1] if ifcs[0] == ifc else ifcs[0]})
        return out

    def ifc_generations(self, name: str) -> list[dict]:
        """The other generations of an interface along `base`, earlier and later, with how many
        circuits and testbenches refer to each: each refers to one generation, so the page of one
        says where the others are."""
        seen, out = {name}, []
        todo = [(x, "earlier") for x in base_of(self.index.get(name) or {})]
        todo += [(x, "later") for x in (self.index.get(name) or {}).get(INDEX.BASE_BY) or []]
        while todo:
            x, way = todo.pop(0)
            o = self.index.get(x)
            if x in seen or not o or not o.get("present") or prefix_of(x) != "ifc":
                continue
            seen.add(x)
            mb = self.members(x)
            out.append({"ifc": x, "way": way, "generation": generation(o), "ckts": len(mb["ckt"]), "tbns": len(mb["tbn"])})
            todo += [(y, way) for y in (base_of(o) if way == "earlier" else o.get(INDEX.BASE_BY) or [])]
        out.sort(key=lambda e: (e["generation"] or 0, e["ifc"]))
        return out

    # ------------------------------------------------------------ test plans and requirements

    def tests(self, tpl: str) -> dict:
        """The tests of a test plan, expanded (plan.py), with the defaults of its testbenches."""
        if tpl not in self._tests:
            self._tests[tpl] = planmod.expand(self.type_file(tpl), self.type_file)
        return self._tests[tpl]

    def test_records(self, tpl: str, test: str | None = None) -> list[str]:
        """The evidence records run from a test of a plan: those that refer to the plan and name
        the test (TOA 16.2), every test when none is given."""
        return [n for n in self.referrers(tpl, "evd") if test is None or self.type_file(n).get(EVD.TEST) == test]

    def record_test(self, evd: str) -> dict | None:
        """The test of its plan an evidence record was run from: {plan, test, requirements}; None
        when it names none, or the plan is not here or has no test of that name."""
        tf = self.type_file(evd)
        test = tf.get(EVD.TEST)
        if not isinstance(test, str):
            return None
        plans = [r["object"] for r in objects_of(self.manifest(evd), REFERENCES) if prefix_of(r["object"]) == "tpl"]
        for p in plans:
            t = next((x for x in self.tests(p)["tests"] if x["name"] == test), None)
            if t:
                return {"plan": p, "test": test, "requirements": planmod.requirements_of(t["inputs"]),
                        "differs": repro.input_diff(tf, t["inputs"])}
        return {"plan": plans[0] if plans else None, "test": test, "requirements": None, "differs": None}

    def value_of(self, evd: str, metric: str):
        x = _dict(self.type_file(evd).get(EVD.METRICS)).get(metric)
        return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None

    def plan_rows(self, tpl: str) -> list[dict]:
        """Every test of a plan, with its inputs, requirements and the records run from it, each
        record's values held against the requirements (TOA 15.2: a closed interval; a Monte Carlo
        record is held against them sample by sample on its own page)."""
        rows = []
        for t in self.tests(tpl)["tests"]:
            inp = t["inputs"]
            reqs = planmod.requirements_of(inp)
            recs = []
            for r in self.test_records(tpl, t["name"]):
                tf = self.type_file(r)
                mc = tf.get(EVD.KIND) == EVD.MC
                held = []
                for q in reqs:
                    v = None if mc else self.value_of(r, q["metric"])
                    held.append({"metric": q["metric"], "value": v, "meets": planmod.meets(q, v) if v is not None else None})
                recs.append({"name": r, "kind": tf.get(EVD.KIND), "dut": tf.get(EVD.DUT), "held": held,
                             "differs": repro.input_diff(tf, inp)})
            rows.append({"name": t["name"], "tbn": inp.get(TPL.TBN), "dut": inp.get(TPL.DUT), "adp": inp.get(TPL.ADP),
                         "conditions": planmod.conditions_of(inp), "cond_text": repro.conditions_text(planmod.conditions_of(inp)),
                         "probes": inp.get(TPL.PROBES) if isinstance(inp.get(TPL.PROBES), dict) else None,
                         "requirements": reqs, "records": recs})
        return rows

    def requirements_for(self, ckt: str) -> list[dict]:
        """The requirements test plans set on a circuit (TOA 15.2), test by test: the plan, the
        test, its testbench and conditions, each bound, and the values of the records run from that
        test, each held against it."""
        out = []
        for tpl in self.dependents(ckt, "tpl"):
            for row in self.plan_rows(tpl):
                if row["dut"] != ckt or not row["requirements"]:
                    continue
                out.append({"plan": tpl, **row, "records": [r for r in row["records"] if r["dut"] == ckt]})
        return out

    # ------------------------------------------------------------ cards and views

    def card(self, name: str) -> dict:
        o = self.index.get(name) or {"name": name, "present": False}
        p = prefix_of(name)
        m = _dict(o.get("manifest"))
        tf = self.type_file(name)
        c = {
            "name": name,
            "prefix": p,
            "display": self.display(name),
            "present": bool(o.get("present")),
            "valid": bool(o.get("valid")),
            "ifc": self.ifc_of(name),
            "libraries": self.libraries_of(o),
            "latest": self.latest_in(o),
            "seen": self.object_seen(name),
            "generation": generation(o),
            "same": bool((self.same.get(name) or {}).get("earlier")),
            "title": title_of(o),
            # one line for lists: the title, or else the first line of the description
            "summary": one_line(title_of(o)) or one_line(m.get(DESCRIPTION)),
        }
        if p == "ifc":
            c.update(module=self.module(name), pins=len(_list(tf.get(IFC.PINS))))
        elif p == "ckt":
            c.update(form=tf.get(CKT.FORM), process=tf.get(CKT.PROCESS) if isinstance(tf.get(CKT.PROCESS), str) else None,
                     author=m.get(AUTHOR), newer=[n["name"] for n in self.newer(name)], base=(base_of(o) or [None])[0])
        elif p == "tbn":
            c.update(newer=[n["name"] for n in self.newer(name)],
                     metrics=[str(md.get(METRIC.ID)) for md in _list(tf.get(TBN.METRICS)) if isinstance(md, dict)])
        elif p == "tpl":
            t = self.tests(name)
            c.update(newer=[n["name"] for n in self.newer(name)], tests=len(t["tests"]) + t["more"])
        elif p == "evd":
            c.update(kind=tf.get(EVD.KIND), dut=tf.get(EVD.DUT), tbn=tf.get(EVD.TBN), test=tf.get(EVD.TEST),
                     metrics=_dict(tf.get(EVD.METRICS)), author=m.get(AUTHOR))
        elif p == "adp":
            c.update(ifcs=[x for x in _list(tf.get(ADP.IFC)) if isinstance(x, str)])
        elif p == "doc":
            c.update(tags=[x for x in _list(m.get(TAGS)) if isinstance(x, str)])
        elif p == "lib":
            c.update(newer=[n["name"] for n in self.newer(name)], members=len(objects_of(m, DEPENDENCIES)))
        return c

    def drawing(self, o: dict, p: str) -> dict | None:
        """What the page needs to draw the netlist of a circuit or a testbench: its netlists, the
        other files they may include, and the symbol of each interface that draws one of its blocks.
        Which package draws a subcircuit is decided by the object named, not by the package's name
        (TOA 12.3): the `ifc` of a circuit or a testbench, and the `ifc` of each circuit of `uses`."""
        tf = self.type_file(o["name"])
        files = [f["path"] for f in o.get("files") or []]
        netlists = [x for x in _list(_dict(tf.get(CKT.FILES)).get(CKT.NETLIST)) if x in files]
        if not netlists:
            return None
        extra = [x for x in files if x not in netlists and _DRAWN.search(x) and x != IFC.SYMBOL_FILE][:DRAWN_MAX]
        ifcs = [tf.get(CKT.IFC)]
        if p == "ckt":
            ifcs += [self.type_file(u).get(CKT.IFC) for u in _dict(tf.get(CKT.USES)).values() if isinstance(u, str)]
        symbols, seen = [], set()
        for ifc in ifcs:
            if not isinstance(ifc, str) or ifc in seen:
                continue
            seen.add(ifc)
            io = self.index.get(ifc) or {}
            f = next((f for f in io.get("files") or [] if f.get("path") == IFC.SYMBOL_FILE), None)
            symbols.append({"ifc": ifc, "name": self.ifc_name(ifc),
                            "file": {k: f.get(k) for k in ("path", "size", "sha256", "blob")} if f else None,
                            "sources": self.raw_sources(io) if io.get("present") else []})
        by_name: dict[str, set] = {}
        for sy in symbols:
            if sy["file"]:
                by_name.setdefault(sy["name"], set()).add(sy["ifc"])
        return {"entry": netlists[0], "files": list(dict.fromkeys(netlists + extra)), "symbols": symbols,
                "clash": sorted(n for n, ifcs_ in by_name.items() if len(ifcs_) > 1)}

    def lib_members(self, name: str) -> dict:
        """The members of a frozen library (TOA 19): its dependencies.toa, with the readable names
        and groups its lib.yaml gives them, by group in the order the list first names them."""
        tf = self.type_file(name)
        labels = _dict(tf.get(LIB.MEMBERS))
        groups: dict[str, list[dict]] = {}
        objs = objects_of(self.manifest(name), DEPENDENCIES)
        for x in objs:
            e = _dict(labels.get(x["object"]))
            g = e.get(LIB.GROUP) if isinstance(e.get(LIB.GROUP), str) else ""
            groups.setdefault(g, []).append({"object": x["object"], "label": e.get(LIB.LABEL) if isinstance(e.get(LIB.LABEL), str) else None})
        return {"groups": [{"group": g, "members": ms} for g, ms in groups.items()], "count": len(objs)}

    def mc_run(self, name: str) -> dict:
        """One record of the kind mc, as the page compares it with another (TOA 16.4): which samples
        it ran and how, its simulator, its statistics, and where its samples.csv is."""
        o = self.index.get(name) or {}
        tf = self.type_file(name)
        conds = _dict(tf.get(EVD.CONDITIONS))
        st = _dict(conds.get(COND.STATISTICS))
        sim = repro.simulator_of(tf)
        f = next((f for f in o.get("files") or [] if f.get("path") == EVD.SAMPLES_FILE), None)
        points = st.get(STAT.POINTS)
        return {"name": name, "first": st.get(STAT.FIRST, 1), "last": st.get(STAT.LAST, points), "points": points,
                "mode": st.get(STAT.MODE), "sampling": st.get(STAT.SAMPLING),
                "simulator": " ".join(str(sim[k]) for k in ("name", "version") if sim.get(k) is not None) or None,
                "raw": self.raw_prefix(o) if o.get("present") else None,
                "samples": EVD.SAMPLES_FILE if f else None, "samples_sha256": (f or {}).get("sha256"), "samples_blob": (f or {}).get("blob"),
                "stats": {k: {s: x.get(s) for s in MCSTAT.ALL} for k, x in _dict(tf.get(EVD.METRICS)).items() if isinstance(x, dict)}}

    def view(self, name: str, groups_by_record: dict[str, dict], groups_by_dut: dict[str, list]) -> dict:
        """Everything the page of one object shows."""
        o = self.index.get(name) or {"name": name, "prefix": prefix_of(name), "present": False}
        p = prefix_of(name)
        m = _dict(o.get("manifest"))
        tf = self.type_file(name)
        linked: set[str] = set()
        locs = self.sorted_locations(o)
        v: dict = {
            "name": name,
            "prefix": p,
            "display": self.display(name),
            "present": bool(o.get("present")),
            "valid": bool(o.get("valid")),
            "problems": o.get("problems") or [],
            "sha256": o.get("sha256"),
            "license": m.get(LICENSE),
            "author": m.get(AUTHOR),
            "title": title_of(o),
            "description": m.get(DESCRIPTION),
            "tags": [x for x in _list(m.get(TAGS)) if isinstance(x, str)],
            "generation": generation(o),
            "latest": self.latest_in(o),
            "ifc": self.ifc_of(name),
            "manifest": o.get("manifest"),
            "type_file": o.get(INDEX.TYPE_FILE),
            # the SHA-256 of each file, or for a library read by its address only its git blob id
            "files": [{k: f.get(k) for k in ("path", "size", "sha256", "blob")} for f in o.get("files") or []],
            "locations": [self.location_view(o, loc) for loc in locs],
            "seen": self.seen_view(name, locs),
            "stamps": self.stamps_of(o),
            "same_files": self.same.get(name),
            "removals": [
                {"library": r["library"], "path": r.get("path"), "seen": r.get(INDEX.FIRST_SEEN), "valid": r.get("valid"),
                 # its history checked against the object itself or a record confirmed before (TOA 4.2, 8.3)
                 "confirmed": r.get(INDEX.CONFIRMED) is True,
                 "reason": _dict(r.get("record")).get(REMOVAL.REASON),
                 "label": _dict(r.get("record")).get(REMOVAL.LABEL),
                 "removed_commit": _dict(r.get("record")).get(REMOVAL.COMMIT),
                 "web": self.web_url(r["library"], r["path"]) if r.get("path") else None}
                for r in o.get(INDEX.REMOVALS) or [] if isinstance(r, dict) and r.get("library")
            ],
            # the relations of the manifest (TOA 3.3), as written, with what the index found
            "dependencies": objects_of(m, DEPENDENCIES),
            "file_dependencies": files_of(m, DEPENDENCIES),
            "references_toa": objects_of(m, REFERENCES),
            "file_references": files_of(m, REFERENCES),
            "other_columns": {"dependencies": other_columns(m, DEPENDENCIES), "references": other_columns(m, REFERENCES)},
            "depended_by": o.get(INDEX.DEPENDED_BY) or [],
            "referenced_by": o.get(INDEX.REFERENCED_BY) or [],
            "base": base_of(o),
            "history": o.get(INDEX.HISTORY),
            "base_by": o.get(INDEX.BASE_BY) or [],
            "newer": self.newer(name),
            "raw": self.raw_prefix(o) if o.get("present") else None,
            "raw_sources": self.raw_sources(o) if o.get("present") else [],
        }
        linked.update(r["object"] for r in v["dependencies"] + v["references_toa"])
        linked.update(r["name"] for r in v["depended_by"] + v["referenced_by"] if isinstance(r, dict) and r.get("name"))
        linked.update(v["base"])
        linked.update(v["base_by"])
        linked.update(n["name"] for n in v["newer"])
        h = v["history"] or {}
        for k in ("listed", "verified", "declared"):
            linked.update(h.get(k) or [])
        if h.get("nearest"):
            linked.add(h["nearest"])
        if v["ifc"]:
            linked.add(v["ifc"])
        for k in ("earlier", "later"):
            linked.update(x["object"] for x in (v["same_files"] or {}).get(k) or [])

        if p == "ifc":
            v["module"] = self.module(name)
            v["pins"] = [{k: pin.get(f) for k, f in (("name", PIN.NAME), ("kind", PIN.KIND), ("direction", PIN.DIRECTION),
                                                     ("width", PIN.WIDTH), ("description", PIN.DESCRIPTION))}
                         for pin in _list(tf.get(IFC.PINS)) if isinstance(pin, dict)]
            v["has_symbol"] = any(f["path"] == IFC.SYMBOL_FILE for f in v["files"])
            v["adapters"] = self.adapters(name)
            for a in v["adapters"]:
                linked.update((a["adp"], a["other"]))
        elif p == "ckt":
            uses = []
            for sub, u in _dict(tf.get(CKT.USES)).items():
                uses.append({"subckt": str(sub), "ckt": u if isinstance(u, str) else None,
                             "ifc": self.type_file(u).get(CKT.IFC) if isinstance(u, str) else None})
                linked.update(x for x in (uses[-1]["ckt"], uses[-1]["ifc"]) if isinstance(x, str))
            v.update(subckt=tf.get(CKT.SUBCKT), form=tf.get(CKT.FORM), process=tf.get(CKT.PROCESS),
                     netlist=[x for x in _list(_dict(tf.get(CKT.FILES)).get(CKT.NETLIST)) if isinstance(x, str)], uses=uses)
            v["drawing"] = self.drawing(o, p)
            v["records"] = [self.card(r) for r in self.records_of(name, EVD.DUT)]
            v["groups"] = groups_by_dut.get(name, [])
            for g in v["groups"]:
                linked.update(g["records"])
                linked.add(g["tbn"])
            v["requirements"] = self.requirements_for(name)
            for r in v["requirements"]:
                linked.update(x for x in (r["plan"], r["tbn"], r["adp"]) if isinstance(x, str))
                linked.update(x["name"] for x in r["records"])
            v["plans"] = self.dependents(name, "tpl")
            linked.update(v["plans"])
        elif p == "tbn":
            an = _dict(tf.get(TBN.ANALYZE))
            v.update(socket=tf.get(TBN.SOCKET),
                     probes=[{"name": str(x.get(PROBE.NAME)), "description": x.get(PROBE.DESCRIPTION)}
                             for x in _list(tf.get(TBN.PROBES)) if isinstance(x, dict) and x.get(PROBE.NAME) is not None],
                     metrics=[metric_view(md) for md in _list(tf.get(TBN.METRICS)) if isinstance(md, dict)],
                     parameters=declared(tf.get(TBN.PARAMETERS)), options=declared(tf.get(TBN.OPTIONS)),
                     simulators=[{"name": s.get(SIM.NAME), "version": s.get(SIM.VERSION), "flags": s.get(SIM.FLAGS)}
                                 for s in _list(tf.get(TBN.SIMULATORS)) if isinstance(s, dict)],
                     analyze={k: x for k, x in an.items() if k != ANALYZE.RESULTS} or None, results=an.get(ANALYZE.RESULTS),
                     netlist=[x for x in _list(_dict(tf.get(TBN.FILES)).get(CKT.NETLIST)) if isinstance(x, str)])
            v["drawing"] = self.drawing(o, p)
            v["records"] = [self.card(r) for r in self.records_of(name, EVD.TBN)]
            linked.update(c["dut"] for c in v["records"] if isinstance(c.get("dut"), str))
            v["plans"] = self.dependents(name, "tpl")
            linked.update(v["plans"])
        elif p == "tpl":
            t = self.tests(name)
            configs = _dict(tf.get(TPL.CONFIGS))
            v["configs"] = [{"name": str(k), "value": x} for k, x in configs.items()]
            v["rows"] = [x for x in _list(tf.get(TPL.TESTS))]
            v["tests"] = self.plan_rows(name)
            v["more_tests"] = t["more"]
            v["unknown_configs"] = t["unknown"]
            for r in v["tests"]:
                linked.update(x for x in (r["tbn"], r["dut"], r["adp"]) if isinstance(x, str))
                linked.update(x["name"] for x in r["records"])
            v["defs"] = {}
            for r in v["tests"]:
                if isinstance(r["tbn"], str) and r["tbn"] not in v["defs"]:
                    v["defs"][r["tbn"]] = {md.get(METRIC.ID): {"unit": md.get(METRIC.UNIT)} for md in _list(self.type_file(r["tbn"]).get(TBN.METRICS)) if isinstance(md, dict)}
        elif p == "evd":
            kind = tf.get(EVD.KIND)
            v["kind"] = kind if isinstance(kind, str) else None
            # a kind Gazettoa does not know is shown as it is, by the common rules only (TOA 16.2)
            v["known_kind"] = kind in EVD.KINDS
            conds = _dict(tf.get(EVD.CONDITIONS))
            env = _dict(tf.get(EVD.ENVIRONMENT))
            tbn = tf.get(EVD.TBN) if isinstance(tf.get(EVD.TBN), str) else None
            # the net of the circuit tested that each probe was, in this run, with what the testbench says of it
            known = {str(x.get(PROBE.NAME)).lower(): x for x in _list(self.type_file(tbn).get(TBN.PROBES)) if isinstance(x, dict)}
            pr = tf.get(EVD.PROBES)
            v["probes"] = [{"name": str(k), "net": x, "description": _dict(known.get(str(k).lower())).get(PROBE.DESCRIPTION)}
                           for k, x in pr.items()] if isinstance(pr, dict) else None
            v.update(dut=tf.get(EVD.DUT), tbn=tbn, adp=tf.get(EVD.ADP) if isinstance(tf.get(EVD.ADP), str) else None,
                     test=self.record_test(name),
                     # the slots in their order, then anything else written there (statistics, 16.3)
                     conditions=[[k, conds.get(k)] for k in COND.SLOTS] + [[k, x] for k, x in conds.items() if k not in COND.SLOTS],
                     environment=env, simulator=repro.simulator_of(tf) or None,
                     metrics=_dict(tf.get(EVD.METRICS)),
                     evidence=[{"path": e.get(EVIDENCE.PATH), "format": e.get(EVIDENCE.FORMAT), "label": e.get(EVIDENCE.LABEL)}
                               for e in _list(tf.get(EVD.EVIDENCE)) if isinstance(e, dict)],
                     group=groups_by_record.get(name))
            v["metric_defs"] = {md.get(METRIC.ID): {"unit": md.get(METRIC.UNIT), "better": md.get(METRIC.BETTER), "tolerance": md.get(METRIC.TOLERANCE)}
                                for md in _list(self.type_file(tbn).get(TBN.METRICS)) if isinstance(md, dict)}
            if v["test"]:
                linked.update(x for x in (v["test"]["plan"],) if isinstance(x, str))
                if v["test"]["requirements"] and kind != EVD.MC:
                    v["test"]["held"] = [{**q, "value": self.value_of(name, q["metric"]),
                                          "meets": planmod.meets(q, self.value_of(name, q["metric"])) if self.value_of(name, q["metric"]) is not None else None}
                                         for q in v["test"]["requirements"]]
            linked.update(x for x in (v["dut"], v["tbn"], v["adp"]) if isinstance(x, str))
            if kind == EVD.MC:
                # a Monte Carlo simulation (16.3): what the page needs to draw its samples, hold them
                # against the requirements of its test, and compare it with the others of its group
                st = conds.get(COND.STATISTICS)
                v["statistics"] = st if isinstance(st, dict) else None
                v["runs"] = [self.mc_run(r) for r in (v["group"] or {}).get("records") or [name]]
                # the Monte Carlo records of the same testbench and circuit with other inputs, compared by statistics (16.4)
                mine = set((v["group"] or {}).get("records") or [name])
                v["others"] = [self.mc_run(r) for r in self.records_of(tbn, EVD.TBN) if r not in mine
                               and self.type_file(r).get(EVD.KIND) == EVD.MC and self.type_file(r).get(EVD.DUT) == v["dut"]][:20] if tbn else []
                linked.update(x["name"] for x in v["others"])
            v["counts_for"] = repro.record_library(self, o) if o.get("present") else None
            if v["group"]:
                linked.update(v["group"]["records"])
        elif p == "adp":
            pins = tf.get(ADP.PINS)
            ifcs = [x for x in _list(tf.get(ADP.IFC)) if isinstance(x, str)]
            v.update(kind=tf.get(ADP.KIND), ifcs=ifcs,
                     pins_same=pins == ADP.SAME,
                     pins=[{"a": str(k), "b": str(x)} for k, x in pins.items()] if isinstance(pins, dict) else None)
            linked.update(ifcs)
        elif p == "lib":
            v["members"] = self.lib_members(name)
            linked.update(x["object"] for g in v["members"]["groups"] for x in g["members"])
        v["names"] = self.names(sorted(linked | {name}))
        return v

    def seen_view(self, name: str, locs: list[dict]) -> dict | None:
        """When this site first saw the object, and where: its own record (authorship.py), with the
        library of the place it saw first."""
        e = self.seen["objects"].get(name)
        if not isinstance(e, dict):
            return None
        return {"seen": e.get("seen"), "library": e.get("library"), "before": bool(e.get("before"))}
