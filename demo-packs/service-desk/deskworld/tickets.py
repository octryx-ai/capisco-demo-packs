"""90 days of the service desk: tickets with their full life (opened, assigned, answered, routed, waiting,
resolved, reopened, closed, escalated, rated), problems, changes with CAB decisions and three major incidents.

Every ticket is simulated to its end and then cut at AS_OF: whatever would happen later is dropped, and the ticket's
status is what was true at AS_OF. Resolved and closed tickets become the archive; the simulated messages stay in
memory and give the open tickets their opening mail (deskworld/inbox.py). Times are UTC; the company works in
Asia/Bangkok (UTC+7, no daylight saving).
"""
from __future__ import annotations

import math
import random
from datetime import datetime, timedelta, timezone

from deskworld import cmdb, org, talk, texts

UTC = timezone.utc
LOCAL = timedelta(hours=7)                                   # Asia/Bangkok
AS_OF = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)              # 10:00 in Bangkok, Tuesday
HISTORY_DAYS = 90
START = AS_OF - timedelta(days=HISTORY_DAYS)
PROFILES = {"quickstart": 23.3, "standard": 233.0}           # tickets per day before weekday weights

WEEKDAY = [1.15, 1.10, 1.05, 1.0, 0.95, 0.72, 0.48]          # Monday .. Sunday (stores open every day)
HOURS = {7: 2, 8: 6, 9: 10, 10: 11, 11: 10, 12: 6, 13: 8, 14: 9, 15: 8, 16: 7, 17: 5, 18: 4, 19: 3, 20: 2, 21: 1,
         22: 0.6, 23: 0.3, 0: 0.2, 1: 0.1, 2: 0.1, 3: 0.1, 4: 0.1, 5: 0.2, 6: 0.6}
SITE_SHARE = {"store": 0.45, "office": 0.40, "warehouse": 0.15}
INCIDENT_MIX = {
    "store": {"hardware.till": 22, "hardware.scanner": 10, "software.pos": 15, "network.wifi": 9, "network.link": 5,
              "hardware.computer": 6, "hardware.printer": 6, "access.signin": 12, "software.email": 5,
              "software.erp": 4, "software.shop": 3, "infrastructure.server": 1},
    "office": {"hardware.computer": 18, "hardware.printer": 10, "software.email": 14, "access.signin": 18,
               "software.erp": 12, "software.shop": 8, "network.wifi": 6, "network.remote": 8, "network.link": 1,
               "infrastructure.server": 3, "software.warehouse": 1, "hardware.till": 1},
    "warehouse": {"software.warehouse": 25, "hardware.scanner": 18, "hardware.computer": 8, "hardware.printer": 10,
                  "network.wifi": 12, "access.signin": 10, "software.erp": 8, "network.link": 4,
                  "infrastructure.server": 2, "software.email": 3},
}
REQUEST_MIX = {
    "store": {"request.equipment": 18, "request.software": 6, "access.account": 22, "access.permission": 10,
              "request.report": 3, "request.onboarding": 14, "infrastructure.restore": 2, "request.other": 8},
    "office": {"request.equipment": 18, "request.software": 20, "access.account": 16, "access.permission": 16,
               "request.report": 14, "request.onboarding": 6, "infrastructure.restore": 6, "request.other": 6},
    "warehouse": {"request.equipment": 22, "request.software": 6, "access.account": 18, "access.permission": 14,
                  "request.report": 6, "request.onboarding": 14, "infrastructure.restore": 2, "request.other": 6},
}
# Share of tickets the Service Desk resolves itself (first-line resolution) per category.
FIRST_LINE = {"access.signin": 0.88, "access.account": 0.92, "request.onboarding": 1.0, "request.other": 0.65,
              "software.email": 0.30, "hardware.computer": 0.22, "hardware.printer": 0.28, "software.pos": 0.12,
              "request.software": 0.35, "network.remote": 0.25}
# Median share of the resolution target a team needs (log-normal spread 0.8).
TEAM_PACE = {"SD": 0.15, "EUC": 0.30, "NET": 0.34, "STORE": 0.27, "APPS": 0.38, "INFRA": 0.30}
RESOLUTION_CODES = ["fixed", "advice", "fulfilled", "no_fault", "duplicate"]


def local(ts: datetime) -> datetime:
    return ts + LOCAL


def iso(ts):
    return None if ts is None else ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def weighted(rng: random.Random, weights: dict):
    keys = list(weights)
    return rng.choices(keys, [weights[k] for k in keys])[0]


def poisson(rng: random.Random, lam: float) -> int:
    if lam > 60:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def lognormal_minutes(rng: random.Random, median: float, sigma: float) -> float:
    return median * math.exp(rng.gauss(0, sigma))


