"""The judging part of the ZAP baseline scan (#12; D-367 to D-369): which alerts fail, which
an accepted entry covers, what counts as never scanned, and the accepted list's format.
The scan itself needs Docker and runs in `.github/workflows/zap.yml`."""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "zap_scan.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("zap_scan", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["zap_scan"] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


zap = _load()

GOOD = """
[[accepted]]
rule = 10031
risk = "Low"
url = '/documents/[0-9a-f]{16}\\?category=.*'
reason = "Jinja2 escapes the value and CSP forbids inline script."
decision = "D-368"
"""


def alert(
    rule: int = 10031, risk: str = "Low", url: str = "/documents/0123456789abcdef?category=x"
):
    return zap.Alert(rule=rule, name="a rule", risk=risk, url=url)


def accepted(tmp_path: Path, text: str = GOOD) -> tuple:
    path = tmp_path / "accepted.toml"
    path.write_text(text, encoding="utf-8")
    return zap.load_accepted(path)


# --- judging -------------------------------------------------------------------------------


@pytest.mark.parametrize("risk", ["High", "Medium"])
def test_high_and_medium_always_fail(tmp_path: Path, risk: str) -> None:
    verdict = zap.judge([alert(risk=risk)], accepted(tmp_path))
    assert not verdict.passed
    assert [a.risk for a in verdict.failing] == [risk]


def test_a_low_alert_fails_unless_accepted(tmp_path: Path) -> None:
    assert not zap.judge([alert()], ()).passed
    verdict = zap.judge([alert()], accepted(tmp_path))
    assert verdict.passed
    assert [(a.rule, e.decision) for a, e in verdict.accepted] == [(10031, "D-368")]
    assert verdict.stale == []


def test_informational_never_fails() -> None:
    verdict = zap.judge([alert(risk="Informational")], ())
    assert verdict.passed
    assert len(verdict.informational) == 1


@pytest.mark.parametrize(
    "other",
    [
        alert(rule=10032),  # another rule
        alert(url="/documents/0123456789abcdef"),  # the pattern must match in full
        alert(url="/privacy?category=x"),  # another page
    ],
)
def test_an_entry_covers_only_its_rule_and_urls(tmp_path: Path, other) -> None:
    verdict = zap.judge([other], accepted(tmp_path))
    assert verdict.failing == [other]


def test_an_entry_that_matched_nothing_is_stale_but_does_not_fail(tmp_path: Path) -> None:
    verdict = zap.judge([], accepted(tmp_path))
    assert verdict.passed
    assert [e.rule for e in verdict.stale] == [10031]
    text = zap.summary(verdict, image="zap", origin="127.0.0.1", messages=3, when="now")
    assert "matched nothing" in text


def test_the_same_alert_twice_is_counted_once() -> None:
    verdict = zap.judge([alert(risk="High"), alert(risk="High")], ())
    assert len(verdict.failing) == 1


def test_failures_come_highest_risk_first() -> None:
    verdict = zap.judge([alert(risk="Low"), alert(risk="High"), alert(risk="Medium")], ())
    assert [a.risk for a in verdict.failing] == ["High", "Medium", "Low"]


def test_gaps_fail_the_scan_even_without_alerts() -> None:
    verdict = zap.judge([], (), ["GET /voice was never scanned"])
    assert not verdict.passed
    text = zap.summary(verdict, image="zap", origin="127.0.0.1", messages=0, when="now")
    assert "**Failed.**" in text
    assert "GET /voice was never scanned" in text


def test_the_summary_lists_each_kind() -> None:
    verdict = zap.judge([alert(risk="Medium"), alert(rule=10027, risk="Informational")], ())
    text = zap.summary(verdict, image="zap@sha256:x", origin="127.0.0.1", messages=9, when="now")
    assert text.startswith("# ZAP baseline scan\n\n**Failed.**")
    assert "| Medium | 10031 a rule | GET `/documents/0123456789abcdef?category=x` |" in text
    assert "| Informational | 10027 a rule |" in text
    assert "9 requests" in text


