"""One running sci2audio at a time (#641): the second start and the running app's answer.

The app and `sci2audio ui` keep a lock in the user data folder while they run
(`sci2audio.app.instance`: the server's port, its process and a random token). A start
that finds one asks the server it names, on 127.0.0.1 and nowhere else, whether it is the
sci2audio that wrote the lock: only that one knows the token. If it is, the start asks it
to show itself (its window comes forward, or its page opens in the browser again) and
ends. A lock whose process is gone, or whose server does not answer, is one a crash left
behind and is replaced.

The two questions are the routes below. The security middleware lets them through for the
lock's token alone (`security.py`), and that token opens nothing else: not the interface,
not the API. `sci2audio listen` and the command-line jobs take no lock and ask nothing.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import logging
import sys
import time
from collections.abc import Callable
from typing import Annotated, Protocol

from fastapi import APIRouter
from pydantic import BaseModel, Field

from sci2audio import __version__
from sci2audio.app import instance as lock
from sci2audio.app.instance import Instance, InstanceFile, new_instance, process_runs
from sci2audio.web.config import HOST, INSTANCE_PATH
from sci2audio.web.state import ServerState, state_of

APP = "sci2audio"
SHOW_PATH = f"{INSTANCE_PATH}/show"
ANSWER_WAIT = 2.0  # seconds a running app gets to answer
# A lock younger than this may be an app that is still starting (a double click twice): its
# server takes the connection but answers only once it is up. It is asked again until the
# lock is this old; an older one that does not answer is stale.
STARTING = 30.0  # seconds
ASK_AGAIN = 0.5  # seconds between two questions to an app that is still starting
GUARD_WAIT = STARTING + 15  # seconds for another start that is looking at the lock

logger = logging.getLogger(__name__)
# not in the API document: these are no routes for programs or pages (as the pages are not)
router = APIRouter(include_in_schema=False)
State = Annotated[ServerState, state_of]


class Ask(Protocol):
    def __call__(self, instance: Instance, *, show: bool) -> bool: ...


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
        if answer.status != 200 or json.loads(body).get("app") != APP:
            return False
        if show:
            _let_come_forward(instance.pid)
            connection.request("POST", SHOW_PATH, headers=headers)
            connection.getresponse().read()  # shown or not, it is running
        return True
    except (OSError, http.client.HTTPException, ValueError, AttributeError):
        return False
    finally:
        connection.close()


def _running(
    file: InstanceFile,
    show: bool,
    ask: Ask,
    runs: Callable[[int], bool],
    sleep: Callable[[float], None],
) -> bool:
    while True:
        found = file.read()
        if found is None or not runs(found.pid):
            return False
        if ask(found, show=show):
            return True
        age = file.age()
        if age is None or age >= STARTING:
            return False
        sleep(ASK_AGAIN)


def take(
    port: int,
    *,
    show: bool = True,
    file: InstanceFile | None = None,
    ask: Ask = ask,
    runs: Callable[[int], bool] = process_runs,
    sleep: Callable[[float], None] = time.sleep,
) -> Instance | None:
    """Take the lock for this process, whose server will listen on `port`. None when a
    running sci2audio holds it: that one was asked to show itself (`show`), and this start
    has nothing to do. Else the lock now names this process (a stale one was replaced) and
    the `Instance` returned holds the token the server answers to; `release` it when the
    server has stopped. A lock that cannot be written never stops the start."""
    file = file or InstanceFile(lock.default_instance_file())
    with file.guard(wait=GUARD_WAIT):  # not held after the wait: go on all the same
        if _running(file, show, ask, runs, sleep):
            return None
        mine = new_instance(port)
        try:
            file.write(mine)
        except OSError as error:
            logger.warning("the app's lock could not be written: %s", error.strerror or error)
        return mine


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
    if state.show is None:
        return ShownOut(shown=False)
    try:
        state.show()
    except Exception:  # the second start must still learn that this one runs
        logger.exception("sci2audio could not show itself")
        return ShownOut(shown=False)
    return ShownOut(shown=True)
