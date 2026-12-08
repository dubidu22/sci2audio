"""An eval of the AI chooser's shipped prompt, run by hand with a key (#1682).

    uv run python scripts/chooser_eval.py --dry-run
    uv run python scripts/chooser_eval.py
    uv run python scripts/chooser_eval.py --model claude-haiku-5-5 --repeat 3 --batch \
        --out FILE.json

Each case in `chooser_eval_cases.toml` is a sentence written for sci2audio at which a text
rule reports one doubt, with the answer wanted. A case is asked about in up to four
variants, each a one-paragraph document run through the shipped text steps:

    alone       the sentence as its own paragraph
    real        with the neighbours a paper would have, which settle the reading
    misleading  with a neighbour of the same look and the other reading
    batch       (--batch) the misleading paragraph's questions in one request

The questions are the shipped ones (`questions_of`) and the decider is the shipped Claude
client, so a request is what the program sends for the same spot. One request holds one
question, except in `batch`. No stored answer is read or written.

--dry-run needs no key: it prints every request's user message and sends nothing. A run
that sends first prints the number of requests, what they are expected to cost and the
most they can, and waits for "y" (or takes --yes). It prints, per variant, how the
answers scored against what is wanted, what would be heard with them against the rule
alone, every answer that is not right, the cases whose answer differs between variants or
repeats, and the tokens and cost. An option where "unsure" is wanted counts as wrong: a
guess. --out FILE writes the rows as JSON and never replaces a file.

Exit status: 1 if a case does not raise exactly one doubt of its kind (nothing is sent
then), 2 without a key or the client library, or if FILE exists.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TextIO

from sci2audio.app import claude
from sci2audio.app.chooser import Decider, DeciderSource, Question, Reply, questions_of
from sci2audio.app.cost import (
    DEFAULT_MODEL,
    MODEL_NAMES,
    PRICES,
    PRICES_DATE,
    Usage,
    cost,
    estimate_cost,
)
from sci2audio.app.prompt import NO_OPTION, PROMPT_VERSION, request_bytes, user_message
from sci2audio.core import BlockKind
from sci2audio.testing import make_document
from sci2audio.textprep import StepContext, run_steps

CASES = Path(__file__).with_name("chooser_eval_cases.toml")
VARIANTS = ("alone", "real", "misleading", "batch")
KINDS = ("year-or-count", "citation-or-date", "unit-or-variable", "loose-definition")
UNSURE = "unsure"
SCORES = ("right", "wrong", "unsure", "none", "failed")
NOT_SENT = "not sent"
_NEIGHBOURS = ("before_real", "after_real", "before_misleading", "after_misleading")
_FIELDS = frozenset({"language", "kind", "sentence", "want", "want_real", "issue", *_NEIGHBOURS})
# what a source that is not available lacks, in the command line's own words
_LACKS = {"library": "the ai extra is not installed"}


@dataclass(frozen=True)
class Case:
    """A sentence that raises one doubt, and the answer wanted for it."""

    id: str
    language: str
    kind: str
    sentence: str
    want: str  # for the sentence by itself: an option id, or "unsure"
    want_real: str = ""  # the reading the real neighbours settle, "" for `want`
    before_real: str = ""
    after_real: str = ""
    before_misleading: str = ""
    after_misleading: str = ""
    issue: int = 0

    def neighbours(self, variant: str) -> tuple[str, str] | None:
        """The sentences before and after in this variant, None if the case has none."""
        if variant == "alone":
            return "", ""
        if variant == "real":
            around = self.before_real, self.after_real
        else:
            around = self.before_misleading, self.after_misleading
        return around if any(around) else None

    def wanted(self, variant: str) -> str:
        return self.want_real if variant == "real" and self.want_real else self.want


@dataclass(frozen=True)
class Item:
    """One request of the eval: a case in a variant."""

    case: Case
    variant: str
    questions: tuple[Question, ...]  # what the request asks, in the paragraph's order
    at: int  # which of them is the case's own; only that one is scored
    rule: str  # the option the rule takes there
    want: str


@dataclass(frozen=True)
class Row:
    """What one request gave for its case."""

    item: Item
    repeat: int
    answer: str | None  # None: the reply held no answer the question allows
    failure: str
    score: str

    @property
    def heard(self) -> str:
        """The option the script would take: the answer if it names one, else the rule's."""
        return self.item.rule if self.answer in (None, *NO_OPTION) else str(self.answer)


