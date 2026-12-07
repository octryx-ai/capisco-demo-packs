"""Creates the database roles Capisco connects with and grants them exactly what db_roles.sql lists."""
from __future__ import annotations

import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pipelines"))

from db_connection import demo_dsn  # noqa: E402

READER = "capisco_desk_reader"
WRITER = "capisco_desk_writer"
ROLES = (READER, WRITER)
ROLES_SQL = HERE / "db_roles.sql"
SCHEMAS = ("servicedesk", "servicedesk_cockpit")


def connect_admin():
    """Connects as the demo database owner (DESK_DSN or the compose defaults), not as a Capisco role."""
    import psycopg

    return psycopg.connect(demo_dsn(), autocommit=False)


def new_password() -> str:
    return secrets.token_urlsafe(24)


def set_password(cursor, role: str, password: str) -> None:
    from psycopg import sql

    cursor.execute(sql.SQL("ALTER ROLE {} WITH PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))


def ensure_roles(explicit: dict) -> dict:
    """Creates missing roles and applies the grants; an existing role keeps its password unless one is given.

    Returns {role: password or None (unknown, kept)} and the database name."""
    from psycopg import sql

    known, created = {}, []
    with connect_admin() as connection, connection.cursor() as cursor:
        for schema, hint in (("servicedesk", "run `make quickstart` in the pack first"),
                             ("servicedesk_cockpit", "run `make cockpit` in the pack")):
            cursor.execute("SELECT to_regnamespace(%s) IS NOT NULL", (schema,))
            if not cursor.fetchone()[0]:
                raise SystemExit(f"schema {schema} is missing; {hint}")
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
            else:
                known[role] = None
            cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(connection.info.dbname), sql.Identifier(role)))
        cursor.execute(ROLES_SQL.read_text(encoding="utf-8"))
        connection.commit()
        return {"created": created, "database": connection.info.dbname, "passwords": known}


def note_setting(name: str, value: str) -> None:
    """Notes a value the workflows read (servicedesk.desk_settings), e.g. the id of the desk's mail identity."""
    with connect_admin() as connection, connection.cursor() as cursor:
        cursor.execute("INSERT INTO servicedesk.desk_settings (name, value) VALUES (%s, %s) "
                       "ON CONFLICT (name) DO UPDATE SET value = EXCLUDED.value", (name, value))
        connection.commit()


def rotate_password(role: str) -> str:
    password = new_password()
    with connect_admin() as connection, connection.cursor() as cursor:
        set_password(cursor, role, password)
        connection.commit()
    return password


def check_boundaries() -> list:
    """Proves from the catalogue that the reader only reads and the writer touches only what the workflows need."""
    problems = []
    with connect_admin() as connection, connection.cursor() as cursor:
        def holds(statement, *args):
            cursor.execute(statement, args)
            return cursor.fetchone()[0]

        relations = cursor.execute(
            "SELECT format('%I.%I', n.nspname, c.relname), n.nspname, c.relname FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname IN ('servicedesk', 'servicedesk_cockpit') AND c.relkind IN ('r', 'v', 'm')").fetchall()
        writable = {"tickets": "INSERT,UPDATE", "requesters": "INSERT", "problems": "INSERT",
                    "changes": "INSERT,UPDATE"}
        for relation, schema, name in relations:
            if not holds("SELECT has_table_privilege(%s, %s, 'SELECT')", READER, relation):
                problems.append(f"reader cannot read {relation}")
            for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                if holds("SELECT has_table_privilege(%s, %s, %s)", READER, relation, privilege):
                    problems.append(f"reader has {privilege} on {relation}")
                allowed = schema == "servicedesk" and privilege in writable.get(name, "")
                has_any = holds("SELECT has_table_privilege(%s, %s, %s)", WRITER, relation, privilege)
                if privilege in ("INSERT", "UPDATE"):
                    has_any = has_any or holds("SELECT has_any_column_privilege(%s, %s, %s)", WRITER, relation,
                                               privilege)
                if has_any and not allowed:
                    problems.append(f"writer has {privilege} on {relation}")
        settings = holds("SELECT coalesce(array_to_string(rolconfig, ','), '') FROM pg_roles WHERE rolname = %s",
                         READER)
        if "default_transaction_read_only=on" not in settings:
            problems.append("reader sessions are not read-only by default")
    return problems


def drop_roles() -> list:
    from psycopg import sql

    dropped = []
    with connect_admin() as connection, connection.cursor() as cursor:
        for role in ROLES:
            cursor.execute("SELECT oid FROM pg_roles WHERE rolname = %s", (role,))
            found = cursor.fetchone()
            if not found:
                continue
            cursor.execute("SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE usesysid = %s",
                           (found[0],))
            cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
            cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
            dropped.append(role)
        connection.commit()
    return dropped
