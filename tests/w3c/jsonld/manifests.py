"""Read W3C parser cases with their published URLs and local fixtures."""

from collections.abc import Iterator
from dataclasses import dataclass
import json
from pathlib import Path
from urllib.parse import urldefrag, urljoin

SUITE = Path(__file__).resolve().parent
PARSER_MANIFESTS = ("expand", "toRdf", "remote-doc", "html")

ALGORITHMS = {
    "jld:ExpandTest": "expand",
    "jld:ToRDFTest": "toRdf",
    "jld:CompactTest": "compact",
    "jld:FlattenTest": "flatten",
    "jld:FromRDFTest": "fromRdf",
}
EXCLUSIONS = {
    "compact": "Compaction is outside the parser API.",
    "flatten": "Public flattening is outside the parser API.",
    "fromRdf": "RDF-to-JSON-LD serialization is outside the parser API.",
}


@dataclass
class Case:
    id: str
    sequence_index: int
    name: str
    algorithm: str
    types: tuple[str, ...]
    manifest_base: str
    input_url: str
    input_path: Path
    options: dict
    expected_path: Path | None
    error_code: str | None
    requires: str | None

    @property
    def base(self):
        return self.options.get("base", self.input_url)


def _entries(manifest):
    data = json.loads((SUITE / f"{manifest}-manifest.jsonld").read_text("utf-8"))
    for entry in data["sequence"]:
        (algorithm,) = [ALGORITHMS[t] for t in entry["@type"] if t in ALGORITHMS]
        yield f"{manifest}-manifest{entry['@id']}", algorithm, data["baseIri"], entry


def cases(operation: str) -> Iterator[Case]:
    """Yield applicable cases from a named manifest in upstream order."""
    if operation not in PARSER_MANIFESTS:
        raise ValueError(f"Unknown parser manifest {operation!r}")
    for index, (case_id, algorithm, base, entry) in enumerate(_entries(operation)):
        if algorithm in EXCLUSIONS:
            continue
        yield Case(
            id=case_id,
            sequence_index=index,
            name=entry["name"],
            algorithm=algorithm,
            types=tuple(entry["@type"]),
            manifest_base=base,
            input_url=urljoin(base, entry["input"]),
            input_path=SUITE / urldefrag(entry["input"]).url,
            options=entry.get("option", {}),
            expected_path=SUITE / entry["expect"] if "expect" in entry else None,
            error_code=entry.get("expectErrorCode"),
            requires=entry.get("requires"),
        )


def excluded_cases() -> Iterator[tuple[str, str]]:
    """Yield each out-of-scope identifier with its documented reason."""
    index = json.loads((SUITE / "manifest.jsonld").read_text("utf-8"))
    for filename in index["sequence"]:
        for case_id, algorithm, _, _ in _entries(
            filename.removesuffix("-manifest.jsonld")
        ):
            if algorithm in EXCLUSIONS:
                yield case_id, EXCLUSIONS[algorithm]
