"""The AI chooser (#1651): doubts become questions, a decider answers within a spending
limit, every reply is stored, and the steps run again with the choices. Every decider here
is a fake; nothing opens a connection."""

import ast
import json
import threading
from collections.abc import Iterator, Sequence
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from app_helpers import document_with
from chooser_helpers import (
    MODEL,
    OPTIONS,
    Brackets,
    FakeDecider,
    MemoryStore,
    check_decider,
    marked,
    sample_questions,
)
from hypothesis import given
from hypothesis import strategies as st

import sci2audio.app
from sci2audio.app import JobSettings, prepare_script
from sci2audio.app.choices import ChoiceFile
from sci2audio.app.chooser import (
    CONTEXT_CAP,
    QUESTIONS_PER_REQUEST,
    Chooser,
    Choosing,
    DoubtRow,
    Question,
    Reply,
    Spending,
    figures,
    question_key,
    questions_of,
    settle,
    stored_choices,
)
from sci2audio.app.chunks import clean_work_folder
from sci2audio.app.cost import (
    CHARS_PER_TOKEN,
    CHEAPER_MODEL,
    OUTPUT_BASE,
    OUTPUT_PER_QUESTION,
    OVERHEAD_TOKENS,
    PRICES,
    PRICES_DATE,
    Budget,
    CostEstimate,
    Usage,
    cost,
    estimate_cost,
    max_tokens,
    proposed_limit,
    worst_case,
)
from sci2audio.app.prompt import (
    PROMPT_VERSION,
    SCHEMA,
    SYSTEM,
    read_answer,
    request_bytes,
    user_message,
)
from sci2audio.app.script import ScriptResult
from sci2audio.core import Document, Edit, Section
from sci2audio.testing import make_document, no_network
from sci2audio.textprep import Category, NumbersStep, Stage, StepContext, TextStep, run_steps

P, H = "paragraph", "heading"
AI = JobSettings(ai=True)
STEPS = [Brackets()]
SOMMER = "Wir trafen uns wieder (Sommer, 2019) am See."
OPEN, CLOSE = "\N{LEFT WHITE SQUARE BRACKET}", "\N{RIGHT WHITE SQUARE BRACKET}"


@pytest.fixture(autouse=True)
def _offline() -> Iterator[None]:
    with no_network() as attempts:
        yield
    assert attempts == []


def one_spot() -> Document:
    return make_document([(P, f"Es regnete. {SOMMER} Es war warm.")], "de")


@cache
def spots(count: int) -> Document:
    """A document with `count` different unsure spots, one per paragraph."""
    return make_document([(P, f"Study {n} (Name{n}, 2019) agrees.") for n in range(count)])


def chooser(decider=None, limit: Any = 1.0, store=None, **more: Any) -> Chooser:  # type: ignore[no-untyped-def]
    return Chooser(MODEL, store if store is not None else MemoryStore(), decider, limit, **more)


def said(result: ScriptResult) -> str:
    return " ".join(utterance.text for utterance in result.utterances if not utterance.pause)


def done(result: ScriptResult) -> Choosing:
    assert result.choosing is not None
    return result.choosing


def by(result: ScriptResult) -> list[str]:
    return [row.by for row in done(result).rows]


# --- the behaviour by example -----------------------------------------------------------


def test_a_chosen_option_changes_the_script_and_is_stored() -> None:
    decider, store = FakeDecider("b"), MemoryStore()
    result = prepare_script(one_spot(), AI, STEPS, chooser=chooser(decider, store=store))
    assert "(Sommer, 2019)" in said(result)
    assert result.run.accepted == ()
    row = done(result).rows[0]
    assert (row.by, row.chosen, row.doubt.rule) == ("ai", "b", "a")
    (question,) = decider.calls[0]
    assert store.get(question.key) == "b"
    spending = done(result).spending
    assert (spending.spots, spending.stored, spending.to_ask) == (1, 0, 1)
    assert (spending.decided, spending.requests, spending.requests_done) == (1, 1, 1)
    assert spending.usage == Usage(100, 10, requests=1)
    assert spending.cost == pytest.approx(cost(Usage(100, 10), MODEL))
    assert (spending.limit, spending.stopped, spending.model) == (1.0, "", MODEL)
    assert spending.prices_date == PRICES_DATE


def test_a_second_run_asks_nothing_and_says_the_same() -> None:
    store = MemoryStore()
    first = prepare_script(one_spot(), AI, STEPS, chooser=chooser(FakeDecider("b"), store=store))
    failing = FakeDecider(failures=lambda questions: AssertionError("no request may be sent"))
    again = prepare_script(one_spot(), AI, STEPS, chooser=chooser(failing, store=store))
    assert failing.calls == []
    assert again.utterances == first.utterances
    assert by(again) == ["ai"]
    spending = done(again).spending
    assert (spending.stored, spending.to_ask, spending.requests) == (1, 0, 0)
    # replay needs neither a decider nor a limit
    replayed = prepare_script(one_spot(), AI, STEPS, chooser=chooser(None, None, store))
    assert replayed.utterances == first.utterances
    assert done(replayed).spending.stopped == ""


