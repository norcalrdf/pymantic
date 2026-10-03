"""Graph isomorphism and content-derived blank node labels.

This module implements the algorithm described in :doc:`/graph-comparison`;
read that note first. The functions here carry the names used there:
:func:`statements` prepares a graph or dataset, :func:`bail_stage` runs the
five comparison stages, :func:`molecules` splits the blank nodes into
connected groups, :func:`refine` is Carroll's hash-code vertex
classification, :func:`individualize` is the backtracking search around it,
and :func:`canonical_form` ties the last two together under a work budget.

The public API is :func:`isomorphic`, :func:`canonical_labels` and
:class:`Undecidable`. :func:`canonical_labels_and_order` exists for the
serializers, which need both a label and a sort key for every blank node.
"""

__all__ = [
    "Undecidable",
    "isomorphic",
    "canonical_labels",
    "canonical_labels_and_order",
]

from collections import Counter, defaultdict
from functools import cache
import hashlib

from pymantic.primitives import (
    XSD_STRING,
    BlankNode,
    Dataset,
    Graph,
    Literal,
    NamedNode,
    Triple,
)
from pymantic.serializers import nt_escape

# Stands in the subject, predicate and object of the record that carries a
# named graph with no statements. Every real term key starts with "<" or a
# quote, so this can never be mistaken for one.
EMPTY_GRAPH = "(empty graph)"

# Stand in the predicate position of the three records that describe a
# triple term holding a blank node; see statements(). Like EMPTY_GRAPH, they
# start with "(", which no real term key does.
TT_SUBJECT = "(triple term subject)"
TT_PREDICATE = "(triple term predicate)"
TT_OBJECT = "(triple term object)"

# Work allowed for one molecule of n blank nodes, counted in node visits: a
# refinement round over the molecule costs n, and so does opening a branch.
# The allowance is n * n * (WORK_PER_NODE + n), a polynomial in the number of
# nodes. A visit costs time in proportion to the node's statements, so the
# time a molecule can consume is bounded by a polynomial in its nodes times
# its statements, whatever its shape. The allowance covers cycles
# and ring lattices even without pruning equivalent initial choices. A
# clique needs factorial work and trips the limit.
WORK_PER_NODE = 64

# Every hash in this module is a 64-bit integer built with a fixed mixing
# function, so canonical forms, and therefore labels and stable output, are
# the same in every process and on every platform. Python's own hash() is
# seeded per process for strings, which would break that.
MASK = (1 << 64) - 1
FNV_OFFSET = 0xCBF29CE484222325
FNV_PRIME = 0x100000001B3
SELF = 0x9E3779B97F4A7C15  # stands for "the node being coded" in a triple
INDIVIDUAL = 0x2545F4914F6CDD1D  # mixed in when a node is individualized


class Undecidable(Exception):
    """Raised when a molecule exhausts its work budget.

    The molecule had not reached a canonical form. The message names it by
    size and attachments.
    """


def mix(*parts):
    """Return a deterministic 64-bit hash of a sequence of integers.

    This is FNV-1a over whole words. Collisions only merge refinement
    classes and cost work; they never make different molecules compare
    equal.
    """
    h = FNV_OFFSET
    for part in parts:
        h = ((h ^ part) * FNV_PRIME) & MASK
    return h


def coding_rows(node, statements):
    """Precompute what :func:`refine` hashes for ``node`` each round.

    ``statements`` are the node's incident statements with IRIs and literals
    already replaced by their :func:`term_code`. The node itself is replaced
    by SELF, so a statement naming no other blank node hashes the same in
    every round; those hashes are summed once into ``fixed``. A statement
    naming exactly one other blank node becomes (hash of the parts before
    it, that node, the parts after it), so a round hashes only from that
    node's code on. Anything else is kept whole in ``general``. Returns
    (fixed, links, general); summing as refine does gives exactly the
    total that mixing every statement in full would.
    """
    fixed, links, general = 0, [], []
    for statement in statements:
        # One pass: hash parts until another blank node turns up, then
        # collect the parts after it.
        h, other, after = FNV_OFFSET, None, []
        for term in statement:
            if term is node:
                part = SELF
            elif type(term) is int:
                part = term
            elif other is None:
                other = term
                continue
            else:
                general.append(
                    tuple(SELF if term is node else term for term in statement)
                )
                break
            if other is None:
                h = ((h ^ part) * FNV_PRIME) & MASK
            else:
                after.append(part)
        else:
            if other is None:
                fixed += h
            else:
                links.append((h, other, tuple(after)))
    return fixed & MASK, links, general


