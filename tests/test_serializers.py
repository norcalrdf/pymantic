import functools
from io import StringIO
import pathlib
import pytest
import random

from pymantic.parsers import ntriples_parser
from pymantic.primitives import Graph, NamedNode, Triple
from pymantic.serializers import serialize_ntriples


def test_parse_ntriples_named_nodes():
    test_ntriples = """<http://example.com/objects/1> <http://example.com/predicates/1> <http://example.com/objects/2> .
<http://example.com/objects/2> <http://example.com/predicates/2> <http://example.com/objects/1> .
"""
    g = Graph()
    ntriples_parser.parse(StringIO(test_ntriples), g)
    f = StringIO()
    serialize_ntriples(g, f)
    f.seek(0)
    g2 = Graph()
    ntriples_parser.parse(f, g2)
    assert len(g) == 2
    assert (
        Triple(
            NamedNode("http://example.com/objects/1"),
            NamedNode("http://example.com/predicates/1"),
            NamedNode("http://example.com/objects/2"),
        )
        in g2
    )
    assert (
        Triple(
            NamedNode("http://example.com/objects/2"),
            NamedNode("http://example.com/predicates/2"),
            NamedNode("http://example.com/objects/1"),
        )
        in g2
    )


@pytest.fixture()
def turtle_repr():
    from pymantic.serializers import turtle_repr

    return turtle_repr


@pytest.fixture()
def primitives():
    import pymantic.primitives

    return pymantic.primitives


@pytest.fixture()
def profile(primitives):
    return primitives.Profile()


