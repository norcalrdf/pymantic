"""Regression tests for JSON-LD processing across parser stages."""

import pytest

from pymantic.primitives import Literal, NamedNode, Quad

pytest.importorskip("jiter")

from pymantic.parsers._jsonld.loading import (  # noqa: E402
    ParseState,
    load,
    requests_loader,
)
from pymantic.parsers._jsonld.parser import JSONLDParser  # noqa: E402
from pymantic.parsers._jsonld.source import JSONLDError  # noqa: E402
from tests.test_jsonld_loading import web  # noqa: E402,F401


@pytest.mark.parametrize(
    "container, entries",
    [
        ("@id", {"urn:item": {"x": "hello"}}),
        ("@type", {"urn:Thing": {"@id": "urn:item", "x": "hello"}}),
    ],
)
def test_map_entries_keep_active_type_scope(container, entries):
    scope = {"p": {"@id": "urn:p", "@container": container}, "x": "urn:x"}
    document = {
        "@context": {"T": {"@id": "urn:T", "@context": scope}},
        "@type": "T",
        "p": entries,
    }
    dataset = JSONLDParser().parse_json(document)
    assert (
        Quad(NamedNode("urn:item"), NamedNode("urn:x"), Literal("hello"), None)
        in dataset
    )


@pytest.mark.parametrize("value", ["{}", "[]"])
def test_scope_removing_json_type_reports_original_value(value):
    text = (
        '{"@context":{"kind":"@type","data":"@value",'
        '"J":{"@id":"@json","@context":{"kind":null}}},'
        '"urn:p":{"kind":"J","data":' + value + "}}"
    )
    with pytest.raises(JSONLDError) as caught:
        JSONLDParser().parse_string(text)
    assert caught.value.code == "invalid value object value"
    assert caught.value.location.pointer == "/urn:p/data"
    assert caught.value.location.offset == text.index(value)


def test_context_link_preserves_empty_path_segments(web):  # noqa: F811
    base, routes, _ = web
    routes["/a//b"] = (
        200,
        [
            ("Content-Type", "application/json"),
            ("Link", '<ctx//name>; rel="http://www.w3.org/ns/json-ld#context"'),
        ],
        "{}",
    )
    doc = load(base + "/a//b", ParseState(document_loader=requests_loader))
    assert doc.context_url == base + "/a//ctx//name"


def test_alternate_link_preserves_empty_path_segments(web):  # noqa: F811
    base, routes, _ = web
    routes["/a//b"] = (
        200,
        [
            ("Content-Type", "text/plain"),
            ("Link", '<alt//name>; rel="alternate"; type="application/ld+json"'),
        ],
        "",
    )
    routes["/a//alt//name"] = (200, [("Content-Type", "application/ld+json")], "{}")
    doc = load(base + "/a//b", ParseState(document_loader=requests_loader))
    assert doc.document_url == base + "/a//alt//name"


def test_relative_callback_context_preserves_empty_path_segments():
    def local_document(url, options):
        return {
            "document": {},
            "documentUrl": "https://example.org/a//b",
            "contextUrl": "ctx//name",
        }

    doc = load("https://example.org/start", ParseState(document_loader=local_document))
    assert doc.context_url == "https://example.org/a//ctx//name"


@pytest.mark.parametrize(
    "values, pointer",
    [
        ([9007199254740992.0, 9007199254740992], "/urn:p/1/@value"),
        ([9007199254740992, 9007199254740992.0], "/urn:p/0/@value"),
        (
            [{"n": [9007199254740992.0]}, {"n": [9007199254740992]}],
            "/urn:p/1/@value",
        ),
    ],
)
def test_equal_float_cannot_hide_invalid_json_integer(values, pointer):
    document = {"urn:p": [{"@type": "@json", "@value": v} for v in values]}
    with pytest.raises(JSONLDError) as caught:
        JSONLDParser().parse_json(document)
    assert caught.value.code == "invalid JSON literal"
    assert caught.value.location.pointer == pointer


def test_json_integer_exceeding_decimal_conversion_limit_has_location():
    document = {"urn:p": {"@type": "@json", "@value": 10**5000}}
    with pytest.raises(JSONLDError) as caught:
        JSONLDParser().parse_json(document)
    assert caught.value.code == "invalid JSON literal"
    assert caught.value.location.pointer == "/urn:p/@value"
