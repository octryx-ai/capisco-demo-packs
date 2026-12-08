"""What reaches the desk's mailbox: the triage rules for incoming mail and the seed mails of the pack.

The history ends at AS_OF. Every ticket that was still open then does not go into the database: its requester writes
it again as a mail to it-help@valunthi.example (pipelines/send_mail.py sends them), and the desk's "Mail received"
workflow opens the ticket from the mail. A few extra mails test the desk's rules: a sender outside the staff list,
a requester who writes again about the same issue and an absence notice. Wording comes from each ticket's own
generator, so the world's tickets, times and counts do not depend on the texts.
"""
from __future__ import annotations

import random

from deskworld import talk, texts

# Triage of a new mail by its subject: LIKE patterns (lower case, "_" is one character). The rule with the highest
# weight wins, then the longest pattern; a subject no rule matches becomes an "Other request". `ci` is the
# configuration item a matching ticket is about when that does not depend on the requester's site.
ROUTES = [
    # pattern, category, weight, CI key (deskworld.cmdb ids) or None
    ("laptop", "hardware.computer", 1, None), ("screen flickers", "hardware.computer", 1, None),
    ("docking station", "hardware.computer", 1, None), ("keyboard", "hardware.computer", 1, None),
    ("battery", "hardware.computer", 1, None),
    ("paper jam", "hardware.printer", 1, None), ("print to the", "hardware.printer", 1, None),
    ("printer prints blank", "hardware.printer", 1, None), ("multifunction printer", "hardware.printer", 1, None),
    ("till _ does not", "hardware.till", 1, "app:till"), ("till _ touch", "hardware.till", 1, "app:till"),
    ("card terminal", "hardware.till", 1, "app:paygw"), ("receipt printer", "hardware.till", 1, "app:till"),
    ("cash drawer", "hardware.till", 1, "app:till"),
    ("handheld scanner", "hardware.scanner", 1, "app:handheld"), ("label printer prints", "hardware.scanner", 1,
                                                                   "app:labels"),
    ("price scale", "hardware.scanner", 1, None), ("barcode scanner", "hardware.scanner", 1, "app:till"),
    ("erp", "software.erp", 1, "app:erpinv"), ("post invoice", "software.erp", 1, "app:erpfin"),
    ("purchase order stuck", "software.erp", 1, "app:erpfin"),
    ("old price", "software.shop", 1, "app:storefront"), ("checkout", "software.shop", 1, "app:storefront"),
    ("order not visible", "software.shop", 1, "app:orderapi"), ("images missing", "software.shop", 1,
                                                                 "app:catalogue"),
    ("voucher code", "software.shop", 1, "app:storefront"),
    ("pick list", "software.warehouse", 1, "app:wms"), ("warehouse app", "software.warehouse", 1, "app:wms"),
    ("goods receipt", "software.warehouse", 1, "app:wms"), ("shipping labels", "software.warehouse", 1, "app:wms"),
    ("shared mailbox", "software.email", 1, "app:mail"), ("emails stuck", "software.email", 1, "app:mail"),
    ("calendar invites", "software.email", 1, "app:mail"), ("mail app", "software.email", 1, "app:mail"),
    ("till app", "software.pos", 1, "app:till"), ("promotion not applied", "software.pos", 1, "app:till"),
    ("offline mode", "software.pos", 1, "app:till"), ("end-of-day", "software.pos", 1, "app:till"),
    ("wi-fi", "network.wifi", 1, "app:wlc"), ("handhelds lose", "network.wifi", 1, "app:wlc"),
    ("store is offline", "network.link", 2, None), ("site connection", "network.link", 1, None),
    ("no network", "network.link", 2, None), ("internet down", "network.link", 1, None),
    ("remote access", "network.remote", 1, "app:vpn"), ("connect from home", "network.remote", 1, "app:vpn"),
    ("file share", "infrastructure.server", 1, "app:files"), ("disk almost full", "infrastructure.server", 1, None),
    ("nightly job", "infrastructure.server", 1, None), ("high memory", "infrastructure.server", 1, None),
    ("restore", "infrastructure.restore", 1, "app:backup"), ("recover deleted", "infrastructure.restore", 2,
                                                               "app:backup"),
    ("password expired", "access.signin", 2, "app:directory"), ("account locked", "access.signin", 2,
                                                                 "app:directory"),
    ("sign in to", "access.signin", 2, "app:directory"), ("two-step code", "access.signin", 2, "app:directory"),
    ("forgot password", "access.signin", 2, "app:directory"),
    ("temporary worker", "access.account", 2, "app:directory"), ("change of surname", "access.account", 2,
                                                                  "app:directory"),
    ("account of a leaver", "access.account", 2, "app:directory"), ("shared mailbox for", "access.account", 2,
                                                                     "app:mail"),
    ("access to the finance", "access.permission", 2, "app:bi"), ("permission to approve", "access.permission", 2,
                                                                   "app:erpfin"),
    ("read access", "access.permission", 2, "app:wms"), ("erp rights", "access.permission", 2, "app:erpinv"),
    ("new laptop", "request.equipment", 1, None), ("second monitor", "request.equipment", 1, None),
    ("headset", "request.equipment", 1, None), ("mobile phone", "request.equipment", 1, None),
    ("new label printer", "request.equipment", 1, None),
    ("install", "request.software", 1, None), ("add-in", "request.software", 1, None),
    ("sales extract", "request.report", 1, "app:bi"), ("without barcode", "request.report", 1, "app:bi"),
    ("stock ageing", "request.report", 1, "app:bi"), ("loyalty sign-ups", "request.report", 1, "app:bi"),
    ("new starter", "request.onboarding", 1, None), ("new store assistant", "request.onboarding", 1, None),
    ("interns", "request.onboarding", 1, None),
    ("desk phone", "request.other", 1, None), ("expense app", "request.other", 1, None),
    ("meeting room screen", "request.other", 1, None), ("advice on", "request.other", 3, None),
]
FALLBACK_CATEGORY = "request.other"

