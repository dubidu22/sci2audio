# The sci2audio Handbook

A one-page, clickable guide to the project: an overview, ten chapters and a glossary. It was written against `main` at commit `717a0d8` (2 Dec 2026) and is not updated by itself, with one exception: `tests/unit/test_handbook.py` holds its lists of built-in text steps, categories, API and page routes and capture kinds, and the counts of them, to the code, so a PR that changes one of them updates the handbook too (#2444).

Open `preview.html` in a browser to read it. It loads its two typefaces from Google Fonts; offline it falls back to system fonts.

## Files

| File | What it is |
|---|---|
| `top.html` | Styles, the rail, and the overview chapter |
| `sections/<chapter>.html` | One chapter each, written against `KIT.md` |
| `bottom.html` | The glossary shell and the page's script |
| `KIT.md` | The rules and components a chapter may use |
| `screens/` | Screenshots of the design prototype of 20 Nov 2026, from `docs/design/prototype/screens/`, 1100 px wide |
| `briefs/` | The fact-checked notes on each subsystem the chapters were written from (`.read.md`, and `.verify.md` with the corrections) |
| `build.py` | Joins the parts and checks them |
| `index.html`, `preview.html` | Built by `build.py`: the published page, and the same with a document wrapper |

## Changing it

Edit a part, then run:

```bash
python3 docs/handbook/build.py
```

It stops with an error code when a chapter has unbalanced tags, an inline style or script, an image outside `screens/`, or a link to an anchor that does not exist.