def load_cases(path: Path) -> list[Case]:
    """The cases of a TOML file, in its order."""
    with path.open("rb") as file:
        tables = tomllib.load(file).get("cases", {})
    cases = []
    for name, table in tables.items():
        unknown = sorted(set(table) - _FIELDS)
        if unknown:
            raise ValueError(f"case {name}: unknown key {', '.join(unknown)}")
        cases.append(Case(id=name, **table))
    return cases


def plan(
    cases: Sequence[Case], model: str, variants: Sequence[str]
) -> tuple[list[Item], list[str]]:
    """The requests for these cases in these variants, variant by variant, and what is
    wrong with the cases: one that does not raise exactly one doubt of its kind in its
    sentence, whose neighbours are not the sentences the question shows, or whose wanted
    answer the doubt does not offer. A case that lacks a variant's neighbours is left out
    of that variant, and out of `batch` where its misleading neighbour raises no doubt."""
    items: list[Item] = []
    problems: list[str] = []
    for variant in variants:
        for case in cases:
            around = case.neighbours(variant)
            if around is None:
                continue
            made = _item(case, variant, around, model)
            if isinstance(made, str):
                problems.append(f"{case.id} ({variant}): {made}")
            elif variant != "batch" or len(made.questions) > 1:
                items.append(made)
    return items, problems


def _item(case: Case, variant: str, around: tuple[str, str], model: str) -> Item | str:
    before, after = around
    text = " ".join(part for part in (before, case.sentence, after) if part)
    start = len(before) + 1 if before else 0
    end = start + len(case.sentence)
    document = make_document([(BlockKind.PARAGRAPH, text)], case.language)
    run = run_steps(document, StepContext(case.language), strict=True)
    found = questions_of(run, model)
    own = [
        number
        for number, (outcome, _) in enumerate(found)
        if start <= outcome.doubt.span.start and outcome.doubt.span.end <= end
    ]
    if not own:
        return "the sentence raises no doubt"
    if len(own) > 1:
        return f"the sentence raises {len(own)} doubts"
    outcome, question = found[own[0]]
    doubt = outcome.doubt
    if doubt.kind != case.kind:
        return f"the sentence raises a doubt of kind {doubt.kind}, not {case.kind}"
    if question.before != before:
        return f"the sentence before is {question.before!r}, not {before!r}"
    if question.after != after:
        return f"the sentence after is {question.after!r}, not {after!r}"
    want = case.wanted(variant)
    if want != UNSURE and not doubt.offers(want):
        return f"want {want!r} is neither an option of the doubt nor {UNSURE!r}"
    if variant == "real" and want == UNSURE:
        return "real neighbours settle the reading: give it as want_real"
    if variant == "batch":
        return Item(case, variant, tuple(asked for _, asked in found), own[0], doubt.rule, want)
    return Item(case, variant, (question,), 0, doubt.rule, want)


def score(answer: str | None, want: str) -> str:
    """How an answer stands against what is wanted: right, wrong, unsure, none or failed."""
    if answer is None:
        return "failed"
    if answer == want:
        return "right"
    return answer if answer in NO_OPTION else "wrong"


def ask(decider: Decider, items: Sequence[Item], repeat: int) -> tuple[list[Row], Usage, str]:
    """Send every request `repeat` times, pass after pass; the rows, what was used, and
    the failure that stopped the requests ("" if none did). A reply that failed scores
    its case as failed and the next request goes out, unless the reply says to stop."""
    rows: list[Row] = []
    used = Usage()
    stopped = ""
    for turn in range(1, repeat + 1):
        for item in items:
            if stopped:
                rows.append(Row(item, turn, None, NOT_SENT, "failed"))
                continue
            reply = decider.decide(item.questions)
            if not isinstance(reply, Reply):
                reply = Reply({}, failure="error", stop=True)
            used += reply.usage
            question = item.questions[item.at]
            answer = None if reply.failure else reply.choices.get(question.key)
            if answer not in NO_OPTION and all(answer != o.id for o in question.options):
                answer = None
            failure = reply.failure or ("" if answer is not None else "no answer")
            rows.append(Row(item, turn, answer, failure, score(answer, item.want)))
            if reply.stop:
                stopped = reply.failure or "error"
    return rows, used, stopped


