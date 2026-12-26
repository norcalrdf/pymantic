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