@pytest.mark.parametrize(("answer", "row"), [("unsure", "ai-unsure"), ("none", "ai-none")])
def test_an_answer_that_takes_no_option_keeps_the_rule_and_is_not_asked_again(
    answer: str, row: str
) -> None:
    decider, store = FakeDecider(answer), MemoryStore()
    result = prepare_script(one_spot(), AI, STEPS, chooser=chooser(decider, store=store))
    assert "Sommer" not in said(result)
    assert by(result) == [row]
    assert done(result).rows[0].chosen == "a"
    assert list(store.answers.values()) == [answer]
    again = prepare_script(one_spot(), AI, STEPS, chooser=chooser(decider, store=store))
    assert len(decider.calls) == 1
    assert by(again) == [row]


def test_the_rules_own_option_is_stored_and_runs_the_steps_once() -> None:
    decider, store = FakeDecider("a"), MemoryStore()
    result = prepare_script(one_spot(), AI, STEPS, chooser=chooser(decider, store=store))
    assert "Sommer" not in said(result)
    assert by(result) == ["ai"]
    assert list(store.answers.values()) == ["a"]
    assert stored_choices(questions_of(result.run, MODEL), store) == ()


def test_without_a_limit_no_request_is_sent() -> None:
    decider = FakeDecider("b")
    result = prepare_script(one_spot(), AI, STEPS, chooser=chooser(decider, None))
    assert decider.calls == []
    assert done(result).spending.stopped == "no-limit"
    assert by(result) == ["not-asked"]
    assert "Sommer" not in said(result)


def test_the_proposed_limit_asks() -> None:
    decider = FakeDecider("b")
    result = prepare_script(one_spot(), AI, STEPS, chooser=chooser(decider, "proposed"))
    assert len(decider.calls) == 1
    spending = done(result).spending
    assert spending.limit == spending.proposed == 0.1
    assert by(result) == ["ai"]


def test_a_limit_below_the_first_requests_worst_case_sends_nothing() -> None:
    decider, store = FakeDecider("b"), MemoryStore()
    result = prepare_script(one_spot(), AI, STEPS, chooser=chooser(decider, 0.0001, store))
    assert decider.calls == []
    assert done(result).spending.stopped == "limit"
    assert by(result) == ["limit"]
    assert store.puts == []


def test_the_first_figures_told_say_whether_a_request_follows() -> None:
    def first(limit: Any, decider: Any = None, cancel: Any = None) -> Spending:
        told: list[Spending] = []
        decider = FakeDecider("b") if decider is None else decider
        made = chooser(decider, limit, tell=told.append, cancel=cancel)
        prepare_script(one_spot(), AI, STEPS, chooser=made)
        assert told[0].requests_done == 0
        assert len(told) == 1 + len(decider.calls)
        return told[0]

    assert first(1.0).stopped == ""
    assert first(0.0001).stopped == "limit"
    assert first(None).stopped == "no-limit"
    cancelled = threading.Event()
    cancelled.set()
    assert first(1.0, cancel=cancelled).stopped == "cancelled"


def test_without_a_decider_the_rules_decide() -> None:
    result = prepare_script(one_spot(), AI, STEPS, chooser=chooser(None))
    assert done(result).spending.stopped == "no-key"
    assert by(result) == ["no-key"]
    assert "Sommer" not in said(result)


def test_with_the_chooser_off_nothing_is_asked_and_nothing_differs() -> None:
    plain = prepare_script(one_spot(), JobSettings(), STEPS)
    assert plain.choosing is None
    decider, store = FakeDecider("b"), MemoryStore()
    off = prepare_script(one_spot(), JobSettings(), STEPS, chooser=chooser(decider, store=store))
    assert off == plain
    assert decider.calls == []
    assert store.puts == []
    none = prepare_script(one_spot(), AI, STEPS, chooser=None)
    assert none == replace(plain)
    assert none.choosing is None


def test_a_document_without_doubts_sends_nothing() -> None:
    decider = FakeDecider("b")
    result = prepare_script(
        make_document([(P, "No bracket.")]), AI, STEPS, chooser=chooser(decider)
    )
    assert decider.calls == []
    assert result.choosing == Choosing(Spending(MODEL, 0, 0, 0, limit=1.0), ())


# --- failures ---------------------------------------------------------------------------


def test_a_refused_batch_is_split_once_and_what_stays_refused_is_stored() -> None:
    def refuse(questions: Sequence[Question]) -> Reply | None:
        if any("Name2," in marked(question) for question in questions):
            return Reply({}, Usage(50, 5, requests=1), failure="refusal")
        return None

    decider, store = FakeDecider("b", refuse), MemoryStore()
    result = prepare_script(spots(4), AI, STEPS, chooser=chooser(decider, store=store))
    assert [len(call) for call in decider.calls] == [4, 2, 2]
    assert by(result) == ["ai", "ai", "refused", "refused"]
    assert sorted(store.answers.values()) == ["b", "b", "refused", "refused"]
    assert done(result).spending.usage == Usage(200, 30, requests=3)
    assert done(result).spending.stopped == ""
    again = prepare_script(spots(4), AI, STEPS, chooser=chooser(decider, store=store))
    assert len(decider.calls) == 3
    assert by(again) == ["ai", "ai", "refused", "refused"]
    assert again.utterances == result.utterances


