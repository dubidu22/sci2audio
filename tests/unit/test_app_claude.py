"""The Claude client of the AI chooser (#1656, ADR 0002): what one request holds, where it
goes, how every outcome becomes a `Reply`, and that the key shows nowhere.

No test sends anything: the client library's transport is a function here, and each test
runs with the network refused, so a request that slipped past it would fail the test.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from chooser_helpers import check_decider, sample_questions

from sci2audio.app import claude, cost, prompt
from sci2audio.app.chooser import DeciderSource, Reply
from sci2audio.app.cost import Usage
from sci2audio.testing.text_steps import no_network

KEY = "sk-ant-test-0123456789-not-a-real-key"
OTHER = "sk-ant-other-9876543210-from-the-environment"
MODEL = "claude-opus-5-5"
USAGE = {
    "input_tokens": 120,
    "output_tokens": 30,
    "cache_read_input_tokens": 5,
    "cache_creation_input_tokens": 7,
}
COUNTED = Usage(120, 30, 5, 7, 1)

Handler = Callable[[httpx2.Request], httpx2.Response]


@pytest.fixture(autouse=True)
def nothing_leaves(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Every test runs with the network refused, and without the client library's waits
    between a request and its one retry."""
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    with no_network() as attempts:
        yield attempts


def answers(choices: dict[int, str]) -> str:
    return json.dumps(
        {"answers": [{"id": number, "choice": choice} for number, choice in choices.items()]}
    )


def message(
    text: str | None = None, *, stop: str = "end_turn", thinking: bool = False
) -> httpx2.Response:
    """The service's answer to a request, as it sends one."""
    content: list[dict[str, Any]] = []
    if thinking:
        content.append({"type": "thinking", "thinking": "Let me see.", "signature": "c2ln"})
    if text is not None:
        content.append({"type": "text", "text": text})
    return httpx2.Response(
        200,
        json={
            "id": "msg_01",
            "type": "message",
            "role": "assistant",
            "model": MODEL,
            "content": content,
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": USAGE,
        },
    )


def failure(status: int, kind: str = "api_error", headers: dict[str, str] | None = None):
    body = {"type": "error", "error": {"type": kind, "message": f"no ({kind})"}}
    return httpx2.Response(status, json=body, headers=headers)


class Service:
    """Stands where the network would: answers each request with what `handler` gives and
    keeps the requests."""

    def __init__(self, handler: Handler | httpx2.Response | BaseException) -> None:
        self.handler = handler
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if isinstance(self.handler, BaseException):
            raise self.handler
        if isinstance(self.handler, httpx2.Response):
            return self.handler
        return self.handler(request)

    def decider(self, model: str = MODEL, key: str = KEY) -> claude.ClaudeDecider:
        return claude.ClaudeDecider(
            model,
            key,
            http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(self)),
        )


def ask(
    handler: Handler | httpx2.Response | BaseException, count: int = 3
) -> tuple[Reply, Service]:
    service = Service(handler)
    return service.decider().decide(sample_questions(count)), service


# --- the request ---------------------------------------------------------------------------


def test_the_request_holds_the_questions_the_prompt_and_the_answer_format_and_nothing_else() -> (
    None
):
    questions = sample_questions(3)
    reply, service = ask(message(answers({0: "a", 1: "b", 2: "unsure"})))
    assert reply == Reply(
        {questions[0].key: "a", questions[1].key: "b", questions[2].key: "unsure"}, COUNTED
    )
    (request,) = service.requests
    assert request.method == "POST"
    assert str(request.url) == f"https://{claude.HOST}/v1/messages"
    assert json.loads(request.content) == {
        "model": MODEL,
        "max_tokens": cost.max_tokens(3),
        "system": prompt.SYSTEM,
        "output_config": {
            "effort": "low",
            "format": {"type": "json_schema", "schema": prompt.SCHEMA},
        },
        "messages": [{"role": "user", "content": prompt.user_message(questions)}],
    }


def test_the_host_is_the_one_the_person_is_told() -> None:
    assert claude.HOST == "api.anthropic.com"
    assert claude.claude_source({}).host == claude.HOST


def test_the_key_sent_is_the_one_handed_in_whatever_the_environment_holds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", OTHER)
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", OTHER)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9/elsewhere")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    reply, service = ask(message(answers({0: "a"})), count=1)
    assert reply.failure == ""
    (request,) = service.requests
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert "x-api-key" not in request.headers
    assert request.url.host == claude.HOST
    assert OTHER not in str(request.headers) + request.content.decode()


