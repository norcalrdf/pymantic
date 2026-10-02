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

An undeclared prefix can be read as an absolute IRI scheme.
[`UnknownSchemeWarning`](#pymantic.primitives.UnknownSchemeWarning) flags
unregistered schemes so you can spot a mistyped prefix.

::: pymantic.primitives
    options:
      heading_level: 3
      filters:
        - "!^_"
        - "!^[A-Z][A-Z_0-9]+$"
        - "!^(Graph|Dataset|Triple|Quad|NamedNode|BlankNode|Literal|Prefix|PrefixMap|TermMap|Profile|RDFEnvironment)$"
