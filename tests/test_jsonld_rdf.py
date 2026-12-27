"""Exercise native node maps and RDF dataset construction."""

import pytest
import sys

from pymantic.compare import isomorphic
from pymantic.parsers import nquads_parser
from pymantic.primitives import (
    RDF,
    XSD,
    BlankNode,
    Dataset,
    Literal,
    NamedNode,
    Quad,
    RDFEnvironment,
)
from tests.w3c.jsonld.manifests import cases

pytest.importorskip("jiter")

from pymantic.parsers._jsonld.expand import expand  # noqa: E402
from pymantic.parsers._jsonld.loading import ParseState  # noqa: E402
from pymantic.parsers._jsonld.nodes import node_map  # noqa: E402
from pymantic.parsers._jsonld.parser import JSONLDParser  # noqa: E402
from pymantic.parsers._jsonld.rdf import to_rdf  # noqa: E402
from pymantic.parsers._jsonld.source import (  # noqa: E402
    Document,
    JSONLDError,
    Location,
    decode,
)
from tests.w3c.jsonld.runner import prepare  # noqa: E402


def convert(expanded, **options):
    state = ParseState(options)
    return to_rdf(node_map(expanded, state), RDFEnvironment(), state)


def test_graph_identity():
    node = {"@id": "_:g", "urn:p": [{"@id": "urn:o"}]}
    expanded = [{"@id": "_:g", "@graph": [node]}]
    (first,) = convert(expanded)
    (second,) = convert(expanded)
    assert isinstance(first.graph, BlankNode)
    assert first.graph == first.subject
    assert second.graph == second.subject
    assert first.graph != second.graph


def test_generalized_edges_share_labels_without_anonymous_collisions():
    node = {
        "@id": "_:b0",
        "@type": ["_:b0"],
        "@reverse": {"_:b0": [{"@id": "_:b0"}]},
        "_:b0": [{"urn:p": [{"@id": "_:b0"}]}],
    }
    typed, forward = sorted(convert([node]), key=lambda q: str(q.predicate))
    assert typed.predicate == RDF("type")
    assert typed.subject == typed.object == forward.object
    assert forward.subject != typed.subject
    quads = list(convert([node], produceGeneralizedRdf=True))
    (typed,) = [q for q in quads if q.predicate == RDF("type")]
    s = typed.subject
    (other,) = [q.subject for q in quads if q.predicate == "urn:p"]
    assert set(quads) == {
        Quad(s, RDF("type"), s, None),
        Quad(other, NamedNode("urn:p"), s, None),
        Quad(s, s, s, None),
        Quad(s, s, other, None),
    }


def test_merge_included_and_reverse_edges_per_graph():
    node = {
        "@id": "urn:a",
        "@index": "one",
        "@included": [{"@id": "urn:b", "urn:p": [{"@id": "urn:a"}]}],
        "@reverse": {"urn:p": [{"@id": "urn:b", "@type": ["urn:T"]}]},
    }
    other = {"@id": "urn:a", "@index": "two", "urn:q": [{"@id": "urn:a"}]}
    nodes = node_map([node, {"@id": "urn:g", "@graph": [other]}], ParseState())
    assert nodes["@default"]["urn:b"] == {
        "@id": "urn:b",
        "urn:p": [{"@id": "urn:a"}],
        "@type": ["urn:T"],
    }
    assert nodes["urn:g"]["urn:a"] == other
    assert "urn:q" not in nodes["@default"]["urn:a"]


def test_conflicting_index_points_to_second_occurrence():
    doc = decode('[{"@id":"urn:x","@index":"a"},\n{"@id":"urn:x","@index":"b"}]')
    state = ParseState()
    state.origins[id(doc.value[1]), "@index"] = doc, (1, "@index")
    with pytest.raises(JSONLDError) as error:
        node_map(doc.value, state)
    assert error.value.code == "conflicting indexes"
    assert error.value.location == doc.locate((1, "@index"))


def test_list_preserves_duplicates_and_omits_only_invalid_first():
    values = [{"@list": [{"@id": "relative"}, {"@id": "urn:b"}, {"@id": "urn:b"}]}]
    actual = convert([{"@id": "urn:a", "urn:p": values}])
    expected = nquads_parser.parse_string(f"""<urn:a> <urn:p> _:a .
        _:a <{RDF('rest')}> _:b .
        _:b <{RDF('first')}> <urn:b> .
        _:b <{RDF('rest')}> _:c .
        _:c <{RDF('first')}> <urn:b> .
        _:c <{RDF('rest')}> <{RDF('nil')}> .
        """)
    assert isomorphic(actual, expected)


