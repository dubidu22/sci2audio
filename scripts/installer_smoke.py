"""Smoke tests of an installed sci2audio (#13, #215, D-797): run by the installers workflow on
macOS, Windows and Linux after installing the installer as a person does.

    python scripts/installer_smoke.py cli PROGRAM VERSION --models FOLDER --work FOLDER [--offline]
    python scripts/installer_smoke.py window APP REPORT [--log FILE]
    python scripts/installer_smoke.py browser APP REPORT
    python scripts/installer_smoke.py launch BUNDLE [--log FILE] [--timeout SECONDS]
    python scripts/installer_smoke.py finder BUNDLE REPORT [--log FILE]
    python scripts/installer_smoke.py unregistered

`cli` checks the command line of the installed copy: its version, a listening script of a
corpus PDF and, with the voice files in FOLDER, a short English and a short German audiobook
(this is where a data file missing from the bundle shows). Then it makes one more audiobook
with the AI chooser on, a key that is no key and a spending limit of 0, which lets no request
through: the program must say that it stopped at that limit, not that the client library is
missing (#1677). With --offline it first checks that nothing outside the computer can be
reached (the workflow runs it in a network namespace without a network).

`window` starts the app with `--selftest`: the window opens on 127.0.0.1, the interface
loads, and the app writes what it saw to REPORT and quits (macOS, Windows). The report names
the items of the window's View menu, which must be the app's six, in order and in the page's
language (#2438); on Windows it also holds WebView2's reputation-check setting as the app read
it back (#644).

`browser` starts the app where it has no window (Linux): a stand-in browser (this script,
named in BROWSER) gets the start page, follows its start link, opens the library, finds
Quit, presses it and writes REPORT; the app must then stop by itself.

Both then start the app twice (#641). `window`, before the self test: the app is started
as a person starts it, then once more; the second start must end with 0 after the first
logged that its window was brought forward. The first is then ended without a goodbye, so
the self test that follows also shows that the lock it left behind is replaced. `browser`,
after the Quit check: the second start must end with 0 and the running app must open its
page again; that second page presses Quit, and the app must then stop by itself.

Both also hand the app a file at its start (#640), as "Open with sci2audio" does: `window`
starts it with the corpus PDF and the self test must report that file's document page;
`browser` starts the AppImage with `--open` and the PDF, as its desktop entry does, and the
start link must lead to that page. `window` also starts the app twice with the file: the
running app must log that it showed the handed file's page. On Windows `window` first reads
the "Open with" entries the installer wrote for this person; `unregistered`, run after the
uninstaller, checks that they are gone.

`launch` starts the macOS bundle as Finder does, through Launch Services (`open -a`, no
program path, no arguments), waits for the app's start line "running in a window" in its
app.log (#716: 1.4.0's bundle started the command line, which quit at once), quits it with
the quit Apple Event as the Dock does, and checks that app.log then ends with "stopped"
(#717: such a quit ended the process before the app could say so).

`finder` hands the macOS bundle the corpus PDF as the Finder's "Open with" does (#1728):
through Launch Services, `open -a BUNDLE FILE`, which sends the app an "open documents"
Apple Event and puts nothing on its command line. First at its start, with the self test's
report as its only argument (`--args`): the window must report the file's document page.
Then while it runs: started by `open -a BUNDLE`, it is handed the file the same way and
must log that its window showed the file's page and came forward, with no second app
started. Then beside `sci2audio ui` (the bundle's command line, which holds the lock but is
no app Launch Services knows of): `open -a BUNDLE FILE` starts the app, which must open no
window and hand the file to `sci2audio ui`, which opens its page in the browser (#1746; the
browser here is this script, recording the page). Last it asks Launch Services which apps
"Open with" offers for a PDF, EPUB, Markdown and text file: sci2audio for each, and the
default for none.

Only the standard library: it runs on the runner's Python, outside the installed program.
"""

from __future__ import annotations

