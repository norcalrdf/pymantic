# Serializers

Pass a graph and a writable text stream to
[`serialize_turtle`][pymantic.serializers.serialize_turtle] or
[`serialize_ntriples`][pymantic.serializers.serialize_ntriples].
For a dataset, use [`serialize_nquads`][pymantic.serializers.serialize_nquads]
to include graph names. Use [`serialize_linetrig`][pymantic.serializers.serialize_linetrig]
to preserve empty named graphs as well.

```pycon
>>> from io import StringIO
>>> from pymantic.parsers import turtle_parser
>>> from pymantic.serializers import serialize_ntriples
>>> data = '@prefix ex: <https://example.org/> . ex:river ex:name "Thames" .'
>>> graph = turtle_parser.parse(data)
>>> output = StringIO()
>>> serialize_ntriples(graph, output)
>>> print(output.getvalue().strip())
<https://example.org/river> <https://example.org/name> "Thames" .

```

## Pretty Turtle

Use `pretty=True` to group related facts under their subject. Types come
first, followed by names and labels. Single-use blank nodes appear inside
their parent when possible. Shared nodes keep their identity.

```pycon
>>> from pymantic.serializers import serialize_turtle
>>> data = '''@prefix s: <http://schema.org/> .
... [] a s:EducationalOrganization ;
...    s:name "Summerfield Waldorf School & Farm" ;
...    s:areaServed [ a s:City ; s:name "Santa Rosa" ] .'''
>>> output = StringIO()
>>> serialize_turtle(turtle_parser.parse(data), output, pretty=True)
>>> print(output.getvalue().strip())
@prefix schema: <http://schema.org/> .
<BLANKLINE>
[] a schema:EducationalOrganization ;
    schema:name "Summerfield Waldorf School & Farm" ;
    schema:areaServed [ a schema:City ; schema:name "Santa Rosa" ] .

```

Pass the same `Profile` to the Turtle parser and serializer to keep the
document's prefix choices. Only used prefixes appear in the output.
HTTP and HTTPS Schema.org terms retain their distinct namespaces.
Pretty output buffers the text to place declarations before the graph.
Add `stable=True` when you also need repeatable blank node labels and ordering.

## Functions

::: pymantic.serializers.serialize_turtle
    options:
      show_root_heading: true

::: pymantic.serializers.serialize_ntriples
    options:
      show_root_heading: true

::: pymantic.serializers.serialize_nquads
    options:
      show_root_heading: true

::: pymantic.serializers.serialize_linetrig
    options:
      show_root_heading: true

## Implementation details

::: pymantic.serializers
    options:
      heading_level: 3
      filters:
        - "!^_"
        - "!^[A-Z][A-Z_0-9]+$"
        - "!^serialize_"
