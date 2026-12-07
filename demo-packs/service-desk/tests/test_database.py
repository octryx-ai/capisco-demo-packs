"""Loads the quickstart into the demo database (skipped without one), checks the views the pages read, the rules every
write goes through (numbering, targets, status times) and the triage a new mail gets."""
from __future__ import annotations

from pathlib import Path

import pytest

import generate
import load
import mail_flows
from conftest import PACK_DIR


@pytest.fixture(scope="module")
def loaded(demo_db, tmp_path_factory):
    out = tmp_path_factory.mktemp("desk-db")
    generate.generate(42, "quickstart", out)
    load.load(out)
    with demo_db.cursor() as cursor:
        cursor.execute((PACK_DIR / "pipelines" / "cockpit.sql").read_text(encoding="utf-8"))
    return demo_db


def scalar(connection, sql, *args):
    with connection.cursor() as cursor:
        cursor.execute(sql, args)
        return cursor.fetchone()[0]


def test_integrity_checks_are_zero(loaded):
    text = Path(PACK_DIR / "tests" / "validation.sql").read_text(encoding="utf-8")
    checks = text.split("-- Each must be 0.", 1)[1]
    with loaded.cursor() as cursor:
        cursor.execute(checks)
        assert all(problems == 0 for _check, problems in cursor.fetchall())


def test_history_ends_now(loaded):
    # The loader moves the history so that its last step (a resolution) is at most a few hours old, none ahead.
    assert scalar(loaded, "SELECT now() - max(at) < interval '4 hours' FROM servicedesk_cockpit.ticket_timeline")
    assert scalar(loaded, "SELECT count(*) FROM servicedesk_cockpit.ticket_timeline WHERE at > now()") == 0
    assert scalar(loaded, "SELECT count(*) FROM servicedesk.changes WHERE planned_start > now()") > 0


def test_cockpit_views(loaded):
    assert scalar(loaded, "SELECT count(*) FROM servicedesk_cockpit.ticket_board") == 1980
    assert scalar(loaded, "SELECT count(*) FROM servicedesk_cockpit.open_tickets") == 0  # open ones come by mail
    assert scalar(loaded, "SELECT count(*) FROM servicedesk_cockpit.ci_catalogue") == 150
    assert scalar(loaded, "SELECT count(*) FROM servicedesk_cockpit.cmdb_edges") == 257
    assert scalar(loaded, "SELECT count(DISTINCT service_ci) FROM servicedesk_cockpit.service_reach") == 12
    assert scalar(loaded, "SELECT count(*) FROM servicedesk_cockpit.team_service_levels") == 6
    assert scalar(loaded, "SELECT count(*) FROM servicedesk_cockpit.daily_flow") == 90
    states = scalar(loaded, "SELECT array_agg(DISTINCT sla_state) FROM servicedesk_cockpit.ticket_board")
    assert set(states) == {"met", "missed"}
    kinds = scalar(loaded, "SELECT array_agg(DISTINCT kind) FROM servicedesk_cockpit.ticket_timeline")
    assert {"opened", "answered", "escalated", "resolved", "closed"} == set(kinds)


def test_time_left_counts_working_minutes(loaded):
    # Desk hours 07:00-22:00 Bangkok (UTC+7), as the service target clocks count: the night does not count.
    wm = "SELECT servicedesk_cockpit.working_minutes(%s::timestamptz, %s::timestamptz)"
    assert scalar(loaded, wm, "2026-12-08 21:30+07", "2026-12-09 07:30+07") == 60
    assert scalar(loaded, wm, "2026-12-09 07:30+07", "2026-12-08 21:30+07") == -60
    assert scalar(loaded, wm, "2026-12-08 08:00+07", "2026-12-08 09:15+07") == 75
    assert scalar(loaded, "SELECT servicedesk_cockpit.work_text(1500)") == "25 h 00 min"
    # A critical incident counts around the clock, like its policy without a calendar.
    tm = "SELECT servicedesk_cockpit.target_minutes(%s, %s, %s::timestamptz, %s::timestamptz)"
    assert scalar(loaded, tm, "incident", "P1", "2026-12-08 21:30+07", "2026-12-09 07:30+07") == 600
    assert scalar(loaded, tm, "incident", "P2", "2026-12-08 21:30+07", "2026-12-09 07:30+07") == 60


