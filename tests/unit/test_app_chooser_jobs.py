"""The jobs and the AI chooser (#1652): the audio job asks a decider before the voice
starts, the script job and the finished-audiobook check only take stored answers, and the
report says what was decided and what it cost. Every decider here is a fake; nothing opens
a connection."""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterator, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from chooser_helpers import MODEL, OPTIONS, Brackets, FakeDecider, MemoryStore, marked

from sci2audio.app import (
    JobCancelledError,
    JobRunner,
    JobSettings,
    OutputExistsError,
    Phase,
    build_report,
    prepare_script,
    report_data,
    report_markdown,
    run_audio_job,
    run_script_job,
)
from sci2audio.app.audio import RECORD, AudioJob, AudioProgress, finished_audiobook
from sci2audio.app.choices import CHOICES_FILE, ChoiceFile
from sci2audio.app.chooser import Chooser, DeciderSource, Question, Reply, Spending
from sci2audio.app.cost import CHEAPER_MODEL, PRICES, PRICES_DATE, Usage
from sci2audio.app.settings import record_form
from sci2audio.cli import PHASE_TEXT
from sci2audio.core import Document, Edit, EditKind, Span
from sci2audio.testing import make_document, no_network
from sci2audio.textprep import Category, Doubt, Findings, Stage, StepContext, TextStep
from sci2audio.textprep.doubts import doubt_id

P = "paragraph"
STEPS = [Brackets()]
BOOK = (
    "# Alpha\n\nWe met again (Summer, 2019) at the lake. It was warm.\n\n"
    "# Beta\n\nThey left early (Winter, 2020) for the hills.\n"
)
ON = {"ai": True, "ai_limit": 1.0}


@pytest.fixture(autouse=True)
def _offline() -> Iterator[None]:
    with no_network() as attempts:
        yield
    assert attempts == []


def source(folder: Path) -> Path:
    path = folder / "in" / "book.md"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(BOOK, encoding="utf-8", newline="\n")
    return path


def settings(folder: Path, **more: Any) -> JobSettings:
    return JobSettings(output_folder=folder / "out", **more)


class Source:
    """A decider source that hands out one fake decider and counts how often."""

    def __init__(self, decider: FakeDecider, available: bool = True) -> None:
        self.decider, self.is_available, self.made = decider, available, []

    def source(self) -> DeciderSource:
        return DeciderSource(make=self.make, available=lambda: self.is_available)

    def make(self, model: str) -> FakeDecider:
        self.made.append(model)
        return self.decider


def run(
    folder: Path,
    decider: FakeDecider | None = None,
    *,
    voice: FakeVoice | None = None,
    events: list[AudioProgress] | None = None,
    available: bool = True,
    **more: Any,
) -> AudioJob:
    """An audio job of the book in `folder`; `more` are settings, or `cancel`."""
    kwargs = {key: more.pop(key) for key in ("cancel", "overwrite") if key in more}
    return run_audio_job(
        source(folder),
        settings(folder, **more),
        folder / "work",
        voice=(voice or FakeVoice()).source(),
        steps=STEPS,
        decider=None if decider is None else Source(decider, available).source(),
        progress=None if events is None else events.append,
        **kwargs,
    )


def script(folder: Path, **more: Any) -> Any:
    return run_script_job(
        source(folder), settings(folder, **more), folder / "work", steps=STEPS, overwrite=True
    )


def phases(events: Sequence[AudioProgress]) -> list[Phase]:
    """The phases in the order they started, each once."""
    return list(dict.fromkeys(event.phase for event in events))


def choices(folder: Path) -> Path:
    return folder / "work" / CHOICES_FILE


def record(folder: Path) -> dict[str, Any]:
    return json.loads((folder / "work" / RECORD).read_text(encoding="utf-8"))


# --- the behaviour by example -----------------------------------------------------------


