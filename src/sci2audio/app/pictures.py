"""The pictures a Markdown file names, kept for the player (#579, #293 follow-up).

A Markdown file stores its pictures beside it, and sci2audio keeps only a copy of the text
(D-198). When the command line opens a Markdown file by its path, each picture whose `ref`
is a relative path is copied into the project data folder's `pictures/` once the file is
read, under the D-310 checks: a clean relative path, inside the file's own folder and
reached through real folders only (never a link), a regular file, a JPEG or PNG by its
first bytes, within the cover limits (`MAX_COVER` bytes, and `small_enough` by its header).
All of one document's copies together stay within `PICTURES_LIMIT`, the figures limit of a
project. A picture that fails a check is left out and named with why; a picture that can't
be read or written costs only that picture, never the job (a full disk among them).

An upload carries no path, so no picture beside it is looked for: its project shows none of
those, as before (#579). The `ref` is the file's own text: it is only ever a name below the
file's folder, and the copy's name is a hash of it and the document's id, so the player
looks a copy up by the record alone and never by a path from a request.

A picture the file holds itself, as a `data:` address (Markdown from a notebook or an
editor), is kept too, for an upload as well: it travels in the text (#1121). The record
keeps no address (its `ref` is empty, D-340), so the file is read once more, only when it
is still the file the record was made from, and extraction says which address belongs to
which picture by its id; if the addresses found are not exactly the record's pictures
without a `ref`, none is kept, since pairing them would be a guess. An address is decoded
only as base64 of a declared `image/jpeg` or `image/png` (never SVG, which can carry
scripts), then checked as a copied picture is and counted in the same limit. Its copy's
name is a hash of the document's id and `data:` with the picture's id, a key no `ref` has.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import hashlib
import os
import re
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from sci2audio.app.files import real_folder, write_bytes_atomically
from sci2audio.core import Content, Picture, SourceFormat
from sci2audio.extraction import ExtractionError, markdown_data_pictures
from sci2audio.extraction.cover import JPEG, PNG, media_type, small_enough
from sci2audio.extraction.epub import MAX_COVER

PICTURES_FOLDER = "pictures"
PICTURES_LIMIT = 64 * 1024 * 1024  # bytes: a project's figures limit (`figures.CACHE_LIMIT`)
_KINDS = (JPEG, PNG)  # #579 asks for these two only; other types are #581's for EPUB alone
_ADDRESS = re.compile(r"\A[A-Za-z][A-Za-z0-9+.-]*:")

# Why a picture is left out, as the command line says it
ADDRESS = "it is a web or other address, which sci2audio never fetches"
OUTSIDE = "it is not a path inside the Markdown file's folder"
MISSING = "there is no such file"
LINK = "it is reached through a link, which is never followed"
NOT_A_FILE = "it is not a regular file"
NOT_A_PICTURE = "it is not a JPEG or PNG picture"
TOO_LARGE = f"it is larger than {MAX_COVER // (1024 * 1024)} MB"
TOO_MANY_PIXELS = "it is larger than 10,000 pixels a side or 25 megapixels"
OVER_LIMIT = f"the document's pictures together would pass {PICTURES_LIMIT // (1024 * 1024)} MB"
NOT_READ = "it could not be read"
NOT_KEPT = "it could not be kept"
NOT_BASE64 = "it is a data: address that is not valid base64"
CHANGED = "the file is no longer the one that was read"
ALL_DATA = "data:"  # the name `left_out` gives all the file's `data:` pictures together
_SHOWN = 40  # characters of a `data:` address a message names it by


def unpaired(found: int, listed: int) -> str:
    """Why no `data:` picture is kept when they can't be told apart without a guess."""
    return (
        f"the file holds {found} of them where its record lists {listed} pictures without a"
        " file, so pairing them would be a guess"
    )


@dataclass(frozen=True)
class KeptPictures:
    """The refs copied, and those left out with why, in the order the file names them; then
    the `data:` pictures, each named by the start of its address (`ALL_DATA` where none of
    them could be read)."""

    kept: tuple[str, ...] = ()
    left_out: tuple[tuple[str, str], ...] = ()


class _Refused(Exception):
    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


def picture_name(document_id: str, ref: str) -> str:
    """The copy's file name in `pictures/`: the document's id and the ref, hashed, so two
    documents sharing a working folder never meet each other's pictures."""
    return hashlib.sha256(f"{document_id}\0{ref}".encode()).hexdigest()[:32]


def picture_key(picture: Picture) -> str:
    """What names a picture's copy beside the document's id: its `ref`, or `data:` and its
    id for a picture the file holds itself (no `ref` starts so: extraction keeps none)."""
    return picture.ref or f"data:{picture.id}"


