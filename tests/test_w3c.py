"""Run the W3C RDF conformance suites against pymantic's parsers and serializers.

The suites live under tests/w3c, vendored from https://github.com/w3c/rdf-tests
by tests/w3c/sync_from_upstream.py (see tests/w3c/UPSTREAM.md for the commit).
Each suite is described by a manifest.ttl in the test-manifest vocabulary
(mf: and rdft:). The manifests are read with rdflib so that this file works
even when pymantic's own Turtle parser is broken.

One pytest test is generated per manifest entry, named after the suite
directory and the entry's IRI fragment, for example
``rdf11/rdf-turtle/turtle-syntax-bad-numeric-escape-01``. What a test does
depends on its rdft: type:

* ``*PositiveSyntax``  parsing the action file must succeed
* ``*NegativeSyntax``  parsing the action file must raise
* ``TestTurtleEval``   the parsed graph must be isomorphic to the N-Triples
                       result file; a second test, ``<id>[roundtrip]``,
                       also serializes the graph as Turtle, reparses it and
                       compares again; a third, ``<id>[stable]``, checks
                       that serializing with ``stable=True`` gives the same
                       bytes after the triples are shuffled and relabelled
* ``*PositiveC14N``    parsing then serializing as N-Triples/N-Quads must
                       reproduce the result file byte for byte
* anything else        skipped, so a new upstream test type is visible

Supported RDF 1.2 entries also run against pyoxigraph. These tests are
separate so interpreters without pyoxigraph keep their conformance checks.

Tests that pymantic is known to fail are listed in
tests/w3c/expected_failures.txt (one ``<test id><TAB><reason>`` per line)
and marked xfail. Every other test must pass.
"""

from io import StringIO
from lark.exceptions import UnexpectedInput, VisitError
import pathlib
import pytest
import random
import rdflib
from rdflib.collection import Collection
from rdflib.namespace import RDF, Namespace
import re
import signal
from urllib.parse import urljoin, urlparse
from urllib.request import url2pathname

from pymantic.parsers import nquads_parser, ntriples_parser, turtle_parser
from pymantic.primitives import BlankNode, Graph, Triple
from pymantic.serializers import (
    serialize_nquads,
    serialize_ntriples,
    serialize_turtle,
)
from tests import oracle

W3C_DIR = pathlib.Path(__file__).parent / "w3c"
TOP_LEVEL_MANIFESTS = [
    W3C_DIR / "rdf11" / "rdf-n-triples" / "manifest.ttl",
    W3C_DIR / "rdf11" / "rdf-n-quads" / "manifest.ttl",
    W3C_DIR / "rdf11" / "rdf-turtle" / "manifest.ttl",
    W3C_DIR / "rdf12" / "rdf-n-triples" / "manifest.ttl",
    W3C_DIR / "rdf12" / "rdf-n-quads" / "manifest.ttl",
    W3C_DIR / "rdf12" / "rdf-turtle" / "manifest.ttl",
]
EXPECTED_FAILURES_FILE = W3C_DIR / "expected_failures.txt"

MF = Namespace("http://www.w3.org/2001/sw/DataAccess/tests/test-manifest#")
RDFT = Namespace("http://www.w3.org/ns/rdftest#")

# A hung parser must not hang the whole run. signal.alarm exists only on
# POSIX; elsewhere the guard is a no-op. Emscripten defines SIGALRM but not
# alarm, so the guard checks for the function itself.
PER_TEST_SECONDS = 10


class ManifestEntry:
    """One test from a manifest, with everything needed to run it."""

    def __init__(self, id, kind, action, result, base_iri):
        self.id = id  # e.g. "rdf12/rdf-turtle/syntax/turtle12-1"
        self.kind = kind  # rdft: type without the namespace
        self.action = action  # pathlib.Path of the input file
        self.result = result  # pathlib.Path of the expected output, or None
        self.base_iri = base_iri  # base IRI to parse the Turtle input with

    def __repr__(self):
        return "ManifestEntry(%s)" % self.id


