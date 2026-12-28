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
    import html
    return html.unescape(" ".join(m.value for m in at.markdown))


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
    assert normalise_isin(" ine000q07189 ") == "INE000Q07189"
    assert isin_problem("INE000Q07189") is None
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
    next(n for n in at.number_input if n.label == "Face Value at Issue (per bond)").set_value(10000.0)
    next(n for n in at.number_input if n.label.startswith("Coupon")).set_value(10.0)     # 4.2.0: no silent 0%
    next(b for b in at.button if b.label == "Add security").click().run()
    return _md(at)


def test_add_security_rejects_a_mistyped_isin(book, apptest):
    md = _add(apptest().run(), "INE999J07012")
    assert "is not valid: the check digit does not match" in md
    assert core.db.db_query("SELECT 1 FROM securities WHERE isin='INE999J07012'").empty


def test_add_security_catches_a_duplicate_in_lower_case(book, apptest):
    md = _add(apptest().run(), "ine000a01011")
    assert "INE000A01011 is in the securities master already" in md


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
    assert "The new dates contradict the ledger: 2 purchase or sale entries fall before the issue date" in md
    assert core.db.db_query("SELECT issue_date FROM security_metadata WHERE bond_id=?", (CEDAR,))["issue_date"].iloc[0] == "2024-12-10"


def test_edit_security_refuses_a_maturity_before_the_schedule_ends(book, apptest):
    sch.replace_schedule(CEDAR, [(D(2025, 6, 10), 100), (D(2026, 6, 10), 100), (D(2028, 12, 10), 800)])
    md = _edit_dates(apptest().run(), "Cedar", maturity=D(2028, 6, 10))
    assert "the repayment schedule: a date falls after maturity" in md
    assert core.db.db_query("SELECT maturity_date FROM securities WHERE bond_id=?", (CEDAR,))["maturity_date"].iloc[0] == "2028-12-10"


def test_edit_security_still_saves_a_consistent_change(book, apptest):
    md = _edit_dates(apptest().run(), "Alder", maturity=D(2028, 3, 20))
    assert "The terms of " in md and " are saved." in md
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
    assert "Interest to date ₹0.00" not in md and "Interest to date ₹" in md


def test_cashflow_notes_say_schedules_are_stored():
    from ui.pages import page_cashflows as pc
    assert "not stored" not in pc.AMORT_NOTE and "not stored" not in pc.TOOLTIPS["principal"]


# ── phase 2: the forms ───────────────────────────────────────────────────────
FIR = fixture_book._bid(6)         # matured 2025-09-25, never held


def test_edit_transaction_names_account_and_isin_and_filters(book, apptest):
    at = apptest().run()
    _goto(at, "edit-transaction")
    box = next(s for s in at.selectbox if s.label == "Select Transaction")
    every = len(box.options)
    assert every == len(core.db.db_query("SELECT 1 FROM transactions"))
    assert all(" | " + o.split(" | ")[2] + " | " in o and "(INE" in o for o in box.options)
    next(s for s in at.selectbox if s.label == "Filter account").select("HEMANG").run()
    box = next(s for s in at.selectbox if s.label == "Select Transaction")
    assert 0 < len(box.options) < every and all(" | HEMANG | " in o for o in box.options)
    next(t for t in at.text_input if t.label == "Search security or ISIN").input("cedar").run()
    box = next(s for s in at.selectbox if s.label == "Select Transaction")
    assert box.options and all("Cedar" in o and " | HEMANG | " in o for o in box.options)


def _record_box(at):
    return next(s for s in at.selectbox if s.label == "Select Security")


def test_record_transaction_hides_matured_bonds_with_nothing_outstanding(book, apptest):
    at = apptest().run()
    _goto(at, "record-transaction")
    assert not any("Fir Leasing" in o for o in _record_box(at).options)
    assert any("Alder" in o for o in _record_box(at).options)
    next(c for c in at.checkbox if c.label == "Include matured bonds").check().run()
    box = _record_box(at)
    box.select(next(o for o in box.options if "Fir Leasing" in o)).run()
    next(s for s in at.selectbox if s.label == "Account").select("REKHA").run()          # 4.2.0: none preselected
    next(n for n in at.number_input if n.label == "Units").set_value(1)
    next(n for n in at.number_input if n.label == "Price").set_value(1000.0)
    next(b for b in at.button if b.label == "Record transaction").click().run()
    assert not at.exception, [e.message for e in at.exception]
    assert "is after the bond matures (" in _md(at)


