Benchmarks
==========

Tools for measuring ``pymantic.compare`` (canonical blank node labels and
isomorphism), JSON-LD parsing and Turtle serialization. These development
tools are separate from the package. The JSON-LD benchmark has a smoke test.

Run everything from the repository root, in an environment with pymantic
installed (``pip install -e '.[testing]'``). To measure another source tree,
put its ``src`` first on ``PYTHONPATH``.

Data
----

Real-world datasets are not kept in the repository. ``datasets.json`` lists
each one with a URL pinned to a release or commit and the SHA-256 of what it
serves; ``fetch_data.py`` downloads them into ``benchmarks/data/`` (ignored by
git), checks the checksums, and unzips or converts them::

    python benchmarks/fetch_data.py            # all of them, about 120 MB
    python benchmarks/fetch_data.py --list
    python benchmarks/fetch_data.py fhir-r5-examples

The OBO ontologies are published as RDF/XML and are converted to N-Triples
with rdflib, so fetching them needs ``pip install rdflib``.

Inputs
------

``inputs.py`` names every input once, so a name means the same graph in every
tool. Tools take input names, or one of the kinds ``real`` (fetched data, the
default), ``synthetic`` (generated blank-node graphs: cycles, ring lattices,
random regular graphs, grids, a hub with identical children, preferential
attachment social graphs) and ``rdfc10`` (the RDFC-1.0 test inputs vendored
in ``tests/compare``).

The most useful real inputs:

``fhir-r5-examples``
    The FHIR R5 Turtle examples merged into one graph: 645k triples, 95% of
    them touching a blank node, nested blank node trees and lists, molecules
    of up to 23k nodes. The stress case for real data.
``schemaorg-shapes``
    The schema.org SHACL shapes: property shapes as blank nodes, ``sh:in``
    and ``sh:or`` lists. Also ``schemaorg-shapes-100`` and ``-400``, the first
    100 and 400 shapes with their blank nodes.
``doid``, ``obi``
    OBO ontologies with many OWL restrictions and ``owl:Axiom`` annotations.

Tools
-----

``timing.py``
    Best-of-N times for ``canonical_labels``, default Turtle and stable
    Turtle, each with a digest of the result. Run it on two source trees to
    check a change is faster and changes no output.
``profiling.py``
    cProfile of the same operations; full profiles go to ``benchmarks/out/``.
``census.py``
    How blank-node heavy an input is: triples touching blank nodes, molecule
    count and sizes. Use it to judge whether a new dataset is worth adding.
``gc_census.py``
    What Python's garbage collector tracks for a loaded graph, how long a
    full collection takes, and the collections during ``canonical_labels``.
``graph_index.py``
    The ``Graph`` and ``Dataset`` index: load time, bytes per triple,
    collector-tracked objects, ``match`` time for each pattern, iteration
    speed, and adds interleaved with queries; ``--retained`` adds the memory
    of a parsed graph, terms included, and ``--dataset-per-file`` loads the
    FHIR examples as one named graph per file. Uses only the public API, so
    run it on two source trees to compare an index change.
``compare_implementations.py``
    The Measurements table of ``docs/graph-comparison.md``: pymantic against
    pyld's URDNA2015, rdf-canonize and rdflib. Needs ``pip install pyld
    rdflib``, and for rdf-canonize, Node with ``npm ci`` run in
    ``benchmarks/rdf-canonize``.

``when_quiet.py``
    Waits until the load average is low and no other Python or Node process
    is busy, then runs a command. Use it on a shared local machine::

        python benchmarks/when_quiet.py -- python benchmarks/compare_implementations.py

Every tool has ``--help``.

Reproducing the Onyx baseline
------------------------------

Onyx is a Bazzite Linux workstation with an AMD Ryzen 9 5950X (16 cores,
32 threads) and 62 GiB of usable RAM. To match the AllMyRAM job, limit
the Debian 13 (Trixie) container to two CPUs and 2 GiB of RAM.

Use Python 3.15.3 with PyLD 3.3.0 and RDFLib 7.6.0, and Node 26.15.1
with the locked rdf-canonize 5.0.0 dependency. Fetch the pinned shapes
and run the comparison once to warm the caches before measuring.
Run the comparison three times on the same idle runner and take the median
for each cell. The five-second limit applies separately to each input and
library. A timeout on one input does not stop the remaining measurements.

.. code-block:: sh

    python benchmarks/fetch_data.py schemaorg-shapes
    for trial in 1 2 3; do
        python benchmarks/compare_implementations.py --timeout 5 --work-factors 3
    done

For the separate pruning comparison, run the following with each source
tree first on ``PYTHONPATH``, then repeat in reverse order. Compare the
digests and take the median of all ten times per input and version.

