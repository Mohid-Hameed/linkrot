# linkrot

Check a built static site or Markdown folder for broken links and #anchors offline first, then check external links with a cache and per-host limits.

## The problem

Docs sites and blogs break quietly. A page gets renamed, a heading changes and its `#anchor` stops working, or an external page disappears. Most link checkers either need the network for everything or check one Markdown file at a time.

Maintainers who build locally want one command that checks the built HTML (or the Markdown source) for broken internal links and anchors with no network, reports those first, and only then checks external URLs. That external step should be cached and rate-limited per host, so repeat runs are fast and one domain does not get flooded.

## How it works

linkrot is a pure-Python CLI. At runtime it uses only the standard library: `html.parser`, `urllib.request`, `sqlite3`, `concurrent.futures` and `argparse`. It runs as a pipeline:

1. **Scanner.** Walks the target directory and turns each `.html`, `.htm` and `.md` file into a `Document`: its path, its links (href and line number) and the anchors it defines.
2. **Extractors.**
   - The HTML extractor is an `HTMLParser` subclass. It collects `a[href]`, `img[src]` and `link[href]`, and takes anchors from `id` and `name`.
   - The Markdown extractor uses regexes for inline links, reference links and autolinks. It skips fenced code blocks. It builds anchors from headings with GitHub's slug rules, including `-1`/`-2` suffixes for duplicate headings.
3. **Resolver.** Sorts each link into one of four kinds: internal file, internal anchor, external (`http`/`https`), or ignored (`mailto:`, `tel:`, `javascript:`, or a match for a user ignore pattern). Internal links are resolved relative to the source file. `dir/` maps to `dir/index.html`, and `.md` links map to `.md` files. The resolver checks that the target exists and that the anchor is in the target's anchor set. It makes no network calls.
4. **External checker.** Runs only with `--external`. It sends a `HEAD` request and falls back to `GET` on 405/501. It uses a thread pool with a per-host semaphore and a retry budget shared by the whole run, and it reads and writes a SQLite cache (`url`, `status`, `error`, `checked_at`).
5. **Reporters.** Turn the list of `Finding` objects into text, JSON, or one HTML file.

The exit code is 1 when any problem is found, and 0 with `--exit-zero`. Configuration comes from CLI flags merged over `[tool.linkrot]` in `pyproject.toml`.

```mermaid
flowchart LR
  CLI[cli.py args + config] --> SC[scanner: walk dir]
  SC --> HX[html extractor]
  SC --> MX[markdown extractor]
  HX --> DOCS[(Documents: links + anchors)]
  MX --> DOCS
  DOCS --> RES[resolver: internal files + anchors]
  RES --> F[Findings]
  DOCS -->|--external| EXT[external checker: per-host cap, retry budget]
  EXT <--> CACHE[(SQLite cache)]
  EXT --> F
  F --> TXT[text reporter]
  F --> JSON[json reporter]
  F --> HTML[html report file]
```

### Data flow

Files on disk become `Document` objects. The resolver turns internal links into `Finding` objects without touching the network. If `--external` is set, the external checker takes the external URLs from the same documents, looks each one up in the cache, requests the ones that are stale or missing, and adds its own findings. Reporters print the internal findings first and the external ones under an `External` heading.

### Trade-offs

- **Offline pass first.** Internal checks are complete on their own. External checks are opt-in and never change the internal results.
- **Shared retry budget.** One fixed budget (`--retries`, default 10) covers the whole run, so a flaky host cannot stall it. The cost is that once the budget is spent, later transient failures are reported without a retry.
- **Per-host cap.** No host gets more than `--per-host` requests in flight (default 2). The overall run is slower for sites with many links to one domain.
- **Only successes are reused.** A failed check is stored but always requested again, so a fixed link clears on the next run. Dead links are re-requested on every run.
- **Line patterns, not a CommonMark parser.** Markdown headings and links are found with regexes. Headings written as raw HTML (`<h2>`) are anchors only if they carry an `id`, and indented code blocks are not recognised.
- **Python 3.11 or newer.** Config is read with the standard library's `tomllib`. Supporting 3.10 would need the `tomli` package, and the project keeps the standard-library-only runtime instead.

## What's different

| | linkrot | lychee | linkchecker | markdown-link-check |
| --- | --- | --- | --- | --- |
| Language | Python, standard library only at runtime | Rust | Python | Node |
| Input | Built HTML or a Markdown folder, read from disk | Files and URLs | A running site, crawled over HTTP | One Markdown file at a time |
| Internal links and anchors | The main job. Checked offline against files on disk and reported separately from external results | Focused on URLs | Needs a server for the check | Weak anchor support |
| Anchor sources | `id`/`name` in HTML; GitHub-style heading slugs in Markdown, across files | Not compared here | Not compared here | Not compared here |
| External links | Opt-in with `--external`, per-host concurrency cap, run-wide retry budget | Yes | Yes | Yes |
| Cache | SQLite file with a TTL; the run summary shows how many URLs came from the cache | Has caching | Not compared here | Not compared here |
| Output | Text, JSON, and one self-contained HTML file (inline CSS, no scripts) | Not compared here | Not compared here | Not compared here |

"Not compared here" means this README makes no claim about that tool. See each project's own documentation.

## Quickstart