def test_rules_number_target_and_time_every_step(loaded):
    """What the workflows rely on: the database numbers a ticket, sets its targets and keeps its times."""
    with loaded.transaction(force_rollback=True), loaded.cursor() as cursor:
        cursor.execute("""INSERT INTO servicedesk.tickets (kind, title, category_code, priority, channel, requester,
                          conversation_ref, last_actor) SELECT 'incident', 'Till 4 frozen', category_code, 'P2',
                          'email', 'lawan.c', 'C-TEST0001', 'mail' FROM servicedesk.categories
                          WHERE ticket_kind = 'incident' LIMIT 1
                          RETURNING ticket_id, status, resolve_due_at - opened_at""")
        ticket, status, window = cursor.fetchone()
        assert ticket.startswith("INC-") and status == "new" and window.total_seconds() == 8 * 3600
        cursor.execute("UPDATE servicedesk.tickets SET assignee = 'narawan.k' WHERE ticket_id = %s RETURNING status",
                       (ticket,))
        assert cursor.fetchone() == ("assigned",)
        cursor.execute("UPDATE servicedesk.tickets SET escalation_level = 1, priority = 'P1' WHERE ticket_id = %s "
                       "RETURNING escalated_at IS NOT NULL", (ticket,))
        assert cursor.fetchone() == (True,)
        cursor.execute("UPDATE servicedesk.tickets SET status = 'resolved', resolution_code = 'fixed' "
                       "WHERE ticket_id = %s RETURNING resolved_at IS NOT NULL", (ticket,))
        assert cursor.fetchone() == (True,)
        cursor.execute("UPDATE servicedesk.tickets SET status = 'in_progress' WHERE ticket_id = %s "
                       "RETURNING reopened_count, resolved_at, resolution_code, resolve_due_at - opened_at", (ticket,))
        reopened, resolved_at, code, window = cursor.fetchone()
        # A ticket with a conversation keeps the due times its Capisco clocks gave it; an archive ticket follows the
        # new priority's target.
        assert (reopened, resolved_at, code, window.total_seconds()) == (1, None, None, 8 * 3600)
        cursor.execute("UPDATE servicedesk.tickets SET conversation_ref = NULL, priority = 'P2' WHERE ticket_id = %s",
                       (ticket,))
        cursor.execute("UPDATE servicedesk.tickets SET priority = 'P1' WHERE ticket_id = %s "
                       "RETURNING resolve_due_at - opened_at", (ticket,))
        assert cursor.fetchone()[0].total_seconds() == 4 * 3600  # P1 target
        cursor.execute("SELECT count(*) FROM servicedesk.tickets WHERE ticket_id = %s", (ticket,))
        assert cursor.fetchone() == (1,)


def statement() -> str:
    return mail_flows.TRIAGE.replace("%", "%%").replace("?", "%s")


def triage(cursor, subject: str, username: str, reference: str):
    """The statement of the workflow Mail received, as it runs on the writer source."""
    cursor.execute(statement(), (subject, subject, subject, username, username, reference, subject))
    found = cursor.fetchone()
    cursor.execute("SELECT kind, category_code, priority, team_id, ci_id, status, channel FROM servicedesk.tickets "
                   "WHERE ticket_id = %s", (found[0],))
    return cursor.fetchone()


def test_mail_triage(loaded):
    """A new mail's subject gives category, priority and CI; the database adds team and targets; a conversation
    gets one ticket only."""
    with loaded.transaction(force_rollback=True), loaded.cursor() as cursor:
        paygw = scalar(loaded, "SELECT ci_id FROM servicedesk.mail_routes WHERE pattern = 'card terminal'")
        assert triage(cursor, "Card terminal at till 3 declines all cards", "lawan.c", "C-TEST0002") == \
            ("incident", "hardware.till", "P1", "STORE", paygw, "new", "email")
        assert triage(cursor, "Second monitor", "lawan.c", "C-TEST0003")[:4] == \
            ("request", "request.equipment", "P3", "EUC")
        assert triage(cursor, "Question", "lawan.c", "C-TEST0004")[:3] == ("request", "request.other", "P4")
        cursor.execute(statement(), ("Second monitor",) * 3 + ("lawan.c",) * 2
                       + ("C-TEST0003", "Second monitor"))
        assert cursor.fetchone() is None  # the same conversation does not open a second ticket


