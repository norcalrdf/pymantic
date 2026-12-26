"""Convert a JSON-LD node map to a native RDF dataset (API §8)."""

from ipaddress import IPv6Address
import re

from pymantic.primitives import (
    RDF_DIRLANGSTRING,
    RDF_LANGSTRING,
    Dataset,
    RDFEnvironment,
)
from pymantic.util import split_iri_reference

from .context import is_absolute
from .loading import ParseState
from .nodes import origin
from .source import JSONLDError

_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
_XSD = "http://www.w3.org/2001/XMLSchema#"

# RFC 3987 §2.2. Only the query permits private-use characters.
_UCS = r"\u00a0-\ud7ff\uf900-\ufdcf\ufdf0-\uffef\U000e1000-\U000efffd" + "".join(
    f"{chr(i << 16)}-{chr((i << 16) + 0xfffd)}" for i in range(1, 14)
)
_PRIVATE = r"\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd"
_ASCII = r"a-zA-Z0-9._~!$&'()*+,;=\-"
_COMMON = _ASCII + _UCS + "%"
_PATH = re.compile(f"[{_COMMON}:@/]*")
_QUERY = re.compile(f"[{_COMMON}:@/?{_PRIVATE}]*")
_FRAGMENT = re.compile(f"[{_COMMON}:@/?]*")
_AUTHORITY = re.compile(
    rf"(?:[{_COMMON}:]*@)?(?:[{_COMMON}]*|\[([a-fA-F0-9:.]+)\]"
    rf"|\[[vV][a-fA-F0-9]+[.][{_ASCII}:]+\])(?::[0-9]*)?"
)


def _well_formed(iri):
    if not is_absolute(iri) or re.search(r"%(?![0-9a-fA-F]{2})", iri):
        return False
    _, authority, path, query, fragment = split_iri_reference(iri)
    if authority is not None:
        match = _AUTHORITY.fullmatch(authority)
        if not match:
            return False
        if match[1]:
            try:
                IPv6Address(match[1])
            except ValueError:
                return False
    return bool(
        _PATH.fullmatch(path)
        and _QUERY.fullmatch(query or "")
        and _FRAGMENT.fullmatch(fragment or "")
    )


# RFC 5646 §2.1, including the irregular grandfathered tags.
_LANGUAGE = re.compile(
    r"(?:[a-z]{2,3}(?:-[a-z]{3}){0,3}|[a-z]{4,8})"
    r"(?:-[a-z]{4})?(?:-[a-z]{2}|-[0-9]{3})?"
    r"(?:-[a-z0-9]{5,8}|-[0-9][a-z0-9]{3})*"
    r"(?:-[a-wy-z0-9](?:-[a-z0-9]{2,8})+)*(?:-x(?:-[a-z0-9]{1,8})+)?"
    r"|x(?:-[a-z0-9]{1,8})+|en-gb-oed|sgn-(?:be-fr|be-nl|ch-de)"
    r"|i-(?:ami|bnn|default|enochian|hak|klingon|lux|mingo|navajo|pwn|tao|tay|tsu)",
    re.IGNORECASE | re.ASCII,
)


def _lexical(item, state):
    value = item["@value"]
    datatype = item.get("@type")
    if datatype == "@json":
        try:
            import rfc8785
        except ModuleNotFoundError as exc:
            if exc.name != "rfc8785":
                raise
            raise ImportError(
                "JSON-LD @json values require rfc8785. "
                "Install it with: pip install 'pymantic[jsonld]'"
            ) from exc
        try:
            return rfc8785.dumps(value).decode(), _RDF + "JSON"
        except (ValueError, RecursionError) as exc:
            raise JSONLDError(
                "invalid JSON literal", str(exc), origin(state, item, "@value")
            ) from exc
    if isinstance(value, bool):
        return "true" if value else "false", datatype or _XSD + "boolean"
    if isinstance(value, (int, float)):
        if value % 1 or abs(value) >= 10**21 or datatype == _XSD + "double":
            # API §8.6 rounds the mantissa to 15 decimal places.
            try:
                mantissa, exponent = format(value or 0, ".15e").split("e")
            except OverflowError as exc:
                raise JSONLDError(
                    "invalid typed value",
                    "Number outside double range",
                    origin(state, item, "@value"),
                ) from exc
            mantissa = mantissa.rstrip("0")
            if mantissa.endswith("."):
                mantissa += "0"
            return f"{mantissa}E{int(exponent)}", datatype or _XSD + "double"
        return str(int(value)), datatype or _XSD + "integer"
    return value, datatype


def to_rdf(nodes: dict, env: RDFEnvironment, state: ParseState) -> Dataset:
    """Create one dataset with shared labels across all term positions."""
    dataset = env.createDataset()
    blanks = {}
    mode = state.options.get("rdfDirection")
    generalized = state.options.get("produceGeneralizedRdf", False)

    def resource(name):
        if name is not None and name.startswith("_:"):
            if name not in blanks:
                blanks[name] = env.createBlankNode()
            return blanks[name]
        return env.createNamedNode(name) if _well_formed(name) else None

    def emit(subject, predicate, obj, graph):
        if obj is not None:
            dataset.add(env.createQuad(subject, predicate, obj, graph))

    def rdf(local):
        return env.createNamedNode(_RDF + local)

    def object_term(item, graph):
        if "@id" in item:
            return resource(item["@id"])
        if "@list" in item:
            cells = [env.createBlankNode() for _ in item["@list"]]
            cells.append(rdf("nil"))
            for i, child in enumerate(item["@list"]):
                emit(cells[i], rdf("first"), object_term(child, graph), graph)
                emit(cells[i], rdf("rest"), cells[i + 1], graph)
            return cells[0]

        language = item.get("@language")
        if language is not None and not _LANGUAGE.fullmatch(language):
            return None
        value, datatype = _lexical(item, state)
        if datatype is not None and (
            not _well_formed(datatype)
            or datatype in (RDF_LANGSTRING, RDF_DIRLANGSTRING)
        ):
            return None
        direction = item.get("@direction")
        if direction and mode:
            lang = (language or "").lower()
            if mode == "i18n-datatype":
                iri = f"https://www.w3.org/ns/i18n#{lang}_{direction}"
                return env.createLiteral(value, datatype=env.createNamedNode(iri))
            if mode == "compound-literal":
                node = env.createBlankNode()
                emit(node, rdf("value"), env.createLiteral(value), graph)
                if lang:
                    emit(node, rdf("language"), env.createLiteral(lang), graph)
                emit(node, rdf("direction"), env.createLiteral(direction), graph)
                return node
            if mode == "rdf12":
                if not lang:
                    raise JSONLDError(
                        "invalid language-tagged value",
                        "An RDF 1.2 directional literal needs a language",
                        origin(state, item, "@direction"),
                    )
                return env.createLiteral(value, language=lang, direction=direction)
        return env.createLiteral(
            value,
            language=language,
            datatype=env.createNamedNode(datatype) if datatype else None,
        )

    for name, graph in sorted(nodes.items()):
        graph_name = None if name == "@default" else resource(name)
        if name != "@default" and graph_name is None:
            continue
        for iri, node in sorted(graph.items()):
            subject = resource(iri)
            if subject is None:
                continue
            for prop, values in sorted(node.items()):
                if prop == "@type":
                    for type_ in values:
                        emit(subject, rdf("type"), resource(type_), graph_name)
                    continue
                if prop.startswith("@") or (prop.startswith("_:") and not generalized):
                    continue
                predicate = resource(prop)
                if predicate is None:
                    continue
                for item in values:
                    emit(subject, predicate, object_term(item, graph_name), graph_name)
    return dataset
