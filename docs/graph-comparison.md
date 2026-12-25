# Graph comparison and stable output

## API

Use [`isomorphic`][pymantic.compare.isomorphic] to compare two graphs or
two datasets. Blank node labels can differ. In a dataset, graph names and
blank nodes shared across graphs count toward the comparison.

For reproducible output, pass `stable=True` to
[`serialize_turtle`][pymantic.serializers.serialize_turtle],
[`serialize_ntriples`][pymantic.serializers.serialize_ntriples] or
[`serialize_nquads`][pymantic.serializers.serialize_nquads].
The default is `False`. If you need the labels themselves, use
[`canonical_labels`][pymantic.compare.canonical_labels].

See the [comparison API](modules/compare.md) for a worked example and
how to handle [`Undecidable`][pymantic.compare.Undecidable].

## Why

RDF files under version control need to be stable: writing the same graph
twice must produce an identical file, and a small change to the graph must
produce a small diff. Blank nodes break this. Their labels have no meaning
outside the file, so a tool that assigns them in encounter order, or in the
iteration order of a hash table, rewrites every label and reorders every
block on every save. SHACL shape files are the common case: a shape is a
named node with dozens of anonymous `sh:property` nodes, many of which
nest further anonymous nodes and lists.

The fix is to derive blank node labels, and the order of statements, from
the content of the graph and nothing else. Once that exists, deciding
whether two graphs are isomorphic is a comparison of their canonical forms.

The approach here, treating the ground part of a graph as fixed and only
ever reasoning about connected groups of blank nodes ("molecules"), was
worked out by Gavin Carothers and Jeremy Carroll at TopQuadrant around
2012 to keep TopBraid's Turtle files stable in git. It was not published.
The refinement used inside a molecule is Carroll's from *Matching RDF
Graphs* (HP Labs, HPL-2001-293, 2001), the algorithm behind Jena's
isomorphism check, which in turn is Read and Corneil's iterative vertex
classification of 1977.

## What this is not

This is not an implementation of the W3C RDF Dataset Canonicalization
specification (RDFC-1.0), and pymantic does not run its test suite. RDFC-1.0
exists to sign datasets, so it mandates SHA-256 hashing and a canonical
N-Quads form whose exact labels other implementations must reproduce. None
of that is needed to compare two graphs in memory or to write a stable file.
On the schema.org SHACL shapes, first-degree hashes already distinguish
nearly every blank node. See the Measurements section for timings. What is
avoided here is the fixed label format and the search that RDFC-1.0
prescribes, so that labels can be chosen for diff locality and the work
budget can be set by molecule. Carroll's 2001 observation still applies to
the hashing: collisions in refinement merely merge two classes and cost
efficiency, never correctness, so cheap hashes are the right choice. The
inputs of the RDFC-1.0 test suite are useful as adversarial fixtures; see
*Tests* below.

## The algorithm

Terms. A *ground* triple has no blank node in any position. A *molecule* is
a maximal set of blank nodes connected by triples whose subject and object
are both blank nodes, together with every triple that touches one of its
nodes. A molecule's *attachments* are the IRIs and literals in those
triples.

Isomorphism of two graphs proceeds in stages, and bails at the first stage
that can show a difference:

1.  Triple counts must match.
2.  The sets of ground triples must be equal.
3.  The multisets of non-ground triples with every blank node replaced by a
    placeholder must be equal.
4.  Both graphs are split into molecules. Each molecule gets a *signature*:
    its size and the multiset of its placeholder triples. Molecules are
    grouped by signature on each side; the group sizes must match.
5.  Only now is any refinement done, and only within a molecule. Each
    molecule is reduced to a canonical form (below). Within a signature
    group the multisets of canonical forms must be equal. Two molecules with
    the same canonical form are isomorphic, and molecules with the same
    canonical form are interchangeable, so no matching between them is ever
    searched.

Stages 1 to 4 are linear in the size of the graph. Stage 5 works on inputs
the size of one molecule, which in real data is a handful of nodes.

Canonical form of a molecule. Carroll's iterative vertex classification with
hash codes:

