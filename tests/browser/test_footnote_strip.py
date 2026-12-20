"""The footnote strip on the Listen page (#2309, spec #2294 decisions 3, 10, 13, 24 and 25).

Below the text a strip shows the footnote of the sentence being read: a note appears when the
sentence holding its mark starts and stays until the next note's sentence starts; the notes
of one sentence appear together, in reading order; a note whose mark was not found appears
when the voice reaches it. The item is highlighted while its hint or its text is read. Before
the first note one quiet line stands there. It is a labelled region at the foot of the text
column, in view while the text scrolls, reachable by Tab and never a live region; Focus
listening shows none.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

import pdf_maker
import pytest
from pdf_maker import Rect, Text, make_pdf
from playwright.sync_api import Page, Route, expect
from test_captures import at_sentence
from test_figures_pane import frames, move_to
from test_player import listen_to
from test_settings import assert_switches_seen

from conftest import Live, at_rest, check_axe, open_side_panel, settled, tab_key
from sci2audio.app import JobSettings, save_settings
from sci2audio.web.i18n import FOOTNOTE_STRIP_COOKIE as STRIP_COOKIE

WIDE = {"width": 1440, "height": 900}

LONG = b"".join(
    f"Then the text goes on, paragraph {k}, in plain words.\n\n".encode() for k in range(30)
)
# three notes: one after "It works.", two after "It holds."
NOTED = (
    b"# Paper\n\nIt works.[^a] It holds.[^b][^c] Done.\n\n" + LONG + b"[^a]: A short note.\n\n"
    b"[^b]: Second note. With two sentences.\n\n[^c]: Third.\n"
)
TEXTS = ["A short note.", "Second note. With two sentences.", "Third."]


def open_notes(
    page: Page, live: Live, tmp_path: Path, name: str = "notes.md", data: bytes = NOTED
) -> None:
    page.set_viewport_size(WIDE)
    listen_to(page, live, tmp_path / name, data)
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()


def notes_of(page: Page) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = page.evaluate(
        "() => JSON.parse(document.getElementById('player-data').textContent).notes"
    )
    return found


def chunks_of(page: Page) -> list[list[Any]]:
    found: list[list[Any]] = page.evaluate(
        "() => JSON.parse(document.getElementById('player-data').textContent).chunks"
    )
    return found


SHOWN = """() => [...document.querySelectorAll('#footnotes-list > li')]
    .filter((item) => !item.hidden).map((item) => Number(item.dataset.block))"""
READING = """() => [...document.querySelectorAll('#footnotes-list > li.reading')]
    .map((item) => Number(item.dataset.block))"""


def wait_shown(page: Page, blocks: list[int]) -> None:
    page.wait_for_function(
        f"(wanted) => JSON.stringify(({SHOWN})()) === JSON.stringify(wanted)", arg=blocks
    )
    assert page.evaluate(SHOWN) == blocks
    quiet = page.locator("#footnotes-first")
    if blocks:
        expect(quiet).to_be_hidden()
    else:
        expect(quiet).to_be_visible()


def wait_reading(page: Page, blocks: list[int], timeout: float = 5_000) -> None:
    page.wait_for_function(
        f"(wanted) => JSON.stringify(({READING})()) === JSON.stringify(wanted)",
        arg=blocks,
        timeout=timeout,
    )


def box(page: Page, selector: str) -> dict[str, float]:
    found = page.locator(selector).bounding_box()
    assert found is not None, selector
    return found


def test_the_strip_is_a_quiet_labelled_region_at_the_foot_of_the_text_column(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 25: reachable by Tab and readable, never a live region; it stays in
    view while the text scrolls, and the sentence being read never hides under it."""
    page = signed_in
    open_notes(page, live, tmp_path)
    region = page.get_by_role("region", name="Footnotes")
    expect(region).to_be_visible()
    expect(region).to_have_attribute("id", "footnotes")
    first = page.locator("#footnotes-first")
    expect(first).to_have_text("Footnotes appear here as they are read.")
    wait_shown(page, [])
    assert page.evaluate(
        """() => !document.getElementById('footnotes').closest('[aria-live], [role=status],'
            + ' [role=log], [role=alert]') && !document.querySelector('#footnotes [aria-live]')"""
    )
    # in Tab order after the text, and the keys go on past it
    listing = page.locator("#footnotes-list")
    listing.focus()
    expect(listing).to_be_focused()
    page.keyboard.press(tab_key(page))
    assert page.evaluate(
        "() => !document.getElementById('footnotes').contains(document.activeElement)"
        " && document.activeElement !== document.body"
    )
    listing.focus()
    # before the list, its head's Minimise button (#2310), its Skip footnotes switch (#2307),
    # its two arrows (#2314), its handle (#2312), and before that the text
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(page.locator("#footnotes .area-minimise")).to_be_focused()
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(page.locator("#skip-notes")).to_be_focused()
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(page.locator("#footnotes-forward")).to_be_focused()
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(page.locator("#footnotes-back")).to_be_focused()
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(page.locator("#footnotes-handle")).to_be_focused()
    page.keyboard.press(f"Shift+{tab_key(page)}")
    assert page.evaluate(
        """() => document.querySelector('.desk').contains(document.activeElement)
            && !document.getElementById('footnotes').contains(document.activeElement)"""
    )
    # at the foot of the text column: as wide as the sheet, above the dock
    strip, sheet = box(page, "#footnotes"), box(page, ".sheet")
    assert abs(strip["x"] - sheet["x"]) < 1
    assert abs(strip["width"] - sheet["width"]) < 1
    # in view while the text scrolls, above the pinned dock
    for scroll in (0, 900, 2000):
        page.evaluate("(y) => window.scrollTo(0, y)", scroll)
        frames(page)
        strip, dock = box(page, "#footnotes"), box(page, "#dock")
        assert strip["y"] >= 0, scroll
        assert strip["y"] + strip["height"] <= dock["y"] + 1, (scroll, strip, dock)
    # the sentence being read is brought above the strip, not under it
    page.evaluate("() => window.scrollTo(0, 0)")
    sentence = page.locator("#text .s", has_text="paragraph 12,")
    chunk = int(sentence.get_attribute("data-chunk") or -1)
    move_to(page, chunks_of(page)[chunk][0] + 0.001)
    expect(sentence).to_have_class(re.compile(r"\bnow\b"))
    page.wait_for_function(
        """(id) => {
            const s = document.getElementById(id).getBoundingClientRect();
            const strip = document.getElementById('footnotes').getBoundingClientRect();
            return s.top >= 0 && s.bottom <= strip.top;
        }""",
        arg=sentence.get_attribute("id"),
    )
    assert not live.outside


