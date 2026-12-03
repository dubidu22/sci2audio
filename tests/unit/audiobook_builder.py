"""Audiobooks in each situation a person can be told about (#1533, #1532): a server over
folders in `tmp_path`, and a builder that makes a document's audiobook with the writers a
job uses, so no test hand-writes a record file.

The builder runs the web's own audio job body (`ServerState.audio_work`, the one the API
starts) at once in the test's thread, with the fake voice and real ffmpeg: every file it
leaves is written by the code that writes it for a person. Only the job board is left out,
so a built audiobook reads as one a job of an earlier run of sci2audio made. A growing book
is a job stopped once N of its M chapters are playable. The situations a person brings
about afterwards (a file deleted, a record damaged, the folder moved) are done to the files
as a person would do them. `test_audiobook_builder.py` checks the builder against real
jobs run through the API.
"""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from audio_fakes import FakeVoice
from cli_helpers import Cli
from web_helpers import book_folder, make_config, program, upload, wait

from sci2audio.app import JobCancelledError, load_settings
from sci2audio.web import OutsideJob, ServerConfig, create_app
from sci2audio.web.documents import StoredDocument

TITLES = ("Alpha", "Beta", "Gamma")


def book_text(titles: tuple[str, ...] = TITLES, extra: str = "") -> str:
    """A Markdown book with one chapter per title, two sentences each; `extra` is added
    to the last chapter (another version of the same file)."""
    parts = [f"# {t}\n\nThe chapter {t} starts here. It ends with {t}." for t in titles]
    return "\n\n".join(parts) + (f" {extra}" if extra else "") + "\n"


def first_sentence(title: str) -> str:
    """A sentence the voice speaks only in the chapter `title`."""
    return f"The chapter {title} starts here."


@dataclass
class Gate:
    """Holds the fake voice inside a chapter while `held` names it: the chapters before it
    are playable and the job still runs (the gated growing fixture, #724)."""

    held: str | None = None
    reached: threading.Event = field(default_factory=threading.Event)
    opened: threading.Event = field(default_factory=threading.Event)

    def __call__(self, text: str) -> None:
        if self.held is not None and self.held in text:
            self.reached.set()
            self.opened.wait(60)

    def hold(self, title: str) -> None:
        self.held = first_sentence(title)
        self.reached.clear()
        self.opened.clear()

    def release(self) -> None:
        self.held = None
        self.opened.set()


@dataclass(frozen=True)
class Built:
    """A document's audiobook as the builder left it: the document's key in the pages
    (`cli-…` for a command-line audiobook), the file's id, its working folder and the
    folder its audio files are in."""

    key: str
    document: str
    work: Path
    folder: Path


class _Run:
    """What the job body asks of a job: somewhere to report, and whether to stop. With
    `stop_at`, it asks to stop once that many chapters are playable."""

    def __init__(self, stop_at: int | None) -> None:
        self.stop_at = stop_at
        self.cancel = threading.Event()
        self.reports: list[dict[str, Any]] = []

    def report(self, data: dict[str, Any]) -> None:
        self.reports.append(data)
        if self.stop_at is not None and len(data.get("playable") or ()) >= self.stop_at:
            self.cancel.set()


@dataclass
class Bench:
    """A server with its folders in `root` and a gated fake voice. `restart` is the next
    run of sci2audio on the same folders: its job board is empty."""

    root: Path
    outside: tuple[OutsideJob, ...] = ()
    gate: Gate = field(default_factory=Gate)
    config: ServerConfig = field(init=False)
    client: Any = field(init=False)
    app: Any = field(init=False)

    def __post_init__(self) -> None:
        self.config = make_config(self.root, outside=self.outside)
        self.restart()

    def restart(self) -> None:
        voice = FakeVoice(on_speak=self.gate)
        self.app = create_app(self.config, voice=lambda models_dir: voice.source())
        self.client = program(self.app, self.config)

    @property
    def state(self) -> Any:
        return self.app.state.sci2audio

    def open(self, text: str = "", name: str = "paper.md", *, analysed: bool = True) -> str:
        """Open a Markdown file as a person does (the API), and analyse it unless told not
        to: the report gives the pages and the API their chapters. Its id."""
        data = (text or book_text()).encode("utf-8")
        found = upload(self.client, data, name)["id"]
        if analysed:
            body = {"kind": "script", "document": found}
            job = self.client.post("/api/v1/jobs", json=body).json()["id"]
            assert wait(self.client, job)["state"] == "done"
        return str(found)

    def document(self, key: str) -> StoredDocument:
        found = self.state.store.get(key)
        assert found is not None, key
        return found

    def built(self, key: str, name: str = "") -> Built:
        """Where the document's audiobook is: its project's own folder in the output folder
        (D-749), the first one made for it, named after the file opened (`name` when its
        job ran on another file)."""
        document = self.document(key)
        folder = book_folder(self.config.output_folder, name or document.name)
        assert folder.is_dir(), "no audiobook folder was made for this document"
        return Built(key, document.id, document.folder, folder)


# ---- real jobs -----------------------------------------------------------------------------


