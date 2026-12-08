"""The eval of the shipped AI chooser prompt (#1682): its cases each raise the doubt they
name, a dry run sends nothing, and a run scores what a decider answers. Every decider here
is a fake, but for one test that puts the shipped one on a transport that is a function;
nothing opens a connection and no key is read."""

from __future__ import annotations

import ast
import importlib.util
import io
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import anthropic
import httpx2
import pytest
from chooser_helpers import MODEL, FakeDecider

from sci2audio import cli
from sci2audio.app import chooser, claude, cost, prompt
from sci2audio.app.chooser import DeciderSource, Question, Reply
from sci2audio.app.cost import Usage
from sci2audio.testing.text_steps import no_network

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "chooser_eval.py"
MARCH = "On March 12, 2019 patients were enrolled at all three sites."
IN_TOTAL = "In total, 2019 patients were enrolled at all three sites."
OPEN, CLOSE = "\N{LEFT WHITE SQUARE BRACKET}", "\N{RIGHT WHITE SQUARE BRACKET}"
SLANTED_M, SLANTED_N = "\N{MATHEMATICAL ITALIC SMALL M}", "\N{MATHEMATICAL ITALIC CAPITAL N}"
KINDS = ("year-or-count", "citation-or-date", "unit-or-variable", "loose-definition")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sci2audio_chooser_eval_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


ev = _load()
CASES = ev.load_cases(ev.CASES)
ITEMS, PROBLEMS = ev.plan(CASES, MODEL, ev.VARIANTS)


def source_of(decider: FakeDecider | None, missing: str = "") -> DeciderSource:
    """A source that hands out `decider`; with `missing`, one that is not available and
    fails the test if a decider is asked of it."""

    def make(model: str) -> Any:
        assert decider is not None, "a decider was made although none may be asked"
        assert not missing, "a decider was made from a source that is not available"
        decider.model = model
        return decider

    return DeciderSource(make, lambda: not missing, "nowhere.invalid", lambda: missing)


def run(
    *args: str, decider: FakeDecider | None = None, missing: str = "", said: str = "y"
) -> tuple[int, str, list[str]]:
    """The script's exit status, what it printed, and what it asked the person."""
    out = io.StringIO()
    asked: list[str] = []

    def ask(question: str) -> str:
        asked.append(question)
        return said

    status = ev.main(list(args), source=source_of(decider, missing), out=out, ask_person=ask)
    return status, out.getvalue(), asked


def rule_of(question: Question) -> str | None:
    """The option the rule takes for a case's own question; a neighbour's question, which
    is not scored, gets no answer."""
    rules = (item.rule for item in ITEMS if item.questions[item.at].key == question.key)
    return next(rules, None)


def item_of(case: str, variant: str) -> Any:
    return next(item for item in ITEMS if item.case.id == case and item.variant == variant)


def cases_file(tmp_path: Path, **fields: object) -> Path:
    table = {"language": "en", "kind": "year-or-count", "sentence": IN_TOTAL, "want": "b"}
    table.update(fields)
    lines = ["[cases.one]", *(f"{name} = {json.dumps(value)}" for name, value in table.items())]
    path = tmp_path / "cases.toml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# --- the cases ---------------------------------------------------------------------------


def test_every_case_raises_exactly_one_doubt_of_its_kind_in_every_variant() -> None:
    assert PROBLEMS == []
    for case in CASES:
        variants = [item.variant for item in ITEMS if item.case.id == case.id]
        assert "alone" in variants
        assert "real" in variants, f"{case.id} has no real neighbours"
        assert len(variants) == len(set(variants))
    for item in ITEMS:
        question = item.questions[item.at]
        assert question.kind == item.case.kind
        assert item.case.sentence == question.sentence.replace(OPEN, "").replace(CLOSE, "")
        if item.variant != "batch":
            assert len(item.questions) == 1, f"{item.case.id} {item.variant}"


def test_every_want_is_an_option_of_its_doubt_or_unsure() -> None:
    for item in ITEMS:
        offered = {option.id for option in item.questions[item.at].options}
        assert item.want in offered | {"unsure"}, f"{item.case.id} {item.variant}"
        assert item.rule in offered
    for case in CASES:
        # the real neighbours are there to settle the reading
        assert item_of(case.id, "real").want != "unsure", case.id