class Desk:
    """Holds the world while tickets are simulated."""

    def __init__(self, rng, agents, requesters, ci_ids, locations, seed=0):
        self.rng = rng
        self.seed = seed
        self.agents = agents
        self.agent_by_name = {agent["username"]: agent for agent in agents}
        self.site_name = {loc["location_id"]: loc["name"] for loc in locations}
        self.by_team = {}
        for agent in agents:
            self.by_team.setdefault(agent["team_id"], []).append(agent["username"])
        self.requesters = requesters
        self.by_site = {}
        for person in requesters:
            self.by_site.setdefault(person["location_id"], []).append(person)
        self.site_kind = {loc["location_id"]: loc["kind"] for loc in locations}
        self.ci = ci_ids
        self.team_of = {c["category_code"]: c["team_id"] for c in org.categories()}
        self.label_of = {c["category_code"]: c["label"] for c in org.categories()}
        self.tickets, self.events = [], []
        self.counters = {"incident": 24000, "request": 51000}

    # ---- people -----------------------------------------------------------
    def agent(self, team: str) -> str:
        pool = self.by_team[team]
        # Leads take fewer tickets; the demo agent carries a full first-line load.
        weights = [0.4 if i == 0 else (1.6 if pool[i] == "narawan.k" else 1.0) for i in range(len(pool))]
        return self.rng.choices(pool, weights)[0]

    def requester(self, site_kind: str | None = None, location: str | None = None) -> dict:
        if location is None:
            kind = site_kind or weighted(self.rng, SITE_SHARE)
            sites = [loc for loc, k in self.site_kind.items() if k == kind and loc in self.by_site]
            location = self.rng.choice(sites)
        return self.rng.choice(self.by_site[location])

    # ---- configuration items ------------------------------------------------
    def ci_for(self, category: str, location: str) -> str | None:
        rng, code = self.rng, org.STORE_CODE.get(location, "")
        c = code.lower()
        site = {"LOC-HQ": "hq", "LOC-DC": "dc"}.get(location, c)
        pick = {
            "hardware.till": f"srv:pos-srv-{c}" if c else "app:till",
            "hardware.scanner": "app:handheld" if location == "LOC-DC" else "app:labels",
            "software.pos": "app:till", "software.email": "app:mail", "access.signin": "app:directory",
            "software.erp": rng.choice(["app:erpfin", "app:erpinv"]), "software.warehouse": "app:wms",
            "software.shop": rng.choice(["app:storefront", "app:orderapi", "app:catalogue"]),
            "network.link": f"net:rtr-{site}-01", "network.remote": "app:vpn",
            "infrastructure.server": "srv:" + rng.choice(["files-01", "erp-app-01", "wms-01", "bi-01", "dir-01",
                                                          "mon-01", "backup-01"]),
            "infrastructure.restore": rng.choice(["app:files", "app:backup"]), "access.account": "app:directory",
            "access.permission": rng.choice(["app:erpfin", "app:erpinv", "app:wms", "app:bi"]),
            "request.report": "app:bi",
        }.get(category)
        if category == "network.wifi":
            aps = [k for k in self.ci if k.startswith(f"net:ap-{site}-")]
            pick = rng.choice(aps) if aps else "app:wlc"
        if pick == "net:rtr-hq-01" and location == "LOC-HQ":
            pick = rng.choice(["net:rtr-hq-01", "net:rtr-hq-02"])
        return self.ci.get(pick) if pick else None

    # ---- one ticket ---------------------------------------------------------
    def event(self, ticket, at, kind, actor, body="", public=True, subject=None, recipients=None,
              attachments=None, parent=None, author=None):
        """Adds one simulated entry (dropped when it lies after AS_OF); returns it, so answers can point to it."""
        if at is None or at > AS_OF:
            return None
        entry = {"ticket_id": ticket["ticket_id"], "at": at, "kind": kind, "actor": actor, "body": body,
                 "is_public": public, "subject": subject, "recipients": recipients, "attachments": attachments,
                 "_parent": parent, "_author": author or actor,
                 "_when": local(at).strftime("%d %b %Y %H:%M")}
        self.events.append(entry)
        return entry

    def agent_name(self, username):
        return self.agent_by_name[username]["display_name"] if username in self.agent_by_name else "IT Service Desk"

    def agent_team(self, username):
        team = self.agent_by_name.get(username, {}).get("team_id", "SD")
        return dict((t[0], t[1]) for t in org.TEAMS)[team]

    def new_ticket(self, opened: datetime, kind: str, category: str, person: dict, priority: str | None = None,
                   channel: str | None = None, ci_id=None, title=None, pace: float | None = None,
                   problem_id=None, change_id=None, team=None) -> dict:
        rng = self.rng
        self.counters[kind] += 1
        ticket_id = ("INC-" if kind == "incident" else "REQ-") + str(self.counters[kind])
        if priority is None:
            if kind == "incident":
                priority = weighted(rng, {"P1": 2.5, "P2": 13, "P3": 54, "P4": 30.5})
                if person["vip"] and priority in ("P3", "P4") and rng.random() < 0.35:
                    priority = "P2" if priority == "P3" else "P3"
                if category in ("network.link", "hardware.till") and priority in ("P3", "P4") and rng.random() < 0.3:
                    priority = "P2"
            else:
                priority = weighted(rng, {"P2": 3, "P3": 57, "P4": 40})
        if channel is None:
            channels = {"portal": 46, "phone": 24, "email": 20}
            if person["location_id"] == "LOC-HQ":
                channels["walk-in"] = 5
            if kind == "incident" and category in ("network.link", "infrastructure.server", "software.shop"):
                channels["monitoring"] = 18
            channel = weighted(rng, channels)
        location = person["location_id"]
        if ci_id is None and rng.random() < 0.92:
            ci_id = self.ci_for(category, location)
        if title is None:
            title = rng.choice(texts.TITLES[category]).format(n=rng.randint(1, 6), area=rng.choice(texts.AREAS))
        response_target, resolve_target = org.SLA[(kind, priority)]
        team_final = team or self.team_of[category]
        # A ticket sent to a named team (major incidents) skips the first-line attempt.
        first_line = team_final == "SD" or (team is None and rng.random() < FIRST_LINE.get(category, 0.05))
        if first_line:
            team_final = "SD"
        night = local(opened).hour < 7 or local(opened).hour >= 21
        assign_median = {"P1": 4, "P2": 12, "P3": 45, "P4": 95}[priority] * (3 if night else 1)
        assigned = opened + timedelta(minutes=max(1, lognormal_minutes(rng, assign_median, 0.6)))
        response = response_target * min(3.0, lognormal_minutes(rng, 0.33 if not night else 0.55, 0.75))
        first_response = max(assigned + timedelta(minutes=1), opened + timedelta(minutes=response))
        pace = pace if pace is not None else TEAM_PACE[team_final]
        if kind == "request":
            pace *= 1.6 if category == "request.equipment" else 1.25
        factor = lognormal_minutes(rng, pace, 0.7 if kind == "request" else 0.8)
        if rng.random() < 0.08:                                # waits on a vendor, a part or a manager
            factor *= rng.uniform(3, 9)
        resolved = opened + timedelta(minutes=resolve_target * factor)
        resolved = max(resolved, first_response + timedelta(minutes=rng.randint(4, 40)))
        first_agent = self.agent("SD") if (channel != "monitoring" or first_line) else None
        routed_at, final_agent = None, None
        if first_line:
            final_agent = first_agent
        else:
            routed_at = first_response + timedelta(minutes=lognormal_minutes(rng, 18, 0.7))
            if routed_at >= resolved:
                resolved = routed_at + timedelta(minutes=lognormal_minutes(rng, 60, 0.6))
            final_agent = self.agent(team_final)
        first_team = "SD"
        if channel == "monitoring" and not first_line:   # an alert goes straight to the specialist team
            first_agent, first_team = final_agent, team_final
            routed_at = None
        waiting = None
        if rng.random() < 0.25 and (resolved - first_response) > timedelta(hours=2):
            start = first_response + (resolved - first_response) * rng.uniform(0.1, 0.4)
            end = min(resolved - timedelta(minutes=10), start + timedelta(minutes=lognormal_minutes(rng, 360, 0.7)))
            if end > start:
                waiting = (start, end)
        reopened = None
        if rng.random() < 0.04:
            reopened = resolved + timedelta(minutes=lognormal_minutes(rng, 18 * 60, 0.6))
            resolved_again = reopened + timedelta(minutes=resolve_target * lognormal_minutes(rng, 0.15, 0.6))
        else:
            resolved_again = None
        final_resolved = resolved_again or resolved
        resolve_due = opened + timedelta(minutes=resolve_target)
        response_due = opened + timedelta(minutes=response_target)
        escalated = None
        if final_resolved > resolve_due:
            escalated = resolve_due + timedelta(minutes=rng.randint(5, 15))
        escalated_2 = None
        if final_resolved > resolve_due + timedelta(minutes=resolve_target * 0.5):
            escalated_2 = resolve_due + timedelta(minutes=resolve_target * 0.5 + rng.randint(5, 15))
        closed = final_resolved + timedelta(days=3)
        code = ("fulfilled" if kind == "request" else
                weighted(rng, {"fixed": 70, "advice": 14, "no_fault": 8, "duplicate": 3 if problem_id else 0.5}))
        satisfaction = None
        if rng.random() < 0.35:
            late = final_resolved > resolve_due
            satisfaction = weighted(rng, {5: 30, 4: 30, 3: 18, 2: 12, 1: 10} if late else
                                    {5: 52, 4: 30, 3: 10, 2: 5, 1: 3})

        # ---- the state at AS_OF ----------------------------------------------------------------------------------
        def seen(ts):
            return ts if ts is not None and ts <= AS_OF else None

        status, assignee, team_now = "new", None, first_team
        if seen(assigned):
            status = "assigned"
            assignee = first_agent or final_agent
        if seen(first_response):
            status = "in_progress"
        if routed_at and seen(routed_at):
            assignee, team_now = final_agent, team_final
        if waiting and seen(waiting[0]) and not seen(waiting[1]):
            status = "waiting"
        resolved_now, reopen_count = None, 0
        if seen(resolved):
            if reopened and seen(reopened):
                reopen_count = 1
                resolved_now = seen(resolved_again)
                status = "resolved" if resolved_now else "in_progress"
            else:
                resolved_now, status = resolved, "resolved"
            if resolved_now and seen(closed):
                status = "closed"
        escalation_level = 0 if not seen(escalated) else (2 if seen(escalated_2) else 1)
        ticket = {
            "ticket_id": ticket_id, "kind": kind, "title": title, "category_code": category, "priority": priority,
            "status": status, "channel": channel, "requester": person["username"], "team_id": team_now,
            "assignee": assignee, "ci_id": ci_id, "problem_id": problem_id, "change_id": change_id,
            "opened_at": opened, "response_due_at": response_due, "resolve_due_at": resolve_due,
            "first_response_at": seen(first_response), "resolved_at": resolved_now,
            "closed_at": seen(closed) if status == "closed" else None,
            "escalation_level": escalation_level, "escalated_at": seen(escalated),
            "reopened_count": reopen_count,
            "resolution_code": code if resolved_now else None,
            "resolution_note": None, "satisfaction": satisfaction if status == "closed" else None,
            "last_actor": None,
            "_location": location,
        }
        # ---- the timeline --------------------------------------------------------------------------------------
        # Wording comes from the ticket's own generator (talk.voice); every draw of `rng` below stays as it was, so
        # the tickets, times and counts of the world do not depend on the texts.
        say = talk.voice(self.seed, ticket_id)
        team_names = dict((t[0], t[1]) for t in org.TEAMS)
        area = say.choice(texts.AREAS)
        who = person["display_name"]
        requester_address = talk.address(person["username"])
        cc = []
        colleagues = [p for p in self.by_site.get(location, []) if p["username"] != person["username"]]
        if channel in ("portal", "email") and colleagues and say.random() < 0.18:
            cc = [talk.address(say.choice(colleagues)["username"])]
        subject, re_subject = title, "Re: " + title
        if channel == "monitoring":
            opened_entry = self.event(ticket, opened, "opened", "monitoring",
                                      talk.alert(title, priority, local(opened).strftime("%d %b %H:%M")),
                                      subject=title, recipients=talk.DESK_ADDRESS, author="Monitoring")
        else:
            person_site = dict(person, _site=self.site_name.get(location, "Valunthi Home"))
            files = None
            if channel in ("portal", "email") and say.random() < 0.14:
                files = talk.attachment(say, ticket_id, category)
            opened_entry = self.event(
                ticket, opened, "opened", person["username"],
                talk.opening(say, title, kind, category, person_site, channel, area,
                             self.agent_name(first_agent) if first_agent else None),
                subject=subject, recipients=", ".join([talk.DESK_ADDRESS] + cc) if channel in ("portal", "email")
                else None, attachments=files, author=who)
        last_in = opened_entry
        rule = "" if first_team == "SD" else " by the monitoring rule"
        self.event(ticket, assigned, "assigned", "triage",
                   f"Assigned to {self.agent_name(first_agent)} ({team_names[first_team]}){rule}", False)
        reply_pool = texts.REPLIES["access" if category.startswith("access") else
                                   "request" if kind == "request" else "default"]
        to_requester = ", ".join([requester_address] + cc)
        first_text = rng.choice(reply_pool)
        self.event(ticket, first_response, "reply", first_agent,
                   talk.agent_message(say, person, first_text, self.agent_name(first_agent), self.agent_team(first_agent),
                                      parent=opened_entry if channel in ("portal", "email") else None),
                   True, subject=re_subject, recipients=to_requester, parent=opened_entry,
                   author=self.agent_name(first_agent))
        if routed_at:
            self.event(ticket, routed_at, "routed", first_agent,
                       f"Routed to {team_names[team_final]}; assigned to {self.agent_name(final_agent)}",
                       False)
            if first_agent != final_agent and say.random() < 0.55:
                self.event(ticket, max(first_response + timedelta(seconds=30), routed_at - timedelta(minutes=1)),
                           "note", first_agent,
                           say.choice(talk.HANDOVER_NOTES).format(team=team_names[team_final]), False)
            if rng.random() < 0.6:
                self.event(ticket, routed_at + (resolved - routed_at) * 0.3, "note", final_agent,
                           rng.choice(texts.NOTES), False)
        worker = final_agent if routed_at else first_agent
        if say.random() < 0.18 and worker:
            self.event(ticket, first_response + (resolved - first_response) * say.uniform(0.15, 0.6), "note", worker,
                       say.choice(talk.EXTRA_NOTES), False)
        if (resolved - first_response) > timedelta(hours=20) and say.random() < 0.5 and worker:
            self.event(ticket, first_response + (resolved - first_response) * say.uniform(0.45, 0.8), "reply",
                       worker, talk.agent_message(say, person, say.choice(talk.FOLLOW_UPS[kind]), self.agent_name(worker),
                                                  self.agent_team(worker)),
                       True, subject=re_subject, recipients=to_requester, parent=opened_entry,
                       author=self.agent_name(worker))
        if waiting:
            reason = rng.choice(["please try again and tell us", "please confirm a time we can call",
                                 "manager approval needed", "please send the item number"])
            asker = final_agent if routed_at else first_agent
            question = self.event(ticket, waiting[0], "waiting", asker,
                                  talk.agent_message(say, person, talk.WAIT_QUESTIONS[reason], self.agent_name(asker),
                                                     self.agent_team(asker), parent=last_in), True,
                                  subject=re_subject, recipients=requester_address, parent=last_in,
                                  author=self.agent_name(asker))
            answer = talk.fill(say, say.choice(talk.WAIT_ANSWERS[reason]), area)
            files = None
            if any(word in answer for word in ("attached", "photo", "Photo", "Screenshot")):
                files = talk.attachment(say, ticket_id, category, "approval-mail.pdf" if "forward" in answer else
                                        "photo-label.jpg" if "label" in answer else "screenshot.png")
            resumed = self.event(ticket, waiting[1], "resumed", person["username"],
                                 talk.requester_message(say, person, answer, parent=question), True,
                                 subject=re_subject, recipients=talk.DESK_ADDRESS, attachments=files,
                                 parent=question, author=who)
            last_in = resumed or last_in
        if escalated:
            self.event(ticket, escalated, "escalated", "sla-watch",
                       f"Resolution target of {priority} missed; escalated to the team lead", False)
        if escalated_2:
            self.event(ticket, escalated_2, "escalated", "sla-watch",
                       "Still open at 150 % of the target; escalated to the IT manager", False)
        note = rng.choice(texts.RESOLUTIONS[code])
        closing_words = "If anything is still not right, just answer this message within three days and the " \
                        "ticket opens again."
        resolved_entry = self.event(ticket, resolved, "resolved", final_agent,
                                    talk.agent_message(say, person, f"{note}\n\n{closing_words}",
                                                       self.agent_name(final_agent), self.agent_team(final_agent)),
                                    True, subject=re_subject, recipients=to_requester, parent=last_in,
                                    author=self.agent_name(final_agent))
        if reopened:
            back = self.event(ticket, reopened, "reopened", person["username"],
                              talk.requester_message(say, person, "Unfortunately the problem is back: "
                                                     f"{title[0].lower() + title[1:].rstrip('.')}. Could you please "
                                                     "have another look?", parent=resolved_entry), True,
                              subject=re_subject, recipients=talk.DESK_ADDRESS, parent=resolved_entry, author=who)
            self.event(ticket, resolved_again, "resolved", final_agent,
                       talk.agent_message(say, person, "We found a second cause and fixed it; we checked with you that "
                                          f"it works now.\n\n{closing_words}", self.agent_name(final_agent),
                                          self.agent_team(final_agent)),
                       True, subject=re_subject, recipients=to_requester, parent=back,
                       author=self.agent_name(final_agent))
        elif resolved_entry and channel != "monitoring" and say.random() < 0.3:
            self.event(ticket, resolved + timedelta(minutes=say.randint(8, 400)), "reply", person["username"],
                       talk.requester_message(say, person, say.choice(talk.THANKS), greet=False), True,
                       subject=re_subject, recipients=talk.DESK_ADDRESS, parent=resolved_entry, author=who)
        if ticket["status"] == "closed":
            self.event(ticket, closed, "closed", "system", "Closed automatically three days after resolution.",
                       False)
            if satisfaction:
                self.event(ticket, closed - timedelta(hours=rng.randint(2, 60)), "rated", person["username"],
                           f"Rated {satisfaction} of 5", True)
        if ticket["resolved_at"]:
            ticket["resolution_note"] = note if not reopen_count else "Fixed again and checked with the user."
        self.tickets.append(ticket)
        return ticket


