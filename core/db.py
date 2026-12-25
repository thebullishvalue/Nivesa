# -*- coding: utf-8 -*-
"""
Nivesa — the SQLite layer: schema/migration, connections, queries, and the ledger-integrity
helpers the write paths use (chronology check, pro-rata face step-down ownership).

Moved byte-for-byte from the 2.8.0 single-file app. The failure paths still speak through
``st.error`` exactly as before (the stylesheet restyles that box into the notice anatomy).
"""

from contextlib import closing
import sqlite3

import pandas as pd
import streamlit as st

from core.config import DB_FILE, logger


def db_init():
    """Initialize / migrate database to current schema."""
    try:
        # closing() releases the handle; `conn` context scopes the txn
        with closing(_connect()) as conn, conn:
            c = conn.cursor()
            c.execute("PRAGMA journal_mode=WAL")

            c.execute("""
            CREATE TABLE IF NOT EXISTS securities (
                bond_id TEXT PRIMARY KEY,
                issuer TEXT NOT NULL,
                isin TEXT NOT NULL UNIQUE,
                maturity_date TEXT NOT NULL,
                frequency TEXT NOT NULL,
                coupon_rate REAL NOT NULL,
                face_value REAL NOT NULL
            )""")

            c.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                transaction_id TEXT PRIMARY KEY,
                bond_id TEXT NOT NULL,
                account TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                transaction_type TEXT NOT NULL,
                units REAL NOT NULL,
                price REAL NOT NULL,
                amount REAL NOT NULL,
                notes TEXT,
                FOREIGN KEY (bond_id) REFERENCES securities (bond_id)
            )""")

            c.execute("""
            CREATE TABLE IF NOT EXISTS security_metadata (
                bond_id TEXT PRIMARY KEY,
                bond_type TEXT DEFAULT 'NCD',
                credit_rating TEXT DEFAULT 'Unrated',
                day_count TEXT DEFAULT 'Actual/365',
                issue_date TEXT,
                call_date TEXT,
                put_date TEXT,
                listing TEXT DEFAULT 'Unlisted',
                sector TEXT DEFAULT 'Financials',
                notes TEXT,
                FOREIGN KEY (bond_id) REFERENCES securities (bond_id)
            )""")

            # Auto-populate metadata for any securities missing it
            c.execute("""
                INSERT OR IGNORE INTO security_metadata (bond_id)
                SELECT bond_id FROM securities
                WHERE bond_id NOT IN (SELECT bond_id FROM security_metadata)
            """)

            # Migration: track which Principal_Repayment transaction "owns" the
            # face-value step-down for its (bond_id, trade_date) group, so a
            # bond redeemed pro-rata across multiple accounts on the same date
            # only decrements face_value once, not once per account. Existing
            # repayments predate this column and already had their real-world
            # effect reflected in face_value (manually, before this feature
            # existed) — flagging them as owners now means editing/deleting one
            # later reverses correctly instead of re-applying a second cut.
            existing_cols = [r[1] for r in c.execute("PRAGMA table_info(transactions)").fetchall()]
            if 'owns_face_adj' not in existing_cols:
                c.execute("ALTER TABLE transactions ADD COLUMN owns_face_adj INTEGER NOT NULL DEFAULT 0")
                c.execute("UPDATE transactions SET owns_face_adj=1 WHERE transaction_type='Principal_Repayment'")

            conn.commit()
            logger.info("Database initialized / migrated OK.")
    except sqlite3.Error as e:
        st.error(f"Database initialization failed: {e}")
        logger.error(f"DB init failed: {e}")
        st.stop()

def _connect():
    """Create a connection with WAL mode and foreign key enforcement."""
    conn = sqlite3.connect(DB_FILE, timeout=30.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn

def db_query(query, params=()):
    """Run SELECT; return DataFrame."""
    try:
        with closing(_connect()) as conn:
            return pd.read_sql_query(query, conn, params=params)
    except sqlite3.Error as e:
        st.error(f"Query failed: {e}")
        logger.error(f"Query failed: {e}")
        return pd.DataFrame()

def db_execute(query, params=()):
    """Run INSERT/UPDATE/DELETE; return success bool."""
    try:
        with closing(_connect()) as conn, conn:
            conn.cursor().execute(query, params)
            conn.commit()
            return True
    except sqlite3.Error as e:
        st.error(f"Execution failed: {e}")
        logger.error(f"Execution failed: {e}")
        return False

def ensure_metadata(bond_id):
    """Guarantee a metadata row exists for a security."""
    db_execute("INSERT OR IGNORE INTO security_metadata (bond_id) VALUES (?)", (bond_id,))


def validate_ledger_chronology(bond_id, conn):
    """Ensure running balance of units for all accounts never drops below 0.

    Same-day ties are ordered Buy-before-Sell: transaction_id is a random
    UUID, so ordering by it made same-day Buy→Sell pairs pass or fail at
    random depending on lexical UUID order. Buy-first is the most permissive
    ordering consistent with same-day settlement netting.
    """
    c = conn.cursor()
    c.execute(
        "SELECT account, trade_date, units, transaction_type FROM transactions "
        "WHERE bond_id=? AND transaction_type IN ('Buy', 'Sell') "
        "ORDER BY trade_date, CASE transaction_type WHEN 'Buy' THEN 0 ELSE 1 END, transaction_id",
        (bond_id,)
    )
    txns = c.fetchall()
    
    balances = {}
    for account, tdate, units, ttype in txns:
        balances[account] = balances.get(account, 0.0) + units
        if balances[account] < -1e-5:
            return False, account, tdate
            
    return True, None, None

def face_step_claimed(bond_id, trade_date, exclude_tid=None):
    """Per-unit face step-down already applied to `securities.face_value` by an
    earlier Principal_Repayment in this (bond, date) group.

    Repayment cap checks add this back before comparing against face_value:
    the step-down is claimed once per group (see claim_face_adjustment), so
    every account's share of the same pro-rata redemption must be measured
    against the face as it stood BEFORE that one step-down."""
    q = ("SELECT price FROM transactions WHERE bond_id=? AND trade_date=? AND "
         "transaction_type='Principal_Repayment' AND owns_face_adj=1")
    params = [bond_id, trade_date]
    if exclude_tid is not None:
        q += " AND transaction_id!=?"
        params.append(exclude_tid)
    r = db_query(q, tuple(params))
    return float(r['price'].iloc[0]) if not r.empty and pd.notna(r['price'].iloc[0]) else 0.0

_STEP_DAYS = 20      # = core.schedule.MATCH_DAYS (core.schedule imports this module)


def _face_step_near(c, bond_id, trade_date):
    """The ``face_steps`` row (due_date, per_unit) within the match window of ``trade_date``, or None."""
    try:
        return c.execute(
            "SELECT due_date, per_unit FROM face_steps WHERE bond_id=? AND "
            "ABS(julianday(due_date) - julianday(?)) <= ? ORDER BY ABS(julianday(due_date) - julianday(?)) LIMIT 1",
            (bond_id, trade_date, _STEP_DAYS, trade_date)).fetchone()
    except sqlite3.Error:
        return None


def claim_face_adjustment(c, bond_id, trade_date, tid, price):
    """Apply a Principal_Repayment's per-unit face-value step-down UNLESS
    another transaction already owns the step-down for this (bond, date)
    group — a bond redeemed pro-rata across multiple accounts on the same
    date must only reduce face_value once, not once per account entry."""
    owner = c.execute(
        "SELECT 1 FROM transactions WHERE bond_id=? AND trade_date=? AND "
        "transaction_type='Principal_Repayment' AND owns_face_adj=1 AND transaction_id!=?",
        (bond_id, trade_date, tid),
    ).fetchone()
    if owner is None:
        c.execute("UPDATE securities SET face_value = face_value - ? WHERE bond_id=?", (price, bond_id))
        c.execute("UPDATE transactions SET owns_face_adj=1 WHERE transaction_id=?", (tid,))
    else:
        c.execute("UPDATE transactions SET owns_face_adj=0 WHERE transaction_id=?", (tid,))

def claim_repayment_step(c, bond_id, trade_date, tid, price):
    """``claim_face_adjustment``, first handing back a step an unheld instalment already made (3.9.0).

    An instalment paid while no account held the bond stepped the face down by itself
    (core.schedule face_steps). A repayment recorded near it shows an account did hold the bond: unless
    another repayment already owns the (bond, date) step, the instalment's step is undone and this
    repayment claims the step-down in its place — the face goes down once, not twice.

    4.2.0: nor twice when two accounts are credited for one instalment on different days: the later entry
    joins the step the first one made (``_step_to_join``)."""
    if _step_to_join(c, bond_id, trade_date, tid) is not None:
        c.execute("UPDATE transactions SET owns_face_adj=0 WHERE transaction_id=?", (tid,))
        return
    owner = c.execute(
        "SELECT 1 FROM transactions WHERE bond_id=? AND trade_date=? AND "
        "transaction_type='Principal_Repayment' AND owns_face_adj=1 AND transaction_id!=?",
        (bond_id, trade_date, tid),
    ).fetchone()
    if owner is None:
        step = _face_step_near(c, bond_id, trade_date)
        if step is not None:
            c.execute("DELETE FROM face_steps WHERE bond_id=? AND due_date=?", (bond_id, step[0]))
            c.execute("UPDATE securities SET face_value = face_value + ? WHERE bond_id=?", (step[1], bond_id))
    claim_face_adjustment(c, bond_id, trade_date, tid, price)


def _step_to_join(c, bond_id, trade_date, tid=None, account=None):
    """``(trade_date, per unit)`` of the step-down another account's repayment already made for the instalment
    this one is a share of, when it is dated on another day (within _STEP_DAYS); else None. An account that has
    already recorded as many repayments around that date as there are steps is recording a new instalment."""
    if account is None:
        r = c.execute("SELECT account FROM transactions WHERE transaction_id=?", (tid,)).fetchone()
        if r is None:
            return None
        account = r[0]
    near = c.execute(
        "SELECT account, trade_date, price, owns_face_adj FROM transactions WHERE bond_id=? AND "
        "transaction_type='Principal_Repayment' AND transaction_id IS NOT ? AND "
        "ABS(julianday(trade_date) - julianday(?)) <= ? ORDER BY ABS(julianday(trade_date) - julianday(?))",
        (bond_id, tid, trade_date, _STEP_DAYS, trade_date)).fetchall()
    if any(own and d[:10] == str(trade_date)[:10] for _a, d, _p, own in near):
        return None                                   # one on the day itself: the (bond, date) rule holds
    steps = [(d, p) for a, d, p, own in near if own]
    others = [(d, p) for a, d, p, own in near if own and a != account]
    mine = sum(a == account for a, *_ in near)
    return others[0] if others and mine < len(steps) else None


def release_repayment_step(c, bond_id, trade_date, tid, price):
    """``release_face_adjustment``, and when no repayment of the same day takes the step over, the nearest one
    that had joined it from another day does (4.2.0)."""
    release_face_adjustment(c, bond_id, trade_date, tid, price)
    day = str(trade_date)[:10]
    if c.execute("SELECT 1 FROM transactions WHERE bond_id=? AND trade_date=? AND owns_face_adj=1 AND transaction_id!=? "
                 "AND transaction_type='Principal_Repayment'", (bond_id, trade_date, tid)).fetchone():
        return
    for f_tid, f_day, f_price in c.execute(
            "SELECT transaction_id, trade_date, price FROM transactions WHERE bond_id=? AND owns_face_adj=0 AND "
            "transaction_type='Principal_Repayment' AND transaction_id!=? AND ABS(julianday(trade_date) - julianday(?)) <= ? "
            "ORDER BY ABS(julianday(trade_date) - julianday(?)), trade_date", (bond_id, tid, day, _STEP_DAYS, day)).fetchall():
        if c.execute("SELECT 1 FROM transactions WHERE bond_id=? AND owns_face_adj=1 AND transaction_id!=? AND "
                     "transaction_type='Principal_Repayment' AND ABS(julianday(trade_date) - julianday(?)) <= ?",
                     (bond_id, tid, f_day, _STEP_DAYS)).fetchone():
            continue                                  # it still has a step to belong to
        c.execute("UPDATE securities SET face_value = face_value - ? WHERE bond_id=?", (f_price, bond_id))
        c.execute("UPDATE transactions SET owns_face_adj=1 WHERE transaction_id=?", (f_tid,))
        return


def face_claimed(bond_id, trade_date, exclude_tid=None, account=None):
    """``face_step_claimed``, or failing that the step an unheld instalment made near ``trade_date``
    (3.9.0): the face a repayment there is measured against had that step added back."""
    got = face_step_claimed(bond_id, trade_date, exclude_tid)
    if got == 0.0 and account is not None:
        with closing(_connect()) as conn:
            joined = _step_to_join(conn, bond_id, str(trade_date)[:10], exclude_tid, account)
        if joined is not None:
            return float(joined[1])
    if got == 0.0:
        with closing(_connect()) as conn:
            step = _face_step_near(conn, bond_id, str(trade_date)[:10])
        if step is not None:
            got = float(step[1])
    return got


def release_face_adjustment(c, bond_id, trade_date, tid, price):
    """Reverse a repayment's face-value step-down (its transaction is being
    edited or deleted) and, if another repayment shares its (bond, date)
    group, promote that one to own the step-down instead — the real-world
    redemption still happened even though this particular row is going away."""
    c.execute("UPDATE securities SET face_value = face_value + ? WHERE bond_id=?", (price, bond_id))
    follower = c.execute(
        "SELECT transaction_id, price FROM transactions WHERE bond_id=? AND trade_date=? AND "
        "transaction_type='Principal_Repayment' AND transaction_id!=? ORDER BY transaction_id LIMIT 1",
        (bond_id, trade_date, tid),
    ).fetchone()
    if follower:
        f_tid, f_price = follower
        c.execute("UPDATE securities SET face_value = face_value - ? WHERE bond_id=?", (f_price, bond_id))
        c.execute("UPDATE transactions SET owns_face_adj=1 WHERE transaction_id=?", (f_tid,))


def validate_ledger(bond_id, conn):
    """Every rule a bond's ledger must keep after a write, checked inside the write's transaction (3.6.0).
    Returns None, or what is wrong in words — the write is then rolled back.

      · no account's running balance of units goes below zero (``validate_ledger_chronology``, the 2.8.0
        rule and message);
      · no principal repayment or interest receipt is booked to an account that held none of the bond on
        that date (a deleted or moved purchase, or an entry against the wrong account, left them orphaned);
      · the bond's face value per unit never falls below zero."""
    ok, acct, when = validate_ledger_chronology(bond_id, conn)
    if not ok:
        return (f"This would cause Account **{acct}** to have negative holdings on "
                f"{pd.to_datetime(when).strftime('%d %b %Y')}.")
    rows = conn.execute(
        "SELECT account, trade_date, transaction_type, units FROM transactions WHERE bond_id=?", (bond_id,)).fetchall()
    for acct, d, tt, _u in sorted(rows, key=lambda r: r[1]):
        if tt in ("Principal_Repayment", "Interest_Receipt"):
            held = sum(u for a, td, t, u in rows if a == acct and t in ("Buy", "Sell") and td <= d)
            if held <= 1e-9:
                what = "a principal repayment" if tt == "Principal_Repayment" else "an interest receipt"
                return (f"Account **{acct}** would have {what} on {pd.to_datetime(d).strftime('%d %b %Y')} "
                        f"without holding the bond.")
    face = conn.execute("SELECT face_value FROM securities WHERE bond_id=?", (bond_id,)).fetchone()
    if face is not None and face[0] < -0.01:
        return "The repayments would take the bond's face value below zero."
    return None
