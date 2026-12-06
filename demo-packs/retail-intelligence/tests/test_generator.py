"""Checks the generator: determinism, the fallback's shape, the declared rules and the synthetic operations."""
from __future__ import annotations

import json
from collections import Counter, defaultdict

import pytest

import generate
from catalog import CATEGORY_NAMES, category_of
from conftest import read_csv
from countries import ISO2, region_of
from names import is_syllable_word
from refunds import AUTO_LIMIT, LIVE_DAYS
from transactions import LINE_COLUMNS, line_kind

# Pinned output of `generate.py --seed 42 --profile quickstart --source synthetic`; update only on purpose.
FALLBACK_SEED42_CHECKSUM = "8d75d12371e14a8c6f11ecfa2faf94cfc6bb35d522a3790cc8c3cdaa98a330be"


def run(tmp_path, name, seed=7, profile="20000", source="synthetic"):
    return generate.generate(seed, profile, tmp_path / name, source=source)


def test_same_seed_gives_identical_files(tmp_path):
    first, second = run(tmp_path, "first"), run(tmp_path, "second")
    assert first["checksum"] == second["checksum"]
    for name in first["tables"]:
        assert (tmp_path / "first" / f"{name}.csv").read_bytes() == (tmp_path / "second" / f"{name}.csv").read_bytes()


def test_other_seed_gives_other_data(tmp_path):
    assert run(tmp_path, "first")["checksum"] != run(tmp_path, "other", seed=8)["checksum"]


def test_fallback_quickstart_matches_pinned_checksum(fallback_dir):
    report = json.loads((fallback_dir / "generation.json").read_text(encoding="utf-8"))
    assert report["checksum"] == FALLBACK_SEED42_CHECKSUM
    assert report["source"] == "synthetic" and report["now"] == "2011-12-09 12:50:00"


@pytest.mark.parametrize("profile", ["full", "99", "lots"])
def test_rejects_unsupported_synthetic_profiles(profile):
    with pytest.raises(ValueError):
        generate.resolve_lines(profile, "synthetic")


def test_named_profiles_mean_the_whole_workbook():
    assert generate.resolve_lines("quickstart", "online-retail-ii") is None
    assert generate.resolve_lines("full", "online-retail-ii") is None
    assert generate.resolve_lines("5000", "online-retail-ii") == 5000


def test_auto_falls_back_to_synthetic_without_the_file(tmp_path, monkeypatch):
    monkeypatch.setenv("ONLINE_RETAIL_XLSX", str(tmp_path / "absent" / "online_retail_II.xlsx"))
    report = run(tmp_path, "auto", source="auto")
    assert report["source"] == "synthetic" and "online_retail_sha256" not in report


def test_explicit_source_needs_the_file(tmp_path, monkeypatch):
    monkeypatch.setenv("ONLINE_RETAIL_XLSX", str(tmp_path / "absent.xlsx"))
    with pytest.raises(FileNotFoundError):
        run(tmp_path, "explicit", source="online-retail-ii")


def test_fallback_lines_have_the_source_shape(fallback_dir):
    lines = read_csv(fallback_dir / "order_lines.csv")
    assert tuple(lines[0]) == LINE_COLUMNS and len(lines) > 100_000
    assert {row["source"] for row in lines} == {"synthetic"}
    kinds = Counter(row["invoice_kind"] for row in lines)
    assert kinds["sale"] > 0 and kinds["cancellation"] > 0
    assert all(row["invoice_no"].startswith("C") == (row["invoice_kind"] == "cancellation") for row in lines)
    guests = sum(1 for row in lines if not row["customer_id"])
    assert 0.1 < guests / len(lines) < 0.35
    days = Counter(row["invoiced_at"][:10] for row in lines)
    assert min(days) == "2009-12-01" and max(days) == "2011-12-09"