def keep_pictures(
    source: Path,
    content: Content,
    work: Path,
    *,
    limit: int = PICTURES_LIMIT,
    beside: bool = True,
) -> KeptPictures:
    """Copy the pictures the Markdown file `source` names, as `content` (read from it) lists
    them, into `work`'s `pictures/`, and the pictures it holds as `data:` addresses; nothing
    for any other kind of file or a file with none. `work` is the job's working folder, made
    by the job already; `pictures/` is made in it, never through a link. Without `beside`
    (an upload, whose own copy stands in a folder of sci2audio's) no picture beside the
    file is looked for."""
    if content.source.format is not SourceFormat.MARKDOWN:
        return KeptPictures()
    pictures = [p for page in content.pages for p in page.pictures]
    refs = list(dict.fromkeys(p.ref for p in pictures if p.ref)) if beside else []
    inside = [p.id for p in pictures if not p.ref]
    if not refs and not inside:
        return KeptPictures()
    document_id = content.source.sha256[:16]
    base = source.absolute().parent
    folder = work / PICTURES_FOLDER
    kept: list[str] = []
    left_out: list[tuple[str, str]] = []
    total = 0

    def keep(name: str, key: str, read: Callable[[], bytes]) -> None:
        nonlocal total
        target = folder / picture_name(document_id, key)
        try:
            data = read()
            if total + len(data) > limit:
                raise _Refused(OVER_LIMIT)
            _store(folder, target, data)
        except _Refused as refused:
            left_out.append((name, refused.why))
            _forget(folder, target)  # a copy an earlier run kept is not shown any more
            return
        total += len(data)
        kept.append(name)

    for ref in refs:
        keep(ref, ref, lambda ref=ref: _read(base, ref))
    if inside:
        try:
            addresses = _addresses(source, content, inside)
        except _Refused as refused:
            left_out.append((ALL_DATA, refused.why))
            for item in inside:
                _forget(folder, folder / picture_name(document_id, f"data:{item}"))
        else:
            for item in inside:
                address = addresses[item]
                shown = address if len(address) <= _SHOWN else address[:_SHOWN] + "…"
                keep(shown, f"data:{item}", lambda address=address: _decoded(address))
    return KeptPictures(tuple(kept), tuple(left_out))


def _addresses(source: Path, content: Content, inside: list[str]) -> dict[str, str]:
    """The `data:` address of each picture in `inside` (ids), or _Refused saying why the
    file's addresses are not theirs."""
    try:
        data = source.read_bytes()
    except OSError as error:
        raise _Refused(f"{NOT_READ} ({error.strerror or error})") from None
    if hashlib.sha256(data).hexdigest() != content.source.sha256:
        raise _Refused(CHANGED)
    try:
        found = markdown_data_pictures(data, content.source.name)
    except ExtractionError as error:
        raise _Refused(f"{NOT_READ} ({error})") from None
    if set(found) != set(inside):
        raise _Refused(unpaired(len(found), len(inside)))
    return found


def _decoded(address: str) -> bytes:
    """The picture a `data:` address holds, or _Refused saying why not."""
    header, comma, payload = address.partition(",")
    fields = [field.strip().lower() for field in header[len("data:") :].split(";")]
    if not comma or fields[-1] != "base64":
        raise _Refused(NOT_BASE64)
    if fields[0] not in _KINDS:
        raise _Refused(NOT_A_PICTURE)
    # as a browser reads it: percent escapes resolved, white space and missing padding
    # forgiven; any other character outside base64 refuses it
    payload = "".join(unquote(payload).split())
    if len(payload) > (MAX_COVER + 2) // 3 * 4:
        raise _Refused(TOO_LARGE)
    try:
        data = base64.b64decode(payload + "=" * (-len(payload) % 4), validate=True)
    except (binascii.Error, ValueError):
        raise _Refused(NOT_BASE64) from None
    return _checked(data)


def _checked(data: bytes) -> bytes:
    if len(data) > MAX_COVER:
        raise _Refused(TOO_LARGE)
    if media_type(data) not in _KINDS:
        raise _Refused(NOT_A_PICTURE)
    if not small_enough(data):
        raise _Refused(TOO_MANY_PIXELS)
    return data


