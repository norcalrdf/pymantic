"""JSON-LD expansion (API §§5.1, 5.3), retaining original source paths."""

from __future__ import annotations

from .context import (
    KEYWORDS,
    UNSET,
    Context,
    Term,
    apply_scoped,
    expand_iri,
    is_absolute,
    process_context,
)
from .loading import HTML_TYPES, ParseState, decoded_document
from .source import Document, JSONLDError


def _array(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _items(value, path):
    """Treat a singleton as an array without inventing an index in its pointer."""
    if isinstance(value, list):
        for i, item in enumerate(value):
            yield item, path + (i,)
    else:
        yield value, path


def _name(active, key):
    return expand_iri(active, key, vocab=True, relative=False)


def expand(doc: Document, state: ParseState) -> list[dict]:
    """Apply the expansion and linked contexts before expanding the document."""
    # The API base overrides relative identifiers. An expandContext URL and
    # a context reset still use the document's original base (API §9.1).
    base = getattr(doc, "document_url", state.options.get("base"))
    active = Context(base=getattr(doc, "original_base", base))
    if getattr(doc, "content_type", None) not in HTML_TYPES:
        base = state.options.get("base", base)
    active.base = base
    initial = state.options.get("expandContext")
    if initial is not None:
        context_doc = decoded_document(initial, "expandContext")
        path = ()
        if isinstance(initial, dict) and "@context" in initial:
            initial = initial["@context"]
            path = ("@context",)
        active = process_context(active, initial, state, path, document=context_doc)
    if getattr(doc, "context_url", None):
        active = process_context(active, doc.context_url, state, (), document=doc)
    expansion = _Expansion(doc, state)
    try:
        result = expansion.element(active, None, doc.value, ())
    except RecursionError as exc:
        raise JSONLDError(
            "loading document failed",
            "JSON-LD expansion exceeds the nesting limit",
            doc.locate(expansion.path_in_progress),
        ) from exc
    if isinstance(result, dict) and result.keys() == {"@graph"}:
        result = result["@graph"]
    return _array(result)


class _Expansion:
    def __init__(self, doc, state):
        self.doc = doc
        self.state = state
        self.legacy = state.options.get("processingMode") == "json-ld-1.0"
        self.ordered = state.options.get("ordered", False)

    def keys(self, value):
        return sorted(value) if self.ordered else value

    def error(self, code, message, path, *, key=False):
        return JSONLDError(code, message, self.doc.locate(path, key=key))

    def object(self, path, data):
        self.state.expanded_objects.append(data)
        self.state.origins[id(data)] = (self.doc, path)
        return data

    def path(self, item):
        return self.state.origins[id(item)][1]

    def value(self, active, prop, value, path, *, key=False):
        term = active.terms.get(prop) or Term()
        if self.state.schema and isinstance(value, str) and term.type is None:
            predicate = _name(active, prop)
            iri = self.state.schema.coerce(predicate, value, self.doc, path, key=key)
            if iri is not None:
                return self.object(path, {"@id": iri})
        if term.type in ("@id", "@vocab") and isinstance(value, str):
            iri = expand_iri(active, value, vocab=term.type == "@vocab", relative=True)
            return self.object(path, {"@id": iri})
        result = self.object(path, {"@value": value})
        if term.type not in (None, "@id", "@vocab", "@none"):
            result["@type"] = term.type
        elif isinstance(value, str):
            language = active.language if term.language is UNSET else term.language
            direction = active.direction if term.direction is UNSET else term.direction
            if language is not None:
                result["@language"] = language
            if direction is not None:
                result["@direction"] = direction
                self.state.origins[id(result), "@direction"] = (self.doc, path)
        return result

    def element(self, active, prop, value, path, *, from_map=False):
        self.path_in_progress = path
        if value is None:
            return None
        term = active.terms.get(prop)
        if isinstance(value, list):
            result = []
            for item, where in _items(value, path):
                expanded = self.element(active, prop, item, where, from_map=from_map)
                if term and "@list" in term.container and isinstance(expanded, list):
                    expanded = self.object(where, {"@list": expanded})
                result.extend(_array(expanded))
            return result
        if not isinstance(value, dict):
            if prop in (None, "@graph"):
                return None
            if term and term.scoped and not from_map:
                active = apply_scoped(active, term, self.state)
            return self.value(active, prop, value, path)

        # Retain a non-propagating context for references, value objects and maps.
        if active.previous and not from_map:
            names = [_name(active, key) for key in value]
            if "@value" not in names and names != ["@id"]:
                active = active.previous
        if term and term.scoped and not from_map:
            active = apply_scoped(active, term, self.state, override_protected=True)
        if "@context" in value:
            active = process_context(
                active,
                value["@context"],
                self.state,
                path + ("@context",),
                document=self.doc,
                base_url=active.original_base,
            )

        # Types expand against the context preceding all type-scoped contexts.
        type_context = active
        input_type = UNSET
        for key in sorted(value):
            if _name(type_context, key) != "@type":
                continue
            types = _array(value[key])
            if input_type is UNSET and types and isinstance(types[-1], str):
                input_type = _name(type_context, types[-1])
            for name in sorted(t for t in types if isinstance(t, str)):
                definition = type_context.terms.get(name)
                if definition and definition.scoped:
                    active = apply_scoped(
                        active, definition, self.state, propagate=False
                    )
        result = self.object(path, {})
        self.members(active, prop, value, path, result, type_context, input_type)
        return self.finish(prop, result, path)

    def members(self, active, prop, value, path, result, type_context, input_type):
        self.path_in_progress = path
        nests = []
        for key in self.keys(value):
            if key == "@context":
                continue
            name = _name(active, key)
            if name is None:
                continue
            child = value[key]
            where = path + (key,)
            if name in KEYWORDS:
                if prop == "@reverse":
                    raise self.error(
                        "invalid reverse property map",
                        "Unexpected keyword",
                        where,
                        key=True,
                    )
                if name in result and (
                    self.legacy or name not in ("@included", "@type")
                ):
                    raise self.error(
                        "colliding keywords", f"Duplicate {name}", where, key=True
                    )
                if name == "@nest":
                    if not self.legacy:
                        nests.append(key)
                else:
                    self.keyword(
                        active,
                        prop,
                        name,
                        child,
                        where,
                        result,
                        type_context,
                        input_type,
                    )
            elif ":" in name:
                term = active.terms.get(key) or Term()
                values = self.property_values(active, key, term, child, where)
                if values is None:
                    continue
                if term.reverse:
                    self.reverse(result, name, values, where)
                else:
                    result.setdefault(name, []).extend(values)

        for key in nests:
            term = active.terms.get(key)
            nested_context = active
            nested_types = type_context
            if term and term.scoped:
                nested_context = apply_scoped(
                    active, term, self.state, override_protected=True
                )
                nested_types = nested_context
            for nested, where in _items(value[key], path + (key,)):
                if not isinstance(nested, dict):
                    raise self.error("invalid @nest value", "Expected an object", where)
                for nested_key in nested:
                    if _name(nested_context, nested_key) == "@value":
                        raise self.error(
                            "invalid @nest value",
                            "Unexpected @value",
                            where + (nested_key,),
                            key=True,
                        )
                self.members(
                    nested_context,
                    prop,
                    nested,
                    where,
                    result,
                    nested_types,
                    input_type,
                )

    def keyword(
        self, active, prop, name, value, path, result, type_context, input_type
    ):
        if name == "@id":
            if not isinstance(value, str):
                raise self.error("invalid @id value", "Expected a string", path)
            result[name] = expand_iri(active, value, vocab=False, relative=True)
        elif name == "@type":
            types = []
            for item, where in _items(value, path):
                if not isinstance(item, str):
                    raise self.error("invalid type value", "Expected a string", where)
                iri = expand_iri(type_context, item, vocab=True, relative=True)
                if iri is not None:
                    types.append(iri)
            if name in result:
                result[name] = _array(result[name]) + types
            elif isinstance(value, list):
                result[name] = types
            elif types:
                result[name] = types[0]
        elif name == "@graph":
            result[name] = _array(self.element(active, name, value, path))
        elif name == "@included" and not self.legacy:
            nodes = _array(self.element(active, name, value, path))
            for node in nodes:
                if "@value" in node or "@list" in node:
                    raise self.error(
                        "invalid @included value",
                        "Expected a node object",
                        self.path(node),
                    )
            result.setdefault(name, []).extend(nodes)
        elif name == "@value":
            if (
                input_type == "@json"
                and self.legacy
                or input_type != "@json"
                and isinstance(value, (list, dict))
            ):
                raise self.error(
                    "invalid value object value",
                    "Expected a scalar value or null",
                    path,
                )
            result[name] = value
        elif name == "@language":
            if not isinstance(value, str):
                raise self.error(
                    "invalid language-tagged string", "Expected a language tag", path
                )
            result[name] = value.lower()
        elif name == "@direction" and not self.legacy:
            if value not in ("ltr", "rtl"):
                raise self.error("invalid base direction", "Expected ltr or rtl", path)
            result[name] = value
        elif name == "@index":
            if not isinstance(value, str):
                raise self.error("invalid @index value", "Expected a string", path)
            result[name] = value
        elif name == "@list" and prop not in (None, "@graph"):
            result[name] = self.list_items(self.element(active, prop, value, path))
        elif name == "@set":
            result[name] = self.element(active, prop, value, path)
        elif name == "@reverse":
            if not isinstance(value, dict):
                raise self.error("invalid @reverse value", "Expected an object", path)
            reverse = self.element(active, name, value, path)
            for key, values in reverse.items():
                if key == "@reverse":
                    for forward, items in values.items():
                        result.setdefault(forward, []).extend(items)
                else:
                    self.reverse(result, key, values, path)
        if name in ("@index", "@direction", "@value", "@type"):
            self.state.origins[id(result), name] = (self.doc, path)

    def reverse(self, result, key, values, path):
        if "@reverse" not in result:
            result["@reverse"] = self.object(path, {})
        for item in values:
            if "@value" in item or "@list" in item:
                raise self.error(
                    "invalid reverse property value",
                    "Expected a node object",
                    self.path(item),
                )
            result["@reverse"].setdefault(key, []).append(item)

    def finish(self, prop, result, path):
        if "@value" in result:
            allowed = {"@value", "@index", "@type", "@language", "@direction"}
            if (
                result.keys() - allowed
                or "@type" in result
                and result.keys() & {"@language", "@direction"}
            ):
                raise self.error(
                    "invalid value object", "Incompatible value object properties", path
                )
            if result.get("@type") != "@json":
                # A type-scoped context can remove the original @type alias.
                if isinstance(result["@value"], (list, dict)):
                    where = self.state.origins[id(result), "@value"][1]
                    raise self.error(
                        "invalid value object value",
                        "Expected a scalar value or null",
                        where,
                    )
                if result["@value"] is None:
                    return None
                if "@language" in result and not isinstance(result["@value"], str):
                    where = self.state.origins[id(result), "@value"][1]
                    raise self.error(
                        "invalid language-tagged value", "Expected a string", where
                    )
                if "@type" in result and not is_absolute(result["@type"]):
                    where = self.state.origins[id(result), "@type"][1]
                    raise self.error(
                        "invalid typed value", "Expected a datatype IRI", where
                    )
        elif "@set" in result or "@list" in result:
            kind = "@set" if "@set" in result else "@list"
            if result.keys() - {kind, "@index"}:
                raise self.error(
                    "invalid set or list object",
                    f"Only @index may accompany {kind}",
                    path,
                )
            if kind == "@set":
                return result[kind]
        elif "@type" in result:
            result["@type"] = _array(result["@type"])
        if result.keys() == {"@language"}:
            return None
        if prop in (None, "@graph") and (
            not result
            or result.keys() == {"@id"}
            or "@value" in result
            or "@list" in result
        ):
            return None
        return result

    def list_items(self, expanded):
        items = _array(expanded)
        if self.legacy:
            for item in items:
                if "@list" in item:
                    raise self.error(
                        "list of lists",
                        "Nested lists require JSON-LD 1.1",
                        self.path(item),
                    )
        return items

    def property_values(self, active, key, term, value, path):
        container = term.container
        if term.type == "@json":
            expanded = self.object(path, {"@type": "@json", "@value": value})
        elif isinstance(value, dict) and "@language" in container:
            expanded = self.language_map(active, term, value, path)
        elif isinstance(value, dict) and container & {"@index", "@id", "@type"}:
            expanded = self.index_map(active, key, term, value, path)
        else:
            expanded = self.element(active, key, value, path)
        if expanded is None:
            return None
        if "@list" in container and not (
            isinstance(expanded, dict) and "@list" in expanded
        ):
            return [self.object(path, {"@list": self.list_items(expanded)})]
        if "@graph" in container and not container & {"@id", "@index"}:
            return [
                self.object(self.path(v), {"@graph": [v]}) for v in _array(expanded)
            ]
        return _array(expanded)

    def language_map(self, active, term, value, path):
        result = []
        direction = active.direction if term.direction is UNSET else term.direction
        for language in self.keys(value):
            for item, where in _items(value[language], path + (language,)):
                if item is None:
                    continue
                if not isinstance(item, str):
                    raise self.error(
                        "invalid language map value", "Expected a string", where
                    )
                entry = self.object(where, {"@value": item})
                if _name(active, language) != "@none":
                    entry["@language"] = language.lower()
                if direction is not None:
                    entry["@direction"] = direction
                    self.state.origins[id(entry), "@direction"] = (self.doc, where)
                result.append(entry)
        return result

    def index_map(self, active, key, term, value, path):
        result = []
        container = term.container
        # Apply the property's scope once to both the map keys and their values.
        # Reapplying it to each value would resolve relative vocabularies twice.
        if term.scoped:
            active = apply_scoped(active, term, self.state, override_protected=True)
        requires_node = "@index" not in container or term.index not in (None, "@index")
        for index in self.keys(value):
            where = path + (index,)
            context = active
            if "@type" in container:
                base = active.previous or active
                definition = base.terms.get(index)
                if definition and definition.scoped:
                    context = apply_scoped(base, definition, self.state)
            name = _name(active, index)
            items = self.element(context, key, value[index], where, from_map=True)
            for item in _array(items):
                if "@graph" in container and not (
                    "@graph" in item and not item.keys() - {"@id", "@index", "@graph"}
                ):
                    item = self.object(self.path(item), {"@graph": [item]})
                if name != "@none":
                    if requires_node and ("@value" in item or "@list" in item):
                        raise self.error(
                            (
                                "invalid value object"
                                if "@value" in item
                                else "invalid set or list object"
                            ),
                            "Expected a node object for the map key",
                            self.path(item),
                        )
                    if "@index" in container:
                        if term.index and term.index != "@index":
                            index_key = _name(active, term.index)
                            if not is_absolute(index_key):
                                raise self.error(
                                    "invalid term definition",
                                    f"Index term {term.index!r} must map to an IRI",
                                    where,
                                    key=True,
                                )
                            entry = self.value(
                                active, term.index, index, where, key=True
                            )
                            self.state.key_origins.add(id(entry))
                            item.setdefault(index_key, []).insert(0, entry)
                        elif "@index" not in item:
                            item["@index"] = index
                            self.state.origins[id(item), "@index"] = (self.doc, where)
                            self.state.key_origins.add((id(item), "@index"))
                    elif "@id" in container and "@id" not in item:
                        item["@id"] = expand_iri(
                            active, index, vocab=False, relative=True
                        )
                    elif "@type" in container:
                        item["@type"] = [name] + _array(item.get("@type"))
                result.append(item)
        return result
