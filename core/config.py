# -*- coding: utf-8 -*-
"""
Nivesa — application constants, data paths and the logger.
निवेसा · Bond Portfolio Ledger

Moved byte-for-byte from the 2.8.0 single-file app (tests/test_source_identity.py proves it); only
VERSION / BUILD changed. ``NIVESA_DATA_DIR`` is read once, at import.
"""

import logging
import os
import time

# 4.7.0: the book's day is India's. The host runs on UTC, where today is still yesterday from midnight to 5:30 in
# the morning here: accruals, days left and what is due were a day behind. A POSIX zone, as a slim
# host may carry no zone files (an unknown name silently means UTC).
os.environ["TZ"] = os.environ.get("NIVESA_TZ") or "IST-5:30"
if hasattr(time, "tzset"):
    time.tzset()

VERSION = "4.13.3"
BUILD = "2026.11.GRAPHITE"
PRODUCT_NAME = "Nivesa"
PRODUCT_DEVANAGARI = "निवेसा"
COMPANY = "@thebullishvalue"
TAGLINE = "Institutional Fixed Income Management · Portfolio Analytics · Cashflow Intelligence"

FREQUENCIES = ["Monthly", "Quarterly", "Semi-Annual", "Annual"]
FREQ_MAP = {'Monthly': 12, 'Quarterly': 4, 'Semi-Annual': 2, 'Annual': 1}
BOND_TYPES = [
    "NCD", "Corporate Bond", "Government Bond", "SDL",
    "T-Bill", "Tax-Free Bond", "Sovereign Gold Bond", "FD", "Other"
]
CREDIT_RATINGS = [
    "AAA", "AA+", "AA", "AA-", "A+", "A", "A-",
    "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-", "B", "C", "D", "Unrated"
]
#: What the rating agency says beside the grade (3.8.2), kept with the rating. The adverse ones put the
#: bond on the Issuers watch list.
RATING_STATUSES = ["Stable", "Positive", "Negative", "On watch (negative)", "Issuer not cooperating", "Withdrawn"]
ADVERSE_RATING_STATUSES = ("Negative", "On watch (negative)", "Issuer not cooperating", "Withdrawn")
DAY_COUNT_CONVENTIONS = ["30/360", "Actual/365", "Actual/360", "Actual/Actual"]
TRANSACTION_TYPES = ["Buy", "Sell", "Interest_Receipt", "Principal_Repayment"]
# Same-day settlement order for the running cost-basis engine: a buy settles
# before a sale of the same units, and a principal repayment reduces the basis
# of units still held before any same-day sale is struck against that basis.
FLOW_ORDER = {'Buy': 0, 'Principal_Repayment': 1, 'Sell': 2}

DATA_DIR = os.environ.get("NIVESA_DATA_DIR", "data")
LOG_DIR = os.path.join(DATA_DIR, "logs")
DB_DIR = os.path.join(DATA_DIR, "db")
DB_FILE = os.path.join(DB_DIR, "portfolio.db")
LOG_FILE = os.path.join(LOG_DIR, "nivesa.log")

os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(DB_DIR, exist_ok=True)

logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(PRODUCT_NAME)


def said(name: str, result: str = "ok", what: str = "", **facts) -> None:
    """An event of the terminal's log (core.logger_config), kept in the file log too. Never a bond, an account or an amount."""
    from core.logger_config import console
    console.event(name, result, what, **facts)
    told = " · ".join([what, *(f"{k.replace('_', ' ')} {v}" for k, v in facts.items() if v not in (None, "") and k != "once")])
    logger.log(logging.ERROR if result in ("failed", "refused") else logging.INFO, f"{name} {result} {told}", extra={"said": True})


def _accounts(db_file: "str | None" = None) -> list:
    """The book's accounts (3.15.4), from the data, not the code: ``NIVESA_ACCOUNTS`` (comma-separated) if
    set, else the ``accounts`` book setting (a JSON list, in the order the forms offer them), then any
    other account the ledger already holds. A new book with neither offers one placeholder account."""
    import json
    import sqlite3
    env = [a.strip().upper() for a in os.environ.get("NIVESA_ACCOUNTS", "").split(",") if a.strip()]
    if env:
        return env
    out = []
    try:
        con = sqlite3.connect(f"file:{db_file or DB_FILE}?mode=ro", uri=True)
        try:
            row = con.execute("SELECT value FROM book_settings WHERE key='accounts'").fetchone()
            out = [str(a).upper() for a in json.loads(row[0])] if row and row[0] else []
        except (sqlite3.Error, ValueError):
            pass
        try:
            for (a,) in con.execute("SELECT account FROM transactions GROUP BY account ORDER BY MIN(trade_date)"):
                if a and str(a).upper() not in out:
                    out.append(str(a).upper())
        except sqlite3.Error:
            pass
        con.close()
    except sqlite3.Error:
        pass
    return out or ["ACCOUNT 1"]


ACCOUNTS = _accounts()


def refresh_accounts(db_file: "str | None" = None) -> None:
    """Re-read ``ACCOUNTS`` in place (3.15.6), on every run once the book is loaded: on a host the ledger is
    downloaded AFTER this module is imported, so the list read at import was the empty book's placeholder and
    the forms offered "ACCOUNT 1" for the life of the process. In place, so every page's import sees it."""
    now = _accounts(db_file)
    if now != ACCOUNTS:
        ACCOUNTS[:] = now
