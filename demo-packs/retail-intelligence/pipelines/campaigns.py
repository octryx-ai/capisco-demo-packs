"""Synthetic marketing campaigns: name, channel, window, target countries and segment, budget (seeded).

Online Retail II records no marketing; these campaigns are invented. Their effect is not simulated either: the
cockpit compares the real revenue in a campaign's window with the same weekdays of the four weeks before.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

CAMPAIGN_COLUMNS = ("campaign_id", "name", "channel", "starts_on", "ends_on", "target_region", "target_segment",
                    "budget", "source")
# (name, channel, month, day, length in days, target region, target segment)
PLAN = (("Winter clearance", "email", 1, 10, 14, "all", "all"),
        ("Valentine gift edit", "social", 2, 1, 12, "United Kingdom", "all"),
        ("Spring range launch", "catalogue", 3, 8, 21, "all", "all"),
        ("Garden and picnic week", "email", 5, 10, 7, "United Kingdom", "all"),
        ("Continental free carriage", "email", 6, 6, 10, "Europe", "all"),
        ("Summer trade show follow-up", "trade show", 7, 12, 14, "all", "loyal"),
        ("Win-back mailing", "email", 8, 22, 21, "all", "lapsed"),
        ("Autumn catalogue", "catalogue", 9, 5, 28, "all", "all"),
        ("Christmas early order", "email", 10, 3, 21, "all", "loyal"),
        ("Christmas last orders", "social", 11, 21, 14, "United Kingdom", "all"))
SOURCE = "synthetic"


def build_campaigns(seed: int, first: date, last: date) -> list:
    """The plan repeated for every year of the data whose window lies inside it; budgets are seeded."""
    rng = random.Random(f"{seed}:campaigns")
    rows = []
    for year in range(first.year, last.year + 1):
        for name, channel, month, day, length, region, segment in PLAN:
            starts = date(year, month, day) + timedelta(days=rng.randint(-3, 3))
            ends = starts + timedelta(days=length - 1)
            if starts < first or ends > last:
                continue
            rows.append((f"CMP-{year % 100:02d}{month:02d}-{len(rows) + 1:02d}", f"{name} {year}", channel, starts,
                         ends, region, segment, rng.randrange(2000, 16000, 250), SOURCE))
    return rows
