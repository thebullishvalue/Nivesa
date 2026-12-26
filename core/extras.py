# -*- coding: utf-8 -*-
"""
Nivesa — what the book keeps beside the ledger (3.8.0). Every table here is the user's own record,
entered through a form and audited like the ledger; none of it changes a transaction.

    trade_details   (transaction_id → accrued paid, settlement amount and date, deal ref, deal yield)
                    what a contract note says about a purchase beyond units × price. Accrued interest
                    paid, when recorded, replaces the computed accrual in the position's yield to cost.
    issuer_groups   (issuer → group)          issuers under one parent, for concentration limits.
    coupon_receipts (bond, account, due date → interest, bank credit, dates)
                    coupons the user has confirmed arrived. Interest stays projected from the terms; a
                    confirmation says the money came, and a coupon past its date without one is late.
                    ``amount`` is the interest BEFORE tax (4.1.0), ``credited`` what the bank showed when
                    noted; ``received_date`` is the day the money came, empty when not noted, and
                    ``confirmed_at`` the moment (UTC) the user signed it off. The two are never mixed.
    coupon_misses   (bond, account, due date → when checked)  coupons the user looked for and did not
                    find (4.1.0). Confirming one later removes its row.
    face_steps      (bond, date → ₹ per bond)  a scheduled instalment no account held (3.9.0): nobody can
                    record it as a repayment, so the bond's face is stepped down by it here.
    rating_status   (bond → status)           what the agency states beside the grade: outlook, a watch,
                    issuer not cooperating, withdrawn (core.config.RATING_STATUSES); edited with the rating.
    (3.8.2: the 3.8.0 ``rating_watch`` flags are gone. The watch list is worked out from the book: see
    core.views.watch_reasons.)
    book_settings   (key → value)             e.g. the date coupon tracking starts from.
"""

from __future__ import annotations

import json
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
        received_date TEXT,
        notes         TEXT,
        credited      REAL,
        confirmed_at  TEXT,
        source        TEXT,
        UNIQUE (bond_id, account, due_date)
    )""",
    """CREATE TABLE IF NOT EXISTS coupon_misses (
        miss_id    INTEGER PRIMARY KEY AUTOINCREMENT,
        bond_id    TEXT NOT NULL REFERENCES securities (bond_id),
        account    TEXT NOT NULL,
        due_date   TEXT NOT NULL,
        checked_at TEXT NOT NULL,
        UNIQUE (bond_id, account, due_date)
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
    """CREATE TABLE IF NOT EXISTS rating_override (
        bond_id TEXT PRIMARY KEY REFERENCES securities (bond_id),
        grade   TEXT NOT NULL,
        note    TEXT,
        set_on  TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS book_settings (
        key   TEXT PRIMARY KEY,
        value TEXT
    )""",
)

#: Each table's row key, for the audit trail (core.audit.TRACKED).
KEYS = {"trade_details": "transaction_id", "issuer_groups": "issuer", "coupon_receipts": "receipt_id",
        "coupon_misses": "miss_id",
        "rating_status": "bond_id", "rating_override": "bond_id",
        "face_steps": "bond_id", "book_settings": "key"}


def extras_init() -> bool:
    try:
        with closing(_connect()) as conn, conn:
            for sql in _TABLES:
                conn.execute(sql)
            _allow_negative_accrued(conn)
            _receipts_with_sign_off(conn)
            _rating_status_with_the_rating(conn)
            _no_market_prices(conn)
        return True
    except sqlite3.Error as e:
        logger.error(f"Book extras init failed: {e}")
        return False


def _no_market_prices(conn) -> None:
    """3.9.0: market prices are not part of the book any more (the 3.8.0 ``market_prices`` table, Edit
    Security's price fields and Positions' market value are gone). The table goes when it holds nothing;
    one that holds prices is left in the file, unread, so nothing entered is lost."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_prices'").fetchone() and \
            not conn.execute("SELECT 1 FROM market_prices LIMIT 1").fetchone():
        conn.execute("DROP TABLE market_prices")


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


def _receipts_with_sign_off(conn) -> None:
    """4.1.0: a confirmation keeps when it was made and what the bank credited, and may leave the day the
    money came empty. Rebuilds an older ``coupon_receipts`` with every row kept; ``audit_init`` runs after
    this and recreates the triggers that go with the old table."""
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='coupon_receipts'").fetchone()
    if not sql or "confirmed_at" in sql[0]:
        return
    new = next(t for t in _TABLES if "coupon_receipts (" in t)
    conn.execute(new.replace("coupon_receipts (", "coupon_receipts_rebuilt (", 1))
    conn.execute("INSERT INTO coupon_receipts_rebuilt (receipt_id, bond_id, account, due_date, amount, received_date, "
                 "notes) SELECT receipt_id, bond_id, account, due_date, amount, received_date, notes FROM coupon_receipts")
    conn.execute("DROP TABLE coupon_receipts")
    conn.execute("ALTER TABLE coupon_receipts_rebuilt RENAME TO coupon_receipts")
    logger.info("coupon_receipts rebuilt: sign-off time and bank credit")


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


def carry_issuer_group(conn, old: str, new: str) -> None:
    """A renamed issuer keeps its group (4.2.0), inside the caller's transaction. The old name's row goes once no bond
    is left under it; a group the new name already has stays."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='issuer_groups'").fetchone():
        return
    conn.execute("INSERT INTO issuer_groups (issuer, group_name) SELECT ?, group_name FROM issuer_groups WHERE issuer=? "
                 "ON CONFLICT (issuer) DO NOTHING", (new, old))
    conn.execute("DELETE FROM issuer_groups WHERE issuer=? AND NOT EXISTS (SELECT 1 FROM securities WHERE issuer=?)",
                 (old, old))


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