def test_integer(primitives, profile, turtle_repr):
    lit = primitives.Literal(value="42", datatype=profile.resolve("xsd:integer"))
    name = turtle_repr(node=lit, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == "42"


def test_decimal(primitives, profile, turtle_repr):
    lit = primitives.Literal(value="4.2", datatype=profile.resolve("xsd:decimal"))
    name = turtle_repr(node=lit, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == "4.2"


def test_double(primitives, profile, turtle_repr):
    lit = primitives.Literal(value="4.2e1", datatype=profile.resolve("xsd:double"))
    name = turtle_repr(node=lit, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == "4.2e1"


def test_boolean(primitives, profile, turtle_repr):
    lit = primitives.Literal(value="true", datatype=profile.resolve("xsd:boolean"))
    name = turtle_repr(node=lit, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == "true"


def test_bare_string(primitives, profile, turtle_repr):
    lit = primitives.Literal(value="Foo", datatype=profile.resolve("xsd:string"))
    name = turtle_repr(node=lit, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == '"Foo"'


def test_language_string(primitives, profile, turtle_repr):
    lit = primitives.Literal(value="Foo", language="en")
    name = turtle_repr(node=lit, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == '"Foo"@en'


def test_random_datatype_bare_url(primitives, profile, turtle_repr):
    lit = primitives.Literal(
        value="Foo", datatype=primitives.NamedNode("http://example.com/garply")
    )
    name = turtle_repr(node=lit, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == '"Foo"^^<http://example.com/garply>'


def test_random_datatype_prefixed(primitives, profile, turtle_repr):
    profile.setPrefix("ex", primitives.NamedNode("http://example.com/"))
    lit = primitives.Literal(
        value="Foo", datatype=primitives.NamedNode("http://example.com/garply")
    )
    name = turtle_repr(node=lit, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == '"Foo"^^ex:garply'


def test_named_node_bare(primitives, profile, turtle_repr):
    node = primitives.NamedNode("http://example.com/foo")
    name = turtle_repr(node=node, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == "<http://example.com/foo>"


def test_named_node_prefixed(primitives, profile, turtle_repr):
    profile.setPrefix("ex", primitives.NamedNode("http://example.com/"))
    node = primitives.NamedNode("http://example.com/foo")
    name = turtle_repr(node=node, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == "ex:foo"


def test_named_node_with_hash_base(primitives, profile, turtle_repr):
    node = primitives.NamedNode("https://example.com/foo#bar")
    name = turtle_repr(
        node=node,
        profile=profile,
        name_map=None,
        bnode_name_maker=None,
        base="https://example.com/foo#",
    )
    assert name == "<#bar>"


def test_named_node_with_path_base(primitives, profile, turtle_repr):
    node = primitives.NamedNode("https://example.com/foo")
    name = turtle_repr(
        node=node,
        profile=profile,
        name_map=None,
        bnode_name_maker=None,
        base="https://example.com/",
    )
    assert name == "<foo>"


def test_named_node_with_multi_path_base(primitives, profile, turtle_repr):
    node = primitives.NamedNode("https://example.com/foo/bar")
    name = turtle_repr(
        node=node,
        profile=profile,
        name_map=None,
        bnode_name_maker=None,
        base="https://example.com/",
    )
    assert name == "<foo/bar>"


@pytest.fixture()
def turtle_parser():
    from pymantic.parsers import turtle_parser

    return turtle_parser


@pytest.fixture()
def serialize_turtle():
    from pymantic.serializers import serialize_turtle

    return serialize_turtle


def testSimpleSerialization(primitives, profile, turtle_parser, serialize_turtle):
    basic_turtle = """@prefix dc: <http://purl.org/dc/terms/> .
    @prefix example: <http://example.com/> .

    example:foo dc:title "Foo" .
    example:bar dc:title "Bar" .
    example:baz dc:subject example:foo ."""

    graph = turtle_parser.parse(basic_turtle)
    f = StringIO()
    profile.setPrefix("ex", primitives.NamedNode("http://example.com/"))
    profile.setPrefix("dc", primitives.NamedNode("http://purl.org/dc/terms/"))
    serialize_turtle(graph=graph, f=f, profile=profile)
    f.seek(0)
    turtle_parser.parse(f.read())
    f.seek(0)
    assert (
        f.read().strip()
        == """@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix ex: <http://example.com/> .
@prefix dc: <http://purl.org/dc/terms/> .
ex:bar dc:title "Bar" ;
       .

ex:baz dc:subject ex:foo ;
       .

ex:foo dc:title "Foo" ;
       .
    """.strip()
    )


def testBaseSerialization(primitives, profile, turtle_parser, serialize_turtle):
    basic_turtle = """@prefix dc: <http://purl.org/dc/terms/> .
    @prefix example: <http://example.com/> .

    example:foo dc:title "Foo" .
    example:bar dc:title "Bar" .
    example:baz dc:subject example:foo ."""

    graph = turtle_parser.parse(basic_turtle)
    f = StringIO()
    profile.setPrefix("dc", primitives.NamedNode("http://purl.org/dc/terms/"))
    serialize_turtle(
        graph=graph,
        f=f,
        profile=profile,
        base="http://example.com/",
    )
    f.seek(0)
    turtle_parser.parse(f.read())
    f.seek(0)
    assert f.read().strip() == """@base <http://example.com/> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix dc: <http://purl.org/dc/terms/> .
<bar> dc:title "Bar" ;
      .

<baz> dc:subject <foo> ;
      .

<foo> dc:title "Foo" ;
      .
    """.strip()


def testBaseAndPrefixSerialization(
    primitives, profile, turtle_parser, serialize_turtle
):
    basic_turtle = """@prefix dc: <http://purl.org/dc/terms/> .
    @prefix example: <http://example.com/> .

    example:foo dc:title "Foo" .
    example:bar dc:title "Bar" .
    example:baz dc:subject example:foo ."""

    graph = turtle_parser.parse(basic_turtle)
    f = StringIO()
    profile.setPrefix("ex", primitives.NamedNode("http://example.com/"))
    profile.setPrefix("dc", primitives.NamedNode("http://purl.org/dc/terms/"))
    serialize_turtle(
        graph=graph,
        f=f,
        profile=profile,
        base="http://example.com/",
    )
    f.seek(0)
    turtle_parser.parse(f.read())
    f.seek(0)
    assert f.read().strip() == """@base <http://example.com/> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix ex: <http://example.com/> .
@prefix dc: <http://purl.org/dc/terms/> .
ex:bar dc:title "Bar" ;
       .

ex:baz dc:subject ex:foo ;
       .

ex:foo dc:title "Foo" ;
       .
    """.strip()


def testMultiplePredicates(primitives, profile, turtle_parser, serialize_turtle):
    basic_turtle = """@prefix dc: <http://purl.org/dc/terms/> .
    @prefix example: <http://example.com/> .

    example:foo dc:title "Foo" ;
                dc:author "Bar" ;
                dc:subject example:yesfootoo .

    example:garply dc:title "Garply" ;
                dc:author "Baz" ;
                dc:subject example:thegarply ."""

    graph = turtle_parser.parse(basic_turtle)
    f = StringIO()
    profile.setPrefix("ex", primitives.NamedNode("http://example.com/"))
    profile.setPrefix("dc", primitives.NamedNode("http://purl.org/dc/terms/"))
    serialize_turtle(graph=graph, f=f, profile=profile)
    f.seek(0)
    turtle_parser.parse(f.read())
    f.seek(0)
    assert f.read().strip() == """
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix ex: <http://example.com/> .
@prefix dc: <http://purl.org/dc/terms/> .
ex:foo dc:author "Bar" ;
       dc:subject ex:yesfootoo ;
       dc:title "Foo" ;
       .

ex:garply dc:author "Baz" ;
          dc:subject ex:thegarply ;
          dc:title "Garply" ;
          .""".strip()


def testListSerialization(primitives, profile, turtle_parser, serialize_turtle):
    basic_turtle = """@prefix dc: <http://purl.org/dc/terms/> .
    @prefix example: <http://example.com/> .

    example:foo dc:author ("Foo" "Bar" "Baz") ."""

    graph = turtle_parser.parse(basic_turtle)
    f = StringIO()
    profile.setPrefix("ex", primitives.NamedNode("http://example.com/"))
    profile.setPrefix("dc", primitives.NamedNode("http://purl.org/dc/terms/"))
    serialize_turtle(graph=graph, f=f, profile=profile)
    f.seek(0)
    turtle_parser.parse(f.read())
    f.seek(0)
    assert f.read().strip() == """
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix ex: <http://example.com/> .
@prefix dc: <http://purl.org/dc/terms/> .
ex:foo dc:author ("Foo" "Bar" "Baz") ;
       .""".strip()


def test_turtle_string_escape():
    from pymantic.serializers import turtle_string_escape

    assert turtle_string_escape('a"b\nc\\d\re\tf') == '"a\\"b\\nc\\\\d\\re\\tf"'
    # Apostrophes need no escape inside a double-quoted string.
    assert turtle_string_escape("it's") == '"it\'s"'


def test_turtle_literal_injection_round_trip(
    primitives, profile, turtle_parser, serialize_turtle
):
    """A literal containing quotes must not break out of the string and inject
    triples into the serialized Turtle."""
    s = primitives.NamedNode("http://x/s")
    p = primitives.NamedNode("http://x/p")
    o = primitives.Literal(
        'x" . <http://attacker/s> <http://attacker/p> <http://attacker/o> . '
        '<http://x/s> <http://x/p> "y',
        datatype=primitives.XSD("string"),
    )
    graph = primitives.Graph()
    graph.add(primitives.Triple(s, p, o))
    f = StringIO()
    serialize_turtle(graph=graph, f=f, profile=profile)
    parsed = turtle_parser.parse(f.getvalue())
    assert len(parsed) == 1
    assert primitives.Triple(s, p, o) in parsed


def test_turtle_literal_backslash_not_double_escaped(
    primitives, profile, turtle_parser, serialize_turtle
):
    s = primitives.NamedNode("http://x/s")
    p = primitives.NamedNode("http://x/p")
    o = primitives.Literal(
        'back\\slash "quote" new\nline', datatype=primitives.XSD("string")
    )
    graph = primitives.Graph()
    graph.add(primitives.Triple(s, p, o))
    f = StringIO()
    serialize_turtle(graph=graph, f=f, profile=profile)
    parsed = turtle_parser.parse(f.getvalue())
    assert len(parsed) == 1
    assert primitives.Triple(s, p, o) in parsed


@pytest.mark.parametrize(
    "local,expected",
    [
        ("foo", "ex:foo"),
        ("", "ex:"),
        ("foo;bar.baz", "ex:foo\\;bar.baz"),
        ("foo)bar", "ex:foo\\)bar"),
        ("foo.", "ex:foo\\."),
        (".foo", "ex:\\.foo"),
        ("-foo", "ex:\\-foo"),
        ("foo-bar_baz", "ex:foo-bar_baz"),
        ("a:b", "ex:a:b"),
        ("100%", "ex:100\\%"),
        ("foo%20bar", "ex:foo\\%20bar"),
        ("a/b?c=d#e", "ex:a\\/b\\?c\\=d\\#e"),
        ("~!$&'()*+,;=@", "ex:\\~\\!\\$\\&\\'\\(\\)\\*\\+\\,\\;\\=\\@"),
    ],
)
def test_named_node_prefixed_local_escaping(
    primitives, profile, turtle_repr, turtle_parser, local, expected
):
    profile.setPrefix("ex", primitives.NamedNode("http://example.com/"))
    node = primitives.NamedNode("http://example.com/" + local)
    name = turtle_repr(node=node, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == expected
    parsed = turtle_parser.parse(
        f"@prefix ex: <http://example.com/> . {name} <http://x/p> <http://x/o> ."
    )
    assert next(iter(parsed)).subject == node


@pytest.mark.parametrize(
    "local,expected",
    [
        ("foo bar", "<http://example.com/foo%20bar>"),
        ("foo>bar", "<http://example.com/foo%3Ebar>"),
        ("foo|bar", "<http://example.com/foo%7Cbar>"),
    ],
)
def test_named_node_prefixed_local_unrepresentable_falls_back_to_iri(
    primitives, profile, turtle_repr, local, expected
):
    profile.setPrefix("ex", primitives.NamedNode("http://example.com/"))
    node = primitives.NamedNode("http://example.com/" + local)
    name = turtle_repr(node=node, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == expected


def test_named_node_bare_iri_escaping(primitives, profile, turtle_repr):
    node = primitives.NamedNode("http://x/a> <http://attacker/s")
    name = turtle_repr(node=node, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == "<http://x/a%3E%20%3Chttp://attacker/s>"
    node = primitives.NamedNode('http://x/a"b\\c{d}|e^f`g')
    name = turtle_repr(node=node, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == "<http://x/a%22b%5Cc%7Bd%7D%7Ce%5Ef%60g>"


def test_named_node_with_base_iri_escaping(primitives, profile, turtle_repr):
    node = primitives.NamedNode("https://example.com/foo bar>baz")
    name = turtle_repr(
        node=node,
        profile=profile,
        name_map=None,
        bnode_name_maker=None,
        base="https://example.com/",
    )
    assert name == "<foo%20bar%3Ebaz>"
    node = primitives.NamedNode("https://example.com/foo#bar baz")
    name = turtle_repr(
        node=node,
        profile=profile,
        name_map=None,
        bnode_name_maker=None,
        base="https://example.com/foo#",
    )
    assert name == "<#bar%20baz>"


@pytest.mark.parametrize(
    "iri, base",
    [
        # Shares the base as a string prefix but not as a path segment.
        ("http://x/ab", "http://x/a"),
        # The remainder's first segment would read as a scheme.
        ("http://x/a/b:c", "http://x/a/"),
        # The remainder would read as an absolute path.
        ("http://x/a//b", "http://x/a/"),
        # An empty reference drops the base's fragment.
        ("http://x/a#f", "http://x/a#f"),
    ],
)
def test_named_node_with_base_stays_absolute_when_relative_form_misresolves(
    primitives, profile, turtle_repr, iri, base
):
    name = turtle_repr(
        node=primitives.NamedNode(iri),
        profile=profile,
        name_map=None,
        bnode_name_maker=None,
        base=base,
    )
    assert name == f"<{iri}>"


def test_named_node_equal_to_hash_base(primitives, profile, turtle_repr):
    name = turtle_repr(
        node=primitives.NamedNode("http://x/a#"),
        profile=profile,
        name_map=None,
        bnode_name_maker=None,
        base="http://x/a#",
    )
    assert name == "<#>"


def test_turtle_base_round_trip(primitives, profile, turtle_parser, serialize_turtle):
    s = primitives.NamedNode("http://x/ab")
    p = primitives.NamedNode("http://x/p")
    o = primitives.NamedNode("http://x/a/b:c")
    o2 = primitives.NamedNode("http://x/a/c")
    graph = primitives.Graph()
    graph.add(primitives.Triple(s, p, o))
    graph.add(primitives.Triple(s, p, o2))
    f = StringIO()
    serialize_turtle(graph=graph, f=f, profile=profile, base="http://x/a/")
    assert "<c>" in f.getvalue()
    assert set(turtle_parser.parse(f.getvalue())) == set(graph)


def test_turtle_iri_injection_round_trip(
    primitives, profile, turtle_parser, serialize_turtle
):
    s = primitives.NamedNode(
        "http://x/s> <http://attacker/p> <http://attacker/o> . <http://x/s"
    )
    p = primitives.NamedNode("http://x/p")
    o = primitives.NamedNode("http://x/o")
    graph = primitives.Graph()
    graph.add(primitives.Triple(s, p, o))
    f = StringIO()
    serialize_turtle(graph=graph, f=f, profile=profile)
    parsed = turtle_parser.parse(f.getvalue())
    assert len(parsed) == 1
    triple = next(iter(parsed))
    assert triple.predicate == p
    assert triple.object == o
    assert "attacker" not in triple.subject or triple.subject.startswith(
        "http://x/s%3E"
    )


def test_blank_node_round_trip(primitives, profile, turtle_parser, serialize_turtle):
    basic_turtle = """@prefix dc: <http://purl.org/dc/terms/> .
    @prefix example: <http://example.com/> .

    _:a dc:title "A" ;
        dc:relation _:b .
    _:b dc:title "B" .
    example:foo dc:relation _:a ."""

    graph = turtle_parser.parse(basic_turtle)
    f = StringIO()
    profile.setPrefix("ex", primitives.NamedNode("http://example.com/"))
    profile.setPrefix("dc", primitives.NamedNode("http://purl.org/dc/terms/"))
    serialize_turtle(graph=graph, f=f, profile=profile)
    parsed = turtle_parser.parse(f.getvalue())
    assert len(parsed) == 4
    dc = primitives.Prefix("http://purl.org/dc/terms/")
    xsd_string = primitives.XSD("string")
    (a_triple,) = list(
        parsed.match(
            predicate=dc("title"), object=primitives.Literal("A", datatype=xsd_string)
        )
    )
    (b_triple,) = list(
        parsed.match(
            predicate=dc("title"), object=primitives.Literal("B", datatype=xsd_string)
        )
    )
    a, b = a_triple.subject, b_triple.subject
    assert a.interfaceName == "BlankNode"
    assert b.interfaceName == "BlankNode"
    assert a is not b
    assert primitives.Triple(a, dc("relation"), b) in parsed
    assert (
        primitives.Triple(
            primitives.NamedNode("http://example.com/foo"), dc("relation"), a
        )
        in parsed
    )


def test_nt_escape_control_characters():
    """Canonical N-Triples (https://www.w3.org/TR/rdf12-n-triples/#canonical-ntriples):
    BS, HT, LF, FF, CR, quote and backslash use ECHAR; U+0000-U+0007, VT,
    U+000E-U+001F and DEL use a lowercase \\u with uppercase hex."""
    from pymantic.serializers import nt_escape

    assert nt_escape("a\x00b\x08c\x0cd\x1fe\x7ff") == (
        "a\\u0000b\\bc\\fd\\u001Fe\\u007Ff"
    )
    assert nt_escape("tab\tlf\ncr\rvt\x0b") == "tab\\tlf\\ncr\\rvt\\u000B"
    assert nt_escape('q"b\\') == 'q\\"b\\\\'


def test_nt_escape_writes_non_ascii_raw():
    """Characters that need neither ECHAR nor UCHAR are written natively."""
    from pymantic.serializers import nt_escape

    assert nt_escape("caf\u00e9 \u65e5\u672c \U0001f600 \U0010ffff") == (
        "caf\u00e9 \u65e5\u672c \U0001f600 \U0010ffff"
    )


def test_nt_escape_non_xml_chars_use_uchar():
    """U+FFFE, U+FFFF and surrogates are not XML 1.1 Chars, so they must be
    escaped."""
    from pymantic.serializers import nt_escape

    assert nt_escape("\ufffe\uffff\ud800\udfff") == ("\\uFFFE\\uFFFF\\uD800\\uDFFF")


def test_ntriples_non_ascii_round_trip(primitives):
    s = primitives.NamedNode("http://x/s")
    p = primitives.NamedNode("http://x/p")
    o = primitives.Literal("caf\u00e9 \u65e5\u672c \U0001f600 \ufffe")
    graph = primitives.Graph().add(primitives.Triple(s, p, o))
    f = StringIO()
    serialize_ntriples(graph, f)
    assert f.getvalue() == (
        '<http://x/s> <http://x/p> "caf\u00e9 \u65e5\u672c \U0001f600 \\uFFFE" .\n'
    )
    f.seek(0)
    parsed = primitives.Graph()
    ntriples_parser.parse(f, parsed)
    assert list(parsed) == [primitives.Triple(s, p, o)]


def test_iri_escape_percent_encodes_only_forbidden_characters():
    """The IRIREF production of Turtle, N-Triples and N-Quads forbids
    U+0000-U+0020 and <>"{}|^`\\ raw, and Turtle forbids them even as UCHAR
    escapes, so they are percent-encoded. Everything else, including % and
    non-ASCII, is written as it is."""
    from pymantic.serializers import iri_escape

    assert iri_escape("http://x/café/%C3%A9?q=a%20b") == (
        "http://x/café/%C3%A9?q=a%20b"
    )
    assert iri_escape('http://x/a\x00b\tc d<e>f"g{h}i|j^k`l\\m') == (
        "http://x/a%00b%09c%20d%3Ce%3Ef%22g%7Bh%7Di%7Cj%5Ek%60l%5Cm"
    )


def ntriples_round_trip(primitives, graph, stable=False):
    f = StringIO()
    serialize_ntriples(graph, f, stable=stable)
    parsed = primitives.Graph()
    f.seek(0)
    ntriples_parser.parse(f, parsed)
    return f.getvalue(), parsed


def test_ntriples_iri_with_non_ascii_round_trips_as_the_same_term(primitives):
    """<http://x/é> and <http://x/%C3%A9> are two RDF terms, so N-Triples
    must write them differently and read each back as itself."""
    s = primitives.NamedNode("http://x/s")
    p = primitives.NamedNode("http://x/p")
    raw = primitives.NamedNode("http://x/é")
    encoded = primitives.NamedNode("http://x/%C3%A9")
    assert raw.toNT() == "<http://x/é>"
    assert encoded.toNT() == "<http://x/%C3%A9>"
    for node in (raw, encoded):
        graph = primitives.Graph().add(primitives.Triple(s, p, node))
        text, parsed = ntriples_round_trip(primitives, graph)
        assert text == f"<http://x/s> <http://x/p> {node.toNT()} .\n"
        assert list(parsed) == [primitives.Triple(s, p, node)]


def test_ntriples_stable_writes_distinct_iris_on_distinct_lines(primitives):
    from pymantic.compare import isomorphic

    s = primitives.NamedNode("http://x/s")
    p = primitives.NamedNode("http://x/p")
    raw = primitives.NamedNode("http://x/é")
    encoded = primitives.NamedNode("http://x/%C3%A9")
    both = primitives.Graph().addAll(
        [primitives.Triple(s, p, raw), primitives.Triple(s, p, encoded)]
    )
    one = primitives.Graph().add(primitives.Triple(s, p, encoded))
    both_text, reparsed = ntriples_round_trip(primitives, both, stable=True)
    assert both_text.count("\n") == 2
    assert set(reparsed) == set(both)
    one_text, _ = ntriples_round_trip(primitives, one, stable=True)
    assert both_text != one_text
    assert not isomorphic(both, one)


def test_ntriples_iri_with_forbidden_characters_is_percent_encoded(primitives):
    """A NamedNode holding a control character, a space or > is not a valid
    IRI, and no escape can write it into N-Triples that Turtle parsers also
    accept (turtle-syntax-bad-uri-escape-01). It is percent-encoded, as in
    Turtle output, and reads back as that valid IRI."""
    from pymantic.parsers import turtle_parser

    s = primitives.NamedNode("http://x/s")
    p = primitives.NamedNode("http://x/p")
    o = primitives.NamedNode("http://x/a\x01b>c d")
    graph = primitives.Graph().add(primitives.Triple(s, p, o))
    text, parsed = ntriples_round_trip(primitives, graph)
    assert text == "<http://x/s> <http://x/p> <http://x/a%01b%3Ec%20d> .\n"
    encoded = primitives.Triple(s, p, primitives.NamedNode("http://x/a%01b%3Ec%20d"))
    assert list(parsed) == [encoded]
    assert list(turtle_parser.parse(text)) == [encoded]


def test_ntriples_datatype_iri_uses_the_same_escaping(primitives):
    literal = primitives.Literal("v", datatype=primitives.NamedNode("http://x/é>"))
    assert literal.toNT() == '"v"^^<http://x/é%3E>'


def test_ntriples_omits_xsd_string_datatype(primitives):
    """Canonical N-Triples never writes ^^xsd:string, and the Turtle parser
    (which sets that datatype) and the N-Triples parser (which leaves it
    unset) must serialize a simple literal identically."""
    from pymantic.parsers import turtle_parser

    xsd_string = primitives.XSD("string")
    assert primitives.Literal("foo", datatype=xsd_string).toNT() == '"foo"'
    assert primitives.Literal("foo").toNT() == '"foo"'
    line = '<http://x/s> <http://x/p> "foo" .\n'
    from_turtle = StringIO()
    serialize_ntriples(turtle_parser.parse(line), from_turtle)
    from_ntriples = StringIO()
    serialize_ntriples(ntriples_parser.parse(line), from_ntriples)
    assert from_turtle.getvalue() == line
    assert from_ntriples.getvalue() == line


def test_ntriples_lowercases_language_tag(primitives):
    graph = primitives.Graph().add(
        primitives.Triple(
            primitives.NamedNode("http://x/s"),
            primitives.NamedNode("http://x/p"),
            primitives.Literal("chat", language="EN-Gb"),
        )
    )
    f = StringIO()
    serialize_ntriples(graph, f)
    assert f.getvalue() == '<http://x/s> <http://x/p> "chat"@en-gb .\n'


def test_ntriples_control_character_round_trip(primitives):
    s = primitives.NamedNode("http://x/s")
    p = primitives.NamedNode("http://x/p")
    o = primitives.Literal("a\x00b\x08c\x0cd\x1fe")
    graph = primitives.Graph()
    graph.add(primitives.Triple(s, p, o))
    f = StringIO()
    serialize_ntriples(graph, f)
    f.seek(0)
    parsed = primitives.Graph()
    ntriples_parser.parse(f, parsed)
    assert len(parsed) == 1
    assert primitives.Triple(s, p, o) in parsed


def test_named_node_non_ascii_iri_serializes_raw(
    primitives, profile, turtle_repr, turtle_parser
):
    node = primitives.NamedNode("http://example.com/café/日本#É")
    name = turtle_repr(node=node, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == "<http://example.com/café/日本#É>"
    parsed = turtle_parser.parse(f"{name} <http://x/p> <http://x/o> .")
    assert next(iter(parsed)).subject == node


def test_named_node_percent_encoded_iri_left_as_is(primitives, profile, turtle_repr):
    node = primitives.NamedNode("http://example.com/a%20b?q=100%25")
    name = turtle_repr(node=node, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == "<http://example.com/a%20b?q=100%25>"


def test_named_node_control_characters_percent_encoded(
    primitives, profile, turtle_repr
):
    node = primitives.NamedNode("http://example.com/a\x00b\tc\x7fd")
    name = turtle_repr(node=node, profile=profile, name_map=None, bnode_name_maker=None)
    assert name == "<http://example.com/a%00b%09c\x7fd>"


@pytest.mark.parametrize("datatype", ["integer", "decimal", "double", "boolean"])
@pytest.mark.parametrize("value", ['not a number; "quoted"\nvalue', "1 . 2", ""])
def test_typed_literal_unsafe_value_round_trip(
    primitives, turtle_parser, serialize_turtle, datatype, value
):
    triple = primitives.Triple(
        primitives.NamedNode("http://x/s"),
        primitives.NamedNode("http://x/p"),
        primitives.Literal(value, datatype=primitives.XSD(datatype)),
    )
    graph = primitives.Graph().add(triple)
    output = StringIO()
    serialize_turtle(graph, output)
    parsed = turtle_parser.parse(output.getvalue())
    assert len(parsed) == 1
    assert triple in parsed


@pytest.mark.parametrize(
    "datatype,value",
    [("decimal", "1"), ("double", "1.0"), ("double", "INF"), ("boolean", "1")],
)
def test_typed_literal_preserves_datatype(
    primitives, turtle_parser, serialize_turtle, datatype, value
):
    test_typed_literal_unsafe_value_round_trip(
        primitives, turtle_parser, serialize_turtle, datatype, value
    )


@pytest.mark.parametrize("stable", [False, True])
def test_turtle_xsd_string_decided_by_iri_not_profile_prefix(
    primitives, turtle_parser, serialize_turtle, stable
):
    """A document may bind xsd: to anything; only the real XML Schema string
    IRI marks a literal as a simple string."""
    from pymantic.compare import isomorphic

    profile = primitives.Profile()
    graph = turtle_parser.parse(
        """@prefix xsd: <http://example/> .
           <http://x/s> <http://x/p> "v"^^<http://example/string> ,
                                      "w"^^<http://www.w3.org/2001/XMLSchema#string> .
        """,
        profile=profile,
    )
    assert profile.resolve("xsd:string") == "http://example/string"
    output = StringIO()
    serialize_turtle(graph, output, profile=profile, stable=stable)
    text = output.getvalue()
    assert '"v"^^xsd:string' in text
    assert '"w"' in text and '"w"^^' not in text
    reparsed = turtle_parser.parse(text)
    assert isomorphic(graph, reparsed), text
    objects = {t.object for t in reparsed}
    assert objects == {
        primitives.Literal("v", datatype=primitives.NamedNode("http://example/string")),
        primitives.Literal("w", datatype=primitives.XSD_STRING),
    }


@pytest.mark.parametrize("language", ["en\n", "en us", "en;", "en-", "é"])
@pytest.mark.parametrize("format", ["turtle", "nt"])
def test_serializers_reject_invalid_language(primitives, language, format):
    from pymantic.serializers import serialize_turtle

    graph = primitives.Graph().add(
        primitives.Triple(
            primitives.NamedNode("http://x/s"),
            primitives.NamedNode("http://x/p"),
            primitives.Literal("text", language=language),
        )
    )
    serializer = serialize_turtle if format == "turtle" else serialize_ntriples
    with pytest.raises(ValueError, match="language"):
        serializer(graph, StringIO())


@pytest.mark.parametrize("directive", ["base", "prefix"])
def test_turtle_directive_iri_escaping(
    primitives, profile, turtle_parser, serialize_turtle, directive
):
    iri = 'http://example.com/a> <b"c\n'
    kwargs = {}
    if directive == "base":
        kwargs["base"] = iri
    else:
        profile.setPrefix("ex", iri)
    output = StringIO()
    serialize_turtle(primitives.Graph(), output, profile=profile, **kwargs)
    assert "<http://example.com/a%3E%20%3Cb%22c%0A>" in output.getvalue()
    assert len(turtle_parser.parse(output.getvalue())) == 0


@pytest.mark.parametrize("prefix", ["ex:", "ex name", "ex\n", "ex.", "_ex"])
def test_turtle_rejects_invalid_prefix(primitives, profile, serialize_turtle, prefix):
    profile.setPrefix(prefix, "http://example.com/")
    with pytest.raises(ValueError, match="prefix"):
        serialize_turtle(primitives.Graph(), StringIO(), profile=profile)


@pytest.mark.parametrize("prefix", ["", "ex", "é", "a.b", "ex_1"])
def test_turtle_valid_prefix_round_trip(
    primitives, profile, turtle_parser, serialize_turtle, prefix
):
    profile.setPrefix(prefix, "http://example.com/")
    triple = primitives.Triple(
        primitives.NamedNode("http://example.com/s"),
        primitives.NamedNode("http://example.com/p"),
        primitives.NamedNode("http://example.com/o"),
    )
    output = StringIO()
    serialize_turtle(primitives.Graph().add(triple), output, profile=profile)
    parsed = turtle_parser.parse(output.getvalue())
    assert len(parsed) == 1
    assert triple in parsed


def test_nquads_round_trip_escapes(primitives):
    from pymantic.parsers import nquads_parser
    from pymantic.serializers import serialize_nquads

    quads = [
        primitives.Quad(
            primitives.NamedNode("http://x/s"),
            primitives.NamedNode("http://x/p"),
            primitives.Literal('v" . <http://a/s> <http://a/p> <http://a/o>'),
            primitives.NamedNode("http://x/g"),
        ),
        primitives.Quad(
            primitives.NamedNode("http://x/s"),
            primitives.NamedNode("http://x/p"),
            primitives.Literal("text", language="en-us"),
            primitives.NamedNode("http://x/g"),
        ),
    ]
    dataset = primitives.Dataset()
    for quad in quads:
        dataset.add(quad)
    output = StringIO()
    serialize_nquads(dataset, output)
    parsed = nquads_parser.parse(output.getvalue())
    assert len(parsed) == 2
    for quad in quads:
        assert quad in parsed


def test_prefix_shrink_only_strips_leading_namespace(
    primitives, profile, turtle_parser, serialize_turtle
):
    profile.setPrefix("ex", primitives.NamedNode("http://example.com/"))
    triple = primitives.Triple(
        primitives.NamedNode("http://example.com/a?u=http://example.com/b"),
        primitives.NamedNode("http://example.com/p"),
        primitives.NamedNode("http://example.com/o"),
    )
    output = StringIO()
    serialize_turtle(primitives.Graph().add(triple), output, profile=profile)
    parsed = turtle_parser.parse(output.getvalue())
    assert len(parsed) == 1
    assert triple in parsed


def test_turtle_declares_rdf_prefix(primitives, serialize_turtle):
    graph = primitives.Graph().add(
        primitives.Triple(
            primitives.NamedNode("http://x/s"),
            primitives.NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type"),
            primitives.NamedNode("http://x/C"),
        )
    )
    output = StringIO()
    serialize_turtle(graph, output)
    text = output.getvalue()
    assert "rdf:type" in text
    assert "@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .\n" in text


def test_ntriples_serializes_in_insertion_order(primitives):
    p = primitives.NamedNode("http://x/p")
    o = primitives.NamedNode("http://x/o")
    graph = primitives.Graph()
    for name in ("c", "a", "b"):
        graph.add(primitives.Triple(primitives.NamedNode("http://x/" + name), p, o))
    f = StringIO()
    serialize_ntriples(graph, f)
    assert f.getvalue() == (
        "<http://x/c> <http://x/p> <http://x/o> .\n"
        "<http://x/a> <http://x/p> <http://x/o> .\n"
        "<http://x/b> <http://x/p> <http://x/o> .\n"
    )


def test_nquads_serializes_in_insertion_order(primitives):
    from pymantic.serializers import serialize_nquads

    p = primitives.NamedNode("http://x/p")
    o = primitives.NamedNode("http://x/o")
    g = primitives.NamedNode("http://x/g")
    dataset = primitives.Dataset()
    for name in ("c", "a", "b"):
        dataset.add(primitives.Quad(primitives.NamedNode("http://x/" + name), p, o, g))
    f = StringIO()
    serialize_nquads(dataset, f)
    assert f.getvalue() == (
        "<http://x/c> <http://x/p> <http://x/o> <http://x/g> .\n"
        "<http://x/a> <http://x/p> <http://x/o> <http://x/g> .\n"
        "<http://x/b> <http://x/p> <http://x/o> <http://x/g> .\n"
    )


def to_rdflib(graph):
    import rdflib

    out = rdflib.Graph()

    def term(node):
        if node.interfaceName == "BlankNode":
            return rdflib.BNode(node.value)
        if node.interfaceName == "Literal":
            if node.language:
                return rdflib.Literal(node.value, lang=node.language)
            datatype = node.datatype or "http://www.w3.org/2001/XMLSchema#string"
            return rdflib.Literal(node.value, datatype=rdflib.URIRef(str(datatype)))
        return rdflib.URIRef(str(node))

    for triple in graph:
        out.add((term(triple.subject), term(triple.predicate), term(triple.object)))
    return out


def assert_turtle_round_trip(turtle_parser, serialize_turtle, turtle, profile=None):
    """Serialize the parsed graph and check the reparsed result is isomorphic.
    Returns the serialized text for further assertions."""
    from rdflib.compare import isomorphic

    graph = turtle_parser.parse(turtle)
    f = StringIO()
    serialize_turtle(graph, f, profile=profile)
    reparsed = turtle_parser.parse(f.getvalue())
    assert isomorphic(to_rdflib(graph), to_rdflib(reparsed)), f.getvalue()
    assert len(reparsed) == len(graph)
    return f.getvalue()


@pytest.mark.parametrize(
    "turtle",
    [
        '<http://x/s> <http://x/p> (1 "2" <http://x/o>) .',
        "<http://x/s> <http://x/p> ((1)) .",
        "<http://x/s> <http://x/p> ((1) 2) .",
        "<http://x/s> <http://x/p> (1 (2)) .",
        '<http://x/s> <http://x/p> (1 2 (1 2) (( "a") "b" <http://x/o>)) .',
        "<http://x/a> <http://x/b> ([ <http://x/t> <http://x/c> ]) .",
        "<http://x/a> <http://x/b> (_:x _:x) . _:x <http://x/p> <http://x/o> .",
        "<http://x/s> <http://x/p> () .",
        "<http://x/s> <http://x/p> (()) .",
        "<http://x/s> <http://x/p> (1) . <http://x/t> <http://x/p> (1) .",
    ],
)
def test_turtle_list_object_round_trip(turtle_parser, serialize_turtle, turtle):
    assert_turtle_round_trip(turtle_parser, serialize_turtle, turtle)


def test_turtle_two_lists_as_objects_of_one_predicate(
    primitives, profile, turtle_parser, serialize_turtle
):
    from rdflib.compare import isomorphic

    profile.setPrefix("ex", primitives.NamedNode("http://x/"))
    graph = turtle_parser.parse(
        "<http://x/s> <http://x/p> (1) . <http://x/s> <http://x/p> (2) ."
    )
    f = StringIO()
    serialize_turtle(graph, f, profile=profile)
    assert "ex:s ex:p (1),\n" "          (2) ;\n" in f.getvalue()
    reparsed = turtle_parser.parse(f.getvalue())
    assert isomorphic(to_rdflib(graph), to_rdflib(reparsed))


def test_turtle_list_with_iri_blank_node_and_nested_list_members(
    primitives, profile, turtle_parser, serialize_turtle
):
    profile.setPrefix("ex", primitives.NamedNode("http://x/"))
    text = assert_turtle_round_trip(
        turtle_parser,
        serialize_turtle,
        '<http://x/s> <http://x/p> (1 <http://x/o> ("a" ()) [ <http://x/q> 2 ]) .',
        profile,
    )
    assert 'ex:s ex:p (1 ex:o ("a" rdf:nil) _:b0) ;' in text
    assert "_:b0 ex:q 2 ;" in text
    assert "rdf:first" not in text


@pytest.mark.parametrize(
    "turtle",
    [
        "(1) <http://x/p> <http://x/o> .",
        "(1) <http://x/p> (1) .",
        "(()) <http://x/p> (()) .",
        '(1 2 (1 2)) <http://x/p> (( "a") "b" <http://x/o>) .',
        "(1) <http://x/p> <http://x/o> ; <http://x/q> (2) .",
        "() <http://x/p> <http://x/o> .",
    ],
)
def test_turtle_list_subject_round_trip(turtle_parser, serialize_turtle, turtle):
    assert_turtle_round_trip(turtle_parser, serialize_turtle, turtle)


def test_turtle_list_subject_output(
    primitives, profile, turtle_parser, serialize_turtle
):
    profile.setPrefix("ex", primitives.NamedNode("http://x/"))
    text = assert_turtle_round_trip(
        turtle_parser,
        serialize_turtle,
        '(1 "2") <http://x/p> <http://x/o> ; <http://x/q> (3) .',
        profile,
    )
    assert text.endswith('(1 "2") ex:p ex:o ;\n' "        ex:q (3) ;\n" "        .\n\n")
    assert "rdf:first" not in text
    assert "rdf:rest" not in text


def test_turtle_empty_list_is_rdf_nil(
    primitives, profile, turtle_parser, serialize_turtle
):
    profile.setPrefix("ex", primitives.NamedNode("http://x/"))
    text = assert_turtle_round_trip(
        turtle_parser,
        serialize_turtle,
        "<http://x/s> <http://x/p> () . () <http://x/q> <http://x/o> .",
        profile,
    )
    assert "ex:s ex:p rdf:nil ;" in text
    assert "rdf:nil ex:q ex:o ;" in text


@pytest.mark.parametrize(
    "turtle",
    [
        # The head is both an object and has its own predicates, so it must
        # keep a label rather than be written as ( ... ) twice.
        "<http://x/s> <http://x/p> _:l . _:l <http://x/q> <http://x/o> ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> () .",
        # Referenced twice.
        "<http://x/s> <http://x/p> _:l . <http://x/t> <http://x/p> _:l ."
        " _:l <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> () .",
        # A named node with rdf:first/rdf:rest is not a collection.
        "<http://x/l> <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> () .",
        # Two rdf:first values.
        "<http://x/s> <http://x/p> _:l ."
        " _:l <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1, 2 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> () .",
        # A cell in the middle of the chain with an extra predicate.
        "<http://x/s> <http://x/p> _:l . _:l"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> _:m . _:m"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 2 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> () ;"
        " <http://x/q> <http://x/o> .",
        # A chain that never reaches rdf:nil.
        "<http://x/s> <http://x/p> _:l . _:l"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> <http://x/end> .",
        # Cycles through rdf:first and rdf:rest.
        "_:l <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> _:l ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> () .",
        "_:l <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> _:m ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> () . _:m"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> _:l ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> () .",
        "_:l <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> _:l .",
        # rdf:nil as a subject.
        "<http://www.w3.org/1999/02/22-rdf-syntax-ns#nil> <http://x/p> <http://x/o> .",
    ],
)
def test_turtle_malformed_list_round_trip(turtle_parser, serialize_turtle, turtle):
    assert_turtle_round_trip(turtle_parser, serialize_turtle, turtle)


# stable=True ---------------------------------------------------------------


def shuffled_relabelled(graph, seed):
    """A copy with fresh blank nodes, also inside triple terms, and its
    triples added in another order."""
    import random

    from pymantic.primitives import BlankNode, Graph, Triple

    rng = random.Random(seed)
    fresh = {}

    def term(node):
        if isinstance(node, BlankNode):
            return fresh.setdefault(node, BlankNode())
        if isinstance(node, Triple):
            return Triple(*map(term, node))
        return node

    triples = [Triple(term(s), term(p), term(o)) for s, p, o in graph]
    rng.shuffle(triples)
    return Graph().addAll(triples)


STABLE_SHAPES = """
@prefix : <http://x/> .
:Shape :property [ :path :name ; :minCount 1 ] ,
                 [ :path :age ; :in ( 1 2 3 ) ] ,
                 [ :path :pet ; :or ( [ :class :Cat ] [ :class :Dog ] ) ] .
:Shape :label "Shape" , "Forme"@fr ; :type :NodeShape .
"""


def stable_turtle(graph, serialize_turtle, profile):
    f = StringIO()
    serialize_turtle(graph, f, profile=profile, stable=True)
    return f.getvalue()


def objects_under(text, predicate_name):
    """The object names written under one predicate, in order."""
    import re

    (objects,) = re.findall(r"%s (.*?) ;\n" % re.escape(predicate_name), text, re.S)
    return [name.strip() for name in objects.split(",")]


def test_turtle_stable_is_byte_identical_after_shuffle_and_relabel(
    primitives, profile, turtle_parser, serialize_turtle
):
    profile.setPrefix("ex", primitives.NamedNode("http://x/"))
    graph = turtle_parser.parse(STABLE_SHAPES)
    first = stable_turtle(graph, serialize_turtle, profile)
    for seed in range(4):
        copy = shuffled_relabelled(graph, seed)
        assert stable_turtle(copy, serialize_turtle, profile) == first
    reparsed = turtle_parser.parse(first)
    from rdflib.compare import isomorphic

    assert isomorphic(to_rdflib(graph), to_rdflib(reparsed))


def test_turtle_stable_uses_canonical_labels(
    primitives, profile, turtle_parser, serialize_turtle
):
    from pymantic.compare import canonical_labels

    # Every blank node here is referenced twice, so none is inlined.
    graph = turtle_parser.parse(
        "@prefix : <http://x/> . :s :p _:a, _:b . :t :p _:a, _:b ."
        " _:a :path :name . _:b :path :age ."
    )
    text = stable_turtle(graph, serialize_turtle, profile)
    labels = canonical_labels(graph)
    for triple in graph:
        node = triple.subject
        if node.interfaceName == "BlankNode":
            assert "_:" + labels[node] + " " in text
    assert "_:b0 " not in text


def test_turtle_stable_orders_sibling_blank_nodes_by_canonical_form(
    primitives, profile, turtle_parser, serialize_turtle
):
    import re

    from pymantic.compare import canonical_labels_and_order

    profile.setPrefix("ex", primitives.NamedNode("http://x/"))
    graph = turtle_parser.parse(STABLE_SHAPES)
    text = stable_turtle(graph, serialize_turtle, profile)
    labels, order = canonical_labels_and_order(graph)
    path = primitives.NamedNode("http://x/path")
    siblings = [
        t.object
        for t in graph.match(predicate=primitives.NamedNode("http://x/property"))
    ]
    # The siblings are inlined, so their order shows in the order of their
    # ex:path values rather than of their labels.
    expected = [
        profile.prefixes.shrink(next(graph.match(subject=n, predicate=path)).object)
        for n in sorted(siblings, key=order.__getitem__)
    ]
    assert re.findall(r"ex:path (ex:\w+)", text) == expected
    assert objects_under(text, "ex:label") == ['"Forme"@fr', '"Shape"']


def test_turtle_stable_mixed_objects_named_before_blank(
    primitives, profile, turtle_parser, serialize_turtle
):
    profile.setPrefix("ex", primitives.NamedNode("http://x/"))
    graph = turtle_parser.parse(
        '@prefix : <http://x/> . :s :p [ :v 1 ] , :b , "a" , :a .'
    )
    text = stable_turtle(graph, serialize_turtle, profile)
    objects = objects_under(text, "ex:s ex:p")
    assert objects == ['"a"', "ex:a", "ex:b", "[ ex:v 1 ]"]


def test_turtle_stable_self_referencing_list_is_deterministic(
    primitives, profile, turtle_parser, serialize_turtle
):
    turtle = (
        "@prefix : <http://x/> . "
        "_:l <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> _:l ."
        "_:m <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 2 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> _:m ."
    )
    graph = turtle_parser.parse(turtle)
    first = stable_turtle(graph, serialize_turtle, profile)
    for seed in range(4):
        copy = shuffled_relabelled(graph, seed)
        assert stable_turtle(copy, serialize_turtle, profile) == first


def test_turtle_default_output_unchanged_by_stable_keyword(
    primitives, profile, turtle_parser, serialize_turtle
):
    graph = turtle_parser.parse(STABLE_SHAPES)
    plain, explicit = StringIO(), StringIO()
    serialize_turtle(graph, plain, profile=profile)
    serialize_turtle(graph, explicit, profile=profile, stable=False)
    assert plain.getvalue() == explicit.getvalue()
    assert "_:b0 " in plain.getvalue()


# Inline blank nodes in stable mode -----------------------------------------


def stable_round_trip(turtle_parser, serialize_turtle, profile, turtle):
    """Stable output of the parsed graph, checked to be the same after a
    shuffle and to reparse to an isomorphic graph."""
    from pymantic.compare import isomorphic

    graph = turtle_parser.parse(turtle)
    text = stable_turtle(graph, serialize_turtle, profile)
    for seed in range(3):
        copy = shuffled_relabelled(graph, seed)
        assert stable_turtle(copy, serialize_turtle, profile) == text
    reparsed = turtle_parser.parse(text)
    assert isomorphic(graph, reparsed), text
    assert len(reparsed) == len(graph)
    return text


@pytest.fixture()
def ex_profile(primitives, profile):
    profile.setPrefix("ex", primitives.NamedNode("http://x/"))
    return profile


def test_turtle_stable_inlines_single_reference_blank_node(
    ex_profile, turtle_parser, serialize_turtle
):
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . :s :p [ :b 2 ; :a 1 ] .",
    )
    assert (
        "ex:s ex:p [\n"
        "         ex:a 1 ;\n"
        "         ex:b 2\n"
        "     ] ;\n"
        "     .\n"
    ) in text
    assert "_:" not in text


def test_turtle_stable_inlines_nested_blank_nodes(
    ex_profile, turtle_parser, serialize_turtle
):
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . :s :p [ :d 3 ; :a [ :c 2 ; :b 1 ] ] .",
    )
    assert (
        "ex:s ex:p [\n"
        "         ex:a [\n"
        "             ex:b 1 ;\n"
        "             ex:c 2\n"
        "         ] ;\n"
        "         ex:d 3\n"
        "     ] ;\n"
        "     .\n"
    ) in text
    assert "_:" not in text


def test_turtle_stable_inline_objects_of_one_predicate_align(
    ex_profile, turtle_parser, serialize_turtle
):
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . :s :p [ :v 1 ; :w 2 ], :o .",
    )
    assert (
        "ex:s ex:p ex:o, [\n"
        "         ex:v 1 ;\n"
        "         ex:w 2\n"
        "     ] ;\n"
        "     .\n"
    ) in text


def test_turtle_stable_keeps_label_for_blank_node_referenced_twice(
    ex_profile, turtle_parser, serialize_turtle
):
    import re

    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . :s :p _:x . :t :p _:x . _:x :a 1 .",
    )
    labels = set(re.findall(r"_:b[0-9a-f]{12}", text))
    assert len(labels) == 1
    (label,) = labels
    assert text.count(label) == 3
    assert "[" not in text


def test_turtle_stable_cycle_back_to_ancestor_keeps_label(
    ex_profile, turtle_parser, serialize_turtle
):
    from pymantic.compare import canonical_labels

    graph = turtle_parser.parse(
        "@prefix : <http://x/> . :s :p _:a . _:a :p _:b . _:b :p _:a ."
    )
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . :s :p _:a . _:a :p _:b . _:b :p _:a .",
    )
    (a,) = [t.object for t in graph if str(t.subject) == "http://x/s"]
    label = "_:" + canonical_labels(graph)[a]
    # _:a is referenced from ex:s and again from the node inlined under it,
    # so it keeps its label; _:b has one reference and is inlined.
    assert f"ex:s ex:p {label} ;\n" in text
    assert f"{label} ex:p [ ex:p {label} ] ;\n" in text


def test_turtle_stable_cycle_of_single_reference_nodes_is_deterministic(
    ex_profile, turtle_parser, serialize_turtle
):
    import re

    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . _:a :p _:b . _:b :p _:c . _:c :p _:a .",
    )
    # Nothing outside the cycle refers to it, so one node keeps its label
    # and is written as a subject; the others are inlined beneath it.
    labels = set(re.findall(r"_:b[0-9a-f]{12}n\d", text))
    assert len(labels) == 1
    (label,) = labels
    assert f"{label} ex:p [ ex:p [ ex:p {label} ] ] ;\n" in text


def test_turtle_stable_empty_blank_node_is_brackets(
    ex_profile, turtle_parser, serialize_turtle
):
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . :s :p [] .",
    )
    assert "ex:s ex:p [] ;\n" in text
    assert "_:" not in text


def test_turtle_stable_list_of_inline_blank_nodes(
    ex_profile, turtle_parser, serialize_turtle
):
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . :s :p ( [ :a 1 ] [ :a 2 ; :b 3 ] ) .",
    )
    assert (
        "ex:s ex:p (\n"
        "         [ ex:a 1 ]\n"
        "         [\n"
        "             ex:a 2 ;\n"
        "             ex:b 3\n"
        "         ]\n"
        "     ) ;\n"
        "     .\n"
    ) in text
    assert "_:" not in text


def test_turtle_stable_list_head_with_other_predicates_is_not_inlined(
    ex_profile, turtle_parser, serialize_turtle
):
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . :s :p _:l . _:l :q :o ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> () .",
    )
    assert "[" not in text
    assert "rdf:first 1 ;" in text


def test_turtle_stable_list_subject_with_inline_members(
    ex_profile, turtle_parser, serialize_turtle
):
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . ( [ :a 1 ] [ :a 2 ] ) :p [ :b 3 ] .",
    )
    assert "([ ex:a 1 ] [ ex:a 2 ]) ex:p [ ex:b 3 ] ;\n" in text
    assert "_:" not in text


def test_turtle_stable_inline_node_with_several_objects_for_one_predicate(
    ex_profile, turtle_parser, serialize_turtle
):
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . :s :p [ :q 1, 2 ; :r 3 ] .",
    )
    assert (
        "ex:s ex:p [\n"
        "         ex:q 1,\n"
        "             2 ;\n"
        "         ex:r 3\n"
        "     ] ;\n"
        "     .\n"
    ) in text


def test_turtle_stable_multi_line_siblings_inside_an_inline_node(
    ex_profile, turtle_parser, serialize_turtle
):
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> ."
        " :s :p [ :q [ :a 1 ; :b 2 ], [ :a 1 ; :b 2 ; :c 3 ] ; :r 5 ] .",
    )
    assert (
        "ex:s ex:p [\n"
        "         ex:q [\n"
        "             ex:a 1 ;\n"
        "             ex:b 2 ;\n"
        "             ex:c 3\n"
        "         ], [\n"
        "             ex:a 1 ;\n"
        "             ex:b 2\n"
        "         ] ;\n"
        "         ex:r 5\n"
        "     ] ;\n"
        "     .\n"
    ) in text, text


def test_turtle_stable_multi_line_list_subject_starts_its_own_block(
    ex_profile, turtle_parser, serialize_turtle
):
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . ( [ :a 1 ; :b 2 ] ) :p 1 .",
    )
    assert (
        "(\n"
        "    [\n"
        "        ex:a 1 ;\n"
        "        ex:b 2\n"
        "    ]\n"
        ")\n"
        "    ex:p 1 ;\n"
        "    .\n"
    ) in text


def leading_spaces(text):
    return [len(line) - len(line.lstrip(" ")) for line in text.split("\n")]


def test_turtle_stable_nesting_indent_grows_by_depth_only(
    ex_profile, turtle_parser, serialize_turtle
):
    """Each nested level is four columns deeper than the line it opens on,
    however long the names before it."""
    long_name = ":aPredicateNameLongEnoughToHaveDriftedTheOldLayoutRight"
    levels = 10
    turtle = "@prefix : <http://x/> . :s :p "
    turtle += ("[ :a 1 ; " + long_name + " ") * levels + "1"
    turtle += " ]" * levels + " ."
    text = stable_round_trip(turtle_parser, serialize_turtle, ex_profile, turtle)
    # "ex:s " is five columns, and the deepest level's lines are four
    # columns in from the line it opens on, once per level.
    assert max(leading_spaces(text)) == 5 + 4 * levels


def test_turtle_stable_long_literal_does_not_push_the_next_list_member(
    ex_profile, turtle_parser, serialize_turtle
):
    long_literal = '"' + "x" * 200 + '"'
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . :s :p ( " + long_literal + " [ :a 1 ; :b 2 ] ) .",
    )
    assert (
        "ex:s ex:p (\n"
        "         " + long_literal + "\n"
        "         [\n"
        "             ex:a 1 ;\n"
        "             ex:b 2\n"
        "         ]\n"
        "     ) ;\n"
    ) in text


def write_turtle(graph, serialize_turtle, profile, **kwargs):
    f = StringIO()
    serialize_turtle(graph, f, profile=profile, **kwargs)
    return f.getvalue()


@pytest.mark.parametrize("stable", [False, True])
def test_turtle_aligns_predicates_under_a_subject_of_40_columns(
    primitives, profile, serialize_turtle, stable
):
    subject = primitives.NamedNode("http://x/" + "s" * 29)  # <...> is 40 columns
    graph = primitives.Graph()
    graph.add(
        primitives.Triple(
            subject, primitives.NamedNode("http://x/p"), primitives.Literal("a")
        )
    )
    graph.add(
        primitives.Triple(
            subject, primitives.NamedNode("http://x/q"), primitives.Literal("b")
        )
    )
    text = write_turtle(graph, serialize_turtle, profile, stable=stable)
    name = "<http://x/" + "s" * 29 + ">"
    assert len(name) == 40
    pad = " " * 41
    assert (
        name + ' <http://x/p> "a" ;\n' + pad + '<http://x/q> "b" ;\n' + pad + ".\n"
        in text
    )


@pytest.mark.parametrize("stable", [False, True])
def test_turtle_breaks_after_a_subject_longer_than_40_columns(
    primitives, profile, serialize_turtle, stable
):
    subject = primitives.NamedNode("http://x/" + "s" * 30)  # 41 columns
    graph = primitives.Graph()
    graph.add(
        primitives.Triple(
            subject, primitives.NamedNode("http://x/p"), primitives.Literal("a")
        )
    )
    graph.add(
        primitives.Triple(
            subject, primitives.NamedNode("http://x/q"), primitives.Literal("b")
        )
    )
    text = write_turtle(graph, serialize_turtle, profile, stable=stable)
    name = "<http://x/" + "s" * 30 + ">"
    assert (name + '\n    <http://x/p> "a" ;\n    <http://x/q> "b" ;\n    .\n') in text


@pytest.mark.parametrize(
    "turtle",
    [
        # A node that refers to itself.
        "@prefix : <http://x/> . _:a :p _:a .",
        # An inline node whose object is a shared node.
        "@prefix : <http://x/> . :s :p [ :q _:x ] . :t :p _:x . _:x :a 1 .",
        # A list that contains itself, with inline members.
        "_:l <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> [ <http://x/a> 1 ] ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> _:l .",
        # Inline nodes nested in lists nested in inline nodes.
        "@prefix : <http://x/> . :s :p [ :or ( [ :c :A ] [ :c :B ; :in ( 1 [] ) ] ) ] .",
        # A broken chain written as ordinary triples with an inline tail.
        "@prefix : <http://x/> . :s :p _:c ."
        " _:c <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1 ;"
        " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> [ :q :o ] .",
    ],
)
def test_turtle_stable_inline_shapes_round_trip(
    ex_profile, turtle_parser, serialize_turtle, turtle
):
    stable_round_trip(turtle_parser, serialize_turtle, ex_profile, turtle)


def blank_node_chain(primitives, length):
    """s p [ p [ p ... "end" ] ]: ``length`` blank nodes, each the object of
    exactly one triple."""
    p = primitives.NamedNode("http://x/p")
    graph = primitives.Graph()
    previous = primitives.NamedNode("http://x/s")
    for _ in range(length):
        node = primitives.BlankNode()
        graph.add(primitives.Triple(previous, p, node))
        previous = node
    graph.add(primitives.Triple(previous, p, primitives.Literal("end")))
    return graph


def bracket_nesting(text, opening="[", closing="]"):
    """The deepest nesting of the given brackets in Turtle text that has no
    brackets in literals. ``opening`` and ``closing`` may name several
    characters each, to count [ and ( together."""
    depth = deepest = 0
    for char in text:
        if char in opening:
            depth += 1
            deepest = max(deepest, depth)
        elif char in closing:
            depth -= 1
    assert depth == 0
    return deepest


def test_turtle_stable_caps_inline_nesting_depth(
    primitives, turtle_parser, serialize_turtle
):
    from pymantic.compare import isomorphic
    from pymantic.serializers import MAX_INLINE_DEPTH

    graph = blank_node_chain(primitives, 500)
    profile = primitives.Profile()
    text = stable_turtle(graph, serialize_turtle, profile)
    assert bracket_nesting(text) == MAX_INLINE_DEPTH
    for seed in range(2):
        copy = shuffled_relabelled(graph, seed)
        assert stable_turtle(copy, serialize_turtle, profile) == text
    reparsed = turtle_parser.parse(text)
    assert isomorphic(graph, reparsed)
    assert len(reparsed) == len(graph)


def test_turtle_stable_inline_depth_boundary(primitives, serialize_turtle):
    from pymantic.serializers import MAX_INLINE_DEPTH

    profile = primitives.Profile()
    within = stable_turtle(
        blank_node_chain(primitives, MAX_INLINE_DEPTH), serialize_turtle, profile
    )
    assert "_:" not in within
    assert bracket_nesting(within) == MAX_INLINE_DEPTH
    beyond = stable_turtle(
        blank_node_chain(primitives, MAX_INLINE_DEPTH + 1), serialize_turtle, profile
    )
    # The node past the cap keeps its label: named once as an object and
    # once as the subject of its own block.
    assert beyond.count("_:") == 2
    assert bracket_nesting(beyond) == MAX_INLINE_DEPTH


def nested_list(primitives, depth):
    """s p ((( ... ("end") ... ))): ``depth`` one-member lists, each the
    member of the next."""
    rdf = primitives.Prefix("http://www.w3.org/1999/02/22-rdf-syntax-ns#")
    graph = primitives.Graph()
    member = primitives.Literal("end")
    for _ in range(depth):
        head = primitives.BlankNode()
        graph.add(primitives.Triple(head, rdf("first"), member))
        graph.add(primitives.Triple(head, rdf("rest"), rdf("nil")))
        member = head
    graph.add(
        primitives.Triple(
            primitives.NamedNode("http://x/s"),
            primitives.NamedNode("http://x/p"),
            member,
        )
    )
    return graph


def alternating_chain(primitives, length):
    """s p [ p ( [ p ( ... "end" ) ] ) ]: ``length`` levels alternating an
    inline blank node and a one-member list."""
    rdf = primitives.Prefix("http://www.w3.org/1999/02/22-rdf-syntax-ns#")
    p = primitives.NamedNode("http://x/p")
    graph = primitives.Graph()
    member = primitives.Literal("end")
    for level in range(length):
        node = primitives.BlankNode()
        if level % 2:
            graph.add(primitives.Triple(node, p, member))
        else:
            graph.add(primitives.Triple(node, rdf("first"), member))
            graph.add(primitives.Triple(node, rdf("rest"), rdf("nil")))
        member = node
    graph.add(primitives.Triple(primitives.NamedNode("http://x/s"), p, member))
    return graph


@pytest.mark.parametrize("stable", [False, True])
def test_turtle_caps_collection_nesting_depth(
    primitives, turtle_parser, serialize_turtle, stable
):
    """A list nested deeper than the cap is written without recursing as
    deep as the data: the head past the cap keeps its label and is written
    as a block of rdf:first/rdf:rest triples, which reads back as the same
    list."""
    from pymantic.compare import isomorphic
    from pymantic.serializers import MAX_INLINE_DEPTH

    graph = nested_list(primitives, 500)
    profile = primitives.Profile()
    f = StringIO()
    serialize_turtle(graph, f, profile=profile, stable=stable)
    text = f.getvalue()
    assert bracket_nesting(text, "(", ")") == MAX_INLINE_DEPTH
    assert "rdf:first" in text
    if stable:
        for seed in range(2):
            copy = shuffled_relabelled(graph, seed)
            assert stable_turtle(copy, serialize_turtle, profile) == text
    reparsed = turtle_parser.parse(text)
    assert isomorphic(graph, reparsed)
    assert len(reparsed) == len(graph)


def test_turtle_stable_collection_depth_boundary(
    primitives, turtle_parser, serialize_turtle
):
    from pymantic.compare import isomorphic
    from pymantic.serializers import MAX_INLINE_DEPTH

    profile = primitives.Profile()
    within = stable_turtle(
        nested_list(primitives, MAX_INLINE_DEPTH), serialize_turtle, profile
    )
    assert "_:" not in within
    assert "rdf:first" not in within
    assert bracket_nesting(within, "(", ")") == MAX_INLINE_DEPTH
    graph = nested_list(primitives, MAX_INLINE_DEPTH + 1)
    beyond = stable_turtle(graph, serialize_turtle, profile)
    # The innermost list is past the cap: its head is named once as the
    # member of the list above it and once as the subject of its own
    # rdf:first/rdf:rest block.
    assert beyond.count("_:") == 2
    assert 'rdf:first "end" ;' in beyond
    assert bracket_nesting(beyond, "(", ")") == MAX_INLINE_DEPTH
    reparsed = turtle_parser.parse(beyond)
    assert isomorphic(graph, reparsed)
    assert len(reparsed) == len(graph)


def test_turtle_stable_lists_and_inline_nodes_share_the_depth_cap(
    primitives, turtle_parser, serialize_turtle
):
    from pymantic.compare import isomorphic
    from pymantic.serializers import MAX_INLINE_DEPTH

    graph = alternating_chain(primitives, 200)
    profile = primitives.Profile()
    text = stable_turtle(graph, serialize_turtle, profile)
    assert bracket_nesting(text, "[(", "])") == MAX_INLINE_DEPTH
    for seed in range(2):
        copy = shuffled_relabelled(graph, seed)
        assert stable_turtle(copy, serialize_turtle, profile) == text
    reparsed = turtle_parser.parse(text)
    assert isomorphic(graph, reparsed)
    assert len(reparsed) == len(graph)


# Used prefixes only in stable mode -----------------------------------------


def directives(text):
    return [line for line in text.splitlines() if line.startswith("@")]


def test_turtle_stable_declares_only_used_prefixes(
    primitives, ex_profile, turtle_parser, serialize_turtle
):
    ex_profile.setPrefix("unused", primitives.NamedNode("http://unused/"))
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> . @prefix xsd: <http://www.w3.org/2001/XMLSchema#> ."
        ' :s :p "2020-01-01"^^xsd:date .',
    )
    assert directives(text) == [
        "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .",
        "@prefix ex: <http://x/> .",
    ]


@pytest.mark.parametrize(
    "turtle, declared",
    [
        ("@prefix : <http://x/> . :s :p 1 .", False),
        ("@prefix : <http://x/> . :s a :C .", True),
        ("@prefix : <http://x/> . :s :p () .", True),
        (
            "@prefix : <http://x/> . :s :p _:l . _:l :q :o ;"
            " <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1 ;"
            " <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> () .",
            True,
        ),
    ],
)
def test_turtle_stable_declares_rdf_exactly_when_written(
    ex_profile, turtle_parser, serialize_turtle, turtle, declared
):
    text = stable_round_trip(turtle_parser, serialize_turtle, ex_profile, turtle)
    rdf_line = "@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> ."
    assert (rdf_line in directives(text)) == declared
    assert ("rdf:" in text.split("\n", len(directives(text)))[-1]) == declared


def test_turtle_stable_prefix_unused_when_local_name_falls_back_to_iri(
    primitives, ex_profile, turtle_parser, serialize_turtle
):
    ex_profile.setPrefix("y", primitives.NamedNode("http://y/"))
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "<http://x/a[b]> <http://y/p> <http://y/o> .",
    )
    assert directives(text) == ["@prefix y: <http://y/> ."]
    assert "<http://x/a[b]> y:p y:o ;" in text


