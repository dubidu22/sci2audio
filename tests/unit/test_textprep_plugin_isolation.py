"""No code of a text-step plugin runs outside the guard's worker threads (#693, META-03).

A hostile plugin hands over traced objects at every point where it can: its id and
languages, the step its factory makes, its category and stage, what `find` raises, the list
it returns, the edits in it, their offsets and texts, and objects planted in its copies of
the document and the context. Each traced dunder records the thread it runs in. The job's
thread may make the guard wait, but it must never run one of them: a plugin's code there
runs outside the time limit and outside any `try`, so it could hang or stop the job.
"""

import gc
import json
import threading
import time
import traceback
import types
from importlib.metadata import EntryPoint
from pathlib import Path

import broken_text_plugins as broken
import pytest
from frozen_heap import heap_frozen

from sci2audio.app import JobRunner, JobSettings
from sci2audio.core import BlockKind
from sci2audio.testing import make_document
from sci2audio.textprep import StepContext, StepError, plugins, run_steps
from sci2audio.textprep.api import PLUGIN_GROUP
from sci2audio.textprep.plugins import installed_steps

EN = StepContext("en")
WORKERS = ("loading text step ", "text step ")  # the thread names the guard gives

# the case, and whether the plugin ends as a problem rather than a step that runs
CASES = {
    "id": False,
    "languages": False,
    "step": False,
    "category": True,
    "stage": True,
    "exception": True,
    "system-exit": True,
    "base-exception": True,
    "list": False,
    "edit": False,
    "offsets": False,
    "replacement": False,
    "document": True,
    "context": False,
}


# The threads the guard and these tests start. One that an earlier test let go may still be
# running as the next test starts, and its `gc.collect()` makes that test's collections free
# nothing (#804), or moves the collector's counters under it (#2009).
LEFTOVERS = (
    "loading text step ",
    "text step ",
    "busy collector",
    "young collector",
    "cycle dropper",
)


def wait_for_leftovers(bound: float) -> None:
    deadline = time.monotonic() + bound
    while alive := [t for t in threading.enumerate() if t.name.startswith(LEFTOVERS)]:
        if time.monotonic() >= deadline:
            names = ", ".join(sorted(t.name for t in alive))
            pytest.fail(f"threads of an earlier test still alive after {bound:g} s: {names}")
        alive[0].join(max(deadline - time.monotonic(), 0))


def start_quiet(monkeypatch: pytest.MonkeyPatch, bound: float = 10.0) -> None:
    """No thread of an earlier test is left to collect, the guard's process-wide state is a
    fresh process's, and what earlier tests left dies now, in a collection of this thread's
    own: a `gc.collect()` that found something, so not one that met another thread's (#804)."""
    KEPT.clear()
    wait_for_leftovers(bound)
    monkeypatch.setattr(plugins, "_hung_collection", None)
    monkeypatch.setattr(plugins, "_breeding_failed", False)
    deadline = time.monotonic() + bound
    while True:
        canary = plugins._canary()
        if gc.collect() and canary() is None:
            return
        if time.monotonic() >= deadline:
            pytest.fail(f"no collection of this thread's own within {bound:g} s")
        time.sleep(0.001)


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    start_quiet(monkeypatch)
    broken.CALLS.clear()
    with heap_frozen():
        yield broken.CALLS
    broken.CALLS.clear()
    # what this test let go ends here, while monkeypatch still holds the guard's state: a
    # breeding worker sets `_breeding_failed`, and one let go may do so as it ends
    wait_for_leftovers(10.0)


@pytest.fixture
def hang():
    broken.HANG.clear()
    yield
    broken.HANG.set()


def paper():
    return make_document(
        [(BlockKind.PARAGRAPH, "Smith & Jones agree."), (BlockKind.PARAGRAPH, "A second one.")]
    )


# The steps live as long as a job's runner, and the plugin's step object with them, so its
# own `__del__` runs where the runner is dropped (docs/plugins.md); this list keeps them
# until the test has looked.
KEPT: list[object] = []


