"""Creates the two database roles Capisco connects with and grants them exactly what db_roles.sql lists."""
from __future__ import annotations

import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pipelines"))

from db_connection import demo_dsn  # noqa: E402

READER = "capisco_retail_reader"
WRITER = "capisco_refund_writer"
ROLES = (READER, WRITER)
ROLES_SQL = HERE / "db_roles.sql"


def connect_admin():
    """Connects as the demo database owner (RETAIL_DSN or the compose defaults), not as a Capisco role."""
    import psycopg

    return psycopg.connect(demo_dsn(), autocommit=False)


def new_password() -> str:
    return secrets.token_urlsafe(24)


def set_password(cursor, role: str, password: str) -> None:
    from psycopg import sql

    cursor.execute(sql.SQL("ALTER ROLE {} WITH PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))


def ensure_roles(explicit: dict) -> dict:
    """Creates missing roles and applies the grants; an existing role keeps its password unless one is given.

    Returns the database name, the roles created and the passwords this run knows, so re-runs keep Capisco's
    connections valid.
    """
    from psycopg import sql

    known, created = {}, []
    with connect_admin() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('retail.refund_requests') IS NOT NULL")
        if not cursor.fetchone()[0]:
            raise SystemExit("schema retail is not loaded; run `make quickstart` in the pack first")
        cursor.execute("SELECT to_regclass('retail_cockpit.customer_summary') IS NOT NULL")
        if not cursor.fetchone()[0]:
            raise SystemExit("schema retail_cockpit is incomplete; run `make quickstart` in the pack again")
        for role in ROLES:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
            if not cursor.fetchone():
                known[role] = explicit.get(role) or new_password()
                cursor.execute(sql.SQL("CREATE ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT "
                                       "PASSWORD {}").format(sql.Identifier(role), sql.Literal(known[role])))
                created.append(role)
            elif explicit.get(role):
                known[role] = explicit[role]
                set_password(cursor, role, known[role])
            cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(connection.info.dbname), sql.Identifier(role)))
        cursor.execute(ROLES_SQL.read_text(encoding="utf-8"))
        connection.commit()
        return {"created": created, "database": connection.info.dbname, "passwords": known}


def rotate_password(role: str) -> str:
    """Gives a role a new random password (when Capisco holds no working one) and returns it."""
    password = new_password()
    with connect_admin() as connection, connection.cursor() as cursor:
        set_password(cursor, role, password)
        connection.commit()
    return password


def check_boundaries() -> list:
    """Proves the boundary from the catalogue: reader only reads, writer only updates two refund_requests columns.

    Covers the tables of schema retail and the tables and views of schema retail_cockpit.
    """
    problems = []
    with connect_admin() as connection, connection.cursor() as cursor:
        def holds(statement, *args):
            cursor.execute(statement, args)
            return cursor.fetchone()[0]

        tables = [row[0] for row in cursor.execute(
            "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables WHERE schemaname IN ('retail', 'retail_cockpit') "
            "UNION ALL SELECT format('retail_cockpit.%I', viewname) FROM pg_views "
            "WHERE schemaname = 'retail_cockpit'").fetchall()]
        for table in tables:
            if not holds("SELECT has_table_privilege(%s, %s, 'SELECT')", READER, table):
                problems.append(f"reader cannot read {table}")
            for role in ROLES:
                for privilege in ("INSERT", "DELETE", "TRUNCATE"):
                    if holds("SELECT has_table_privilege(%s, %s, %s)", role, table, privilege):
                        problems.append(f"{role} has {privilege} on {table}")
            if holds("SELECT has_any_column_privilege(%s, %s, 'UPDATE')", READER, table):
                problems.append(f"reader may update {table}")
            if table != "retail.refund_requests" and holds("SELECT has_any_column_privilege(%s, %s, 'SELECT')",
                                                           WRITER, table):
                problems.append(f"writer may read {table}")
        for column in ("status", "approver"):
            if not holds("SELECT has_column_privilege(%s, 'retail.refund_requests', %s, 'UPDATE')", WRITER, column):
                problems.append(f"writer cannot update refund_requests.{column}")
        for column in ("amount", "customer_id", "reason", "policy", "refunded_at", "invoice_no"):
            if holds("SELECT has_column_privilege(%s, 'retail.refund_requests', %s, 'UPDATE')", WRITER, column):
                problems.append(f"writer may update refund_requests.{column}")
        settings = holds("SELECT coalesce(array_to_string(rolconfig, ','), '') FROM pg_roles WHERE rolname = %s",
                         READER)
        if "default_transaction_read_only=on" not in settings:
            problems.append("reader sessions are not read-only by default")
    return problems


def drop_roles() -> list:
    """Ends the roles' sessions, then removes both roles and their grants (used by uninstall)."""
    from psycopg import sql

    dropped = []
    with connect_admin() as connection, connection.cursor() as cursor:
        for role in ROLES:
            cursor.execute("SELECT oid FROM pg_roles WHERE rolname = %s", (role,))
            found = cursor.fetchone()
            if not found:
                continue
            # A session outlives DROP ROLE and keeps failing with "permission denied"; end it first.
            cursor.execute("SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE usesysid = %s",
                           (found[0],))
            cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
            cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
            dropped.append(role)
        connection.commit()
    return dropped
