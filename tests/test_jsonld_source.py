"""Original JSON coordinates used by parsing and processing diagnostics."""

import pytest

pytest.importorskip("jiter", reason="needs the native JSON-LD decoder")

from pymantic.parsers._jsonld.source import (  # noqa: E402
    Document,
    JSONLDError,
    Location,
    decode,
)


def test_positions():
    doc = decode('{"é":0,\r\n "a/b~":[0,0]}', "in.json")
    at = doc.locate(("a/b~", 1))
    assert (at.pointer, at.line, at.column, at.offset) == ("/a~1b~0/1", 2, 12, 21)
    assert doc.locate(("a/b~",), key=True).column == 2


def test_escaped_keys_and_quoted_punctuation():
    doc = decode(rb' [{"0":"a,]}\"b","\u0061":[]}, {}, []]', "array")
    assert doc.value == [{"0": 'a,]}"b', "a": []}, {}, []]
    assert doc.locate(()) == Location("array", "", 1, 2, 1)
    assert doc.locate((0, "0")) == Location("array", "/0/0", 1, 8, 7)
    assert doc.locate((0, "a"), key=True) == Location("array", "/0/a", 1, 18, 17)
    assert doc.locate((1,)) == Location("array", "/1", 1, 32, 31)


def test_decoded_object_location():
    doc = Document({"a~": [True]}, "loader")
    assert doc.locate(("a~", 0)) == Location("loader", "/a~0/0")


@pytest.mark.parametrize(
    "data,line,column,offset",
    [
        (b'["\xc3\xa9\xff"]', 1, 4, 4),
        ('["é", /* comment */ 1]', 1, 7, 7),
        (b"NaN", 1, 1, 0),
        (b"Infinity", 1, 1, 0),
        (b"[1,]", 1, 4, 3),
        (b'{"x": 0,\r\n}', 2, 1, 10),
        (b'{"x":\r', 2, 1, 6),
        (b" \n", 2, 1, 2),
        (b'"abc', 1, 5, 4),
        (b"", 1, 1, 0),
        (b"{}\r 0", 2, 2, 4),
        (b"{}\n 0", 2, 2, 4),
        (b"{}\r\n 0", 2, 2, 5),
        ('["é", \ud800]', 1, 7, 7),
        ('["é\n"]', 1, 4, 4),
    ],
)
def test_invalid_input(data, line, column, offset):
    with pytest.raises(JSONLDError) as caught:
        decode(data, "invalid.json")
    error = caught.value
    assert error.code == "loading document failed"
    at = error.location
    assert (at.name, at.line, at.column, at.offset) == (
        "invalid.json",
        line,
        column,
        offset,
    )
    assert f"invalid.json:{line}:{column}" in str(error)
    assert f"byte {offset}" in str(error)
    assert isinstance(error.__cause__, ValueError)


def test_duplicate_escaped_key_confined_to_its_object():
    data = b'[{"b":0},{"a":{"b":0,\n "\\u0062":1}}]'
    with pytest.raises(JSONLDError) as caught:
        decode(data, "dupe")
    assert caught.value.location == Location("dupe", "/1/a/b", 2, 2, 23)
    assert "/1/a/b" in str(caught.value)
    assert "duplicate key" in str(caught.value.__cause__)


def test_remote_error_reports_both_documents():
    context = Location("context.json", "/@context", 4, 3, 12)
    origin = Location("input.json", "/ctx", 5, 2, 20)
    error = JSONLDError("invalid local context", "expected object", context, origin)
    assert error.referring_location == origin
    message = str(error)
    for text in [
        "expected object",
        "context.json:4:3",
        "/@context",
        "input.json:5:2",
        "/ctx",
    ]:
        assert text in message


@pytest.mark.parametrize(
    "data,pointer,column",
    [("1e999", "", 1), ('{"x":[0,-1e999]}', "/x/1", 9)],
)
def test_numeric_overflow_points_to_number(data, pointer, column):
    with pytest.raises(JSONLDError) as caught:
        decode(data, "overflow.json")
    assert caught.value.code == "loading document failed"
    assert "number" in caught.value.message
    assert caught.value.location == Location(
        "overflow.json", pointer, 1, column, column - 1
    )
