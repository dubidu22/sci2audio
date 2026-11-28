"""Starting the server (D-192, D-193, D-207): 127.0.0.1 only, a port the system picks, the
start link, `sci2audio ui`, stopping, and a restart after the server was killed."""

from __future__ import annotations

import asyncio
import http.cookiejar
import json
import logging
import os
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from pdf_maker import Text, make_pdf
from web_helpers import make_config

from sci2audio import cli
from sci2audio.web import bind, create_app, launch, startpage
from sci2audio.web.jobs import JobKind
from sci2audio.web.startpage import StartPage

SERVER = """
import sys
from pathlib import Path
from sci2audio.web import ServerConfig, bind, serve
root = Path(sys.argv[1])
sock = bind()
config = ServerConfig(
    token=sys.argv[2], port=sock.getsockname()[1], work_root=root / "work",
    models_dir=root / "models", config_file=root / "settings.json", output_folder=root / "out",
)
serve(sock, config, open_browser=False)
"""
# the same, with the browser launch replaced by a line, so the start page gets written
PAGED_SERVER = SERVER.replace(
    "root = Path(sys.argv[1])\n",
    "root = Path(sys.argv[1])\n"
    "import webbrowser\n"
    "from sci2audio.web import startpage\n"
    'startpage.default_folder = lambda: root / "run"\n'
    'webbrowser.open = lambda address: print("opened", address, flush=True)\n',
).replace("open_browser=False", "open_browser=True")
TOKEN = "t" * 43


def page_file(address: str) -> Path:
    """The path of a `file:` address (`Path.from_uri` is Python 3.13's)."""
    return Path(urllib.request.url2pathname(urllib.parse.urlparse(address).path))


def test_bind_listens_on_127_0_0_1_at_a_port_the_system_picks() -> None:
    first, second = bind(), bind()
    try:
        assert first.getsockname()[0] == "127.0.0.1"
        assert first.family == socket.AF_INET
        assert first.getsockname()[1] > 0
        assert first.getsockname()[1] != second.getsockname()[1]
    finally:
        first.close()
        second.close()


def test_serve_prints_the_link_opens_the_browser_and_cancels_on_the_way_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    said: list[str] = []
    ran: list[Any] = []
    before_start: list[tuple[int, int]] = []

    async def startup(self: Any, sockets: Any = None) -> None:
        before_start.append((len(said), len(opened)))
        self.started = True

    def run(self: Any, sockets: Any) -> None:
        ran.append(self)
        asyncio.run(self.startup(sockets))

    pages: list[str] = []

    def open_page(address: str) -> None:  # what the start page holds while it is there
        opened.append(address)
        pages.append(page_file(address).read_text(encoding="utf-8"))

    monkeypatch.setattr(launch.webbrowser, "open", open_page)
    monkeypatch.setattr(launch.uvicorn.Server, "startup", startup)
    monkeypatch.setattr(launch.uvicorn.Server, "run", run)
    monkeypatch.setattr(startpage, "default_folder", lambda: tmp_path / "run")
    sock = bind()
    try:
        from web_helpers import make_config

        config = make_config(tmp_path, port=sock.getsockname()[1], token=TOKEN)
        launch.serve(sock, config, say=said.append)
    finally:
        sock.close()
    assert before_start == [(0, 0)]  # nothing is said or opened before uvicorn started (#161)
    # the browser is opened at the start page, so no command line holds the token (#117)
    (address,) = opened
    assert address.startswith("file:")
    assert TOKEN not in address
    assert page_file(address).parent == tmp_path / "run"
    assert f'content="0;url={config.start_url}"' in pages[0]
    assert not page_file(address).exists()  # gone once the server stopped
    assert config.start_url == f"http://127.0.0.1:{config.port}/start?token={TOKEN}"
    assert said[0] == f"sci2audio is running at {config.start_url}"
    server_config = ran[0].config
    assert server_config.access_log is False  # it would print the token
    assert server_config.server_header is False
    assert server_config.timeout_graceful_shutdown == launch.SHUTDOWN_WAIT


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes; Windows keeps it in the profile")
def test_the_start_page_is_for_its_owner_alone(tmp_path: Path) -> None:
    folder = tmp_path / "run"
    folder.mkdir(mode=0o755)  # an older folder made with more is narrowed
    page = StartPage(folder)
    address = page.write("http://127.0.0.1:8000/start?token=" + TOKEN)
    path = page_file(address)
    assert path.stat().st_mode & 0o777 == 0o600
    assert folder.stat().st_mode & 0o777 == 0o700
    page.remove()
    assert not path.exists()
    page.remove()  # nothing to remove: no error


