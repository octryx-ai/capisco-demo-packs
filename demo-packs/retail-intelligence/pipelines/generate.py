"""Writes the invoice lines (Online Retail II or the synthetic fallback) and the pack's synthetic tables as CSV.

Usage: python3 pipelines/generate.py --source auto --profile quickstart --seed 42 --out data
The workbook is read once (streaming) after the licence gate and sha256 check; data/ is git-ignored.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import retail_source  # noqa: E402
from campaigns import CAMPAIGN_COLUMNS, build_campaigns  # noqa: E402
from catalog import CATEGORY_RULE, category_of  # noqa: E402
from countries import COUNTRY_COLUMNS, country_rows  # noqa: E402
from license_gate import LicenseGateClosed  # noqa: E402
from refunds import REFUND_RULE, build_refunds  # noqa: E402
from stock_simulation import STOCK_RULE, WAREHOUSE_RULE, build_stock  # noqa: E402
from synthetic_sales import build_rows  # noqa: E402
from transactions import LINE_COLUMNS, Line, LineNumbers, normalise  # noqa: E402

PROFILES = {"quickstart": 150_000, "standard": 1_000_000}
SOURCES = ("auto", "online-retail-ii", "synthetic")
SYNTHETIC_SOURCE = "synthetic"
PACK_DIR = Path(__file__).resolve().parent.parent
PRODUCT_COLUMNS = ("stock_code", "description", "category", "line_kind", "list_price", "first_sold", "last_sold",
                   "source")
CUSTOMER_COLUMNS = ("customer_id", "country", "first_seen", "source")


def resolve_lines(profile: str, source: str):
    """Number of invoice lines, or None for every line of the workbook (any named profile with the real file)."""
    if source != SYNTHETIC_SOURCE and profile in ("quickstart", "standard", "full"):
        return None
    if profile in PROFILES:
        return PROFILES[profile]
    if profile == "full":
        raise ValueError("'full' means every line of Online Retail II; for synthetic lines give a number")
    if not profile.isdigit() or int(profile) < 1000:
        raise ValueError(f"profile must be quickstart, standard, full or a number >= 1000, got {profile!r}")
    return int(profile)


def resolve_source(requested: str) -> str:
    """'auto' picks Online Retail II when its file exists at the configured path, otherwise the fallback."""
    if requested not in SOURCES:
        raise ValueError(f"source must be one of {', '.join(SOURCES)}")
    if requested == "auto":
        return retail_source.DATASET_ID if retail_source.available() else SYNTHETIC_SOURCE
    return requested


def source_rows(seed: int, limit, source: str, provenance: dict):
    if source == retail_source.DATASET_ID:
        path, digest = retail_source.open_verified()
        provenance.update(online_retail_sha256=digest, overlap_rule=retail_source.OVERLAP_RULE)
        stats = provenance.setdefault("read", {})
        for number, row in enumerate(retail_source.read_rows(path, stats)):
            if limit and number >= limit:
                break
            yield row
        return
    yield from build_rows(seed, limit)


def cell(value):
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    return value


def write_table(out: Path, name: str, columns: tuple, rows) -> int:
    with (out / f"{name}.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        count = 0
        for row in rows:
            writer.writerow([cell(v) for v in row])
            count += 1
    return count


def reference_tables(lines: list, source: str) -> dict:
    """Products (category by rule), countries and customers as seen in the invoice lines."""
    names, prices, seen = defaultdict(Counter), defaultdict(list), {}
    homes, firsts = defaultdict(Counter), {}
    for line in lines:
        names[line.stock_code][line.description] += 1
        if line.is_sale:
            prices[line.stock_code].append(line.unit_price)
            first, last = seen.get(line.stock_code, (line.invoiced_at, line.invoiced_at))
            seen[line.stock_code] = (min(first, line.invoiced_at), max(last, line.invoiced_at))
        if line.customer_id:
            homes[line.customer_id][line.country] += 1
            firsts.setdefault(line.customer_id, line.invoiced_at)
    kinds = {line.stock_code: line.line_kind for line in lines if line.line_kind not in ("write_off",)}
    products = []
    for code in sorted(names):
        described = [d for d, _ in names[code].most_common() if d] or [""]
        listed = sorted(prices[code])
        kind = kinds.get(code, "product")
        first, last = seen.get(code, ("", ""))
        products.append((code, described[0], category_of(described[0]) if kind == "product" else "Service",
                         kind, f"{listed[len(listed) // 2]:.2f}" if listed else "", first, last, source))
    customers = [(c, homes[c].most_common(1)[0][0], firsts[c], source) for c in sorted(homes)]
    return {"products": (PRODUCT_COLUMNS, products), "countries": (COUNTRY_COLUMNS, country_rows(
        {line.country for line in lines}, source)), "customers": (CUSTOMER_COLUMNS, customers)}


def generate(seed: int, profile: str, out: Path, source: str = "auto") -> dict:
    out.mkdir(parents=True, exist_ok=True)
    source = resolve_source(source)
    limit = resolve_lines(profile, source)
    provenance = {"source": source, "seed": seed, "profile": profile,
                  "rules": [CATEGORY_RULE, WAREHOUSE_RULE, STOCK_RULE, REFUND_RULE, "line-kind/v1"]}
    numbers, normalised = LineNumbers(), []
    for raw in source_rows(seed, limit, source, provenance):
        normalised.append(normalise(raw, numbers, source))
    lines = [Line(row) for row in normalised]
    now = max(line.invoiced_at for line in lines)
    tables = {"order_lines": (LINE_COLUMNS, normalised), **reference_tables(lines, source)}
    tables.update(build_stock(seed, lines))
    tables["campaigns"] = (CAMPAIGN_COLUMNS, build_campaigns(seed, min(l.invoiced_at for l in lines).date(),
                                                             now.date()))
    tables.update(build_refunds(seed, lines, now))
    counts = {name: write_table(out, name, columns, rows) for name, (columns, rows) in tables.items()}
    digest = hashlib.sha256()
    for name in sorted(counts):
        digest.update((out / f"{name}.csv").read_bytes())
    provenance.update(lines=counts["order_lines"], now=cell(now), tables=counts, checksum=digest.hexdigest())
    (out / "generation.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    return provenance


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--profile", default="quickstart")
    parser.add_argument("--source", default="auto", choices=SOURCES)
    parser.add_argument("--out", type=Path, default=PACK_DIR / "data")
    args = parser.parse_args(argv)
    try:
        report = generate(args.seed, args.profile, args.out, args.source)
    except LicenseGateClosed as closed:
        print(f"licence gate closed: {closed}")
        return 3
    except retail_source.ChecksumMismatch as refused:
        print(f"refused: {refused}")
        return 4
    except (ValueError, FileNotFoundError) as error:
        parser.error(str(error))
    print(f"source {report['source']}: {report['lines']} invoice lines up to {report['now']}")
    for name, count in report["tables"].items():
        print(f"  {name:<22} {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