import argparse
import html
import http.cookiejar
import json
import os
import plistlib
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from pathlib import Path, PureWindowsPath
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "tests" / "corpus" / "papers" / "joss2021-waskom-seaborn.pdf"
TEXTS = {
    "en": "# A short test\n\nThis is the installed sci2audio. It reads two sentences aloud.\n",
    "de": "# Ein kurzer Test\n\nDas ist das installierte sci2audio. Es liest zwei Sätze vor.\n",
}
# A text with one spot the rules are unsure of (a citation or a date), for the AI chooser.
AI_TEXT = "# A short test\n\nThe effect was first seen in the field (Summer, 2019).\n"
KEY_VARIABLE = "ANTHROPIC_API_KEY"
NO_KEY = "no-key-the-installer-smoke-test-sends-nothing"
AI_NO_LIBRARY = "the ai extra is not installed"  # sci2audio.cli, when the library is not found
AI_AT_LIMIT = "stopped at its spending limit of $0.00"  # sci2audio.app.report: found, and ready
LOCAL = re.compile(r"^http://127\.0\.0\.1:\d+$")
START_LINE = "running in a window"  # sci2audio.web.window.run_window
STOP_LINE = "INFO stopped"  # its last line, as "<time> INFO stopped"
MAC_LOG = Path.home() / "Library" / "Logs" / "sci2audio" / "app.log"
ALREADY_LINE = "sci2audio is already running: it was asked to show itself"  # the second start
FORWARD_LINE = "another start asked: the window was brought forward"  # AppWindow.bring_forward
NOT_FORWARD_LINE = "the window could not be brought forward"
HANDED_LINE = "sci2audio is already running: it was handed the files"  # a second start, #640
OPENED_LINE = "another start handed over a file: the window shows its page"  # AppWindow.go_to
APPLE_EVENT_LINE = "an Apple Event handed over a file: the window shows its page"  # #1728
NOT_OPENED = re.compile(r"a file could not be opened \(([a-z-]+)\)")  # window.tell_problems
DOCUMENT_PAGE = re.compile(r"^/documents/[0-9a-f]{16}$")
OPENED_TYPES = (".pdf", ".epub", ".md", ".txt")
VIEW_MENU = {  # by the page's language: sci2audio.web.view_menu.ITEMS, as the interface names them
    "en": (
        "Figures pane",
        "Footnote strip",
        "Side panel",
        "Focus listening",
        "Reset layout",
        "Settings…",
    ),
    "de": (
        "Abbildungsbereich",
        "Fußnotenstreifen",
        "Seitenleiste",
        "Fokus-Hören",
        "Layout zurücksetzen",
        "Einstellungen …",
    ),
}


def app_log(platform: str = sys.platform) -> Path:
    """The app's start-up log (`sci2audio.web.config.app_log_file`, platformdirs)."""
    if platform == "darwin":
        return MAC_LOG
    if platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", "")) / "sci2audio" / "Logs" / "app.log"
    state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state) / "sci2audio" / "log" / "app.log"


class Failed(Exception):
    pass


def check(condition: object, message: str) -> None:
    if not condition:
        raise Failed(message)


def say(text: str) -> None:
    print(f"installer_smoke: {text}", flush=True)


def call(
    program: Path, *args: str | Path, timeout: float = 900, env: dict[str, str] | None = None
) -> str:
    command = [str(program), *(str(a) for a in args)]
    say("$ " + " ".join(command))
    done = subprocess.run(
        command, capture_output=True, text=True, timeout=timeout, check=False, env=env
    )
    output = done.stdout + done.stderr
    print(output, flush=True)
    check(done.returncode == 0, f"{command[1:]} ended with {done.returncode}")
    return output


# ---- the files ----------------------------------------------------------------------------


def is_m4b(path: Path) -> bool:
    """An MPEG-4 file (ftyp box first) of more than 10 kB: a few seconds of AAC at least."""
    with path.open("rb") as file:
        head = file.read(12)
    return path.stat().st_size > 10_000 and head[4:8] == b"ftyp"


def is_mp3(path: Path) -> bool:
    with path.open("rb") as file:
        head = file.read(3)
    frame = len(head) >= 2 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0
    return path.stat().st_size > 10_000 and (head == b"ID3" or frame)


def no_network() -> bool:
    """True when nothing outside this computer answers (no route, no name lookup)."""
    for host, port in (("1.1.1.1", 443), ("pypi.org", 443), ("huggingface.co", 443)):
        try:
            with socket.create_connection((host, port), timeout=5):
                return False
        except OSError:
            continue
    return True


# ---- cli ----------------------------------------------------------------------------------


def smoke_cli(program: Path, version: str, models: Path, work: Path, offline: bool) -> None:
    if offline:
        check(no_network(), "--offline, but the network can be reached")
        say("offline: no address outside this computer can be reached")
    work.mkdir(parents=True, exist_ok=True)
    shown = call(program, "--version").strip()
    check(shown == f"sci2audio {version}", f"version {shown!r}, expected {version}")

    out = work / "script"
    call(program, "script", PDF, "-o", out, "--work-folder", work / "w-script", "--ignore-settings")
    for suffix in ("script.txt", "report.json", "report.md"):
        made = out / f"{PDF.stem}.{suffix}"
        check(made.is_file() and made.stat().st_size > 0, f"{made.name} was not written")

    for language, text in TEXTS.items():
        source = work / f"{language}.md"
        source.write_text(text, encoding="utf-8")
        out = work / f"audio-{language}"
        call(
            program, "convert", source, "-o", out, "--work-folder", work / f"w-{language}",
            "--ignore-settings", "--models-folder", models, "--language", language, "-q",
        )  # fmt: skip
        m4b = out / f"{language}.m4b"
        check(m4b.is_file() and is_m4b(m4b), f"{m4b.name} is missing or holds no audio")
        mp3s = sorted(out.glob("*.mp3"))
        check(mp3s and all(is_mp3(p) for p in mp3s), f"no MP3 of the {language} text")
        say(f"{language}: {m4b.name} {m4b.stat().st_size} bytes, {len(mp3s)} MP3")
    smoke_ai(program, models, work)
    say(f"the command line works{' offline' if offline else ''}: sci2audio {version}")