Requirements: Python 3.11 or newer, and [uv](https://docs.astral.sh/uv/). These steps are the same on macOS and Linux.

```
# 1. Install uv if you do not have it
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. From a clone of this repository, install the project
uv sync
```

Run commands with the `uv run` prefix. To put the `linkrot` command on your path instead, run `uv tool install .` (or `pip install .`) from the clone.

### Check a built HTML site

```
$ uv run linkrot check samples/site --exit-zero
3 files scanned, 1 external link not checked, 1 skipped
index.html:13  broken anchor  guide.html#instal
1 problem (1 broken anchor)
ignored: 1
```

Each problem is one `path:line  kind  target` line, with the path relative to the scanned directory. `ignored: 1` counts a link skipped by an ignore pattern in `samples/site/pyproject.toml`. The first line (the run summary) goes to stderr.

### Check a Markdown folder

```
$ uv run linkrot check samples/docs --exit-zero
2 files scanned, 0 external links not checked, 0 skipped
README.md:3  missing heading  setup.md#instalation
1 problem (1 missing heading)
```

A link to a heading that does not exist in a `.md` target is reported as `missing heading` instead of `broken anchor`.

### Write the HTML report

```
$ uv run linkrot check samples/site --exit-zero --html report.html
3 files scanned, 1 external link not checked, 1 skipped
index.html:13  broken anchor  guide.html#instal
1 problem (1 broken anchor)
ignored: 1
report written: report.html
```

The report is one file with inline CSS and no scripts, so it opens from disk. Use `--format json` to print JSON to stdout instead of text (for CI scripts).

### Check external links

External links are requested only with `--external`, after the internal pass. Their problems are listed under an `External` heading. `scripts/demo_external.py` starts a local server, checks a page that links to a working and a missing URL, and stops the server:

```
$ uv run python scripts/demo_external.py
1 file scanned, 2 external URLs (cached: 0, checked: 2), 0 skipped
no problems

External
index.html:2  external 404  http://127.0.0.1:59781/gone
1 problem (1 external 404)
```

The port differs on each run.

### Cache

Results are kept in `.linkrot-cache.sqlite` in the current directory unless you pass `--cache PATH`. `--no-cache` neither reads nor writes it. `--cache-ttl` accepts values such as `90`, `90s`, `30m`, `24h`, `7d` (default 24h). `scripts/demo_cache.py` checks three URLs twice. The second run reuses the two working URLs and requests the missing one again:

```
$ uv run python scripts/demo_cache.py
--- run 1 ---
1 file scanned, 3 external URLs (cached: 0, checked: 3), 0 skipped
no problems

External
index.html:3  external 404  http://127.0.0.1:59786/gone
1 problem (1 external 404)
--- run 2 ---
1 file scanned, 3 external URLs (cached: 2, checked: 1), 0 skipped
no problems

External
index.html:3  external 404  http://127.0.0.1:59786/gone
1 problem (1 external 404)
```

### Options

| Option | Default | Meaning |
| --- | --- | --- |
| `--external` / `--no-external` | off | Check `http(s)` links after the internal pass |
| `--timeout` | 10 | Seconds to wait for each request |
| `--per-host` | 2 | Requests allowed at once to one host |
| `--workers` | 8 | Size of the thread pool |
| `--retries` | 10 | Retries for the whole run, not per URL |
| `--cache PATH` | `.linkrot-cache.sqlite` | SQLite file for external results |
| `--no-cache` | off | Do not read or write the cache |
| `--cache-ttl` | 24h | How long a successful result is reused |
| `--format {text,json}` | `text` | Format of the report on stdout |
| `--html PATH` | off | Also write a single-file HTML report |
| `--ignore REGEX` | none | Skip links whose raw `href` matches; repeatable |
| `--exit-zero` | off | Exit 0 even when problems are found |

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | No problems, or problems found with `--exit-zero` |
| 1 | At least one broken link or anchor |
| 2 | Bad command line, a path that is not a directory, or a file or directory that cannot be read |

### Configuration

linkrot looks for a `pyproject.toml` with a `[tool.linkrot]` table, starting in the scanned directory and walking up. The search stops at the first directory that contains `.git` or `.hg`. Command-line flags override the file, except `--ignore`, which adds to the file's `ignore` list.

```toml
[tool.linkrot]
ignore = ["missing\\.html"]
```

Keys: `ignore`, `exclude`, `external`, `per_host`, `retries`, `timeout`, `cache_ttl`. `--workers` has no config key.

### Limits

- Links to non-HTML files (images, CSS, PDFs) are checked for existence only. A `#fragment` on them is not checked.
- For external URLs, the `#fragment` is not sent and not checked, so links that differ only by fragment are one request.
- A link that escapes the scanned directory, or a path the filesystem rejects, is reported as a broken link.

### Not yet implemented

None. All planned features are finished.

## Project structure and tests

```
src/linkrot/
  cli.py            argument parsing, config merge, exit codes
  config.py         [tool.linkrot] loading and validation
  scanner.py        walks the directory, builds Documents
  html_extract.py   HTML links and id/name anchors
  md_extract.py     Markdown links and GitHub-style heading slugs
  resolver.py       classifies links, resolves internal files and anchors
  external.py       HEAD/GET checks, per-host cap, retry budget
  cache.py          SQLite cache with TTL
  report_*.py       text, JSON and HTML reporters
samples/            example site and docs folder
scripts/            demo_external.py, demo_cache.py
tests/              pytest suite
```

Run the tests with:

```
uv run pytest
```

## About

This project was planned and built by an autonomous multi-agent pipeline (AutonomousLab) under the owner's account.