def test_a_security_never_traded_can_be_removed(book, apptest):
    at = apptest().run()
    _goto(at, "edit-security")
    box = next(s for s in at.selectbox if s.label == "Select Security")
    box.select(next(o for o in box.options if "Alder" in o)).run()
    assert not any(b.label == "Remove security" for b in at.button)       # it has entries
    box = next(s for s in at.selectbox if s.label == "Select Security")
    box.select(next(o for o in box.options if "Fir Leasing" in o)).run()
    next(b for b in at.button if b.label == "Remove security").click().run()
    assert "Tick the box" in _md(at)
    assert not core.db.db_query("SELECT 1 FROM securities WHERE bond_id=?", (FIR,)).empty
    next(c for c in at.checkbox if c.label.startswith("Remove this security")).check()
    next(b for b in at.button if b.label == "Remove security").click().run()
    assert "is out of the securities master" in _md(at)
    assert core.db.db_query("SELECT 1 FROM securities WHERE bond_id=?", (FIR,)).empty
    assert core.db.db_query("SELECT 1 FROM security_metadata WHERE bond_id=?", (FIR,)).empty


def _buy(at, **deal):
    _goto(at, "record-transaction")
    box = _record_box(at)
    box.select(next(o for o in box.options if "Alder" in o)).run()
    next(s for s in at.selectbox if s.label == "Account").select("HIMA").run()
    next(d for d in at.date_input if d.label == "Date").set_value(D(2026, 10, 1)).run()
    next(n for n in at.number_input if n.label == "Units").set_value(4)
    next(n for n in at.number_input if n.label == "Price").set_value(1000.0)
    for label, v in deal.items():
        w = next(x for x in list(at.number_input) + list(at.text_input) + list(at.date_input) if x.label == label)
        w.set_value(v) if hasattr(w, "set_value") else w.input(v)
    next(b for b in at.button if b.label == "Record transaction").click().run()
    return _md(at)


def test_a_buy_keeps_its_contract_note(book, apptest):
    md = _buy(apptest().run(), **{"Accrued Interest Paid": 123.45, "Settlement Amount": 4123.49,
                                 "Deal Reference": "DS-7781", "Deal Yield (%)": 9.5})
    assert "Buy" in md and "recorded" in md
    from core.extras import trade_details
    td = trade_details()
    assert len(td) == 1
    r = td.iloc[0]
    assert (r["accrued_paid"], r["settlement_amount"], r["deal_ref"]) == (123.45, 4123.49, "DS-7781")
    assert r["deal_yield"] == pytest.approx(0.095)


def test_a_settlement_that_does_not_add_up_is_refused(book, apptest):
    md = _buy(apptest().run(), **{"Accrued Interest Paid": 123.45, "Settlement Amount": 5000.0})
    assert "does not match units × price" in md
    assert core.db.db_query("SELECT 1 FROM transactions WHERE account='HIMA' AND bond_id=?", (ALDER,)).empty


def test_a_buy_without_details_stores_none(book, apptest):
    _buy(apptest().run())
    from core.extras import trade_details
    assert trade_details().empty
    assert not core.db.db_query("SELECT 1 FROM transactions WHERE account='HIMA' AND bond_id=?", (ALDER,)).empty


def test_recorded_accrued_replaces_the_computed_one_in_yield(book):
    from contextlib import closing
    from core.book import get_positions_dataframe
    from core.extras import extras_init, save_trade_detail
    extras_init()
    ytc = lambda: get_positions_dataframe()[0].set_index(["bond_id", "account"]).loc[(ALDER, "REKHA"), "yield_to_cost"]
    before = ytc()
    tid = core.db.db_query("SELECT transaction_id FROM transactions WHERE bond_id=? AND account='REKHA' AND "
                           "transaction_type='Buy'", (ALDER,))["transaction_id"].iloc[0]
    with closing(core.db._connect()) as conn, conn:
        save_trade_detail(conn.cursor(), tid, accrued_paid=2000.0)
    assert ytc() < before - 0.0005           # paying ₹2,000 more for the same coupons yields less
    with closing(core.db._connect()) as conn, conn:
        save_trade_detail(conn.cursor(), tid)       # all blank: the row goes, the yield comes back
    assert ytc() == pytest.approx(before)


