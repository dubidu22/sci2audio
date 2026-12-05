"""Stand-ins for the AI chooser's tests (#1651): a decider that answers from a script, a
store in memory, a step with doubts, and the check every decider must pass. Nothing here
opens a connection or reads a key."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence

from sci2audio.app.chooser import Question, Reply
from sci2audio.app.cost import Usage
from sci2audio.app.prompt import request_bytes
from sci2audio.core import Document, Edit, EditKind, Span
from sci2audio.textprep import (
    Category,
    Doubt,
    Findings,
    Option,
    Stage,
    StepContext,
    TextStep,
)
from sci2audio.textprep.doubts import doubt_id

MODEL = "claude-opus-5-5"
OPTIONS = (Option("a", "a citation of a source"), Option("b", "a date or period"))
FAILURES = frozenset(
    {"", "refusal", "cut-off", "bad-answer", "key", "model", "billing", "rate", "network", "error"}
)
_BRACKET = re.compile(r"\([A-Z]\w+, \d{4}\)")

Answers = str | Callable[[Question], str | None]
Failures = Mapping[int, object] | Callable[[Sequence[Question]], object] | None


def marked(question: Question) -> str:
    """The text a question asks about: what stands between the marks in its sentence."""
    return question.sentence.split("\N{LEFT WHITE SQUARE BRACKET}")[1].split(
        "\N{RIGHT WHITE SQUARE BRACKET}"
    )[0]


class FakeDecider:
    """A decider that answers without a request.

    `answers` is one answer for every question, or a function from a question to its
    answer (None: the reply leaves that question out). `failures` says what a call does
    in place of answering: a mapping from the call's number (from 1) or a function of the
    call's questions, giving a `Reply` to return, an exception to raise (a `BaseException`
    stands for the process dying mid-run), or None to answer.
    """

    def __init__(
        self,
        answers: Answers = "b",
        failures: Failures = None,
        *,
        model: str = MODEL,
        usage: Callable[[Sequence[Question]], Usage] | None = None,
    ) -> None:
        self.model = model
        self.answers = answers
        self.failures = failures
        self.usage = usage or (lambda questions: Usage(100, 10 * len(questions), requests=1))
        self.calls: list[tuple[Question, ...]] = []

    def decide(self, questions: Sequence[Question]) -> Reply:
        self.calls.append(tuple(questions))
        failure = self._failure(questions)
        if isinstance(failure, BaseException):
            raise failure
        if isinstance(failure, Reply):
            return failure
        choices = {}
        for question in questions:
            answer = self.answers if isinstance(self.answers, str) else self.answers(question)
            if answer is not None:
                choices[question.key] = answer
        return Reply(choices, self.usage(questions))

    def _failure(self, questions: Sequence[Question]) -> object:
        if self.failures is None:
            return None
        if callable(self.failures):
            return self.failures(questions)
        return self.failures.get(len(self.calls))

    @property
    def asked(self) -> list[str]:
        """The marked text of every question asked, call after call."""
        return [marked(question) for call in self.calls for question in call]


class MemoryStore:
    """A `ChoiceStore` in memory; `puts` is every write in order."""

    def __init__(self, answers: Mapping[str, str] | None = None) -> None:
        self.answers = dict(answers or {})
        self.usage: dict[str, Usage] = {}
        self.puts: list[tuple[str, dict[str, str], Usage]] = []

    def get(self, key: str) -> str | None:
        return self.answers.get(key)

    def put(self, model: str, answers: Mapping[str, str], usage: Usage) -> None:
        self.puts.append((model, dict(answers), usage))
        self.answers.update(answers)
        self.usage[model] = self.usage.get(model, Usage()) + usage

    def spent(self) -> Mapping[str, Usage]:
        return dict(self.usage)

    def stamp(self) -> str:
        return repr(sorted(self.answers.items())) if self.answers else ""


def sample_questions(count: int = 3) -> list[Question]:
    """Questions as the chooser makes them, for a decider's check."""
    from sci2audio.app.chooser import question_key

    made = []
    for number in range(count):
        fields = {
            "kind": "citation-or-date",
            "language": "en",
            "before": "It rained.",
            "sentence": f"We met again \N{LEFT WHITE SQUARE BRACKET}(Summer, "
            f"{2000 + number})\N{RIGHT WHITE SQUARE BRACKET} at the lake.",
            "after": "It was warm.",
            "question": "Is the bracket a citation of a source or a date?",
            "options": OPTIONS,
        }
        made.append(Question(key=question_key(MODEL, **fields), **fields))
    return made


