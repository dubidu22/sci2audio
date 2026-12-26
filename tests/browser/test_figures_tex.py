"""A Markdown file's TeX formula drawn with KaTeX (#2475, part of #2343).

A display formula typed as TeX (`$$ ... $$`) that layout calls a FORMULA shows drawn where
its TeX stood: in its figures pane item, in its notice box while the pane is minimised, in
the box of a formula skipped silently and in the Enlarge window; the TeX moves under "Text
found in the file". KaTeX ships with the app, so nothing leaves the test server, and the
CSP stays as it is. TeX KaTeX cannot draw, or may not (a link, a picture), stays as today,
and so does the page when KaTeX's script does not load.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import Page, Route, expect
from test_announce_notes import LISTEN, announcing, said
from test_figures_enlarge import dialog, enlarge
from test_figures_formulas import CSP, fold, item, no_violation, stopped
from test_figures_pane import beside, frames, item_button, move_to, open_book, plays_from, shows
from test_figures_pane import wait_shown as wait_items
from test_listen_growing import making, open_listen

from conftest import Live, at_rest, check_axe
from sci2audio.app import JobSettings, save_settings
from sci2audio.textprep import Category

WIDE = " + ".join(f"a_{{{n}}}" for n in range(1, 60))
FORMULAS = [
    "\\frac{a}{b} = \\mathbf{v} + \\mathbb{R}",
    "\\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix} + \\boxed{x} + \\cancel{y}",
    "f(x) = \\begin{cases} 1 & x > 0 \\\\ 0 & \\text{else} \\end{cases}"
    " \\quad \\begin{aligned} a &= b \\\\ c &= d \\end{aligned}",
    "\\vec{v} = a % note\n+ c",
    "\\label{eq:1} x = 1",
    "\\begin{align} a &= b \\\\ c &= d \\end{align}",
    "\\begin{equation} e = mc^2 \\end{equation}",
    f"x = {WIDE} \\tag{{3}}",
]
KEPT = [
    "\\frac{a",
    "\\mycommand{x}",
    "\\href{javascript:alert(1)}{x}",
    "\\includegraphics{picture.png}",
    "x" + "+x" * 5000,  # 10,001 characters: not tried
]
SCRIPT = "**/static/katex/katex.min.js"


def markdown(title: str, formulas: list[str]) -> bytes:
    text = f"# {title}\n\n"
    for n, tex in enumerate(formulas, 1):
        text += f"Formula number {n} follows here.\n\n$$\n{tex}\n$$\n\n"
    return (text + "The chapter ends here.\n").encode()


def opened(page: Page, live: Live, tmp_path: Path, title: str, formulas: list[str]) -> list[int]:
    """The file's Listen page, watched for CSP violations: its formulas' blocks."""
    page.add_init_script(CSP)
    open_book(page, live, tmp_path, f"{title}.md", markdown(title, formulas))
    blocks = [block for _, _, block, _ in shows(page)]
    assert len(blocks) == len(formulas)
    return blocks


def show_all(page: Page, blocks: list[int]) -> None:
    move_to(page, shows(page)[-1][0] + 0.2)
    wait_items(page, list(reversed(blocks)))


def drawn(box: Any) -> dict[str, Any]:
    """What KaTeX drew in a box: its MathML elements' names and the drawing's size."""
    found: dict[str, Any] = box.evaluate(
        """(box) => {
            const html = box.querySelector('.katex-html');
            const rect = html ? html.getBoundingClientRect() : { width: 0, height: 0 };
            return {
                maths: box.querySelectorAll('math').length,
                elements: [...box.querySelectorAll('.katex-mathml math *')].map((e) =>
                    [e.localName, e.getAttribute('mathvariant'), e.getAttribute('notation')]
                        .filter(Boolean).join(':')),
                width: rect.width,
                height: rect.height,
                red: box.querySelector('.katex-error') !== null,
            };
        }"""
    )
    return found


def folded(where: Any, tex: str) -> None:
    """The TeX as the file holds it (white space folded), under "Text found in the file"."""
    fold = where.locator("details")
    expect(fold).to_be_attached()
    expect(fold).not_to_have_attribute("open", "")
    expect(fold.locator("summary")).to_have_text("Text found in the file")
    expect(fold.locator(".printed")).to_have_text(" ".join(tex.split()))
    expect(fold.locator(".printed")).to_be_hidden()


def test_the_pane_the_notice_box_and_the_enlarge_window_draw_the_tex(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    blocks = opened(page, live, tmp_path, "Drawn", FORMULAS)
    show_all(page, blocks)
    frames(page)
    wanted = [
        {"mfrac", "mi:bold", "mi:double-struck"},
        {"mtable", "menclose:box", "menclose:updiagonalstrike"},
        {"mtable"},
        {"mover"},
        set(),
        {"mtable"},
        set(),
        set(),
    ]
    for block, tex, elements in zip(blocks, FORMULAS, wanted, strict=True):
        box = item(page, block).locator(".math-box")
        expect(box).to_be_visible()
        found = drawn(box)
        assert found["maths"] == 1, (tex, found)
        assert found["width"] > 0, (tex, found)
        assert found["height"] > 0, (tex, found)
        assert elements <= set(found["elements"]), (tex, found["elements"])
        assert not found["red"]
        folded(item(page, block), tex)
        # outside the item's play button, which keeps its name alone
        expect(item(page, block).locator(".pane-play .math-box")).to_have_count(0)
    # a % comment ends where its line ends: the c is drawn; \label prints nothing
    comment = item(page, blocks[3]).locator(".katex-mathml annotation")
    assert " ".join((comment.text_content() or "").split()) == " ".join(FORMULAS[3].split())
    assert "c" in (item(page, blocks[3]).locator(".katex-html").text_content() or "")
    label = item(page, blocks[4]).locator(".katex-html").text_content() or ""
    assert "eq" not in label
    assert "1" in label
    # a group named after the item holds one maths node
    for block, name in ((blocks[0], "Formula"), (blocks[7], "Formula 3")):
        group = item(page, block).get_by_role("group", name=name, exact=True)
        expect(group).to_have_count(1)
        expect(group.get_by_role("math")).to_have_count(1)
    expect(item_button(page, blocks[0])).to_have_accessible_name("Formula Play from here")
    # while the pane is visible the notice box keeps its words alone; minimised, it draws it
    notice = beside(page, blocks[0])
    expect(notice.locator(".math-box")).to_be_hidden()
    page.locator("#figures .area-minimise").click()
    expect(notice.locator(".math-box")).to_be_visible()
    assert drawn(notice.locator(".math-box"))["width"] > 0
    folded(notice, FORMULAS[0])
    # a box is measured a frame after it shows: axe run at once met the wide one without its
    # Tab stop (WebKit, #2533)
    frames(page)
    check_axe(page, "listen, TeX drawn in the text, 1280 px")
    page.locator("#figures .area-restore").click()
    # the Enlarge window draws a copy, larger
    enlarge(page, blocks[1]).click()
    copy = dialog(page).locator(".math-box")
    expect(copy).to_be_visible()
    found = drawn(copy)
    assert {"mtable", "menclose:box"} <= set(found["elements"])
    assert found["height"] > drawn(item(page, blocks[1]).locator(".math-box"))["height"]
    page.keyboard.press("Escape")
    expect(dialog(page)).to_be_hidden()
    check_axe(page, "listen, TeX drawn in the pane, 1280 px")
    # its name still plays from its place
    stopped(page)
    item_button(page, blocks[0]).click()
    plays_from(page, shows(page)[0][1])
    stopped(page)
    no_violation(page)
    # in German too
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    at_rest(page)
    show_all(page, blocks)
    frames(page)
    group = item(page, blocks[7]).get_by_role("group", name="Formel 3", exact=True)
    expect(group.get_by_role("math")).to_have_count(1)
    summary = item(page, blocks[0]).locator("details summary")
    expect(summary).to_have_text("In der Datei gefundener Text")
    check_axe(page, "listen, TeX drawn in the pane, de, 1280 px")
    page.set_extra_http_headers({})
    no_violation(page)
    assert not live.outside


def test_the_arrow_of_vec_is_drawn_without_a_csp_violation(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    blocks = opened(page, live, tmp_path, "Drawn", FORMULAS)
    show_all(page, blocks)
    arrow = (
        "(box) => Math.max(0, ...[...box.querySelectorAll('svg')]"
        ".map((s) => s.getBoundingClientRect().width))"
    )
    vector = item(page, blocks[3]).locator(".math-box")
    assert vector.evaluate(arrow) > 0
    enlarge(page, blocks[3]).click()
    assert dialog(page).locator(".math-box").evaluate(arrow) > 0
    page.keyboard.press("Escape")
    no_violation(page)


def test_align_and_equation_show_no_number_the_file_does_not_hold(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    blocks = opened(page, live, tmp_path, "Drawn", FORMULAS)
    show_all(page, blocks)
    contents = page.evaluate(
        """(blocks) => blocks.flatMap((b) => [...document.querySelectorAll(
                `#figures-list > li[data-block='${b}'] .math-box .eqn-num,`
                + ` #figures-list > li[data-block='${b}'] .math-box .mml-eqn-num`)]
            .map((e) => getComputedStyle(e, '::before').content))""",
        blocks[5:7],
    )
    assert contents, "KaTeX numbered nothing: the test meets no number to hide"
    assert set(contents) == {"none"}, contents


def test_a_tag_follows_a_wide_formula_in_a_narrow_pane_which_scrolls_in_its_box(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    blocks = opened(page, live, tmp_path, "Drawn", FORMULAS)
    page.set_viewport_size({"width": 1280, "height": 900})
    show_all(page, blocks)
    frames(page)
    pane = "() => getComputedStyle(document.querySelector('.listen')).getPropertyValue('--pane')"
    assert page.evaluate(pane).strip() == "320px"  # the pane's width at 1280 px
    box = item(page, blocks[7]).locator(".math-box")
    expect(box).to_have_attribute("tabindex", "0")
    where = box.evaluate(
        """(box) => {
            const tag = box.querySelector('.katex-tag');
            const bases = [...box.querySelectorAll('.katex-html .katex-base')]
                .filter((base) => !base.closest('.katex-tag'));
            return { tag: tag.getBoundingClientRect().left,
                     end: Math.max(...bases.map((b) => b.getBoundingClientRect().right)),
                     text: tag.textContent,
                     wide: box.scrollWidth > box.clientWidth };
        }"""
    )
    assert where["text"] == "(3)"
    assert where["wide"]
    assert where["end"] > 0, where
    assert where["tag"] >= where["end"], where
    # the arrows scroll the box, not the pane
    stopped(page)
    box.focus()
    for _ in range(4):
        page.keyboard.press("ArrowRight")
    page.wait_for_function(
        "(b) => document.querySelector(`#figures-list > li[data-block='${b}'] .math-box`)"
        ".scrollLeft > 0",
        arg=blocks[7],
    )
    assert page.evaluate("() => document.getElementById('figures-list').scrollLeft === 0")
    for fits in blocks[:3]:
        expect(item(page, fits).locator(".math-box")).not_to_have_attribute("tabindex", "0")


def test_tex_that_cannot_or_may_not_be_drawn_stays_text(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    blocks = opened(page, live, tmp_path, "Kept", KEPT)
    show_all(page, blocks)
    for block, tex in zip(blocks, KEPT, strict=True):
        one = item(page, block)
        expect(one.locator(".math-box")).to_be_hidden()
        expect(one.locator(".math-box .katex")).to_have_count(0)
        expect(one.locator("details")).to_be_hidden()
        printed = one.locator("p.printed")
        expect(printed).to_be_visible()
        assert printed.text_content() == tex
    # no link, no picture, nothing red, anywhere
    expect(page.locator(".math-box a, .math-box img, .katex-error")).to_have_count(0)
    page.locator("#figures .area-minimise").click()
    expect(page.locator("#text .math-box:visible")).to_have_count(0)
    page.locator("#figures .area-restore").click()
    check_axe(page, "listen, TeX kept as text")
    no_violation(page)
    assert not live.outside


def test_with_katex_blocked_the_page_shows_the_tex_and_the_player_works(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in

    def blocked(route: Route) -> None:
        route.abort()

    page.route(SCRIPT, blocked)
    blocks = opened(page, live, tmp_path, "Blocked", FORMULAS[:2])
    show_all(page, blocks)
    first = item(page, blocks[0])
    expect(first.locator(".math-box")).to_be_hidden()
    expect(first.locator("p.printed")).to_have_text(FORMULAS[0])
    expect(first.locator("p.printed")).to_be_visible()
    stopped(page)
    item_button(page, blocks[0]).click()
    plays_from(page, shows(page)[0][1])
    stopped(page)
    page.unroute(SCRIPT)


def test_skipped_silently_its_box_draws_the_tex(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    settings = JobSettings(skipped_silently=frozenset({Category.FORMULAS}))
    save_settings(settings, live.config.config_file)
    blocks = opened(page, live, tmp_path, "Silent", FORMULAS[:2])
    page.locator("#figures .area-minimise").click()
    silent = page.locator(f"#text .notice.silent[data-block='{blocks[0]}']")
    expect(silent.locator(".math-box")).to_be_visible()
    found = drawn(silent.locator(".math-box"))
    assert "mfrac" in found["elements"]
    assert found["width"] > 0
    folded(silent, FORMULAS[0])
    check_axe(page, "listen, TeX drawn in a silent box")
    no_violation(page)


def test_a_card_and_an_announced_notice_hold_no_text_of_the_drawn_formula(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    blocks = opened(page, live, tmp_path, "Card", ["\\mathrm{Zebra} + \\mathrm{Quokka}"])
    fold(page, "minimise")
    announcing(page, live)
    at_rest(page)
    notice = beside(page, blocks[0])
    expect(notice.locator(".math-box")).to_be_visible()
    page.evaluate(LISTEN)
    stopped(page)
    notice.locator("> p").click()
    page.wait_for_function("() => window.said.length > 0")
    stopped(page)
    told = said(page)
    assert told
    assert not any("ZebraQuokka" in each or "Zebra+Quokka" in each for each in told), told
    notice.locator("> p").click()
    stopped(page)
    page.keyboard.press("c")
    front = page.locator("#capture-composer blockquote")
    expect(front).to_be_visible()
    text = (front.text_content() or "").replace(" ", "")
    assert "Zebra+Quokka" not in text, text
    assert "ZebraQuokka" not in text, text
    page.keyboard.press("Escape")
    no_violation(page)


def test_a_chapter_added_while_the_book_grows_has_its_tex_drawn(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    data = (
        b"# One\n\nWords of the first chapter.\n\n# Two\n\nThe formula follows here.\n\n"
        b"$$\n\\frac{a}{b} = c\n$$\n\nMore words.\n\n# Three\n\nIt worked well.\n"
    )
    paper = {"name": "notes.md", "mimeType": "text/markdown", "buffer": data}
    with making(page, live, 2, paper) as hold:
        page.set_viewport_size({"width": 1280, "height": 900})
        page.add_init_script(CSP)
        open_listen(page)
        expect(page.locator("#text .math-box")).to_have_count(0)
        hold.gate.set()
        expect(page.locator(".chapter-button")).to_have_count(3, timeout=60_000)
        pane = page.locator("#figures-list .math-box")
        expect(pane).to_have_count(1)
        expect(pane.locator(".katex")).to_have_count(1)
        assert pane.evaluate("(box) => !box.hidden")  # drawn, its item waits for its event
        assert "mfrac" in drawn(pane)["elements"]
        text = page.locator("#chapter-1 .math-box")
        expect(text.locator(".katex")).to_have_count(1)
        folded(page.locator("#figures-list > li"), "\\frac{a}{b} = c")
    no_violation(page)
    assert not live.outside


# WebKit on Linux can list a stylesheet's faces in `document.fonts` only after its load event
FACES_LISTED_LATE = """(() => {
  const fonts = document.fonts, listed = fonts[Symbol.iterator].bind(fonts);
  let ready = false;
  addEventListener('load', () => setTimeout(() => { ready = true; }, 300));
  fonts[Symbol.iterator] = () => (ready ? listed() : [][Symbol.iterator]());
})()"""


@pytest.mark.parametrize(("late", "listed_late"), [(0, False), (0.3, False), (0, True)])  # s
def test_katex_fonts_are_in_before_any_formula_is_shown(
    signed_in: Page,
    live: Live,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    late: float,
    listed_late: bool,
) -> None:
    """A formula's item waits hidden for the voice; its fonts asked for only then reflowed
    the pane under a listener who had scrolled it (the 2 px of the CI run of PR 2530). Also
    when KaTeX's stylesheet comes late: WebKit then runs player.js before it (#2646)."""
    page = signed_in
    serve = StaticFiles.get_response

    async def late_sheet(self: StaticFiles, path: str, scope: Any) -> Any:
        if path.endswith("katex.min.css"):
            await asyncio.sleep(late)
        return await serve(self, path, scope)

    monkeypatch.setattr(StaticFiles, "get_response", late_sheet)
    if listed_late:
        page.add_init_script(FACES_LISTED_LATE)
    opened(page, live, tmp_path, "Fonts", FORMULAS[:1])
    page.wait_for_function(
        """() => {
            const faces = [...document.fonts]
                .filter((face) => face.family.replace(/["']/g, '').startsWith('KaTeX_'));
            return faces.length === 20 && faces.every((face) => face.status === 'loaded');
        }"""
    )
    expect(page.locator("#figures-list > li:not([hidden])")).to_have_count(0)
    assert not live.outside