# --- alerts from ZAP --------------------------------------------------------------------------


def test_an_alert_from_zap_drops_the_origin() -> None:
    raw = {
        "pluginId": "10021",
        "name": "X-Content-Type-Options Header Missing",
        "risk": "Low",
        "url": "http://127.0.0.1:51234/static/app.js?v=1",
        "method": "GET",
        "param": "x-content-type-options",
        "evidence": "",
    }
    found = zap.Alert.from_zap(raw)
    assert (found.rule, found.risk, found.url) == (10021, "Low", "/static/app.js?v=1")


def test_an_alert_with_an_unknown_risk_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown risk"):
        zap.Alert.from_zap({"pluginId": "1", "risk": "Critical", "url": "http://x/"})


# --- the accepted list ------------------------------------------------------------------------


def test_the_list_in_the_repository_loads() -> None:
    zap.load_accepted(zap.ACCEPTED)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (GOOD.replace('risk = "Low"', 'risk = "Medium"'), "only Low alerts can be accepted"),
        (GOOD.replace('risk = "Low"', 'risk = "High"'), "only Low alerts can be accepted"),
        (GOOD.replace('decision = "D-368"', 'decision = "soon"'), "decision must look like"),
        (GOOD.replace('decision = "D-368"\n', ""), "missing \\['decision'\\]"),
        (GOOD + 'note = "x"\n', "unknown \\['note'\\]"),
        (GOOD.replace("Jinja2 escapes the value and CSP forbids inline script.", "fine"), "why"),
        (GOOD.replace("rule = 10031", 'rule = "10031"'), "ZAP rule number"),
        (GOOD.replace("rule = 10031", "rule = true"), "ZAP rule number"),
        (GOOD.replace("[0-9a-f]", "[0-9a-f"), "not a regular expression"),
        ("[other]\nx = 1\n", "unknown table"),
        ("accepted = 3\n", "array of tables"),
        ("[[accepted]\n", "accepted.toml"),
    ],
)
def test_a_bad_list_is_refused_with_a_clear_message(
    tmp_path: Path, text: str, message: str
) -> None:
    with pytest.raises(zap.AcceptedListError, match=message):
        accepted(tmp_path, text)


def test_a_missing_list_is_refused(tmp_path: Path) -> None:
    with pytest.raises(zap.AcceptedListError, match=r"no-such\.toml"):
        zap.load_accepted(tmp_path / "no-such.toml")


def test_a_broken_list_stops_the_script_before_anything_starts(tmp_path: Path) -> None:
    path = tmp_path / "accepted.toml"
    path.write_text(GOOD.replace('"Low"', '"High"'), encoding="utf-8")
    assert zap.main(["--accepted", str(path), "--out", str(tmp_path / "out")]) == 2
    assert not (tmp_path / "out").exists()


# --- coverage ---------------------------------------------------------------------------------


def route(template: str, *, page: bool = False, method: str = "GET"):
    pattern = re.compile(re.sub(r"\{[^}]+\}", "[^/]+", template))
    return zap.Route(method, template, pattern, page)


EVERYTHING_ELSE = [
    zap.Seen("GET", "/start", 303, None),
    zap.Seen("GET", "/", 401, "en"),
    zap.Seen("GET", "/", 401, "de"),
    zap.Seen("GET", "/", 421, None),
]


def test_nothing_missing_when_every_route_and_language_was_seen() -> None:
    routes = [route("/voice", page=True), route("/api/v1/jobs/{job_id}", method="POST")]
    seen = [
        zap.Seen("GET", "/voice", 200, "en"),
        zap.Seen("GET", "/voice", 200, "de"),
        zap.Seen("POST", "/api/v1/jobs/abc", 202, None),
        *EVERYTHING_ELSE,
    ]
    assert zap.gaps_in(routes, seen) == []


