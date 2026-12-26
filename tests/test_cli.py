"""Exercise the CLI with real documents and the installed parsers."""

from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.util import find_spec
import os
import pytest
import subprocess
import sys
import threading

from pymantic.cli import main

TRIPLE = '<urn:s> <urn:p> "café" .\n'
JSONLD = '{"@id":"urn:s","urn:p":"café"}'
HTML = f'<script type="application/ld+json">{JSONLD}</script>'


@pytest.mark.skipif(sys.platform == "emscripten", reason="requires subprocesses")
def test_module_pipeline():
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "pymantic",
            "convert",
            "--from",
            "ttl",
            "--base",
            "https://example.org/",
            "--to",
            "ntriples",
        ],
        input='<s> <urn:p> "café" .'.encode(),
        capture_output=True,
    )
    assert (run.returncode, run.stderr) == (0, b"")
    assert run.stdout.decode() == TRIPLE.replace("urn:s", "https://example.org/s")


def test_compare_and_canonicalize(tmp_path, capsys):
    a = tmp_path / "a.ttl"
    b = tmp_path / "b.nq"
    a.write_text('_:a <urn:p> "1" .')
    b.write_text('_:b <urn:p> "1" .')
    assert main(["compare", str(a), str(b)]) == 0
    assert capsys.readouterr() == ("", "")
    assert main(["canonicalize", str(a)]) == 0
    output = capsys.readouterr()
    assert output.out.startswith("_:") and output.out.endswith(' <urn:p> "1" .\n')
    assert main(["canonicalize", str(b)]) == 0
    assert capsys.readouterr() == output
    b.write_text('_:b <urn:p> "1" <urn:g> .')
    assert main(["compare", str(a), str(b)]) == 1
    assert capsys.readouterr() == ("", "")
    assert main(["convert", str(b), "--to", "ttl"]) == 2
    out, err = capsys.readouterr()
    assert not out and "named graph" in err


def test_empty_named_graph(tmp_path, capsys):
    source = tmp_path / "empty.trig"
    source.write_text("<urn:g> { }\n")
    assert main(["convert", str(source), "--to", "linetrig"]) == 0
    assert capsys.readouterr() == ("<urn:g> { }\n", "")
    for command in ("convert", "canonicalize"):
        assert main([command, str(source)]) == 2
        out, err = capsys.readouterr()
        assert not out and "empty named graph" in err


def test_validate(tmp_path, capsys):
    source = tmp_path / "good.nt"
    source.write_text(TRIPLE, encoding="utf8")
    assert main(["validate", str(source)]) == 0
    assert capsys.readouterr() == ("", "")
    source.write_text(TRIPLE + "broken", encoding="utf8")
    assert main(["validate", str(source)]) == 2
    out, err = capsys.readouterr()
    assert not out and str(source) in err and "line 2" in err


def test_jsonld(tmp_path, capsys):
    source = tmp_path / "data.jsonld"
    source.write_text(JSONLD, encoding="utf8")
    args = ["convert", str(source)]
    if not find_spec("jiter"):
        assert main(args) == 2
        assert "pymantic[jsonld]" in capsys.readouterr().err
        return
    assert main(args) == 0
    assert capsys.readouterr() == (TRIPLE, "")
    source.write_text('{\n "@context":{"x":{"@id":42}}}')
    assert main(args) == 2
    out, err = capsys.readouterr()
    assert not out and f"{source}:2:" in err and "/@context/x/@id" in err
    source.write_text('{"@context":"https://elsewhere.example/", "urn:p":"x"}')
    assert main(args) == 2
    assert "disabled" in capsys.readouterr().err
    assert main(args + ["--schema-org"]) == 0
    out, err = capsys.readouterr()
    assert '<urn:p> "x"' in out and "/@context" in err


def test_extract(tmp_path, capsys):
    pytest.importorskip("jiter")
    source = tmp_path / "page.html"
    source.write_text(HTML, encoding="utf8")
    args = ["extract", str(source)]
    if not find_spec("selectolax"):
        assert main(args) == 2
        assert "pymantic[html]" in capsys.readouterr().err
        return
    assert main(args) == 0
    assert capsys.readouterr() == (TRIPLE, "")


@pytest.mark.skipif(sys.platform == "emscripten", reason="requires sockets")
def test_extract_url_limits_network_access(capsys):
    pytest.importorskip("selectolax")
    paths = []

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            paths.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(
                (
                    HTML
                    if self.path == "/"
                    else HTML.replace('{"@id"', '{"@context":"/context","@id"')
                ).encode()
            )

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Page) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            assert main(["extract", url]) == 0
            assert capsys.readouterr() == (TRIPLE, "")
            assert main(["extract", url + "external"]) == 2
            assert "disabled" in capsys.readouterr().err
            assert paths == ["/", "/external"]
        finally:
            server.shutdown()
            thread.join()


def test_turtle_error_and_roundtrip(tmp_path, capsys):
    path = tmp_path / "input.ttl"
    path.write_text("\nmissing:s <urn:p> <urn:o> .")
    assert main(["validate", str(path)]) == 2
    out, err = capsys.readouterr()
    assert not out and f"{path}:2:1" in err and "undefined prefix 'missing'" in err
    path.write_text("<s> <urn:p> <urn:o> .")
    assert main(["convert", str(path), "--to", "turtle"]) == 0
    out, err = capsys.readouterr()
    assert not err and (tmp_path / "s").as_uri() in out
    result = tmp_path / "result.ttl"
    result.write_text(out)
    assert main(["compare", str(path), str(result)]) == 0
    assert capsys.readouterr() == ("", "")