def test_turtle_stable_exact_output(ex_profile, turtle_parser, serialize_turtle):
    text = stable_round_trip(
        turtle_parser,
        serialize_turtle,
        ex_profile,
        "@prefix : <http://x/> ."
        " :Shape :property [ :path :age ; :in ( 1 2 ) ; :node [ :class :Age ] ] ;"
        ' :label "Shape" ; :type :NodeShape .',
    )
    assert text == (
        "@prefix ex: <http://x/> .\n"
        'ex:Shape ex:label "Shape" ;\n'
        "         ex:property [\n"
        "             ex:in (1 2) ;\n"
        "             ex:node [ ex:class ex:Age ] ;\n"
        "             ex:path ex:age\n"
        "         ] ;\n"
        "         ex:type ex:NodeShape ;\n"
        "         .\n"
        "\n"
    )


def test_turtle_default_mode_declares_every_prefix(
    primitives, ex_profile, turtle_parser, serialize_turtle
):
    ex_profile.setPrefix("unused", primitives.NamedNode("http://unused/"))
    graph = turtle_parser.parse("@prefix : <http://x/> . :s :p 1 .")
    f = StringIO()
    serialize_turtle(graph, f, profile=ex_profile)
    assert directives(f.getvalue()) == [
        "@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .",
        "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .",
        "@prefix ex: <http://x/> .",
        "@prefix unused: <http://unused/> .",
    ]


