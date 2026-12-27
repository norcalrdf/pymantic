# W3C JSON-LD test suite

The upstream revision is
[`fd4f7eb41f679fb73a54923143c473c3a1d06093`](https://github.com/w3c/json-ld-api/tree/fd4f7eb41f679fb73a54923143c473c3a1d06093/tests),
dated 2026-11-18. The suite license is in [LICENSE.md](LICENSE.md).
The upstream runner instructions are in [README.md](README.md).

The seven JSON-LD manifests preserve all 1,284 entries. The parser uses these
fixture directories and counts.

| Manifest | Entries | Parser cases | Exclusions |
| --- | ---: | ---: | --- |
| expand | 389 | 389 | |
| toRdf | 468 | 468 | |
| remote-doc | 18 | 18 | |
| html | 50 | 41 | 4 compaction, 5 flattening |
| compact | 247 | 0 | Compaction |
| flatten | 58 | 0 | Public flattening |
| fromRdf | 54 | 0 | RDF-to-JSON-LD serialization |

The JSON manifest counts were recorded independently with
`jq '.sequence | length' tests/*-manifest.jsonld` in the pinned checkout.
The published HTML indexes omit the `tdi13` scoped-direction case from both
expansion and toRdf. The JSON expansion manifest repeats the identical
`#t0133` entry. The reader preserves both occurrences in sequence order.

`cases("expand")`, `cases("toRdf")`, `cases("remote-doc")` and `cases("html")`
in `manifests.py` yield local fixture paths, original URLs and metadata.
`Case.algorithm` selects expansion or RDF conversion within the HTML manifest.
`Case.options` retains the original option names including fixture HTTP
headers, feature annotations and options with manifest-relative URLs.
`Case.manifest_base` resolves those URLs. `excluded_cases()` yields each
excluded identifier and its reason. Conformance results can be reported against
the 916 applicable entries.

To reproduce the vendored files into an empty directory from a local Git
checkout of the upstream repository, run the following command with
`destination` set to its absolute directory path. The archive exports the
committed files and preserves the input layout for relative IRIs.

```sh
git archive fd4f7eb41f679fb73a54923143c473c3a1d06093 \
  tests/expand tests/toRdf tests/remote-doc tests/html \
  'tests/*-manifest.jsonld' tests/manifest.jsonld tests/context.jsonld \
  tests/README.md tests/LICENSE.md | tar -x -C "$destination" --strip-components 1
```
