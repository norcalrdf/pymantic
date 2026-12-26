"""JSON-LD expansion with original source locations."""

import json
import pytest

pytest.importorskip("jiter")

from pymantic.parsers._jsonld.expand import expand  # noqa: E402
from pymantic.parsers._jsonld.loading import ParseState  # noqa: E402
from pymantic.parsers._jsonld.source import JSONLDError, decode  # noqa: E402
from tests.w3c.jsonld.manifests import cases  # noqa: E402
from tests.w3c.jsonld.runner import comparable, prepare  # noqa: E402


def test_aliased_id():
    doc = decode('{"@context":{"id":"@id"},"@graph":[{"id":"urn:x"},{"id":1}]}')
    with pytest.raises(JSONLDError) as caught:
        expand(doc, ParseState())
    assert caught.value.code == "invalid @id value"
    assert caught.value.location.pointer == "/@graph/1/id"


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


def test_invalid_wrapped_expansion_context_reports_its_own_path():
    state = ParseState({"expandContext": {"@context": {"id": {"@id": 3}}}})
    with pytest.raises(JSONLDError) as caught:
        expand(decode('{"id":"urn:item"}'), state)
    assert caught.value.code == "invalid IRI mapping"
    assert caught.value.location.pointer == "/@context/id/@id"


def test_nested_types_use_nesting_terms_vocabulary():
    doc = decode(
        '{"@context":{"@vocab":"urn:outer:",'
        '"nest":{"@id":"@nest","@context":{"@vocab":"urn:inner:"}}},'
        '"nest":{"@type":"Thing"}}'
    )
    assert expand(doc, ParseState()) == [{"@type": ["urn:inner:Thing"]}]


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


def test_legacy_ignores_new_keywords_and_reserved_types():
    doc = decode(
        '{"@type":"@future","@nest":{"urn:ignored":1},'
        '"@included":{"urn:ignored":2},"urn:p":"kept"}'
    )
    assert expand(doc, ParseState({"processingMode": "json-ld-1.0"})) == [
        {"urn:p": [{"@value": "kept"}]}
    ]
