"""Offline Schema.org context resolution and evidenced validator coercions."""

from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files

from .context import Context, process_context
from .loading import ParseState, referring_location
from .source import Document, Location, decode

_DATA = files(__package__).joinpath("data").joinpath("schemaorg")
_BASES = ("http://schema.org/", "https://schema.org/")
_ALIASES = {
    base.rstrip("/") + path
    for base in _BASES
    for path in ("", "/", "/docs/jsonldcontext.json", "/docs/jsonldcontext.jsonld")
}


@dataclass(frozen=True)
class Diagnostic:
    """Describe one compatibility decision at its original source location."""

    code: str
    location: Location
    reason: str
    action: str


def schema_context(url):
    """Resolve only the supported Schema.org aliases without external access."""
    if url in _ALIASES:
        return decode(_DATA.joinpath("context.jsonld").read_bytes(), url)
    return None


@lru_cache(maxsize=1)
def _ranges():
    values = decode(_DATA.joinpath("enumerations.json").read_bytes()).value
    return {prop: frozenset(members) for prop, members in values.items()}


@lru_cache(maxsize=2)
def _vocabulary(legacy):
    """Compile the fixed release once for each processing mode."""
    doc = schema_context("https://schema.org")
    state = ParseState({"processingMode": "json-ld-1.0"} if legacy else {})
    return process_context(
        Context(), doc.value["@context"], state, ("@context",), document=doc
    )


def enumeration_iri(predicate, value):
    """Resolve a bare enumeration name only within the property's declared range."""
    if not isinstance(predicate, str) or not isinstance(value, str):
        return None
    for base in _BASES:
        if predicate.startswith(base):
            if value in _ranges().get(predicate[len(base) :], ()):
                return base + value
    return None


class SchemaOrg:
    """Keep the offline context cache and diagnostics private to one document."""

    def __init__(self, diagnostics):
        self.diagnostics = diagnostics
        self.contexts = {}
        self.ignored = set()

    def apply_vocabulary(self, url, active, legacy):
        """Install a fresh term map only when no local definitions can interact."""
        if url not in _ALIASES or active.terms or active.vocab is not None:
            return False
        # The pinned context contains absolute definitions and a vocabulary.
        # New definitions replace terms in the map, never edit a shared term.
        template = _vocabulary(legacy)
        active.terms = template.terms.copy()
        active.vocab = template.vocab
        return True

    def context(self, url, origin):
        """Resolve Schema.org locally and leave foreign contexts inactive."""
        if url in self.contexts:
            return self.contexts[url]
        doc = schema_context(url)
        if doc is None:
            # A scoped context can be visited during validation and again for
            # every object that uses the term. Report its declaration once.
            if self.diagnostics is not None:
                location = referring_location(origin)
                if location not in self.ignored:
                    self.ignored.add(location)
                    self.diagnostics.append(
                        Diagnostic(
                            "ignored-context",
                            location,
                            "Unrecognized remote context",
                            "Skipped external context resolution",
                        )
                    )
            doc = Document({"@context": {}}, url)
        else:
            self.contexts[url] = doc
        doc.document_url = url
        return doc

    def coerce(self, predicate, value, document, path, *, key=False):
        """Apply the validator's bare enumeration rule to untyped strings."""
        iri = enumeration_iri(predicate, value)
        if iri and self.diagnostics is not None:
            self.diagnostics.append(
                Diagnostic(
                    "enum-iri",
                    document.locate(path, key=key),
                    f"Recognized an enumeration member for {predicate}",
                    f"Interpreted the string as {iri}",
                )
            )
        return iri
