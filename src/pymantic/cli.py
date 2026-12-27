"""Read, check and convert RDF documents from the command line."""

import argparse
from fileinput import FileInput
from lark.exceptions import LarkError, UnexpectedInput, VisitError
import os
from pathlib import Path
import sys

from pymantic import version
from pymantic.compare import Undecidable, isomorphic
from pymantic.parsers import (
    linetrig_parser,
    nquads_parser,
    ntriples_parser,
    turtle_parser,
)
from pymantic.primitives import Dataset, Profile
from pymantic.serializers import (
    IRIREF_FORBIDDEN,
    serialize_linetrig,
    serialize_nquads,
    serialize_ntriples,
    serialize_turtle,
    stable_lines,
)
from pymantic.util import ABSOLUTE_IRI

ALIASES = {
    "ttl": "turtle",
    "nt": "ntriples",
    "nq": "nquads",
    "trig": "linetrig",
    "json": "jsonld",
    "htm": "html",
}
OUTPUTS = ("ntriples", "nquads", "turtle", "linetrig")
INPUTS = (*OUTPUTS, "jsonld", "html", "xhtml")


def _format(name):
    return ALIASES.get(name.lower(), name.lower())


def _arguments(argv):
    parser = argparse.ArgumentParser(prog="pymantic", description=__doc__)
    parser.add_argument("--version", action="version", version=f"pymantic {version}")
    commands = parser.add_subparsers(dest="command", required=True)
    for command, description in (
        ("convert", "Convert RDF to another syntax."),
        ("validate", "Check that a document parses. Success is silent."),
        ("extract", "Extract JSON-LD from HTML or an HTTP(S) URL."),
        ("canonicalize", "Write Pymantic stable N-Quads (distinct from RDFC-1.0)."),
        ("compare", "Compare RDF up to blank node names. Exit 1 if different."),
    ):
        sub = commands.add_parser(command, help=description, description=description)
        if command == "compare":
            sub.add_argument("source", metavar="LEFT")
            sub.add_argument("other", metavar="RIGHT")
        else:
            sub.add_argument(
                "source", nargs="?", default="-", help="file or - for stdin (default)"
            )
        if command != "extract":
            sub.add_argument(
                "--from",
                dest="syntax",
                choices=INPUTS,
                type=_format,
                help="input format (default from filename, .trig means Line-TriG)",
            )
        if command == "canonicalize":
            sub.set_defaults(to="canonicalize")
        if command in ("convert", "extract"):
            sub.add_argument(
                "--pretty",
                action="store_true",
                help="write readable Turtle (implies --to turtle)",
            )
            sub.add_argument(
                "--to",
                choices=OUTPUTS,
                type=_format,
                help="stdout format (default nquads)",
            )
        sub.add_argument("--base", help="absolute base IRI for relative references")
        sub.add_argument(
            "--schema-org",
            action="store_true",
            help="use offline Schema.org compatibility mode for JSON-LD",
        )
    args = parser.parse_args(argv)
    if args.command in ("convert", "extract"):
        if args.pretty and args.to not in (None, "turtle"):
            parser.error("--pretty requires Turtle output")
        args.to = args.to or ("turtle" if args.pretty else "nquads")
    if args.base is not None and (
        not ABSOLUTE_IRI.match(args.base) or not IRIREF_FORBIDDEN.isdisjoint(args.base)
    ):
        parser.error("--base requires an absolute IRI")
    if args.command == "compare" and args.source == args.other == "-":
        parser.error("only one input can be stdin")
    return args


def _jsonld(source, syntax, data, base, schema_org):
    from pymantic.parsers.jsonld import (
        JSONLDParser,
        RemoteContextsDisabledError,
        requests_loader,
    )

    def load_document(url, options):
        # A context can reference the document's own URL, so check the
        # request profile as well as the target.
        if url != source or "requestProfile" in options:
            raise RemoteContextsDisabledError(url)
        if syntax == "url":
            return requests_loader(url, options)
        return {"document": data, "contentType": "application/xhtml+xml"}

    parser = JSONLDParser(mode="schema.org" if schema_org else "strict")
    diagnostics = []
    options = {"base": base} if base else {}
    try:
        if syntax in ("url", "xhtml"):
            options["documentLoader"] = load_document
            return parser.parse_url(source, options=options, diagnostics=diagnostics)
        parse = parser.parse_html if syntax == "html" else parser.parse
        return parse(data, source=source, options=options, diagnostics=diagnostics)
    finally:
        for item in diagnostics:
            print(
                f"{item.location}: {item.code}: {item.reason} ({item.action})",
                file=sys.stderr,
            )