def test_the_audio_job_asks_before_the_voice_and_the_script_job_replays(tmp_path: Path) -> None:
    decider, events = FakeDecider("b"), []
    calls_when_speaking = []
    voice = FakeVoice(on_speak=lambda text: calls_when_speaking.append(len(decider.calls)))
    job = run(tmp_path, decider, voice=voice, events=events, **ON)

    assert phases(events) == [
        Phase.READING,
        Phase.LAYOUT,
        Phase.TEXT_STEPS,
        Phase.CHOOSING,
        Phase.LOADING_VOICE,
        Phase.SPEAKING,
        Phase.ENCODING,
        Phase.DONE,
    ]
    choosing = [event.ai for event in events if event.phase is Phase.CHOOSING]
    assert [(ai.decided, ai.requests_done) for ai in choosing if ai] == [(0, 0), (2, 1)]
    assert all(event.ai is None for event in events if event.phase is not Phase.CHOOSING)
    json.dumps([asdict(event) for event in events])  # the stream's form of every event
    # every request ended before the voice spoke its first sentence
    assert set(calls_when_speaking) == {1}
    assert any("Summer, 2019" in text for text in voice.texts)
    assert any("Winter, 2020" in text for text in voice.texts)

    assert job.ai == choosing[-1]
    assert job.ai is not None
    assert (job.ai.model, job.ai.spots, job.ai.decided, job.ai.stopped) == (MODEL, 2, 2, "")
    assert record(tmp_path)["ai"] == asdict(job.ai)
    assert record(tmp_path)["settings"]["ai"] is True

    stored = choices(tmp_path).read_bytes()
    made = script(tmp_path, ai=True)
    assert len(decider.calls) == 1
    assert choices(tmp_path).read_bytes() == stored
    spoken = [utterance.text for utterance in made.result.utterances if not utterance.pause]
    assert spoken == voice.texts
    data = json.loads(made.files.report_json.read_text(encoding="utf-8"))
    assert [(row["original"], row["chosen"], row["by"]) for row in data["chooser"]["rows"]] == [
        ("(Summer, 2019)", "a date or period", "ai"),
        ("(Winter, 2020)", "a date or period", "ai"),
    ]
    assert data["chooser"]["stored"] == 2
    assert data["chooser"]["to_ask"] == 0
    assert data["chooser"]["spent"] > 0

    finished = finished_audiobook(
        source(tmp_path), settings(tmp_path, ai=True), tmp_path / "work", voice=voice.source(),
        steps=STEPS,
    )  # fmt: skip
    assert finished == (0, 1)
    assert len(decider.calls) == 1
    assert choices(tmp_path).read_bytes() == stored


def test_with_the_chooser_off_no_job_shows_it(tmp_path: Path) -> None:
    decider, events, voice = FakeDecider("b"), [], FakeVoice()
    job = run(tmp_path, decider, voice=voice, events=events)
    assert Phase.CHOOSING not in phases(events)
    assert all(event.ai is None for event in events)
    assert job.ai is None
    assert job.result.choosing is None
    assert decider.calls == []
    assert "ai" not in record(tmp_path)
    assert not any("2019" in text for text in voice.texts)
    made = script(tmp_path)
    assert made.report.chooser is None
    written = made.files.report_json.read_text(encoding="utf-8")
    assert "chooser" not in json.loads(written)
    assert '"decided"' not in written
    assert "AI" not in made.files.report_markdown.read_text(encoding="utf-8")
    assert "ai" not in json.loads(made.files.record.read_text(encoding="utf-8"))["settings"]
    assert not choices(tmp_path).exists()


def test_the_script_job_asks_nothing_and_writes_no_answers(tmp_path: Path) -> None:
    made = script(tmp_path, ai=True, ai_limit=1.0)
    assert not choices(tmp_path).exists()
    assert made.result.choosing is not None
    assert [row.by for row in made.result.choosing.rows] == ["no-key", "no-key"]
    data = report_data(made.report)["chooser"]
    assert (data["spots"], data["stored"], data["to_ask"]) == (2, 0, 2)
    assert data["answers"] == ""
    assert "Summer" not in made.files.script.read_text(encoding="utf-8")


def test_a_finished_audiobook_with_nothing_to_make_sends_nothing(tmp_path: Path) -> None:
    run(tmp_path, FakeDecider("b"), **ON)
    choices(tmp_path).unlink()  # so that there would be something to ask
    again, events = FakeDecider("b"), []
    with pytest.raises(OutputExistsError, match="exist already"):
        run(tmp_path, again, events=events, **ON)
    assert again.calls == []
    assert Phase.CHOOSING not in phases(events)
    assert not choices(tmp_path).exists()