def arrival(rng: random.Random, day_start_local: datetime) -> datetime:
    hour = weighted(rng, HOURS)
    return day_start_local + timedelta(hours=hour, minutes=rng.randint(0, 59), seconds=rng.randint(0, 59)) - LOCAL


def simulate(rng: random.Random, agents, requesters, locations, ci_ids, profile, seed=0) -> dict:
    desk = Desk(rng, agents, requesters, ci_ids, locations, seed)
    rate = PROFILES[profile] if isinstance(profile, str) else float(profile)
    first_day_local = (local(START)).replace(hour=0, minute=0, second=0, microsecond=0)
    for day in range(HISTORY_DAYS + 1):
        day_local = first_day_local + timedelta(days=day)
        weight = WEEKDAY[day_local.weekday()]
        month_end = day_local.day >= 28 or day_local.day <= 2
        count = poisson(rng, rate * weight * (1.08 if month_end else 1.0))
        for _ in range(count):
            opened = arrival(rng, day_local)
            if opened < START or opened > AS_OF:
                continue
            kind = "incident" if rng.random() < 0.58 else "request"
            person = desk.requester()
            site = desk.site_kind[person["location_id"]]
            mix = INCIDENT_MIX if kind == "incident" else REQUEST_MIX
            category = weighted(rng, mix[site])
            if month_end and kind == "incident" and site == "office" and rng.random() < 0.15:
                category = "software.erp"
            desk.new_ticket(opened, kind, category, person)
    problems = problem_records(rng, desk)
    changes = change_records(rng, desk, ci_ids)
    major_incidents(rng, desk, problems, changes)
    link_problems(rng, desk, problems)
    desk.tickets.sort(key=lambda t: (t["opened_at"], t["ticket_id"]))
    desk.events.sort(key=lambda e: (e["at"], e["ticket_id"], e["kind"]))
    return {"tickets": desk.tickets, "events": desk.events, "problems": problems, "changes": changes}


