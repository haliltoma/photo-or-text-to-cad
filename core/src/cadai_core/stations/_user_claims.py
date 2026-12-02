"""``source: "user"`` is a claim: did the user really write that number?

The brief marks where each value came from, and a value marked ``user`` is confirmed by
definition: the user is never asked about it. Nothing stops a hurried AI from marking every
number ``user``. This module reads the user's own words (the text inputs and their replies in
the line) and finds the critical ``user`` values whose number does not occur there. The
station treats such a value like an estimate and asks the user about it, once per value.

Tolerant on purpose about how a number is written: "4,5", "4.5", "4.50", "Ø4,5", "4.5mm",
"0,45 cm" (4.5 mm), "-30" (a position, signed or not) and small number words ("dört", "four").
It is not tolerant about arithmetic: "27.8" does not make "55.6" the user's word; a value the
AI computed is ``derived``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)(?:\s*(cm|mm|m)\b)?", re.IGNORECASE)
#: Small number words ("bir"/"one" are left out: they are everywhere and mean "a").
WORDS: dict[str, int] = {
    "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9,
    "on": 10, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "twelve": 12, "on iki": 12, "yirmi": 20,
}  # fmt: skip
_WORD = re.compile(r"\b(" + "|".join(sorted(WORDS, key=len, reverse=True)) + r")\b")
_MAX_CHARS = 400_000
_EPS = 1e-6


def _lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def numbers_in(texts: Iterable[str]) -> set[float]:
    """Every number the texts contain, as written and (with a cm unit) in millimetres."""
    found: set[float] = set()
    for text in texts:
        text = text[:_MAX_CHARS]
        for m in NUMBER.finditer(text):
            raw = m.group(1).replace(",", ".")
            try:
                value = float(raw)
            except ValueError:
                continue
            found.add(value)
            unit = (m.group(2) or "").lower()
            if unit == "cm":
                found.add(value * 10)
            elif unit == "m":
                found.add(value * 1000)
        for m in _WORD.finditer(_lower(text)):
            found.add(float(WORDS[m.group(1)]))
    return found


def said(value: float, numbers: set[float]) -> bool:
    """Is ``value`` (its sign does not matter: "-30" is written "30" as often) in ``numbers``?"""
    target = abs(value)
    return any(abs(n - target) <= _EPS * max(1.0, target) for n in numbers)
