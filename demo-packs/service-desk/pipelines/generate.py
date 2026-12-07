"""Writes the fictional company's CMDB, 90 days of its service desk and the seed mails (standard library only).

    python pipelines/generate.py --seed 42 --profile quickstart --out data

The rows come from deskworld (org, cmdb, tickets, inbox): CSV files of the archive (tickets resolved or closed by the
end of the history) and mail/seed-mails.json, the mails that bring the open tickets in (pipelines/send_mail.py).
generation.json records seed, profile, the end of the history (AS_OF) and a checksum; load.py later moves every time
forward so that the history ends when you load it.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import date, datetime
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PACK))

from deskworld import tickets as ticket_module  # noqa: E402
from deskworld import world as world_module  # noqa: E402

# Table -> CSV columns, in load order (parents before children).
TABLES = {
    "locations": ("location_id", "name", "kind", "city", "province", "country_code"),
    "teams": ("team_id", "name", "description"),
    "agents": ("username", "display_name", "team_id", "is_lead", "cab_member", "active"),
    "requesters": ("username", "display_name", "department", "job_title", "location_id", "vip"),
    "categories": ("category_code", "label", "parent_code", "ticket_kind", "team_id"),
    "sla_policies": ("policy_id", "ticket_kind", "priority", "priority_label", "response_minutes", "resolve_minutes"),
    "ci_classes": ("class_code", "label", "parent_code"),
    "configuration_items": ("ci_id", "name", "class_code", "status", "location_id", "owner_team", "criticality",
                            "environment", "installed_on"),
    "services": ("ci_id", "service_hours", "customer_facing"),
    "applications": ("ci_id", "platform", "version"),
    "servers": ("ci_id", "os_family", "cpu_cores", "memory_gb", "hosting", "ip_address"),
    "databases": ("ci_id", "engine", "size_gb", "backup_policy"),
    "network_devices": ("ci_id", "device_kind", "ip_address", "port_count", "firmware"),
    "ci_relations": ("source_ci", "target_ci", "relation_kind"),
    "problems": ("problem_id", "title", "status", "category_code", "ci_id", "team_id", "owner", "root_cause",
                 "workaround", "opened_at", "resolved_at"),
    "changes": ("change_id", "title", "change_kind", "risk", "status", "ci_id", "team_id", "requested_by",
                "requested_at", "approved_by", "approved_at", "planned_start", "planned_end", "finished_at",
                "description", "backout_plan", "problem_id"),
    "tickets": ("ticket_id", "kind", "title", "category_code", "priority", "status", "channel", "requester",
                "team_id", "assignee", "ci_id", "problem_id", "change_id", "opened_at", "response_due_at",
                "resolve_due_at", "first_response_at", "resolved_at", "closed_at", "escalation_level",
                "escalated_at", "reopened_count", "resolution_code", "resolution_note", "satisfaction"),
    "mail_routes": ("pattern", "category_code", "weight", "ci_id"),
}
MAILS = "mail/seed-mails.json"


def cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return ticket_module.iso(value)
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def generate(seed: int, profile, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    world = world_module.build(seed, profile)
    digest = hashlib.sha256()
    counts = {}
    for table, columns in TABLES.items():
        rows = world.tables[table]
        path = out / f"{table}.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(columns)
            for row in rows:
                writer.writerow([cell(row.get(c)) for c in columns])
        digest.update(path.read_bytes())
        counts[table] = len(rows)
    mails = out / MAILS
    mails.parent.mkdir(parents=True, exist_ok=True)
    mails.write_text(json.dumps(world.mails, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    digest.update(mails.read_bytes())
    counts["seed_mails"] = len(world.mails)
    meta = {"seed": seed, "profile": profile, "as_of": ticket_module.iso(ticket_module.AS_OF),
            "history_start": ticket_module.iso(ticket_module.START), "history_days": ticket_module.HISTORY_DAYS,
            "counts": counts, "sha256": digest.hexdigest(), "source": "synthetic"}
    (out / "generation.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--profile", default="quickstart",
                        help="quickstart (about 23 tickets a day), standard (ten times as many) or tickets per day")
    parser.add_argument("--out", type=Path, default=PACK / "data")
    args = parser.parse_args(argv)
    profile = args.profile if args.profile in world_module.PROFILES else float(args.profile)
    meta = generate(args.seed, profile, args.out)
    print(json.dumps({k: meta[k] for k in ("seed", "profile", "as_of", "counts")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