def test_a_negative_accrued_is_kept_and_yield_uses_the_computed_one(book):
    """3.8.1: an ex-interest purchase's contract note shows the accrued in brackets. It is stored as it is;
    yield to cost keeps the computed accrual (the same economics, with the coupon the engine counts)."""
    from contextlib import closing
    from core.book import get_positions_dataframe
    from core.extras import extras_init, save_trade_detail, trade_detail
    extras_init()
    ytc = lambda: get_positions_dataframe()[0].set_index(["bond_id", "account"]).loc[(ALDER, "REKHA"), "yield_to_cost"]
    before = ytc()
    tid = core.db.db_query("SELECT transaction_id FROM transactions WHERE bond_id=? AND account='REKHA' AND "
                           "transaction_type='Buy'", (ALDER,))["transaction_id"].iloc[0]
    with closing(core.db._connect()) as conn, conn:
        save_trade_detail(conn.cursor(), tid, accrued_paid=-517.81, deal_ref="DS-EX")
    assert trade_detail(tid)["accrued_paid"] == pytest.approx(-517.81)
    assert ytc() == pytest.approx(before)


def test_a_3_8_0_trade_details_table_is_rebuilt_without_the_check(book):
    from contextlib import closing
    from core.audit import audit_init
    from core.extras import extras_init, save_trade_detail, trade_detail
    tid = core.db.db_query("SELECT transaction_id FROM transactions LIMIT 1")["transaction_id"].iloc[0]
    with closing(core.db._connect()) as conn, conn:       # the table as 3.8.0 created it, with a row
        conn.execute("CREATE TABLE trade_details (transaction_id TEXT PRIMARY KEY REFERENCES transactions "
                     "(transaction_id), accrued_paid REAL CHECK (accrued_paid IS NULL OR accrued_paid >= 0), "
                     "settlement_amount REAL CHECK (settlement_amount IS NULL OR settlement_amount >= 0), "
                     "settlement_date TEXT, deal_ref TEXT, deal_yield REAL)")
        conn.execute("INSERT INTO trade_details (transaction_id, accrued_paid, deal_ref) VALUES (?, 12.5, 'OLD')",
                     (tid,))
    assert extras_init() and audit_init()
    assert trade_detail(tid)["deal_ref"] == "OLD"
    with closing(core.db._connect()) as conn, conn:
        save_trade_detail(conn.cursor(), tid, accrued_paid=-5.0)
    assert trade_detail(tid)["accrued_paid"] == -5.0
    trail = core.db.db_query("SELECT action FROM audit_log WHERE table_name='trade_details'")
    assert not trail.empty                                  # the rebuilt table is still audited


def test_deleting_a_buy_removes_its_details(book, apptest):
    _buy(apptest().run(), **{"Deal Reference": "DS-1"})
    at = apptest().run()
    _goto(at, "edit-transaction")
    next(s for s in at.selectbox if s.label == "Filter account").select("HIMA").run()
    box = next(s for s in at.selectbox if s.label == "Select Transaction")
    box.select(next(o for o in box.options if "Alder" in o)).run()
    assert next(t for t in at.text_input if t.label == "Deal Reference").value == "DS-1"
    next(c for c in at.checkbox if c.label == "Delete this entry for good").check()
    next(b for b in at.button if b.label == "Delete transaction").click().run()
    from core.extras import trade_details
    assert trade_details().empty


# ── phase 3: risk views ──────────────────────────────────────────────────────
def test_rating_bands():
    from core.views import rating_band
    assert [rating_band(r) for r in ("AAA", "AA-", "A+", "A-", "BBB+", "BBB-", "BB+", "D", "Unrated", None)] == \
        ["AAA", "AA", "A", "A", "BBB", "BBB", "BB+ and below", "BB+ and below", "Unrated", "Unrated"]


