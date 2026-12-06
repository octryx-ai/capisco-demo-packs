"""Builds fictional names from a fixed syllable set, so synthetic data never names a real place, firm or person."""
from __future__ import annotations

import random

SYLLABLES = (
    "ba", "cor", "da", "el", "fen", "ga", "hol", "ik", "ja", "kel",
    "lin", "mo", "nor", "pa", "quin", "ra", "sel", "tor", "ves", "wy",
)


def syllable_word(rng: random.Random, low: int = 2, high: int = 3) -> str:
    return "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(low, high))).capitalize()


def person_name(rng: random.Random) -> str:
    """A given name of two syllables and a family name of three, e.g. 'Kelra Torvesmo'."""
    return f"{syllable_word(rng, 2, 2)} {syllable_word(rng, 3, 3)}"


def unique(make, rng: random.Random, taken: set) -> str:
    name = make(rng)
    while name in taken:
        name = make(rng)
    taken.add(name)
    return name


def is_syllable_word(word: str) -> bool:
    """True if the word splits completely into known syllables."""
    text = word.lower()
    reachable = [True] + [False] * len(text)
    for end in range(1, len(text) + 1):
        reachable[end] = any(reachable[end - len(s)] and text[end - len(s):end] == s
                             for s in SYLLABLES if len(s) <= end)
    return bool(text) and reachable[-1]
