"""Evidence of authorship and time (TOA decision B35; docs/toa-authorship.md in toa-dev).

TOA does not judge who may sign a work, and nothing here is a verdict. Beside each object the
build gives three kinds of evidence:

- **When this site first saw it** (data/seen.json): the time the index of this site first saw the
  object, and each library it is in (`first_seen` of the index, TOA 8.3), and the library it was
  seen in first; and when each note beside it was first seen. The index keeps its times from run
  to run in its own directory, and this record keeps them beyond: it is kept from build to build
  and only ever added to, also when the index is built again from nothing. It is the record of
  whoever runs this site, not a proof by a third party.
- **Who signed the commit that put it into each library** (data/signatures.json): which commit
  first put the object at its path, and whether that commit is signed and in which format, are
  read with git by the build (commits.py), not by the index (TOA 8.3, decision B50). For a library
  on github.com, the build asks GitHub whether the signature verified and for which account, once
  per commit (`github_signature_check`, with the token of the Actions job). A commit GitHub signed
  itself when merging on the web (`web-flow`) names GitHub, not a person: the pull request it
  merged and its author are kept beside it. A signature shows who put an object into a library,
  never who wrote it.
- **Same files, lineage not declared** (TOA 8.3) are not computed here: the index of toa gives
  them for each object (`same_files`, index-format.md), so that this site and `toa check` show
  the same. The view takes them as they are (views.Model.same).
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from .config import split_address
from .fields import INDEX

SEEN_FORMAT = "gaze-seen/2"
SIG_FORMAT = "gaze-signatures/1"
GITHUB_API = "https://api.github.com/"
SIG_MAX = 400             # commits asked of GitHub per build; the rest wait for the next one


# ------------------------------------------------------------------ when this site first saw it

def _time(x, fallback: str) -> str:
    return x if isinstance(x, str) and x else fallback


def update_seen(model, prev: dict | None, built: str) -> dict:
    """The record of when this site first saw each object, each of its places and each note, from
    the previous record and this build.

    What is new to the record takes the time the index first saw it (`first_seen`), or for a note,
    which the index gives no time, the start of the index's run. A record started now marks every
    object already there `before`: it was there when the record began, not first seen that day."""
    ok = isinstance(prev, dict) and prev.get("format") == SEEN_FORMAT and isinstance(prev.get("objects"), dict)
    objs = {n: e for n, e in (prev["objects"].items() if ok else []) if isinstance(e, dict) and isinstance(e.get("seen"), str)}
    notes = {k: t for k, t in ((prev.get("notes") or {}).items() if ok and isinstance(prev.get("notes"), dict) else []) if isinstance(t, str)}
    since = prev.get("since") if ok and isinstance(prev.get("since"), str) else built
    run = _time(model.index.meta.get("built"), built)
    for n, o in sorted(model.index.objects.items()):
        if not o.get("present"):
            continue
        locs = model.sorted_locations(o)
        e = objs.get(n)
        if e is None:
            first = min(locs, key=lambda l: (_time(l.get(INDEX.FIRST_SEEN), built), model.order.get(l["library"], 1 << 30))) if locs else None
            e = {"seen": _time(o.get(INDEX.FIRST_SEEN), built), "library": first["library"] if first else None}
            if not ok:
                e["before"] = True
            objs[n] = e
        places = e["places"] if isinstance(e.get("places"), dict) else {}
        for loc in locs:
            places.setdefault(loc["library"], _time(loc.get(INDEX.FIRST_SEEN), built))
            for note in loc.get(INDEX.NOTES) or []:
                if isinstance(note, dict) and isinstance(note.get("file"), str):
                    notes.setdefault(f"{loc['library']}\u0000{loc['path']}\u0000{note['file']}", run)
        e["places"] = places
    return {"format": SEEN_FORMAT, "since": since, "objects": objs, "notes": notes}


# ------------------------------------------------------------------ who signed, as GitHub verified it

_SHA = re.compile(r"^[0-9a-f]{40}$")
_REPO = re.compile(r"^[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+$")


def github_repo(address: str | None) -> str | None:
    """`owner/name` of a library on github.com, or None."""
    hr = split_address(address)
    return hr[1] if hr and hr[0] == "github.com" and _REPO.match(hr[1]) else None


def signed_commits(model) -> dict[str, str]:
    """The signed commits that put a present object into a library on github.com, as the build read
    them with git (commits.py): commit -> owner/name."""
    out: dict[str, str] = {}
    for (key, _path), c in sorted(model.commits.items()):
        sha = c.get("commit") if isinstance(c, dict) else None
        if not c.get("signature") or not isinstance(sha, str) or not _SHA.match(sha) or sha in out:
            continue
        repo = github_repo((model.index.library(key) or {}).get("address"))
        if repo:
            out[sha] = repo
    return out


def _github_get(token: str):
    def get(path: str):
        req = urllib.request.Request(GITHUB_API + path, headers={
            "Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "gazettoa"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    return get


def _login(user) -> str | None:
    return user.get("login") if isinstance(user, dict) and isinstance(user.get("login"), str) else None


def check_signatures(commits: dict[str, str], prev: dict | None, built: str, log, *, token: str | None = None,
                     get=None) -> dict:
    """What GitHub says of each signed commit: {"format", "checked", "commits": {sha: entry}}.

    An entry: `repo`, `verified`, GitHub's `reason`, the `signer` (the account the key belongs to,
    when verified), and for a commit GitHub signed itself (`web_flow`) the `pulls` it merged, each
    with its number, author and address. A commit does not change, so an entry is kept for good;
    only commits not asked before are asked, at most SIG_MAX a build. A request that fails ends the
    asking for this build and keeps what was known."""
    ok = isinstance(prev, dict) and prev.get("format") == SIG_FORMAT and isinstance(prev.get("commits"), dict)
    known = {k: e for k, e in (prev["commits"].items() if ok else []) if _SHA.match(k) and isinstance(e, dict)}
    ask = [sha for sha in sorted(commits) if sha not in known]
    if not ask:
        return {"format": SIG_FORMAT, "checked": prev.get("checked") if ok else None, "commits": known}
    get = get or _github_get(token or "")
    asked = 0
    for sha in ask[:SIG_MAX]:
        repo = commits[sha]
        try:
            c = get(f"repos/{repo}/commits/{sha}")
            ver = ((c.get("commit") or {}).get("verification") or {}) if isinstance(c, dict) else {}
            verified = ver.get("verified") is True
            e = {"repo": repo, "verified": verified, "reason": str(ver.get("reason") or ""),
                 "signer": _login(c.get("committer")) if verified else None, "checked": built}
            if verified and e["signer"] == "web-flow":
                e["web_flow"] = True
                e["signer"] = None
                pulls = get(f"repos/{repo}/commits/{sha}/pulls")
                e["pulls"] = [{"number": p.get("number"), "author": _login(p.get("user")), "url": p.get("html_url")}
                              for p in (pulls if isinstance(pulls, list) else [])[:5] if isinstance(p, dict)]
        except urllib.error.HTTPError as err:
            if err.code in (404, 422):
                # GitHub does not have this commit in this repository (moved, private): asked again next time
                log(f"GitHub: commit {sha[:10]} not found in {repo} ({err.code})")
                continue
            log(f"GitHub: asking about signatures failed ({err}); {len(ask) - asked} commits not asked")
            break
        except (OSError, ValueError, AttributeError, urllib.error.URLError) as err:
            log(f"GitHub: asking about signatures failed ({err}); {len(ask) - asked} commits not asked")
            break
        known[sha] = e
        asked += 1
    if asked:
        log(f"GitHub: asked about {asked} signed commits, {len(known)} known in all"
            + (f"; {len(ask) - SIG_MAX} left for the next build" if len(ask) > SIG_MAX else ""))
    return {"format": SIG_FORMAT, "checked": built if asked else (prev.get("checked") if ok else None), "commits": known}