def test_a_cancel_while_choosing_keeps_the_answers_and_ends_as_a_cancel(tmp_path: Path) -> None:
    cancel = threading.Event()

    def cancel_now(questions: Sequence[Question]) -> None:
        cancel.set()

    decider, voice = FakeDecider("b", cancel_now), FakeVoice()
    with pytest.raises(JobCancelledError, match="cancelled; finished parts are kept"):
        run(tmp_path, decider, voice=voice, cancel=cancel, **ON)
    assert voice.texts == []
    kept = ChoiceFile(choices(tmp_path))
    assert [kept.get(question.key) for question in decider.calls[0]] == ["b", "b"]
    # the rerun pays for nothing twice
    after = FakeDecider("b")
    job = run(tmp_path, after, **ON)
    assert after.calls == []
    assert job.ai is not None
    assert (job.ai.stored, job.ai.to_ask) == (2, 0)


@pytest.mark.parametrize("failure", ["network", "key", "error"])
def test_a_decider_that_fails_leaves_the_job_of_the_rules(tmp_path: Path, failure: str) -> None:
    rules, by_rules = FakeVoice(), tmp_path / "rules"
    plain = run(by_rules, voice=rules)
    failing = FakeDecider("b", {1: Reply({}, failure=failure, stop=True)})
    voice, with_ai = FakeVoice(), tmp_path / "ai"
    job = run(with_ai, failing, voice=voice, **ON)
    assert len(failing.calls) == 1
    assert voice.texts == rules.texts
    assert [path.name for path in job.written.mp3s] == [path.name for path in plain.written.mp3s]
    assert job.ai is not None
    assert (job.ai.stopped, job.ai.decided) == (failure, 0)
    assert record(with_ai)["ai"]["stopped"] == failure
    assert not choices(with_ai).exists()


def test_a_decider_that_raises_does_not_fail_the_job(tmp_path: Path) -> None:
    job = run(tmp_path, FakeDecider("b", {1: RuntimeError("boom")}), **ON)
    assert job.ai is not None
    assert job.ai.stopped == "error"


# --- when a request is sent -------------------------------------------------------------


def no_request(tmp_path: Path, decider: FakeDecider | None, **more: Any) -> Spending:
    """The job's summary after a run that must send nothing and show no choosing phase."""
    events: list[AudioProgress] = []
    voice = FakeVoice()
    job = run(tmp_path, decider, voice=voice, events=events, **more)
    assert Phase.CHOOSING not in phases(events)
    assert all(event.ai is None for event in events)
    assert decider is None or decider.calls == []
    assert not any("2019" in text for text in voice.texts)
    assert not choices(tmp_path).exists()
    assert job.ai is not None
    return job.ai


def test_without_a_decider_source_the_rules_decide(tmp_path: Path) -> None:
    assert no_request(tmp_path, None, **ON).stopped == "no-key"


def test_a_source_that_is_not_available_is_never_asked_for_a_decider(tmp_path: Path) -> None:
    held = Source(FakeDecider("b"), available=False)
    job = run_audio_job(
        source(tmp_path), settings(tmp_path, **ON), tmp_path / "work",
        voice=FakeVoice().source(), steps=STEPS, decider=held.source(),
    )  # fmt: skip
    assert held.made == []
    assert job.ai is not None
    assert job.ai.stopped == "no-key"


def test_a_source_that_cannot_make_its_decider_leaves_the_rules(tmp_path: Path) -> None:
    def broken(model: str) -> FakeDecider:
        raise ImportError("no client library")

    job = run_audio_job(
        source(tmp_path), settings(tmp_path, **ON), tmp_path / "work",
        voice=FakeVoice().source(), steps=STEPS,
        decider=DeciderSource(make=broken, available=lambda: True),
    )  # fmt: skip
    assert job.ai is not None
    assert job.ai.stopped == "no-key"


def test_without_a_limit_nothing_is_sent(tmp_path: Path) -> None:
    assert no_request(tmp_path, FakeDecider("b"), ai=True).stopped == "no-limit"