def test_a_route_never_requested_is_a_gap() -> None:
    routes = [route("/api/v1/voices"), route("/api/v1/voices", method="POST")]
    seen = [zap.Seen("GET", "/api/v1/voices", 200, None), *EVERYTHING_ELSE]
    assert zap.gaps_in(routes, seen) == ["POST /api/v1/voices was never scanned"]


def test_a_page_seen_in_one_language_only_is_a_gap() -> None:
    seen = [zap.Seen("GET", "/privacy", 200, "en"), *EVERYTHING_ELSE]
    assert zap.gaps_in([route("/privacy", page=True)], seen) == [
        "GET /privacy was not seen in 'de'"
    ]


def test_the_middlewares_own_answers_must_be_seen() -> None:
    assert zap.gaps_in([], []) == [
        "the start link (303 with the cookie) was never scanned",
        "the 401 page in English was never scanned",
        "the 401 page in German was never scanned",
        "the 421 answer to a wrong Host was never scanned",
    ]


def test_every_route_of_the_app_is_listed(tmp_path: Path) -> None:
    from web_helpers import app_and_config

    app, _ = app_and_config(tmp_path)
    routes = {(r.method, r.template): r.page for r in zap.routes_of(app)}
    assert routes[("GET", "/documents/{document_id}/listen")] is True
    assert routes[("GET", "/privacy")] is True
    assert routes[("GET", "/language")] is False  # a redirect, not a page
    assert routes[("GET", "/appearance")] is False
    assert routes[("GET", "/layout")] is False  # Settings' Layout section (#2321)
    assert routes[("POST", "/api/v1/documents")] is False
    assert routes[("DELETE", "/api/v1/documents/{document_id}/chunks")] is False
    assert ("GET", "/static/…") in routes
    # what a second start asks (#641): not in the API document, but scanned like every route
    assert routes[("GET", "/instance")] is False
    assert routes[("POST", "/instance/show")] is False
    assert routes[("POST", "/instance/open")] is False  # a file handed to a second start (#640)
    assert not any(method == "HEAD" for method, _ in routes)
    pages = {template for (method, template), page in routes.items() if page}
    assert pages == {
        "/",
        "/documents/{document_id}",
        "/jobs/{job_id}",
        "/documents/{document_id}/listen",
        "/voice",
        "/privacy",
        "/settings",
        "/captures",  # every document's captures (#398)
        "/quit",  # a page only when launched as "browser" (#215)
    }
    assert len(routes) >= 25  # every API route too (29 on 13 Nov 2026)


def test_a_message_from_zap_becomes_what_was_seen() -> None:
    message = {
        "requestHeader": "GET http://127.0.0.1:5/documents/x?y=1 HTTP/1.1\r\nHost: 127.0.0.1:5\r\n",
        "responseHeader": "HTTP/1.1 404 Not Found\r\ncontent-type: text/html\r\n",
        "responseBody": '<!doctype html>\n<html lang="de">\n<head>',
    }
    assert zap._seen(message) == zap.Seen("GET", "/documents/x", 404, "de")


# --- what counts as scanned, how a failed run exits, the notes, the walk ---------------------


def test_refusals_never_count_as_a_route_scanned() -> None:
    """The 401 pages and the spider's refused POSTs must not stand in for real answers."""
    routes = [
        zap.Route("GET", "/", re.compile("/"), True),
        zap.Route("POST", "/api/v1/documents", re.compile("/api/v1/documents"), False),
    ]
    seen = [*EVERYTHING_ELSE, zap.Seen("POST", "/api/v1/documents", 403, None)]
    assert zap.gaps_in(routes, seen) == [
        "GET / was never scanned",
        "POST /api/v1/documents was never scanned",
    ]


def test_expected_errors_still_count_as_scanned() -> None:
    """The "not found" page and a cancel of a job that has ended are real answers."""
    routes = [
        route("/documents/{document_id}", page=True),
        route("/api/v1/jobs/{job_id}/cancel", method="POST"),
    ]
    seen = [
        zap.Seen("GET", "/documents/0000000000000000", 404, "en"),
        zap.Seen("GET", "/documents/0000000000000000", 404, "de"),
        zap.Seen("POST", "/api/v1/jobs/x-audio-2/cancel", 409, None),
        *EVERYTHING_ELSE,
    ]
    assert zap.gaps_in(routes, seen) == []


