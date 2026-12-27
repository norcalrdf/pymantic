"""Generate a graph map from expanded JSON-LD (API §7.2)."""

from itertools import count

from .loading import ParseState
from .source import JSONLDError, Location


def origin(state, item, keyword):
    """Prefer an explicit keyword's source over the containing object's."""
    member = (id(item), keyword)
    source = state.origins.get(member) or state.origins.get(id(item))
    if source is None:
        return Location(None, None)
    document, path = source
    key = member in state.key_origins or id(item) in state.key_origins
    return document.locate(path, key=key)


def _key(value):
    """Compare unordered maps and ordered arrays without merging numeric types."""
    if isinstance(value, dict):
        return frozenset((k, _key(v)) for k, v in value.items())
    if isinstance(value, list):
        return tuple(_key(v) for v in value)
    if isinstance(value, (bool, int, float)):
        # Equal integers and floats have different @json validation rules.
        return (type(value), value)
    return value


def node_map(expanded: list[dict], state: ParseState) -> dict:
    """Merge descriptions per graph, sharing a blank node issuer across graphs."""
    graphs = {"@default": {}}
    labels = {}
    serial = count()
    seen = set()

    def identifier(name):
        if name is None:
            return f"_:b{next(serial)}"
        if not name.startswith("_:"):
            return name
        if name not in labels:
            labels[name] = f"_:b{next(serial)}"
        return labels[name]

    def merge(node, prop, value):
        objects = node.setdefault(prop, [])
        if "@list" not in value:
            try:
                key = id(objects), _key(value)
                if key in seen:
                    return
                seen.add(key)
            except RecursionError as exc:
                raise JSONLDError(
                    "invalid JSON literal",
                    "JSON literal exceeds the nesting limit",
                    origin(state, value, "@value"),
                ) from exc
        objects.append(value)

    def visit(item, graph):
        if "@value" in item:
            # Keep the exact expanded occurrence for later conversion diagnostics.
            return item
        if "@list" in item:
            return {"@list": [visit(child, graph) for child in item["@list"]]}
        if "@id" in item and item["@id"] is None:
            # Expansion of an ignored keyword reference yields a null identifier.
            return {"@id": None}

        name = identifier(item.get("@id"))
        node = graph.setdefault(name, {"@id": name})
        for type_ in item.get("@type", []):
            if type_ is not None:
                types = node.setdefault("@type", [])
                mapped = identifier(type_)
                if mapped not in types:
                    types.append(mapped)
        if "@index" in item:
            if node.setdefault("@index", item["@index"]) != item["@index"]:
                raise JSONLDError(
                    "conflicting indexes",
                    "The same node has different indexes in one graph",
                    origin(state, item, "@index"),
                )
        for prop, values in item.get("@reverse", {}).items():
            for value in values:
                target = visit(value, graph)["@id"]
                if target is not None:
                    merge(graph[target], identifier(prop), {"@id": name})
        for child in item.get("@graph", []):
            visit(child, graphs.setdefault(name, {}))
        for child in item.get("@included", []):
            visit(child, graph)
        for prop, values in sorted(item.items()):
            if not prop.startswith("@"):
                predicate = identifier(prop)
                node.setdefault(predicate, [])
                for value in values:
                    merge(node, predicate, visit(value, graph))
        return {"@id": name}

    for item in expanded:
        visit(item, graphs["@default"])
    return graphs
