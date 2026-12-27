"""Context processing, term dependencies, and IRI expansion."""

from pathlib import Path
import pytest
import sys
from urllib.parse import unquote, urlsplit
import warnings

pytest.importorskip("jiter")

from pymantic.parsers._jsonld.context import (  # noqa: E402
    UNSET,
    Context,
    apply_scoped,
    expand_iri,
    process_context,
)
from pymantic.parsers._jsonld.loading import (  # noqa: E402
    ParseState,
    RemoteContextsDisabledError,
)
from pymantic.parsers._jsonld.source import (  # noqa: E402
    JSONLDError,
    Location,
    decode,
)
from pymantic.primitives import PrefixMap, UnknownSchemeWarning  # noqa: E402


def test_term_origin():
    doc = decode('{"@context":{"x":{"@id":42}}}', "input.jsonld")
    with pytest.raises(JSONLDError) as caught:
        process_context(
            Context(), doc.value["@context"], ParseState(), ("@context",), document=doc
        )
    error = caught.value
    assert error.code == "invalid IRI mapping"
    assert error.location.pointer == "/@context/x/@id"
    assert (error.location.line, error.location.column) == (1, 25)


def parse(local, *, active=None, state=None, **kwargs):
    return process_context(
        active or Context(base="https://example.org/doc"),
        local,
        state or ParseState(),
        ("@context",),
        **kwargs,
    )


def test_compact_iri_resolution_matches_prefix_map():
    prefixes = PrefixMap({"geo": "https://example.org/"})
    active = parse({"place": "geo:a:b", **prefixes})
    assert active.terms["place"].iri == "https://example.org/a:b"
    for value in ("geo:a:b", "geo://host", "urn:example:item"):
        assert expand_iri(
            active, value, vocab=True, relative=False
        ) == prefixes.resolve(value)
    with pytest.warns(UnknownSchemeWarning, match="customscheme"):
        assert prefixes.resolve("customscheme:item") == "customscheme:item"
    with warnings.catch_warnings():
        warnings.simplefilter("error", UnknownSchemeWarning)
        assert (
            expand_iri(active, "customscheme:item", vocab=True, relative=False)
            == "customscheme:item"
        )


def test_base_vocab_and_null_reset():
    initial = Context(base="https://example.org/a/b")
    active = parse(
        [
            {"@base": "../c/", "@vocab": "ns#", "@language": "EN", "@direction": "rtl"},
            {"@vocab": "nested/", "prop": {}},
        ],
        active=initial,
    )
    assert active.base == "https://example.org/c/"
    assert active.terms["prop"].iri == "https://example.org/c/ns#nested/prop"
    assert (active.language, active.direction) == ("en", "rtl")
    assert parse(None, active=active) == initial
    assert initial.terms == {}
    cleared = parse(
        {"@base": None, "@vocab": None, "@language": None, "@direction": None},
        active=active,
    )
    assert (
        cleared.base is cleared.vocab is cleared.language is cleared.direction is None
    )
    assert cleared.terms == active.terms
    assert parse(None, active=cleared) == initial


def test_term_dependencies_and_iri_expansion():
    active = parse(
        {
            "@vocab": "urn:v:",
            "name": {"@id": "label", "@type": "ex:text", "@nest": "@nest"},
            "label": "ex:label",
            "ex": "https://example.org/",
            "id": "@id",
            "off": None,
            "rev": {"@reverse": "ex:knows", "@container": "@index"},
            "prefix": {"@id": "urn:p", "@prefix": True},
            "offprefix": {"@id": "urn:q:"},
            "ex:term": {},
            ":term": "ex:term",
            "term/path": {},
            "@reserved": 4,
            "ignored": "@future",
        }
    )
    assert active.terms["name"].type == "https://example.org/text"
    assert active.terms["name"].nest == "@nest"
    assert active.terms["rev"].reverse
    assert active.terms["rev"].container == {"@index"}
    assert active.terms["rev"].iri == "https://example.org/knows"
    for value, expected in [
        ("name", "https://example.org/label"),
        ("ex:term", "https://example.org/term"),
        (":term", "https://example.org/term"),
        ("term/path", "urn:v:term/path"),
        ("off", None),
        ("@reserved", None),
        ("ignored", "urn:v:ignored"),
        ("@type", "@type"),
        ("prefix:test", "urn:ptest"),
        ("offprefix:test", "offprefix:test"),
        ("ex://test", "ex://test"),
        ("_:b", "_:b"),
    ]:
        assert expand_iri(active, value, vocab=True, relative=False) == expected
    assert expand_iri(active, "id", vocab=False, relative=True) == "@id"
    assert (
        expand_iri(active, "name", vocab=False, relative=True)
        == "https://example.org/name"
    )


