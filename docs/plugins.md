# Writing a text-step plugin

sci2audio prepares a text for listening with *text steps*. Each step is one rule: page numbers left out, a URL read as "a link", "e.g." read as "for example". You can add your own steps from a separate Python package, called a plugin. Once the plugin is installed in the same environment as sci2audio, every job runs its steps alongside the built-in ones.

This page covers four things:

- how to write a step;
- how to make it known through the `sci2audio.text_steps` entry point;
- what happens to it when a job runs;
- how to check it with the conformance suite in `sci2audio.testing`, the same checks every built-in step passes.

The last section does the same for a voice engine.

## The one rule: propose, never rewrite

A text step never changes the text. It looks at the document and *proposes* marked edits: remove this span, replace it with these words, put a pause here, or ask about it. Each edit carries a reason a person can read. sci2audio collects the edits of all steps, settles overlaps and applies the accepted ones. This is why the report, read-along and the per-category switches keep working (D-57). A step never summarises and never rewrites silently. The conformance suite checks the parts of this rule that a program can check.

## The public names

Import everything from `sci2audio.textprep.api`. Its `__all__` is the contract:

| Name | What it is |
|---|---|
| `TextStep` | The base class. Set `id`, `languages`, `category`, `stage` and `api_version`, and implement `find(document, context) -> list[Edit]`. |
| `StepContext` | What the step may know about the job: `language` (BCP 47, such as `"en"` or `"en-GB"`), `switched_off` (the categories this run will not apply), `choices` (see "Doubts" below) and `footnote_hint` (the job's own words spoken before a note's text, with `{number}` for its mark, such as `"Note {number}."`; `None` for the language's own, "Footnote 1."; `""` for none: the note's printed mark is left out and nothing is spoken before it). `personal` holds the listener's matched abbreviation entries for this document, empty by default. A note that already starts with its hint keeps it: the run drops every inline edit that touches it, as it does in inline code. |
| `Category` | The fixed list of categories that the report and the switches name. Your step belongs to exactly one. |
| `Stage` | `BLOCK` (every edit covers a whole block), `INLINE` (edits inside a block) or `MOVE` (moves a whole block to a place in another block). |
| `ANY_LANGUAGE` | `"*"` in `languages`: the step works for every language. |
| `TEXT_STEP_API` | The number of the contract this sci2audio provides (currently `1`). |
| `Document`, `Block`, `BlockKind`, `FurnitureRole`, `Part`, `Section` | The document a step reads. It is immutable. |
| `Span`, `Edit`, `EditKind` | What a step proposes: a span inside one block, and the kind of edit with its reason. |
| `Doubt`, `Option`, `Findings`, `MAX_OPTIONS` | What a built-in step reports where its rule is not sure. A plugin does not need them yet (see "Doubts" below). |
| `PLUGIN_GROUP`, `load_plugin_steps`, `LoadedPlugins`, `PluginInfo`, `PluginProblem` | Discovery. You need these only to test your packaging. |

Everything else in sci2audio may change in any release, including the runner, the built-in steps and their order.

**Stability.** Under `TEXT_STEP_API = 1` these names keep their meaning. A change that would break a step written against them raises the number:

- a field removed or renamed;
- a new required argument;
- stricter checks in `Edit` or `Span`;
- a new abstract method.

Additions do not raise it: a field with a default, a new `Category`, a new `EditKind` that no step has to use, or a method that has a default.

**`api_version`.** Your step names the contract it targets with `api_version = 1` in its own class. The default that `TextStep` provides does not count. A sci2audio that provides another contract does not load your step and says why in the report.

## A minimal step

This step reads a free-standing "&" in a paragraph as "and":