def test_a_single_refused_question_is_stored_as_refused() -> None:
    decider, store = FakeDecider("b", {1: Reply({}, failure="refusal")}), MemoryStore()
    result = prepare_script(one_spot(), AI, STEPS, chooser=chooser(decider, store=store))
    assert len(decider.calls) == 1
    assert by(result) == ["refused"]
    assert list(store.answers.values()) == ["refused"]
    assert "Sommer" not in said(result)


@pytest.mark.parametrize("failure", ["cut-off", "bad-answer"])
def test_a_reply_that_cannot_be_read_leaves_its_batch_to_the_rule_and_goes_on(
    failure: str,
) -> None:
    decider = FakeDecider("b", {2: Reply({}, Usage(900, 64, requests=1), failure=failure)})
    store = MemoryStore()
    result = prepare_script(spots(45), AI, STEPS, chooser=chooser(decider, 5.0, store))
    assert [len(call) for call in decider.calls] == [20, 20, 5]
    assert by(result) == ["ai"] * 20 + ["failed"] * 20 + ["ai"] * 5
    assert len(store.answers) == 25
    assert done(result).spending.stopped == ""
    # the request was paid for although nothing could be read
    assert store.spent()[MODEL].input == 100 + 900 + 100


def test_a_spot_the_reply_leaves_out_keeps_the_rule_and_is_asked_next_time() -> None:
    decider = FakeDecider(lambda question: None if "Name1," in marked(question) else "b")
    store = MemoryStore()
    result = prepare_script(spots(3), AI, STEPS, chooser=chooser(decider, store=store))
    assert by(result) == ["ai", "failed", "ai"]
    assert len(store.answers) == 2
    prepare_script(spots(3), AI, STEPS, chooser=chooser(decider, store=store))
    assert [len(call) for call in decider.calls] == [3, 1]


def test_an_answer_the_question_does_not_allow_is_dropped() -> None:
    def sloppy(questions: Sequence[Question]) -> Reply:
        first, second, third = questions
        return Reply({first.key: "d", second.key: "refused", third.key: "b", "other": "a"})

    store = MemoryStore()
    result = prepare_script(
        spots(3), AI, STEPS, chooser=chooser(FakeDecider("b", sloppy), 1, store)
    )
    assert by(result) == ["failed", "failed", "ai"]
    assert list(store.answers.values()) == ["b"]


@pytest.mark.parametrize("failure", ["key", "model", "billing", "rate", "network", "error"])
def test_a_failure_that_stops_sends_nothing_more_and_stores_nothing(failure: str) -> None:
    decider = FakeDecider("b", {2: Reply({}, failure=failure, stop=True)})
    store = MemoryStore()
    result = prepare_script(spots(45), AI, STEPS, chooser=chooser(decider, 5.0, store))
    assert len(decider.calls) == 2
    assert by(result) == ["ai"] * 20 + ["failed"] * 25
    assert done(result).spending.stopped == failure
    assert len(store.answers) == 20
    assert "(Name0, 2019)" in said(result)
    assert "(Name20, 2019)" not in said(result)


def test_a_decider_that_raises_all_the_same_stops_as_an_error() -> None:
    decider = FakeDecider("b", {1: RuntimeError("boom")})
    result = prepare_script(spots(45), AI, STEPS, chooser=chooser(decider, 5.0))
    assert len(decider.calls) == 1
    assert done(result).spending.stopped == "error"
    assert by(result) == ["failed"] * 45


def test_a_step_that_fails_in_the_second_run_is_a_problem_as_in_any_run() -> None:
    class FailsOnChoices(TextStep):
        id = "fails-on-choices"
        languages = ("de",)
        category = Category.NUMBERS_AND_UNITS
        stage = Stage.INLINE

        def find(self, document: Document, context: StepContext) -> list[Edit]:
            if context.choices:
                raise RuntimeError("it broke")
            return []

    steps = [Brackets(), FailsOnChoices()]
    result = prepare_script(one_spot(), AI, steps, chooser=chooser(FakeDecider("b")))
    assert [problem.step for problem in result.run.problems] == ["fails-on-choices"]
    assert "(Sommer, 2019)" in said(result)


# --- requests ---------------------------------------------------------------------------


def test_45_questions_go_in_3_requests_one_after_another() -> None:
    assert QUESTIONS_PER_REQUEST == 20
    decider, told = FakeDecider("b"), []
    result = prepare_script(spots(45), AI, STEPS, chooser=chooser(decider, 5.0, tell=told.append))
    assert [len(call) for call in decider.calls] == [20, 20, 5]
    assert decider.asked == [f"(Name{n}, 2019)" for n in range(45)]
    assert [(s.decided, s.requests_done) for s in told] == [(0, 0), (20, 1), (40, 2), (45, 3)]
    assert {(s.to_ask, s.requests, s.spots) for s in told} == {(45, 3, 45)}
    assert told[-1] == done(result).spending
    assert told[0].estimate > 0
    assert told[0].proposed >= told[0].estimate
    assert told[1].cost == pytest.approx(cost(Usage(100, 200), MODEL))


