# Resources

Use [`Resource`][pymantic.rdf.Resource] to read the properties of one
subject in a [graph](primitives.md). Pass the graph and the subject's IRI,
then call [`objects`][pymantic.rdf.Resource.objects] with a predicate.

```pycon
>>> from pymantic.parsers import turtle_parser
>>> from pymantic.primitives import NamedNode
>>> from pymantic.rdf import Resource
>>> data = '<https://example.org/river> <https://example.org/name> "Thames" .'
>>> graph = turtle_parser.parse(data)
>>> river = Resource(graph, "https://example.org/river")
>>> name = NamedNode("https://example.org/name")
>>> [label.value for label in river.objects(name)]
['Thames']

```

Use [`register_class`][pymantic.rdf.register_class] to associate a Python
subclass with an RDF type. Use [`List`][pymantic.rdf.List] to iterate
over the items of an RDF collection.

## Keeping source documents separate

Two files can describe the same subject differently. If you merge them
into one graph, a scalar property can acquire two values. Give each file
its own graph in a dataset so the graph name identifies the source.

```pycon
>>> from pymantic.examples import Observation
>>> from pymantic.primitives import Dataset, NamedNode
>>> from pymantic.parsers import turtle_parser
>>> dataset = Dataset()
>>> for name, status in [("urn:first", "preliminary"), ("urn:second", "final")]:
...     document = f'''
...         @prefix f: <http://hl7.org/fhir/> .
...         <urn:obs> a f:Observation ; f:status [ f:v "{status}" ] .
...     '''
...     dataset.add_graph(turtle_parser.parse(document), named=NamedNode(name))
>>> for obs in Observation.in_dataset(dataset):
...     print(obs.graph.uri, obs.subject, obs.status)
urn:first urn:obs preliminary
urn:second urn:obs final

```

When indexing these results, use `(obs.graph.uri, obs.subject)` as the key.
Resources compare by subject, so putting the observations in a set would
collapse the two records.

## Example readers

The classes in `pymantic.examples` illustrate how to read the benchmark
datasets. Importing them leaves the class registry unchanged. Use
`NodeShape.in_graph(graph)` for schema.org shapes or
`OwlClass.in_graph(graph)` for ontology classes. The readers assume the
structures used by the samples and do not validate documents.

::: pymantic.examples.Observation
    options:
      show_root_heading: true

Use `Coding.pairs_in_dataset(dataset)` to find codes from different systems
in the same FHIR coding list. Co-occurrence alone does not imply equivalence.

::: pymantic.examples.Coding
    options:
      show_root_heading: true

::: pymantic.examples.NodeShape
    options:
      show_root_heading: true

::: pymantic.examples.OwlClass
    options:
      show_root_heading: true

## Resource API

::: pymantic.rdf.Resource
    options:
      show_root_heading: true

::: pymantic.rdf.register_class
    options:
      show_root_heading: true

::: pymantic.rdf.List
    options:
      show_root_heading: true

## Implementation details

::: pymantic.rdf
    options:
      heading_level: 3
      members: [MetaResource, URLRetrievalError, check_objects, literalize, objectify_value]
