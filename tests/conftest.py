"""Shared test configuration.

Hypothesis profiles (select with the HYPOTHESIS_PROFILE environment variable):
- dev (default): quick, for local runs
- ci: every pull request; deterministic, so a red run can be reproduced
- nightly: many more examples to find rare edge cases
"""

import hashlib
import logging
import os
import pickle
import re
import sys
import tempfile
import threading
from collections.abc import Callable, Generator, Iterator
from pathlib import Path

import platformdirs
import pytest
from hypothesis import HealthCheck, settings

# --- the person's own folders (#2583) --------------------------------------------------------
# No test may read or write the settings, voices, projects, log or audiobooks of the person
# at this computer: with the Qwen voices installed, tests failed that pass without them. Set
# before the app is imported, not in a fixture: `sci2audio.voices` looks for the Qwen voices at
# import, and a module's fixture runs before a test's. The variable reaches the programs that
# tests start, too.
_OWN_FOLDERS = tempfile.TemporaryDirectory(prefix="sci2audio-tests-", ignore_cleanup_errors=True)


def _stand_in(kind: str) -> Callable[..., Path]:
    return lambda *args, **_: Path(_OWN_FOLDERS.name, kind, *args[:1])


for _kind in ("config", "data", "cache", "log", "documents"):
    setattr(platformdirs, f"user_{_kind}_path", _stand_in(_kind))
os.environ["SCI2AUDIO_QWEN_HOME"] = str(Path(_OWN_FOLDERS.name, "no-qwen"))

# imported here, not in the lock fixture: the first test to ask for the app would pay its
# import (0.4 s on a CI runner) inside the time limit (#1730)
from sci2audio.app import instance, keystore  # noqa: E402

pytest_plugins = ["pytester"]  # tests/unit/test_quarantine.py runs pytest on made-up tests

# no deadline in any profile: precheck runs under `dev` on a busy machine, where load alone
# pushed a 4 ms example past the 200 ms default into a FlakyFailure (#1291)
settings.register_profile("dev", max_examples=50, deadline=None)
settings.register_profile(
    "ci",
    max_examples=100,
    derandomize=True,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile("nightly", max_examples=2000, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))


# --- quarantine (D-374) ------------------------------------------------------------------
# A test that failed twice without a code cause is skipped the same day with
# `@pytest.mark.quarantined(issue=N, reason="...")`, linked to the GitHub issue that tracks
# its fix. `platform="win32"` (a `sys.platform` value) limits the skip to one system, and
# `browser="webkit"` (a pytest-playwright browser name) to one browser of the browser tests.
# Every quarantined test is fixed before the next release (D-374, D-739). List them with
# `uv run pytest -m quarantined --collect-only -q`; run them with `--run-quarantined`.


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-quarantined",
        action="store_true",
        help="run the quarantined tests too (to fix them, D-374)",
    )
    parser.addoption(
        "--time-limit",
        metavar="RULES",
        help="fail an unmarked test over the limit RULES states, or a listed exception over "
        "its own ceiling (.claude/rules/tests.md; Linux CI only, #1020, #1347)",
    )


BROWSERS = ("chromium", "firefox", "webkit")  # pytest-playwright's names


def _benchmarks_off(config: pytest.Config) -> str | None:
    """Why pytest-benchmark gives its fixture no stats in this run, else None: it switches
    itself off under xdist (parallel runs time nothing reliably) and with --benchmark-disable."""
    if config.getoption("dist", "no") != "no" or os.environ.get("PYTEST_XDIST_WORKER"):
        return "no benchmark stats under xdist (run it without -n; the nightly run does)"
    if config.getoption("benchmark_disable", False) and not config.getoption(
        "benchmark_enable", False
    ):
        return "no benchmark stats with --benchmark-disable"
    return None


# --- time limit of a fast test (#1020) ------------------------------------------------------
# The limit and its exceptions live in one place, the "Time limit" section of
# .claude/rules/tests.md, so the rule a person reads is the rule CI applies. Only the Linux
# shards pass --time-limit: the number was measured there, and a laptop under load or a
# slower system would fail tests that are fine.

