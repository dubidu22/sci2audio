"""An EPUB's formula drawn as a formula (#2474, part of #2343).

A display formula an EPUB stores as MathML shows drawn by the browser engine where its text
stood: in its figures pane item, in its notice box while the pane is minimised, in the box of
a formula skipped silently and in the Enlarge window; its text stays folded under "Text found
in the file". The box is named by the item's name and holds the engine's own `math` node;
a formula wider than its box scrolls inside it, and only then takes a Tab stop.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from epub_maker import make_epub
from playwright.sync_api import Page, Response, expect
from test_announce_notes import LISTEN, announcing, said
from test_figures_enlarge import dialog, enlarge
from test_figures_pane import (
    beside,
    frames,
    item_button,
    move_to,
    open_book,
    pause,
    plays_from,
    shows,
    wait_shown,
)
from test_player import highlighted, paused

from conftest import Live, at_rest, check_axe
from sci2audio.app import JobSettings, save_settings
from sci2audio.textprep import Category

BOLD_V = "\U0001d42f"  # what <mi mathvariant="bold">v</mi> is drawn as
WIDE = "".join(f"<msub><mi>a</mi><mn>{n}</mn></msub><mo>+</mo>" for n in range(1, 80))
BODY = (
    "<h1>One</h1><p>The first formula follows here.</p>"
    '<p><math><mfrac><mi>a</mi><mi>b</mi></mfrac><mo>=</mo><mi mathvariant="bold">v</mi>'
    "</math></p>"
    "<p>The second formula follows here.</p>"
    "<p><math><mi>y</mi><mo>=</mo><mn>1</mn><mspace width='2em'/><mtext> (2)</mtext></math></p>"
    "<p>A long formula follows here.</p>"
    # in one row, which no engine breaks: Firefox breaks a formula's own top level at its
    # operators into lines that fit the box, which then has nothing to scroll (#2533)
    f"<p><math><mrow><mi>x</mi><mo>=</mo>{WIDE}<mn>0</mn></mrow></math></p>"
    "<p>The chapter ends here.</p>"
)
METADATA = "<dc:title>{}</dc:title><dc:language>en</dc:language>"
LAYOUT = "/api/v1/player/layout"
# every Content-Security-Policy violation the page meets, from its first script on
CSP = """window.violations = [];
document.addEventListener('securitypolicyviolation',
    (event) => window.violations.push(event.violatedDirective + ' ' + event.blockedURI));"""


def formula_book(title: str = "Formulas") -> bytes:
    return make_epub(BODY, metadata=METADATA.format(title))


def opened(page: Page, live: Live, tmp_path: Path, title: str = "Formulas") -> list[int]:
    """The book's Listen page, watched for CSP violations: its three formulas' blocks."""
    page.add_init_script(CSP)
    open_book(page, live, tmp_path, f"{title}.epub", formula_book(title))
    blocks = [block for _, _, block, _ in shows(page)]
    assert len(blocks) == 3
    return blocks


def fold(page: Page, button: str) -> None:
    """A press of the pane's `minimise` or `restore` button, once the server keeps it: a page
    opened before its answer draws the pane as it was (Firefox and WebKit, #2533)."""
    state = "minimised" if button == "minimise" else "shown"

    def kept(answer: Response) -> bool:
        if urlsplit(answer.url).path != LAYOUT:
            return False
        return json.loads(answer.request.post_data or "{}").get("state") == state

    with page.expect_response(kept):
        page.locator(f"#figures .area-{button}").click()


def show_all(page: Page, blocks: list[int]) -> None:
    move_to(page, shows(page)[-1][0] + 0.2)
    wait_shown(page, list(reversed(blocks)))


def item(page: Page, block: int) -> Any:
    return page.locator(f"#figures-list > li[data-block='{block}']")


# the numerator lies above the denominator, and the fraction has a size: the engine drew it
FRACTION_DRAWN = """(box) => {
    const fraction = box.querySelector('math mfrac');
    if (!fraction) return false;
    const [top, bottom] = [...fraction.children].map((part) => part.getBoundingClientRect());
    return top.height > 0 && bottom.height > 0 && top.bottom <= bottom.top + 1;
}"""


def drawn(box: Any) -> bool:
    return bool(box.evaluate(FRACTION_DRAWN))


def stopped(page: Page) -> None:
    """The voice paused, whether it played or not."""
    if not paused(page):
        pause(page)


def no_violation(page: Page) -> None:
    assert page.evaluate("() => window.violations") == []


def test_the_pane_the_notice_box_and_the_enlarge_window_draw_the_formula(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    first, second, _wide = opened(page, live, tmp_path)
    show_all(page, [first, second, _wide])
    one = item(page, first)
    box = one.locator(".math-box")
    expect(box).to_be_visible()
    assert drawn(box)
    assert BOLD_V in (box.text_content() or "")
    # outside the play button, which keeps its name alone
    expect(one.locator(".pane-play .math-box")).to_have_count(0)
    expect(item_button(page, first)).to_have_accessible_name("Formula Play from here")
    # the text found in the file, folded away
    fold = one.locator("details")
    expect(fold).not_to_have_attribute("open", "")
    expect(fold.locator("summary")).to_have_text("Text found in the file")
    expect(fold.locator(".printed")).to_have_text("a\u2215b = v")
    expect(fold.locator(".printed")).to_be_hidden()
    # a group named after the item holds the engine's own maths node
    for block, name in ((first, "Formula"), (second, "Formula 2")):
        group = item(page, block).get_by_role("group", name=name, exact=True)
        expect(group).to_have_count(1)
        expect(group.get_by_role("math")).to_have_count(1)
    # while the pane is visible the notice box keeps its words alone; minimised, it draws it
    notice = beside(page, first)
    expect(notice.locator(".math-box")).to_be_hidden()
    page.locator("#figures .area-minimise").click()
    expect(notice.locator(".math-box")).to_be_visible()
    assert drawn(notice.locator(".math-box"))
    expect(notice.locator("details")).not_to_have_attribute("open", "")
    page.locator("#figures .area-restore").click()
    # the Enlarge window draws a copy, larger
    enlarge(page, first).click()
    copy = dialog(page).locator(".math-box")
    expect(copy).to_be_visible()
    assert drawn(copy)
    sizes = page.evaluate(
        """(b) => [document.querySelector(`#figures-list > li[data-block='${b}'] math`),
                   document.querySelector('#enlarged math')]
            .map((m) => m.getBoundingClientRect().height)""",
        first,
    )
    assert sizes[1] > sizes[0]
    page.keyboard.press("Escape")
    expect(dialog(page)).to_be_hidden()
    # its name still plays from its place
    stopped(page)
    item_button(page, first).click()
    plays_from(page, shows(page)[0][1])
    stopped(page)
    no_violation(page)
    assert not live.outside


def test_a_click_on_a_formula_in_a_notice_box_plays_from_the_box(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    first, *_ = opened(page, live, tmp_path)
    page.locator("#figures .area-minimise").click()
    notice = beside(page, first)
    stopped(page)
    notice.locator(".math-box math").click()
    chunk = int(notice.get_attribute("data-chunk") or "-1")
    plays_from(page, chunk)
    assert highlighted(page) == notice.get_attribute("id")
    stopped(page)
    no_violation(page)


def test_a_wide_formula_scrolls_in_its_box_and_one_that_fits_is_no_tab_stop(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    first, second, wide = opened(page, live, tmp_path)
    show_all(page, [first, second, wide])
    frames(page)
    # each item was hidden when the page was drawn: measured again once shown
    box = item(page, wide).locator(".math-box")
    expect(box).to_have_attribute("tabindex", "0")
    for fits in (first, second):
        expect(item(page, fits).locator(".math-box")).not_to_have_attribute("tabindex", "0")
    # the arrows scroll the box and leave the voice where it is
    stopped(page)
    where = (
        "() => [document.getElementById('audio').currentTime,"
        " document.querySelector('#text [aria-current=true]')?.id ?? '']"
    )
    before = page.evaluate(where)
    box.focus()
    for _ in range(4):
        page.keyboard.press("ArrowRight")
    page.wait_for_function(
        "(b) => document.querySelector(`#figures-list > li[data-block='${b}'] .math-box`)"
        ".scrollLeft > 0",
        arg=wide,
    )
    assert page.evaluate(where) == before
    assert paused(page)
    # the pane and the text do not move sideways
    assert page.evaluate(
        "() => document.getElementById('figures-list').scrollLeft === 0"
        " && document.scrollingElement.scrollLeft === 0"
    )
    # the copy in the Enlarge window is no tab stop: the window's body scrolls
    enlarge(page, wide).click()
    expect(dialog(page).locator(".math-box")).to_have_count(1)
    expect(dialog(page).locator(".math-box")).not_to_have_attribute("tabindex", "0")
    check_axe(page, "listen, a wide formula enlarged")
    page.keyboard.press("Escape")
    # at 1024 px the pane is a bar and the text draws them, measured there too
    page.set_viewport_size({"width": 1024, "height": 900})
    frames(page)
    expect(beside(page, wide).locator(".math-box")).to_be_visible()
    expect(beside(page, wide).locator(".math-box")).to_have_attribute("tabindex", "0")
    expect(beside(page, first).locator(".math-box")).not_to_have_attribute("tabindex", "0")
    check_axe(page, "listen, formulas in the text, 1024 px")
    page.set_viewport_size({"width": 1280, "height": 900})
    frames(page)
    if page.locator("#figures .area-restore").is_visible():
        page.locator("#figures .area-restore").click()
    expect(box).to_be_visible()
    check_axe(page, "listen, formulas in the pane, 1280 px")
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    at_rest(page)
    show_all(page, [first, second, wide])
    # measured once shown, a frame later: axe run at once met the wide box without its Tab
    # stop (WebKit, #2533)
    frames(page)
    group = item(page, second).get_by_role("group", name="Formel 2", exact=True)
    expect(group.get_by_role("math")).to_have_count(1)
    check_axe(page, "listen, formulas in the pane, de, 1280 px")
    page.set_extra_http_headers({})
    no_violation(page)
    assert not live.outside


def test_an_announced_notice_and_a_card_hold_no_text_of_the_drawn_formula(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    first, *_ = opened(page, live, tmp_path)
    fold(page, "minimise")
    announcing(page, live)
    at_rest(page)
    notice = beside(page, first)
    expect(notice.locator(".math-box")).to_be_visible()
    page.evaluate(LISTEN)
    stopped(page)
    notice.locator("> p").click()
    page.wait_for_function("() => window.said.length > 0")
    stopped(page)
    told = said(page)
    assert told
    assert not any(BOLD_V in each for each in told), told
    assert any("A formula is skipped." in each for each in told), told
    # a card on the notice: its front holds none of it either
    notice.locator("> p").click()
    stopped(page)
    page.keyboard.press("c")
    front = page.locator("#capture-composer blockquote")
    expect(front).to_be_visible()
    assert BOLD_V not in (front.text_content() or "")
    page.keyboard.press("Escape")
    no_violation(page)


def test_skipped_silently_its_box_draws_it_and_read_as_printed_the_text_stays(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    settings = JobSettings(skipped_silently=frozenset({Category.FORMULAS}))
    save_settings(settings, live.config.config_file)
    first, *_ = opened(page, live, tmp_path)
    fold(page, "minimise")
    silent = page.locator(f"#text .notice.silent[data-block='{first}']")
    expect(silent.locator(".math-box")).to_be_visible()
    assert drawn(silent.locator(".math-box"))
    expect(silent.locator("details")).not_to_have_attribute("open", "")
    fold(page, "restore")
    no_violation(page)
    # read as printed: the text keeps its highlighted words as before; the pane draws it
    settings = JobSettings(switched_off=frozenset({Category.FORMULAS}))
    save_settings(settings, live.config.config_file)
    page.goto(live.url)
    blocks = opened(page, live, tmp_path, "Printed")
    expect(page.locator("#text p.block.formula")).to_have_count(3)
    expect(page.locator("#text p.block.formula").first).to_be_visible()
    expect(page.locator("#text .math-box")).to_have_count(0)
    show_all(page, blocks)
    assert drawn(item(page, blocks[0]).locator(".math-box"))
    no_violation(page)
    assert not live.outside


def test_a_formula_in_a_sentence_is_drawn_with_its_number_beside_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The formula is cut out of its sentence, whose words are shown around its notice; its
    number, printed beside it, names it, and "(2)" in the text brings it back (#2479)."""
    page = signed_in
    page.add_init_script(CSP)
    fraction = "<mfrac><mi>a</mi><mi>b</mi></mfrac>"
    display = f'<math display="block">{fraction}</math>'
    body = (
        f"<h1>One</h1><p>The law {display}, where a is the mass.</p>"
        f"<p>{display}<span> (2).</span></p><p>These words stand between.</p>"
        f"<p>{display}</p><p>As Equation (2) shows, it holds here.</p>"
    )
    data = make_epub(body, metadata=METADATA.format("Cut"))
    open_book(page, live, tmp_path, "Cut.epub", data)
    placed = [block for _, _, block, _ in shows(page)]
    first, second, third, again = placed
    assert again == second
    text = page.locator("#text")
    expect(text).to_contain_text("The law")
    expect(text).to_contain_text("where a is the mass.")
    show_all(page, [first, third, second])  # the voice named the second one last
    for block, name in ((first, "Formula"), (second, "Formula 2")):
        expect(item_button(page, block)).to_have_accessible_name(f"{name} Play from here")
        assert drawn(item(page, block).locator(".math-box"))
    page.locator("#figures .area-minimise").click()
    assert drawn(beside(page, second).locator(".math-box"))
    page.locator("#figures .area-restore").click()
    enlarge(page, second).click()
    assert drawn(dialog(page).locator(".math-box"))
    page.keyboard.press("Escape")
    no_violation(page)


def test_the_cells_of_an_equation_table_are_drawn_in_their_rows_and_columns(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Two aligned lines with one number are one formula (#2479): the second "=" stands under
    the first, both sides close to it, and each fraction has its display size."""
    page = signed_in
    page.add_init_script(CSP)
    fraction = "<math><mo>=</mo><mfrac><mi>a</mi><mi>b</mi></mfrac></math>"
    left = "<math><mi>x</mi><mo>+</mo><mi>y</mi></math>"
    row = (
        "<tr><td></td><td class='ltx_align_right'>{}</td><td class='ltx_align_left'>{}</td>"
        "<td></td>{}</tr>"
    )
    rows = row.format(left, fraction, "<td rowspan='2'>(7)</td>") + row.format("", fraction, "")
    body = f"<h1>One</h1><p>We have</p><table>{rows}</table><p>These words end it.</p>"
    data = make_epub(body, metadata=METADATA.format("Aligned"))
    open_book(page, live, tmp_path, "Aligned.epub", data)
    ((_, _, block, _),) = shows(page)
    show_all(page, [block])
    expect(item_button(page, block)).to_have_accessible_name("Formula 7 Play from here")
    box = item(page, block).locator(".math-box")
    assert drawn(box)
    sum_, first, second = box.evaluate(
        """(box) => ['mtr:nth-child(1) mtd:nth-child(1) mrow', 'mtr:nth-child(1) mfrac',
                     'mtr:nth-child(2) mfrac'].map((at) => {
            const {left, right, top, bottom} = box.querySelector(at).getBoundingClientRect();
            return {left, right, top, bottom};
        })"""
    )
    assert abs(first["left"] - second["left"]) < 1
    assert first["bottom"] <= second["top"] + 1
    assert 0 < first["left"] - sum_["right"] < 60
    enlarge(page, block).click()
    assert drawn(dialog(page).locator(".math-box"))
    page.keyboard.press("Escape")
    no_violation(page)
    assert not live.outside