.. code-block:: sh

    python benchmarks/timing.py cycle-80 ring-lattice-100 schemaorg-shapes --what labels --repeat 5

Measuring well
--------------

Runs of a few seconds vary by 10% or more from one to the next on a busy
machine. Compare medians, inspect the individual runs and treat differences
under about 5% as noise. Python versions
differ: check 3.12, 3.13 and 3.14 before concluding a change helps.

Paired graph-index measurements on Onyx
----------------------------------------

From a clean checkout, fetch the comparison branch first so its remote
tracking ref is current. The submitter stages the baseline's src directory
in the snapshot because an allmyram job has no access to local git history.
Run the tests separately and wait for them to finish before timing.

.. code-block:: sh

    git fetch origin compare/isomorphism-and-stable-output
    python3 benchmarks/submit_comparison.py --tests
    allmyram attach --runner onyx RUN_ID
    python3 benchmarks/submit_comparison.py --dry-run
    python3 benchmarks/submit_comparison.py
    allmyram attach --runner onyx RUN_ID

Use the ID printed by each submission. To reproduce a comparison exactly,
pass the recorded baseline commit with --base. To check a regression alone,
select a workload and use one worker.

.. code-block:: sh

    python3 benchmarks/submit_comparison.py --base 8d39dbe --only fhir --workers 1 --pairs 3
    python3 benchmarks/run_comparison.py --help

The driver runs four independent workloads concurrently. Each pair runs
the same script in two fresh interpreters, one per tree, reversing order
on even pairs. Each interpreter takes one timing sample per operation.
The graph script reports the fastest of three full collections. Retained
FHIR memory runs once per tree. The first run fills the data cache.
The job verifies input counts, label and stable Turtle digests across
trees. Default Turtle follows graph order and may differ. The two
schema.org subsets use sorted subject IRIs so both trees select the same
roots.

Each step has a 900-second limit. A failed pair leaves a log and the
other workloads continue. The job fails if any pair failed. Read
allmyram-artifacts/RUN_ID/summary.md for medians and the median of
branch/base ratios, pairs.json for observations, environment.txt for
revisions and installed packages, and the individual logs for raw data.
A ratio below one means the branch used less time or space. Treat small
differences as noise and confirm regressions in isolation.

Graph index on CPython 3.15.3
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

On Onyx, the four-worker run peaked at 5.3 GiB. Comparing 8d39dbe with
the graph-index source at 0362e46, three paired observations on 645,566
FHIR triples gave median graph loads of 4.14 and 1.68 seconds, respectively.
A full collection with the graph and input triples present took 1,042 and
182 ms. Parsed memory after one query was 1,363 and 520 bytes per triple
(one pair). The dataset held 645,592 quads across 2,368 parsed files,
with six skipped. Its median load fell from 4.30 to 1.73 seconds.

Two pairs with one worker confirmed slower iteration (19.5 to 197 ms),
interleaved updates and queries (6.7 to 14.3 ms), DOID labeling (0.83 to
1.03 seconds) and default FHIR Turtle (3.18 to 4.36 seconds). The default
writer runs before the stable writer and pays for pending index work.
Stable FHIR Turtle was within 2%. Label and stable output digests agreed.

A separate two-pair, single-worker comparison of 0362e46 with 904e896
measured the copy fixes and direct decoding of full scans. Iteration
fell from 190 to 170 ms and unbound match from 197 to 171 ms. Both indexes
used 421 bytes per triple. The scan still constructs a Triple per result.
These timings measure single-threaded access to each graph.

Graph copies and default line writers
--------------------------------------

Use the statements workload to compare internal readers with public graph
iteration. It loads the schema.org shapes once per interpreter. Timings
exclude parsing and hashing. The comparison checks the iteration count
and digests of copied statements and serialized text.

.. code-block:: sh

    python benchmarks/fetch_data.py schemaorg-shapes
    python benchmarks/statement_reads.py schemaorg-shapes
    python3 benchmarks/submit_comparison.py --base 748af9f --only statements --pairs 7 --workers 1

On Onyx with CPython 3.15.3, seven pairs comparing 748af9f with 57fc786
on 24,039 triples gave these median times in milliseconds. The ratio is
the median of the individual paired ratios.

========================  ======  ======  =====
Operation                 Before  After   Ratio
========================  ======  ======  =====
Public iteration            6.08    5.97  0.991
Graph.addAll               23.82   21.74  0.930
Merge into empty graph     32.20   22.87  0.697
Dataset.add_graph          25.15   24.02  0.951
Dataset.addAll             32.93   31.78  0.938
N-Triples                  46.68   42.51  0.908
N-Quads                    59.66   53.88  0.906
Line-TriG                  54.20   44.11  0.812
========================  ======  ======  =====

