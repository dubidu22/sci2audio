"""The AI chooser: a decider settles the doubts the text steps report (#1645, ADR 0002).

A step's rule decides every reading by itself and reports a `Doubt` where it is not sure.
The chooser turns each live doubt into a `Question` (the spot in its sentence, one
sentence either side, the rule's question and options), takes the stored answer where
there is one, and asks a `Decider` for the rest: in requests of `QUESTIONS_PER_REQUEST`,
one after another, each checked against the spending limit by its worst case before it is
sent, each reply stored before the next request goes out. The stored answers then become
the `StepContext.choices` of a second run of the steps (`app.script`), where the rule
itself emits the edits of the chosen reading.

Nothing here knows a network or a file: the decider and the store are handed in
(`Decider`, `ChoiceStore`), so every test runs on fakes and the real client is wired only
at the program's entry points. Without a decider, without a limit, or with a limit that
is too low, no request is sent and the rules' own readings stay; whatever fails, the
chooser returns and the job goes on.

A question's key is made of everything the decider is shown and of nothing else (no
offsets, chapter or voice), so equal spots share one answer, and an answer is asked for
again only when the question, the prompt or the model changed.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal, Protocol

from sci2audio.app.cost import (
    PRICES,
    PRICES_DATE,
    Budget,
    Usage,
    cost,
    estimate_cost,
    proposed_limit,
    worst_case,
)
from sci2audio.app.prompt import NO_OPTION, PROMPT_VERSION, request_bytes
from sci2audio.core import Document
from sci2audio.textprep import Doubt, DoubtOutcome, Option, StepRun
from sci2audio.textprep.utterances import sentence_window

QUESTIONS_PER_REQUEST = 20
CONTEXT_CAP = 600  # characters per sentence string, cut from the end far from the spot
SPOT_OPEN, SPOT_CLOSE = "\N{LEFT WHITE SQUARE BRACKET}", "\N{RIGHT WHITE SQUARE BRACKET}"
REFUSED = "refused"  # stored for a spot the decider would not answer: not asked again
_KEY_FORMAT = 1


@dataclass(frozen=True)
class Question:
    """One doubt as the decider sees it: printed text only, the rule's own choice not
    marked."""

    key: str
    kind: str
    language: str
    before: str  # the sentence before, "" at the block's start
    sentence: str  # the sentence or sentences holding the spot, the spot between the marks
    after: str  # the sentence after, "" at the block's end
    question: str
    options: tuple[Option, ...]


@dataclass(frozen=True)
class Reply:
    """What one request gave."""

    choices: Mapping[str, str]  # key -> option id | "none" | "unsure"
    usage: Usage = field(default_factory=Usage)
    # "" | refusal | cut-off | bad-answer | key | model | billing | rate | network | error
    failure: str = ""
    stop: bool = False  # send nothing more in this job


class Decider(Protocol):
    """Whatever answers questions. One call is one request; it never raises: a failure
    is a `Reply` that names it."""

    model: str

    def decide(self, questions: Sequence[Question]) -> Reply: ...


@dataclass(frozen=True)
class DeciderSource:
    """Where deciders come from, handed to the jobs by the program's entry points."""

    make: Callable[[str], Decider]  # model id -> decider
    available: Callable[[], bool]  # a key is set and the client library can be loaded
    host: str = ""  # the one host requests go to, for what the person is told
    # what a source that is not available lacks, for what the person is told: "key",
    # "library" or "" for nothing; None: the source does not say
    missing: Callable[[], str] | None = None
    # whether the process's environment holds a key, told without looking anywhere else,
    # so that nothing opens the system keychain for a person with the chooser off (#1689);
    # None: the source does not say
    in_environment: Callable[[], bool] | None = None


class ChoiceStore(Protocol):
    """The stored answers of one document and what its requests have cost."""

    def get(self, key: str) -> str | None: ...

    def put(self, model: str, answers: Mapping[str, str], usage: Usage) -> None: ...

    def spent(self) -> Mapping[str, Usage]: ...

    def stamp(self) -> str: ...  # a hash of the stored answers, "" when there are none


