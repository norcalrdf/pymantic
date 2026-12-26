"""JSON-LD expansion with original source locations."""

import json
import pytest
import sys

from pymantic.primitives import BlankNode, Literal, NamedNode, Quad

pytest.importorskip("jiter")

from pymantic.parsers._jsonld.expand import expand  # noqa: E402
from pymantic.parsers._jsonld.loading import ParseState  # noqa: E402
from pymantic.parsers._jsonld.parser import JSONLDParser  # noqa: E402
from pymantic.parsers._jsonld.schemaorg import SchemaOrg  # noqa: E402
from pymantic.parsers._jsonld.source import JSONLDError, decode  # noqa: E402
from tests.w3c.jsonld.manifests import cases  # noqa: E402
from tests.w3c.jsonld.runner import comparable, prepare  # noqa: E402


def test_aliased_id():
    doc = decode('{"@context":{"id":"@id"},"@graph":[{"id":"urn:x"},{"id":1}]}')
    with pytest.raises(JSONLDError) as caught:
        expand(doc, ParseState())
    assert caught.value.code == "invalid @id value"
    assert caught.value.location.pointer == "/@graph/1/id"


def test_discarded_value_cannot_supply_a_later_literals_origin():
    with pytest.raises(JSONLDError) as caught:
        JSONLDParser().parse_json({"urn:p": [{"@value": None}, 10**400]})
    assert caught.value.code == "invalid typed value"
    assert caught.value.location.pointer == "/urn:p/1"


def test_deep_nest_after_a_scalar_sibling():
    # CPython exhausts its stack inside @nest. GraalPy can process this depth.
    depth = (
        200 if sys.implementation.name == "graalpy" else sys.getrecursionlimit() // 5
    )
    nested = {}
    for _ in range(3 * depth):
        nested = {"@nest": nested}
    value = {"urn:sibling": "v", **nested}
    for _ in range(depth):
        value = {"urn:child": value}
    if sys.implementation.name == "graalpy":
        quads = JSONLDParser().parse_json(value)
        assert len(quads) == depth + 1
        assert len({q.subject for q in quads}) == depth + 1
        assert all(isinstance(q.subject, BlankNode) and q.graph is None for q in quads)
        (node,) = [q.subject for q in quads if q.predicate == "urn:sibling"]
        assert Quad(node, NamedNode("urn:sibling"), Literal("v"), None) in quads
        parents = {q.object: q.subject for q in quads if q.predicate == "urn:child"}
        for _ in range(depth):
            node = parents.pop(node)
        assert not parents
        return
    with pytest.raises(JSONLDError, match="nesting limit") as caught:
        JSONLDParser().parse_json(value)
    assert caught.value.code == "loading document failed"
    pointer = caught.value.location.pointer
    assert pointer.startswith("/urn:child" * depth + "/@nest")
    assert pointer.endswith("/@nest")


def test_aliases_keep_duplicate_occurrences_and_nested_paths():
    doc = decode(
        '{"@context":{"name":"urn:name","label":"urn:name","data":"@nest"},'
        '"name":"Ada","data":[{"label":["Ada","Grace"]}]}'
    )
    state = ParseState()
    (node,) = expand(doc, state)
    assert node == {
        "urn:name": [{"@value": "Ada"}, {"@value": "Ada"}, {"@value": "Grace"}]
    }
    assert [state.origins[id(v)] for v in node["urn:name"]] == [
        (doc, ("name",)),
        (doc, ("data", 0, "label", 0)),
        (doc, ("data", 0, "label", 1)),
    ]


