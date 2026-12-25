# -*- coding: utf-8 -*-
"""
Nivesa — checks on what a user types before it reaches the ledger (3.8.0).

``isin_problem`` — an ISIN is 12 characters: a 2-letter country code, 9 letters or digits, and a check
digit computed from the other 11 (ISO 6166: letters become 10-35, then the Luhn sum). A mistyped
character almost always breaks the check digit, so a typo is caught before it becomes a second bond.
"""

from __future__ import annotations

import re

_SHAPE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


def normalise_isin(text: str) -> str:
    """Upper-case, spaces removed — ``ine000q07189`` and ``INE000Q07189`` are one bond."""
    return re.sub(r"\s+", "", str(text or "")).upper()


def isin_check_digit(body: str) -> int:
    digits = "".join(str(int(ch, 36)) for ch in body)
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 == 0 else 1)
        total += n // 10 + n % 10
    return (10 - total % 10) % 10


def isin_problem(isin: str) -> "str | None":
    """Why ``isin`` (already normalised) is not a valid ISIN, or None."""
    if not _SHAPE.match(isin):
        return "an ISIN is 12 characters — two letters, nine letters or digits, and a final digit"
    if isin_check_digit(isin[:-1]) != int(isin[-1]):
        return f"the check digit does not match (expected {isin_check_digit(isin[:-1])}) — a character is mistyped"
    return None
