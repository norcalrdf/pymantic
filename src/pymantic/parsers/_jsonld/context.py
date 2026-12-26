"""Process JSON-LD contexts and expand IRIs (JSON-LD 1.1 API §§4.1, 4.2, 5.2)."""

from __future__ import annotations
from dataclasses import dataclass, field, replace
import re

from pymantic.serializers import IRIREF_FORBIDDEN
from pymantic.util import ABSOLUTE_IRI, resolve_iri, split_compact_iri

from .loading import ParseState, RemoteContextsDisabledError, load
from .source import Document, JSONLDError, Location

UNSET = object()
_REMOTE_LIMIT = 32
_CONTEXT_KEYS = {
    "@base",
    "@direction",
    "@import",
    "@language",
    "@propagate",
    "@protected",
    "@version",
    "@vocab",
}
_TERM_KEYS = {
    "@container",
    "@context",
    "@direction",
    "@id",
    "@index",
    "@language",
    "@nest",
    "@prefix",
    "@protected",
    "@reverse",
    "@type",
}
KEYWORDS = (
    _CONTEXT_KEYS
    | _TERM_KEYS
    | {
        "@graph",
        "@included",
        "@json",
        "@list",
        "@none",
        "@set",
        "@value",
    }
)
_RESERVED = re.compile(r"@[A-Za-z]+")


@dataclass(frozen=True)
class _Origin:
    document: Document
    path: tuple
    base_url: str | None
    referring: _Origin | None = None

    def child(self, key):
        return replace(self, path=self.path + (key,))

    def location(self, *, key=False) -> Location:
        return self.document.locate(self.path, key=key)

    def error(self, code, reason, *, key=False):
        return JSONLDError(
            code,
            reason,
            self.location(key=key),
            self.referring.location() if self.referring else None,
        )


@dataclass
class _MergedOrigin:
    local: dict
    origin: _Origin
    imported: _Origin

    def child(self, key):
        return (self.origin if key in self.local else self.imported).child(key)


@dataclass
class _Scope:
    value: object
    base_url: str | None
    origin: _Origin = field(compare=False)


@dataclass
class Term:
    iri: str | None = None
    type: str | None = None
    reverse: bool = False
    prefix: bool = False
    protected: bool = False
    container: frozenset[str] = frozenset()
    index: str | None = None
    nest: str | None = None
    # Explicit null blocks inheritance of the active context default.
    language: object = UNSET
    direction: object = UNSET
    scoped: _Scope | None = None


@dataclass
class Context:
    base: str | None = None
    vocab: str | None = None
    language: str | None = None
    direction: str | None = None
    terms: dict[str, Term] = field(default_factory=dict)
    previous: Context | None = None
    original_base: str | None = field(init=False)

    def __post_init__(self):
        self.original_base = self.base


def is_absolute(value):
    """Recognize an IRI with a scheme, excluding blank node identifiers."""
    return (
        isinstance(value, str)
        and ABSOLUTE_IRI.match(value) is not None
        and IRIREF_FORBIDDEN.isdisjoint(value)
    )


def _iri_or_blank(value):
    return is_absolute(value) or isinstance(value, str) and value.startswith("_:")


def expand_iri(
    active: Context, value: str, *, vocab: bool, relative: bool, define=None
) -> str | None:
    """Expand a keyword alias, term, compact IRI or document-relative reference."""
    if value is None or value in KEYWORDS:
        return value
    if _RESERVED.fullmatch(value):
        return None
    if define:
        define(value)
    term = active.terms.get(value)
    if term and (vocab or term.iri in KEYWORDS):
        return term.iri
    if ":" in value[1:]:
        parts = split_compact_iri(value)
        if parts is None or value.startswith("_:"):
            return value
        prefix, suffix = parts
        if define:
            define(prefix)
        term = active.terms.get(prefix)
        if term and term.prefix and term.iri is not None:
            return term.iri + suffix
        if is_absolute(value):
            return value
    if vocab and active.vocab is not None:
        return active.vocab + value
    if relative and active.base is not None:
        return resolve_iri(active.base, value)
    return value


