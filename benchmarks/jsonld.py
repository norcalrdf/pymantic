"""Compare native parsing and PyLD on the same generated, offline JSON-LD."""

import argparse
import gc
from importlib.util import find_spec, module_from_spec, spec_from_file_location
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from timeit import default_timer, repeat, timeit
import tracemalloc


def measure(action, repetitions):
    """Time without instrumentation and measure Python allocations separately."""
    gc.collect()
    elapsed = median(repeat(action, number=1, repeat=repetitions))
    gc.collect()
    tracemalloc.start()
    try:
        action()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return f"{elapsed * 1000:9.3f} ms {peak / 1024:9.1f} KiB"


def compare_checkout(checkout, graph, repetitions, reverse):
    """Run the previous adapter with the same Python, dependencies and RDF terms."""
    from pymantic.compare import isomorphic
    from pymantic.parsers._jsonld.schemaorg import schema_context
    from pymantic.parsers.jsonld import JSONLDParser

    path = checkout / "src/pymantic/parsers/jsonld.py"
    if not path.is_file():
        raise SystemExit(f"No JSON-LD adapter at {path}")
    spec = spec_from_file_location("pymantic.parsers._baseline", path)
    old = module_from_spec(spec)
    spec.loader.exec_module(old)
    url = "https://schema.org"
    context = schema_context(url).value

    def offline(request, options):
        if request != url:
            raise ValueError(f"Unexpected context {request}")
        return {"documentUrl": url, "document": context, "contextUrl": None}

    previous = old.PyLDLoader(document_loader=offline)
    strict = JSONLDParser(document_loader=offline)
    schema = JSONLDParser(mode="schema.org")
    inline = {"@vocab": "http://schema.org/"}
    small = {"@context": inline, **graph[0]}
    cases = [
        ("small", small, strict),
        ("graph", {"@context": inline, "@graph": graph}, strict),
        (
            "lists",
            {
                "@id": "urn:list",
                "urn:items": {"@list": list(range(min(100, len(graph))))},
            },
            strict,
        ),
        ("schema", {**small, "@context": url}, schema),
        ("schema graph", {"@context": url, "@graph": graph}, schema),
    ]
    timings = {}
    first = json.dumps({**small, "@context": url}).encode()
    results = []
    times = [0, 0]
    for index in ((1, 0) if reverse else (0, 1)):
        start = default_timer()
        result = (
            schema.parse_string(first)
            if index
            else previous.parse_json(json.loads(first))
        )
        times[index] = (default_timer() - start) * 1000
        results.append(result)
    if not isomorphic(*results):
        raise SystemExit("Different first-use datasets")
    timings["schema first bytes"] = times
    for label, tree, parser in cases:
        data = json.dumps(tree).encode()
        expected = previous.parse_json(tree)
        for stage, before, after in (
            (
                "decoded",
                lambda: previous.parse_json(tree),
                lambda: parser.parse_json(tree),
            ),
            (
                "bytes",
                lambda: previous.parse_json(json.loads(data)),
                lambda: parser.parse_string(data),
            ),
        ):
            if not all(isomorphic(expected, action()) for action in (before, after)):
                raise SystemExit(f"Different datasets for {label} {stage}")
            samples = [[], []]
            count = max(
                1,
                min(
                    100,
                    int(
                        0.01
                        / max(timeit(action, number=1) for action in (before, after))
                    ),
                ),
            )
            for i in range(repetitions):
                for index in ((0, 1) if (i + reverse) % 2 == 0 else (1, 0)):
                    elapsed = timeit((before, after)[index], number=count)
                    samples[index].append(elapsed * 1000 / count)
            timings[f"{label} {stage} ({len(expected)} equivalent quads)"] = list(
                map(median, samples)
            )
    if find_spec("selectolax") is None:
        return timings
    scripts = [
        f'<script type="application/ld+json">{json.dumps({**small, "@id": f"urn:p:{i}"})}</script>'
        for i in range(5)
    ]
    page = "<html><head>" + "".join(scripts) + "</head></html>"
    if len(strict.parse_html(page)) != 10:
        raise SystemExit("Expected 10 quads across five HTML scripts")
    timings["HTML (five scripts)"] = [
        None,
        1000
        * median(repeat(lambda: strict.parse_html(page), number=1, repeat=repetitions)),
    ]
    return timings