STOPPED: list[str] = []


class FailingZap:
    """A ZAP whose start fails; records in STOPPED whether it was stopped."""

    def __init__(self, image: str, port: int) -> None:
        self.proxy = "http://127.0.0.1:1"

    def start(self) -> None:
        raise RuntimeError("ZAP did not start within 180 s")

    def stop(self) -> None:
        STOPPED.append("stopped")

    def logs(self) -> str:
        return ""


def test_a_zap_that_does_not_start_is_stopped_and_exits_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import contextlib
    from types import SimpleNamespace

    @contextlib.contextmanager
    def server(work: Path):
        yield None, SimpleNamespace(origin="http://127.0.0.1:2", port=2), None

    STOPPED.clear()
    monkeypatch.setattr(zap, "Zap", FailingZap)
    monkeypatch.setattr(zap, "local_server", server)
    monkeypatch.setattr(zap.shutil, "which", lambda name: "/usr/bin/docker")
    assert zap.main(["--out", str(tmp_path / "out")]) == 2
    assert STOPPED == ["stopped"]


@pytest.mark.parametrize(
    "error",
    [
        subprocess.CalledProcessError(125, ["docker", "run"]),
        RuntimeError("the server did not start"),
        OSError("no space left"),
        zap.WalkError("GET /voice answered 500"),
    ],
)
def test_could_not_run_exits_2_not_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def broken(*args: object) -> int:
        raise error

    monkeypatch.setattr(zap, "run", broken)
    assert zap.main(["--out", str(tmp_path)]) == 2


NOTES = """
[[informational]]
rule = 10027
reason = "Plain code comments that name nothing secret."
decision = "D-367"
"""


def test_informational_alerts_carry_their_explanation(tmp_path: Path) -> None:
    path = tmp_path / "accepted.toml"
    path.write_text(GOOD + NOTES, encoding="utf-8")
    notes = zap.load_notes(path)
    assert len(zap.load_accepted(path)) == 1
    verdict = zap.judge(
        [alert(rule=10027, risk="Informational"), alert(rule=10109, risk="Informational")], ()
    )
    text = zap.summary(verdict, image="z", origin="127.0.0.1", messages=1, when="now", notes=notes)
    assert "| D-367: Plain code comments that name nothing secret. |" in text
    assert (
        "| 10109 a rule | GET `/documents/0123456789abcdef?category=x` | not yet explained |"
        in text
    )
    assert verdict.passed  # never fails, explained or not