def test_a_note_shows_from_its_mark_sentence_until_the_next_note_s_sentence(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 13; a rewind or a jump shows the group of the new place, and the quiet
    line before the first note."""
    page = signed_in
    open_notes(page, live, tmp_path)
    a, b, c = notes_of(page)
    assert [n["left_out"] for n in (a, b, c)] == [False] * 3
    assert b["show"][:2] == c["show"][:2]  # the two notes of "It holds."
    items = page.locator("#footnotes-list > li")
    expect(items).to_have_text(TEXTS)
    wait_shown(page, [])
    move_to(page, a["show"][0] + 0.001)
    wait_shown(page, [a["block"]])
    move_to(page, b["show"][0] - 0.01)  # its note read, the next note's sentence not yet
    wait_shown(page, [a["block"]])
    move_to(page, b["show"][0] + 0.001)
    wait_shown(page, [b["block"], c["block"]])  # together, in reading order
    expect(page.locator("#footnotes-list > li:not([hidden])")).to_have_text(TEXTS[1:])
    move_to(page, chunks_of(page)[-1][0] + 0.001)  # the book's end: the last group stays
    wait_shown(page, [b["block"], c["block"]])
    move_to(page, a["show"][0] + 0.2)  # a rewind
    wait_shown(page, [a["block"]])
    move_to(page, 0)
    wait_shown(page, [])
    # a jump: a click on "It holds." plays from it
    page.locator("#text .s", has_text="It holds.").click()
    wait_shown(page, [b["block"], c["block"]])
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")
    # a chapter jump back to the start: before the first note
    open_side_panel(page)  # the chapters are in it, closed until P or its button (#2302)
    page.locator(".chapter-button[data-chapter='0']").click()
    wait_shown(page, [])
    assert not live.outside


def test_the_item_is_highlighted_while_its_hint_or_its_text_is_read(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    a, b, c = notes_of(page)
    chunks = chunks_of(page)
    move_to(page, a["show"][0] + 0.001)  # the sentence holding its mark: shown, not read
    wait_shown(page, [a["block"]])
    wait_reading(page, [])
    move_to(page, chunks[a["hint"]][0] + 0.001)
    wait_reading(page, [a["block"]])
    move_to(page, chunks[a["first"]][0] + 0.001)
    wait_reading(page, [a["block"]])
    move_to(page, chunks[b["last"]][0] + 0.001)  # "With two sentences."
    wait_reading(page, [b["block"]])
    move_to(page, chunks[c["hint"]][0] + 0.001)
    wait_shown(page, [b["block"], c["block"]])
    wait_reading(page, [c["block"]])
    move_to(page, chunks[c["last"] + 1][0] + 0.001)  # "Done.": the group stays, read no more
    wait_reading(page, [])
    wait_shown(page, [b["block"], c["block"]])
    # the mark is drawn plainly: a bar, not colour alone
    reading = page.locator("#footnotes-list > li").nth(0)
    move_to(page, chunks[a["hint"]][0] + 0.001)
    wait_reading(page, [a["block"]])
    width = reading.evaluate("(item) => parseFloat(getComputedStyle(item).borderLeftWidth)")
    assert width >= 3
    # and as the voice goes on
    move_to(page, 0)
    page.locator("#text .s", has_text="It works.").click()
    wait_reading(page, [a["block"]], timeout=30_000)
    wait_reading(page, [b["block"]], timeout=30_000)
    page.locator("#play").click()
    assert not live.outside


def unfound_note() -> bytes:
    """A note whose mark is set in the body size: it is no superscript, so its mark is not
    found and the note is read where it is printed."""
    return make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("It works on every page we tried 1. It holds for the rest.", 72, 100, size=11),
            *[
                Text(f"Then the text goes on, line {k}, in the body size.", 72, 114 + 14 * k)
                for k in range(25)
            ],
            Rect(72, 700, 140, 700.5),
            Text("1", 72, 712, size=6),
            Text(" A note on the pages we tried.", 72 + pdf_maker.width("1", size=6), 714, size=8),
        ]
    )


def test_a_note_whose_mark_was_not_found_appears_when_the_voice_reaches_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path, "unfound.pdf", unfound_note())
    (only,) = notes_of(page)
    assert only["show"][1] == only["hint"]  # at its own first chunk
    chunks = chunks_of(page)
    move_to(page, chunks[only["hint"] - 1][0] + 0.001)  # the last line before it
    wait_shown(page, [])
    move_to(page, only["show"][0] + 0.001)
    wait_shown(page, [only["block"]])
    wait_reading(page, [only["block"]])
    expect(page.locator("#footnotes-list > li:not([hidden])")).to_have_text(
        "1 (read as “Footnote 1.”) A note on the pages we tried."
    )
    assert not live.outside


@pytest.mark.parametrize(
    ("hint", "mark", "shown", "german"),
    [
        (
            "Note {number}.",
            ".said",
            "1 (read as “Note 1.”) A note on the pages we tried.",
            "1 (gelesen als „Note 1.“) A note on the pages we tried.",
        ),
        (
            "",
            "s.cut",
            "1 (not read) A note on the pages we tried.",
            "1 (nicht gelesen) A note on the pages we tried.",
        ),
    ],
    ids=["own words", "none"],
)
def test_the_strip_shows_the_footnote_hint_the_audiobook_was_made_with(
    signed_in: Page, live: Live, tmp_path: Path, hint: str, mark: str, shown: str, german: str
) -> None:
    """#2335, spec decision 18: the mark over the note's number says what was heard, and an
    empty hint shows the number as cut; a hint saved after it was made changes nothing."""
    page = signed_in
    save_settings(JobSettings(footnote_hints={"en": hint}), live.config.config_file)  # type: ignore[arg-type]
    open_notes(page, live, tmp_path, "hinted.pdf", unfound_note())
    save_settings(JobSettings(), live.config.config_file)
    (only,) = notes_of(page)
    assert (only["hint"] is None) is (hint == "")
    page.set_viewport_size({"width": 1024, "height": 800})
    item = page.locator("#footnotes-list > li:not([hidden])")
    for language, words in (("en", shown), ("de", german)):
        page.set_extra_http_headers({"Accept-Language": language})
        page.reload()
        at_rest(page)
        expect(page.locator("#timeline")).to_be_enabled()
        move_to(page, only["show"][0] + 0.001)
        wait_shown(page, [only["block"]])
        wait_reading(page, [only["block"]])
        expect(item).to_have_text(words)
        assert item.locator(mark).count() == 1
        check_axe(page, f"a note read with the hint {hint!r}, {language}, 1024 px")
    assert not live.outside


def test_an_audiobook_made_earlier_shows_its_notes_from_their_sentences(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 3: an audiobook made by an earlier version, whose notes are read after
    their sentence, has the same strip."""
    page = signed_in
    open_notes(page, live, tmp_path)
    before = notes_of(page)
    doc = re.search(r"/documents/([0-9a-f]{16})/listen", page.url)
    assert doc is not None
    path = live.config.work_root / doc[1] / "audio.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    stored["sci2audio"] = "0.9.0"
    path.write_text(json.dumps(stored), encoding="utf-8")
    page.reload()
    at_rest(page)
    expect(page.locator("#marks-note")).to_be_visible()
    expect(page.locator("#timeline")).to_be_enabled()
    a, b, c = notes_of(page)
    assert [n["show"] for n in (a, b, c)] == [n["show"] for n in before]
    # the notes leave the text, and their numbers stay at the printed marks (#2311)
    numbers = page.locator("#text .note-mark")
    expect(numbers).to_have_text(["1", "2", "3"])
    for n in range(3):
        expect(numbers.nth(n)).to_be_visible()
    assert numbers_of(page) == [note["block"] for note in (a, b, c)]
    for sentence in note_sentences(page):
        expect(page.locator(f"#{sentence}")).to_be_hidden()
    move_to(page, a["show"][0] + 0.001)
    wait_shown(page, [a["block"]])
    move_to(page, b["show"][0] + 0.001)
    wait_shown(page, [b["block"], c["block"]])
    assert not live.outside


LISTEN = re.compile(r".*/listen$")


def later_marks(route: Route) -> None:
    """The Listen page with the second and third notes' event put just after the first
    one's, before the first note is read: so an audiobook made before notes were read at
    their sentence reads a note after the next note's sentence (#2306's `_heard_moves`
    counts a note read after its mark's paragraph as read at its mark)."""
    answer = route.fetch()
    page = answer.text()
    found = re.search(r'(<script id="player-data" type="application/json">)(.*?)(</script>)', page)
    assert found is not None
    data = json.loads(found[2])
    first, *rest = data["notes"]
    for note in rest:
        note["show"] = [first["show"][0] + 0.01, 0, note["block"], "placed"]
    block = json.dumps(data).replace("</", "<\\/")
    route.fulfill(response=answer, body=page[: found.start(2)] + block + page[found.end(2) :])


def test_a_note_read_after_a_later_note_s_sentence_shows_while_it_is_read(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decisions 3 and 13: a note read aloud is always shown and marked, with the notes
    of its own sentence; then the latest sentence's group comes back."""
    page = signed_in
    open_notes(page, live, tmp_path)
    page.route(LISTEN, later_marks)
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    a, b, c = notes_of(page)
    assert b["show"][1] == c["show"][1] == 0
    chunks = chunks_of(page)
    move_to(page, b["show"][0] + 0.001)
    wait_shown(page, [b["block"], c["block"]])
    move_to(page, chunks[a["hint"]][0] + 0.001)  # the first note is read now
    wait_shown(page, [a["block"]])
    wait_reading(page, [a["block"]])
    move_to(page, chunks[a["last"] + 1][0] + 0.001)  # "It holds."
    wait_shown(page, [b["block"], c["block"]])
    wait_reading(page, [])
    page.unroute(LISTEN)
    assert not live.outside


# ---- a growing book (#724) ---------------------------------------------------------------

GROWING = (
    b"# Introduction\n\nThings happen.[^a]\n\n[^a]: Note one.\n\n"
    b"# Methods\n\nWe measured it.[^b]\n\n[^b]: Note two.\n\n"
    b"# Results\n\nIt worked well.[^c]\n\n[^c]: Note three.\n"
)


class HoldAt:
    """The fake voice's `fail_on`: holds the sentence holding `words` until `gate` opens."""

    def __init__(self, words: str) -> None:
        self.words = words
        self.reached = threading.Event()
        self.gate = threading.Event()

    def __call__(self, text: str) -> bool:
        if self.words in text:
            self.reached.set()
            self.gate.wait(120)
        return False


def test_a_chapter_added_to_a_growing_book_brings_its_notes(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    page.set_viewport_size(WIDE)
    live.install_voice()
    live.voice.samples_per_character = 600
    hold = HoldAt("Results")
    live.voice.fail_on = hold
    try:
        path = tmp_path / "growing.md"
        path.write_bytes(GROWING)
        page.set_input_files("#file", files=[path])
        page.get_by_role("button", name="Open and analyse").click()
        page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
        expect(page.locator("#summary")).to_be_visible()
        settled(page)
        at_rest(page)
        page.get_by_role("button", name="Make the audiobook").click()
        page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
        assert hold.reached.wait(60)
        expect(page.locator("#start-listening")).to_be_visible(timeout=30_000)
        page.get_by_role("link", name="Start listening").click()
        page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}/listen$"))
        at_rest(page)
        expect(page.locator("#play")).to_be_enabled()
        expect(page.locator("#footnotes-list > li")).to_have_text(["Note one.", "Note two."])
        assert not strip_minimised(page)
        # the listener looks at the earlier note (#2314) while the next chapter is made
        one, two = (note["block"] for note in notes_of(page))
        move_to(page, notes_of(page)[1]["show"][0] + 0.001)
        wait_shown(page, [two])
        page.locator("#footnotes-back").click()
        wait_shown(page, [one])
        page.evaluate("() => { window.sameLoad = true; }")
        hold.gate.set()
        expect(page.locator(".chapter-button")).to_have_count(3, timeout=60_000)
        expect(page.locator("#footnotes-list > li")).to_have_text(
            ["Note one.", "Note two.", "Note three."]
        )
        assert not strip_minimised(page)  # a chapter's arrival never flips it (#2310)
        assert page.evaluate("() => window.sameLoad === true")
        wait_shown(page, [one])  # its arrival leaves the note the listener looks at
        expect(page.locator("#footnotes-forward")).to_be_enabled()
        third = page.evaluate(
            "() => { const n = document.getElementById('footnotes-list').lastElementChild;"
            " return Number(n.dataset.block); }"
        )
        # the added chapter's note shows when its sentence starts
        page.locator("#chapter-2 .s", has_text="It worked well.").click()
        wait_shown(page, [third])
        page.locator("#play").click()
        # and its button plays it, as one drawn with the page (#2315)
        page.locator("#skip-notes").check()
        page.locator("#footnotes-list > li").last.get_by_role("button").click()
        wait_reading(page, [third])
        ids = page.evaluate("() => [...document.querySelectorAll('[id]')].map((e) => e.id)")
        assert len(ids) == len(set(ids))
    finally:
        hold.gate.set()
    assert not live.outside


def test_focus_listening_shows_no_strip(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """Spec decision 24."""
    page = signed_in
    open_notes(page, live, tmp_path)
    (a, *_rest) = notes_of(page)
    move_to(page, a["show"][0] + 0.001)
    wait_shown(page, [a["block"]])
    page.locator("#focus-on").click()
    expect(page.locator("#focus-view")).to_be_visible()
    expect(page.locator("#footnotes")).to_be_hidden()
    page.locator("#focus-off").click()
    expect(page.locator("#footnotes")).to_be_visible()
    assert not live.outside


def test_the_strip_passes_axe_in_light_dark_and_german_at_1024_and_1440(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    _a, b, c = notes_of(page)
    chunks = chunks_of(page)
    for language in ("en", "de"):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
            expect(page.locator("#footnotes-heading")).to_have_text("Fußnoten")
            expect(page.locator("#footnotes-first")).to_have_text(
                "Fußnoten erscheinen hier, sobald sie gelesen werden."
            )
        for width in (1024, 1440):
            page.set_viewport_size({"width": width, "height": 800})
            frames(page)
            move_to(page, 0)
            wait_shown(page, [])
            check_axe(page, f"listen with the strip's quiet line, {language}, {width} px")
            move_to(page, chunks[b["hint"]][0] + 0.001)
            wait_shown(page, [b["block"], c["block"]])
            wait_reading(page, [b["block"]])
            assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
            strip, dock = box(page, "#footnotes"), box(page, "#dock")
            assert strip["y"] + strip["height"] <= dock["y"] + 1, (width, strip, dock)
            check_axe(page, f"listen with a note in the strip, {language}, {width} px")
    page.set_extra_http_headers({})
    assert not live.outside


# ---- minimised to a bar and brought back (#2310, spec decisions 11, 15, 16, 19 and 23) -----

PLAIN = b"# One\n\nJust text here, and no note at all.\n\nA second sentence ends it.\n"


def strip_minimised(page: Page) -> bool:
    found: bool = page.evaluate(
        "() => document.getElementById('footnotes').classList.contains('minimised')"
    )
    return found


def layout_requests(page: Page) -> list[str]:
    """Every request to the layout route from now on, as its body: the strip's state and
    height are kept for every document (#2318)."""
    sent: list[str] = []
    page.on(
        "request",
        lambda request: (
            sent.append(request.post_data or "") if "/player/layout" in request.url else None
        ),
    )
    return sent


def strip_bodies(page: Page, sent: list[str], count: int) -> list[dict[str, Any]]:
    """The first `count` layouts sent, once that many went: one request after the other."""
    for _ in range(200):
        if len(sent) >= count:
            break
        page.wait_for_timeout(50)
    return [json.loads(body) for body in sent[:count]]


def wait_strip_kept(page: Page, value: str) -> None:
    """Until the strip's cookie holds `value` (#2318): the last choice is the one kept."""

    def now() -> str | None:
        found = [c["value"] for c in page.context.cookies() if c["name"] == STRIP_COOKIE]
        return found[0] if found else None

    for _ in range(200):
        if now() == value:
            break
        page.wait_for_timeout(50)
    assert now() == value


def test_minimise_folds_the_strip_to_a_bar_and_its_button_brings_it_back(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 19: a thin bar labelled Footnotes with a button that restores the strip;
    while minimised the note shows in the text as today (decision 15). The state lasts for
    the page: a move on the timeline keeps it, and the strip comes back with the group of
    the place the voice reached meanwhile."""
    page = signed_in
    open_notes(page, live, tmp_path)
    sent = layout_requests(page)
    a, b, c = notes_of(page)
    strip = page.locator("#footnotes")
    minimise = strip.get_by_role("button", name="Minimise the footnote strip")
    restore = strip.get_by_role("button", name="Show the footnote strip")
    expect(minimise).to_be_visible()
    expect(minimise).to_be_enabled()
    expect(restore).to_be_hidden()
    move_to(page, a["show"][0] + 0.001)
    wait_shown(page, [a["block"]])
    shown = box(page, "#footnotes")
    minimise.click()
    assert strip_minimised(page)
    expect(restore).to_be_visible()
    expect(restore).to_be_focused()  # the button that took the pressed one's place
    expect(minimise).to_be_hidden()
    # a thin bar, still the region labelled Footnotes, its name and the switch on it
    expect(page.get_by_role("region", name="Footnotes")).to_be_visible()
    expect(page.locator("#footnotes-heading")).to_be_visible()
    expect(page.get_by_role("switch", name="Skip footnotes")).to_be_visible()
    expect(page.locator("#footnotes-list")).to_be_hidden()
    expect(page.locator("#footnotes-first")).to_be_hidden()
    frames(page)
    bar = box(page, "#footnotes")
    assert bar["height"] <= 48, bar
    assert bar["height"] < shown["height"]
    assert abs(bar["width"] - shown["width"]) < 1  # as wide as the sheet, as before
    # at the foot of the window's free height, above the dock, while the text scrolls
    for scroll in (0, 900):
        page.evaluate("(y) => window.scrollTo(0, y)", scroll)
        frames(page)
        bar, dock = box(page, "#footnotes"), box(page, "#dock")
        assert bar["y"] + bar["height"] <= dock["y"] + 1, (scroll, bar, dock)
        assert dock["y"] - (bar["y"] + bar["height"]) < 2, (scroll, bar, dock)
    page.evaluate("() => window.scrollTo(0, 0)")
    # the note shows in the text as today
    expect(page.locator("#text .s", has_text="A short note.")).to_be_visible()
    # the state lasts for the page: the voice moves on, the bar stays
    move_to(page, b["show"][0] + 0.001)
    wait_shown(page, [b["block"], c["block"]])
    frames(page)
    assert strip_minimised(page)
    expect(page.locator("#footnotes-list")).to_be_hidden()
    restore.click()
    assert not strip_minimised(page)
    expect(minimise).to_be_focused()
    expect(restore).to_be_hidden()
    expect(page.locator("#footnotes-list > li:not([hidden])")).to_have_text(TEXTS[1:])
    frames(page)
    assert abs(box(page, "#footnotes")["height"] - shown["height"]) < 1
    # each choice is kept for every document (#2318): the fold, then the restore
    assert strip_bodies(page, sent, 2) == [
        {"area": "footnotes", "state": "minimised", "size": None},
        {"area": "footnotes", "state": "shown", "size": None},
    ]
    assert not live.outside


def test_the_keys_fold_and_restore_the_strip_and_the_focus_is_never_lost(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    minimise = page.locator("#footnotes .area-minimise")
    restore = page.locator("#footnotes .area-restore")
    switch = page.locator("#skip-notes")
    minimise.focus()
    page.keyboard.press("Enter")
    expect(restore).to_be_focused()
    assert strip_minimised(page)
    page.keyboard.press(" ")
    expect(minimise).to_be_focused()
    assert not strip_minimised(page)
    page.keyboard.press("Enter")
    expect(restore).to_be_focused()
    # minimised, the bar holds the switch and then its button, and the keys go on past it
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(switch).to_be_focused()
    page.keyboard.press(tab_key(page))
    expect(restore).to_be_focused()
    page.keyboard.press(tab_key(page))
    assert page.evaluate(
        "() => !document.getElementById('footnotes').contains(document.activeElement)"
        " && document.activeElement !== document.body"
    )
    assert not live.outside


def test_a_document_without_notes_starts_minimised_and_can_be_restored(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 16; the automatic start state is restored like any other, and is never
    kept as the listener's choice (decision 23): a reload draws it again. The listener's
    own choices are kept (#2318)."""
    page = signed_in
    sent = layout_requests(page)
    open_notes(page, live, tmp_path, "plain.md", PLAIN)
    assert notes_of(page) == []
    assert strip_minimised(page)
    assert sent == []  # the start state is no choice
    restore = page.get_by_role("button", name="Show the footnote strip")
    expect(restore).to_be_visible()
    expect(restore).to_be_enabled()
    expect(page.get_by_role("switch", name="Skip footnotes")).to_be_visible()
    expect(page.locator("#footnotes-list")).to_be_hidden()
    assert box(page, "#footnotes")["height"] <= 48
    with page.expect_response(lambda response: "/player/layout" in response.url):
        restore.click()
    assert not strip_minimised(page)
    expect(page.locator("#footnotes .area-minimise")).to_be_focused()
    expect(page.locator("#footnotes-first")).to_be_visible()
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    assert strip_minimised(page)
    # one with notes opens as the listener last left the strip, shown, and a fold there is
    # kept for the next page (#2318)
    page.goto(live.url + "/")
    open_notes(page, live, tmp_path)
    assert not strip_minimised(page)
    with page.expect_response(lambda response: "/player/layout" in response.url):
        page.locator("#footnotes .area-minimise").click()
    assert strip_bodies(page, sent, 2) == [
        {"area": "footnotes", "state": "shown", "size": None},
        {"area": "footnotes", "state": "minimised", "size": None},
    ]
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    assert strip_minimised(page)
    assert len(sent) == 2  # opening the page keeps nothing
    assert not live.outside


def test_the_strip_s_buttons_wait_for_the_script(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Drawn disabled until player.js wires them (#350): a press before is never lost."""
    page = signed_in
    open_notes(page, live, tmp_path)
    held: list[Route] = []
    page.route("**/static/player.js", lambda route: held.append(route))
    page.reload(wait_until="commit")
    page.wait_for_function("() => document.getElementById('footnotes') !== null")
    page.wait_for_function("() => document.readyState !== 'loading'")
    states = page.evaluate(
        "() => [...document.querySelectorAll('#footnotes .area-head button')].map(e => e.disabled)"
    )
    assert states == [True] * 4  # the arrows (#2314), Minimise and the bar's button
    assert held, "player.js was not requested"
    held[0].continue_()
    page.wait_for_function(
        "() => [...document.querySelectorAll('#footnotes .area-head button')]"
        ".every(e => !e.disabled)"
    )
    page.unroute("**/static/player.js")
    assert not live.outside


def test_axe_passes_with_the_strip_shown_and_minimised(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """In light, dark and German, at 1024 and 1440 px."""
    page = signed_in
    open_notes(page, live, tmp_path)
    (a, *_rest) = notes_of(page)
    for language in ("en", "de"):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            wait_strip_kept(page, "minimised")
            page.reload()
            at_rest(page)
            # the strip opens as it was last left, minimised (#2318)
            expect(page.get_by_role("button", name="Fußnotenstreifen zeigen")).to_be_visible()
        move_to(page, a["show"][0] + 0.001)
        wait_shown(page, [a["block"]])
        for width in (1024, 1440):
            page.set_viewport_size({"width": width, "height": 800})
            frames(page)
            for folded in (False, True):
                if strip_minimised(page) != folded:
                    page.evaluate(
                        """(folded) => document.querySelector(folded
                            ? '#footnotes .area-minimise' : '#footnotes .area-restore').click()""",
                        folded,
                    )
                frames(page)
                assert strip_minimised(page) is folded
                button = ".area-restore" if folded else ".area-minimise"
                expect(page.locator(f"#footnotes {button}")).to_be_visible()
                expect(page.locator("#skip-notes")).to_be_visible()
                assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
                bar, dock = box(page, "#footnotes"), box(page, "#dock")
                assert bar["y"] + bar["height"] <= dock["y"] + 1, (width, folded, bar, dock)
                state = "minimised" if folded else "shown"
                check_axe(page, f"listen, the footnote strip {state}, {language}, {width} px")
    page.set_extra_http_headers({})
    page.set_viewport_size(WIDE)
    assert not live.outside


# ---- a note leaves the text, its number stays (#2311, spec decisions 3, 15 and 24) ----------


def note_sentences(page: Page) -> list[str]:
    """The id of each note's first sentence in the text, in the order of the notes."""
    chunks = chunks_of(page)
    return [str(chunks[note["first"]][3]) for note in notes_of(page)]


def numbers_of(page: Page) -> list[int]:
    found: list[int] = page.evaluate(
        "() => [...document.querySelectorAll('#text .note-mark')]"
        ".map((mark) => Number(mark.dataset.note))"
    )
    return found


def number_style(page: Page, n: int) -> dict[str, Any]:
    found: dict[str, Any] = (
        page.locator("#text .note-mark")
        .nth(n)
        .evaluate(
            """(mark) => ({
            size: parseFloat(getComputedStyle(mark).fontSize),
            around: parseFloat(getComputedStyle(mark.parentElement).fontSize),
            align: getComputedStyle(mark).verticalAlign,
            cursor: getComputedStyle(mark).cursor,
        })"""
        )
    )
    return found


def test_while_the_strip_is_shown_a_note_leaves_the_text_and_its_number_stays(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 15: while the strip is shown only the note's small number stays at its
    mark; minimised, the note shows in the text as today. A note is never in both at once."""
    page = signed_in
    open_notes(page, live, tmp_path)
    notes = notes_of(page)
    chunks = chunks_of(page)
    sentences = note_sentences(page)
    numbers = page.locator("#text .note-mark")
    expect(numbers).to_have_text(["1", "2", "3"])
    assert numbers_of(page) == [note["block"] for note in notes]
    for sentence in sentences:
        expect(page.locator(f"#{sentence}")).to_be_hidden()
    for n in range(3):
        expect(numbers.nth(n)).to_be_visible()
    style = number_style(page, 0)
    assert style["size"] < style["around"], style  # small
    assert style["align"] == "super", style  # raised, as printed
    assert style["cursor"] == "pointer", style
    # no tab stop and no control (D-298): the keyboard reads the note in the strip
    assert numbers.evaluate_all(
        "(all) => all.every((m) => m.tabIndex < 0 && !m.hasAttribute('tabindex')"
        " && !m.closest('a, button'))"
    )
    # never in the text and the strip at once
    for note, sentence in zip(notes, sentences, strict=True):
        move_to(page, chunks[note["first"]][0] + 0.001)
        wait_reading(page, [note["block"]])
        item = page.locator(f"#footnotes-list > li[data-block='{note['block']}']")
        expect(item).to_be_visible()
        expect(page.locator(f"#{sentence}")).to_be_hidden()
    # minimised: the notes in the text as today, the numbers as printed there
    page.locator("#footnotes .area-minimise").click()
    expect(page.locator("#footnotes-list")).to_be_hidden()
    for sentence in sentences:
        expect(page.locator(f"#{sentence}")).to_be_visible()
    style = number_style(page, 0)
    assert style["size"] == style["around"], style
    assert style["align"] == "baseline", style
    page.locator("#footnotes .area-restore").click()
    for sentence in sentences:
        expect(page.locator(f"#{sentence}")).to_be_hidden()
    assert not live.outside


def audio_state(page: Page) -> list[Any]:
    found: list[Any] = page.evaluate(
        """() => {
            const audio = document.getElementById('audio');
            const now = document.querySelector('#text .now');
            return [audio.paused, audio.currentTime, now ? now.id : null];
        }"""
    )
    return found


def test_a_click_on_a_number_shows_its_note_in_the_strip_and_leaves_the_audio(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 15: the note shows in the strip; nothing plays and the voice stays where
    it was. It stays until the strip's next group, or a jump, shows another."""
    page = signed_in
    open_notes(page, live, tmp_path)
    a, b, c = notes_of(page)
    wait_shown(page, [])
    before = audio_state(page)
    page.locator(f"#text .note-mark[data-note='{c['block']}']").click()
    wait_shown(page, [c["block"]])
    wait_reading(page, [])
    assert audio_state(page) == before
    assert page.evaluate("() => !document.activeElement?.closest('.note-mark')")
    # at the first note's sentence, its group; a click on another number shows that one
    move_to(page, a["show"][0] + 0.001)
    wait_shown(page, [a["block"]])
    before = audio_state(page)
    page.locator(f"#text .note-mark[data-note='{b['block']}']").click()
    wait_shown(page, [b["block"]])
    assert audio_state(page) == before
    # a jump shows the group of the place it went to
    move_to(page, a["show"][0] + 0.002)
    wait_shown(page, [a["block"]])
    page.locator(f"#text .note-mark[data-note='{b['block']}']").click()
    wait_shown(page, [b["block"]])
    move_to(page, b["show"][0] + 0.001)  # the next group
    wait_shown(page, [b["block"], c["block"]])
    # minimised, the number is text as today: here it stands between two sentences, so a
    # click on it plays nothing, and the strip stays as it is
    page.locator("#footnotes .area-minimise").click()
    before = audio_state(page)
    page.locator(f"#text .note-mark[data-note='{a['block']}']").click()
    frames(page)
    assert audio_state(page) == before
    assert strip_minimised(page)
    assert not live.outside


def test_the_now_bar_the_flags_and_focus_listening_work_while_a_note_is_hidden(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 24: the bar beside the sentence being read and a capture's flag stand
    beside a note's sentence only where the text shows it; Focus listening reads as today."""
    page = signed_in
    open_notes(page, live, tmp_path)
    (a, *_rest) = notes_of(page)
    chunks = chunks_of(page)
    sentence = str(chunks[a["first"]][3])
    move_to(page, chunks[a["first"]][0] + 0.001)
    wait_reading(page, [a["block"]])
    expect(page.locator(f"#{sentence}")).to_have_class(re.compile(r"\bnow\b"))
    bar = page.locator("#now-bar")
    expect(bar).to_be_hidden()  # nothing the text shows is being read
    page.evaluate("() => { document.activeElement?.blur(); }")
    page.keyboard.press("m")  # a mark on the note's sentence, saved at once
    flag = page.locator(f'#capture-flags [data-for="{sentence}"]')
    expect(flag).to_have_count(1)
    expect(flag).to_be_hidden()
    page.locator("#footnotes .area-minimise").click()
    expect(bar).to_be_visible()
    expect(flag).to_be_visible()
    page.locator("#footnotes .area-restore").click()
    expect(bar).to_be_hidden()
    expect(flag).to_be_hidden()
    # Focus listening shows the note's sentence being read, as before
    page.locator("#focus-on").click()
    expect(page.locator("#focus-now")).to_have_text("A short note.")
    expect(page.locator("#focus-bar")).to_be_visible()
    page.locator("#focus-off").click()
    expect(page.locator(f"#{sentence}")).to_be_hidden()
    assert not live.outside


# the boxes of the timeline's capture marks, and of what the strip's bar shows: its name, the
# switch and its words, its buttons
MARKS_AND_BAR = """() => {
    const boxes = (nodes) => [...nodes].map((node) => node.getBoundingClientRect())
        .filter((r) => r.width > 0 && r.height > 0)
        .map((r) => ({ top: r.top, bottom: r.bottom, left: r.left, right: r.right }));
    return {
        marks: boxes(document.querySelectorAll('#capture-ticks rect')),
        bar: boxes(document.querySelectorAll('#footnotes .strip-head h2, '
            + '#footnotes .strip-skip > *, #footnotes .strip-head button')),
    };
}"""


def overlapping(a: dict[str, float], b: dict[str, float]) -> bool:
    return (
        a["left"] < b["right"]
        and b["left"] < a["right"]
        and a["top"] < b["bottom"]
        and b["top"] < a["bottom"]
    )


def test_the_capture_marks_leave_the_minimised_strip_readable(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2468: at 1024 and 1440 px the folded bar stands just above the dock, and the marks
    of the captures above the timeline lie over none of its words, its switch or its button."""
    page = signed_in
    open_notes(page, live, tmp_path, "plain.md", b"# Paper\n\nIt starts here.\n\n" + LONG)
    assert notes_of(page) == []
    assert strip_minimised(page)
    at_sentence(page, 1)
    for _ in range(12):
        page.keyboard.press("m")
        page.keyboard.press("ArrowRight")
    expect(page.locator("#capture-ticks rect")).not_to_have_count(0)
    for size in ({"width": 1440, "height": 900}, {"width": 1024, "height": 768}):
        page.set_viewport_size(size)
        frames(page)
        assert strip_minimised(page)
        bar, dock = box(page, "#footnotes"), box(page, "#dock")
        assert dock["y"] - (bar["y"] + bar["height"]) < 2, (size, bar, dock)  # on the dock
        assert bar["height"] <= 48, (size, bar)
        found = page.evaluate(MARKS_AND_BAR)
        assert found["marks"], size
        assert found["bar"], size
        for mark in found["marks"]:
            for part in found["bar"]:
                assert not overlapping(mark, part), (size, mark, part)


def test_in_forced_colours_the_skip_footnotes_switch_shows_itself(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2468: the strip's switch, shown and minimised, shows its track, knob and state."""
    page = signed_in
    page.emulate_media(forced_colors="active")
    open_notes(page, live, tmp_path)
    assert not strip_minimised(page)
    assert_switches_seen(page, "listen, the strip shown")
    page.locator("#footnotes .area-minimise").click()
    assert strip_minimised(page)
    assert_switches_seen(page, "listen, the strip minimised")
    page.emulate_media(forced_colors="none")