def local_path(iri):
    """rdflib resolves the manifests' relative IRIs against the manifest's
    own file:// location, so an action or result IRI is a local path."""
    parsed = urlparse(str(iri))
    if parsed.scheme != "file":
        raise ValueError("%s does not point at a vendored file" % iri)
    return pathlib.Path(url2pathname(parsed.path))


def load_manifest(manifest_path, loaded):
    """Return the entries of one manifest and, recursively, of every
    manifest it mf:includes. `loaded` records manifests already read: the
    RDF 1.2 manifests include the RDF 1.1 ones, which must not run twice."""
    manifest_path = manifest_path.resolve()
    if manifest_path in loaded:
        return []
    loaded.add(manifest_path)
    suite_dir = manifest_path.parent
    suite = suite_dir.relative_to(W3C_DIR).as_posix()

    graph = rdflib.Graph()
    graph.parse(manifest_path, format="turtle")
    manifest = graph.value(predicate=RDF.type, object=MF.Manifest)
    if manifest is None:
        raise ValueError("%s declares no mf:Manifest" % manifest_path)
    assumed_base = graph.value(manifest, MF.assumedTestBase)

    entries = []
    entry_list = graph.value(manifest, MF.entries)
    for entry in Collection(graph, entry_list) if entry_list else []:
        kind = str(graph.value(entry, RDF.type)).replace(str(RDFT), "")
        action = local_path(graph.value(entry, MF.action))
        result = graph.value(entry, MF.result)
        base_iri = None
        if kind.startswith("TestTurtle"):
            if assumed_base is None:
                raise ValueError(
                    "%s has no mf:assumedTestBase; Turtle tests need one to "
                    "resolve relative IRIs" % manifest_path
                )
            base_iri = urljoin(
                str(assumed_base), action.relative_to(suite_dir).as_posix()
            )
        entries.append(
            ManifestEntry(
                id="%s/%s" % (suite, str(entry).rsplit("#", 1)[-1]),
                kind=kind,
                action=action,
                result=local_path(result) if result is not None else None,
                base_iri=base_iri,
            )
        )

    include_list = graph.value(manifest, MF.include)
    for included in Collection(graph, include_list) if include_list else []:
        entries.extend(load_manifest(local_path(included), loaded))
    return entries


def load_expected_failures():
    """Map test id to reason from expected_failures.txt. Blank lines and
    lines starting with # are ignored."""
    expected = {}
    for line in EXPECTED_FAILURES_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        test_id, _, reason = line.partition("\t")
        if not reason.strip():
            raise ValueError(
                "%s: line %r needs '<test id><TAB><reason>'"
                % (EXPECTED_FAILURES_FILE, line)
            )
        expected[test_id] = reason.strip()
    return expected


def parametrize_cases(entries, expected_failures, id_suffix=""):
    """Build pytest.param objects, marking listed ids as xfail."""
    cases = []
    for entry in entries:
        test_id = entry.id + id_suffix
        marks = []
        if test_id in expected_failures:
            # Strict: a test that starts passing must be removed from the list.
            marks.append(
                pytest.mark.xfail(reason=expected_failures[test_id], strict=True)
            )
        cases.append(pytest.param(entry, id=test_id, marks=marks))
    return cases


loaded_manifests = set()
ENTRIES = []
for top_level in TOP_LEVEL_MANIFESTS:
    ENTRIES.extend(load_manifest(top_level, loaded_manifests))
EVAL_ENTRIES = [e for e in ENTRIES if e.kind == "TestTurtleEval"]
EXPECTED_FAILURES = load_expected_failures()
ALL_TEST_IDS = {e.id for e in ENTRIES} | {
    e.id + suffix for e in EVAL_ENTRIES for suffix in ("[roundtrip]", "[stable]")
}


