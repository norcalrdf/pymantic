"""Write pymantic graphs and datasets as N-Triples, N-Quads and Turtle."""

from collections import OrderedDict
from io import StringIO
import re

from pymantic.util import strips_to_relative_reference


def validate_language(language):
    """Reject language tags that cannot be emitted as an RDF LANGTAG."""
    if not re.fullmatch(r"[A-Za-z]+(?:-[A-Za-z0-9]+)*", language):
        raise ValueError("Invalid RDF language tag")


# Escapes required by canonical N-Triples
# (https://www.w3.org/TR/rdf12-n-triples/#canonical-ntriples): these seven
# characters use ECHAR, the other C0 controls, DEL and code points that are
# not XML 1.1 Chars use \\u with uppercase hex, and everything else is
# written raw.
NT_ECHAR = {
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
    '"': '\\"',
    "\\": "\\\\",
}


# Every character nt_escape changes: those in NT_ECHAR, and as \\u the other
# C0 controls, DEL, surrogates and the non-characters U+FFFE and U+FFFF.
NT_ESCAPED_RE = re.compile('[\x00-\x1f\x7f"\\\\\ud800-\udfff\ufffe\uffff]')


def nt_escape_char(match):
    """Return the N-Triples escape for one character matched by NT_ESCAPED_RE."""
    char = match.group()
    return NT_ECHAR.get(char) or "\\u%04X" % ord(char)


def nt_escape(node_string):
    """Escape a string for canonical N-Triples and N-Quads output."""
    return NT_ESCAPED_RE.sub(nt_escape_char, node_string)


def stable_lines(graph_or_dataset):
    """Return the sorted N-Triples or N-Quads lines of a graph or dataset.

    Blank nodes are named by :func:`pymantic.compare.canonical_labels`, so
    the same content always gives the same lines whatever the labels and
    order it was built with. See :doc:`/graph-comparison`.
    """
    from pymantic.compare import canonical_labels
    from pymantic.primitives import Dataset, Graph

    labels = canonical_labels(graph_or_dataset)

    def term(node):
        if node.interfaceName == "BlankNode":
            return "_:" + labels[node]
        if node.interfaceName == "Triple":
            return "<<( %s %s %s )>>" % tuple(map(term, node))
        return node.toNT()

    # A quad in the default graph is written as a triple. A Dataset or Graph
    # is read through mapped_quads or mapped_triples, which build no Quad or
    # Triple per line; any other iterable is read item by item.
    if isinstance(graph_or_dataset, Dataset):
        lines = [
            f"{s} {p} {o} .\n" if g is None else f"{s} {p} {o} {g} .\n"
            for s, p, o, g in graph_or_dataset.mapped_quads(term)
        ]
    elif isinstance(graph_or_dataset, Graph):
        lines = [
            f"{s} {p} {o} .\n" for s, p, o in graph_or_dataset.mapped_triples(term)
        ]
    else:
        lines = []
        for item in graph_or_dataset:
            graph = "" if len(item) == 3 or item[3] is None else " " + term(item[3])
            lines.append(f"{term(item[0])} {term(item[1])} {term(item[2])}{graph} .\n")
    return sorted(lines)


def _nt_line(subject, predicate, object, graph=None):
    """Write a default-graph quad in the same form as a triple."""
    suffix = "" if graph is None else f" {graph.toNT()}"
    return f"{subject.toNT()} {predicate.toNT()} {object.toNT()}{suffix} .\n"


def _write_lines(source, f, stable):
    from pymantic.primitives import Dataset, Graph

    if stable:
        f.writelines(stable_lines(source))
    elif type(source) in (Graph, Dataset):
        for row in source._term_rows():
            f.write(_nt_line(*row))
    else:
        # Respect custom iteration and stringification for other sources.
        for statement in source:
            f.write(str(statement))


def serialize_ntriples(graph, f, stable=False):
    """Serialize a graph to f as N-Triples, in graph order.

    With ``stable``, blank nodes get content-derived labels and the lines
    are sorted, so the same graph always produces the same bytes; this
    raises :class:`pymantic.compare.Undecidable` for a graph whose blank
    nodes cannot be told apart within the work budget.
    """
    _write_lines(graph, f, stable)


def serialize_nquads(dataset, f, stable=False):
    """Serialize a dataset to f as N-Quads, in dataset order.

    ``stable`` works as for :func:`serialize_ntriples`.
    """
    _write_lines(dataset, f, stable)


