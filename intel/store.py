# -*- coding: utf-8 -*-
"""
Nivesa intel — ``intel.db``, the store the collector writes and the app only reads.

It lives beside the ledger (``portfolio.db``) in the private data repository but is a separate file
with a separate writer, so the app's saves and the collector's commits never collide.

Observations are kept, not overwritten: a row records a value with the first and last day it was seen,
and a new row starts only when the value changes. That makes history ("rating since") a query, and
keeps the file small. ``event`` is the feed of changes the app shows as "What changed".

    run            one collector run: when, and how each source did
    source_status  per source: last success, last attempt, last error
    watch          the ISINs and issuers the last run looked at (from the ledger)
    rating_obs     ISIN × agency × source → grade, outlook, watch, the agency's rating date
    rating_action  agency × issuer × date → an action the agency published (upgrade, reaffirm, …)
    instrument     ISIN → terms as NSDL records them, and its defaulted flag
    price_obs      ISIN × source × day → clean price (% of face), yield, stock
    event          a change worth showing: when seen, what, which bond or issuer, from where
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone

SCHEMA = 1

_TABLES = (
    """CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)""",
    """CREATE TABLE IF NOT EXISTS run (
        id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT NOT NULL, finished TEXT,
        status TEXT, detail TEXT)""",
    """CREATE TABLE IF NOT EXISTS source_status (
        source TEXT PRIMARY KEY, last_ok TEXT, last_try TEXT, last_error TEXT, rows INTEGER)""",
    """CREATE TABLE IF NOT EXISTS watch (
        isin TEXT PRIMARY KEY, issuer TEXT, legal TEXT, held INTEGER NOT NULL DEFAULT 1)""",
    """CREATE TABLE IF NOT EXISTS rating_obs (
        isin TEXT NOT NULL, agency TEXT NOT NULL, source TEXT NOT NULL,
        grade TEXT NOT NULL, outlook TEXT NOT NULL DEFAULT '', watch TEXT NOT NULL DEFAULT '',
        rating_date TEXT NOT NULL DEFAULT '', text TEXT,
        first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
        PRIMARY KEY (isin, agency, source, grade, outlook, watch, rating_date))""",
    """CREATE TABLE IF NOT EXISTS rating_action (
        agency TEXT NOT NULL, issuer TEXT NOT NULL, action_date TEXT NOT NULL, title TEXT NOT NULL,
        grade TEXT, outlook TEXT, watch TEXT, link TEXT, matched_issuer TEXT, first_seen TEXT NOT NULL,
        PRIMARY KEY (agency, issuer, action_date, title))""",
    """CREATE TABLE IF NOT EXISTS instrument (
        isin TEXT PRIMARY KEY, company TEXT, coupon REAL, frequency TEXT, allotment TEXT, maturity TEXT,
        put_call TEXT, issue_size TEXT, defaulted INTEGER, file_date TEXT, last_seen TEXT)""",
    """CREATE TABLE IF NOT EXISTS price_obs (
        isin TEXT NOT NULL, source TEXT NOT NULL, price_date TEXT NOT NULL, kind TEXT NOT NULL,
        clean_price REAL NOT NULL, ytm REAL, stock REAL, first_seen TEXT NOT NULL,
        PRIMARY KEY (isin, source, price_date, kind))""",
    # 3.11.0: the market — today's offers, each bond's terms, each issuer's report
    """CREATE TABLE IF NOT EXISTS offer (
        day TEXT NOT NULL, isin TEXT NOT NULL, name TEXT, price REAL, yield REAL, frequency TEXT, secured TEXT,
        date_type TEXT, to_date TEXT, sector TEXT, ratings TEXT, gone INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (day, isin))""",
    """CREATE TABLE IF NOT EXISTS bond (
        isin TEXT PRIMARY KEY, legal TEXT, issuer_uuid TEXT, coupon REAL, frequency TEXT, secured TEXT,
        face REAL, issue_date TEXT, im INTEGER, rationale INTEGER, maturities TEXT, calls TEXT, puts TEXT,
        guarantee TEXT, issue_size TEXT, sector TEXT, mode TEXT, updated TEXT,
        day_count TEXT, listing TEXT, next_ip TEXT, guarantor TEXT, security_name TEXT)""",
    """CREATE TABLE IF NOT EXISTS issuer_report (
        uuid TEXT PRIMARY KEY, legal TEXT, payment_score TEXT, payment_text TEXT, pros TEXT, cons TEXT,
        about TEXT, holders TEXT, fetched TEXT)""",
    """CREATE TABLE IF NOT EXISTS issuer_fin (
        uuid TEXT NOT NULL, period TEXT NOT NULL, serial INTEGER, revenue REAL, pat REAL,
        PRIMARY KEY (uuid, period))""",
    """CREATE TABLE IF NOT EXISTS event (
        id INTEGER PRIMARY KEY AUTOINCREMENT, seen TEXT NOT NULL, kind TEXT NOT NULL,
        isin TEXT, issuer TEXT, detail TEXT NOT NULL, source TEXT, ref TEXT,
        UNIQUE (kind, isin, issuer, detail))""",
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today() -> str:
    return date.today().isoformat()


#: The current run's start (UTC, to the second), set by start_run: every observation a run makes carries
#: it as ``last_seen``, so "still shown on the source's latest look" means the latest RUN, even when two
#: runs fall on one day (the morning run and the late-filing run).
_RUN_SEEN: "str | None" = None


def seen_stamp() -> str:
    return _RUN_SEEN or now()


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    for t in _TABLES:
        conn.execute(t)
    # 3.13.0: columns added to a table an older run created
    have = {r[1] for r in conn.execute("PRAGMA table_info(bond)")}
    for col in ("day_count", "listing", "next_ip", "guarantor", "security_name"):
        if col not in have:
            conn.execute(f"ALTER TABLE bond ADD COLUMN {col} TEXT")
    if "gone" not in {r[1] for r in conn.execute("PRAGMA table_info(offer)")}:       # 4.11.0
        conn.execute("ALTER TABLE offer ADD COLUMN gone INTEGER NOT NULL DEFAULT 0")
    conn.execute("INSERT OR REPLACE INTO meta (k, v) VALUES ('schema', ?)", (str(SCHEMA),))
    conn.commit()
    return conn


def put_rating(conn, *, isin, agency, source, grade, outlook=None, watch=None, rating_date=None, text=None,
               seen: "str | None" = None) -> bool:
    """Record a rating seen on this run. Returns True when it is a new value for this ISIN, agency and source."""
    seen = seen or seen_stamp()
    key = (isin, agency, source, grade, outlook or "", watch or "", rating_date or "")
    cur = conn.execute("UPDATE rating_obs SET last_seen = ?, text = COALESCE(?, text) WHERE isin=? AND agency=? AND "
                       "source=? AND grade=? AND outlook=? AND watch=? AND rating_date=?", (seen, text, *key))
    if cur.rowcount:
        return False
    conn.execute("INSERT INTO rating_obs (isin, agency, source, grade, outlook, watch, rating_date, text, "
                 "first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?)", (*key, text, seen, seen))
    return True


def put_action(conn, *, agency, issuer, action_date, title, grade=None, outlook=None, watch=None, link=None,
               matched_issuer=None) -> bool:
    if link:        # 4.7.2: one document, one action: a title read differently now replaces the old reading
        old = conn.execute("SELECT title FROM rating_action WHERE agency=? AND link=? AND title<>?",
                           (agency, link, title)).fetchall()
        if old:
            conn.execute("DELETE FROM rating_action WHERE agency=? AND link=? AND title<>?", (agency, link, title))
            conn.execute("DELETE FROM event WHERE kind='action' AND ref=?", (link,))
    cur = conn.execute("INSERT OR IGNORE INTO rating_action (agency, issuer, action_date, title, grade, outlook, "
                       "watch, link, matched_issuer, first_seen) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (agency, issuer, action_date, title, grade, outlook, watch, link, matched_issuer, today()))
    return bool(cur.rowcount)


def put_price(conn, *, isin, source, price_date, kind, clean_price, ytm=None, stock=None) -> bool:
    cur = conn.execute("INSERT OR IGNORE INTO price_obs (isin, source, price_date, kind, clean_price, ytm, stock, "
                       "first_seen) VALUES (?,?,?,?,?,?,?,?)",
                       (isin, source, price_date, kind, clean_price, ytm, stock, today()))
    if not cur.rowcount and kind == "quote":     # the same day's quote may move: keep the last one seen
        conn.execute("UPDATE price_obs SET clean_price=?, ytm=?, stock=? WHERE isin=? AND source=? AND "
                     "price_date=? AND kind=?", (clean_price, ytm, stock, isin, source, price_date, kind))
    return bool(cur.rowcount)


def put_event(conn, *, kind, detail, isin=None, issuer=None, source=None, ref=None) -> bool:
    cur = conn.execute("INSERT OR IGNORE INTO event (seen, kind, isin, issuer, detail, source, ref) "
                       "VALUES (?,?,?,?,?,?,?)", (today(), kind, isin, issuer, detail, source, ref))
    return bool(cur.rowcount)


def source_result(conn, source: str, ok: bool, rows: int = 0, error: "str | None" = None) -> None:
    t = now()
    conn.execute("INSERT INTO source_status (source, last_try) VALUES (?, ?) ON CONFLICT(source) DO UPDATE SET "
                 "last_try = excluded.last_try", (source, t))
    if ok:
        conn.execute("UPDATE source_status SET last_ok=?, last_error=NULL, rows=? WHERE source=?", (t, rows, source))
    else:
        conn.execute("UPDATE source_status SET last_error=? WHERE source=?", ((error or "failed")[:500], source))


def begin_look() -> None:
    """One stamp for all that is seen from here on: ratings of one bond seen a second apart would read as two looks."""
    global _RUN_SEEN
    _RUN_SEEN = now()


def start_run(conn) -> int:
    begin_look()
    cur = conn.execute("INSERT INTO run (started) VALUES (?)", (_RUN_SEEN,))
    conn.commit()
    return int(cur.lastrowid)


def end_run(conn, run_id: int, status: str, detail: dict) -> None:
    conn.execute("UPDATE run SET finished=?, status=?, detail=? WHERE id=?",
                 (now(), status, json.dumps(detail, default=str), run_id))
    conn.commit()


def read(path: str, sql: str, params=()) -> "list[sqlite3.Row]":
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        return c.execute(sql, params).fetchall()
