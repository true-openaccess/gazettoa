"""Which commit first put each object into a library, and its signature, read with git.

The index of toa reads no commits (TOA 8.3, decision B50: git in toa is only for hashes and
fetching; a site that wants the commits reads them with git itself). This site wants one thing
from them: who put an object into a library, as a signed commit shows it (decision B35). So the
build reads, for each library:

- **the commit that first put the object at its path:** along first parents of the publication
  branch, the earliest commit that added the object's `toa.yaml` at that path; a merge counts as
  the commit that added what it merged, as the branch saw it;
- **whether that commit is signed, and how:** the format of its signature (`ssh`, `openpgp`,
  `x509`, `other`), from the armour of its `gpgsig` header, unverified. For a library on
  github.com, authorship.py asks GitHub whether it verified and for which account.

The dates of commits are not read: they are written by the committers and prove nothing (TOA 11);
the times of this site are the index's `first_seen` and its own record (authorship.py).

Where git reads a library: a checkout of it on this machine (`--local-files`, for a preview), or a
bare clone of its address kept in the git cache (`--git-cache`), made without the files' contents
(`--filter=blob:none`) and fetched again on each build unless offline. Without either, or when git
cannot read the log (it needs git 2.31 or later, for `log --diff-merges`), nothing is read of that
library, and its pages say the site did not read its commits. Git runs only on what this instance's workspace list
names, never runs a hook (a bare clone has none, a checkout's are turned off), and never asks for
a password.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

TIMEOUT = 600
_SHA = re.compile(r"^[0-9a-f]{40}$")
ARMOUR = {"-----BEGIN SSH SIGNATURE-----": "ssh", "-----BEGIN PGP SIGNATURE-----": "openpgp",
          "-----BEGIN SIGNED MESSAGE-----": "x509"}


def _env() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="", SSH_ASKPASS="", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, LC_ALL="C")
    return env


def _git(repo: Path | None, args: list[str], *, input: bytes | None = None, timeout: int = TIMEOUT) -> subprocess.CompletedProcess:
    cmd = ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "credential.helper=", "-c", "protocol.file.allow=never"]
    if repo is not None:
        cmd += ["-C", str(repo)]
    return subprocess.run(cmd + args, input=input, capture_output=True, timeout=timeout, env=_env(),
                          stdin=None if input is not None else subprocess.DEVNULL)


def signature_format(raw: bytes) -> str | None:
    """The format of the signature of a commit object as git stores it, or None when not signed."""
    head = raw.split(b"\n\n", 1)[0].decode("utf-8", "replace")
    for line in head.split("\n"):
        for field in ("gpgsig ", "gpgsig-sha256 "):
            if line.startswith(field):
                return ARMOUR.get(line[len(field):].strip(), "other")
    return None


def first_commits(repo: Path, ref: str) -> dict[str, str]:
    """Object path -> the earliest commit along first parents of `ref` that added `<path>/toa.yaml`."""
    r = _git(repo, ["log", "--first-parent", "--diff-merges=first-parent", "--diff-filter=A", "--name-only", "-z",
                    "--no-renames", "--format=%x01%H", ref, "--"])
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[:300])
    out: dict[str, str] = {}
    # newest first: an earlier commit that added the same path replaces a later one
    for chunk in r.stdout.split(b"\x01"):
        if not chunk:
            continue
        sha, _, rest = chunk.partition(b"\0")
        sha = sha.decode("ascii", "replace").strip()
        if not _SHA.match(sha):
            continue
        for p in rest.split(b"\0"):
            p = p.lstrip(b"\n").decode("utf-8", "replace")
            if p == "toa.yaml":
                out[""] = sha
            elif p.endswith("/toa.yaml"):
                out[p[: -len("/toa.yaml")]] = sha
    return out


def signatures(repo: Path, commits: set[str]) -> dict[str, str | None]:
    """Commit -> the format of its signature, or None when not signed."""
    if not commits:
        return {}
    order = sorted(commits)
    r = _git(repo, ["cat-file", "--batch"], input=("\n".join(order) + "\n").encode("ascii"))
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[:300])
    out: dict[str, str | None] = {}
    data, i = r.stdout, 0
    while i < len(data):
        nl = data.index(b"\n", i)
        head = data[i:nl].decode("ascii", "replace").split()
        i = nl + 1
        if len(head) < 3 or head[1] != "commit":
            continue
        size = int(head[2])
        out[head[0]] = signature_format(data[i:i + size])
        i += size + 1
    return out


def _cache_dir(cache: Path, address: str, branch: str) -> Path:
    return cache / (hashlib.sha256(f"{address}\n{branch}".encode("utf-8")).hexdigest()[:24] + ".git")


def bare_clone(cache: Path, address: str, branch: str, offline: bool, log) -> tuple[Path, str] | None:
    """A bare clone of one branch of a library, kept in the cache and fetched again unless offline:
    (its directory, the ref to read), or None when there is none."""
    d = _cache_dir(cache, address, branch)
    ref = f"refs/heads/{branch}"
    if not re.match(r"^(https|ssh)://", address) or branch.startswith("-"):
        return None
    if offline:
        return (d, ref) if d.is_dir() else None
    if not d.is_dir():
        cache.mkdir(parents=True, exist_ok=True)
        r = _git(None, ["clone", "--quiet", "--bare", "--filter=blob:none", "--single-branch", "--branch", branch, "--", address, str(d)])
        if r.returncode != 0:
            log(f"git: could not clone {address} ({r.stderr.decode('utf-8', 'replace').strip()[:200]})")
            return None
    else:
        r = _git(d, ["fetch", "--quiet", "--filter=blob:none", "--", address, f"+{ref}:{ref}"])
        if r.returncode != 0:
            log(f"git: could not fetch {address} ({r.stderr.decode('utf-8', 'replace').strip()[:200]}); what was fetched before is read")
    return d, ref


def read(model, cache: Path | None, offline: bool, log) -> tuple[dict[tuple[str, str], dict], dict[str, str]]:
    """For every place of a present object: (library, path) -> {commit, signature}; and library ->
    the head of its branch that was read."""
    places: dict[tuple[str, str], dict] = {}
    heads: dict[str, str] = {}
    want: dict[str, set[str]] = {}
    for n, o in model.index.objects.items():
        if o.get("present"):
            for loc in o.get("locations") or []:
                want.setdefault(loc["library"], set()).add(loc["path"])
    for lib in model.index.libraries:
        key = lib["key"]
        if key not in want:
            continue
        branch = lib.get("branch") or "main"
        repo, ref = None, None
        local = model.local_dir(key)
        try:
            if local and (local / ".git").exists():
                repo = local
                r = _git(repo, ["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"])
                ref = f"refs/heads/{branch}" if r.returncode == 0 else "HEAD"
            elif cache is not None and lib.get("address"):
                got = bare_clone(cache, lib["address"], branch, offline, log)
                if got:
                    repo, ref = got
            if repo is None:
                continue
            head = _git(repo, ["rev-parse", "--verify", "--quiet", ref])
            if head.returncode != 0:
                continue
            first = first_commits(repo, ref)
            sigs = signatures(repo, {first[p] for p in want[key] if p in first})
        except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError) as e:
            # a git older than 2.31 knows no --diff-merges: the commits of this library are not read,
            # and the pages say so (no head, as for a library git does not read)
            log(f"git: could not read the commits of {key} ({e})")
            continue
        heads[key] = head.stdout.decode("ascii", "replace").strip()
        for p in want[key]:
            if p in first:
                places[(key, p)] = {"commit": first[p], "signature": sigs.get(first[p])}
    return places, heads