def test_native_lexical_forms():
    values = [{"@value": v} for v in (True, False, 1, -0.0, 1e21, -0.0012, 123.5)]
    values.extend(
        [
            {"@value": -0.0, "@type": str(XSD("double"))},
            {"@value": 9, "@type": str(XSD("double"))},
            {"@value": 2.5, "@type": "urn:custom"},
            {"@value": "01", "@type": str(XSD("integer"))},
        ]
    )
    assert {q.object for q in convert([{"urn:p": values}])} == {
        Literal("true", datatype=XSD("boolean")),
        Literal("false", datatype=XSD("boolean")),
        Literal("0", datatype=XSD("integer")),
        Literal("1", datatype=XSD("integer")),
        Literal("1.0E21", datatype=XSD("double")),
        Literal("-1.2E-3", datatype=XSD("double")),
        Literal("1.235E2", datatype=XSD("double")),
        Literal("0.0E0", datatype=XSD("double")),
        Literal("9.0E0", datatype=XSD("double")),
        Literal("2.5E0", datatype=NamedNode("urn:custom")),
        Literal("01", datatype=XSD("integer")),
    }


def test_canonical_json_distinguishes_nested_booleans_and_numbers():
    values = [
        {"@type": "@json", "@value": {"\ue000": v, "😀": [1e-7, -0.0, None]}}
        for v in (True, 1)
    ]
    assert {q.object for q in convert([{"urn:p": values}])} == {
        Literal('{"😀":[1e-7,0,null],"\ue000":true}', datatype=RDF("JSON")),
        Literal('{"😀":[1e-7,0,null],"\ue000":1}', datatype=RDF("JSON")),
    }


def test_invalid_json_literal_has_location():
    doc = decode('[{"urn:p":[{"@type":"@json","@value":12345678901234567890}]}]')
    state = ParseState()
    value = doc.value[0]["urn:p"][0]
    state.origins[id(value)] = doc, (0, "urn:p", 0)
    with pytest.raises(JSONLDError) as error:
        to_rdf(node_map(doc.value, state), RDFEnvironment(), state)
    assert error.value.code == "invalid JSON literal"
    assert error.value.location == doc.locate((0, "urn:p", 0))


