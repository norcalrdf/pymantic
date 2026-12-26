"""Parse JSON-LD documents into Pymantic datasets."""

from pymantic.parsers.base import BaseParser

from .expand import expand
from .loading import (
    ParseState,
    decoded_document,
    load,
    load_html,
    load_html_tree,
)
from .nodes import node_map
from .rdf import to_rdf
from .schemaorg import SchemaOrg
from .source import decode

_OPTIONS = {
    "base",
    "documentLoader",
    "expandContext",
    "extractAllScripts",
    "ordered",
    "processingMode",
    "produceGeneralizedRdf",
    "rdfDirection",
}


class JSONLDParser(BaseParser):
    """Read JSON-LD with a fresh context and blank node scope for each document."""

    reads_quads = True

    def __init__(self, environment=None, *, document_loader=None, mode="strict"):
        super().__init__(environment)
        if mode not in ("strict", "schema.org"):
            raise ValueError(f"Unknown JSON-LD parser mode {mode!r}")
        self.mode = mode
        self.document_loader = document_loader

    def _state(self, sink, options, diagnostics):
        self._check_sink(sink)
        state = ParseState(options, self.document_loader)
        opts = state.options
        for name in opts:
            if name not in _OPTIONS:
                raise ValueError(f"Unsupported JSON-LD option {name!r}")
        if opts.get("processingMode", "json-ld-1.1") not in (
            "json-ld-1.0",
            "json-ld-1.1",
        ):
            raise ValueError("processingMode must be json-ld-1.0 or json-ld-1.1")
        if opts.get("rdfDirection") not in (
            None,
            "i18n-datatype",
            "compound-literal",
            "rdf12",
        ):
            raise ValueError("Invalid rdfDirection")
        for name in ("extractAllScripts", "produceGeneralizedRdf", "ordered"):
            if name in opts and not isinstance(opts[name], bool):
                raise TypeError(f"{name} must be a boolean")
        if opts.get("base") is not None and not isinstance(opts["base"], str):
            raise TypeError("base must be a string or None")
        if state.document_loader is not None and not callable(state.document_loader):
            raise TypeError("documentLoader must be callable")
        opts.setdefault("extractAllScripts", True)
        if self.mode == "schema.org":
            state.schema = SchemaOrg(diagnostics)
        return state

    def _convert(self, doc, state, sink):
        expanded = expand(doc, state)
        result = to_rdf(node_map(expanded, state), self.env, state)
        if sink is None:
            return result
        for quad in result:
            sink.add(quad)
        return sink

    def parse_json(self, jobj, sink=None, options=None, *, diagnostics=None):
        """Read a decoded JSON value, reporting paths without text coordinates."""
        state = self._state(sink, options, diagnostics)
        return self._convert(decoded_document(jobj), state, sink)

    def parse_string(
        self, data, sink=None, options=None, *, diagnostics=None, source=None
    ):
        """Read JSON text or UTF-8 bytes and retain the source name for errors."""
        state = self._state(sink, options, diagnostics)
        if source is not None:
            source = str(source)
        return self._convert(decode(data, source), state, sink)

    def parse(self, data, sink=None, options=None, *, diagnostics=None, source=None):
        """Read JSON from text, bytes or an open stream."""
        self._check_sink(sink)
        if hasattr(data, "read"):
            if source is None:
                source = getattr(data, "name", None)
            data = data.read()
        return self.parse_string(
            data, sink, options, diagnostics=diagnostics, source=source
        )

    def parse_html(self, data, sink=None, options=None, *, diagnostics=None, source=""):
        """Read JSON-LD scripts from HTML with the optional pymantic[html] extra."""
        state = self._state(sink, options, diagnostics)
        return self._convert(load_html(data, str(source), state.options), state, sink)

    def parse_html_tree(
        self,
        tree,
        sink=None,
        options=None,
        *,
        diagnostics=None,
        source="",
        adapter=None,
    ):
        """Read a Lexbor tree or adapt another tree to (tag, attributes, text) tuples.

        The adapter receives the tree and yields elements in document order.
        Include base elements, scripts and all elements with IDs. Supply lowercase
        HTML names and the script text as a string without decoding HTML entities.
        """
        state = self._state(sink, options, diagnostics)
        doc = load_html_tree(tree, str(source), state.options, adapter)
        return self._convert(doc, state, sink)

    def parse_url(self, url, sink=None, options=None, *, diagnostics=None):
        """Retrieve a document through an explicitly supplied loader."""
        state = self._state(sink, options, diagnostics)
        return self._convert(load(url, state), state, sink)