def term_code(key):
    """Return the deterministic 64-bit code of an IRI or literal key.

    The code is the first 8 bytes of the key's SHA-256. SHA-256 because
    every Python implementation provides it; GraalPy's BLAKE2 cannot produce
    short digests.
    """
    digest = hashlib.sha256(key.encode("utf-8")).digest()[:8]
    return int.from_bytes(digest, "big")


def term_key(term):
    """A string that identifies an IRI, literal or ground triple term as an
    RDF term: two terms get the same key exactly when RDF says they are the
    same term. A :class:`~pymantic.primitives.Literal` is already canonical
    -- it carries a datatype whether or not one was written -- so its value,
    language, datatype and direction decide the key, written the way
    N-Triples writes them. A literal without a direction has the key it had
    before RDF 1.2: no language tag contains "--", so the direction suffix
    cannot collide with one. A triple term with no blank node at any depth
    is keyed by its parts' keys; one holding a blank node raises TypeError,
    since :func:`statements` flattens those."""
    if isinstance(term, NamedNode):
        return "<%s>" % term
    if isinstance(term, Literal):
        key = '"' + nt_escape(term.value) + '"'
        if term.language:
            if term.direction:
                return key + "@" + term.language + "--" + term.direction
            return key + "@" + term.language
        if term.datatype != XSD_STRING:
            return key + "^^<" + term.datatype + ">"
        return key
    if isinstance(term, Triple):
        return "<<( %s %s %s )>>" % tuple(map(term_key, term))
    raise TypeError("%r is not an RDF term" % (term,))


class _TripleTermNode(BlankNode):
    """The helper blank node that stands for one triple term holding a
    blank node, so the comparison sees only plain statements. It is a
    BlankNode so every blank node test in this module covers it."""


def _has_blank_node(triple_term):
    """Whether a blank node occurs at any depth inside triple_term."""
    return any(
        isinstance(part, BlankNode)
        or (isinstance(part, Triple) and _has_blank_node(part))
        for part in triple_term
    )