def test_deep_json_merge_error_points_to_value():
    nested = 1
    for _ in range(sys.getrecursionlimit() * 2 // 3):
        nested = [nested]
    with pytest.raises(JSONLDError) as error:
        JSONLDParser().parse_json({"urn:p": {"@type": "@json", "@value": nested}})
    assert error.value.code == "invalid JSON literal"
    assert error.value.location.pointer == "/urn:p/@value"


def test_deep_json_canonicalization_in_list():
    # List entries bypass duplicate elimination and reach the canonicalizer.
    nested = 1
    depth = 1000 if sys.implementation.name == "graalpy" else sys.getrecursionlimit()
    for _ in range(depth):
        nested = [nested]
    item = {"@type": "@json", "@value": nested}
    doc = Document({"urn:p": {"@list": [item]}})
    state = ParseState()
    if sys.implementation.name == "graalpy":
        quads = to_rdf(node_map(expand(doc, state), state), RDFEnvironment(), state)
        (link,) = [q for q in quads if q.predicate == "urn:p"]
        assert isinstance(link.subject, BlankNode)
        assert isinstance(link.object, BlankNode)
        assert link.subject != link.object
        assert link.graph is None
        literal = Literal("[" * depth + "1" + "]" * depth, datatype=RDF("JSON"))
        assert set(quads) == {
            link,
            Quad(link.object, RDF("first"), literal, None),
            Quad(link.object, RDF("rest"), RDF("nil"), None),
        }
        return
    with pytest.raises(JSONLDError) as error:
        to_rdf(node_map(expand(doc, state), state), RDFEnvironment(), state)
    assert error.value.code == "invalid JSON literal"
    assert error.value.location.pointer == "/urn:p/@list/0/@value"


def test_integer_exceeding_double_range():
    with pytest.raises(JSONLDError) as error:
        convert([{"urn:p": [{"@value": 10**400}]}])
    assert error.value.code == "invalid typed value"
    assert error.value.location.pointer is None


@pytest.mark.parametrize(
    "mode, expected",
    [
        (None, Literal("hello", language="en")),
        ("rdf12", Literal("hello", language="en", direction="ltr")),
        (
            "i18n-datatype",
            Literal("hello", datatype=NamedNode("https://www.w3.org/ns/i18n#en_ltr")),
        ),
    ],
)
def test_direction_modes(mode, expected):
    value = {"@value": "hello", "@language": "EN", "@direction": "ltr"}
    (quad,) = convert([{"urn:p": [value]}], rdfDirection=mode)
    assert quad.object == expected


def test_compound_literals_merge_duplicate_values_in_the_named_graph():
    value = {"@value": "hello", "@language": "EN", "@direction": "ltr"}
    node = {"@id": "urn:s", "urn:p": [value, value.copy()]}
    actual = convert(
        [{"@id": "urn:g", "@graph": [node]}], rdfDirection="compound-literal"
    )
    expected = nquads_parser.parse_string(f"""<urn:s> <urn:p> _:x <urn:g> .
        _:x <{RDF('value')}> "hello" <urn:g> .
        _:x <{RDF('language')}> "en" <urn:g> .
        _:x <{RDF('direction')}> "ltr" <urn:g> .
        """)
    assert isomorphic(actual, expected)


def test_rdf12_error_after_node_merge():
    doc = decode(
        '[{"@id":"urn:x"},\n{"@id":"urn:x","urn:p":[{"@value":"a","@direction":"ltr"}]}]'
    )
    state = ParseState({"rdfDirection": "rdf12"})
    value = doc.value[1]["urn:p"][0]
    state.origins[id(value), "@direction"] = doc, (1, "urn:p", 0, "@direction")
    with pytest.raises(JSONLDError) as error:
        to_rdf(node_map(doc.value, state), RDFEnvironment(), state)
    assert error.value.code == "invalid language-tagged value"
    assert error.value.location == doc.locate((1, "urn:p", 0, "@direction"))


def test_malformed_terms_are_dropped_individually():
    node = {
        "@id": "urn:x",
        "relative": [{"@id": "urn:y"}],
        "urn:p": [
            {"@id": "urn:bad%2"},
            {"@id": "http://bad:port"},
            {"@id": "http://[1234:5678]/"},
            {"@id": "urn:private\ue000"},
            {"@id": "urn:bad #"},
            {"@value": "bad", "@type": "relative"},
            {"@value": "bad", "@type": str(RDF("langString"))},
            {"@value": "bad", "@language": "aa-123456789"},
            {"@value": "good", "@language": "en-GB"},
            {"@id": "https://[::1]/?\ue000"},
        ],
    }
    assert {q.object for q in convert([node])} == {
        Literal("good", language="en-GB"),
        NamedNode("https://[::1]/?\ue000"),
    }


@pytest.mark.parametrize(
    "keyword, code",
    [
        ("@index", "conflicting indexes"),
        ("@direction", "invalid language-tagged value"),
    ],
)
def test_original_aliased_location(keyword, code):
    second = (
        '"alias":"two"'
        if keyword == "@index"
        else '"urn:p":{"@value":"v","alias":"rtl"}'
    )
    text = (
        '{"@context":{"alias":"' + keyword + '"},"@graph":['
        '{"@id":"urn:x","@index":"one"},\n{"@id":"urn:x",' + second + "}]}"
    )
    doc = decode(text, "alias.jsonld")
    state = ParseState({"rdfDirection": "rdf12"})
    with pytest.raises(JSONLDError) as error:
        to_rdf(node_map(expand(doc, state), state), RDFEnvironment(), state)
    assert error.value.code == code
    pointer = "/@graph/1/alias" if keyword == "@index" else "/@graph/1/urn:p/alias"
    offset = text.rindex(":") + 1
    assert error.value.location == Location(
        "alias.jsonld", pointer, 2, offset - text.index("\n"), offset
    )


def generalized_dataset(case):
    # These two upstream fixtures use blank predicates outside N-Quads grammar.
    env = RDFEnvironment()
    b0, b1, b2, b3 = (BlankNode() for _ in range(4))
    if case.id == "toRdf-manifest#te075":
        return env.createDataset(
            Quad(
                NamedNode("ex:node1"), predicate, Literal("blank node property 1"), None
            )
            for predicate in (b1, b2)
        )
    assert case.id == "toRdf-manifest#t0118"
    return env.createDataset(
        [
            Quad(b0, RDF("type"), b0, None),
            Quad(b0, b0, Literal("plain value"), None),
            Quad(
                b0,
                b0,
                NamedNode("https://w3c.github.io/json-ld-api/tests/toRdf/relativeIri"),
                None,
            ),
            *(Quad(b0, b0, obj, None) for obj in (b0, b1, b2, b3)),
            Quad(b1, b0, Literal("term"), None),
            Quad(b2, b0, Literal("termId"), None),
        ]
    )


@pytest.mark.parametrize(
    "case",
    [c for group in ("toRdf", "html") for c in cases(group) if c.algorithm == "toRdf"],
    ids=lambda case: case.id,
)
def test_w3c_to_rdf(case):
    def evaluate():
        doc, state = prepare(case)
        return to_rdf(node_map(expand(doc, state), state), RDFEnvironment(), state)

    if case.error_code is not None:
        with pytest.raises(JSONLDError) as error:
            evaluate()
        assert error.value.code == case.error_code
        return
    actual = evaluate()
    if "jld:PositiveSyntaxTest" in case.types:
        assert isinstance(actual, Dataset)
        return
    if case.requires == "GeneralizedRdf":
        expected = generalized_dataset(case)
    else:
        expected = nquads_parser.parse_string(case.expected_path.read_bytes())
    assert isomorphic(actual, expected), (case.name, list(actual), list(expected))