def test_the_start_page_is_in_the_persons_own_folder() -> None:
    # platformdirs' runtime folder: under /run/user or the home folder, in the profile on
    # Windows, never a folder every user writes to
    folder = startpage.default_folder()
    assert folder.name == "sci2audio"
    if sys.platform == "win32":
        assert Path.home() in folder.parents


def test_a_start_link_with_quotes_is_escaped_in_the_page(tmp_path: Path) -> None:
    page = StartPage(tmp_path)
    text = page_file(page.write('http://127.0.0.1:1/start?token="><x')).read_text("utf-8")
    assert '"><x' not in text
    assert "&quot;&gt;&lt;x" in text


def test_a_new_start_page_takes_away_those_stopped_servers_left_behind(tmp_path: Path) -> None:
    """A server ended by a signal it could not take (Windows closing the console, a kill)
    leaves its page behind; the next start takes away pages older than any browser needs
    to open one, and only sci2audio's own start pages (#1251)."""
    folder = tmp_path / "run"
    folder.mkdir()
    old = time.time() - startpage.STALE_AFTER - 60
    left = folder / "start-0123456789abcdef.html"
    left.write_text("a stopped server's page", encoding="utf-8")
    fresh = folder / "start-fedcba9876543210.html"  # another server's, its browser opening
    fresh.write_text("a running server's page", encoding="utf-8")
    others = [folder / "start-notes.html", folder / "start-0123456789abcdef.txt"]
    for other in others:
        other.write_text("not a start page", encoding="utf-8")
    for path in [left, *others]:
        os.utime(path, (old, old))
    # named as a page but no regular file: a folder, and a link to a file elsewhere
    named = folder / "start-aaaaaaaaaaaaaaaa.html"
    named.mkdir()
    os.utime(named, (old, old))
    elsewhere = tmp_path / "elsewhere.html"
    elsewhere.write_text("the person's own file", encoding="utf-8")
    os.utime(elsewhere, (old, old))
    linked = folder / "start-bbbbbbbbbbbbbbbb.html"
    links = True
    try:
        linked.symlink_to(elsewhere)
    except OSError:  # Windows without the right to make links
        links = False
    if links and os.utime in os.supports_follow_symlinks:
        os.utime(linked, (old, old), follow_symlinks=False)
    address = StartPage(folder).write("http://127.0.0.1:8000/start?token=" + TOKEN)
    assert not left.exists()
    assert fresh.exists()
    assert all(other.exists() for other in others)
    assert named.is_dir()
    assert elsewhere.read_text(encoding="utf-8") == "the person's own file"
    if links:
        assert linked.is_symlink()
    assert page_file(address).exists()


def test_no_browser_opens_when_the_start_page_cannot_be_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    said: list[str] = []

    async def startup(self: Any, sockets: Any = None) -> None:
        self.started = True

    def run(self: Any, sockets: Any) -> None:
        asyncio.run(self.startup(sockets))

    blocked = tmp_path / "file"
    blocked.write_text("a file, not a folder", encoding="utf-8")
    monkeypatch.setattr(launch.webbrowser, "open", opened.append)
    monkeypatch.setattr(launch.uvicorn.Server, "startup", startup)
    monkeypatch.setattr(launch.uvicorn.Server, "run", run)
    monkeypatch.setattr(startpage, "default_folder", lambda: blocked / "run")
    sock = bind()
    try:
        config = make_config(tmp_path, port=sock.getsockname()[1], token=TOKEN)
        launch.serve(sock, config, say=said.append)
    finally:
        sock.close()
    assert opened == []  # never the start link itself, with the token on a command line
    assert said[0] == f"sci2audio is running at {config.start_url}"
    assert any(line.startswith("Open the link above in your browser") for line in said)