def test_mixes_add_up_per_account(book):
    from core.book import get_positions_dataframe
    from core.views import rating_mix, sector_mix
    df, _t = get_positions_dataframe()
    for m in (rating_mix(df), sector_mix(df)):
        assert (m.sum(axis=0).round(9) == 1.0).all()
        assert set(m.columns) == set(df["account"]) | {"All"}


def _tag(at, issuer, **fields):
    _goto(at, "edit-security")
    box = next(s for s in at.selectbox if s.label == "Select Security")
    box.select(next(o for o in box.options if issuer in o)).run()
    for label, v in fields.items():
        w = next(x for x in list(at.text_input) + list(at.number_input) + list(at.checkbox) if x.label == label)
        if label == "On rating watch":
            w.check() if v else w.uncheck()
        elif hasattr(w, "input") and w.__class__.__name__ == "TextInput":
            w.input(v)
        else:
            w.set_value(v)
    next(b for b in at.button if b.label == "Save issuer group").click().run()
    return _md(at)


def test_groups_count_issuers_together_and_warn(book, apptest):
    from core.book import get_positions_dataframe
    from core.views import add_weight_columns, group_concentration, issuer_concentration, named_groups
    at = apptest().run()
    assert "Issuer group saved" in _tag(at, "Alder", **{"Issuer Group": "Tree Holdings"})
    _tag(at, "Birch", **{"Issuer Group": "Tree Holdings"})
    df, _t = get_positions_dataframe()
    g = named_groups(df)
    assert list(g["group"]) == ["Tree Holdings"] and g["n"].iloc[0] == 2
    ir = issuer_concentration(add_weight_columns(df)).set_index("issuer")["Wt"]
    assert g["Wt"].iloc[0] == pytest.approx(ir["Alder Finance"] + ir["Birch Capital"])
    assert group_concentration(df)["Wt"].sum() == pytest.approx(1.0)
    _goto(at, "issuers")
    md = _md(at)
    assert "Concentration by Group" in md and "Tree Holdings" in md
    if g["Wt"].iloc[0] >= 0.10:
        assert "at or above the 10% danger line" in md      # 4.0.3: said once, in the page's answer
    # emptying the group takes the issuer out of it
    _tag(at, "Birch", **{"Issuer Group": ""})
    assert named_groups(get_positions_dataframe()[0]).empty


def test_the_watch_list_is_worked_out_from_the_book(book, apptest):
    """3.8.2: nothing is flagged by hand. A low rating, an adverse rating status (entered with the rating),
    and an unrecorded repayment past its date each put the bond on the list (3.9.0: market prices are gone)."""
    from core.book import get_positions_dataframe
    from core.extras import extras_init
    from core.views import watch_list
    extras_init()
    con = sqlite3.connect(book)
    con.execute("UPDATE security_metadata SET credit_rating='BB' WHERE bond_id=?", (CEDAR,))
    con.commit()
    con.close()
    w = lambda: watch_list(get_positions_dataframe()[0]).set_index("issuer")["why"]
    assert set(w().index) == {"Cedar Housing"} and "below investment grade" in w()["Cedar Housing"]

    at = apptest().run()                                     # the status, through Edit Security
    _goto(at, "edit-security")
    box = next(s for s in at.selectbox if s.label == "Select Security")
    box.select(next(o for o in box.options if "Alder" in o)).run()
    next(s for s in at.selectbox if s.label == "Rating Status").select("Issuer not cooperating").run()
    next(b for b in at.button if b.label == "Update security").click().run()
    assert "rating: issuer not cooperating" in w()["Alder Finance"]
    _goto(at, "watch")                                       # 3.12.0: its own page under Watch
    assert not at.exception, [e.message for e in at.exception]
    assert "Watch List — What Needs Attention?" in _md(at) and "2 bonds to watch" in _md(at)

    con = sqlite3.connect(book)                              # a repayment due a month ago, not recorded
    con.execute("INSERT INTO redemption_schedule (bond_id, due_date, principal_per_unit, source) VALUES (?,?,?,?)",
                (ALDER, (_dt.date.today() - _dt.timedelta(days=30)).isoformat(), 100.0, "test"))
    con.commit()
    con.close()
    assert "not recorded" in w()["Alder Finance"]