@dataclass(frozen=True)
class Spending:
    """Where the chooser stands: what is to ask and what it costs, live after every reply
    and as the job's summary."""

    model: str
    spots: int  # live doubts
    stored: int  # of them, answered before this job
    to_ask: int  # questions this job would send: in the chosen chapters, each once
    decided: int = 0  # of them, answered so far
    requests: int = 0  # planned
    requests_done: int = 0  # sent, a refused request's halves counted too
    usage: Usage = field(default_factory=Usage)  # this job's
    cost: float = 0.0  # this job's, in dollars
    spent_before: float = 0.0  # the document's earlier requests, every model
    estimate: float = 0.0  # what the planned requests are expected to cost
    proposed: float = 0.0  # the limit proposed: spent_before plus the worst case, rounded up
    limit: float | None = None
    stopped: str = ""  # "" | limit | no-limit | no-key | cancelled | a Reply's failure
    prices_date: str = PRICES_DATE


@dataclass(frozen=True)
class DoubtRow:
    """A doubt, the option the script takes for it, and who decided."""

    doubt: Doubt
    chosen: str
    # ai | ai-none | ai-unsure | refused | limit | failed | not-asked | no-key | not-live
    by: str


@dataclass(frozen=True)
class Choosing:
    """What the chooser did for one document."""

    spending: Spending
    rows: tuple[DoubtRow, ...] = ()


@dataclass(frozen=True)
class Chooser:
    """What a job hands `prepare_script` to have doubts decided."""

    model: str
    store: ChoiceStore
    decider: Decider | None = None  # None: stored answers only
    limit: float | Literal["proposed"] | None = None  # dollars for the document, all told
    tell: Callable[[Spending], None] | None = None
    cancel: threading.Event | None = None


Found = Sequence[tuple[DoubtOutcome, Question]]
Choices = tuple[tuple[str, str], ...]


def question_key(
    model: str,
    *,
    kind: str,
    language: str,
    before: str,
    sentence: str,
    after: str,
    question: str,
    options: Sequence[Option],
) -> str:
    """The key an answer is stored under: a hash of the model, the prompt's version and
    everything the question shows."""
    data = {
        "format": _KEY_FORMAT,
        "prompt": PROMPT_VERSION,
        "model": model,
        "kind": kind,
        "language": language,
        "before": before,
        "sentence": sentence,
        "after": after,
        "question": question,
        "options": [[option.id, option.label] for option in options],
    }
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def questions_of(
    run: StepRun, model: str, blocks: Callable[[int], bool] | None = None
) -> list[tuple[DoubtOutcome, Question]]:
    """The run's live doubts, each with its question for this model, in the run's order;
    with `blocks`, only the doubts in blocks it is true for."""
    return [
        (outcome, _question(run.document, outcome.doubt, model))
        for outcome in run.doubts
        if outcome.live and (blocks is None or blocks(outcome.doubt.span.block))
    ]


