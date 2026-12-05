#!/bin/sh
# Downloads AI4I 2020 from the UCI repository and checks both checksums from datasets/sources.yaml.
# Run it yourself: the data is downloaded from its source and never stored in this repository.
set -eu

REPO_ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
TARGET="${AI4I_DIR:-$REPO_ROOT/data/external/ai4i-2020}"
URL="https://archive.ics.uci.edu/static/public/601/ai4i+2020+predictive+maintenance+dataset.zip"
ZIP_SHA256="f601f14294bcf190f9d720676b7f0aea46a26cde9ab8ebc7b4f8174d9d26b252"
CSV_SHA256="dc6630cd9b1f0f853922fad78a1b6436570d3f1ec863f1dd5c4340ac56bc8a8e"

sha256() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

mkdir -p "$TARGET"
curl -fsSL -o "$TARGET/ai4i2020.zip" "$URL"
[ "$(sha256 "$TARGET/ai4i2020.zip")" = "$ZIP_SHA256" ] || { echo "Checksum of the zip differs from sources.yaml; refusing." >&2; exit 1; }
unzip -o -q "$TARGET/ai4i2020.zip" ai4i2020.csv -d "$TARGET"
[ "$(sha256 "$TARGET/ai4i2020.csv")" = "$CSV_SHA256" ] || { echo "Checksum of ai4i2020.csv differs from sources.yaml; refusing." >&2; exit 1; }
echo "AI4I 2020 ready: $TARGET/ai4i2020.csv (CC BY 4.0, see DATA-LICENSES.md)"