def smoke_ai(program: Path, models: Path, work: Path) -> None:
    """The installed program finds the AI chooser's client library (#1677). `script --ai`
    cannot show it, since it prints the same with and without the library; `convert --ai`
    warns before any work when the library is missing. The limit of 0 lets no request
    through, so nothing is sent and the key is never used: it is a placeholder, set for
    this one run only, and replaces any key the runner's environment holds."""
    source = work / "ai.md"
    source.write_text(AI_TEXT, encoding="utf-8")
    output = call(
        program, "convert", source, "-o", work / "audio-ai", "--work-folder", work / "w-ai",
        "--ignore-settings", "--models-folder", models, "--language", "en", "-q",
        "--ai", "--ai-limit", "0",
        env={**os.environ, KEY_VARIABLE: NO_KEY},
    )  # fmt: skip
    check(
        AI_NO_LIBRARY not in output,
        "the installed program does not find the AI chooser's client library",
    )
    check(
        AI_AT_LIMIT in output,
        "the AI chooser did not stop at its spending limit of 0: was it on, with an unsure spot?",
    )
    say("the AI chooser finds its client library and sends nothing at a limit of 0")


# ---- window -------------------------------------------------------------------------------


def window_problems(
    report: dict[str, Any], platform: str = sys.platform, *, opened: bool = False
) -> list[str]:
    """What is wrong with the app's self-test report: empty when the window showed the
    library (`opened`: the handed file's document page, #640), served from 127.0.0.1, its View
    menu on macOS and Windows has the app's items (the window opens without them too, and only
    app.log says so, #2438), and on Windows WebView2's own settings read back with its
    reputation checks off (#644: an elevated app ignores the environment switch)."""
    problems = []
    if platform == "win32":
        engine = report.get("engine") or {}
        found = engine.get("reputation_checks")
        if found is not False:
            problems.append(f"WebView2's reputation checks read back {found!r}, not off")
    page = report.get("page") or {}
    if report.get("launched_as") != "window":
        problems.append(f"launched as {report.get('launched_as')!r}, not in a window")
    origin = str(report.get("origin", ""))
    if not LOCAL.match(origin):
        problems.append(f"the server is at {origin!r}, not on 127.0.0.1")
    if page.get("host") != origin.removeprefix("http://"):
        problems.append(f"the window shows {page.get('host')!r}, not the app's server")
    if opened and not DOCUMENT_PAGE.match(str(page.get("path"))):
        problems.append(f"the window shows {page.get('path')!r}, not the opened file's page")
    elif not opened and page.get("path") != "/":
        problems.append(f"the window shows {page.get('path')!r}, not the library")
    if "sci2audio" not in str(page.get("title", "")):
        problems.append(f"the page title is {page.get('title')!r}")
    language = page.get("lang")
    if language not in VIEW_MENU:
        problems.append(f"the page language is {language!r}")
    elif platform in ("darwin", "win32"):
        menu, wanted = report.get("menu"), list(VIEW_MENU[language])
        if menu != wanted:
            problems.append(f"the View menu reads back {menu}, not {wanted}")
    if page.get("rail") is not True:
        problems.append("the rail is not drawn")
    if "token" in json.dumps(report).lower():
        problems.append("the report names the start-up token")
    return problems


def smoke_window(app: Path, report: Path, timeout: float = 300, files: Sequence[Path] = ()) -> None:
    report.unlink(missing_ok=True)
    handed = ["--", *(str(file) for file in files)] if files else []
    command = [str(app), "--selftest", str(report), *handed]
    say("$ " + " ".join(command))
    done = subprocess.run(command, timeout=timeout, check=False)
    check(report.is_file(), f"the app wrote no report (exit code {done.returncode})")
    found = json.loads(report.read_text(encoding="utf-8"))
    print(json.dumps(found, indent=2), flush=True)
    problems = window_problems(found, opened=bool(files))
    check(not problems, "; ".join(problems))
    check(done.returncode == 0, f"the app ended with {done.returncode}")
    shown = "the handed file's page" if files else "the interface"
    say(f"the window opened {shown} on 127.0.0.1")


# ---- "Open with" on Windows (#640) ----------------------------------------------------------


def registered_problems(folder: Path | None, read: Any = None) -> list[str]:
    """What is wrong with the "Open with" entries for this person (HKCU): with the install
    `folder`, each of the four types must list sci2audio and none may have it as its
    default; with None (after the uninstaller) none of them may be left. `read(key, name)`
    answers a value, or None when there is none (tests pass a fake)."""
    read = read or read_registry
    classes = "Software\\Classes\\"
    application = classes + "Applications\\sci2audio-app.exe"
    program = None if folder is None else PureWindowsPath(folder) / "sci2audio-app.exe"
    command = None if program is None else f'"{program}" -- "%1"'
    wanted: dict[tuple[str, str], str | None] = {
        (application, "FriendlyAppName"): None if folder is None else "sci2audio",
        (application + "\\shell\\open\\command", ""): command,
        (classes + "sci2audio.document\\shell\\open\\command", ""): command,
    }
    for suffix in OPENED_TYPES:
        wanted[(application + "\\SupportedTypes", suffix)] = None if folder is None else ""
        wanted[(classes + suffix + "\\OpenWithProgids", "sci2audio.document")] = (
            None if folder is None else ""
        )
    problems = []
    for (key, name), value in wanted.items():
        found = read(key, name)
        if found != value and (found is None or value is None or found.lower() != value.lower()):
            # Windows paths are the same in any case
            problems.append(f"HKCU\\{key} {name or '(default)'} is {found!r}, not {value!r}")
    for suffix in OPENED_TYPES:
        default = read(classes + suffix, "")
        if default == "sci2audio.document":
            problems.append(f"sci2audio is the default for {suffix}")
    return problems


