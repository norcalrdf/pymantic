"""Time Resource reads on a generated catalogue after the index is built."""

import argparse
import hashlib

import pymantic
from pymantic.primitives import RDF, BlankNode, Graph, Literal, Prefix, Triple
from pymantic.rdf import List, Resource, register_class
from timing import report, timed_runs

M = Prefix("https://museum.example/")


@register_class("m:Painting")
class Painting(Resource):
    prefixes = {"m": M}
    scalars = ("m:title", "m:year", "m:missing")


@register_class("m:Gallery")
class Gallery(Resource):
    prefixes = {"m": M}


def workloads(size, freeze=False):
    graph = Graph()
    hall = Gallery.new(graph, M("hall"))
    works = [Painting.new(graph, M(f"work/{i}")) for i in range(size)]
    head = RDF("nil")
    for i, work in enumerate(works):
        graph.add(Triple(hall.subject, M("contains"), work.subject))
        graph.add(
            Triple(work.subject, M("title"), Literal(str(i), "en" if i % 2 else None))
        )
        graph.add(Triple(work.subject, M("year"), Literal(1900 + i % 100)))
        cell = BlankNode()
        graph.add(Triple(cell, RDF("first"), work.subject))
        graph.add(Triple(cell, RDF("rest"), head))
        head = cell
    route = List(graph, head)
    # Trigger the pending merge outside the timed reads.
    assert len(list(graph.match(hall.subject, M("contains")))) == size
    if freeze:
        graph.freeze()
        print("frozen graph")

    def scalars():
        return [(w["m:title"].value, w["m:year"].value, w["m:missing"]) for w in works]

    def typed_links():
        return [w.subject for w in hall["m:contains", Painting]]

    def reverse():
        return [next(w.object_of("m:contains")).subject for w in works]

    def properties():
        return [tuple(w) for w in works]

    def by_type():
        return sorted(w.subject for w in Painting.in_graph(graph))

    return {
        "scalars": scalars,
        "typed-links": typed_links,
        "reverse": reverse,
        "route": lambda: [stop.subject for stop in route],
        "properties": properties,
        "by-type": by_type,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--freeze", action="store_true", help="freeze before timing reads"
    )
    parser.add_argument("--size", type=int, default=3000, help="number of paintings")
    parser.add_argument("--repeat", type=int, default=3, help="samples per read")
    args = parser.parse_args()
    if min(args.size, args.repeat) < 1:
        parser.error("size and repeat must be positive")
    print(f"pymantic from {pymantic.__file__}")
    for name, read in workloads(args.size, args.freeze).items():
        times, result = timed_runs(read, args.repeat, True)
        if len(result) != args.size:
            raise ValueError(f"{name}: expected {args.size} results, got {len(result)}")
        digest = hashlib.sha256(repr(result).encode()).hexdigest()
        report(name, "resource", True, times, digest)


if __name__ == "__main__":
    main()
