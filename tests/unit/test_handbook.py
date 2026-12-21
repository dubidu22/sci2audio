"""The handbook's lists, files tables and stats match the code (#2444, #2483).

The handbook (`docs/handbook/`) describes the code in prose a person wrote, so it drifts. The
lists a reader looks things up in, every chapter's files table, and the counts in its stats
are checked here against the code: a change to one of them updates the handbook in the same
PR. Counts that move with nearly every PR (lines, files, test functions, strings, commits,
runs) are not stated there at all.
"""

from __future__ import annotations

import html
import io
import re
import tomllib
from collections import Counter
from pathlib import Path
from typing import get_args

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute

from sci2audio import cli
from sci2audio.app.settings import SILENT_KINDS
from sci2audio.core.document import PLACEHOLDER_KINDS, BlockKind
from sci2audio.core.edits import EditKind
from sci2audio.layout.language import COMMON_WORDS
from sci2audio.textprep.registry import BUILT_IN_STEPS
from sci2audio.textprep.steps import Category, Stage
from sci2audio.voices.kokoro_engine import VOICES
from sci2audio.web import api, instance, pages
from sci2audio.web.i18n import LANGUAGES
from sci2audio.web.models import CaptureIn

ROOT = Path(__file__).parents[2]
HANDBOOK = ROOT / "docs" / "handbook"
SRC = ROOT / "src" / "sci2audio"
THREE_CHOICES = "Say it is skipped or Skip silently or Read as printed"
ALL_CHAPTERS = (
    "top",
    "product",
    "architecture",
    "extraction",
    "layout",
    "text-steps",
    "reading-rules",
    "voices",
    "interface",
    "tests",
    "delivery",
)
MOVING_BAR_UNITS = frozenset({"lines", "functions", "commits", "runs", "rows"})
MOVING_STAT_WORDS = re.compile(
    r"\b(?:lines?|files?|tests?|test functions?|strings?|commits?|pull requests?|"
    r"runs?|regression cases?|decision files?|rule modules?|settings?|public names?)\b",
    re.I,
)
MOVING_PROSE_COUNTS = re.compile(
    r"\b\d[\d,]*\s+(?:lines?\s+of\s+(?:Python|tests|rules|workflow)|test\s+functions?|"
    r"unit\s+test\s+functions?|merged\s+pull\s+requests?|full\s+runs?|"
    r"regression\s+cases?|property\s+tests?|decision\s+files?)\b"
    r"|\b\d[\d,]*\s+commits?\b"
    r"|\bin\s+\d[\d,]*\s+files?\b"
    r"|\b\d[\d,]*\s+files?\s+in\b"
    r"|<small>[^<]*\b\d[\d,]*\s+lines?\b[^<]*</small>",
    re.I,
)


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


# ---- no moving counts anywhere (#2483) -------------------------------------------------


def files_table_entries(name: str) -> set[str]:
    """Every file path listed in `table.grid.files` tables of chapter `name`."""
    entries: set[str] = set()
    for whole in re.findall(r'<table class="grid files">.*?</table>', chapter(name), re.S):
        body = whole.split("</thead>")[1]
        entries.update(
            html.unescape(code) for code in re.findall(r"<tr><td><code>(.*?)</code></td>", body)
        )
    return entries


def cli_commands() -> list[str]:
    env = cli.CliEnv(
        out=io.StringIO(),
        err=io.StringIO(),
        ask=lambda _: "",
        interactive=False,
        live=False,
    )
    parser = cli.build_parser(env)
    subparsers = [
        action
        for action in parser._actions
        if hasattr(action, "choices") and isinstance(action.choices, dict)
    ]
    assert len(subparsers) == 1
    return list(subparsers[0].choices.keys())


def cli_exit_codes() -> list[str]:
    return re.findall(r"^\s+(\d+)\s+", cli.EXIT_CODES_HELP, re.M)


def import_contracts() -> list[dict[str, object]]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return list(data["tool"]["importlinter"]["contracts"])


@pytest.mark.parametrize("name", ALL_CHAPTERS)
def test_no_chapter_has_line_count_bars_or_columns(name: str) -> None:
    page = chapter(name)
    assert "data-bar=" not in page, f"{name} still has data-bar line counts"
    for whole in re.findall(r'<table class="grid files">.*?</table>', page, re.S):
        head = whole.split("</thead>")[0]
        assert "Lines" not in plain(head), f"{name} files table still has a Lines column"
    for unit in re.findall(r'<ul class="bars"[^>]*data-unit="([^"]+)"', page):
        assert unit not in MOVING_BAR_UNITS, f"{name} has a moving bars chart: {unit!r}"