def statements(graph_or_dataset):
    """Return a graph or dataset as a list of distinct statements.

    Each statement is a (subject, predicate, object, graph) tuple. IRIs and
    literals become their :func:`term_key`; blank nodes stay as themselves.
    The graph position is "" for a triple and for a quad in the default
    graph.

    A named graph of a dataset that holds no quads is still part of the
    dataset, so it gets a record of its own: :data:`EMPTY_GRAPH` in the
    first three positions and the graph name in the fourth. An IRI name
    makes that record ground; a blank name puts it in that node's
    molecule.

    A triple term holding a blank node at any depth cannot be keyed, so it
    is flattened: one helper blank node stands for each distinct such term,
    with three records giving its parts under :data:`TT_SUBJECT`,
    :data:`TT_PREDICATE` and :data:`TT_OBJECT`. A nested term is flattened
    first, so its helper is a part of the outer term's records. A bijection
    between the blank nodes of two graphs induces one between their triple
    terms, so the flattened graphs are isomorphic exactly when the originals
    are. A graph with no such term gets no helpers and no extra records."""
    keys = {}
    helper_items = []

    def key(term):
        if isinstance(term, BlankNode):
            return term
        try:
            return keys[term]
        except KeyError:
            if isinstance(term, Triple) and _has_blank_node(term):
                s, p, o = key(term[0]), key(term[1]), key(term[2])
                helper = keys[term] = _TripleTermNode()
                helper_items.append((helper, TT_SUBJECT, s, ""))
                helper_items.append((helper, TT_PREDICATE, p, ""))
                helper_items.append((helper, TT_OBJECT, o, ""))
            else:
                keys[term] = term_key(term)
            return keys[term]

    # A Dataset or Graph is read through mapped_quads or mapped_triples,
    # which build no Quad or Triple per statement and call `key` once per
    # distinct term; any other iterable of triples or quads is read item by
    # item, through a cache of `key`.
    if isinstance(graph_or_dataset, Dataset):
        items = [
            (s, p, o, "" if g is None else g)
            for s, p, o, g in graph_or_dataset.mapped_quads(key)
        ]
    elif isinstance(graph_or_dataset, Graph):
        items = [(s, p, o, "") for s, p, o in graph_or_dataset.mapped_triples(key)]
    else:
        cached = cache(key)
        items = []
        for item in graph_or_dataset:
            graph = "" if len(item) == 3 or item[3] is None else cached(item[3])
            items.append((cached(item[0]), cached(item[1]), cached(item[2]), graph))
    if isinstance(graph_or_dataset, Dataset):
        # The default graph is always there and needs no record; a named
        # graph exists only because it was added, so its name must count.
        for graph in graph_or_dataset.graphs:
            if graph.uri is not None and not len(graph):
                items.append((EMPTY_GRAPH, EMPTY_GRAPH, EMPTY_GRAPH, key(graph.uri)))
    items.extend(helper_items)
    return list(dict.fromkeys(items))


def is_ground(statement):
    """Return whether a statement names no blank node."""
    return not any(isinstance(term, BlankNode) for term in statement)


def placeholder(statement):
    """Return the statement with every blank node replaced by a placeholder."""
    return tuple("_" if isinstance(term, BlankNode) else term for term in statement)


class Molecule:
    """A connected group of blank nodes and every statement touching them.

    The group is maximal: blank nodes are connected by blank-to-blank
    statements. ``nodes`` and ``statements`` are in first-encounter order.
    ``incident`` maps each node to its statements with IRIs and literals
    replaced by their :func:`term_code`. ``coding`` holds, for each node in
    order, the node and its :func:`coding_rows`, which is what
    :func:`refine` reads.
    """

    def __init__(self):
        self.nodes = []
        self.statements = []
        self._incident = self._coding = None

    @property
    def incident(self):
        """Prepare singleton statements only if explicitly requested."""
        if self._incident is None:
            self.prepare()
        return self._incident

    @property
    def coding(self):
        """Allow direct refinement even on a singleton."""
        if self._coding is None:
            self.prepare()
        return self._coding

    def prepare(self, encode=term_code):
        """Fill in ``incident`` and ``coding``.

        Call once nodes and statements are complete. The encoder maps each
        ground term key to its integer code.
        """
        self._incident = {node: [] for node in self.nodes}
        for statement in self.statements:
            coded = []
            blanks = []
            for term in statement:
                if isinstance(term, BlankNode):
                    if term not in blanks:
                        blanks.append(term)
                else:
                    term = encode(term)
                coded.append(term)
            coded = tuple(coded)
            for node in blanks:
                self._incident[node].append(coded)
        self._coding = [
            (node,) + coding_rows(node, self._incident[node]) for node in self.nodes
        ]

    def attachments(self):
        """Return the sorted IRI and literal keys in the molecule's statements."""
        return sorted(
            {t for s in self.statements for t in s if not isinstance(t, BlankNode)}
        )

    def describe(self):
        """Return a one-line description of the molecule for error messages."""
        attachments = self.attachments()
        shown = ", ".join(attachments[:8])
        if len(attachments) > 8:
            shown += ", ... (%d in all)" % len(attachments)
        return "molecule of %d blank nodes and %d triples with attachments %s" % (
            len(self.nodes),
            len(self.statements),
            shown or "(none)",
        )