def test_the_store_is_written_after_every_reply(tmp_path: Path) -> None:
    path = tmp_path / "work" / "choices.json"
    decider = FakeDecider("b", {2: KeyboardInterrupt()})
    with pytest.raises(KeyboardInterrupt):
        prepare_script(spots(45), AI, STEPS, chooser=chooser(decider, 5.0, ChoiceFile(path)))
    kept = ChoiceFile(path)
    assert [kept.get(question.key) for question in decider.calls[0]] == ["b"] * 20
    assert [kept.get(question.key) for question in decider.calls[1]] == [None] * 20
    assert kept.spent() == {MODEL: Usage(100, 200, requests=1)}
    # the next run asks only what is left
    after = FakeDecider("b")
    prepare_script(spots(45), AI, STEPS, chooser=chooser(after, 5.0, ChoiceFile(path)))
    assert [len(call) for call in after.calls] == [20, 5]


def test_a_cancel_between_requests_keeps_the_paid_answers() -> None:
    cancel = threading.Event()

    def cancel_after_the_first(questions: Sequence[Question]) -> None:
        cancel.set()

    decider, store = FakeDecider("b", cancel_after_the_first), MemoryStore()
    result = prepare_script(
        spots(45), AI, STEPS, chooser=chooser(decider, 5.0, store, cancel=cancel)
    )
    assert len(decider.calls) == 1
    assert len(store.answers) == 20
    assert by(result) == ["ai"] * 20 + ["not-asked"] * 25
    assert done(result).spending.stopped == "cancelled"


def test_equal_spots_are_asked_once() -> None:
    document = make_document([(P, SOMMER), (P, "Anders (Winter, 2020) hier."), (P, SOMMER)], "de")
    decider = FakeDecider(lambda question: "b" if "Sommer" in marked(question) else "a")
    result = prepare_script(document, AI, STEPS, chooser=chooser(decider))
    assert decider.asked == ["(Sommer, 2019)", "(Winter, 2020)"]
    assert by(result) == ["ai", "ai", "ai"]
    assert [row.chosen for row in done(result).rows] == ["b", "a", "b"]
    assert said(result).count("(Sommer, 2019)") == 2
    spending = done(result).spending
    assert (spending.spots, spending.to_ask, spending.decided) == (3, 2, 2)


def chapters() -> Document:
    blocks = [
        (H, "1 Intro"),
        (P, SOMMER),
        (H, "2 More"),
        (P, SOMMER),
        (P, "Anders (Winter, 2020) hier."),
    ]
    sections = (Section("1 Intro", 1, 0, 2), Section("2 More", 1, 2, 5))
    return document_with(blocks, sections, language="de")


def test_a_doubt_outside_the_chosen_chapters_is_not_asked_but_takes_a_stored_answer() -> None:
    decider, store = FakeDecider("b"), MemoryStore()
    only_first = replace(AI, chapters=(0,))
    result = prepare_script(chapters(), only_first, STEPS, chooser=chooser(decider, store=store))
    assert decider.asked == ["(Sommer, 2019)"]
    assert by(result) == ["ai", "ai", "not-asked"]
    # the equal spot in the other chapter is read as chosen, should it be made later
    assert [edit.span.block for edit in result.run.accepted] == [4]
    assert done(result).spending.to_ask == 1
    both = prepare_script(chapters(), AI, STEPS, chooser=chooser(decider, store=store))
    assert decider.asked == ["(Sommer, 2019)", "(Winter, 2020)"]
    assert by(both) == ["ai", "ai", "ai"]


def test_a_doubt_that_is_not_live_is_never_asked() -> None:
    off = replace(AI, switched_off=frozenset({Category.CITATIONS}))
    decider = FakeDecider("b")
    result = prepare_script(one_spot(), off, STEPS, chooser=chooser(decider))
    assert decider.calls == []
    assert by(result) == ["not-live"]
    assert done(result).rows[0].chosen == "a"
    assert done(result).spending.spots == 0
    assert questions_of(result.run, MODEL) == []


def test_the_figures_need_no_request_and_count_each_model_by_its_own_answers() -> None:
    store = MemoryStore()
    result = prepare_script(spots(45), AI, STEPS, chooser=chooser(FakeDecider("b"), 5.0, store))
    found = questions_of(result.run, MODEL)
    done = figures(found, store, MODEL)
    assert (done.spots, done.stored, done.to_ask, done.requests) == (45, 45, 0, 0)
    assert done.estimate == 0.0
    assert done.spent_before == pytest.approx(cost(Usage(300, 450), MODEL))
    assert done.proposed == proposed_limit(done.spent_before, 0.0)
    cheaper = figures(found, store, CHEAPER_MODEL)
    assert (cheaper.model, cheaper.stored, cheaper.to_ask, cheaper.requests) == (
        CHEAPER_MODEL,
        0,
        45,
        3,
    )
    assert 0 < cheaper.estimate < cheaper.proposed
    assert figures(found, store, MODEL, lambda block: block < 10).spots == 45


# --- the limit --------------------------------------------------------------------------


class Gated:
    """A decider that checks, before it answers, that the limit allows its request."""

    def __init__(self, store: MemoryStore, limit: float, share: float) -> None:
        self.model, self.store, self.limit, self.share = MODEL, store, limit, share
        self.asked = 0

    def decide(self, questions: Sequence[Question]) -> Reply:
        spent = sum(cost(usage, model) for model, usage in self.store.spent().items())
        worst = worst_case(request_bytes(questions), len(questions), MODEL)
        assert spent + worst <= self.limit + 2e-9
        self.asked += len(questions)
        # a request costs at most its worst case: at least a byte per token, and no more
        # output than max_tokens
        used = Usage(
            int((request_bytes(questions) + OVERHEAD_TOKENS) * self.share),
            int(max_tokens(len(questions)) * self.share),
            requests=1,
        )
        return Reply({question.key: "b" for question in questions}, used)


