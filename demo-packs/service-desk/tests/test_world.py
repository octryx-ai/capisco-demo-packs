"""The seeded world is a plausible service desk: sizes, names, CMDB shape, service levels, CAB decisions, the seed
mails and the triage rules for incoming mail."""
from __future__ import annotations

from collections import Counter

import content_model as model
from deskworld import inbox, names, texts


def by_key(rows, key):
    return {row[key]: row for row in rows}


def test_sizes_of_the_quickstart(world):
    tables = world.tables
    assert len(tables["configuration_items"]) == 150
    assert 1850 <= len(tables["tickets"]) <= 2200
    assert 100 <= len(tables["changes"]) <= 150
    assert len(tables["problems"]) == 40
    kinds = sum(len(tables[t]) for t in ("services", "applications", "servers", "databases", "network_devices"))
    assert kinds == 150  # every CI is exactly one kind (is-a)


def test_names_come_from_syllables(world):
    people = world.tables["agents"] + world.tables["requesters"]
    for person in people:
        for word in person["display_name"].split():
            assert names.splits_into_syllables(word), person["display_name"]


def test_demo_people_are_in_the_data(world):
    agents = by_key(world.tables["agents"], "username")
    requesters = by_key(world.tables["requesters"], "username")
    for person in model.DEMO_USERS:
        if person["agent"]:
            assert agents[person["username"]]["active"]
        else:
            assert person["username"] in requesters and person["username"] not in agents
    assert agents["piyachai.s"]["cab_member"] and not agents["narawan.k"]["cab_member"]


def test_dependencies_form_a_service_tree_down_to_the_network(world):
    items = by_key(world.tables["configuration_items"], "ci_id")
    edges = [(r["source_ci"], r["target_ci"]) for r in world.tables["ci_relations"]]
    assert all(s in items and t in items and s != t for s, t in edges)
    below = {}
    for source, target in edges:
        below.setdefault(source, set()).add(target)
    servers = {r["ci_id"] for r in world.tables["servers"]}
    for service in world.tables["services"]:
        seen, todo = set(), [service["ci_id"]]
        while todo:
            for nxt in below.get(todo.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        assert seen & servers, service["ci_id"]


def test_service_levels_are_realistic(world):
    tickets = world.tables["tickets"]
    assert Counter(t["kind"] for t in tickets).keys() == {"incident", "request"}
    assert set(Counter(t["priority"] for t in tickets)) == {"P1", "P2", "P3", "P4"}
    resolved = [t for t in tickets if t["resolved_at"]]
    met = sum(1 for t in resolved if t["resolved_at"] <= t["resolve_due_at"])
    assert 0.75 <= met / len(resolved) <= 0.95  # targets are mostly met, and some are missed
    # The archive holds finished tickets only; what was still open comes in as mail.
    assert {t["status"] for t in tickets} == {"resolved", "closed"}
    assert 20 <= len([m for m in world.mails if m["id"].startswith("open-")]) <= 120


def test_cab_decisions_take_a_second_person(world):
    agents = by_key(world.tables["agents"], "username")
    for change in world.tables["changes"]:
        if change["change_kind"] == "standard" or change["status"] == "awaiting_approval":
            continue
        if change["status"] in ("approved", "in_progress", "completed", "failed", "rejected"):
            assert change["approved_by"] and change["approved_by"] != change["requested_by"], change["change_id"]
            assert agents[change["approved_by"]]["cab_member"], change["change_id"]


def test_seed_mails_read_like_requesters(world):
    """One mail per open ticket, oldest first, written by its requester (or Monitoring); then the extra mails."""
    mails = world.mails
    people = by_key(world.tables["requesters"], "username")
    opening = [m for m in mails if m["id"].startswith("open-")]
    assert len({m["id"] for m in mails}) == len(mails)
    for mail in opening:
        assert mail["subject"] and mail["body"].strip()
        if mail["from"] == "monitoring@valunthi.example":
            assert mail["body"].startswith("Check failed: ")
        else:
            local, domain = mail["from"].split("@")
            assert domain == "valunthi.example" and people[local]["display_name"] == mail["from_name"]
            assert mail["body"].split("\n")[0].endswith(",")  # a greeting
            assert mail["body"].strip().split("\n")[-1].strip()  # signed
        assert all(address.endswith("@valunthi.example") and address != "it-help@valunthi.example"
                   for address in mail["cc"])
    files = [m["attachment"] for m in opening if "attachment" in m]
    assert 2 <= len(files) <= 20 and all(f["content_type"] == "text/plain" and f["text"] for f in files)
    keys = {m["id"] for m in mails}
    again = [m for m in mails if m["id"].startswith("again-")]
    assert len(again) == 2 and all(m["follows"] in keys and m["subject"].startswith("Re: ") for m in again)
    absent = [m for m in mails if m.get("automatic")]
    assert len(absent) == 1 and absent[0]["answers_desk_to"] in keys
    assert any(m["id"] == "outsider" and not m["from"].endswith("@valunthi.example") for m in mails)


def test_triage_finds_the_category_of_every_title():
    """The subject of a requester's mail gives its category: every title the world uses is recognised."""
    for category, titles in texts.TITLES.items():
        for title in titles:
            for n in range(1, 7):
                for area in texts.AREAS:
                    subject = title.format(n=n, area=area)
                    assert inbox.classify(subject)[0] == category, subject
                    assert inbox.classify("Re: " + subject.upper())[0] == category, subject
    assert inbox.classify("Hello") == (inbox.FALLBACK_CATEGORY, None)


def test_triage_rules_point_to_existing_rows(world):
    categories = {c["category_code"] for c in world.tables["categories"]}
    items = {c["ci_id"] for c in world.tables["configuration_items"]}
    routes = world.tables["mail_routes"]
    assert len({r["pattern"] for r in routes}) == len(routes) == len(inbox.ROUTES)
    assert all(r["category_code"] in categories and (r["ci_id"] is None or r["ci_id"] in items) for r in routes)
    assert sum(1 for _, _, _, ci in inbox.ROUTES if ci) == sum(1 for r in routes if r["ci_id"])
