"""Measure graph copies and default line writers against public iteration."""

import argparse
import hashlib
from io import StringIO

import inputs
import pymantic
from pymantic.primitives import Dataset, Graph, NamedNode
from pymantic.serializers import (
    serialize_linetrig,
    serialize_nquads,
    serialize_ntriples,
)
from timing import report, timed_runs


def render(write, source):
    output = StringIO()
    write(source, output)
    return output.getvalue()


def measure(graph, repeat):
    def as_dataset():
        result = Dataset()
        result.add_graph(graph, named=NamedNode("urn:source"))
        return result

    dataset = as_dataset()
    for name, run in (
        ("iteration", lambda: sum(1 for _ in graph)),
        ("copy", lambda: Graph().addAll(graph)),
        ("merge", lambda: Graph().merge(graph)),
        ("add-graph", as_dataset),
        ("dataset-copy", lambda: Dataset().addAll(dataset)),
        ("ntriples", lambda: render(serialize_ntriples, graph)),
        ("nquads", lambda: render(serialize_nquads, dataset)),
        ("line-trig", lambda: render(serialize_linetrig, dataset)),
    ):
        times, result = timed_runs(run, repeat, True)
        if isinstance(result, (Graph, Dataset)):
            result = "".join(map(str, result))
        digest = hashlib.sha256(str(result).encode()).hexdigest()
        report(name, "statements", True, times, digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="graph name from benchmarks/inputs.py")
    parser.add_argument("--repeat", type=int, default=3, help="samples per operation")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("repeat must be positive")
    print(f"pymantic from {pymantic.__file__}")
    graph = inputs.load(args.input)
    if not isinstance(graph, Graph):
        parser.error("input must be a graph")
    print(f"{len(graph)} triples")
    measure(graph, args.repeat)