def _container(value, legacy, origin):
    items = value if isinstance(value, list) else [value]
    if all(isinstance(item, str) for item in items):
        kinds = frozenset(items)
        if legacy:
            valid = value in ("@list", "@set", "@index", "@language")
        else:
            valid = kinds in ({"@list"}, {"@set"}) or kinds - {"@set"} in (
                {"@graph"},
                {"@id"},
                {"@index"},
                {"@language"},
                {"@type"},
                {"@graph", "@id"},
                {"@graph", "@index"},
            )
        if valid and len(items) == len(kinds):
            return kinds
    raise origin.error(
        "invalid container mapping", "Unsupported @container combination"
    )


class _Definitions:
    """Resolve dependencies within one local context, sharing its in-progress terms."""

    def __init__(self, active, local, origin, legacy, override_protected):
        self.active = active
        self.local = local
        self.origin = origin
        self.legacy = legacy
        self.override_protected = override_protected
        self.defined = {}

    def expand(self, value):
        return expand_iri(
            self.active, value, vocab=True, relative=False, define=self.define
        )

    def define(self, name):
        if name not in self.local or name in _CONTEXT_KEYS or self.defined.get(name):
            return
        origin = self.origin.child(name)
        if name in self.defined:
            raise origin.error(
                "cyclic IRI mapping", f"Circular dependency on {name!r}", key=True
            )
        if not name:
            raise origin.error("invalid term definition", "Empty term", key=True)
        value = self.local[name]
        if name == "@type":
            if (
                self.legacy
                or not isinstance(value, dict)
                or not value
                or value.keys() - {"@container", "@protected"}
                or value.get("@container", "@set") != "@set"
            ):
                raise origin.error("keyword redefinition", "Cannot redefine @type")
        elif name in KEYWORDS:
            raise origin.error(
                "keyword redefinition", f"Cannot redefine {name}", key=True
            )
        elif _RESERVED.fullmatch(name):
            return
        self.defined[name] = False
        previous = self.active.terms.pop(name, None)
        term = self.create(name, value, origin)
        if previous and previous.protected and not self.override_protected:
            if term is None or replace(term, protected=True) != previous:
                raise origin.error(
                    "protected term redefinition", f"Cannot change {name!r}"
                )
            # Validate the incoming scope at its own source. Python equality
            # alone cannot distinguish JSON booleans from numbers.
            term.protected = True
        if term is not None:
            self.active.terms[name] = term
        self.defined[name] = True

    def create(self, name, value, origin):
        simple = isinstance(value, str)
        if simple or value is None:
            value = {"@id": value}
        if not isinstance(value, dict):
            raise origin.error(
                "invalid term definition", "Expected a string, map or null"
            )
        term = Term(
            protected=value.get("@protected", self.local.get("@protected", False))
        )
        if not isinstance(term.protected, bool):
            raise origin.child("@protected").error(
                "invalid @protected value", "Expected a boolean"
            )
        if self.legacy and "@protected" in value:
            raise origin.child("@protected").error(
                "invalid term definition", "@protected requires 1.1"
            )
        if "@type" in value:
            raw = value["@type"]
            term.type = self.expand(raw) if isinstance(raw, str) else None
            allowed = (
                ("@id", "@vocab")
                if self.legacy
                else ("@id", "@vocab", "@json", "@none")
            )
            if term.type not in allowed and not is_absolute(term.type):
                raise origin.child("@type").error(
                    "invalid type mapping", "Expected a datatype or type keyword"
                )
        if "@reverse" in value:
            if self.reverse(term, value, origin) is None:
                return None
        elif "@id" in value and value["@id"] != name:
            where = origin if simple else origin.child("@id")
            if self.explicit_iri(term, name, value["@id"], simple, where) is None:
                return None
        else:
            term.iri = self.implicit_iri(name, origin)

        self.container(term, value, origin)
        self.mappings(term, name, value, origin)
        allowed = (
            {"@id", "@reverse", "@container", "@language", "@type"}
            if self.legacy
            else _TERM_KEYS
        )
        for key in value:
            if key not in allowed:
                raise origin.child(key).error(
                    "invalid term definition", f"Unsupported term key {key!r}", key=True
                )
        return term

    def container(self, term, value, origin):
        if "@container" in value and not term.reverse:
            term.container = _container(
                value["@container"], self.legacy, origin.child("@container")
            )
            if "@type" in term.container:
                term.type = term.type or "@id"
                if term.type not in ("@id", "@vocab"):
                    raise origin.child("@type").error(
                        "invalid type mapping", "Type maps require @id or @vocab"
                    )
        if "@index" in value:
            term.index = value["@index"]
            if (
                self.legacy
                or "@index" not in term.container
                or not isinstance(term.index, str)
                or not is_absolute(self.expand(term.index))
            ):
                raise origin.child("@index").error(
                    "invalid term definition", "Expected an IRI for an index container"
                )

    @staticmethod
    def mappings(term, name, value, origin):
        if "@context" in value:
            term.scoped = _Scope(
                value["@context"], origin.base_url, origin.child("@context")
            )
        if "@language" in value and "@type" not in value:
            term.language = _language(
                value["@language"],
                origin.child("@language"),
                "invalid language mapping",
            )
        if "@direction" in value and "@type" not in value:
            term.direction = _direction(value["@direction"], origin.child("@direction"))
        if "@nest" in value:
            term.nest = value["@nest"]
            if not isinstance(term.nest, str) or term.nest in KEYWORDS - {"@nest"}:
                raise origin.child("@nest").error(
                    "invalid @nest value", "Expected a term or @nest"
                )
        if "@prefix" in value:
            term.prefix = value["@prefix"]
            where = origin.child("@prefix")
            if ":" in name or "/" in name:
                raise where.error(
                    "invalid term definition", "Prefix contains a colon or slash"
                )
            if not isinstance(term.prefix, bool):
                raise where.error("invalid @prefix value", "Expected a boolean")
            if term.prefix and term.iri in KEYWORDS:
                raise where.error(
                    "invalid term definition", "A keyword cannot be a prefix"
                )

    def explicit_iri(self, term, name, target, simple, where):
        if target is None:
            return term
        if not isinstance(target, str):
            raise where.error("invalid IRI mapping", "Expected a string or null")
        if target not in KEYWORDS and _RESERVED.fullmatch(target):
            return None
        term.iri = self.expand(target)
        if term.iri == "@context":
            raise where.error("invalid keyword alias", "Cannot alias @context")
        if term.iri not in KEYWORDS and not _iri_or_blank(term.iri):
            raise where.error(
                "invalid IRI mapping",
                "Expected an absolute IRI, blank node or keyword",
            )
        if not self.legacy and (":" in name[1:-1] or "/" in name):
            # Expand the name using its prefix or vocabulary, without re-entering its definition.
            self.defined[name] = True
            if self.expand(name) != term.iri:
                raise where.error(
                    "invalid IRI mapping", f"Mapping conflicts with {name!r}"
                )
        if self.legacy:
            term.prefix = term.iri not in KEYWORDS
        elif simple and ":" not in name and "/" not in name:
            term.prefix = term.iri.startswith("_:") or term.iri[-1] in ":/?#[]@"
        return term

    def implicit_iri(self, name, origin):
        if ":" in name[1:]:
            prefix, suffix = name.split(":", 1)
            self.define(prefix)
            mapping = self.active.terms.get(prefix)
            return mapping.iri + suffix if mapping and mapping.iri else name
        iri = expand_iri(self.active, name, vocab=True, relative=False)
        if name == "@type" or (
            is_absolute(iri) if "/" in name else self.active.vocab is not None
        ):
            return iri
        raise origin.error(
            "invalid IRI mapping", f"No vocabulary for {name!r}", key=True
        )

    def reverse(self, term, value, origin):
        where = origin.child("@reverse")
        if "@id" in value or "@nest" in value:
            raise where.error(
                "invalid reverse property", "Cannot combine @reverse with @id or @nest"
            )
        target = value["@reverse"]
        if not isinstance(target, str):
            raise where.error("invalid IRI mapping", "Expected a string")
        if _RESERVED.fullmatch(target):
            return None
        term.iri = self.expand(target)
        if not _iri_or_blank(term.iri):
            raise where.error(
                "invalid IRI mapping", "Expected an IRI or blank node identifier"
            )
        container = value.get("@container")
        if container not in (None, "@set", "@index"):
            raise origin.child("@container").error(
                "invalid reverse property", "Expected @set, @index or null"
            )
        if container:
            term.container = frozenset([container])
        term.reverse = True
        return term