def summary(rows: Sequence[Row]) -> dict[str, dict[str, int]]:
    """Per variant: the rows, how many scored what, how many have a settled reading
    wanted, and of those how many are heard right with the answers and by the rule alone."""
    figures: dict[str, dict[str, int]] = {}
    for row in rows:
        counts = figures.setdefault(
            row.item.variant,
            {
                "rows": 0,
                **dict.fromkeys(SCORES, 0),
                "settled": 0,
                "heard_right": 0,
                "rule_right": 0,
            },
        )
        counts["rows"] += 1
        counts[row.score] += 1
        if row.item.want != UNSURE:
            counts["settled"] += 1
            counts["heard_right"] += row.heard == row.item.want
            counts["rule_right"] += row.item.rule == row.item.want
    return figures


def flips(rows: Sequence[Row]) -> list[str]:
    """The cases whose answers differ between variants or repeats, each with its answers."""
    by_case: dict[str, dict[str, list[str]]] = {}
    for row in rows:
        answers = by_case.setdefault(row.item.case.id, {}).setdefault(row.item.variant, [])
        answers.append(row.answer or "failed")
    return [
        f"{case}: " + "; ".join(f"{variant} {', '.join(given)}" for variant, given in seen.items())
        for case, seen in by_case.items()
        if len({answer for given in seen.values() for answer in given}) > 1
    ]


def _window(question: Question) -> str:
    return " | ".join(part for part in (question.before, question.sentence, question.after) if part)


def _report(rows: Sequence[Row], used: Usage, model: str, stopped: str, out: TextIO) -> None:
    repeated = any(row.repeat > 1 for row in rows)
    out.write(f"\n{MODEL_NAMES[model]} ({model}), prompt version {PROMPT_VERSION}\n")
    if stopped:
        out.write(f"stopped after a reply that failed ({stopped}): the rest was not sent\n")
    out.write(
        f"\n{'variant':<11}{'rows':>5}"
        + "".join(f"{name:>8}" for name in SCORES)
        + f"{'heard right':>14}{'rule alone':>13}\n"
    )
    for variant, counts in summary(rows).items():
        of = counts["settled"]
        out.write(
            f"{variant:<11}{counts['rows']:>5}"
            + "".join(f"{counts[name]:>8}" for name in SCORES)
            + f"{f'{counts["heard_right"]} of {of}':>14}{f'{counts["rule_right"]} of {of}':>13}\n"
        )
    out.write(
        '"heard right" and "rule alone" count the rows with a settled reading wanted: what '
        "the script would take with the answer, and without the chooser.\n"
    )
    misses = [row for row in rows if row.score != "right"]
    out.write(f"\nNot right: {len(misses) or 'none'}\n")
    for row in misses:
        turn = f" #{row.repeat}" if repeated else ""
        answered = row.answer if row.answer is not None else f"nothing ({row.failure})"
        out.write(
            f"  {row.item.case.id} {row.item.variant}{turn}: answered {answered}, wanted "
            f"{row.item.want}, the rule takes {row.item.rule}\n"
            f"    {_window(row.item.questions[row.item.at])}\n"
        )
    flipped = flips(rows)
    out.write(
        f"\nFlips (answers that differ between variants or repeats): {len(flipped) or 'none'}\n"
    )
    for line in flipped:
        out.write(f"  {line}\n")
    out.write(
        f"\n{used.requests} requests billed: {used.input} input, {used.output} output, "
        f"{used.cache_read} cache read and {used.cache_write} cache write tokens, "
        f"${cost(used, model):.4f} at the prices of {PRICES_DATE}\n"
    )


