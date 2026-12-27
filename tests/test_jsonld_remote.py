"""Run the W3C remote-document cases through a local HTTP origin."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import pytest
import sys
import threading
from urllib.parse import urljoin

from tests.w3c.jsonld.manifests import SUITE, cases

pytest.importorskip("jiter")

from pymantic.parsers._jsonld.loading import requests_loader  # noqa: E402
from pymantic.parsers._jsonld.source import JSONLDError  # noqa: E402
from tests.w3c.jsonld.runner import comparable, prepare  # noqa: E402

REMOTE = list(cases("remote-doc"))
BASE = REMOTE[0].manifest_base
OPTIONS = {case.input_url: case.options for case in REMOTE}


class Origin(BaseHTTPRequestHandler):
    """Serve only the pinned remote document directory with manifest headers."""

    def do_GET(self):
        name = self.path.removeprefix("/remote-doc/")
        if "/" in name or name.startswith("."):
            self.send_error(404)
            return
        opts = OPTIONS.get(BASE + self.path.lstrip("/"), {})
        if "redirectTo" in opts:
            self.send_response(opts["httpStatus"])
            self.send_header("Location", "/" + opts["redirectTo"])
            self.end_headers()
            return
        path = SUITE / "remote-doc" / name
        if not path.is_file():
            self.send_error(404)
            return
        body = path.read_bytes()
        media = {".json": "application/json", ".html": "text/html"}
        default = media.get(path.suffix, "application/ld+json")
        self.send_response(200)
        self.send_header("Content-Type", opts.get("contentType", default))
        self.send_header("Content-Length", str(len(body)))
        links = opts.get("httpLink", [])
        for link in [links] if isinstance(links, str) else links:
            self.send_header("Link", link)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


@pytest.fixture(scope="module")
def remote_origin():
    if sys.platform == "emscripten":
        pytest.skip("Pyodide cannot run a threaded HTTP server")
    with HTTPServer(("127.0.0.1", 0), Origin) as server:
        local = f"http://127.0.0.1:{server.server_port}/"

        def fetch(url, options):
            assert url.startswith(BASE + "remote-doc/")
            result = requests_loader(local + url[len(BASE) :], options)
            if result["contentType"] == "text/html":
                pytest.importorskip("selectolax")
            for key in ("documentUrl", "contextUrl"):
                if result[key]:
                    assert result[key].startswith(local)
                    result[key] = urljoin(BASE, result[key][len(local) :])
            return result

        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield fetch
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("case", REMOTE, ids=lambda c: c.id)
def test_remote_document(case, remote_origin):
    from pymantic.parsers._jsonld.expand import expand

    if case.error_code:
        with pytest.raises(JSONLDError) as raised:
            expand(*prepare(case, remote_origin))
        assert raised.value.code == case.error_code
    else:
        result = expand(*prepare(case, remote_origin))
        assert comparable(result) == comparable(
            json.loads(case.expected_path.read_bytes())
        )
