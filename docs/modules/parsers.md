# Parsers

Import a parser from `pymantic.parsers` and pass RDF text or an open
text file to `parse`. Use the [format table](../contents.md#choose-a-format)
to choose a parser and a matching serializer.

```pycon
>>> from pymantic.parsers import turtle_parser
>>> data = '@prefix ex: <https://example.org/> . ex:river ex:name "Thames" .'
>>> graph = turtle_parser.parse(data)
>>> len(graph)
1

```

For [JSON-LD](#pymantic.parsers.jsonld), [install the extra](../index.md#install).
Remote contexts are disabled by default.

::: pymantic.parsers.lark.turtle
    options:
      show_root_heading: true
      heading: Turtle
      toc_label: Turtle
      members: [parse, parse_string]

::: pymantic.parsers.lark.ntriples
    options:
      show_root_heading: true
      heading: N-Triples
      toc_label: N-Triples
      members: [ntriples_parser]

::: pymantic.parsers.lark.nquads
    options:
      show_root_heading: true
      heading: N-Quads
      toc_label: N-Quads
      members: [nquads_parser]

::: pymantic.parsers.lark.linetrig
    options:
      show_root_heading: true
      heading: Line-TriG
      toc_label: Line-TriG
      members: [linetrig_parser, LineTriGParser]

::: pymantic.parsers.jsonld
    options:
      show_root_heading: true
      heading: JSON-LD
      toc_label: JSON-LD
      members: [jsonld_parser, JSONLDParser, JSONLDError, soup_elements, PyLDLoader, RemoteContextsDisabledError, UnsafePyLDLoader]

### Reading JSON-LD

Use `jsonld_parser.parse(stream)` or `parse_string(data, source="people.jsonld")`
for UTF-8 bytes or text. Use `parse_json(value)` for a decoded Python object.

The parser reads the whole document, expands terms using the active context
and merges descriptions of each node within its graph before converting
the result to RDF. Each call returns a fresh dataset. If you pass
`sink=dataset`, the parser adds the quads to that dataset and returns it.
Conversion finishes before the first write, so a document error leaves the
supplied dataset unchanged.

### Resolving identifiers and fetching URLs

[JSON-LD expansion](https://www.w3.org/TR/json-ld11-api/#iri-expansion)
uses the basic reference resolution algorithm in
[RFC 3986 §5.2](https://www.rfc-editor.org/rfc/rfc3986#section-5.2).
[RFC 3987 §6.5](https://www.rfc-editor.org/rfc/rfc3987#section-6.5)
explains how to apply it directly to Unicode references. Pymantic resolves
relative identifiers before creating a `NamedNode` and preserves the spelling
of Unicode characters and percent escapes. [RDF equality](https://www.w3.org/TR/rdf-concepts/#section-IRIs)
compares the resulting strings exactly.

For example, [DBpedia's São Paulo data](https://dbpedia.org/data/S%C3%A3o_Paulo.json)
uses the first of these two identifiers. Replacing it with the second would
break a join on the subject.

```pycon
>>> from pymantic.parsers.jsonld import jsonld_parser
>>> options = {"base": "http://dbpedia.org/resource/"}
>>> def subject(reference):
...     doc = {"@id": reference, "urn:name": "São Paulo"}
...     quad, = jsonld_parser.parse_json(doc, options=options)
...     return quad.subject
>>> print(subject("São_Paulo"))
http://dbpedia.org/resource/São_Paulo
>>> print(subject("S%C3%A3o_Paulo"))
http://dbpedia.org/resource/S%C3%A3o_Paulo
>>> subject("São_Paulo") == subject("S%C3%A3o_Paulo")
False

```

The [WHATWG URL Standard](https://url.spec.whatwg.org/#urls) distinguishes
the input string from the parsed URL record. Serializing either example for
retrieval produces the same ASCII URL. Keep the identifier used for matching
separate from the retrieval URL. Percent-decoding the latter cannot recover
which spelling the author supplied.

Pymantic uses `pywhatwgurl` for the URL parsing required by
[HTML's document base rules](https://html.spec.whatwg.org/multipage/semantics.html#the-base-element).
For example, `<base href="/my folder/">` on an HTTPS page sets the base
path to `/my%20folder/`. A relative JSON-LD `@id` of `São_Paulo` then
resolves to a path ending in `/my%20folder/São_Paulo`. An invalid base
URL or a `javascript:` or `data:` base leaves the fallback URL in effect.

For a loaded JSON-LD document, the `base` option overrides the base for
relative identifiers. Relative context URLs, including `expandContext`,
still resolve against the original document base after redirects.
Setting `@context` to `null` restores that original base.

#### Possible design for retaining URL strings

If callers need to inspect the original reference after resolution, an
immutable `URLString` could retain the following information. This is a
design sketch only. The parser currently returns ordinary RDF terms.
Retaining every source reference and base would cost memory even for
callers who only need the graph. A source round-trip or diagnostic tool
would be a reason to revisit that trade-off.

| Field | Meaning |
| --- | --- |
| `original` | Exact string supplied to the resolver, before trimming, normalization or escaping |
| `base` | Original base string supplied for this reference, or `None` |
| `valid` | Whether WHATWG parsing with that base succeeds without validation errors |
| `url` | Parsed WHATWG URL record, if parsing succeeds |
| `web` | ASCII serialization of that record for retrieval, if available |
| `resource` | Identifier resolved from the original string and base for RDF matching |

A parser can recover from a validation error and still produce a URL record.
For example, `my folder/` against an HTTPS base would have `valid=False`
and a usable `web` value ending in `my%20folder/`. Compute `resource`
independently and report an invalid RDF reference if resolution cannot
produce a valid identifier.

Keep this information per occurrence. A relative reference and an absolute
one can identify the same node while having different source strings.
Only `resource` would participate in `NamedNode` equality and hashing.

### Extracting JSON-LD from HTML

Install `pymantic[html]` to read HTML text or UTF-8 bytes. Both `parse_html`
and the document loader use Selectolax's Lexbor parser for HTML5 error
recovery. They read static scripts without running JavaScript. Each selected
script must contain valid JSON. The loader uses an XML parser for documents
served as `application/xhtml+xml`.

By default, all JSON-LD scripts on a page share one blank node scope. Two scripts
that refer to `_:author` describe the same node. Separate calls to the parser
give each document its own blank node scope. To select a single script by
its HTML `id`, include that ID as a fragment in the page URL.

```pycon
>>> from pymantic.parsers.jsonld import JSONLDParser
>>> page = '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Person","name":"Ada"}</script>'
>>> parser = JSONLDParser(mode="schema.org")
>>> dataset = parser.parse_html(page, source="https://example.org/people")
>>> len(dataset)
2
>>> from selectolax.lexbor import LexborHTMLParser
>>> tree = LexborHTMLParser(page)
>>> len(parser.parse_html_tree(tree, source="https://example.org/people"))
2

```

Use `parse_html_tree` when you already have a tree. It reads the current
nodes directly, including edits. For other parsers, pass `adapter=elements`,
where `elements(tree)` yields `(tag, attributes, text)` in document order.
Include base elements, scripts and every element with an ID. Use lowercase
HTML names, an attribute mapping and the script text as a string. A custom
adapter only needs `pymantic[jsonld]`.

For an existing Beautiful Soup 4 tree, use the supplied `soup_elements`
adapter. It preserves literal script text such as `&amp;` and skips inactive
template contents.

```python
from pymantic.parsers.jsonld import jsonld_parser, soup_elements

dataset = jsonld_parser.parse_html_tree(soup, source=page_url, adapter=soup_elements)
```

### Locating errors

```python
from pymantic.parsers.jsonld import JSONLDError, jsonld_parser

try:
    jsonld_parser.parse_string('{"@id":42}', source="people.jsonld")
except JSONLDError as error:
    at = error.location
    print(at.name, at.line, at.column, at.pointer, error.code)
    # people.jsonld 1 8 /@id invalid @id value
```

Lines and character columns start at one. The UTF-8 byte offset starts at
zero. For embedded scripts these coordinates refer to the original page
when the script body can be located uniquely. For an existing tree or an
ambiguous match, the source name includes the one-based JSON-LD script
number and coordinates start at the beginning of its text.
The parser tracks the original JSON path through expansion and resolves
token positions on demand. The JSON Pointer therefore uses the keys you
wrote, including aliases. A duplicate key error points to the second
occurrence. A syntax error can lack a pointer. Decoded objects have no
physical coordinates.
For a failing remote context, inspect `error.referring_location` as well.

### Schema.org compatibility

```python
from pymantic.parsers.jsonld import JSONLDParser

parser = JSONLDParser(mode="schema.org")
diagnostics = []
dataset = parser.parse_string(
    '{"@context":"https://schema.org","@type":"Action",'
    '"actionStatus":"CompletedActionStatus"}',
    diagnostics=diagnostics,
)
for item in diagnostics:
    print(item.location, item.reason, item.action)
```

This mode uses the [Schema.org 30.0 context](https://github.com/schemaorg/schemaorg/tree/c302e440e62f159efed38987b74f716de77ec078/data/releases/30.0)
offline for HTTP and HTTPS aliases. It preserves the context's HTTP
vocabulary, skips foreign remote contexts and recognizes bare enumeration
members within the property's range. These rules follow the
[validator description](https://schema.org/docs/validator.html) and
[published enumeration examples](https://github.com/schemaorg/schemaorg/discussions/3355).
The tests distinguish published observations from derived cases and strict
controls. Other validator heuristics, including how to interpret free text
in place of an entity, remain unverified. Both modes require valid JSON
with unique object keys. Refresh the context and ranges with
`python scripts/sync_schemaorg.py`. The packaged release metadata includes
checksums and the [Schema.org vocabulary license](https://schema.org/docs/terms.html).

### Options and migration from PyLD

The default mode implements JSON-LD 1.1 expansion and conversion to RDF.
Set `options={"processingMode": "json-ld-1.0"}` for 1.0. Other options are
`base`, `expandContext`, `ordered`, `extractAllScripts`, `produceGeneralizedRdf`,
`documentLoader` and `rdfDirection`. Direction defaults to the standard unset
behavior. Choose `i18n-datatype`, `compound-literal`, or the Pymantic extension
`rdf12` for native directional literals, which require a language tag.
JSON literals use RFC 8785 canonicalization. Integers outside its safe
range cause a located conversion error. A named graph that produces no
quads is absent from the returned dataset.
By default the parser drops triples with a blank node as the predicate.
Set `produceGeneralizedRdf` to `True` to keep them in the dataset. Standard
N-Quads cannot represent these predicates.

Unsupported PyLD options such as output `format` raise `ValueError`.
Use the dataset serializers to write N-Quads.

`PyLDLoader` and `UnsafePyLDLoader` remain available. Catch `JSONLDError`
in place of PyLD's exception. A per-call `documentLoader` overrides the
constructor's `document_loader`. A callback receives the URL and options,
and returns a mapping with `document`, `documentUrl` and optional
`contentType` and `contextUrl`. Use `parse_url` for explicit URL input.
Only enable `requests_loader` or `UnsafePyLDLoader` for trusted sources.
Documents can direct these loaders to arbitrary URLs.

## Implementation details

::: pymantic.parsers.lark.base
    options:
      show_root_heading: true
      heading_level: 3
      heading: Lark parser interface

::: pymantic.parsers.base
    options:
      show_root_heading: true
      heading_level: 3
      heading: Base parser

::: pymantic.parsers.lark.turtle.TurtleTransformer
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.turtle.unpack_node
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.turtle.unpack_predicate_object_list
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.turtle.validate_iri
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.turtle.verb_predicate
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.ntriples.NTriplesTransformer
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.nquads.NQuadsTransformer
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.linetrig.LineTriGTransformer
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.linetrig.EmptyGraph
    options:
      show_root_heading: true
      heading_level: 3

::: pymantic.parsers.lark.linetrig.stream_lines
    options:
      show_root_heading: true
      heading_level: 3