def _language(value, origin, code):
    if value is None:
        return None
    if not isinstance(value, str):
        raise origin.error(code, "Expected a language tag or null")
    return value.lower()


def _direction(value, origin):
    if value not in (None, "ltr", "rtl"):
        raise origin.error("invalid base direction", "Expected ltr, rtl or null")
    return value


def _version(local, origin, legacy):
    if "@version" in local:
        if local["@version"] != 1.1:
            raise origin.child("@version").error(
                "invalid @version value", "Expected 1.1"
            )
        if legacy:
            raise origin.child("@version").error(
                "processing mode conflict", "JSON-LD 1.0 requested"
            )


def _defaults(result, local, origin, legacy, remote):
    if legacy:
        for key in ("@import", "@direction", "@propagate", "@protected"):
            if key in local:
                raise origin.child(key).error(
                    "invalid context entry", f"{key} requires JSON-LD 1.1"
                )
    if "@base" in local and not remote:
        base = local["@base"]
        # Preserve scheme-bearing bases for expansion. RDF conversion drops
        # references resolving to malformed IRIs (W3C toRdf list case li12).
        if base is None or (isinstance(base, str) and ABSOLUTE_IRI.match(base)):
            result.base = base
        elif (
            isinstance(base, str)
            and result.base is not None
            and IRIREF_FORBIDDEN.isdisjoint(base)
        ):
            result.base = resolve_iri(result.base, base)
        else:
            raise origin.child("@base").error(
                "invalid base IRI", "Expected a resolvable IRI or null"
            )
    if "@vocab" in local:
        vocab = local["@vocab"]
        if isinstance(vocab, str) and not legacy:
            vocab = expand_iri(result, vocab, vocab=True, relative=True)
        if local["@vocab"] is not None and not _iri_or_blank(vocab):
            raise origin.child("@vocab").error(
                "invalid vocab mapping", "Expected a vocabulary IRI or null"
            )
        result.vocab = vocab
    if "@language" in local:
        result.language = _language(
            local["@language"], origin.child("@language"), "invalid default language"
        )
    if "@direction" in local:
        result.direction = _direction(local["@direction"], origin.child("@direction"))
    for key in ("@propagate", "@protected"):
        if key in local and not isinstance(local[key], bool):
            raise origin.child(key).error(f"invalid {key} value", "Expected a boolean")


