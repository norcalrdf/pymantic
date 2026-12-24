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
