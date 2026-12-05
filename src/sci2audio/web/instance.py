"""One running sci2audio at a time (#641): the second start and the running app's answer.

The app and `sci2audio ui` keep a lock in the user data folder while they run
(`sci2audio.app.instance`: the server's port, its process and a random token). A start
that finds one asks the server it names, on 127.0.0.1 and nowhere else, whether it is the
sci2audio that wrote the lock: only that one knows the token. If it is, the start asks it
to show itself (its window comes forward, or its page opens in the browser again) and
ends. A lock whose process is gone, or whose server does not answer, is one a crash left
behind and is replaced.

A start that was handed files (opened with sci2audio from the file manager, #640) asks the
running app to open them instead of to show itself: it sends their full paths, and the
running app copies each in as a file opened in the interface is, then shows the last one's
document page. What it could not open it answers, and the start the person made says so.
A first start opens its files itself (`open_files`).

The questions are the routes below. The security middleware lets them through for the
lock's token alone (`security.py`), and that token opens nothing else: not the interface,
not the API. `sci2audio listen` and the command-line jobs take no lock and ask nothing.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import logging
import os
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Protocol

from fastapi import APIRouter
from pydantic import BaseModel, Field

from sci2audio import __version__
from sci2audio.app import instance as lock
from sci2audio.app.instance import Instance, InstanceFile, new_instance, process_runs
from sci2audio.web.config import HOST, INSTANCE_PATH
from sci2audio.web.documents import StoreError
from sci2audio.web.state import ServerState, state_of

APP = "sci2audio"
SHOW_PATH = f"{INSTANCE_PATH}/show"
OPEN_PATH = f"{INSTANCE_PATH}/open"
ANSWER_WAIT = 2.0  # seconds a running app gets to answer
# seconds a running app gets to copy the handed files in (each up to the upload limit) and
# answer; it answered who it is already, so it is only busy, never gone
HAND_WAIT = 300.0
MOST_FILES = 100  # handed over at once: more than a file manager passes for one opening
NOT_ANSWERED = "not-answered"
# A lock younger than this may be an app that is still starting (a double click twice): its
# server takes the connection but answers only once it is up. It is asked again until the
# lock is this old; an older one that does not answer is stale.
STARTING = 30.0  # seconds
ASK_AGAIN = 0.5  # seconds between two questions to an app that is still starting
GUARD_WAIT = STARTING + 15  # seconds for another start that is looking at the lock

logger = logging.getLogger(__name__)
# a child of the app's logger, so the app's start-up log (`window.open_log`) has these lines
notes = logging.getLogger("sci2audio.app.second-start")
# not in the API document: these are no routes for programs or pages (as the pages are not)
router = APIRouter(include_in_schema=False)
State = Annotated[ServerState, state_of]


class Ask(Protocol):
    def __call__(self, instance: Instance, *, show: bool) -> bool: ...


@dataclass(frozen=True)
class Problem:
    """A handed file that could not be opened: its error kind as the API names it (the
    interface's `error.<kind>` words say it) and the store's message, which names the file.
    Said to the person, never written to a log (only the kind is)."""

    kind: str
    message: str


Hand = Callable[[Instance, Sequence[Path]], list[Problem]]
Tell = Callable[[list[Problem]], None]


@dataclass(frozen=True)
class Opened:
    """What became of the handed files: the ids of those opened, in order, and the others'
    problems."""

    documents: list[str]
    problems: list[Problem]

    @property
    def page(self) -> str | None:
        """The page to show: the last opened file's document page; None when none opened."""
        return f"/documents/{self.documents[-1]}" if self.documents else None


def open_files(state: ServerState, paths: Sequence[Path]) -> Opened:
    """Copy each file into the library as a file opened in the interface is
    (`DocumentStore.store`, with its type and size checks). A path must be a full one: a
    server does not know where the start was made."""
    documents: list[str] = []
    problems: list[Problem] = []
    for path in paths:
        if not path.is_absolute():
            problems.append(Problem("bad-request", f"{path}: not a full path"))
            continue
        current = state.board.current
        in_use = None if current is None else current.document
        try:
            with path.open("rb") as data:
                stored = state.store.store(path.name, data, in_use=in_use)
        except StoreError as error:
            problems.append(Problem(error.kind, str(error)))
        except OSError as error:
            reason = error.strerror or type(error).__name__
            problems.append(Problem(StoreError.kind, f"could not read {path.name}: {reason}"))
        else:
            documents.append(stored.id)
    return Opened(documents, problems)


def full_paths(files: Sequence[Path]) -> list[Path]:
    """The files as full paths from where this start was made (not resolved: a link stays
    the name the person chose)."""
    return [Path(os.path.abspath(path)) for path in files]


# ---- the second start ----------------------------------------------------------------------


def _let_come_forward(pid: int) -> None:
    """Windows lets a program bring its window to the front only if the program in front
    allows it: this start is the one the person just made, so it may pass that on."""
    if sys.platform != "win32":
        return
    with contextlib.suppress(Exception):
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(pid)  # type: ignore[attr-defined]


def ask(instance: Instance, *, show: bool) -> bool:
    """Is the sci2audio that wrote the lock running at its port? True when it answered as
    itself; with `show` it was then asked to show itself. Always 127.0.0.1, never through a
    proxy (`http.client` reads none from the environment); no answer within `ANSWER_WAIT`,
    another program's answer or a refusal is False."""
    headers = {"Authorization": f"Bearer {instance.token}"}
    connection = http.client.HTTPConnection(HOST, instance.port, timeout=ANSWER_WAIT)
    try:
        connection.request("GET", INSTANCE_PATH, headers=headers)
        answer = connection.getresponse()
        body = answer.read()
        if answer.status != 200:
            return _no_answer(f"it answered {answer.status}")
        if json.loads(body).get("app") != APP:
            return _no_answer("another program answered")
        if show:
            _let_come_forward(instance.pid)
            connection.request("POST", SHOW_PATH, headers=headers)
            connection.getresponse().read()  # shown or not, it is running
        return True
    except (OSError, http.client.HTTPException, ValueError, AttributeError) as error:
        return _no_answer(f"{type(error).__name__}: {error}")
    finally:
        connection.close()


def _no_answer(reason: str) -> bool:
    """Why the question went unanswered, for the app's start-up log (the app's logger takes
    its children's lines; elsewhere nobody shows them): never the token, never a file."""
    notes.info("the app the lock names did not answer: %s", reason)
    return False


def hand_over(instance: Instance, files: Sequence[Path]) -> list[Problem]:
    """Ask the running sci2audio, which answered as the lock's writer, to open `files`
    (#640): their full paths go to 127.0.0.1 with the lock's token, never through a proxy.
    The problems it answered; one of its own when it did not answer."""
    headers = {"Authorization": f"Bearer {instance.token}", "Content-Type": "application/json"}
    body = json.dumps({"paths": [str(path) for path in full_paths(files)]}).encode()
    connection = http.client.HTTPConnection(HOST, instance.port, timeout=HAND_WAIT)
    try:
        _let_come_forward(instance.pid)
        connection.request("POST", OPEN_PATH, body=body, headers=headers)
        answer = connection.getresponse()
        found = json.loads(answer.read())
        if answer.status != 200:
            raise ValueError(answer.status)
        return [Problem(str(p["error"]), str(p["message"])) for p in found["problems"]]
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        names = ", ".join(path.name for path in files)
        return [Problem(NOT_ANSWERED, f"the running sci2audio did not take {names}")]
    finally:
        connection.close()


def _running(
    file: InstanceFile,
    show: bool,
    ask: Ask,
    runs: Callable[[int], bool],
    sleep: Callable[[float], None],
) -> Instance | None:
    while True:
        found = file.read()
        if found is None or not runs(found.pid):
            return None
        if ask(found, show=show):
            return found
        age = file.age()
        if age is None or age >= STARTING:
            return None
        sleep(ASK_AGAIN)


def _nobody(problems: list[Problem]) -> None:
    return None


def take(
    port: int,
    *,
    show: bool = True,
    files: Sequence[Path] = (),
    tell: Tell = _nobody,
    file: InstanceFile | None = None,
    ask: Ask = ask,
    hand: Hand = hand_over,
    runs: Callable[[int], bool] = process_runs,
    sleep: Callable[[float], None] = time.sleep,
    later: Callable[[], Sequence[Path]] = tuple,
) -> Instance | None:
    """Take the lock for this process, whose server will listen on `port`. None when a
    running sci2audio holds it: that one was asked to show itself (`show`), or handed
    `files` to open (#640; `tell` is given what it could not open), and this start has
    nothing to do. Else the lock now names this process (a stale one was replaced) and
    the `Instance` returned holds the token the server answers to; `release` it when the
    server has stopped. A lock that cannot be written never stops the start.

    A start without `files` asks `later` for them once it found the lock held: on macOS
    the Finder hands the app its files as Apple Events, which only come after (#1746)."""
    file = file or InstanceFile(lock.default_instance_file())
    with file.guard(wait=GUARD_WAIT):  # not held after the wait: go on all the same
        found = _running(file, show and not files, ask, runs, sleep)
        if found is None:
            mine = new_instance(port)
            try:
                file.write(mine)
            except OSError as error:
                logger.warning("the app's lock could not be written: %s", error.strerror or error)
            return mine
    files = files or later()
    if files:  # outside the guard: copying them in may take the running app a while
        problems = hand(found, files)
        if problems:
            tell(problems)
    return None


def release(instance: Instance, file: InstanceFile | None = None) -> None:
    """Take this process's lock away again (never another's)."""
    (file or InstanceFile(lock.default_instance_file())).remove(instance)


# ---- the running app's answers -------------------------------------------------------------


class InstanceOut(BaseModel):
    app: str = Field(description="always `sci2audio`")
    version: str = Field(description="the running sci2audio's version")


class ShownOut(BaseModel):
    shown: bool = Field(description="false: it has nothing to show yet, or could not")


@router.get(INSTANCE_PATH)
def identity() -> InstanceOut:
    """Says that this is the sci2audio that wrote the lock in the user data folder. Only a
    second start of sci2audio asks, with the lock's token (#641)."""
    return InstanceOut(app=APP, version=__version__)


@router.post(SHOW_PATH)
def show(state: State) -> ShownOut:
    """Brings the app's window forward, or opens its page in the browser again, for a
    second start, which then ends (#641)."""
    return ShownOut(shown=_shown(state, None))


def _shown(state: State, page: str | None) -> bool:
    """Show `page`, or show this run as it is when there is none (or no way to show one)."""
    try:
        if page is not None and state.open_page is not None:
            state.open_page(page)
        elif state.show is not None:
            state.show()
        else:
            return False
    except Exception:  # the second start must still learn that this one runs
        logger.exception("sci2audio could not show itself")
        return False
    return True


class OpenIn(BaseModel):
    paths: list[str] = Field(
        max_length=MOST_FILES, description="the files' full paths on this computer"
    )


class ProblemOut(BaseModel):
    error: str = Field(description="the error kind, as the API names it")
    message: str = Field(description="what went wrong, naming the file")


class OpenedOut(BaseModel):
    opened: list[str] = Field(description="the opened documents' ids, in order")
    problems: list[ProblemOut] = Field(description="the files that could not be opened")


@router.post(OPEN_PATH)
def open_handed(state: State, body: OpenIn) -> OpenedOut:
    """Opens the files a second start was handed (#640), as files opened in the interface
    are, and shows the last one's document page (the window goes there, or the browser
    opens it); with none opened it shows itself as for `show`. Only a second start of
    sci2audio asks, with the lock's token."""
    opened = open_files(state, [Path(path) for path in body.paths])
    for problem in opened.problems:  # the kind only: never a file name in a log
        logger.warning("a handed file could not be opened (%s)", problem.kind)
    _shown(state, opened.page)
    problems = [ProblemOut(error=p.kind, message=p.message) for p in opened.problems]
    return OpenedOut(opened=opened.documents, problems=problems)
