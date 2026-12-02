"""The settle check for a text (#1522): what a second round of the text steps would change,
each step reading the text with the edits the other steps accepted. Beside
`scripts/second_run.py`, which runs the steps over their own script; this one names the
steps that disagree.

    uv run python scripts/settle_check.py en "Table / [1] Table." "It is 3 m long."
    uv run python scripts/settle_check.py de --heading "Kapitel IV.≈1"

Each text is one paragraph (a heading with --heading). Prints SETTLED, or each disagreement:
the step, the other steps whose edits stand there, the printed text and what the step read
there in the first round and would read in a second. Exit status 1 if any text disagrees.
"""

from __future__ import annotations

import argparse
import sys

from sci2audio.core import BlockKind
from sci2audio.testing import SettleReport, make_document, settle_check
from sci2audio.textprep import StepContext


def report_of(text: str, language: str, kind: BlockKind) -> SettleReport:
    return settle_check(make_document([(kind, text)], language), StepContext(language))


def shown(text: str, report: SettleReport) -> list[str]:
    """The report's lines for one text."""
    if not report.disagreements and not report.problems:
        return [f"SETTLED {text!r}"]
    lines = [f"DISAGREES {text!r}"]
    for found in report.disagreements:
        others = ", ".join(found.others) or "no other step"
        printed = text[found.span.start : found.span.end]
        lines.append(
            f"  {found.step} beside {others} at {found.span.start}-{found.span.end} "
            f"{printed!r}: {found.was!r} -> {found.would_be!r}"
        )
    lines += [f"  failed on its view: {problem}" for problem in report.problems]
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("language", help="the document's language, as en or de")
    parser.add_argument("texts", nargs="+", metavar="TEXT")
    parser.add_argument("--heading", action="store_true", help="read each text as a heading")
    args = parser.parse_args()
    kind = BlockKind.HEADING if args.heading else BlockKind.PARAGRAPH
    disagrees = False
    for text in args.texts:
        report = report_of(text, args.language, kind)
        disagrees = disagrees or bool(report.disagreements or report.problems)
        print("\n".join(shown(text, report)))
    return 1 if disagrees else 0


if __name__ == "__main__":
    sys.exit(main())
