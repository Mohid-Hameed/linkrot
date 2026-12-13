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
- `mailto:`, `tel:`, `javascript:` and `data:` links are skipped. `http(s)` links are counted but not checked.

### Markdown

```
uv run linkrot check samples/docs
```

```
README.md:3  missing heading  setup.md#instalation
1 problem (1 missing heading)
```

A link to a heading that does not exist in a `.md` target is reported as `missing heading` instead of `broken anchor`.

### Limits

- External link checking is not implemented yet.
- Markdown headings are found by line patterns, not a full CommonMark parser. Headings written as raw HTML (`<h2>`) are not anchors unless they carry an `id`, and indented code blocks are not recognised.
- Links to non-HTML files (images, CSS, PDFs) are checked for existence only; a `#fragment` on them is not checked.
- A link that escapes the scanned directory, or a path the filesystem rejects, is reported as a broken link.
