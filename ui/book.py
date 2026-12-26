"""
Nivesa — the book, read once per change: the positions engine and the shell's figures, cached on the
database's own signature so every page of a run (and every run until the next write) reads the same
numbers without recomputing them.

The signature is the SQLite file and its write-ahead log (mtime + size) plus today's date: any write
through any path changes it, and the as-of date rolls the projections at midnight. ``Refresh`` in the
rail clears the cache outright.
"""

from __future__ import annotations

import os
from datetime import date

import pandas as pd
import streamlit as st

import core.db as _db
from core import views
from core.book import get_positions_dataframe


def _signature() -> tuple:
    parts: list = [date.today().isoformat(), _db.DB_FILE]
    for suffix in ("", "-wal"):
        try:
            stt = os.stat(_db.DB_FILE + suffix)
            # 4.0.0: SQLite leaves an EMPTY -wal beside the file whenever a connection is open and removes it
            # after. Counting it changed the signature on every run, so the whole book was recomputed on every
            # click; it holds no change, so only a -wal with something in it counts.
            parts.append((stt.st_mtime_ns, stt.st_size) if stt.st_size or not suffix else None)
        except OSError:
            parts.append(None)
    from core.intel import signature as intel_signature
    parts.append(intel_signature())       # a new intel.db re-reads the book (its live ratings)
    return tuple(parts)


@st.cache_data(show_spinner=False, max_entries=4)
def _positions(sig: tuple):  # noqa: ARG001 — the cache key
    """The positions engine, run once per book state — and traced in the terminal when it runs."""
    from core.config import VERSION
    from core.logger_config import console
    console.header("Nivesa · Book", VERSION)
    console.main_header("Source", {"Database": os.path.basename(_db.DB_FILE), "As of": sig[0]})
    try:
        with console.task("Positions engine", "running average cost · accruals · yields") as t:
            df, totals = get_positions_dataframe()
            t.ok(f"{len(df)} positions" if len(df) else "empty book")
    except Exception:
        console.end_run("FAILED")
        raise
    if len(df):
        from core.formatting import fmt_inr, fmt_inr_short, fmt_pct
        console.summary("Book", {
            "Positions": f"{totals['Num Positions']} · {_n(totals['Num Issuers'], 'issuer')} · "
                         f"{_n(totals['Num Accounts'], 'account')}",
            "Face value": f"{fmt_inr(totals['Total Face Value'])} ({fmt_inr_short(totals['Total Face Value'])})",
            "Cost basis": fmt_inr(totals["Total Cost Basis"]),
            "Annual coupon": fmt_inr(totals["Total Annual Coupon"]),
            "Accrued interest": fmt_inr(totals["Total Accrued Interest"]),
            "Nominal yield": fmt_pct(totals["Weighted Nominal Yield"]),
            "Yield to cost": fmt_pct(totals["Weighted YTC"]),
            "Modified duration": f"{totals['Weighted Mod Duration']:.2f} years",
            "Avg maturity": f"{totals['Weighted Avg Maturity']:.2f} years",
        })
    console.end_run()
    return df, totals


@st.cache_data(show_spinner=False, max_entries=4)
def _shell(sig: tuple):  # noqa: ARG001 — the cache key
    df, totals = _positions(sig)
    return {
        "tape": views.tape_items(df),
        "bar": views.command_bar(df, totals),
        "notices": _notices(df),
        "empty": views.is_empty_book(df),
    }


def _notices(df) -> list[dict]:
    """The book's standing notices, a matured position listed once: under Repayments due when its
    schedule has the redemption waiting to be recorded, else under Matured, not redeemed."""
    from core.schedule import due_unrecorded
    due = due_unrecorded()
    keys = set(zip(due["bond_id"], due["account"])) if not due.empty else set()
    from core.coupons import late_coupon_notices
    from core.intel import notices as intel_notices
    return (intel_notices(df) + views.book_notices(df, exclude=keys) + views.due_repayment_notices()
            + views.repayment_mismatch_notices() + late_coupon_notices())


def load_book() -> "tuple[pd.DataFrame, dict]":
    """``(positions, totals)`` — a private copy each call (pages may add columns)."""
    df, totals = _positions(_signature())
    return df.copy(), dict(totals)