def compare_runs(args):
    """Alternate the initial parser in fresh interpreters and summarize paired trials."""
    from importlib.metadata import version

    runs = []
    for index in range(args.runs):
        command = [
            sys.executable,
            __file__,
            "--baseline",
            str(args.baseline),
            "--nodes",
            str(args.nodes),
            "--repeat",
            str(args.repeat),
            "--sample",
            str(index % 2),
        ]
        runs.append(json.loads(subprocess.check_output(command)))
    print(
        f"{platform.system()} {platform.machine()}, Python {platform.python_version()}, jiter {version('jiter')}, PyLD {version('pyld')}"
    )
    if find_spec("selectolax") is None:
        print("HTML skipped. Install pymantic[html] to measure script extraction.")
    else:
        print(f"Selectolax {version('selectolax')}")
    print(
        f"{args.runs} processes, {args.repeat} paired samples each, median ms/document"
    )
    for label in runs[0]:
        native = median(run[label][1] for run in runs)
        if runs[0][label][0] is None:
            print(f"{label:40} native {native:.4f}")
            continue
        old = median(run[label][0] for run in runs)
        ratios = [run[label][0] / run[label][1] for run in runs]
        print(
            f"{label:40} old {old:9.4f} native {native:9.4f}  {median(ratios):.2f}x [{min(ratios):.2f}, {max(ratios):.2f}]"
        )


def main():
    """Check graph equivalence before reporting comparative measurements."""
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--nodes", type=int, default=1000, help="number of people")
    cli.add_argument("--repeat", type=int, default=5, help="samples per median")
    cli.add_argument(
        "--baseline",
        type=Path,
        help="trusted checkout of the previous PyLD adapter for paired measurements",
    )
    cli.add_argument(
        "--runs", type=int, default=1, help="fresh processes for --baseline"
    )
    cli.add_argument("--sample", type=int, choices=(0, 1), help=argparse.SUPPRESS)
    args = cli.parse_args()
    if min(args.nodes, args.repeat, args.runs) < 1:
        cli.error("--nodes, --runs and --repeat must be positive")
    if args.baseline and args.sample is None:
        return compare_runs(args)
    try:
        from pyld import jsonld

        from pymantic.compare import isomorphic
        from pymantic.parsers import nquads_parser
        from pymantic.parsers._jsonld.expand import expand
        from pymantic.parsers._jsonld.loading import ParseState
        from pymantic.parsers._jsonld.parser import JSONLDParser
        from pymantic.parsers._jsonld.source import JSONLDError, decode
    except ImportError as exc:
        cli.error(f"Install pymantic[jsonld] and PyLD for this comparison ({exc})")

    graph = [
        {"@id": f"urn:p:{i}", "@type": "Person", "name": f"Name {i}"}
        for i in range(args.nodes)
    ]
    if args.baseline:
        print(
            json.dumps(compare_checkout(args.baseline, graph, args.repeat, args.sample))
        )
        return
    tree = {"@context": {"@vocab": "http://schema.org/"}, "@graph": graph}
    data = json.dumps(tree).encode()
    doc = decode(data)
    parser = JSONLDParser()
    nq = jsonld.to_rdf(tree, options={"format": "application/n-quads"})
    native = parser.parse_string(data)
    if not isomorphic(native, nquads_parser.parse_string(nq)):
        cli.error("The two parsers produced different datasets")
    print(f"{len(native)} equivalent quads, {len(data)} input bytes")
    bad = json.dumps({**tree, "@graph": [*graph, {"@id": 42}]}).encode()

    def located_error():
        try:
            parser.parse_string(bad)
        except JSONLDError as error:
            if error.location.pointer == f"/@graph/{args.nodes}/@id":
                return
            raise
        raise AssertionError("Expected invalid @id")

    for label, action in (
        ("native decode", lambda: decode(data)),
        ("stdlib decode", lambda: json.loads(data)),
        ("native expand", lambda: expand(doc, ParseState())),
        ("PyLD expand", lambda: jsonld.expand(tree)),
        ("native total", lambda: parser.parse_string(data)),
        ("PyLD total", lambda: jsonld.to_rdf(json.loads(data))),
        ("native located error", located_error),
    ):
        print(f"{label:22} {measure(action, args.repeat)}")


if __name__ == "__main__":
    main()
