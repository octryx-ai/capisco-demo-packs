"""The fictional company Valunthi Home Co., Ltd.: sites, IT teams, agents, staff, ticket categories and service levels.

A home-goods retailer with a head office in Bangkok, a distribution centre, six stores and an online shop. About 170
staff raise tickets; an IT department of 20 people in six teams works them.
"""
from __future__ import annotations

import random

from deskworld import names

COMPANY = "Valunthi Home Co., Ltd."
TIME_ZONE = "Asia/Bangkok"

# location_id, name, kind, city, province, country_code
LOCATIONS = [
    ("LOC-HQ", "Head office", "office", "Bangkok", "Bangkok", "TH"),
    ("LOC-SR", "Server room (head office)", "server room", "Bangkok", "Bangkok", "TH"),
    ("LOC-DC", "Distribution centre", "warehouse", "Bang Phli", "Samut Prakan", "TH"),
    ("LOC-CL", "Cloud region", "cloud", "Singapore", "Singapore", "SG"),
    ("LOC-SUK", "Store Sukhumvit", "store", "Bangkok", "Bangkok", "TH"),
    ("LOC-CNX", "Store Chiang Mai", "store", "Chiang Mai", "Chiang Mai", "TH"),
    ("LOC-HKT", "Store Phuket", "store", "Phuket", "Phuket", "TH"),
    ("LOC-KKC", "Store Khon Kaen", "store", "Khon Kaen", "Khon Kaen", "TH"),
    ("LOC-HDY", "Store Hat Yai", "store", "Hat Yai", "Songkhla", "TH"),
    ("LOC-PTY", "Store Pattaya", "store", "Pattaya", "Chon Buri", "TH"),
]
STORES = [loc[0] for loc in LOCATIONS if loc[2] == "store"]
STORE_CODE = {loc: loc[4:] for loc in STORES}

# team_id, name, what it does
TEAMS = [
    ("SD", "Service Desk", "First line: takes every call and portal ticket, solves sign-in and account issues"),
    ("EUC", "Workplace and Devices", "Laptops, printers, email, office software and new equipment"),
    ("NET", "Network and Connectivity", "Store and site links, Wi-Fi, firewalls and remote access"),
    ("STORE", "Store Systems", "Tills, POS software, scanners, scales and label printers in the stores"),
    ("APPS", "Business Applications", "ERP, online shop, warehouse app, reporting and permissions"),
    ("INFRA", "Servers and Databases", "Servers, databases, backup and the cloud region"),
]
TEAM_SIZES = {"SD": 5, "EUC": 3, "NET": 3, "STORE": 3, "APPS": 3, "INFRA": 3}

# Fixed people the README and the installer refer to; their names are built from the generator's syllables.
DEMO_AGENT = ("Narawan", "Kitpon", "SD")          # narawan.k, first-line agent
IT_MANAGER = ("Sritida", "Phanu", "SD")           # sritida.p, IT manager, leads the Service Desk, sits on the CAB
CAB_APPROVER = ("Piyachai", "Sonrin", "INFRA")    # piyachai.s, Servers and Databases lead, sits on the CAB
DEMO_REQUESTER = ("Lawan", "Chaimo", "LOC-CNX")   # lawan.c, store manager in Chiang Mai, uses the portal

# Staff per site: department -> people.
STAFF_PLAN = {
    "LOC-HQ": {"Finance": 12, "Human resources": 6, "Purchasing": 9, "Marketing": 8, "E-commerce": 10,
               "Management": 5, "Customer care": 10},
    "LOC-DC": {"Warehouse": 24, "Transport": 6},
    **{store: {"Store team": 12} for store in STORES},
}