def serialize_linetrig(dataset, f):
    """Serialize some dataset to f as Line-TriG.

    Line-TriG is the line-oriented TriG profile defined in
    :doc:`/line-trig`. The output has default graph triples first, then each
    named graph's triples, then ``G { }`` for each empty named graph.
    """
    from pymantic.primitives import Graph

    empty = []
    # Dataset.graphs lists the default graph first.
    for graph in dataset.graphs:
        if graph.uri is None:
            start, end = "", " .\n"
        elif len(graph) == 0:
            empty.append(graph.uri)
            continue
        else:
            start, end = graph.uri.toNT() + " { ", " . }\n"
        rows = graph._term_rows() if type(graph) is Graph else graph
        for s, p, o in rows:
            f.write(f"{start}{s.toNT()} {p.toNT()} {o.toNT()}{end}")
    for name in empty:
        f.write(name.toNT() + " { }\n")


def default_bnode_name_generator():
    """Yield blank node labels ``_:b0``, ``_:b1``, ... for default output."""
    i = 0
    while True:
        yield "_:b" + str(i)
        i += 1


# Character classes from the Turtle 1.1 grammar
# (https://www.w3.org/TR/turtle/#sec-grammar-grammar), used to check that an
# escaped local name is a valid PN_LOCAL.
PN_CHARS_BASE = (
    "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u02ff\u0370-\u037d\u037f-\u1fff"
    "\u200c-\u200d\u2070-\u218f\u2c00-\u2fef\u3001-\ud7ff\uf900-\ufdcf"
    "\ufdf0-\ufffd\U00010000-\U000effff"
)
PN_CHARS_U = PN_CHARS_BASE + "_"
PN_CHARS = PN_CHARS_U + "\\-0-9\u00b7\u0300-\u036f\u203f-\u2040"
PN_PREFIX_RE = re.compile(
    "[" + PN_CHARS_BASE + "](?:[" + PN_CHARS + ".]*[" + PN_CHARS + "])?"
)
TURTLE_NATIVE_LITERALS = {
    "http://www.w3.org/2001/XMLSchema#" + datatype: re.compile(pattern)
    for datatype, pattern in {
        "integer": r"[+-]?[0-9]+",
        "decimal": r"[+-]?[0-9]*\.[0-9]+",
        "double": r"[+-]?(?:[0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)[eE][+-]?[0-9]+",
        "boolean": r"true|false",
    }.items()
}
PN_LOCAL_ESC_CHARS = "_~.-!$&'()*+,;=/?#@%"
PLX = "(?:%[0-9A-Fa-f]{2}|\\\\[" + re.escape(PN_LOCAL_ESC_CHARS) + "])"
PN_LOCAL_RE = re.compile(
    "(?:[" + PN_CHARS_U + ":0-9]|" + PLX + ")"
    "(?:(?:[" + PN_CHARS + ".:]|" + PLX + ")*(?:[" + PN_CHARS + ":]|" + PLX + "))?"
)


def escape_prefix_local(name):
    """Escape the local part of a prefixed name so it is a valid PN_LOCAL.

    ``name`` is ``prefix:local``. Returns None when the local part cannot be
    expressed as a prefixed name even with escapes, in which case the
    caller should fall back to the full <IRI> form.
    """
    prefix, colon, local = name.partition(":")
    if prefix and not PN_PREFIX_RE.fullmatch(prefix):
        raise ValueError("Invalid Turtle prefix name")
    escaped = ""
    last = len(local) - 1
    for i, char in enumerate(local):
        # "_" and "-" are plain PN_CHARS, and "." is allowed inside a local
        # name, so only escape them where the grammar forbids them raw.
        if char == "_" or (char == "-" and i != 0) or (char == "." and 0 < i < last):
            escaped += char
        elif char in PN_LOCAL_ESC_CHARS:
            escaped += "\\" + char
        else:
            escaped += char
    if escaped and not PN_LOCAL_RE.fullmatch(escaped):
        return None
    return "".join((prefix, colon, escaped))


# Characters the Turtle and N-Triples IRIREF production forbids raw inside
# < and >: U+0000-U+0020 and <>"{}|^`\ . Everything else, including
# non-ASCII, is legal.
IRIREF_FORBIDDEN = set(map(chr, range(0x21))) | set('<>"{}|^`\\')