def molecules(statements):
    """Split the non-ground statements into molecules.

    Molecules come in the order their first statement appears.
    """
    parent = {}

    def find(node):
        while parent[node] is not node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for statement in statements:
        first = None
        for term in statement:
            if isinstance(term, BlankNode):
                parent.setdefault(term, term)
                if first is None:
                    first = term
                elif first is not term:
                    parent[find(term)] = find(first)

    by_root = defaultdict(Molecule)
    # The union table already records nodes in first-encounter order.
    for node in parent:
        root = find(node)
        parent[node] = root
        by_root[root].nodes.append(node)
    for statement in statements:
        for term in statement:
            if isinstance(term, BlankNode):
                by_root[parent[term]].statements.append(statement)
                break
    # Share codes across components only for this decomposition.
    encode = cache(term_code)
    for molecule in by_root.values():
        if len(molecule.nodes) > 1:
            molecule.prepare(encode)
    return list(by_root.values())


def signature(molecule):
    """Return a molecule's size and placeholder multiset.

    Molecules that can be isomorphic have equal signatures.
    """
    return (
        len(molecule.nodes),
        tuple(sorted(placeholder(s) for s in molecule.statements)),
    )


class Budget:
    """Work allowed for one molecule, in node visits; see WORK_PER_NODE."""

    def __init__(self, molecule, work_limit=None):
        """Allow the molecule its budget, or ``work_limit`` if that is lower."""
        self.molecule = molecule
        size = len(molecule.nodes)
        self.total = size * size * (WORK_PER_NODE + size)
        if work_limit is not None:
            # A caller may tighten the allowance, never loosen it.
            self.total = min(self.total, work_limit)
        self.left = self.total

    def spend(self, units):
        """Spend node visits, raising :class:`Undecidable` when none are left."""
        self.left -= units
        if self.left < 0:
            raise Undecidable(
                "%s needs more than %d node visits of refinement"
                % (self.molecule.describe(), self.total)
            )


def refine(molecule, codes, budget=None):
    """Refine a molecule's partition by Carroll's iterative vertex classification.

    ``codes`` maps every node of the molecule to its current class code; the
    result maps each node to a code that combines its previous code with the
    multiset of its incident statements, iterated until the partition into
    classes stops changing. Nodes with equal codes are in the same class.
    """
    coding = molecule.coding
    classes = len(set(codes.values()))
    while True:
        if budget is not None:
            budget.spend(len(molecule.nodes))
        new = {}
        # This is mix() written out, since it is where nearly
        # all the time of a hard molecule goes; see coding_rows.
        for node, total, links, general in coding:
            for h, other, after in links:
                h = ((h ^ codes[other]) * FNV_PRIME) & MASK
                for part in after:
                    h = ((h ^ part) * FNV_PRIME) & MASK
                total += h
            for row in general:
                h = FNV_OFFSET
                for term in row:
                    h = (
                        (h ^ (term if type(term) is int else codes[term])) * FNV_PRIME
                    ) & MASK
                total += h
            h = ((FNV_OFFSET ^ codes[node]) * FNV_PRIME) & MASK
            new[node] = ((h ^ (total & MASK)) * FNV_PRIME) & MASK
        new_classes = len(set(new.values()))
        if new_classes == classes:
            return new
        codes, classes = new, new_classes


def labelled_form(molecule, codes):
    """Return the canonical form for a partition of singletons.

    Nodes are numbered in code order and the statements written with those
    numbers, sorted. Returns (form, positions).
    """
    ordered = sorted(molecule.nodes, key=codes.__getitem__)
    positions = {node: i for i, node in enumerate(ordered)}
    width = len(str(len(ordered) - 1))
    form = tuple(
        sorted(
            tuple(
                "_:%0*d" % (width, positions[t]) if isinstance(t, BlankNode) else t
                for t in statement
            )
            for statement in molecule.statements
        )
    )
    return form, positions