The merge also benefits from batched insertion. Public iteration still
returns a Triple per statement. No benchmark here caches statements.
For reproduction, 301fb47 includes the measured copy and writer code
plus a separate fix for custom Resource matches.

Resource navigation
-------------------

Run these commands from the repository root. The generated catalogue
needs no downloads. Fetch the pinned inputs before running the examples.

.. code-block:: sh

    python benchmarks/resource_reads.py --size 3000
    python benchmarks/fetch_data.py schemaorg-shapes fhir-r5-examples obi doid
    python benchmarks/sample_resources.py schemaorg-shapes
    python benchmarks/sample_resources.py fhir-r5-examples
    python benchmarks/sample_resources.py fhir-r5-examples --pairs
    python benchmarks/sample_resources.py obi
    python benchmarks/sample_resources.py doid

The public readers in pymantic.examples walk SHACL property constraints
and lists, FHIR observations and coding lists, and named OWL classes with
their labels and parents. Each FHIR file gets a separate named graph to
keep repeated IRIs distinct across files. Timings exclude loading, building
the index and hashing the results. The job uses the same examples module
in both trees and checks the output digests.

To reproduce the Onyx comparison with the revision before the Resource
optimizations, run these jobs separately. The source tree at a71b1ba
matches the measured baseline 9251483 byte for byte.

.. code-block:: sh

    python3 benchmarks/submit_comparison.py --base a71b1ba --only resources --pairs 8 --workers 1
    python3 benchmarks/submit_comparison.py --base a71b1ba --only fhir-resources --only shape-resources --only doid-resources --only obi-resources --workers 4 --pairs 3

On Onyx with CPython 3.15.3, comparing 9251483 to 5b32434, the median
read times in milliseconds and median ratios over three pairs were as follows.

====================  =========  ======  ======  =====
Input                 Resources  Before  After   Ratio
====================  =========  ======  ======  =====
schemaorg-shapes          1,017   278.9   169.8  0.605
fhir-r5-examples            540    82.9    52.9  0.644
obi                       5,240   152.2    91.4  0.600
doid                     14,854   415.1   242.3  0.576
====================  =========  ======  ======  =====

The generated catalogue (9251483 against a5c79f8, eight pairs) took 45%
less time for scalar reads, 62% less for typed links, 49% less for
reverse lookups and 42% less for ordered traversal. All digests agreed.

The fhir-pairs task checks reverse Resource navigation against a forward
traversal of plain triples. Both found 547 cross-system pair occurrences
across 57 documents. Over three Onyx pairs from 9251483 to 21aeb62, median
reverse time fell from 780 to 543 ms. Forward traversal took 109 and 110 ms
respectively.

Frozen Resource reads
~~~~~~~~~~~~~~~~~~~~~

Compare the same revision with a mutable graph on the baseline side and
a frozen graph on the branch side. Both sides build the index before
timing. Freezing and parsing are excluded.

.. code-block:: sh

    python3 benchmarks/submit_comparison.py --base HEAD --only frozen-resources --only frozen-shapes --pairs 5 --workers 1

On Onyx with CPython 3.15.3 at 3c69843, median paired times for frozen
reads relative to mutable reads were 0.918 for properties, 0.925 for
scalars, 0.955 for ordered traversal, 0.964 for typed links, 0.970 for
reverse links, 0.983 for type lookup and 0.994 for schema.org shapes.
All result digests matched. These are single-threaded measurements.

A separate five-pair comparison against 5de9658 measured the cost to
mutable readers. The median ratio for schema.org shapes was 1.036 and
the generated catalogue ratios ranged from 0.931 to 1.029.

To reproduce these comparisons after commit cleanup, use 301fb47 for
the mutable baseline (identical to 5de9658) and the commit that adds
the frozen benchmarks for 3c69843. Only this README differs between
the latter two trees.

SKOS ancestor walks
-------------------

.. code-block:: sh

    python benchmarks/skos.py --depth 400
    python3 benchmarks/submit_comparison.py --base a71b1ba --only skos --pairs 5 --workers 1

This application rule runs once per skos:broader edge. A concept without
skos:related inherits the first related value found by following the first
parent in graph iteration order. SKOS itself does not imply this rule.
The generated graph includes a chain, a fork with two parents and a cycle.
Both walks stop on revisiting a concept. The cached walk remembers hits
and misses only within the pass. Both collect deductions before adding
them to the graph. Timings exclude graph construction and writes.