def _question(document: Document, doubt: Doubt, model: str) -> Question:
    span = doubt.span
    text = document.blocks[span.block].text
    before, (start, end), after = sentence_window(text, span.start, span.end, document.language)
    spot = text[span.start : span.end]
    left, right = text[min(start, span.start) : span.start], text[span.end : max(end, span.end)]
    room = max(CONTEXT_CAP - len(spot), 0)
    keep_left = min(len(left), max(room // 2, room - len(right)))
    keep_right = min(len(right), room - keep_left)
    fields = {
        "kind": doubt.kind,
        "language": document.language,
        "before": text[before[0] : before[1]][-CONTEXT_CAP:],
        "sentence": f"{left[len(left) - keep_left :]}{SPOT_OPEN}{spot}{SPOT_CLOSE}"
        f"{right[:keep_right]}",
        "after": text[after[0] : after[1]][:CONTEXT_CAP],
        "question": doubt.question,
        "options": doubt.options,
    }
    return Question(key=question_key(model, **fields), **fields)


def _for_model(question: Question, model: str) -> Question:
    """The question under the key another model's answer would have."""
    key = question_key(
        model,
        kind=question.kind,
        language=question.language,
        before=question.before,
        sentence=question.sentence,
        after=question.after,
        question=question.question,
        options=question.options,
    )
    return replace(question, key=key)


def stored_choices(found: Found, store: ChoiceStore) -> Choices:
    """The choices for a run of the steps: each doubt whose stored answer is one of its
    options and not the rule's own, as sorted (doubt id, option id) pairs."""
    choices = set()
    for outcome, question in found:
        answer = store.get(question.key)
        doubt = outcome.doubt
        if answer is not None and answer != doubt.rule and doubt.offers(answer):
            choices.add((doubt.id, answer))
    return tuple(sorted(choices))


@dataclass(frozen=True)
class _Plan:
    batches: tuple[tuple[Question, ...], ...]  # what to ask, cut into requests
    spending: Spending
    asked: frozenset[str] = field(default_factory=frozenset)  # the keys in `batches`


def _plan(
    found: Found, store: ChoiceStore, model: str, blocks: Callable[[int], bool] | None
) -> _Plan:
    """What would be asked, without asking: the questions in `blocks` that have no stored
    answer, each key once, and what they are expected to cost."""
    ask: dict[str, Question] = {}
    stored = 0
    for outcome, question in found:
        if store.get(question.key) is not None:
            stored += 1
        elif blocks is None or blocks(outcome.doubt.span.block):
            ask.setdefault(question.key, question)
    questions = tuple(ask.values())
    batches = tuple(
        questions[at : at + QUESTIONS_PER_REQUEST]
        for at in range(0, len(questions), QUESTIONS_PER_REQUEST)
    )
    estimate = estimate_cost([(request_bytes(batch), len(batch)) for batch in batches], model)
    spent = spent_dollars(store)
    spending = Spending(
        model,
        spots=len(found),
        stored=stored,
        to_ask=len(questions),
        requests=len(batches),
        spent_before=spent,
        estimate=estimate.dollars,
        proposed=proposed_limit(spent, estimate.worst),
    )
    return _Plan(batches, spending, frozenset(ask))


def spent_dollars(store: ChoiceStore) -> float:
    """What the document's requests have cost so far, every model counted. A model this
    version has no price for cannot be counted and cannot be asked either."""
    return sum(cost(usage, model) for model, usage in store.spent().items() if model in PRICES)


def figures(
    found: Found, store: ChoiceStore, model: str, blocks: Callable[[int], bool] | None = None
) -> Spending:
    """What asking `model` about these doubts would come to; no request is sent. The
    questions may have been made for another model: an answer counts as stored only when
    this model gave it."""
    return _plan(
        [(outcome, _for_model(question, model)) for outcome, question in found],
        store,
        model,
        blocks,
    ).spending


# why a question the chooser meant to ask has no answer, by what stopped it
_UNANSWERED = {"limit": "limit", "no-key": "no-key", "no-limit": "not-asked"}
_CANCELLED = "cancelled"


def settle(chooser: Chooser, found: Found, blocks: Callable[[int], bool] | None = None) -> Choosing:
    """Ask the chooser's decider about the doubts that have no stored answer and store
    what it says; return what was done, with a row for every doubt in `found`.

    `found` are a run's live doubts with their questions for the chooser's model
    (`questions_of`). With `blocks`, only doubts in blocks it is true for are asked about
    (the chosen chapters); the others still take an answer an equal spot was given.
    """
    store, model, decider = chooser.store, chooser.model, chooser.decider
    plan = _plan(found, store, model, blocks)
    limit = plan.spending.proposed if chooser.limit == "proposed" else chooser.limit
    stopped = ""
    if plan.batches:
        stopped = "no-key" if decider is None else "no-limit" if limit is None else ""
    budget = None
    if plan.batches and decider is not None and limit is not None:
        budget = Budget(limit, plan.spending.spent_before)
        # known before anything is told, so that the first figures told say whether a
        # request follows: a job shows its choosing phase by them
        first = plan.batches[0]
        if chooser.cancel is not None and chooser.cancel.is_set():
            stopped = _CANCELLED
        elif not budget.allows(worst_case(request_bytes(first), len(first), model)):
            stopped = "limit"
    spending = replace(plan.spending, limit=limit, stopped=stopped)
    told = _tell(chooser, spending)
    failed: set[str] = set()
    if decider is not None and budget is not None:
        # a batch, and whether a refusal may still split it
        queue = deque((batch, len(batch) > 1) for batch in plan.batches)
        while queue and not stopped:
            batch, may_split = queue.popleft()
            if chooser.cancel is not None and chooser.cancel.is_set():
                stopped = _CANCELLED
                break
            if not budget.allows(worst_case(request_bytes(batch), len(batch), model)):
                stopped = "limit"
                break
            reply, answers = _ask(decider, batch)
            if reply.failure == "refusal":
                if may_split:
                    half = len(batch) // 2
                    queue.extendleft([(batch[half:], False), (batch[:half], False)])
                else:
                    answers = dict.fromkeys((question.key for question in batch), REFUSED)
            if not (reply.failure == "refusal" and may_split):
                failed.update(question.key for question in batch if question.key not in answers)
            # every reply is stored before the next request: what was paid for is kept
            # whatever happens next. A request that never left costs and stores nothing.
            if answers or reply.usage != Usage():
                store.put(model, answers, reply.usage)
            used = cost(reply.usage, model)
            budget.charge(used)
            if reply.stop:
                stopped = reply.failure or "error"
            spending = replace(
                spending,
                decided=spending.decided + len(answers),
                requests_done=spending.requests_done + 1,
                usage=spending.usage + reply.usage,
                cost=spending.cost + used,
                stopped=stopped,
            )
            told = _tell(chooser, spending)
    spending = replace(spending, stopped=stopped)
    if spending != told:
        _tell(chooser, spending)
    left = "failed" if stopped not in _UNANSWERED and stopped != _CANCELLED else "not-asked"
    rows = []
    for outcome, question in found:
        answer = store.get(question.key)
        doubt = outcome.doubt
        if answer is None:
            if question.key not in plan.asked:
                by = "not-asked"  # outside the chosen chapters
            elif question.key in failed:
                by = "failed"
            else:
                by = _UNANSWERED.get(stopped, left)
            rows.append(DoubtRow(doubt, doubt.rule, by))
        elif answer in NO_OPTION:
            rows.append(DoubtRow(doubt, doubt.rule, f"ai-{answer}"))
        elif answer == REFUSED:
            rows.append(DoubtRow(doubt, doubt.rule, REFUSED))
        elif doubt.offers(answer):
            rows.append(DoubtRow(doubt, answer, "ai"))
        else:  # an answer no reply for this question could have given: a damaged store
            rows.append(DoubtRow(doubt, doubt.rule, "failed"))
    return Choosing(spending, tuple(rows))


def _tell(chooser: Chooser, spending: Spending) -> Spending:
    if chooser.tell is not None:
        chooser.tell(spending)
    return spending


def _ask(decider: Decider, batch: Sequence[Question]) -> tuple[Reply, dict[str, str]]:
    """One request, and the answers of its reply that the questions allow. A decider
    should never raise; one that does, or returns something else than a `Reply`, is a
    failure that stops the requests, never the job."""
    try:
        reply = decider.decide(batch)
        if not isinstance(reply, Reply):
            raise TypeError(f"decide must return a Reply, got {type(reply).__name__}")
        answers: dict[str, str] = {}
        if not reply.failure:
            for question in batch:
                answer = reply.choices.get(question.key)
                if answer in NO_OPTION or any(answer == o.id for o in question.options):
                    answers[question.key] = str(answer)
        return reply, answers
    except Exception:
        return Reply({}, failure="error", stop=True), {}


def choose(
    chooser: Chooser, run: StepRun, blocks: Callable[[int], bool] | None = None
) -> tuple[Choosing, Choices]:
    """Settle the doubts of a run of the steps: what was done, with a row for every doubt
    of the run in its order (one that is not live keeps its rule), and the choices for the
    second run. A stored answer is a choice for every live doubt it fits, asked about in
    this job or not."""
    found = questions_of(run, chooser.model)
    choosing = settle(chooser, found, blocks)
    settled = iter(choosing.rows)
    rows = tuple(
        next(settled) if outcome.live else DoubtRow(outcome.doubt, outcome.doubt.rule, "not-live")
        for outcome in run.doubts
    )
    return replace(choosing, rows=rows), stored_choices(found, chooser.store)
