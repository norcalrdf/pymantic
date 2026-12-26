"""Decode JSON and resolve original JSON Pointers to source coordinates."""

from __future__ import annotations
from dataclasses import dataclass
from functools import cached_property
import jiter
from math import isfinite
import re


@dataclass(frozen=True)
class Location:
    name: str | None
    pointer: str | None
    line: int | None = None
    column: int | None = None
    offset: int | None = None

    def __str__(self):
        source = self.name or "<input>"
        if self.line is not None:
            source += f":{self.line}:{self.column} (byte {self.offset})"
        if self.pointer:
            source += f" at {self.pointer}"
        return source


class JSONLDError(ValueError):
    """A processing error with the original token and optional referring source."""

    def __init__(self, code, message, location, referring_location=None):
        self.code = code
        self.message = message
        self.location = location
        self.referring_location = referring_location
        detail = f"{code}: {message} ({location})"
        if referring_location is not None:
            detail += f", referred from {referring_location}"
        super().__init__(detail)


def _pointer(path):
    return "".join(
        "/" + str(part).replace("~", "~0").replace("/", "~1") for part in path
    )


_NEWLINE = re.compile(rb"\r\n?|\n")
_TOKEN = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*"|[][{}:,]|[^][{}:,\s"]+')


def location_at(data, name, pointer, offset):
    """Resolve a UTF-8 byte offset against the original JSON or HTML source."""
    line = 1
    start = 0
    for newline in _NEWLINE.finditer(data, 0, offset):
        line += 1
        start = newline.end()
    column = len(data[start:offset].decode("utf-8")) + 1
    return Location(name, pointer, line, column, offset)


def _positions(data):
    """Walk jiter-validated tokens in source order, visiting keys before values."""
    tokens = _TOKEN.finditer(data)

    def walk(token, path):
        yield path, False, token.start()
        if token[0] == b"{":
            member = next(tokens)
            while member[0] != b"}":
                child = path + (jiter.from_json(member[0]),)
                yield child, True, member.start()
                next(tokens)  # colon
                yield from walk(next(tokens), child)
                member = next(tokens)
                if member[0] == b",":
                    member = next(tokens)
        elif token[0] == b"[":
            item = next(tokens)
            index = 0
            while item[0] != b"]":
                yield from walk(item, path + (index,))
                index += 1
                item = next(tokens)
                if item[0] == b",":
                    item = next(tokens)

    yield from walk(next(tokens), ())


class Document:
    def __init__(self, value, name=None, *, data=None):
        self.value = value
        self.name = name
        self._data = data

    @cached_property
    def _positions(self):
        return {(path, key): offset for path, key, offset in _positions(self._data)}

    def locate(self, path: tuple, *, key=False) -> Location:
        pointer = _pointer(path)
        if self._data is None:
            return Location(self.name, pointer)
        return location_at(self._data, self.name, pointer, self._positions[path, key])


def _syntax_error(data, name, cause):
    # Jiter exposes a byte column and counts only LF as a line break.
    message, position = str(cause).rsplit(" at line ", 1)
    if message.startswith("Detected duplicate key "):
        # Jiter points after the key. Walk only the validated prefix, since
        # the duplicate's own value may still contain malformed JSON.
        keys = set()
        for path, key, offset in _positions(data):
            if key:
                if path in keys:
                    at = location_at(data, name, _pointer(path), offset)
                    return JSONLDError("loading document failed", message, at)
                keys.add(path)
    if message.startswith("EOF "):
        offset = len(data)
    else:
        line, column = map(int, position.split(" column "))
        start = 0
        for _ in range(line - 1):
            start = data.index(b"\n", start) + 1
        offset = start + column - 1
    # Some jiter versions point at the closing quote for an invalid UTF-8
    # string. Keep the decoder as the cause and identify the first bad byte.
    try:
        data[:offset].decode("utf-8")
    except UnicodeDecodeError as exc:
        offset = exc.start
    at = location_at(data, name, None, offset)
    return JSONLDError("loading document failed", message, at)


def _overflow_path(value):
    # A legal JSON number may overflow even with jiter's allow_inf_nan=False.
    if isinstance(value, dict):
        children = value.items()
    elif isinstance(value, list):
        children = enumerate(value)
    elif isinstance(value, float) and not isfinite(value):
        return ()
    else:
        return None
    for part, child in children:
        path = _overflow_path(child)
        if path is not None:
            return (part,) + path
    return None


def decode(data: str | bytes, name: str | None = None) -> Document:
    if isinstance(data, str):
        try:
            data = data.encode("utf-8")
        except UnicodeEncodeError as exc:
            prefix = data[: exc.start].encode("utf-8")
            at = location_at(prefix, name, None, len(prefix))
            raise JSONLDError("loading document failed", exc.reason, at) from exc
    try:
        value = jiter.from_json(
            data, allow_inf_nan=False, partial_mode=False, catch_duplicate_keys=True
        )
    except ValueError as exc:
        raise _syntax_error(data, name, exc) from exc
    document = Document(value, name, data=data)
    overflow = _overflow_path(value)
    if overflow is not None:
        raise JSONLDError(
            "loading document failed",
            "number exceeds the finite floating-point range",
            document.locate(overflow),
        )
    return document
