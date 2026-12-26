# API reference

New to Pymantic? [Read and write your first graph](index.md#read-and-write-a-graph),
then [find statements by predicate](index.md#find-statements-by-predicate).

## Choose a format

Import parsers from `pymantic.parsers` and serializers from `pymantic.serializers`.
A **graph** holds triples. A **dataset** can hold multiple graphs.

| Format | Read | Result | Write |
| --- | --- | --- | --- |
| Turtle | [`turtle_parser.parse`](modules/parsers.md#pymantic.parsers.lark.turtle) | Graph | [`serialize_turtle`](modules/serializers.md#pymantic.serializers.serialize_turtle) |
| N-Triples | [`ntriples_parser.parse`](modules/parsers.md#pymantic.parsers.lark.ntriples) | Graph | [`serialize_ntriples`](modules/serializers.md#pymantic.serializers.serialize_ntriples) |
| N-Quads | [`nquads_parser.parse`](modules/parsers.md#pymantic.parsers.lark.nquads) | [Dataset](index.md#query-a-named-graph) | [`serialize_nquads`](modules/serializers.md#pymantic.serializers.serialize_nquads) |
| [Line-TriG](line-trig.md) | [`linetrig_parser.parse`](modules/parsers.md#pymantic.parsers.lark.linetrig) | Dataset | [`serialize_linetrig`](modules/serializers.md#pymantic.serializers.serialize_linetrig) |
| JSON-LD | [`jsonld_parser.parse`](modules/parsers.md#pymantic.parsers.jsonld) | Dataset | Unsupported |

Pass text or an open text file to `parse`. For JSON-LD, [install the extra](index.md#install)
and use `parse_json` if you already have a decoded object or array.

## Work with RDF

- **Build a statement.** Use a [named node](modules/primitives.md#pymantic.primitives.NamedNode)
  for an IRI and a [literal](modules/primitives.md#pymantic.primitives.Literal) for a value.
  Combine a subject, predicate and object into a [triple](modules/primitives.md#pymantic.primitives.Triple).
- **Search a graph.** Use [`Graph.match`](modules/primitives.md#pymantic.primitives.Graph.match)
  to find triples. Leave any position open by passing `None`.
- **Search across graphs.** Use [`Dataset.match`](modules/primitives.md#pymantic.primitives.Dataset.match)
  to find quads, optionally restricting the search to one graph.
- **Shorten names.** Use [`PrefixMap`](modules/primitives.md#pymantic.primitives.PrefixMap)
  to expand names like `rdfs:label` into full IRIs.
- **Work with one subject.** Wrap it in a [`Resource`](modules/rdf.md#pymantic.rdf.Resource)
  to access its properties by name.