@pytest.mark.parametrize("name", ALL_CHAPTERS)
def test_no_chapter_stats_or_prose_state_moving_counts(name: str) -> None:
    page = chapter(name)
    for label in stats(page):
        assert not MOVING_STAT_WORDS.search(label), f"{name} stat moves with PRs: {label!r}"
    hits = MOVING_PROSE_COUNTS.findall(page)
    assert not hits, f"{name} still states moving counts: {hits}"


# ---- other chapters' stats held to the code (#2483) ------------------------------------


def test_the_overview_figures_are_the_code() -> None:
    en = sum(1 for v in VOICES if not v.id.startswith("dm_"))
    de = sum(1 for v in VOICES if v.id.startswith("dm_"))
    assert stats(chapter("top")) == {
        "input formats": 4,
        "pipeline stages": 5,
        "built-in text steps": len(BUILT_IN_STEPS),
        f"voices: {en} English, {de} German": len(VOICES),
        "interface languages": len(LANGUAGES),
    }


def test_the_product_figures_are_the_code() -> None:
    assert stats(chapter("product")) == {
        "languages": len(LANGUAGES),
        "voices": len(VOICES),
        "commands": len(cli_commands()),
        "exit codes": len(cli_exit_codes()),
    }


def test_the_architecture_figures_are_the_code() -> None:
    contracts = import_contracts()
    layers_contract = next(c for c in contracts if c["type"] == "layers")
    layers = layers_contract["layers"]
    assert isinstance(layers, list)
    stages = [s.strip() for s in str(layers[3]).split("|")]
    assert stats(chapter("architecture")) == {
        "pipeline stages": len(stages),
        "import contracts": len(contracts),
        "block kinds": len(BlockKind),
        "edit kinds": len(EditKind),
    }


def test_the_layout_figures_are_the_code() -> None:
    assert stats(chapter("layout")) == {
        "block kinds": len(BlockKind),
        "placeholder kinds": len(PLACEHOLDER_KINDS),
        "language word lists": len(COMMON_WORDS),
    }


def test_the_reading_rules_figures_are_the_code() -> None:
    assert stats(chapter("reading-rules")) == {
        "spoken languages": len(LANGUAGES),
        "built-in steps": len(BUILT_IN_STEPS),
        "categories": len(Category),
        "edit kinds": len(EditKind),
    }


def test_the_voices_figures_and_bars_are_the_code() -> None:
    assert stats(chapter("voices")) == {
        "voices": len(VOICES),
        "voice packs": len(LANGUAGES),
        "audio formats": 2,
        "subtitle formats": 2,
    }
    bars = re.search(r'<ul class="bars" data-unit="voices">(.*?)</ul>', chapter("voices"), re.S)
    assert bars is not None
    shown = {
        plain(label).split(":")[0]: int(value)
        for value, label in re.findall(r'<li data-v="(\d+)">(.*?)</li>', bars.group(1))
    }
    expected = Counter(v.id[:2] for v in VOICES if not v.id.startswith("dm_"))
    assert shown == dict(expected)


def test_the_delivery_figures_are_the_code() -> None:
    workflows = list((ROOT / ".github" / "workflows").glob("*.yml"))
    assert stats(chapter("delivery")) == {
        "workflows": len(workflows),
        "operating systems": 3,
        "triage labels": 5,
    }


# ---- files tables cover every file of their area (#2483) -------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "architecture",
            {
                p.relative_to(SRC).as_posix()
                for pkg in ("core", "app")
                for p in (SRC / pkg).glob("*.py")
            },
        ),
        (
            "extraction",
            {p.relative_to(SRC).as_posix() for p in (SRC / "extraction").glob("*.py")},
        ),
        ("layout", {p.name for p in (SRC / "layout").glob("*.py")}),
        (
            "text-steps",
            {p.relative_to(SRC).as_posix() for p in (SRC / "textprep").glob("*.py")},
        ),
        (
            "voices",
            {
                p.relative_to(SRC).as_posix()
                for pkg in ("voices", "output")
                for p in (SRC / pkg).glob("*.py")
            },
        ),
        (
            "interface",
            {p.relative_to(SRC).as_posix() for p in (SRC / "web").glob("*.py")}
            | {p.name for p in (SRC / "web" / "templates").glob("*.html")},
        ),
        ("tests", {p.name for p in (SRC / "testing").glob("*.py")}),
        (
            "delivery",
            {p.relative_to(ROOT).as_posix() for p in (ROOT / ".github" / "workflows").glob("*.yml")}
            | {p.relative_to(ROOT).as_posix() for p in (ROOT / ".github" / "scripts").glob("*.py")},
        ),
    ],
)
def test_each_chapters_files_table_lists_every_file_of_its_area(
    name: str, expected: set[str]
) -> None:
    listed = files_table_entries(name)
    missing = sorted(expected - listed)
    assert not missing, f"{name} files table is missing: {missing}"
