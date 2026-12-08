"""The loaded tables (only when ClickHouse runs): rows of both shops, the tenant column filled from the resource."""
from __future__ import annotations


def test_tables_hold_both_shops_and_every_row_has_a_tenant(clickhouse):
    for table in clickhouse.TABLES:
        rows = clickhouse.call(f"SELECT TenantId, count() FROM otel.{table} GROUP BY TenantId FORMAT TSV").split()
        tenants = set(rows[0::2])
        assert {"fernhill-uk", "fernhill-eu"} <= tenants, table
        assert "" not in tenants, table


def test_the_tenant_column_follows_the_resource_attribute(clickhouse):
    mismatch = clickhouse.call("SELECT count() FROM otel.otel_logs WHERE TenantId != ResourceAttributes['tenant.id']")
    assert int(mismatch.strip()) == 0