def iri_escape(iri):
    """Escape an IRI for writing between < and > in Turtle, N-Triples or N-Quads.

    The characters the IRIREF production forbids are percent-encoded as
    UTF-8 bytes; everything else, including % and non-ASCII, is written as
    it is, so two valid IRIs never produce the same text.

    Percent-encoding rather than UCHAR escapes, because Turtle forbids
    those characters in an IRI even when escaped. A term holding one is not
    a valid IRI to begin with, and is written as the valid IRI its
    percent-encoding gives.
    """
    if IRIREF_FORBIDDEN.isdisjoint(iri):
        return iri
    return "".join(
        (
            "".join("%%%02X" % byte for byte in char.encode("utf-8"))
            if char in IRIREF_FORBIDDEN
            else char
        )
        for char in iri
    )


def turtle_string_escapes():
    """Return the :meth:`str.translate` table for Turtle string literals.

    It maps each character with an ECHAR escape to that escape, except the
    apostrophe, which needs none inside the double-quoted strings
    :func:`turtle_string_escape` writes.
    """
    from pymantic.util import ECHAR_MAP

    return {ord(char): escape for char, escape in ECHAR_MAP.items() if char != "'"}


TURTLE_STRING_ESCAPES = turtle_string_escapes()


def turtle_string_escape(string):
    """Return a string as a double-quoted Turtle string literal."""
    # Single pass, so a backslash inserted by one escape is never escaped
    # again.
    return '"' + string.translate(TURTLE_STRING_ESCAPES) + '"'


def turtle_repr(
    node, profile, name_map, bnode_name_maker, base=None, used_prefixes=None
):
    """Return the Turtle representation of a node in an RDF graph.

    When ``used_prefixes`` is a set, the prefix of every prefixed name
    written is added to it; an IRI that falls back to ``<...>`` adds
    nothing.
    """
    if node.interfaceName == "NamedNode":
        name = profile.prefixes.shrink(node)
        if name != node:
            name = escape_prefix_local(name)
        if name is None or name == node:
            iri = str(node)
            if base and strips_to_relative_reference(base, iri):
                iri = ("#" if base.endswith("#") else "") + iri[len(base) :]
            name = f"<{iri_escape(iri)}>"
        elif used_prefixes is not None:
            used_prefixes.add(name.partition(":")[0])
    elif node.interfaceName == "BlankNode":
        if node in name_map:
            name = name_map[node]
        else:
            name = next(bnode_name_maker)
            name_map[node] = name
    elif node.interfaceName == "Literal":
        # A document may bind the xsd prefix to anything, so the datatype is
        # compared with the fixed IRI, never with the profile's xsd:string.
        from pymantic.primitives import XSD_STRING

        if node.language:
            # A language-tagged string is written with its tag alone; its
            # rdf:langString datatype is implicit.
            validate_language(node.language)
            name = turtle_string_escape(node.value) + "@" + node.language
            if node.direction:
                name += "--" + node.direction
        elif node.datatype == XSD_STRING:
            # Simple string.
            name = turtle_string_escape(node.value)
        elif node.datatype in TURTLE_NATIVE_LITERALS and TURTLE_NATIVE_LITERALS[
            node.datatype
        ].fullmatch(node.value):
            name = node.value
        else:
            # Unrecognized data-type.
            name = turtle_string_escape(node.value)
            name += "^^" + turtle_repr(
                node.datatype, profile, None, None, used_prefixes=used_prefixes
            )
    elif node.interfaceName == "Triple":
        name = (
            "<<( "
            + " ".join(
                turtle_repr(
                    part,
                    profile,
                    name_map,
                    bnode_name_maker,
                    base,
                    used_prefixes=used_prefixes,
                )
                for part in node
            )
            + " )>>"
        )
    return name


def turtle_sorted_names(nodes, name_maker, tie_break=None):
    """Return (name, node) pairs for nodes, sorted by Turtle name.

    ``tie_break`` maps a node to a secondary key for nodes with the same
    name, such as two list heads that are both written ``(1)``.
    """
    pairs = ((name_maker(node), node) for node in nodes)
    if tie_break is None:
        return sorted(pairs, key=lambda p: p[0])
    return sorted(pairs, key=lambda p: (p[0], tie_break(p[1])))


# Deepest [ ... ] and ( ... ) nesting Turtle writes. Planning and rendering an
# inline blank node or a collection each recurse once per level (about three
# frames per level when rendering), and pymantic's own Turtle parser recurses
# about six frames per level and fails near 160 levels under Python's default
# limit of 1000, so a node or list head past this depth keeps its label and
# its own block. Measured, not guessed: 32 levels cost about 100 frames to
# write and 200 to read back.
MAX_INLINE_DEPTH = 32

