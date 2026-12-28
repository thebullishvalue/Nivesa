# -*- coding: utf-8 -*-
"""
Nivesa intel — SMEST's offers read again between two runs of the collector (4.13.0), for the Refresh offers button.

Only the market is read: the offer list, the page of every bond on it that pays monthly (its quote, stock and
ratings, a bond already held included), and the report of an issuer not read before. It goes into the app's own copy
of ``intel.db`` and nowhere else: the collector alone writes the stored file, and the ledger is not opened.

The new reading is made on the side and put in place whole, so a read that fails leaves the last good list as it was.
"""

from __future__ import annotations

import os
import shutil
import time
from contextlib import closing

from intel import changes, store
from intel.net import Fetcher
from intel.sources import Ctx, market

#: The most a refresh may take, in seconds.
SECONDS = 270


def read(path: str, fetch=None) -> dict:
    """Read the offers into a copy of ``path``. ``{"file", "offers", "pages", "missed"}``: the copy, how many offers and
    bond pages were read, and how many pages could not be. Raises, leaving no copy, when the list or every page fails."""
    side = path + ".refresh"
    shutil.copyfile(path, side)
    try:
        with closing(store.connect(side)) as conn:
            store.begin_look()
            fetch = fetch or Fetcher()
            fetch.until = time.time() + SECONDS
            ctx = Ctx(conn=conn, fetch=fetch, watch=[dict(r) for r in conn.execute("SELECT * FROM watch")])
            got = market.read_offers(ctx, held_too=True)
            n = got["rows"] + market.read_reports(ctx, only_missing=True)
            store.source_result(conn, market.NAME, True, n)
            conn.commit()
        return {"file": side, "offers": got["offers"], "pages": got["pages"], "missed": got["missed"]}
    except BaseException:
        os.remove(side)
        raise


def _last_ok(conn, db: str) -> str:
    r = conn.execute(f"SELECT last_ok FROM {db}.source_status WHERE source = ?", (market.NAME,)).fetchone()
    return (r and r[0]) or ""


def carry(newer: str, into: str) -> bool:
    """Bring the market as ``newer`` read it into the file ``into``, when that is the later reading; all else in
    ``into`` stays. A rating it moves goes to the change feed, as when the collector sees one. False when there was
    nothing later to bring."""
    store.connect(newer).close()               # both on today's columns
    with closing(store.connect(into)) as c:
        c.execute("ATTACH ? AS src", (newer,))
        if _last_ok(c, "src") <= _last_ok(c, "main"):
            return False
        before = changes.effective(c)
        day = c.execute("SELECT MAX(day) FROM src.offer").fetchone()[0]
        cols = "day, isin, name, price, yield, frequency, secured, date_type, to_date, sector, ratings, gone"
        c.execute("UPDATE offer SET gone = 1 WHERE day = ?", (day,))
        c.execute(f"INSERT OR REPLACE INTO offer ({cols}) SELECT {cols} FROM src.offer WHERE day = ?", (day,))
        # the bonds whose page ``newer`` read last: one it could not read keeps what ``into`` has
        c.execute("CREATE TEMP TABLE fresh AS SELECT s.isin FROM (SELECT isin, MAX(last_seen) t FROM src.rating_obs WHERE "
                  "source = 'SMEST' GROUP BY isin) s LEFT JOIN (SELECT isin, MAX(last_seen) t FROM main.rating_obs WHERE "
                  "source = 'SMEST' GROUP BY isin) m USING (isin) WHERE m.t IS NULL OR s.t > m.t")
        for table, more in (("bond", ""), ("rating_obs", "AND source = 'SMEST'"), ("price_obs", "AND source = 'SMEST'")):
            names = ", ".join(r[1] for r in c.execute(f"PRAGMA main.table_info({table})"))
            c.execute(f"INSERT OR REPLACE INTO main.{table} ({names}) SELECT {names} FROM src.{table} "
                      f"WHERE isin IN (SELECT isin FROM fresh) {more}")
        c.execute("INSERT OR REPLACE INTO issuer_fin SELECT * FROM src.issuer_fin WHERE uuid NOT IN (SELECT uuid FROM main.issuer_report)")
        c.execute("INSERT OR IGNORE INTO issuer_report SELECT * FROM src.issuer_report")
        c.execute("INSERT OR REPLACE INTO source_status SELECT * FROM src.source_status WHERE source = ?", (market.NAME,))
        changes.rating_events(c, before, changes.effective(c))
        c.commit()
        return True
