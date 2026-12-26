"""HTML5 recovery, tree reuse and source coordinates for embedded JSON-LD."""

import pytest
from xml.etree import ElementTree

pytest.importorskip("jiter")
from pymantic.parsers.jsonld import (  # noqa: E402
    JSONLDError,
    jsonld_parser,
    soup_elements,
)

SCRIPT = '<script type="application/ld+json">'
URL = "https://example.org/page"


@pytest.mark.parametrize("backend", ["html.parser", "lxml", "html5lib"])
def test_beautiful_soup_tree(backend):
    bs4 = pytest.importorskip("bs4")
    if backend != "html.parser":
        pytest.importorskip(backend)
    soup = bs4.BeautifulSoup(
        '<base href="/people/">'
        '<template><script type="application/ld+json">ignored</script></template>'
        '<script type="application/ld+json" id="ada">'
        '{"@id":"ada","urn:name":"Ada &amp; Co."}</script>'
        '<script type="application/ld+json">\n{"@id":42}</script>',
        backend,
    )
    dataset = jsonld_parser.parse_html_tree(
        soup, source=URL + "#ada", adapter=soup_elements
    )
    (quad,) = dataset
    assert str(quad.subject) == "https://example.org/people/ada"
    assert str(quad.object) == "Ada &amp; Co."
    with pytest.raises(JSONLDError) as error:
        jsonld_parser.parse_html_tree(soup, source=URL, adapter=soup_elements)
    at = error.value.location
    assert at.name == URL + " [JSON-LD script 2]"
    assert (at.pointer, at.line, at.column) == ("/@id", 2, 8)


def test_tree_adapter_shares_blank_nodes_and_resolves_base():
    tree = ElementTree.fromstring(
        '<html><base href="/books/"/>'
        + SCRIPT
        + '{"@id":"_:a","urn:author":{"@id":"ada"}}</script>'
        + SCRIPT
        + '{"@id":"_:a","urn:title":"Example"}</script></html>'
    )

    def elements(root):
        for node in root.iter():
            yield node.tag, node.attrib, node.text or ""

    dataset = jsonld_parser.parse_html_tree(tree, source=URL, adapter=elements)
    assert len(dataset) == 2
    assert len({quad.subject for quad in dataset}) == 1
    assert "https://example.org/books/ada" in {str(quad.object) for quad in dataset}


def test_tree_without_source_reports_script_number_and_local_coordinates():
    tree = ElementTree.fromstring(
        "<html>" + SCRIPT + "{}</script>" + SCRIPT + '\n{"@id":42}</script></html>'
    )
    with pytest.raises(JSONLDError) as error:
        jsonld_parser.parse_html_tree(
            tree,
            source=URL,
            adapter=lambda root: ((n.tag, n.attrib, n.text) for n in root),
        )
    at = error.value.location
    assert at.name == URL + " [JSON-LD script 2]"
    assert (at.line, at.column, at.offset, at.pointer) == (2, 8, 8, "/@id")


def test_html5_ignores_self_closing_flag_on_script():
    pytest.importorskip("selectolax.lexbor")
    page = '<script type="application/ld+json"/>{"urn:p":"Ada"}</script>'
    assert len(jsonld_parser.parse_html(page)) == 1


def test_html_base_is_serialized_but_rdf_reference_keeps_its_spelling():
    pytest.importorskip("selectolax.lexbor")
    page = (
        '<base href="/my folder/">' + SCRIPT + '{"@id":"São_Paulo","urn:p":1}</script>'
    )
    (quad,) = jsonld_parser.parse_html(page, source=URL)
    assert str(quad.subject) == "https://example.org/my%20folder/São_Paulo"


