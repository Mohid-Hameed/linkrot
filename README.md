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
- `dir/` resolves to `dir/index.html`, `/x` resolves against the scanned directory, and query strings are ignored when looking up files.
- `mailto:`, `tel:`, `javascript:` and `data:` links are skipped. `http(s)` links are counted but not checked.

### Limits

- Only HTML is checked for now. Markdown folders and external link checking are not implemented yet.
- Links to non-HTML files (images, CSS, PDFs) are checked for existence only; a `#fragment` on them is not checked.
- A link that escapes the scanned directory, or a path the filesystem rejects, is reported as a broken link.
