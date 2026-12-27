"""Check the Resource examples using small, self-contained RDF documents."""

import pytest

from pymantic.examples import NodeShape, Observation, OwlClass
from pymantic.parsers import turtle_parser
from pymantic.primitives import Dataset, NamedNode
from pymantic.rdf import Resource


def test_node_shape():
    graph = turtle_parser.parse("""
        @prefix ex: <https://example.org/> .
        @prefix sh: <http://www.w3.org/ns/shacl#> .
        ex:S a sh:NodeShape ;
            sh:property [ sh:path ex:p ; sh:or ( [ sh:node ex:B ] [ sh:node ex:A ] ) ] ,
                        [ sh:path ex:q ] .
    """)
    (shape,) = NodeShape.in_graph(graph)
    assert type(Resource.classify(graph, shape.subject)) is Resource
    assert dict(shape.properties()) == {
        "https://example.org/p": ("https://example.org/B", "https://example.org/A"),
        "https://example.org/q": (),
    }


def test_observations():
    graph = turtle_parser.parse("""
        @prefix f: <http://hl7.org/fhir/> .
        [] a f:Observation ; f:status [ f:v "final" ] ;
            f:code [ f:coding ( [ f:code [ f:v "a" ] ] [ f:code [ f:v "b" ] ] ) ] .
        [] a f:Observation ; f:status [ f:v "unknown" ] .
        [] a f:Observation ; f:status [] ; f:code [ f:text [ f:v "free text" ] ] .
    """)
    assert sorted((o.status, o.codes()) for o in Observation.in_graph(graph)) == [
        ("", ()),
        ("final", ("a", "b")),
        ("unknown", ()),
    ]


def test_merged_observation():
    graph = turtle_parser.parse("""
        @prefix f: <http://hl7.org/fhir/> .
        <urn:obs> a f:Observation ; f:status [ f:v "preliminary" ] ;
            f:code [ f:coding ( [ f:code [ f:v "a" ] ] ) ] .
        <urn:obs> a f:Observation ; f:status [ f:v "final" ] ;
            f:code [ f:coding ( [ f:code [ f:v "b" ] ] ) ] .
    """)
    (observation,) = Observation.in_graph(graph)
    with pytest.raises(ValueError, match="more than one"):
        _ = observation.status
    with pytest.raises(ValueError, match="more than one"):
        observation.codes()


def test_observation_keeps_source_graph_for_reused_iri():
    dataset = Dataset()
    turtle_parser.parse(
        "<urn:default> a <http://hl7.org/fhir/Observation> .", dataset.graphs[0]
    )
    for name, status, code in (
        ("urn:first", "preliminary", "a"),
        ("urn:second", "final", "b"),
    ):
        graph = turtle_parser.parse(f"""
            @prefix f: <http://hl7.org/fhir/> .
            <urn:obs> a f:Observation ; f:status [ f:v "{status}" ] ;
                f:code [ f:coding ( [ f:code [ f:v "{code}" ] ] ) ] .
        """)
        dataset.add_graph(graph, named=NamedNode(name))
    assert [
        (o.graph.uri, o.subject, o.status, o.codes())
        for o in Observation.in_dataset(dataset)
    ] == [
        (None, "urn:default", "", ()),
        ("urn:first", "urn:obs", "preliminary", ("a",)),
        ("urn:second", "urn:obs", "final", ("b",)),
    ]


def test_named_parents_and_labels():
    graph = turtle_parser.parse("""
        @prefix ex: <https://example.org/> .
        @prefix owl: <http://www.w3.org/2002/07/owl#> .
        @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
        ex:C a owl:Class ; rdfs:label "Sea"@en, "Mer"@fr ;
            rdfs:subClassOf ex:P, [ a owl:Restriction ] .
    """)
    (cls,) = OwlClass.in_graph(graph)
    assert cls.labels() == ("Mer", "Sea")
    assert cls.parents() == ("https://example.org/P",)


def test_cross_system_pairs_follow_list_links_within_one_graph():
    from pymantic.examples import Coding

    dataset = Dataset()
    for name, code in (("urn:first", "A"), ("urn:second", "B")):
        graph = turtle_parser.parse(f"""
            @prefix f: <http://hl7.org/fhir/> .
            @prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
            <urn:item> f:coding (
                [ f:code [ f:v "missing system" ] ]
                [ f:system [ f:v "urn:x" ] ; f:code [ f:v "1" ] ]
                [ f:system [ f:v "urn:x" ] ; f:code [ f:v "2" ] ]
                [ f:system [ f:v "urn:y"^^xsd:anyURI ] ; f:code [ f:v "{code}" ] ]
                [ f:system [ f:v "urn:y" ] ; f:code [ f:v "{code}" ] ]
                [ f:system [ f:v "urn:z" ] ]
            ) .
            <urn:other> f:coding ( [ f:system [ f:v "urn:z" ] ; f:code [ f:v "3" ] ] ) .
            <urn:unrelated> f:other (
                [ f:system [ f:v "urn:x" ] ; f:code [ f:v "4" ] ]
                [ f:system [ f:v "urn:y" ] ; f:code [ f:v "5" ] ]
            ) .
        """)
        dataset.add_graph(graph, named=NamedNode(name))
    assert sorted(Coding.pairs_in_dataset(dataset)) == [
        (source, "urn:item", ("urn:x", value), ("urn:y", code))
        for source, code in (("urn:first", "A"), ("urn:second", "B"))
        for value in ("1", "2")
    ]