def test_ntriples_stable_sorts_lines_with_canonical_labels(primitives, turtle_parser):
    from pymantic.compare import canonical_labels

    graph = turtle_parser.parse(STABLE_SHAPES)
    labels = canonical_labels(graph)
    f = StringIO()
    serialize_ntriples(graph, f, stable=True)
    lines = f.getvalue().splitlines(keepends=True)
    assert lines == sorted(lines)
    assert len(lines) == len(graph)
    assert all(line.endswith(" .\n") for line in lines)
    for label in labels.values():
        assert any("_:" + label + " " in line for line in lines)
    for seed in range(4):
        g = StringIO()
        serialize_ntriples(shuffled_relabelled(graph, seed), g, stable=True)
        assert g.getvalue() == f.getvalue()
    reparsed = ntriples_parser.parse_string(f.getvalue())
    from pymantic.compare import isomorphic

    assert isomorphic(graph, reparsed)


def test_ntriples_default_output_unchanged_by_stable_keyword(primitives):
    p = primitives.NamedNode("http://x/p")
    graph = primitives.Graph()
    for name in ("c", "a"):
        graph.add(primitives.Triple(primitives.NamedNode("http://x/" + name), p, p))
    plain, explicit = StringIO(), StringIO()
    serialize_ntriples(graph, plain)
    serialize_ntriples(graph, explicit, stable=False)
    assert plain.getvalue() == explicit.getvalue()
    assert plain.getvalue().startswith("<http://x/c>")