# ---- problems ---------------------------------------------------------------------------------------------------
def problem_records(rng: random.Random, desk: Desk) -> list:
    problems = []
    statuses = ["resolved"] * 21 + ["known_error"] * 9 + ["open"] * 7
    rng.shuffle(statuses)
    for index, (title, category, ci_key, team, cause, workaround) in enumerate(texts.PROBLEMS):
        opened = START + timedelta(days=rng.uniform(5, HISTORY_DAYS - 6), hours=rng.uniform(1, 8))
        status = statuses[index]
        resolved = opened + timedelta(days=rng.uniform(3, 30)) if status == "resolved" else None
        if resolved and resolved > AS_OF:
            status, resolved = "known_error", None
        problems.append({
            "problem_id": f"PRB-{301 + index}", "title": title, "status": status, "category_code": category,
            "ci_id": desk.ci.get(ci_key) if ci_key else None, "team_id": team, "owner": desk.agent(team),
            "root_cause": cause if status != "open" else None,
            "workaround": workaround,
            "opened_at": opened, "resolved_at": resolved})
    return problems


def link_problems(rng: random.Random, desk: Desk, problems: list) -> None:
    """Links up to a dozen incidents of the same category (and CI, where the problem has one) to each problem."""
    by_category = {}
    for ticket in desk.tickets:
        if ticket["problem_id"] is None:
            by_category.setdefault(ticket["category_code"], []).append(ticket)
    for problem in problems:
        if problem["problem_id"] in ("PRB-338", "PRB-339", "PRB-340"):
            continue
        window_start = problem["opened_at"] - timedelta(days=21)
        window_end = problem["resolved_at"] or AS_OF
        candidates = [t for t in by_category.get(problem["category_code"], [])
                      if window_start <= t["opened_at"] <= window_end and t["problem_id"] is None
                      and (problem["ci_id"] is None or t["ci_id"] == problem["ci_id"] or rng.random() < 0.15)]
        for ticket in rng.sample(candidates, min(len(candidates), rng.randint(3, 12))):
            ticket["problem_id"] = problem["problem_id"]
            link_at = max(ticket["opened_at"], problem["opened_at"]) + timedelta(minutes=rng.randint(10, 600))
            desk.event(ticket, link_at, "linked", problem["owner"], f"Linked to problem {problem['problem_id']}: "
                       f"{problem['title']}", False)


