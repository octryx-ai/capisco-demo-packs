"""Sends the seed mails (data/mail/seed-mails.json) to the desk's mailbox, as the requesters would.

    python pipelines/send_mail.py                  # GreenMail from `make mail-up`, then waits for the tickets
    python pipelines/send_mail.py --no-wait        # only send the first mails

1. One mail per ticket that was open at the end of the history (and one from a supplier), oldest first.
2. Once Capisco has opened their tickets: two requesters write again about their first mail (In-Reply-To, so they
   thread into the same conversation), and one requester's mailbox answers the desk's confirmation with an absence
   notice (Auto-Submitted), which Capisco files without starting a workflow.
The texts come from the generator (fixed seed); each run gets new Message-IDs, so a run after a reload is new mail.
Reading the confirmation needs the requester's mailbox, so the absence notice is sent to GreenMail only.
"""
from __future__ import annotations

import argparse
import email
import imaplib
import json
import smtplib
import sys
import time
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr, formatdate
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import mail_server  # noqa: E402
from deskworld import inbox, talk  # noqa: E402

PHASE_ONE = ("open-", "outsider")


def message(mail: dict, run: str, desk: str, answers: str | None = None) -> EmailMessage:
    m = EmailMessage()
    m["From"] = formataddr((mail["from_name"], mail["from"]))
    m["To"] = desk
    if mail.get("cc"):
        m["Cc"] = ", ".join(mail["cc"])
    m["Subject"] = mail["subject"]
    m["Date"] = formatdate(localtime=False)
    m["Message-ID"] = f"<{mail['id']}.{run}@{inbox.SEED_DOMAIN}>"
    if answers:
        m["In-Reply-To"] = answers
        m["References"] = answers
    if mail.get("automatic"):
        m["Auto-Submitted"] = "auto-replied"
        m["X-Autoreply"] = "yes"
    m.set_content(mail["body"])
    if mail.get("attachment"):
        part = mail["attachment"]
        maintype, subtype = part["content_type"].split("/", 1)
        m.add_attachment(part["text"].encode("utf-8"), maintype=maintype, subtype=subtype, filename=part["name"])
    return m


def send(messages: list) -> None:
    host, port = mail_server.smtp()
    with smtplib.SMTP(host, port, timeout=30) as smtp:
        for m in messages:
            smtp.send_message(m)


def opened_tickets(since: datetime) -> int:
    from db_connection import connect

    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM servicedesk.tickets WHERE channel = 'email' AND opened_at >= %s",
                       (since,))
        return cursor.fetchone()[0]


def wait_for_tickets(since: datetime, expected: int, seconds: int) -> int:
    end = time.time() + seconds
    count = opened_tickets(since)
    while count < expected and time.time() < end:
        time.sleep(5)
        count = opened_tickets(since)
    return count


def confirmation_of(address: str, subject: str, seconds: int) -> str | None:
    """The Message-ID of the desk's confirmation in the requester's GreenMail mailbox (login = password = address)."""
    host, port = mail_server.imap()
    end = time.time() + seconds
    while time.time() < end:
        client = imaplib.IMAP4(host, port)
        try:
            client.login(address, address)
            client.select("INBOX")
            for number in client.search(None, "ALL")[1][0].split():
                found = email.message_from_bytes(client.fetch(number, "(RFC822)")[1][0][1])
                if subject in str(found["Subject"]) and found["Auto-Submitted"]:
                    return found["Message-ID"]
        except imaplib.IMAP4.error:
            pass
        finally:
            client.logout()
        time.sleep(5)
    return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=HERE.parent / "data")
    parser.add_argument("--to", default=talk.DESK_ADDRESS, help="the desk's address")
    parser.add_argument("--no-wait", action="store_true", help="send only the first mails")
    parser.add_argument("--wait-seconds", type=int, default=240)
    args = parser.parse_args(argv)
    if not mail_server.local():
        raise SystemExit("the seed mails go to the local GreenMail only (DESK_IMAP_HOST / DESK_SMTP_HOST are set): "
                         "write to a real mailbox with a real mail program")
    mails = json.loads((args.data / "mail" / "seed-mails.json").read_text(encoding="utf-8"))
    by_key = {m["id"]: m for m in mails}
    run = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    since = datetime.now(timezone.utc)
    first = [m for m in mails if m["id"].startswith(PHASE_ONE)]
    send([message(m, run, args.to) for m in first])
    print(f"sent {len(first)} mails to {args.to}")
    if args.no_wait:
        return 0
    count = wait_for_tickets(since, len(first), args.wait_seconds)
    print(f"Capisco opened {count} of {len(first)} tickets from them")
    if count < len(first):
        raise SystemExit("not every mail became a ticket yet: is the mailbox account running? (Messaging -> Inbound "
                         "accounts)")
    again = [m for m in mails if m["id"].startswith("again-")]
    send([message(m, run, args.to, f"<{m['follows']}.{run}@{inbox.SEED_DOMAIN}>") for m in again])
    print(f"sent {len(again)} follow-ups that thread into their first mail")
    if not mail_server.local():
        return 0
    for mail in (m for m in mails if m.get("answers_desk_to")):
        original = by_key[mail["answers_desk_to"]]
        answered = confirmation_of(mail["from"], original["subject"], 90)
        if answered:
            send([message(mail, run, args.to, answered)])
            print(f"sent an absence notice of {mail['from']} to the desk's confirmation")
        else:
            print(f"no confirmation for {mail['from']} arrived; absence notice not sent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
