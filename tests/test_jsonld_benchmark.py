"""Smoke-test the optional PyLD comparison with real data."""

from importlib.util import find_spec
import os
from pathlib import Path
import pytest
import subprocess
import sys

pytest.importorskip("pyld")
pytest.importorskip("jiter")


def test_benchmark():
    script = Path(__file__).parents[1] / "benchmarks/jsonld.py"
    result = subprocess.run(
        [sys.executable, str(script), "--nodes", "2", "--repeat", "1"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert not result.stderr
    assert "4 equivalent quads" in result.stdout
    for stage in ("decode", "expand", "total", "located error"):
        assert stage in result.stdout


@pytest.mark.skipif(
    "PYMANTIC_BASELINE" not in os.environ, reason="needs RDF 1.2 checkout"
)
def test_previous_parser_comparison():
    script = Path(__file__).parents[1] / "benchmarks/jsonld.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--baseline",
            os.environ["PYMANTIC_BASELINE"],
            "--nodes",
            "8",
            "--repeat",
            "2",
            "--runs",
            "2",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert not result.stderr
    for label in (
        "small",
        "graph",
        "lists",
        "schema",
        "decoded",
        "bytes",
        "first",
    ):
        assert label in result.stdout
    if find_spec("selectolax"):
        assert "HTML (five scripts)" in result.stdout
    else:
        assert "HTML skipped" in result.stdout
    assert result.stdout.count("equivalent quads") >= 4