@pytest.fixture(autouse=True)
def per_test_timeout():
    if not hasattr(signal, "alarm"):
        yield
        return

    def on_alarm(signum, frame):
        raise TimeoutError("test exceeded %d seconds" % PER_TEST_SECONDS)

    previous = signal.signal(signal.SIGALRM, on_alarm)
    signal.alarm(PER_TEST_SECONDS)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def parse_action(entry):
    """Parse the entry's input file with the pymantic parser for its kind."""
    data = entry.action.read_bytes()
    if entry.kind.startswith("TestTurtle"):
        return turtle_parser.parse(data, base=entry.base_iri)
    if entry.kind.startswith("TestNTriples"):
        return ntriples_parser.parse_string(data)
    if entry.kind.startswith("TestNQuads"):
        return nquads_parser.parse_string(data)
    raise ValueError("no parser for %s" % entry.kind)


def assert_isomorphic(graph, entry):
    expected = ntriples_parser.parse_string(entry.result.read_bytes())
    if oracle.has_rdf12_terms(graph) or oracle.has_rdf12_terms(expected):
        oracle.require_oracle()
    assert oracle.isomorphic(
        graph, expected
    ), "graph parsed from %s differs from %s" % (entry.action.name, entry.result.name)


# A quoted string, an IRI, or a blank node label (which may hold "." but not
# end with one). Strings and IRIs are matched so a "_:" inside them is skipped.
# An IRI holds no space or "<", which keeps "<<(" from starting one.
NT_LABEL_OR_SKIPPED = re.compile(
    r'"(?:[^"\\]|\\.)*"|<[^\s<>"]*>|(_:(?:[^\s<>"()]*[^\s<>"().]))'
)


def relabel_blank_nodes(text):
    """Rename the blank node labels in N-Triples/N-Quads ``text`` to _:b0,
    _:b1, ... in order of first appearance."""
    labels = {}

    def rename(match):
        if match.group(1) is None:
            return match.group(0)
        return labels.setdefault(match.group(1), "_:b%d" % len(labels))

    return NT_LABEL_OR_SKIPPED.sub(rename, text)


def test_relabel_blank_nodes_leaves_strings_and_iris():
    text = (
        '_:x <http://e/_:y> "_:z \\" _:w" .\n'
        "<http://e/s> <http://e/p> <<( _:a.b <http://e/q> _:x )>> .\n"
    )
    assert relabel_blank_nodes(text) == (
        '_:b0 <http://e/_:y> "_:z \\" _:w" .\n'
        "<http://e/s> <http://e/p> <<( _:b1 <http://e/q> _:b0 )>> .\n"
    )


def assert_canonical(graph, entry):
    out = StringIO()
    if entry.kind.startswith("TestNQuads"):
        serialize_nquads(graph, out)
    else:
        serialize_ntriples(graph, out)
    # Canonical N-Triples does not canonicalize blank node labels, and
    # pymantic's parsers never keep a document's labels, so both sides are
    # relabelled before the byte comparison.
    actual = relabel_blank_nodes(out.getvalue())
    expected = relabel_blank_nodes(entry.result.read_bytes().decode("utf-8"))
    assert actual.encode("utf-8") == expected.encode("utf-8"), (
        "canonical output differs from %s" % entry.result.name
    )


@pytest.mark.parametrize("entry", parametrize_cases(ENTRIES, EXPECTED_FAILURES))
def test_w3c(entry):
    if entry.kind.endswith("NegativeSyntax"):
        with pytest.raises(Exception):
            parse_action(entry)
    elif entry.kind.endswith("PositiveSyntax"):
        parse_action(entry)
    elif entry.kind == "TestTurtleEval":
        assert_isomorphic(parse_action(entry), entry)
    elif entry.kind.endswith("PositiveC14N"):
        assert_canonical(parse_action(entry), entry)
    else:
        pytest.skip("test type %s is not handled by this harness" % entry.kind)


@pytest.mark.parametrize(
    "entry", parametrize_cases(EVAL_ENTRIES, EXPECTED_FAILURES, "[roundtrip]")
)
@pytest.mark.parametrize("pretty", [False, True], ids=["default", "pretty"])
def test_w3c_turtle_roundtrip(entry, pretty):
    """Serializing a correctly parsed graph as Turtle and reading it back
    must give the same graph. This checks serialize_turtle, which the
    upstream suites do not cover."""
    out = StringIO()
    serialize_turtle(parse_action(entry), out, pretty=pretty)
    assert_isomorphic(turtle_parser.parse(out.getvalue(), base=entry.base_iri), entry)


