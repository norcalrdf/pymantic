"""Resolve published URLs to pinned W3C fixtures for either parser operation."""

import pytest
from urllib.parse import urldefrag, urljoin

from pymantic.parsers._jsonld.loading import ParseState, load
from tests.w3c.jsonld.manifests import SUITE


def prepare(case, loader=None):
    """Load an input, keeping the published URL as the document base."""

    def local(url, options):
        if not url.startswith(case.manifest_base):
            raise FileNotFoundError(url)
        path = (SUITE / urldefrag(url[len(case.manifest_base) :]).url).resolve()
        if not path.is_relative_to(SUITE):
            raise FileNotFoundError(url)
        media = "text/html" if path.suffix == ".html" else "application/ld+json"
        if url == case.input_url:
            media = case.options.get("contentType", media)
        if media == "text/html":
            pytest.importorskip("selectolax")
        return {"document": path.read_bytes(), "documentUrl": url, "contentType": media}

    opts = case.options.copy()
    if "expandContext" in opts:
        opts["expandContext"] = urljoin(case.manifest_base, opts["expandContext"])
    if "processingMode" not in opts and opts.get("specVersion") == "json-ld-1.0":
        opts["processingMode"] = "json-ld-1.0"
    opts.setdefault("extractAllScripts", case.algorithm == "toRdf")
    state = ParseState(opts, loader or local)
    return load(case.input_url, state), state


def comparable(value, *, ordered=False, literal=False):
    """Preserve list and JSON order while comparing expanded arrays as multisets."""
    if isinstance(value, list):
        items = [comparable(v, literal=literal) for v in value]
        return ("array", items if ordered or literal else sorted(items))
    if isinstance(value, dict):
        return (
            "object",
            [
                (
                    k,
                    comparable(
                        v, ordered=k == "@list", literal=literal or k == "@value"
                    ),
                )
                for k, v in sorted(value.items())
            ],
        )
    if type(value) in (int, float):
        return ("number", value)
    return (type(value).__name__, value)