RDF_FIRST = "http://www.w3.org/1999/02/22-rdf-syntax-ns#first"
RDF_REST = "http://www.w3.org/1999/02/22-rdf-syntax-ns#rest"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
RDF_NIL = "http://www.w3.org/1999/02/22-rdf-syntax-ns#nil"


def list_cell_shape(graph, node):
    """Return (first, rest, has_other_predicates) if node is an RDF list cell.

    A list cell is a blank node with exactly one rdf:first and one rdf:rest;
    for anything else the result is None.
    """
    if getattr(node, "interfaceName", None) != "BlankNode":
        return None
    firsts, rests, others = [], [], False
    for predicate, object in graph.predicate_objects(node):
        if predicate == RDF_FIRST:
            firsts.append(object)
        elif predicate == RDF_REST:
            rests.append(object)
        else:
            others = True
    if len(firsts) != 1 or len(rests) != 1:
        return None
    return firsts[0], rests[0], others


def plan_collections(graph, references):
    """Decide which blank nodes to write with Turtle's ( ... ) syntax.

    Returns (inline, as_subject, consumed). ``inline`` maps a list head that
    is the object of exactly one triple and has no other predicates to its
    members; ``as_subject`` maps a list head that is the object of no triple
    but has other predicates to its members, for ``( ... ) p o .``
    statements; ``consumed`` holds every list cell whose rdf:first/rdf:rest
    triples the collection syntax will express, so they are not written as
    subjects of their own. A node only qualifies when the whole chain from it
    to rdf:nil is made of blank nodes with exactly one rdf:first, exactly one
    rdf:rest, nothing else, and (past the head) exactly one reference; any
    other shape is written as ordinary triples so no information is lost.
    ``references`` counts the triples each node is the object of.
    """
    # A node that is not a subject has no rdf:first, so it is no cell.
    shapes = {node: list_cell_shape(graph, node) for node in graph.subjects()}

    inline, as_subject, consumed = {}, {}, set()
    for node in shapes:
        shape = shapes[node]
        if shape is None:
            continue
        _, _, has_others = shape
        if references[node] == 1:
            (predicate,) = graph.predicates(object=node)
            if predicate == RDF_REST:
                (subject,) = graph.subjects(object=node)
                if shapes.get(subject):
                    # A cell inside another chain; its head decides.
                    continue
            if has_others:
                continue
            target = inline
        elif references[node] == 0 and has_others:
            target = as_subject
        else:
            continue
        members, cells = [], []
        current = node
        while current != RDF_NIL:
            shape = shapes.get(current)
            if shape is None or current in cells:
                break
            first, rest, has_others = shape
            if current is not node and (references[current] != 1 or has_others):
                break
            cells.append(current)
            members.append(first)
            current = rest
        else:
            target[node] = members
            consumed.update(cells if target is inline else cells[1:])
    return inline, as_subject, consumed


def list_cells(graph, head):
    """Yield the cells of a list that :func:`plan_collections` accepted.

    The walk starts at ``head`` and follows rdf:rest to rdf:nil.
    """
    node = head
    while node != RDF_NIL:
        yield node
        (node,) = graph.objects(node, RDF_REST)


def inline_candidates(graph, references, inline, as_subject, consumed):
    """Return the blank nodes that may be written as [ ... ].

    Such a node is the object of exactly one triple (``references`` as for
    :func:`plan_collections`), takes no part in a collection (``inline``,
    ``as_subject`` and ``consumed`` are from :func:`plan_collections`), and
    has no rdf:first or rdf:rest of its own.
    """
    candidates = set()
    for node, count in references.items():
        if count != 1 or getattr(node, "interfaceName", None) != "BlankNode":
            continue
        if node in inline or node in as_subject or node in consumed:
            continue
        if any(p in (RDF_FIRST, RDF_REST) for p in graph.predicates(subject=node)):
            continue
        candidates.add(node)
    return candidates


