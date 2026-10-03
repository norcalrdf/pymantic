"""Parse RDF serialized as turtle files.

Usage::

  from pymantic.parsers.lark import turtle_parser
  graph = turtle_parser.parse(io.open('a_file.ttl', mode='rt'))
  graph2 = turtle_parser.parse('''@prefix p: <http://a.example/s>.
  p: <http://a.example/p> <http://a.example/o> .''')

To keep a document's own prefixes for writing it back out, pass a
:class:`~pymantic.primitives.Profile`; the document's declarations are
recorded there (prefixes already in the profile are not used to read it)::

  profile = Profile()
  graph = turtle_parser.parse(data, profile=profile)
  serialize_turtle(graph, f, profile=profile, stable=True)

Unlike :mod:`pymantic.parsers.lark.ntriples`, this parser cannot efficiently
parse turtle line by line. If a file-like object is provided, the entire file
will be read into memory and parsed there.
"""

from lark import Lark, Transformer, Tree
from lark.lexer import Token
import re

from pymantic.parsers.base import BaseParser
from pymantic.primitives import BlankNode, Literal, NamedNode, Triple
from pymantic.util import decode_literal, grouper, resolve_iri

RDF_TYPE = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
RDF_NIL = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#nil")
RDF_FIRST = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#first")
RDF_REST = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#rest")

XSD_DECIMAL = NamedNode("http://www.w3.org/2001/XMLSchema#decimal")
XSD_DOUBLE = NamedNode("http://www.w3.org/2001/XMLSchema#double")
XSD_INTEGER = NamedNode("http://www.w3.org/2001/XMLSchema#integer")
XSD_BOOLEAN = NamedNode("http://www.w3.org/2001/XMLSchema#boolean")
XSD_STRING = NamedNode("http://www.w3.org/2001/XMLSchema#string")


grammar = r"""turtle_doc: statement*
?statement: directive | triples "."
directive: prefix_id | base | sparql_prefix | sparql_base
prefix_id: "@prefix" PNAME_NS IRIREF "."
base: BASE_DIRECTIVE IRIREF "."
sparql_base: /BASE/i IRIREF
sparql_prefix: /PREFIX/i PNAME_NS IRIREF
triples: subject predicate_object_list
       | blank_node_property_list predicate_object_list?
predicate_object_list: verb object_list (";" (verb object_list)?)*
object_list: object ("," object)*
?verb: predicate | /a/
?subject: iri | blank_node | collection
?predicate: iri
?object: iri | blank_node | collection | blank_node_property_list | literal
       | triple_term
triple_term: "<<(" tt_subject verb tt_object ")>>"
?tt_subject: iri | blank_node
?tt_object: iri | blank_node | literal | triple_term
?literal: rdf_literal | numeric_literal | boolean_literal
blank_node_property_list: "[" predicate_object_list "]"
collection: "(" object* ")"
numeric_literal: INTEGER | DECIMAL | DOUBLE
rdf_literal: string (LANGTAG | "^^" iri)?
boolean_literal: /true|false/
string: STRING_LITERAL_QUOTE
      | STRING_LITERAL_SINGLE_QUOTE
      | STRING_LITERAL_LONG_SINGLE_QUOTE
      | STRING_LITERAL_LONG_QUOTE
iri: IRIREF | prefixed_name
prefixed_name: PNAME_LN | PNAME_NS
blank_node: BLANK_NODE_LABEL | ANON

BASE_DIRECTIVE: "@base"
IRIREF: "<" (/[^\x00-\x20<>"{}|^`\\]/ | UCHAR)* ">"
PNAME_NS: PN_PREFIX? ":"
PNAME_LN: PNAME_NS PN_LOCAL
BLANK_NODE_LABEL: "_:" (PN_CHARS_U | /[0-9]/) ((PN_CHARS | ".")* PN_CHARS)?
LANGTAG: "@" /[a-zA-Z]+/ ("-" /[a-zA-Z0-9]+/)* ("--" ("ltr" | "rtl"))?
INTEGER: /[+-]?[0-9]+/
DECIMAL: /[+-]?[0-9]*/ "." /[0-9]+/
DOUBLE: /[+-]?/ (/[0-9]+/ "." /[0-9]*/ EXPONENT
      | "." /[0-9]+/ EXPONENT | /[0-9]+/ EXPONENT)
EXPONENT: /[eE][+-]?[0-9]+/
STRING_LITERAL_QUOTE: "\"" (/[^\x22\\\x0A\x0D]/ | ECHAR | UCHAR)* "\""
STRING_LITERAL_SINGLE_QUOTE: "'" (/[^\x27\\\x0A\x0D]/ | ECHAR | UCHAR)* "'"
STRING_LITERAL_LONG_SINGLE_QUOTE: "'''" (/'|''/? (/[^'\\]/ | ECHAR | UCHAR))* "'''"
STRING_LITERAL_LONG_QUOTE: "\"\"\"" (/"|""/? (/[^"\\]/ | ECHAR | UCHAR))* "\"\"\""
UCHAR: "\\u" HEX~4 | "\\U" HEX~8
ECHAR: "\\" /[tbnrf"'\\]/
WS: /[\x20\x09\x0D\x0A]/
ANON: "[" WS* "]"
PN_CHARS_BASE: /[A-Za-z\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u02FF\u0370-\u037D\u037F-\u1FFF\u200C-\u200D\u2070-\u218F\u2C00-\u2FEF\u3001-\uD7FF\uF900-\uFDCF\uFDF0-\uFFFD\U00010000-\U000EFFFF]/
PN_CHARS_U: PN_CHARS_BASE | "_"
PN_CHARS: PN_CHARS_U | /[\-0-9\u00B7\u0300-\u036F\u203F-\u2040]/
PN_PREFIX: PN_CHARS_BASE ((PN_CHARS | ".")* PN_CHARS)?
PN_LOCAL: (PN_CHARS_U | ":" | /[0-9]/ | PLX) ((PN_CHARS | "." | ":" | PLX)* (PN_CHARS | ":" | PLX))?
PLX: PERCENT | PN_LOCAL_ESC
PERCENT: "%" HEX~2
HEX: /[0-9A-Fa-f]/
PN_LOCAL_ESC: "\\" /[_~\.\-!$&'()*+,;=\/?#@%]/

%ignore WS
COMMENT: "#" /[^\n]/*
%ignore COMMENT
"""

