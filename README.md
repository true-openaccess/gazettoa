# Gazettoa

**The Gazetteer of TOA libraries.**

> **Preview.** Gazettoa has no released version yet: no version number, no tag, no release. Its
> pages, addresses and data may still change.

*Gazettoa (gazette + toa) is a read-only, static browser for TOA libraries.* Its short name is
`gaze`: the builder is the Python package `gaze`, its settings are `gaze.yaml`, and the files of this
repository use that name.

TOA (True-OpenAccess) is a format for libraries of circuit designs: every object is named by the
hash of its files, refers to others by name, and stays in the library where its authors published
it. Gazettoa reads a list of such libraries and builds a static site from them, for the eight types
of TOA 0.2: interfaces with their circuits, testbenches, test plans, adapters, evidence records and
documents, and frozen libraries; where each object is published, and which libraries mark it
latest; its lineage and generation; what each object depends on and refers to; reproduction
groups, multi-party verification and results that disagree, as TOA 16.4 compares records; the
requirements test plans set, held against the records run from them; and, for each interface, one
table of its circuits with what their records measured, and a scatter plot.

It stores no object. Only the reference tool `toa` reads the objects of libraries: `toa index`
fetches them, checks every object from its files and writes an index; the builder of Gazettoa turns
that index into the site's data. The index reads no commits; the builder reads with git which commit
first put each object into a library and whether it is signed. The pages fetch files from each
library, and check each file against the SHA-256 the index recorded. Netlists are drawn by the RNL
viewer, embedded; the symbol of each interface is drawn at build time by `rnl`.

For readers who follow it there are Atom feeds; for agents, `llms.txt`, a page `#/agent`, and the
instance as a TOA source list (`registry/instance.source.jsonl`) that `toa` can include.

It takes no submissions. What it keeps of its own is when it first saw each object. When a
library removes an object, the site drops it at the next build and notes that it left; a removal
record the library wrote is shown as the library wrote it.

## Screenshots

The home page of this instance, and the symbols of its interfaces:

![The home page](docs/screenshots/home.png)

![The symbols of the interfaces](docs/screenshots/symbols.png)

An interface of the demo library (`scripts/demo/`): its symbol and pins, and one table of its
circuits with what their evidence records measured, each value beside what a test plan requires:

![An interface and its implementations](docs/screenshots/interface.png)

A circuit, its schematic drawn by the RNL viewer from the netlist:

![A circuit and its schematic](docs/screenshots/circuit.png)

## What is here

| Path | What |
|---|---|
| `instance/` | The instance this repository publishes: `workspace.source.jsonl`, the libraries it includes (a TOA workspace list), and `gaze.yaml`, its settings |
| `builder/gaze/` | The builder, Python 3.10 or later, standard library only |
| `web/` | The page shell: `index.html` and plain ES modules, no build step; `fonts/`, the fonts the site ships, with their licences |
| `i18n/` | The languages of the interface; catalogs keyed by the English text |
| `tests/` | Tests of the builder, of the text given to the RNL viewer and of the page of a Monte Carlo simulation; `tests/data/` holds an index `toa` wrote for its small examples and the demo library |
| `scripts/` | `examples.py`, a preview from toa's examples and a demo library; `serve.py`, the server for a preview; `scan.py`, whether a run has anything to build, and the scan time; `i18n_keys.py`, the state of each catalog; `fonts.py`, how `web/fonts/` was made; `install-tool.sh`, how the workflows install `rnl`; `demo/`, the drafts of the demo library |
| `.github/workflows/` | `gaze-ci.yml`, the tests; `gaze-pages.yml`, the site of this instance on GitHub Pages |

## Build a site

You need `toa` (the reference tool of TOA, from <https://github.com/true-openaccess/toa>, with
its index format 4, TOA 0.2), git, and Python 3.10 or later; `rnl` (the RNL command, 0.6 or later)
to draw the symbols of interfaces, else each is drawn as a box with its pins.

```sh
toa index --no-workspace -w instance/workspace.source.jsonl -o .work/index
cd builder
python -m gaze build --instance ../instance --index ../.work/index --out ../_site --git-cache ../.work/git
python -m http.server 47950 --directory ../_site
```

- `toa index` connects to the hosts written in the workspace list and to no other, and asks
  nothing when it runs without a terminal. Exit code 1 with a library not read (`--json`: its
  `library` line says `"ok": false`) still writes the index, and the site shows that library as
  an earlier build read it.
- Keep `.work/index`, `.work/git` and `_site` between builds: `toa index` then reads only the
  objects new to a library and keeps the time it first saw each; git fetches only new commits; the
  builder reuses the files it copied and the symbols it drew before.
