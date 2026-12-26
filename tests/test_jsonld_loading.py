"""Document retrieval and script source locations on real HTTP responses."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import pytest
import sys
from threading import Thread

from tests.w3c.jsonld.manifests import SUITE, cases

pytest.importorskip("jiter")

from pymantic.parsers._jsonld.loading import (  # noqa: E402
    ParseState,
    RemoteContextsDisabledError,
    load,
    load_html,
    requests_loader,
)
from pymantic.parsers._jsonld.source import JSONLDError, decode  # noqa: E402
from tests.test_jsonld_remote import remote_origin  # noqa: E402,F401


@pytest.fixture
def web():
    if sys.platform == "emscripten":
        pytest.skip("Pyodide cannot run a threaded HTTP server")
    routes = {}
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append((self.path, self.headers.get("Accept")))
            status, headers, body = routes.get(self.path, (404, [], ""))
            self.send_response(status)
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, format, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", routes, requests
        finally:
            server.shutdown()
            thread.join()


def test_nested_refusal(web):
    base, _, requests = web
    caller = decode('{"@context":{"@import":"child"}}', base + "/parent")
    origin = caller.locate(("@context", "@import"))
    with pytest.raises(RemoteContextsDisabledError) as exc:
        load(base + "/child", ParseState(), origin)
    assert requests == []
    assert exc.value.location.name == base + "/child"
    assert exc.value.referring_location == origin
    assert exc.value.url == base + "/child"


def test_script_position():
    pytest.importorskip("selectolax")
    page = '<script type="application/ld+json">{}</script>\n\n<script type="application/ld+json">\n]</script>'
    with pytest.raises(JSONLDError) as exc:
        load_html(page, "http://example.org/page", {"extractAllScripts": True})
    at = exc.value.location
    assert exc.value.code == "invalid script element"
    assert (at.name, at.line, at.column, at.offset) == (
        "http://example.org/page",
        4,
        1,
        page.index("]"),
    )


def test_redirect_context_link_and_cache(web):
    base, routes, requests = web
    routes["/start"] = (302, [("Location", "/folder/data")], "")
    routes["/folder/data"] = (
        200,
        [
            ("Content-Type", "application/activity+json; charset=utf-8"),
            (
                "Link",
                '<ctx>; title="nested, context"; rel="http://www.w3.org/ns/json-ld#context"',
            ),
        ],
        '{"id":1}',
    )
    state = ParseState(document_loader=requests_loader)
    doc = load(base + "/start", state)
    assert doc.value == {"id": 1}
    assert doc.document_url == doc.name == base + "/folder/data"
    assert doc.context_url == base + "/folder/ctx"
    assert doc.content_type == "application/activity+json"
    assert load(base + "/start", state) is doc
    assert [request[0] for request in requests] == ["/start", "/folder/data"]
    assert requests[0][1].startswith("application/ld+json")


def test_redirect_malformed_document(web):
    base, routes, _ = web
    routes["/start"] = (301, [("Location", "/broken")], "")
    routes["/broken"] = (200, [("Content-Type", "application/json")], "\r\n]")
    origin = decode('{"ctx":1}', "parent.jsonld").locate(("ctx",))
    with pytest.raises(JSONLDError) as exc:
        load(base + "/start", ParseState(document_loader=requests_loader), origin)
    at = exc.value.location
    assert (at.name, at.line, at.column, at.offset) == (base + "/broken", 2, 1, 2)
    assert exc.value.referring_location == origin
    assert exc.value.__cause__ is not None


def test_context_link_conflict_and_ld_json_exception(web):
    base, routes, _ = web
    links = [
        ("Link", f'<{path}>; rel="http://www.w3.org/ns/json-ld#context"')
        for path in ["a", "b"]
    ]
    routes["/json"] = (200, [("Content-Type", "application/json"), *links], "{}")
    routes["/ld"] = (200, [("Content-Type", "application/ld+json"), *links], "{}")
    state = ParseState(document_loader=requests_loader)
    with pytest.raises(JSONLDError) as exc:
        load(base + "/json", state)
    assert exc.value.code == "multiple context link headers"
    assert load(base + "/ld", state).context_url is None


def test_alternate_link_and_invalid_media(web):
    base, routes, requests = web
    routes["/doc"] = (
        200,
        [
            ("Content-Type", "text/plain"),
            ("Link", '<data>; rel="alternate"; type="application/ld+json"'),
        ],
        "alternate representation",
    )
    routes["/data"] = (200, [("Content-Type", "application/ld+json")], "[]")
    routes["/plain"] = (200, [("Content-Type", "text/plain")], "[]")
    state = ParseState(document_loader=requests_loader)
    doc = load(base + "/doc", state)
    assert doc.value == [] and doc.name == base + "/data"
    with pytest.raises(JSONLDError) as exc:
        load(base + "/plain", state)
    assert exc.value.code == "loading document failed"
    assert [request[0] for request in requests] == ["/doc", "/data", "/plain"]


def test_decoded_callback_precedence(web):
    base, _, requests = web
    context = {"@context": {"name": "urn:name"}}

    def local_document(url, options):
        return {"document": context, "documentUrl": base + "/mirror"}

    state = ParseState({"documentLoader": local_document}, requests_loader)
    doc = load(base + "/ctx", state)
    assert doc.value == context
    assert doc.locate(("@context", "name")).line is None
    assert doc.name == base + "/mirror"
    assert requests == []


def test_script_selection_and_merged_locations():
    pytest.importorskip("selectolax")
    page = (
        '<base href="/folder/">\r\n'
        '<script type="text/plain">{}</script>\r'
        '<script type="application/ld+json">{"a":"é"}</script>\n'
        '<script id="a b" type=\'application/ld+json; profile="urn:profile"\'>'
        '[{"k":1},{"k":2}]</script>'
    )
    url = "http://example.org/page"
    assert load_html(page, url).value == {"a": "é"}
    assert load_html(page, url + "#a%20b", {"extractAllScripts": True}).value == [
        {"k": 1},
        {"k": 2},
    ]
    assert load_html(page, url, {"profile": "urn:profile"}).value == [
        {"k": 1},
        {"k": 2},
    ]
    merged = load_html(page, url, {"extractAllScripts": True})
    assert merged.value == [{"a": "é"}, {"k": 1}, {"k": 2}]
    assert merged.document_url == "http://example.org/folder/"
    at = merged.locate((2, "k"), key=True)
    offset = page.rindex('"k"')
    assert (at.pointer, at.name, at.line, at.column, at.offset) == (
        "/1/k",
        url,
        4,
        offset - page.rindex("\n"),
        len(page[:offset].encode()),
    )
    with pytest.raises(JSONLDError) as exc:
        load_html(page, url + "#absent")
    assert exc.value.code == "loading document failed"


@pytest.mark.parametrize(
    ("invalid", "pointer"),
    [
        ({"data": [float("inf")]}, "/data/0"),
        ({"data": float("nan")}, "/data"),
        ({"data": object()}, "/data"),
        ({"data": {1: "non-string key"}}, "/data"),
    ],
)
def test_invalid_decoded_document(invalid, pointer):
    from pymantic.parsers._jsonld.loading import decoded_document

    with pytest.raises(JSONLDError) as exc:
        decoded_document(invalid, "decoded")
    at = exc.value.location
    assert (at.name, at.pointer, at.line, at.offset) == ("decoded", pointer, None, None)


def test_decoded_cycles_and_shared_references():
    from pymantic.parsers._jsonld.loading import decoded_document

    child = [42]
    value = [child, child]
    assert decoded_document(value).value == value
    child.append(value)
    with pytest.raises(JSONLDError) as exc:
        decoded_document(value)
    assert exc.value.location.pointer == "/0/1"


def test_missing_media_and_alternate_cycle(web):
    base, routes, _ = web
    routes["/unspecified"] = (200, [], "{}")
    routes["/loop"] = (
        200,
        [
            ("Content-Type", "text/html"),
            ("Link", '</loop>; type="application/ld+json"; rel="alternate"'),
        ],
        "",
    )
    state = ParseState(document_loader=requests_loader)
    for path in ("/unspecified", "/loop", "/missing"):
        url = base + path
        with pytest.raises(JSONLDError) as exc:
            load(url, state)
        assert exc.value.code == "loading document failed"
        assert exc.value.location.name == url


def test_request_profile_for_context(web):
    pytest.importorskip("selectolax")
    base, routes, requests = web
    context = "http://www.w3.org/ns/json-ld#context"
    routes["/ctx"] = (
        200,
        [("Content-Type", "text/html")],
        '<script type="application/ld+json">{"wrong":true}</script>'
        f"<script type='application/ld+json; profile=\"{context}\"'>"
        '{"@context":{}}</script>',
    )
    origin = decode('{"@context":"ctx"}', base).locate(("@context",))
    state = ParseState(document_loader=requests_loader)
    assert load(base + "/ctx", state).value == {"wrong": True}
    assert load(base + "/ctx", state, origin).value == {"@context": {}}
    assert context in requests[-1][1]
    assert "text/html" not in requests[-1][1]


def test_script_scoping_and_original_html_text():
    pytest.importorskip("selectolax")
    page = (
        '<template><script type="application/ld+json">0</script></template>'
        '<textarea><script type="application/ld+json">1</script></textarea>'
        '<script type="application/ld+json">"&lt;"</script>'
    )
    assert load_html(page, "page").value == "&lt;"
    assert load_html("", "page", {"extractAllScripts": True}).value == []


def test_relative_html_base_uses_option():
    pytest.importorskip("selectolax")
    page = '<base href="folder/"><script type="application/ld+json">{}</script>'
    doc = load_html(page, "https://a.example/page", {"base": "https://b.example/input"})
    assert doc.document_url == "https://b.example/folder/"
    assert doc.name == "https://a.example/page"


def test_callback_selected_fragment():
    pytest.importorskip("selectolax")
    page = '<script type="application/ld+json">{}</script><script type="application/ld+json" id="second">[1]</script>'

    def mirror(url, options):
        return {
            "document": page,
            "documentUrl": "https://example.com/mirror",
            "contentType": "text/html",
        }

    state = ParseState(document_loader=mirror)
    assert load("https://example.com/entry#second", state).value == [1]


def test_callback_malformed_media():
    def mirror(url, options):
        return {
            "document": "{}",
            "documentUrl": "https://example.com/mirror",
            "contentType": "text/plain",
        }

    state = ParseState(document_loader=mirror)
    with pytest.raises(JSONLDError) as exc:
        load("https://example.com/unsupported", state)
    assert exc.value.code == "loading document failed"
    assert exc.value.location.name == "https://example.com/mirror"


def test_xhtml_entities_cdata_and_page_coordinates():
    page = (
        '<html xmlns="http://www.w3.org/1999/xhtml"><head>\r\n'
        '<script type="application/ld+json">'
        '{"é":"&lt;",\r\n<![CDATA["b":]]>2}</script></head></html>'
    )

    def xhtml(url, options):
        return {"contentType": "application/xhtml+xml", "document": page}

    doc = load("https://example.org/page", ParseState(document_loader=xhtml))
    assert doc.value == {"é": "<", "b": 2}
    where = doc.locate(("b",))
    assert (where.line, where.column, where.offset) == (
        3,
        17,
        page.encode().index(b"2}"),
    )


@pytest.mark.parametrize("case", list(cases("remote-doc")), ids=lambda case: case.id)
def test_w3c_remote_document_loading(case, remote_origin):  # noqa: F811
    state = ParseState(document_loader=remote_origin)
    if case.error_code:
        with pytest.raises(JSONLDError) as exc:
            load(case.input_url, state)
        assert exc.value.code == case.error_code
        return
    doc = load(case.input_url, state)
    resolved = case.options.get("redirectTo", "remote-doc/" + case.input_path.name)
    if case.input_path.name in {"la01-in.html", "la05-in.html"}:
        resolved = resolved.replace("-in.html", "-alternate.jsonld")
    assert doc.name == doc.document_url == case.manifest_base + resolved
    assert doc.value == json.loads((SUITE / resolved).read_text())
    linked = {
        "0010-in.json": "0010-context.jsonld",
        "0011-in.jldt": "0011-context.jsonld",
        "0013-in.json": "0013-context.html",
    }.get(case.input_path.name)
    expected = case.manifest_base + "remote-doc/" + linked if linked else None
    assert doc.context_url == expected


@pytest.mark.parametrize("case", list(cases("html")), ids=lambda case: case.id)
def test_w3c_embedded_document_loading(case):
    options = {"extractAllScripts": case.algorithm == "toRdf", **case.options}
    kwargs = {"content_type": options.get("contentType", "text/html")}
    if kwargs["content_type"] == "text/html":
        pytest.importorskip("selectolax")
    data = case.input_path.read_bytes()
    if case.error_code:
        with pytest.raises(JSONLDError) as exc:
            load_html(data, case.input_url, options, **kwargs)
        assert exc.value.code == case.error_code
        return
    doc = load_html(data, case.input_url, options, **kwargs)
    documents = doc.value if isinstance(doc.value, list) else [doc.value]
    # Each upstream HTML fixture uses one of these distinct root properties.
    properties = [
        next(k for k in node if k not in {"@context", "@id"}) for node in documents
    ]
    number = int(case.input_path.stem[1:4])
    expected = {
        3: ["@graph"],
        4: ["foo", "@graph"],
        5: ["foo", "ex:foo", "ex:bar"],
        6: [],
        7: [],
        22: ["ex:bar"],
    }.get(number, ["foo"])
    assert properties == expected
    if number == 10:
        assert documents[0]["foo"] == "&lt;&amp;&gt;"
    if number >= 18:
        base = "http://a.example.com/base" if number >= 20 else case.base
        assert doc.document_url == base


@pytest.mark.parametrize("data", [b"\r\n\xff", "\r\n\ud800"])
def test_invalid_page_encoding(data):
    with pytest.raises(JSONLDError) as exc:
        load_html(data, "page")
    where = exc.value.location
    assert exc.value.code == "loading document failed"
    assert (where.line, where.column, where.offset) == (2, 1, 2)


def test_invalid_loader_result_and_exception():
    origin = decode('{"@context":1}', "caller").locate(("@context",))

    def incomplete(url, options):
        return {"documentUrl": url + "/mirror"}

    def failing(url, options):
        raise OSError("offline")

    for loader, name in ((incomplete, "entry/mirror"), (failing, "entry")):
        state = ParseState(document_loader=loader)
        with pytest.raises(JSONLDError) as exc:
            load("entry", state, origin)
        assert exc.value.code == "loading document failed"
        assert exc.value.location.name == name
        assert exc.value.referring_location == origin


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("foo//bar/", "https://example.com/foo//bar/"),
        ("https://[", "https://example.com/page"),
        ("https://example.com:bad/", "https://example.com/page"),
        ("https://bad host/", "https://example.com/page"),
        ("JaVaScRiPt:alert(1)", "https://example.com/page"),
        ("data:text/plain,hello", "https://example.com/page"),
        ("//EXAMPLE.net:443/a/%2e%2e/b/", "https://example.net/b/"),
        ("/my folder/", "https://example.com/my%20folder/"),
        ("https://bücher.example/é/", "https://xn--bcher-kva.example/%C3%A9/"),
    ],
)
def test_html_base_resolution(href, expected):
    pytest.importorskip("selectolax")
    page = f'<base href="{href}"><script type="application/ld+json">{{}}</script>'
    assert load_html(page, "https://example.com/page").document_url == expected
