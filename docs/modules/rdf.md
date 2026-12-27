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

## Caching a SKOS inference pass

Suppose a catalogue gives a concept the first `skos:related` link it finds
by following `skos:broader` up the hierarchy. This is an application rule.
SKOS does not imply that related links are inherited. If several parents
or related concepts exist, this rule chooses the first in graph order.

`Resource` does not cache inferences automatically. In this example,
two types of boat share a parent, so the second lookup can reuse the
first lookup's result. Two other concepts form a cycle with no match.

```pycon
>>> from pymantic.parsers import turtle_parser
>>> from pymantic.primitives import Prefix, Triple
>>> from pymantic.rdf import Resource
>>> ex = Prefix("https://example.org/")
>>> skos = Prefix("http://www.w3.org/2004/02/skos/core#")
>>> broader, related = skos("broader"), skos("related")
>>> graph = turtle_parser.parse("""
...     @prefix : <https://example.org/> .
...     @prefix s: <http://www.w3.org/2004/02/skos/core#> .
...     :canoe s:broader :boat .
...     :kayak s:broader :boat .
...     :boat s:broader :vessel .
...     :vessel s:related :navigation .
...     :a s:broader :b .
...     :b s:broader :a .
... """)

```

Use a dictionary shared by all walks in one pass. A missing key means
the walk has yet to visit that ancestor. A stored `None` means the walk
found no link. The `path` set belongs to a single walk and stops cycles.

```pycon
>>> def infer(graph):
...     cache = {}
...     def lookup(node):
...         path = set()
...         target = None
...         while node is not None and node.subject not in path:
...             if node.subject in cache:
...                 target = cache[node.subject]
...                 break
...             path.add(node.subject)
...             link = next(node[related], None)
...             if link is not None:
...                 target = link.subject
...                 break
...             node = next(node[broader], None)
...         for subject in path:
...             cache[subject] = target
...         return target
...
...     deductions = []
...     for subject in dict.fromkeys(graph.subjects(broader)):
...         concept = Resource(graph, subject)
...         if next(concept[related], None) is not None:
...             continue
...         target = lookup(next(concept[broader], None))
...         if target is not None:
...             deductions.append(Triple(subject, related, target))
...     return deductions

```

`dict.fromkeys` visits each subject once even if it has several parents.

Finish reading before [adding inferred triples](primitives.md#adding-inferred-triples).
Keep other writers out during the pass. Only the deductions need to
survive the call to `infer`.

```pycon
>>> deductions = infer(graph)
>>> sorted(t.subject for t in deductions) == [ex("boat"), ex("canoe"), ex("kayak")]
True
>>> all(t.predicate == related and t.object == ex("navigation") for t in deductions)
True
>>> _ = graph.addAll(deductions)
>>> infer(graph)
[]

```

The next call starts with an empty cache. Adding a link to the cycle
therefore makes the earlier miss worth checking again.

```pycon
>>> _ = graph.add(Triple(ex("a"), related, ex("topic")))
>>> infer(graph) == [Triple(ex("b"), related, ex("topic"))]
True

```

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
