# Graphs and terms

A graph holds triples. A dataset groups triples by graph name and uses
quads to represent that extra field. These types build on the W3C
[RDF Interfaces](https://www.w3.org/TR/rdf-interfaces/) model.

!!! warning "Constructing valid RDF"
    Pymantic accepts some triples that RDF serializers cannot represent.
    For example, use a named node for the predicate and keep literals in
    the object position.

An undeclared prefix can be read as an absolute IRI scheme.
[`UnknownSchemeWarning`](#pymantic.primitives.UnknownSchemeWarning) flags
unregistered schemes so you can spot a mistyped prefix.

::: pymantic.primitives
