"""Retrieve JSON-LD documents and preserve the source of embedded scripts."""

from __future__ import annotations
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from email.message import Message
from functools import cached_property
import math
import re
import requests
from urllib.parse import unquote, urldefrag
from xml.parsers import expat

from pymantic.util import resolve_iri

from .source import Document, JSONLDError, Location, decode, location_at

LD_JSON = "application/ld+json"
CONTEXT = "http://www.w3.org/ns/json-ld#context"
HTML_TYPES = {"text/html", "application/xhtml+xml"}


class RemoteContextsDisabledError(JSONLDError):
    """Identify an external reference refused by the default loader."""

    def __init__(self, url, origin=None):
        self.url = url
        super().__init__(
            "loading document failed",
            "Loading remote JSON-LD contexts is disabled. Pass a document_loader "
            "to allow access.",
            Location(url, None),
            origin,
        )


class ParseState:
    """Keep options, loaded documents and context references local to one parse."""

    def __init__(self, options=None, document_loader=None):
        self.options = dict(options or {})
        self.document_loader = self.options.get("documentLoader", document_loader)
        self.cache = {}
        self.references = []
        # Keep discarded objects alive so their ids cannot be reused in origins.
        self.expanded_objects = []
        self.origins = {}
        self.key_origins = set()
        self.schema = None


def decoded_document(value, name=None):
    """Validate a decoded JSON tree and retain pointer-only source locations."""
    doc = Document(value, name)
    ancestors = set()
    checked = set()

    def visit(item, path):
        if isinstance(item, (list, dict)):
            identity = id(item)
            if identity in ancestors:
                reason = "Cycle in decoded JSON"
            elif identity in checked:
                return
            else:
                ancestors.add(identity)
                children = item.items() if isinstance(item, dict) else enumerate(item)
                for key, child in children:
                    if isinstance(item, dict) and not isinstance(key, str):
                        raise JSONLDError(
                            "loading document failed",
                            "JSON member name must be a string",
                            doc.locate(path),
                        )
                    visit(child, path + (key,))
                ancestors.remove(identity)
                checked.add(identity)
                return
        elif isinstance(item, float) and not math.isfinite(item):
            reason = "Nonfinite JSON number"
        elif item is None or isinstance(item, (str, int, float)):
            return
        else:
            reason = f"Unsupported JSON value of type {type(item).__name__}"
        raise JSONLDError("loading document failed", reason, doc.locate(path))

    try:
        visit(value, ())
    except RecursionError as exc:
        raise JSONLDError(
            "loading document failed",
            "Decoded JSON exceeds nesting limit",
            doc.locate(()),
        ) from exc
    return doc


def _media(value):
    header = Message()
    header["Content-Type"] = value
    return header.get_content_type(), header.get_param("profile")


def _json_type(media):
    return media == "application/json" or media.endswith("+json")


# Link targets and quoted parameter values can both contain commas and semicolons.
_LINK = re.compile(r'<([^>]*)>((?:[^",]|"(?:[^"\\]|\\.)*")*)')
_PARAMETER = re.compile(r';\s*([^\s=;]+)\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^\s;]+))')


def _links(header):
    for link in _LINK.finditer(header):
        params = {}
        for parameter in _PARAMETER.finditer(link[2]):
            value = parameter[3]
            if value is None:
                value = re.sub(r"\\(.)", r"\1", parameter[2])
            params.setdefault(parameter[1].lower(), value)
        yield link[1], params


def _accept(options):
    profiles = options.get("requestProfile") or []
    if isinstance(profiles, str):
        profiles = [profiles]
    media = LD_JSON
    if profiles:
        media += ';profile="' + " ".join(profiles) + '"'
    media += ", application/json;q=0.9"
    if CONTEXT not in profiles:
        media += ", text/html;q=0.8, application/xhtml+xml;q=0.8"
    return media