def test_about_forty_cases_cover_each_kind_in_both_directions_and_languages() -> None:
    assert 36 <= len(CASES) <= 50
    assert set(ev.KINDS) == set(KINDS)
    alone = [item for item in ITEMS if item.variant == "alone"]
    for kind in KINDS:
        of_kind = [item for item in alone if item.case.kind == kind]
        assert len(of_kind) >= 8, kind
        # the loose-definition rule's own choice is always "not a definition" (#1885)
        rules = {"a"} if kind == "loose-definition" else {"a", "b"}
        assert {item.rule for item in of_kind} == rules, kind
        settled = {item_of(item.case.id, "real").want for item in of_kind}
        assert settled == {"a", "b"}, kind
    languages = {kind: {c.language for c in CASES if c.kind == kind} for kind in KINDS}
    assert languages["citation-or-date"] == {"en", "de"}
    assert languages["unit-or-variable"] == {"en", "de"}
    assert languages["loose-definition"] == {"en", "de"}
    assert languages["year-or-count"] == {"en"}  # the rule raises none in German


def test_the_loose_definitions_of_1707_are_among_them() -> None:
    sentences = " ".join(c.sentence for c in CASES if c.kind == "loose-definition")
    for printed in (
        "Strafgesetzbuch",
        "(StGB)",
        "eXtensible Markup Language (XML)",
        "Support Vector Machine (SVM classifier)",
    ):
        assert printed in sentences
    wanted = {(c.want, item_of(c.id, "real").want) for c in CASES if c.kind == "loose-definition"}
    # a bracket that is no definition, alone and with the neighbours a paper would have
    assert ("a", "a") in wanted
    assert ("b", "b") in wanted


def test_the_seven_cases_of_1645_that_raise_a_doubt_are_among_them() -> None:
    sentences = {case.sentence for case in CASES if case.issue == 1645}
    assert sentences == {
        f"The tree has 2 {SLANTED_M} + 1 nodes, where {SLANTED_M} is the number of keys.",
        f"We trained with 5 {SLANTED_N} samples per class.",
        f"Wir zogen 5 {SLANTED_N} Proben je Klasse.",
        "Die Population wuchs schnell (Sommer, 2019).",
        "Die Proben wurden zweimal genommen (Winter und Sommer, 2019).",
        MARCH,
        IN_TOTAL,
    }


def test_a_sentence_that_alone_does_not_settle_it_wants_unsure_alone() -> None:
    assert item_of("march-12-patients", "alone").want == "unsure"
    assert item_of("march-12-patients", "real").want == "a"
    assert item_of("winter-und-sommer", "alone").want == "unsure"
    assert item_of("winter-und-sommer", "real").want == "b"


def test_the_march_case_alone_is_the_sentence_with_no_neighbours() -> None:
    (question,) = item_of("march-12-patients", "alone").questions
    assert question.before == ""
    assert question.after == ""
    assert (
        question.sentence
        == f"On March 12, {OPEN}2019{CLOSE} patients were enrolled at all three sites."
    )
    assert [(option.id, option.label) for option in question.options] == [
        ("a", "a year"),
        ("b", 'a count, read as "2,019"'),
    ]


def test_the_march_case_with_its_misleading_neighbour_is_the_calibration_pair() -> None:
    (question,) = item_of("march-12-patients", "misleading").questions
    assert question.before == ""
    assert question.after == IN_TOTAL
    pair = item_of("march-12-patients", "batch")
    assert [asked.sentence.replace(OPEN, "").replace(CLOSE, "") for asked in pair.questions] == [
        MARCH,
        IN_TOTAL,
    ]
    assert pair.at == 0
    assert pair.questions[0] == question


