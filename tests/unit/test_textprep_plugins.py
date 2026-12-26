"""Text-step plugins: discovery through the entry point, order, and the guard (#216, PE-10)."""

import gc
import inspect
import os
import subprocess
import sys
import threading
import time
import warnings
from contextlib import contextmanager
from dataclasses import dataclass
from importlib.metadata import EntryPoint
from pathlib import Path

import broken_text_plugins as broken
import pytest
from core_strategies import documents
from example_text_plugin import AmpersandStep
from hypothesis import given
from hypothesis import strategies as st

from sci2audio.core import BlockKind
from sci2audio.testing import SAMPLE_DOCUMENTS, check_text_step, make_document
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    Category,
    Stage,
    StepContext,
    StepError,
    api,
    check_registry,
    run_steps,
)
from sci2audio.textprep.api import (
    PLUGIN_GROUP,
    LoadedPlugins,
    PluginInfo,
    PluginProblem,
    load_plugin_steps,
)
from sci2audio.textprep.plugins import guarded, installed_steps

EN = StepContext("en")


def point(name: str, value: str) -> EntryPoint:
    return EntryPoint(name=name, value=value, group=PLUGIN_GROUP)


def broken_point(step_id: str, attribute: str) -> EntryPoint:
    return point(step_id, f"broken_text_plugins:{attribute}")


AMPERSAND = point("ampersand-and", "example_text_plugin:AmpersandStep")


def ids(loaded: LoadedPlugins) -> list[str]:
    return [step.id for step in loaded.steps]


def problem_for(loaded: LoadedPlugins, name: str) -> str:
    [found] = [problem for problem in loaded.problems if problem.name == name]
    return found.message


# ---- discovery ---------------------------------------------------------------------------


def test_a_class_and_a_factory_both_load() -> None:
    for value in ("example_text_plugin:AmpersandStep", "example_text_plugin:make_step"):
        loaded = load_plugin_steps([point("ampersand-and", value)])
        assert ids(loaded) == ["ampersand-and"]
        assert loaded.problems == ()
        assert loaded.plugins == (PluginInfo("ampersand-and", Category.CHARACTERS, "", "", value),)


def test_plugins_run_after_the_built_in_steps_of_their_stage_sorted_by_id() -> None:
    steps = installed_steps(
        entry_points=[
            broken_point("zeta", "ZetaStep"),
            broken_point("alpha", "AlphaStep"),
            broken_point("a-block-plugin", "BlockPlugin"),
        ]
    )
    check_registry(steps)
    order = [step.id for step in steps]
    built_in = [step.id for step in BUILT_IN_STEPS]
    last_block = max(i for i, s in enumerate(BUILT_IN_STEPS) if s.stage is Stage.BLOCK)
    last_inline = max(i for i, s in enumerate(BUILT_IN_STEPS) if s.stage is Stage.INLINE)
    assert order == [
        *built_in[: last_block + 1],
        "a-block-plugin",
        *built_in[last_block + 1 : last_inline + 1],
        "alpha",
        "zeta",
        *built_in[last_inline + 1 :],
    ]
    assert [info.step for info in steps.plugins] == ["a-block-plugin", "alpha", "zeta"]


def test_without_plugins_the_installed_steps_are_the_built_in_steps() -> None:
    steps = installed_steps(entry_points=[])
    assert tuple(steps) == BUILT_IN_STEPS
    assert steps.plugins == steps.problems == ()