class _InlinePlanner:
    """The walk behind :func:`plan_inline_blank_nodes`.

    It walks one graph from its subjects. The walk is recursive per nesting
    level and shares what it has already decided across every subject it
    starts from, so this object holds that state for the length of one plan.
    """

    def __init__(self, graph, inline, as_subject, candidates):
        self.graph = graph
        self.inline = inline
        self.as_subject = as_subject
        self.candidates = candidates
        self.decided = set()
        self.inlined = set()
        self.heads_seen = set()
        self.labelled_heads = set()
        # Candidates and list heads met past MAX_INLINE_DEPTH; each becomes a
        # labelled subject once the walk that met it has unwound, so the stack
        # never grows with the length of a chain.
        self.too_deep = []

    def visit(self, node, depth):
        if node in self.inline:
            # A list containing itself is only written once.
            if node in self.heads_seen:
                return
            if depth > MAX_INLINE_DEPTH:
                self.too_deep.append(node)
                return
            self.heads_seen.add(node)
            for member in self.inline[node]:
                self.visit(member, depth + 1)
        elif node in self.candidates and node not in self.decided:
            if depth > MAX_INLINE_DEPTH:
                self.too_deep.append(node)
                return
            self.decided.add(node)
            self.inlined.add(node)
            self.walk(node, depth)

    def walk(self, subject, depth):
        if subject in self.as_subject:
            # The "(" that opens subject's own collection is one level of
            # nesting in its own right, on top of the depth subject itself
            # was reached at, so members are one level deeper than an
            # ordinary predicate's objects below.
            for member in self.as_subject[subject]:
                self.visit(member, depth + 2)
        for predicate, object in self.graph.predicate_objects(subject):
            if subject in self.as_subject and predicate in (RDF_FIRST, RDF_REST):
                continue
            self.visit(object, depth + 1)

    def walk_as_subject(self, node):
        pending = [node]
        while pending:
            subject = pending.pop()
            if subject in self.decided:
                continue
            self.decided.add(subject)
            if subject in self.inline:
                self.labelled_heads.add(subject)
                for cell in list_cells(self.graph, subject):
                    self.walk(cell, 0)
            else:
                self.walk(subject, 0)
            pending.extend(self.too_deep)
            self.too_deep.clear()


def plan_inline_blank_nodes(
    graph, references, inline, as_subject, consumed, rank, blank_nodes=True
):
    """Plan Turtle's [ ... ] blank nodes and its too-deep ( ... ) lists.

    This decides which blank nodes to write with [ ... ], and which
    collections are nested too deep to write with ( ... ).

    A blank node qualifies when it is the object of exactly one triple
    (``references`` as for :func:`plan_collections`), takes no part in a
    collection (``inline``, ``as_subject`` and ``consumed`` are from
    :func:`plan_collections`) and has no rdf:first or rdf:rest of its own.
    It is written where its one reference is, so that reference must
    itself be written: walking the objects of every other subject, through
    collections, claims each qualifying node the walk meets and then walks
    on from it. A qualifying node the walk never reaches is in a cycle whose
    members are referenced only from within the cycle. The lowest-ranked
    such node keeps its label and is written as a subject, and the walk
    resumes from it so the rest of the cycle is inlined beneath it; ``rank``
    is the canonical blank node order, which makes that choice stable.

    Each [ and each ( counts one level of depth. A qualifying node or an
    ``inline`` list head the walk meets more than ``MAX_INLINE_DEPTH`` levels
    down likewise keeps its label, and the walk resumes from it at depth
    zero; such a head and its cells are written as ordinary subjects with
    their rdf:first and rdf:rest triples. With ``blank_nodes`` False no
    blank node is inlined and only collection depth is planned, as default
    (non-stable) output needs. Returns (nodes to inline, list heads to write
    with labels).
    """
    candidates = (
        inline_candidates(graph, references, inline, as_subject, consumed)
        if blank_nodes
        else set()
    )
    planner = _InlinePlanner(graph, inline, as_subject, candidates)
    for subject in graph.subjects():
        if subject not in candidates and subject not in consumed:
            planner.walk_as_subject(subject)
    for node in sorted(candidates, key=rank):
        if node not in planner.decided:
            planner.walk_as_subject(node)
    return planner.inlined, planner.labelled_heads


# Turtle layout. A subject block lines its predicates up after the subject
# while the subject is at most MAX_ALIGNED_SUBJECT columns wide; a wider or
# multi-line subject goes on a line of its own and its predicates are
# indented INDENT. A multi-line [ ... ] or ( ... ) puts its contents INDENT
# columns in from the line it opens on and its closing bracket back at that
# line's indentation, so indentation grows with nesting depth alone, never
# with the length of the names or literals written before it.
MAX_ALIGNED_SUBJECT = 40
INDENT = 4


def indented(text, column):
    """Shift the continuation lines of a multi-line object to ``column``.

    Those lines carry their own indentation relative to the line the object
    starts on; ``column`` is that line's indentation.
    """
    return text.replace("\n", "\n" + " " * column)