turtle_lark = Lark(grammar, start="turtle_doc", parser="lalr")


LEGAL_IRI = re.compile(r'^[^\x00-\x20<>"{}|^`\\]*$')


def validate_iri(iri):
    if not LEGAL_IRI.match(iri):
        raise ValueError("Illegal characters in IRI: " + iri)
    return iri


def unpack_node(value):
    """Return (triples, node) for a transformed subject or object.

    A blank node property list or collection transforms to a generator that
    yields the triples it contains and then, last, the node that stands for
    it. A plain term comes with no triples.
    """
    if isinstance(value, (NamedNode, Literal, BlankNode, Triple)):
        return [], value
    *triples, node = value
    return triples, node


def verb_predicate(verb):
    """The predicate a verb stands for: the keyword ``a`` arrives as a token
    and means rdf:type."""
    if isinstance(verb, Token):
        if verb.value != "a":
            raise ValueError(verb)
        return RDF_TYPE
    return verb


def unpack_predicate_object_list(subject, pol):
    triples, subject = unpack_node(subject)
    yield from triples

    for predicate, objects in grouper(pol, 2):
        predicate = verb_predicate(predicate)

        for object_ in objects:
            triples, object_ = unpack_node(object_)
            yield from triples
            yield Triple(subject, predicate, object_)


