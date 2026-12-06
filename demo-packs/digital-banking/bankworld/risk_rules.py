"""The payment risk score of the Risk check API, also used for the synthetic history (so both agree).

Score 0-100 from four documented parts; the band decides whether a person must release the payment:

| Part | Points |
|---|---|
| Amount | 0 up to 500, rising with log10(amount) to 55 at 50,000 and above |
| Payee name check | match 0, close match 15, unknown account 20, no match 35 |
| Currency | 0 for EUR, 8 for any other |
| Round amount | 5 when the amount is at least 1,000 and a multiple of 1,000 |

An IBAN with a wrong check sum scores 100. Bands: low < 40, medium < 70, high >= 70. A payment needs a
second person when the band is high or the payee name does not match.
"""
from __future__ import annotations

import math
import re
import unicodedata
from difflib import SequenceMatcher

PAYEE_POINTS = {"match": 0, "close_match": 15, "unknown": 20, "no_match": 35}
BANDS = ((40, "low"), (70, "medium"), (101, "high"))


def normalise(name: str) -> list:
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    words = re.findall(r"[a-z0-9]+", text)
    return [w for w in words if w not in ("ltd", "co", "partners", "group", "the", "and")]


def name_match(registered: str | None, given: str) -> str:
    """match, close_match, no_match, or unknown when the account has no registered holder here."""
    if registered is None:
        return "unknown"
    a, b = normalise(registered), normalise(given)
    if not b:
        return "no_match"
    if a == b:
        return "match"
    joined_a, joined_b = " ".join(a), " ".join(b)
    ratio = SequenceMatcher(None, joined_a, joined_b).ratio()
    # Initials or a missing first name: "K. Tenvosel" or "Tenvosel" for "Kalo Tenvosel".
    surname_ok = bool(a) and bool(b) and a[-1] == b[-1]
    if ratio >= 0.85 or (surname_ok and all(w[0] == x[0] for w, x in zip(a, b))):
        return "close_match"
    return "no_match"


def amount_points(amount: float) -> float:
    if amount <= 500:
        return 0.0
    span = math.log10(50000) - math.log10(500)
    return min(55.0, 55.0 * (math.log10(amount) - math.log10(500)) / span)


def band(score: float) -> str:
    return next(name for limit, name in BANDS if score < limit)


def score(amount: float, currency: str, payee_match: str, iban_ok: bool = True) -> dict:
    """The score with its reasons; deterministic for the same inputs."""
    if not iban_ok:
        return {"score": 100, "band": "high", "reasons": ["IBAN check digits are wrong"]}
    reasons, total = [], 0.0
    points = amount_points(amount)
    if points:
        reasons.append(f"amount {amount:,.2f} adds {points:.0f}")
    total += points
    payee = PAYEE_POINTS[payee_match]
    if payee:
        reasons.append(f"payee name {payee_match.replace('_', ' ')} adds {payee}")
    total += payee
    if currency != "EUR":
        reasons.append(f"currency {currency} adds 8")
        total += 8
    if amount >= 1000 and float(amount) % 1000 == 0:
        reasons.append("round amount adds 5")
        total += 5
    value = int(round(min(total, 100)))
    return {"score": value, "band": band(value), "reasons": reasons or ["no risk factor"]}


def needs_review(band_name: str, payee_match: str) -> bool:
    return band_name == "high" or payee_match == "no_match"