def test_protected_scope_checks_repeated_input_before_reusing_it():
    scoped = {"@id": "urn:p", "@context": {"@propagate": True}}
    local = [
        {"p": {**scoped, "@protected": True}},
        {"p": {**scoped, "@context": {"@propagate": 1}}},
    ]
    with pytest.raises(JSONLDError) as caught:
        process_context(Context(), local, ParseState(), ())
    assert caught.value.code == "invalid scoped context"
    assert caught.value.location.pointer == "/1/p/@context/@propagate"


def test_protected_redefinition():
    original = parse(
        {
            "@protected": True,
            "name": "urn:name",
            "other": {"@id": "urn:o", "@protected": False},
        }
    )
    repeated = parse({"name": "urn:name", "other": None}, active=original)
    assert repeated.terms["name"].protected
    assert repeated.terms["other"].iri is None
    with pytest.raises(JSONLDError) as caught:
        parse({"name": None}, active=repeated)
    assert caught.value.code == "protected term redefinition"
    with pytest.raises(JSONLDError) as caught:
        parse(None, active=repeated)
    assert caught.value.code == "invalid context nullification"
    changed = parse({"name": "urn:new"}, active=original, override_protected=True)
    assert changed.terms["name"].iri == "urn:new"


def test_containers_and_direction():
    active = parse(
        {
            "@vocab": "urn:v:",
            "byType": {"@container": ["@type", "@set"]},
            "graphs": {"@container": ["@graph", "@index", "@set"], "@index": "key"},
            "localized": {"@language": "DE", "@direction": None},
            "plain": {"@language": None},
            "@type": {"@container": "@set"},
        }
    )
    assert active.terms["byType"].type == "@id"
    assert active.terms["graphs"].container == {"@graph", "@index", "@set"}
    assert active.terms["graphs"].index == "key"
    assert active.terms["localized"].language == "de"
    assert active.terms["localized"].direction is None
    assert active.terms["plain"].language is None
    assert active.terms["plain"].direction is UNSET
    assert active.terms["@type"].iri == "@type"