class TurtleTransformer(BaseParser, Transformer):
    """Build triples from a parsed Turtle document.

    Prefixed names resolve against the document's own declarations only.
    With ``profile``, those ``@prefix`` and ``PREFIX`` declarations are also
    recorded in it, so the caller can serialize with the document's own
    prefixes; the profile's existing prefixes are never used to read the
    document.
    """

    def __init__(self, base_iri="", profile=None):
        """Resolve against ``base_iri``; record prefixes in ``profile`` if given."""
        super().__init__()
        self.base_iri = base_iri
        self.prefixes = self.profile.prefixes
        self.recorded_profile = profile

    def decode_iriref(self, iriref):
        return validate_iri(decode_literal(iriref[1:-1]))

    def iri(self, children):
        (iriref_or_pname,) = children

        if iriref_or_pname.startswith("<"):
            return self.make_named_node(
                resolve_iri(self.base_iri, self.decode_iriref(iriref_or_pname))
            )

        return iriref_or_pname

    def predicate_object_list(self, children):
        return children

    def object_list(self, children):
        return children

    def triples(self, children):
        if len(children) == 2:
            subject, pol = children
            yield from unpack_predicate_object_list(subject, pol)
        elif len(children) == 1:
            # A blank node property list on its own, e.g. "[ <p> <o> ] ."
            triples, _ = unpack_node(children[0])
            yield from triples

    def prefixed_name(self, children):
        (pname,) = children
        ns, _, ln = pname.partition(":")
        return self.make_named_node(self.prefixes[ns] + decode_literal(ln))

    def prefix_id(self, children):
        ns, iriref = children
        iri = resolve_iri(self.base_iri, self.decode_iriref(iriref))
        ns = ns[:-1]  # Drop trailing : from namespace
        self.prefixes[ns] = iri
        if self.recorded_profile is not None:
            self.recorded_profile.setPrefix(ns, iri)

        return []

    def sparql_prefix(self, children):
        return self.prefix_id(children[1:])

    def base(self, children):
        base_directive, base_iriref = children

        # Workaround for lalr parser token ambiguity in python 2.7
        if base_directive.startswith("@") and base_directive != "@base":
            raise ValueError("Unexpected @base: " + base_directive)

        self.base_iri = resolve_iri(self.base_iri, self.decode_iriref(base_iriref))

        return []

    def sparql_base(self, children):
        return self.base(children)

    def blank_node(self, children):
        (bn,) = children

        if bn.type == "ANON":
            return self.make_blank_node()
        elif bn.type == "BLANK_NODE_LABEL":
            return self.make_blank_node(bn.value)
        else:
            raise NotImplementedError()

    def blank_node_property_list(self, children):
        pl_root = self.make_blank_node()
        for pl_item in unpack_predicate_object_list(pl_root, children[0]):
            yield pl_item
        yield pl_root

    def collection(self, children):
        prev_node = RDF_NIL
        for value in reversed(children):
            this_bn = self.make_blank_node()
            triples, value = unpack_node(value)
            yield from triples
            yield self.make_triple(this_bn, RDF_FIRST, value)
            yield self.make_triple(this_bn, RDF_REST, prev_node)
            prev_node = this_bn

        yield prev_node

    def triple_term(self, children):
        subject, verb, object_ = children
        return self.make_triple(subject, verb_predicate(verb), object_)

    def numeric_literal(self, children):
        (numeric,) = children

        if numeric.type == "DECIMAL":
            return self.make_datatype_literal(numeric, datatype=XSD_DECIMAL)
        elif numeric.type == "DOUBLE":
            return self.make_datatype_literal(numeric, datatype=XSD_DOUBLE)
        elif numeric.type == "INTEGER":
            return self.make_datatype_literal(numeric, datatype=XSD_INTEGER)
        else:
            raise NotImplementedError()

    def rdf_literal(self, children):
        literal_string = children[0]
        lang = None
        type_ = None

        if len(children) == 2 and isinstance(children[1], NamedNode):
            type_ = children[1]
            return self.make_datatype_literal(literal_string, type_)
        elif len(children) == 2 and children[1].type == "LANGTAG":
            lang = children[1][1:]  # Remove @
            return self.make_language_literal(literal_string, lang)
        else:
            return self.make_datatype_literal(literal_string, datatype=XSD_STRING)

    def boolean_literal(self, children):
        (boolean,) = children
        return self.make_datatype_literal(boolean, datatype=XSD_BOOLEAN)

    def string(self, children):
        (literal,) = children
        if literal.type in (
            "STRING_LITERAL_QUOTE",
            "STRING_LITERAL_SINGLE_QUOTE",
        ):
            string = decode_literal(literal[1:-1])
        if literal.type in (
            "STRING_LITERAL_LONG_SINGLE_QUOTE",
            "STRING_LITERAL_LONG_QUOTE",
        ):
            string = decode_literal(literal[3:-3])

        return string

    def turtle_doc(self, children):
        for child in children:
            if not isinstance(child, Tree):
                for triple in child:
                    yield triple


def parse(string_or_stream, graph=None, base="", profile=None):
    """Parse a Turtle document into ``graph``, or a new graph, and return it.

    Relative IRIs resolve against ``base``. With ``profile``, the document's
    prefix declarations are recorded in it; see :class:`TurtleTransformer`.
    """
    if hasattr(string_or_stream, "readline"):
        string = string_or_stream.read()
    else:
        # Presume string.
        string = string_or_stream

    if isinstance(string, bytes):
        string = string.decode("utf-8")

    tree = turtle_lark.parse(string)
    tr = TurtleTransformer(base_iri=base, profile=profile)
    if graph is None:
        graph = tr._make_graph()
    tr._prepare_parse(graph)

    graph.addAll(tr.transform(tree))

    return graph


def parse_string(string_or_bytes, graph=None, base="", profile=None):
    """Parse a Turtle document given as text or bytes; see :func:`parse`."""
    return parse(string_or_bytes, graph, base, profile)
