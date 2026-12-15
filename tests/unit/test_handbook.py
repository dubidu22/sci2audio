"""The handbook's lists of steps, categories, routes and capture kinds are the code's (#2444).

The handbook (`docs/handbook/`) describes the code in prose a person wrote, so it drifts. The
lists a reader looks things up in, and the counts of them in its stats, are checked here
against the code: a change to one of them updates the handbook in the same PR. Counts that
move with nearly every PR (lines, files, tests, strings) are not stated there at all.
"""

from __future__ import annotations

import html
import re
from collections import Counter
from pathlib import Path
from typing import get_args

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute

from sci2audio.app.settings import SILENT_KINDS
from sci2audio.core.edits import EditKind
from sci2audio.textprep.registry import BUILT_IN_STEPS
from sci2audio.textprep.steps import Category, Stage
from sci2audio.web import api, instance, pages
from sci2audio.web.i18n import LANGUAGES
from sci2audio.web.models import CaptureIn

HANDBOOK = Path(__file__).parents[2] / "docs" / "handbook"
THREE_CHOICES = "Say it is skipped or Skip silently or Read as printed"


def chapter(name: str) -> str:
    path = HANDBOOK / "top.html" if name == "top" else HANDBOOK / "sections" / f"{name}.html"
    return path.read_text(encoding="utf-8")


