# linkrot

Check a built static site or Markdown folder for broken links and #anchors offline first, then check external links with a cache and per-host limits.

Docs sites and blogs break quietly: a page gets renamed, a heading changes and its #anchor stops working, or an external page disappears. Most link checkers need the network for everything or check one Markdown file at a time.

## Usage

```
uv run linkrot check samples/site
```

```
index.html:12  broken link  missing.html
index.html:13  broken anchor  guide.html#instal
2 problems (1 broken link, 1 broken anchor)
```

Each problem is one `path:line  kind  target` line, with the path relative to the scanned directory. The last line summarizes the counts, or says `no problems`. A second summary goes to stderr (`3 files scanned, 1 external link not checked, 1 ignored`).

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | No problems, or problems found with `--exit-zero` |
| 1 | At least one broken link or anchor |
| 2 | Bad command line, a path that is not a directory, or a file or directory that cannot be read |

`--exit-zero` still prints every problem; it only changes the exit status to 0 when problems are found. Errors with exit code 2 are not affected by it.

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
| `--external` | off | Check `http(s)` links after the internal pass |
| `--timeout` | 10 | Seconds to wait for each request |
| `--per-host` | 2 | Requests allowed at once to one host |
| `--workers` | 8 | Size of the thread pool |
| `--retries` | 10 | Retries for the whole run, not per URL |

- Each URL is requested with `HEAD`, then with `GET` if the server answers 405 or 501. Up to 5 redirects are followed; a longer chain is reported as `more than 5 redirects`.
- A request is retried after a short, growing pause on a timeout, a connection error, 429 or a 5xx status. Every retry takes one from the shared `--retries` budget. Once it is used up, failures are reported without retrying. Other 4xx statuses and malformed URLs are never retried.
- The `#fragment` is not sent to the server and is not checked, so links that differ only by fragment are one request.
- Failures are reported as `external <status>` (for example `external 404`) or with the error text (`external timed out`).

### Limits

- External results are not cached yet.
- Markdown headings are found by line patterns, not a full CommonMark parser. Headings written as raw HTML (`<h2>`) are not anchors unless they carry an `id`, and indented code blocks are not recognised.
- Links to non-HTML files (images, CSS, PDFs) are checked for existence only; a `#fragment` on them is not checked.
- A link that escapes the scanned directory, or a path the filesystem rejects, is reported as a broken link.
