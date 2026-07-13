#!/usr/bin/env bash
# Generate a batch of synthetic patients spread across several US states.
# Each state is a separate Synthea run (Synthea generates one state per
# invocation); the runs are then merged into flat csv/, fhir/ and metadata/
# folders. The batch is fully reproducible: same arguments -> identical
# clinical data (only metadata/ files carry run timestamps).
#
# Usage: ./scripts/generate-batch.sh <output-dir> <base-seed> [reference-date YYYYMMDD]
set -euo pipefail

OUT="${1:?usage: generate-batch.sh <output-dir> <base-seed> [reference-date]}"
BASE_SEED="${2:?usage: generate-batch.sh <output-dir> <base-seed> [reference-date]}"
REF_DATE="${3:-20260713}"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
JAR="$REPO_ROOT/tools/synthea/synthea-with-dependencies.jar"

"$REPO_ROOT/scripts/get-synthea.sh"

rm -rf "$OUT"
RUNS="$OUT/.runs"

# state:living-population pairs; one Synthea run each, seeded base+index.
COHORTS=(
    "Massachusetts:3"
    "California:3"
    "Texas:2"
    "Washington:2"
)

i=0
for cohort in "${COHORTS[@]}"; do
    state="${cohort%%:*}"
    pop="${cohort##*:}"
    seed=$((BASE_SEED + i))
    echo ">>> Generating $pop patients in $state (seed $seed)"
    java -jar "$JAR" \
        -p "$pop" \
        -s "$seed" \
        -cs "$seed" \
        -r "$REF_DATE" \
        -c "$REPO_ROOT/config/synthea.properties" \
        --exporter.baseDirectory="$RUNS/$i-$state" \
        "$state"
    i=$((i + 1))
done

uv run python "$REPO_ROOT/scripts/merge_synthea_runs.py" "$OUT" "$RUNS"/*
rm -rf "$RUNS"

echo "Batch complete: $OUT"
