"""Builds the whole seeded world: company, CMDB, the ticket archive, problems, changes and the seed mails."""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from deskworld import cmdb, inbox, org, tickets

PROFILES = tickets.PROFILES
# A ticket in one of these states at AS_OF is history; any other was still being worked on and comes in by mail.
ARCHIVED = ("resolved", "closed")


@dataclass
class World:
    seed: int
    profile: object
    tables: dict = field(default_factory=dict)
    mails: list = field(default_factory=list)


def build(seed: int = 42, profile="quickstart") -> World:
    rng = random.Random(seed)
    agents, requesters = org.build_people(rng)
    locations = org.locations()
    configuration = cmdb.build(rng, tickets.AS_OF.date())
    desk = tickets.simulate(rng, agents, requesters, locations, configuration["ids"], profile, seed)
    states = tickets.ci_states(desk["tickets"], desk["changes"])
    for item in configuration["configuration_items"]:
        item["status"] = states.get(item["ci_id"], item["status"])
    archive = [t for t in desk["tickets"] if t["status"] in ARCHIVED]
    live = [t for t in desk["tickets"] if t["status"] not in ARCHIVED]
    people = {p["username"]: p for p in requesters}
    sites = {loc["location_id"]: loc["name"] for loc in locations}
    tables = {
        "locations": locations, "teams": org.teams(), "agents": agents, "requesters": requesters,
        "categories": org.categories(), "sla_policies": org.sla_policies(),
        "ci_classes": configuration["ci_classes"], "configuration_items": configuration["configuration_items"],
        "services": configuration["services"], "applications": configuration["applications"],
        "servers": configuration["servers"], "databases": configuration["databases"],
        "network_devices": configuration["network_devices"], "ci_relations": configuration["ci_relations"],
        "problems": desk["problems"], "changes": desk["changes"], "tickets": archive,
        "mail_routes": inbox.route_rows(configuration["ids"]),
    }
    return World(seed, profile, tables, inbox.seed_mails(seed, live, desk["events"], people, sites))
