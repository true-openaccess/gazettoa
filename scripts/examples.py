"""Build a preview of Gazettoa from the small examples of toa and a drawing demo.

    python gaze/scripts/examples.py [--toa-src DIR] [--toa EXE] [--rnl EXE] [--work DIR] [--out DIR] [--test-data]

1. The examples of toa (`toa/examples/`) are four small libraries of TOA 0.2, as directories.
   `toa index` reads a library on this machine as a directory, so they are read where they are.
2. The examples have no symbols, no drawings, no Monte Carlo records and no adapter.
   `scripts/demo/` holds the drafts of a small library that has them; they are sealed with
   `toa seal` and tidied with `toa source --publish` into <work>/demo/gaze-demo, a git repository
   of its own (made anew each time), with fixed dates:
   - day 1: the interfaces, an adapter, the circuits, the testbenches and a test plan; then the
     evidence records, which name only objects (TOA 16.2), so they are sealed once those are; then
     a frozen library of all of them. The library list gets the readable names, groups and latest
     marks a maintainer writes (`cmos.g2`, not `cmos.g1`, is marked). One commit.
   - day 2: `cmos-copy`, the netlist of `cmos.g1` byte for byte by another author, without base, so
     that the site has a later object with the same files as an earlier one of another author
     (decision B35); it is left unmarked. Its commit is signed with an SSH key made for the demo on
     the spot; without ssh-keygen it is not signed. Then `cmos.g1` gets a timestamp proof beside it
     (TOA 4.3): an RFC 3161 token for its name from a time-stamping service that openssl makes on
     the spot (its certificate is in <work>/demo/gaze-demo.keys/tsa/); without openssl there is none.
3. <work>/workspace.source.jsonl lists the five libraries by their addresses and their directories
   on this machine, and <work>/gaze.yaml names the preview; <work> is the instance.
4. `toa index` twice, as a deployment would run it: after day 1 and after day 2. The index tells
   earlier from later by when it first saw each object, to the second, so the second run starts
   at least a second after the first and the copy of day 2 is later than its original. The times
   are those of the runs: `toa` takes no time from outside (`SOURCE_DATE_EPOCH` is not read).
5. `python -m gaze build --instance <work> --index <work>/index --out <out> --local-files toa/examples
   --local-files <work>/demo`: the page reads the files of each library where they are on this
   machine, through `scripts/serve.py`; the commits and the signature of the demo are read from its
   git repository.

With --test-data the index is also copied to gaze/tests/data/examples-index, which the tests read.

Then serve the site with the files beside it:
`python gaze/scripts/serve.py --site gaze/_site --local-files toa/examples --local-files gaze/.work/examples/demo`.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

GAZE = Path(__file__).resolve().parent.parent
EXAMPLES = ["official", "lee", "alice", "official-chen"]
EXAMPLES_ADDRESS = "https://example.org/toa-examples/{}.git"
DEMO = "gaze-demo"
DEMO_ADDRESS = "https://example.org/gaze-demo/gaze-demo.git"
DAY1 = "2026-11-20T09:00:00Z"
DAY2 = "2026-11-21T09:00:00Z"
# the readable names and groups the maintainer of the demo writes in its library list (TOA 6.2), by
# draft; and the lines marked latest (TOA 5.2): one generation of each series but cmos-copy, and
# cmos.g1 left for cmos.g2, so its page shows a newer version
LABELS = {
    "ifc_draft-inv": ("inv", "inv"), "ifc_draft-buf2": ("buf2", "buf2"), "ifc_draft-inv-alt": ("inv-alt", "inv"),
    "adp_draft-inv-alt": ("inv/inv-alt", "inv"),
    "ckt_draft-cmos": ("inv/cmos.g1", "inv"), "ckt_draft-cmos-2": ("inv/cmos.g2", "inv"), "ckt_draft-cmos-x2": ("inv/cmos-x2.g1", "inv"),
    "ckt_draft-cmos-lp": ("inv/cmos-lp.g1", "inv"), "ckt_draft-two-inv": ("buf2/two-inv.g1", "buf2"),
    "ckt_draft-cmos-copy": ("inv/cmos-copy.g1", "inv"),
    "tbn_draft-inv-char": ("inv/char.g1", "inv"), "tbn_draft-buf2-delay": ("buf2/delay.g1", "buf2"),
    "tpl_draft-inv-char": ("inv/char-plan.g1", "inv"),
    "evd_draft-cmos-a": ("inv/20261120T0900Z-cmos-a", "inv"), "evd_draft-cmos-b": ("inv/20261120T0900Z-cmos-b", "inv"),
    "evd_draft-cmos-low": ("inv/20261120T0900Z-cmos-low", "inv"), "evd_draft-cmos-x2": ("inv/20261120T0900Z-cmos-x2", "inv"),
    "evd_draft-cmos-lp": ("inv/20261120T0900Z-cmos-lp", "inv"), "evd_draft-two-inv": ("buf2/20261120T0900Z-two-inv", "buf2"),
    "evd_draft-cmos-mc": ("inv/20261120T0900Z-cmos-mc", "inv"), "evd_draft-cmos-mc-b": ("inv/20261120T0900Z-cmos-mc-b", "inv"),
    "lib_draft-demo": ("gaze-demo.g1", None),
}
LATEST = {"ifc_draft-inv", "ifc_draft-buf2", "ifc_draft-inv-alt", "adp_draft-inv-alt", "ckt_draft-cmos-2", "ckt_draft-cmos-x2",
          "ckt_draft-cmos-lp", "ckt_draft-two-inv", "tbn_draft-inv-char", "tbn_draft-buf2-delay", "tpl_draft-inv-char", "lib_draft-demo"}
STAMPED = "ckt_draft-cmos"


def run(cmd: list, **kw) -> subprocess.CompletedProcess:
    print("+", " ".join(str(c) for c in cmd), file=sys.stderr)
    r = subprocess.run([str(c) for c in cmd], stdin=subprocess.DEVNULL, **kw)
    if r.returncode != 0:
        if kw.get("capture_output"):
            out = r.stdout if isinstance(r.stdout, str) else (r.stdout or b"").decode("utf-8", "replace")
            err = r.stderr if isinstance(r.stderr, str) else (r.stderr or b"").decode("utf-8", "replace")
            sys.stderr.write(out + err)
        sys.exit(f"exit {r.returncode}")
    return r


def rmtree(path: Path) -> None:
    """Remove a directory, read-only files too (git makes its objects read-only on Windows)."""
    def again(fn, p, _):
        os.chmod(p, stat.S_IWRITE)
        fn(p)
    shutil.rmtree(path, onerror=again)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def seal(toa: Path, dest: Path, env: dict, names: dict[str, str]) -> None:
    """`toa seal ./`: every draft placed in the directory; the names it got go into `names`."""
    r = run([toa, "seal", "./", "--no-workspace", "--json"], cwd=dest, env=env, capture_output=True, text=True, encoding="utf-8")
    for line in r.stdout.splitlines():
        e = json.loads(line) if line.strip().startswith("{") else {}
        if e.get("kind") == "sealed":
            names[e["draft"]] = e["object"]


def place(src: Path, dest: Path, names: dict[str, str]) -> None:
    """Copy drafts into the library, the drafts they name by $(draft) given the names they got."""
    for d in sorted(p for p in src.iterdir() if p.is_dir()):
        shutil.copytree(d, dest / d.name)
        for f in (dest / d.name).rglob("*.yaml"):
            text = f.read_bytes().decode("utf-8")
            for draft, name in names.items():
                text = text.replace(f"$({draft})", name)
            if "$(" in text:
                sys.exit(f"{f}: names a draft that is not sealed")
            f.write_bytes(text.encode("utf-8"))


def maintain(dest: Path, names: dict[str, str]) -> None:
    """What the maintainer writes in the library list by hand (TOA 5.2, 6.2): readable names,
    groups and latest marks, by draft. `toa source --publish` keeps them when it writes the list again."""
    path = dest / "library.source.jsonl"
    by_name = {names[d]: d for d in names}
    out = []
    for line in path.read_bytes().decode("utf-8").splitlines():
        e = json.loads(line) if line.strip() else None
        d = by_name.get(e.get("object")) if isinstance(e, dict) else None
        if d in LABELS:
            label, group = LABELS[d]
            e["label"] = label
            if group:
                e["group"] = group
            if d in LATEST:
                e["latest"] = True
            line = json.dumps(e, ensure_ascii=False)
        out.append(line)
    path.write_bytes(("\n".join(out) + "\n").encode("utf-8"))


def signing_env(env: dict, keys: Path) -> dict | None:
    """git settings that sign commits with an SSH key made for the demo, or None without ssh-keygen.
    The key is thrown away with the work directory; nothing verifies it but the demo itself."""
    ssh_keygen = shutil.which("ssh-keygen")
    if not ssh_keygen:
        print("ssh-keygen not found: the later publication of the demo is not signed", file=sys.stderr)
        return None
    keys.mkdir(parents=True, exist_ok=True)
    key = keys / "demo_ed25519"
    if not key.is_file():
        run([ssh_keygen, "-q", "-t", "ed25519", "-N", "", "-C", "Gazettoa demo", "-f", key])
    settings = {"gpg.format": "ssh", "user.signingkey": key.resolve().as_posix(), "commit.gpgsign": "true"}
    out = {**env, "GIT_CONFIG_COUNT": str(len(settings))}
    for i, (k, v) in enumerate(settings.items()):
        out[f"GIT_CONFIG_KEY_{i}"], out[f"GIT_CONFIG_VALUE_{i}"] = k, v
    return out


TSA_CONFIG = """[ tsa ]
default_tsa = demo
[ demo ]
serial = serial
signer_cert = tsa.crt
signer_key = tsa.key
signer_digest = sha256
default_policy = 1.2.3.4.1
digests = sha256
accuracy = secs:1
ordering = yes
tsa_name = yes
ess_cert_id_chain = no
ess_cert_id_alg = sha256
"""


def demo_stamp(name: str, keys: Path) -> tuple[str, bytes] | None:
    """A time-stamp token of RFC 3161 for an object name (TOA 4.3), from a time-stamping service made
    for the demo on the spot with openssl, or None without openssl. The token is real and checks
    against keys/tsa/tsa.crt; it proves nothing beyond this machine. Returns its file name and bytes."""
    openssl = shutil.which("openssl")
    if not openssl:
        print("openssl not found: the demo has no timestamp proof", file=sys.stderr)
        return None
    d = keys / "tsa"
    d.mkdir(parents=True, exist_ok=True)
    (d / "tsa.cnf").write_bytes(TSA_CONFIG.encode("utf-8"))
    (d / "serial").write_bytes(b"01\n")
    (d / "name").write_bytes(name.encode("ascii"))     # the object name, without a line end
    quiet = {"cwd": d, "capture_output": True}
    if not (d / "tsa.crt").is_file():
        run([openssl, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "3650",
             "-subj", "/CN=Gazettoa demo time-stamping service", "-addext", "extendedKeyUsage=critical,timeStamping",
             "-keyout", "tsa.key", "-out", "tsa.crt"], **quiet)
    run([openssl, "ts", "-query", "-data", "name", "-sha256", "-cert", "-no_nonce", "-out", "query.tsq"], **quiet)
    run([openssl, "ts", "-reply", "-queryfile", "query.tsq", "-config", "tsa.cnf", "-token_out", "-out", "token.tsr"], **quiet)
    run([openssl, "ts", "-verify", "-data", "name", "-in", "token.tsr", "-token_in", "-CAfile", "tsa.crt"], **quiet)
    return "20261121-demo-tsa.tsr", (d / "token.tsr").read_bytes()


def git_env(day: str) -> dict:
    return {**os.environ, "GIT_AUTHOR_NAME": "Gazettoa demo", "GIT_AUTHOR_EMAIL": "demo@example.org",
            "GIT_COMMITTER_NAME": "Gazettoa demo", "GIT_COMMITTER_EMAIL": "demo@example.org",
            "GIT_AUTHOR_DATE": day, "GIT_COMMITTER_DATE": day}


def demo_day1(toa: Path, dest: Path) -> dict[str, str]:
    """The first day of the demo: everything but cmos-copy, in one commit. Draft -> object name."""
    if dest.exists():
        rmtree(dest)
    dest.mkdir(parents=True)
    src = GAZE / "scripts" / "demo"
    env = git_env(DAY1)
    run(["git", "init", "--quiet", "--object-format=sha1"], cwd=dest, env=env)
    run(["git", "symbolic-ref", "HEAD", "refs/heads/main"], cwd=dest, env=env)
    write(dest / ".gitattributes", "* -text\n")
    names: dict[str, str] = {}
    for d in sorted(p for p in src.iterdir() if p.is_dir() and "_draft-" in p.name):
        shutil.copytree(d, dest / d.name)
    seal(toa, dest, env, names)
    # evidence records name only objects (TOA 16.2), then a frozen library of everything so far
    for step in ("evd", "lib"):
        place(src / step, dest, names)
        seal(toa, dest, env, names)
    run([toa, "source", ".", "--publish", "--to", DEMO_ADDRESS, "--no-workspace"], cwd=dest, env=env)
    maintain(dest, names)
    run(["git", "add", "-A"], cwd=dest, env=env)
    run(["git", "commit", "--quiet", "-m", "Publish the demo of Gazettoa"], cwd=dest, env=env)
    run([toa, "check", ".", "--no-workspace"], cwd=dest, env=env)
    return names


def demo_day2(toa: Path, dest: Path, names: dict[str, str]) -> None:
    """The second day: cmos-copy in a signed commit, then a timestamp proof of cmos.g1."""
    src = GAZE / "scripts" / "demo"
    env = git_env(DAY2)
    place(src / "later", dest, names)
    seal(toa, dest, env, names)
    run([toa, "source", ".", "--publish", "--to", DEMO_ADDRESS, "--no-workspace"], cwd=dest, env=env)
    maintain(dest, names)
    run(["git", "add", "-A"], cwd=dest, env=env)
    signed = signing_env(env, dest.parent / (dest.name + ".keys"))
    run(["git", "commit", "--quiet", "-m", "Publish a copy of cmos.g1 by another author"], cwd=dest, env=signed or env)
    # a timestamp proof of cmos.g1, the original, in the stamps directory beside it (TOA 4.3)
    name = names[STAMPED]
    stamp = demo_stamp(name, dest.parent / (dest.name + ".keys"))
    if stamp:
        (dest / f"{name}.stamps").mkdir()
        (dest / f"{name}.stamps" / stamp[0]).write_bytes(stamp[1])
        run(["git", "add", "-A"], cwd=dest, env=env)
        run(["git", "commit", "--quiet", "-m", "Add a timestamp proof of cmos.g1"], cwd=dest, env=env)
    run([toa, "check", ".", "--no-workspace"], cwd=dest, env=env)


def index(toa: Path, work: Path) -> None:
    """One run of `toa index`, in a second of its own: the index keeps times to the second."""
    time.sleep(1.1)
    run([toa, "index", "--no-workspace", "-w", work / "workspace.source.jsonl", "-o", work / "index", "--offline"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--toa-src", type=Path, default=GAZE.parent / "toa", help="the toa source (default: ../toa beside gaze/)")
    ap.add_argument("--toa", help="the toa executable (default: <toa-src>/target/release/toa, built if missing)")
    ap.add_argument("--rnl", help="the rnl executable, to draw symbols (default: rnl on PATH)")
    ap.add_argument("--work", type=Path, default=GAZE / ".work" / "examples")
    ap.add_argument("--out", type=Path, default=GAZE / "_site")
    ap.add_argument("--test-data", action="store_true", help="copy the index to gaze/tests/data/examples-index too")
    a = ap.parse_args()
    exe = "toa.exe" if os.name == "nt" else "toa"
    toa = Path(a.toa) if a.toa else a.toa_src / "target" / "release" / exe
    if not toa.is_file():
        if not (a.toa_src / "Cargo.toml").is_file():
            sys.exit(f"no toa executable at {toa} and no toa source at {a.toa_src}")
        run(["cargo", "build", "--release", "-p", "toa-cli"], cwd=a.toa_src)
    toa = toa.resolve()
    work = a.work.resolve()
    examples = (a.toa_src / "examples").resolve()
    demo = work / "demo" / DEMO

    lines = [{"toa": "source/2"}]
    for lib in EXAMPLES:
        lines.append({"include": "library.source.jsonl", "group": lib, "branch": "main",
                      "sources": [{"git": EXAMPLES_ADDRESS.format(lib)}, {"local": (examples / lib).as_posix()}]})
    lines.append({"include": "library.source.jsonl", "group": DEMO, "branch": "main",
                  "sources": [{"git": DEMO_ADDRESS}, {"local": demo.as_posix()}]})
    write(work / "workspace.source.jsonl", "".join(json.dumps(e) + "\n" for e in lines))
    write(work / "gaze.yaml", "schema: gaze/instance/1\ntitle: Gazettoa\n"
          "description: The small examples of toa and a drawing demo, read from this machine.\n")
    if (work / "index").exists():
        rmtree(work / "index")

    names = demo_day1(toa, demo)
    index(toa, work)
    demo_day2(toa, demo, names)
    index(toa, work)
    if a.test_data:
        dst = GAZE / "tests" / "data" / "examples-index"
        if dst.exists():
            rmtree(dst)
        # not toa's own temporary directories (.toa-tmp-*): a run may leave the last index set aside there
        shutil.copytree(work / "index", dst, ignore=shutil.ignore_patterns("state.json", ".toa-tmp-*"))
        write(GAZE / "tests" / "data" / "demo-names.json", json.dumps(names, indent=1, sort_keys=True) + "\n")

    out = a.out.resolve()
    if out.exists():
        rmtree(out)
    cmd = [sys.executable, "-m", "gaze", "build", "--instance", work, "--index", work / "index", "--out", out,
           "--toa", toa, "--offline", "--site-url", "http://localhost:47950/", "--local-files", examples, "--local-files", work / "demo"]
    if a.rnl:
        cmd += ["--rnl", a.rnl]
    run(cmd, cwd=GAZE / "builder")
    return 0


if __name__ == "__main__":
    sys.exit(main())