SEED_DOMAIN = "mail.valunthi.example"
# Plain-text files people attach (the mail module stores them with the message).
ATTACHMENTS = {"hardware": ("error-details.txt", "Device: {asset}\nError: {code}\nSeen at: {when}\nRestarted: yes, "
                                                 "twice\n"),
               "software": ("log-export.txt", "{when} ERROR {error}\n{when} WARN retrying (1/3)\n{when} ERROR "
                                              "{error}\n"),
               "network": ("wifi-test.txt", "Site test {when}\nSignal: -78 dBm\nPacket loss: 14 %\nLatency: 410 ms\n"),
               "infrastructure": ("folder-path.txt", "Path: \\\\files-01\\{area}\nLast good version: Friday 17:00\n"),
               "access": ("sign-in-error.txt", "Account: {user}\nMessage: account locked\nTime: {when}\n"),
               "request": ("approval.txt", "Approved by the line manager today at {when}.\nCost centre: CC-{n4}\n")}
FOLLOW_UP_TEXTS = ["Any news on this? It is still the same here.",
                   "Just to add: it happened again a few minutes ago.",
                   "Sorry to chase, but we really need this today."]


def classify(subject: str) -> tuple[str, str | None]:
    """The category (and CI key) a subject gets: the same rule the workflow applies in SQL."""
    text = (subject or "").lower()
    best = None
    for pattern, category, weight, ci in ROUTES:
        if like(text, pattern) and (best is None or (weight, len(pattern)) > (best[2], len(best[0]))):
            best = (pattern, category, weight, ci)
    return (best[1], best[3]) if best else (FALLBACK_CATEGORY, None)


def like(text: str, pattern: str) -> bool:
    """SQL `text LIKE '%' || pattern || '%'` for patterns that use "_" only."""
    width = len(pattern)
    return any(all(p == "_" or p == c for p, c in zip(pattern, text[i:i + width]))
               for i in range(len(text) - width + 1))


def route_rows(ci_ids: dict) -> list:
    return [{"pattern": pattern, "category_code": category, "weight": weight,
             "ci_id": ci_ids.get(ci) if ci else None} for pattern, category, weight, ci in ROUTES]


