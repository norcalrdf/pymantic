"""Inventory and integrity checks for the pinned W3C JSON-LD parser cases."""

from collections import Counter
import json
import pytest

from tests.w3c.jsonld.manifests import SUITE, cases, excluded_cases

# Counted from the upstream manifests independently of the Python case reader.
TOTALS = {
    "compact": 247,
    "expand": 389,
    "flatten": 58,
    "fromRdf": 54,
    "html": 50,
    "remote-doc": 18,
    "toRdf": 468,
}
SUPPORTED = {"expand": 389, "html": 41, "remote-doc": 18, "toRdf": 468}


def test_manifest_coverage():
    index = json.loads((SUITE / "manifest.jsonld").read_text())["sequence"]
    assert set(index) == {f"{name}-manifest.jsonld" for name in TOTALS}
    all_ids = []
    for name, total in TOTALS.items():
        manifest = json.loads((SUITE / f"{name}-manifest.jsonld").read_text())
        assert len(manifest["sequence"]) == total
        all_ids.extend(
            f"{name}-manifest{entry['@id']}" for entry in manifest["sequence"]
        )
    # The upstream expansion manifest lists the very same t0133 entry twice.
    assert {i: n for i, n in Counter(all_ids).items() if n > 1} == {
        "expand-manifest#t0133": 2
    }

    assigned = []
    for name, total in SUPPORTED.items():
        entries = list(cases(name))
        assert len(entries) == total
        assert len({case.sequence_index for case in entries}) == total
        assigned.extend(case.id for case in entries)
    excluded = list(excluded_cases())
    assert all(reason for _, reason in excluded)
    assert Counter(assigned + [case_id for case_id, _ in excluded]) == Counter(all_ids)
    assert Counter(c.algorithm for c in cases("html")) == {"expand": 21, "toRdf": 20}


def test_excluded_manifest_cannot_be_run_as_parser_cases():
    with pytest.raises(ValueError, match="Unknown parser manifest 'compact'"):
        list(cases("compact"))


def test_manifest_metadata():
    remote = {c.id: c for c in cases("remote-doc")}
    redirect = remote["remote-doc-manifest#t0005"]
    assert redirect.options == {
        "httpStatus": 301,
        "redirectTo": "remote-doc/0001-in.jsonld",
    }
    assert redirect.expected_path == SUITE / "remote-doc/0001-out.jsonld"
    multiple = remote["remote-doc-manifest#t0012"]
    assert len(multiple.options["httpLink"]) == 2
    assert multiple.error_code == "multiple context link headers"
    html = next(c for c in cases("html") if c.id == "html-manifest#te003")
    assert (
        html.input_url
        == "https://w3c.github.io/json-ld-api/tests/html/e003-in.html#second"
    )
    assert html.input_path == SUITE / "html/e003-in.html"
    expand = {c.id: c for c in cases("expand")}
    explicit = expand["expand-manifest#t0076"]
    assert explicit.base == "http://example/base/"
    assert (
        expand["expand-manifest#t0001"].base
        == expand["expand-manifest#t0001"].input_url
    )
    assert (
        expand["expand-manifest#t0077"].options["expandContext"]
        == "expand/0077-context.jsonld"
    )
    assert any(c.requires == "GeneralizedRdf" for c in cases("toRdf"))


@pytest.mark.parametrize("operation", SUPPORTED)
def test_manifest_fixtures(operation):
    for case in cases(operation):
        if case.options.get("redirectTo"):
            assert (SUITE / case.options["redirectTo"]).is_file(), case.id
        elif case.id == "remote-doc-manifest#t0008":
            assert not case.input_path.exists()
        else:
            assert case.input_path.is_file(), case.id
        if "expandContext" in case.options:
            assert (SUITE / case.options["expandContext"]).is_file(), case.id
        if "jld:PositiveSyntaxTest" in case.types:
            assert case.error_code is None and case.expected_path is None
        elif case.error_code is None:
            assert case.expected_path.is_file(), case.id
        else:
            assert case.expected_path is None