def _context_url(value, where):
    url = resolve_iri(where.base_url, value) if where.base_url else value
    if not is_absolute(url):
        raise where.error(
            "loading document failed", f"Cannot resolve context URL {value!r}"
        )
    return url


def _remote_context(url, state, where):
    try:
        document = load(url, state, where.location)
    except RemoteContextsDisabledError:
        raise
    except JSONLDError as exc:
        raise JSONLDError(
            "loading remote context failed",
            exc.message,
            exc.location,
            exc.referring_location,
        ) from exc
    origin = _Origin(document, (), document.document_url, where)
    if not isinstance(document.value, dict) or "@context" not in document.value:
        raise origin.error(
            "invalid remote context", "Expected a document with @context"
        )
    return document.value["@context"], origin.child("@context")


def _import_context(local, state, origin, legacy):
    where = origin.child("@import")
    if legacy:
        raise where.error("invalid context entry", "@import requires JSON-LD 1.1")
    if not isinstance(local["@import"], str):
        raise where.error("invalid @import value", "Expected a URL")
    url = _context_url(local["@import"], where)
    imported, source = _remote_context(url, state, where)
    if not isinstance(imported, dict):
        raise source.error("invalid remote context", "Expected a single context map")
    if "@import" in imported:
        raise source.child("@import").error(
            "invalid context entry", "Cannot nest @import"
        )
    # Imported definitions are merged into the importing context before resolution.
    source = replace(source, base_url=origin.base_url)
    return imported | local, _MergedOrigin(local, origin, source)