def read_registry(key: str, name: str) -> str | None:
    import winreg  # Windows only

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as opened:
            value, _ = winreg.QueryValueEx(opened, name)
    except OSError:
        return None
    return str(value)


def smoke_registered(folder: Path | None) -> None:
    problems = registered_problems(folder)
    check(not problems, "; ".join(problems))
    if folder is None:
        say("the uninstaller took the Open with entries away")
    else:
        say("sci2audio is under Open with for PDF, EPUB, Markdown and text, and no default")


# ---- the app started twice (#641) -----------------------------------------------------------


def wait_for(found: Any, timeout: float, poll: float) -> bool:
    deadline = time.monotonic() + timeout
    while not found():
        if time.monotonic() > deadline:
            return False
        time.sleep(poll)
    return True


def end(process: subprocess.Popen[Any]) -> None:
    """End a started app without a goodbye, as a crash or a kill does."""
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(30)


def twice_problems(lines: str, code: int | None, *, opened: bool = False) -> list[str]:
    """What is wrong after the app was started a second time: empty when the second start
    ended with 0 having found the first, which brought its window forward (`opened`: having
    handed it a file, whose page it showed, #640)."""
    problems = []
    if code is None:
        problems.append("the second start did not end: it started a second app")
    elif code != 0:
        problems.append(f"the second start ended with {code}, not 0")
    if lines.count(START_LINE) != 1:
        problems.append(f"{lines.count(START_LINE)} apps started a window, not 1")
    if (HANDED_LINE if opened else ALREADY_LINE) not in lines:
        problems.append("the second start did not log that sci2audio runs already")
    if opened and OPENED_LINE not in lines:
        problems.append("the running app did not log that it showed the handed file's page")
    if NOT_FORWARD_LINE in lines:
        problems.append("the running app could not bring its window forward")
    elif FORWARD_LINE not in lines:
        problems.append("the running app did not log that its window came forward")
    return problems


def smoke_twice_window(
    app: Path, log: Path, timeout: float = 120, poll: float = 0.5, files: Sequence[Path] = ()
) -> None:
    offset = log_size(log)
    second = [str(app), *(["--", *(str(file) for file in files)] if files else [])]
    say(f"$ {app}  (and once more while it runs: {' '.join(second)})")
    first = subprocess.Popen([str(app)])
    code: int | None = None
    try:
        started = wait_for(lambda: START_LINE in new_lines(log, offset), timeout, poll)
        check(started, f"no start line in {log} within {timeout:.0f} s: {new_lines(log, offset)}")
        check(first.poll() is None, f"the app ended with {first.returncode} right after starting")
        try:
            code = subprocess.run(second, timeout=timeout, check=False).returncode
        except subprocess.TimeoutExpired:
            code = None  # run() has ended it
        # the window comes forward once it can take calls, which may be after the second
        # start ended (#1749)
        wait_for(lambda: FORWARD_LINE in new_lines(log, offset), timeout, poll)
        still = first.poll() is None
    finally:
        end(first)
    written = new_lines(log, offset)
    problems = twice_problems(written, code, opened=bool(files))
    check(not problems, "; ".join(problems) + f"; new lines: {written.strip() or 'none'}")
    check(still, f"the first app ended with {first.returncode} when the second started")
    if files:
        say("a second start handed its file to the running app, which showed its page")
    else:
        say("a second start found the running app, which brought its window forward, and ended")


def opened(counter: Path) -> int:
    return len(counter.read_text(encoding="utf-8").splitlines()) if counter.is_file() else 0


def smoke_twice_browser(app: Path, report: Path, timeout: float = 120, poll: float = 0.5) -> None:
    report.unlink(missing_ok=True)
    counter = report.with_suffix(".opened")
    counter.unlink(missing_ok=True)
    again = f'"{sys.executable}" "{Path(__file__).resolve()}" again "{report}" %s'
    env = {**os.environ, "BROWSER": again}
    say(f"$ BROWSER=<stand-in> {app}  (and once more while it runs)")
    first = subprocess.Popen([str(app)], env=env)
    try:
        check(wait_for(lambda: opened(counter) >= 1, timeout, poll), "the app opened no page")
        try:
            code: int | None = subprocess.run(
                [str(app)], env=env, timeout=timeout, check=False
            ).returncode
        except subprocess.TimeoutExpired:
            code = None
        check(code is not None, "the second start did not end: it started a second app")
        check(code == 0, f"the second start ended with {code}, not 0")
        check(
            wait_for(lambda: opened(counter) >= 2, 30, poll),
            "the running app did not open its page again for the second start",
        )
        # the second page presses Quit: the one app that runs must then stop by itself
        try:
            first.wait(timeout)
        except subprocess.TimeoutExpired as error:
            seen = report.read_text(encoding="utf-8") if report.is_file() else "nothing"
            raise Failed(f"the app did not stop after Quit; the second page saw: {seen}") from error
    finally:
        end(first)
    check(opened(counter) == 2, f"{opened(counter)} pages were opened, not 2: a second app ran")
    check(report.is_file(), "the second page never pressed Quit")
    found = json.loads(report.read_text(encoding="utf-8"))
    print(json.dumps(found, indent=2), flush=True)
    check("error" not in found, f"the second page failed: {found.get('error')}")
    check(found.get("quit") == 202, f"Quit answered {found.get('quit')}")
    check(first.returncode == 0, f"the app ended with {first.returncode} after Quit")
    say("a second start found the running app, which opened its page again, and ended")