def test_xhtml_extract(tmp_path, capsys):
    pytest.importorskip("jiter")
    path = tmp_path / "data.xhtml"
    path.write_text(
        '<html xmlns="http://www.w3.org/1999/xhtml">' + HTML + "</html>",
        encoding="utf8",
    )
    assert main(["extract", str(path)]) == 0
    assert capsys.readouterr() == (TRIPLE, "")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["validate"], "--from"),
        (["validate", "--base", "relative"], "absolute IRI"),
        (["validate", "--base", "https://bad host/"], "absolute IRI"),
        (["compare", "-", "-"], "only one input"),
    ],
)
def test_usage_errors(args, message, capsys):
    if args == ["validate"]:
        assert main(args) == 2
    else:
        with pytest.raises(SystemExit) as exit_info:
            main(args)
        assert exit_info.value.code == 2
    out, err = capsys.readouterr()
    assert not out and message in err


def test_version(capsys):
    from pymantic import version

    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr() == (f"pymantic {version}\n", "")


@pytest.mark.parametrize("extension", ["nt", "nq"])
def test_line_parser_reports_semantic_error(tmp_path, capsys, extension):
    source = tmp_path / ("data." + extension)
    source.write_text(TRIPLE + '# comment\n<relative> <urn:p> "bad" .', encoding="utf8")
    assert main(["convert", str(source)]) == 2
    out, err = capsys.readouterr()
    assert not out and f"{source}: line 3" in err and "must be absolute" in err


def test_invalid_utf8_in_line_input(tmp_path, capsys):
    path = tmp_path / "bad.nq"
    path.write_bytes(TRIPLE.encode() + b"\xff")
    assert main(["validate", str(path)]) == 2
    out, err = capsys.readouterr()
    assert not out and f"{path}: line 2" in err and "utf-8" in err


@pytest.mark.skipif(sys.platform == "emscripten", reason="requires subprocesses")
def test_pipeline_utf8():
    command = [sys.executable, "-m", "pymantic"]
    env = dict(os.environ, PYTHONIOENCODING="latin1")
    invalid = subprocess.run(
        command + ["validate", "--from", "nt"],
        env=env,
        input=b'<urn:s> <urn:p> "\xff" .\n',
        capture_output=True,
    )
    assert invalid.returncode == 2 and not invalid.stdout
    assert b"<stdin>: line 1" in invalid.stderr and b"utf-8" in invalid.stderr
    valid = subprocess.run(
        command + ["convert", "--from", "ttl"],
        env=env,
        input=TRIPLE.encode(),
        capture_output=True,
    )
    assert (valid.returncode, valid.stdout, valid.stderr) == (0, TRIPLE.encode(), b"")


@pytest.mark.skipif(
    sys.platform in ("emscripten", "win32"), reason="requires POSIX pipes"
)
def test_closed_pipe():
    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "wb") as output:
        run = subprocess.run(
            [sys.executable, "-m", "pymantic", "convert", "--from", "nt"],
            input=TRIPLE.encode(),
            stdout=output,
            stderr=subprocess.PIPE,
        )
    assert (run.returncode, run.stderr) == (2, b"pymantic: output pipe closed\n")


def test_extract_local_filename_with_hash(tmp_path, capsys):
    pytest.importorskip("selectolax")
    path = tmp_path / "visit#1.html"
    path.write_text(HTML + HTML.replace("urn:s", "urn:t"), encoding="utf8")
    assert main(["extract", str(path)]) == 0
    out, err = capsys.readouterr()
    assert not err
    assert set(out.splitlines(True)) == {TRIPLE, TRIPLE.replace("urn:s", "urn:t")}


def test_linetrig_reports_only_document_line(tmp_path, capsys):
    path = tmp_path / "bad.trig"
    path.write_text("# comment\n<urn:g> { <urn:s> <urn:p> . }\n")
    assert main(["validate", str(path)]) == 2
    out, err = capsys.readouterr()
    assert not out and str(path) in err and "line 2" in err and "line 1" not in err


def test_schema_diagnostics_survive_later_error(tmp_path, capsys):
    pytest.importorskip("jiter")
    path = tmp_path / "bad.jsonld"
    path.write_text('{"@context":"https://bad.example/","@id":42}')
    assert main(["convert", "--schema-org", str(path)]) == 2
    out, err = capsys.readouterr()
    assert not out and "ignored-context" in err and "/@context" in err
    assert "invalid @id value" in err and "/@id" in err


def test_pretty_turtle(tmp_path, capsys):
    path = tmp_path / "names.ttl"
    path.write_text("@prefix : <urn:ex:> . :s :knows :a, :b ; a :Person .")
    assert main(["convert", "--pretty", str(path)]) == 0
    assert capsys.readouterr() == (
        "@prefix : <urn:ex:> .\n\n:s a :Person ;\n    :knows :a, :b .\n",
        "",
    )
    with pytest.raises(SystemExit) as exit_info:
        main(["convert", "--pretty", "--to", "nt", str(path)])
    assert exit_info.value.code == 2
    assert "--pretty" in capsys.readouterr().err


def test_pretty_extract(tmp_path, capsys):
    pytest.importorskip("selectolax")
    path = tmp_path / "school.html"
    path.write_text(
        '<script type="application/ld+json">{"@context":"https://schema.org",'
        '"@type":"EducationalOrganization","name":"Summerfield"}</script>'
    )
    assert main(["extract", "--schema-org", "--pretty", str(path)]) == 0
    out, err = capsys.readouterr()
    assert not err
    assert (
        '[] a schema:EducationalOrganization ;\n    schema:name "Summerfield" .' in out
    )