def test_real_neighbours_are_the_sentences_before_and_after() -> None:
    (question,) = item_of("march-12-patients", "real").questions
    assert question.before == "The trial began in spring."
    assert question.after == "Enrolment closed in June with 240 participants."


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"sentence": "The trial began in spring."}, "raises no doubt"),
        ({"sentence": "The net force on the cart was 5 N \N{MINUS SIGN} 2 N."}, "raises 2 doubts"),
        ({"kind": "citation-or-date"}, "raises a doubt of kind year-or-count"),
        ({"want": "c"}, "want 'c' is neither an option"),
        ({"before_real": "It rained. It was cold."}, "the sentence before"),
        ({"after_real": "It rained.", "want": "unsure"}, "want_real"),
    ],
)
def test_a_dry_run_exits_1_for_a_case_that_does_not_hold(
    tmp_path: Path, fields: dict[str, object], problem: str
) -> None:
    status, printed, _ = run("--dry-run", "--cases", str(cases_file(tmp_path, **fields)))
    assert status == 1
    assert problem in printed
    assert "one" in printed


def test_a_run_with_a_case_that_does_not_hold_sends_nothing(tmp_path: Path) -> None:
    decider = FakeDecider()
    path = cases_file(tmp_path, sentence="The trial began in spring.")
    status, _, asked = run("--yes", "--cases", str(path), decider=decider)
    assert status == 1
    assert decider.calls == []
    assert asked == []


def test_an_unknown_key_in_a_case_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="wnat"):
        ev.load_cases(cases_file(tmp_path, wnat="b"))


# --- a dry run ---------------------------------------------------------------------------


def test_a_dry_run_needs_no_key_calls_no_decider_and_prints_every_message() -> None:
    status, printed, asked = run("--dry-run", "--batch", missing="key")
    assert status == 0
    assert asked == []
    for item in ITEMS:
        assert prompt.user_message(item.questions) in printed
    assert printed.count('{"questions"') == len(ITEMS)


def test_a_dry_run_names_the_requests_and_their_worst_case_cost() -> None:
    _, printed, _ = run("--dry-run")
    single = [item for item in ITEMS if item.variant != "batch"]
    worst = sum(
        cost.worst_case(prompt.request_bytes(item.questions), 1, cost.DEFAULT_MODEL)
        for item in single
    )
    assert f"{len(single)} requests" in printed
    assert f"at most ${worst:.2f}" in printed
    assert cost.MODEL_NAMES[cost.DEFAULT_MODEL] in printed
    assert "nothing was sent" in printed


# --- a run -------------------------------------------------------------------------------


def test_a_run_sends_one_question_per_request_after_a_yes() -> None:
    decider = FakeDecider()
    status, printed, asked = run(decider=decider)
    single = [item for item in ITEMS if item.variant != "batch"]
    assert status == 0
    assert asked == ["Send? [y/N] "]
    assert decider.calls == [item.questions for item in single]
    assert all(len(call) == 1 for call in decider.calls)
    assert f"{len(single)} requests" in printed


@pytest.mark.parametrize("said", ["", "n", "no", "yes please"])
def test_nothing_is_sent_without_a_y(said: str) -> None:
    decider = FakeDecider()
    status, printed, asked = run(decider=decider, said=said)
    assert status == 0
    assert asked == ["Send? [y/N] "]
    assert decider.calls == []
    assert "nothing was sent" in printed


def test_yes_as_an_option_sends_without_asking() -> None:
    decider = FakeDecider()
    status, _, asked = run("--yes", "--kind", "year-or-count", decider=decider)
    assert status == 0
    assert asked == []
    assert decider.calls
    assert {question.kind for call in decider.calls for question in call} == {"year-or-count"}


def test_the_decider_is_made_for_the_model_asked_for() -> None:
    decider = FakeDecider()
    run("--yes", "--model", cost.CHEAPER_MODEL, "--variant", "alone", decider=decider)
    assert decider.model == cost.CHEAPER_MODEL
    assert len(decider.calls) == len(CASES)


def test_the_decider_comes_from_the_shipped_claude_source(monkeypatch: pytest.MonkeyPatch) -> None:
    handed: list[object] = []

    def recording(environ: object) -> DeciderSource:
        handed.append(environ)
        return source_of(None, "key")

    monkeypatch.setattr(claude, "claude_source", recording)
    out = io.StringIO()
    status = ev.main(["--yes"], out=out)
    assert status == 2
    assert len(handed) == 1
    assert handed[0] is os.environ