@pytest.mark.parametrize(
    "local,code",
    [
        (True, "invalid local context"),
        ({"@version": 1}, "invalid @version value"),
        ({"@base": 1}, "invalid base IRI"),
        ([{"@base": None}, {"@base": "relative"}], "invalid base IRI"),
        ({"@vocab": []}, "invalid vocab mapping"),
        ({"@language": 1}, "invalid default language"),
        ({"@direction": "up"}, "invalid base direction"),
        ({"@protected": "yes"}, "invalid @protected value"),
        ({"@propagate": 1}, "invalid @propagate value"),
        ({"@id": {}}, "keyword redefinition"),
        ({"@type": {"@container": "@list"}}, "keyword redefinition"),
        ({"": "urn:x"}, "invalid term definition"),
        ({"x": "y", "y": "x"}, "cyclic IRI mapping"),
        ({"x": "x:term"}, "cyclic IRI mapping"),
        ({"x": "@context"}, "invalid keyword alias"),
        ({"x": "unmapped"}, "invalid IRI mapping"),
        ({"x": {"@reverse": "urn:x", "@id": "urn:x"}}, "invalid reverse property"),
        (
            {"x": {"@reverse": "urn:x", "@container": "@list"}},
            "invalid reverse property",
        ),
        ({"ex:x": "ex:y"}, "invalid IRI mapping"),
        ({"x": {"@id": "urn:x", "@type": "_:b"}}, "invalid type mapping"),
        ({"x": {"@id": "urn:x", "@language": []}}, "invalid language mapping"),
        ({"x": {"@id": "urn:x", "@direction": []}}, "invalid base direction"),
        ({"x": {"@id": "urn:x", "@protected": None}}, "invalid @protected value"),
        ({"x": {"@id": "urn:x", "@nest": "@list"}}, "invalid @nest value"),
        ({"x": {"@id": "@id", "@prefix": True}}, "invalid term definition"),
        ({"x": {"@id": "urn:x", "@prefix": 1}}, "invalid @prefix value"),
        ({"x": {"@id": "urn:x", "extra": True}}, "invalid term definition"),
        ({"x": {"@id": "urn:x", "@index": "urn:y"}}, "invalid term definition"),
        (
            {"x": {"@id": "urn:x", "@container": "@type", "@type": "urn:t"}},
            "invalid type mapping",
        ),
    ],
)
def test_invalid_context(local, code):
    with pytest.raises(JSONLDError) as caught:
        parse(local)
    assert caught.value.code == code


@pytest.mark.parametrize(
    "container",
    [
        ["@list", "@set"],
        ["@graph", "@type"],
        ["@id", "@index"],
        ["@set", "@set"],
        [],
        [[]],
        {},
        None,
    ],
)
def test_invalid_container(container):
    with pytest.raises(JSONLDError) as caught:
        parse({"x": {"@id": "urn:x", "@container": container}})
    assert caught.value.code == "invalid container mapping"


@pytest.mark.parametrize(
    "local,code",
    [
        ({"@version": 1.1}, "processing mode conflict"),
        ({"@vocab": "term"}, "invalid vocab mapping"),
        ({"@direction": None}, "invalid context entry"),
        ({"@propagate": True}, "invalid context entry"),
        ({"@type": {"@container": "@set"}}, "keyword redefinition"),
        ({"@import": "urn:x"}, "invalid context entry"),
        ({"x": {"@id": "urn:x", "@type": "@json"}}, "invalid type mapping"),
        ({"x": {"@id": "urn:x", "@prefix": False}}, "invalid term definition"),
        ({"x": {"@id": "urn:x", "@container": "@type"}}, "invalid container mapping"),
        ({"x": {"@id": "urn:x", "@container": ["@set"]}}, "invalid container mapping"),
    ],
)
def test_legacy_mode(local, code):
    with pytest.raises(JSONLDError) as caught:
        parse(local, state=ParseState({"processingMode": "json-ld-1.0"}))
    assert caught.value.code == code


def test_scoped_context_propagation():
    state = ParseState()
    active = parse(
        {
            "p": {"@id": "urn:p", "@context": {"@propagate": False, "x": "urn:new"}},
            "x": {"@id": "urn:old", "@protected": True},
            "q": {"@id": "urn:q", "@context": None},
        },
        state=state,
    )
    scoped = apply_scoped(active, active.terms["p"], state, override_protected=True)
    assert scoped.previous is active
    assert scoped.terms["x"].iri == "urn:new"
    assert active.terms["x"].iri == "urn:old"
    reset = apply_scoped(
        active, active.terms["q"], state, override_protected=True, propagate=False
    )
    assert not reset.terms
    assert reset.previous.terms["x"].iri == "urn:old"
    assert parse({"@propagate": True}, active=active, propagate=False).previous is None


def test_invalid_unused_scope():
    with pytest.raises(JSONLDError) as caught:
        parse({"x": {"@id": "urn:x", "@context": {"bad": {"@id": 42}}}})
    assert caught.value.code == "invalid scoped context"
    assert caught.value.location.pointer == "/@context/x/@context/bad/@id"