def test_nquads_stable_sorts_lines_with_canonical_labels(primitives):
    import random

    from pymantic.serializers import serialize_nquads

    p = primitives.NamedNode("http://x/p")
    g1, g2 = primitives.NamedNode("http://x/g1"), primitives.NamedNode("http://x/g2")

    def build(seed):
        a, b = primitives.BlankNode(), primitives.BlankNode()
        quads = [
            primitives.Quad(a, p, primitives.NamedNode("http://x/o"), g1),
            primitives.Quad(a, p, b, g2),
            primitives.Quad(b, p, primitives.Literal("v"), None),
            primitives.Quad(primitives.NamedNode("http://x/s"), p, b, None),
        ]
        random.Random(seed).shuffle(quads)
        dataset = primitives.Dataset()
        dataset.addAll(quads)
        return dataset

    f = StringIO()
    serialize_nquads(build(0), f, stable=True)
    lines = f.getvalue().splitlines(keepends=True)
    assert lines == sorted(lines)
    assert len(lines) == 4
    assert "_:b0 " not in f.getvalue()
    assert any(line.endswith(" <http://x/g2> .\n") for line in lines)
    for seed in range(1, 4):
        g = StringIO()
        serialize_nquads(build(seed), g, stable=True)
        assert g.getvalue() == f.getvalue()