def again(report: Path, url: str) -> None:
    """Named in BROWSER for the second-start check: counts the pages the app opens (never
    their address, which leads to the token) and has the second one press Quit."""
    counter = report.with_suffix(".opened")
    with counter.open("a", encoding="utf-8") as file:
        file.write("opened\n")
    if opened(counter) >= 2:
        stand_in(report, url)


# ---- launch -------------------------------------------------------------------------------


def log_size(log: Path) -> int:
    return log.stat().st_size if log.is_file() else 0


def new_lines(log: Path, offset: int) -> str:
    """What the log got after its first `offset` bytes, with "\\n" line ends."""
    if not log.is_file():
        return ""
    with log.open("rb") as file:
        file.seek(offset)
        return file.read().decode("utf-8", errors="replace").replace("\r\n", "\n")


def running(bundle: Path) -> bool:
    pattern = f"{bundle}/Contents/MacOS/"
    found = subprocess.run(
        ["/usr/bin/pgrep", "-f", pattern], stdout=subprocess.DEVNULL, check=False
    )
    return found.returncode == 0


def kill(bundle: Path) -> None:
    subprocess.run(["/usr/bin/pkill", "-f", f"{bundle}/Contents/MacOS/"], check=False)


def quit_app(bundle: Path, identifier: str, timeout: float, poll: float) -> str | None:
    """Quits the app as the Dock does; a problem when the quit Apple Event gets no answer
    within `timeout`, or when the app is still running `timeout` after it. Nothing is sent
    to an app that is not running: the Apple Event would start it."""
    if not running(bundle):
        return None
    quit_it = f'tell application id "{identifier}" to quit'
    try:
        subprocess.run(["/usr/bin/osascript", "-e", quit_it], timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        # an app that never answers the event is a failed quit, said as one, not a
        # traceback; it is ended so the steps after this one start clean
        kill(bundle)
        return f"the quit Apple Event got no answer within {timeout:.0f} s"
    deadline = time.monotonic() + timeout
    while running(bundle):
        if time.monotonic() > deadline:
            kill(bundle)
            return f"the app was still running {timeout:.0f} s after it was asked to quit"
        time.sleep(poll)
    return None


def ends_stopped(lines: str) -> bool:
    """True when the last line written is the app's "stopped" (#717)."""
    written = lines.rstrip("\n").splitlines()
    return bool(written) and written[-1].endswith(" " + STOP_LINE)


def smoke_launch(bundle: Path, log: Path, timeout: float = 30, poll: float = 0.5) -> None:
    info = plistlib.loads((bundle / "Contents" / "Info.plist").read_bytes())
    offset = log_size(log)  # the window self test writes the same line: only new ones count
    say(f"$ open -a {bundle}")
    try:
        opened = subprocess.run(["/usr/bin/open", "-a", str(bundle)], timeout=60, check=False)
    except subprocess.TimeoutExpired as error:
        raise Failed("open -a did not return within 60 s") from error
    deadline = time.monotonic() + timeout
    while START_LINE not in new_lines(log, offset) and time.monotonic() < deadline:
        time.sleep(poll)
    written = new_lines(log, offset)
    problem = quit_app(bundle, info["CFBundleIdentifier"], timeout, poll)
    check(opened.returncode == 0, f"open -a ended with {opened.returncode}")
    check(
        START_LINE in written,
        f"no start line ({START_LINE!r}) in {log} within {timeout:.0f} s of open -a;"
        f" new lines: {written.strip() or 'none'}",
    )
    check(problem is None, str(problem))
    written = new_lines(log, offset)
    check(
        ends_stopped(written),
        f"{log} does not end with the line 'stopped' after the quit Apple Event;"
        f" new lines: {written.strip() or 'none'}",
    )
    say("Launch Services started the app in a window; the quit Apple Event stopped it")


# ---- the Finder hands the app a file (macOS, #1728) -----------------------------------------


# JavaScript for Automation: the apps Launch Services offers under "Open with" for each file
# named, and its default app, as JSON
OPEN_WITH = """
ObjC.import("AppKit");
function run(argv) {
  const workspace = $.NSWorkspace.sharedWorkspace;
  const found = {};
  for (const path of argv) {
    const url = $.NSURL.fileURLWithPath(path);
    const offered = workspace.URLsForApplicationsToOpenURL(url);
    const apps = [];
    for (let i = 0; i < offered.count; i++) apps.push(offered.objectAtIndex(i).path.js);
    const standard = workspace.URLForApplicationToOpenURL(url);
    found[path] = {apps: apps, default: standard.isNil() ? null : standard.path.js};
  }
  return JSON.stringify(found);
}
"""


def smoke_finder(bundle: Path, report: Path, timeout: float = 300) -> None:
    """The app started by Launch Services with the corpus PDF as an Apple Event: its self
    test must find the file's page in the window."""
    report.unlink(missing_ok=True)
    command = ["/usr/bin/open", "-W", "-a", str(bundle), str(PDF)]
    command += ["--args", "--selftest", str(report)]
    say("$ " + " ".join(command))
    try:
        done = subprocess.run(command, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as error:
        kill(bundle)  # so the steps after this one start clean
        raise Failed(f"the app did not quit within {timeout:.0f} s of open -a") from error
    check(report.is_file(), f"the app wrote no report (open -a ended with {done.returncode})")
    found = json.loads(report.read_text(encoding="utf-8"))
    print(json.dumps(found, indent=2), flush=True)
    problems = window_problems(found, opened=True)
    check(not problems, "; ".join(problems))
    say("Launch Services handed the starting app the PDF: its window showed the file's page")


def finder_problems(lines: str) -> list[str]:
    """What is wrong after Launch Services handed the running app a file: empty when one
    app started a window and an Apple Event made it show the file's page and come forward."""
    problems = []
    if lines.count(START_LINE) != 1:
        problems.append(f"{lines.count(START_LINE)} apps started a window, not 1")
    if APPLE_EVENT_LINE not in lines:
        problems.append("the running app did not log that an Apple Event handed it the file")
    if NOT_FORWARD_LINE in lines:
        problems.append("the running app could not bring its window forward")
    elif FORWARD_LINE not in lines:
        problems.append("the running app did not log that its window came forward")
    return problems


def smoke_finder_running(bundle: Path, log: Path, timeout: float = 60, poll: float = 0.5) -> None:
    info = plistlib.loads((bundle / "Contents" / "Info.plist").read_bytes())
    offset = log_size(log)
    say(f"$ open -a {bundle}  (and once it runs: open -a {bundle} {PDF})")
    try:
        subprocess.run(["/usr/bin/open", "-a", str(bundle)], timeout=60, check=False)
        started = wait_for(lambda: START_LINE in new_lines(log, offset), timeout, poll)
        if started:
            handed = ["/usr/bin/open", "-a", str(bundle), str(PDF)]
            subprocess.run(handed, timeout=60, check=False)
            wait_for(lambda: FORWARD_LINE in new_lines(log, offset), timeout, poll)
    except subprocess.TimeoutExpired as error:
        kill(bundle)
        raise Failed("open -a did not return within 60 s") from error
    written = new_lines(log, offset)
    problem = quit_app(bundle, info["CFBundleIdentifier"], timeout, poll)
    check(started, f"no start line in {log} within {timeout:.0f} s: {written.strip() or 'none'}")
    problems = finder_problems(written)
    check(not problems, "; ".join(problems) + f"; new lines: {written.strip() or 'none'}")
    check(problem is None, str(problem))
    check(ends_stopped(new_lines(log, offset)), f"{log} does not end with the line 'stopped'")
    say("Launch Services handed the running app the PDF: its window showed the file's page")


def recorded_page(record: Path) -> str | None:
    """The page the start page the browser was last given leads on to ("/" for the
    library); None while there is none to read."""
    try:
        link = start_link(record.read_text(encoding="utf-8"))
    except (OSError, Failed):
        return None
    found = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("next")
    return found[0] if found else "/"


def beside_ui_problems(lines: str, page: str | None, *, running: bool) -> list[str]:
    """What is wrong after Launch Services started the app for a file while `sci2audio ui`
    held the lock (#1746): empty when the app opened no window, logged that it handed the
    file over and ended, and `sci2audio ui` opened the file's page (`page`)."""
    problems = []
    if START_LINE in lines:
        problems.append("the app started a window of its own beside sci2audio ui")
    not_opened = NOT_OPENED.search(lines)
    if not_opened:
        problems.append(f"the app said the file could not be opened ({not_opened.group(1)})")
    elif HANDED_LINE not in lines:
        problems.append("the app did not log that it handed the file to sci2audio ui")
    if page is None or not DOCUMENT_PAGE.match(page):
        problems.append("sci2audio ui did not open the file's page")
    if running:
        problems.append("the app was still running")
    return problems


def smoke_finder_beside_ui(bundle: Path, log: Path, timeout: float = 60, poll: float = 0.5) -> None:
    cli = bundle / "Contents" / "MacOS" / "sci2audio"
    app = f"{bundle}/Contents/MacOS/sci2audio-app"
    offset = log_size(log)

    def app_runs() -> bool:
        found = subprocess.run(
            ["/usr/bin/pgrep", "-f", app], stdout=subprocess.DEVNULL, check=False
        )
        return found.returncode == 0

    with tempfile.TemporaryDirectory() as folder:
        record = Path(folder) / "page"
        browser = f'"{sys.executable}" "{Path(__file__).resolve()}" record "{record}" %s'
        say(f"$ BROWSER=<recorder> {cli} ui  (and once it runs: open -a {bundle} {PDF})")
        ui = subprocess.Popen(
            [str(cli), "ui"],
            env={**os.environ, "BROWSER": browser},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            started = wait_for(record.is_file, timeout, poll)
            check(started, f"sci2audio ui opened no page within {timeout:.0f} s")
            handed = ["/usr/bin/open", "-a", str(bundle), str(PDF)]
            subprocess.run(handed, timeout=60, check=False)

            def done() -> bool:
                page = recorded_page(record)
                given_up = NOT_OPENED.search(new_lines(log, offset))
                return bool(given_up) or (page is not None and page != "/")

            wait_for(done, timeout, poll)
            page = recorded_page(record)
            ended = wait_for(lambda: not app_runs(), timeout, poll)
        except subprocess.TimeoutExpired as error:
            raise Failed("open -a did not return within 60 s") from error
        finally:
            end(ui)  # the steps after this one must find no lock
    if not ended:
        kill(bundle)
    written = new_lines(log, offset)
    problems = beside_ui_problems(written, page, running=not ended)
    check(not problems, "; ".join(problems) + f"; new lines: {written.strip() or 'none'}")
    say("beside sci2audio ui, the app handed it the PDF the Finder gave the app")


def open_with_problems(found: dict[str, Any], bundle: Path) -> list[str]:
    """What is wrong with "Open with" as Launch Services answered it per file type
    (`found`: the apps it offers and the default app, by the file's suffix): sci2audio must
    be offered for each of the four types and be the default for none."""
    ours = bundle.resolve()
    problems = []
    for suffix in OPENED_TYPES:
        entry = found.get(suffix) or {}
        if ours not in [Path(app).resolve() for app in entry.get("apps", [])]:
            problems.append(f"Open with does not offer sci2audio for {suffix} files")
        standard = entry.get("default")
        if standard and Path(standard).resolve() == ours:
            problems.append(f"sci2audio became the default app for {suffix} files")
    return problems


def smoke_open_with(bundle: Path, timeout: float = 60, poll: float = 2) -> None:
    """Ask Launch Services for "Open with" until it offers the app (it registers the bundle
    on its first start, a moment after it)."""
    with tempfile.TemporaryDirectory() as folder:
        files = [Path(folder) / f"opened{suffix}" for suffix in OPENED_TYPES]
        for file in files:
            file.write_text("A short text.\n", encoding="utf-8")
        command = ["/usr/bin/osascript", "-l", "JavaScript", "-e", OPEN_WITH]
        command += [str(file) for file in files]
        say("$ osascript -l JavaScript (NSWorkspace: the apps offered to open each file)")
        deadline = time.monotonic() + timeout
        while True:
            answer = subprocess.run(command, capture_output=True, text=True, check=False)
            found = {Path(path).suffix: entry for path, entry in json.loads(answer.stdout).items()}
            problems = open_with_problems(found, bundle)
            if not problems or time.monotonic() > deadline:
                break
            time.sleep(poll)
    print(json.dumps(found, indent=2), flush=True)
    check(not problems, "; ".join(problems))
    say("Open with offers sci2audio for PDF, EPUB, Markdown and text files, as no default")


# ---- browser ------------------------------------------------------------------------------


START_PAGE_LINK = re.compile(r'<meta http-equiv="refresh" content="0;url=([^"]*)">')


def start_link(page: str) -> str:
    """The start link inside the app's start page (sci2audio.web.startpage, #117): the app
    opens the browser at that file, never at the link, which `ps` would show to everyone."""
    found = START_PAGE_LINK.search(
        Path(urllib.request.url2pathname(urllib.parse.urlparse(page).path)).read_text("utf-8")
    )
    check(found, "the start page holds no start link")
    return html.unescape(found.group(1))  # type: ignore[union-attr]


def visit(start: str, report: Path) -> None:
    """The stand-in browser: open the start page, the library and Quit, as a person would."""
    found: dict[str, Any] = {}
    try:
        if start.startswith("file:"):
            found["start_page"] = True
            start = start_link(start)
        found["start"] = start.split("?")[0]  # never the token
        origin = re.match(r"^(http://127\.0\.0\.1:\d+)/", start)
        check(origin, "the start link is not on 127.0.0.1")
        origin_text = origin.group(1)  # type: ignore[union-attr]
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        with opener.open(start, timeout=30) as answer:  # 303 to the library, with the cookie
            library = answer.read().decode("utf-8")
            found["library"] = answer.url.removeprefix(origin_text)
        found["quit_in_rail"] = 'id="quit"' in library
        with opener.open(f"{origin_text}/quit", timeout=30) as answer:
            found["quit_page"] = answer.status
        ask = urllib.request.Request(  # noqa: S310 - http://127.0.0.1 only, checked above
            f"{origin_text}/quit", method="POST", data=b"", headers={"Origin": origin_text}
        )
        with opener.open(ask, timeout=30) as answer:
            found["quit"] = answer.status
    except (OSError, ValueError, Failed, urllib.error.URLError) as error:
        found["error"] = f"{type(error).__name__}: {error}"
    report.write_text(json.dumps(found, indent=2), encoding="utf-8")


def smoke_browser(
    app: Path, report: Path, timeout: float = 300, files: Sequence[Path] = ()
) -> None:
    report.unlink(missing_ok=True)
    stand_in = f'"{sys.executable}" "{Path(__file__).resolve()}" stand-in "{report}" %s'
    env = {**os.environ, "BROWSER": stand_in}
    # with files as the AppImage's desktop entry starts it: "Open with" (#640)
    command = [str(app), *(["--open", *(str(file) for file in files)] if files else [])]
    say("$ BROWSER=<stand-in> " + " ".join(command))
    started = time.monotonic()
    try:
        done = subprocess.run(command, env=env, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as error:  # run() has killed the app
        seen = report.read_text(encoding="utf-8") if report.is_file() else "nothing"
        raise Failed(
            f"the app was still running {timeout:.0f} s after it started;"
            f" the stand-in browser saw: {seen}"
        ) from error
    check(report.is_file(), f"the stand-in browser was never opened (exit code {done.returncode})")
    found = json.loads(report.read_text(encoding="utf-8"))
    print(json.dumps(found, indent=2), flush=True)
    check("error" not in found, f"the stand-in browser failed: {found.get('error')}")
    if files:
        check(
            DOCUMENT_PAGE.match(str(found.get("library"))),
            f"the start link led to {found.get('library')!r}, not the opened file's page",
        )
    else:
        check(found.get("library") == "/", f"the start link led to {found.get('library')!r}")
    check(found.get("quit_in_rail"), "the rail has no Quit item")
    check(found.get("quit") == 202, f"Quit answered {found.get('quit')}")
    check(done.returncode == 0, f"the app ended with {done.returncode} after Quit")
    say(f"the browser path works; Quit stopped the app after {time.monotonic() - started:.0f} s")


def stand_in(report: Path, url: str) -> None:
    """Named in BROWSER: returns at once (the server waits for its browser to start) and
    visits the link from a process of its own."""
    subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "visit", str(report), url],
        start_new_session=True,
    )


def record(path: Path, url: str) -> None:
    """Named in BROWSER for the Playwright step: writes the start link down for the tests
    and returns at once."""
    path.write_text(url, encoding="utf-8")


# ---- the program --------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    cli = sub.add_parser("cli")
    cli.add_argument("program", type=Path)
    cli.add_argument("version")
    cli.add_argument("--models", type=Path, required=True)
    cli.add_argument("--work", type=Path, required=True)
    cli.add_argument("--offline", action="store_true")
    for name in ("window", "browser"):
        part = sub.add_parser(name)
        part.add_argument("app", type=Path)
        part.add_argument("report", type=Path)
        part.add_argument("--log", type=Path, default=app_log())
    launch = sub.add_parser("launch")
    launch.add_argument("bundle", type=Path)
    launch.add_argument("--log", type=Path, default=MAC_LOG)
    launch.add_argument("--timeout", type=float, default=30)
    finder = sub.add_parser("finder")
    finder.add_argument("bundle", type=Path)
    finder.add_argument("report", type=Path)
    finder.add_argument("--log", type=Path, default=MAC_LOG)
    sub.add_parser("unregistered")
    helper = sub.add_parser("stand-in")
    helper.add_argument("report", type=Path)
    helper.add_argument("url")
    helper = sub.add_parser("again")
    helper.add_argument("report", type=Path)
    helper.add_argument("url")
    helper = sub.add_parser("record")
    helper.add_argument("report", type=Path)
    helper.add_argument("url")
    helper = sub.add_parser("visit")
    helper.add_argument("report", type=Path)
    helper.add_argument("url")
    args = parser.parse_args(argv)
    try:
        if args.action == "cli":
            smoke_cli(args.program, args.version, args.models, args.work, args.offline)
        elif args.action == "window":
            if sys.platform == "win32":
                smoke_registered(args.app.parent)
            smoke_twice_window(args.app, args.log)
            smoke_twice_window(args.app, args.log, files=[PDF])
            smoke_window(args.app, args.report)  # after an app that was ended: its lock is stale
            smoke_window(args.app, args.report.with_name("open-" + args.report.name), files=[PDF])
        elif args.action == "browser":
            smoke_browser(args.app, args.report)
            smoke_browser(args.app, args.report.with_name("open-" + args.report.name), files=[PDF])
            smoke_twice_browser(args.app, args.report.with_name("twice-" + args.report.name))
        elif args.action == "unregistered":
            smoke_registered(None)
        elif args.action == "again":
            again(args.report, args.url)
        elif args.action == "launch":
            smoke_launch(args.bundle, args.log, args.timeout)
        elif args.action == "finder":
            smoke_finder(args.bundle, args.report)
            smoke_finder_running(args.bundle, args.log)
            smoke_finder_beside_ui(args.bundle, args.log)
            smoke_open_with(args.bundle)
        elif args.action == "stand-in":
            stand_in(args.report, args.url)
        elif args.action == "record":
            record(args.report, args.url)
        else:
            visit(args.url, args.report)
    except Failed as failure:
        say(f"FAILED: {failure}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
