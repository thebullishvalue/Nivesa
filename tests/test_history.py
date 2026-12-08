"""
History above today (3.7.0): the Nearterm Cashflows table carries the last twelve months of payments and
the Maturity table the positions that have left the book, dimmed above a "today" rule, the table opened
at the rule.

  · past coupons are paid on the bonds held, at the face per bond of their period, ex-interest within the
    record date; past principal is the ledger's;
  · a position sold in full, or repaid in full, is listed as retired with what came back and when;
  · the table draws the history dimmed, the rule, and opens scrolled to it (the visible height is the
    rows from today on).
"""
from __future__ import annotations

import datetime as _dt
import sqlite3

import pandas as pd
import pytest

import core.db
import fixture_book
from core import schedule as sch
from test_app import _goto, apptest  # noqa: F401

D = _dt.date
CEDAR = fixture_book._bid(3)      # 11% monthly, 10th; HEMANG 6 · MANTHAN 10; repaid 100/bond 2025-06-10, 2026-06-10
DEODAR = fixture_book._bid(4)     # 7.9% annual, 5 Sep; REKHA 50 bought 2023-10-12


@pytest.fixture
def book(tmp_path, monkeypatch):
    db = fixture_book.build(tmp_path / "data")
    monkeypatch.setattr(core.db, "DB_FILE", str(db))
    core.db.db_init()
    sch.schedule_init()
    import streamlit as st
    st.cache_data.clear()
    yield str(db)
    st.cache_data.clear()


@pytest.fixture
def frozen(monkeypatch):
    import core.bonds
    import core.book
    import core.views

    class _F(_dt.date):
        @classmethod
        def today(cls):
            return D(2026, 11, 24)
    for m in (core.bonds, core.book, core.views, sch):
        monkeypatch.setattr(m, "date", _F)


def test_past_coupons_and_principal(book, frozen):
    from core.views import past_cashflows
    h = past_cashflows()
    assert h["date"].is_monotonic_increasing and (h["date"] <= pd.Timestamp("2026-11-24")).all()
    # Deodar: the annual coupon of 5 Sep 2026 on 50 bonds of Rs 1,000 at 7.9% (Actual/Actual, 365 days)
    deo = h[(h["isin"] == "INE000D01014")]
    assert list(deo["date"].dt.date) == [D(2026, 9, 5)] and deo["coupon"].iloc[0] == pytest.approx(3950.0)
    # Cedar, MANTHAN: the 2026-06-10 repayment as recorded (Rs 1,000) with that month's coupon on 900/bond
    c = h[(h["isin"] == "INE000C01013") & (h["account"] == "MANTHAN") & (h["date"] == pd.Timestamp("2026-06-10"))].iloc[0]
    assert c["principal"] == pytest.approx(1000.0) and c["type"] == "Coupon + Principal"
    assert c["coupon"] == pytest.approx(10 * 900 * 0.11 * 31 / 365)
    # after the repayment the coupon runs on 800/bond
    j = h[(h["isin"] == "INE000C01013") & (h["account"] == "MANTHAN") & (h["date"] == pd.Timestamp("2026-07-10"))].iloc[0]
    assert j["coupon"] == pytest.approx(10 * 800 * 0.11 * 30 / 365)


def test_a_purchase_after_the_record_date_misses_that_coupon(book, frozen):
    from core.views import past_cashflows
    con = sqlite3.connect(book)
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('h1', ?, 'HIMA', '2026-09-01', 'Buy', 10, 1000, 10000)", (DEODAR,))
    con.commit()
    con.close()
    h = past_cashflows("HIMA")
    assert h[h["isin"] == "INE000D01014"].empty           # bought 4 days before the 5 Sep coupon: ex-interest


def test_retired_positions(book, frozen):
    from core.views import retired_positions
    con = sqlite3.connect(book)
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('s1', ?, 'REKHA', '2026-10-01', 'Sell', -50, 1040, 52000)", (DEODAR,))
    con.commit()
    con.close()
    sch.replace_schedule(CEDAR, [(D(2025, 6, 10), 100), (D(2026, 6, 10), 100), (D(2026, 9, 10), 800)])
    assert sch.record_due(sch.due_unrecorded(D(2026, 11, 24)))[0]
    r = retired_positions()
    got = {(x.issuer, x.account): (x.mb, x.exit_date.date(), round(x.position_face_value, 2)) for x in r.itertuples()}
    assert got[("Deodar Infrastructure", "REKHA")] == ("Sold", D(2026, 10, 1), 52000.0)
    assert got[("Cedar Housing", "MANTHAN")] == ("Redeemed", D(2026, 9, 10), 10000.0)   # 1,000 + 1,000 + 8,000
    assert r["exit_date"].is_monotonic_increasing and r["days_to_maturity"].isna().all()


def test_the_table_draws_history_and_opens_at_today(book, apptest):
    at = apptest().run()
    _goto(at, "cashflows")
    docs = " ".join(getattr(getattr(n, "proto", None), "srcdoc", "") or "" for n in at.main)
    assert 'class="past"' in docs and 'class="today"' in docs and "received above, due below" in docs
    assert "box.scrollTop" in docs                         # opened at the rule
    first_future = docs.index('class="today"')
    assert docs.rfind('class="past"', 0, first_future) != -1 and docs.find('class="past"', first_future) == -1


def test_both_tables_name_the_bond_by_isin(book, apptest):
    """Issuer and account do not name a bond — 15 issuers in the book hold several — so both tables carry
    the ISIN, on the history rows too."""
    from core.views import retired_positions
    con = sqlite3.connect(book)
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('s1', ?, 'REKHA', '2026-10-01', 'Sell', -50, 1040, 52000)", (DEODAR,))
    con.commit()
    con.close()
    assert retired_positions()["isin"].tolist() == ["INE000D01014"]
    at = apptest().run()
    for url in ("cashflows", "maturity"):
        _goto(at, url)
        docs = " ".join(getattr(getattr(n, "proto", None), "srcdoc", "") or "" for n in at.main)
        assert ">ISIN</th>" in docs, url
        assert "INE000C01013" in docs, url                               # a live bond's ISIN
    assert "INE000D01014" in docs                                        # the retired one, above today