def requests_loader(url, options):
    """Fetch an explicitly authorized document, following redirects and alternates."""
    headers = {"Accept": _accept(options), **options.get("headers", {})}
    visited = set()
    while (
        url not in visited and len(visited) < requests.sessions.DEFAULT_REDIRECT_LIMIT
    ):
        visited.add(url)
        try:
            with requests.get(url, headers=headers, timeout=30) as response:
                url = response.url
                response.raise_for_status()
                media, profile = _media(response.headers.get("Content-Type", ""))
                links = list(_links(response.headers.get("Link", "")))
                if not _json_type(media):
                    alternate = next(
                        (
                            target
                            for target, params in links
                            if "alternate" in params.get("rel", "").lower().split()
                            and _media(params.get("type", ""))[0] == LD_JSON
                        ),
                        None,
                    )
                    if alternate is not None:
                        url = resolve_iri(url, alternate)
                        continue
                    if media not in HTML_TYPES:
                        raise JSONLDError(
                            "loading document failed",
                            f"Unsupported media type {media!r}",
                            Location(url, None),
                        )
                contexts = [
                    resolve_iri(url, target)
                    for target, params in links
                    if media != LD_JSON
                    and _json_type(media)
                    and CONTEXT in params.get("rel", "").split()
                ]
                if len(contexts) > 1:
                    raise JSONLDError(
                        "multiple context link headers",
                        "The response specifies more than one context Link",
                        Location(url, None),
                    )
                return {
                    "document": response.content,
                    "documentUrl": url,
                    "contentType": media,
                    "profile": profile,
                    "contextUrl": contexts[0] if contexts else None,
                }
        except requests.RequestException as exc:
            failing_url = exc.request.url if exc.request is not None else url
            raise JSONLDError(
                "loading document failed", str(exc), Location(failing_url, None)
            ) from exc
    raise JSONLDError(
        "loading document failed", "Too many alternate documents", Location(url, None)
    )


def _lexbor_elements(tree):
    # A comma-separated selector can return a script twice if it has an id.
    for node in tree.css(":is(base,script[type],[id])"):
        attrs = node.attributes
        script = node.tag == "script" and _media(attrs.get("type") or "")[0] == LD_JSON
        yield node.tag, attrs, node.text() if script else ""


@dataclass
class _HTMLSource:
    data: bytes

    @cached_property
    def normalized(self):
        return self.data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")

    @cached_property
    def crlf(self):
        # Each CRLF occupies one byte in Lexbor's normalized UTF-8 text.
        return [
            match.start() - i for i, match in enumerate(re.finditer(b"\r\n", self.data))
        ]


_SCRIPT_END = re.compile(rb"</script(?=[\t\n\f />])", re.I)


@dataclass
class _Script:
    data: bytes
    profile: str | None
    number: int
    page: _HTMLSource | None

    @cached_property
    def start(self):
        # Lexbor exposes normalized text without source spans. Only map a
        # complete, unique body back to the page. A comment or an inert
        # template can contain the same bytes as the active script.
        if self.page is None:
            return None
        page = self.page.normalized
        # Lexbor replaces NULs with U+FFFD. A literal U+FFFD elsewhere in
        # the page could otherwise look like the sole matching script.
        if b"\x00" in page and b"\xef\xbf\xbd" in self.data:
            return None
        marker = b">" + self.data
        start = None
        pos = -1
        while (pos := page.find(marker, pos + 1)) >= 0:
            end = pos + len(marker)
            if (end == len(page) and self.data) or _SCRIPT_END.match(page, end):
                if start is not None:
                    return None
                start = pos + 1
        return start

    def page_offset(self, offset):
        if self.start is None:
            return None
        position = self.start + offset
        return position + bisect_left(self.page.crlf, position)


class _Page:
    def __init__(self, tree, adapter, data=None):
        source = _HTMLSource(data) if data is not None else None
        self.base = None
        self.scripts = []
        self.ids = {}
        for tag, attrs, text in adapter(tree):
            if tag == "base" and self.base is None and "href" in attrs:
                self.base = attrs["href"] or ""
            script = None
            if tag == "script":
                media, profile = _media(attrs.get("type") or "")
                if media == LD_JSON:
                    script = _Script(
                        text.encode("utf-8"), profile, len(self.scripts) + 1, source
                    )
                    self.scripts.append(script)
            if "id" in attrs:
                self.ids.setdefault(attrs["id"], script)


