"""Check that Schema.org compatibility expectations have traceable evidence."""

from datetime import date
import json
from pathlib import Path
import pytest


def baseline():
    path = Path(__file__).with_name("schemaorg") / "baseline.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_baseline_categories():
    cases = baseline()
    assert {case["category"] for case in cases} >= {
        "ordinary",
        "missing context",
        "malformed context",
        "foreign context",
        "unexpected value",
        "text for entity",
        "mixed siblings",
        "multiple scripts",
    }
    assert len({case["name"] for case in cases}) == len(cases)
    for case in cases:
        assert case["base"].startswith("https://")
        assert date.fromisoformat(case["reviewed"])
        if case["category"] == "multiple scripts":
            assert case["input"].count('<script type="application/ld+json">') == 2
        else:
            assert isinstance(case["input"], dict)
        assert case["evidence"] in {"published", "derived", "control"}
        assert case["source"].startswith("https://")
        assert case["observation"]
        assert case["strict"] and case["schema"]
        assert isinstance(case["diagnostics"], list)
    assert any(
        case["evidence"] == "published"
        and case["strict"] != case["schema"]
        and case["diagnostics"]
        for case in cases
    )


@pytest.mark.parametrize("case", baseline(), ids=lambda case: case["name"])
@pytest.mark.parametrize("mode", ["strict", "schema.org"])
def test_validator_baseline(case, mode):
    pytest.importorskip("jiter")
    from pymantic.compare import isomorphic
    from pymantic.parsers import nquads_parser
    from pymantic.parsers._jsonld.parser import JSONLDParser
    from pymantic.parsers._jsonld.schemaorg import schema_context
    from pymantic.parsers._jsonld.source import JSONLDError

    def offline(url, options):
        document = schema_context(url)
        if document is None:
            raise FileNotFoundError(url)
        return {"document": document.value, "documentUrl": url}

    strict = mode == "strict"
    parser = JSONLDParser(mode=mode, document_loader=offline if strict else None)
    expected = case["strict" if strict else "schema"]
    diagnostics = []
    html = case["category"] == "multiple scripts"
    if html:
        pytest.importorskip("selectolax")
    data = case["input"] if html else json.dumps(case["input"], indent=2)
    parse = parser.parse_html if html else parser.parse_string
    kwargs = dict(
        source=case["base"], options={"base": case["base"]}, diagnostics=diagnostics
    )
    if isinstance(expected, str):
        with pytest.raises(JSONLDError) as caught:
            parse(data, **kwargs)
        assert caught.value.code == expected
    else:
        dataset = parse(data, **kwargs)
        assert isomorphic(
            dataset, nquads_parser.parse_string("\n".join(expected) + "\n")
        )
    assert [[d.code, d.location.pointer] for d in diagnostics] == (
        [] if strict else case["diagnostics"]
    )
    for diagnostic in diagnostics:
        at = diagnostic.location
        assert at.name == case["base"]
        token = (
            "CompletedActionStatus"
            if diagnostic.code == "enum-iri"
            else "https://example.org/ctx"
        )
        offset = data.index(json.dumps(token))
        assert at.offset == offset
        assert at.line == data.count("\n", 0, offset) + 1
        assert at.column == offset - data.rfind("\n", 0, offset)


@pytest.mark.parametrize("mode", ["strict", "schema.org"])
def test_no_syntax_repair(mode):
    pytest.importorskip("jiter")
    from pymantic.parsers._jsonld.parser import JSONLDParser
    from pymantic.parsers._jsonld.source import JSONLDError

    for data in ('{"name": "A",}', '{"name":"A","name":"B"}', "{'name':'A'}"):
        with pytest.raises(JSONLDError) as exc:
            JSONLDParser(mode=mode).parse_string(data)
        assert exc.value.code == "loading document failed"
        assert exc.value.location.line == 1


def test_foreign_context_diagnostics_follow_occurrences():
    pytest.importorskip("jiter")
    from pymantic.parsers._jsonld.parser import JSONLDParser

    foreign = "https://elsewhere.example/"
    document = {
        "@context": {"p": {"@id": "urn:p", "@context": foreign}},
        "p": [{"urn:q": "a"}, {"urn:q": "b"}],
        "urn:s": {"@context": foreign, "urn:q": "c"},
    }
    diagnostics = []
    result = JSONLDParser(mode="schema.org").parse_json(
        document, diagnostics=diagnostics
    )
    assert len(result) == 6
    assert [d.location.pointer for d in diagnostics] == [
        "/@context/p/@context",
        "/urn:s/@context",
    ]
