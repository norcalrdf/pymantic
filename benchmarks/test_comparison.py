"""Run with PYTHONPATH=src python -m pytest benchmarks/test_comparison.py."""

import pytest

import inputs
from pymantic.primitives import Graph, NamedNode, Triple
import run_comparison as comparison


def test_subset_independent_of_term_order():
    a, b, p = map(NamedNode, ("urn:a", "urn:b", "urn:p"))
    triples = [Triple(b, p, a), Triple(a, p, b)]
    for order in (triples, reversed(triples)):
        assert list(inputs.subset(Graph().addAll(order), 1)) == triples[1:]


def test_pair_order_and_median():
    assert comparison.order(1) == ("base", "src")
    assert comparison.order(2) == ("src", "base")
    assert comparison.summary([(2, 1), (4, 8), (1, 1)]) == (2, 1, 1)


def test_real_workers(tmp_path):
    for task in ("cycle", "rdfc"):
        result = comparison.run_step(task, "src", 1, tmp_path)
        assert result
        assert any(key.endswith("labels") for key in result)
        comparison.validate(result, result)
    assert (tmp_path / "cycle-1-src.log").read_text().startswith("pymantic from")
    with pytest.raises(ValueError, match="digest"):
        comparison.validate({"labels": (1, "abc")}, {"labels": (2, "def")})
    with pytest.raises(ValueError, match="metrics"):
        comparison.validate(result, {})
    with pytest.raises(ValueError, match="skipped"):
        comparison.metrics("fhir: skipped: missing data")


def test_graph_metrics():
    import subprocess
    import sys

    output = subprocess.check_output(
        [sys.executable, "benchmarks/graph_index.py", "cycle-80", "--repeat", "1"],
        text=True,
    )
    values = comparison.metrics(output)
    assert values["triples"][0] == 80
    assert values["load s"][0] > 0
    assert values["memory bytes"][0] > 0
    assert len([key for key in values if key.startswith("match ")]) == 8


def test_schedule_and_missing_source(tmp_path, capsys, monkeypatch):
    import shutil
    from pathlib import Path

    root = Path.cwd()
    for name in ("src", "benchmarks", "tests"):
        (tmp_path / name).symlink_to(root / name, target_is_directory=True)
    monkeypatch.chdir(tmp_path)
    assert comparison.run(["cycle"], 1, 1, tmp_path) == 1
    assert "cycle pair 1 failed" in capsys.readouterr().out
    assert "failed" in (tmp_path / "summary.md").read_text()
    shutil.copytree(root / "src", tmp_path / "base/src")
    assert comparison.run(["cycle", "rdfc"], 2, 2, tmp_path) == 0
    assert "cycle / cycle-80 labels | 2" in (tmp_path / "summary.md").read_text()
    assert "pair 2/2" in capsys.readouterr().out


def test_dataset_and_memory(tmp_path):
    import subprocess
    import sys

    result = subprocess.check_output(
        [sys.executable, "benchmarks/graph_index.py", "cycle-80", "--retained-only"],
        text=True,
    )
    assert comparison.metrics(result)["retained bytes"][0] > 0
    with pytest.raises(ValueError, match="files"):
        comparison.metrics(
            "fhir-r5-examples as a dataset: 0 files, 2374 skipped as unparsable, 0 quads, 0 in the dataset"
        )


def test_submission_uses_snapshot_paths():
    import submit_comparison
    from pathlib import Path

    path = Path.cwd() / "comparison-abc/base.tar"
    assert submit_comparison.snapshot_path(path) == "comparison-abc/base.tar"


def test_resource_workloads(tmp_path):
    results = comparison.run_step("resources", "src", 1, tmp_path)
    assert set(results) == {
        name + " resource"
        for name in (
            "scalars",
            "typed-links",
            "reverse",
            "route",
            "properties",
            "by-type",
        )
    }
    for elapsed, digest in results.values():
        assert elapsed > 0
        assert len(digest) == 12


def test_reverse_lookup_matches_forward_traversal_with_shared_tail():
    from pymantic.parsers import turtle_parser
    from pymantic.primitives import Dataset
    from sample_resources import coding_rows, verify_codings

    dataset = Dataset()
    turtle_parser.parse(
        """
        @prefix f: <http://hl7.org/fhir/> .
        @prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
        <urn:a> f:coding [ rdf:first [ f:system [ f:v "x" ] ; f:code [ f:v "A" ] ] ;
                          rdf:rest _:tail ] .
        <urn:b> f:coding [ rdf:first [ f:system [ f:v "x" ] ; f:code [ f:v "B" ] ] ;
                          rdf:rest _:tail ] .
        _:tail rdf:first [ f:system [ f:v "y" ] ; f:code [ f:v "C" ] ] ;
               rdf:rest rdf:nil .
    """,
        dataset.graphs[0],
    )
    rows = coding_rows(dataset)
    assert sorted(rows) == [
        (None, "urn:a", ("x", "A"), ("y", "C")),
        (None, "urn:b", ("x", "B"), ("y", "C")),
    ]
    verify_codings(dataset, rows)
    with pytest.raises(ValueError, match="disagree"):
        verify_codings(dataset, rows[:-1])