On Onyx with CPython 3.15.3 over five pairs from 9251483 to 8a05395,
the median repeated walk fell from 1,153 to 681 ms. With caching it fell
from 16.3 to 9.1 ms. The 400-edge chain deliberately maximizes repeated
work. Shallower vocabularies may benefit much less from caching.

Library of Congress Subject Headings
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: sh

    python benchmarks/skos.py --lcsh --repeat 1
    python3 benchmarks/submit_comparison.py --base a71b1ba --only lcsh --pairs 1 --workers 1

This opt-in workload downloads the SKOS N-Triples export from
https://id.loc.gov/download/ into benchmarks/data/lcsh.nt.gz. The Library
replaces the file periodically. The reader checks the December 2026
snapshot by SHA-256 on every run. Keep the cached file to reproduce it.

The graph contains all 302,131 broader links, 23,150 related links and
514,020 concept type assertions. The reader skips labels and change
history. Following the first parent depends on graph iteration order.
The rule produced 136,632 deductions, including duplicates for concepts
with multiple parents. All four runs agreed on the output digest and
104,573 distinct deductions. Adding them left nothing to infer on a
second pass.

One pair on Onyx with CPython 3.15.3 (9251483 to ae3242a) took 14.37
and 8.01 seconds for the repeated walk, and 8.49 and 4.51 seconds with
a per-pass cache. These are individual observations. The times cover
only the inference pass.

Use the GC profile to distinguish automatic pauses during inference from
the cost of a full collection with live results.

.. code-block:: sh

    python benchmarks/skos.py --lcsh --gc --repeat 1
    python3 benchmarks/submit_comparison.py --base a71b1ba --only lcsh-gc --pairs 1 --workers 1

The per-pass dictionary maps ancestor nodes to the first related node
or None for a miss. It holds references to graph terms. The reported
size is the shallow dictionary size at the end of the walk. The profile
keeps the dictionary alive after timing to compare full collections
before and after clearing it. Forced collections report the best of
three attempts and are excluded from inference time. The artifact logs
include automatic collection counts and elapsed time by generation.

In one profile on Onyx with CPython 3.15.3 at b6ff962, automatic GC took
16.56 ms of 7.905 s uncached and 12.83 ms of 4.476 s cached. Neither walk
triggered a generation 2 collection. The dictionary held 49,080 entries
in 2.50 MiB. Full collections took 2.00 ms before loading, 139.12 ms with
the graph, 153.82 ms with graph, results and cache, and 152.57 ms after
clearing the cache.

To compare the graph with its distinct terms alone, run the census.

.. code-block:: sh

    python benchmarks/skos.py --lcsh --census
    python3 benchmarks/submit_comparison.py --base 8d39dbe --only lcsh-census --pairs 1 --workers 1

On Onyx with CPython 3.15.3 (8d39dbe to 92a8738), additional tracked
objects fell from 4,795,345 to 514,104 and full collection time fell from
384 to 133 ms. Releasing the indexed graph dropped exactly two references
per distinct term across all 514,029 terms. The term dictionary stores
each term as a key and as a list entry. Retaining just the terms in a
list left 514,087 additional tracked objects. Full collection took 204 ms
in that state, so the timings cannot be subtracted to isolate index cost.
After releasing the list, both runs ended 60 objects above baseline.

JSON-LD parsing
---------------

Install the JSON-LD extra and PyLD in the same environment, then run
``python benchmarks/jsonld.py --nodes 1000 --repeat 5``. The script checks
dataset isomorphism before timing a generated document with an inline
vocabulary. Each row reports median elapsed time and a separate run's peak
Python allocations from tracemalloc. Native library allocations may be absent.
The totals include JSON decoding. Pymantic builds a Dataset and PyLD returns
its own RDF representation. The located-error row puts an invalid identifier
after the last valid node to exercise source lookup.

To compare with the previous public adapter, use a trusted checkout at
``95f0815`` and run the following from the current checkout::

    python benchmarks/jsonld.py --baseline ../pymantic-pr31 --nodes 1000 --runs 7 --repeat 11

The command imports the previous adapter from that checkout. Both parsers
use the same installed Pymantic primitives. The byte path includes the
stdlib JSON decode required by the old adapter. The decoded path uses the
same Python object for both. The previous adapter gets the official context
as decoded data from an offline loader. Schema.org mode uses its packaged
copy. The first Schema.org conversion in each interpreter is reported
separately, excluding interpreter startup and imports. Warm trials alternate
order. Times are medians of process medians. Ratios are the median and
range of old time divided by native time, so larger than one means faster.
Install ``pymantic[html]`` to include the five-script HTML extraction
measurement. HTML has no corresponding entry point in the previous adapter.
Set ``PYMANTIC_BASELINE`` to the trusted checkout path to include this
comparison in the benchmark smoke tests.