def test_a_limit_too_low_for_the_first_request_shows_no_choosing_phase(tmp_path: Path) -> None:
    spending = no_request(tmp_path, FakeDecider("b"), ai=True, ai_limit=0.0001)
    assert spending.stopped == "limit"


def test_stored_answers_alone_show_no_choosing_phase(tmp_path: Path) -> None:
    run(tmp_path / "first", FakeDecider("b"), **ON)
    (tmp_path / "work").mkdir()
    choices(tmp_path).write_bytes(choices(tmp_path / "first").read_bytes())
    events, voice, decider = [], FakeVoice(), FakeDecider("a")
    job = run(tmp_path, decider, voice=voice, events=events, **ON)
    assert Phase.CHOOSING not in phases(events)
    assert decider.calls == []
    assert any("Summer, 2019" in text for text in voice.texts)
    assert job.ai is not None
    assert (job.ai.stored, job.ai.to_ask, job.ai.stopped) == (2, 0, "")


def test_the_job_asks_the_model_and_keeps_to_the_limit_of_its_settings(tmp_path: Path) -> None:
    held = Source(FakeDecider("b", model=CHEAPER_MODEL))
    job = run_audio_job(
        source(tmp_path),
        settings(tmp_path, ai=True, ai_model=CHEAPER_MODEL, ai_limit=0.5),
        tmp_path / "work",
        voice=FakeVoice().source(),
        steps=STEPS,
        decider=held.source(),
    )
    assert held.made == [CHEAPER_MODEL]
    assert job.ai is not None
    assert (job.ai.model, job.ai.limit) == (CHEAPER_MODEL, 0.5)
    assert list(ChoiceFile(choices(tmp_path)).spent()) == [CHEAPER_MODEL]


def test_the_runner_hands_the_decider_source_to_the_audio_job(tmp_path: Path) -> None:
    decider = FakeDecider("b")
    job = JobRunner(steps=STEPS).run_audio(
        source(tmp_path), settings(tmp_path, **ON), tmp_path / "work",
        voice=FakeVoice().source(), decider=Source(decider).source(),
    )  # fmt: skip
    assert len(decider.calls) == 1
    assert job.ai is not None


def test_the_choosing_phase_has_words_on_the_command_line() -> None:
    assert Phase.CHOOSING == "choosing"
    assert PHASE_TEXT[Phase.CHOOSING] == "Deciding unsure spots with AI"


# --- the report -------------------------------------------------------------------------

AI = JobSettings(ai=True)
_DATED = re.compile(r"\(([A-Z]\w+), (\d{4})\)")


class Dated(TextStep):
    """A step that leaves out every "(Name, 2019)" as a citation and says it is not sure:
    with option "b" chosen the bracket is read as a date, "in 2019"."""

    id = "dated"
    languages = ("en",)
    category = Category.CITATIONS
    stage = Stage.INLINE

    def examine(self, document: Document, context: StepContext) -> Findings:
        edits: list[Edit] = []
        doubts: list[Doubt] = []
        for index, block in enumerate(document.blocks):
            for match in _DATED.finditer(block.text):
                span = Span(index, match.start(), match.end())
                kind = "citation-or-date"
                question = "Is the bracket a citation of a source or a date?"
                doubt = Doubt(
                    doubt_id(self.id, kind, span), self.id, kind, span, question, OPTIONS, "a"
                )
                doubts.append(doubt)
                if context.chosen(doubt.id) == "b":
                    said = f"in {match[2]}"
                    edits.append(Edit(span, EditKind.REPLACE, "a date", self.id, said))
                else:
                    edits.append(Edit(span, EditKind.REMOVE, reason="a citation", step=self.id))
        return Findings(edits, tuple(doubts))

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return self.examine(document, context).edits


class Years(TextStep):
    """Another step with an edit inside the same bracket: it never wins there."""

    id = "years"
    languages = ("en",)
    category = Category.NUMBERS_AND_UNITS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return [
            Edit(Span(index, match.start(2), match.end(2)), EditKind.REPLACE, "year", self.id, "y")
            for index, block in enumerate(document.blocks)
            for match in _DATED.finditer(block.text)
        ]  # fmt: skip


def three_spots() -> Document:
    return make_document(
        [
            (P, "We met again (Summer, 2019) at the lake."),
            (P, "This was shown (Winter, 2020) before."),
            (P, "Others agree (Autumn, 2021) with it."),
        ]
    )


