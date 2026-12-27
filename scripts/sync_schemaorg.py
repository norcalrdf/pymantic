"""Refresh the offline Schema.org context and property-specific enumeration data."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
from rdflib import RDF, RDFS, Graph, Namespace, URIRef
import requests

SCHEMA = Namespace("http://schema.org/")
DATA = (
    Path(__file__).resolve().parents[1] / "src/pymantic/parsers/_jsonld/data/schemaorg"
)


def enumeration_ranges(graph):
    """Collect members of enumeration classes allowed by each property's range."""
    members = defaultdict(set)
    enums = set(graph.transitive_subjects(RDFS.subClassOf, SCHEMA.Enumeration))
    for cls in enums:
        for member in graph.subjects(RDF.type, cls):
            if isinstance(member, URIRef) and member.startswith(SCHEMA):
                for parent in graph.transitive_objects(cls, RDFS.subClassOf):
                    if parent in enums:
                        members[parent].add(member[len(SCHEMA) :])
    ranges = defaultdict(set)
    for prop, cls in graph.subject_objects(SCHEMA.rangeIncludes):
        if cls in members and prop.startswith(SCHEMA):
            ranges[prop[len(SCHEMA) :]].update(members[cls])
    return {key: sorted(values) for key, values in ranges.items()}


def encode(value):
    """Keep generated release files deterministic and reviewable."""
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def main():
    """Fetch a pinned release and regenerate both packaged files together."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--release", default="30.0", help="Schema.org release directory"
    )
    parser.add_argument(
        "--revision",
        default="c302e440e62f159efed38987b74f716de77ec078",
        help="Upstream schemaorg/schemaorg Git commit",
    )
    args = parser.parse_args()
    base = (
        "https://raw.githubusercontent.com/schemaorg/schemaorg/"
        f"{args.revision}/data/releases/{args.release}/"
    )
    files = {}
    for name in ("schemaorgcontext.jsonld", "schemaorg-current-http.nt"):
        try:
            response = requests.get(base + name, timeout=60)
            response.raise_for_status()
        except requests.RequestException as exc:
            parser.error(f"Cannot fetch {base}{name}: {exc}")
        files[name] = response.content
    context = files["schemaorgcontext.jsonld"]
    if json.loads(context)["@context"]["@vocab"] != str(SCHEMA):
        parser.error("Unexpected Schema.org vocabulary IRI. Review the release.")
    graph = Graph().parse(data=files["schemaorg-current-http.nt"], format="nt")
    ranges = enumeration_ranges(graph)
    if not ranges:
        parser.error("No enumeration ranges found. Check the release vocabulary.")
    output = {"context.jsonld": context, "enumerations.json": encode(ranges)}
    output["release.json"] = encode(
        {
            "source": base,
            "credit": "Schema.org, original context and derived enumeration ranges",
            "terms": "https://schema.org/docs/terms.html",
            "license": "https://creativecommons.org/licenses/by-sa/3.0/",
            "sha256": {
                name: hashlib.sha256(content).hexdigest()
                for name, content in {**files, **output}.items()
            },
        }
    )
    DATA.mkdir(parents=True, exist_ok=True)
    for name, content in output.items():
        (DATA / name).write_bytes(content)
    print(f"Schema.org {args.release}, {len(ranges)} enumeration properties in {DATA}")


if __name__ == "__main__":
    main()
