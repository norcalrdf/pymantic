"""Send the current checkout and a committed baseline to Onyx."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def snapshot_path(path):
    """Name a staged file relative to the remote working directory."""
    return str(path.resolve().relative_to(Path.cwd()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base",
        default="origin/compare/isomorphism-and-stable-output",
        help="local git revision for the old index",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the job without submitting"
    )
    parser.add_argument("--tests", action="store_true", help="run the tests alone")
    args, extra = parser.parse_known_args()
    if args.tests and extra:
        parser.error("tests do not take benchmark options")
    if subprocess.check_output(["git", "status", "--porcelain"]):
        parser.error("run from a clean checkout to identify the measured code")
    base = subprocess.check_output(
        ["git", "rev-parse", "--verify", args.base + "^{commit}"], text=True
    ).strip()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    print(f"base {base} branch {head}", flush=True)
    # Only the working tree is sent. Stage the second source tree in the
    # snapshot, then release the local staging directory after submission.
    with tempfile.TemporaryDirectory(dir=".", prefix="comparison-") as stage:
        archive = Path(stage) / "base.tar"
        subprocess.run(["git", "archive", "-o", str(archive), base, "src"], check=True)
        command = [
            "allmyram",
            "run",
            "--runner",
            "onyx",
            "--compose-file",
            "compose.allmyram.yaml",
            "--cpus",
            "2" if args.tests else "8",
            "--memory",
            "2G" if args.tests else "16G",
            "--time-limit",
            "15m" if args.tests else "1h",
            "--dry-run" if args.dry_run else "--detach",
            "--",
            "bash",
            "benchmarks/prepare_comparison.sh",
            snapshot_path(archive),
            base,
            head,
        ]
        subprocess.run(command + (["--tests"] if args.tests else extra), check=True)


if __name__ == "__main__":
    main()