def by_season(question: Question) -> str | None:
    """Summer is a date, Winter a citation as the rule says, Autumn gets no option."""
    return {"Summer": "b", "Winter": "a", "Autumn": "none"}[marked(question)[1:7]]


def reported(
    decider: FakeDecider | None = None,
    limit: float | None = 1.0,
    store: MemoryStore | None = None,
    steps: Sequence[TextStep] = (Dated(), Years()),
) -> tuple[dict[str, Any], str]:
    """The report's JSON data and Markdown for the three spots."""
    store = MemoryStore() if store is None else store
    result = prepare_script(three_spots(), AI, steps, chooser=Chooser(MODEL, store, decider, limit))
    report = build_report(result, record_form(AI), store=store)
    return report_data(report), report_markdown(report)


def test_the_report_has_the_choosers_figures_and_a_row_for_every_doubt() -> None:
    data, _ = reported(FakeDecider(by_season))
    chooser = data["chooser"]
    assert list(chooser) == [
        "model", "spots", "stored", "to_ask", "spent", "prices_date", "answers", "models", "rows",
    ]  # fmt: skip
    assert chooser["model"] == MODEL
    assert (chooser["spots"], chooser["stored"], chooser["to_ask"]) == (3, 3, 0)
    assert chooser["spent"] == pytest.approx(100 * 4e-6 + 30 * 20e-6, abs=1e-4)
    assert chooser["prices_date"] == PRICES_DATE
    assert chooser["answers"] != ""
    assert chooser["rows"] == [
        {
            "kind": "citation-or-date",
            "step": "dated",
            "chapter": 0,
            "block": 0,
            "start": 13,
            "end": 27,
            "page": 1,
            "original": "(Summer, 2019)",
            "rule": "a citation of a source",
            "chosen": "a date or period",
            "by": "ai",
        },
        {
            "kind": "citation-or-date",
            "step": "dated",
            "chapter": 0,
            "block": 1,
            "start": 15,
            "end": 29,
            "page": 1,
            "original": "(Winter, 2020)",
            "rule": "a citation of a source",
            "chosen": "a citation of a source",
            "by": "ai",
        },
        {
            "kind": "citation-or-date",
            "step": "dated",
            "chapter": 0,
            "block": 2,
            "start": 13,
            "end": 27,
            "page": 1,
            "original": "(Autumn, 2021)",
            "rule": "a citation of a source",
            "chosen": "a citation of a source",
            "by": "ai-none",
        },
    ]
    assert data["version"] == 1


def test_the_report_has_figures_for_every_model_with_a_price() -> None:
    data, _ = reported()
    chooser = data["chooser"]
    assert (chooser["spots"], chooser["stored"], chooser["to_ask"]) == (3, 0, 3)
    assert (chooser["spent"], chooser["answers"]) == (0.0, "")
    assert list(chooser["models"]) == list(PRICES)
    for figures in chooser["models"].values():
        assert list(figures) == ["to_ask", "requests", "estimate", "proposed_limit"]
        assert (figures["to_ask"], figures["requests"]) == (3, 1)
        assert 0 < figures["estimate"] <= figures["proposed_limit"]
    assert chooser["models"][CHEAPER_MODEL]["estimate"] < chooser["models"][MODEL]["estimate"]
    assert chooser["models"][MODEL]["proposed_limit"] == 0.1


def test_each_model_counts_only_its_own_answers_and_the_limit_proposed_adds_what_was_spent() -> (
    None
):
    store = MemoryStore()
    reported(FakeDecider(by_season), store=store)
    store.usage[MODEL] = Usage(input=100_000, output=10_000, requests=1)  # 60 cents
    data, _ = reported(store=store)
    models = data["chooser"]["models"]
    assert (models[MODEL]["to_ask"], models[MODEL]["requests"]) == (0, 0)
    assert models[MODEL]["proposed_limit"] == 0.6
    assert models[CHEAPER_MODEL]["to_ask"] == 3
    assert models[CHEAPER_MODEL]["proposed_limit"] == 0.7
    assert data["chooser"]["spent"] == 0.6