def test_no_header_of_the_environment_goes_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """The client library adds the lines of ANTHROPIC_CUSTOM_HEADERS to every request; they
    are meant for a gateway of the person's other programs and may hold its credential."""
    _, plain = ask(message(answers({0: "a"})), count=1)
    lines = (f"X-Gateway-Key: {OTHER}", f"X-Api-Key: {OTHER}", f"Authorization: Bearer {OTHER}")
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "\n".join(lines))
    reply, service = ask(message(answers({0: "a"})), count=1)
    assert reply.failure == ""
    (before,), (request,) = plain.requests, service.requests
    assert dict(request.headers) == dict(before.headers)


def test_the_client_it_builds_itself_asks_the_one_host_and_no_proxy(
    monkeypatch: pytest.MonkeyPatch, nothing_leaves: list[str]
) -> None:
    """Without a transport handed in, the request is on its way to the real host when the
    test's network guard refuses it: not to a proxy and not to another base address."""
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9/elsewhere")
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    reply = claude.ClaudeDecider(MODEL, KEY).decide(sample_questions(1))
    assert reply == Reply({}, Usage(), "network", True)
    assert len(nothing_leaves) == 2  # the request and its one retry
    for attempt in nothing_leaves:
        assert claude.HOST in attempt
        assert "127.0.0.1" not in attempt


# --- reading the answer --------------------------------------------------------------------


def test_an_answer_after_a_thinking_block_is_read() -> None:
    questions = sample_questions(2)
    reply, _ = ask(message(answers({0: "b", 1: "none"}), thinking=True), count=2)
    assert reply == Reply({questions[0].key: "b", questions[1].key: "none"}, COUNTED)


def test_a_refusal_is_a_failure_that_still_counts_its_tokens_and_lets_the_job_go_on() -> None:
    reply, _ = ask(message(None, stop="refusal"))
    assert reply == Reply({}, COUNTED, "refusal", False)


def test_a_refusal_that_carries_text_is_not_read() -> None:
    reply, _ = ask(message(answers({0: "a"}), stop="refusal"))
    assert reply == Reply({}, COUNTED, "refusal", False)


def test_an_answer_cut_off_at_the_token_limit_is_not_read() -> None:
    reply, _ = ask(message('{"answers": [{"id": 0, "cho', stop="max_tokens"))
    assert reply == Reply({}, COUNTED, "cut-off", False)


@pytest.mark.parametrize(
    "response",
    [
        message("Here are my answers: a, b and a."),
        message('{"answers": [{"id": 0, "choice": "z"}]}'),
        message(None),
        message(None, thinking=True),
        message(answers({0: "a"}), stop="tool_use"),
        message(answers({0: "a"}), stop="pause_turn"),
        message(answers({0: "a"}), stop="stop_sequence"),
    ],
    ids=["prose", "not-the-schema", "no-block", "thinking-only", "tool", "paused", "sequence"],
)
def test_an_answer_that_is_not_the_schemas_json_at_the_end_of_a_turn_is_a_bad_answer(
    response: httpx2.Response,
) -> None:
    reply, _ = ask(response)
    assert reply == Reply({}, COUNTED, "bad-answer", False)


def test_a_question_the_answer_leaves_out_gets_no_choice() -> None:
    questions = sample_questions(3)
    reply, _ = ask(message(answers({0: "a", 2: "d"})))
    assert reply == Reply({questions[0].key: "a"}, COUNTED)


def test_an_answer_without_cache_counts_reads_them_as_zero() -> None:
    response = message(answers({0: "a"}))
    data = json.loads(response.content)
    data["usage"] = {"input_tokens": 9, "output_tokens": 4}
    reply, _ = ask(httpx2.Response(200, json=data), count=1)
    assert reply.usage == Usage(9, 4, 0, 0, 1)


# --- failures ------------------------------------------------------------------------------

LATER = {"retry-after": "1"}