def test_nquads_stable_accepts_parsed_quads(primitives):
    from pymantic.parsers import nquads_parser
    from pymantic.serializers import serialize_nquads

    text = "_:x <http://x/p> _:y <http://x/g> .\n" '_:y <http://x/p> "v" .\n'
    f = StringIO()
    serialize_nquads(nquads_parser.parse_string(text), f, stable=True)
    lines = f.getvalue().splitlines()
    assert len(lines) == 2
    assert lines[0].endswith(" <http://x/g> .") or lines[1].endswith(" <http://x/g> .")
    assert "_:x" not in f.getvalue()


def equivalent_string_graphs(primitives):
    """Three graphs that are one RDF graph: "v" as a simple literal, as an
    explicit xsd:string, and as both written forms at once. The two forms are
    one term, so the third graph holds one triple like the others."""
    s, p = primitives.NamedNode("http://x/s"), primitives.NamedNode("http://x/p")
    simple = primitives.Literal("v")
    typed = primitives.Literal("v", datatype=primitives.XSD_STRING)
    assert simple == typed
    return [
        primitives.Graph().addAll(primitives.Triple(s, p, o) for o in objects)
        for objects in ([simple], [typed], [simple, typed])
    ]


def test_ntriples_stable_writes_equivalent_literals_once(primitives):
    outputs = []
    for graph in equivalent_string_graphs(primitives):
        f = StringIO()
        serialize_ntriples(graph, f, stable=True)
        outputs.append(f.getvalue())
    assert outputs[0] == outputs[1] == outputs[2]
    assert outputs[2] == '<http://x/s> <http://x/p> "v" .\n'


def test_ntriples_default_output_writes_equivalent_literals_once(primitives):
    """Default output writes whatever the graph holds, and the graph holds
    the value once however it was written."""
    graph = equivalent_string_graphs(primitives)[2]
    f = StringIO()
    serialize_ntriples(graph, f)
    assert f.getvalue().count('"v"') == 1