def test_a_3_8_0_watch_flag_becomes_the_rating_status(book):
    from contextlib import closing
    from core.extras import extras_init
    with closing(core.db._connect()) as conn, conn:
        conn.execute("CREATE TABLE rating_watch (bond_id TEXT PRIMARY KEY, reason TEXT, since TEXT)")
        conn.execute("INSERT INTO rating_watch VALUES (?, 'India Ratings: issuer not cooperating', '2026-12-13')",
                     (ALDER,))
        conn.execute("INSERT INTO rating_watch VALUES (?, NULL, '2026-12-13')", (CEDAR,))
    assert extras_init()
    from core.extras import rating_statuses
    assert rating_statuses() == {ALDER: "Issuer not cooperating", CEDAR: "On watch (negative)"}
    assert core.db.db_query("SELECT name FROM sqlite_master WHERE name='rating_watch'").empty


def test_market_prices_are_gone(book):
    """3.9.0: the market price fields, market value and the price watch rule are removed; an empty
    ``market_prices`` table left by 3.8 is dropped, one holding prices is left in the file, unread."""
    from contextlib import closing
    from core.extras import extras_init
    with closing(core.db._connect()) as conn, conn:
        conn.execute("CREATE TABLE market_prices (bond_id TEXT PRIMARY KEY, price REAL, as_of TEXT, source TEXT)")
    assert extras_init()
    assert core.db.db_query("SELECT name FROM sqlite_master WHERE name='market_prices'").empty
    with closing(core.db._connect()) as conn, conn:
        conn.execute("CREATE TABLE market_prices (bond_id TEXT PRIMARY KEY, price REAL, as_of TEXT, source TEXT)")
        conn.execute("INSERT INTO market_prices VALUES (?, 990, '2026-12-01', NULL)", (ALDER,))
    assert extras_init()
    assert len(core.db.db_query("SELECT * FROM market_prices")) == 1


# ── phase 4: coupons and statements ──────────────────────────────────────────
def test_coupon_tracking_confirms_and_flags_late(book):
    from core import coupons as cp
    from core.extras import extras_init
    extras_init()
    today = D(2026, 11, 24)
    assert cp.coupon_status(today).empty and cp.late_coupon_notices(today) == []     # tracking off
    cp.set_tracking_from(D(2026, 9, 1))
    cs = cp.coupon_status(today)
    alder = cs[cs["bond_id"] == ALDER]
    assert sorted(set(alder["due_date"])) == [D(2026, 9, 15), D(2026, 10, 15), D(2026, 11, 15)]
    assert set(alder["account"]) == {"REKHA", "HEMANG", "MANTHAN"}
    assert set(cs.loc[cs["due_date"] <= D(2026, 11, 16), "status"]) == {"late"}
    assert set(cs.loc[cs["due_date"] > D(2026, 11, 17), "status"]) <= {"due"}
    r = alder[(alder["account"] == "REKHA") & (alder["due_date"] == D(2026, 10, 15))].iloc[0]
    # 20 bonds × ₹1,000 × 10.5% × 30/365
    assert r["amount"] == pytest.approx(20 * 1000 * 0.105 * 30 / 365, abs=0.01)
    assert cp.confirm_coupons([(ALDER, "REKHA", r["due_date"], r["amount"], D(2026, 10, 16))]) == 1
    assert cp.confirm_coupons([(ALDER, "REKHA", r["due_date"], r["amount"], None)]) == 0       # once only
    cs2 = cp.coupon_status(today)
    got = cs2[(cs2["bond_id"] == ALDER) & (cs2["account"] == "REKHA") & (cs2["due_date"] == D(2026, 10, 15))].iloc[0]
    assert got["status"] == "received" and got["received_date"] == D(2026, 10, 16)
    note = cp.late_coupon_notices(today)[0]
    assert note["title"] == "Coupons not confirmed" and f"{(cs2['status'] == 'late').sum()} coupons" in note["body"]
    cp.unconfirm([got["receipt_id"]])
    assert (cp.coupon_status(today)["status"] == "received").sum() == 0