_LIMIT = pytest.StashKey[tuple[float, dict[str, float]]]()
_SPENT = pytest.StashKey[dict[str, float]]()
_FAILED = pytest.StashKey[bool]()
# one bullet indented under "Exceptions"; [ \t] so a match never runs on past a blank line
EXCEPTION = re.compile(r"^[ \t]+- `([^`]+)`(.*)$", re.M)
SECONDS = re.compile(r"at most \*\*(\d+(?:\.\d+)?) s\*\*")


def read_time_limit(rules: Path) -> tuple[float, dict[str, float]]:
    """The seconds a fast test may take, and the ceiling of each test id exempt from it,
    from `rules`."""
    text = rules.read_text(encoding="utf-8")
    if "\n## Time limit\n" not in text:
        raise pytest.UsageError(f"{rules}: no '## Time limit' section")
    section = text.split("\n## Time limit\n", 1)[1].split("\n## ", 1)[0]
    # a ceiling is written like the limit: read the limit with the exceptions taken out, so
    # the order of the bullets cannot swap the two
    limit = SECONDS.search(EXCEPTION.sub("", section))
    if limit is None:
        raise pytest.UsageError(f"{rules}: the Time limit section names no 'at most **N s**'")
    ceilings: dict[str, float] = {}
    for test_id, reason in EXCEPTION.findall(section):
        if not re.match(r":\s*\S", reason):  # an exception is spared only with its reason
            raise pytest.UsageError(f"{rules}: the exception {test_id} gives no reason")
        ceiling = SECONDS.search(reason)
        if ceiling is None:  # else a listed test could grow without bound unseen (#1347)
            raise pytest.UsageError(
                f"{rules}: the exception {test_id} names no ceiling 'at most **N s**'"
            )
        if float(ceiling.group(1)) <= float(limit.group(1)):
            raise pytest.UsageError(
                f"{rules}: the ceiling of the exception {test_id} is not above the limit, "
                "so it spares nothing"
            )
        ceilings[test_id] = float(ceiling.group(1))
    return float(limit.group(1)), ceilings


def pytest_configure(config: pytest.Config) -> None:
    rules = config.getoption("--time-limit")
    if rules:
        config.stash[_LIMIT] = read_time_limit(Path(rules))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if _LIMIT not in item.config.stash:
        return report
    limit, exceptions = item.config.stash[_LIMIT]
    if report.when == "setup":  # a try starts here: a second try is timed on its own
        item.stash[_SPENT] = {}
        item.stash[_FAILED] = False
    # Its setup counts (fixtures, PDFs). One time per stage, the last report's: a subtest
    # reports its own share of the call first, and the test's report of the call, which
    # comes after them, already holds it (#1475).
    item.stash.setdefault(_SPENT, {})[report.when] = report.duration
    spent = sum(item.stash[_SPENT].values())
    if report.failed:  # a failed test is reported once, for its failure, not again for time
        item.stash[_FAILED] = True
    if report.when != "teardown" or item.stash.get(_FAILED, False) or spent <= limit:
        return report
    if item.get_closest_marker("slow") or item.get_closest_marker("benchmark"):
        return report
    # a listed id holds each case of a parametrized test to its ceiling on its own
    ceiling = exceptions.get(item.nodeid, exceptions.get(item.nodeid.split("[", 1)[0]))
    if ceiling is None:
        report.longrepr = (
            f"{item.nodeid} took {spent:.2f} s, over the {limit:g} s limit of a fast test "
            "(setup, call and teardown). Make it faster, mark it slow, or list it with its "
            "reason under 'Time limit' in .claude/rules/tests.md (#1020)."
        )
    elif spent <= ceiling:
        return report
    else:
        report.longrepr = (
            f"{item.nodeid} took {spent:.2f} s, over the {ceiling:g} s ceiling its exception "
            "names under 'Time limit' in .claude/rules/tests.md (#1347). Make it faster, mark "
            "it slow, or measure it again and raise its ceiling with the new times."
        )
    report.outcome = "failed"
    return report


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    run_them = config.getoption("--run-quarantined")
    off = _benchmarks_off(config) if config.pluginmanager.hasplugin("benchmark") else None
    for item in items:
        if off and "benchmark" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.skip(reason=off))
        marker = item.get_closest_marker("quarantined")
        if marker is None:
            continue
        issue = marker.kwargs.get("issue")
        reason = marker.kwargs.get("reason")
        if not isinstance(issue, int) or isinstance(issue, bool) or issue <= 0 or not reason:
            raise pytest.UsageError(
                f"{item.nodeid}: quarantined needs issue=<GitHub issue number> and reason=..."
            )
        if marker.args or set(marker.kwargs) - {"issue", "reason", "platform", "browser"}:
            raise pytest.UsageError(
                f"{item.nodeid}: quarantined takes only issue=, reason=, platform= and browser="
            )
        platform = marker.kwargs.get("platform")
        browser = marker.kwargs.get("browser")
        if browser is not None and browser not in BROWSERS:  # a typo would quarantine nothing
            raise pytest.UsageError(
                f"{item.nodeid}: quarantined browser= is one of {', '.join(BROWSERS)}"
            )
        if run_them or (platform is not None and sys.platform != platform):
            continue
        if browser is not None and _browser_of(item) != browser:
            continue
        item.add_marker(pytest.mark.skip(reason=f"quarantined, see #{issue}: {reason}"))


