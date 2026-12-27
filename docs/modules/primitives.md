# Graphs and terms

A [`Graph`][pymantic.primitives.Graph] holds triples. Each triple describes
one subject, using a predicate to connect it to an object. Use a named
node for the predicate. A literal can appear only as the object.

```pycon
>>> from pymantic.primitives import Graph, Literal, Prefix, Triple
>>> ex = Prefix("https://example.org/")
>>> river = ex("river")
>>> name = ex("name")
>>> statement = Triple(river, name, Literal("Thames"))
>>> graph = Graph().add(statement)
>>> [t.object.value for t in graph.match(subject=river, predicate=name)]
['Thames']

```

Use a [`Dataset`][pymantic.primitives.Dataset] to work with multiple graphs.
A quad adds a graph name to a triple. These types build on the W3C
[RDF Interfaces](https://www.w3.org/TR/rdf-interfaces/) model.

!!! warning "Constructing valid RDF"
    Pymantic accepts some triples that RDF serializers cannot represent.
    Follow the term restrictions above when building triples by hand.

## Adding inferred triples

When a rule reads the graph it updates, collect one pass before writing.
Change `graph.addAll(infer(graph))` to `graph.addAll(tuple(infer(graph)))`.
The tuple holds just the deductions and preserves their order. A list
works too.

`addAll()` streams its input in batches. A small example may finish reading
before the first write. On a larger graph, a write can invalidate an open
`match()` and raise `RuntimeError` after some deductions have been added.
Collecting the pass also prevents a later query in the rule from seeing
that pass's earlier deductions. Keep other writers out during inference.

For example, a part belongs to every assembly that contains its parent.
Each pass below follows one more link. Since the rule only adds links
between existing parts, it stops when the graph stops growing.

```pycon
>>> from pymantic.primitives import Graph, Prefix, Triple
>>> ex = Prefix("https://example.org/")
>>> part_of = ex("partOf")
>>> graph = Graph().addAll([
...     Triple(ex("spoke"), part_of, ex("wheel")),
...     Triple(ex("wheel"), part_of, ex("cart")),
...     Triple(ex("cart"), part_of, ex("train")),
... ])
>>> def infer(graph):
...     for link in graph.match(predicate=part_of):
...         for assembly in graph.objects(link.object, part_of):
...             yield Triple(link.subject, part_of, assembly)
>>> while True:
...     before = len(graph)
...     _ = graph.addAll(tuple(infer(graph)))
...     if len(graph) == before:
...         break
>>> Triple(ex("spoke"), part_of, ex("train")) in graph
True
>>> len(graph)
6

```

Use this stopping condition only for rules that add a finite set of
triples. A rule that creates fresh blank nodes on every pass can run forever.

For rules that repeatedly visit the same ancestors, see
[Caching a SKOS inference pass](rdf.md#caching-a-skos-inference-pass).
For a dataset, collect quads the same way before calling `dataset.addAll()`.

## Graphs and datasets

::: pymantic.primitives.Graph
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.primitives.Dataset
    options:
      show_root_heading: true
      heading_level: 3

## Statements

::: pymantic.primitives.Triple
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.primitives.Quad
    options:
      show_root_heading: true
      heading_level: 3

## RDF terms

::: pymantic.primitives.NamedNode
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.primitives.BlankNode
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.primitives.Literal
    options:
      show_root_heading: true
      heading_level: 3

## Prefixes and profiles

::: pymantic.primitives.Prefix
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.primitives.PrefixMap
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.primitives.TermMap
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.primitives.Profile
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.primitives.RDFEnvironment
    options:
      show_root_heading: true
      heading_level: 3

## Helper functions

::: pymantic.primitives
    options:
      heading_level: 3
      filters:
        - "!^_"
        - "!^[A-Z][A-Z_0-9]+$"
        - "!^(Graph|Dataset|Triple|Quad|NamedNode|BlankNode|Literal|Prefix|PrefixMap|TermMap|Profile|RDFEnvironment)$"
