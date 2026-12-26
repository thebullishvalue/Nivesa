# -*- coding: utf-8 -*-
"""
Nivesa intel — the rating a bond carries today, from every observation of it.

    1. Per agency, the newest rating wins: the observation with the latest rating date (the agency's
       own date, not the day we saw it). A source that gives no date (GoldenPi) counts only when no
       dated observation of that agency exists. On equal dates the agency's own publication wins, then
       SMEST, then NSDL, then GoldenPi.
    2. A platform or NSDL observation counts only while that source still shows it (it was seen on the
       source's latest look at the ISIN): a rating a platform has dropped is not carried forward.
       An agency's own publication stays until a newer one replaces it.
    3. An agency that has since published the WITHDRAWAL of its rating for the issuer no longer counts
       for that issuer's bonds (a platform may go on listing a withdrawn rating).
    4. The bond's rating is the LOWEST of the agencies' ratings so chosen.

Pure functions over rows (dicts or sqlite3.Row), shared by the collector (to spot changes) and the app.
"""

from __future__ import annotations

import re

from intel import grades

AGENCY_SOURCES = {"CRISIL", "ICRA", "IVR", "CARE", "IND", "ACUITE", "BWR"}
_PRIORITY = {"agency": 0, "SMEST": 1, "NSDL": 2, "GoldenPi": 3}


def _prio(source: str) -> int:
    return _PRIORITY["agency"] if source in AGENCY_SOURCES else _PRIORITY.get(source, 9)


def _newer(r) -> tuple:
    """What decides between two observations of one agency. An agency's own later reading replaces its earlier one;
    two grades a platform shows side by side with one date are settled by the weaker (4.7.2)."""
    own = r["source"] in AGENCY_SOURCES
    return (r.get("rating_date") or "", -_prio(r["source"]), r["first_seen"] if own else "", grades.rank(r["grade"]))


def per_agency(rows) -> "dict[str, dict[str, dict]]":
    """``{isin: {agency: chosen observation}}``."""
    rows = [dict(r) for r in rows]
    latest_look: "dict[tuple, str]" = {}
    for r in rows:
        k = (r["isin"], r["source"])
        latest_look[k] = max(latest_look.get(k, ""), r["last_seen"])
    best: "dict[str, dict[str, dict]]" = {}
    for r in rows:
        if r["source"] not in AGENCY_SOURCES and r["last_seen"] < latest_look[(r["isin"], r["source"])]:
            continue
        cur = best.setdefault(r["isin"], {}).get(r["agency"])
        if cur is None or _newer(r) > _newer(cur):
            best[r["isin"]][r["agency"]] = r
    return best


_WITHDRAWN = re.compile(r"\(withdrawn\)|:\s*ratings?\s+withdrawn\s*$", re.I)


def withdrawals(actions) -> "dict[tuple[str, str], str]":
    """``{(ledger issuer, agency): date}`` of the latest action that withdraws the agency's rating."""
    out: "dict[tuple[str, str], str]" = {}
    for a in actions or ():
        a = dict(a)
        if a.get("matched_issuer") and _WITHDRAWN.search(a.get("title") or ""):
            k = (a["matched_issuer"], a["agency"])
            out[k] = max(out.get(k, ""), a["action_date"])
    return out


def effective(rows, actions=None, issuer_of: "dict[str, str] | None" = None) -> "dict[str, dict]":
    """``{isin: {"grade", "outlook", "watch", "agency", "rating_date", "source", "since", "agencies": {...}}}``
    — the lowest agency rating, with every agency's chosen rating beside it. ``since`` is the earliest
    day the chosen grade was on record for that agency (its rating date, or the first day seen)."""
    rows = [dict(r) for r in rows]
    chosen = per_agency(rows)
    gone = withdrawals(actions)
    out = {}
    for isin, ags in chosen.items():
        iss = (issuer_of or {}).get(isin)
        withdrawn = {ag: gone[(iss, ag)] for ag in ags if (iss, ag) in gone
                     and gone[(iss, ag)] >= (ags[ag].get("rating_date") or "")}
        ags = {ag: r for ag, r in ags.items() if ag not in withdrawn}
        if not ags:
            continue
        low = max(ags.values(), key=lambda r: (grades.rank(r["grade"]), r.get("rating_date") or ""))
        same = [r for r in rows if r["isin"] == isin and r["agency"] == low["agency"] and r["grade"] == low["grade"]]
        since = min(((r.get("rating_date") or r["first_seen"]) for r in same), default=None)
        out[isin] = {"grade": low["grade"], "outlook": low.get("outlook") or None, "watch": low.get("watch") or None,
                     "agency": low["agency"], "rating_date": low.get("rating_date") or None, "source": low["source"],
                     "since": since, "agencies": ags, "withdrawn": withdrawn}
    return out