def check_decider(decider: object, questions: Sequence[Question] | None = None) -> Reply:
    """Ask the decider once and check what every decider must keep: it never raises, gives
    one `Reply` per call, answers only keys it was asked with a value that question
    allows, and counts its usage in whole tokens. Returns the reply."""
    questions = sample_questions() if questions is None else questions
    assert isinstance(decider.model, str)
    assert decider.model
    try:
        reply = decider.decide(questions)  # type: ignore[attr-defined]
    except Exception as error:  # the contract: a failure is a Reply, never an exception
        raise AssertionError(f"decide raised {type(error).__name__}: {error}") from error
    assert isinstance(reply, Reply), f"decide must return a Reply, got {type(reply).__name__}"
    asked = {question.key: question for question in questions}
    for key, value in reply.choices.items():
        assert key in asked, f"an answer for a key that was not asked: {key}"
        allowed = {option.id for option in asked[key].options} | {"none", "unsure"}
        assert value in allowed, f"{value!r} is no answer to {asked[key].sentence!r}"
    assert reply.failure in FAILURES, f"unknown failure {reply.failure!r}"
    assert isinstance(reply.stop, bool)
    assert isinstance(reply.usage, Usage)
    for count in (
        reply.usage.input,
        reply.usage.output,
        reply.usage.cache_read,
        reply.usage.cache_write,
        reply.usage.requests,
    ):
        assert isinstance(count, int)
        assert count >= 0
    assert reply.usage.requests <= 1, "one call is one request"
    assert request_bytes(questions) > 0
    return reply


class Brackets(TextStep):
    """A step that removes every "(Name, 2019)" as a citation and says it is not sure: with
    option "b" chosen for a spot, the bracket stays."""

    id = "brackets"
    languages = ("en", "de")
    category = Category.CITATIONS
    stage = Stage.INLINE

    def examine(self, document: Document, context: StepContext) -> Findings:
        edits: list[Edit] = []
        doubts: list[Doubt] = []
        for index, block in enumerate(document.blocks):
            for match in _BRACKET.finditer(block.text):
                span = Span(index, match.start(), match.end())
                doubt = Doubt(
                    doubt_id(self.id, "citation-or-date", span),
                    self.id,
                    "citation-or-date",
                    span,
                    "Is the bracket a citation of a source or a date?",
                    OPTIONS,
                    "a",
                )
                doubts.append(doubt)
                if context.chosen(doubt.id) != "b":
                    edits.append(Edit(span, EditKind.REMOVE, reason="a citation", step=self.id))
        return Findings(edits, tuple(doubts))

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return self.examine(document, context).edits


class MemoryKeys:
    """A key store in memory (#1689) that notes every call, so a test can tell that nothing
    looked into it. `failing`: every call but `usable` raises with that text, as a locked or
    missing keychain does; `can`: what `usable` says."""

    def __init__(self, key: str = "", *, can: bool = True, failing: str = "") -> None:
        self.key, self.can, self.failing = key, can, failing
        self.calls: list[str] = []

    def _note(self, call: str) -> None:
        self.calls.append(call)
        if self.failing:
            raise RuntimeError(self.failing)

    def get(self) -> str:
        self._note("get")
        return self.key

    def put(self, key: str) -> None:
        self._note("put")
        self.key = key

    def remove(self) -> None:
        self._note("remove")
        self.key = ""

    def usable(self) -> bool:
        self.calls.append("usable")
        return self.can
