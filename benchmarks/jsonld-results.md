# JSON-LD parsing on 26 December 2026

The original native implementation regressed on repeated Schema.org inputs.
It decoded and processed the entire bundled context on every parse. A local
profile of the paired benchmark attributed 0.457 of the 0.513 seconds in
context processing to term definition. The pinned context contains more
than 3,000 `@id` mappings.

The parser now builds the bundled vocabulary once per processing mode and
copies the term map into each eligible parse. Local definitions, source
locations, base IRIs and blank nodes stay separate. Contexts with existing
terms or vocabulary still use ordinary context processing. The optimization
applies only to the bundled Schema.org context.

## Was the slowdown real?

Median milliseconds per document for repeated byte input. Each comparison
used a fresh set of processes, so the previous adapter has two measurements.

| Machine and input | PyLD before | Native before | PyLD after | Native after |
| --- | ---: | ---: | ---: | ---: |
| MacBook M5, 2 quads | 3.337 | 10.092 | 3.403 | 0.043 |
| Onyx, 2 quads | 6.724 | 23.277 | 6.637 | 0.092 |
| MacBook M5, 2,000 quads | 20.186 | 23.096 | 20.754 | 10.987 |
| Onyx, 2,000 quads | 43.967 | 51.861 | 43.626 | 23.125 |

All seven processes on each machine showed the initial slowdown and the
subsequent improvement. The large warm speedup on tiny inputs comes from
reusing definitions. It does not predict first-use cost or JSON decoding speed.

## Final paired comparison

Byte input includes JSON decoding. Each cell gives the median paired speedup
over the previous public adapter and the range across processes. Above 1×
means the native parser finished faster.

| Input | MacBook M5, Darwin arm64 | Onyx, Linux x86-64 |
| --- | ---: | ---: |
| First Schema.org parse | 1.06× (1.05–1.18) | 0.99× (0.93–1.07) |
| Small inline vocabulary | 1.68× (1.63–1.74) | 1.45× (1.42–1.47) |
| Inline vocabulary, 1,000 people | 1.56× (1.56–1.58) | 1.58× (1.55–1.60) |
| 100-element RDF list | 1.21× (1.21–1.24) | 1.23× (1.20–1.23) |
| Warm Schema.org, 1 person | 75.82× (62.27–89.27) | 72.38× (71.45–75.35) |
| Warm Schema.org, 1,000 people | 1.91× (1.86–1.92) | 1.90× (1.87–1.93) |

First-use medians were 11.26 ms with PyLD and 10.71 ms native on the MacBook,
25.75 ms with PyLD and 26.17 ms native on Onyx. The Onyx range includes
both a slight slowdown and a slight speedup. For callers already supplying
decoded objects, the warm 1,000-person Schema.org speedups were 1.86× and
1.89× respectively.

The five-script HTML workload originally took 0.145 ms on the MacBook
and 0.326 ms on Onyx. Those measurements used Python's HTML parser.
A separate MacBook run at `0bbb6fd` with Selectolax 1.0.2 took 0.125 ms
for extraction and RDF conversion using the same seven-process protocol.
These are separate runs on a small synthetic page. The PyLD adapter has
no equivalent HTML entry point.

## Reproduction

Use the [paired benchmark instructions](README.rst#json-ld-parsing) with
the previous adapter from `95f0815`, and the benchmark script from `533f740`.
Run it with `PYTHONPATH` pointing first at the `src` directory of `84924d9`
and then that of `533f740`. Each invocation uses seven fresh interpreters,
eleven paired samples per warm measurement and one first-use sample per
interpreter. The benchmark checks dataset isomorphism and alternates order.

Both hosts used Python 3.13.15, jiter 0.21.0, PyLD 3.3.0 and rfc8785 0.1.4.
Onyx ran the Python slim image via allmyram with two CPUs and 2 GiB of
memory. Peak job usage was 158.2 MiB. Context access was offline, with
predecoded context data provided to PyLD. Inputs were synthetic and
measurements exclude interpreter startup, imports and network latency.
The MacBook also had a GraalPy test process running during the comparison.
