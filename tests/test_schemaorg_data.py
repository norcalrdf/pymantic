"""Check the release data used for offline Schema.org processing."""

import hashlib
from importlib.resources import files
import json

DATA = files("pymantic.parsers._jsonld").joinpath("data").joinpath("schemaorg")


def test_release_integrity():
    release = json.loads((DATA / "release.json").read_bytes())
    for filename in ("context.jsonld", "enumerations.json"):
        digest = hashlib.sha256((DATA / filename).read_bytes()).hexdigest()
        assert digest == release["sha256"][filename]
    context = json.loads((DATA / "context.jsonld").read_bytes())["@context"]
    assert context["@vocab"] == "http://schema.org/"
    assert "@type" not in context["actionStatus"]


def test_enumeration_ranges():
    members = json.loads((DATA / "enumerations.json").read_bytes())
    assert "CompletedActionStatus" in members["actionStatus"]
    assert "CompletedActionStatus" not in members["availability"]
    assert "InStock" in members["availability"]
    assert "name" not in members