def test_nquads_stable_writes_equivalent_literals_once(primitives):
    from pymantic.serializers import serialize_nquads

    g = primitives.NamedNode("http://x/g")
    outputs = []
    for graph in equivalent_string_graphs(primitives):
        dataset = primitives.Dataset()
        for triple in graph:
            dataset.add(primitives.Quad(*triple, g))
        f = StringIO()
        serialize_nquads(dataset, f, stable=True)
        outputs.append(f.getvalue())
    assert outputs[0] == outputs[1] == outputs[2]
    assert outputs[2] == '<http://x/s> <http://x/p> "v" <http://x/g> .\n'


def test_turtle_stable_writes_equivalent_literals_once(primitives, serialize_turtle):
    outputs = [
        stable_turtle(graph, serialize_turtle, primitives.Profile())
        for graph in equivalent_string_graphs(primitives)
    ]
    assert outputs[0] == outputs[1] == outputs[2]
    assert outputs[2].count('"v"') == 1


def test_turtle_default_output_writes_equivalent_literals_once(
    primitives, serialize_turtle
):
    """Default output writes whatever the graph holds, and the graph holds
    the value once however it was written."""
    graph = equivalent_string_graphs(primitives)[2]
    f = StringIO()
    serialize_turtle(graph, f)
    assert f.getvalue().count('"v"') == 1


def test_turtle_stable_keeps_distinct_blank_nodes_that_render_alike(
    primitives, turtle_parser, serialize_turtle
):
    """Two empty blank nodes are two terms even though both are written []."""
    from pymantic.compare import isomorphic

    graph = turtle_parser.parse("<http://x/s> <http://x/p> [] , [] .")
    text = stable_turtle(graph, serialize_turtle, primitives.Profile())
    assert text.count("[]") == 2
    assert isomorphic(graph, turtle_parser.parse(text))


def test_turtle_stable_collection_head_with_equivalent_literal_firsts(
    primitives, serialize_turtle
):
    """A list cell whose rdf:first is asserted in both written literal forms
    (a simple literal and one typed xsd:string) is still one well-formed
    one-element list -- RDF 1.1 Concepts 3.3 makes the two forms one term --
    and is written as a collection exactly as if it held only one form."""
    rdf = primitives.Prefix("http://www.w3.org/1999/02/22-rdf-syntax-ns#")
    s, p = primitives.NamedNode("http://x/s"), primitives.NamedNode("http://x/p")

    def build(literals):
        graph = primitives.Graph()
        head = primitives.BlankNode()
        for literal in literals:
            graph.add(primitives.Triple(head, rdf("first"), literal))
        graph.add(primitives.Triple(head, rdf("rest"), rdf("nil")))
        graph.add(primitives.Triple(s, p, head))
        return graph

    mixed = build(
        [
            primitives.Literal("v"),
            primitives.Literal("v", datatype=primitives.XSD_STRING),
        ]
    )
    single = build([primitives.Literal("v")])
    profile = primitives.Profile()
    mixed_text = stable_turtle(mixed, serialize_turtle, profile)
    single_text = stable_turtle(single, serialize_turtle, profile)
    assert mixed_text == single_text
    assert '("v")' in mixed_text


def mixed_literal_forms_graph(primitives):
    """A graph holding a value written in both literal forms (a simple
    literal and one typed xsd:string) at once, in three subject-less
    positions: the objects of an ordinary predicate, inside an inline blank
    node, and as a list cell's rdf:first. Isomorphic to, and one RDF graph
    with, ``single_literal_form_graph``."""
    rdf = primitives.Prefix("http://www.w3.org/1999/02/22-rdf-syntax-ns#")
    s = primitives.NamedNode("http://x/s")
    p1 = primitives.NamedNode("http://x/p1")
    p2 = primitives.NamedNode("http://x/p2")
    p3 = primitives.NamedNode("http://x/p3")
    q = primitives.NamedNode("http://x/q")

    def forms(value):
        return [
            primitives.Literal(value),
            primitives.Literal(value, datatype=primitives.XSD_STRING),
        ]

    graph = primitives.Graph()
    for literal in forms("v"):
        graph.add(primitives.Triple(s, p1, literal))
    inline_node = primitives.BlankNode()
    graph.add(primitives.Triple(s, p2, inline_node))
    for literal in forms("w"):
        graph.add(primitives.Triple(inline_node, q, literal))
    head = primitives.BlankNode()
    for literal in forms("x"):
        graph.add(primitives.Triple(head, rdf("first"), literal))
    graph.add(primitives.Triple(head, rdf("rest"), rdf("nil")))
    graph.add(primitives.Triple(s, p3, head))
    return graph


def single_literal_form_graph(primitives):
    """The graph ``mixed_literal_forms_graph`` is equivalent to, with each
    position holding only one literal form."""
    rdf = primitives.Prefix("http://www.w3.org/1999/02/22-rdf-syntax-ns#")
    s = primitives.NamedNode("http://x/s")
    p1 = primitives.NamedNode("http://x/p1")
    p2 = primitives.NamedNode("http://x/p2")
    p3 = primitives.NamedNode("http://x/p3")
    q = primitives.NamedNode("http://x/q")

    graph = primitives.Graph()
    graph.add(primitives.Triple(s, p1, primitives.Literal("v")))
    inline_node = primitives.BlankNode()
    graph.add(primitives.Triple(s, p2, inline_node))
    graph.add(primitives.Triple(inline_node, q, primitives.Literal("w")))
    head = primitives.BlankNode()
    graph.add(primitives.Triple(head, rdf("first"), primitives.Literal("x")))
    graph.add(primitives.Triple(head, rdf("rest"), rdf("nil")))
    graph.add(primitives.Triple(s, p3, head))
    return graph


def test_turtle_stable_mixed_literal_forms_byte_identical(primitives, serialize_turtle):
    profile = primitives.Profile()
    mixed_text = stable_turtle(
        mixed_literal_forms_graph(primitives), serialize_turtle, profile
    )
    single_text = stable_turtle(
        single_literal_form_graph(primitives), serialize_turtle, profile
    )
    assert mixed_text == single_text
    assert mixed_text.count('"v"') == 1
    assert mixed_text.count('"w"') == 1
    assert mixed_text.count('"x"') == 1


def test_ntriples_stable_mixed_literal_forms_byte_identical(primitives):
    f_mixed, f_single = StringIO(), StringIO()
    serialize_ntriples(mixed_literal_forms_graph(primitives), f_mixed, stable=True)
    serialize_ntriples(single_literal_form_graph(primitives), f_single, stable=True)
    assert f_mixed.getvalue() == f_single.getvalue()


def test_nquads_stable_mixed_literal_forms_byte_identical(primitives):
    from pymantic.serializers import serialize_nquads

    g = primitives.NamedNode("http://x/g")

    def as_dataset(graph):
        dataset = primitives.Dataset()
        for triple in graph:
            dataset.add(primitives.Quad(*triple, g))
        return dataset

    f_mixed, f_single = StringIO(), StringIO()
    serialize_nquads(
        as_dataset(mixed_literal_forms_graph(primitives)), f_mixed, stable=True
    )
    serialize_nquads(
        as_dataset(single_literal_form_graph(primitives)), f_single, stable=True
    )
    assert f_mixed.getvalue() == f_single.getvalue()


def nested_list_as_subject(primitives, depth):
    """(((...("end")...))) :q :r .: ``depth`` one-member lists, each nested
    in the next, with the outermost list as the subject of a statement, so
    plan_collections classifies it as an ``as_subject`` collection (an
    ``( ... ) p o .`` statement) rather than as the object of one."""
    rdf = primitives.Prefix("http://www.w3.org/1999/02/22-rdf-syntax-ns#")
    graph = primitives.Graph()
    member = primitives.Literal("end")
    head = None
    for _ in range(depth):
        head = primitives.BlankNode()
        graph.add(primitives.Triple(head, rdf("first"), member))
        graph.add(primitives.Triple(head, rdf("rest"), rdf("nil")))
        member = head
    graph.add(
        primitives.Triple(
            head,
            primitives.NamedNode("http://x/q"),
            primitives.NamedNode("http://x/r"),
        )
    )
    return graph


def test_turtle_stable_collection_subject_depth_boundary(
    primitives, turtle_parser, serialize_turtle
):
    """Members nested beneath a collection subject count the subject's own
    enclosing '(' as one level of nesting, so the cap lands in the same
    place as for a list nested under an ordinary collection object (compare
    test_turtle_stable_collection_depth_boundary)."""
    from pymantic.compare import isomorphic
    from pymantic.serializers import MAX_INLINE_DEPTH

    profile = primitives.Profile()
    within = stable_turtle(
        nested_list_as_subject(primitives, MAX_INLINE_DEPTH), serialize_turtle, profile
    )
    assert "_:" not in within
    assert "rdf:first" not in within
    assert bracket_nesting(within, "(", ")") == MAX_INLINE_DEPTH

    graph = nested_list_as_subject(primitives, MAX_INLINE_DEPTH + 1)
    beyond = stable_turtle(graph, serialize_turtle, profile)
    # The innermost list is past the cap: its head is named once as the
    # member of the list above it and once as the subject of its own
    # rdf:first/rdf:rest block.
    assert beyond.count("_:") == 2
    assert 'rdf:first "end" ;' in beyond
    assert bracket_nesting(beyond, "(", ")") == MAX_INLINE_DEPTH
    reparsed = turtle_parser.parse(beyond)
    assert isomorphic(graph, reparsed)
    assert len(reparsed) == len(graph)


def test_stable_serializers_raise_undecidable(primitives, serialize_turtle):
    from pymantic.compare import Undecidable
    from pymantic.serializers import serialize_nquads

    p = primitives.NamedNode("http://x/p")
    nodes = [primitives.BlankNode() for _ in range(10)]
    graph = primitives.Graph()
    for s in nodes:
        for o in nodes:
            graph.add(primitives.Triple(s, p, o))
    with pytest.raises(Undecidable):
        serialize_turtle(graph, StringIO(), stable=True)
    with pytest.raises(Undecidable):
        serialize_ntriples(graph, StringIO(), stable=True)
    dataset = primitives.Dataset()
    for triple in graph:
        dataset.add(primitives.Quad(*triple, None))
    with pytest.raises(Undecidable):
        serialize_nquads(dataset, StringIO(), stable=True)


class MatchLookupGraph(Graph):
    """A graph whose Triple-free lookups are read out of match(), the
    reference the real lookups must agree with."""

    def subjects(self, predicate=None, object=None):
        if predicate is None and object is None:
            return super().subjects()
        return (t.subject for t in self.match(None, predicate, object))

    def predicates(self, subject=None, object=None):
        if subject is None and object is None:
            return super().predicates()
        return (t.predicate for t in self.match(subject, None, object))

    def objects(self, subject=None, predicate=None):
        if subject is None and predicate is None:
            return super().objects()
        return (t.object for t in self.match(subject, predicate, None))

    def predicate_objects(self, subject):
        return ((t.predicate, t.object) for t in self.match(subject, None, None))


TURTLE_TESTS = pathlib.Path(__file__).parent / "w3c" / "rdf11" / "rdf-turtle"


@functools.cache
def turtle_fixture_triples():
    """The triples of every W3C Turtle evaluation test the manifest lists."""
    from pymantic.parsers import turtle_parser

    manifest = (TURTLE_TESTS / "manifest.ttl").read_text()
    fixtures = {}
    for path in sorted(TURTLE_TESTS.glob("*.ttl")):
        if "<%s>" % path.name not in manifest or not path.with_suffix(".nt").exists():
            continue
        graph = turtle_parser.parse(
            path.read_bytes(), base="http://www.w3.org/2013/TurtleTests/" + path.name
        )
        fixtures[path.name] = list(graph)
    return fixtures