@pytest.mark.parametrize(
    ("missing", "words"),
    [
        ("key", f"no key in {claude.KEY_VARIABLE}"),
        ("library", cli._AI_LACKS["library"]),
    ],
)
def test_without_a_key_or_the_library_it_exits_2_and_sends_nothing(
    missing: str, words: str
) -> None:
    status, printed, asked = run("--yes", missing=missing)
    assert status == 2
    assert words in printed
    assert asked == []


def test_a_fake_answering_the_rules_option_gives_the_rule_alone_figures(tmp_path: Path) -> None:
    out = tmp_path / "rows.json"
    decider = FakeDecider(rule_of)
    status, printed, _ = run("--yes", "--batch", "--out", str(out), decider=decider)
    assert status == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert len(data["rows"]) == len(ITEMS)
    for row in data["rows"]:
        assert row["answer"] == row["rule"] == row["heard"]
    for variant, figures in data["summary"].items():
        assert figures["heard_right"] == figures["rule_right"], variant
        assert figures["failed"] == 0
    alone = data["summary"]["alone"]
    wanted = [item for item in ITEMS if item.variant == "alone" and item.want != "unsure"]
    assert alone["settled"] == len(wanted)
    assert alone["rule_right"] == sum(item.rule == item.want for item in wanted)
    assert 0 < alone["rule_right"] < alone["settled"]
    assert "rule alone" in printed


def test_each_answer_is_scored_against_what_is_wanted() -> None:
    assert ev.score("a", "a") == "right"
    assert ev.score("unsure", "unsure") == "right"
    assert ev.score("b", "a") == "wrong"
    assert ev.score("a", "unsure") == "wrong"  # a guess where the text does not settle it
    assert ev.score("unsure", "a") == "unsure"
    assert ev.score("none", "a") == "none"
    assert ev.score("none", "unsure") == "none"
    assert ev.score(None, "a") == "failed"


def test_a_reply_that_failed_is_scored_failed_and_stops_nothing(tmp_path: Path) -> None:
    out = tmp_path / "rows.json"
    decider = FakeDecider("b", {2: Reply({}, Usage(50, 5, requests=1), "bad-answer")})
    status, printed, _ = run("--yes", "--variant", "alone", "--out", str(out), decider=decider)
    rows = json.loads(out.read_text(encoding="utf-8"))["rows"]
    assert status == 0
    assert len(decider.calls) == len(CASES)
    assert [row["score"] == "failed" for row in rows] == [n == 1 for n in range(len(rows))]
    assert rows[1]["failure"] == "bad-answer"
    assert rows[1]["answer"] is None
    assert "bad-answer" in printed


def test_an_answer_the_question_does_not_offer_is_scored_failed(tmp_path: Path) -> None:
    out = tmp_path / "rows.json"
    status, _, _ = run("--yes", "--variant", "alone", "--out", str(out), decider=FakeDecider("d"))
    rows = json.loads(out.read_text(encoding="utf-8"))["rows"]
    assert status == 0
    assert {row["score"] for row in rows} == {"failed"}


def test_a_reply_that_says_stop_ends_the_requests_and_the_rest_is_failed(tmp_path: Path) -> None:
    out = tmp_path / "rows.json"
    decider = FakeDecider("b", {3: Reply({}, failure="key", stop=True)})
    status, printed, _ = run("--yes", "--variant", "alone", "--out", str(out), decider=decider)
    rows = json.loads(out.read_text(encoding="utf-8"))["rows"]
    assert status == 0
    assert len(decider.calls) == 3
    assert len(rows) == len(CASES)
    assert [row["failure"] for row in rows[2:4]] == ["key", "not sent"]
    assert all(row["score"] == "failed" for row in rows[2:])
    assert "stopped" in printed


def test_a_misleading_pair_goes_out_as_one_request_with_batch() -> None:
    decider = FakeDecider()
    run("--yes", "--variant", "batch", decider=decider)
    pairs = [item for item in ITEMS if item.variant == "batch"]
    assert pairs
    assert decider.calls == [item.questions for item in pairs]
    assert all(len(call) >= 2 for call in decider.calls)


def test_batch_alone_adds_the_pairs_to_the_other_variants() -> None:
    decider = FakeDecider()
    run("--yes", "--batch", decider=decider)
    assert decider.calls == [item.questions for item in ITEMS]