def _as_json(rows: Sequence[Row], used: Usage, model: str, stopped: str) -> str:
    data = {
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "prices_date": PRICES_DATE,
        "stopped": stopped,
        "usage": asdict(used),
        "cost": cost(used, model),
        "summary": summary(rows),
        "flips": flips(rows),
        "rows": [
            {
                "case": row.item.case.id,
                "issue": row.item.case.issue,
                "kind": row.item.case.kind,
                "language": row.item.case.language,
                "variant": row.item.variant,
                "repeat": row.repeat,
                "questions": len(row.item.questions),
                "before": row.item.questions[row.item.at].before,
                "sentence": row.item.questions[row.item.at].sentence,
                "after": row.item.questions[row.item.at].after,
                "rule": row.item.rule,
                "want": row.item.want,
                "answer": row.answer,
                "failure": row.failure,
                "score": row.score,
                "heard": row.heard,
            }
            for row in rows
        ],
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="print the requests, send nothing")
    parser.add_argument("--model", choices=sorted(PRICES), default=DEFAULT_MODEL)
    parser.add_argument("--repeat", type=int, default=1, metavar="N", help="send each N times")
    parser.add_argument("--batch", action="store_true", help="add the variant batch")
    parser.add_argument("--kind", action="append", choices=KINDS, help="only this kind of doubt")
    parser.add_argument("--variant", action="append", choices=VARIANTS, help="only this variant")
    parser.add_argument("--out", type=Path, metavar="FILE", help="write the rows as JSON")
    parser.add_argument("--yes", action="store_true", help="send without asking")
    parser.add_argument("--cases", type=Path, default=CASES, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat needs a number from 1")
    return args


def main(
    argv: Sequence[str] | None = None,
    *,
    source: DeciderSource | None = None,
    out: TextIO | None = None,
    ask_person: Callable[[str], str] = input,
) -> int:
    out = sys.stdout if out is None else out
    args = _arguments(argv)
    chosen = args.variant or [name for name in VARIANTS if name != "batch" or args.batch]
    if args.batch and "batch" not in chosen:
        chosen.append("batch")
    variants = [name for name in VARIANTS if name in chosen]
    cases = [case for case in load_cases(args.cases) if not args.kind or case.kind in args.kind]
    items, problems = plan(cases, args.model, variants)
    # the worst case lets every answer run to its token limit, which a letter never does
    sizes = [(request_bytes(item.questions), len(item.questions)) for item in items]
    estimate = estimate_cost(sizes * args.repeat, args.model)
    planned = (
        f"{len(cases)} cases, {estimate.requests} requests to {MODEL_NAMES[args.model]} "
        f"({args.model}), about ${estimate.dollars:.2f} and at most ${estimate.worst:.2f} at "
        f"the prices of {PRICES_DATE}"
    )
    if args.dry_run:
        for item in items:
            out.write(
                f"{item.case.id} {item.variant}: {item.case.kind}, wanted {item.want}, the "
                f"rule takes {item.rule}\n{user_message(item.questions)}\n\n"
            )
    for problem in problems:
        out.write(f"case {problem}\n")
    if problems:
        out.write(f"{len(problems)} problems with the cases; nothing was sent\n")
        return 1
    if args.dry_run:
        out.write(f"{planned}; nothing was sent\n")
        return 0
    if args.out is not None and args.out.exists():
        out.write(f"{args.out} exists and is not replaced; nothing was sent\n")
        return 2
    # the one place that reads the key and makes the client is the shipped source
    source = claude.claude_source(os.environ) if source is None else source
    if not source.available():
        lacks = source.missing() if source.missing is not None else ""
        out.write(f"{_LACKS.get(lacks, f'no key in {claude.KEY_VARIABLE}')}; nothing was sent\n")
        return 2
    out.write(f"{planned}\n")
    if not args.yes:
        try:
            said = ask_person("Send? [y/N] ")
        except EOFError:
            said = ""
        if said.strip().lower() != "y":
            out.write("nothing was sent\n")
            return 0
    rows, used, stopped = ask(source.make(args.model), items, args.repeat)
    _report(rows, used, args.model, stopped, out)
    if args.out is not None:
        with args.out.open("x", encoding="utf-8") as file:
            file.write(_as_json(rows, used, args.model, stopped))
        out.write(f"rows written to {args.out}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
