# -*- coding: utf-8 -*-
"""3.15.0 — the logic audit of a scripted scratch book: each figure that disagreed with a hand calculation."""
from __future__ import annotations

import datetime as _dt
import sqlite3

import pandas as pd

from test_audit_fixes import book  # noqa: F401

D = _dt.date
_T = D.today()


def _add_bond(db, bid, isin, maturity, freq, coupon, face, issue, units, trade, price, rating="A"):
    con = sqlite3.connect(db)
    con.execute("INSERT INTO securities VALUES (?,?,?,?,?,?,?)",
                (bid, f"ISSUER {bid}", isin, maturity.isoformat(), freq, coupon, face))
    con.execute("INSERT INTO security_metadata (bond_id, bond_type, credit_rating, day_count, issue_date, listing, "
                "sector) VALUES (?,?,?,?,?,?,?)", (bid, "NCD", rating, "Actual/365", issue.isoformat(), "NSE",
                                                   "Financials"))
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES (?,?,?,?,?,?,?,?)",
                (f"t-{bid}", bid, "REKHA", trade.isoformat(), "Buy", units, price, units * price))
    con.commit()
    con.close()
    import streamlit as st
    st.cache_data.clear()


def test_a_matured_unredeemed_bond_earns_no_coupon(book):  # noqa: F811
    from core.book import get_positions_dataframe
    _df, before = get_positions_dataframe()
    _add_bond(book, "zz-matured", "INE999Z07016", _T - _dt.timedelta(days=24), "Annual", 0.10, 10000.0,
              _T - _dt.timedelta(days=24 + 3 * 365), 10, _T - _dt.timedelta(days=400), 10000.0)
    df, after = get_positions_dataframe()
    assert float(df.loc[df["bond_id"] == "zz-matured", "annual_coupon_income"].iloc[0]) == 0.0
    assert after["Total Annual Coupon"] == before["Total Annual Coupon"]
    assert abs(after["Weighted Nominal Yield"] - before["Weighted Nominal Yield"]) < 1e-12


def test_a_missed_repayment_is_named_before_a_low_rating(book):  # noqa: F811
    from core.book import get_positions_dataframe
    from core.views import watch_reasons
    _add_bond(book, "zz-late", "INE999Z07024", _T - _dt.timedelta(days=24), "Annual", 0.10, 10000.0,
              _T - _dt.timedelta(days=24 + 3 * 365), 10, _T - _dt.timedelta(days=400), 10000.0, rating="BB+")
    df, _ = get_positions_dataframe()
    why = watch_reasons(df)["zz-late"]
    assert why[0].startswith("repayment due") and any("BB+" in w for w in why[1:])


def test_a_buy_inside_the_record_window_pays_negative_accrued(book):  # noqa: F811
    from core.tax import accrued_paid_rows, fy_start
    mat = D(_T.year + 2, 3, 15)
    trade = D(_T.year - 1, 3, 5)          # ten days before the 15 March coupon: bought ex-interest
    _add_bond(book, "zz-ex", "INE999Z07032", mat, "Monthly", 0.12, 100000.0, D(_T.year - 2, 1, 15), 5, trade,
              100000.0)
    rows = accrued_paid_rows(fy_start(trade))
    r = rows[rows["isin"] == "INE999Z07032"].iloc[0]
    assert r["basis"] == "computed, ex-interest"
    assert abs(r["accrued"] - (-5 * 100000 * 0.12 * 10 / 365)) < 0.01


def test_a_statement_coupon_short_by_more_than_a_rupee_is_flagged(book):  # noqa: F811
    from core.coupons import expected_coupons, set_tracking_from
    from core.statements import reconcile
    from core.extras import extras_init
    extras_init()
    set_tracking_from(_T - _dt.timedelta(days=200))
    ex = expected_coupons(_T - _dt.timedelta(days=200), _T, "REKHA")
    c = ex.sort_values("amount").iloc[-1]
    short = 0.004 * float(c["amount"])           # inside the old 0.5% tolerance, above a rupee
    assert short > 1.0
    isin = __import__("core.db", fromlist=["db_query"]).db_query(
        "SELECT isin FROM securities WHERE bond_id=?", (c["bond_id"],))["isin"].iloc[0]
    rows = pd.DataFrame([{"isin": isin, "date": c["due_date"], "kind": "interest",
                          "amount": float(c["amount"]) - short, "units": 1.0}])
    note = reconcile(rows, "REKHA", _T)["note"].iloc[0]
    assert "differs by" in note