def seed_mails(seed: int, live: list, events: list, people: dict, sites: dict) -> list:
    """One mail per ticket open at AS_OF (oldest first), then the extra mails; each a dict send_mail.py sends."""
    opened = {e["ticket_id"]: e for e in events if e["kind"] == "opened"}
    mails = []
    for ticket in sorted(live, key=lambda t: (t["opened_at"], t["ticket_id"])):
        say = random.Random(f"mail:{seed}:{ticket['ticket_id']}")
        first = opened.get(ticket["ticket_id"])
        if ticket["channel"] == "monitoring":
            mail = {"from_name": "Monitoring", "from": talk.MONITORING_ADDRESS, "cc": [],
                    "body": first["body"] if first else talk.alert(ticket["title"], ticket["priority"], "today")}
        else:
            person = dict(people[ticket["requester"]], _site=sites.get(people[ticket["requester"]]["location_id"],
                                                                       "Valunthi Home"))
            # The place the title names, so the details do not contradict it.
            area = next((a for a in texts.AREAS if a in ticket["title"]), None) or say.choice(texts.AREAS)
            mail = {"from_name": person["display_name"], "from": talk.address(person["username"]),
                    "cc": [a for a in ((first or {}).get("recipients") or "").split(", ")
                           if a and a != talk.DESK_ADDRESS],
                    "body": talk.opening(say, ticket["title"], ticket["kind"], ticket["category_code"], person,
                                         "email", area, None)}
            if say.random() < 0.16:
                mail["attachment"] = attachment(say, ticket, person["username"], area)
        mail.update(id=f"open-{ticket['ticket_id']}", subject=ticket["title"], history_ticket=ticket["ticket_id"])
        mails.append(mail)
    return mails + extra_mails(seed, mails, people)


def attachment(say: random.Random, ticket: dict, username: str, area: str) -> dict:
    name, template = ATTACHMENTS[ticket["category_code"].split(".")[0]]
    when = f"{say.randint(6, 21):02d}:{say.randint(0, 59):02d}"
    content = template.format(asset=f"VH-{say.randint(1000, 9999)}", code=f"E{say.randint(100, 899)}", when=when,
                              error=say.choice(talk.ERRORS), area=area.replace(" ", "-"), user=username,
                              n4=say.randint(1000, 9999))
    return {"name": name, "content_type": "text/plain", "text": content}


def extra_mails(seed: int, mails: list, people: dict) -> list:
    """A sender outside the staff list and two requesters who write again about their first mail."""
    say = random.Random(f"mail:{seed}:extra")
    extra = [{"id": "outsider", "from_name": "Kanokwan Srisuk", "from": "kanokwan.s@label-supplies.example",
              "cc": [], "subject": "Install the label printer driver update before Friday",
              "body": "Hello Valunthi IT team,\n\nwe release a driver update for the shelf label printers in your "
                      "stores this week. Version 5.2 fixes the shifted labels after sleep. Could you install it "
                      "before Friday? The notes are attached.\n\nKind regards,\nKanokwan Srisuk\nLabel Supplies "
                      "Co., Ltd.", "attachment": {"name": "release-notes.txt", "content_type": "text/plain",
                                                  "text": "Driver 5.2\n- fixes shifted labels after sleep\n"
                                                          "- adds the new 58 mm roll\n"}}]
    personal = [m for m in mails if m["from"] != talk.MONITORING_ADDRESS]
    picked = say.sample(personal, k=min(3, len(personal)))
    for mail in picked[:2]:
        first = mail["from_name"].split(" ")[0]
        extra.append({"id": f"again-{mail['history_ticket']}", "from_name": mail["from_name"], "from": mail["from"],
                      "cc": [], "subject": "Re: " + mail["subject"], "follows": mail["id"],
                      "body": f"Hi again,\n\n{say.choice(FOLLOW_UP_TEXTS)}\n\nThanks,\n{first}"})
    for mail in picked[2:]:
        # Sent only once the desk's confirmation has arrived: it answers that mail automatically.
        extra.append({"id": f"absent-{mail['history_ticket']}", "from_name": mail["from_name"], "from": mail["from"],
                      "cc": [], "subject": "Automatic reply: Re: " + mail["subject"], "answers_desk_to": mail["id"],
                      "automatic": True,
                      "body": "I am out of the office until Monday and read my mail after that. For urgent store "
                              "matters please call the store phone.\n\n" + mail["from_name"]})
    return extra