def file_loader(url, options):
    parts = urlsplit(url)
    if parts.scheme != "file":
        raise ValueError("Expected file URL")
    return {"documentUrl": url, "document": Path(unquote(parts.path)).read_bytes()}


def test_context_reference_locations_are_resolved_only_for_diagnostics(tmp_path):
    source = tmp_path / "context"
    source.write_text('{"@context":{"p":"urn:p"}}')
    doc = decode('[{"@context":"context"},\r\n {"@context":"context"}]', "input")
    state = ParseState(document_loader=file_loader)
    active = Context(base=(tmp_path / "input").as_uri())
    for i, obj in enumerate(doc.value):
        result = process_context(
            active, obj["@context"], state, (i, "@context"), document=doc
        )
        assert result.terms["p"].iri == "urn:p"
    # A successful parse should never build the token index, even on a cache miss.
    assert "_positions" not in vars(doc)

    protected = parse({"p": {"@id": "urn:other", "@protected": True}}, active=active)
    with pytest.raises(JSONLDError) as caught:
        process_context(
            protected, doc.value[1]["@context"], state, (1, "@context"), document=doc
        )
    error = caught.value
    assert error.code == "protected term redefinition"
    assert error.location.name == source.as_uri()
    assert error.referring_location == Location("input", "/1/@context", 2, 14, 39)


def test_nested_import_origin(tmp_path):
    remote = tmp_path / "remote"
    source = tmp_path / "source"
    remote.write_text('{"@context":{"@import":"source"}}')
    source.write_text('{"@context":{"x":{"@id":42}}}')
    with pytest.raises(JSONLDError) as caught:
        parse(remote.as_uri(), state=ParseState(document_loader=file_loader))
    error = caught.value
    assert error.code == "invalid IRI mapping"
    assert (error.location.name, error.location.pointer) == (
        source.as_uri(),
        "/@context/x/@id",
    )
    assert (error.location.line, error.location.column) == (1, 25)
    assert error.referring_location.name == remote.as_uri()
    assert error.referring_location.pointer == "/@context/@import"


def test_import_merges_locally_without_modifying_cache(tmp_path):
    source = tmp_path / "source"
    source.write_text('{"@context":{"x":"urn:x","y":"x"}}')
    state = ParseState(document_loader=file_loader)
    active = parse({"@import": source.as_uri(), "x": "urn:local"}, state=state)
    assert active.terms["y"].iri == "urn:local"
    assert parse(source.as_uri(), state=state).terms["y"].iri == "urn:x"


def test_remote_scope_base_and_reference(tmp_path):
    source = tmp_path / "source"
    source.write_text(
        '{"@context":{"@base":"urn:ignored","p":{"@id":"urn:p","@context":"local"}}}'
    )
    (tmp_path / "local").write_text('{"@context":{"x":"urn:x"}}')
    state = ParseState(document_loader=file_loader)
    active = parse(source.as_uri(), state=state)
    assert active.base == "https://example.org/doc"
    assert apply_scoped(active, active.terms["p"], state).terms["x"].iri == "urn:x"


def test_scoped_import_retains_definition_origin(tmp_path):
    source = tmp_path / "source"
    source.write_text('{"@context":{"T":{"@id":"urn:T","@context":{"x":"urn:x"}}}}')
    state = ParseState(document_loader=file_loader)
    active = parse(
        {"@import": source.as_uri(), "x": {"@protected": True, "@id": "urn:y"}},
        state=state,
    )
    with pytest.raises(JSONLDError) as caught:
        apply_scoped(active, active.terms["T"], state, propagate=False)
    error = caught.value
    assert error.code == "protected term redefinition"
    assert error.location.name == source.as_uri()
    assert error.location.pointer == "/@context/T/@context/x"
    assert error.referring_location.pointer == "/@context/@import"