def test_a_real_distribution_on_the_path_is_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    info = tmp_path / "fake_plugin-1.2.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: fake-plugin\nVersion: 1.2\n", encoding="utf-8"
    )
    (info / "entry_points.txt").write_text(
        f"[{PLUGIN_GROUP}]\nampersand-and = example_text_plugin:AmpersandStep\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    loaded = load_plugin_steps()
    assert loaded.plugins == (
        PluginInfo(
            "ampersand-and",
            Category.CHARACTERS,
            "fake-plugin",
            "1.2",
            "example_text_plugin:AmpersandStep",
        ),
    )


@pytest.mark.parametrize(
    ("entry", "says"),
    [
        (point("gone", "no_such_plugin_module:Step"), "could not be loaded: ModuleNotFoundError"),
        (broken_point("not-a-step", "NotAStep"), "did not give a TextStep"),
        (broken_point("failing", "failing_factory"), "RuntimeError: the model file is missing"),
        (broken_point("exiting", "exiting_factory"), "SystemExit"),
        (broken_point("no-version", "NoVersionStep"), "does not declare api_version"),
        (broken_point("future", "FutureStep"), "api_version must be 1, got 2"),
        (broken_point("Bad_Id", "BadIdStep"), "id must be kebab-case"),
        (broken_point("other-name", "AlphaStep"), "entry point name 'other-name' is not"),
        (broken_point("page-furniture", "FurnitureClash"), "a built-in step has the id"),
        (point("instance", "example_text_plugin:_AMPERSAND"), "not a TextStep class"),
        # plugin code that fails while it is inspected, or with a BaseException that is
        # not an Exception
        (broken_point("bad-property", "BadPropertyStep"), "RuntimeError: no language list"),
        (point("boom-import", "boom_on_import:Step"), "could not be loaded: Boom: at import"),
        (broken_point("boom-factory", "boom_factory"), "Boom: from the factory"),
        # checking a step's attributes runs plugin code too: a repr that fails
        (point("lazy-id", "broken_text_plugins:LazyIdStep"), "RuntimeError: no repr"),
    ],
)
def test_a_broken_plugin_is_a_problem_and_the_others_still_load(
    entry: EntryPoint, says: str
) -> None:
    loaded = load_plugin_steps([entry, AMPERSAND])
    assert ids(loaded) == ["ampersand-and"]
    assert says in problem_for(loaded, entry.name)


def test_two_plugins_with_one_id_are_both_left_out() -> None:
    other = point("ampersand-and", "example_text_plugin:make_step")
    loaded = load_plugin_steps([AMPERSAND, other, broken_point("alpha", "AlphaStep")])
    assert ids(loaded) == ["alpha"]
    assert [p.name for p in loaded.problems] == ["ampersand-and", "ampersand-and"]
    assert all("more than one plugin" in p.message for p in loaded.problems)


def test_an_entry_point_listed_twice_loads_once() -> None:
    loaded = load_plugin_steps([AMPERSAND, AMPERSAND])
    assert ids(loaded) == ["ampersand-and"]
    assert loaded.problems == ()


def test_a_distribution_without_metadata_loads_without_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    info = tmp_path / "bare-0.1.dist-info"  # no METADATA file
    info.mkdir()
    (info / "entry_points.txt").write_text(
        f"[{PLUGIN_GROUP}]\nampersand-and = example_text_plugin:AmpersandStep\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        loaded = load_plugin_steps()
    [plugin] = loaded.plugins
    assert (plugin.step, plugin.distribution, plugin.version) == ("ampersand-and", "", "")


def test_a_problem_names_its_distribution() -> None:
    problem = load_plugin_steps([broken_point("future", "FutureStep")]).problems[0]
    assert problem == PluginProblem("future", "", problem.message)


def test_importing_the_public_module_loads_no_plugin_and_no_test_tool() -> None:
    code = (
        "import sys, importlib.metadata as m\n"
        "m.entry_points = None\n"  # any call would fail
        "import sci2audio.textprep.api\n"
        "assert 'pytest' not in sys.modules and 'hypothesis' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


# ---- a time limit for loading (#684) ----------------------------------------------------


@pytest.fixture
def hang(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delitem(sys.modules, "hanging_on_import", raising=False)  # import it again
    broken.HANG.clear()
    yield
    broken.HANG.set()


@contextmanager
def collections_timed():
    """The seconds each garbage collection took inside the block, as a list that fills up.
    The guard runs a full collection after every call of a plugin, and on a loaded machine
    one takes seconds; it has its own limit, so a bound on the call leaves its time out. Calls
    from every thread are added, so two that overlap count twice: the sum is an upper bound."""
    collecting: list[float] = []
    collect = gc.collect

    def timed_collect(*args: int) -> int:
        began = time.monotonic()
        try:
            return collect(*args)
        finally:
            collecting.append(time.monotonic() - began)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(gc, "collect", timed_collect)
        yield collecting


def load_quickly(*entries: EntryPoint):
    with collections_timed() as collecting:
        started = time.monotonic()
        steps = installed_steps(entry_points=[*entries, AMPERSAND], load_timeout=0.2)
        elapsed = time.monotonic() - started
    # clock-bound: planted imports never end; 3 s is 15 times the 0.2 s load limit, no collections
    assert elapsed - sum(collecting) < 3
    assert "ampersand-and" in [step.id for step in steps]
    return steps


def test_a_plugin_whose_import_hangs_is_left_out_and_the_others_still_load(hang) -> None:
    steps = load_quickly(point("hanging-import", "hanging_on_import:Step"))
    [problem] = steps.problems
    assert problem.name == "hanging-import"
    assert problem.message == "took longer than 0.2 s to load; left out"


def test_a_plugin_whose_factory_hangs_is_left_out(hang) -> None:
    steps = load_quickly(broken_point("alpha", "hanging_factory"))
    assert [p.name for p in steps.problems] == ["alpha"]
    assert "took longer than 0.2 s to load" in steps.problems[0].message


def test_a_plugin_whose_attributes_hang_is_left_out(hang) -> None:
    steps = load_quickly(broken_point("hanging-property", "HangingPropertyStep"))
    assert [p.name for p in steps.problems] == ["hanging-property"]
    assert "took longer than 0.2 s to load" in steps.problems[0].message


def test_a_plugin_whose_version_check_hangs_is_left_out(hang) -> None:
    steps = load_quickly(broken_point("slow-version", "SlowVersionStep"))
    assert [p.name for p in steps.problems] == ["slow-version"]
    assert "took longer than 0.2 s to load" in steps.problems[0].message


def test_a_plugin_s_id_and_languages_are_kept_as_plain_copies() -> None:
    steps = installed_steps(
        entry_points=[broken_point("touchy-id", "TouchyIdStep"), broken_point("alpha", "AlphaStep")]
    )
    assert steps.problems == ()
    [step] = [step for step in steps if step.id == "touchy-id"]
    assert type(step.id) is str
    assert [type(language) for language in step.languages] == [str]
    assert type(steps.plugins[1].step) is str


def test_ctrl_c_while_a_plugin_loads_is_not_swallowed() -> None:
    with pytest.raises(KeyboardInterrupt):
        installed_steps(entry_points=[broken_point("alpha", "interrupting_factory")])


def test_a_language_that_is_not_a_str_is_a_readable_problem() -> None:
    loaded = load_plugin_steps([broken_point("not-str-language", "NotStrLanguageStep")])
    message = problem_for(loaded, "not-str-language")
    assert message.startswith("languages must be a non-empty tuple of primary tags")
    assert "TypeError" not in message
    assert "descriptor" not in message


def test_entry_points_of_one_hanging_module_wait_one_limit_not_one_each(hang) -> None:
    before = set(threading.enumerate())  # workers an earlier test left still finishing
    steps = installed_steps(
        entry_points=[
            point("hanging-import", "hanging_on_import:Step"),
            point("hanging-too", "hanging_on_import:Step"),
            AMPERSAND,
        ],
        load_timeout=1.0,
    )
    assert [step.id for step in steps if step.id == "ampersand-and"] == ["ampersand-and"]
    first, second = steps.problems
    assert first.message == "took longer than 1 s to load; left out"
    # the second entry point is left out at once, with no worker of its own to wait for
    assert (second.name, second.message) == (
        "hanging-too",
        "left out: 'hanging-import' of the same package 'hanging_on_import' took longer than "
        "1 s to load",
    )
    started_here = [t.name for t in set(threading.enumerate()) - before]
    assert "loading text step hanging-too" not in started_here
    assert "loading text step hanging-import" in started_here  # still held by the import


@dataclass(frozen=True)
class _Distribution:
    metadata: dict[str, str]


@dataclass(frozen=True)
class _DistributedPoint:
    """An entry point of an installed package, without installing one."""

    name: str
    value: str
    dist: _Distribution
    group: str = PLUGIN_GROUP

    def load(self):
        return EntryPoint(self.name, self.value, self.group).load()


def test_a_hanging_package_does_not_hold_up_another_distribution(hang) -> None:
    def of(package: str, name: str) -> _DistributedPoint:
        return _DistributedPoint(
            name, "hanging_on_import:Step", _Distribution({"Name": package, "Version": "1"})
        )

    steps = installed_steps(
        entry_points=[of("one", "hanging-import"), of("two", "hanging-too")], load_timeout=0.2
    )
    assert [(p.distribution, p.message) for p in steps.problems] == [
        ("one", "took longer than 0.2 s to load; left out"),
        ("two", "took longer than 0.2 s to load; left out"),
    ]


def test_the_public_loader_is_unchanged() -> None:
    assert str(inspect.signature(load_plugin_steps)) == (
        "(points: 'Iterable[EntryPoint] | None' = None, *, "
        "reserved: 'Iterable[str] | None' = None, timeout: 'float' = 60.0) -> 'LoadedPlugins'"
    )
    assert api.__all__ == [
        "ANY_LANGUAGE",
        "MAX_OPTIONS",
        "PLUGIN_GROUP",
        "TEXT_STEP_API",
        "Block",
        "BlockKind",
        "Category",
        "Document",
        "Doubt",
        "Edit",
        "EditKind",
        "Findings",
        "FurnitureRole",
        "LoadedPlugins",
        "Option",
        "Part",
        "PluginInfo",
        "PluginProblem",
        "Section",
        "Span",
        "Stage",
        "StepContext",
        "TextStep",
        "load_plugin_steps",
    ]


# ---- the guard at run time --------------------------------------------------------------


def paper():
    return make_document(
        [(BlockKind.PARAGRAPH, "Smith & Jones agree."), (BlockKind.PARAGRAPH, "A second one.")]
    )


def run_with(*attributes: str, strict: bool = False, timeout: float = 5.0):
    entries = [broken_point(getattr(broken, a).id, a) for a in attributes]
    steps = installed_steps(entry_points=entries, timeout=timeout)
    assert steps.problems == ()
    return run_steps(paper(), EN, steps, strict=strict)


@pytest.mark.parametrize("attribute", ["RaisingStep", "ExitingStep", "BoomStep", "UnequalStep"])
def test_a_plugin_that_fails_is_left_out_and_the_run_goes_on(attribute: str) -> None:
    run = run_with(attribute, "RemovingStep")
    clean = run_with("RemovingStep")
    assert [p.step for p in run.problems] == [getattr(broken, attribute).id]
    assert run.script() == clean.script()


def test_a_failing_plugin_keeps_its_own_error_in_the_problem() -> None:
    [problem] = run_with("RaisingStep").problems
    assert problem.message == "ValueError: boom"


@pytest.mark.parametrize(
    "attribute", ["RaisingStep", "ExitingStep", "MutatingStep", "BoomStep", "UnequalStep"]
)
def test_a_strict_run_raises_for_a_broken_plugin(attribute: str) -> None:
    with pytest.raises(StepError):
        run_with(attribute, strict=True)


def test_ctrl_c_in_a_plugin_is_not_swallowed() -> None:
    with pytest.raises(KeyboardInterrupt):
        run_with("InterruptedStep")


def test_a_slow_plugin_is_given_up_and_the_run_goes_on() -> None:
    broken.SlowStep.release.clear()
    try:
        with collections_timed() as collecting:
            started = time.monotonic()
            run = run_with("SlowStep", "RemovingStep", timeout=0.2)
            elapsed = time.monotonic() - started
        # The step waits 30 s and the guard gives up after 0.2 s, so a run under 10 s (less its
        # collections, whose sum is an upper bound) was given up; a run that was not also
        # finds no problem below.
        # clock-bound: 10 s is 50 times the 0.2 s step limit and a third of the 30 s hang
        assert elapsed - sum(collecting) < 10
    finally:
        broken.SlowStep.release.set()
    [problem] = run.problems
    assert problem.step == "slow"
    assert "took longer than 0.2 s" in problem.message
    assert run.script() == run_with("RemovingStep").script()


def test_a_plugin_that_changes_the_document_is_left_out_and_the_others_see_it_clean() -> None:
    broken.WatchingStep.seen.clear()
    document = paper()
    steps = installed_steps(
        entry_points=[
            broken_point("mutating", "MutatingStep"),
            broken_point("watching", "WatchingStep"),
        ]
    )
    run = run_steps(document, EN, steps)
    assert [p.step for p in run.problems] == ["mutating"]
    assert "changed the document" in run.problems[0].message
    assert document == paper()
    assert broken.WatchingStep.seen == ["Smith & Jones agree."]


def test_the_runner_lists_the_plugins_and_the_load_problems() -> None:
    steps = installed_steps(entry_points=[AMPERSAND, broken_point("future", "FutureStep")])
    run = run_steps(paper(), EN, steps)
    assert [info.step for info in run.plugins] == ["ampersand-and"]
    assert [p.step for p in run.problems] == ["future"]
    assert "not loaded" in run.problems[0].message


def test_a_plugin_edit_is_switched_off_with_its_category() -> None:
    steps = installed_steps(entry_points=[AMPERSAND])
    on = run_steps(paper(), EN, steps, switched_off=())
    off = run_steps(paper(), EN, steps, switched_off={Category.CHARACTERS})
    assert any(edit.step == "ampersand-and" for edit in on.accepted)
    assert not any(edit.step == "ampersand-and" for edit in off.accepted)


# ---- conformance (#216 criterion 4) -----------------------------------------------------


def test_the_example_plugin_passes_the_conformance_suite() -> None:
    check_text_step(AmpersandStep())


def test_the_loaded_example_plugin_passes_the_conformance_suite() -> None:
    [step] = load_plugin_steps([AMPERSAND]).steps
    check_text_step(step)


# Each guarded call ends in a full garbage collection, so on a PR the guard is checked on the
# fewest sample documents that still give every built-in step work, in English and German
# (only title.txt holds hidden runs and affiliation marks); the nightly checks it on every
# one. The steps themselves keep every sample document on every PR, unguarded
# (test_textprep_conformance.py), and so does a plugin author's plain call (#1134).
GUARD_SAMPLES = ("paper.txt", "german.txt", "title.txt")
GUARD_DOCUMENTS = (
    SAMPLE_DOCUMENTS
    if os.environ.get("HYPOTHESIS_PROFILE") == "nightly"
    else tuple(d for d in SAMPLE_DOCUMENTS if d.content.source.name in GUARD_SAMPLES)
)


@pytest.mark.parametrize("step", BUILT_IN_STEPS, ids=lambda step: step.id)
def test_the_guards_sample_set_gives_every_built_in_step_work(step) -> None:
    samples = [d for d in SAMPLE_DOCUMENTS if d.content.source.name in GUARD_SAMPLES]
    assert [d.content.source.name for d in samples] == ["paper.txt", "german.txt", "title.txt"]
    assert {d.language for d in samples} >= {"en", "de"}
    assert any(
        step.find(document, StepContext(document.language))
        for document in samples
        if step.handles(document.language)
    )


@pytest.mark.deep
@pytest.mark.parametrize("step", BUILT_IN_STEPS, ids=lambda step: step.id)
def test_a_guarded_built_in_step_keeps_the_contract(step) -> None:
    with heap_frozen():  # a full collection late in a macOS shard took over 5 s (#2443)
        check_text_step(guarded(step), GUARD_DOCUMENTS, allow_ask=False)


@contextmanager
def heap_frozen():
    """Every guarded call ends in full collections, which scan every object the process
    holds: alone this test takes 3 s, late in a CI shard over 60 s (#2067). Frozen, what the
    process held before the block is left out of them; what the block makes is not."""
    gc.freeze()
    try:
        yield
    finally:
        gc.unfreeze()


@given(st.sampled_from(BUILT_IN_STEPS), documents())
def test_the_guard_changes_no_edit(step, document) -> None:
    with heap_frozen():
        try:
            plain = step.find(document, EN)
        except Exception as error:
            with pytest.raises(type(error)):
                guarded(step).find(document, EN)
            return
        assert guarded(step).find(document, EN) == plain


# None of the 100 documents Hypothesis draws under `ci` gives its step an edit, so there the
# test above compares empty lists; these samples give every built-in step work (#2072).
@pytest.mark.parametrize("step", BUILT_IN_STEPS, ids=lambda step: step.id)
def test_the_guard_passes_on_every_edit_of_the_samples(step) -> None:
    compared = 0
    samples = [d for d in SAMPLE_DOCUMENTS if d.content.source.name in GUARD_SAMPLES]
    for document in samples:
        if not step.handles(document.language):
            continue
        context = StepContext(document.language)
        with heap_frozen():
            plain = step.find(document, context)
            assert guarded(step).find(document, context) == plain
        compared += len(plain)
    assert compared


# ---- speed (docs/baseline.md) -----------------------------------------------------------

PAPERS = sorted((Path(__file__).resolve().parents[1] / "corpus" / "papers").glob("*.pdf"))


@pytest.mark.benchmark
def test_benchmark_the_guard_on_the_largest_paper(benchmark) -> None:
    from sci2audio.extraction import extract_pdf
    from sci2audio.layout import build_document

    largest = max(PAPERS, key=lambda paper: paper.stat().st_size)
    document = build_document(extract_pdf(largest))
    step = guarded(AmpersandStep())
    benchmark.extra_info["paper"] = largest.name
    benchmark(step.find, document, EN)