# ---- changes ----------------------------------------------------------------------------------------------------
def change_records(rng: random.Random, desk: Desk, ci_ids: dict) -> list:
    candidates = [key for key in ci_ids if key.split(":")[0] in ("app", "srv", "db", "net")]
    kind_of = {"app": "application", "srv": "server", "db": "database", "net": "network"}
    teams = {}
    for name, *_rest in cmdb.SERVERS:
        teams["srv:" + name] = "STORE" if name.startswith("pos-srv") else "INFRA"
    for key, *_rest, team, _crit in cmdb.APPLICATIONS:
        teams["app:" + key] = team
    cab = [a["username"] for a in desk.agents if a["cab_member"]]
    changes, number = [], 4100
    day = START - timedelta(days=12)
    horizon = AS_OF + timedelta(days=16)
    while day < horizon:
        for _ in range(poisson(rng, 1.25)):
            number += 1
            key = rng.choice(candidates)
            name = key.split(":", 1)[1]
            team = teams.get(key, "INFRA" if key.startswith("db:") else "NET" if key.startswith("net:") else "APPS")
            kind = weighted(rng, {"standard": 45, "normal": 45, "emergency": 10})
            risk = "low" if kind == "standard" else weighted(rng, {"low": 38, "medium": 46, "high": 16}) \
                if kind == "normal" else weighted(rng, {"medium": 50, "high": 50})
            version = next((a[3] for a in cmdb.APPLICATIONS if "app:" + a[0] == key), "1.0")
            title = rng.choice(texts.CHANGE_TITLES[kind_of[key.split(":")[0]]])
            title = title.format(name=name if not key.startswith("app:") else
                                 next(a[1] for a in cmdb.APPLICATIONS if "app:" + a[0] == key), version=version)
            day_local = local(day)
            if kind == "emergency":
                start = day + timedelta(hours=rng.uniform(2, 20))
            else:
                window = day_local.replace(hour=22, minute=0, second=0, microsecond=0)
                while window.weekday() not in ((1, 3) if kind == "normal" else (0, 1, 2, 3)):
                    window += timedelta(days=1)
                start = window - LOCAL + timedelta(minutes=rng.choice([0, 30, 60]))
            end = start + timedelta(minutes=rng.choice([60, 90, 120, 180, 240]))
            lead = {"standard": rng.uniform(1, 3) * 1440, "normal": rng.uniform(5, 10) * 1440,
                    "emergency": rng.uniform(40, 200)}[kind]
            requested = start - timedelta(minutes=lead)
            if requested > AS_OF:
                continue
            requester = desk.agent(team)
            approver, approved_at, decision = None, None, None
            if kind == "standard":
                decision, approved_at = "pre-approved", requested
            else:
                approver = rng.choice([u for u in cab if u != requester])
                approved_at = requested + timedelta(minutes=rng.uniform(30, 160) if kind == "emergency"
                                                    else rng.uniform(1, 3) * 1440)
                # Decisions of the history are all made: live requests get their approval in Capisco.
                approved_at = min(approved_at, start - timedelta(minutes=10), AS_OF - timedelta(minutes=30))
                approved_at = max(approved_at, requested + timedelta(minutes=5))
                decision = "rejected" if rng.random() < 0.06 else "approved"
            outcome = weighted(rng, {"completed": 88, "failed": 6, "cancelled": 6})
            if decision == "rejected":
                status = "rejected" if approved_at <= AS_OF else "awaiting_approval"
            elif approved_at > AS_OF:
                status = "awaiting_approval"
            elif start > AS_OF:
                status = "approved"
            elif end > AS_OF:
                status = "in_progress"
            else:
                status = outcome
            if status == "awaiting_approval":
                approver, approved_at = None, None
            changes.append({
                "change_id": f"CHG-{number}", "title": title, "change_kind": kind, "risk": risk, "status": status,
                "ci_id": ci_ids[key], "team_id": team, "requested_by": requester, "requested_at": requested,
                "approved_by": approver if status not in ("awaiting_approval",) and kind != "standard" else None,
                "approved_at": approved_at if status != "awaiting_approval" else None,
                "planned_start": start, "planned_end": end,
                "finished_at": end if status in ("completed", "failed") else None,
                "description": f"{title}. Owner team {team}; tested in the test environment first."
                if kind != "emergency" else f"{title}. Emergency change to restore service.",
                "backout_plan": "Restore the previous version from the snapshot taken before the change.",
                "problem_id": None})
        day += timedelta(days=1)
    return changes


