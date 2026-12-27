"""Run paired graph benchmarks from the repository root. See benchmarks/README.rst."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
from time import monotonic

FHIR = "fhir-r5-examples"
SHAPES = "schemaorg-shapes"
# Longest first. Each pair owns one worker and runs one interpreter at a time.
TASKS = {
    "memory": ("graph_index", FHIR, "--retained-only"),
    "fhir": ("graph_index", FHIR),
    "serialization": ("timing", FHIR),
    "dataset": ("graph_index", "--dataset-only"),
    "doid": ("graph_index", "doid"),
    "doid-times": ("timing", "doid"),
    "obi": ("graph_index", "obi"),
    "obi-times": ("timing", "obi"),
    "shapes": ("graph_index", SHAPES),
    "shapes-times": ("timing", SHAPES, SHAPES + "-100", SHAPES + "-400"),
    "other": ("timing", "fhir-r5-ontology", "brick"),
    "resources": ("resource_reads",),
    "frozen-resources": ("resource_reads",),
    "frozen-shapes": ("sample_resources", SHAPES),
    "statements": ("statement_reads", SHAPES),
    "skos": ("skos",),
    "lcsh": ("skos", "--lcsh"),
    "lcsh-gc": ("skos", "--lcsh", "--gc"),
    "lcsh-census": ("skos", "--lcsh", "--census"),
    "fhir-resources": ("sample_resources", FHIR),
    "fhir-pairs": ("sample_resources", FHIR, "--pairs"),
    "shape-resources": ("sample_resources", SHAPES),
    "obi-resources": ("sample_resources", "obi"),
    "doid-resources": ("sample_resources", "doid"),
    "cycle": ("timing", "cycle-80"),
    "rdfc": ("timing", "rdfc10", "--what", "labels"),
}


def order(pair):
    return ("base", "src") if pair % 2 else ("src", "base")


def summary(pairs):
    base, new = zip(*pairs)
    ratios = [b / a for a, b in pairs if a]
    return median(base), median(new), median(ratios) if ratios else None


def metrics(output):
    """Read one graph report or a group of timing reports, keeping digest checks."""
    values = {}
    for line in output.splitlines():
        if "skipped:" in line:
            raise ValueError(line)
        fields = line.split()
        if "best" in fields:
            pos = fields.index("best")
            key = " ".join(fields[:pos])
            digest = None
            if fields[1] in ("labels", "stable", "turtle", "resource", "statements"):
                if fields[1] != "turtle":
                    digest = fields[pos + 3]
            else:
                key += " " + fields[pos + 2]
            values[key] = float(fields[pos + 1]), digest
        elif line.endswith("Undecidable"):
            values[" ".join(fields[:2])] = 0, "Undecidable"
        elif " in the graph" in line or " in the dataset" in line:
            if "as a dataset" in line and " 2368 files, 6 skipped " not in line:
                raise ValueError(f"unexpected FHIR files: {line}")
            count, unit = re.search(r"(\d+) (triples|quads),", line).groups()
            values[unit] = int(count), count
        elif fields and fields[0] in ("retained", "memory"):
            values[fields[0] + " bytes"] = float(fields[1]), None
            if fields[0] == "retained":
                values["retained objects"] = float(fields[3]), None
        elif fields and fields[0] == "gc":
            values["tracked objects"] = float(fields[1]), None
            values["gc ms"] = float(fields[-2]), None
    if not values:
        raise ValueError("no metrics")
    return values


def validate(base, new):
    if not base or base.keys() != new.keys():
        raise ValueError("different metrics")
    for key in base:
        if base[key][1] != new[key][1]:
            raise ValueError(f"{key} digest or count mismatch")


def run_step(task, tree, pair, out):
    script, *args = TASKS[task]
    if task.startswith("frozen-") and tree == "src":
        args.append("--freeze")
    path = Path("base/src" if tree == "base" else "src").resolve()
    log = out / f"{task}-{pair}-{tree}.log"
    start = monotonic()
    with log.open("w") as stream:
        result = subprocess.run(
            [sys.executable, f"benchmarks/{script}.py", *args, "--repeat", "1"],
            env=dict(os.environ, PYTHONPATH=str(path)),
            stdout=stream,
            stderr=subprocess.STDOUT,
            timeout=900,
        )
    print(f"{log.name} exit {result.returncode} {monotonic()-start:.1f}s", flush=True)
    result.check_returncode()
    output = log.read_text()
    if not output.startswith(f"pymantic from {path}/pymantic/"):
        raise ValueError(f"wrong import in {log}")
    return metrics(output)


def measure(task, pair, out):
    sides = {tree: run_step(task, tree, pair, out) for tree in order(pair)}
    base, new = sides["base"], sides["src"]
    validate(base, new)
    return {
        key: (base[key][0], new[key][0])
        for key in base
        if base[key][1] != "Undecidable"
    }


def run(tasks, pairs, workers, out):
    rows = {}
    failures = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for pair in range(1, pairs + 1):
            jobs = {
                pool.submit(measure, task, pair, out): task
                for task in tasks
                if pair == 1 or task != "memory"
            }
            for job in as_completed(jobs):
                task = jobs[job]
                try:
                    values = job.result()
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    failures.append(f"{task} pair {pair} failed: {error}")
                    print(failures[-1], flush=True)
                    continue
                for key, observation in values.items():
                    rows.setdefault(f"{task} / {key}", []).append(observation)
                key = next(
                    (k for k in ("load s", "retained bytes") if k in values),
                    next(iter(values)),
                )
                a, b = values[key]
                print(f"{task} pair {pair}/{pairs} {key} {a:g} -> {b:g}", flush=True)
                (out / "pairs.json").write_text(json.dumps(rows, indent=2))
    with (out / "summary.md").open("w") as report:
        print("| Measurement | Pairs | Base | Branch | Median ratio |", file=report)
        print("|---|---:|---:|---:|---:|", file=report)
        for name, observations in sorted(rows.items()):
            a, b, ratio = summary(observations)
            factor = f"{ratio:.3f}" if ratio is not None else "n/a"
            print(
                f"| {name} | {len(observations)} | {a:g} | {b:g} | {factor} |",
                file=report,
            )
        print("", *failures, sep="\n", file=report)
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only", choices=TASKS, action="append", help="repeat to combine workloads"
    )
    parser.add_argument(
        "--pairs", type=int, default=3, help="paired observations (default 3)"
    )
    parser.add_argument(
        "--workers", type=int, default=4, help="concurrent workloads (default 4)"
    )
    args = parser.parse_args()
    if min(args.pairs, args.workers) < 1:
        parser.error("pairs and workers must be positive")
    # The library replaces its bulk export periodically. Keep it opt-in.
    tasks = list(
        dict.fromkeys(
            args.only or [t for t in TASKS if not t.startswith(("lcsh", "frozen-"))]
        )
    )
    out = Path(os.environ["ALLMYRAM_ARTIFACTS"])
    datasets = {
        name
        for task in tasks
        for name in TASKS[task]
        if name in (FHIR, SHAPES, "obi", "doid", "fhir-r5-ontology", "brick")
    }
    if "dataset" in tasks:
        datasets.add(FHIR)
    if datasets:
        subprocess.run(
            [sys.executable, "benchmarks/fetch_data.py", *sorted(datasets)],
            timeout=600,
            check=True,
        )
    return run(tasks, args.pairs, args.workers, out)


if __name__ == "__main__":
    sys.exit(main())
