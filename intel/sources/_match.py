# -*- coding: utf-8 -*-
"""Shared helpers for agency feeds: which watched issuer a published name is, and the rating an
agency document gives a particular ISIN (most rationales end with an annexure listing ISINs)."""

from __future__ import annotations

import re

from intel import grades, names


def issuer_for(name: str, issuers: "list[dict]") -> "dict | None":
    for e in issuers:
        if names.same(name, e.get("legal")) or names.same(name, e["issuer"]):
            return e
    return None


def isin_ratings(text: str, isins: "list[str]", agency_word: str) -> "dict[str, tuple]":
    """``{isin: (grade, outlook, watch)}`` for each ISIN that the document lists with a rating after it
    (within the same annexure row). ``agency_word`` is the prefix the agency writes (Crisil, IVR)."""
    out = {}
    flat = re.sub(r"\s+", " ", text)
    for isin in isins:
        for m in re.finditer(re.escape(isin), flat):
            seg = flat[m.end(): m.end() + 400]
            nxt = re.search(r"INE[0-9A-Z]{9}", seg)
            seg = seg[: nxt.start()] if nxt else seg
            r = re.search(rf"{agency_word}\s*[A-D]{{1,3}}[+-]?[^|;]{{0,40}}", seg, re.I)
            if r:
                g = grades.parse(r.group(0))
                if g[0]:
                    out[isin] = g
                    break
    return out