def _read(base: Path, ref: str) -> bytes:
    """The picture `ref` names below `base`, or _Refused saying why not."""
    if _ADDRESS.match(ref):
        raise _Refused(ADDRESS)
    parts = ref.split("/")
    if ref.startswith("/") or any(
        part in ("", ".", "..") or "\\" in part or ":" in part or "\0" in part for part in parts
    ):
        raise _Refused(OUTSIDE)
    path = base
    try:
        for part in parts[:-1]:
            path = path / part
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode) or _junction(path):
                raise _Refused(LINK)
            if not stat.S_ISDIR(mode):
                raise _Refused(MISSING)
        path = path / parts[-1]
        info = path.lstat()
    except FileNotFoundError:
        raise _Refused(MISSING) from None
    except NotADirectoryError:
        raise _Refused(MISSING) from None
    except OSError as error:
        raise _Refused(f"{NOT_READ} ({error.strerror or error})") from None
    if stat.S_ISLNK(info.st_mode) or _junction(path):
        raise _Refused(LINK)
    if not stat.S_ISREG(info.st_mode):
        raise _Refused(NOT_A_FILE)
    if info.st_size > MAX_COVER:
        raise _Refused(TOO_LARGE)
    return _checked(_read_file(path, info, (base, parts)))


def _read_file(
    path: Path, info: os.stat_result, below: tuple[Path, list[str]] | None = None
) -> bytes:
    """The file's bytes, at most one more than `MAX_COVER`, read only if it is still the
    regular file `info` describes (no link put in its place meanwhile). With `below` (the
    folder and the parts of the path in it) it is opened one folder at a time where the
    system can, so a folder swapped for a link after `_read` checked it is not followed."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        descriptor = _open_below(*below, flags) if below else os.open(path, flags)
    except FileNotFoundError:
        raise _Refused(MISSING) from None
    except OSError as error:
        raise _Refused(f"{NOT_READ} ({error.strerror or error})") from None
    with os.fdopen(descriptor, "rb") as file:
        now = os.fstat(file.fileno())
        if not stat.S_ISREG(now.st_mode) or (now.st_dev, now.st_ino) != (
            info.st_dev,
            info.st_ino,
        ):
            raise _Refused(NOT_A_FILE)
        try:
            return file.read(MAX_COVER + 1)
        except OSError as error:
            raise _Refused(f"{NOT_READ} ({error.strerror or error})") from None


def _open_below(base: Path, parts: list[str], flags: int) -> int:
    folder_flags = getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    if os.open not in os.supports_dir_fd or not folder_flags:
        # Windows: no opening below a folder's handle; `_read`'s checks and the final
        # comparison with its `lstat` have to do
        return os.open(base.joinpath(*parts), flags)
    folder = os.open(base, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        for part in parts[:-1]:
            inner = os.open(part, os.O_RDONLY | folder_flags, dir_fd=folder)
            os.close(folder)
            folder = inner
        return os.open(parts[-1], flags, dir_fd=folder)
    finally:
        os.close(folder)


def _store(folder: Path, target: Path, data: bytes) -> None:
    try:
        folder.mkdir(exist_ok=True)  # never parents: the job made the working folder
        if not real_folder(folder):
            raise _Refused(f"{NOT_KEPT} ({folder} is not a folder)")
        write_bytes_atomically(target, data, overwrite=True)
    except OSError as error:
        raise _Refused(f"{NOT_KEPT} ({error.strerror or error})") from None


def _forget(folder: Path, target: Path) -> None:
    if real_folder(folder):
        with contextlib.suppress(OSError):
            if stat.S_ISREG(target.lstat().st_mode):
                target.unlink()


def _junction(path: Path) -> bool:
    try:
        return path.is_junction()
    except OSError:
        return False


# ---- reading a copy back, for the player ----------------------------------------------------


def _copy_of(work: Path, document_id: str, ref: str) -> Path | None:
    folder = work / PICTURES_FOLDER
    if not ref or not real_folder(folder):
        return None
    return folder / picture_name(document_id, ref)


def has_picture(work: Path, document_id: str, ref: str) -> bool:
    """Whether `work` keeps a copy of the picture, without reading it: a regular file (never
    a link) of at most `MAX_COVER` bytes in a real `pictures/` folder. `read_picture` still
    checks it before it is served."""
    path = _copy_of(work, document_id, ref)
    if path is None:
        return False
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_size <= MAX_COVER


def read_picture(work: Path, document_id: str, ref: str) -> tuple[bytes, str] | None:
    """The kept copy and its media type, under the checks it was copied with; None if there
    is none or it fails one."""
    path = _copy_of(work, document_id, ref)
    if path is None:
        return None
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_COVER:
            return None
        data = _read_file(path, info)
    except (OSError, _Refused):
        return None
    kind = media_type(data)
    if len(data) > MAX_COVER or kind not in _KINDS or not small_enough(data):
        return None
    return data, str(kind)