def _read_lines(source, syntax):
    name = "<stdin>" if source == "-" else source
    with FileInput(files=(source,), encoding="utf-8") as lines:
        try:
            if syntax == "nquads":
                return nquads_parser.parse(lines)
            dataset = Dataset()
            ntriples_parser.parse(lines, graph=dataset.graphs[0])
            return dataset
        except UnexpectedInput as exc:
            # Each call to Lark starts at line one in the stream parser.
            exc.line = lines.filelineno()
            raise ValueError(f"{name}: {exc}") from exc
        except UnicodeDecodeError as exc:
            # Text streams decode a block before returning its first line.
            prefix = exc.object[: exc.start].replace(b"\r\n", b"\n")
            line = lines.filelineno() + 1 + prefix.count(b"\n") + prefix.count(b"\r")
            raise ValueError(f"{name}: line {line}: {exc}") from exc
        except ValueError as exc:
            raise ValueError(f"{name}: line {lines.filelineno()}: {exc}") from exc


def _read(source, args, profile=None):
    if args.command == "extract" and source.startswith(("http://", "https://")):
        return _jsonld(source, "url", None, args.base, args.schema_org)
    path = Path(source)
    syntax = _format(path.suffix[1:])
    if args.command == "extract":
        syntax = "xhtml" if syntax == "xhtml" else "html"
    else:
        syntax = args.syntax or syntax
    if syntax not in INPUTS:
        raise ValueError(f"{source}: specify the input format with --from")
    if source == "-" and sys.stdin is None:
        raise ValueError("stdin is closed")
    if syntax in ("ntriples", "nquads"):
        return _read_lines(source, syntax)
    if source == "-":
        data = sys.stdin.buffer.read()
        source = "<stdin>"
        base = args.base or Path.cwd().as_uri().removesuffix("/") + "/"
    else:
        data = path.read_bytes()
        file_url = path.absolute().as_uri()
        base = args.base or file_url
        if syntax in ("html", "xhtml"):
            # A fragment selects a script by ID. Escape literal # in filenames.
            source = file_url
    if syntax in ("jsonld", "html", "xhtml"):
        return _jsonld(source, syntax, data, base, args.schema_org)
    try:
        if syntax == "linetrig":
            return linetrig_parser.parse_string(data)
        dataset = Dataset()
        turtle_parser.parse(data, graph=dataset.graphs[0], base=base, profile=profile)
        return dataset
    except VisitError as exc:
        token = next(exc.obj.scan_values(lambda value: hasattr(value, "line")), None)
        if token is not None:
            source = f"{source}:{token.line}:{token.column}"
        reason = exc.orig_exc
        if exc.rule == "prefixed_name" and isinstance(reason, KeyError):
            reason = f"undefined prefix {reason}"
        raise ValueError(f"{source}: {reason}") from exc
    except (LarkError, ValueError) as exc:
        raise ValueError(f"{source}: {exc}") from exc


def _write(dataset, syntax, profile=None):
    if syntax == "linetrig":
        serialize_linetrig(dataset, sys.stdout)
        return
    graphs = dataset.graphs
    if syntax in ("turtle", "ntriples"):
        if len(graphs) > 1:
            raise ValueError(f"{syntax} cannot represent named graphs")
        if syntax == "turtle":
            serialize_turtle(
                graphs[0], sys.stdout, profile=profile, pretty=profile is not None
            )
        else:
            serialize_ntriples(graphs[0], sys.stdout)
        return
    if any(len(graph) == 0 for graph in graphs[1:]):
        raise ValueError(
            "N-Quads cannot represent empty named graphs. Use convert --to linetrig."
        )
    if syntax == "canonicalize":
        sys.stdout.writelines(stable_lines(dataset))
    else:
        serialize_nquads(dataset, sys.stdout)


def main(argv=None):
    """Run one command and return a shell exit status."""
    args = _arguments(argv)
    try:
        if argv is None and sys.stdin is not None:
            # FileInput uses stdin's existing decoder for "-", even with encoding set.
            sys.stdin.reconfigure(encoding="utf-8", errors="strict")
        profile = Profile() if getattr(args, "pretty", False) else None
        dataset = _read(args.source, args, profile)
        if args.command == "compare":
            return 0 if isomorphic(dataset, _read(args.other, args)) else 1
        if args.command != "validate":
            if sys.stdout is None:
                raise ValueError("stdout is closed")
            if argv is None:
                sys.stdout.reconfigure(encoding="utf-8", errors="strict", newline="\n")
            _write(dataset, args.to, profile)
            sys.stdout.flush()
        return 0
    except BrokenPipeError:
        # Prevent a second failed flush during interpreter shutdown.
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        print("pymantic: output pipe closed", file=sys.stderr)
        return 2
    except (OSError, ValueError, ImportError, Undecidable) as exc:
        print(f"pymantic: {exc}", file=sys.stderr)
        return 2