@pytest.mark.parametrize(
    ("response", "named", "requests"),
    [
        (failure(401, "authentication_error"), "key", 1),
        (failure(403, "permission_error"), "key", 1),
        (failure(404, "not_found_error"), "model", 1),
        (failure(402, "billing_error"), "billing", 1),
        (failure(429, "rate_limit_error"), "billing", 2),
        (failure(429, "rate_limit_error", LATER), "rate", 2),
        (failure(500), "rate", 2),
        (failure(503), "rate", 2),
        (failure(529, "overloaded_error"), "rate", 2),
        (failure(400, "invalid_request_error"), "error", 1),
        (failure(413, "request_too_large"), "error", 1),
        (httpx2.Response(200, text="<html>not the service</html>"), "error", 1),
        (httpx2.Response(200, json={"type": "message"}), "error", 1),
    ],
    ids=[
        "401", "403", "404", "402", "429", "429-retry-after", "500", "503", "529", "400",
        "413", "200-not-json", "200-not-a-message",
    ],
)  # fmt: skip
def test_a_status_that_is_no_answer_ends_the_asking_and_counts_nothing(
    response: httpx2.Response, named: str, requests: int
) -> None:
    reply, service = ask(response)
    assert reply == Reply({}, Usage(), named, True)
    assert len(service.requests) == requests  # one retry where waiting can help, else none


@pytest.mark.parametrize(
    ("raised", "named", "requests"),
    [
        (httpx2.ReadTimeout("slow"), "network", 2),
        (httpx2.ConnectTimeout("slow"), "network", 2),
        (httpx2.ConnectError("no route"), "network", 2),
        (httpx2.RemoteProtocolError("cut"), "network", 2),
        # the client library reads whatever goes wrong while sending as no connection
        (RuntimeError("something else"), "network", 2),
    ],
    ids=["read-timeout", "connect-timeout", "no-connection", "cut", "other"],
)
def test_a_request_that_gets_no_response_ends_the_asking(
    raised: Exception, named: str, requests: int
) -> None:
    reply, service = ask(raised)
    assert reply == Reply({}, Usage(), named, True)
    assert len(service.requests) == requests


def test_a_request_that_fails_once_is_sent_once_more() -> None:
    questions = sample_questions(1)
    responses = iter([failure(500), message(answers({0: "a"}))])
    reply, service = ask(lambda request: next(responses), count=1)
    assert reply == Reply({questions[0].key: "a"}, COUNTED)
    assert len(service.requests) == 2
    assert service.requests[0].content == service.requests[1].content


def test_anything_else_that_goes_wrong_is_a_failure_too(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(questions: object) -> str:
        raise RuntimeError("no message to send")

    monkeypatch.setattr(prompt, "user_message", broken)
    reply, service = ask(message(answers({0: "a"})))
    assert reply == Reply({}, Usage(), "error", True)
    assert service.requests == []


def test_no_questions_send_no_request() -> None:
    reply, service = ask(message(answers({})), count=0)
    assert reply == Reply({})
    assert service.requests == []


def test_it_keeps_what_every_decider_must() -> None:
    service = Service(message(answers({0: "a", 1: "b", 2: "none"})))
    decider = service.decider(model="claude-haiku-5-5")
    assert decider.model == "claude-haiku-5-5"
    reply = check_decider(decider)
    assert len(reply.choices) == 3
    assert json.loads(service.requests[0].content)["model"] == "claude-haiku-5-5"
    for broken in (failure(401), message(None, stop="refusal"), RuntimeError("no")):
        check_decider(Service(broken).decider())


# --- the source ----------------------------------------------------------------------------


def test_without_a_key_the_source_has_no_decider_to_give() -> None:
    for environ in ({}, {"ANTHROPIC_API_KEY": ""}, {"ANTHROPIC_API_KEY": "  \n"}):
        source = claude.claude_source(environ)
        assert isinstance(source, DeciderSource)
        assert source.available() is False
        assert source.missing is not None
        assert source.missing() == "key"


def test_the_key_is_read_from_the_mapping_handed_in_and_from_nowhere_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", OTHER)
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", OTHER)
    assert claude.claude_source({}).available() is False
    assert claude.claude_source({"ANTHROPIC_AUTH_TOKEN": OTHER}).available() is False
    source = claude.claude_source({"ANTHROPIC_API_KEY": f" {KEY}\n"})
    assert source.available() is True
    assert source.missing is not None
    assert source.missing() == ""
    decider = source.make("claude-haiku-5-5")
    assert isinstance(decider, claude.ClaudeDecider)
    assert decider.model == "claude-haiku-5-5"
    # on its way to the real host with the mapping's key when the guard refuses it
    assert decider.decide(sample_questions(1)) == Reply({}, Usage(), "network", True)


def test_without_the_client_library_the_source_is_not_available_and_nothing_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "anthropic", None)  # importing it now fails
    source = claude.claude_source({"ANTHROPIC_API_KEY": KEY})
    assert source.available() is False
    assert source.missing is not None
    assert source.missing() == "library"
    decider = source.make(MODEL)
    assert decider.decide(sample_questions(1)) == Reply({}, Usage(), "error", True)