def _browser_of(item: pytest.Item) -> str | None:
    """The browser a browser test runs in (pytest-playwright's `browser_name`), else None."""
    callspec = getattr(item, "callspec", None)
    return callspec.params.get("browser_name") if callspec is not None else None


def pytest_report_collectionfinish(config: pytest.Config, items: list[pytest.Item]) -> list[str]:
    """Name every quarantined test at the top of each run, so the list is never forgotten."""
    lines = []
    for item in items:
        marker = item.get_closest_marker("quarantined")
        if marker is not None:
            issue, where = marker.kwargs.get("issue"), marker.kwargs.get("platform")
            browser = marker.kwargs.get("browser")
            if browser is not None and _browser_of(item) != browser:
                continue
            lines.append(f"  #{issue} {item.nodeid}" + (f" (on {where})" if where else ""))
    if not lines:
        return []
    banner = f"{len(lines)} quarantined test(s), each to be fixed before the next release"
    return [f"{banner} (D-374, D-739):", *lines]


# --- the running app's lock (#641) -----------------------------------------------------------
# The app and `sci2audio ui` look for a running sci2audio in the user data folder and ask it
# to show itself. No test may find the person's own running app there, or leave a lock behind.


@pytest.fixture(autouse=True)
def _no_real_app_lock(
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # a folder per test, made only when a test writes a lock
    name = hashlib.sha256(request.node.nodeid.encode()).hexdigest()[:16]
    path = tmp_path_factory.getbasetemp() / "app-lock" / name / instance.LOCK_NAME
    monkeypatch.setattr(instance, "default_instance_file", lambda: path)


# --- the system keychain (#1689) -----------------------------------------------------------
# The entry points make the real key store, and tests run them, so making it is allowed;
# what reaches a keychain of this computer is not. The guard fails the test with pytest's
# own exception, which no `except Exception` of the code under test can take for "no key".


@pytest.fixture(autouse=True)
def _no_real_keychain(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(module: str, name: str) -> object:
        pytest.fail(f"a test reached the system keychain ({module}.{name}): use MemoryKeys")

    monkeypatch.setattr(keystore, "_load", refused)


# --- the root logger (#2390) -----------------------------------------------------------------
# Each program's `main` decides what its process prints of Python's logging by a handler on
# the root logger, which stays. Tests run `main` in this process, so each one takes the
# handlers back to what it found: else a later test on the same worker prints log lines that
# it, run alone, does not.


@pytest.fixture(autouse=True)
def _root_log_handlers_put_back() -> Iterator[None]:
    root = logging.getLogger()
    before = root.handlers[:]
    yield
    root.handlers[:] = before


# --- the text steps' caches under mutmut (#1164) ------------------------------------------
# mutmut runs the tests once on the unmutated code, then forks a worker per mutant: a cache
# that run filled (a block's readings, a step's compiled patterns) would answer for every
# mutant, which then survives. Under mutmut each test starts with every cache of the text
# steps empty; walking the loaded modules finds a new cache without a list to keep. The fast
# suite keeps its caches, and pays nothing.


def _textprep_caches() -> Iterator[Callable[[], object]]:
    for name, module in list(sys.modules.items()):
        if name != "sci2audio.textprep" and not name.startswith("sci2audio.textprep."):
            continue
        for value in list(vars(module).values()):
            # the text steps' own caches, not one imported from elsewhere
            clear = getattr(value, "cache_clear", None)
            if callable(clear) and getattr(value, "__module__", None) == name:
                yield clear


@pytest.fixture(autouse=True)
def _fresh_textprep_caches_under_mutmut() -> None:
    if "MUTANT_UNDER_TEST" in os.environ:
        for clear in _textprep_caches():
            clear()


# --- PDF reader processes (D-581) ----------------------------------------------------------
# Every PDF is read in a child process, about 0.2 s each; the job, web and command-line tests
# read the same few files hundreds of times. Each distinct file (its bytes, name and the
# limits in force) is read in a real child once per run, and so are its page labels; later
# reads of it get a fresh copy of that result, as from the child. The workers of a run share
# the results in the run's temporary folder (#3022): the sample papers alone take 25 s on
# Linux CI, and a dozen modules read them. Tests marked `every_pdf_read` (the reader's own
# tests) or `benchmark` (speed measurements) always start a child.

_PDF_READS: dict[tuple[object, ...], bytes] = {}


class _SharedReads:
    """The reads the workers of this run share, a file each; none in a run without workers
    (nor under mutmut, whose mutants would answer for each other)."""

    def __init__(self, factory: pytest.TempPathFactory) -> None:
        self._folder: Path | None = None
        if "PYTEST_XDIST_WORKER" in os.environ:
            self._folder = factory.getbasetemp().parent / "pdf-reads"
            self._folder.mkdir(exist_ok=True)

    def _file(self, key: tuple[object, ...]) -> Path | None:
        target, *rest = key
        # a test's own stand-in for a reader stays with the test's worker
        if self._folder is None or getattr(target, "__module__", "") != "sci2audio.extraction.pdf":
            return None
        name = repr((target.__qualname__, *rest))  # type: ignore[attr-defined]
        return self._folder / hashlib.sha256(name.encode()).hexdigest()

    def get(self, key: tuple[object, ...]) -> bytes | None:
        file = self._file(key)
        try:
            return None if file is None else file.read_bytes()
        except OSError:  # not read yet, or on Windows just being put there
            return None

    def put(self, key: tuple[object, ...], read: bytes) -> None:
        file = self._file(key)
        if file is None:
            return
        part = file.with_suffix(f".{os.getpid()}")
        try:
            part.write_bytes(read)
            part.replace(file)  # whole or not at all: another worker may be looking
        except OSError:  # another worker was first and has it open (Windows)
            part.unlink(missing_ok=True)


@pytest.fixture(autouse=True)
def _each_pdf_read_once(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    if request.node.get_closest_marker("every_pdf_read") or request.node.get_closest_marker(
        "benchmark"
    ):
        return
    from sci2audio.extraction import isolate, pdf

    real = pdf._isolated
    labels = pdf._labels_of_file
    shared = _SharedReads(tmp_path_factory)

    def once(
        target: Callable[..., object],
        path: str,
        *,
        on_step: Callable[[str], None] | None = None,
        cancel: threading.Event | None = None,
        extra: tuple[object, ...] = (),
    ) -> object:
        # regions of a page (#293): what is asked differs from call to call
        if extra and target is not labels:
            return real(target, path, on_step=on_step, cancel=cancel, extra=extra)
        try:
            data = Path(path).read_bytes()
        except OSError:
            return real(target, path, on_step=on_step, cancel=cancel, extra=extra)
        if cancel is not None and cancel.is_set():  # the real reader's answer to a cancel
            return real(target, path, on_step=on_step, cancel=cancel, extra=extra)
        limits = tuple(getattr(pdf, name) for name in pdf._LIMITS)
        key = (target, hashlib.sha256(data).digest(), Path(path).name, limits)
        key += (pdf.MAX_MEMORY, pdf.STEP_SECONDS, *extra)
        read = _PDF_READS.get(key) or shared.get(key)
        if read is None:
            steps: list[str] = []
            # an error is raised, and not kept
            result = real(target, path, on_step=steps.append, cancel=cancel, extra=extra)
            if isinstance(result, isolate.Stopped):
                return result
            read = pickle.dumps((result, steps), pickle.HIGHEST_PROTOCOL)
            shared.put(key, read)
        _PDF_READS[key] = read
        result, steps = pickle.loads(read)  # noqa: S301 - this run wrote it, in its own folder
        for step in steps:  # the child's steps, as it reported them (#343)
            isolate._tell(on_step, step)
        return result

    monkeypatch.setattr(pdf, "_isolated", once)
