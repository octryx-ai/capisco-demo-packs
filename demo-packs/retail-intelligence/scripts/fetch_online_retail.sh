#!/bin/sh
# Downloads Online Retail II from the UCI repository and checks both checksums from datasets/sources.yaml.
# Run it yourself: the data is downloaded from its source and never stored in this repository.
set -eu

REPO_ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
TARGET="${ONLINE_RETAIL_DIR:-$REPO_ROOT/data/external/online-retail-ii}"
URL="https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
ZIP_SHA256="572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb"
XLSX_SHA256="bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980"

sha256() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

mkdir -p "$TARGET"
curl -fsSL -o "$TARGET/online_retail_ii.zip" "$URL"
[ "$(sha256 "$TARGET/online_retail_ii.zip")" = "$ZIP_SHA256" ] || { echo "Checksum of the zip differs from sources.yaml; refusing." >&2; exit 1; }
unzip -o -q "$TARGET/online_retail_ii.zip" online_retail_II.xlsx -d "$TARGET"
[ "$(sha256 "$TARGET/online_retail_II.xlsx")" = "$XLSX_SHA256" ] || { echo "Checksum of online_retail_II.xlsx differs from sources.yaml; refusing." >&2; exit 1; }
echo "Online Retail II ready: $TARGET/online_retail_II.xlsx (CC BY 4.0, see DATA-LICENSES.md)"
