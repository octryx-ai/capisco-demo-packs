"""Fictional names built from syllables, so no generated person or company is a real one."""
from __future__ import annotations

import random

# Syllables that read softly in Thai-English romanisation without forming real names on purpose; tests check that
# every generated name word splits into them.
SYLLABLES = ("na", "ra", "wan", "pi", "ya", "ka", "lun", "thi", "son", "pha", "rin", "mo", "kit", "ti", "sa",
             "nu", "chai", "da", "la", "pon", "va", "to", "ri", "kha", "mai", "ne", "sri", "bu", "on", "ja")


def word(rng: random.Random, low: int, high: int) -> str:
    return "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(low, high))).capitalize()


def person(rng: random.Random) -> tuple:
    """A given name of two or three syllables and a family name of two to four, e.g. ('Narawan', 'Kittisak')."""
    return word(rng, 2, 3), word(rng, 2, 4)


def username(given: str, family: str) -> str:
    """Workplace user names: given name and the family name's initial, e.g. 'narawan.k'."""
    return f"{given.lower()}.{family[0].lower()}"


def splits_into_syllables(text: str) -> bool:
    """True when the word is a sequence of SYLLABLES (used by tests)."""
    text = text.lower()
    if not text:
        return True
    return any(text.startswith(s) and splits_into_syllables(text[len(s):]) for s in SYLLABLES)