@pytest.mark.parametrize("still_speaking", [False, True])
def test_stopping_disposes_the_kept_voice_unless_a_preview_still_speaks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, still_speaking: bool
) -> None:
    released: list[object] = []
    gate = threading.Event()
    jobs: list[Any] = []
    engine = object()

    def run(server: Any, sockets: Any) -> None:
        state = server.config.app.state.sci2audio
        state.kept._engine, state.kept._release = engine, released.append
        if still_speaking:  # a preview can't be cancelled (D-249)
            jobs.append(
                state.board.start(
                    JobKind.PREVIEW,
                    None,
                    None,
                    lambda job: gate.wait(30) and [],
                    cancellable=False,
                )
            )

    monkeypatch.setattr(launch.uvicorn.Server, "run", run)
    monkeypatch.setattr(launch, "SHUTDOWN_WAIT", 0.1)
    sock = bind()
    try:
        config = make_config(tmp_path, port=sock.getsockname()[1], token=TOKEN)
        launch.serve(sock, config, open_browser=False, say=lambda text: None)
    finally:
        sock.close()
        gate.set()
        for job in jobs:
            job.join(10)
    assert released == ([] if still_speaking else [engine])


def test_ctrl_c_as_soon_as_the_link_shows_stops_the_server(tmp_path: Path) -> None:
    """The "running" line comes once uvicorn's Ctrl-C handler is in place, so a Ctrl-C
    pressed the moment it shows stops the server (#161). Before, the line came first, and
    a Ctrl-C in the next few milliseconds could be dropped by Python."""
    if threading.current_thread() is not threading.main_thread():
        pytest.skip("uvicorn takes Ctrl-C only in the main thread")
    said: list[str] = []
    handlers: list[Any] = []

    def say(text: str) -> None:
        said.append(text)
        if len(said) == 1:
            handler = signal.getsignal(signal.SIGINT)
            handlers.append(handler)
            if getattr(handler, "__func__", None) is not uvicorn.Server.handle_exit:
                # Python's own handler: a Ctrl-C now would surface here or be lost
                raise RuntimeError(f"the link shows before uvicorn takes Ctrl-C: {handler}")
            signal.raise_signal(signal.SIGINT)  # Ctrl-C, the moment the line shows

    sock = bind()
    try:
        config = make_config(tmp_path, port=sock.getsockname()[1], token=TOKEN)
        launch.serve(sock, config, open_browser=False, say=say)
    finally:
        sock.close()
    assert len(handlers) == 1
    assert said == [
        f"sci2audio is running at {config.start_url}",
        "Keep this window open while you use sci2audio; press Ctrl-C to stop it.",
        "sci2audio has stopped.",
    ]
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler


def test_sci2audio_ui_starts_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr("sci2audio.web.run", lambda **kwargs: calls.append(kwargs) or 0)
    assert cli.main(["ui"]) == 0
    assert cli.main(["ui", "--no-browser"]) == 0
    assert calls == [{"open_browser": True}, {"open_browser": False}]


def test_the_command_line_does_not_load_the_web_framework() -> None:
    code = (
        "import sys, sci2audio.cli; "
        "sys.exit(int('fastapi' in sys.modules or 'uvicorn' in sys.modules))"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


# --- a real server in a subprocess --------------------------------------------------------


def no_proxy() -> urllib.request.OpenerDirector:
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(jar)
    )


class Running:
    def __init__(self, root: Path, token: str = TOKEN, script: str = SERVER) -> None:
        self.token = token
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        self.process = subprocess.Popen(
            [sys.executable, "-u", "-c", script, str(root), token],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=flags,
        )
        assert self.process.stdout is not None
        line = self.process.stdout.readline()
        assert line.startswith("sci2audio is running at http://127.0.0.1:"), line
        self.url = line.split(" at ", 1)[1].strip()
        self.port = int(self.url.split(":")[2].split("/")[0])
        self.origin = f"http://127.0.0.1:{self.port}"

    def call(self, path: str, data: bytes | None = None, **headers: str) -> tuple[int, bytes]:
        request = urllib.request.Request(  # noqa: S310 - always http://127.0.0.1
            self.origin + path,
            data=data,
            headers={"Authorization": f"Bearer {self.token}", **headers},
        )
        try:
            with no_proxy().open(request, timeout=30) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def stop(self) -> int:
        if sys.platform == "win32":
            self.process.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            self.process.send_signal(signal.SIGINT)
        return self.process.wait(30)

    def kill(self) -> None:
        self.process.kill()
        self.process.wait(30)


