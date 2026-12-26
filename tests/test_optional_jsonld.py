"""Exercise public parser imports with and without the optional JSON-LD extra."""

from importlib import import_module
from importlib.util import find_spec
import pytest

JSONLD_INSTALLED = find_spec("jiter") is not None
without_jsonld = pytest.mark.skipif(JSONLD_INSTALLED, reason="run tox -e core")
with_jsonld = pytest.mark.skipif(not JSONLD_INSTALLED, reason="needs the jsonld extra")

CORE_EXPORTS = {"linetrig_parser", "nquads_parser", "ntriples_parser", "turtle_parser"}
JSONLD_EXPORTS = {
    "Diagnostic",
    "JSONLDError",
    "JSONLDParser",
    "Location",
    "jsonld_parser",
    "requests_loader",
    "soup_elements",
}


def star_import_parsers():
    namespace = {}
    exec("from pymantic.parsers import *", namespace)
    return {name for name in namespace if not name.startswith("_")}


@without_jsonld
def test_star_import_omits_jsonld_without_extra():
    assert star_import_parsers() == CORE_EXPORTS


@with_jsonld
def test_star_import_includes_public_jsonld_api():
    assert star_import_parsers() == CORE_EXPORTS | JSONLD_EXPORTS


@with_jsonld
def test_public_parser_reads_ordinary_literals():
    from pymantic.parsers import jsonld_parser
    from pymantic.primitives import Literal, NamedNode, Quad

    dataset = jsonld_parser.parse_string('{"@id":"urn:s","urn:p":"text"}')
    assert set(dataset) == {
        Quad(NamedNode("urn:s"), NamedNode("urn:p"), Literal("text"), None)
    }


@with_jsonld
@pytest.mark.skipif(find_spec("selectolax") is not None, reason="run tox -e jsonld")
def test_html_names_the_missing_extra():
    from pymantic.parsers import JSONLDParser

    page = '<script type="application/ld+json">{}</script>'

    def load(url, options):
        return {"document": page, "documentUrl": url, "contentType": "text/html"}

    parser = JSONLDParser(document_loader=load)
    for method, value in ((parser.parse_html, page), (parser.parse_url, "urn:page")):
        with pytest.raises(ImportError, match=r"pip install 'pymantic\[html\]'"):
            method(value)


@with_jsonld
@pytest.mark.skipif(find_spec("rfc8785") is not None, reason="needs jiter alone")
def test_json_literal_names_the_missing_canonicalization_dependency():
    from pymantic.parsers import jsonld_parser

    with pytest.raises(ImportError, match=r"rfc8785.*pip install 'pymantic\[jsonld\]'"):
        jsonld_parser.parse_json({"urn:p": {"@value": {"a": 1}, "@type": "@json"}})


@without_jsonld
@pytest.mark.parametrize("name", sorted(JSONLD_EXPORTS))
def test_jsonld_attribute_names_the_missing_extra(name):
    with pytest.raises(ImportError, match=r"pip install 'pymantic\[jsonld\]'"):
        getattr(import_module("pymantic.parsers"), name)


@without_jsonld
def test_jsonld_module_names_the_missing_extra():
    with pytest.raises(ImportError, match=r"pip install 'pymantic\[jsonld\]'"):
        import_module("pymantic.parsers.jsonld")