# ---- major incidents --------------------------------------------------------------------------------------------
def major_incidents(rng: random.Random, desk: Desk, problems: list, changes: list) -> None:
    """Three declared outages: a store link, a failed payment-gateway change and an ongoing checkout slowdown."""
    base = len(texts.PROBLEMS)
    for offset, (title, category, ci_key, team, cause, workaround) in enumerate(texts.MAJOR_PROBLEMS):
        problems.append({"problem_id": f"PRB-{301 + base + offset}", "title": title,
                         "status": "known_error" if offset == 2 else "resolved", "category_code": category,
                         "ci_id": desk.ci[ci_key], "team_id": team, "owner": desk.agent(team),
                         "root_cause": cause, "workaround": workaround, "opened_at": None, "resolved_at": None})
    link_problem, gateway_problem, shop_problem = problems[-3], problems[-2], problems[-1]

    # 1. Phuket store offline for about three hours, 61 days ago.
    start = AS_OF - timedelta(days=61) + timedelta(hours=4, minutes=20)
    link_problem.update(opened_at=start + timedelta(hours=3), resolved_at=start + timedelta(days=6))
    cluster(rng, desk, start, 12, "LOC-HKT", ["network.link", "hardware.till", "software.pos"],
            desk.ci["net:rtr-hkt-01"], link_problem["problem_id"], None, pace=0.55, team="NET",
            alert="Monitoring: store router rtr-hkt-01 unreachable")

    # 2. A failed change on the card payment gateway, 33 days ago: cards declined in every store until the back-out.
    change_start = AS_OF - timedelta(days=33) - timedelta(hours=9, minutes=30)
    cab = [a["username"] for a in desk.agents if a["cab_member"]]
    failed = {"change_id": "CHG-4099", "title": "Release Card payment gateway 3.8", "change_kind": "normal",
              "risk": "medium", "status": "failed", "ci_id": desk.ci["app:paygw"], "team_id": "APPS",
              "requested_by": desk.by_team["APPS"][1], "requested_at": change_start - timedelta(days=7),
              "approved_by": cab[1], "approved_at": change_start - timedelta(days=5),
              "planned_start": change_start, "planned_end": change_start + timedelta(hours=2),
              "finished_at": change_start + timedelta(hours=11, minutes=40),
              "description": "Release Card payment gateway 3.8. New scheme certificates and contactless limits.",
              "backout_plan": "Reinstall 3.7 from the package kept on pay-gw-01 and pay-gw-02.",
              "problem_id": gateway_problem["problem_id"]}
    changes.append(failed)
    morning = change_start + timedelta(hours=10, minutes=10)
    gateway_problem.update(opened_at=morning + timedelta(hours=1), resolved_at=morning + timedelta(days=9))
    cluster(rng, desk, morning, 24, None, ["hardware.till"], desk.ci["app:paygw"], gateway_problem["problem_id"],
            failed["change_id"], pace=0.25, spread_minutes=150, priority_weights={"P1": 40, "P2": 60},
            alert="Card terminals decline every card")

    # 3. Checkout slow on the online shop since two days ago; still open.
    evening = AS_OF - timedelta(days=2) + timedelta(hours=9)
    shop_problem.update(opened_at=evening + timedelta(hours=5), resolved_at=None)
    cluster(rng, desk, evening, 11, "LOC-HQ", ["software.shop"], desk.ci["app:orderapi"],
            shop_problem["problem_id"], None, pace=5.0, spread_minutes=1500,
            departments=("E-commerce", "Customer care"), alert="Monitoring: checkout response time above 8 s")

    # 4. More disk for the file share, a standard change running right now.
    window = AS_OF - timedelta(minutes=40)
    changes.append({"change_id": "CHG-4098", "title": "Add 200 GB disk to files-01", "change_kind": "standard",
                    "risk": "low", "status": "in_progress", "ci_id": desk.ci["srv:files-01"], "team_id": "INFRA",
                    "requested_by": desk.by_team["INFRA"][2], "requested_at": window - timedelta(days=2),
                    "approved_by": None, "approved_at": window - timedelta(days=2), "planned_start": window,
                    "planned_end": window + timedelta(hours=1, minutes=30), "finished_at": None,
                    "description": "Add 200 GB disk to files-01. Standard change; the share stays online.",
                    "backout_plan": "Detach the new disk; nothing else changes.", "problem_id": None})

    # 5. No Wi-Fi in the Chiang Mai stockroom since this morning, reported in the portal by the store manager.
    manager = next(p for p in desk.requesters if p["username"] == org.names.username(*org.DEMO_REQUESTER[:2]))
    desk.new_ticket(AS_OF - timedelta(hours=2, minutes=40), "incident", "network.wifi", manager, priority="P2",
                    channel="portal", ci_id=desk.ci["net:ap-cnx-02"], title="No Wi-Fi in the stockroom", pace=2.0,
                    team="NET")