def shell_context() -> dict:
    """The shell's figures (tape, command bar, notices, rail readout), computed once per book state."""
    return _shell(_signature())


@st.cache_data(show_spinner=False, max_entries=4)
def _policy_view(sig: tuple):  # noqa: ARG001 — the cache key (policy numbers, groups and overrides are in the file)
    from core import intel, policy
    from core.extras import issuer_groups
    p = policy.saved_params()
    p = policy.in_force(p, policy.market_state(intel.offer_yields(), p)["shift"])       # 4.6.0
    df, _t = _positions(sig)
    live = intel.live_ratings()
    return p, live, issuer_groups(), (policy.book_holdings(df, live, p) if len(df) else [])


def policy_view() -> tuple:
    """``(policy numbers, positions, live ratings, issuer groups, holdings)``: the policy pages' reading of the
    book, once per book state (4.0.0)."""
    sig = _signature()
    p, live, groups, held = _policy_view(sig)
    return p, load_book()[0], live, groups, held


def cash_waiting(p: dict) -> dict:
    """``{account: ₹}``: what the ledger says came back and was not spent on bonds yet (4.6.1)."""
    from core.db import db_query
    from core.policy import repaid_waiting
    return repaid_waiting(db_query("SELECT account, trade_date, transaction_type, amount FROM transactions").to_dict("records"), p)


@st.cache_data(show_spinner=False, max_entries=4)
def _candidates(sig: tuple):  # noqa: ARG001 — the cache key
    from core import intel, policy
    df, _t = _positions(sig)
    p, live, groups, _held = _policy_view(sig)
    m = intel.market()
    cands = policy.less_bought(policy.candidates(m, live, df, p), m["day"])
    hh = intel.issuer_health(df, p)
    held = {r.issuer: ([x for x in r.fails.split("; ") if x] if r.fails else []) for r in hh.itertuples()} if len(hh) else {}
    policy.group_health_fails(cands, held, groups)
    return m, cands


def candidates() -> tuple:
    """``(market, candidates)``: every offer against every check, once per book state (4.0.0)."""
    return _candidates(_signature())


@st.cache_data(show_spinner=False, max_entries=24)
def _coming(sig: tuple, acct: str):  # noqa: ARG001 — the cache key
    return views.cashflow_projection(_positions(sig)[0], acct)


def coming_cashflows(acct: str = "All") -> tuple:
    """``core.views.cashflow_projection`` of the book, once per book state and account (4.0.0)."""
    return _coming(_signature(), acct)


@st.cache_data(show_spinner=False, max_entries=24)
def _paid(sig: tuple, acct: str, days: int):  # noqa: ARG001 — the cache key
    from core.coupons import coupon_receipts, match_records
    from core.extras import coupon_misses
    pc = views.past_cashflows(acct, days=days)
    ms = coupon_misses()
    if pc.empty or ms.empty:
        return pc.assign(missing=False)
    ids = dict(core_ids())
    keys = [(ids.get(i), a, pd.Timestamp(d).date()) for i, a, d in zip(pc["isin"], pc["account"], pc["date"])]
    due = [k for k, c in zip(keys, pc["coupon"]) if c > 0.005]
    gone = set(match_records(due, ms)) - set(match_records(due, coupon_receipts()))
    return pc.assign(missing=[k in gone for k in keys])


def core_ids() -> "list[tuple[str, str]]":
    s = _db.db_query("SELECT isin, bond_id FROM securities")
    return list(s.itertuples(index=False, name=None))


def paid_cashflows(acct: str = "All", days: int = 36500):
    """``core.views.past_cashflows``, once per book state, account and span (4.0.0). ``missing`` marks a coupon the
    user looked for and did not find (4.2.0): it was due, so it is listed, and it is not money received."""
    return _paid(_signature(), acct, days)


@st.cache_data(show_spinner=False, max_entries=8)
def _year(sig: tuple, start: int):  # noqa: ARG001 — the cache key
    from core.tax import fy_summary
    return fy_summary(start, _positions(sig)[0])


def tax_year(start: int) -> dict:
    """``core.tax.fy_summary`` of one financial year, once per book state (4.0.0)."""
    return _year(_signature(), start)


def clear() -> None:
    st.cache_data.clear()


def _n(n, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"