```python
# my_plugin.py
import re

from sci2audio.textprep.api import (
    BlockKind,
    Category,
    Document,
    Edit,
    EditKind,
    Span,
    Stage,
    StepContext,
    TextStep,
)

_AMPERSAND = re.compile(r"(?<= )&(?= )")


class AmpersandStep(TextStep):
    """Reads a free-standing "&" in a paragraph as "and"."""

    id = "ampersand-and"
    languages = ("en",)
    category = Category.CHARACTERS
    stage = Stage.INLINE
    api_version = 1

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        edits = []
        for index, block in enumerate(document.blocks):
            if block.kind is not BlockKind.PARAGRAPH:
                continue
            for match in _AMPERSAND.finditer(block.text):
                edits.append(
                    Edit(
                        Span(index, match.start(), match.end()),
                        EditKind.REPLACE,
                        reason='"&" is read as "and"',
                        step=self.id,
                        replacement="and",
                    )
                )
        return edits
```

`id` is kebab-case and unique. `languages` holds primary tags (`"en"`, `"de"`) or `ANY_LANGUAGE`; a job in `"en-GB"` runs a step for `"en"`. `find` must not reach the network, keep state between calls, or depend on anything but its arguments.

Your plugin's code runs in a worker thread, not in the program's main thread: its import, its factory, every read of its attributes, `find`, the comparison of its copy of the document with the original, the reading of the edits it returns, and the formatting of any exception it raises. Every object your plugin hands over stays in that thread: the job gets back plain copies (the id and languages as `str`, the edits rebuilt from plain `int` and `str` values) or the text of a failure. So it must not call `signal.signal` or anything else that works only in the main thread. Loading has 30 seconds and `find` has 60 seconds per document, including reading its edits (see below).

After each call (loading, `find`, anything above), sci2audio frees the objects your plugin left in reference cycles, so that their finalizers (`__del__`) run in your plugin's worker thread and never in the job's thread. The worker runs the garbage collector until the cycles of that call are freed, and the job waits for it. This collection has its own limit of 5 seconds (`PLUGIN_COLLECT_TIMEOUT`), on top of the limit of the call: the 30 or 60 seconds are for your code, and a full collection of a large program takes its own time. A plugin whose call ended in time is therefore never failed for its code being slow, only for what comes after it.

If the 5 seconds pass, the call fails like any other failing call, and you see it as the plugin's problem: "its objects were not freed within 5 s after its call". What the call made, such as your step object, is dropped in your plugin's worker thread. Two causes are told apart in the rest of the message. "The collection after it did not end" means a finalizer of your plugin (or of something it holds) does not return, for example a `__del__` that waits for a lock or a thread; "did not end in time" means the collection ended, but too late to check what its finalizers made. "Their finalizers kept making new reference cycles" means each collection ran a finalizer that made another cycle, for example a `__del__` that builds a new object referring to itself. "Another thread kept the garbage collector busy" means the collection could not be made sure in time although yours did not hang. Fix the first two by keeping blocking work out of `__del__` and out of the objects in your cycles; the last is not caused by your plugin.

The collector is one for the whole program. When another thread is collecting at the same time, it can run a finalizer of your plugin's objects, since the collector frees whatever is due, wherever it runs; but while the call's cycles are being freed it is never the job's thread, because that thread sleeps from before the call starts until the cycles are freed or a limit has passed. Cycles that a finalizer makes while the worker collects are freed in the worker too: after its full collection it runs young collections, which take microseconds, until one finds nothing new, so garbage that other threads drop meanwhile does not fail your plugin. Three cases are the exception, because there the cycles are not freed in the worker but stay. While a worker of an earlier call hangs inside its collection, the collector frees nothing anywhere, and later calls are accepted although their cycles stay, so that one plugin's hanging finalizer does not fail every other plugin. The same holds once a plugin has failed because its finalizers kept making new cycles: what it left makes a new cycle in every later collection, and that never stops, so a later call is accepted without waiting out the limit: as soon as one young collection after its full one still finds new cycles (or when the limit runs out), and its cycles may stay. And a finalizer that keeps its own object alive (stores `self` somewhere) is not counted by the collection that runs it: when such a finalizer runs in one of the young collections, the cycles it makes stay. Such cycles are freed in whichever thread collects next, and that can be the job's thread, so a finalizer of them may run there.

