# -*- coding: utf-8 -*-
"""
Nivesa intel — a rating that moved, posted to the change feed: by the collector after a run, and by a refresh of the
offers (4.13.0), so a downgrade is told of whichever of them saw it.
"""

from __future__ import annotations

from intel import derive, grades, store


def effective(conn) -> dict:
    return derive.effective(conn.execute("SELECT * FROM rating_obs").fetchall(),
                            conn.execute("SELECT * FROM rating_action").fetchall(),
                            dict(conn.execute("SELECT isin, issuer FROM watch").fetchall()))


def rating_events(conn, before: dict, after: dict) -> int:
    """One entry for each agency whose rating of a bond differs between the two readings."""
    names = dict(conn.execute("SELECT isin, issuer FROM watch").fetchall())
    n = 0
    for isin, a in after.items():
        b = before.get(isin)
        if b is None:
            continue
        for ag, ra in a["agencies"].items():
            rb = b["agencies"].get(ag)
            old = (rb["grade"], rb.get("outlook") or "", rb.get("watch") or "") if rb else None
            new = (ra["grade"], ra.get("outlook") or "", ra.get("watch") or "")
            if old == new:
                continue
            fmt = lambda t: " ".join(x for x in (t[0], t[1], f"watch {t[2]}" if t[2] else "") if x)  # noqa: E731
            when = f", rated {ra['rating_date']}" if ra.get("rating_date") else ""
            what = f"{fmt(old)} → {fmt(new)}" if old else f"new: {fmt(new)}"
            if old and grades.rank(new[0]) > grades.rank(old[0]):
                what += " — downgrade"
            elif old and grades.rank(new[0]) < grades.rank(old[0]):
                what += " — upgrade"
            elif new[2] == "Negative" and old and old[2] != "Negative":
                what += " — on watch negative"
            n += store.put_event(conn, kind="rating", isin=isin, issuer=names.get(isin), source=ra["source"],
                                 detail=f"{ag} {what}{when} (seen on {ra['source']})")
    return n