def test_line_kind_rule():
    assert line_kind("POST", "500001", 1) == "postage" and line_kind("D", "C500001", -1) == "discount"
    assert line_kind("gift_0001_20", "500001", 1) == "voucher" and line_kind("85123A", "500001", 6) == "product"
    assert line_kind("85123A", "500001", -6) == "write_off" and line_kind("85123A", "C500001", -6) == "product"


def test_category_rule_and_country_codes():
    assert category_of("WHITE HANGING HEART T-LIGHT HOLDER") == "Lights and candles"
    assert category_of("PAPER CHAIN KIT 50'S CHRISTMAS") == "Seasonal"
    assert category_of("JUMBO BAG RED RETROSPOT") == "Bags and storage"
    assert category_of("INFLATABLE POLITICAL GLOBE") == "Other"
    assert set(CATEGORY_NAMES) >= {"Kitchen and dining", "Home decor", "Other"}
    assert ISO2["EIRE"] == "IE" and ISO2["RSA"] == "ZA" and "Unspecified" not in ISO2
    assert region_of("United Kingdom") == "United Kingdom" and region_of("Channel Islands") == "Europe"
    assert region_of("Japan") == "Rest of world" and region_of("Unspecified") == "Unknown"


def test_synthetic_names_are_syllable_words(fallback_dir):
    names = [row["name"] for row in read_csv(fallback_dir / "staff.csv")]
    names += [row["name"].split()[0] for table in ("warehouses", "suppliers")
              for row in read_csv(fallback_dir / f"{table}.csv")]
    words = [word for name in names for word in name.split()]
    assert words and all(is_syllable_word(word) for word in words)


def test_refund_requests_follow_their_rule(fallback_dir):
    lines = read_csv(fallback_dir / "order_lines.csv")
    amounts = defaultdict(float)
    for row in lines:
        if row["invoice_kind"] == "cancellation" and row["customer_id"]:
            amounts[row["invoice_no"]] -= int(row["quantity"]) * float(row["unit_price"])
    expected = {invoice for invoice, amount in amounts.items() if round(amount, 2) > 0}
    requests = read_csv(fallback_dir / "refund_requests.csv")
    assert {row["invoice_no"] for row in requests} == expected
    decisions = {row["refund_id"] for row in read_csv(fallback_dir / "refund_decisions.csv")}
    for row in requests:
        assert (row["policy"] == "auto") == (float(row["amount"]) < AUTO_LIMIT)
        if row["policy"] == "auto":
            assert row["approver"] == "policy" and row["refund_id"] not in decisions
        elif row["status"] == "requested":
            assert row["refund_id"] not in decisions
        else:
            assert row["refund_id"] in decisions
    open_recent = [row for row in requests if row["status"] == "requested"
                   and row["requested_at"] >= f"2011-12-{9 - LIVE_DAYS + 1:02d}"]
    assert open_recent, "the live queue needs open requests"


def test_stock_simulation_keeps_every_sale(fallback_dir):
    stock = read_csv(fallback_dir / "stock_levels.csv")
    assert stock and all(int(row["closing_units"]) >= 0 and int(row["backorder_units"]) >= 0 for row in stock)
    sold = Counter()
    for row in read_csv(fallback_dir / "order_lines.csv"):
        if (row["invoice_kind"] == "sale" and row["line_kind"] == "product" and int(row["quantity"]) > 0
                and float(row["unit_price"]) > 0):
            sold[row["stock_code"]] += int(row["quantity"])
    demand = Counter()
    for row in stock:
        demand[row["stock_code"]] += int(row["demand_units"])
    assert all(demand[code] == sold[code] for code in demand)
    orders = read_csv(fallback_dir / "replenishment_orders.csv")
    assert {row["status"] for row in orders} <= {"received", "open", "late"}
    assert all(row["received_on"] or row["status"] != "received" for row in orders)


def test_campaigns_lie_inside_the_data(fallback_dir):
    campaigns = read_csv(fallback_dir / "campaigns.csv")
    assert len(campaigns) >= 15
    assert all("2009-12-01" <= row["starts_on"] <= row["ends_on"] <= "2011-12-09" for row in campaigns)
