# Graph comparison

Use [`isomorphic`][pymantic.compare.isomorphic] to check whether two graphs
or two datasets contain the same RDF. Blank node names are local to each
document, so changing a name alone leaves the result unchanged.

```pycon
>>> from pymantic.compare import isomorphic, canonical_labels
>>> from pymantic.parsers import ntriples_parser
>>> a = ntriples_parser.parse('_:a <https://example.org/name> "Thames" .')
>>> b = ntriples_parser.parse('_:b <https://example.org/name> "Thames" .')
>>> isomorphic(a, b)
True
>>> c = ntriples_parser.parse('_:b <https://example.org/name> "Isis" .')
>>> isomorphic(a, c)
False

```

Use [`canonical_labels`][pymantic.compare.canonical_labels] when you need
a dictionary mapping each blank node to a reproducible label. The subjects in
`a` and `b` receive the same label.

```pycon
>>> subject_a = next(iter(a.subjects()))
>>> subject_b = next(iter(b.subjects()))
>>> canonical_labels(a)[subject_a] == canonical_labels(b)[subject_b]
True

```

For stable files, pass [`stable=True`](../graph-comparison.md) directly
to the Turtle, N-Triples or N-Quads serializer.

```pycon
>>> from io import StringIO
>>> from pymantic.serializers import serialize_ntriples
>>> left, right = StringIO(), StringIO()
>>> serialize_ntriples(a, left, stable=True)
>>> serialize_ntriples(b, right, stable=True)
>>> left.getvalue() == right.getvalue()
True

```

Both functions can raise [`Undecidable`][pymantic.compare.Undecidable]
if they reach the work limit before finishing. Treat this as an inconclusive
result. A return value of `False` from `isomorphic` means the graphs differ.

::: pymantic.compare.isomorphic
    options:
      show_root_heading: true

::: pymantic.compare.canonical_labels
    options:
      show_root_heading: true

::: pymantic.compare.Undecidable
    options:
      show_root_heading: true

## Implementation details

::: pymantic.compare
    options:
      heading_level: 3
      filters:
        - "!^_"
        - "!^[A-Z][A-Z_0-9]+$"
        - "!^(isomorphic|canonical_labels|Undecidable)$"
