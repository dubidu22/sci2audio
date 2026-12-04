"""The server's configuration: everything a server run needs, passed in (no global state).

The command line builds one with `server_config()` from the app's default folders and a
fresh start-up token; tests build their own with folders in a temporary directory.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import platformdirs

from sci2audio.app import default_config_file, default_models_folder
from sci2audio.app.config import default_legacy_root, default_projects_root

HOST = "127.0.0.1"  # the only address the server ever binds to (D-192)
UPLOAD_LIMIT = 200 * 1024 * 1024  # bytes per opened file (D-198)
TEXT_LIMIT = 5 * 1024 * 1024  # bytes of pasted text, UTF-8 (D-198)
TOKEN_BYTES = 32  # 256 bits (D-193)

# How sci2audio was launched (#215, D-797): "terminal" is `sci2audio ui` (a terminal to
# stop it with Ctrl-C), "window" the app's own window, "browser" the app without a window
# (Linux, or no window engine): it opens the browser, has a Quit item in the rail and stops
# by itself when nothing has asked for anything for a while.
LAUNCHES = frozenset({"terminal", "window", "browser"})
# Where a second start asks the running sci2audio who it is and to show itself (#641); the
# routes are in `instance.py`, and `security.py` opens them to the lock's token alone.
INSTANCE_PATH = "/instance"


def new_token() -> str:
    """A fresh start-up token for one server run."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def default_work_root() -> Path:
    """The folder that holds one project data folder per document (`<sha256[:16]>`, D-747),
    the same folders as `app.default_work_folder` (D-164); a test keeps the two equal."""
    return default_projects_root()


def app_log_file() -> Path:
    """The app's short start-up log (#215): when it started and stopped, its version, how
    it shows the interface and why it could not start. Written by the app only, never by
    `sci2audio ui`."""
    return platformdirs.user_log_path("sci2audio", appauthor=False) / "app.log"


def default_output_folder() -> Path:
    """Where audiobooks go when the person chose no folder: `~/Documents/sci2audio` (D-199)."""
    return platformdirs.user_documents_path() / "sci2audio"


@dataclass(frozen=True)
class OutsideJob:
    """An audiobook the command line made, opened in the player with `sci2audio listen`
    (#154): the document's id (the first 16 hex digits of its SHA-256, D-198), its file
    name, and the two folders the person named as for `convert`: the job's working folder
    (its records) and the output folder (its audio). Read-only: the server serves these
    files to the player and nothing else of the folders. `source` is the file `listen` was
    given, read only for the player's figures while its SHA-256 still names `document`
    (#580); it is never served or shown."""

    document: str
    name: str
    work: Path
    folder: Path
    source: Path | None = None

    @property
    def id(self) -> str:
        """The job's key in the server's addresses: `cli-` and the document id, which no
        document the web holds can have, so a file also opened in the interface never
        takes its place (#378)."""
        return f"{OUTSIDE_PREFIX}{self.document}"


OUTSIDE_PREFIX = "cli-"


@dataclass(frozen=True)
class ServerConfig:
    """One server run.

    `port` is the port the launcher bound (the Host and Origin checks need it); `token` is
    the start-up token the browser trades for its cookie at `/start`.
    """

    token: str
    port: int
    work_root: Path
    models_dir: Path
    config_file: Path
    output_folder: Path  # default for audiobooks when the settings name none
    upload_limit: int = UPLOAD_LIMIT
    text_limit: int = TEXT_LIMIT
    outside: tuple[OutsideJob, ...] = ()  # jobs `sci2audio listen` opened (#154)
    # the working folders before #469 (D-748): moved into `work_root` at start, and used
    # where they are until they could be moved; None: there are none (the tests' default)
    legacy_root: Path | None = None
    launched_as: str = "terminal"  # one of LAUNCHES
    # the token in the running app's lock (#641), which a second start asks with; None: this
    # server holds no lock (`sci2audio listen`) and answers no such question
    instance: str | None = None

    def __post_init__(self) -> None:
        if self.launched_as not in LAUNCHES:
            raise ValueError(
                f"launched_as must be one of {sorted(LAUNCHES)}, got {self.launched_as!r}"
            )
        if len(self.token) < 32:
            raise ValueError("the start-up token must be at least 32 characters")
        if self.instance is not None and len(self.instance) < 32:
            raise ValueError("the lock's token must be at least 32 characters")
        if not 0 < self.port < 65536:
            raise ValueError(f"port must be between 1 and 65535, got {self.port}")

    @property
    def origin(self) -> str:
        """The server's own origin, as the browser is sent to it."""
        return f"http://{HOST}:{self.port}"

    @property
    def hosts(self) -> frozenset[str]:
        """The Host header values the server answers (D-194)."""
        return frozenset({f"{HOST}:{self.port}", f"localhost:{self.port}"})

    @property
    def origins(self) -> frozenset[str]:
        """The Origin header values the server accepts (D-194)."""
        return frozenset(f"http://{host}" for host in self.hosts)

    @property
    def cookie_name(self) -> str:
        """Named after the port: cookies are shared between ports of one host."""
        return f"sci2audio-{self.port}"

    @property
    def start_url(self) -> str:
        """The link the terminal prints and the browser opens."""
        return f"{self.origin}/start?token={self.token}"

    def start_url_to(self, page: str) -> str:
        """The start link that leads on to `page` instead of the library: the document page
        of a file the app was handed (#640). `/start` leads nowhere else
        (`security.NEXT_PAGE`)."""
        if page == "/":
            return self.start_url
        return f"{self.start_url}&next={quote(page, safe='/')}"


def server_config(
    port: int,
    *,
    token: str | None = None,
    outside: tuple[OutsideJob, ...] = (),
    launched_as: str = "terminal",
    instance: str | None = None,
) -> ServerConfig:
    """The configuration of a server run with the default folders."""
    return ServerConfig(
        token=token or new_token(),
        port=port,
        work_root=default_work_root(),
        models_dir=default_models_folder(),
        config_file=default_config_file(),
        output_folder=default_output_folder(),
        outside=outside,
        legacy_root=default_legacy_root(),
        launched_as=launched_as,
        instance=instance,
    )
