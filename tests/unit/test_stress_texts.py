"""Rules for the stress texts in tests/stress/ (#1443).

How a stress text is read is never checked here: they are for listening. What is checked
is that the set stays usable, so a sidecar never names a spot its text no longer has.
"""

import re
from pathlib import Path

STRESS = Path(__file__).resolve().parents[1] / "stress"
LICENSES = STRESS / "LICENSES.md"
NAME = re.compile(r"(en|de)-\d\d-[a-z0-9]+(?:-[a-z0-9]+)*\.txt")
STATUS = re.compile(r"(handled: .+|open: #\d+.*|undecided: #\d+.*|new)")
MIN_WORDS, MAX_WORDS = 300, 600
SIDECAR_COLUMNS = ["Printed", "Expected reading", "Status"]


def texts() -> list[Path]:
    return sorted(STRESS.glob("*.txt"))


def sidecar(text: Path) -> Path:
    return text.with_name(text.name.removesuffix(".txt") + ".expect.md")


def cells(line: str) -> list[str]:
    # a bar inside a cell is written \| so the table holds together
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line)[1:-1]]


def table(path: Path) -> list[list[str]]:
    """The rows of the first Markdown table in `path`, its header first, without the rule."""
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("|")]
    return [cells(line) for line in lines if not re.fullmatch(r"\|[\s|:-]+\|", line)]


def printed(cell: str) -> str:
    return cell.removeprefix("`").removesuffix("`").replace("\\n", "\n")


def test_there_are_stress_texts() -> None:
    assert texts(), "tests/stress/ holds no stress text"


def test_every_text_is_named_by_language_number_and_family() -> None:
    bad = [path.name for path in texts() if not NAME.fullmatch(path.name)]
    assert not bad, f"not <lang>-<nn>-<family>.txt: {bad}"


def test_every_text_has_its_sidecar_and_every_sidecar_its_text() -> None:
    missing = [path.name for path in texts() if not sidecar(path).is_file()]
    orphans = [
        path.name
        for path in STRESS.glob("*.expect.md")
        if not path.with_name(path.name.removesuffix(".expect.md") + ".txt").is_file()
    ]
    assert not missing, f"texts without a .expect.md: {missing}"
    assert not orphans, f"sidecars without a text: {orphans}"


def test_every_text_has_exactly_one_licence_row_and_every_row_a_text() -> None:
    header, *rows = table(LICENSES)
    files = [row[header.index("File")].strip("`") for row in rows]
    names = [path.name for path in texts()]
    assert sorted(files) == names, f"LICENSES.md lists {sorted(files)}, the folder has {names}"
    licences = {row[header.index("Licence")] for row in rows}
    assert licences == {"CC0-1.0"}, f"stress texts are written for sci2audio, CC0: {licences}"


def test_every_text_stays_a_short_section() -> None:
    words = {path.name: len(path.read_text(encoding="utf-8").split()) for path in texts()}
    out = {name: n for name, n in words.items() if not MIN_WORDS <= n <= MAX_WORDS}
    assert not out, f"outside {MIN_WORDS} to {MAX_WORDS} words: {out}"


def test_every_sidecar_spot_is_still_in_its_text_and_has_a_status() -> None:
    problems = []
    for text in texts():
        header, *rows = table(sidecar(text))
        if header != SIDECAR_COLUMNS:
            problems.append(f"{sidecar(text).name}: columns {header}, not {SIDECAR_COLUMNS}")
            continue
        if not rows:
            problems.append(f"{sidecar(text).name}: no spot")
        body = text.read_text(encoding="utf-8")
        for shape, _reading, status in rows:
            if printed(shape) not in body:
                problems.append(f"{sidecar(text).name}: {shape} is not in {text.name}")
            if not STATUS.fullmatch(status):
                problems.append(f"{sidecar(text).name}: {shape} has the status {status!r}")
    assert not problems, "\n".join(problems)