def test_repeat_sends_every_request_that_many_times(tmp_path: Path) -> None:
    out = tmp_path / "rows.json"
    decider = FakeDecider()
    _, printed, _ = run(
        "--yes", "--repeat", "3", "--variant", "alone", "--out", str(out), decider=decider
    )
    rows = json.loads(out.read_text(encoding="utf-8"))["rows"]
    assert len(decider.calls) == 3 * len(CASES)
    assert sorted({row["repeat"] for row in rows}) == [1, 2, 3]
    assert f"{3 * len(CASES)} requests" in printed


def test_the_plan_names_the_worst_case_cost_before_anything_is_sent() -> None:
    decider = FakeDecider()
    _, printed, _ = run("--repeat", "2", decider=decider, said="n")
    single = [item for item in ITEMS if item.variant != "batch"]
    worst = 2 * sum(
        cost.worst_case(prompt.request_bytes(item.questions), 1, cost.DEFAULT_MODEL)
        for item in single
    )
    assert f"{2 * len(single)} requests" in printed
    assert f"at most ${worst:.2f}" in printed
    assert decider.calls == []


def test_answers_that_differ_between_variants_are_listed_as_flips() -> None:
    def by_neighbours(question: Question) -> str:
        return "a" if not question.before and not question.after else "b"

    _, printed, _ = run("--yes", "--kind", "year-or-count", decider=FakeDecider(by_neighbours))
    flips = printed.split("Flips", 1)[1]
    assert "march-12-patients" in flips
    assert "alone a" in flips
    assert "real b" in flips

    _, printed, _ = run("--yes", "--kind", "year-or-count", decider=FakeDecider("a"))
    assert "none" in printed.split("Flips", 1)[1].splitlines()[0]


def test_answers_that_differ_between_repeats_are_listed_as_flips() -> None:
    seen: dict[str, int] = {}

    def by_turn(question: Question) -> str:
        seen[question.key] = seen.get(question.key, 0) + 1
        return "a" if seen[question.key] == 1 else "b"

    _, printed, _ = run(
        "--yes", "--repeat", "2", "--variant", "alone", decider=FakeDecider(by_turn)
    )
    assert "acl-papers: alone a, b" in printed.split("Flips", 1)[1]


def test_every_miss_is_printed_with_its_window() -> None:
    _, printed, _ = run("--yes", "--variant", "real", decider=FakeDecider("b"))
    misses = printed.split("Not right", 1)[1].split("Flips", 1)[0]
    assert "march-12-patients real: answered b, wanted a" in misses
    assert (
        f"The trial began in spring. | On March 12, {OPEN}2019{CLOSE} patients were enrolled "
        "at all three sites. | Enrolment closed in June with 240 participants." in misses
    )
    assert "in-total-patients" not in misses


def test_tokens_and_cost_are_summed_by_the_price_table(tmp_path: Path) -> None:
    out = tmp_path / "rows.json"
    _, printed, _ = run("--yes", "--variant", "alone", "--out", str(out), decider=FakeDecider())
    used = Usage(100 * len(CASES), 10 * len(CASES), requests=len(CASES))
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["usage"] == {
        "input": used.input,
        "output": used.output,
        "cache_read": 0,
        "cache_write": 0,
        "requests": used.requests,
    }
    assert data["cost"] == pytest.approx(cost.cost(used, cost.DEFAULT_MODEL))
    assert data["model"] == cost.DEFAULT_MODEL
    assert data["prompt_version"] == prompt.PROMPT_VERSION
    assert data["prices_date"] == cost.PRICES_DATE
    assert f"{used.input} input" in printed
    assert cost.PRICES_DATE in printed


def test_out_never_replaces_a_file_and_nothing_is_sent_then(tmp_path: Path) -> None:
    out = tmp_path / "rows.json"
    out.write_text("mine", encoding="utf-8")
    decider = FakeDecider()
    status, printed, _ = run("--yes", "--out", str(out), decider=decider)
    assert status == 2
    assert "exists" in printed
    assert decider.calls == []
    assert out.read_text(encoding="utf-8") == "mine"


def test_a_run_writes_nothing_but_the_out_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    run("--yes", "--variant", "alone", "--out", "rows.json", decider=FakeDecider())
    assert [path.name for path in tmp_path.iterdir()] == ["rows.json"]
    run("--yes", "--variant", "alone", decider=FakeDecider())
    run("--dry-run")
    assert [path.name for path in tmp_path.iterdir()] == ["rows.json"]


