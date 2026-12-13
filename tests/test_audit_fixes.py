"""
The 3.8.0 audit fixes, through the forms and the engine.

  · realized P&L and principal repaid count positions that have left the book;
  · Add Security normalises the ISIN, checks its check digit, catches a duplicate typed in lower case,
    and registers a bond that has already matured (to record its history);
  · Edit Security refuses dates that contradict the ledger: a purchase before the issue date, an entry
    after maturity, a repayment schedule outside the bond's life;
  · the Overview's "where the book sits" is the Maturity page's ladder, by when the principal comes back;
  · Positions shows the coupons received, and the Cashflows notes no longer say schedules are not stored.
"""
from __future__ import annotations

import datetime as _dt
import sqlite3

import pytest

import core.db
import fixture_book
from core import schedule as sch
from core.validate import isin_check_digit, isin_problem, normalise_isin
from test_app import _goto, apptest  # noqa: F401

D = _dt.date
ALDER = fixture_book._bid(1)       # bullet 2028-03-15; REKHA 20 · HEMANG 10 · MANTHAN 5
CEDAR = fixture_book._bid(3)       # monthly, 10th; HEMANG 6 · MANTHAN 10; issued 2024-12-10


def _valid(body: str) -> str:
    return body + str(isin_check_digit(body))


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


def _md(at) -> str:
    return " ".join(m.value for m in at.markdown)


# ── totals count closed positions ────────────────────────────────────────────
def test_realized_and_repaid_include_closed_positions(book):
    from core.book import get_positions_dataframe
    from core.db import claim_face_adjustment
    con = sqlite3.connect(book)
    cur = con.cursor()
    for i, (acct, units) in enumerate((("REKHA", 20), ("HEMANG", 10), ("MANTHAN", 5))):
        cur.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                    "price, amount) VALUES (?, ?, ?, '2026-11-20', 'Principal_Repayment', 0, 1000, ?)",
                    (f"r{i}", ALDER, acct, units * 1000.0))
        claim_face_adjustment(cur, ALDER, "2026-11-20", f"r{i}", 1000.0)
    # a sale in full, at a profit, too
    cur.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('s', ?, 'REKHA', '2026-10-01', 'Sell', -50, 1100, 55000)", (fixture_book._bid(4),))
    con.commit()
    con.close()
    df, t = get_positions_dataframe()
    assert ALDER not in set(df["bond_id"])
    # Alder redeemed at 1000: bought at 1000 (REKHA) → 0, 995 (HEMANG) → +50, 1002 (MANTHAN) → −10, the premium
    # realized as a loss when the last of the face is repaid; Deodar sold at 1100 against 1050 → +2,500
    assert t["Total Realized PnL"] == pytest.approx(2500.0 + 50.0 - 10.0)
    assert t["Total Principal Repaid"] == pytest.approx(3200.0 + 35000.0)   # Cedar's live repayments + Alder's


# ── Add Security ─────────────────────────────────────────────────────────────
def test_isin_rules():
    assert normalise_isin(" ine0nes07188 ") == "INE0NES07188"
    assert isin_problem("INE0NES07188") is None
    assert "check digit" in isin_problem("INE0NES07189")
    assert "12 characters" in isin_problem("INE0NES0718")


def _add(at, isin, maturity=D(2028, 6, 15), issue=None):
    _goto(at, "add-security")
    ti = {t.label: t for t in at.text_input}
    ti["Issuer Name"].input("Juniper Finance")
    ti["ISIN"].input(isin)
    next(d for d in at.date_input if d.label == "Maturity Date").set_value(maturity)
    if issue:
        next(d for d in at.date_input if d.label == "Issue Date").set_value(issue)
    next(n for n in at.number_input if n.label == "Face Value (per unit)").set_value(10000.0)
    next(b for b in at.button if b.label == "Add security").click().run()
    return _md(at)


def test_add_security_rejects_a_mistyped_isin(book, apptest):
    md = _add(apptest().run(), "INE999J07012")
    assert "is not valid: the check digit does not match" in md
    assert core.db.db_query("SELECT 1 FROM securities WHERE isin='INE999J07012'").empty


def test_add_security_catches_a_duplicate_in_lower_case(book, apptest):
    md = _add(apptest().run(), "ine000a01011")
    assert "INE000A01011 already exists" in md


def test_a_matured_bond_can_be_registered_for_its_history(book, apptest):
    isin = _valid("INE999J0701")
    md = _add(apptest().run(), isin, maturity=D(2026, 3, 19), issue=D(2024, 1, 3))
    assert "Juniper Finance" in md and "added" in md
    assert not core.db.db_query("SELECT 1 FROM securities WHERE isin=?", (isin,)).empty


# ── Edit Security ────────────────────────────────────────────────────────────
def _edit_dates(at, issuer, maturity=None, issue=None):
    _goto(at, "edit-security")
    box = next(s for s in at.selectbox if s.label == "Select Security")
    box.select(next(o for o in box.options if issuer in o)).run()
    if maturity:
        next(d for d in at.date_input if d.label == "Maturity").set_value(maturity)
    if issue:
        next(d for d in at.date_input if d.label == "Issue Date").set_value(issue)
    next(b for b in at.button if b.label == "Update security").click().run()
    return _md(at)


def test_edit_security_refuses_an_issue_date_after_purchases(book, apptest):
    md = _edit_dates(apptest().run(), "Cedar", issue=D(2025, 3, 1))
    assert "Not updated — the new dates contradict the ledger: 2 purchase or sale entries fall before the issue date" in md
    assert core.db.db_query("SELECT issue_date FROM security_metadata WHERE bond_id=?", (CEDAR,))["issue_date"].iloc[0] == "2024-12-10"


def test_edit_security_refuses_a_maturity_before_the_schedule_ends(book, apptest):
    sch.replace_schedule(CEDAR, [(D(2025, 6, 10), 100), (D(2026, 6, 10), 100), (D(2028, 12, 10), 800)])
    md = _edit_dates(apptest().run(), "Cedar", maturity=D(2028, 6, 10))
    assert "the repayment schedule: a date falls after maturity" in md
    assert core.db.db_query("SELECT maturity_date FROM securities WHERE bond_id=?", (CEDAR,))["maturity_date"].iloc[0] == "2028-12-10"


def test_edit_security_still_saves_a_consistent_change(book, apptest):
    md = _edit_dates(apptest().run(), "Alder", maturity=D(2028, 3, 20))
    assert "updated" in md
    assert core.db.db_query("SELECT maturity_date FROM securities WHERE bond_id=?", (ALDER,))["maturity_date"].iloc[0] == "2028-03-20"


# ── one ladder, the received coupons, the notes ──────────────────────────────
def test_overview_ladder_is_the_principal_ladder(book):
    import core.views as v
    from core.book import get_positions_dataframe
    df, _t = get_positions_dataframe()
    pv = v.allocation_by_bucket(df)
    for acct in df["account"].unique():
        pl = v.principal_ladder(df, acct)["Cost"]
        assert pv.loc[acct, pl.index].round(6).tolist() == pl.round(6).tolist()


def test_positions_show_coupons_received(book, apptest):
    at = apptest().run()
    _goto(at, "positions")
    md = _md(at)
    assert "Received ₹0.00 to date" not in md and "to date" in md


def test_cashflow_notes_say_schedules_are_stored():
    from ui.pages import page_cashflows as pc
    assert "not stored" not in pc.AMORT_NOTE and "not stored" not in pc.TOOLTIPS["principal"]
