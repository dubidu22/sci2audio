"""An audiobook the command line made, in the player (#154): `sci2audio listen` starts a
server that knows the job only by its two folders. Here the first server makes the
audiobook; a second one, started as `listen` starts it, opens it from those folders. The
player plays, the highlight follows, the keyboard reaches the buttons, there is no link to
a document page the second server does not have, and axe finds nothing."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from playwright.sync_api import Browser, Page, Route, expect
from test_player import chunk_id, highlighted, listen_to, make_audiobook
from test_player_figures import FIGURE, figure_pdf, minimise_pane
from web_helpers import make_config

from conftest import Live, at_rest, check_axe, inside, open_side_panel, tab_key
from sci2audio.web import OutsideJob, create_app
from sci2audio.web.audiobook import audiobook_of
from sci2audio.web.launch import bind, uvicorn_config


@contextmanager
def listen_server(tmp_path: Path, job: OutsideJob, live: Live) -> Iterator[tuple[str, str]]:
    """A server as `sci2audio listen` starts it: its own folders, and the one job."""
    sock = bind()
    config = make_config(tmp_path, port=sock.getsockname()[1], outside=(job,))
    app = create_app(config, voice=lambda models_dir: live.voice.source())
    server = uvicorn.Server(uvicorn_config(app))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "the server did not start"
        time.sleep(0.01)
    try:
        yield config.origin, config.start_url
    finally:
        app.state.sci2audio.stopping.set()
        app.state.sci2audio.board.shutdown(5)
        server.should_exit = True
        thread.join(10)
        sock.close()


def test_an_audiobook_from_the_command_line_plays_with_its_text(
    signed_in: Page, live: Live, browser: Browser, tmp_path: Path
) -> None:
    document = make_audiobook(signed_in, live)
    stored = live.state.store.get(document)
    assert stored is not None
    folder = audiobook_of(stored.folder, document, []).recorded_folder
    assert folder is not None
    job = OutsideJob(document, "paper.pdf", stored.folder, folder)
    with listen_server(tmp_path / "listen", job, live) as (origin, start):
        context = browser.new_context()  # its own cookie, as a second server's page has
        page = context.new_page()
        elsewhere: list[str] = []

        def fence(route: Route) -> None:
            if inside(route.request.url, origin):
                route.continue_()
            else:
                elsewhere.append(route.request.url)
                route.abort()

        page.route("**/*", fence)
        page.set_default_timeout(15_000)
        page.goto(start)
        check_axe(page, "start page with a command-line job")
        page.get_by_role("link", name="paper.pdf", exact=True).click()
        page.wait_for_url(f"{origin}/documents/{job.id}/listen")
        expect(page.get_by_role("heading", level=1)).to_have_text("paper.pdf")
        # a command-line audiobook has no Prepare page (#154, #391)
        expect(page.get_by_role("link", name="Prepare")).to_have_count(0)
        expect(page.get_by_role("link", name="Back to the document")).to_have_count(0)
        expect(page.get_by_role("link", name="Back to the library")).to_have_count(1)
        check_axe(page, "listen page of a command-line job")
        page.locator("#listen-title").focus()
        page.keyboard.press(tab_key(page))
        expect(page.locator("#tab-listen")).to_be_focused()
        page.keyboard.press(tab_key(page))
        expect(page.locator("#previous-sentence")).to_be_focused()
        page.keyboard.press(tab_key(page))
        expect(page.locator("#play")).to_be_focused()
        open_side_panel(page)  # the chapters are in it, closed until P or its button (#2302)
        page.locator(".chapter-button").nth(1).focus()
        page.keyboard.press("Enter")
        assert highlighted(page) == chunk_id(page, "Methods")
        page.locator("#play").focus()
        page.keyboard.press("Space")
        page.wait_for_function("() => document.getElementById('audio').currentTime > 0.2")
        page.keyboard.press("Space")
        page.wait_for_function("() => document.getElementById('audio').paused")
        assert highlighted(page) != ""
        context.close()
        assert elsewhere == [], "the page tried to reach something outside its server"


def test_a_command_line_row_that_plays_nothing_leads_to_why_by_keyboard_and_pointer(
    signed_in: Page, live: Live, browser: Browser, tmp_path: Path
) -> None:
    """#1640: a command-line audiobook with its chapters' files deleted plays nothing, so
    its title is no link (#1295); the link after its status, "Why nothing plays", is
    reached with the keyboard and the pointer, is a pointer target 24 px high (WCAG 2.5.8),
    passes axe in English and German, and leads to the Listen page, which says why. Every
    MP3 is deleted since #1296: with one gone, the chapters left play."""
    document = make_audiobook(signed_in, live)
    stored = live.state.store.get(document)
    assert stored is not None
    folder = audiobook_of(stored.folder, document, []).recorded_folder
    assert folder is not None
    for mp3 in folder.glob("*.mp3"):
        mp3.unlink()
    job = OutsideJob(document, "paper.pdf", stored.folder, folder)
    with listen_server(tmp_path / "listen", job, live) as (origin, start):
        context = browser.new_context()
        page = context.new_page()
        elsewhere: list[str] = []

        def fence(route: Route) -> None:
            if inside(route.request.url, origin):
                route.continue_()
            else:
                elsewhere.append(route.request.url)
                route.abort()

        page.route("**/*", fence)
        page.set_default_timeout(15_000)
        page.goto(start)
        row = page.locator(f"#row-{job.id}")
        expect(row.locator("a.title")).to_have_count(0)
        expect(row.locator("span.title")).to_have_text("paper.pdf")
        why = row.get_by_role("link", name="Why nothing plays: paper.pdf", exact=True)
        expect(why).to_have_count(1)
        expect(row.get_by_role("link")).to_have_count(1)
        box = why.bounding_box()
        assert box is not None
        assert box["height"] >= 24, box
        assert box["width"] >= 24, box
        # it stands after the status, in the status's cell
        chip = row.locator(".chip").bounding_box()
        assert chip is not None
        assert box["y"] >= chip["y"] + chip["height"], (chip, box)
        check_axe(page, "start page with a command-line job that plays nothing")
        listen = f"{origin}/documents/{job.id}/listen"
        why.focus()
        page.keyboard.press("Enter")
        page.wait_for_url(listen)
        expect(page.locator("#listen-problem")).to_contain_text("files are no longer in")
        expect(page.get_by_role("link", name="Back to the library")).to_have_count(1)
        check_axe(page, "listen page of a command-line job that plays nothing")
        page.goto(start)
        row.get_by_role("link", name="Why nothing plays").click()
        page.wait_for_url(listen)
        page.goto(f"{origin}/language?language=de&back=/")
        german = row.get_by_role("link", name="Warum nichts abgespielt wird: paper.pdf", exact=True)
        expect(german).to_have_count(1)
        check_axe(page, "de: start page with a command-line job that plays nothing")
        context.close()
        assert elsewhere == [], "the page tried to reach something outside its server"


def test_a_command_line_audiobooks_figure_shows_from_its_file_and_passes_axe(
    signed_in: Page, live: Live, browser: Browser, tmp_path: Path
) -> None:
    """#580: `sci2audio listen` names the file, so the notice box shows the figure's crop,
    with its caption as alt text, rendered from that file; the page passes axe."""
    source = tmp_path / "chart.pdf"
    listen_to(signed_in, live, source, figure_pdf())
    document = signed_in.url.split("/documents/")[1].split("/")[0]
    stored = live.state.store.get(document)
    assert stored is not None
    folder = audiobook_of(stored.folder, document, []).recorded_folder
    assert folder is not None
    job = OutsideJob(document, "chart.pdf", stored.folder, folder, source)
    with listen_server(tmp_path / "listen", job, live) as (origin, start):
        context = browser.new_context()
        page = context.new_page()
        elsewhere: list[str] = []

        def fence(route: Route) -> None:
            if inside(route.request.url, origin):
                route.continue_()
            else:
                elsewhere.append(route.request.url)
                route.abort()

        page.route("**/*", fence)
        page.set_default_timeout(15_000)
        page.goto(start)
        page.goto(f"{origin}/documents/{job.id}/listen")
        at_rest(page)
        minimise_pane(page)  # the figure in the text: the pane stands beside it (#2302)
        figure = page.locator(FIGURE)
        expect(figure).to_have_count(1)
        expect(figure).to_have_attribute("alt", "Figure 1: A chart of things.")
        figure.scroll_into_view_if_needed()
        page.wait_for_function(
            "(s) => { const i = document.querySelector(s); return i.complete"
            " && i.naturalWidth > 0; }",
            arg=FIGURE,
        )
        assert str(source.parent) not in page.content()
        check_axe(page, "listen page of a command-line job with a figure")
        context.close()
        assert elsewhere == [], "the page tried to reach something outside its server"


def test_a_command_line_markdown_files_picture_shows_with_its_alt_text_and_passes_axe(
    signed_in: Page, live: Live, browser: Browser, tmp_path: Path
) -> None:
    """#579: the command line kept the picture the Markdown file names, so the notice box
    shows it with its alt text; the page passes axe in light and dark."""
    from sci2audio.app.pictures import keep_pictures
    from sci2audio.extraction import extract_markdown
    from sci2audio.extraction.cover import png

    source = tmp_path / "paper.md"
    text = (
        "# Paper\n\nThings happen and the chart below shows them.\n\n"
        "![A chart of things](chart.png)\n\nMore text follows the chart here.\n"
    )
    listen_to(signed_in, live, source, text.encode())
    document = signed_in.url.split("/documents/")[1].split("/")[0]
    stored = live.state.store.get(document)
    assert stored is not None
    at_rest(signed_in)
    expect(signed_in.locator("#text .notice")).to_have_count(1)
    expect(signed_in.locator(FIGURE)).to_have_count(0)  # an upload shows none (#579)
    (tmp_path / "chart.png").write_bytes(png(40, 20, b"\x20\x60\xa0" * 800, 120))
    kept = keep_pictures(source, extract_markdown(source), stored.folder)
    assert kept.kept == ("chart.png",)
    folder = audiobook_of(stored.folder, document, []).recorded_folder
    assert folder is not None
    job = OutsideJob(document, "paper.md", stored.folder, folder, source)
    with listen_server(tmp_path / "listen", job, live) as (origin, start):
        context = browser.new_context()
        page = context.new_page()
        elsewhere: list[str] = []

        def fence(route: Route) -> None:
            if inside(route.request.url, origin):
                route.continue_()
            else:
                elsewhere.append(route.request.url)
                route.abort()

        page.route("**/*", fence)
        page.set_default_timeout(15_000)
        page.goto(start)
        page.goto(f"{origin}/documents/{job.id}/listen")
        at_rest(page)
        minimise_pane(page)  # the figure in the text: the pane stands beside it (#2302)
        figure = page.locator(FIGURE)
        expect(figure).to_have_count(1)
        expect(figure).to_have_attribute("alt", "A chart of things")
        figure.scroll_into_view_if_needed()
        page.wait_for_function(
            "(s) => { const i = document.querySelector(s); return i.complete"
            " && i.naturalWidth > 0; }",
            arg=FIGURE,
        )
        assert page.evaluate("(s) => document.querySelector(s).naturalWidth", FIGURE) == 40
        assert str(source.parent) not in page.content()
        check_axe(page, "listen page of a command-line Markdown job with a picture")
        context.close()
        assert elsewhere == [], "the page tried to reach something outside its server"