- Every blank node starts in one class. A node's code for the next round is
    a commutative combination (a sum is fine) over the triples it appears in
    of a per-triple code, where the per-triple code combines the predicate,
    the node's role in the triple (subject, object, or both), and the current
    code of the other term: the term itself for an IRI or literal, the
    previous-round class code for a blank node.
- Repeat until the partition into classes stops changing. There is no cap
    on the number of rounds; Carroll notes that Jena's cap was "probably an
    error".
- If every class is a singleton, the classes ordered by code give the
    canonical order of the nodes, and the canonical form is the molecule's
    triples written with nodes replaced by their position in that order,
    sorted.
- Otherwise take the smallest class with more than one node, individualize
    one of its nodes into a class of its own, refine again, and recurse over
    each choice of node, keeping the lexicographically smallest resulting
    canonical form. This is the only place the algorithm guesses, and it only
    happens for nodes the labelled part of the graph cannot tell apart.

Hashes are ordinary Python `hash` values or a fast non-cryptographic
digest. A collision merges two classes and makes the search do a little
more work; it never makes two different molecules compare equal, because
the final comparison is on the canonical forms themselves, not on hashes.

Work budget. The individualization search can be forced into exponential
time by a graph built for the purpose: a hundred triples arranged so that
no content distinguishes any node, in the manner of the billion laughs
entity attack. Real data never looks like this. Each molecule therefore has
a work budget that is a polynomial in its number of nodes. Each unit of
work visits a node and costs time in proportion to the statements that
node takes part in, so the time a molecule can consume is bounded by a
polynomial in its nodes times its statements: no shape makes it
exponential, and a molecule of few nodes can take long only by having very
many statements. When it is spent, [`pymantic.compare.isomorphic`][pymantic.compare.isomorphic] raises
[`pymantic.compare.Undecidable`][pymantic.compare.Undecidable] naming the molecule, and the stable
serializer raises the same error rather than silently write a file whose
blank node order is not derived from content. A caller that hits this has
a graph theorist's input, not a document.

Stable output. [`pymantic.compare.canonical_labels`][pymantic.compare.canonical_labels] assigns every
blank node a label from its molecule's canonical form and its position
within it. Molecules with identical canonical forms are interchangeable and
are numbered in the order they are met; being identical, they produce the
same output whichever gets which number. The
serializers, given `stable=True`, use those labels and order sibling
blank nodes by their canonical form, so a `sh:property` set of twenty
anonymous nodes comes out in the same order regardless of insertion order.
Lists are already ordered by `rdf:rest` and need nothing extra. The
Turtle serializer also writes a blank node that is the object of exactly
one triple inline, as `[ ... ]` at that reference (`[]` when it has no
triples of its own), nesting as deep as the data does up to
`MAX_INLINE_DEPTH` (32) levels, a cap that keeps both the writer and a
recursive reader such as pymantic's own parser well inside Python's stack;
collections count toward the same cap, each `(` one level like each
`[`, and a list head past it is written as a labelled block of
`rdf:first` and `rdf:rest` triples. Only a node referenced more than
once, one in a cycle that nothing outside refers to, or one past that depth
keeps its label and its own block. A multi-line `[ ... ]` or `( ... )`
puts its contents four columns in from the line it opens on, so
indentation grows with nesting depth alone, whatever the length of the
names and literals before it; a `[ ... ]` with one predicate and one
one-line object stays on one line. It
declares only the prefixes the output uses, in the profile's order. To
write a document back with its own prefixes, parse it with a
[`Profile`][pymantic.primitives.Profile]
(`turtle_parser.parse(data, profile=profile)`), which records the
document's declarations, and serialize with the same profile.

## Implementation choices

Points the description above leaves open, and how [`pymantic.compare`](modules/compare.md)
settles them:

- **Hashes.** Class codes are 64-bit integers from a fixed FNV-style mix.
    IRIs and literals are coded by the first 8 bytes of the SHA-256 of their
    N-Triples form, cached per comparison. Python's own `hash` is not used
    because it is seeded per process, which would make stable output differ
    between runs. SHA-256 here is a fixed digest available on every Python
    implementation, not a security measure; BLAKE2b was the first choice, but
    GraalPy cannot produce its short digests, and SHA-256 costs no more on
    CPython and less on PyPy.
