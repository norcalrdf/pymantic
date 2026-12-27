"""Exercise Resource navigation through a generated museum catalogue."""

import pytest

from pymantic.primitives import (
    RDF,
    BlankNode,
    Dataset,
    Graph,
    Literal,
    Prefix,
    Triple,
)
from pymantic.rdf import List, MetaResource, Resource, register_class

M = Prefix("https://museum.example/")


class Exhibit(Resource):
    prefixes = {"m": M}
    scalars = ("m:title", "m:year", "m:room", "m:route")


class Painting(Exhibit):
    pass


class Gallery(Exhibit):
    pass


@pytest.fixture(autouse=True)
def catalogue_types():
    previous = MetaResource._classes.copy()
    try:
        register_class("m:Painting")(Painting)
        register_class("m:Gallery")(Gallery)
        yield
    finally:
        MetaResource._classes.clear()
        MetaResource._classes.update(previous)


@pytest.fixture(params=["standalone", "default", "named"])
def graph(request):
    if request.param == "standalone":
        return Graph()
    dataset = Dataset()
    dataset.add_graph(Graph(M("catalogue")))
    default, named = dataset.graphs
    selected, other = (
        (default, named) if request.param == "default" else (named, default)
    )
    other.add(Triple(M("hall"), M("title"), Literal("Other gallery", "en")))
    return selected


def test_scalar_fallback_after_edits(graph):
    hall = Gallery.new(graph, M("hall"))
    title = M("title")
    plain = Literal("Water")
    french = Literal("Eau", "fr")
    english = Literal("Water studies", "en")
    assert hall["m:title"] is None
    assert "m:title" not in hall
    for value in (plain, french, english):
        graph.add(Triple(hall.subject, title, value))
    assert hall["m:title"] == english
    assert hall["m:title", "fr"] == french
    assert set(hall["m:title", None]) == {plain, english, french}
    del hall["m:title", "en"]
    assert hall["m:title"] == plain
    assert hall["m:title", "en"] is None
    hall["m:year"] = 1901
    assert hall["m:year"] == Literal(1901)
    hall["m:room"] = M("annex")
    assert hall["m:room"].subject == M("annex")


def test_typed_links_reverse_navigation_and_projection(graph):
    hall = Gallery.new(graph, M("hall"))
    annex = Gallery.new(graph, M("annex"))
    hall["m:contains"] = annex
    expected = {}
    for i in range(64):
        painting = Painting.new(graph, M(f"work/{i}"))
        graph.add(Triple(hall.subject, M("contains"), painting.subject))
        painting["m:title"] = Literal(f"Painting {i}", "en")
        painting["m:year"] = 1900 + i
        graph.add(Triple(painting.subject, M("tag"), Literal("oil")))
        graph.add(Triple(painting.subject, M("tag"), Literal("canvas")))
        expected[painting.subject] = (f"Painting {i}", 1900 + i, {"oil", "canvas"})

    selected = hall.objects_by_type(M("contains"), Painting)
    works = [Resource.classify(graph, subject) for subject in selected]
    assert all(isinstance(work, Painting) for work in works)
    assert set(works) == Painting.in_graph(graph) == set(hall["m:contains", Painting])
    assert set(hall["m:contains"]) == set(works) | {annex}
    for work in works:
        (parent,) = work.object_of("m:contains")
        assert isinstance(parent, Gallery)
        assert parent == hall
        assert list(work.object_of()) == [(hall, M("contains"))]
    assert {
        work.subject: (
            work["m:title"].value,
            int(work["m:year"].value),
            {tag.value for tag in work["m:tag"]},
        )
        for work in works
    } == expected
    graph.remove(Triple(works[0].subject, RDF("type"), M("Painting")))
    assert set(hall["m:contains", Painting]) == set(works[1:])


