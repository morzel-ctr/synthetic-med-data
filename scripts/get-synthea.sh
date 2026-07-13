#!/usr/bin/env bash
# Fetch the pinned Synthea release JAR (not committed to git) and verify its checksum.
set -euo pipefail

SYNTHEA_VERSION="v4.0.0"
SYNTHEA_SHA256="ed43c20ad40ba5c3bc724503a5af032715fe3c491620b766148e7c2361e6ecc1"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
JAR="$REPO_ROOT/tools/synthea/synthea-with-dependencies.jar"
URL="https://github.com/synthetichealth/synthea/releases/download/$SYNTHEA_VERSION/synthea-with-dependencies.jar"

if [[ -f "$JAR" ]] && echo "$SYNTHEA_SHA256  $JAR" | sha256sum -c --quiet - 2>/dev/null; then
    echo "Synthea $SYNTHEA_VERSION already present: $JAR"
    exit 0
fi

echo "Downloading Synthea $SYNTHEA_VERSION..."
mkdir -p "$(dirname "$JAR")"
curl -fL -o "$JAR" "$URL"
echo "$SYNTHEA_SHA256  $JAR" | sha256sum -c -
echo "Done: $JAR"