def test_container_origins():
    doc = decode(
        '{"@context":{"@vocab":"urn:ex:",'
        '"names":{"@container":"@language"},'
        '"sources":{"@container":["@graph","@id"]},'
        '"steps":{"@container":"@list"}},'
        '"names":{"EN":[null,"Ada"]},'
        '"sources":{"urn:a":[{"p":1}]},'
        '"steps":[["a","b"],"c"]}'
    )
    state = ParseState()
    (node,) = expand(doc, state)
    (name,) = node["urn:ex:names"]
    (graph,) = node["urn:ex:sources"]
    (steps,) = node["urn:ex:steps"]
    assert name == {"@value": "Ada", "@language": "en"}
    assert graph == {"@id": "urn:a", "@graph": [{"urn:ex:p": [{"@value": 1}]}]}
    assert state.origins[id(name)] == (doc, ("names", "EN", 1))
    assert state.origins[id(graph)] == (doc, ("sources", "urn:a", 0))
    assert state.origins[id(steps)] == (doc, ("steps",))
    assert state.origins[id(steps["@list"][0])] == (doc, ("steps", 0))


def test_scoped_reverse_and_included_properties():
    doc = decode(
        '{"@context":{"name":"urn:name","parent":{"@reverse":"urn:child",'
        '"@context":{"name":"urn:family"}},"other":"@included"},'
        '"parent":{"name":"Mary"},"other":{"name":"Grace"},"name":"Ada"}'
    )
    assert expand(doc, ParseState()) == [
        {
            "@reverse": {"urn:child": [{"urn:family": [{"@value": "Mary"}]}]},
            "@included": [{"urn:name": [{"@value": "Grace"}]}],
            "urn:name": [{"@value": "Ada"}],
        }
    ]


@pytest.mark.parametrize(
    ("text", "code", "pointer"),
    [
        ('{"@type":["urn:a",3]}', "invalid type value", "/@type/1"),
        ('{"@direction":"auto"}', "invalid base direction", "/@direction"),
        ('{"@nest":[{"@value":2}]}', "invalid @nest value", "/@nest/0/@value"),
        (
            '{"@reverse":{"urn:p":[1]}}',
            "invalid reverse property value",
            "/@reverse/urn:p/0",
        ),
        ('{"@included":[{"urn:p":1},2]}', "invalid @included value", "/@included/1"),
        (
            '{"urn:p":{"@language":"en","@value":1}}',
            "invalid language-tagged value",
            "/urn:p/@value",
        ),
        ('{"@context":{"id":"@id"},"@id":"a","id":"b"}', "colliding keywords", "/id"),
    ],
)
def test_error_points_to_original_member(text, code, pointer):
    with pytest.raises(JSONLDError) as caught:
        expand(decode(text), ParseState())
    assert caught.value.code == code
    assert caught.value.location.pointer == pointer


@pytest.mark.parametrize(
    "case",
    [
        case
        for name in ("expand", "html")
        for case in cases(name)
        if case.algorithm == "expand"
    ],
    ids=lambda case: case.id,
)
def test_w3c_expansion(case):
    if case.error_code:
        with pytest.raises(JSONLDError) as caught:
            expand(*prepare(case))
        assert caught.value.code == case.error_code, case.name
    else:
        actual = expand(*prepare(case))
        expected = json.loads(case.expected_path.read_text("utf-8"))
        assert comparable(actual) == comparable(expected), case.name


def test_explicit_member_origins():
    doc = decode(
        '{"@context":{"key":"@index","dir":"@direction"},'
        '"key":"a","urn:p":{"dir":"ltr","@value":"Ada"}}'
    )
    state = ParseState()
    (node,) = expand(doc, state)
    assert state.origins[id(node), "@index"] == (doc, ("key",))
    assert state.origins[id(node["urn:p"][0]), "@direction"] == (doc, ("urn:p", "dir"))


def test_schema_uses_expanded_alias_and_preserves_explicit_datatypes():
    doc = decode(
        '{"@context":{"status":"http://schema.org/actionStatus",'
        '"typed":{"@id":"http://schema.org/actionStatus","@type":"urn:text"}},'
        '"status":["unknown","CompletedActionStatus"],"typed":"CompletedActionStatus"}'
    )
    state = ParseState()
    diagnostics = []
    state.schema = SchemaOrg(diagnostics)
    (node,) = expand(doc, state)
    assert node["http://schema.org/actionStatus"] == [
        {"@value": "unknown"},
        {"@id": "http://schema.org/CompletedActionStatus"},
        {"@type": "urn:text", "@value": "CompletedActionStatus"},
    ]
    (diagnostic,) = diagnostics
    assert diagnostic.code == "enum-iri"
    assert diagnostic.location.pointer == "/status/1"


