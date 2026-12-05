"""Builds the synthetic decision history of rule-made work orders: approvals, rejections and executed work.

Proposals of the last OPEN_WINDOW before the end of the data stay open, so the live demo has work to approve.
"""
from __future__ import annotations

import random
from datetime import timedelta
from decimal import Decimal

from stable_ids import stable_id

DECISION_COLUMNS = ("decision_id", "work_order_id", "decision", "decided_by", "decided_at", "lead_time_hours",
                    "note", "source")
OPEN_WINDOW = timedelta(days=4)
# Share of older proposals nobody has decided yet; they age in the backlog.
UNDECIDED_SHARE = 0.06
# Hours from proposal to decision, drawn uniformly per priority.
LEAD_HOURS = {"high": (0.5, 10.0), "medium": (2.0, 30.0), "low": (4.0, 48.0)}
# Approved work starts 0.5 to 8 hours after the decision, or 3 to 10 days later when it waits for parts.
WAITING_FOR_PARTS_SHARE = 0.12
# (action, shortest, longest minutes) per work order kind.
EXECUTION = {"tool_change": ("tool_replacement", 20, 45), "cooling_check": ("cooling_system_service", 45, 120),
             "drive_check": ("drive_service", 60, 150)}
DEFAULT_EXECUTION = ("maintenance", 30, 90)
REJECT_NOTES = ("Reading confirmed normal on site", "Covered by the next planned inspection",
                "Duplicate of work already scheduled", "Tool changed during the last changeover")
SOURCE = "synthetic"


def approval_chance(max_risk) -> float:
    """0.5 at the proposal threshold 0.9, rising to 0.75 at risk 1.0."""
    return min(0.75, max(0.5, 0.5 + 2.5 * (float(max_risk) - 0.9)))


def decide(proposal: dict, as_of, seed: int, site_id: str, roster) -> dict:
    """Returns the decision, the new status and any executed work for one proposal, or None if it stays open.

    Each proposal draws from its own seeded stream, so the outcome does not depend on processing order.
    """
    rng = random.Random(f"{seed}:decision:{proposal['work_order_id']}")
    lead = rng.uniform(*LEAD_HOURS[proposal["priority"]])
    undecided = rng.random() < UNDECIDED_SHARE
    approve = rng.random() < approval_chance(proposal["max_risk"])
    waits = rng.random() < WAITING_FOR_PARTS_SHARE
    decided_at = proposal["created_at"] + timedelta(hours=lead)
    if proposal["created_at"] > as_of - OPEN_WINDOW or undecided or decided_at > as_of:
        return None
    duty = roster.on_duty(site_id, decided_at)
    decided_by = rng.choice(sorted(duty["shift_lead"] + duty["technician"]))
    note = "Approved for execution" if approve else rng.choice(REJECT_NOTES)
    outcome = {
        "decision": (stable_id("DEC", proposal["work_order_id"]), proposal["work_order_id"],
                     "approved" if approve else "rejected", decided_by, decided_at,
                     Decimal(str(round(lead, 2))), note, SOURCE),
        "status": "approved" if approve else "rejected",
        "approved_by": decided_by if approve else None,
        "completed_at": None,
        "event": None,
    }
    if approve:
        action, shortest, longest = EXECUTION.get(proposal["kind"], DEFAULT_EXECUTION)
        delay = rng.uniform(72.0, 240.0) if waits else rng.uniform(0.5, 8.0)
        started = decided_at + timedelta(hours=delay)
        minutes = rng.randint(shortest, longest)
        finished = started + timedelta(minutes=minutes)
        if finished <= as_of:
            technician, crew = roster.technician(rng, site_id, started)
            outcome.update(status="completed", completed_at=finished)
            outcome["event"] = (stable_id("EV-R", proposal["work_order_id"]), proposal["work_order_id"],
                                proposal["asset_id"], action, started, finished, minutes, crew, SOURCE,
                                technician, None)
    return outcome


def decide_all(proposals: list, as_of, seed: int, site_of: dict, roster) -> dict:
    """Returns {'decisions', 'updates', 'events'}; updates are (status, approved_by, completed_at, work_order_id)."""
    decisions, updates, events = [], [], []
    for proposal in sorted(proposals, key=lambda p: p["work_order_id"]):
        outcome = decide(proposal, as_of, seed, site_of[proposal["asset_id"]], roster)
        if outcome is None:
            continue
        decisions.append(outcome["decision"])
        updates.append((outcome["status"], outcome["approved_by"], outcome["completed_at"],
                        proposal["work_order_id"]))
        if outcome["event"]:
            events.append(outcome["event"])
    return {"decisions": decisions, "updates": updates, "events": events}