def cluster(rng, desk, start, count, location, categories, ci_id, problem_id, change_id, pace, spread_minutes=120,
            priority_weights=None, departments=None, alert=None, team="APPS"):
    first = True
    for index in range(count):
        opened = start + timedelta(minutes=0 if first else rng.uniform(2, spread_minutes))
        if location:
            pool = [p for p in desk.by_site[location] if not departments or p["department"] in departments]
            person = rng.choice(pool)
        else:
            person = desk.requester(location=rng.choice(org.STORES))
        priority = "P1" if first else weighted(rng, priority_weights or {"P1": 25, "P2": 60, "P3": 15})
        channel = "monitoring" if first else None
        ticket = desk.new_ticket(opened, "incident", categories[index % len(categories)], person, priority=priority,
                                 channel=channel, ci_id=ci_id, pace=pace, problem_id=problem_id,
                                 change_id=change_id, team=team, title=alert if first and alert else None)
        desk.event(ticket, opened + timedelta(minutes=rng.randint(15, 50)), "linked", "triage",
                   f"Linked to problem {problem_id}" + (f" and change {change_id}" if change_id else ""), False)
        first = False


def ci_states(tickets: list, changes: list) -> dict:
    """CI status at AS_OF: down or degraded while a P1/P2 incident on it is open, maintenance during a change."""
    state = {}
    for change in changes:
        if change["status"] == "in_progress":
            state[change["ci_id"]] = "maintenance"
    for ticket in tickets:
        if ticket["ci_id"] and ticket["kind"] == "incident" and ticket["status"] not in ("resolved", "closed"):
            if ticket["priority"] == "P1" or (ticket["priority"] == "P2" and ticket["category_code"] == "network.wifi"):
                state[ticket["ci_id"]] = "down" if ticket["category_code"].startswith("network") else "degraded"
            elif ticket["priority"] == "P2" and ticket["ci_id"] not in state:
                state[ticket["ci_id"]] = "degraded"
    return state
