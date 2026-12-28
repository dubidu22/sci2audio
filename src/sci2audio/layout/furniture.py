"""Page furniture: text on a page that belongs to the page, not to the reading (D-63, TP-01).

Running heads and footers, page numbers, line numbers, side stamps and a printed table of
contents are found line by line, before the reading order, so they never split or join the
text around them. Lines at the top or bottom edge count only if they stand apart from the
body (white between, or smaller letters), so a heading or the last line of a page stays
text. Furniture still becomes blocks (kind `furniture`), so nothing is lost; a text step
removes them from the listening script with a marked edit.

A running head set at body size needs strong evidence (#33, D-322 to D-327): the same text,
numbers too, and running heads at that height on most pages. So "Algorithm 1" and
"Algorithm 2", or a table header continued on the next page, stay text. A table header
repeated word for word with white below it on most pages of a short paper would still be
taken; a body-size head on fewer than `head_pages` pages is read aloud, and so is a head that
names a section printed on one page only. A rule under the line is no evidence: tables print
one under their header too.

A line set smaller than the body (a small-type table header, an algorithm's caption, or a
real head) is one when it repeats its shape (numbers aside) at its height on `repeat_pages`
pages and opens with no caption label ("Algorithm 1", "Table 3 (continued)"). At the foot
of the page that will do. At the top, where a continued table header or an algorithm's
caption stands, it needs more (#156): such lines apart from the body stand at that height
on most pages, as for body-size heads, whatever their text (an author on even pages, a title
on odd ones; the line itself may stand close to the text on a page or two); or, in a short
document, the line is apart from the body and repeats word for word, numbers too, on
`head_share` of the pages. So a small continued table header close to its rows stays text
however often it repeats.

The top band is the top `edge_band` of the paper. A document set in a small type area on
bigger paper (the LNI template on Letter paper starts 17 % down) prints nothing there; then
its first row of text, where such templates put their heads, is in the top band too (#235,
D-502 to D-504). Only that row: a lone number lower down stays text. The bottom band stays
the paper's, since the foot of a small type area holds footnotes (D-503).

A small journal page (#458) sets its heads a little past the band, draws a rule under them
and prints the page number in the head's line ("Journal of Tests ∙ 61"). So for body-size
heads a line's middle in the band will do, a rule just under the edge lines goes with them
(the white past it is what sets them apart), and a number at either end of the line that is
the page number plus the same offset on each page counts as the same text. On each page: on
every page that prints the line at that height with a number there, the words around it the
same (#1662). "Algorithm 131", "Algorithm 1", "Algorithm 2", "Algorithm 134" on four pages
follow the page in two pairs and stay text; a page without the line, or with other words
in its place, says nothing against a head. Its footnotes
reach down into the bottom band: lines under a footnote rule, set smaller and following it
without white, are never furniture. A page that prints no page number of its own takes the
one in its running head as its label (#535).

A table of contents prints its page numbers at the right edge, after dot leaders, or, as a
journal issue does, at the left edge with each entry's author and title in rows beside them
(#529). One that fills its page to the foot (footnotes aside) runs on at the top of the next
page, its rows contents too up to the first row that is no entry of the same kind (#1942);
left-edge entries there go on from the last page number, never below it (#2031).

A journal prints its identifiers and dates on the first page, wherever its design puts them:
an ISSN in a banner, the dates and the DOI under the authors (#1960). A line there made only
of such fields is a footer, by their shape: an ISSN, a DOI, a date after a label and a colon.
Only on the first page, and a DOI that ends a sentence stays text: a reference list prints
the same fields, and they are read there.

Such an identifier may stand in a block of the journal's own above the title, beside the
journal's name, its volume and its address (#2850): the lines set close to it there, no
larger than the body, are a footer with it. So are a few small lines on their own below all
other text of the first page when they name a Creative Commons licence.

A one-off line at the foot of a page, above the footer band, is a footer when it is the
page's lowest line, alone, with white of `apart` em between it and everything above it, as
the preprint style's "Preprint." (#1956): a paragraph's last line stands close under its
paragraph, and a display's fraction bar, inside it, is no white.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from statistics import median
from typing import NamedTuple

from sci2audio.core import Box, Content, FurnitureRole, Page, TextLine
from sci2audio.layout.captions import starts_with_label
from sci2audio.layout.geometry import body_size, boxed, line_size, rows, text_area
from sci2audio.layout.settings import LayoutSettings

PAGE_NUMBER = FurnitureRole.PAGE_NUMBER
RUNNING_HEAD = FurnitureRole.RUNNING_HEAD
FOOTER = FurnitureRole.FOOTER
SIDE_STAMP = FurnitureRole.SIDE_STAMP
LINE_NUMBER = FurnitureRole.LINE_NUMBER
CONTENTS = FurnitureRole.CONTENTS
SIDEBAR = FurnitureRole.SIDEBAR

_ROMAN = r"(?=[ivxlcdm])m{0,4}(?:cm|cd|d?c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})"
_PAGE_NUMBER = re.compile(
    r"^(?:page\s+)?[(\[\-\u2013\u2014]?\s*(?P<label>\d{1,4}|" + _ROMAN + r")\s*[)\]\-\u2013\u2014]?"
    r"(?:\s*(?:of|/)\s*\d{1,4})?$",
    re.IGNORECASE,
)
# The word "page" or a page count in a page-number line: what no footnote mark prints
_NAMES_PAGE = re.compile(r"^page\b|(?:of|/)\s*\d{1,4}$", re.IGNORECASE)
_CONTENTS_TITLE = {"contents", "tableofcontents", "inhalt", "inhaltsverzeichnis"}  # German: #456
_LEADER = re.compile(r"(?:\.\s?){4,}\s*\d{1,4}$|(?:…\s?){2,}\s*\d{1,4}$")
_MONTH = (
    r"(?:jan(?:uary|uar)?|feb(?:ruary|ruar)?|mar(?:ch)?|märz|apr(?:il)?|may|mai|jun[ei]?|jul[iy]?"
    r"|aug(?:ust)?|sep(?:t(?:ember)?)?|o[ck]t(?:ober)?|nov(?:ember)?|de[cz](?:ember)?)\.?"
)
_DATE = (
    r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}\.\s?\d{1,2}\.\s?\d{4}"
    rf"|\d{{1,2}}\.?\s+{_MONTH}\s+\d{{4}}|{_MONTH}\s+\d{{1,2}},?\s+\d{{4}})"
)
# An ISSN, a DOI not ending a sentence, or a labelled date ("Received: 2025-11-18")
_FIELD = (
    r"(?:(?:[ep]-?)?issn:?\s*\d{4}-\d{3}[\dx]"
    r"|(?:doi:?\s*|https?://(?:dx\.)?doi\.org/)10\.\d{4,9}/\S*[^\s.]"
    rf"|\w[\w ]{{0,30}}:\s*{_DATE})"
)
# A Creative Commons licence, named in words or by its short name
_LICENCE = re.compile(r"\bcreative\s+commons\b|\bCC[ -]BY\b", re.IGNORECASE)
_FIELDS = re.compile(rf"{_FIELD}(?:\s*[;,|·•]?\s*{_FIELD})*", re.IGNORECASE)


def page_label(text: str) -> str:
    """The page label a page-number line prints: "39" in "- 39 -" or "Page 39 of 40"."""
    found = _PAGE_NUMBER.match(text.strip())
    return found.group("label") if found else text.strip()


Heads = dict[tuple[str, str], list[tuple[int, float]]]  # (band, shape) -> (page, height)


@dataclass(frozen=True)
class Edges:
    """Where a document's top and bottom bands are: one answer for every furniture rule and
    for where layout puts the top furniture of a page (D-504)."""

    settings: LayoutSettings
    # Lines starting this high or higher are in the top band too: the first row of a small
    # type area (D-502). None while something is printed in the paper's top band.
    first_row: float | None = None

    def band(self, box: Box, page: Page, *, wide: bool = False) -> str:
        """The band a box on this page stands in: "top", "bottom" or "" (neither). The box
        stands wholly in the band; with `wide`, its middle will do (a body-size running head
        reaching just past the band, #458)."""
        height = page.height or 0.0
        top, bottom = (((box.y0 + box.y1) / 2,) * 2) if wide else (box.y1, box.y0)
        if top <= self.settings.edge_band * height or (
            self.first_row is not None and box.y0 <= self.first_row
        ):
            return "top"
        if bottom >= (1 - self.settings.edge_band) * height:
            return "bottom"
        return ""


def edges(content: Content, settings: LayoutSettings) -> Edges:
    """The document's bands. When nothing is printed in the paper's top `edge_band` on any
    page (no text line but a side stamp, no picture, no drawing), lines starting within
    `head_drift` of the document's highest line of text are in the top band too (D-502)."""
    size = body_size(content) or settings.body_size
    tops: list[float] = []
    for page in content.pages:
        if not (page.height and page.width):
            continue
        reach = settings.edge_band * page.height
        lines = [line for line in page.lines if line.box and not _is_stamp(line, page, settings)]
        graphics = [g.box for g in (*page.pictures, *page.drawings) if g.box]
        if any(box.y0 <= reach for box in (*(boxed(line) for line in lines), *graphics)):
            return Edges(settings)
        tops += [boxed(line).y0 for line in lines]
    if not tops:
        return Edges(settings)
    return Edges(settings, min(tops) + settings.head_drift * size)


def find_furniture(
    content: Content, settings: LayoutSettings, bands: Edges | None = None
) -> dict[str, FurnitureRole]:
    """The furniture kind of every line that is furniture, by line id."""
    bands = bands or edges(content, settings)
    size = body_size(content) or settings.body_size
    pages = [page for page in content.pages if page.height and page.width]
    repeats: dict[str, list[tuple[int, float]]] = defaultdict(list)  # exact text -> places
    for page in pages:
        for line in page.lines:
            if line.box:
                repeats[_exact(line.text)].append((page.number, line.box.y0))
    measured = [_Page(page, size, bands, repeats) for page in pages]
    shapes = _running_heads(pages, size, bands)
    heads = _body_heads(measured, len(pages)) | _small_heads(measured, shapes, len(pages))
    counted = _counted(pages, size, bands)
    found: dict[str, FurnitureRole] = {}
    running_on: _RunOn | None = None  # the page before ended inside a table of contents (#1942)
    for page in measured:
        furniture, running_on = page.furniture(heads, counted, running_on)
        found.update(furniture)
    if measured:
        first = measured[0]
        found.update(dict.fromkeys(_banner(first, measured[1:], found), FOOTER))
        if first.page.number == 1:
            found.update(dict.fromkeys(_journal_block(first, found), FOOTER))
            found.update(dict.fromkeys(_licence(first, found), FOOTER))
    return found


def _journal_block(first: _Page, found: dict[str, FurnitureRole]) -> list[str]:
    """The lines above the title set close to one of the journal's identifiers (#2850). The
    title is the page's largest line, larger than the body."""
    settings, size = first.settings, first.size
    lines = [line for line in first.lines if line.id not in first.stamps]
    largest = max(lines, key=line_size, default=None)
    if largest is None or line_size(largest) <= settings.head_size * size:
        return []
    above = [line for line in lines if boxed(line).y1 <= boxed(largest).y0]
    small = [line for line in above if line_size(line) <= settings.head_size * size]
    out: list[str] = []
    for group in _close_groups(small, settings.apart * size):
        if journal_fields(group):
            out += [line.id for line in group if line.id not in found]
    return out


def _licence(first: _Page, found: dict[str, FurnitureRole]) -> list[str]:
    """The page's lowest lines, when they are set smaller than the body, a few, close
    together and apart from what stands above them, and name a Creative Commons licence
    (#2850)."""
    settings = first.settings
    rest = [line for line in first.lines if line.id not in found]
    groups = _close_groups(rest, settings.licence_gap * first.size)
    if not groups or len(groups[-1]) > settings.licence_lines:
        return []
    lowest = groups[-1]
    small = all(line_size(line) < settings.small * first.size for line in lowest)
    named = _LICENCE.search(" ".join(line.text.strip() for line in lowest))
    return [line.id for line in lowest] if small and named else []


def _close_groups(lines: list[TextLine], gap: float) -> list[list[TextLine]]:
    """The lines from the top down, cut where more than `gap` of white lies between them."""
    groups: list[list[TextLine]] = []
    foot = 0.0
    for line in sorted(lines, key=lambda li: boxed(li).y0):
        box = boxed(line)
        if groups and box.y0 - foot <= gap:
            groups[-1].append(line)
            foot = max(foot, box.y1)
        else:
            groups.append([line])
            foot = box.y1
    return groups


def _banner(first: _Page, rest: list[_Page], found: dict[str, FurnitureRole]) -> list[str]:
    """Lines in the first page's top band that print a running head of the other pages,
    case and spacing aside, and are no larger than a head: a banner, as eLife's "FEATURE
    ARTICLE" over its head "Feature article" (#2098). A title printing the head's words is
    larger, and read."""
    heads = {
        _exact(line.text)
        for page in rest
        for line in page.lines
        if found.get(line.id) == RUNNING_HEAD
    }
    return [
        line.id
        for line in first.lines
        if line.id not in found
        and _exact(line.text) in heads
        and line_size(line) <= first.settings.head_size * first.size
        and first.bands.band(boxed(line), first.page) == "top"
    ]


def _counted(pages: list[Page], size: float, bands: Edges) -> set[str]:
    """Numbers at the outer end of a top or bottom row that go up with the page, as page
    numbers do: one on each of at least `repeat_pages` pages, at the same end of the same
    band, each the page's number plus the same offset (a page number set beside a footer).
    The number is the label of any page-number shape, so eLife's "1 of 7" beside its
    citation counts (#2099); a roman label does not go up as a count here.
    A number set smaller than the body text is a footnote mark, not a page number, unless
    the line names the page or the page count ("Page 3", "1 of 7"): no mark prints those,
    and eLife sets its "1 of 7" smaller than its body (#2099)."""
    settings = bands.settings
    seen: dict[tuple[str, int, int], list[str]] = defaultdict(list)
    for page in pages:
        edge = [li for li in page.lines if li.box and bands.band(li.box, page)]
        for row in rows(edge, settings.row_overlap):
            for side, line in ((0, row[0]), (1, row[-1])):
                text = line.text.strip()
                label = page_label(text) if _PAGE_NUMBER.match(text) else ""
                named = bool(_NAMES_PAGE.search(text))
                if label.isdecimal() and (named or line_size(line) >= settings.small * size):
                    band = bands.band(boxed(line), page)
                    seen[band, side, int(label) - page.number].append(line.id)
    return {
        line_id for ids in seen.values() if len(ids) >= settings.repeat_pages for line_id in ids
    }


def _exact(text: str) -> str:
    """The line with spacing and case evened out, numbers kept (D-323)."""
    return re.sub(r"\s+", "", text.casefold())


_END_NUMBER = re.compile(r"^(\d{1,4})(?=\D)|(?<=\D)(\d{1,4})$")


def _texts(text: str, page: int) -> list[tuple[str, tuple[str, str] | None]]:
    """The line's exact text, and the same with a number at its start or end that is the
    page's number plus some offset (the page number printed in the running head,
    "Journal Name ∙ 61"), as that offset: one head on every page then (#458). Each comes
    with the words before and after that number (None for the exact text), by which
    `_body_heads` finds the line on its other pages (#1662)."""
    exact = _exact(text)
    found: list[tuple[str, tuple[str, str] | None]] = [(exact, None)]
    for number in _END_NUMBER.finditer(exact):
        start, end = number.span()
        around = (exact[:start], exact[end:])
        found.append((f"{exact[:start]}#{int(number.group()) - page}#{exact[end:]}", around))
    return found


def head_labels(
    content: Content, furniture: dict[str, FurnitureRole], settings: LayoutSettings
) -> dict[int, str]:
    """The page number each page prints inside a running head line, by page (#535): a number
    at the start or end of a running head that is the page's number plus the same offset on
    `repeat_pages` pages or more, the rest of the line the same ("Tests in Print ∙ 61" on
    page 7, "Tests in Print ∙ 63" on page 9), as `_texts` reads it for #458. A number that
    does not follow the pages ("Heft 55", "Algorithm 3") gives none."""
    found: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for page in content.pages:
        for line in page.lines:
            if furniture.get(line.id) == RUNNING_HEAD:
                exact = _exact(line.text)
                for number in _END_NUMBER.finditer(exact):
                    start, end = number.span()
                    offset = int(number.group()) - page.number
                    found[f"{exact[:start]}#{offset}#{exact[end:]}"].append(
                        (page.number, number.group())
                    )
    labels: dict[int, str] = {}
    for places in found.values():
        if len({number for number, _ in places}) >= settings.repeat_pages:
            for number, printed in places:
                labels.setdefault(number, printed)
    return labels


def _shape(text: str) -> str:
    """The line with numbers and spacing evened out, to recognise a running head."""
    return re.sub(r"\d+", "#", _exact(text))


def _running_heads(pages: list[Page], size: float, bands: Edges) -> Heads:
    """Where edge lines no larger than body text stand, by band and shape (numbers aside)."""
    seen: Heads = defaultdict(list)
    for page in pages:
        for line in page.lines:
            band = bands.band(line.box, page) if line.box else ""
            if band and line_size(line) <= bands.settings.head_size * size:
                seen[band, _shape(line.text)].append((page.number, boxed(line).y0))
    return seen


def _repeated(places: list[tuple[int, float]], y: float, drift: float) -> int:
    """On how many pages the same shape stands at this height, give or take `drift`."""
    return len({number for number, other in places if abs(other - y) <= drift})


def _pages_near(places: list[tuple[int, float]], heights: list[float], drift: float) -> list[int]:
    """For each height, on how many pages a place stands at it, give or take `drift`: one
    sweep over places and heights in order, so many repeats cost no more than sorting them."""
    ordered = sorted(places, key=lambda place: place[1])
    counts: dict[int, int] = defaultdict(int)  # page -> places in the window
    found = [0] * len(heights)
    low = high = 0
    for k in sorted(range(len(heights)), key=heights.__getitem__):
        y = heights[k]
        while high < len(ordered) and ordered[high][1] <= y + drift:
            counts[ordered[high][0]] += 1
            high += 1
        while low < high and ordered[low][1] < y - drift:
            number = ordered[low][0]
            counts[number] -= 1
            if not counts[number]:
                del counts[number]
            low += 1
        found[k] = len(counts)
    return found


def _body_heads(measured: list[_Page], page_count: int) -> set[str]:
    """The body-size edge lines, apart from the body, that are running heads (D-322).

    Each repeats word for word at its height on `repeat_pages` pages, and such lines at that
    height in that band, whatever their text (a title on odd pages and an author on even
    ones, or a chapter title in a book), stand on `head_pages` pages and on `head_share` of
    the document's pages.

    A number that follows the page repeats so only if it does on every page the line is on
    (#1662): among these lines, each one at that height with the same words around a number
    in that place has the same offset from its page. Else two pages that share an offset
    by chance ("Algorithm 1", "Algorithm 2" on pages 2 and 3) would pass, and two such pairs
    would lend each other the pages a head needs.
    """
    if not measured:
        return set()
    settings, size = measured[0].settings, measured[0].size
    drift = settings.head_drift * size
    lines = [  # (band, exact text, the words around its number, page, height, line id)
        (band, text, around, page.page.number, boxed(line).y0, line.id)
        for page in measured
        for line in page.lines
        if line.id in page.apart  # a smaller line has its own rule and lends no pages here
        and settings.small * size <= line_size(line) <= settings.head_size * size
        and (band := page.bands.band(boxed(line), page.page, wide=True))
        for text, around in _texts(line.text, page.page.number)
    ]
    texts: Heads = defaultdict(list)
    numbered: dict[tuple[str, tuple[str, str]], list[tuple[str, float]]] = defaultdict(list)
    for band, text, around, number, y, _ in lines:
        texts[band, text].append((number, y))
        if around is not None:
            numbered[band, around].append((text, y))
    repeated = [
        (band, number, y, line_id)
        for band, text, around, number, y, line_id in lines
        if _repeated(texts[band, text], y, drift) >= settings.repeat_pages
        and (
            around is None
            or all(text == other for other, at in numbered[band, around] if abs(at - y) <= drift)
        )
    ]
    found: set[str] = set()
    for band, _, y, line_id in repeated:
        covered = {n for b, n, other, _ in repeated if b == band and abs(other - y) <= drift}
        if len(covered) >= max(settings.head_pages, settings.head_share * page_count):
            found.add(line_id)
    return found


class _TopLine(NamedTuple):
    page: int
    y: float
    id: str
    apart: bool  # `apart` em of white between it and the body
    clear: bool  # `head_white` em of white between it and the body
    text: str  # exact text (`_exact`)


def _small_heads(measured: list[_Page], shapes: Heads, page_count: int) -> set[str]:
    """The edge lines set smaller than the body that are running heads (#156).

    Each repeats its shape at its height on `repeat_pages` pages (D-326) and opens with no
    caption label. In the bottom band that will do: no table header or float caption set
    there repeats so, and a footer may stand close under the notes (#530). In
    the top band, where a continued table header or an algorithm's caption stands, either
    such lines apart from the body stand at that height, whatever their text, on
    `head_pages` pages and on `head_share` of the document's (only apart lines lend their
    pages), or the line is apart from the body and its exact text, numbers too, stands at its
    height on `repeat_pages` pages and on `head_share` of the document's: a short document's
    heads. Or, with `head_white` em of white under it, less than `apart`, its exact text stands
    so on `head_pages` pages and on `head_share` of the document's (eLife, #2098): a continued
    table header stands closer to its rows.
    """
    if not measured:
        return set()
    settings, size = measured[0].settings, measured[0].size
    drift = settings.head_drift * size
    found: set[str] = set()
    lines: list[_TopLine] = []
    for page in measured:
        for line in page.lines:
            if (
                line.id in page.stamps
                or line.id in page.notes
                or line_size(line) >= settings.small * size
                or starts_with_label(line.text)
            ):
                continue
            box = boxed(line)
            band = page.bands.band(box, page.page)
            places = shapes.get((band, _shape(line.text)), [])
            if not band or _repeated(places, box.y0, drift) < settings.repeat_pages:
                continue
            if band == "bottom":
                found.add(line.id)
            else:
                lines.append(
                    _TopLine(
                        page.page.number,
                        box.y0,
                        line.id,
                        line.id in page.apart,
                        line.id in page.clear,
                        _exact(line.text),
                    )
                )
    lending = [(entry.page, entry.y) for entry in lines if entry.apart]
    covered = _pages_near(lending, [entry.y for entry in lines], drift)
    most = max(settings.head_pages, settings.head_share * page_count)
    found.update(entry.id for entry, pages in zip(lines, covered, strict=True) if pages >= most)
    short = max(settings.repeat_pages, settings.head_share * page_count)
    for white, needed in (("apart", short), ("clear", most)):
        texts: dict[str, list[_TopLine]] = defaultdict(list)
        for entry in lines:
            if getattr(entry, white):
                texts[entry.text].append(entry)
        for same in texts.values():
            places = [(entry.page, entry.y) for entry in same]
            repeats = _pages_near(places, [entry.y for entry in same], drift)
            found.update(
                entry.id for entry, pages in zip(same, repeats, strict=True) if pages >= needed
            )
    return found


@dataclass(frozen=True)
class _RunOn:
    """A table of contents that runs on to the next page: whether its page numbers stand at
    the left edge (#2031) and, if so, the last of them, which the next page's first entry
    may not go below."""

    left: bool
    last: int = 0


class _Page:
    """One page's lines, measured once for the furniture rules."""

    def __init__(
        self,
        page: Page,
        size: float,
        bands: Edges,
        repeats: dict[str, list[tuple[int, float]]] | None = None,
    ) -> None:
        self.page, self.size, self.bands, self.settings = page, size, bands, bands.settings
        self.lines = [line for line in page.lines if line.box]
        self.stamps = {line.id for line in self.lines if _is_stamp(line, page, self.settings)}
        flat = [line for line in self.lines if line.id not in self.stamps]
        self.rows = rows(flat, self.settings.row_overlap)
        self.alone = {row[0].id for row in self.rows if len(row) == 1}
        self.graphics = [g.box for g in (*page.pictures, *page.drawings) if g.box]
        self.apart = self._apart(self.settings.apart)
        self.clear = self._apart(self.settings.head_white, ("top",))
        self.repeats = repeats or {}  # where each line's exact text stands in the document
        self.notes = self._notes()

    def furniture(
        self, heads: set[str], counted: set[str], running_on: _RunOn | None = None
    ) -> tuple[dict[str, FurnitureRole], _RunOn | None]:
        """The page's furniture, and whether its table of contents runs on to the next page;
        with `running_on`, the one of the page before runs on at this page's top (#1942)."""
        found = dict.fromkeys(self.stamps, SIDE_STAMP)
        settings, height = self.settings, self.page.height or 0.0
        for line in self.lines:
            if line.id in found or line.id in self.notes:
                continue
            box = boxed(line)
            band = self.bands.band(box, self.page)
            loose = line_size(line) < settings.small * self.size or line.id in self.apart
            if band and (line.id in counted or self._is_page_number(line)):
                found[line.id] = PAGE_NUMBER
            elif line.id in heads:
                found[line.id] = RUNNING_HEAD
            elif box.y0 >= (1 - settings.footer_band) * height and loose:
                found[line.id] = FOOTER
        found.update(dict.fromkeys(self._one_off_footer(found), FOOTER))
        body = [line for line in self.lines if line.id not in found]
        # Contents first: on a page of contents alone their page numbers stand right of
        # every word and would pass for line numbers, and then no row ends in its page.
        contents, runs_on = _contents(body, settings, self.notes, running_on)
        found.update(contents)
        found.update(_line_numbers([line for line in body if line.id not in found], settings))
        return found, runs_on

    def _one_off_footer(self, found: dict[str, FurnitureRole]) -> list[str]:
        """A line alone at the foot of the page, in the bottom band, with `apart` em of white
        between its own top and every other line and graphic but furniture: a footer, though
        above the footer band and at body size, as the NeurIPS preprint style's "Preprint."
        on page 1 (#1956). A caption's label or a heading's size make it text, and so does a
        second such line close above it (a short paragraph's lines). A graphic inside the
        line is no white: a display's fraction bar stands well under the text above the
        display, which is read (Qiu p25)."""
        settings, page = self.settings, self.page
        rest = [line for line in self.lines if line.id not in found]
        if not rest:
            return []
        line = max(rest, key=lambda li: boxed(li).y1)
        box = boxed(line)
        above = [boxed(o) for o in rest if o is not line] + self.graphics
        if (
            self.bands.band(box, page, wide=True) != "bottom"
            or line.id not in self.alone
            or line.id in self.notes
            or any(b.y1 > box.y0 - settings.apart * self.size for b in above)
            or line_size(line) > settings.head_size * self.size
            or starts_with_label(line.text)
        ):
            return []
        return [line.id]

    def _is_page_number(self, line: TextLine) -> bool:
        """Alone on its row, a number, not large, no graphic beside it (an axis tick), and no
        line of text reaching down or up beside it: an integral's limit under its sign at the
        foot of the text is alone on its row, but inside the text (#1699)."""
        box, settings = boxed(line), self.settings
        if any(
            other is not line and boxed(other).y0 < box.y1 and box.y0 < boxed(other).y1
            for other in self.lines
            if other.id not in self.stamps  # a side stamp may reach down the margin
        ):
            return False
        reach = settings.graphic_clear * self.size
        near = any(
            g.x0 - reach < box.x1
            and box.x0 < g.x1 + reach
            and g.y0 - reach < box.y1
            and box.y0 < g.y1 + reach
            and not _inside(box, g)
            for g in self.graphics
        )
        return (
            line.id in self.alone
            and bool(_PAGE_NUMBER.match(line.text.strip()))
            and line_size(line) <= settings.head_size * self.size
            and not near
        )

    def _notes(self) -> set[str]:
        """The lines of the page's footnotes: the rows under a footnote rule (thin, in the
        lower half, between `footnote_rule_width` em and `footnote_rule_share` of the text's
        width) that follow it and each other with less than `apart` em of white. Smaller
        letters alone don't make them furniture at the foot of the page (#458). Rows at the
        foot of that stack that are lines alone on their row, a page number by its shape or
        repeated word for word at their height on `repeat_pages` pages (a footer, D-323),
        are left to the furniture rules, however close under the notes
        (#530). A note's mark is never alone on its row: its text stands beside it."""
        settings, page, size = self.settings, self.page, self.size
        _, right = text_area(self.lines, settings.edge_share)
        found: set[str] = set()
        for rule in page.drawings:
            box = rule.box
            if (
                box is None
                or box.y1 - box.y0 > settings.footnote_rule_height
                or box.y0 < settings.footnote_band * (page.height or 0.0)
                or not settings.footnote_rule_width * size
                <= box.x1 - box.x0
                <= settings.footnote_rule_share * (right - box.x0)
            ):
                continue
            reach = settings.footnote_reach * size
            column = [
                li
                for li in self.lines
                if boxed(li).y0 >= box.y1
                and abs(boxed(li).x0 - box.x0) <= reach
                and line_size(li) < settings.small * size  # notes are set smaller
            ]
            above, stack = [box], []
            for row in rows(column, settings.row_overlap):
                boxes = [boxed(li) for li in row]
                if _white(above, boxes) >= settings.apart * size:
                    break
                stack.append(row)
                above = boxes
            while stack and self._own(stack[-1]):  # furniture at the foot, under the notes
                stack.pop()
            found.update(li.id for row in stack for li in row)
        return found

    def _own(self, row: list[TextLine]) -> bool:
        """True for a row under the notes that is furniture of its own: one line, alone on
        its page row, a page number by its shape or repeated word for word at its height."""
        if len(row) != 1 or row[0].id not in self.alone:
            return False
        line, drift = row[0], self.settings.head_drift * self.size
        places = self.repeats.get(_exact(line.text), [])
        return bool(_PAGE_NUMBER.match(line.text.strip())) or (
            _repeated(places, boxed(line).y0, drift) >= self.settings.repeat_pages
        )

    def _apart(self, white: float, ends: tuple[str, ...] = ("top", "bottom")) -> set[str]:
        """Lines in the top or bottom band (those of `ends`) with `white` em of white between
        them and the body.

        The body is the other rows of text and any graphic that holds no text (a plot whose
        tick labels stand in the band is not apart from it).
        """
        page = self.page
        boxes = [boxed(line) for line in self.lines]
        parts = [([boxed(li) for li in row], [li.id for li in row]) for row in self.rows]
        parts += [([g], []) for g in self.graphics if not any(_inside(b, g) for b in boxes)]
        found: set[str] = set()
        for ordered, band in (
            (sorted(parts, key=lambda part: min(b.y0 for b in part[0])), "top"),
            (sorted(parts, key=lambda part: -max(b.y1 for b in part[0])), "bottom"),
        ):
            if band not in ends:
                continue
            for i, (part, ids) in enumerate(ordered):
                # a line's middle will do (`Edges.band`), a graphic stands wholly in the band
                inside = (self.bands.band(box, page, wide=bool(ids)) == band for box in part)
                if not all(inside) and not (
                    i and not ids and self._rule_under(part, ordered[i - 1][0])
                ):
                    break
                after = ordered[i + 1][0] if i + 1 < len(ordered) else None
                if after is None or _white(part, after) >= white * self.size:
                    found.update(line for _, ids in ordered[: i + 1] for line in ids)
        return found

    def _rule_under(self, part: list[Box], before: list[Box]) -> bool:
        """True for a rule (a drawing at most `line_width` em thick) less than `apart` em
        from the edge lines before it: it goes with them, and the white past it is the
        white between them and the body (a running head ruled off from the text, #458)."""
        (box,) = part if len(part) == 1 else (None,)
        settings = self.settings
        return (
            box is not None
            and box.y1 - box.y0 <= settings.line_width * self.size
            and _white(before, part) < settings.apart * self.size
        )


def _is_stamp(line: TextLine, page: Page, settings: LayoutSettings) -> bool:
    """Turned text in the side margin, as tall as a good part of the page (arXiv)."""
    box = boxed(line)
    width, height = page.width or 0.0, page.height or 0.0
    in_margin = box.x1 < settings.margin_band * width or box.x0 > (1 - settings.margin_band) * width
    return (
        in_margin
        and box.y1 - box.y0 > settings.stamp_ratio * (box.x1 - box.x0)
        and box.y1 - box.y0 >= settings.stamp_height * height
        and len(line.text.strip()) >= settings.stamp_letters
    )


def _inside(box: Box, outer: Box) -> bool:
    return outer.x0 <= box.x0 and box.x1 <= outer.x1 and outer.y0 <= box.y0 and box.y1 <= outer.y1


def _white(a: list[Box], b: list[Box]) -> float:
    """The white between two groups of boxes, one above the other."""
    return max(
        min(x.y0 for x in b) - max(x.y1 for x in a), min(x.y0 for x in a) - max(x.y1 for x in b)
    )


def _line_numbers(lines: list[TextLine], settings: LayoutSettings) -> dict[str, FurnitureRole]:
    """Bare numbers beside the text, as in a draft with numbered lines."""
    words = [line for line in lines if not line.text.strip().isdigit()]
    left, right = text_area(words, settings.edge_share)
    beside = [
        line
        for line in lines
        if line.text.strip().isdigit() and (boxed(line).x1 <= left or boxed(line).x0 >= right)
    ]
    if len(beside) < settings.line_numbers:
        return {}
    return {line.id: LINE_NUMBER for line in beside}


def journal_fields(lines: list[TextLine]) -> dict[str, FurnitureRole]:
    """The first page's lines made only of the journal's identifiers and dates (#1960)."""
    return {line.id: FOOTER for line in lines if _FIELDS.fullmatch(line.text.strip())}


def _contents(
    lines: list[TextLine], settings: LayoutSettings, notes: set[str], running_on: _RunOn | None
) -> tuple[dict[str, FurnitureRole], _RunOn | None]:
    """A printed table of contents: its title and the entries under it with their pages,
    printed at the right edge (or after dot leaders) or at the left edge (#529). With
    `running_on`, the entries of its kind at the page's top go on from the page before
    (#1942, #2031). Also how the contents run on to the next page, if they do: their entries
    reach the page's foot, with nothing under them but footnotes (the corresponding
    author's, regMMD)."""
    found: dict[str, FurnitureRole] = {}
    left, right = text_area(lines, settings.edge_share)
    size = median(run.size for line in lines for run in line.runs) if lines else 0.0
    reach = settings.contents_reach * max(size, 1.0)
    page_rows = rows(lines, settings.row_overlap)
    kind: _RunOn | None = None  # of the entries taken last, the lowest on the page

    def take(after: list[list[TextLine]], run_on: _RunOn | None) -> list[TextLine]:
        """The entries at the top of `after`: of either kind under a title, of the kind that
        runs on from the page before."""
        nonlocal kind
        right_kind = run_on is None or not run_on.left
        if right_kind and (entries := _entries(after, right - reach)):
            kind = _RunOn(left=False)
            return entries
        if run_on is None or run_on.left:
            last = run_on.last if run_on else 0
            entries, last = _left_entries(after, left + reach, reach, settings.contents_rows, last)
            if entries:
                kind = _RunOn(left=True, last=last)
                return entries
        return []

    if running_on:
        found.update({line.id: CONTENTS for line in take(page_rows, running_on)})
    for start, row in enumerate(page_rows):
        title = len(row) == 1 and re.sub(r"\W", "", row[0].text.casefold()) in _CONTENTS_TITLE
        if title and (entries := take(page_rows[start + 1 :], None)):
            found.update({line.id: CONTENTS for line in row})
            found.update({line.id: CONTENTS for line in entries})
    taken = [k for k, row in enumerate(page_rows) if any(line.id in found for line in row)]
    under = [line for row in page_rows[taken[-1] + 1 :] for line in row] if taken else []
    return found, kind if taken and all(line.id in notes for line in under) else None


def _entries(page_rows: list[list[TextLine]], edge: float) -> list[TextLine]:
    """Rows that end in a page number at the right edge (or after dot leaders)."""

    def is_entry(row: list[TextLine]) -> bool:
        last = row[-1]
        ends_with_page = _PAGE_NUMBER.match(last.text.strip()) and len(row) > 1
        return bool(ends_with_page and boxed(last).x1 >= edge) or bool(
            _LEADER.search(" ".join(line.text for line in row))
        )

    entries: list[TextLine] = []
    pending: list[TextLine] = []  # a title wrapped onto the next row, before its page number
    for row in page_rows:
        if is_entry(row):
            entries += pending + row
            pending = []
        elif not pending and entries:
            pending = row
        else:
            break
    return entries


def _left_entries(
    page_rows: list[list[TextLine]], edge: float, reach: float, more: int, last: int = 0
) -> tuple[list[TextLine], int]:
    """Entries whose page number stands at the text's left edge, a piece of its own, with the
    entry's text to its right (author and title, as a journal issue prints them, #529): each
    entry's number at most `edge`, its text within `reach` of the first entry's text, then up
    to `more` rows starting at that indent, right of the numbers. Page numbers never go down
    from entry to entry, nor below `last`, the page before's, so a numbered heading after the
    contents ("1 Introduction") is no entry. Also the last entry's page number."""
    entries: list[TextLine] = []
    indent: float | None = None
    rows_after, numbers = 0, 0.0  # numbers: where the column of page numbers ends
    for row in page_rows:
        number = row[0].text.strip()
        at = boxed(row[1]).x0 if len(row) > 1 else 0.0
        if (
            len(row) > 1
            and re.fullmatch(r"\d{1,4}", number)
            and boxed(row[0]).x0 <= edge
            and int(number) >= last
            and (indent is None or abs(at - indent) <= reach)
        ):
            indent = at if indent is None else indent
            entries += row
            last, rows_after, numbers = int(number), 0, max(numbers, boxed(row[0]).x1)
        elif (
            indent is not None
            and rows_after < more
            and boxed(row[0]).x0 > numbers
            and abs(boxed(row[0]).x0 - indent) <= reach
        ):
            entries += row
            rows_after += 1
        else:
            break
    return entries, last