def generated_triples(seed):
    """Triples with collections of every shape the writer plans for (an
    object, a subject with other predicates, nested in another collection,
    referenced twice, malformed) and blank nodes nested, shared and in
    cycles."""
    from pymantic.primitives import BlankNode, Literal
    from pymantic.serializers import RDF_FIRST, RDF_NIL, RDF_REST

    rng = random.Random(seed)
    iris = [NamedNode("http://e/%d" % i) for i in range(5)]
    literals = [Literal("x"), Literal("y", "en"), Literal("1", datatype=iris[0])]
    blanks = [BlankNode() for _ in range(6)]
    triples = []
    for _ in range(rng.randrange(10, 30)):
        triples.append(
            Triple(
                rng.choice(iris + blanks),
                rng.choice(iris),
                rng.choice(iris + literals + blanks),
            )
        )
    heads = []
    for _ in range(rng.randrange(1, 5)):
        cells = [BlankNode() for _ in range(rng.randrange(1, 4))]
        for i, cell in enumerate(cells):
            if heads and rng.random() < 0.5:
                first = heads.pop()
            else:
                first = rng.choice(iris + literals + blanks)
            triples.append(Triple(cell, NamedNode(RDF_FIRST), first))
            rest = cells[i + 1] if i + 1 < len(cells) else NamedNode(RDF_NIL)
            triples.append(Triple(cell, NamedNode(RDF_REST), rest))
        shape = rng.choice(["object", "subject", "nested", "twice", "malformed"])
        if shape == "object":
            triples.append(Triple(rng.choice(iris), iris[1], cells[0]))
        elif shape == "subject":
            triples.append(Triple(cells[0], iris[2], rng.choice(literals)))
        elif shape == "nested":
            heads.append(cells[0])
        elif shape == "twice":
            triples.append(Triple(iris[3], iris[1], cells[0]))
            triples.append(Triple(iris[4], iris[1], cells[0]))
        else:
            triples.append(Triple(rng.choice(cells), NamedNode(RDF_FIRST), iris[2]))
    for head in heads:
        triples.append(Triple(iris[0], iris[2], head))
    return triples


def written_turtle(graph, stable):
    from pymantic.primitives import Profile
    from pymantic.serializers import serialize_turtle

    profile = Profile()
    profile.setPrefix("e", NamedNode("http://e/"))
    out = StringIO()
    serialize_turtle(graph, out, profile=profile, stable=stable)
    return out.getvalue()


def test_turtle_written_through_lookups_equals_written_through_match():
    inputs = dict(turtle_fixture_triples())
    assert len(inputs) > 100
    inputs.update(
        ("generated %d" % seed, generated_triples(seed)) for seed in range(40)
    )
    for name, triples in inputs.items():
        graph = Graph().addAll(triples)
        reference = MatchLookupGraph().addAll(triples)
        for stable in (False, True):
            assert written_turtle(graph, stable) == written_turtle(reference, stable), (
                name,
                stable,
            )


def test_ntriples_and_nquads_write_triple_terms_and_directions(primitives):
    from pymantic.parsers import nquads_parser
    from pymantic.serializers import serialize_nquads

    nt = '<http://x/s> <http://x/p> <<( <http://x/a> <http://x/b> "c"@en--rtl )>> .\n'
    out = StringIO()
    serialize_ntriples(ntriples_parser.parse(nt), out)
    assert out.getvalue() == nt

    nq = nt[: -len(" .\n")] + " <http://x/g> .\n"
    out = StringIO()
    serialize_nquads(nquads_parser.parse(nq), out)
    assert out.getvalue() == nq


# RDF 1.2 Turtle ------------------------------------------------------------


def ex(local):
    return NamedNode("http://x/" + local)


def written_turtle_of(graph, stable):
    from pymantic.serializers import serialize_turtle

    out = StringIO()
    serialize_turtle(graph, out, stable=stable)
    return out.getvalue()


@pytest.mark.parametrize("stable", [False, True])
def test_turtle_writes_triple_terms_and_directions(turtle_parser, stable):
    from pymantic.primitives import Literal
    import tests.oracle

    graph = Graph().addAll(
        [
            Triple(
                ex("r"),
                ex("reifies"),
                Triple(ex("a"), ex("b"), Literal("c", "he", direction="rtl")),
            ),
            Triple(ex("r"), ex("label"), Literal("d", "en", direction="ltr")),
        ]
    )
    text = written_turtle_of(graph, stable)
    assert "<<( " in text
    assert '"c"@he--rtl' in text
    assert '"d"@en--ltr' in text
    tests.oracle.require_oracle()
    assert tests.oracle.isomorphic(turtle_parser.parse(text), graph)
    assert tests.oracle.parse_dataset(text, ".ttl") == tests.oracle.to_pyoxigraph(graph)


@pytest.mark.parametrize("stable", [False, True])
def test_blank_node_only_inside_triple_term_keeps_its_label(turtle_parser, stable):
    from pymantic.primitives import BlankNode, Literal
    import tests.oracle

    x = BlankNode()
    graph = Graph().addAll(
        [
            Triple(ex("r"), ex("reifies"), Triple(x, ex("p"), ex("o"))),
            Triple(x, ex("name"), Literal("only here")),
        ]
    )
    text = written_turtle_of(graph, stable)
    assert "[" not in text
    tests.oracle.require_oracle()
    assert tests.oracle.isomorphic(turtle_parser.parse(text), graph)
    assert tests.oracle.parse_dataset(text, ".ttl") == tests.oracle.to_pyoxigraph(graph)


@pytest.mark.parametrize("stable", [False, True])
def test_blank_node_in_triple_term_and_once_an_object_is_not_inlined(
    turtle_parser, stable
):
    # Referenced once as an object, the blank node would otherwise be
    # written as [ ... ] there, unlabelled, and the triple term's label
    # would name a different node.
    from pymantic.primitives import BlankNode, Literal
    import tests.oracle

    x = BlankNode()
    inner = BlankNode()
    graph = Graph().addAll(
        [
            Triple(ex("s"), ex("q"), x),
            Triple(x, ex("name"), Literal("n")),
            Triple(
                ex("r"),
                ex("reifies"),
                Triple(ex("a"), ex("b"), Triple(x, ex("p"), inner)),
            ),
            Triple(ex("t"), ex("q"), inner),
        ]
    )
    text = written_turtle_of(graph, stable)
    assert "[" not in text
    tests.oracle.require_oracle()
    assert tests.oracle.isomorphic(turtle_parser.parse(text), graph)
    assert tests.oracle.parse_dataset(text, ".ttl") == tests.oracle.to_pyoxigraph(graph)


@pytest.mark.parametrize("stable", [False, True])
def test_list_head_in_triple_term_is_not_written_as_a_collection(turtle_parser, stable):
    import tests.oracle

    text = (
        "@prefix : <http://x/> .\n"
        "_:l <http://www.w3.org/1999/02/22-rdf-syntax-ns#first> 1 ;\n"
        "    <http://www.w3.org/1999/02/22-rdf-syntax-ns#rest> () .\n"
        ":s :q _:l .\n"
        ":r :reifies <<( :a :b _:l )>> .\n"
    )
    graph = turtle_parser.parse(text)
    written = written_turtle_of(graph, stable)
    assert "(" not in written.replace("<<(", "")
    tests.oracle.require_oracle()
    assert tests.oracle.isomorphic(turtle_parser.parse(written), graph)
    assert tests.oracle.parse_dataset(written, ".ttl") == tests.oracle.parse_dataset(
        text, ".ttl"
    )


def test_stable_turtle_with_triple_terms_is_stable(turtle_parser):
    graph = turtle_parser.parse(
        "@prefix : <http://x/> .\n"
        ':r :reifies <<( _:a :b "c"@he--rtl )>> , <<( :a :b _:c )>> , :z , _:d .\n'
        ":r :reifies <<( _:d :b <<( _:a :p _:c )>> )>> .\n"
        '_:a :name "a" . _:c :name "c" . _:d :name "d" .\n'
    )
    first = written_turtle_of(graph, True)
    for seed in (1, 2):
        copy = shuffled_relabelled(graph, seed)
        assert written_turtle_of(copy, True) == first


def test_plain_statement_lines_preserve_order_and_escaping(primitives):
    from pymantic.serializers import _nt_line, serialize_nquads

    s, p = NamedNode("urn:s"), NamedNode("urn:p")
    name = primitives.BlankNode()
    obj = primitives.Literal('line\n"quoted"', "en")
    graph = Graph().add(Triple(s, p, obj)).add(Triple(name, p, s))
    dataset = primitives.Dataset()
    dataset.add_graph(graph, named=name)
    dataset.add(primitives.Quad(s, p, obj, None))
    for source, write in ((graph, serialize_ntriples), (dataset, serialize_nquads)):
        expected = "".join(map(str, source))
        assert "".join(_nt_line(*row) for row in source._term_rows()) == expected
        for items in (source, iter(source)):
            output = StringIO()
            write(items, output)
            assert output.getvalue() == expected


@pytest.mark.parametrize("stable", [False, True])
def test_pretty_turtle_school(turtle_parser, serialize_turtle, stable):
    from pymantic.compare import isomorphic

    graph = turtle_parser.parse("""
        @prefix s: <http://schema.org/> .
        [] s:name "Summerfield" ; a s:EducationalOrganization ;
           s:areaServed [ s:name "Santa Rosa" ; a s:City ] ;
           s:address [ a s:PostalAddress ; s:streetAddress "123 School Road" ;
                       s:addressLocality "Santa Rosa" ] .
    """)
    out = StringIO()
    serialize_turtle(graph, out, pretty=True, stable=stable)
    assert out.getvalue() == """@prefix schema: <http://schema.org/> .

[] a schema:EducationalOrganization ;
    schema:name "Summerfield" ;
    schema:address [
        a schema:PostalAddress ;
        schema:addressLocality "Santa Rosa" ;
        schema:streetAddress "123 School Road"
    ] ;
    schema:areaServed [ a schema:City ; schema:name "Santa Rosa" ] .
"""
    assert isomorphic(graph, turtle_parser.parse(out.getvalue()))


@pytest.mark.parametrize("scheme", ["http", "https"])
def test_pretty_schema_prefix(turtle_parser, serialize_turtle, scheme):
    graph = turtle_parser.parse(f'<urn:s> <{scheme}://schema.org/name> "Foo" .')
    out = StringIO()
    serialize_turtle(graph, out, pretty=True)
    assert f"@prefix schema: <{scheme}://schema.org/> ." in out.getvalue()
    assert 'schema:name "Foo" .' in out.getvalue()


def test_pretty_preserves_prefix_bindings_and_shared_nodes(
    turtle_parser, serialize_turtle, profile
):
    from pymantic.compare import isomorphic

    graph = turtle_parser.parse(
        """
        @prefix schema: <urn:local:> .
        schema:s a <http://schema.org/Thing> ;
            schema:p _:shared, schema:b ;
            <https://schema.org/name> "test" .
        _:shared schema:self _:shared ; schema:list (schema:a schema:b) .
    """,
        profile=profile,
    )
    original = dict(profile.prefixes)
    out = StringIO()
    serialize_turtle(graph, out, pretty=True, profile=profile)
    text = out.getvalue()
    assert dict(profile.prefixes) == original
    assert "@prefix schema: <urn:local:> ." in text
    assert "schema:list (schema:a schema:b)" in text
    assert "schema:p _:" in text
    assert isomorphic(graph, turtle_parser.parse(text))


def test_pretty_types_do_not_change_other_uses_of_rdf_type(
    turtle_parser, serialize_turtle
):
    from pymantic.compare import isomorphic

    graph = turtle_parser.parse("""
        @prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
        rdf:type a <http://schema.org/Thing> ; <urn:see> rdf:type .
    """)
    out = StringIO()
    serialize_turtle(graph, out, pretty=True)
    assert "rdf:type a schema:Thing ;" in out.getvalue()
    assert "<urn:see> rdf:type ." in out.getvalue()
    assert isomorphic(graph, turtle_parser.parse(out.getvalue()))


def test_pretty_stable_cycles_and_nested_values(turtle_parser, serialize_turtle):
    from pymantic.compare import isomorphic

    data = [
        "_:a <urn:next> _:b .",
        "_:b <urn:next> _:a .",
        '[] <urn:quoted> <<( _:a <urn:p> "text"@en--ltr )>> .',
        '[] <urn:members> [ <urn:name> "One" ], [ <urn:name> "Two" ], [ <urn:name> "Three" ] .',
    ]
    outputs = []
    for lines in (data, reversed(data)):
        graph = turtle_parser.parse("\n".join(lines))
        out = StringIO()
        serialize_turtle(graph, out, pretty=True, stable=True)
        text = out.getvalue()
        assert isomorphic(graph, turtle_parser.parse(text))
        assert "<urn:members>\n        [ <urn:name>" in text
        outputs.append(text)
    assert outputs[0] == outputs[1]