def twins(molecule, nodes):
    """Return one representative of each set of twins among ``nodes``.

    ``nodes`` are all in one class. Twins are nodes whose incident
    statements are identical once the node itself is masked. Swapping two
    twins is an automorphism, so individualizing either gives the same
    canonical form and only one branch needs searching. Identical anonymous
    siblings under a blank node are the common case in documents, and
    without this they cost k! work.
    """
    representatives = {}
    for node in nodes:
        key = tuple(
            sorted(
                tuple(
                    (2,) if t is node else ((0, t) if type(t) is int else (1, id(t)))
                    for t in statement
                )
                for statement in molecule.incident[node]
            )
        )
        representatives.setdefault(key, node)
    return list(representatives.values())


def _choices(molecule, codes):
    """Return representatives of the smallest unresolved class."""
    classes = {}
    for node in molecule.nodes:
        classes.setdefault(codes[node], []).append(node)
    if len(classes) == len(molecule.nodes):
        return []
    target = min(
        (nodes for nodes in classes.values() if len(nodes) > 1),
        key=lambda nodes: (len(nodes), codes[nodes[0]]),
    )
    return twins(molecule, target)


def _branch(molecule, codes, node, budget):
    """Find the least labelled form below one initial choice, depth first."""
    best = None
    pending = [(codes, node)]
    while pending:
        parent, node = pending.pop()
        budget.spend(len(molecule.nodes))
        split = dict(parent)
        split[node] = mix(parent[node], INDIVIDUAL)
        codes = refine(molecule, split, budget)
        choices = _choices(molecule, codes)
        if choices:
            pending.extend((codes, choice) for choice in choices)
        else:
            leaf = labelled_form(molecule, codes)
            if best is None or leaf[0] < best[0]:
                best = leaf
    return best


def individualize(molecule, codes, budget):
    """Find the least labelled form, skipping equivalent initial choices."""
    codes = refine(molecule, codes, budget)
    choices = _choices(molecule, codes)
    if not choices:
        return labelled_form(molecule, codes)

    best = None
    skipped = set()
    # Match the stack order in _branch so ties keep the same positions.
    for node in reversed(choices):
        if node in skipped:
            continue
        leaf = _branch(molecule, codes, node, budget)
        if best is None or leaf[0] < best[0]:
            best = leaf
        elif leaf[0] == best[0]:
            # Equal statements at equal positions prove an automorphism.
            # Follow just the cycle containing this explored choice. Other
            # cycles of the permutation may have different minima.
            by_position = {pos: n for n, pos in leaf[1].items()}
            # A caller may have supplied distinct initial class codes.
            if any(codes[n] != codes[by_position[pos]] for n, pos in best[1].items()):
                continue
            other = by_position[best[1][node]]
            while other is not node:
                skipped.add(other)
                other = by_position[best[1][other]]
    return best


def canonical_form(molecule, work_limit=None):
    """Return (form, positions) for a molecule.

    ``form`` is a sorted tuple of its statements with blank nodes replaced
    by canonical positions, equal for isomorphic molecules; ``positions``
    maps each node to its position. Raises :class:`Undecidable` when the
    molecule's work budget runs out; ``work_limit`` caps that budget in node
    visits (it cannot raise it).
    """
    budget = Budget(molecule, work_limit)
    if len(molecule.nodes) == 1:
        # The only position is zero. Preserve the cost of one refinement visit.
        budget.spend(1)
        return labelled_form(molecule, {molecule.nodes[0]: 0})
    codes = dict.fromkeys(molecule.nodes, 0)
    return individualize(molecule, codes, budget)


def form_digest(form):
    """Return twelve hex digits identifying a canonical form."""
    lines = "\n".join(" ".join(statement) for statement in form)
    # The first 6 bytes of SHA-256, as twelve hex digits; see term_code.
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()[:12]