- **Term identity.** The term model itself is canonical: every
    [`Literal`][pymantic.primitives.Literal] carries a datatype, filled in on
    construction with `xsd:string` for a simple literal and
    `rdf:langString` for a language-tagged string (RDF 1.1 Concepts 3.3), so
    a value written both ways is one term, one key, and one triple in the
    graph. Nothing downstream -- comparison, collection and inline-node
    planning, or the serializers -- has to reconcile the two forms.
- **Twins.** When a class must be split by guessing, nodes of that class
    whose incident statements are identical once the node itself is masked
    (with neighbours compared by identity) are twins: swapping two of them is
    an automorphism, so only one is tried. Twenty identical anonymous
    siblings under one blank node would otherwise cost twenty factorial
    branches. Nodes joined to each other by a statement are never twins.
- **Equivalent initial choices.** When two initial choices yield the same
    least form, matching nodes by position preserves every statement. Applying
    that permutation repeatedly to the choice just explored gives other
    choices with the same result. We skip those choices at the first split
    only. Deeper splits would also have to respect earlier choices.
- **Budget.** Work is counted in node visits: a refinement round over a
    molecule of n nodes costs n, and so does opening a branch. The allowance
    is n² × (64 + n). Without pruning, rings and ring lattices
    need about n³/2 visits and fit at any size. Skipped choices cost no
    visits. Random regular graphs and grids need a few
    n²; a list of a thousand identical anonymous members needs n²/3. A clique
    needs factorial work and trips the limit. Each visit processes the
    node's incident statements, so adding predicates between the same nodes
    increases the cost per visit. See Measurements for the 10-node clique.
    A caller can lower the allowance with `work_limit` (node visits per
    molecule) but never raise it.
- **Labels.** `b` followed by twelve hex digits of a digest of the
    molecule's canonical form, then `m<i>` when several molecules share a
    digest (numbered in canonical-form order, identical ones in encounter
    order) and `n<position>` when the molecule has several nodes. A digest
    rather than a rank across the file, because a rank would shift for every
    molecule after an edited one and destroy diff locality.
- **Datasets.** The graph name is part of every statement, and a blank
    graph name is a node of the molecule like any other. A named graph with
    no statements is part of the dataset too, so it is compared and labelled
    as a record of its own carrying only the name; N-Quads has no syntax for
    such a graph, so `serialize_nquads(dataset, f, stable=True)` cannot
    write it.
- **Base direction.** A literal with an RDF 1.2 base direction is keyed as
    N-Triples writes it, `"x"@he--rtl`. A language tag cannot contain
    `--`, so every literal without a direction keeps its key, its code and
    every label derived from it.
- **Triple terms.** A triple term with no blank node at any depth is a
    ground term like an IRI, keyed `<<( s p o )>>` from its parts' keys. A
    triple term holding a blank node is flattened before molecules are split:
    each distinct such term is replaced by a helper blank node `t`, and three
    statements are added, `(t, TT_SUBJECT, s)`, `(t, TT_PREDICATE, p)` and
    `(t, TT_OBJECT, o)`. A nested term is flattened first, so its helper is
    the `s` or `o` of the outer one. The markers are reserved keys that
    start with neither `<` nor a quote, so no real term key equals one. This
    preserves isomorphism in both directions: a bijection on blank nodes
    induces a bijection on triple terms, so one helper per distinct term
    matches exactly when the graphs do. The stages, refinement, twins and the
    budget then run unchanged. Helpers are nodes of their molecule and count
    toward its budget, so a graph with many such terms reaches it sooner.
    [`canonical_labels`][pymantic.compare.canonical_labels] gives helpers no label and the
    stable order no rank, though their positions still count in the
    `n<position>` of the real nodes beside them. A graph with no triple
    terms is not flattened at all, so its statements, labels and stable
    output are unchanged.

## Measurements

We ran the benchmarks on 2026-12-24 on Onyx, a Bazzite Linux workstation
with an AMD Ryzen 9 5950X (16 cores, 32 threads) and 62 GiB of usable RAM.
AllMyRAM limited the Debian 13 (Trixie) container to two CPUs and 2 GiB
of RAM.

