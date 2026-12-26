"""Copying graphs and datasets preserves the RDF terms and graph relationships."""

import copy
import pickle
import pytest

from pymantic.primitives import (
    BlankNode,
    Dataset,
    Graph,
    Literal,
    NamedNode,
    Quad,
    Triple,
)

NAME = NamedNode("urn:graph")
EMPTY = NamedNode("urn:empty")
P = NamedNode("urn:p")


def roundtrip(value):
    return pickle.loads(pickle.dumps(value))


@pytest.mark.parametrize("clone", [roundtrip, copy.deepcopy])
def test_graph_snapshot(clone):
    graph = Graph(NAME)
    first = Triple(NAME, P, Literal("first"))
    second = Triple(NAME, P, Literal("second"))
    graph.add(first)
    assert list(graph.match(NAME)) == [first]
    graph.add(second)
    result = clone(graph)
    assert result.uri == NAME
    assert list(result) == [first, second]
    result.remove(first)
    assert list(result.match(NAME)) == [second]
    assert list(graph) == [first, second]


@pytest.mark.parametrize("clone", [roundtrip, copy.deepcopy])
def test_dataset_and_view_snapshot(clone):
    node = BlankNode()
    data = Dataset()
    data.add(Quad(node, P, NAME, None))
    data.add(Quad(NAME, P, node, NAME))
    data.add_graph(Graph(EMPTY))
    result, view = clone((data, data.graphs[1]))
    assert [g.uri for g in result.graphs] == [None, NAME, EMPTY]
    default, named = result
    assert default.subject is named.object
    assert view._lock is result._lock
    view.removeMatches()
    assert len(result) == len(list(result)) == 1
    assert len(data) == 2
    result.remove_graph(NAME)
    with pytest.raises(RuntimeError):
        len(view)


def test_shallow_dataset_copy_shares_edits_and_counts():
    data = Dataset()
    other = copy.copy(data)
    assert other is not data
    quad = Quad(NAME, P, Literal("value"), NAME)
    other.add(quad)
    assert list(data) == [quad]
    assert len(data) == len(other) == 1
    data.remove(quad)
    assert len(data) == len(other) == 0
    view = other.graphs[1]
    view.add(Triple(NAME, P, NAME))
    assert len(data) == len(other) == 1
    data.remove_graph(NAME)
    assert len(data) == len(other) == 0
    with pytest.raises(RuntimeError):
        len(view)


def test_shallow_graph_copy_shares_edits_and_lock():
    graph = Graph(NAME)
    other = copy.copy(graph)
    assert other is not graph
    assert other._lock is graph._lock
    other.add(Triple(NAME, P, NAME))
    assert list(graph) == list(other)
    graph.removeMatches()
    assert len(other) == 0
