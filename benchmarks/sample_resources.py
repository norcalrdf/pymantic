"""Time public Resource examples on a pinned dataset after parsing and indexing."""

import argparse
from collections import Counter
import hashlib
from graph_index import build_dataset, fhir_quads
import inputs
from timing import report, timed_runs

import pymantic
from pymantic.examples import Coding, NodeShape, Observation, OwlClass
from pymantic.primitives import RDF, NamedNode, Prefix

FHIR = Prefix("http://hl7.org/fhir/")


def coding_rows(dataset):
    return list(Coding.pairs_in_dataset(dataset))


def forward_pairs(graph):
    """Independently walk each coding list from its head using plain triples."""

    def value(subject, predicate):
        return next((t.object for t in graph.match(subject, predicate)), None)

    def primitive(subject, predicate):
        node = value(subject, predicate)
        literal = value(node, FHIR("v")) if node is not None else None
        return literal.value if literal is not None else None

    for link in graph.match(predicate=FHIR("coding")):
        cell = link.object
        seen = set()
        codes = set()
        while cell != RDF("nil"):
            if cell is None or cell in seen:
                raise ValueError(f"broken coding list in {graph.uri}")
            seen.add(cell)
            item = value(cell, RDF("first"))
            if item is None:
                raise ValueError(f"missing list item in {graph.uri}")
            system = primitive(item, FHIR("system"))
            code = primitive(item, FHIR("code"))
            if system and code:
                codes.add((system, code))
            cell = value(cell, RDF("rest"))
        for left in codes:
            for right in codes:
                if left[0] < right[0]:
                    yield graph.uri, link.subject, left, right


def verify_codings(dataset, rows, repeat=1):
    times, expected = timed_runs(
        lambda: [row for graph in dataset.graphs for row in forward_pairs(graph)],
        repeat,
        True,
    )
    if Counter(rows) != Counter(expected):
        raise ValueError("forward and reverse coding lookups disagree")
    return times


def shape_rows(graph):
    return [
        (shape.subject, tuple(sorted(shape.properties())))
        for shape in NodeShape.in_graph(graph)
    ]


def observation_rows(dataset):
    return [
        (obs.graph.uri, obs.status, obs.codes())
        for obs in Observation.in_dataset(dataset)
    ]


def class_rows(graph):
    return [
        (cls.subject, cls.labels(), cls.parents())
        for cls in OwlClass.in_graph(graph)
        if isinstance(cls.subject, NamedNode)
    ]


READERS = {
    "schemaorg-shapes": shape_rows,
    "fhir-r5-examples": observation_rows,
    "obi": class_rows,
    "doid": class_rows,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--freeze", action="store_true", help="freeze before timing reads"
    )
    parser.add_argument("dataset", choices=READERS)
    parser.add_argument(
        "--pairs", action="store_true", help="find cross-system FHIR coding pairs"
    )
    parser.add_argument("--repeat", type=int, default=3, help="read samples")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("repeat must be positive")
    if args.pairs and args.dataset != "fhir-r5-examples":
        parser.error("--pairs requires fhir-r5-examples")
    print(f"pymantic from {pymantic.__file__}")
    if args.dataset == "fhir-r5-examples":
        quads, parsed, skipped = fhir_quads()
        if (parsed, skipped) != (2368, 6):
            raise ValueError(
                f"Unexpected FHIR files: {parsed} parsed, {skipped} skipped"
            )
        source = build_dataset(quads)
        del quads
    else:
        source = inputs.load(args.dataset)
        source.subjects()
    if args.freeze:
        source.freeze()
        print("frozen source")
    read = coding_rows if args.pairs else READERS[args.dataset]
    times, rows = timed_runs(lambda: read(source), args.repeat, True)
    if not rows:
        raise ValueError(f"No resources in {args.dataset}")
    if args.pairs:
        forward_times = verify_codings(source, rows, args.repeat)
        # Blank node identities are local to a parse. The check above includes
        # the owner, while the cross-process comparison uses source and codes.
        rows = [(name, a, b) for name, _, a, b in rows]
        pairs = Counter((a, b) for _, a, b in rows)
        print(
            f"{len(rows)} occurrences, {len(pairs)} distinct pairs, "
            f"{len({name for name, _, _ in rows})} source graphs"
        )
    else:
        print(f"{len(source)} statements, {len(rows)} resources")
    digest = hashlib.sha256(repr(sorted(rows)).encode()).hexdigest()
    report(
        "fhir-reverse" if args.pairs else args.dataset, "resource", True, times, digest
    )
    if args.pairs:
        report("fhir-forward", "resource", True, forward_times, digest)


if __name__ == "__main__":
    main()
