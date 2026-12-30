"""The ways a rule's "short" group can be printed, read off its pattern (#3020).

The word tables hold hundreds of rules, and a text holds few of their short forms. Looking for
the letters is many times faster than running the pattern, so a rule runs only on a text that
has them. Spaces are left out on both sides: "o. J.", "o.J." and one with a no-break space are
one way. What this module cannot read for certain (a class such as ``\\w``, a repeat, a short
group that need not be there) it does not know, and the rule runs on every text.
"""

from __future__ import annotations

import re

NOT_KNOWN = ("",)  # in every text
_MOST = 64  # ways; more are not worth looking for
_GROUP = "(?P<short>"
_ZERO_WIDTH = ("(?=", "(?!", "(?<=", "(?<!")
_HEX = {"x": 2, "u": 4, "U": 8}


class _Unread(Exception):
    """A pattern with a part this module does not read."""


def without_spaces(text: str) -> str:
    return "".join(text.split())


def printed_ways(pattern: re.Pattern[str]) -> tuple[str, ...]:
    """Every way the "short" group of `pattern` can be printed, without spaces: a text that
    holds none of them once its own spaces are out has no match. `NOT_KNOWN` where a way
    could be missing."""
    source = pattern.pattern
    if pattern.flags & (re.IGNORECASE | re.VERBOSE) or "(?i" in source:
        return NOT_KNOWN
    try:
        start = _short_group(source)
        ways, end = _either(source, start + len(_GROUP))
    except (_Unread, IndexError):
        return NOT_KNOWN
    if source[end + 1 : end + 2] in ("?", "*", "{"):  # the group need not be there
        return NOT_KNOWN
    # one that holds another is found with it, and an empty one is in every text
    return tuple(sorted(way for way in ways if not any(w in way for w in ways - {way})))


def _short_group(source: str) -> int:
    """Where the "short" group opens. It must be part of every match: in no other group, and
    in a pattern with no choice between two halves."""
    found, at = -1, 0
    while at < len(source):
        if source[at] == "|":
            raise _Unread
        if source[at] == "(":
            if source.startswith(_GROUP, at):
                found = at
            at = _past(source, at)
        else:
            at = _step(source, at)
    if found < 0:
        raise _Unread
    return found


def _step(source: str, at: int) -> int:
    """Past one character of the pattern, an escape or a class."""
    if source[at] == "\\":
        return at + 2
    if source[at] != "[":
        return at + 1
    at += 2 if source[at + 1] == "^" else 1
    at += 1 if source[at] == "]" else 0  # a "]" that comes first is one of the class
    while source[at] != "]":
        at += 2 if source[at] == "\\" else 1
    return at + 1


def _past(source: str, at: int) -> int:
    """Past the group that opens at `at`."""
    at += 1
    while source[at] != ")":
        at = _past(source, at) if source[at] == "(" else _step(source, at)
    return at + 1


def _either(source: str, at: int) -> tuple[set[str], int]:
    """The ways of the branches from `at` to the ")" that closes them, and where it is."""
    done: set[str] = set()
    ways = {""}
    while source[at] != ")":
        if source[at] == "|":
            done |= ways
            ways = {""}
            at += 1
            continue
        part, at = _part(source, at)
        part, at = _repeated(source, at, part)
        ways = {way + more for way in ways for more in part}
        if len(ways) + len(done) > _MOST:
            raise _Unread
    return done | ways, at


def _part(source: str, at: int) -> tuple[set[str], int]:
    char = source[at]
    if char == "\\":
        said, end = _escaped(source, at)
        return {said}, end
    if char == "[":
        return _one_of(source, at)
    if char == "(":
        if source.startswith(_ZERO_WIDTH, at):
            return {""}, _past(source, at)
        if source.startswith("(?:", at):
            ways, end = _either(source, at + 3)
        elif source.startswith("(?P<", at):
            ways, end = _either(source, source.index(">", at) + 1)
        elif source.startswith("(?", at):
            raise _Unread
        else:
            ways, end = _either(source, at + 1)
        return ways, end + 1
    if char in ".*+?{":
        raise _Unread
    return {"" if char in "^$" else without_spaces(char)}, at + 1


def _repeated(source: str, at: int, part: set[str]) -> tuple[set[str], int]:
    mark = source[at]
    if mark not in "?*+{":
        return part, at
    end = source.index("}", at) + 1 if mark == "{" else at + 1
    if source[end] in "?+":  # lazy or possessive: the same ways
        end += 1
    if part == {""}:  # spaces, however many
        return part, end
    if mark == "?":
        return part | {""}, end
    raise _Unread


def _escaped(source: str, at: int) -> tuple[str, int]:
    """What the escape at `at` prints, and past it."""
    name = source[at + 1]
    if name in _HEX:
        end = at + 2 + _HEX[name]
        return without_spaces(chr(int(source[at + 2 : end], 16))), end
    if name in "sbBAZ":  # a space, or no character at all
        return "", at + 2
    if name == "n":
        return "", at + 2
    if name.isalnum():
        raise _Unread
    return without_spaces(name), at + 2


def _one_of(source: str, at: int) -> tuple[set[str], int]:
    """The characters of the class at `at`; one with a range or a "^" is not read."""
    end = _step(source, at)
    ways: set[str] = set()
    at += 1
    if source[at] == "^":
        raise _Unread
    first = at
    while at < end - 1:
        if source[at] == "\\":
            if source[at + 1] == "b":  # a backspace here
                raise _Unread
            said, at = _escaped(source, at)
        else:
            if source[at] == "-" and first < at < end - 2:
                raise _Unread
            said, at = without_spaces(source[at]), at + 1
        ways.add(said)
    return ways, end