def test_coupons_page_confirms_through_the_form(book, apptest):
    from core import coupons as cp
    at = apptest().run()
    _goto(at, "coupons")
    assert "Coupon tracking is off" in _md(at)
    next(d for d in at.date_input if d.label == "Track Coupons From").set_value(D(2026, 9, 1))
    next(b for b in at.button if b.label == "Save tracking date").click().run()
    assert cp.tracking_from() == D(2026, 9, 1)
    at = apptest().run()                 # a new session: the form has moved down the page
    _goto(at, "coupons")
    md = _md(at)
    assert "To Confirm" in md
    # 4.0.0: a list to tick. Nothing starts ticked, and only what is ticked is confirmed
    waiting = cp.coupon_status()["status"].isin(["late", "due"]).sum()
    ticks = [c for c in at.checkbox if c.label.count("`") == 14]          # 4.2.1: seven cells a row
    assert len(ticks) == waiting > 1 and not any(c.value for c in ticks)
    # 4.1.0: with nothing ticked there is nothing to press
    assert all(b.disabled for b in at.button if b.label in ("Confirm received", "Did not come"))
    ticks[0].check().run()
    next(b for b in at.button if b.label == "Confirm 1 coupon received").click().run()
    assert "1 coupon confirmed as received" in _md(at)
    assert (cp.coupon_status()["status"] == "received").sum() == 1
    at = apptest().run()                 # a new session: AppTest holds on to the ticks a rerun has replaced
    _goto(at, "coupons")
    alls = [c.label for c in at.checkbox if "`Tick all " in c.label]
    assert sum(int(x.split("Tick all ")[1].rstrip("`")) for x in alls) == waiting - 1
    for x in alls:
        next(c for c in at.checkbox if c.label == x).check().run()
    next(b for b in at.button if b.label == f"Confirm {waiting - 1} coupons received").click().run()
    assert f"{waiting - 1} coupons confirmed as received" in _md(at)
    assert (cp.coupon_status()["status"] == "late").sum() == 0


def _platform_xlsx(path, rows):
    import pandas as pd
    pd.DataFrame(rows, columns=["ISIN", "Security Name", "Amount", "Amount After TDS", "Type", "No. of Bonds",
                                "Date"]).to_excel(path, index=False)
    return path.read_bytes()


def test_a_platform_statement_is_reconciled_and_applied(book, tmp_path):
    from core import coupons as cp
    from core.extras import extras_init
    from core.statements import parse_statement, reconcile, statement_schedules
    extras_init()
    today = D(2026, 11, 24)
    c = 20 * 1000 * 0.105 * 30 / 365
    data = _platform_xlsx(tmp_path / "s.xlsx", [
        ["INE000A01011", "Alder", round(c, 4), round(c * 0.9, 4), "Interest", 20, "15 Oct 2026"],
        ["INE000A01011", "Alder", 99.0, 89.1, "Interest", 20, "02 Nov 2026"],         # no such coupon
        ["INE000A01011", "Alder", 1000.0, 900.0, "Interest", 20, "15 Dec 2026"],      # future
        ["INE000C01013", "Cedar", 1600.0, 1600.0, "Maturity", 16, "10 Jun 2027"],     # not in schedule
        ["INE999Z01019", "Other", 50.0, 45.0, "Interest", 1, "01 Oct 2026"],
    ])
    rows = parse_statement(data, "Cashflow_View_All.xlsx")
    assert list(rows["kind"]) == ["interest", "interest", "interest", "principal", "interest"]
    rec = reconcile(rows, "REKHA", today).set_index(["isin", "date"])
    assert rec.loc[("INE000A01011", D(2026, 10, 15)), "status"] == "to confirm"
    assert rec.loc[("INE000A01011", D(2026, 10, 15)), "note"] == "matches the projection"
    assert rec.loc[("INE000A01011", D(2026, 11, 2)), "status"] == "unmatched"
    assert rec.loc[("INE000A01011", D(2026, 12, 15)), "status"] == "future"
    assert rec.loc[("INE999Z01019", D(2026, 10, 1)), "status"] == "unknown"
    assert rec.loc[("INE000C01013", D(2027, 6, 10)), "status"] == "schedule differs"
    plans = statement_schedules(rec.reset_index(), today)
    assert plans == {CEDAR: [(D(2027, 6, 10), 100.0)]}
    rec = rec.reset_index()
    tc = rec[rec["status"] == "to confirm"]
    cp.confirm_coupons([(r["bond_id"], "REKHA", r["due_date"], r["amount"], r["date"]) for _, r in tc.iterrows()])
    again = reconcile(rows, "REKHA", today).set_index(["isin", "date"])
    assert again.loc[("INE000A01011", D(2026, 10, 15)), "status"] == "confirmed"