@pytest.mark.parametrize("memoize", [False, True])
def test_skos_inheritance(memoize):
    from pymantic.parsers import turtle_parser
    from pymantic.primitives import Graph, Prefix, Triple
    from skos import SKOS, infer

    graph = Graph()
    turtle_parser.parse(
        """
        @prefix s: <http://www.w3.org/2004/02/skos/core#> .
        <urn:root> s:related <urn:a> .
        <urn:middle> s:broader <urn:root> ; s:related <urn:b> .
        <urn:child> s:broader <urn:middle> .
        <urn:leaf> s:broader <urn:child> .
        <urn:left> s:broader <urn:right> .
        <urn:right> s:broader <urn:left> .
        <urn:orphan> s:broader <urn:empty> .
        <urn:fork> s:broader <urn:root>, <urn:middle> .
        """,
        graph,
    )
    node = Prefix("urn:")
    parent = next(graph.objects(node("fork"), SKOS("broader")))
    target = next(graph.objects(parent, SKOS("related")))
    expected = {
        Triple(node("child"), SKOS("related"), node("b")),
        Triple(node("leaf"), SKOS("related"), node("b")),
        Triple(node("fork"), SKOS("related"), target),
    }
    original = set(graph)
    deductions = infer(graph, memoize)
    assert set(deductions) == expected
    assert len(deductions) == 4  # one result per broader edge, including both parents
    assert set(graph) == original
    graph.addAll(deductions)
    assert set(graph) == original | expected
    assert not infer(graph, memoize)


def test_skos_workload(tmp_path):
    results = comparison.run_step("skos", "src", 1, tmp_path)
    assert set(results) == {"skos-walk resource", "skos-cached resource"}
    assert len({digest for elapsed, digest in results.values()}) == 1


def test_subject_heading_projection():
    from pymantic.primitives import RDF
    from skos import BROADER, RELATED, SKOS, subject_triples

    a, b = NamedNode("urn:a"), NamedNode("urn:b")
    lines = [
        b"# BEGIN a\n",
        b"\n",
        f"<urn:a> <{BROADER}> <urn:b> .\n".encode(),
        f"<urn:b> <{RELATED}> <urn:a> .\n".encode(),
        f"<urn:b> <{RDF('type')}> <{SKOS('Concept')}> .\n".encode(),
        f"_:change <{RDF('type')}> <urn:change> .\n".encode(),
        f'<urn:a> <urn:label> "<{RELATED}>" .\n'.encode(),
    ]
    assert list(subject_triples(lines)) == [
        Triple(a, BROADER, b),
        Triple(b, RELATED, a),
        Triple(b, RDF("type"), SKOS("Concept")),
    ]
    with pytest.raises(ValueError, match="IRI"):
        list(subject_triples([f'<urn:a> <{RELATED}> "bad" .'.encode()]))
    link, typed = subject_triples(
        [
            f"<urn:a> <{BROADER}> _:b .".encode(),
            f"_:b <{RDF('type')}> <{SKOS('Concept')}> .".encode(),
        ]
    )
    assert link.object is typed.subject


def test_skos_gc_profile(capsys):
    import gc
    from skos import hierarchy, profile_walk

    graph, expected = hierarchy(10)
    callbacks = list(gc.callbacks)
    for memoize in (False, True):
        elapsed, rows = profile_walk(graph, memoize)
        assert elapsed > 0
        assert set(rows) == expected
        assert gc.callbacks == callbacks
        output = capsys.readouterr().out
        assert "automatic GC" in output
        assert "objects collected during walk" in output
        assert "unreachable after walk" in output
        assert ("cache entries" in output) == memoize


def test_skos_census(capsys):
    import sys
    from skos import census, hierarchy

    census(lambda: hierarchy(10)[0])
    output = capsys.readouterr().out
    assert "NamedNode" in output
    assert "terms alone" in output
    if hasattr(sys, "getrefcount"):
        assert "references released per term" in output
    assert "after releasing terms" in output
    assert comparison.metrics(output)["gc ms"][0] > 0


def test_statement_workloads(capsys):
    from statement_reads import measure

    measure(inputs.load("cycle-80"), 1)
    results = comparison.metrics(capsys.readouterr().out)
    assert set(results) == {
        f"{name} statements"
        for name in (
            "iteration",
            "copy",
            "merge",
            "add-graph",
            "dataset-copy",
            "ntriples",
            "nquads",
            "line-trig",
        )
    }
    assert all(
        elapsed > 0 and len(digest) == 12 for elapsed, digest in results.values()
    )
    for group in (
        ("copy", "merge", "ntriples"),
        ("add-graph", "dataset-copy", "nquads"),
    ):
        assert len({results[f"{name} statements"][1] for name in group}) == 1


def test_frozen_reads_match_mutable_reads(tmp_path):
    mutable = comparison.run_step("resources", "src", 1, tmp_path)
    frozen = comparison.run_step("frozen-resources", "src", 1, tmp_path)
    comparison.validate(mutable, frozen)
    assert "frozen" in (tmp_path / "frozen-resources-1-src.log").read_text()
