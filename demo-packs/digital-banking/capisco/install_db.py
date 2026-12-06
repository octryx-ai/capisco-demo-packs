"""Creates the database role Capisco connects with and grants it exactly what db_roles.sql lists."""
from __future__ import annotations

import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pipelines"))

from db_connection import demo_dsn  # noqa: E402

READER = "capisco_bank_reader"
ROLES_SQL = HERE / "db_roles.sql"


def connect_admin():
    """Connects as the demo database owner (BANK_DSN or the compose defaults), not as the Capisco role."""
    import psycopg

    return psycopg.connect(demo_dsn(), autocommit=False)


def new_password() -> str:
    return secrets.token_urlsafe(24)


def set_password(cursor, role: str, password: str) -> None:
    from psycopg import sql

    cursor.execute(sql.SQL("ALTER ROLE {} WITH PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))


def ensure_role(explicit: str | None) -> dict:
    """Creates the role if missing and applies the grants; an existing role keeps its password unless one is given."""
    from psycopg import sql

    known, created = None, False
    with connect_admin() as connection, connection.cursor() as cursor:
        for schema, hint in (("banking", "run `make quickstart` in the pack first"),
                             ("banking_cockpit", "run `make cockpit` in the pack")):
            cursor.execute("SELECT to_regnamespace(%s) IS NOT NULL", (schema,))
            if not cursor.fetchone()[0]:
                raise SystemExit(f"schema {schema} is missing; {hint}")
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (READER,))
        if not cursor.fetchone():
            known = explicit or new_password()
            cursor.execute(sql.SQL("CREATE ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT "
                                   "PASSWORD {}").format(sql.Identifier(READER), sql.Literal(known)))
            created = True
        elif explicit:
            known = explicit
            set_password(cursor, READER, known)
        cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(connection.info.dbname), sql.Identifier(READER)))
        cursor.execute(ROLES_SQL.read_text(encoding="utf-8"))
        connection.commit()
        return {"created": created, "database": connection.info.dbname, "password": known}


def rotate_password() -> str:
    password = new_password()
    with connect_admin() as connection, connection.cursor() as cursor:
        set_password(cursor, READER, password)
        connection.commit()
    return password


def check_boundaries() -> list:
    """Proves from the catalogue that the role reads the two schemas and can change nothing."""
    problems = []
    with connect_admin() as connection, connection.cursor() as cursor:
        def holds(statement, *args):
            cursor.execute(statement, args)
            return cursor.fetchone()[0]

        relations = [row[0] for row in cursor.execute(
            "SELECT format('%I.%I', n.nspname, c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname IN ('banking', 'banking_cockpit') AND c.relkind IN ('r', 'v', 'm')").fetchall()]
        for relation in relations:
            if not holds("SELECT has_table_privilege(%s, %s, 'SELECT')", READER, relation):
                problems.append(f"reader cannot read {relation}")
            for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                if holds("SELECT has_table_privilege(%s, %s, %s)", READER, relation, privilege):
                    problems.append(f"reader has {privilege} on {relation}")
        settings = holds("SELECT coalesce(array_to_string(rolconfig, ','), '') FROM pg_roles WHERE rolname = %s", READER)
        if "default_transaction_read_only=on" not in settings:
            problems.append("reader sessions are not read-only by default")
    return problems


def drop_role() -> bool:
    from psycopg import sql

    with connect_admin() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT oid FROM pg_roles WHERE rolname = %s", (READER,))
        found = cursor.fetchone()
        if not found:
            return False
        cursor.execute("SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE usesysid = %s", (found[0],))
        cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(READER)))
        cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(READER)))
        connection.commit()
    return True
