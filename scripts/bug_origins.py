"""How many fixed bugs an earlier PR introduced (#1497): counts the line `Introduced by: #N`
or `Introduced by: none` that the PR fixing a bug carries, and names the fixes without it.

    uv run python scripts/bug_origins.py                      # since 7 Dec 2026, the rule's start
    uv run python scripts/bug_origins.py --since 2026-12-20

A fix is a merged PR into `integration` that carries the line or closes an issue labelled
`bug`. Needs `gh`, signed in; reads only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

THE_RULE_BEGAN = "2026-12-07"
NAMED = 20  # the newest fixes without the line that are named
MOST = 1000  # a list this long may have been cut short by `gh`

_LINE = re.compile(r"^\W*Introduced by:\W*?(?P<said>#\d.*|none\b.*)$", re.M | re.I)
_BRACKETS = re.compile(r"\([^()]*\)")
_CLOSES = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?\s+"
    r"(?:#|https://github\.com/[\w./-]+/issues/)(\d+)",
    re.I,
)


def origins_of(body: str) -> set[int] | None:
    """The PRs the body's lines name, none for "none", or None where it has no such line. A
    number in brackets says which of several bugs is meant, not which PR caused it."""
    said = [match["said"] for match in _LINE.finditer(body.replace("\r", ""))]
    if not said:
        return None
    return {int(n) for line in said for n in re.findall(r"#(\d+)", _BRACKETS.sub("", line))}


def closed_by(body: str) -> set[int]:
    return {int(number) for number in _CLOSES.findall(body)}


def report(merged: Sequence[Mapping[str, Any]], bugs: Collection[int]) -> list[str]:
    """The lines to print for the `merged` PRs, `bugs` being the issues labelled so."""
    titles = {pr["number"]: pr["title"] for pr in merged}
    origins = {pr["number"]: origins_of(pr["body"]) for pr in merged}
    told = {number: found for number, found in origins.items() if found is not None}
    missing = [
        pr["number"]
        for pr in merged
        if origins[pr["number"]] is None and closed_by(pr["body"]) & set(bugs)
    ]
    regressions = [number for number, found in told.items() if found]
    named = Counter(origin for found in told.values() for origin in found)
    older = sum(origin not in titles for origin in named)
    lines = [
        f"{len(merged)} merged PRs, {len(told) + len(missing)} of them fixes; "
        f"{len(told)} carry the line.",
        f"Regressions: {len(regressions)} of {len(told)} fixes "
        f"({_percent(len(regressions), len(told))}); never right: {len(told) - len(regressions)}.",
        f"PRs that caused a bug: {len(named) - older} of {len(merged)} merged "
        f"({_percent(len(named) - older, len(merged))})"
        + (f"; {older} more {'is' if older == 1 else 'are'} older." if older else "."),
    ]
    fixes = Counter(_area(titles[number]) for number in told)
    broken = Counter(_area(titles[number]) for number in regressions)
    lines += _section(
        "Regressions by area:",
        (
            f"{area:<10} {broken[area]} of {count} fix{'' if count == 1 else 'es'}"
            for area, count in sorted(fixes.items(), key=lambda a: (-broken[a[0]], a[0]))
        ),
    )
    lines += _section(
        "PRs named most:",
        (
            f"#{number}  {count}  {titles.get(number, '(merged before the period)')}"
            for number, count in sorted(named.items(), key=lambda n: (-n[1], n[0]))[:10]
        ),
    )
    lines += _section(
        f"Fixes without the line ({len(missing)}):",
        [f"#{number}  {titles[number]}" for number in missing[:NAMED]]
        + ([f"... and {len(missing) - NAMED} more"] if len(missing) > NAMED else []),
    )
    return lines


def _area(title: str) -> str:
    """The first area of a title "<area>: <outcome> (#N)" (`.claude/rules/project.md`)."""
    return re.split(r"[:,(]", title, maxsplit=1)[0].strip()


def _percent(part: int, whole: int) -> str:
    return f"{100 * part / whole if whole else 0:.0f} %"


def _section(heading: str, rows: Iterable[str]) -> list[str]:
    found = [f"  {row}" for row in rows]
    return ["", heading, *found] if found else []


def _gh(*args: str) -> Any:
    done = subprocess.run(  # noqa: S603 (the user's gh, no shell)
        ["gh", *args, "--limit", str(MOST)],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    )
    found = json.loads(done.stdout)
    if len(found) >= MOST:
        raise SystemExit(f"{MOST} or more found, so the count may be cut short: narrow --since")
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--since", default=THE_RULE_BEGAN, metavar="YYYY-MM-DD")
    since = parser.parse_args().since
    merged = _gh(
        *("pr", "list", "--state", "merged", "--base", "integration"),
        *("--search", f"merged:>={since}", "--json", "number,title,body"),
    )
    # a bug fixed since then was closed since then, or is open until `main` moves
    bugs = _gh(
        *("issue", "list", "--state", "all", "--label", "bug"),
        *("--search", f"updated:>={since}", "--json", "number"),
    )
    print(f"Merged since {since}:")
    print("\n".join(report(merged, {bug["number"] for bug in bugs})))


if __name__ == "__main__":
    main()