def test_invalid_wrapped_expansion_context_reports_its_own_path():
    state = ParseState({"expandContext": {"@context": {"id": {"@id": 3}}}})
    with pytest.raises(JSONLDError) as caught:
        expand(decode('{"id":"urn:item"}'), state)
    assert caught.value.code == "invalid IRI mapping"
    assert caught.value.location.pointer == "/@context/id/@id"


def test_expansion_context_must_be_decoded_json():
    with pytest.raises(JSONLDError) as caught:
        JSONLDParser().parse_json({}, options={"expandContext": {3: "urn:s"}})
    assert caught.value.code == "loading document failed"
    assert caught.value.location.name == "expandContext"
    assert caught.value.location.pointer == ""


@pytest.mark.parametrize("mapping", ["@id", None])
def test_remapped_custom_index_requires_a_property_iri(mapping):
    doc = {
        "@context": [
            {
                "p": {"@id": "urn:p", "@container": "@index", "@index": "key"},
                "key": "urn:k",
            },
            {"key": mapping},
        ],
        "p": {"abc": {"@id": "urn:z"}},
    }
    with pytest.raises(JSONLDError) as caught:
        JSONLDParser().parse_json(doc)
    assert caught.value.code == "invalid term definition"
    assert caught.value.location.pointer == "/p/abc"


def test_nested_types_use_nesting_terms_vocabulary():
    doc = decode(
        '{"@context":{"@vocab":"urn:outer:",'
        '"nest":{"@id":"@nest","@context":{"@vocab":"urn:inner:"}}},'
        '"nest":{"@type":"Thing"}}'
    )
    assert expand(doc, ParseState()) == [{"@type": ["urn:inner:Thing"]}]


@pytest.mark.parametrize(
    ("container", "invalid"),
    [
        ("@id", "Ada"),
        ("@id", {"@value": "Ada"}),
        ("@type", {"@value": "Ada"}),
        ("@type", 42),
    ],
)
def test_node_map_cannot_turn_a_literal_into_a_reference(container, invalid):
    text = json.dumps(
        {
            "@context": {"p": {"@id": "urn:p", "@container": container}},
            "p": {"urn:key": [{"@id": "urn:valid"}, invalid]},
        }
    )
    with pytest.raises(JSONLDError) as caught:
        JSONLDParser().parse_string(text)
    assert caught.value.code == "invalid value object"
    at = caught.value.location
    assert at.pointer == "/p/urn:key/1"
    assert at.offset == text.index(json.dumps(invalid))


@pytest.mark.parametrize("container", ["@id", "@type"])
def test_node_map_cannot_add_node_properties_to_lists(container):
    text = json.dumps(
        {
            "@context": {"p": {"@id": "urn:p", "@container": container}},
            "p": {"urn:key": {"@list": ["Ada"]}},
        }
    )
    with pytest.raises(JSONLDError) as caught:
        JSONLDParser().parse_string(text)
    assert caught.value.code == "invalid set or list object"
    assert caught.value.location.pointer == "/p/urn:key"


@pytest.mark.parametrize("container", ["@id", "@type"])
def test_map_none_keys_do_not_inject_node_properties(container):
    doc = decode(
        json.dumps(
            {
                "@context": {
                    "p": {
                        "@id": "urn:p",
                        "@container": container,
                        "@context": {"none": "@none"},
                    }
                },
                "p": {"@none": {"@value": "Ada"}, "none": {"@value": "Grace"}},
            }
        )
    )
    assert expand(doc, ParseState()) == [
        {"urn:p": [{"@value": "Ada"}, {"@value": "Grace"}]}
    ]


