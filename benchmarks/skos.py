"""Measure an application rule that inherits skos:related from the first parent."""

import argparse
from collections import Counter, defaultdict
import gc
import gzip
import hashlib
from pathlib import Path
import re
import sys

from fetch_data import download, sha256
from gc_census import collections_during, full_collection_time
import pymantic
from pymantic.primitives import RDF, BlankNode, Graph, NamedNode, Prefix, Triple
from pymantic.rdf import Resource
from timing import report, timed_runs

SKOS = Prefix("http://www.w3.org/2004/02/skos/core#")
BROADER = SKOS("broader")
RELATED = SKOS("related")
NODE = Prefix("https://example.org/concepts/")
LCSH_URL = "https://lds-downloads.s3.amazonaws.com/authorities/subjects.skosrdf.nt.gz"
LCSH_SHA = "501d02fc473b1920bbb56487b4401e7cca7ac47204f71cfae31ebef2ac0777fc"


def subject_triples(lines):
    """Read only the three resource patterns used by the pinned LCSH export."""
    blanks = defaultdict(BlankNode)

    def node(token):
        if token.startswith(b"_:"):
            return blanks[token]
        match = iri.fullmatch(token)
        if not match:
            raise ValueError(f"expected IRI or blank node in LCSH: {token!r}")
        return NamedNode(match[1].decode())

    predicates = {f"<{p}>".encode(): p for p in (BROADER, RELATED, RDF("type"))}
    concept = f"<{SKOS('Concept')}>".encode()
    iri = re.compile(rb"<([^<>\\\s]+)>")
    for line in lines:
        fields = line.split(None, 3)
        if len(fields) < 2 or fields[1] not in predicates:
            continue
        predicate = predicates[fields[1]]
        if len(fields) != 4:
            raise ValueError(f"incomplete triple in LCSH: {line!r}")
        if predicate == RDF("type") and fields[2] != concept:
            continue
        if fields[3].strip() != b".":
            raise ValueError(f"expected triple terminator in LCSH: {line!r}")
        yield Triple(node(fields[0]), predicate, node(fields[2]))


def subject_headings():
    path = Path(__file__).with_name("data") / "lcsh.nt.gz"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        download({"url": LCSH_URL}, str(path))
    actual = sha256(path)
    if actual != LCSH_SHA:
        raise ValueError(f"{path}: expected SHA-256 {LCSH_SHA}, got {actual}")
    with gzip.open(path) as lines:
        graph = Graph().addAll(subject_triples(lines))
    if len(graph) != 839301:
        raise ValueError(f"expected 839301 LCSH triples, got {len(graph)}")
    return graph


def ancestor_target(concept, cache):
    path = set()
    target = None
    while concept is not None and concept.subject not in path:
        if cache is not None and concept.subject in cache:
            target = cache[concept.subject]
            break
        path.add(concept.subject)
        related = next(concept[RELATED], None)
        if related is not None:
            target = related.subject
            break
        concept = next(concept[BROADER], None)
    if cache is not None:
        cache.update(dict.fromkeys(path, target))
    return target


def infer(graph, memoize):
    """Collect deductions before writing so every walk sees the same graph."""
    return walk(graph, {} if memoize else None)


def walk(graph, cache):
    deductions = []
    for edge in graph.match(predicate=BROADER):
        concept = Resource.classify(graph, edge.subject)
        if next(concept[RELATED], None) is not None:
            continue
        parent = next(concept[BROADER], None)
        target = ancestor_target(parent, cache)
        if target is not None:
            deductions.append(Triple(edge.subject, RELATED, target))
    return deductions


def profile_walk(graph, memoize):
    """Time automatic collections, then probe full GC with the results alive."""
    gc.collect()
    cache = {} if memoize else None

    def run():
        nonlocal rows
        rows = walk(graph, cache)

    rows = None
    before = sum(gen["collected"] for gen in gc.get_stats())
    total, counts, spent = collections_during(run)
    collected = sum(gen["collected"] for gen in gc.get_stats()) - before
    print(
        f"{collected} objects collected during walk, {gc.collect()} unreachable after walk"
    )
    pauses = sum(spent.values())
    print(f"automatic GC {pauses * 1000:.2f} ms ({pauses / total:.2%})")
    for gen in sorted(counts):
        print(f"generation {gen}: {counts[gen]} collections, {spent[gen]*1000:.2f} ms")
    if cache is not None:
        print(f"{len(cache)} cache entries, {sys.getsizeof(cache)} dictionary bytes")
        print(f"full GC with results and cache {full_collection_time()*1000:.2f} ms")
        cache.clear()
    print(f"full GC with results {full_collection_time()*1000:.2f} ms")
    return total, rows