- `--git-cache DIR` keeps a bare clone of each library, without the contents of its files, from
  which the builder reads which commit first put each object into a library and whether that
  commit is signed (the index reads no commits, TOA 8.3). Without it, and for a library on this
  machine without git, the pages say nothing of signatures.
- Files are fetched by the page from github.com, gitlab.com and codeberg.org, at the head of the
  branch the builder read with git, else at the branch, from any library that holds the object
  (the reader chooses). Libraries elsewhere, on this machine only, or set to `raw: copy` in
  `gaze.yaml` have their files copied into the site with `toa fetch` (`--toa` names the
  executable). `--copy-raw` copies every object, for a private instance or a preview without
  network.
- `--local-files DIR` (repeatable) is for a preview on this machine: the page reads the files of
  library `<key>` from `DIR/<key>/` in place, through `scripts/serve.py`; nothing is copied.
- `--rnl` names the `rnl` executable (default: on PATH). A symbol drawn once is reused.
- `--site-url` is the published address; feeds are written only when it is known.

A preview from the small examples of toa and a drawing demo, with the source of toa checked out
beside this repository (as `../toa`; `--toa-src` names another place):

```sh
python scripts/examples.py      # the demo library, the index of it and of toa's examples, and _site/
python scripts/serve.py --local-files ../toa/examples --local-files .work/examples/demo
```

The examples of toa have no symbols, no RNL drawings, no Monte Carlo records and no adapter;
`scripts/demo/` holds the drafts of a small library that has them (interfaces with `symbol.rnl`,
circuits with drawings, two generations of one of them, a test plan with its requirements,
evidence records run from it that agree and disagree, two Monte Carlo records of one sampling
plan, an adapter between two interfaces, and a frozen library), which `examples.py` seals and
tidies with `toa` into a git repository of its own, on two days. `--test-data` writes the index to
`tests/data/`.

Tests: `python -m unittest discover -s tests` (from the root of this repository); with `node` on
PATH it also runs `tests/viewer_text.test.mjs` and `tests/mc.test.mjs`, with `rnl` on PATH it
draws a symbol, and with `git` it reads commits of a repository it makes. None needs `toa`.

## Run your own instance

Anyone can run an instance for their own libraries, public or private. Nothing in the code names
the official instance: the title, the address and the libraries come from `instance/`, and the
rest from the environment of GitHub Actions.

1. Fork this repository.
2. Replace `instance/workspace.source.jsonl` with your libraries, one include line each:

   ```json
   {"toa": "source/2"}
   {"include": "library.source.jsonl", "group": "mylib", "branch": "main", "sources": [{"git": "https://github.com/me/mylib"}]}
   ```

   `group` is the library's short name on the site; `branch` is the branch the library publishes
   on (default `main`). The include lines inside each library's own list are not followed: the
   instance includes exactly what this file lists.
3. Edit `instance/gaze.yaml`: at least `title`. Leave `site_url` out on GitHub Pages; it is taken
   from the repository (`https://<owner>.github.io/<repository>/`).