def test_ordered_route_with_repeated_stops(graph):
    hall = Gallery.new(graph, M("hall"))
    stops = [Painting.new(graph, M(f"work/{i}")) for i in range(16)]
    route = stops[::2] + stops[1::2] + stops[:1]
    tail = RDF("nil")
    for stop in reversed(route):
        cell = BlankNode()
        graph.add(Triple(cell, RDF("first"), stop.subject))
        graph.add(Triple(cell, RDF("rest"), tail))
        tail = cell
    graph.add(Triple(hall.subject, M("route"), tail))
    for _ in range(2):
        visited = list(hall["m:route"].as_(List))
        assert visited == route
        assert all(isinstance(work, Painting) for work in visited)


def inverse_links(graph):
    for link in graph.match(predicate=M("contains")):
        yield Triple(link.object, M("displayedIn"), link.subject)


@pytest.mark.parametrize("collect", [list, tuple])
def test_collect_inverse_links_before_adding_them_across_batches(graph, collect):
    hall = Gallery.new(graph, M("hall"))
    works = [M(f"work/{i}") for i in range(2500)]
    graph.addAll(Triple(hall.subject, M("contains"), work) for work in works)
    with pytest.raises(RuntimeError, match="changed during iteration"):
        graph.addAll(inverse_links(graph))
    assert 0 < len(list(graph.match(predicate=M("displayedIn")))) < len(works)
    graph.addAll(collect(inverse_links(graph)))
    assert set(graph.subjects(M("displayedIn"), hall.subject)) == set(works)
    assert len(graph) == 1 + 2 * len(works)


def test_inherited_location_advances_one_level_per_pass(graph):
    building = Gallery.new(graph, M("building"))
    hall = Gallery.new(graph, M("hall"))
    alcove = Gallery.new(graph, M("alcove"))
    building["m:room"] = M("west")
    building["m:contains"] = hall
    hall["m:contains"] = alcove

    def inherited_locations():
        for parent in Gallery.in_graph(graph):
            room = parent["m:room"]
            if room is None:
                continue
            for child in parent["m:contains"]:
                if child["m:room"] is None:
                    yield Triple(child.subject, M("room"), room.subject)

    graph.addAll(list(inherited_locations()))
    assert hall["m:room"].subject == M("west")
    assert alcove["m:room"] is None
    graph.addAll(list(inherited_locations()))
    assert alcove["m:room"].subject == M("west")
    assert list(inherited_locations()) == []


def test_all_required_types_must_be_present(graph):
    class JointExhibit(Exhibit):
        rdf_classes = (M("Gallery"), M("Painting"))

    work = Painting.new(graph, M("work"))
    assert not work.as_(JointExhibit).is_a()
    assert not JointExhibit.in_graph(graph)
    graph.add(Triple(work.subject, RDF("type"), M("Gallery")))
    assert work.as_(JointExhibit).is_a()
    assert JointExhibit.in_graph(graph) == {work}


def test_scalar_priority_and_multiple_matches(graph):
    hall = Gallery.new(graph, M("hall"))
    title = M("title")
    values = [Literal("plain"), Literal(23), M("annex"), Literal("Sea", "en-GB")]
    for value in values:
        graph.add(Triple(hall.subject, title, value))
        assert hall["m:title"] == value
    assert hall.get_scalar(("m:title", "en")) == values[-1]
    graph.add(Triple(hall.subject, title, Literal("Ocean", "en-US")))
    with pytest.raises(ValueError, match="more than one"):
        hall["m:title"]
    assert set(hall["m:title", None]) == {*values, Literal("Ocean", "en-US")}


def test_copy_erase_and_property_iteration(graph):
    work = Painting.new(graph, M("work"))
    work["m:title"] = "Dunes"
    work["m:year"] = 1990
    expected = set(work)
    duplicate = work.copy(M("print"))
    assert isinstance(duplicate, Painting)
    assert set(duplicate) == expected
    work.erase()
    assert list(work) == []
    assert set(duplicate) == expected