def hostile_steps(case: str):
    attribute = case.replace("-", "_")
    entry = EntryPoint("hostile", f"broken_text_plugins:HOSTILE.{attribute}", PLUGIN_GROUP)
    steps = installed_steps(entry_points=[entry], timeout=5.0, load_timeout=5.0)
    KEPT.append(steps)
    return steps


def outside_the_guard(calls: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return [(dunder, thread) for dunder, thread in calls if not thread.startswith(WORKERS)]


def problems_of_a_run(case: str, strict: bool) -> list[str]:
    steps = hostile_steps(case)
    try:
        run = run_steps(paper(), EN, steps, strict=strict)
    except StepError as error:
        "".join(traceback.format_exception(error))  # what a crash report would show
        return ["hostile"]
    run.script()
    return [p.name for p in steps.problems] + [p.step for p in run.problems]


def problems_of_a_job(case: str, folder: Path) -> list[str]:
    source = folder / "note.txt"
    source.write_text("Smith & Jones agree.\n", encoding="utf-8")
    job = JobRunner(hostile_steps(case)).run_script(source, JobSettings(), folder / "w")
    job.files.report_markdown.read_text(encoding="utf-8")
    data = json.loads(job.files.report_json.read_text(encoding="utf-8"))
    return [problem["step"] for problem in data.get("problems", [])]


@pytest.mark.parametrize("path", ["run", "strict-run", "job-and-report"])
@pytest.mark.parametrize("case", CASES)
def test_no_plugin_object_is_touched_outside_a_guard_worker(
    case: str, path: str, calls, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # this is about threads, not the limit: late in a macOS shard a full collection may take
    # longer than 5 s, and the plugin would be refused for it (#2443)
    monkeypatch.setattr(plugins, "PLUGIN_COLLECT_TIMEOUT", 60.0)
    if path == "job-and-report":
        problems = problems_of_a_job(case, tmp_path)
    else:
        problems = problems_of_a_run(case, strict=path == "strict-run")
    assert outside_the_guard(calls) == []
    assert ("hostile" in problems) is CASES[case]


@pytest.mark.parametrize("case", ["id", "languages", "step"])
def test_a_step_refused_for_a_late_collection_dies_in_its_worker(case, calls, monkeypatch) -> None:
    """#2431: on a slow machine the collection after loading ends late, and the step already
    made is refused. The job's thread must not be the one that drops it."""
    monkeypatch.setattr(plugins, "_cycles_left", lambda limit, state: "it did not end in time")
    steps = hostile_steps(case)
    assert [problem.name for problem in steps.problems] == ["hostile"]
    wait_for_leftovers(10.0)
    assert "__del__" in [dunder for dunder, _ in calls]
    assert outside_the_guard(calls) == []


def test_what_a_call_returns_after_its_limit_dies_in_its_worker(calls) -> None:
    """#2431: the error that says a call was given up holds the guard's frame, but not what
    the call returns later."""
    release = threading.Event()

    def late() -> object:
        release.wait(10)
        return broken.TracedStr("late")

    with pytest.raises(plugins._TimedOut) as given_up:
        plugins._in_worker(late, 0.01, "text step late")
    release.set()
    wait_for_leftovers(10.0)
    del given_up
    gc.collect()
    assert "__del__" in [dunder for dunder, _ in calls]
    assert outside_the_guard(calls) == []


def test_the_tracer_records_the_worker_threads(calls) -> None:
    run_steps(paper(), EN, hostile_steps("list"))
    assert calls
    assert all(thread.startswith(WORKERS) for _, thread in calls)


# ---- the cases #693 names ---------------------------------------------------------------


def steps_of(attribute: str, **timeouts: float):
    step_id = getattr(broken, attribute).id
    entry = EntryPoint(step_id, f"broken_text_plugins:{attribute}", PLUGIN_GROUP)
    steps = installed_steps(entry_points=[entry], **timeouts)
    assert steps.problems == ()
    return steps


def run_with(attribute: str, timeout: float = 5.0):
    return run_steps(paper(), EN, steps_of(attribute, timeout=timeout))


def test_a_planted_object_whose_comparison_blocks_is_given_up(hang) -> None:
    steps = steps_of("BlockingEqStep", timeout=0.2)
    started = time.monotonic()  # loading has its own limit, and a full collection after it
    run = run_steps(paper(), EN, steps)
    # clock-bound: the planted hang never ends; 3 s is 15 times the 0.2 s limit
    assert time.monotonic() - started < 3
    [problem] = run.problems
    assert problem.step == "blocking-eq"
    assert "took longer than 0.2 s" in problem.message


def test_an_offset_whose_index_raises_is_read_as_a_plain_int() -> None:
    run = run_with("NoIndexStep")
    assert run.problems == ()
    [edit] = [edit for edit in run.accepted if edit.step == "no-index"]
    assert [type(n) for n in (edit.span.block, edit.span.start, edit.span.end)] == [int] * 3
    assert "Smith" not in "".join(piece.text for piece in run.script())


class _Held:
    """A cycle whose finalizer keeps its collection running until it is released."""

    def __init__(self, inside: threading.Event, release: threading.Event) -> None:
        self.inside, self.release, self.me = inside, release, self

    def __del__(self) -> None:
        self.inside.set()
        self.release.wait(10)  # a bound only, so a broken test cannot hang the suite


@pytest.fixture
def collector_busy(monkeypatch):
    """Another thread inside `gc.collect()`, as in the #804 repro: there CPython's
    `gc.collect()` returns at once without collecting. `busy(until_worker_tried=True)`
    releases it once a guard worker's `gc.collect()` has returned, so that call frees
    nothing on every run; without, it stays inside until the test ends. Automatic
    collection is off meanwhile, so no other thread collects by chance."""
    collect = gc.collect
    tried = threading.Event()
    release = threading.Event()
    threads: list[threading.Thread] = []

    def collect_and_tell(*args):
        freed = collect(*args)
        if threading.current_thread().name.startswith("text step "):
            tried.set()
        return freed

    def busy(until_worker_tried: bool) -> None:
        inside = threading.Event()

        def hold() -> None:
            _Held(inside, release)
            collect()

        threads.append(threading.Thread(target=hold, name="busy collector", daemon=True))
        if until_worker_tried:
            threads.append(
                threading.Thread(target=lambda: tried.wait(10) and release.set(), daemon=True)
            )
        for thread in threads:
            thread.start()
        assert inside.wait(10)

    was_enabled = gc.isenabled()
    gc.disable()
    monkeypatch.setattr(gc, "collect", collect_and_tell)
    try:
        yield busy
    finally:
        release.set()
        for thread in threads:
            thread.join(10)
        if was_enabled:
            gc.enable()


# What the guard's `_cycles_left` takes from CPython's collector, one assumption per test, so
# that a new CPython (3.14's nightly job, #1428) names the one it breaks.


@pytest.fixture
def no_automatic_collection():
    """No collection starts unless a test calls one, so the counters move only for it."""
    was_enabled = gc.isenabled()
    gc.disable()
    gc.collect()  # what earlier tests left is not counted as a test's own
    yield
    if was_enabled:
        gc.enable()


def test_assumed_a_collection_while_another_thread_collects_frees_nothing_at_once(
    collector_busy,
) -> None:
    """#804: while another thread is inside a collection, `gc.collect()` returns 0 at once."""
    collector_busy(until_worker_tried=False)
    canary = plugins._canary()
    started = time.monotonic()
    assert gc.collect() == 0
    assert canary() is not None
    # clock-bound: the other thread stays inside until the test ends; 2 s is a bound only
    assert time.monotonic() - started < 2


def test_assumed_a_full_collection_is_counted_as_it_ends(no_automatic_collection) -> None:
    """Two full collections that ended after the guard began prove the second started after
    it began; that holds only if a collection is counted at its end, never at its start."""
    full, ended = plugins._full_collections(), plugins._collections()
    inside, release = threading.Event(), threading.Event()

    def hold() -> None:
        _Held(inside, release)
        gc.collect()

    other = threading.Thread(target=hold, name="busy collector", daemon=True)
    other.start()
    try:
        assert inside.wait(10)
        assert (plugins._full_collections(), plugins._collections()) == (full, ended)
    finally:
        release.set()
        other.join(10)
    assert plugins._full_collections() == full + 1
    assert plugins._collections() == ended + 1


class _MakesACanary:
    """A cycle whose finalizer leaves a new cycle, a canary, in the collection that runs it."""

    def __init__(self, made: list[object]) -> None:
        self.made, self.me = made, self

    def __del__(self) -> None:
        self.made.append(plugins._canary())


def test_assumed_a_young_collection_frees_a_cycle_a_finalizer_made(
    no_automatic_collection,
) -> None:
    """#961: what a finalizer makes during a full collection is left for later, and the young
    collection the guard runs after its full one frees it."""
    made: list[object] = []
    _MakesACanary(made)
    assert gc.collect() >= 1
    [canary] = made
    assert canary() is not None
    assert gc.collect(1) == plugins._CANARY_SIZE
    assert canary() is None


@pytest.mark.parametrize("generation", [None, 1], ids=["full", "young"])
def test_assumed_a_canary_counts_as_one_object(no_automatic_collection, generation) -> None:
    """The guard is done when a young collection finds its canary alone (`_CANARY_SIZE`)."""
    canary = plugins._canary()
    found = gc.collect() if generation is None else gc.collect(generation)
    assert found == plugins._CANARY_SIZE == 1
    assert canary() is None


@pytest.mark.parametrize("busy", [False, True], ids=["alone", "another-thread-collecting"])
@pytest.mark.parametrize("attribute", ["CyclicPlantStep", "CyclicErrorStep"])
def test_an_object_in_a_reference_cycle_is_freed_in_the_worker(
    attribute: str, busy: bool, calls, collector_busy
) -> None:
    steps = steps_of(attribute, timeout=5.0)
    if busy:
        collector_busy(until_worker_tried=True)
    run = run_steps(paper(), EN, steps)
    # freed before the run returned, with no collection of this thread's
    assert "__del__" in [dunder for dunder, _ in calls]
    gc.collect()  # what the worker still left for the collector would die here, in this thread
    assert outside_the_guard(calls) == []
    assert [p.step for p in run.problems] == [getattr(broken, attribute).id]


def test_a_worker_that_cannot_collect_gives_up_with_a_clear_problem(
    calls, collector_busy, monkeypatch
) -> None:
    steps = steps_of("ZetaStep", timeout=5.0)
    monkeypatch.setattr(plugins, "PLUGIN_COLLECT_TIMEOUT", 0.2)
    collector_busy(until_worker_tried=False)
    started = time.monotonic()
    run = run_steps(paper(), EN, steps)
    # clock-bound: the other thread never leaves its collection; 3 s is 15 times the bound
    assert time.monotonic() - started < 3
    [problem] = run.problems
    assert problem.step == "zeta"
    assert "not freed within 0.2 s" in problem.message


def test_a_young_collection_in_the_worker_is_not_taken_for_its_full_one(calls, monkeypatch) -> None:
    """A collection that is due runs in whichever thread checks for one, the worker
    included, and is often a young one: it can free a fresh canary in the worker while an
    older cycle of the plugin stays. Here the worker's first two `gc.collect()` calls meet
    another thread's young collection, so they return at once; before the second, a young
    collection runs in the worker, standing for the one CPython would run there."""
    steps = steps_of("AgedCycleStep", timeout=5.0)
    collect = gc.collect
    tries: list[None] = []

    def while_another_thread_collects() -> int:
        inside, release = threading.Event(), threading.Event()

        def hold() -> None:
            _Held(inside, release)
            collect(0)

        other = threading.Thread(target=hold, name="young collector", daemon=True)
        other.start()
        assert inside.wait(10)
        freed = collect()
        release.set()
        other.join(10)
        return freed

    def guard_collect(*args):
        if args or not threading.current_thread().name.startswith("text step "):
            return collect(*args)  # the plugin's own young collection, and everyone else's
        tries.append(None)
        if len(tries) == 2:
            collect(0)
        return while_another_thread_collects() if len(tries) <= 2 else collect()

    was_enabled = gc.isenabled()
    gc.disable()
    monkeypatch.setattr(gc, "collect", guard_collect)
    try:
        run = run_steps(paper(), EN, steps)
        # freed before the run returned, with no collection of this thread's
        assert "__del__" in [dunder for dunder, _ in calls]
    finally:
        monkeypatch.undo()
        if was_enabled:
            gc.enable()
    gc.collect()  # what the worker still left for the collector would die here, in this thread
    assert outside_the_guard(calls) == []
    assert run.problems == ()


def test_the_job_thread_sleeps_from_before_the_call_starts(calls) -> None:
    """Awake while the call blocks, the job's thread would itself run the collection the
    call's allocations made due, and with it the finalizer of the cycle the call dropped."""
    steps = steps_of("BlocksAfterGarbageStep", timeout=5.0)
    run = run_steps(paper(), EN, steps)
    assert "__del__" in [dunder for dunder, _ in calls]
    assert outside_the_guard(calls) == []
    assert run.problems == ()


def test_a_finalizer_that_hangs_in_the_collection_after_the_call_is_given_up(
    calls, hang, monkeypatch
) -> None:
    steps = steps_of("HangingFinalizerStep", timeout=5.0)
    others = steps_of("CyclicPlantStep", timeout=5.0)
    monkeypatch.setattr(plugins, "PLUGIN_COLLECT_TIMEOUT", 0.2)
    monkeypatch.setattr(plugins, "_hung_collection", None)
    started = time.monotonic()
    run = run_steps(paper(), EN, steps)
    # clock-bound: the planted finalizer never ends; 3 s is 15 times the bound
    assert time.monotonic() - started < 3
    [problem] = run.problems
    assert problem.step == "hanging-finalizer"
    assert "not freed within 0.2 s after its call: the collection after it" in problem.message
    # the collector stays held by that finalizer, and so nothing is freed anywhere: a later
    # plugin neither waits for it nor takes the blame, and its call is accepted although its
    # cycle stays (#961, docs/decisions/2026-11-30-961.md)
    later = run_steps(paper(), EN, others)
    [problem] = later.problems
    assert problem.step == "cyclic-plant"
    assert "changed the document" in problem.message
    assert outside_the_guard(calls) == []


def test_a_hung_collection_that_ends_later_does_not_count_as_breeding(
    calls, hang, monkeypatch
) -> None:
    """When the finalizer returns, long past the deadline, its full collection has found the
    cycle, but no young repeat found a new one: nothing bred, so later calls must still wait
    for their own cycles (#2069)."""
    steps = steps_of("HangingFinalizerStep", timeout=5.0)
    monkeypatch.setattr(plugins, "PLUGIN_COLLECT_TIMEOUT", 0.2)
    monkeypatch.setattr(plugins, "_breeding_failed", False)
    [problem] = run_steps(paper(), EN, steps).problems
    assert problem.step == "hanging-finalizer"
    assert "not freed within 0.2 s after its call: the collection after it did not end" in (
        problem.message
    )
    hung = plugins._hung_collection
    assert hung is not None
    broken.HANG.set()  # the finalizer returns: the collection it held ends
    hung[0].join(10)
    assert not hung[0].is_alive()
    assert plugins._breeding_failed is False


def test_a_full_collection_that_ends_past_the_deadline_does_not_count_as_breeding(
    calls, monkeypatch
) -> None:
    """A slow full collection, not a hung one: it ends after the deadline, before the guard's
    limit, with no young repeat run after it (#2069). The worker's clock jumps past the
    deadline inside it, so no real wait decides the outcome."""
    steps = steps_of("ZetaStep", timeout=5.0)
    collect = gc.collect
    late = [0.0]

    def slow_full_collect(*args):
        found = collect(*args)
        worker = threading.current_thread().name == "text step zeta"
        if worker and not args and found and not late[0]:  # the worker's own full collection
            late[0] = 60.0
        return found

    clock = types.SimpleNamespace(monotonic=lambda: time.monotonic() + late[0], sleep=time.sleep)
    monkeypatch.setattr(plugins, "time", clock)
    monkeypatch.setattr(plugins, "_breeding_failed", False)
    monkeypatch.setattr(gc, "collect", slow_full_collect)
    [problem] = run_steps(paper(), EN, steps).problems
    assert late[0]
    assert problem.step == "zeta"
    assert problem.message.endswith(
        "not freed within 5 s after its call: the collection after it did not end in time"
    )
    assert plugins._breeding_failed is False


def test_a_cycle_made_by_a_finalizer_in_the_worker_is_freed_in_the_worker(
    calls, monkeypatch
) -> None:
    """The collection that runs the parent's finalizer does not free the child cycle that
    finalizer makes; the worker collects again until it finds nothing new (#961)."""
    steps = steps_of("FinalizerChildStep", timeout=5.0)
    run = run_steps(paper(), EN, steps)
    gc.collect()  # what the worker still left for the collector would die here, in this thread
    assert outside_the_guard(calls) == []
    # the parent and the child, in the call's worker (a loading worker may free what an
    # earlier test left)
    assert calls.count(("__del__", "text step finalizer-child")) == 2
    assert run.problems == ()


@pytest.fixture
def breeding():
    """The breeder's call is told apart by its young repeats, which run only if the worker's
    full collection ends within the deadline, 0.15 s at a limit of 0.2 s (#2069). In a test
    process that holds a whole suite's objects, under load, a full collection can take longer;
    frozen, those objects are not scanned, and the full collection sees this test's alone."""
    broken.BREED.clear()
    gc.freeze()
    yield
    broken.BREED.set()
    gc.unfreeze()


def test_finalizers_that_keep_making_cycles_are_given_up(calls, breeding, monkeypatch) -> None:
    steps = steps_of("BreedingStep", timeout=5.0)
    monkeypatch.setattr(plugins, "PLUGIN_COLLECT_TIMEOUT", 0.2)
    monkeypatch.setattr(plugins, "_hung_collection", None)
    monkeypatch.setattr(plugins, "_breeding_failed", False, raising=False)
    started = time.monotonic()
    run = run_steps(paper(), EN, steps)
    # clock-bound: the breeding never ends while the test runs; 3 s is 15 times the bound
    assert time.monotonic() - started < 3
    [problem] = run.problems
    assert problem.step == "breeding"
    assert problem.message.endswith(
        "not freed within 0.2 s after its call: their finalizers kept making new reference cycles"
    )
    assert plugins._hung_collection is None  # its worker ended: later calls still wait


def test_after_a_step_whose_finalizers_breed_failed_later_calls_are_accepted(
    calls, breeding, monkeypatch
) -> None:
    """The breeder's leftover cycle breeds in every later collection, so no later call's
    repeats ever find the canary alone; failing them would fail every unrelated plugin for
    one plugin's finalizer, whose step has already failed (#961, as for a hung collector)."""
    breeder = steps_of("BreedingStep", timeout=5.0)  # loaded within the default bound
    monkeypatch.setattr(plugins, "PLUGIN_COLLECT_TIMEOUT", 0.2)
    monkeypatch.setattr(plugins, "_hung_collection", None)
    monkeypatch.setattr(plugins, "_breeding_failed", False, raising=False)
    [problem] = run_steps(paper(), EN, breeder).problems
    assert problem.step == "breeding"
    assert problem.message.endswith(
        "not freed within 0.2 s after its call: their finalizers kept making new reference cycles"
    )
    # the breeding never stops, so waiting out the limit would prove nothing: a later call is
    # accepted after its full collection and one young one
    monkeypatch.setattr(plugins, "PLUGIN_COLLECT_TIMEOUT", 5.0)
    others = steps_of("ZetaStep", timeout=5.0)
    for _ in range(3):
        started = time.monotonic()
        assert run_steps(paper(), EN, others).problems == ()
        # clock-bound: well under the 4.5 s it would wait out; room for a slow full collection
        assert time.monotonic() - started < 2


@pytest.fixture
def kept_alive():
    yield broken.KEPT_ALIVE
    broken.KEPT_ALIVE.clear()


def test_a_cycle_made_by_a_resurrecting_finalizer_is_freed_in_the_worker(calls, kept_alive) -> None:
    """The collection that runs the finalizer does not count the object it kept alive, so it
    seems to have found the canary alone; the child cycle it made is still freed there."""
    steps = steps_of("ResurrectingStep", timeout=5.0)
    run = run_steps(paper(), EN, steps)
    gc.collect()  # what the worker still left for the collector would die here, in this thread
    assert outside_the_guard(calls) == []
    assert calls.count(("__del__", "text step resurrecting")) == 2  # the parent and the child
    assert len(kept_alive) == 1
    assert run.problems == ()


def test_another_threads_garbage_does_not_fail_a_plugin(calls) -> None:
    """A thread that keeps dropping cycles, as a plugin left running past its limit may, puts
    garbage in every full collection; the worker's repeat must not take it for its own."""
    stop = threading.Event()

    def drop_cycles() -> None:
        while not stop.is_set():
            cycle: list[object] = []
            cycle.append(cycle)
            del cycle
            time.sleep(0.001)

    dropper = threading.Thread(target=drop_cycles, name="cycle dropper", daemon=True)
    dropper.start()
    try:
        steps = steps_of("ZetaStep", timeout=5.0)
        run = run_steps(paper(), EN, steps)
    finally:
        stop.set()
        dropper.join(10)
    assert run.problems == ()


def test_a_plugin_error_whose_str_blocks_is_given_up(hang) -> None:
    steps = steps_of("SlowMessageStep", timeout=0.2)
    started = time.monotonic()  # loading has its own limit, and a full collection after it
    run = run_steps(paper(), EN, steps)
    # clock-bound: the planted hang never ends; 3 s is 15 times the 0.2 s limit
    assert time.monotonic() - started < 3
    [problem] = run.problems
    assert problem.step == "slow-message"
    assert "took longer than 0.2 s" in problem.message


# ---- each test starts with a quiet collector (#2009) ------------------------------------


def test_an_earlier_test_s_thread_inside_a_collection_is_waited_out(monkeypatch) -> None:
    """A guard worker an earlier test let go may still be inside a collection as the next test
    starts; while it is, `gc.collect()` frees nothing (#804), and the young canary is not found."""
    inside, release = threading.Event(), threading.Event()

    def finish() -> None:
        _Held(inside, release)
        gc.collect()

    leftover = threading.Thread(target=finish, name="text step let-go", daemon=True)
    leftover.start()
    assert inside.wait(10)
    threading.Timer(0.3, release.set).start()  # it ends on its own, as a let-go worker does
    start_quiet(monkeypatch)
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        canary = plugins._canary()
        assert gc.collect(1) == plugins._CANARY_SIZE == 1
        assert canary() is None
    finally:
        if was_enabled:
            gc.enable()


def test_a_thread_of_an_earlier_test_that_does_not_end_is_named(monkeypatch) -> None:
    release = threading.Event()
    leftover = threading.Thread(target=release.wait, args=(10,), name="text step held", daemon=True)
    leftover.start()
    try:
        with pytest.raises(pytest.fail.Exception, match="text step held"):
            start_quiet(monkeypatch, bound=0.2)
    finally:
        release.set()
        leftover.join(10)


def test_a_test_starts_with_the_guard_state_of_a_fresh_process(monkeypatch) -> None:
    """A breeding failure an earlier test left makes later calls accepted early; a hung worker
    left in the guard's state makes them not wait."""
    monkeypatch.setattr(plugins, "_breeding_failed", True)
    monkeypatch.setattr(plugins, "_hung_collection", (threading.current_thread(), {}))
    start_quiet(monkeypatch)
    assert (plugins._hung_collection, plugins._breeding_failed) == (None, False)
