"""A frozen store is shared by its views, but independent copies can change."""

from copy import copy, deepcopy
import pickle
import pytest

from pymantic.primitives import (
    Dataset,
    Graph,
    Literal,
    NamedNode,
    Quad,
    Triple,
)
from pymantic.rdf import Resource

S, P, G = map(NamedNode, ("urn:s", "urn:p", "urn:g"))
T = Triple(S, P, Literal("value"))
Q = Quad(*T, G)


def test_graph_freeze_finishes_pending_reads_in_place():
    graph = Graph().add(T)
    alias = copy(graph)
    reader = iter(graph)
    assert not graph.frozen
    assert alias.freeze() is alias
    assert graph.frozen
    assert graph.freeze() is graph
    assert not graph._index._pending
    assert list(reader) == [T]
    assert list(graph.match(S)) == [T]
    assert list(graph.objects(S, P)) == [T.object]
    assert list(graph.mapped_triples(str)) == [tuple(map(str, T))]
    assert list(Graph().addAll(graph)) == [T]
    assert list(graph.merge(Graph())) == [T]


def test_dataset_freeze_includes_existing_and_future_views():
    data = Dataset().addAll([Q, Quad(*T, None)])
    data.add_graph(Graph(NamedNode("urn:empty")))
    view = data.graphs[1]
    with pytest.raises(TypeError, match="dataset.freeze"):
        view.freeze()
    assert not data.frozen
    alias = copy(data)
    assert alias.freeze() is alias
    assert data.freeze() is data
    assert view.freeze() is view
    assert all(graph.frozen for graph in [view, *data.graphs])
    assert all(not graph._index._pending for graph in data.graphs)
    assert list(view.match(S)) == [T]
    assert list(data.match(S)) == [Quad(*T, None), Q]
    assert list(data.mapped_quads(str)) == [
        (*map(str, T), None),
        (*map(str, T), str(G)),
    ]
    assert Q in alias and T in data
    assert len(data.graphs[-1]) == 0


def test_frozen_stores_reject_writes_even_through_aliases():
    data = Dataset().addAll([Q])
    view = copy(data.graphs[1])
    data.freeze()
    graph = Graph().add(T)
    alias = copy(graph)
    graph.freeze()
    for target in (graph, alias, view, data.graphs[0], data.graphs[1]):
        for write in (
            lambda: target.add(T),
            lambda: target.addAll([]),
            lambda: target.remove(T),
            lambda: target.removeMatches(),
            lambda: target.addAction(str),
            lambda: Resource(target, S).erase(),
        ):
            with pytest.raises(TypeError, match="frozen"):
                write()
    for write in (
        lambda: data.add(Q),
        lambda: data.addAll([]),
        lambda: data.remove(Q),
        lambda: data.removeMatches(),
        lambda: copy(data).remove_graph(G),
        lambda: data.add_graph(Graph(G)),
    ):
        with pytest.raises(TypeError, match="frozen"):
            write()
    assert list(graph) == [T]
    assert list(data) == [Q]


def test_deepcopy_is_mutable_and_pickle_preserves_freeze():
    graph = Graph().add(T).freeze()
    clone = deepcopy(graph)
    assert not clone.frozen
    clone.remove(T)
    assert T in graph
    data = Dataset().addAll([Q]).freeze()
    pair = data, data.graphs[1]
    restored, view = pickle.loads(pickle.dumps(pair))
    assert restored.frozen and view.frozen
    assert list(restored) == [Q]
    editable, view = deepcopy(pair)
    assert not editable.frozen and not view.frozen
    view.remove(T)
    assert len(editable) == 0
    assert Q in data


@pytest.mark.parametrize("factory, row", [(Graph, T), (Dataset, Q)])
def test_freeze_between_batches(factory, row):
    store = factory()

    def source():
        for _ in range(1024):
            yield row
        store.freeze()
        yield type(row)(S, P, Literal("late"), *row[3:])

    with pytest.raises(TypeError, match="frozen"):
        store.addAll(source())
    assert list(store) == [row]
    with pytest.raises(TypeError, match="frozen"):
        store.addAll(iter([row]))


def test_freeze_does_not_rescue_a_stale_iterator_or_detached_view():
    graph = Graph().add(T)
    reader = iter(graph)
    graph.remove(T)
    graph.freeze()
    with pytest.raises(RuntimeError, match="changed"):
        next(reader)
    data = Dataset().addAll([Q])
    view = data.graphs[1]
    data.remove_graph(G)
    data.freeze()
    with pytest.raises(RuntimeError):
        view.freeze()


def test_only_new_frozen_reads_skip_version_checks():
    graph = Graph().add(T)
    before = graph._index.read_version
    assert before is not None
    reader = graph.match(S)
    graph.freeze()
    assert graph._index.read_version is None
    assert list(reader) == [T]
    assert list(graph.match(S)) == [T]
    editable = deepcopy(graph)
    assert editable._index.read_version is not None
    stale = editable.match(S)
    editable.remove(T)
    with pytest.raises(RuntimeError, match="changed"):
        next(stale)


def test_frozen_orderings_and_reads_use_the_same_terms():
    graph = Graph().addAll(Triple(S, P, Literal(i)) for i in range(1100))
    graph.freeze()
    assert list(graph.subjects()) == [S]
    assert list(graph.objects(S, P)) == [Literal(i) for i in range(1100)]
    assert list(graph.match(predicate=P)) == list(graph)
    assert list(graph.subjects(P, Literal(10))) == [S]
    assert list(graph.predicates(S, Literal(20))) == [P]
    assert list(graph.match(S, P, Literal(10))) == [Triple(S, P, Literal(10))]