def object_list(object_names, indent, column):
    """Return the objects of one predicate as Turtle text.

    They are written after the predicate on a line indented ``indent``.
    One-line objects go one per line at ``column``; if any object spans
    lines they are joined with ", " instead, so each opens where the one
    before it closed and every body sits INDENT in from ``indent``.
    """
    if any("\n" in name for name in object_names):
        return ", ".join(indented(name, indent) for name in object_names)
    return (",\n" + " " * column).join(object_names)


def _triple_term_blank_nodes(objects):
    """Collect blank nodes nested at any depth in triple terms among the objects."""
    found = set()
    pending = [o for o in objects if o.interfaceName == "Triple"]
    while pending:
        for part in pending.pop():
            if part.interfaceName == "BlankNode":
                found.add(part)
            elif part.interfaceName == "Triple":
                pending.append(part)
    return found


class _TurtleWriter:
    """The state of writing one graph to a stream as Turtle.

    The parts of the output share state: blank node labels are handed out
    as nodes are first named, and an inline collection is written once, at
    its one reference, after which it is only named. This object holds that
    state for the length of one serialization.
    """

    pretty = False

    def __init__(self, graph, f, base, profile, bnode_name_generator, stable):
        self.graph = graph
        self.f = f
        self.base = base
        self.profile = profile
        self.stable = stable
        self.out = f
        self.used_prefixes = None
        self.name_map = OrderedDict()
        # Every term's written name, so a term named again, such as a
        # predicate on many subjects, is not shrunk and escaped again.
        self.names = {}
        self.bnode_name_maker = bnode_name_generator()
        self.blank_order = {}
        if stable or self.pretty:
            # These layouts declare only the prefixes they use, which are
            # not known until the statements are written, so those go to a
            # buffer first.
            self.out = StringIO()
            self.used_prefixes = set()
        if stable:
            from pymantic.compare import canonical_labels_and_order

            # Blank nodes take their canonical labels, and blank_order ranks
            # them for sorting.
            labels, self.blank_order = canonical_labels_and_order(graph)
            self.name_map.update((node, "_:" + label) for node, label in labels.items())
        # How many triples have each node as their object, which both
        # planners need; counted once here.
        references = graph.object_counts()
        # Turtle cannot write [ ... ] or ( ... ) inside a triple term, so a
        # blank node in one is always named by its label there. Counting it
        # as referenced twice more keeps the planners from writing it inline,
        # as a collection or as an unlabelled [] subject anywhere else, which
        # would lose its link to that label.
        for node in _triple_term_blank_nodes(references):
            references[node] += 2
        if self.pretty:
            self.references = references
        self.inline, self.as_subject, self.consumed = plan_collections(
            graph, references
        )
        self.inlined, labelled_heads = plan_inline_blank_nodes(
            graph,
            references,
            self.inline,
            self.as_subject,
            self.consumed,
            self.blank_rank,
            blank_nodes=stable or self.pretty,
        )
        # A list nested past MAX_INLINE_DEPTH is written as rdf:first/rdf:rest
        # triples from a labelled head, so its cells are subjects again.
        for head in labelled_heads:
            del self.inline[head]
            self.consumed.difference_update(list_cells(graph, head))
        self.rendered = set()

    def write(self):
        if self.used_prefixes is None:
            self.write_directives()

        subjects = [
            s
            for s in self.graph.subjects()
            if s not in self.consumed and s not in self.inlined
        ]
        tie_break = self.blank_rank if self.stable else None
        for subject_name, subject in turtle_sorted_names(
            subjects, self.subject_repr, tie_break
        ):
            skip = (RDF_FIRST, RDF_REST) if subject in self.as_subject else ()
            self.write_block(subject_name, self.block_predicates(subject, skip))

        # A list whose only reference is from inside itself was never reached
        # from a subject block; write its cells as ordinary triples.
        heads = sorted(self.inline, key=self.blank_rank) if self.stable else self.inline
        for head in heads:
            if head in self.rendered:
                continue
            self.rendered.add(head)
            for node in list_cells(self.graph, head):
                self.write_block(self.name(node), self.block_predicates(node))

        if self.used_prefixes is not None:
            self.write_directives(self.used_prefixes)
            if self.pretty and (self.base is not None or self.used_prefixes):
                self.f.write("\n")
            self.f.write(self.out.getvalue())

    def write_directives(self, used=None):
        if self.base is not None:
            self.f.write("@base <" + iri_escape(self.base) + "> .\n")
        for prefix, iri in self.profile.prefixes.items():
            if prefix and not PN_PREFIX_RE.fullmatch(prefix):
                raise ValueError("Invalid Turtle prefix name")
            if used is None or prefix in used:
                self.f.write("@prefix " + prefix + ": <" + iri_escape(iri) + "> .\n")

    def name(self, node):
        name = self.names.get(node)
        if name is None:
            name = self.names[node] = turtle_repr(
                node,
                self.profile,
                self.name_map,
                self.bnode_name_maker,
                self.base,
                used_prefixes=self.used_prefixes,
            )
        return name

    def blank_rank(self, node):
        return self.blank_order.get(node, -1)

    def object_key(self, node):
        if node.interfaceName == "BlankNode":
            return (1, self.blank_order[node], "")
        return (0, 0, self.name(node))

    def collection_repr(self, members):
        names = [self.object_repr(member) for member in members]
        if not any("\n" in name for name in names):
            return "(" + " ".join(names) + ")"
        # Some member spans lines, so every member gets a line of its own.
        return (
            "(\n"
            + "".join(" " * INDENT + indented(name, INDENT) + "\n" for name in names)
            + ")"
        )

    def inline_repr(self, node):
        predicates = self.block_predicates(node)
        if not predicates:
            return "[]"
        if len(predicates) == 1 and len(predicates[0][1]) == 1:
            predicate_name, (object_name,) = predicates[0]
            if "\n" not in object_name:
                return "[ " + predicate_name + " " + object_name + " ]"
        # One predicate per line, INDENT in; one-line later objects each on
        # a line of their own, INDENT further in.
        lines = [
            " " * INDENT
            + predicate_name
            + " "
            + object_list(object_names, INDENT, 2 * INDENT)
            for predicate_name, object_names in predicates
        ]
        return "[\n" + " ;\n".join(lines) + "\n]"

    def object_repr(self, node):
        # An inline head is written where its one reference is; once written
        # it is only ever named again, which is what keeps a list that
        # contains itself from recursing forever.
        if node in self.inline and node not in self.rendered:
            self.rendered.add(node)
            return self.collection_repr(self.inline[node])
        if node in self.inlined:
            return self.inline_repr(node)
        return self.name(node)

    def subject_repr(self, node):
        if node in self.as_subject:
            return self.collection_repr(self.as_subject[node])
        return self.name(node)

    def block_predicates(self, subject, skip=()):
        # Objects keep the graph's order for their predicate. A term written
        # in both literal forms is one triple in the graph, so no dedup is
        # needed here. Blank nodes are never deduplicated: two distinct
        # blank nodes are two RDF terms even when both are written as [].
        objects_by_predicate = {}
        for predicate, object in self.graph.predicate_objects(subject):
            if predicate not in skip:
                group = objects_by_predicate.get(predicate)
                if group is None:
                    group = objects_by_predicate[predicate] = []
                group.append(object)
        blocks = []
        for predicate_name, predicate in self.predicate_names(objects_by_predicate):
            objects = objects_by_predicate[predicate]
            if self.stable:
                objects.sort(key=self.object_key)
            blocks.append((predicate_name, [self.object_repr(o) for o in objects]))
        return blocks

    def predicate_names(self, predicates):
        return turtle_sorted_names(predicates, self.name)

    def write_block(self, subject_name, predicates):
        if len(subject_name) > MAX_ALIGNED_SUBJECT or "\n" in subject_name:
            self.out.write(subject_name + "\n")
            indent, first_indent = INDENT, INDENT
        else:
            self.out.write(subject_name + " ")
            indent, first_indent = len(subject_name) + 1, 0
        for i, (predicate_name, object_names) in enumerate(predicates):
            self.out.write(" " * (indent if i else first_indent))
            # One-line later objects line up under the first.
            column = indent + len(predicate_name) + 1
            self.out.write(
                predicate_name + " " + object_list(object_names, indent, column)
            )
            self.out.write(" ;\n")
        self.out.write(" " * indent + ".\n\n")


