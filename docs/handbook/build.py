"""Build the handbook page from its parts.

Joins `top.html`, every chapter in `sections/` and `bottom.html` into
`index.html` (the page as it is published) and `preview.html` (the same page
with a document wrapper, to open in a browser). Checks each chapter on the
way: balanced tags, no inline styles or scripts, images only from `screens/`,
links only to anchors that exist.

Run: python3 docs/handbook/build.py
"""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent

CHAPTERS = [
    ("product", "Product and journey", "What it is for, from PDF to audiobook"),
    ("architecture", "Architecture", "Layers, core and the job runner"),
    ("extraction", "Extraction", "Reading the file"),
    ("layout", "Layout", "Finding the structure"),
    ("text-steps", "Text steps", "The faithful edit machine"),
    ("reading-rules", "Reading rules", "How things are spoken"),
    ("voices", "Voices and output", "Speech, chapters and files"),
    ("interface", "The interface", "Local pages and the window"),
    ("tests", "Tests", "What proves it works"),
    ("delivery", "Delivery", "From issue to main"),
]

VOID_TAGS = {
    "br",
    "img",
    "hr",
    "input",
    "meta",
    "link",
    "path",
    "rect",
    "circle",
    "line",
    "ellipse",
    "polygon",
    "polyline",
    "use",
    "col",
    "source",
    "wbr",
}

PREVIEW_HEAD = (
    '<!doctype html><html><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
    "<style>body{margin:0;font:14px system-ui}img{max-width:100%}"
    "[hidden]{display:none!important}</style></head><body>"
)


class ChapterCheck(HTMLParser):
    """Collects what a chapter fragment must not contain."""

    def __init__(self) -> None:
        super().__init__()
        self.open_tags: list[str] = []
        self.problems: list[str] = []
        self.ids: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        given = {name: value or "" for name, value in attrs}
        line = self.getpos()[0]
        if "id" in given:
            self.ids.append(given["id"])
        if "style" in given or tag in ("script", "style", "iframe"):
            self.problems.append(f"line {line}: <{tag}> carries its own style or script")
        if any(name.startswith("on") for name in given):
            self.problems.append(f"line {line}: <{tag}> has an event attribute")
        if tag == "img" and not given.get("src", "").startswith("screens/"):
            self.problems.append(f"line {line}: image outside screens/: {given.get('src')}")
        if tag == "a" and not given.get("href", "").startswith("#"):
            self.problems.append(f"line {line}: link leaves the page: {given.get('href')}")
        if tag not in VOID_TAGS:
            self.open_tags.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID_TAGS:
            return
        if not self.open_tags or self.open_tags[-1] != tag:
            self.problems.append(f"line {self.getpos()[0]}: </{tag}> closes nothing open")
        else:
            self.open_tags.pop()


def build() -> int:
    top = (HERE / "top.html").read_text(encoding="utf-8")
    bottom = (HERE / "bottom.html").read_text(encoding="utf-8")
    parts = [top]
    ids = {cid for cid, _, _ in CHAPTERS} | {"start", "glossary"}
    ids |= set(re.findall(r'id="(start-[a-z-]+)"', top))
    links: list[tuple[str, str]] = []
    failed = False

    for cid, title, sub in CHAPTERS:
        path = HERE / "sections" / f"{cid}.html"
        if not path.exists():
            print(f"{cid}: missing")
            failed = True
            continue
        text = path.read_text(encoding="utf-8")
        check = ChapterCheck()
        check.feed(text)
        problems = list(check.problems)
        problems += [f"<{tag}> never closed" for tag in check.open_tags]
        problems += [
            f'id "{i}" lacks the prefix "{cid}-"' for i in check.ids if not i.startswith(f"{cid}-")
        ]
        words = len(re.sub(r"<[^>]+>", " ", text).split())
        print(f"{cid:14} {len(text):7} characters {words:6} words {len(problems)} problems")
        for problem in problems:
            print(f"  {problem}")
        failed = failed or bool(problems)
        ids |= set(check.ids)
        links += [(cid, target) for target in re.findall(r'href="#([^"]*)"', text)]
        parts.append(
            f'\n<article class="chapter" id="{cid}" data-title="{title}" '
            f'data-sub="{sub}" hidden>\n{text}\n</article>\n'
        )

    parts.append(bottom)
    for cid, target in links:
        if target not in ids:
            print(f"{cid}: link to #{target} leads nowhere")
            failed = True

    page = "".join(parts)
    (HERE / "index.html").write_text(page, encoding="utf-8")
    (HERE / "preview.html").write_text(f"{PREVIEW_HEAD}{page}</body></html>\n", encoding="utf-8")
    print(f"index.html {len(page)} characters")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(build())