def test_only_an_edit_a_choice_made_says_who_decided() -> None:
    data, markdown = reported(FakeDecider(by_season))
    decided = [(e["step"], e["original"], e["status"]) for e in data["edits"] if "decided" in e]
    assert decided == [("dated", "(Summer, 2019)", "accepted")]
    summer = next(e for e in data["edits"] if "decided" in e)
    assert summer["decided"] == {"by": MODEL}
    assert (summer["kind"], summer["said"]) == ("replace", "in 2019")
    # the other step's edit inside the same bracket, and the spots the rule's reading stays
    assert {e["step"] for e in data["edits"] if "decided" not in e} == {"dated", "years"}
    lines = [line for line in markdown.splitlines() if "decided by AI" in line]
    assert len(lines) == 1
    assert lines[0].endswith("Step: dated; decided by AI (Claude Opus 5.5).")
    assert "(Summer, 2019)" in lines[0].replace("\\", "")


def test_the_markdown_lists_what_the_ai_decided() -> None:
    _, markdown = reported(FakeDecider(by_season))
    start = markdown.index("## Decided by AI (2)")
    section = markdown[start:].replace("\\", "")
    assert section.splitlines()[2:6] == [
        "Claude Opus 5.5 was asked about spots the rules are not sure of: 3 unsure spots, "
        "3 with a stored answer, 0 still to ask. Spent so far: about $0.00 (prices of "
        f"{PRICES_DATE}).",
        "",
        "- page 1, chapter 1: “(Summer, 2019)” is read as a date or period; the rule alone "
        "reads a citation of a source.",
        "- page 1, chapter 1: “(Winter, 2020)” is read as a citation of a source, as the "
        "rule reads it.",
    ]
    assert "## Problems" not in markdown


@pytest.mark.parametrize(
    ("decider", "limit", "sentence"),
    [
        (
            FakeDecider("b"),
            0.0001,
            "- The AI chooser stopped at its spending limit of $0.00: 3 unsure spots were not "
            "asked about and are read as the rules decide.",
        ),
        (
            FakeDecider("b"),
            None,
            "- The AI chooser was given no spending limit, so it sent no request: 3 unsure "
            "spots were not asked about and are read as the rules decide.",
        ),
        (
            None,
            1.0,
            "- The AI chooser sent no request, because this job had no API key: 3 unsure "
            "spots were not asked about and are read as the rules decide.",
        ),
        (
            FakeDecider("b", {1: Reply({}, failure="network", stop=True)}),
            1.0,
            "- The AI chooser stopped because the service could not be reached: 3 unsure "
            "spots were not asked about and are read as the rules decide.",
        ),
        (
            FakeDecider("b", {1: Reply({}, failure="key", stop=True)}),
            1.0,
            "- The AI chooser stopped because the API key was refused: 3 unsure "
            "spots were not asked about and are read as the rules decide.",
        ),
    ],
)
def test_the_report_says_why_spots_were_left_to_the_rules(
    decider: FakeDecider | None, limit: float | None, sentence: str
) -> None:
    data, markdown = reported(decider, limit)
    problems = markdown[markdown.index("## Problems") :].splitlines()
    assert problems[2:] == [sentence]
    assert data["problems"] == []
    assert data["warnings"] == []


def test_one_spot_left_is_said_in_the_singular() -> None:
    store = MemoryStore()
    reported(FakeDecider(lambda question: None if "Autumn" in marked(question) else "b"), 1, store)
    _, markdown = reported(None, 1.0, store)
    assert "1 unsure spot was not asked about and is read as the rules decide." in markdown


def test_a_report_without_a_store_or_with_the_chooser_off_has_no_chooser_block() -> None:
    store = MemoryStore()
    on = prepare_script(three_spots(), AI, [Dated()], chooser=Chooser(MODEL, store))
    assert build_report(on, record_form(AI)).chooser is None
    off = prepare_script(three_spots(), JobSettings(), [Dated()], chooser=Chooser(MODEL, store))
    plain = build_report(prepare_script(three_spots(), JobSettings(), [Dated()]), {})
    assert build_report(off, {}, store=store) == plain
    assert plain.chooser is None
    assert "chooser" not in report_data(plain)
    assert "AI" not in report_markdown(plain)
