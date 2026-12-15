# linkrot

Check a built static site or Markdown folder for broken links and #anchors offline first, then check external links with a cache and per-host limits.

Docs sites and blogs break quietly: a page gets renamed, a heading changes and its #anchor stops working, or an external page disappears. Most link checkers need the network for everything or check one Markdown file at a time.

## Install

Python 3.11 or newer. For development, run `uv sync` in a clone and prefix commands with `uv run`. To get the `linkrot` command on your path, run `uv tool install .` (or `pip install .`) from the clone.

## How it works

`linkrot check DIR` scans every `.html`, `.htm` and `.md` file under `DIR` and records each file's links and anchors. The resolve stage then checks internal links against the scanned files, with no network access, and reports missing files and anchors. Only with `--external` does a third stage request the `http(s)` links, using a thread pool with a per-host limit and a SQLite cache of recent results.

## Usage

```
uv run linkrot check samples/site
```

```
index.html:13  broken anchor  guide.html#instal
1 problem (1 broken anchor)
ignored: 1
```

Each problem is one `path:line  kind  target` line, with the path relative to the scanned directory. The next line summarizes the counts, or says `no problems`. An `ignored: N` line follows when `ignore` patterns skipped links; here `samples/site/pyproject.toml` ignores the link to `missing.html` (see [Configuration](#configuration)). A second summary goes to stderr (`3 files scanned, 1 external link not checked, 1 skipped`); its `skipped` count covers the skipped schemes (`mailto:`, `tel:`, `javascript:`, `data:`).

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | No problems, or problems found with `--exit-zero` |
| 1 | At least one broken link or anchor |
| 2 | Bad command line, a path that is not a directory, or a file or directory that cannot be read |

`--exit-zero` still prints every problem; it only changes the exit status to 0 when problems are found. Errors with exit code 2 are not affected by it.

### Reports

| Option | Default | Meaning |
| --- | --- | --- |
| `--format {text,json}` | `text` | Format of the report on stdout |
| `--html PATH` | off | Also write a single-file HTML report to `PATH` |

`--format json` prints one JSON object instead of the text report:

```
uv run linkrot check samples/site --format json --exit-zero
```

```json
{
  "scanned": 3,
  "broken": [
    {
      "file": "index.html",
      "line": 13,
      "kind": "broken anchor",
      "target": "guide.html#instal",
      "detail": "target page has no element with this id or name"
    }
  ],
  "summary": {
    "problems": 1,
    "by_kind": {
      "broken anchor": 1
    },
    "ignored": 1
  }
}
```

`kind` is `broken link`, `broken anchor`, `missing heading` or `external`. For external findings `detail` is the HTTP status or the error text (`404`, `timed out`); for the others it says what was not found. With `--format json` only the JSON goes to stdout. The run summary and the `report written` line go to stderr, so the output can be piped to `jq`. The exit codes below apply to both formats.

`--html PATH` writes one self-contained page: inline CSS, no scripts, fonts or other files. It has a summary bar, then an internal and an external section with the findings grouped by source file. It prints `report written: PATH`. A `PATH` that cannot be written exits with code 2.

### What is checked

- `a[href]`, `img[src]` and `link[href]` in `.html` and `.htm` files, with `id` and `name` attributes as anchors.
- Inline links, reference links (`[text][ref]` with `[ref]: url`), images and `<http://...>` autolinks in `.md` files. Links in fenced code blocks (including ones inside lists and blockquotes) and in inline code are skipped.
- Markdown anchors are the headings, slugged as GitHub does: lowercase, punctuation and emoji removed except `-` and `_`, spaces turned into `-`, and `-1`, `-2` added to repeated headings. `<a id="...">` and `<a name="...">` count too.
- `dir/` resolves to `dir/index.html`, `/x` resolves against the scanned directory, and query strings are ignored when looking up files.
- `mailto:`, `tel:`, `javascript:` and `data:` links are skipped. `http(s)` links are counted but not checked unless `--external` is given.

### Markdown

```
uv run linkrot check samples/docs
```

```
README.md:3  missing heading  setup.md#instalation
1 problem (1 missing heading)
```

A link to a heading that does not exist in a `.md` target is reported as `missing heading` instead of `broken anchor`.

### External links

External links are only requested with `--external`. They are checked after the internal pass, and their problems are listed under an `External` heading. `scripts/demo_external.py` starts a server on localhost, checks a page that links to a working and a missing URL, and stops the server:

```
uv run python scripts/demo_external.py
```

The output has this shape (the port differs on each run):

```
no problems

External
index.html:2  external 404  http://127.0.0.1:52817/gone
1 problem (1 external 404)
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--external` / `--no-external` | off | Check `http(s)` links after the internal pass |
| `--timeout` | 10 | Seconds to wait for each request |
| `--per-host` | 2 | Requests allowed at once to one host |
| `--workers` | 8 | Size of the thread pool |
| `--retries` | 10 | Retries for the whole run, not per URL |

- Each URL is requested with `HEAD`, then with `GET` if the server answers 405 or 501. Up to 5 redirects are followed; a longer chain is reported as `more than 5 redirects`.
- A request is retried after a short, growing pause on a timeout, a connection error, 429 or a 5xx status. Every retry takes one from the shared `--retries` budget. Once it is used up, failures are reported without retrying. Other 4xx statuses and malformed URLs are never retried.
- The `#fragment` is not sent to the server and is not checked, so links that differ only by fragment are one request.
- Failures are reported as `external <status>` (for example `external 404`) or with the error text (`external timed out`).

### Caching

With `--external`, results are kept in a SQLite file so repeat runs skip URLs that were checked recently. The file is `.linkrot-cache.sqlite` in the current directory unless `--cache PATH` says otherwise; `--no-cache` neither reads nor writes it. Nothing is created without `--external`.

| Option | Default | Meaning |
| --- | --- | --- |
| `--cache PATH` | `.linkrot-cache.sqlite` | SQLite file for external results |
| `--no-cache` | off | Do not read or write the cache |
| `--cache-ttl` | 24h | How long a successful result is reused (`90`, `90s`, `30m`, `24h`, `7d`) |

Only successful results are reused. A failed check is stored but always requested again, so a link that has been fixed clears on the next run. Results are saved while the run progresses, so an interrupted run keeps the URLs it had finished. The stderr summary shows how many URLs came from the cache:

```
uv run python scripts/demo_cache.py
```

The demo checks three URLs twice against a localhost server. The second run reuses the two working URLs and requests the missing one again (the port differs on each run):

```
--- run 1 ---
no problems

External
index.html:3  external 404  http://127.0.0.1:52817/gone
1 problem (1 external 404)
1 file scanned, 3 external URLs (cached: 0, checked: 3), 0 skipped
--- run 2 ---
no problems

External
index.html:3  external 404  http://127.0.0.1:52817/gone
1 problem (1 external 404)
1 file scanned, 3 external URLs (cached: 2, checked: 1), 0 skipped
```

### Configuration

Settings can live in the repository. linkrot looks for a `pyproject.toml` with a `[tool.linkrot]` table, starting in the scanned directory and walking up through its parents; the first file that has the table is used. The search stops at the first directory that contains `.git` or `.hg`, so a config above the checkout (a home directory, a monorepo parent) is never picked up. `samples/site/pyproject.toml` is an example:

```toml
[tool.linkrot]
ignore = ["missing\\.html"]
```

| Key | Type | Meaning |
| --- | --- | --- |
| `ignore` | list of regexes | Links whose raw `href` matches (`re.search`) are skipped, internal and external |
| `exclude` | list of globs | Files not to scan, matched against the path relative to the scanned directory; `*` also crosses directories, so `drafts/*` skips a tree |
| `external` | boolean | Same as `--external`; `--no-external` turns it off for one run |
| `per_host` | integer | Same as `--per-host` |
| `retries` | integer | Same as `--retries` |
| `timeout` | number | Same as `--timeout`, in seconds |
| `cache_ttl` | number | Same as `--cache-ttl`, in seconds |

`--workers` is command-line only and has no config key.

A flag given on the command line overrides the same key in the file. `--ignore REGEX` can be repeated, and its patterns are added to the `ignore` list from the file instead of replacing it:

```
uv run linkrot check samples/site --ignore 'guide\.html#instal'
```

A key that linkrot does not know is reported on stderr as a warning and otherwise skipped. A value of the wrong type, or an `ignore` entry that is not a valid regex, is an error and exits with code 2. Links skipped by `ignore` are counted as `ignored: N` in the text and JSON summaries and are never requested, even with `--external`.

### Python version

linkrot needs Python 3.11 or newer because it reads `pyproject.toml` with the standard library's `tomllib`, which first shipped in 3.11. Supporting 3.10 would mean adding the `tomli` package as a dependency; the project keeps the standard-library-only runtime instead.

### Limits

- Markdown headings are found by line patterns, not a full CommonMark parser. Headings written as raw HTML (`<h2>`) are not anchors unless they carry an `id`, and indented code blocks are not recognised.
- Links to non-HTML files (images, CSS, PDFs) are checked for existence only; a `#fragment` on them is not checked.
- A link that escapes the scanned directory, or a path the filesystem rejects, is reported as a broken link.

## License

MIT; see `LICENSE`.
