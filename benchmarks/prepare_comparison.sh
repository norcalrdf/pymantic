#!/usr/bin/env bash
# Called by submit_comparison.py inside the allmyram snapshot.
set -euo pipefail
mkdir base
tar -xf "$1" -C base
# Run the same sample readers against both versions of the Resource API.
cp src/pymantic/examples.py base/src/pymantic/examples.py
printf 'base %s\nbranch %s\n' "$2" "$3" | tee "$ALLMYRAM_ARTIFACTS/environment.txt"
shift 3
python -VV | tee -a "$ALLMYRAM_ARTIFACTS/environment.txt"
python -m venv /cache/venv
source /cache/venv/bin/activate
timeout 300 python -m pip install --disable-pip-version-check -q '.[testing,jsonld]'
python -m pip list --format=freeze >> "$ALLMYRAM_ARTIFACTS/environment.txt"
echo "Environment ready after ${SECONDS}s"
if [[ ${1:-} == --tests ]]; then
    PYTHONPATH=src timeout 600 python -m pytest -q tests benchmarks/test_comparison.py | tee "$ALLMYRAM_ARTIFACTS/tests.txt"
    exit
fi
mkdir -p /cache/data
ln -s /cache/data benchmarks/data
exec python benchmarks/run_comparison.py "$@"
