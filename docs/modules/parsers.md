# Parsers

Import a parser from `pymantic.parsers` and pass RDF text or an open
text file to `parse`. Use the [format table](../contents.md#choose-a-format)
to choose a parser and a matching serializer.

```pycon
>>> from pymantic.parsers import turtle_parser
>>> data = '@prefix ex: <https://example.org/> . ex:river ex:name "Thames" .'
>>> graph = turtle_parser.parse(data)
>>> len(graph)
1

```

For [JSON-LD](#pymantic.parsers.jsonld), [install the extra](../index.md#install)
and pass decoded JSON to `parse_json`. Remote contexts are disabled by default.

::: pymantic.parsers.lark.turtle
    options:
      show_root_heading: true
      heading: Turtle
      toc_label: Turtle
      members: [parse, parse_string]

::: pymantic.parsers.lark.ntriples
    options:
      show_root_heading: true
      heading: N-Triples
      toc_label: N-Triples
      members: [ntriples_parser]

::: pymantic.parsers.lark.nquads
    options:
      show_root_heading: true
      heading: N-Quads
      toc_label: N-Quads
      members: [nquads_parser]

::: pymantic.parsers.lark.linetrig
    options:
      show_root_heading: true
      heading: Line-TriG
      toc_label: Line-TriG
      members: [linetrig_parser, LineTriGParser]

::: pymantic.parsers.jsonld
    options:
      show_root_heading: true
      heading: JSON-LD
      toc_label: JSON-LD
      members: [jsonld_parser, PyLDLoader, RemoteContextsDisabledError, UnsafePyLDLoader]

## Implementation details

::: pymantic.parsers.lark.base
    options:
      show_root_heading: true
      heading_level: 3
      heading: Lark parser interface

::: pymantic.parsers.base
    options:
      show_root_heading: true
      heading_level: 3
      heading: Base parser

::: pymantic.parsers.lark.turtle.TurtleTransformer
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.turtle.unpack_node
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.turtle.unpack_predicate_object_list
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.turtle.validate_iri
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.turtle.verb_predicate
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.ntriples.NTriplesTransformer
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.nquads.NQuadsTransformer
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.linetrig.LineTriGTransformer
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.linetrig.EmptyGraph
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.linetrig.stream_lines
    options:
      show_root_heading: true
      heading_level: 3
