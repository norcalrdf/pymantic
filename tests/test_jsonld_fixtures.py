"""Verify JSON-LD conformance input resolution and comparison rules."""

import pytest

from tests.w3c.jsonld.manifests import cases

pytest.importorskip("jiter")

from tests.w3c.jsonld.runner import comparable, prepare  # noqa: E402


def test_manifest_relative_expand_context():
    case = next(c for c in cases("expand") if "expandContext" in c.options)
    doc, state = prepare(case)
    assert doc.name == case.input_url
    assert (
        state.options["expandContext"]
        == case.manifest_base + case.options["expandContext"]
    )


def test_expanded_arrays():
    assert comparable([1, 2]) == comparable([2, 1])
    assert comparable([1, 2]) != comparable([1, 2, 2])
    assert comparable([True]) != comparable([1])
    for key in ("@value", "@list"):
        assert comparable({key: [1, 2]}) != comparable({key: [2, 1]})
    assert comparable({"@value": {"x": [1, 2]}}) != comparable(
        {"@value": {"x": [2, 1]}}
    )