Not covered is what outlives a call: your step object lives as long as the job's steps, and whatever your plugin keeps on it or in module globals is freed wherever sci2audio drops it, usually at the end of the program. So a `__del__` of such an object may run in the main thread; keep finalizers out of what your plugin holds on to.

## Doubts

Some readings hang on what the sentence means: "(Sommer, 2019)" is a source or a summer. A built-in step decides such a spot by its rule, as before, and reports a doubt beside its edits: the span, one question, two to four options, and the option the rule takes by itself. A doubt changes nothing by itself. Only when the user has turned the chooser on can another option be chosen, and then the step runs again and proposes the edits of that option.

Two additions to the interface carry this, and neither changes what your step has to do:

- `TextStep.examine(document, context)` returns `Findings`: the edits and the doubts. Its default returns the edits of your `find` and no doubt. sci2audio calls `examine`.
- `StepContext.choices` holds the chosen options as pairs of doubt id and option id, and `context.chosen(doubt_id)` reads one. It is empty unless the chooser is on.

In this version doubts are for the built-in steps: a job reads a plugin through its `find` only, so an `examine` of your own is not called and a plugin's doubts go nowhere. The rules for `find` are unchanged.

## Making it known: the entry point

In your package's `pyproject.toml`:

```toml
[project.entry-points."sci2audio.text_steps"]
ampersand-and = "my_plugin:AmpersandStep"
```

- **The name is the step's id.** A different name is refused, so every report line and problem leads back to this line.
- **The value is a `TextStep` subclass or a callable with no arguments that returns a `TextStep`.** sci2audio calls it with no arguments. Use a factory when the step needs to load something first.
- **One entry point gives one step.** For several steps, add several lines.

Install your package in the environment sci2audio runs in (`uv pip install -e .` or `pip install my-plugin`). The next `sci2audio script` lists it: "Text-step plugins: ampersand-and (my-plugin 0.1)". The JSON and Markdown reports list it too.

## What happens to a plugin in a job