def _validate_scope(active, scope, state, references):
    try:
        _process(
            active,
            scope.value,
            state,
            scope.origin,
            override_protected=True,
            references=references,
            validating=True,
        )
    except RemoteContextsDisabledError:
        raise
    except JSONLDError as exc:
        raise JSONLDError(
            "invalid scoped context",
            f"{exc.code}: {exc.message}",
            exc.location,
            exc.referring_location,
        ) from exc


def apply_scoped(
    active: Context,
    term: Term,
    state: ParseState,
    *,
    propagate=True,
    override_protected=False,
) -> Context:
    """Apply the scope using the base URL and source retained at definition time."""
    if term.scoped is None:
        return active
    return _process(
        active,
        term.scoped.value,
        state,
        term.scoped.origin,
        propagate=propagate,
        override_protected=override_protected,
    )


def _process(
    active,
    local,
    state,
    origin,
    *,
    propagate=True,
    override_protected=False,
    references=(),
    validating=False,
):
    legacy = state.options.get("processingMode") == "json-ld-1.0"
    remote = bool(references)
    result = replace(active, terms=active.terms.copy())
    result.original_base = active.original_base
    if isinstance(local, dict):
        propagate = local.get("@propagate", propagate)
    if not propagate and result.previous is None:
        result.previous = active
    items = enumerate(local) if isinstance(local, list) else [(None, local)]
    for index, item in items:
        where = origin if index is None else origin.child(index)
        if item is None:
            if not override_protected and any(
                t.protected for t in result.terms.values()
            ):
                raise where.error(
                    "invalid context nullification", "Cannot reset protected terms"
                )
            result = Context(
                active.original_base, previous=None if propagate else result
            )
        elif isinstance(item, str):
            url = _context_url(item, where)
            if validating and url in references:
                continue
            if legacy and url in references:
                raise where.error(
                    "recursive context inclusion", f"Recursive context {url}"
                )
            if len(references) >= _REMOTE_LIMIT:
                raise where.error(
                    "context overflow", f"Exceeded {_REMOTE_LIMIT} remote contexts"
                )
            nested = references + (url,)
            if state.schema is None or not state.schema.apply_vocabulary(
                url, result, legacy
            ):
                context, source = _remote_context(url, state, where)
                result = _process(
                    result,
                    context,
                    state,
                    source,
                    references=nested,
                    validating=validating,
                )
            if not legacy:
                references = nested
        elif isinstance(item, dict):
            _version(item, where, legacy)
            if "@import" in item:
                item, where = _import_context(item, state, where, legacy)
            _defaults(result, item, where, legacy, remote)
            definitions = _Definitions(result, item, where, legacy, override_protected)
            for key in item:
                try:
                    definitions.define(key)
                except RecursionError as exc:
                    raise where.child(key).error(
                        "context overflow", "Term dependency depth exceeded"
                    ) from exc
            for name in definitions.defined:
                term = result.terms.get(name)
                if term and term.scoped:
                    try:
                        _validate_scope(result, term.scoped, state, references)
                    except RecursionError as exc:
                        raise term.scoped.origin.error(
                            "context overflow", "Scoped context depth exceeded"
                        ) from exc
        else:
            raise where.error(
                "invalid local context", "Expected a context map, URL or null"
            )
    return result


def process_context(
    active: Context,
    local: object,
    state: ParseState,
    path: tuple,
    *,
    document=None,
    base_url=None,
    propagate=True,
    override_protected=False,
) -> Context:
    """Build a new active context without mutating the caller's terms or input."""
    document = document or Document(local)
    if base_url is None:
        base_url = getattr(document, "document_url", active.original_base)
    origin = _Origin(document, path, base_url)
    return _process(
        active,
        local,
        state,
        origin,
        propagate=propagate,
        override_protected=override_protected,
    )
