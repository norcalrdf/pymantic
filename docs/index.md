# Pymantic

Read, query and write RDF graphs in Python. Pymantic provides RDF terms,
graphs and datasets, parsers, serializers, and a resource API.

## Install

Use Python 3.10 or newer.

```sh
python -m pip install pymantic
```

For JSON-LD, install the optional parser dependencies with
`python -m pip install 'pymantic[jsonld]'`. To extract JSON-LD from HTML,
install `python -m pip install 'pymantic[html]'` instead. It includes the
JSON-LD parser and Selectolax.

## Command line

Run `pymantic --help` or `python -m pymantic --help` to list the commands.
For example, convert Turtle to N-Triples and check the result in a pipeline.

```sh
pymantic convert input.ttl --to ntriples | pymantic validate --from nt
pymantic validate input.jsonld
pymantic extract page.html --schema-org > page.nq
pymantic extract page.html --schema-org --pretty > page.ttl
pymantic canonicalize page.nq > sorted.nq
pymantic compare page.nq sorted.nq
```

Omit the input filename or use `-` to read stdin. Give `compare` two inputs.
Use `--from` for stdin or to override the filename extension. It applies to
both inputs of `compare`. Relative references use the file URL or, for stdin,
the current directory. Pass `--base https://example.org/` to override it.

| Format | Extensions | Output |
| --- | --- | --- |
| `turtle` | `.ttl` | Graph |
| `ntriples` | `.nt` | Graph |
| `nquads` | `.nq` | Dataset, except empty named graphs |
| [`linetrig`](line-trig.md) | `.trig`, `.linetrig` | Dataset, including empty named graphs |
| `jsonld` | `.jsonld`, `.json` | Input only |
| `html`, `xhtml` | `.html`, `.htm`, `.xhtml` | Input only |

`convert` and `extract` write N-Quads to stdout by default. Choose another
format with `--to` or use `--pretty` for [pretty Turtle](modules/serializers.md#pretty-turtle).
Turtle input prefixes carry through to pretty output. The CLI refuses output formats that would drop named
graphs from the parsed dataset. The [JSON-LD parser](modules/parsers.md#options-and-migration-from-pyld)
omits graphs that produce no quads and uses the JSON-LD default of
discarding text direction during RDF conversion.
`canonicalize` writes sorted N-Quads with Pymantic's
[stable blank node labels](graph-comparison.md). These labels are specific
to Pymantic and differ from W3C RDFC-1.0.

`extract` reads JSON-LD scripts from HTML on stdin, a local HTML or XHTML
file, or an HTTP(S) URL. Only give it trusted URLs. It follows redirects
and JSON-LD alternate links. Remote context loading stays disabled.
`--schema-org` uses the bundled Schema.org vocabulary and reports compatibility
decisions on stderr. Both modes require valid JSON.

`validate` checks whether the parser accepts its input. It does no vocabulary
or shape validation. `compare` checks isomorphism, including named graphs.
Both commands leave stdout empty. Exit status is 0 on success, 1 for different
inputs and 2 for errors. Diagnostics go to stderr.

## Read and write a graph

An RDF statement has a subject, a predicate and an object. Here the
subject identifies a river and the object is its name.

```pycon
>>> from io import StringIO
>>> from pymantic.parsers import ntriples_parser
>>> from pymantic.serializers import serialize_ntriples
>>> data = '<https://example.org/river> <https://example.org/name> "Thames" .'
>>> graph = ntriples_parser.parse_string(data)
>>> len(graph)
1
>>> output = StringIO()
>>> serialize_ntriples(graph, output)
>>> print(output.getvalue().strip())
<https://example.org/river> <https://example.org/name> "Thames" .

```

## Find statements by predicate

Leave the subject and object unspecified to match every statement with
the given predicate.

```pycon
>>> from pymantic.primitives import NamedNode
>>> name = NamedNode("https://example.org/name")
>>> for triple in graph.match(predicate=name):
...     print(triple.object.value)
Thames

```

## Read properties of one subject

A [`Resource`](modules/rdf.md#pymantic.rdf.Resource) pairs a graph with a
subject. Use it when you already know which river you want to look up.

```pycon
>>> from pymantic.rdf import Resource
>>> river = Resource(graph, "https://example.org/river")
>>> [label.value for label in river.objects(name)]
['Thames']

```

## Query a named graph

N-Quads can add a fourth field to a statement to identify its graph.
The N-Quads parser returns a
[`Dataset`](modules/primitives.md#pymantic.primitives.Dataset) that you can search
by graph name. Here only one of two surveys recorded the name “Thames”.

```pycon
>>> from pymantic.parsers import nquads_parser
>>> surveys = """
... <https://example.org/river> <https://example.org/name> "Thames" <https://example.org/a> .
... <https://example.org/river> <https://example.org/name> "Isis" <https://example.org/b> .
... """
>>> dataset = nquads_parser.parse(surveys)
>>> survey = NamedNode("https://example.org/a")
>>> [quad.object.value for quad in dataset.match(graph=survey)]
['Thames']

```

## Where to go next

[Choose a parser or serializer](contents.md#choose-a-format) for your data
or [browse common RDF tasks](contents.md#work-with-rdf).

Browse the [source code](https://github.com/norcalrdf/pymantic) or
[report a bug](https://github.com/norcalrdf/pymantic/issues).