def plain(fragment: str) -> str:
    """The text a reader sees of an HTML fragment, white space folded."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", fragment)).split())


def codes(fragment: str) -> list[str]:
    return [html.unescape(code) for code in re.findall(r"<code>(.*?)</code>", fragment, re.S)]


def table(page: str, header: str) -> list[tuple[str, list[str]]]:
    """The rows of the one table whose head holds `header`: ("group", [its title]) for a
    group row, ("row", [each cell's HTML]) for the others."""
    found = [
        whole
        for whole in re.findall(r"<table[^>]*>.*?</table>", page, re.S)
        if header in whole.split("</thead>")[0]
    ]
    assert len(found) == 1, f"{len(found)} tables have {header!r} in their head"
    body = found[0].split("</thead>")[1]
    rows = []
    for kind, cells in re.findall(r"<tr(?: class=\"(\w+)\")?>(.*?)</tr>", body, re.S):
        found_cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", cells, re.S)
        rows.append(("group", [plain(found_cells[0])]) if kind == "group" else ("row", found_cells))
    return rows


def section(page: str, section_id: str) -> str:
    start = page.index(f'id="{section_id}"')
    return page[start : page.index("</section>", start)]


def stats(page: str) -> dict[str, int]:
    """The chapter's head figures by their label."""
    start = page.index('<header class="ch-head">')
    head = page[start : page.index("</header>", start)]
    return {
        plain(label): int(number.replace(",", ""))
        for number, label in re.findall(r"<li><b>([\d,]+)</b><span>(.*?)</span></li>", head)
    }


def same_route(path: str) -> str:
    """A route's path with its parameters unnamed: the handbook says `{id}` for `{job_id}`."""
    return re.sub(r"\{[^}]*\}", "{}", path)


def routes(router: APIRouter, prefix: str = "") -> Counter[tuple[str, str]]:
    """Each method of each route of `router` with its path, `prefix` taken off."""
    return Counter(
        (method, same_route(route.path.removeprefix(prefix)))
        for route in router.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    )


API_ROUTES = routes(api.router, "/api/v1")
PAGE_ROUTES = routes(pages.router)
CAPTURE_KINDS = get_args(CaptureIn.model_fields["type"].annotation)


def handbook_api_routes() -> dict[str, Counter[tuple[str, str]]]:
    """The API table's routes, by the group they stand in."""
    groups: dict[str, Counter[tuple[str, str]]] = {}
    group = ""
    for kind, cells in table(chapter("interface"), "Path under"):
        if kind == "group":
            group = cells[0]
            groups[group] = Counter()
            continue
        methods, path = plain(cells[0]).split(", "), codes(cells[1])[0]
        groups[group].update((method, same_route(path)) for method in methods)
    return groups


# ---- text steps ------------------------------------------------------------------------


def test_the_step_order_table_is_the_registry() -> None:
    shown, stage = [], ""
    for kind, cells in table(chapter("text-steps"), "Step id"):
        if kind == "group":
            stage = cells[0]
            continue
        shown.append((plain(cells[0]), stage, codes(cells[1])[0], plain(cells[2])))
    assert shown == [
        (str(number), f"{step.stage.value.capitalize()} stage", step.id, step.category.label)
        for number, step in enumerate(BUILT_IN_STEPS, 1)
    ]


def test_the_stage_flow_names_each_stage_in_its_order() -> None:
    flow = section(chapter("text-steps"), "text-steps-order").split("</ol>")[0]
    named = re.findall(r"<li class=\"now\"><b>(\w+) stage</b>", flow)
    assert named == [stage.value.capitalize() for stage in Stage]


def test_the_category_table_is_every_category_by_its_first_step() -> None:
    order = [step.category for step in BUILT_IN_STEPS]
    expected = []
    for category in sorted(Category, key=order.index):
        steps = [step.id for step in BUILT_IN_STEPS if step.category is category]
        default = (
            THREE_CHOICES
            if category in SILENT_KINDS
            else ("on" if category.on_by_default else "off")
        )
        expected.append((category.label, category.value, steps, default))
    shown = [
        (plain(cells[0]), codes(cells[1])[0], codes(cells[2]), plain(cells[3]))
        for _, cells in table(chapter("text-steps"), "Category (as you see it)")
    ]
    assert shown == expected


def test_the_text_steps_figures_are_the_code() -> None:
    assert stats(chapter("text-steps")) == {
        "built-in steps": len(BUILT_IN_STEPS),
        "stages": len(Stage),
        "categories": len(Category),
        "edit kinds": len(EditKind),
    }


def test_the_overview_counts_the_built_in_steps() -> None:
    assert stats(chapter("top"))["built-in text steps"] == len(BUILT_IN_STEPS)


# ---- the interface ---------------------------------------------------------------------


def test_the_api_table_is_every_api_route() -> None:
    shown = sum(handbook_api_routes().values(), Counter())
    assert shown == API_ROUTES, (
        f"missing from the handbook: {sorted(API_ROUTES - shown)}; "
        f"not in the code: {sorted(shown - API_ROUTES)}"
    )


def test_the_api_bars_count_each_group_of_the_table() -> None:
    bars = section(chapter("interface"), "interface-api").split("</ul>")[0]
    shown = [
        (plain(name), int(value))
        for value, name in re.findall(r"<li data-v=\"(\d+)\">(.*?)</li>", bars)
    ]
    groups = handbook_api_routes()
    assert sorted(shown) == sorted((name, sum(found.values())) for name, found in groups.items())


def test_the_page_route_table_is_every_page_route() -> None:
    shown: Counter[tuple[str, str]] = Counter()
    for _, cells in table(chapter("interface"), "<th>Page</th>"):
        methods = re.search(r"\(([A-Z, ]+)\)", plain(cells[0]))
        for path in codes(cells[0]):
            shown.update(
                (method, same_route(path))
                for method in (methods.group(1).split(", ") if methods else ["GET"])
            )
    assert shown == PAGE_ROUTES, (
        f"missing from the handbook: {sorted(PAGE_ROUTES - shown)}; "
        f"not in the code: {sorted(shown - PAGE_ROUTES)}"
    )


@pytest.mark.parametrize("path", sorted({path for _, path in routes(instance.router)}))
def test_the_chapter_names_each_route_a_second_start_asks(path: str) -> None:
    assert f"<code>{path}</code>" in chapter("interface")


def test_the_capture_cards_are_the_capture_kinds() -> None:
    captures = section(chapter("interface"), "interface-captures")
    cards = captures.split('<div class="cards">')[1].split("</div>")[0]
    shown = [plain(name).lower() for name in re.findall(r"<h4>(.*?)</h4>", cards)]
    assert sorted(shown) == sorted(CAPTURE_KINDS)


def test_the_interface_figures_are_the_code() -> None:
    assert stats(chapter("interface")) == {
        "API routes": API_ROUTES.total(),
        "page routes": PAGE_ROUTES.total(),
        "capture kinds": len(CAPTURE_KINDS),
        "interface languages": len(LANGUAGES),
    }