def hierarchy(depth):
    graph = Graph()
    root = NODE("0")
    target = NODE("topic")
    graph.add(Triple(root, RDF("type"), SKOS("Concept")))
    graph.add(Triple(root, RELATED, target))
    expected = set()
    for i in range(1, depth + 1):
        child = NODE(str(i))
        graph.add(Triple(child, RDF("type"), SKOS("Concept")))
        graph.add(Triple(child, BROADER, NODE(str(i - 1))))
        expected.add(Triple(child, RELATED, target))
    # A diamond and a disconnected cycle exercise first-parent and miss paths.
    for parent in ("0", "1"):
        graph.add(Triple(NODE("fork"), BROADER, NODE(parent)))
    expected.add(Triple(NODE("fork"), RELATED, target))
    graph.add(Triple(NODE("a"), BROADER, NODE("b")))
    graph.add(Triple(NODE("b"), BROADER, NODE("a")))
    return graph, expected


def census(load):
    """Compare the queried graph with just one reference per distinct term."""

    def tracked():
        gc.collect()
        return Counter(type(obj).__qualname__ for obj in gc.get_objects())

    empty = full_collection_time()
    before = tracked()
    graph = load()
    next(graph.match(predicate=BROADER))
    loaded = tracked()
    elapsed = full_collection_time()
    print(f"in the graph: {len(graph)} triples, after first query")
    print(
        f"gc {loaded.total() - before.total()} tracked objects, {elapsed*1000:.2f} ms"
    )
    print(f"before load {empty*1000:.2f} ms")
    for name, count in (loaded - before).most_common(10):
        print(f"{name} {count}")
    terms = list({term for triple in graph for term in triple})

    # Take both samples through the same code so temporary references cancel.
    def references():
        return [sys.getrefcount(term) for term in terms]

    if hasattr(sys, "getrefcount"):
        with_graph = references()
    del graph
    retained = tracked()
    print(
        f"terms alone: {len(terms)} distinct, {retained.total() - before.total()} tracked objects, {full_collection_time()*1000:.2f} ms"
    )
    if hasattr(sys, "getrefcount"):
        released = Counter(a - b for a, b in zip(with_graph, references()))
        print(f"references released per term (most common): {released.most_common(5)}")
        del with_graph
    del terms
    print(
        f"after releasing terms: {tracked().total() - before.total()} extra tracked objects"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lcsh",
        action="store_true",
        help="use Library of Congress Subject Headings (100 MB download)",
    )
    parser.add_argument("--depth", type=int, default=400, help="chain length in edges")
    parser.add_argument(
        "--census",
        action="store_true",
        help="compare full GC with and without the graph index",
    )
    parser.add_argument("--repeat", type=int, default=3, help="samples per method")
    parser.add_argument(
        "--gc", action="store_true", help="report GC pauses and cache size"
    )
    args = parser.parse_args()
    if min(args.depth, args.repeat) < 1:
        parser.error("depth and repeat must be positive")
    print(f"pymantic from {pymantic.__file__}")
    if args.census:
        census(subject_headings if args.lcsh else lambda: hierarchy(args.depth)[0])
        return
    if args.gc:
        print(f"full GC before load {full_collection_time()*1000:.2f} ms")
    if args.lcsh:
        graph = subject_headings()
        expected = None
        print(
            f"{len(graph)} triples, {sum(1 for _ in graph.match(predicate=RELATED))} related edges"
        )
    else:
        graph, expected = hierarchy(args.depth)
    print(f"{sum(1 for _ in graph.match(predicate=BROADER))} broader edges")
    if args.gc:
        print(f"full GC with graph {full_collection_time()*1000:.2f} ms")
    for name, memoize in (("skos-walk", False), ("skos-cached", True)):
        if args.gc:
            times = []
            for _ in range(args.repeat):
                rows = None
                elapsed, rows = profile_walk(graph, memoize)
                times.append(elapsed)
        else:
            times, rows = timed_runs(lambda: infer(graph, memoize), args.repeat, True)
        if expected is not None and (
            set(rows) != expected or len(rows) != len(expected) + 1
        ):
            raise ValueError(f"{name} produced unexpected deductions")
        digest = hashlib.sha256("".join(sorted(map(str, rows))).encode()).hexdigest()
        if memoize:
            if digest != reference:
                raise ValueError("cached and repeated walks disagree")
        else:
            reference = digest
            print(f"{len(rows)} deductions, {len(set(rows))} distinct")
        report(name, "resource", True, times, digest)
    graph.addAll(rows)
    if infer(graph, True):
        raise ValueError("inference produced more deductions on a second pass")


if __name__ == "__main__":
    main()