def multipart(name: str, data: bytes) -> tuple[bytes, str]:
    boundary = "sci2audio-test-boundary"
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            "Content-Type: application/pdf\r\n\r\n"
        ).encode()
        + data
        + f"\r\n--{boundary}--\r\n".encode()
    )
    return body, f"multipart/form-data; boundary={boundary}"


def other_address() -> str | None:
    """An address of this computer that is not loopback, if it has one (no packet is sent)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))  # TEST-NET-1; connecting a UDP socket sends nothing
        address = probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()
    return None if address.startswith("127.") or address == "0.0.0.0" else address  # noqa: S104


def test_uvicorn_runs_without_websockets_or_an_access_log(tmp_path: Path) -> None:
    config = launch.uvicorn_config(create_app(make_config(tmp_path)))
    assert config.ws == "none"
    assert config.access_log is False
    assert config.server_header is False
    assert config.lifespan == "off"
    errors = logging.getLogger("uvicorn.error")
    for message, shown in [
        ("Unsupported upgrade request.", False),
        ("No supported WebSocket library detected. Please use ...", False),
        ("Something else went wrong", True),
    ]:
        record = logging.LogRecord("uvicorn.error", logging.WARNING, "", 0, message, None, None)
        assert bool(errors.filter(record)) is shown


def websocket_upgrade(port: int) -> bytes:
    with socket.create_connection(("127.0.0.1", port), 10) as sock:
        sock.sendall(
            (
                f"GET /api/v1/jobs HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"Authorization: Bearer {TOKEN}\r\nUpgrade: websocket\r\n"
                "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n"
            ).encode()
        )
        return sock.recv(200)


def test_a_real_server_answers_only_on_127_0_0_1_and_stops_on_ctrl_c(tmp_path: Path) -> None:
    server = Running(tmp_path)
    try:
        assert not websocket_upgrade(server.port).startswith(b"HTTP/1.1 101")
        opener = no_proxy()
        with opener.open(server.url, timeout=30) as response:  # the start link: cookie, redirect
            assert response.status == 200
            assert b"Open a document" in response.read()
        with opener.open(server.origin + "/api/v1/settings", timeout=30) as response:
            assert json.loads(response.read())["settings"]["speed"] == 1.0
        status, _ = server.call("/api/v1/settings", Host=f"evil.example:{server.port}")
        assert status == 421
        address = other_address()
        if address is not None:
            with (
                pytest.raises(OSError),  # noqa: PT011 - refused or timed out, per system
                socket.create_connection((address, server.port), 2),
            ):
                pass
    finally:
        code = server.stop()
    if sys.platform != "win32":
        assert code == 0  # uvicorn stops cleanly on Ctrl-C
    assert server.process.stdout is not None
    printed = server.process.stdout.read()
    assert "WebSocket" not in printed, printed  # no hint to install a websocket library


def test_a_killed_server_starts_again_and_finds_its_documents(tmp_path: Path) -> None:
    data = make_pdf([Text("A note that survives a restart.", 72, 100, size=11)])
    body, content_type = multipart("note.pdf", data)
    server = Running(tmp_path)
    try:
        status, answer = server.call("/api/v1/documents", body, **{"Content-Type": content_type})
        assert status == 201
        doc = json.loads(answer)["id"]
        start = json.dumps({"kind": "script", "document": doc}).encode()
        status, _ = server.call("/api/v1/jobs", start, **{"Content-Type": "application/json"})
        assert status == 202
    finally:
        server.kill()  # mid-job or just after; no clean-up runs
    server = Running(tmp_path)
    try:
        status, answer = server.call("/api/v1/documents")
        assert [d["id"] for d in json.loads(answer)] == [doc]
        status, answer = server.call("/api/v1/documents", body, **{"Content-Type": content_type})
        assert json.loads(answer)["id"] == doc
        status, answer = server.call("/api/v1/jobs", start, **{"Content-Type": "application/json"})
        assert status == 202
        job = json.loads(answer)["id"]
        assert job == f"{doc}-script-1"  # a new run counts from 1 again
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            state = json.loads(server.call(f"/api/v1/jobs/{job}")[1])["state"]
            if state != "running":
                break
            time.sleep(0.1)
        assert state == "done"
        assert list((tmp_path / "work").rglob("*.part")) == []
    finally:
        server.stop()


def still_served(port: int, token: str) -> bool:
    """Whether the server with `token`, or a process that kept its socket, still takes
    connections on `port` (#147). The port is free once the server stopped, so in a run of
    many tests at once (`-n auto`) another test's server may get it, and a connection to a
    free port can even meet itself (TCP's simultaneous open, when the system picks that
    port as the connection's own). Neither is this server: a server of another test answers
    and turns this token away; a process that kept the socket takes the connection and
    never answers."""
    try:
        sock = socket.create_connection(("127.0.0.1", port), 2)
    except ConnectionRefusedError:
        return False
    with sock:
        if sock.getsockname() == sock.getpeername():
            return False  # the connection met itself: nothing listens there
        sock.settimeout(10)
        sock.sendall(
            (
                f"GET /api/v1/settings HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"Authorization: Bearer {token}\r\nConnection: close\r\n\r\n"
            ).encode()
        )
        try:
            answer = sock.recv(100)
        except TimeoutError:
            return True
    return answer.startswith(b"HTTP/1.1 200")


# `kill` and a logout (SIGTERM), closing the terminal window (SIGHUP); on Windows Ctrl-Break
STOPS = (
    [pytest.param(getattr(signal, "CTRL_BREAK_EVENT", 1), id="CTRL_BREAK")]
    if sys.platform == "win32"
    else [
        pytest.param(signal.SIGTERM, id="SIGTERM"),
        pytest.param(getattr(signal, "SIGHUP", 1), id="SIGHUP"),
    ]
)


@pytest.mark.parametrize("stop", STOPS)
def test_a_signal_stops_the_server_as_ctrl_c_does(tmp_path: Path, stop: int) -> None:
    """The start page goes and the rest of the wind-down runs, as on Ctrl-C (#1251): uvicorn
    raises SIGTERM again once it has shut down, and leaves SIGHUP to Python, and either
    ended the process before the wind-down."""
    server = Running(tmp_path, script=PAGED_SERVER)
    assert server.process.stdout is not None
    try:
        opened = next(line for line in server.process.stdout if line.startswith("opened "))
        assert page_file(opened.split(" ", 1)[1].strip()).exists()
        server.process.send_signal(stop)
        code = server.process.wait(30)
    finally:
        if server.process.poll() is None:
            server.kill()
    assert list((tmp_path / "run").iterdir()) == []
    assert "sci2audio has stopped." in server.process.stdout.read()
    assert code == 0


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signal")
def test_a_server_started_to_outlive_the_terminal_survives_its_closing(tmp_path: Path) -> None:
    """`nohup sci2audio ui &` starts the server with SIGHUP ignored: the person chose to
    outlive the terminal, so closing it stops nothing (#1251 review); Ctrl-C still does."""
    ignoring = PAGED_SERVER.replace(
        "import sys\n", "import signal, sys\nsignal.signal(signal.SIGHUP, signal.SIG_IGN)\n", 1
    )
    server = Running(tmp_path, script=ignoring)
    assert server.process.stdout is not None
    try:
        opened = next(line for line in server.process.stdout if line.startswith("opened "))
        page = page_file(opened.split(" ", 1)[1].strip())
        server.process.send_signal(signal.SIGHUP)
        with pytest.raises(subprocess.TimeoutExpired):
            server.process.wait(3)
        assert page.exists()
        assert server.call("/api/v1/settings")[0] == 200
        assert server.stop() == 0
    finally:
        if server.process.poll() is None:
            server.kill()
    assert not page.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signal")
def test_nothing_listens_after_the_server_stopped(tmp_path: Path) -> None:
    server = Running(tmp_path, token=secrets.token_urlsafe(32))  # no other server takes it
    port = server.port
    assert still_served(port, server.token)
    assert server.stop() == 0
    assert not still_served(port, server.token)
