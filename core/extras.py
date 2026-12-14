# -*- coding: utf-8 -*-
"""
Nivesa — what the book keeps beside the ledger (3.8.0). Every table here is the user's own record,
entered through a form and audited like the ledger; none of it changes a transaction.

    trade_details   (transaction_id → accrued paid, settlement amount and date, deal ref, deal yield)
                    what a contract note says about a purchase beyond units × price. Accrued interest
                    paid, when recorded, replaces the computed accrual in the position's yield to cost.
    issuer_groups   (issuer → group)          issuers under one parent, for concentration limits.
    coupon_receipts (bond, account, due date → amount, date received)
                    coupons the user has confirmed arrived. Interest stays projected from the terms; a
                    confirmation says the money came, and a coupon past its date without one is late.
    market_prices   (bond → clean price per bond, as of)   a mark the user enters, for market value.
    face_steps      (bond, date → ₹ per bond)  a scheduled instalment no account held (3.9.0): nobody can
                    record it as a repayment, so the bond's face is stepped down by it here.
    rating_status   (bond → status)           what the agency states beside the grade: outlook, a watch,
                    issuer not cooperating, withdrawn (core.config.RATING_STATUSES); edited with the rating.
    (3.8.2: the 3.8.0 ``rating_watch`` flags are gone. The watch list is worked out from the book: see
    core.views.watch_reasons.)
    book_settings   (key → value)             e.g. the date coupon tracking starts from.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date

import pandas as pd

from core.config import logger
from core.db import _connect, db_query

_TABLES = (
    """CREATE TABLE IF NOT EXISTS trade_details (
        transaction_id    TEXT PRIMARY KEY REFERENCES transactions (transaction_id),
        accrued_paid      REAL,
        settlement_amount REAL CHECK (settlement_amount IS NULL OR settlement_amount >= 0),
        settlement_date   TEXT,
        deal_ref          TEXT,
        deal_yield        REAL
    )""",
    """CREATE TABLE IF NOT EXISTS issuer_groups (
        issuer     TEXT PRIMARY KEY,
        group_name TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS coupon_receipts (
        receipt_id    INTEGER PRIMARY KEY AUTOINCREMENT,
        bond_id       TEXT NOT NULL REFERENCES securities (bond_id),
        account       TEXT NOT NULL,
        due_date      TEXT NOT NULL,
        amount        REAL NOT NULL CHECK (amount >= 0),
        received_date TEXT NOT NULL,
        notes         TEXT,
        UNIQUE (bond_id, account, due_date)
    )""",
    """CREATE TABLE IF NOT EXISTS market_prices (
        bond_id TEXT PRIMARY KEY REFERENCES securities (bond_id),
        price   REAL NOT NULL CHECK (price > 0),
        as_of   TEXT NOT NULL,
        source  TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS rating_status (
        bond_id TEXT PRIMARY KEY REFERENCES securities (bond_id),
        status  TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS face_steps (
        bond_id  TEXT NOT NULL REFERENCES securities (bond_id),
        due_date TEXT NOT NULL,
        per_unit REAL NOT NULL CHECK (per_unit > 0),
        PRIMARY KEY (bond_id, due_date)
    )""",
    """CREATE TABLE IF NOT EXISTS book_settings (
        key   TEXT PRIMARY KEY,
        value TEXT
    )""",
)

#: Each table's row key, for the audit trail (core.audit.TRACKED).
KEYS = {"trade_details": "transaction_id", "issuer_groups": "issuer", "coupon_receipts": "receipt_id",
        "market_prices": "bond_id", "rating_status": "bond_id",
        "face_steps": "bond_id", "book_settings": "key"}


def extras_init() -> bool:
    try:
        with closing(_connect()) as conn, conn:
            for sql in _TABLES:
                conn.execute(sql)
            _allow_negative_accrued(conn)
            _rating_status_with_the_rating(conn)
        return True
    except sqlite3.Error as e:
        logger.error(f"Book extras init failed: {e}")
        return False


def _allow_negative_accrued(conn) -> None:
    """3.8.1: a purchase settled ex-interest has a NEGATIVE accrued on its contract note (the buyer is paid
    back the interest from settlement to the coupon it will not receive). 3.8.0 created ``trade_details``
    with ``accrued_paid >= 0``; rebuild the table without that check, keeping every row. The rebuild drops
    the table's audit triggers with it: ``audit_init`` runs after this and recreates them."""
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='trade_details'").fetchone()
    if not sql or "accrued_paid >= 0" not in sql[0]:
        return
    conn.execute(_TABLES[0].replace("trade_details (", "trade_details_rebuilt (", 1))
    conn.execute("INSERT INTO trade_details_rebuilt SELECT transaction_id, accrued_paid, settlement_amount, "
                 "settlement_date, deal_ref, deal_yield FROM trade_details")
    conn.execute("DROP TABLE trade_details")
    conn.execute("ALTER TABLE trade_details_rebuilt RENAME TO trade_details")
    logger.info("trade_details rebuilt: accrued interest may be negative (ex-interest purchases)")


def _rating_status_with_the_rating(conn) -> None:
    """3.8.2: a 3.8.0 ``rating_watch`` flag becomes the rating status its reason names (issuer not
    cooperating, else on watch), and the table goes; its history stays in the audit trail."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rating_watch'").fetchone():
        for bid, reason in conn.execute("SELECT bond_id, reason FROM rating_watch").fetchall():
            status = ("Issuer not cooperating" if "cooperat" in (reason or "").lower() else "On watch (negative)")
            conn.execute("INSERT OR REPLACE INTO rating_status (bond_id, status) VALUES (?,?)", (bid, status))
        conn.execute("DROP TABLE rating_watch")
        logger.info("rating_watch folded into rating_status")


def _has(table: str) -> bool:
    try:
        with closing(_connect()) as conn:
            return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
                                ).fetchone() is not None
    except sqlite3.Error:
        return False


def _read(table: str, sql: str, params=()) -> pd.DataFrame:
    return db_query(sql, params) if _has(table) else pd.DataFrame()


# ── trade details ────────────────────────────────────────────────────────────
DETAIL_FIELDS = ("accrued_paid", "settlement_amount", "settlement_date", "deal_ref", "deal_yield")


def trade_details() -> pd.DataFrame:
    """Every recorded purchase detail, one row per transaction."""
    return _read("trade_details", "SELECT * FROM trade_details")


def trade_detail(tid: str) -> dict:
    df = _read("trade_details", "SELECT * FROM trade_details WHERE transaction_id=?", (tid,))
    return {} if df.empty else {k: (None if pd.isna(v) else v) for k, v in df.iloc[0].items()}


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, float) and pd.isna(v))


def save_trade_detail(c: sqlite3.Cursor, tid: str, **fields) -> None:
    """Store a purchase's details in the caller's transaction; all blank removes the row."""
    vals = {k: (None if _blank(fields.get(k)) else fields.get(k)) for k in DETAIL_FIELDS}
    if isinstance(vals["settlement_date"], date):
        vals["settlement_date"] = vals["settlement_date"].isoformat()
    if all(v is None for v in vals.values()):
        c.execute("DELETE FROM trade_details WHERE transaction_id=?", (tid,))
        return
    c.execute("INSERT INTO trade_details (transaction_id, accrued_paid, settlement_amount, settlement_date, "
              "deal_ref, deal_yield) VALUES (?,?,?,?,?,?) ON CONFLICT (transaction_id) DO UPDATE SET "
              "accrued_paid=excluded.accrued_paid, settlement_amount=excluded.settlement_amount, "
              "settlement_date=excluded.settlement_date, deal_ref=excluded.deal_ref, "
              "deal_yield=excluded.deal_yield", (tid, *[vals[k] for k in DETAIL_FIELDS]))


def delete_trade_detail(c: sqlite3.Cursor, tid: str) -> None:
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trade_details'").fetchone():
        c.execute("DELETE FROM trade_details WHERE transaction_id=?", (tid,))


# ── issuer groups ────────────────────────────────────────────────────────────
def issuer_groups() -> "dict[str, str]":
    """issuer → group, for the issuers the user has put in a group."""
    df = _read("issuer_groups", "SELECT issuer, group_name FROM issuer_groups")
    return {} if df.empty else dict(zip(df["issuer"], df["group_name"]))


def set_issuer_group(issuer: str, group: "str | None") -> None:
    with closing(_connect()) as conn, conn:
        if _blank(group):
            conn.execute("DELETE FROM issuer_groups WHERE issuer=?", (issuer,))
        else:
            conn.execute("INSERT INTO issuer_groups (issuer, group_name) VALUES (?, ?) ON CONFLICT (issuer) "
                         "DO UPDATE SET group_name=excluded.group_name", (issuer, group.strip()))


def group_of(issuer: str, groups: "dict[str, str] | None" = None) -> str:
    """The issuer's group, or the issuer itself when it stands alone."""
    groups = issuer_groups() if groups is None else groups
    return groups.get(issuer) or issuer


# ── rating status ────────────────────────────────────────────────────────────
def rating_statuses() -> "dict[str, str]":
    df = _read("rating_status", "SELECT bond_id, status FROM rating_status")
    return {} if df.empty else dict(zip(df["bond_id"], df["status"]))


def set_rating_status(c, bond_id: str, status: "str | None") -> None:
    """Inside the caller's transaction (cursor ``c``); None clears it."""
    if status:
        c.execute("INSERT INTO rating_status (bond_id, status) VALUES (?,?) ON CONFLICT (bond_id) "
                  "DO UPDATE SET status=excluded.status", (bond_id, status))
    else:
        c.execute("DELETE FROM rating_status WHERE bond_id=?", (bond_id,))


# ── settings ─────────────────────────────────────────────────────────────────
def setting(key: str, default: "str | None" = None) -> "str | None":
    df = _read("book_settings", "SELECT value FROM book_settings WHERE key=?", (key,))
    return default if df.empty or df["value"].iloc[0] is None else str(df["value"].iloc[0])


def set_setting(key: str, value: "str | None") -> None:
    with closing(_connect()) as conn, conn:
        if value is None:
            conn.execute("DELETE FROM book_settings WHERE key=?", (key,))
        else:
            conn.execute("INSERT INTO book_settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET "
                         "value=excluded.value", (key, str(value)))


# ── market prices ────────────────────────────────────────────────────────────
def market_prices() -> pd.DataFrame:
    return _read("market_prices", "SELECT * FROM market_prices")


def set_market_price(bond_id: str, price: "float | None", as_of: "date | None" = None, source: str = "") -> None:
    with closing(_connect()) as conn, conn:
        if price is None or price <= 0:
            conn.execute("DELETE FROM market_prices WHERE bond_id=?", (bond_id,))
        else:
            conn.execute("INSERT INTO market_prices (bond_id, price, as_of, source) VALUES (?,?,?,?) "
                         "ON CONFLICT (bond_id) DO UPDATE SET price=excluded.price, as_of=excluded.as_of, "
                         "source=excluded.source",
                         (bond_id, float(price), (as_of or date.today()).isoformat(), source or None))


def set_market_prices(rows) -> int:
    """Several marks in one transaction (3.9.0, Positions → Update prices): ``rows`` of (bond_id, price,
    as_of); a price of None or 0 removes that bond's mark. Returns how many rows were written."""
    n = 0
    with closing(_connect()) as conn, conn:
        for bond_id, price, as_of in rows:
            if price is None or pd.isna(price) or price <= 0:
                conn.execute("DELETE FROM market_prices WHERE bond_id=?", (bond_id,))
            else:
                conn.execute("INSERT INTO market_prices (bond_id, price, as_of, source) VALUES (?,?,?,NULL) "
                             "ON CONFLICT (bond_id) DO UPDATE SET price=excluded.price, as_of=excluded.as_of",
                             (bond_id, float(price), (as_of or date.today()).isoformat()))
            n += 1
    return n


# ── coupon receipts ──────────────────────────────────────────────────────────
def coupon_receipts() -> pd.DataFrame:
    df = _read("coupon_receipts", "SELECT * FROM coupon_receipts")
    if not df.empty:
        df["due_date"] = pd.to_datetime(df["due_date"]).dt.date
        df["received_date"] = pd.to_datetime(df["received_date"]).dt.date
    return df
