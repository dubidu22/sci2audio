"""Runs named tests many times over several runners (isolate.yml, D-759, TST-08, #573).

    python .github/scripts/isolate.py matrix   # job matrix and request key to $GITHUB_OUTPUT
    python .github/scripts/isolate.py swap     # one source file as at another ref (AC-3)
    python .github/scripts/isolate.py run      # this runner's share of the runs
    python .github/scripts/isolate.py summary FOLDER  # adds up every runner's counts

Every input comes from the environment (never from the workflow text, so no value is run
as code): TESTS (node ids under tests/, one per line or space-separated; a browser test
under tests/browser/, any other a single test, file::test), BROWSERS (any of chromium
firefox webkit, for the browser tests), WEBKIT_MACOS (true/false), SYSTEMS (any of ubuntu
macos windows, for the other tests), RUNS, RUNNERS, SLICE (1-based), BROWSER (a browser,
or `unit` on a runner of the other tests), RUNNER_LABEL (the runner's os label), MODE
(`stop` ends at the first failure, `full` runs them all), SOURCE_REF and SOURCE_FILE
(both or neither: that ref's copy of one file under src/ replaces the branch's before the
runs, for the "fails without the fix" proof).

A run counts as passed only when pytest exits 0 and every test in it passed: a failure,
an error, a skip (a quarantined test is run with --run-quarantined) or a missing test
fails the job.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

BROWSERS = ("chromium", "firefox", "webkit")
SYSTEMS = {"ubuntu": "ubuntu-latest", "macos": "macos-latest", "windows": "windows-latest"}
UNIT = "unit"
# One ref name that git fetch reads neither as an option nor as a refspec that writes a ref.
REF = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]*")
SHORT_COMMIT = re.compile(r"[0-9a-f]{4,39}")


def env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"{name} is not set")
    return value


def names(variable: str) -> list[str]:
    return list(dict.fromkeys(os.environ.get(variable, "").replace(",", " ").split()))


def browser_tests(ids: list[str]) -> list[str]:
    return [node for node in ids if node.startswith("tests/browser/")]


def unit_tests(ids: list[str]) -> list[str]:
    return [node for node in ids if not node.startswith("tests/browser/")]


def tests() -> list[str]:
    ids = env("TESTS").split()
    for node in ids:
        parts = node.split("::", 1)[0].split("/")
        if (
            node.startswith("-")
            or "\\" in node
            or parts[0] != "tests"
            or len(parts) < 3
            or any(part in ("", ".", "..") for part in parts)
        ):
            sys.exit(f"not a test node id under tests/: {node!r}")
        # Running a whole file again and again is out of scope (#573); a browser file keeps
        # the meaning it had before.
        if unit_tests([node]) and "::" not in node:
            sys.exit(f"name one test, file::test: {node!r}")
    return ids


def source() -> tuple[str, str] | None:
    """The ref and the file under src/ to swap in, or None when neither is asked."""
    ref = os.environ.get("SOURCE_REF", "").strip()
    file = os.environ.get("SOURCE_FILE", "").strip()
    if not ref and not file:
        return None
    if not ref or not file:
        sys.exit("SOURCE_REF and SOURCE_FILE are given together or not at all")
    if not REF.fullmatch(ref) or ".." in ref or ref.endswith(("/", ".lock")):
        sys.exit(f"not a git ref name: {ref!r}")
    if SHORT_COMMIT.fullmatch(ref):
        sys.exit(
            f"git fetch takes a commit only by its full 40-character id: {ref!r}; "
            f"a branch or tag named like this one goes as refs/heads/{ref} or refs/tags/{ref}"
        )
    # A pull request's head can come from a fork; the swap is for this repository's refs.
    if ref.startswith("refs/") and not ref.startswith(("refs/heads/", "refs/tags/")):
        sys.exit(f"only a branch, tag or commit of this repository: {ref!r}")
    parts = file.split("/")
    if (
        "\\" in file
        or ":" in file
        or parts[0] != "src"
        or len(parts) < 2
        or any(part in ("", ".", "..") for part in parts)
    ):
        sys.exit(f"not a file under src/: {file!r}")
    return ref, file


def plan() -> tuple[list[dict[str, object]], int, int]:
    """The runners asked for (os, browser or `unit`, slice), runs and runners per cell."""
    ids = tests()
    runners = int(env("RUNNERS"))
    runs = int(env("RUNS"))
    if not 1 <= runners <= 4 or not runners <= runs <= 400:
        sys.exit(f"need 1 <= runners ({runners}) <= 4 and runners <= runs ({runs}) <= 400")
    cells: list[dict[str, object]] = []
    if browser_tests(ids):
        browsers = names("BROWSERS")
        if not browsers or any(n not in BROWSERS for n in browsers):
            sys.exit(f"browsers must be some of {', '.join(BROWSERS)}; got {browsers}")
        cells += [
            {"os": "ubuntu-latest", "browser": name, "slice": k}
            for name in browsers
            for k in range(1, runners + 1)
        ]
        if os.environ.get("WEBKIT_MACOS", "false") == "true":
            cells += [
                {"os": "macos-latest", "browser": "webkit", "slice": k}
                for k in range(1, runners + 1)
            ]
    if unit_tests(ids):
        systems = names("SYSTEMS")
        if not systems or any(n not in SYSTEMS for n in systems):
            sys.exit(f"systems must be some of {', '.join(SYSTEMS)}; got {systems}")
        cells += [
            {"os": SYSTEMS[name], "browser": UNIT, "slice": k}
            for name in systems
            for k in range(1, runners + 1)
        ]
    return cells, runs, runners


def request_key(
    tests: str,
    browsers: str,
    webkit_macos: str,
    runs: str,
    mode: str,
    systems: str = "",
    swap: str = "",
) -> str:
    """A short name for one request, for its concurrency group: the test ids themselves grow
    past what GitHub accepts in a group name and the dispatch then starts no job (#1076)."""
    parts = [
        tests.split(),
        browsers.replace(",", " ").split(),
        [webkit_macos, runs, mode],
        systems.replace(",", " ").split(),
        [swap],
    ]
    request = "\0".join("\n".join(part) for part in parts)
    return hashlib.sha256(request.encode("utf-8")).hexdigest()[:16]


def matrix() -> None:
    cells, runs, _ = plan()
    swapped = source()
    key = request_key(
        env("TESTS"),
        os.environ.get("BROWSERS", ""),
        os.environ.get("WEBKIT_MACOS", "false"),
        env("RUNS"),
        os.environ.get("MODE", "stop"),
        os.environ.get("SYSTEMS", ""),
        " ".join(swapped or ()),
    )
    with Path(env("GITHUB_OUTPUT")).open("a", encoding="utf-8") as out:
        out.write(f"matrix={json.dumps({'include': cells})}\n")
        out.write(f"key={key}\n")
        out.write(f"swap={'true' if swapped else 'false'}\n")
    print(f"{len(cells)} runners, {runs} runs per browser or system, tests: {' '.join(tests())}")
    if swapped:
        print(f"{swapped[1]} as at {swapped[0]}")


def swap(root: Path) -> None:
    """Puts the ref's copy of the file in place. CI's checkout is shallow, so the ref is
    fetched first; the repository is public, so no credential is needed or kept. A full
    clone is fetched into without --depth, which would make it shallow."""
    asked = source()
    if asked is None:
        sys.exit("SOURCE_REF and SOURCE_FILE are not set")
    ref, file = asked
    target = (root / file).resolve()
    if not target.is_relative_to((root / "src").resolve()):
        sys.exit(f"not a file under src/: {file!r}")
    git = ["git", "-C", str(root)]
    shallow = subprocess.run(  # noqa: S603
        [*git, "rev-parse", "--is-shallow-repository"], check=True, capture_output=True, text=True
    ).stdout.strip()
    depth = ["--depth=1"] if shallow == "true" else []
    subprocess.run([*git, "fetch", "--no-tags", *depth, "origin", ref], check=True)  # noqa: S603 (no shell, checked ref)
    # A symlink's blob is its target path and a folder has none: only a file is written.
    entry = subprocess.run(  # noqa: S603
        [*git, "ls-tree", "FETCH_HEAD", "--", file], check=True, capture_output=True, text=True
    ).stdout.split()
    if not entry or entry[0] not in ("100644", "100755") or entry[1] != "blob":
        sys.exit(f"not a regular file at {ref}: {file!r} ({' '.join(entry[:2]) or 'missing'})")
    content = subprocess.run(  # noqa: S603
        [*git, "cat-file", "blob", f"FETCH_HEAD:{file}"], check=True, capture_output=True
    ).stdout
    commit = subprocess.run(  # noqa: S603
        [*git, "rev-parse", "FETCH_HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    print(f"{file} is now its copy at {ref} ({commit})")


def results(junit: Path) -> dict[str, str]:
    """Each test case of one run and how it ended: passed, failed, error or skipped."""
    found: dict[str, str] = {}
    if not junit.exists():
        return found
    for case in ET.parse(junit).getroot().iter("testcase"):  # noqa: S314 (our own pytest's file)
        name = f"{case.get('classname')}::{case.get('name')}"
        ending = "passed"
        for child in case:
            if child.tag in ("failure", "error", "skipped"):
                ending = {"failure": "failed", "error": "error", "skipped": "skipped"}[child.tag]
        found[name] = ending
    return found


def run() -> None:
    browser, mode, where = env("BROWSER"), env("MODE"), env("RUNNER_LABEL")
    ids = unit_tests(tests()) if browser == UNIT else browser_tests(tests())
    runs, runners, share = int(env("RUNS")), int(env("RUNNERS")), int(env("SLICE"))
    out = Path(env("OUT"))
    out.mkdir(parents=True, exist_ok=True)
    counts: Counter[str] = Counter()
    red_runs: list[int] = []
    done = 0

    def save(finished: bool) -> None:
        """Rewritten after every run, so a runner cut short still reports what it ran."""
        record = {
            "browser": browser, "os": where, "slice": share, "runs": done,
            "red_runs": red_runs, "finished": finished, "counts": dict(counts),
        }  # fmt: skip
        (out / "counts.json").write_text(json.dumps(record), encoding="utf-8")

    save(finished=False)
    for number in range(share, runs + 1, runners):
        junit = out / f"run-{number}.xml"
        print(f"=== run {number} of {runs} ({browser}, runner {share} of {runners})", flush=True)
        command = [
            sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-rA",
            "--run-quarantined", f"--junitxml={junit}",
        ]  # fmt: skip
        if browser != UNIT:
            command += [
                "-m", "browser", "--browser", browser,
                "--tracing", "retain-on-failure", "--screenshot", "only-on-failure",
                "--output", str(out / f"run-{number}"),
            ]  # fmt: skip
        command += ids
        code = subprocess.run(command, check=False).returncode  # noqa: S603 (no shell)
        found = results(junit)
        done += 1
        for name, ending in found.items():
            counts[f"{name}\t{ending}"] += 1
        red = code != 0 or not found or any(e != "passed" for e in found.values())
        if red:
            red_runs.append(number)
            print(f"=== run {number} is red (pytest exit {code})", flush=True)
        save(finished=red and mode == "stop")
        if red and mode == "stop":
            break
    save(finished=True)
    print(f"=== {done} runs, red: {red_runs or 'none'}")
    if red_runs:
        sys.exit(1)


def summary(folder: Path) -> None:
    """Adds up the runners' counts against what was asked, and fails unless every runner
    reported, finished and found no red run (and in "full" mode ran every run asked)."""
    cells, runs_asked, runners = plan()
    mode = env("MODE")
    swapped = source()
    reports: dict[tuple[str, str, int], dict] = {}
    for file in sorted(folder.rglob("counts.json")):
        data = json.loads(file.read_text(encoding="utf-8"))
        reports[(data["browser"], data["os"], data["slice"])] = data
    problems: list[str] = []
    done: Counter[tuple[str, str]] = Counter()
    red: dict[tuple[str, str], list[int]] = {}
    rows: dict[tuple[str, str], Counter[str]] = {}
    for cell in cells:
        key = (str(cell["browser"]), str(cell["os"]), int(str(cell["slice"])))
        where = key[:2]
        red.setdefault(where, [])
        data = reports.get(key)
        if data is None:
            problems.append(f"{key[0]}, {key[1]}, runner {key[2]}: did not report")
            continue
        if not data["finished"]:
            problems.append(
                f"{key[0]}, {key[1]}, runner {key[2]}: cut short, runs done: {data['runs']}"
            )
        done[where] += data["runs"]
        red[where].extend(data["red_runs"])
        for item, n in data["counts"].items():
            name, ending = item.split("\t")
            rows.setdefault((f"{where[0]} ({where[1]})", name), Counter())[ending] += n
    lines = [
        "## Isolation runs (TST-08)",
        "",
        f"Mode: {mode}; {runners} runners per browser or system "
        f"({UNIT}: the tests outside tests/browser/).",
    ]
    if swapped:
        lines.append(f"Source swapped before the runs: `{swapped[1]}` as at `{swapped[0]}`.")
    lines += [
        "",
        "| browser or unit (system) | runs done / asked | red runs |",
        "|---|---|---|",
    ]
    for where in sorted(red):
        reds = sorted(red[where])
        lines.append(
            f"| {where[0]} ({where[1]}) | {done[where]} / {runs_asked} "
            f"| {len(reds)}: {reds or 'none'} |"
        )
        if reds:
            problems.append(f"{where[0]}, {where[1]}: red runs {reds}")
        elif mode == "full" and done[where] < runs_asked:
            problems.append(f"{where[0]}, {where[1]}: {done[where]} of {runs_asked} runs")
    lines += [
        "",
        "| browser or unit (system) | test | passed | failed | error | skipped |",
        "|---|---|---|---|---|---|",
    ]
    for (where_text, name), c in sorted(rows.items()):
        lines.append(
            f"| {where_text} | `{name}` | {c['passed']} | {c['failed']} | {c['error']} "
            f"| {c['skipped']} |"
        )
    lines += ["", "**Red:**" if problems else "**Green:** every runner reported and finished."]
    lines += [f"- {problem}" for problem in problems]
    text = "\n".join(lines) + "\n"
    print(text)
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with Path(target).open("a", encoding="utf-8") as out:
            out.write(text)
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    if sys.argv[1:2] == ["matrix"]:
        matrix()
    elif sys.argv[1:2] == ["swap"]:
        swap(Path.cwd())
    elif sys.argv[1:2] == ["run"]:
        run()
    elif sys.argv[1:2] == ["summary"] and len(sys.argv) == 3:
        summary(Path(sys.argv[2]))
    else:
        sys.exit(__doc__)
