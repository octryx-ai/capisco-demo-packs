"""Fictional names built from syllables, so no generated person or company is a real one."""
from __future__ import annotations

import random

# Syllables chosen to read as names in no particular language; tests check every name splits into them.
SYLLABLES = ("ka", "lo", "mi", "ra", "ten", "vo", "sel", "dar", "ni", "bru", "fen", "ta", "ru", "mel", "is",
             "or", "van", "de", "li", "sto", "har", "be", "nu", "qui", "zan", "pe", "lor", "ma", "tis", "gal")
# Words for business names; they describe a trade, never a real company.
TRADES = ("Workshop", "Bakery", "Studio", "Logistics", "Carpentry", "Gardens", "Print", "Optics", "Dental",
          "Textiles", "Kitchens", "Bikes")
FORMS = ("Ltd", "Co", "Partners", "Group")


def word(rng: random.Random, low: int, high: int) -> str:
    return "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(low, high))).capitalize()


def person(rng: random.Random) -> str:
    """A given name of two syllables and a family name of two or three, e.g. 'Kalo Tenvosel'."""
    return f"{word(rng, 2, 2)} {word(rng, 2, 3)}"


def business(rng: random.Random) -> str:
    """A family-name business, e.g. 'Dartis Bakery Ltd'."""
    return f"{word(rng, 2, 3)} {rng.choice(TRADES)} {rng.choice(FORMS)}"


def splits_into_syllables(text: str) -> bool:
    """True when the word is a sequence of SYLLABLES (used by tests)."""
    text = text.lower()
    if not text:
        return True
    return any(text.startswith(s) and splits_into_syllables(text[len(s):]) for s in SYLLABLES)