def real_job(
    bench: Bench,
    key: str,
    *,
    hold_in: str | None = None,
    settings: dict[str, Any] | None = None,
    overwrite: bool = False,
) -> str:
    """A real audio job of the document, started through the API with `settings` as its
    own choices (none by default) and `overwrite` as the person's "replace": run to its end,
    or held at the first sentence of the chapter `hold_in`, the chapters before it playable.
    Its id."""
    if hold_in is not None:
        bench.gate.hold(hold_in)
    body = {"kind": "audio", "document": key, "settings": settings or {}, "overwrite": overwrite}
    answer = bench.client.post("/api/v1/jobs", json=body)
    assert answer.status_code == 202, answer.text
    job = str(answer.json()["id"])
    if hold_in is None:
        assert wait(bench.client, job)["state"] == "done"
    else:
        assert bench.gate.reached.wait(60), "the job never reached the chapter"
    return job


def end_job(bench: Bench, job: str, client: Any = None) -> None:
    """Let a held job go on and wait until it has ended, however it ends, so no job of a
    test runs on after it; `client` of the server that started it, if the bench has
    restarted since."""
    bench.gate.release()
    wait(client or bench.client, job)


def stop_job(bench: Bench, job: str) -> None:
    """Stop a held job as the person's Stop button does, and let it end."""
    answer = bench.client.post(f"/api/v1/jobs/{job}/cancel")
    assert answer.status_code in (200, 202), answer.text
    bench.gate.release()
    assert wait(bench.client, job)["state"] == "cancelled"


# ---- the builder -------------------------------------------------------------------------


def _run_job(bench: Bench, document: StoredDocument, stop_at: int | None) -> _Run:
    """The web's audio job body as the API starts it with the saved settings and no
    choices of its own (`app.job_settings`), run here; stopped once `stop_at` chapters play."""
    saved, _ = load_settings(bench.config.config_file)
    settings = replace(saved, chapters=None, plugins=True)
    run = _Run(stop_at)
    work = bench.state.audio_work(document, settings, False)
    try:
        work(run)
    except JobCancelledError:
        assert stop_at is not None, "the job stopped though nobody asked it to"
    else:
        assert stop_at is None, "the job finished before it was stopped"
    return run


def finished(bench: Bench, key: str) -> Built:
    """The document's audiobook, made whole."""
    _run_job(bench, bench.document(key), None)
    return bench.built(key)


def growing(bench: Bench, key: str, ready: int) -> Built:
    """The document's audiobook with `ready` of its chapters playable: its job was stopped
    there (the web's pause), so no `audio.json` is written."""
    _run_job(bench, bench.document(key), ready)
    return bench.built(key)


def made_from(bench: Bench, key: str, text: str, name: str = "paper.md") -> Built:
    """The document's working folder holding the audiobook of another file: the job of
    `text` run with this document's folder, so the app's records name that file's id
    (another version of the document, or another document)."""
    document = bench.document(key)
    other = bench.root / "other" / name
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text(text, encoding="utf-8")
    _run_job(bench, StoredDocument(document.id, document.folder, other), None)
    return bench.built(key, name)


# ---- what a person does to the files afterwards -------------------------------------------


def mp3s(book: Built) -> list[Path]:
    return sorted(book.folder.glob("*.mp3"))


def remove_one_mp3(book: Built, n: int = 1) -> None:
    """Delete the MP3 of the `n`-th chapter (from 0)."""
    mp3s(book)[n].unlink()


def remove_every_file(book: Built) -> None:
    """Delete every file in the audiobook's folder, the folder stays."""
    for path in book.folder.iterdir():
        path.unlink()


def break_record(book: Built) -> None:
    """Damage the audio job's record, `audio.json`, so it no longer parses."""
    (book.work / "audio.json").write_text("{", encoding="utf-8")


def move_folder(book: Built) -> Path:
    """Rename the audiobook's folder: none of the candidate folders holds it any more."""
    moved = book.folder.with_name(book.folder.name + " moved")
    book.folder.rename(moved)
    return moved


def save_output_folder(bench: Bench, folder: Path) -> None:
    """Change the saved output folder as a person does on the settings page."""
    saved = bench.client.get("/api/v1/settings").json()["settings"]
    answer = bench.client.put("/api/v1/settings", json={**saved, "output_folder": str(folder)})
    assert answer.status_code == 200, answer.text


# ---- the command line ----------------------------------------------------------------------


def command_line(
    root: Path, text: str = "", *, stop_in: str | None = None
) -> tuple[OutsideJob, Path, Cli]:
    """`sci2audio convert` of a Markdown book into `root/book`, whole, or stopped in the
    chapter `stop_in` as Ctrl-C stops it: the job a `sci2audio listen` of it opens. The
    job, the source and the command line it ran on."""

    def stop(line: str) -> bool:  # the voice is asked before each sentence it speaks
        if stop_in is not None and first_sentence(stop_in) in line:
            raise KeyboardInterrupt
        return False

    cli = Cli(root / "cli", voice=FakeVoice(fail_on=stop))
    source = root / "in" / "paper.md"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(text or book_text(), encoding="utf-8")
    out = root / "book"
    result = cli("convert", source, "-o", out, "-q")
    assert result.code == (0 if stop_in is None else 130), result.err
    job = OutsideJob(
        document=hashlib.sha256(source.read_bytes()).hexdigest()[:16],
        name=source.name,
        work=cli.work(source).absolute(),
        folder=out.absolute(),
        source=source.absolute(),
    )
    return job, source, cli