def test_the_notes_in_the_repository_explain_todays_rules() -> None:
    notes = zap.load_notes(zap.ACCEPTED)
    assert {10024, 10027, 10029, 10031, 10112} <= set(notes)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (NOTES + NOTES, "explained twice"),
        (NOTES.replace('decision = "D-367"\n', ""), "missing \\['decision'\\]"),
        (NOTES + 'risk = "Low"\n', "unknown \\['risk'\\]"),
        (NOTES.replace("Plain code comments that name nothing secret.", "ok"), "why"),
        (NOTES.replace("rule = 10027", "rule = 0"), "ZAP rule number"),
        ("informational = 1\n", "array of tables"),
    ],
)
def test_a_bad_note_is_refused(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "accepted.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(zap.AcceptedListError, match=message):
        zap.load_notes(path)


@pytest.mark.parametrize(
    ("url", "wanted"),
    [
        ("http://127.0.0.1:8000/documents/560cf2c86366c0cd", "560cf2c86366c0cd"),
        ("http://127.0.0.1:8000/documents/560cf2c86366c0cd#step-check", "560cf2c86366c0cd"),
        ("http://127.0.0.1:8000/jobs/voices-1?x=1#result", "voices-1"),
    ],
)
def test_the_walk_reads_an_id_without_the_fragment_a_reload_adds(url: str, wanted: str) -> None:
    assert zap._last_part(url) == wanted


class _Answer:
    """What a page's request gets back in `_every_api_route`: the status the walk expects
    and a body with every field it reads."""

    def __init__(self, status: int) -> None:
        self.status = status
        self.headers = {"location": "/"}

    def json(self) -> dict:
        return {
            "settings": {},
            "job": {"id": "built"},
            "state": "done",
            "id": "gone",
            "file": "Captures.md",
            "text": "# Captures\n",
            "count": 3,
            "record": {"type": "quote", "seal": "0" * 64},
        }

    def text(self) -> str:
        return (
            '<li class="capture-row" id="capture-00000000000000aa" data-capture='
            '"00000000000000aa" data-kind="quote" data-document="0123456789abcdef">'
        )


def test_the_api_walk_restores_a_capture_and_saves_as_as_the_captures_page_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#1049 and #704 added routes only the Captures page's script calls, so the ZAP run
    named them never scanned: the walk asks Save as… (409 without an app window), downloads
    each format, and removes a capture of the paper and writes it back with its sealed
    record."""
    asked: list[tuple[str, str, object]] = []

    class Request:
        def fetch(self, url: str, method: str, **options: object) -> _Answer:
            path = url.removeprefix("http://127.0.0.1:1")
            asked.append((method, path, options.get("data")))
            expected = 409 if url.endswith(("/cancel", "/save-as")) else 200
            return _Answer(expected)

    context = type("Context", (), {"request": Request()})()
    monkeypatch.setattr(zap, "_check", lambda condition, message: None)
    ids = zap.Ids("0123456789abcdef", "fedcba9876543210", "s-1", "a-1", "v-1")
    zap._every_api_route(context, "http://127.0.0.1:1", ids)
    one = "/api/v1/documents/0123456789abcdef/captures/00000000000000aa"
    assert ("POST", "/api/v1/captures/save-as", {"format": "md"}) in asked
    files = [path for method, path, _ in asked if path.startswith("/api/v1/captures/file")]
    assert [path.split("format=")[1][:3] for path in files] == ["md&", "ris", "csv"]
    removed = asked.index(("DELETE", one, None))
    assert asked[removed + 1] == ("PUT", one, {"type": "quote", "seal": "0" * 64})


def test_the_api_walk_asks_for_the_captures_markdown_as_copy_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#1276: `GET /api/v1/captures/markdown` (#1048) is called only by the Copy button's
    script, which the walk never presses, so the API part of the walk asks for it as the
    script does: every capture shown, and one document's."""
    asked: list[tuple[str, str]] = []

    class Request:
        def fetch(self, url: str, method: str, **options: object) -> _Answer:
            asked.append((method, url.removeprefix("http://127.0.0.1:1")))
            expected = 409 if url.endswith("/cancel") else 200
            return _Answer(expected)

    context = type("Context", (), {"request": Request()})()
    monkeypatch.setattr(zap, "_check", lambda condition, message: None)
    ids = zap.Ids("0123456789abcdef", "fedcba9876543210", "s-1", "a-1", "v-1")
    zap._every_api_route(context, "http://127.0.0.1:1", ids)
    markdown = [path for method, path in asked if path.startswith("/api/v1/captures/markdown")]
    assert [method for method, path in asked if path in markdown] == ["GET", "GET"]
    assert markdown == [
        "/api/v1/captures/markdown?type=all&document=",
        "/api/v1/captures/markdown?type=all&document=0123456789abcdef",
    ]


# The codes the walk expects where they are not 200, by the request's ending; a request asked
# again expects the next code of its row (a removed document is gone, a saved file is there)
# and, past its row's end, the last
_NOT_200 = {
    ("GET", "/none.txt"): (404,),
    ("GET", "/none.mp3"): (404,),
    ("GET", "/chapters/999"): (404,),
    ("GET", "/figures/0/0"): (404,),
    ("POST", "/documents/text"): (201,),
    ("POST", "/cancel"): (409,),
    ("POST", "/book"): (202,),
    ("POST", "/abbreviations/folder"): (204,),
    ("PUT", "/abbreviation"): (204,),
    ("POST", "/voices/preview"): (202,),
    ("DELETE", "/chunks"): (204,),
    ("DELETE", "/player/layout"): (204,),
    ("POST", "/quit"): (404,),
    ("POST", "/api/v1/documents"): (201,),
    ("DELETE", "/gone?keep_audiobook=false"): (200, 404),
    ("POST", "/captures/export"): (201, 409, 201),
    ("POST", "/save-as"): (409,),
}


class _Told(_Answer):
    """An answer whose body the stub server below fills in."""

    def __init__(self, status: int, body: dict) -> None:
        super().__init__(status)
        self.body = body

    def json(self) -> dict:
        return self.body


class _Server:
    """Answers the API walk as the scan's server would, so the real `_check` passes every
    check but the one on the Markdown to copy, whose count is `empty_for`'s 0."""

    def __init__(self, empty_for: str | None) -> None:
        self.empty_for = empty_for
        self.asked: list[tuple[str, str]] = []

    def fetch(self, url: str, method: str, **options: object) -> _Told:
        path = url.removeprefix("http://127.0.0.1:1")
        times = self.asked.count((method, path))
        self.asked.append((method, path))
        codes = next((codes for (verb, end), codes in _NOT_200.items()
                      if verb == method and path.endswith(end)), (200,))  # fmt: skip
        if path.startswith(("/language", "/appearance", "/layout")):
            codes = (303,)
        body = _Answer(200).json()
        body["stored"] = method != "DELETE"  # the made-up key, stored until removed
        if path.startswith("/api/v1/captures/markdown"):
            shown = path.split("document=")[1]
            body["count"] = 0 if shown == self.empty_for else 3
        return _Told(codes[min(times, len(codes) - 1)], body)


@pytest.mark.parametrize(("empty_for", "named"), [("", "all"), ("0123456789abcdef", None)])
def test_the_api_walk_fails_on_an_empty_markdown_to_copy(empty_for: str, named: str | None) -> None:
    """#1290: an empty Copy text means the walk's captures never reached the Markdown, so
    the scan would pass without the route having shown one; the walk stops, naming which."""
    ids = zap.Ids("0123456789abcdef", "fedcba9876543210", "s-1", "a-1", "v-1")
    context = type("Context", (), {"request": _Server(empty_for)})()
    with pytest.raises(zap.WalkError) as stopped:
        zap._every_api_route(context, "http://127.0.0.1:1", ids)
    assert str(stopped.value) == f"the Markdown to copy for {named or empty_for} is empty"


def test_the_stub_server_passes_the_real_walk_when_the_markdown_holds_captures() -> None:
    """The stub above answers every other check of the walk as the server does, so the
    error the test before expects can only come from the Markdown's count."""
    ids = zap.Ids("0123456789abcdef", "fedcba9876543210", "s-1", "a-1", "v-1")
    server = _Server(empty_for=None)
    zap._every_api_route(type("Context", (), {"request": server})(), "http://127.0.0.1:1", ids)
    assert ("GET", "/language?language=en&back=https://elsewhere.example/") in server.asked
    assert ("POST", "/api/v1/abbreviations/folder") in server.asked
    assert server.asked.count(("PUT", f"/api/v1/documents/{ids.paper}/abbreviation")) == 2


def test_the_walks_uploads_are_the_same_bytes_on_every_call() -> None:
    """The scan sees the same document hashes on every run (#422): no random file ID and no
    creation time. Two calls in the same second agree even without the fixed date, so the
    pages are also made one second apart, as across a second boundary."""
    import pypdfium2 as pdfium
    from pdf_maker import FIXED_DATE, steady
    from web_helpers import pdf_bytes

    made = pdf_bytes()
    later = re.sub(rb"D:\d{14}", b"D:20991231235959", made, count=1)
    assert later != made
    assert steady(later) == steady(made)
    assert FIXED_DATE in steady(made)
    first, second = zap.uploads(), zap.uploads()
    assert [f["buffer"] for f in first] == [f["buffer"] for f in second]
    assert first[0]["buffer"] != first[1]["buffer"]
    for upload in first:
        document = pdfium.PdfDocument(upload["buffer"])  # still a PDF PDFium reads
        assert len(document) == 1
        document.close()


def test_the_api_walk_stores_and_removes_a_made_up_key_with_the_chooser_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#1817: the key routes (#1689) answer for real only with the AI chooser on, so the
    walk asks where the key is with it off, turns it on, stores a made-up key, asks again,
    removes it and puts the settings back as they were before the German walk."""
    asked: list[tuple[str, str, object]] = []

    class Request:
        def fetch(self, url: str, method: str, **options: object) -> _Answer:
            path = url.removeprefix("http://127.0.0.1:1")
            asked.append((method, path, options.get("data")))
            expected = 409 if url.endswith(("/cancel", "/save-as")) else 200
            return _Answer(expected)

    context = type("Context", (), {"request": Request()})()
    monkeypatch.setattr(zap, "_check", lambda condition, message: None)
    ids = zap.Ids("0123456789abcdef", "fedcba9876543210", "s-1", "a-1", "v-1")
    zap._every_api_route(context, "http://127.0.0.1:1", ids)
    key = "/api/v1/ai/key"
    keyed = [i for i, (method, path, _) in enumerate(asked) if path == key]
    assert [asked[i][0] for i in keyed] == ["GET", "GET", "POST", "GET", "DELETE"]
    turned = [(i, data) for i, (method, path, data) in enumerate(asked)
              if (method, path) == ("PUT", "/api/v1/settings")]  # fmt: skip
    on = next(i for i, data in turned if isinstance(data, dict) and data.get("ai") is True)
    back = next(i for i, data in turned if i > on)
    assert keyed[0] < on < keyed[1]
    assert keyed[-1] < back
    assert asked[back][2] == {}  # the settings the walk read, as they were
    stored = asked[keyed[2]][2]
    assert stored == {"key": zap.MADE_UP_KEY}
    assert not zap.MADE_UP_KEY.startswith("sk-")  # nothing that looks like a provider's key


def test_the_scans_server_keeps_a_key_in_memory_and_asks_no_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1817: the scanned server stores the walk's made-up key in a store in memory, never
    the system keychain (the conftest fails a test that reaches it), and has no decider, so
    turning the chooser on can't ask a model."""
    from fastapi.testclient import TestClient

    from sci2audio.voices import download as download_module
    from sci2audio.web import api, pages

    # what `local_server` changes for the scan, put back after the test
    monkeypatch.setattr(sys, "path", list(sys.path))
    # it imports tests/browser/conftest.py as `conftest`, the name pytest gave tests/conftest.py
    monkeypatch.delitem(sys.modules, "conftest", raising=False)
    for module in (download_module, api, pages):
        monkeypatch.setattr(module, "download_plan", module.download_plan)
    with zap.local_server(tmp_path) as (app, config, _):
        state = app.state.sci2audio
        assert state.decider is None
        bearer = {"Authorization": f"Bearer {config.token}"}
        client = TestClient(app, base_url=config.origin, headers=bearer)
        settings = client.get("/api/v1/settings").json()["settings"]
        assert client.put("/api/v1/settings", json={**settings, "ai": True}).status_code == 200
        stored = client.post("/api/v1/ai/key", json={"key": zap.MADE_UP_KEY})
        assert stored.status_code == 200, stored.text
        assert stored.json()["stored"] is True
        assert state.keys.get() == zap.MADE_UP_KEY
        removed = client.delete("/api/v1/ai/key")
        assert removed.status_code == 200, removed.text
        assert removed.json()["stored"] is False