def test_a_statement_difference_carries_the_typographic_minus(book, tmp_path):
    """3.9.1: the Check column read "differs by -43.15"; a difference is signed as every family number."""
    from core.extras import extras_init
    from core.statements import parse_statement, reconcile
    extras_init()
    c = 20 * 1000 * 0.105 * 30 / 365
    data = _platform_xlsx(tmp_path / "s.xlsx", [
        ["INE000A01011", "Alder", round(c - 43.15, 4), round((c - 43.15) * 0.9, 4), "Interest", 20, "15 Oct 2026"]])
    note = reconcile(parse_statement(data, "Cashflow_View_All.xlsx"), "REKHA", D(2026, 11, 24))["note"].iloc[0]
    assert note.endswith("differs by −43.15") and "-" not in note


def test_a_goldenpi_cashflow_is_read_without_personal_details():
    from core.statements import parse_statement
    text = ("GOLDENPI SECURITIES PVT LTD,,\nName of the Investor,SOMEONE,\nPAN No.,ABCDE1234F,\n"
            ":: ISSUER DETAILS ::,,\nIssuer Name,Alder Finance,\nISIN,INE000A01011,\n"
            "Transaction Summary\nDate,Units,Buy/Sell,Principal Amount,Accrued Interest,Total Amount,Remarks\n"
            "27-Apr-2026,20,Buy,20000,0,20000,\nNumber of Outstanding Units,20,\n,,\n"
            "Interest Receivable Due Dates*\n"
            "Date,Face Value,Total Interest,TDS Deducted (10%),Interest after TDS,Total Amount,Amount after TDS,Remarks\n"
            "15-May-2026,,178.36,17.84,160.52,178.36,160.52,\n"
            "15-Jun-2026,5000,184.11,18.41,165.70,5184.11,5165.70,25% of Face Value\n")
    rows = parse_statement(text.encode(), "INE000A01011_ACTIVE.csv")
    assert list(rows.itertuples(index=False, name=None)) == [
        ("INE000A01011", D(2026, 5, 15), "interest", 178.36, 20.0),
        ("INE000A01011", D(2026, 6, 15), "interest", 184.11, 20.0),
        ("INE000A01011", D(2026, 6, 15), "principal", 5000.0, 20.0)]
    assert "ABCDE1234F" not in rows.to_string() and "SOMEONE" not in rows.to_string()


def test_an_unreadable_statement_is_refused():
    from core.statements import parse_statement
    with pytest.raises(ValueError, match="no header row"):
        parse_statement(b"a,b,c\n1,2,3\n", "x.csv")


def test_import_page_waits_for_a_file(book, apptest):
    at = apptest().run()
    _goto(at, "import")
    assert "Choose the account and the file" in _md(at)


# ── phase 5: planning and reporting ──────────────────────────────────────────
def test_financial_years():
    from core.tax import fy_bounds, fy_label, fy_start
    assert fy_start(D(2026, 3, 31)) == 2025 and fy_start(D(2026, 4, 1)) == 2026
    assert fy_label(2026) == "FY 2026-27" and fy_bounds(2026) == (D(2026, 4, 1), D(2027, 3, 31))


def test_realized_events_add_up_to_the_books_realized_pnl(book):
    from core.book import get_positions_dataframe
    from core.db import claim_face_adjustment
    from core.tax import realized_events
    con = sqlite3.connect(book)
    cur = con.cursor()
    for i, (acct, units) in enumerate((("REKHA", 20), ("HEMANG", 10), ("MANTHAN", 5))):
        cur.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                    "price, amount) VALUES (?, ?, ?, '2026-11-20', 'Principal_Repayment', 0, 1000, ?)",
                    (f"r{i}", ALDER, acct, units * 1000.0))
        claim_face_adjustment(cur, ALDER, "2026-11-20", f"r{i}", 1000.0)
    cur.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('s', ?, 'REKHA', '2026-10-01', 'Sell', -50, 1100, 55000)", (fixture_book._bid(4),))
    con.commit()
    con.close()
    ev = realized_events()
    _df, t = get_positions_dataframe()
    assert ev["gain"].sum() == pytest.approx(t["Total Realized PnL"], abs=0.02)
    sale = ev[ev["kind"] == "Sale"].iloc[0]
    assert (sale["account"], sale["gain"]) == ("REKHA", pytest.approx(2500.0))
    assert set(ev.loc[ev["issuer"] == "Alder Finance", "kind"]) <= {"Redeemed below cost", "Repayment above cost"}


