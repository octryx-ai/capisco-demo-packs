"""Builds fictional plant names from a fixed syllable set so synthetic data never names a real site or firm."""
from __future__ import annotations

import random

SYLLABLES = (
    "bar", "ce", "dun", "fel", "go", "hal", "ir", "jor", "ke", "lum",
    "mar", "no", "pel", "ros", "sta", "tum", "ul", "var", "wen", "zo",
)
SITE_WORDS = ("Plant", "Works", "Fabrication Site")


def syllable_word(rng: random.Random, low: int = 2, high: int = 3) -> str:
    return "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(low, high))).capitalize()


def site_name(rng: random.Random) -> str:
    return f"{syllable_word(rng)} {rng.choice(SITE_WORDS)}"


def is_syllable_word(word: str) -> bool:
    """True if the word splits completely into known syllables."""
    text = word.lower()
    reachable = [True] + [False] * len(text)
    for end in range(1, len(text) + 1):
        reachable[end] = any(reachable[end - len(s)] and text[end - len(s):end] == s
                             for s in SYLLABLES if len(s) <= end)
    return bool(text) and reachable[-1]