@given(
    count=st.integers(1, 70),
    limit=st.floats(0, 3, allow_nan=False),
    share=st.floats(0, 1),
    before=st.integers(0, 200_000),
)
def test_spending_plus_the_next_worst_case_never_passes_the_limit(
    count: int, limit: float, share: float, before: int
) -> None:
    store = MemoryStore()
    store.put(MODEL, {}, Usage(before, before // 10, requests=1))
    found = questions_of(run_steps(spots(count), StepContext("en"), STEPS), MODEL)
    decider = Gated(store, limit, share)
    choosing = settle(Chooser(MODEL, store, decider, limit), found)
    spent = sum(cost(usage, model) for model, usage in store.spent().items())
    assert spent <= limit + 2e-9 or decider.asked == 0
    assert choosing.spending.spent_before == pytest.approx(cost(Usage(before, before // 10), MODEL))
    if decider.asked < count:
        assert choosing.spending.stopped == "limit"


@given(
    count=st.integers(1, 70),
    share=st.floats(0, 1),
    before=st.integers(0, 200_000),
    above=st.floats(0, 2),
    proposed=st.booleans(),
)
def test_a_limit_at_or_above_the_proposed_one_cuts_no_request(
    count: int, share: float, before: int, above: float, proposed: bool
) -> None:
    store = MemoryStore()
    store.put(MODEL, {}, Usage(before, before // 10, requests=1))
    found = questions_of(run_steps(spots(count), StepContext("en"), STEPS), MODEL)
    limit = figures(found, store, MODEL).proposed + above
    decider = Gated(store, limit, share)
    choosing = settle(Chooser(MODEL, store, decider, "proposed" if proposed else limit), found)
    assert decider.asked == count
    assert choosing.spending.stopped == ""
    assert {row.by for row in choosing.rows} == {"ai"}


def test_the_proposed_limit_after_another_models_spend_still_sends_every_request() -> None:
    store = MemoryStore()
    store.put(MODEL, {}, Usage(20_000, 0, requests=1))  # 8 cents
    found = questions_of(run_steps(spots(45), StepContext("en"), STEPS), CHEAPER_MODEL)
    # every request costs all it can: nothing of the limit is left over by luck
    decider = FakeDecider(
        "b",
        model=CHEAPER_MODEL,
        usage=lambda questions: Usage(
            request_bytes(questions) + OVERHEAD_TOKENS, max_tokens(len(questions)), requests=1
        ),
    )
    choosing = settle(Chooser(CHEAPER_MODEL, store, decider, "proposed"), found)
    assert choosing.spending.spent_before == pytest.approx(0.08)
    assert choosing.spending.limit == choosing.spending.proposed == 0.1
    assert [len(call) for call in decider.calls] == [20, 20, 5]
    assert choosing.spending.stopped == ""
    assert {row.by for row in choosing.rows} == {"ai"}
    assert sum(cost(usage, model) for model, usage in store.spent().items()) <= 0.1


def test_the_budget_allows_a_request_only_within_the_limit() -> None:
    budget = Budget(0.5, 0.2)
    assert budget.allows(0.3)
    assert not budget.allows(0.31)
    budget.charge(0.25)
    assert budget.spent == pytest.approx(0.45)
    assert budget.allows(0.05)
    assert not budget.allows(0.06)
    assert not Budget(0.0, 0.0).allows(0.01)


# --- cost -------------------------------------------------------------------------------


def test_usage_adds_up_and_costs_by_the_models_prices() -> None:
    total = Usage(1, 2, 3, 4, 1) + Usage(10, 20, 30, 40, 1)
    assert total == Usage(11, 22, 33, 44, 2)
    assert Usage() == Usage(0, 0, 0, 0, 0)
    price = PRICES[MODEL]
    million = Usage(1_000_000, 1_000_000, 1_000_000, 1_000_000)
    assert cost(million, MODEL) == pytest.approx(
        price.input + price.output + price.cache_read + price.cache_write
    )
    assert cost(Usage(), MODEL) == 0.0
    assert cost(Usage(1000, 100), CHEAPER_MODEL) == pytest.approx((1000 * 0.10 + 100 * 0.50) / 1e6)


def test_the_worst_case_counts_a_token_per_byte_and_all_the_output_allowed() -> None:
    assert max_tokens(20) == 1024 + 64 * 20
    price = PRICES[MODEL]
    assert worst_case(10_000, 20, MODEL) == pytest.approx(
        ((10_000 + OVERHEAD_TOKENS) * price.input + max_tokens(20) * price.output) / 1e6
    )


def test_the_estimate_is_what_requests_of_this_size_are_expected_to_cost() -> None:
    assert estimate_cost([], MODEL) == CostEstimate(0, 0, 0.0, 0.0)
    estimate = estimate_cost([(5000, 20), (1000, 5)], MODEL)
    price = PRICES[MODEL]
    expected = (
        (5000 / CHARS_PER_TOKEN + OVERHEAD_TOKENS) * price.input
        + (OUTPUT_BASE + OUTPUT_PER_QUESTION * 20) * price.output
        + (1000 / CHARS_PER_TOKEN + OVERHEAD_TOKENS) * price.input
        + (OUTPUT_BASE + OUTPUT_PER_QUESTION * 5) * price.output
    ) / 1e6
    assert (estimate.questions, estimate.requests) == (25, 2)
    assert estimate.dollars == pytest.approx(expected)
    assert estimate.worst == pytest.approx(worst_case(5000, 20, MODEL) + worst_case(1000, 5, MODEL))
    assert estimate.dollars < estimate.worst


# The requests of the calibration run of 3 Dec 2026 (#1678): the request's bytes, its
# questions, and the input and output tokens the provider reported for it.
MEASURED = [(2432, 4, 1211, 66), (2265, 3, 1142, 56)]


@pytest.mark.parametrize(("size", "questions", "tokens_in", "tokens_out"), MEASURED)
def test_the_estimate_is_near_what_a_measured_request_cost_and_never_under_it(
    size: int, questions: int, tokens_in: int, tokens_out: int
) -> None:
    measured = cost(Usage(tokens_in, tokens_out), MODEL)
    estimate = estimate_cost([(size, questions)], MODEL)
    assert measured <= estimate.dollars <= 1.5 * measured
    assert estimate.worst >= 2 * measured


@pytest.mark.parametrize(
    ("spent", "worst", "proposed"),
    [
        (0.0, 0.0, 0.0),
        (0.0, 0.004, 0.1),
        (0.0, 0.1, 0.1),
        (0.0, 0.31, 0.4),
        (0.2, 0.1, 0.3),
        (0.07, 0.01, 0.1),  # 10 cents in all, not 10 cents above what is spent
        (0.0062, 0.001, 0.1),  # the calibration run: Opus had spent, Haiku was asked next
        (0.12, 0.0, 0.2),
        (1.0, 0.25, 1.3),
    ],
)
def test_the_proposed_limit_is_spent_plus_worst_case_in_whole_10_cents(
    spent: float, worst: float, proposed: float
) -> None:
    assert proposed_limit(spent, worst) == proposed


# --- questions --------------------------------------------------------------------------


def test_a_question_shows_the_spot_in_its_sentence_with_one_sentence_either_side() -> None:
    result = prepare_script(one_spot(), JobSettings(), STEPS)
    ((outcome, question),) = questions_of(result.run, MODEL)
    assert outcome.doubt.span.start == 34
    assert question.before == "Es regnete."
    assert question.sentence == f"Wir trafen uns wieder {OPEN}(Sommer, 2019){CLOSE} am See."
    assert question.after == "Es war warm."
    assert (question.kind, question.language) == ("citation-or-date", "de")
    assert question.question == "Is the bracket a citation of a source or a date?"
    assert question.options == OPTIONS
    assert len(question.key) == 64


def test_a_question_at_the_blocks_edge_has_no_sentence_beyond_it() -> None:
    document = make_document([(P, "Before it."), (P, SOMMER), (P, "After it.")], "de")
    ((_, question),) = questions_of(run_steps(document, StepContext("de"), STEPS), MODEL)
    assert (question.before, question.after) == ("", "")


def test_long_context_is_cut_from_the_far_end() -> None:
    long = "wort " * 300
    text = f"Davor {long}Ende. Anfang {long}(Sommer, 2019) {long}Schluss. Danach {long}Ende."
    ((_, question),) = questions_of(
        run_steps(make_document([(P, text)], "de"), StepContext("de"), STEPS), MODEL
    )
    assert CONTEXT_CAP == 600
    assert len(question.before) == 600
    assert question.before.endswith("Ende.")
    assert len(question.after) == 600
    assert question.after.startswith("Danach")
    assert len(question.sentence) == 600 + 2
    assert f"{OPEN}(Sommer, 2019){CLOSE}" in question.sentence
    assert not question.sentence.startswith("Anfang")
    assert not question.sentence.endswith("Schluss.")


def test_questions_can_be_limited_to_some_blocks() -> None:
    run = run_steps(chapters(), StepContext("de"), STEPS)
    assert len(questions_of(run, MODEL)) == 3
    assert [o.doubt.span.block for o, _ in questions_of(run, MODEL, lambda b: b >= 3)] == [3, 4]


FIELDS = {
    "kind": "citation-or-date",
    "language": "de",
    "before": "Es regnete.",
    "sentence": f"Wir trafen uns {OPEN}(Sommer, 2019){CLOSE}.",
    "after": "Es war warm.",
    "question": "Is it a citation?",
    "options": OPTIONS,
}


@pytest.mark.parametrize(
    "changed",
    [
        {"kind": "year-or-count"},
        {"language": "en"},
        {"before": "Es regnete nicht."},
        {"sentence": f"Wir trafen uns {OPEN}(Sommer, 2018){CLOSE}."},
        {"after": ""},
        {"question": "Is it a date?"},
        {"options": OPTIONS[::-1]},
        {"options": (OPTIONS[0], replace(OPTIONS[1], label="a season"))},
        {"options": (*OPTIONS, replace(OPTIONS[1], id="c"))},
    ],
)
def test_the_key_changes_with_anything_the_decider_is_shown(changed: dict) -> None:
    assert question_key(MODEL, **{**FIELDS, **changed}) != question_key(MODEL, **FIELDS)


def test_the_key_changes_with_the_model_and_the_prompt_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = question_key(MODEL, **FIELDS)
    assert key == question_key(MODEL, **FIELDS)
    assert question_key(CHEAPER_MODEL, **FIELDS) != key
    monkeypatch.setattr("sci2audio.app.chooser.PROMPT_VERSION", PROMPT_VERSION + 1)
    assert question_key(MODEL, **FIELDS) != key


def test_the_key_does_not_change_with_where_the_spot_stands() -> None:
    here = make_document([(P, SOMMER)], "de")
    there = make_document([(P, "Etwas anderes."), (H, "Titel"), (P, SOMMER)], "de")
    ((first, a),) = questions_of(run_steps(here, StepContext("de"), STEPS), MODEL)
    ((second, b),) = questions_of(run_steps(there, StepContext("de"), STEPS), MODEL)
    assert first.doubt.id != second.doubt.id
    assert a.key == b.key
    assert a == b


# --- the prompt -------------------------------------------------------------------------


def test_the_user_message_numbers_the_questions_and_names_no_rule() -> None:
    questions = sample_questions(2)
    message = json.loads(user_message(questions))
    assert message == {
        "questions": [
            {
                "id": number,
                "language": "en",
                "before": "It rained.",
                "sentence": questions[number].sentence,
                "after": "It was warm.",
                "question": "Is the bracket a citation of a source or a date?",
                "options": {"a": "a citation of a source", "b": "a date or period"},
            }
            for number in range(2)
        ]
    }
    assert OPEN in user_message(questions)  # not escaped
    assert request_bytes(questions) == len(SYSTEM.encode()) + len(user_message(questions).encode())
    assert PROMPT_VERSION == 1
    assert SCHEMA["properties"]["answers"]["items"]["properties"]["choice"]["enum"] == [
        "a",
        "b",
        "c",
        "d",
        "none",
        "unsure",
    ]
    assert OPEN in SYSTEM
    assert "unsure" in SYSTEM
    assert "none" in SYSTEM


def answer(*pairs: tuple[object, object]) -> str:
    return json.dumps({"answers": [{"id": number, "choice": choice} for number, choice in pairs]})


def test_an_answer_is_read_by_question_number() -> None:
    first, second, third = questions = sample_questions(3)
    read = read_answer(answer((2, "none"), (0, "b"), (1, "unsure")), questions)
    assert read == {first.key: "b", second.key: "unsure", third.key: "none"}


@pytest.mark.parametrize(
    ("pairs", "kept"),
    [
        ([(0, "a"), (2, "b")], [0, 2]),  # missing
        ([(0, "a"), (1, "a"), (1, "b"), (2, "b")], [0, 2]),  # repeated
        ([(0, "a"), (1, "a"), (1, "a"), (2, "b")], [0, 2]),  # repeated with the same answer
        ([(0, "a"), (1, "b"), (2, "b"), (3, "a"), (-1, "a")], [0, 1, 2]),  # out of range
        ([(0, "a"), (1, "c"), (2, "d")], [0]),  # a letter outside the options
    ],
)
def test_an_answer_that_is_wrong_for_one_question_drops_that_question_only(
    pairs: list[tuple[int, str]], kept: list[int]
) -> None:
    questions = sample_questions(3)
    read = read_answer(answer(*pairs), questions)
    assert list(read) == [questions[number].key for number in kept]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "I think it is a.",
        "[]",
        '{"answers": {}}',
        '{"choices": []}',
        '{"answers": ["a"]}',
        '{"answers": [{"id": "0", "choice": "a"}]}',
        '{"answers": [{"id": true, "choice": "a"}]}',
        '{"answers": [{"id": 0}]}',
        '{"answers": [{"id": 0, "choice": "e"}]}',
        '{"answers": [{"id": 0, "choice": "refused"}]}',
        '{"answers": [{"id": 0, "choice": "a", "why": "x"}]}',
        '{"answers": [], "more": 1}',
    ],
)
def test_text_that_is_not_the_schemas_json_is_no_answer(text: str) -> None:
    with pytest.raises(ValueError, match="answer"):
        read_answer(text, sample_questions(1))


# --- the file ---------------------------------------------------------------------------


def test_the_choice_file_keeps_answers_and_spending_per_model(tmp_path: Path) -> None:
    path = tmp_path / "choices.json"
    store = ChoiceFile(path)
    assert (store.get("k1"), store.spent(), store.stamp()) == (None, {}, "")
    assert not path.exists()
    store.put(MODEL, {"k1": "a", "k2": "none"}, Usage(100, 10, 1, 2, 1))
    first = store.stamp()
    store.put(MODEL, {"k3": "refused"}, Usage(50, 5, requests=1))
    store.put(CHEAPER_MODEL, {"k4": "unsure"}, Usage(7, 1, requests=1))
    store.put(MODEL, {}, Usage(1, 1, requests=1))
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "format": "sci2audio-choices",
        "version": 1,
        "answers": {"k1": "a", "k2": "none", "k3": "refused", "k4": "unsure"},
        "spent": {
            MODEL: {"input": 151, "output": 16, "cache_read": 1, "cache_write": 2, "requests": 3},
            CHEAPER_MODEL: {
                "input": 7,
                "output": 1,
                "cache_read": 0,
                "cache_write": 0,
                "requests": 1,
            },
        },
    }
    again = ChoiceFile(path)
    assert [again.get(key) for key in ("k1", "k2", "k3", "k4", "k5")] == [
        "a",
        "none",
        "refused",
        "unsure",
        None,
    ]
    assert again.spent() == {MODEL: Usage(151, 16, 1, 2, 3), CHEAPER_MODEL: Usage(7, 1, requests=1)}
    assert again.stamp() == store.stamp() != first != ""
    assert [p.name for p in tmp_path.iterdir()] == ["choices.json"]  # no partial file left
    # spending alone changes no answer, so nothing made from the answers is stale
    stamp = again.stamp()
    again.put(MODEL, {}, Usage(1, 1, requests=1))
    assert again.stamp() == stamp


HEAD = '{"format": "sci2audio-choices", "version": 1, "answers": '


@pytest.mark.parametrize(
    "text",
    [
        "",
        "{",
        "[]",
        '{"format": "other", "version": 1, "answers": {}, "spent": {}}',
        '{"format": "sci2audio-choices", "version": 2, "answers": {}, "spent": {}}',
        HEAD + '[], "spent": {}}',
        HEAD + '{"k": "e"}, "spent": {}}',
        HEAD + '{"k": 1}, "spent": {}}',
        HEAD + '{}, "spent": {"m": {"input": -1}}}',
        HEAD + '{}, "spent": {"m": {"input": "1"}}}',
        HEAD + "{}}",
        "�\x00",
    ],
)
def test_a_damaged_choice_file_reads_as_empty_and_is_written_anew(
    tmp_path: Path, text: str
) -> None:
    path = tmp_path / "choices.json"
    path.write_text(text, encoding="utf-8")
    store = ChoiceFile(path)
    assert (store.get("k"), store.spent(), store.stamp()) == (None, {}, "")
    store.put(MODEL, {"k": "b"}, Usage(1, 1, requests=1))
    assert ChoiceFile(path).get("k") == "b"


def test_a_choice_file_that_is_not_text_reads_as_empty(tmp_path: Path) -> None:
    path = tmp_path / "choices.json"
    path.write_bytes(b"\xff\xfe\x00")
    assert ChoiceFile(path).stamp() == ""
    folder = tmp_path / "folder.json"
    folder.mkdir()
    assert ChoiceFile(folder).get("k") is None


def test_with_a_damaged_choice_file_the_spots_are_asked_again(tmp_path: Path) -> None:
    path = tmp_path / "choices.json"
    decider = FakeDecider("b")
    prepare_script(one_spot(), AI, STEPS, chooser=chooser(decider, store=ChoiceFile(path)))
    path.write_text(path.read_text(encoding="utf-8")[:-20], encoding="utf-8")
    result = prepare_script(one_spot(), AI, STEPS, chooser=chooser(decider, store=ChoiceFile(path)))
    assert len(decider.calls) == 2
    assert by(result) == ["ai"]


def test_the_choice_file_survives_cleaning_the_work_folder(tmp_path: Path) -> None:
    work = tmp_path / "work"
    (work / "chunks").mkdir(parents=True)
    (work / "chunks" / "a.wav").write_bytes(b"0" * 10)
    ChoiceFile(work / "choices.json").put(MODEL, {"k": "b"}, Usage(1, 1, requests=1))
    assert clean_work_folder(work) == 10
    assert ChoiceFile(work / "choices.json").get("k") == "b"


# --- the helpers and the modules --------------------------------------------------------


def test_the_fake_decider_keeps_what_every_decider_must() -> None:
    reply = check_decider(FakeDecider("b"))
    assert set(reply.choices.values()) == {"b"}
    check_decider(FakeDecider("unsure", {1: Reply({}, failure="refusal")}))
    with pytest.raises(AssertionError, match="raised"):
        check_decider(FakeDecider("b", {1: RuntimeError("boom")}))
    with pytest.raises(AssertionError, match="no answer"):
        check_decider(FakeDecider("d"))


def test_a_doubt_row_and_a_reply_are_plain_records() -> None:
    assert Reply({}) == Reply({}, Usage(), "", False)
    result = prepare_script(one_spot(), AI, STEPS, chooser=chooser(FakeDecider("b")))
    (row,) = done(result).rows
    assert row == DoubtRow(result.run.doubts[0].doubt, "b", "ai")


NETWORK = ("anthropic", "socket", "http", "urllib", "httpx", "requests", "ssl", "asyncio")


@pytest.mark.parametrize("module", ["chooser", "choices", "cost", "prompt", "script"])
def test_the_choosers_modules_import_nothing_that_reaches_the_network(module: str) -> None:
    source = Path(sci2audio.app.__file__).with_name(f"{module}.py").read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not imported & set(NETWORK)


def test_a_german_year_or_count_doubt_becomes_a_question_in_german_text() -> None:
    document = make_document([(P, "Zuvor. Es nahmen 1987 Personen teil. Danach.")], "de")
    ((outcome, question),) = questions_of(
        run_steps(document, StepContext("de"), [NumbersStep()]), MODEL
    )
    assert (outcome.doubt.rule, question.kind, question.language) == ("b", "year-or-count", "de")
    assert question.sentence == f"Es nahmen {OPEN}1987{CLOSE} Personen teil."
    assert [(option.id, option.label) for option in question.options] == [
        ("a", 'a year, read as "19 hundert 87"'),
        ("b", "a count, read as printed"),
    ]