def test_remote_access_disabled():
    for local in [
        "remote",
        {"@import": "remote"},
        {"x": {"@id": "urn:x", "@context": "remote"}},
    ]:
        with pytest.raises(RemoteContextsDisabledError) as caught:
            parse(local)
        assert caught.value.url == "https://example.org/remote"


@pytest.mark.parametrize(
    "body,code",
    [
        ("{}", "invalid remote context"),
        ("false", "invalid remote context"),
        ('{"@context":[]}', "invalid remote context"),
        ('{"@context":{"@import":"other"}}', "invalid context entry"),
        ("{", "loading remote context failed"),
    ],
)
def test_invalid_import(tmp_path, body, code):
    source = tmp_path / "source"
    source.write_text(body)
    with pytest.raises(JSONLDError) as caught:
        parse(
            {"@import": source.as_uri()}, state=ParseState(document_loader=file_loader)
        )
    assert caught.value.code == code
    assert caught.value.location.name == source.as_uri()
    assert caught.value.referring_location.pointer == "/@context/@import"


def test_remote_recursion_and_recursive_scope(tmp_path):
    source = tmp_path / "source"
    source.write_text('{"@context":"source"}')
    for mode, code in [
        ("json-ld-1.0", "recursive context inclusion"),
        ("json-ld-1.1", "context overflow"),
    ]:
        state = ParseState({"processingMode": mode}, file_loader)
        with pytest.raises(JSONLDError) as caught:
            parse(source.as_uri(), state=state)
        assert caught.value.code == code
    source.write_text('{"@context":{"x":{"@id":"urn:x","@context":"source"}}}')
    active = parse(source.as_uri(), state=ParseState(document_loader=file_loader))
    assert active.terms["x"].iri == "urn:x"


def test_legacy_iri_shaped_terms():
    legacy = ParseState({"processingMode": "json-ld-1.0"})
    active = parse({"ex:old": "ex:new", "ex": {"@id": "urn:ex:"}}, state=legacy)
    assert active.terms["ex:old"].iri == "urn:ex:new"


def test_reverse_index_and_scope():
    active = parse(
        {
            "statement": {
                "@reverse": "urn:subject",
                "@container": "@index",
                "@index": "key",
                "@context": {"name": "urn:name"},
            },
            "key": "urn:k",
        }
    )
    term = active.terms["statement"]
    assert term.index == "key"
    assert apply_scoped(active, term, ParseState()).terms["name"].iri == "urn:name"


@pytest.mark.parametrize(
    "value", ["urn:test bad", "https://example.org/<invalid>", "urn:test\n"]
)
def test_invalid_absolute_iri(value):
    with pytest.raises(JSONLDError) as caught:
        parse({"x": {"@id": "urn:x", "@type": value}})
    assert caught.value.code == "invalid type mapping"


def test_invalid_base_reference():
    with pytest.raises(JSONLDError) as caught:
        parse({"@base": "bad path/"})
    assert caught.value.code == "invalid base IRI"


def test_remote_context_limit_applies_across_array(tmp_path):
    references = []
    for index in range(33):
        path = tmp_path / str(index)
        path.write_text('{"@context":{}}')
        references.append(path.as_uri())
    with pytest.raises(JSONLDError) as caught:
        parse(references, state=ParseState(document_loader=file_loader))
    assert caught.value.code == "context overflow"
    assert caught.value.location.pointer == "/@context/32"


def test_deep_term_dependencies():
    local = {f"term{i}": f"term{i + 1}" for i in range(1500)}
    local["term1500"] = "urn:end"
    if sys.implementation.name == "graalpy":
        active = parse(local)
        assert {name: term.iri for name, term in active.terms.items()} == dict.fromkeys(
            local, "urn:end"
        )
        return
    with pytest.raises(JSONLDError) as caught:
        parse(local)
    assert caught.value.code == "context overflow"
    assert caught.value.location.pointer.startswith("/@context/term")