4. Turn on GitHub Pages with "GitHub Actions" as the source (Settings › Pages › Source). See
   [Publish with GitHub Pages](#publish-with-github-pages).

`gaze.yaml` is read without a YAML library, so it keeps to a small part of YAML: mappings nested by
spaces, `key: value`, one-line `{a: b}` mappings and `#` comments. Its keys:

| Key | Meaning |
|---|---|
| `schema` | `gaze/instance/1` |
| `title`, `description` | Shown on the home page and in the title bar (the default title is Gazettoa) |
| `site_url` | The published address, for feeds and `llms.txt`; default from GitHub Actions |
| `viewer_url` | The RNL viewer embedded for schematics; the page sends it the netlist as text |
| `toa_site` | The site of TOA, linked from the home page as "About TOA"; left out, the home page has no such link |
| `cloudflare_web_analytics` | The token of the site in Cloudflare Web Analytics: the page carries Cloudflare's tag before `</body>`, and its Content-Security-Policy lets `static.cloudflareinsights.com` and `cloudflareinsights.com` through. Every page of the site is one file, `index.html`, so this counts them all, and the footer of every view says that the site counts visits with Cloudflare Web Analytics and sets no cookies. Left out, no tag and no such line; a fork leaves it out or writes its own |
| `hosts.<host>.raw`, `.web` | How a file and a folder of a library on another host are addressed: `{repo}`, `{commit}`, `{path}` |
| `libraries.<key>.raw` | `url` (the page fetches files from the host, the default) or `copy` (the build copies them) |

## Publish with GitHub Pages

`gaze-pages.yml` runs twice an hour, by hand, and when the instance or the site's code changes,
and publishes the site with GitHub Pages. It needs no secret, names no organisation, and
the site's address comes from GitHub Pages, so a fork runs it unchanged.

- **toa** has no release yet, so the workflow builds it from its source: the repository in
  `TOA_REPO` at the commit in `TOA_COMMIT` (a full commit id), with the Rust version in
  `TOA_RUST` (`cargo build --release --locked -p toa-cli`). The executable is kept in the Actions
  cache under that commit and Rust version, so it is built once. Until `TOA_COMMIT` is set, the
  build stops at that step.
- **rnl** is installed from a release of the RNL core, pinned by its SHA-256 (`RNL_URL`,
  `RNL_SHA256`).
- **A run with nothing new builds nothing, but still says it looked.** `scripts/scan.py check`
  reads the head of the branch of every library in the workspace list (`git ls-remote`, which
  fetches nothing) and makes one stamp of them, this repository's commit and the tools. When it is
  the stamp of the last site, no library is read and no page is built: the last site, from the
  cache, is published again with a new scan time, and no cache entry is added. Otherwise the site
  is built in full: when anything moved (a push always moves this repository's commit), when a
  head could not be read or the last build could not fetch some library, so that the problem
  shows, and on a run by hand.
- **Two times on every page:** "last scanned", the latest run that checked the libraries, and
  "content last changed", the last full build that found a change; in UTC, in the footer, above
  the list of libraries and on the About page. They are in `data/scan.json`, the only file a run
  that builds nothing changes, and the page asks for it fresh. GitHub Pages lets a copy live 10
  minutes, so a time can be that late.
- Each run keeps the index, the site and the bare clones git reads commits from in the Actions
  cache, so only what changed is read again. When the cache is gone, the records the site keeps
  from build to build (when it first saw each object, objects that left a library, what GitHub
  said of signed commits) are taken back from the published site; the index, built anew, would
  see everything for the first time.
- The workflow runs the commands of the `toa` of TOA 0.2 (`toa index -w … -o …`): `TOA_COMMIT`
  must name a commit of `toa` that has them.

## What the build writes

| Path | What |
|---|---|
| `index.html`, `assets/`, `i18n/` | The page shell |
| `data/` | `site.json`, `scan.json` (the two times), `search.json`, `changes.json`, one file per object (`obj/`), interface (`ifc/`) and library (`lib/`) |
| `sym/<hh>/<name>.svg` | The symbol of each interface: from its `symbol.rnl`, drawn by `rnl`, or a box from its pins |
| `feeds/` | Atom: `all.xml`, `ifcs.xml`, `ifc/<name>.xml`, `lib/<key>.xml` (only with a site address) |
| `llms.txt` | For agents: what the site is, where its data is, how to fetch objects with `toa` |
| `registry/` | `instance.source.jsonl`, every object with its git sources (a TOA source list); `workspace.source.jsonl`, the list the site was built from |
| `raw/<name>/` | Copies of objects' files, only for libraries read by copy |

## Status

A preview. The site is built from the index of `toa` (format 4, TOA 0.2) and shows libraries,
interfaces with their symbols and a table of their circuits, objects of the eight types (`ifc`,
`ckt`, `tbn`, `tpl`, `evd`, `adp`, `doc`, `lib`), their manifests and type files, their
dependencies and references, latest marks, files checked against the index, schematics, lineage,
reproduction groups, removals, search, feeds, `llms.txt`, English and Chinese. Of a testbench it
shows the block measured (`socket`), its probes, parameters and options with their defaults, and
the format of its results; of a test plan, every test its configs combine into, with the records
run from each held against its requirements; the requirements on a circuit beside the values
measured and on the scatter plot; of an adapter, how the pins of two interfaces correspond, and
on each interface, the interfaces compatible with it. Of a Monte Carlo simulation (records of the
kind `mc`) it shows the statistics of each metric, draws the samples of `samples.csv` against the
requirements of its test, compares it sample by sample with the records of the same inputs, and
gives the differences of the statistics, with no conclusion, against those of other inputs (TOA
16.4). It shows the evidence of authorship and time: when this site first saw an object (the
index's `first_seen`, kept by this site), objects with the same files (as the index computes
them), the signature of the commit that first put it into each library (read with git), and
timestamp proofs (TOA 4.3, 6.3 and 8.3).
For a well-formed object name it does not hold, it links to the directory of that hash in Software
Heritage (TOA chapter 11), where it may be archived. Every page says that it is a preview.

## License

Code MIT (`LICENSE`). The theme tokens in `web/assets/tokens.css` are copied from the TOA project
site. The fonts in `web/fonts/` (IBM Plex Sans and Mono, Noto Sans SC) are under the SIL Open Font
License 1.1, each with its licence beside it. Objects shown by an instance are their authors', each
under its own license.