Timings are medians of three warm-cache trials on an in-memory graph.
Parsing and conversion are excluded. The runs used
Python 3.15.3, PyLD 3.3.0 (URDNA2015), Node 26.15.1,
rdf-canonize 5.0.0 (RDFC-1.0, work factor 3) and RDFLib 7.6.0.

Each implementation had five seconds per input. For Node the limit covers
the whole subprocess, including startup and parsing. A timeout means the
run exceeded that limit. An aborted run hit rdf-canonize's work limit.
For the clique, pymantic reports the time to raise
Undecidable and RDFLib reports the time to compute a hash.

See `benchmarks/README.rst` for the inputs and commands.

| Input | Triples | Blank nodes | pymantic | PyLD | rdf-canonize | RDFLib |
|----|----|----|----|----|----|----|
| schema.org shapes, first 100 | 777 | 258 | 0.003 s | 0.007 s | 0.010 s | 0.460 s |
| schema.org shapes, first 400 | 5025 | 2119 | 0.024 s | 0.053 s | 0.041 s | timeout |
| schema.org shapes, whole file | 24039 | 11658 | 0.151 s | 0.307 s | 0.177 s | timeout |
| Preferential attachment, 1000 people | 3984 | 1000 | 0.051 s | timeout | timeout | timeout |
| Preferential attachment, 5000 people | 19978 | 5000 | 0.262 s | recursion error | timeout | timeout |
| Directed cycle, 80 nodes | 80 | 80 | 0.008 s | 0.212 s | 0.102 s | 2.4 s |
| Directed ring lattice, 100 nodes | 200 | 100 | 0.011 s | timeout | timeout | timeout |
| Random 3-regular, 20 nodes | 60 | 20 | 0.009 s | 1.8 s | aborted | 0.082 s |
| Random 3-regular, 40 nodes | 120 | 40 | 0.039 s | timeout | aborted | 0.654 s |
| 8×8 grid | 112 | 64 | 0.003 s | 0.977 s | 0.261 s | 0.664 s |
| 12×12 grid | 264 | 144 | 0.009 s | timeout | timeout | timeout |
| Hub with 40 identical children | 80 | 41 | 0.004 s | 0.001 s | 0.008 s | 3.7 s |
| 10-node clique (RDFC-1.0 test074) | 100 | 10 | Undecidable in 0.053 s | timeout | aborted | 0.057 s |
| Other 64 RDFC-1.0 inputs, summed | – | – | 0.011 s | 0.083 s | 0.171 s | n/a |

On the full schema.org shapes, pymantic and rdf-canonize took
151 ms and 177 ms respectively. Pruning helped most on symmetric graphs.
On a directed cycle, two adjacent starting nodes give a rotation by one
step. That proves every starting node equivalent. Other input orders can
require more searches.

We also compared pymantic with and without pruning in the same container using
`benchmarks/timing.py`, which collects garbage before each measurement.
We ran both orders with five repetitions per version in each order.
Across ten timings per version, median time fell from 281 ms to 8 ms on
the cycle and from 488.5 ms to 11 ms on the lattice. The full schema.org
shapes took 125 ms and 124.5 ms respectively. Label digests matched on all
three inputs.

## Tests

- Hand-written pairs in a manifest in the style of the W3C rdf-tests
    suites: isomorphic pairs that differ only in blank node labels and triple
    order, and near-miss pairs that differ in one triple, one datatype, one
    language tag, or the direction of one blank-node edge.
- The input files of the RDFC-1.0 test suite, vendored under the W3C test
    suite licence. Their expected outputs are not used. Each input yields
    three cases: relabelled and shuffled, it must be isomorphic to the
    original and serialize identically; with one triple removed or altered,
    it must not be isomorphic. The suite's poison graphs must raise
    [`Undecidable`][pymantic.compare.Undecidable] quickly.
- Every Turtle evaluation test in the vendored W3C suites, parsed,
    shuffled, and serialized with `stable=True` twice, must give identical
    bytes.
- Real-world SHACL: the schema.org shapes file (24k triples, 11k blank
    nodes) serialized after a random shuffle must be byte-identical, and a
    single edited constraint must produce a diff confined to its shape. This
    file is not vendored; the check is run by hand before a release.