def test_scalar_fallback_ignores_order_and_keeps_ties(graph):
    hall = Gallery.new(graph, M("hall"))
    title = M("title")
    for value in (Literal("East", "en"), M("other"), M("annex"), Literal("plain")):
        graph.add(Triple(hall.subject, title, value))
    assert hall["m:title"] == Literal("East", "en")
    del hall["m:title"]
    with pytest.raises(ValueError, match="more than one"):
        hall["m:title"]
    del hall["m:title"]
    assert hall["m:title"] == Literal("plain")
    assert hall.objects_by_lang(title) == []
    assert hall.objects_by_datatype(title, "") == [Literal("plain")]


def test_label_and_list_membership_after_edits(graph):
    work = Painting.new(graph, M("work"))
    assert str(work) == str(work.subject)
    work["rdfs:label"] = "Untitled"
    assert str(work) == "Untitled"
    assert not List.is_list(work.subject, graph)
    graph.add(Triple(work.subject, RDF("rest"), RDF("nil")))
    assert List.is_list(work.subject, graph)
    assert Resource.in_graph(graph) == set()


def test_incoming_links_respect_a_graphs_custom_match():
    class PublicLinks(Graph):
        def match(self, subject=None, predicate=None, object=None):
            return (
                t
                for t in super().match(subject, predicate, object)
                if t.predicate != M("private")
            )

    graph = PublicLinks()
    work = Resource(graph, M("work"))
    graph.add(Triple(M("gallery"), M("private"), work.subject))
    graph.add(Triple(M("gallery"), M("contains"), work.subject))
    assert list(work.object_of()) == [(Resource(graph, M("gallery")), M("contains"))]


def test_scalar_triple_term_replaces_one_value(graph):
    hall = Gallery.new(graph, M("hall"))
    term = Triple(M("work"), M("title"), Literal("East", "en"))
    hall["m:title"] = "West"
    hall["m:title"] = term
    assert hall["m:title"] == hall.get_scalar("m:title") == term
    assert list(hall["m:title", None]) == [term]
    assert "m:title" in hall
    with pytest.raises(ValueError, match="sequences"):
        hall["m:title"] = [term]
    del hall["m:title"]
    assert "m:title" not in hall


def test_scalar_triple_term_priority(graph):
    hall = Gallery.new(graph, M("hall"))
    term = Triple(M("work"), M("year"), Literal(1980))
    for obj in (Literal(23), term, Literal("East", "en")):
        graph.add(Triple(hall.subject, M("title"), obj))
    assert hall["m:title"] == Literal("East", "en")
    del hall["m:title"]
    assert hall["m:title"] == term
    graph.add(Triple(hall.subject, M("title"), M("annex")))
    with pytest.raises(ValueError, match="more than one"):
        hall["m:title"]
    del hall["m:title"]
    assert hall["m:title"] == Literal(23)


@pytest.mark.parametrize("key", ["m:title", ("m:title", "en")])
def test_language_assignment_replaces_scalar_triple_term(graph, key):
    hall = Gallery.new(graph, M("hall"))
    term = Triple(M("work"), M("year"), Literal(1980))
    graph.add(Triple(hall.subject, M("title"), term))
    hall[key] = Literal("East", "en")
    assert list(hall["m:title", None]) == [Literal("East", "en")]


@pytest.mark.parametrize("qualifier", ["en", M("datatype")])
@pytest.mark.parametrize("wrap", [lambda term: term, lambda term: [term]])
def test_scalar_literal_filter_rejects_triple_term(graph, qualifier, wrap):
    hall = Gallery.new(graph, M("hall"))
    hall["m:title"] = "East"
    with pytest.raises(ValueError, match="Improper value"):
        hall["m:title", qualifier] = wrap(Triple(M("work"), M("year"), Literal(1980)))
    assert hall["m:title"] == Literal("East", "en")
