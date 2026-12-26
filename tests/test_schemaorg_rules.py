"""Exercise the published property-specific Schema.org coercion."""

import pytest

pytest.importorskip("jiter")

from pymantic.parsers._jsonld.schemaorg import (  # noqa: E402
    enumeration_iri,
    schema_context,
)


@pytest.mark.parametrize("scheme", ["http", "https"])
def test_member_must_belong_to_property_range(scheme):
    base = f"{scheme}://schema.org/"
    assert enumeration_iri(base + "availability", "InStock") == base + "InStock"
    assert enumeration_iri(base + "actionStatus", "InStock") is None
    assert enumeration_iri(base + "availability", "instock") is None
    assert enumeration_iri(base + "availability", base + "InStock") is None
    assert enumeration_iri("https://example.org/availability", "InStock") is None


def test_context_aliases_are_exact():
    for url in ("https://schema.org", "http://schema.org/"):
        doc = schema_context(url)
        assert doc.name == url
        assert doc.value["@context"]["@vocab"] == "http://schema.org/"
    for url in ("https://schema.org.evil.test", "http://schema.org/foo"):
        assert schema_context(url) is None


def test_bundled_terms_are_reused_without_sharing_document_state():
    from pymantic.parsers._jsonld.context import Context, process_context
    from pymantic.parsers._jsonld.loading import ParseState
    from pymantic.parsers._jsonld.schemaorg import SchemaOrg

    def resolve(base, context):
        state = ParseState()
        state.schema = SchemaOrg([])
        return process_context(Context(base=base), context, state, ())

    first = resolve("https://first.example/", "https://schema.org")
    changed = resolve(
        "https://second.example/", ["http://schema.org/", {"name": "urn:custom"}]
    )
    last = resolve("https://last.example/", "https://schema.org")
    assert first.terms["name"] is last.terms["name"]
    assert first.terms is not last.terms
    assert last.terms["name"].iri == "http://schema.org/name"
    assert changed.terms["name"].iri == "urn:custom"
    assert last.original_base == last.base == "https://last.example/"
    assert first.base == "https://first.example/"
