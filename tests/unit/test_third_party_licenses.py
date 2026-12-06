"""The licence table puts a package where the lock says it goes (#1485, #1911).

A package that reaches users, directly or through another package, is named under the
run-time dependencies, in its own row or its parent's; one that only the dev group installs
is listed under the test-only components. Whether a package ships is read from `uv.lock`,
from sci2audio's own dependencies and its extras on every system, never from the dev group.
No row names the version of a package in the lock: the lock holds it, and a version in a row
would go stale with every Dependabot bump.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LICENCES = ROOT / "THIRD_PARTY_LICENSES.md"
LOCK = ROOT / "uv.lock"

RUN_TIME = "## Run-time dependencies"
TEST_ONLY = "## Test-only components"


def lock_packages() -> dict[str, list[dict[str, object]]]:
    lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
    packages: dict[str, list[dict[str, object]]] = {}
    for package in lock["package"]:
        packages.setdefault(package["name"], []).append(package)
    return packages


def shipped() -> set[str]:
    """Every package installed with sci2audio and any of its extras, dev group left out."""
    packages = lock_packages()
    (own,) = packages["sci2audio"]
    todo: list[dict[str, object]] = list(own["dependencies"])  # type: ignore[arg-type]
    for extra in own["optional-dependencies"].values():  # type: ignore[union-attr]
        todo.extend(extra)
    seen: set[tuple[str, str]] = set()
    names: set[str] = set()
    while todo:
        dependency = todo.pop()
        name = str(dependency["name"])
        extras = [str(e) for e in dependency.get("extra", [])]  # type: ignore[union-attr]
        for key in ["", *extras]:
            if (name, key) in seen:
                continue
            seen.add((name, key))
            names.add(name)
            for package in packages[name]:
                if key:
                    todo.extend(package.get("optional-dependencies", {}).get(key, []))  # type: ignore[union-attr]
                else:
                    todo.extend(package.get("dependencies", []))  # type: ignore[arg-type]
    return names


def section(heading: str) -> str:
    text = LICENCES.read_text(encoding="utf-8")
    start = text.index(heading)
    end = text.find("\n## ", start + len(heading))
    return text[start : end if end != -1 else len(text)]


def row(heading: str, link: str) -> str | None:
    return next((line for line in section(heading).splitlines() if link in line), None)


def visible(text: str) -> str:
    """The text a reader sees: a link's target is no place to name a package."""
    return re.sub(r"\]\([^)]*\)", "]", text)


def spelled(name: str) -> str:
    """A lock name as the table may spell it: any case, `.` or `_` for `-`."""
    return r"(?<![\w.-])" + r"[-_.]".join(map(re.escape, name.split("-")))


def named(text: str, name: str) -> bool:
    pattern = spelled(name) + r"(?![\w-]|\.\w)"
    return re.search(pattern, visible(text), re.IGNORECASE) is not None


@pytest.mark.parametrize(
    ("name", "link", "licence"),
    [
        ("httpx", "[httpx](https://github.com/encode/httpx)", "BSD-3-Clause"),
        ("weasel", "[weasel](https://github.com/explosion/weasel)", "MIT"),
        ("hypothesis", "[Hypothesis](https://github.com/HypothesisWorks/hypothesis)", "MPL-2.0"),
    ],
)
def test_a_package_has_its_row_in_the_section_the_lock_puts_it_in(
    name: str, link: str, licence: str
) -> None:
    ships = name in shipped()
    here, not_here = (RUN_TIME, TEST_ONLY) if ships else (TEST_ONLY, RUN_TIME)
    found = row(here, link)
    assert found is not None, f"{name} has no row under {here!r}"
    assert row(not_here, link) is None, f"{name} is also listed under {not_here!r}"
    assert f"| {licence}" in found


def test_the_lock_ships_httpx_and_weasel_through_spacy_and_hypothesis_only_in_dev() -> None:
    """The facts the rows above rest on: spacy -> weasel -> httpx; Hypothesis is dev only."""
    packages = lock_packages()
    (spacy,) = packages["spacy"]
    (weasel,) = packages["weasel"]
    assert "weasel" in [d["name"] for d in spacy["dependencies"]]  # type: ignore[union-attr, index]
    assert "httpx" in [d["name"] for d in weasel["dependencies"]]  # type: ignore[union-attr, index]
    assert {"spacy", "weasel", "httpx"} <= shipped()
    assert "hypothesis" not in shipped()


def test_the_httpx_row_does_not_claim_starlettes_test_client() -> None:
    """Starlette's TestClient imports httpx2 first and falls back to httpx only without it;
    httpx2 ships here (through anthropic and huggingface_hub)."""
    found = row(RUN_TIME, "[httpx](https://github.com/encode/httpx)")
    assert found is not None
    assert "TestClient` runs on httpx2" in found
    assert "httpx2" in shipped()


def test_every_package_the_lock_ships_is_named_under_the_run_time_dependencies() -> None:
    """On any system, the catch-all included: a '...' names nothing (#1911)."""
    rows = section(RUN_TIME)
    assert sorted(name for name in shipped() if not named(rows, name)) == []


def test_no_row_names_a_version_of_a_package_in_the_lock() -> None:
    """A pin in a command that runs a package from outside the lock (`fonttools==4.55.3`)
    is the command's, not a row's version."""
    text = visible(LICENCES.read_text(encoding="utf-8"))
    version = r"\]?\s+v?\d+(?:\.\d+)+"
    stale = [
        match.group(0)
        for name in lock_packages()
        for match in re.finditer(spelled(name) + version, text, re.IGNORECASE)
    ]
    assert stale == []


def test_the_name_check_reads_the_table_as_written() -> None:
    """The spellings the rows use match the lock's names, and nothing else does."""
    assert named("[jaraco.classes](https://x)", "jaraco-classes")
    assert named("MarkupSafe and pywin32_ctypes.", "markupsafe")
    assert named("pywin32_ctypes.", "pywin32-ctypes")
    assert not named("[spaCy](https://github.com/explosion/spacy-loggers)", "spacy-loggers")
    assert not named("spacy-legacy", "spacy")
    assert not named("the spacy.io site", "spacy")
    assert not named("pyobjc-core", "pyobjc-framework-cocoa")
