# -*- coding: utf-8 -*-
"""Shared helpers for agency feeds: which watched issuer a published name is, and the rating an
agency document gives a particular ISIN (most rationales end with an annexure listing ISINs)."""

from __future__ import annotations

import re
from datetime import date, timedelta

from intel import grades, names


def issuer_for(name: str, issuers: "list[dict]") -> "dict | None":
    for e in issuers:
        if names.same(name, e.get("legal")) or names.same(name, e["issuer"]):
            return e
    return None


def reached(oldest, since, source: str) -> None:
    """Fail loudly when a feed stopped before the day it had to be read back to (4.7.3). CRISIL's had answered with
    its newest hundred actions, less than one day's, and the source had gone on reading "OK"."""
    if oldest is None:
        raise RuntimeError(f"{source}'s list came back empty")
    # a list that simply holds no more than its last month or so has been read whole (Infomerics keeps about 85 days)
    if str(oldest) >= str(since) and str(oldest) > str(date.today() - timedelta(days=30)):
        raise RuntimeError(f"{source}'s list was read back to {oldest} only, not to {since}")


def isin_ratings(text: str, isins: "list[str]", agency_word: str) -> "dict[str, tuple]":
    """``{isin: (grade, outlook, watch)}`` for each ISIN that the document lists with a rating after it
    (within the same annexure row). ``agency_word`` is the prefix the agency writes (Crisil, IVR)."""
    return {i: r[:3] for i, r in isin_rows(text, isins, agency_word).items()}


def isin_rows(text: str, isins: "list[str]", agency_word: str) -> "dict[str, tuple]":
    """``isin_ratings`` with the rating as written after it: a credit enhancement "(CE)" is read from there (4.7.3).
    A row that says the rating was withdrawn gives none; the rating after it is another row's."""
    out = {}
    flat = re.sub(r"\s+", " ", text)
    for isin in isins:
        for m in re.finditer(re.escape(isin), flat):
            seg = flat[m.end(): m.end() + 400]
            nxt = re.search(r"INE[0-9A-Z]{9}", seg)
            seg = seg[: nxt.start()] if nxt else seg
            r = re.search(rf"{agency_word}\s*[A-D]{{1,3}}[+-]?[^|;]{{0,40}}", seg, re.I)
            if r and "withdrawn" not in seg[: r.start()].lower():
                g = grades.parse(r.group(0))
                if g[0]:
                    out[isin] = (*g, r.group(0).strip())
                    break
    return out