def shuffled_relabelled(graph, seed):
    """A copy of the graph with fresh blank nodes and another triple order."""
    rng = random.Random(seed)
    fresh = {}

    def term(node):
        if isinstance(node, BlankNode):
            return fresh.setdefault(node, BlankNode())
        if isinstance(node, Triple):
            return Triple(term(node.subject), term(node.predicate), term(node.object))
        return node

    triples = [Triple(term(s), term(p), term(o)) for s, p, o in graph]
    rng.shuffle(triples)
    return Graph().addAll(triples)


def test_shuffled_relabelled_relabels_inside_triple_terms():
    graph = turtle_parser.parse(
        "@prefix : <http://ex/> . _:x :p <<( :a :q <<( _:x :r :o )>> )>> ."
    )
    (original,) = graph
    (copy,) = shuffled_relabelled(graph, 1)
    nested = copy.object.object.subject
    assert copy.subject is not original.subject
    assert nested is copy.subject


@pytest.mark.parametrize(
    "entry", parametrize_cases(EVAL_ENTRIES, EXPECTED_FAILURES, "[stable]")
)
def test_w3c_turtle_stable_output(entry):
    """Stable Turtle output must not depend on blank node labels or triple
    order. An Undecidable here is a bug: no W3C Turtle test is a poison
    graph."""
    graph = parse_action(entry)
    outputs = []
    for seed in (1, 2):
        out = StringIO()
        serialize_turtle(shuffled_relabelled(graph, seed), out, stable=True)
        outputs.append(out.getvalue())
    assert outputs[0] == outputs[1]
    assert_isomorphic(turtle_parser.parse(outputs[0], base=entry.base_iri), entry)


def test_expected_failures_name_real_tests():
    """A stale entry in expected_failures.txt would silently xfail nothing."""
    unknown = sorted(set(EXPECTED_FAILURES) - ALL_TEST_IDS)
    assert not unknown, "unknown test ids in %s: %s" % (
        EXPECTED_FAILURES_FILE.name,
        ", ".join(unknown),
    )


@pytest.mark.parametrize(
    "entry",
    [
        pytest.param(e, id=e.id)
        for e in ENTRIES
        if e.id.startswith("rdf12/") and e.id not in EXPECTED_FAILURES
    ],
)
def test_rdf12_against_pyoxigraph(entry):
    """Compare supported W3C inputs and both writer modes with an independent parser."""
    oracle.require_oracle()
    ox = oracle.pyoxigraph
    suffix = entry.action.suffix
    fmt = ox.RdfFormat.from_extension(suffix[1:])
    source = entry.action.read_bytes()
    if entry.kind.endswith("NegativeSyntax"):
        with pytest.raises((ValueError, UnexpectedInput, VisitError)) as error:
            parse_action(entry)
        if isinstance(error.value, VisitError):
            assert isinstance(error.value.orig_exc, ValueError)
        with pytest.raises(SyntaxError):
            list(ox.parse(source, format=fmt, base_iri=entry.base_iri))
        return

    quads = list(ox.parse(source, format=fmt, base_iri=entry.base_iri))
    expected = oracle.canonical_dataset(quads)
    if entry.result:
        assert expected == oracle.parse_dataset(
            entry.result.read_bytes(), entry.result.suffix
        )

    graph = parse_action(entry)
    assert oracle.to_pyoxigraph(graph) == expected
    write = {
        ".nt": serialize_ntriples,
        ".nq": serialize_nquads,
        ".ttl": serialize_turtle,
    }[suffix]
    for stable in (False, True):
        out = StringIO()
        write(graph, out, stable=stable)
        actual = out.getvalue()
        assert oracle.parse_dataset(actual, suffix, entry.base_iri) == expected
        if not stable and entry.kind.endswith("PositiveC14N"):
            rows = [q.triple for q in quads] if suffix == ".nt" else quads
            canonical = ox.serialize(rows, format=fmt).decode("utf-8")
            assert relabel_blank_nodes(actual) == relabel_blank_nodes(canonical)