# ── rating override (3.10.0) ─────────────────────────────────────────────────
def rating_overrides() -> "dict[str, dict]":
    """bond → {grade, note, set_on}: a rating the user fixed by hand, which wins over the live record."""
    df = _read("rating_override", "SELECT bond_id, grade, note, set_on FROM rating_override")
    return {} if df.empty else {r["bond_id"]: dict(r) for _, r in df.iterrows()}


def set_rating_override(c, bond_id: str, grade: "str | None", note: "str | None" = None) -> None:
    """Inside the caller's transaction (cursor ``c``); None clears it, so the live rating applies again."""
    if grade:
        c.execute("INSERT INTO rating_override (bond_id, grade, note, set_on) VALUES (?,?,?,?) ON CONFLICT (bond_id) "
                  "DO UPDATE SET grade=excluded.grade, note=excluded.note, set_on=excluded.set_on",
                  (bond_id, grade, note, date.today().isoformat()))
    else:
        c.execute("DELETE FROM rating_override WHERE bond_id=?", (bond_id,))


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


# ── cash waiting to be invested (4.6.0) ─────────────────────────────────────
CASH_KEY = "cash_waiting"


def _bought(account: str) -> float:
    """What the ledger says an account has paid for bonds, all told."""
    df = _read("transactions", "SELECT COALESCE(SUM(amount), 0) AS paid FROM transactions WHERE account = ? AND "
                               "transaction_type = 'Buy'", (account,))
    return float(df["paid"].iloc[0]) if len(df) else 0.0


def cash_waiting(days: int, today: "date | None" = None) -> dict:
    """``{account: {"amount", "left", "on", "counts"}}``: the cash entered for each account and what of it still
    waits. Buys recorded since are taken off it, so an entry cannot count money already spent; after ``days`` it
    counts for nothing until it is entered again, as nothing here can see the bank account."""
    today = today or date.today()
    out = {}
    try:
        saved = json.loads(setting(CASH_KEY) or "{}")
    except ValueError:
        saved = {}
    for a, x in saved.items():
        on = date.fromisoformat(x["on"])
        amount = float(x["amount"])
        spent = max(0.0, _bought(a) - float(x["bought"]))
        left = max(0.0, amount - spent)
        out[a] = {"amount": amount, "left": left, "on": on, "counts": left > 0 and (today - on).days <= days}
    return out


def set_cash_waiting(amounts: dict, today: "date | None" = None) -> None:
    """Save the cash waiting (₹) for the accounts given; the others keep theirs. Zero forgets the entry."""
    try:
        saved = json.loads(setting(CASH_KEY) or "{}")
    except ValueError:
        saved = {}
    for a, x in amounts.items():
        saved.pop(a, None)
        if x > 0:
            saved[a] = {"amount": float(x), "on": (today or date.today()).isoformat(), "bought": round(_bought(a), 2)}
    set_setting(CASH_KEY, json.dumps(saved) if saved else None)


# ── coupon receipts ──────────────────────────────────────────────────────────
def coupon_receipts() -> pd.DataFrame:
    df = _read("coupon_receipts", "SELECT * FROM coupon_receipts")
    if not df.empty:
        df["due_date"] = pd.to_datetime(df["due_date"]).dt.date
        df["received_date"] = [pd.to_datetime(d).date() if isinstance(d, str) and d else None
                               for d in df["received_date"]]
    return df


def coupon_misses() -> pd.DataFrame:
    df = _read("coupon_misses", "SELECT * FROM coupon_misses")
    if not df.empty:
        df["due_date"] = pd.to_datetime(df["due_date"]).dt.date
    return df
