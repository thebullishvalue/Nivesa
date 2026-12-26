# -*- coding: utf-8 -*-
"""
Nivesa intel — reading a credit rating as each source writes it.

Sources write the same rating many ways: ``BBB+ Stable`` (SMEST), ``[ICRA]A (Stable)`` (ICRA),
``Crisil BBB+/Stable`` (CRISIL), ``IVR BBB-/Stable`` (Infomerics), ``A- INDIA RATING AND RESEARCH PVT.
LTD DT 04-03-2025`` (NSDL). ``parse`` turns any of them into (grade, outlook, watch). ``rank`` orders
grades so the lowest of several can be taken: a higher rank is a weaker grade.
"""

from __future__ import annotations

import re

#: The long-term scale, strongest first. Every SEBI-registered agency uses these grades.
SCALE = ("AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-",
         "B+", "B", "B-", "C", "D")

#: The agencies by the short names used throughout (and the names each source uses for them).
AGENCIES = {
    "CRISIL": ("CRISIL",),
    "ICRA": ("ICRA",),
    "CARE": ("CARE",),
    "IND": ("IND", "INDIA RATING", "FITCH"),
    "ACUITE": ("ACUITE", "ACUITÉ", "SMERA"),
    "IVR": ("IVR", "INFOMERICS"),
    "BWR": ("BWR", "BRICKWORK"),
    "ACER": ("ACER",),
    "CREDSTONE": ("CREDSTONE",),
}

_PREFIX = re.compile(r"^\s*(\[?\s*(ICRA|CRISIL|CARE|IND|IVR|ACUITE|ACUITÉ|BWR|ACER|PP-MLD)\s*\]?\s*)+", re.I)
_GRADE = re.compile(r"(?<![A-Z])(AAA|AA[+-]?|A(?!\s?[1-4]\+?(?![\w./-]))[+-]?|BBB[+-]?|BB[+-]?|B[+-]?|C|D)(?![A-Z+-])")


def agency(name: "str | None") -> "str | None":
    """The short name of the agency a source names (``Acuite Ratings And Research Limited`` → ACUITE)."""
    if not name:
        return None
    up = str(name).upper()
    for short, keys in AGENCIES.items():
        if any(k in up for k in keys):
            return short
    return None


def parse(text: "str | None") -> "tuple[str | None, str | None, str | None]":
    """``(grade, outlook, watch)`` from a rating as written: ``"[ICRA]A- (Stable)"`` → ``("A-", "Stable",
    None)``; ``"BBB Rating Watch with Negative Implications"`` → ``("BBB", None, "Negative")``.
    A short-term rating ("A1+", "A4") is not a long-term grade and is passed over (4.7.2: it had read as A).
    Credit-enhanced suffixes (CE, SO) are kept off the grade. No grade found → ``(None, None, None)``."""
    if not text:
        return None, None, None
    t = str(text).replace("\u2013", "-").replace("\u2212", "-")
    t = _PREFIX.sub("", t.strip())
    t = re.sub(r"\((CE|SO)\)", " ", t, flags=re.I)
    # "A -" and "BBB +" (a space before the sign, as SMEST sometimes writes) are A- and BBB+.
    t = re.sub(r"(?<![A-Za-z])(AAA|AA|A|BBB|BB|B)\s+([+-])(?=\s|/|$)", r"\1\2", t)
    m = _GRADE.search(t.upper())
    if not m:
        return None, None, None
    grade = m.group(1)
    rest = t[m.end():]
    watch = None
    w = re.search(r"watch\s*(?:with)?\s*(negative|positive|developing)", rest, re.I)
    if w:
        watch = w.group(1).capitalize()
    elif re.search(r"\bwatch\b", rest, re.I):
        watch = "Yes"
    outlook = None
    o = re.search(r"(stable|positive|negative|developing)", rest, re.I)
    if o and not watch:
        outlook = o.group(1).capitalize()
    return grade, outlook, watch


def rank(grade: "str | None") -> int:
    """Position on the scale (0 = AAA). Unknown grades rank last, below D, so they never pass for strong."""
    try:
        return SCALE.index(str(grade).strip().upper())
    except ValueError:
        return len(SCALE)