class _XMLScript:
    def __init__(self, profile):
        self.profile = profile
        self.data = bytearray()
        self.starts = []
        self.offsets = []

    def append(self, text, offset):
        self.starts.append(len(self.data))
        self.offsets.append(offset)
        self.data.extend(text.encode("utf-8"))

    def page_offset(self, offset):
        # Expat starts a new text chunk at entities, CDATA and normalized CRLF.
        index = bisect_right(self.starts, offset) - 1
        return self.offsets[index] + offset - self.starts[index]


class _XMLPage:
    def __init__(self, data, name):
        self.scripts = []
        self.ids = {}
        self.base = None
        active = []
        parser = expat.ParserCreate("utf-8", namespace_separator=" ")

        def start(tag, attrs):
            tag = tag.removeprefix("http://www.w3.org/1999/xhtml ")
            if tag == "base" and self.base is None:
                self.base = attrs.get("href")
            script = None
            if tag == "script":
                media, profile = _media(attrs.get("type", ""))
                if media == LD_JSON:
                    script = _XMLScript(profile)
                    self.scripts.append(script)
            if "id" in attrs:
                self.ids.setdefault(attrs["id"], script)
            active.append(script)

        def characters(value):
            for script in active:
                if script is not None:
                    script.append(value, parser.CurrentByteIndex)

        def end(tag):
            script = active.pop()
            if script is not None:
                script.append("", parser.CurrentByteIndex)

        parser.StartElementHandler = start
        parser.CharacterDataHandler = characters
        parser.EndElementHandler = end
        try:
            parser.Parse(data, True)
        except expat.ExpatError as exc:
            raise JSONLDError(
                "loading document failed",
                str(exc),
                location_at(data, name, None, parser.ErrorByteIndex),
            ) from exc


def _script_location(script, page, loc):
    offset = script.page_offset(loc.offset)
    if offset is None:
        name = f"{loc.name or '<input>'} [JSON-LD script {script.number}]"
        return Location(name, loc.pointer, loc.line, loc.column, loc.offset)
    return location_at(page, loc.name, loc.pointer, offset)


class _Embedded(Document):
    def __init__(self, doc, page, script):
        super().__init__(doc.value, doc.name)
        self.doc = doc
        self.page = page
        self.script = script

    def locate(self, path, *, key=False):
        loc = self.doc.locate(path, key=key)
        return _script_location(self.script, self.page, loc)


class _Merged(Document):
    def __init__(self, docs, name):
        values = []
        self.docs = []
        self.ends = []
        for doc in docs:
            if isinstance(doc.value, list):
                values.extend(doc.value)
            else:
                values.append(doc.value)
            self.ends.append(len(values))
            self.docs.append(doc)
        super().__init__(values, name)

    def locate(self, path, *, key=False):
        if not path:
            return Location(self.name, "")
        index = path[0]
        script = bisect_left(self.ends, index + 1)
        doc = self.docs[script]
        start = self.ends[script - 1] if script else 0
        original = (index - start,) if isinstance(doc.value, list) else ()
        return doc.locate(original + path[1:], key=key)


def _html_base(fallback, href):
    """Resolve the HTML base before JSON-LD expands any RDF identifiers."""
    if href is None:
        return fallback
    from pywhatwgurl import URL

    candidate = URL.parse(href, fallback or None)
    if candidate is None and fallback and not URL.can_parse(fallback):
        # A source label such as "page.html" still permits an absolute base.
        candidate = URL.parse(href)
    if candidate is None or candidate.protocol in ("javascript:", "data:"):
        return fallback
    return candidate.href


class _MissingHTMLParser(ImportError):
    pass


def load_html_tree(tree, url, options, adapter=None):
    """Read an existing tree without reparsing or assuming original source spans."""
    page = _Page(tree, _lexbor_elements if adapter is None else adapter)
    return _extract(page, None, url, options, "text/html")