- **Order.** Plugins run after the built-in steps of their stage, sorted by id. Block steps still run before inline steps, and move steps last. When a plugin's edit overlaps an edit that an earlier step proposed, the earlier edit wins. So a plugin adds to the reading and never overrides a built-in rule.
- **Inline code is read as printed.** An inline edit that touches inline code (a run the file marks as code outside a code block, such as Markdown's `` `x => x + 1` `` or an EPUB's `<code>`: a character of it, or a position inside it) is dropped before it is settled, from built-in steps and plugins alike, and the report does not list it. Code is read as typed, so no rule turns its arrows, operators or numbers into words; the prose around it is read as usual. Code that holds only links (URLs, DOIs, e-mail addresses, with the punctuation and brackets around them) is the exception: the links step leaves it out as it does the same links without backticks. Block edits and moves are not affected.
- **Switches.** Your step's category is switched on and off with the built-in steps of that category (`--on` and `--off` on the command line, the switches in the app). A switched-off step still runs, and its edits are listed as switched off.
- **Skipped silently.** A job may skip a category silently (#2327): the category stays on, but nothing is heard where its block-stage edits stand. If your block step's category is skipped silently, each of its edits that would be accepted is listed as skipped silently instead: it still claims its block, so no later edit there is accepted, and the script reads nothing of that block, not even your replacement or a pause. Your inline edits in that category are accepted as usual. A category is never both switched off and skipped silently.
- **Running without plugins.** `sci2audio script --no-plugins` and `sci2audio convert --no-plugins` run a job with the built-in steps only; the report says the plugins were switched off. The audiobook's record (`audio.json`) lists the plugins that made it.
- **Not loaded.** A plugin is not loaded when:
  - its import fails, its factory raises, or reading one of its attributes raises (any exception, `sys.exit` included);
  - loading it (the import, the factory, reading its attributes) takes longer than 30 seconds; while that import still runs, another entry point in the same top-level module of the same installed package is left out at once, since it could only wait for it;
  - the objects it left in reference cycles while loading are not freed within 5 seconds after that (see above);
  - its `languages` are not `str`, or its `category` or `stage` is not exactly a `Category` or `Stage`;
  - it does not give a `TextStep`;
  - it has an invalid attribute, or `api_version` is missing or different;
  - its entry point is not named after its id;
  - it takes the id of a built-in step, or two plugins share an id (both are left out).

  The report lists such plugins as problems ("plugin not loaded: …"), and the other plugins still load.
- **Failing at run time.** These count as failing:
  - `find` raises any exception, or calls `sys.exit`;
  - it returns edits that break the rules (spans outside their block, another step's id, edits that overlap each other, a block step's edit that does not cover its block, a move from a step that is not a move step, a `kind` that is not an `EditKind`, offsets that are not whole numbers or texts that are not `str`);
  - it takes longer than 60 seconds on a document;
  - the objects it left in reference cycles during a document are not freed within 5 seconds after its call (see above);
  - it changes the document it was given.

  Each plugin gets its own copy of the document and of the `StepContext`. When a plugin fails, all its edits are left out, the report says why, and the job goes on: a plugin can never stop a job or change the text other than through its edits. Ctrl+C still stops the job.
- **What is not enforced in a job.** Network access is not blocked while a job runs. The conformance suite below checks it, and the project's rules forbid it: sci2audio works offline.

## Checking your step with the conformance suite

`sci2audio.testing` holds the checks as plain functions. They work with any test runner and never import pytest themselves. With pytest:

```python
# tests/test_my_plugin.py
from my_plugin import AmpersandStep

from sci2audio.testing import check_text_step
from sci2audio.textprep.api import load_plugin_steps


def test_the_step_keeps_the_text_step_contract():
    check_text_step(AmpersandStep())


def test_the_entry_point_loads():
    loaded = load_plugin_steps()
    assert "ampersand-and" in [plugin.step for plugin in loaded.plugins]
    assert [p for p in loaded.problems if p.name == "ampersand-and"] == []
```

The first test runs your step on the sample documents (English and German; a step is run only on documents in its languages). It raises `ConformanceError` with every problem found. Pass your own documents as the second argument, built with `sci2audio.testing.make_document`. `text_step_problems` gives the same list without raising. The second test checks the packaging: it needs your package installed, and it catches a wrong entry-point name or a missing `api_version`.

Every run is done twice, once with nothing switched off and once with every category in `StepContext.switched_off` (D-595). `check_text_step` checks:

| Check | Rule |
|---|---|
| `id` is kebab-case letters and digits | Steps are named in the report and in the entry point (D-57) |
| `api_version` equals `TEXT_STEP_API` | The step targets the contract this sci2audio provides (D-57, #216) |
| `category` is a `Category`, `stage` is a `Stage` | Every step belongs to one category and one stage (D-108, D-109) |
| `languages` is a non-empty tuple of primary tags or `"*"` | The job's language picks the steps (D-112) |
| `find` returns a list of `Edit`, and does not raise | A failing step is left out of a job (D-111) |
| No network access while `find` runs, even if the step catches the refusal | sci2audio works offline |
| Every edit names the step's id | The report says which step proposed what (D-57) |
| No `ask` edits when `allow_ask=False` (the built-in steps' setting) | Built-in steps have no way to ask yet (UC-04) |
| Spans lie inside their block, and the step's own edits do not overlap | Edits never cross blocks or collide (D-61) |
| A block step's edits each cover a whole block | Whole-block decisions stay whole (D-105, D-109) |
| A move step proposes only moves, and only a move step proposes them | Moves run last and never block a rule about the text (D-558) |
| The same document gives the same edits twice | A step depends only on its arguments (D-57) |
| Run on its own output, the step changes nothing more | Idempotence; a placeholder is read back as its own notice (D-710) |

`no_network()` is a context manager you can use in your own tests. While it is active, every attempt to connect or to look up a name fails with `NetworkUsedError`, and it yields the attempts it saw.

## Checking a voice engine

The voice plugin contract (D-52, D-125) is not loaded from entry points yet: there is no public way to add a voice to a job. You can still check an engine against the contract. `check_voice_engine(make_engine)` takes a factory with no arguments:

```python
# my_voice.py
import math

import numpy as np

from sci2audio.voices import (
    API_VERSION,
    PCM_FLOAT32,
    Duration,
    EngineError,
    InvalidInputError,
    SynthesisRequest,
    SynthesizedAudio,
    VoiceInfo,
)

VOICES = (VoiceInfo("tone", "Tone", "en-US", "female"),)
RATE = 8000


def _number(value: object, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise InvalidInputError(f"not a number: {value!r}")
    if not math.isfinite(value) or not low <= value <= high:
        raise InvalidInputError(f"out of range: {value!r}")
    return float(value)


class ToneSession:
    def __init__(self) -> None:
        self.disposed = False

    def synthesize(self, request: SynthesisRequest) -> SynthesizedAudio:
        if self.disposed:
            raise EngineError("the session is disposed")
        if not request.text.strip():
            raise InvalidInputError("nothing to say")
        if request.voice.key not in {voice.id for voice in VOICES}:
            raise InvalidInputError(f"unknown voice {request.voice.key!r}")
        values = request.parameters.values
        speed = _number(values.get("speed", 1.0), 0.5, 2.0)
        _number(values.get("letter_speed", 1.0), 0.25, 1.0)  # a tone cannot slow letters
        samples = np.full(int(len(request.text) * 10 / speed), 0.25, dtype="<f4")
        return SynthesizedAudio(samples.tobytes(), PCM_FLOAT32, Duration(len(samples) / RATE), RATE)

    def dispose(self) -> None:
        self.disposed = True


class ToneEngine:
    api_version = API_VERSION

    def __init__(self) -> None:
        self.disposed = False

    def createSession(self) -> ToneSession:
        if self.disposed:
            raise EngineError("the engine is disposed")
        return ToneSession()

    def listVoices(self) -> tuple[VoiceInfo, ...]:
        if self.disposed:
            raise EngineError("the engine is disposed")
        return VOICES

    def dispose(self) -> None:
        self.disposed = True
```

```python
# tests/test_my_voice.py
from my_voice import ToneEngine

from sci2audio.testing import check_voice_engine


def test_the_engine_keeps_the_voice_contract():
    check_voice_engine(ToneEngine)
```

Pass `voices=` (a function from the listed voices to the ones to try) to check only some voices of a large engine. `check_voice_engine` checks:

| Check | Rule |
|---|---|
| No network access while the factory runs or any voice speaks | sci2audio works offline (VA-04) |
| `api_version` equals `API_VERSION`, and the engine implements `Engine` | The engine targets this contract (D-52) |
| `listVoices` gives a non-empty tuple of `VoiceInfo` with unique ids, each with an id, a name and a language | Voices are chosen by id and language (D-125) |
| `createSession` gives an `EngineSession` | The contract's shape (D-125) |
| Every voice speaks the sample: a `SynthesizedAudio` of raw float32 mono, a positive rate, a duration that matches the samples, finite samples, and not silence | The output stage can encode it (D-52) |
| Speed 2.0 gives fewer samples than speed 1.0 | The speed setting works |
| `letter_speed` 1.0 equals leaving it out, the lowest value never shortens the audio, and values outside the range are refused | Spelled letters can be slowed (#295, D-554) |
| Empty or blank text, an unknown voice, and a speed or letter speed that is out of range, not a number or not finite raise `InvalidInputError` | Bad input fails clearly, as an `EngineError` (D-125) |
| `dispose` can be called twice, and a session or engine used after `dispose` raises `EngineError` | Resources are freed exactly once (D-125) |