def test_the_module_loads_without_the_client_library() -> None:
    """Only a person who turned the chooser on needs the library: loading sci2audio, and
    this module with it, must not."""
    import ast
    from pathlib import Path

    tree = ast.parse(Path(claude.__file__).read_text(encoding="utf-8"))
    top = [
        alias.name if isinstance(node, ast.Import) else node.module
        for node in tree.body
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    ]
    assert not [name for name in top if name and name.split(".")[0] in {"anthropic", "httpx2"}]
    assert "pydantic" not in Path(claude.__file__).read_text(encoding="utf-8")


# What a person who never turned the chooser on runs, with a key set on the computer: the
# pages, a script job and an audio job of the server, and the command line. A process of
# its own, because this test file has loaded the client library itself.
_CHOOSER_OFF = """
import sys
from pathlib import Path

from audio_fakes import FakeVoice
from web_helpers import ORIGIN, _socketpair_allowed, browser, make_config, wait

from sci2audio import cli
from sci2audio.app.claude import KEY_VARIABLE, claude_source
from sci2audio.testing.text_steps import no_network
from sci2audio.web import create_app

folder = Path(sys.argv[1])
text = "# Alpha\\n\\nWe met again (Summer, 2019) at the lake. It was warm.\\n"
book = folder / "book.md"
book.write_text(text, encoding="utf-8")
with no_network() as attempts, _socketpair_allowed():
    config = make_config(folder)
    voice = FakeVoice()
    source = claude_source({KEY_VARIABLE: sys.argv[2]})
    app = create_app(config, voice=lambda models_dir: voice.source(), decider=source)
    client = browser(app, config)
    client.headers["Origin"] = ORIGIN
    settings = client.get("/api/v1/settings").json()
    assert settings["settings"]["ai"] is False, settings
    assert settings["ai"]["available"] is True, settings
    sent = {"file": ("book.md", text.encode(), "text/markdown")}
    document = client.post("/api/v1/documents", files=sent).json()["id"]
    for kind in ("script", "audio"):
        body = {"kind": kind, "document": document, "settings": {"language": "en"}}
        started = client.post("/api/v1/jobs", json=body)
        assert started.status_code == 202, started.text
        assert wait(client, started.json()["id"])["state"] == "done", kind
    for page in ("/", "/settings", "/privacy", f"/documents/{document}"):
        assert client.get(page).status_code == 200, page
    out, work = str(folder / "cli"), str(folder / "cli-work")
    command = ["script", str(book), "-o", out, "--work-folder", work, "--language", "en", "-q"]
    told = cli.main(command)
    assert told == 0, told
assert attempts == [], attempts
loaded = sorted(name for name in sys.modules if name.split(".")[0] == "anthropic")
assert loaded == [], loaded[:5]
"""


def test_with_the_chooser_off_nothing_loads_the_client_library(tmp_path: Path) -> None:
    """The promise of ADR 0002 for everyone who leaves the chooser off: also with a key
    set and the library installed, no page, job or command loads the library, so no
    client is made and nothing of it runs."""
    environment = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(entry for entry in sys.path if entry),
        "ANTHROPIC_API_KEY": KEY,
    }
    ran = subprocess.run(
        [sys.executable, "-c", _CHOOSER_OFF, str(tmp_path), KEY],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stderr[-2000:]


# --- the key shows nowhere -----------------------------------------------------------------


def test_the_key_is_in_no_reply_no_text_of_the_decider_and_no_log_record(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    source = claude.claude_source({"ANTHROPIC_API_KEY": KEY})
    shown = [repr(source), str(source), repr(source.make), repr(source.available)]
    outcomes = (
        message(answers({0: "a"})),
        message(None, stop="refusal"),
        failure(401, "authentication_error"),
        failure(500),
        httpx2.ConnectError(f"could not send {KEY}"),
        RuntimeError(f"header authorization: Bearer {KEY}"),
    )
    for outcome in outcomes:
        decider = Service(outcome).decider()
        reply = decider.decide(sample_questions(1))
        shown += [repr(reply), str(reply), repr(decider), str(decider), repr(vars(decider).keys())]
    own = source.make(MODEL)
    shown += [repr(own), str(own), repr(own.decide(sample_questions(1)))]
    for text in shown:
        assert KEY not in text
    assert caplog.records  # the client library does log at this level
    for record in caplog.records:
        assert KEY not in record.getMessage(), record.name
        assert KEY not in repr(record.args), record.name
