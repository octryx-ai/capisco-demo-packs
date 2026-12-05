"""Content-derived ids, so a rerun over the same inputs gives the same ids."""
from __future__ import annotations

import hashlib


def stable_id(prefix: str, *parts) -> str:
    return f"{prefix}-" + hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:16]
