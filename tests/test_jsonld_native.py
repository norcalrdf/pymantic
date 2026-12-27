"""End-to-end coverage for native JSON-LD entry points."""

from concurrent.futures import ThreadPoolExecutor
import io
import pytest
import sys

from pymantic.primitives import (
    Dataset,
    Graph,
    Literal,
    NamedNode,
    Quad,
    RDFEnvironment,
)

pytest.importorskip("jiter")

from pymantic.parsers._jsonld.parser import JSONLDParser  # noqa: E402
from pymantic.parsers._jsonld.source import JSONLDError  # noqa: E402

SIMPLE = '{"@id":"urn:a","urn:p":"Ada"}'
QUAD = Quad(NamedNode("urn:a"), NamedNode("urn:p"), Literal("Ada"), None)


def test_failed_parse_isolation():
    parser = JSONLDParser()
    sink = parser.parse_string(SIMPLE)
    with pytest.raises(JSONLDError) as failure:
        parser.parse_json(
            [
                {"urn:p": "other"},
                {"@id": "urn:b", "@index": "one"},
                {"@id": "urn:b", "@index": "two"},
            ],
            sink,
        )
    assert failure.value.code == "conflicting indexes"
    assert list(sink) == [QUAD]
    assert list(parser.parse_string(SIMPLE)) == [QUAD]


def test_source_and_decoded_coordinates(tmp_path):
    path = tmp_path / "input.jsonld"
    path.write_bytes(b'{\n"@id":42}')
    parser = JSONLDParser()
    with path.open("rb") as stream, pytest.raises(JSONLDError) as exc:
        parser.parse(stream)
    at = exc.value.location
    assert (at.name, at.line, at.column, at.pointer) == (str(path), 2, 7, "/@id")
    with pytest.raises(JSONLDError) as exc:
        parser.parse_string(path.read_bytes(), source=path)
    assert exc.value.location == at
    with pytest.raises(JSONLDError) as exc:
        parser.parse_json({"@id": 42})
    assert exc.value.location.line is None
    assert exc.value.location.pointer == "/@id"


def test_graph_rejected_before_read():
    stream = io.StringIO(SIMPLE)
    with pytest.raises(TypeError, match="a Graph holds triples"):
        JSONLDParser().parse(stream, Graph())
    assert stream.tell() == 0


def test_deep_decoded_input_has_a_located_error():
    nested = "leaf"
    for _ in range(sys.getrecursionlimit() * 2 // 3):
        nested = {"urn:child": nested}
    with pytest.raises(JSONLDError, match="nesting limit") as exc:
        JSONLDParser().parse_json(nested)
    assert exc.value.location.pointer is not None


def test_sink_identity_and_input_forms():
    sink = Dataset()
    parser = JSONLDParser()
    for data in (
        SIMPLE,
        SIMPLE.encode(),
        io.StringIO(SIMPLE),
        io.BytesIO(SIMPLE.encode()),
    ):
        assert parser.parse(data, sink) is sink
        assert list(sink) == [QUAD]


def test_environment_and_parser_reuse():
    class CustomDataset(Dataset):
        pass

    class Environment(RDFEnvironment):
        def createDataset(self, quads=()):
            dataset = CustomDataset()
            dataset.addAll(quads)
            return dataset

    parser = JSONLDParser(Environment())
    docs = [{"@id": "_:x", "urn:p": str(i)} for i in range(20)]
    if sys.platform == "emscripten":
        # Pyodide cannot start threads, but parser reuse still needs isolation.
        datasets = [parser.parse_json(doc) for doc in docs]
    else:
        with ThreadPoolExecutor(max_workers=4) as pool:
            datasets = list(pool.map(parser.parse_json, docs))
    assert all(isinstance(ds, CustomDataset) for ds in datasets)
    quads = [next(iter(ds)) for ds in datasets]
    assert len({q.subject for q in quads}) == len(docs)
    assert [q.object for q in quads] == [Literal(d["urn:p"]) for d in docs]


@pytest.mark.parametrize(
    "name, value, error",
    [
        ("format", "application/n-quads", ValueError),
        ("processingMode", "json-ld-2.0", ValueError),
        ("rdfDirection", True, ValueError),
        ("produceGeneralizedRdf", "false", TypeError),
        ("ordered", 1, TypeError),
        ("extractAllScripts", [], TypeError),
        ("documentLoader", 1, TypeError),
        ("base", [], TypeError),
    ],
)
def test_invalid_options(name, value, error):
    with pytest.raises(error, match=name):
        JSONLDParser().parse_json({}, options={name: value})


def test_explicit_html_and_url_paths(tmp_path):
    pytest.importorskip("selectolax")
    page = f'<script type="application/ld+json">{SIMPLE}</script>'
    path = tmp_path / "page.html"
    path.write_text(page, encoding="utf-8")

    def read_page(url, options):
        return {
            "document": path.read_bytes(),
            "documentUrl": url,
            "contentType": "text/html",
        }

    parser = JSONLDParser(document_loader=read_page)
    assert list(parser.parse_html(page)) == [QUAD]
    assert list(parser.parse_url(path.as_uri())) == [QUAD]
    with pytest.raises(JSONLDError, match="loading document failed"):
        parser.parse(path.as_uri())


def test_url_requires_explicit_loading(tmp_path):
    url = (tmp_path / "page.html").as_uri()
    with pytest.raises(JSONLDError, match="disabled"):
        JSONLDParser().parse_url(url)
    with pytest.raises(JSONLDError, match="loading document failed"):
        JSONLDParser().parse(url)


def test_expand_context_uses_final_document_url_with_overridden_base(tmp_path):
    document = tmp_path / "people.jsonld"
    document.write_text('{"@id":"ada","name":"Ada"}', encoding="utf-8")
    context = tmp_path / "context.jsonld"
    context.write_text('{"@context":{"name":"urn:name"}}', encoding="utf-8")

    def read(url, options):
        path = {"urn:people": document, context.as_uri(): context}[url]
        return {"document": path.read_bytes(), "documentUrl": path.as_uri()}

    options = {"base": "https://example.org/", "expandContext": "context.jsonld"}
    dataset = JSONLDParser(document_loader=read).parse_url(
        "urn:people", options=options
    )
    assert list(dataset) == [
        Quad(
            NamedNode("https://example.org/ada"),
            NamedNode("urn:name"),
            Literal("Ada"),
            None,
        )
    ]


def test_null_context_restores_original_base_with_override():
    def read(url, options):
        return {"document": {"@context": None, "@id": "ada", "urn:p": "Ada"}}

    dataset = JSONLDParser(document_loader=read).parse_url(
        "https://example.org/doc", options={"base": "https://override.example/"}
    )
    assert list(dataset) == [
        QUAD._replace(subject=NamedNode("https://example.org/ada"))
    ]


def test_local_null_context_restores_supplied_base():
    dataset = JSONLDParser().parse_json(
        {
            "@context": [{"@base": "https://other.example/"}, None],
            "@id": "ada",
            "urn:p": "Ada",
        },
        options={"base": "https://example.org/"},
    )
    assert list(dataset) == [
        QUAD._replace(subject=NamedNode("https://example.org/ada"))
    ]


def test_input_immutability():
    document = {"@context": {"p": "urn:p"}, "@id": "a", "p": ["Ada"]}
    options = {"base": "https://example.org/"}
    dataset = JSONLDParser().parse_json(document, options=options)
    assert list(dataset) == [QUAD._replace(subject=NamedNode("https://example.org/a"))]
    assert document == {"@context": {"p": "urn:p"}, "@id": "a", "p": ["Ada"]}
    assert options == {"base": "https://example.org/"}