class _PrettyTurtleWriter(_TurtleWriter):
    """Lay out subject blocks and nested values with fixed indentation."""

    pretty = True
    step = " " * INDENT
    width = 80
    priority = {
        RDF_TYPE: 0,
        "http://www.w3.org/2000/01/rdf-schema#label": 1,
        "http://xmlns.com/foaf/0.1/name": 1,
        "http://schema.org/name": 1,
        "https://schema.org/name": 1,
    }

    def subject_repr(self, node):
        if (
            node.interfaceName == "BlankNode"
            and not self.references[node]
            and node not in self.as_subject
        ):
            return "[]"
        return super().subject_repr(node)

    def predicate_names(self, predicates):
        names = [("a" if p == RDF_TYPE else self.name(p), p) for p in predicates]
        return sorted(names, key=lambda pair: (self.priority.get(pair[1], 2), pair[0]))

    def property_line(self, predicate, objects):
        line = predicate + " " + ", ".join(objects)
        if len(objects) > 1 and ("\n" in line or len(line) + INDENT > self.width):
            return predicate + "\n" + self.step + indented(",\n".join(objects), INDENT)
        return line

    def inline_repr(self, node):
        lines = [self.property_line(*pair) for pair in self.block_predicates(node)]
        if not lines:
            return "[]"
        short = "[ " + " ; ".join(lines) + " ]"
        if "\n" not in short and len(short) <= 60:
            return short
        return "[\n" + self.step + indented(" ;\n".join(lines), INDENT) + "\n]"

    def write_block(self, subject_name, predicates):
        lines = [self.property_line(*pair) for pair in predicates]
        if self.out.tell():
            self.out.write("\n")
        first = subject_name + " " + lines[0]
        if (
            (len(lines) == 1 or predicates[0][0] == "a")
            and "\n" not in first
            and len(first) + 2 <= self.width
        ):
            self.out.write(first)
            lines = lines[1:]
            if lines:
                self.out.write(" ;")
        else:
            self.out.write(subject_name)
        if lines:
            self.out.write("\n" + self.step + indented(" ;\n".join(lines), INDENT))
        self.out.write(" .\n")