def test_a_closed_years_interest_is_the_coupon_history(book):
    from core.tax import fy_summary
    from core.views import past_cashflows
    parts = fy_summary(2025)
    pc = past_cashflows(days=(D.today() - D(2025, 4, 1)).days + 1)
    pc = pc[[D(2025, 4, 1) <= d.date() <= D(2026, 3, 31) for d in pd_dt(pc["date"])]]
    assert parts["by_account"]["interest"].sum() == pytest.approx(pc["coupon"].sum(), abs=0.05)
    assert parts["by_account"]["interest_to_come"].sum() == 0
    assert parts["by_account"]["tds"].sum() == pytest.approx(0.1 * pc["coupon"].sum(), abs=0.01)


def pd_dt(s):
    import pandas as pd
    return pd.to_datetime(s)


def test_the_reinvestment_plan(book):
    from core.book import get_positions_dataframe
    from core.extras import extras_init
    from core.views import cashflow_projection, redeploy_plan
    extras_init()
    df, _t = get_positions_dataframe()
    plan = redeploy_plan(df, 6)
    cdf, _m, _a = cashflow_projection(df)
    import pandas as pd
    end = (pd.Timestamp(D.today()) + pd.DateOffset(months=6)).to_period("M")
    want = cdf[(cdf["date"] > pd.Timestamp(D.today())) & (cdf["mo"] <= end)]
    assert plan["total"].sum() == pytest.approx(want["total"].sum())
    assert plan["principal"].sum() == pytest.approx(want["principal"].sum())


def test_the_calendar_file(book):
    from core.book import get_positions_dataframe
    from core.views import cashflow_projection, cashflows_ics
    cdf, _m, _a = cashflow_projection(get_positions_dataframe()[0])
    ics = cashflows_ics(cdf)
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert ics.count("BEGIN:VEVENT") == len(cdf.groupby([cdf["date"].dt.date, "account"]))
    assert "Alder Finance INE000A01011" in ics.replace("\\,", ",")


def test_the_new_sections_render(book, apptest):
    at = apptest().run()
    for url, text in (("tax", "Tax Report — What Is Taxable in FY"), ("maturity", "Cash Coming Back"),
                      ("cashflows", "Near-term Cashflows")):
        _goto(at, url)
        assert not at.exception, (url, [e.message for e in at.exception])
        assert text in _md(at), url
    _goto(at, "positions")
    assert "Market Value" not in _md(at)                     # 3.9.0: market prices are gone


# ── 3.15.6: the accounts when the ledger arrives after the import ────────────
def test_accounts_are_read_again_once_the_ledger_has_been_downloaded(tmp_path):
    """A hosted cold start: core.config is imported on an empty disk, then the stored ledger is put in place."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    code = """
import json, sqlite3
import core.config as c
from core.config import ACCOUNTS
assert ACCOUNTS == ["ACCOUNT 1"], ACCOUNTS
con = sqlite3.connect(c.DB_FILE)
con.execute("CREATE TABLE book_settings (key TEXT PRIMARY KEY, value TEXT)")
con.execute("CREATE TABLE transactions (account TEXT, trade_date TEXT)")
con.execute("INSERT INTO book_settings VALUES ('accounts', ?)", (json.dumps(["ONE", "TWO"]),))
con.execute("INSERT INTO transactions VALUES ('THREE', '2026-01-01')")
con.commit(); con.close()
c.refresh_accounts()
assert ACCOUNTS == ["ONE", "TWO", "THREE"], ACCOUNTS
"""
    env = {k: v for k, v in os.environ.items() if k != "NIVESA_ACCOUNTS"} | {"NIVESA_DATA_DIR": str(tmp_path)}
    r = subprocess.run([sys.executable, "-c", code], env=env, cwd=Path(__file__).resolve().parents[1],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