def load_html(data, url, options=None, *, content_type="text/html"):
    """Read selected JSON-LD script bodies with coordinates in their original page."""
    options = options or {}
    name = urldefrag(url).url
    if isinstance(data, str):
        try:
            data = data.encode("utf-8")
        except UnicodeEncodeError as exc:
            prefix = data[: exc.start].encode("utf-8")
            raise JSONLDError(
                "loading document failed",
                exc.reason,
                location_at(prefix, name, None, len(prefix)),
            ) from exc
    try:
        if content_type == "application/xhtml+xml":
            page = _XMLPage(data, name)
        else:
            data.decode("utf-8")
            try:
                from selectolax.lexbor import LexborHTMLParser
            except ModuleNotFoundError as exc:
                raise _MissingHTMLParser(
                    "HTML extraction requires Selectolax. Install it with: pip install 'pymantic[html]'"
                ) from exc
            page = _Page(LexborHTMLParser(data), _lexbor_elements, data)
    except UnicodeDecodeError as exc:
        raise JSONLDError(
            "loading document failed",
            str(exc),
            location_at(data, name, None, exc.start),
        ) from exc
    return _extract(page, data, url, options, content_type)


def _extract(page, data, url, options, content_type):
    name, fragment = urldefrag(url)
    profile = options.get("profile")
    selected = None
    if fragment:
        selected = page.ids.get(unquote(fragment))
    elif profile:
        selected = next(
            (s for s in page.scripts if profile in (s.profile or "").split()), None
        )
    merge = not fragment and not selected and options.get("extractAllScripts", False)
    if not fragment and not selected and not merge and page.scripts:
        selected = page.scripts[0]
    if not selected and not merge:
        raise JSONLDError(
            "loading document failed", "No matching JSON-LD script", Location(url, None)
        )
    docs = []
    for script in page.scripts if merge else [selected]:
        try:
            body = decode(bytes(script.data), name)
        except JSONLDError as exc:
            where = exc.location
            raise JSONLDError(
                "invalid script element",
                exc.message,
                _script_location(script, data, where),
            ) from exc
        docs.append(_Embedded(body, data, script))
    result = _Merged(docs, name) if merge else docs[0]
    base = options.get("base", name)
    result.document_url = _html_base(base, page.base)
    if name and base != name:
        from pywhatwgurl import URL

        # A filename supplied for diagnostics cannot resolve a context URL.
        if URL.can_parse(name):
            result.original_base = _html_base(name, page.base)
    result.content_type = content_type
    result.context_url = result.profile = None
    return result


def referring_location(origin):
    """Only resolve a context reference when reporting a diagnostic."""
    return origin() if callable(origin) else origin


def load(
    url: str, state: ParseState, origin: Location | Callable[[], Location] | None = None
) -> Document:
    """Load a document, accepting a location or a deferred lookup for its reference."""
    if origin is not None and state.schema is not None:
        return state.schema.context(url, origin)
    if state.document_loader is None:
        raise RemoteContextsDisabledError(url, referring_location(origin))
    options = state.options.copy()
    if origin is not None:
        options.update(profile=CONTEXT, requestProfile=CONTEXT, extractAllScripts=False)
        options.pop("base", None)
    key = (url, origin is not None)
    if key in state.cache:
        return state.cache[key]
    name = url
    try:
        remote = state.document_loader(url, options.copy())
        name = remote.get("documentUrl") or url
        media, profile = _media(remote.get("contentType") or LD_JSON)
        body = remote["document"]
        if not _json_type(media) and media not in HTML_TYPES:
            raise JSONLDError(
                "loading document failed",
                f"Unsupported media type {media!r}",
                Location(name, None),
            )
        if media in HTML_TYPES and isinstance(body, (str, bytes)):
            selection = name
            if "#" in url and "#" not in name:
                selection += "#" + urldefrag(url).fragment
            doc = load_html(body, selection, options, content_type=media)
        else:
            doc = (
                decode(body, name)
                if isinstance(body, (str, bytes))
                else decoded_document(body, name)
            )
            doc.document_url = name
        context_url = remote.get("contextUrl")
        doc.context_url = resolve_iri(name, context_url) if context_url else None
        doc.content_type = media
        doc.profile = remote.get("profile", profile)
    except _MissingHTMLParser:
        raise
    except JSONLDError as exc:
        if origin is None or exc.referring_location:
            raise
        raise JSONLDError(
            exc.code, exc.message, exc.location, referring_location(origin)
        ) from exc
    except Exception as exc:
        # User-supplied callbacks may raise their own provider-specific errors.
        raise JSONLDError(
            getattr(exc, "code", None) or "loading document failed",
            str(exc),
            Location(name, None),
            referring_location(origin),
        ) from exc
    state.cache[key] = doc
    return doc