@pytest.mark.parametrize("source", ["", "local-file.html"])
def test_tree_absolute_base_without_source_url(source):
    tree = ElementTree.fromstring(
        '<html><base href="https://EXAMPLE.org:443/a b/"/>'
        + SCRIPT
        + '{"@id":"item","urn:p":"value"}</script></html>'
    )
    (quad,) = jsonld_parser.parse_html_tree(
        tree,
        source=source,
        adapter=lambda root: ((n.tag, n.attrib, n.text) for n in root),
    )
    assert str(quad.subject) == "https://example.org/a%20b/item"


@pytest.mark.parametrize("inline", [True, False])
def test_html_override_does_not_redirect_relative_context(inline):
    pytest.importorskip("selectolax.lexbor")
    context = '"@context":"page/ctx",' if inline else ""
    page = SCRIPT + "{" + context + '"@id":"item","name":"Ada"}</script>'
    contexts = {URL + "/ctx": {"@context": {"name": "urn:name"}}}
    options = {
        "base": "https://other.example/",
        "documentLoader": lambda url, opts: {"document": contexts[url]},
    }
    if not inline:
        options["expandContext"] = "page/ctx"
    (quad,) = jsonld_parser.parse_html(page, source=URL, options=options)
    assert str(quad.subject) == "https://other.example/item"
    assert str(quad.predicate) == "urn:name"


def test_html_source_label_does_not_replace_base_on_context_reset():
    pytest.importorskip("selectolax.lexbor")
    page = SCRIPT + '{"@context":null,"@id":"ada","urn:name":"Ada"}</script>'
    (quad,) = jsonld_parser.parse_html(page, source="page.html", options={"base": URL})
    assert str(quad.subject) == "https://example.org/ada"


def test_existing_lexbor_tree_uses_current_nodes_and_selects_fragment():
    lexbor = pytest.importorskip("selectolax.lexbor")
    tree = lexbor.LexborHTMLParser(
        SCRIPT + 'broken</script><script id="pick" type="application/ld+json">'
        '{"urn:p":"Ada"}</script>'
    )
    tree.css_first("#pick").attrs["id"] = "new"
    assert len(jsonld_parser.parse_html_tree(tree, source=URL + "#new")) == 1


@pytest.mark.parametrize("body", ['{"@id":42}', '{"@id":]}'])
def test_original_offsets_after_html5_newline_normalization(body):
    pytest.importorskip("selectolax.lexbor")
    page = "é\r\n" + SCRIPT + "\r\n\r" + body + "</SCRIPT>"
    with pytest.raises(JSONLDError) as error:
        jsonld_parser.parse_html(page, source=URL)
    at = error.value.location
    assert at.name == URL
    assert (at.line, at.column, at.offset) == (4, 8, page.encode().index(b":") + 1)


def test_ambiguous_source_does_not_blame_a_script_in_a_comment():
    pytest.importorskip("selectolax.lexbor")
    script = SCRIPT + "]</script>"
    with pytest.raises(JSONLDError) as error:
        jsonld_parser.parse_html("<!--" + script + "-->" + script, source=URL)
    assert error.value.location.name == URL + " [JSON-LD script 1]"
    assert error.value.location.offset == 0


def test_null_replacement_does_not_match_an_unrelated_comment():
    pytest.importorskip("selectolax.lexbor")
    script = SCRIPT + '{"urn:p":"\x00","@id":42}</script>'
    comment = "<!--" + script.replace("\x00", "\ufffd") + "-->"
    with pytest.raises(JSONLDError) as error:
        jsonld_parser.parse_html(comment + "\n" + script, source=URL)
    assert error.value.location.name == URL + " [JSON-LD script 1]"
    assert error.value.location.pointer == "/@id"


def test_empty_script_has_page_coordinates():
    pytest.importorskip("selectolax.lexbor")
    page = "<title>Page</title>\n" + SCRIPT + "</script>"
    with pytest.raises(JSONLDError) as error:
        jsonld_parser.parse_html(page, source=URL)
    at = error.value.location
    assert (at.name, at.line, at.offset) == (URL, 2, page.index("</script>"))
