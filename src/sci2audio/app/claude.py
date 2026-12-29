"""The AI chooser's decider that asks Claude (#1645, ADR 0002).

The one place in sci2audio that sends text of a document anywhere, and the one place that
reads the API key. It is wired in only at the program's entry points and only acts for a
person who turned the chooser on, gave a key and set a spending limit; every test runs on
a stand-in.

What a request may depend on is fixed here, not left to the surroundings: the key comes
from the mapping handed in, else from the key store handed in (#1689), the address is
`HOST`, and the client library is told to take no proxy, no other address, no header and no
other credential from the environment, to follow no redirect and to record no telemetry, so
the privacy page can name one host and be right.

The client library is the optional extra `ai`. It is imported inside the functions that
need it, so sci2audio starts and runs without it; then the source is not available and
the rules decide every reading, as they do without a key.

`decide` never raises: whatever happens to a request becomes a `Reply` that names the
failure, and no text of an error goes into it, since an error's text could repeat a
header. The key is kept out of every `repr`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from importlib.util import find_spec
from typing import Any

from sci2audio.app import prompt
from sci2audio.app.chooser import DeciderSource, Question, Reply
from sci2audio.app.cost import Usage, max_tokens
from sci2audio.app.keystore import KeyStore

HOST = "api.anthropic.com"
KEY_VARIABLE = "ANTHROPIC_API_KEY"
TIMEOUT = 60.0  # seconds a request may take
RETRIES = 1  # the client library sends a request that failed for a passing reason once more
# Low effort: a spot is a short reading question with its context given, and the answer's
# length is bounded by `cost.max_tokens`, which thinking counts against.
EFFORT = "low"

# stop reasons of an answer that is no reading of the questions
_REFUSAL = "refusal"
_CUT_OFF = "max_tokens"
_ENDED = "end_turn"


def claude_source(environ: Mapping[str, str], keys: KeyStore | None = None) -> DeciderSource:
    """The source of Claude deciders for the key in `environ`, the process's environment
    at the entry points, else the key stored in `keys`, the system keychain (#1689). It is
    available when a key is set and the client library is installed.

    The key is looked up on every call, so a key stored in Settings works without a restart;
    the store is looked in only when the variable holds no key. A store that fails is no
    key, and nothing of its error is kept."""

    def variable() -> str:
        return environ.get(KEY_VARIABLE, "").strip()

    def key() -> str:
        given = variable()
        if given or keys is None:
            return given
        try:
            return keys.get().strip()
        except Exception:
            return ""

    def make(model: str) -> ClaudeDecider:
        return ClaudeDecider(model, key())

    def missing() -> str:
        if not key():
            return "key"
        return "" if _library_loads() else "library"

    return DeciderSource(
        make, lambda: not missing(), HOST, missing, in_environment=lambda: bool(variable())
    )


def _library_loads() -> bool:
    # Looked for, not loaded: the Settings page asks this for a person who has the chooser
    # off, and for them no code of the library may run. An install that is there but
    # broken shows at the first request, as a reply that failed.
    try:
        return find_spec("anthropic") is not None
    except Exception:
        return False


class ClaudeDecider:
    """Asks one Claude model. One `decide` is one request (sent once more by the client
    library if it fails for a passing reason)."""

    def __init__(self, model: str, key: str, *, http_client: Any = None) -> None:
        self.model = model
        self._key = key
        self._http_client = http_client
        self._client: Any = None  # made at the first request: making it loads the library

    def __repr__(self) -> str:
        return f"ClaudeDecider(model={self.model!r})"

    def decide(self, questions: Sequence[Question]) -> Reply:
        if not questions:
            return Reply({})
        try:
            return self._ask(questions)
        except Exception:  # the contract: a failure is a Reply, never an exception
            return _stopped("error")

    def _ask(self, questions: Sequence[Question]) -> Reply:
        import anthropic

        if self._client is None:
            self._client = anthropic.Anthropic(
                api_key=self._key,
                base_url=f"https://{HOST}",
                timeout=TIMEOUT,
                max_retries=RETRIES,
                open_telemetry=False,
                http_client=self._http_client or _direct_client(),
            )
            # The library has no switch for the lines of ANTHROPIC_CUSTOM_HEADERS: meant for
            # a gateway of other programs, they would go out with every request, a credential
            # among them included, and could replace the key (#3005).
            self._client._custom_headers = {}
        client: anthropic.Anthropic = self._client
        try:
            message = client.messages.create(
                model=self.model,
                max_tokens=max_tokens(len(questions)),
                system=prompt.SYSTEM,
                output_config={
                    "effort": EFFORT,
                    "format": {"type": "json_schema", "schema": prompt.SCHEMA},
                },
                messages=[{"role": "user", "content": prompt.user_message(questions)}],
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
            return _stopped("key")
        except anthropic.NotFoundError:
            return _stopped("model")
        except anthropic.RateLimitError as error:
            # the service says when to come back for a passing limit; without that the
            # account's own limit is reached and waiting does not help
            passing = error.response.headers.get("retry-after") is not None
            return _stopped("rate" if passing else "billing")
        except anthropic.APIStatusError as error:
            if error.status_code == 402:
                return _stopped("billing")
            return _stopped("rate" if error.status_code >= 500 else "error")
        except anthropic.APIConnectionError:  # a timeout is one of these
            return _stopped("network")
        used = Usage(
            input=message.usage.input_tokens,
            output=message.usage.output_tokens,
            cache_read=message.usage.cache_read_input_tokens or 0,
            cache_write=message.usage.cache_creation_input_tokens or 0,
            requests=1,
        )
        if message.stop_reason == _REFUSAL:
            return Reply({}, used, "refusal")
        if message.stop_reason == _CUT_OFF:
            return Reply({}, used, "cut-off")
        text = next((block.text for block in message.content if block.type == "text"), None)
        if message.stop_reason != _ENDED or text is None:
            return Reply({}, used, "bad-answer")
        try:
            return Reply(prompt.read_answer(text, questions), used)
        except ValueError:
            return Reply({}, used, "bad-answer")


def _direct_client() -> Any:
    """The HTTP client of a request that goes straight to `HOST`."""
    import anthropic
    import httpx2

    # The transport is given because the client library, left to make its own, reads the
    # proxy variables of the environment whatever `trust_env` says.
    return anthropic.DefaultHttpxClient(
        trust_env=False,
        follow_redirects=False,
        transport=httpx2.HTTPTransport(trust_env=False),
    )


def _stopped(failure: str) -> Reply:
    """The reply for a request that brought no answer and that no further request would
    fare better than: nothing was billed, and the job asks nothing more."""
    return Reply({}, failure=failure, stop=True)