# category_code, label, parent_code, ticket kind ('incident', 'request' or None for a group), team that takes it
CATEGORIES = [
    ("hardware", "Hardware", None, None, None),
    ("hardware.computer", "Laptop or desktop", "hardware", "incident", "EUC"),
    ("hardware.printer", "Printer", "hardware", "incident", "EUC"),
    ("hardware.till", "Till or card terminal", "hardware", "incident", "STORE"),
    ("hardware.scanner", "Scanner or label printer", "hardware", "incident", "STORE"),
    ("software", "Software", None, None, None),
    ("software.erp", "ERP", "software", "incident", "APPS"),
    ("software.shop", "Online shop", "software", "incident", "APPS"),
    ("software.warehouse", "Warehouse app", "software", "incident", "APPS"),
    ("software.email", "Email and calendar", "software", "incident", "EUC"),
    ("software.pos", "Till software", "software", "incident", "STORE"),
    ("network", "Network", None, None, None),
    ("network.wifi", "Wi-Fi", "network", "incident", "NET"),
    ("network.link", "Site connection", "network", "incident", "NET"),
    ("network.remote", "Remote access", "network", "incident", "NET"),
    ("infrastructure", "Servers and data", None, None, None),
    ("infrastructure.server", "Server or storage", "infrastructure", "incident", "INFRA"),
    ("infrastructure.restore", "Restore a file", "infrastructure", "request", "INFRA"),
    ("access", "Access", None, None, None),
    ("access.signin", "Password or sign-in", "access", "incident", "SD"),
    ("access.account", "New or changed account", "access", "request", "SD"),
    ("access.permission", "Permission in an application", "access", "request", "APPS"),
    ("request", "Requests", None, None, None),
    ("request.equipment", "New equipment", "request", "request", "EUC"),
    ("request.software", "Software installation", "request", "request", "EUC"),
    ("request.report", "Report or data extract", "request", "request", "APPS"),
    ("request.onboarding", "New starter set-up", "request", "request", "SD"),
    ("request.other", "Other request", "request", "request", "SD"),
]

# Service level targets in clock minutes: (kind, priority) -> (first response, resolution).
SLA = {
    ("incident", "P1"): (15, 240), ("incident", "P2"): (60, 480), ("incident", "P3"): (240, 1440),
    ("incident", "P4"): (480, 4320),
    ("request", "P2"): (120, 2880), ("request", "P3"): (480, 7200), ("request", "P4"): (1440, 14400),
}
PRIORITY_LABEL = {"P1": "Critical", "P2": "High", "P3": "Moderate", "P4": "Low"}


def build_people(rng: random.Random) -> tuple:
    """Agents (IT staff with Capisco-style user names) and requesters (everybody else)."""
    taken = set()

    def person(fixed=None):
        given, family = fixed if fixed else names.person(rng)
        user = names.username(given, family)
        while user in taken:  # a second 'Kala T.' gets a longer initial
            given, family = names.person(rng)
            user = names.username(given, family)
        taken.add(user)
        return user, f"{given} {family}"

    agents = []
    # The first person of a team leads it; the Service Desk is led by the IT manager.
    fixed = {"SD": [IT_MANAGER[:2], DEMO_AGENT[:2]], "INFRA": [CAB_APPROVER[:2]]}
    for team_id, _, _ in TEAMS:
        for index in range(TEAM_SIZES[team_id]):
            preset = fixed.get(team_id, [])
            user, display = person(preset[index] if index < len(preset) else None)
            agents.append({"username": user, "display_name": display, "team_id": team_id,
                           "is_lead": index == 0, "cab_member": index == 0 and team_id in ("SD", "INFRA", "NET",
                                                                                          "APPS"),
                           "active": True})
    requesters = []
    demo_user, demo_display = person(DEMO_REQUESTER[:2])
    for location_id, departments in STAFF_PLAN.items():
        for department, count in departments.items():
            for index in range(count):
                if location_id == DEMO_REQUESTER[2] and index == 0:
                    user, display, title = demo_user, demo_display, "Store manager"
                else:
                    user, display = person()
                    title = ("Store manager" if department == "Store team" and index == 0 else
                             "Head of " + department.lower() if index == 0 else
                             "Team member")
                requesters.append({"username": user, "display_name": display, "department": department,
                                   "job_title": title, "location_id": location_id,
                                   "vip": department == "Management" or title.startswith("Head of")})
    return agents, requesters


def locations() -> list:
    return [dict(zip(("location_id", "name", "kind", "city", "province", "country_code"), loc)) for loc in LOCATIONS]


def teams() -> list:
    return [dict(zip(("team_id", "name", "description"), team)) for team in TEAMS]


def categories() -> list:
    return [dict(zip(("category_code", "label", "parent_code", "ticket_kind", "team_id"), c)) for c in CATEGORIES]


def sla_policies() -> list:
    return [{"policy_id": f"{kind[:3].upper()}-{priority}", "ticket_kind": kind, "priority": priority,
             "priority_label": PRIORITY_LABEL[priority], "response_minutes": response,
             "resolve_minutes": resolve} for (kind, priority), (response, resolve) in SLA.items()]