def test_type_map_expands_keys_and_values_in_the_same_property_scope():
    doc = decode(
        '{"@context":{"@vocab":"https://outer/",'
        '"k":{"@id":"urn:k","@container":"@type",'
        '"@context":{"@vocab":"local/",'
        '"Special":{"@id":"urn:special","@context":{"a":"urn:label"}}}}},'
        '"k":{"Special":{"a":"A"},"Foo":{"a":"B"}},"a":"C"}'
    )
    assert expand(doc, ParseState()) == [
        {
            "urn:k": [
                {"@type": ["urn:special"], "urn:label": [{"@value": "A"}]},
                {
                    "@type": ["https://outer/local/Foo"],
                    "https://outer/local/a": [{"@value": "B"}],
                },
            ],
            "https://outer/a": [{"@value": "C"}],
        }
    ]


def test_type_map_string_references_use_the_scoped_vocabulary_once():
    doc = decode(
        '{"@context":{"@vocab":"https://outer/",'
        '"k":{"@container":"@type","@type":"@vocab","@context":{"@vocab":"local/"}}},'
        '"k":{"Person":"Ada"}}'
    )
    assert expand(doc, ParseState()) == [
        {
            "https://outer/k": [
                {
                    "@type": ["https://outer/local/Person"],
                    "@id": "https://outer/local/Ada",
                }
            ]
        }
    ]


def test_implicit_member_origins():
    doc = decode(
        '{"@context":{"@direction":"rtl","labels":{"@id":"urn:p","@container":"@index"}},'
        '"labels":{"primary":["one","two"]}}'
    )
    state = ParseState()
    (node,) = expand(doc, state)
    item = node["urn:p"][1]
    assert state.origins[id(item), "@index"] == (doc, ("labels", "primary"))
    assert state.origins[id(item), "@direction"] == (doc, ("labels", "primary", 1))


def test_conflicting_generated_index_points_at_the_key():
    text = (
        '{"@context":{"p":{"@id":"urn:p","@container":"@index"}},'
        '"p":{"a":{"@id":"urn:x"},"b":{"@id":"urn:x"}}}'
    )
    with pytest.raises(JSONLDError) as caught:
        JSONLDParser().parse_string(text)
    assert caught.value.code == "conflicting indexes"
    assert caught.value.location.pointer == "/p/b"
    assert caught.value.location.offset == text.index('"b"')


def test_direction_error_on_custom_index_points_at_the_key():
    text = (
        '{"@context":{"p":{"@id":"urn:p","@container":"@index","@index":"key"},'
        '"key":{"@id":"urn:key","@direction":"rtl"}},"p":{"abc":{"@id":"urn:x"}}}'
    )
    with pytest.raises(JSONLDError) as caught:
        JSONLDParser().parse_string(text, options={"rdfDirection": "rdf12"})
    assert caught.value.code == "invalid language-tagged value"
    assert caught.value.location.pointer == "/p/abc"
    assert caught.value.location.offset == text.index('"abc"')


def test_schema_coercion_on_custom_index_points_at_the_key():
    text = (
        '{"@context":{"p":{"@id":"urn:p","@container":"@index","@index":"key"},'
        '"key":"http://schema.org/actionStatus"},'
        '"p":{"CompletedActionStatus":{"@id":"urn:x"}}}'
    )
    diagnostics = []
    JSONLDParser(mode="schema.org").parse_string(text, diagnostics=diagnostics)
    (diagnostic,) = diagnostics
    assert diagnostic.code == "enum-iri"
    assert diagnostic.location.pointer == "/p/CompletedActionStatus"
    assert diagnostic.location.offset == text.index('"CompletedActionStatus"')


def test_legacy_ignores_new_keywords_and_reserved_types():
    doc = decode(
        '{"@type":"@future","@nest":{"urn:ignored":1},'
        '"@included":{"urn:ignored":2},"urn:p":"kept"}'
    )
    assert expand(doc, ParseState({"processingMode": "json-ld-1.0"})) == [
        {"urn:p": [{"@value": "kept"}]}
    ]