def bail_stage(a, b, work_limit=None):
    """Return the first stage of the design note at which two graphs differ.

    Works for two datasets too. Returns None when they are isomorphic.
    """
    statements_a, statements_b = statements(a), statements(b)
    if len(statements_a) != len(statements_b):
        return 1
    ground_a = {s for s in statements_a if is_ground(s)}
    ground_b = {s for s in statements_b if is_ground(s)}
    if ground_a != ground_b:
        return 2
    blank_a = [s for s in statements_a if not is_ground(s)]
    blank_b = [s for s in statements_b if not is_ground(s)]
    if Counter(map(placeholder, blank_a)) != Counter(map(placeholder, blank_b)):
        return 3
    groups_a, groups_b = {}, {}
    for groups, molecule_list in (
        (groups_a, molecules(blank_a)),
        (groups_b, molecules(blank_b)),
    ):
        for molecule in molecule_list:
            groups.setdefault(signature(molecule), []).append(molecule)
    if {k: len(v) for k, v in groups_a.items()} != {
        k: len(v) for k, v in groups_b.items()
    }:
        return 4
    for key, group_a in groups_a.items():
        forms_a = Counter(canonical_form(m, work_limit)[0] for m in group_a)
        forms_b = Counter(canonical_form(m, work_limit)[0] for m in groups_b[key])
        if forms_a != forms_b:
            return 5
    return None


def isomorphic(a, b, work_limit=None):
    """Return whether two graphs, or two datasets, are isomorphic.

    Isomorphic means equal up to renaming of blank nodes. Two datasets must
    have the same named graphs, empty ones included. Raises
    :class:`Undecidable` if a molecule's work budget runs out.
    ``work_limit`` lowers that budget to at most the given number of node
    visits per molecule; it can never raise it. See
    :doc:`/graph-comparison`.
    """
    return bail_stage(a, b, work_limit) is None


def canonical_labels_and_order(graph_or_dataset, work_limit=None):
    """Return (labels, order) for every blank node of a graph or dataset.

    ``labels`` maps every blank node to its canonical label; ``order`` maps
    it to its rank when molecules are sorted by canonical form and nodes
    within a molecule by position, which is the order the stable
    serializers write sibling blank nodes in.

    A label is ``b`` followed by a 12-hex-digit digest of the molecule's
    canonical form, then ``m<i>`` when several molecules share that digest
    (they are numbered in canonical form order, identical ones in encounter
    order) and ``n<position>`` when the molecule has several nodes. Deriving
    the label from a digest rather than a rank keeps the labels of every
    other molecule unchanged when one molecule is edited.

    The helper nodes that :func:`statements` makes for triple terms get
    neither a label nor a rank; their positions still count toward the
    ``n<position>`` of the real nodes in their molecule."""
    placed = [
        (molecule, *canonical_form(molecule, work_limit))
        for molecule in molecules(statements(graph_or_dataset))
    ]
    by_digest = {}
    for index, (_, form, _) in enumerate(placed):
        by_digest.setdefault(form_digest(form), []).append(index)
    labels = {}
    for digest, indexes in by_digest.items():
        indexes.sort(key=lambda i: placed[i][1])
        for duplicate, index in enumerate(indexes):
            molecule, _, positions = placed[index]
            label = "b" + digest
            if len(indexes) > 1:
                label += "m%d" % duplicate
            for node, position in positions.items():
                if isinstance(node, _TripleTermNode):
                    continue
                if len(molecule.nodes) > 1:
                    labels[node] = label + "n%d" % position
                else:
                    labels[node] = label
    order = {}
    for _, _, positions in sorted(placed, key=lambda p: p[1]):
        for node in sorted(positions, key=positions.__getitem__):
            if not isinstance(node, _TripleTermNode):
                order[node] = len(order)
    return labels, order


def canonical_labels(graph_or_dataset, work_limit=None):
    """Map every blank node of a graph or dataset to a content-derived label.

    The labels depend only on content, so a relabelled or reordered copy
    gets the same labels. A blank node that only names an empty graph of a
    dataset gets a label like any other. Raises :class:`Undecidable` if a
    molecule's work budget runs out. ``work_limit`` lowers that budget to at
    most the given number of node visits per molecule; it can never raise
    it. See :doc:`/graph-comparison`.
    """
    return canonical_labels_and_order(graph_or_dataset, work_limit)[0]
