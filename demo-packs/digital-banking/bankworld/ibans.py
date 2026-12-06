"""Fictional account numbers in IBAN form with the country code ZZ, which no country uses.

The check digits follow ISO 13616 (mod 97), so validation code behaves as with real numbers, but no
generated number can belong to a real account.
"""
from __future__ import annotations

import random
import re

COUNTRY = "ZZ"
OWN_BANK = "DEMO"
# Other fictional banks the customers pay to.
OTHER_BANKS = ("KORA", "VELN", "MIRT", "SOLB", "TAVI")
PATTERN = re.compile(r"^[A-Z]{2}[0-9]{2}[A-Z0-9]{8,30}$")


def _digits(text: str) -> int:
    return int("".join(str(int(c, 36)) for c in text))


def make(bank: str, account_number: str) -> str:
    bban = bank + account_number
    check = 98 - _digits(bban + COUNTRY + "00") % 97
    return f"{COUNTRY}{check:02d}{bban}"


def valid(iban: str) -> bool:
    iban = (iban or "").replace(" ", "").upper()
    if not PATTERN.match(iban):
        return False
    return _digits(iban[4:] + iban[:4]) % 97 == 1


def random_iban(rng: random.Random, bank: str | None = None) -> str:
    return make(bank or rng.choice(OTHER_BANKS), f"{rng.randrange(10 ** 11, 10 ** 12)}")


def pretty(iban: str) -> str:
    return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))