def _pretty_profile(graph, profile):
    """Keep supplied bindings and give each Schema.org namespace its own name."""
    from pymantic.primitives import Profile

    result = Profile(prefixes=profile.prefixes.copy())
    prefixes = result.prefixes
    http, https = "http://schema.org/", "https://schema.org/"
    if "schema" not in prefixes:
        uses_http = any(p.startswith(http) for p in graph.predicates()) or any(
            isinstance(o, str) and o.startswith(http)
            for o in graph.objects(predicate=RDF_TYPE)
        )
        prefixes["schema"] = http if uses_http else https
    prefixes.setdefault("schemaHttp", http)
    prefixes.setdefault("schemaHttps", https)
    prefixes.setdefault("rdfs", "http://www.w3.org/2000/01/rdf-schema#")
    return result


def serialize_turtle(
    graph,
    f,
    base=None,
    profile=None,
    bnode_name_generator=default_bnode_name_generator,
    stable=False,
    *,
    pretty=False,
):
    """Serialize a graph to f as Turtle.

    If base is given it is written as @base and IRIs that start with it are
    written relative to it. The prefixes in profile are declared and used to
    abbreviate IRIs. bnode_name_generator is called once to get an iterator
    of blank node labels. Subjects, and predicates within a subject, are
    ordered by their written form; the objects of one predicate are in graph
    order, and blank nodes are labelled as they are met.

    With ``pretty=True``, write types first using ``a``, followed by names
    and labels. Inline single-use blank nodes, indent nested properties,
    and declare only used prefixes. The supplied profile takes precedence
    over automatic Schema.org and RDFS bindings. This layout buffers the
    output and can be combined with ``stable=True`` for canonical ordering.

    With ``stable``, blank nodes are instead named by
    :func:`pymantic.compare.canonical_labels`, and the objects of one
    predicate are sorted: IRIs, literals and triple terms by their Turtle
    name, then blank nodes by their molecule's canonical form and their
    position in it (see :doc:`/graph-comparison`). A blank node referenced
    exactly once is written inline as ``[ ... ]`` at that reference (see
    :func:`plan_inline_blank_nodes`), and only the prefixes the output uses
    are declared. The same graph then always produces the same bytes, and
    editing one blank node's content changes only the lines of its molecule.
    Raises :class:`pymantic.compare.Undecidable` for a graph whose blank
    nodes cannot be told apart within the work budget.
    """
    if profile is None:
        from pymantic.primitives import Profile

        profile = Profile()
    writer = _TurtleWriter
    if pretty:
        writer = _PrettyTurtleWriter
        profile = _pretty_profile(graph, profile)
    writer(graph, f, base, profile, bnode_name_generator, stable).write()
