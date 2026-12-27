# -*- coding: utf-8 -*-
"""
Nivesa intel — the collector. Reads the ledger for what to watch, asks every working public source,
records what it finds in ``intel.db``, and notes what changed.

    python -m intel.run --ledger path/to/portfolio.db --out path/to/intel.db [--only SMEST,NSDL] [--lookback 10]

The ledger is opened read-only and never changed. Each source runs on its own: one that fails is
logged in the run and in ``source_status`` and the rest carry on. Exit status 1 only when every
source failed (so the scheduled job turns red when nothing could be read).

Sources, and why each is here (all public, no sign-in):
    SMEST      every agency's rating with its date, live quote and price history — for every holding
    NSDL       terms, defaulted flag and recorded ratings — the authoritative instrument list
    GoldenPi   a second price and stock, and its rating line
    CRISIL     CRISIL's own daily rating actions and rationales
    ICRA       ICRA's company pages: current NCD rating and latest rationale
    IVR        Infomerics' press releases
Agencies that could not be read automatically when this was built (Acuité and India Ratings refuse
automated requests; CARE publishes no machine-readable list) are covered through SMEST and NSDL,
which carry their ratings with dates.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
import traceback
from contextlib import closing
from datetime import date

from intel import grades, derive, store
from intel.net import Blocked, Fetcher, TooSlow
from intel.sources._match import issuer_for
from intel.sources import Ctx, crisil, goldenpi, icra, infomerics, market, nsdl, smest

#: Run order matters: SMEST and NSDL first, so ICRA knows which ISINs ICRA rates.
SOURCES = (("SMEST", smest), ("SMEST market", market), ("NSDL", nsdl), ("CRISIL", crisil), ("ICRA", icra),
           ("IVR", infomerics), ("GoldenPi", goldenpi))      # the least needed last: a slow run cuts it, not the ratings
SOURCE_SECONDS = 8 * 60       # the most one source may take
RUN_SECONDS = 24 * 60         # and the run: the job that runs it is stopped at 30 minutes


def watch_list(ledger: str) -> "list[dict]":
    """Every security in the ledger that has not matured, with whether any account still holds it: units left
    (a sale is stored as negative units; 3.15.7: it had been added back) and face not repaid in full."""
    with closing(sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)) as c:
        rows = c.execute(
            "SELECT s.isin, s.issuer, "
            "COALESCE(SUM(CASE t.transaction_type WHEN 'Buy' THEN t.units WHEN 'Sell' THEN t.units ELSE 0 END), 0) * (s.face_value > 0.005) "
            "FROM securities s LEFT JOIN transactions t ON t.bond_id = s.bond_id "
            "WHERE s.maturity_date >= ? AND s.isin LIKE 'IN%' GROUP BY s.isin, s.issuer",
            (date.today().isoformat(),)).fetchall()
    return [{"isin": i, "issuer": n, "legal": None, "held": 1 if (u or 0) > 0 else 0} for i, n, u in rows]


def _effective(conn) -> dict:
    return derive.effective(conn.execute("SELECT * FROM rating_obs").fetchall(),
                            conn.execute("SELECT * FROM rating_action").fetchall(),
                            dict(conn.execute("SELECT isin, issuer FROM watch").fetchall()))


def _rating_events(conn, before: dict, after: dict, watch: "list[dict]") -> int:
    names = {w["isin"]: w["issuer"] for w in watch}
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


def _rematch_actions(conn, issuers: "list[dict]") -> None:
    """Point every stored action at the issuer's name in the ledger today (4.7.2): an issuer renamed there had lost its
    actions, and a rating an agency had withdrawn counted again."""
    issuers = [e for e in issuers if not e.get("offered")]
    known = {e["issuer"] for e in issuers}
    for agency, issuer, matched in conn.execute("SELECT DISTINCT agency, issuer, matched_issuer FROM rating_action").fetchall():
        e = None if matched in known else issuer_for(issuer, issuers)
        if e:
            conn.execute("UPDATE rating_action SET matched_issuer=? WHERE agency=? AND issuer=?", (e["issuer"], agency, issuer))


def _lookback(conn, source: str, floor: int) -> int:
    """How many days back to read a daily feed: ``floor``, or back to the source's last good read when that is longer
    (4.7.2: filings made while a source was down for longer than the lookback were never read)."""
    r = conn.execute("SELECT last_ok FROM source_status WHERE source=?", (source,)).fetchone()
    try:
        return max(floor, min(90, (date.today() - date.fromisoformat(r[0][:10])).days + 3))
    except (TypeError, ValueError):
        return floor


def run(ledger: str, out: str, only: "set[str] | None" = None, lookback: int = 10) -> int:
    conn = store.connect(out)
    watch = watch_list(ledger)
    known = {r[0]: r[1] for r in conn.execute("SELECT isin, legal FROM watch")}
    for w in watch:
        w["legal"] = known.get(w["isin"])
    conn.execute("DELETE FROM watch")
    conn.executemany("INSERT INTO watch (isin, issuer, legal, held) VALUES (?,?,?,?)",
                     [(w["isin"], w["issuer"], w["legal"], w["held"]) for w in watch])
    run_id = store.start_run(conn)
    before = _effective(conn)
    fetch = Fetcher()
    ctx = Ctx(conn=conn, fetch=fetch, watch=watch, lookback_days=lookback)
    _rematch_actions(conn, ctx.issuers())
    detail: dict = {"watched": len(watch), "sources": {}}
    ok_any = False
    began = time.time()
    for name, mod in SOURCES:
        if only and name not in only:
            continue
        ctx.lookback_days = _lookback(conn, name, lookback)
        try:
            # 4.9.1: one slow site had taken 16 of 20 minutes; at 30 the job is killed and every source's news with it
            fetch.until, fetch.late = min(time.time() + SOURCE_SECONDS, began + RUN_SECONDS), False
            rows = mod.collect(ctx)
            if fetch.late:
                raise TooSlow(f"too slow: read in part ({rows} new rows kept)")
            store.source_result(conn, name, True, rows)
            detail["sources"][name] = {"ok": True, "new_rows": rows}
            ok_any = True
        except Blocked as e:
            store.source_result(conn, name, False, error=f"blocked: {e}")
            detail["sources"][name] = {"ok": False, "error": f"blocked: {e}"}
        except Exception as e:  # noqa: BLE001 — a broken source must not stop the others
            store.source_result(conn, name, False, error=f"{type(e).__name__}: {e}")
            detail["sources"][name] = {"ok": False, "error": f"{type(e).__name__}: {e}",
                                       "trace": traceback.format_exc()[-1500:]}
        conn.commit()
    detail["rating_changes"] = _rating_events(conn, before, _effective(conn), watch)
    detail["requests"] = fetch.count
    detail["notes"] = ctx.log[-200:]
    store.end_run(conn, run_id, "ok" if ok_any else "failed", detail)
    conn.execute("VACUUM")
    conn.close()
    for name, d in detail["sources"].items():
        print(f"{name:9s} {'ok' if d['ok'] else 'FAILED'}  {d.get('new_rows', d.get('error'))}")
    print(f"rating changes: {detail['rating_changes']} · requests: {fetch.count}")
    return 0 if ok_any else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--ledger", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--only", default="")
    p.add_argument("--lookback", type=int, default=10)
    a = p.parse_args(argv)
    # the day a price or an offer is filed under is India's, as in the app (4.7.2: the job's machine runs on UTC, so a
    # late run had filed under the day before)
    os.environ["TZ"] = os.environ.get("NIVESA_TZ") or "IST-5:30"
    if hasattr(time, "tzset"):
        time.tzset()
    only = {s.strip() for s in a.only.split(",") if s.strip()} or None
    return run(a.ledger, a.out, only, a.lookback)


if __name__ == "__main__":
    sys.exit(main())