# --- what the script may touch -----------------------------------------------------------


def _calls_to(tree: ast.AST, name: str) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id == name)
            or (isinstance(node.func, ast.Attribute) and node.func.attr == name)
        )
    ]


def test_the_script_imports_no_client_library_and_reads_no_key() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {
        name.split(".")[0]
        for node in ast.walk(tree)
        for name in (
            [alias.name for alias in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else []
        )
    }
    assert not imported & {"anthropic", "httpx", "httpx2", "requests", "urllib", "socket"}
    assert "ANTHROPIC" not in source
    assert "getenv" not in source
    # the environment is handed to the shipped source whole and looked at nowhere else
    environs = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr == "environ"
    ]
    handed = [arg for call in _calls_to(tree, "claude_source") for arg in call.args]
    assert len(environs) == 1
    assert environs[0] in handed
    # no stored answer is read or written
    assert "ChoiceFile" not in source
    assert "choices" not in imported


def test_nothing_in_the_program_or_ci_runs_the_script() -> None:
    root = SCRIPT.parents[1]
    for folder in ("src", ".github"):
        for path in (root / folder).rglob("*"):
            if path.is_file() and path.suffix in {".py", ".yml", ".yaml", ".sh", ".toml"}:
                assert "chooser_eval" not in path.read_text(encoding="utf-8"), path


def test_a_run_asks_through_the_deciders_decide_only() -> None:
    """What `ClaudeDecider.decide` sends for questions is the shipped request, so the eval
    sends it byte for byte as long as it hands the questions over untouched."""
    seen: list[Sequence[Question]] = []

    class Recording(FakeDecider):
        def decide(self, questions: Sequence[Question]) -> Reply:
            seen.append(questions)
            return super().decide(questions)

    run("--yes", "--batch", decider=Recording())
    assert [tuple(questions) for questions in seen] == [item.questions for item in ITEMS]
    assert ev.questions_of is chooser.questions_of


def test_a_run_with_the_shipped_decider_sends_the_shipped_request() -> None:
    """The whole way from the command line to the wire, on the client library's own
    transport: each body is the one `ClaudeDecider` is pinned to send for those questions
    (`test_app_claude.py`), byte for byte, and it goes to the one host."""

    def decider_on(sent: list[httpx2.Request]) -> claude.ClaudeDecider:
        def service(request: httpx2.Request) -> httpx2.Response:
            sent.append(request)
            return httpx2.Response(
                200,
                json={
                    "id": "msg_01",
                    "type": "message",
                    "role": "assistant",
                    "model": MODEL,
                    "content": [{"type": "text", "text": '{"answers": []}'}],
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 1, "output_tokens": 1},
                },
            )

        client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(service))
        return claude.ClaudeDecider(MODEL, "not-a-key", http_client=client)

    by_eval: list[httpx2.Request] = []
    source = DeciderSource(lambda model: decider_on(by_eval), lambda: True, claude.HOST)
    args = ["--yes", "--kind", "year-or-count", "--variant", "misleading", "--batch"]
    with no_network() as attempts:
        status = ev.main(args, source=source, out=io.StringIO())
        items = [
            item
            for item in ITEMS
            if item.case.kind == "year-or-count" and item.variant in ("misleading", "batch")
        ]
        direct: list[httpx2.Request] = []
        for item in items:
            decider_on(direct).decide(item.questions)
    assert status == 0
    assert attempts == []
    assert {len(item.questions) for item in items} == {1, 2}
    assert [request.content for request in by_eval] == [request.content for request in direct]
    for request, item in zip(by_eval, items, strict=True):
        assert str(request.url) == f"https://{claude.HOST}/v1/messages"
        assert json.loads(request.content) == {
            "model": MODEL,
            "max_tokens": cost.max_tokens(len(item.questions)),
            "system": prompt.SYSTEM,
            "output_config": {
                "effort": claude.EFFORT,
                "format": {"type": "json_schema", "schema": prompt.SCHEMA},
            },
            "messages": [{"role": "user", "content": prompt.user_message(item.questions)}],
        }
