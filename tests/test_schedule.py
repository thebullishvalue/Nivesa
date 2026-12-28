"""
The contractual redemption schedule (``core.schedule``) and what it drives.

  · entry: lines in either date order and separator, equal instalments to the paisa, the checks against
    the bond's face, issue and maturity;
  · maths: a bond bought at par that repays in instalments yields its coupon; the projected stream pays
    each instalment on its date and only the remainder at maturity;
  · the book: a schedule replaces the inferred cadence for every position in the bond;
  · due, not recorded: a past instalment with no repayment for an account that held the bond then is
    listed per account, a recorded one is not, and one step records them all with ONE face step-down per
    date, through the chronology check;
  · the pages: the due list and its button on Record Transaction, the editor on Edit Security, the rail.
"""
from __future__ import annotations

import datetime as _dt
import re
import shutil
import sqlite3

import pandas as pd
import pytest

import core.bonds as bonds
import core.db
import fixture_book
from core import schedule as sch
from test_app import _goto, apptest  # noqa: F401 — the suite's AppTest fixture

D = _dt.date
CEDAR = fixture_book._bid(3)     # monthly 11%, face 1000 → 800 after two recorded 100/unit repayments
ALDER = fixture_book._bid(1)     # bullet, held by REKHA 20 · HEMANG 10 · MANTHAN 5


@pytest.fixture
def book(tmp_path, monkeypatch):
    db = fixture_book.build(tmp_path / "data")
    monkeypatch.setattr(core.db, "DB_FILE", str(db))
    core.db.db_init()
    assert sch.schedule_init()
    import streamlit as st
    st.cache_data.clear()
    yield str(db)
    st.cache_data.clear()


@pytest.fixture
def frozen(monkeypatch):
    import core.book
    import core.views

    class _F(_dt.date):
        @classmethod
        def today(cls):
            return D(2026, 11, 24)
    for m in (bonds, core.book, core.views, sch):
        monkeypatch.setattr(m, "date", _F)
    return D(2026, 11, 24)


# ── entry ────────────────────────────────────────────────────────────────────
def test_parse_lines_reads_both_date_orders_and_separators():
    rows = sch.parse_lines("2027-06-10, 100\n# a comment\n\n10-12-2027\t₹150.50\n2027-09-10 100")
    assert rows == [(D(2027, 6, 10), 100.0), (D(2027, 9, 10), 100.0), (D(2027, 12, 10), 150.5)]
    with pytest.raises(ValueError, match="line 1"):
        sch.parse_lines("tomorrow, lots")


def test_equal_instalments_sum_to_the_paisa():
    rows = sch.equal_instalments(D(2025, 8, 6), 3, 9, 100000)
    assert len(rows) == 9 and rows[0] == (D(2025, 8, 6), 11111.11) and rows[-1][0] == D(2027, 8, 6)
    assert round(sum(a for _d, a in rows), 2) == 100000.00


def test_checks_against_the_terms():
    face, issue, mat, today = 10000.0, D(2025, 1, 1), D(2027, 1, 1), D(2025, 6, 1)
    ok = [(D(2026, 1, 1), 5000.0), (D(2027, 1, 1), 5000.0)]
    assert sch.check(ok, face=face, issue=issue, maturity=mat, today=today) == ([], [])
    errs, _w = sch.check([(D(2027, 6, 1), 10000.0)], face=face, issue=issue, maturity=mat, today=today)
    assert any("after maturity" in e for e in errs)
    errs, _w = sch.check([(D(2026, 1, 1), 6000.0), (D(2026, 6, 1), 6000.0)], face=face, issue=issue, maturity=mat,
                         today=today)
    assert any("more than the current face" in e for e in errs)
    errs, w = sch.check([(D(2026, 1, 1), 2500.0)], face=face, issue=issue, maturity=mat, today=today)
    assert not errs and "repaid at maturity" in w[0]


def test_a_bond_part_way_through_its_life_is_checked_on_what_is_left():
    """Bought after two of four 2,500 instalments: its face is 5,000 now, and the schedule — all four —
    is right, because the two already paid are behind it."""
    rows = [(D(2026, 3, 1), 2500.0), (D(2026, 6, 1), 2500.0), (D(2027, 3, 1), 2500.0), (D(2027, 6, 1), 2500.0)]
    assert sch.check(rows, face=5000.0, issue=D(2025, 6, 1), maturity=D(2027, 6, 1), today=D(2026, 11, 24)) == ([], [])
    errs, _w = sch.check(rows, face=2500.0, issue=D(2025, 6, 1), maturity=D(2027, 6, 1), today=D(2026, 11, 24))
    assert any("more than the current face" in e for e in errs)


# ── maths ────────────────────────────────────────────────────────────────────
def test_amortizing_bond_at_par_yields_its_coupon(monkeypatch):
    class _F(_dt.date):
        @classmethod
        def today(cls):
            return D(2025, 1, 15)
    monkeypatch.setattr(bonds, "date", _F)
    txns = pd.DataFrame([{"trade_date": "2025-01-15", "transaction_type": "Buy", "units": 10.0, "price": 10000.0,
                          "amount": 100000.0}])
    plan = [(d, a * 10) for d, a in sch.equal_instalments(D(2025, 4, 15), 3, 8, 10000.0)]
    y = bonds.calc_position_yield_to_cost(txns, 0.12, "Quarterly", "2027-01-15", 10000.0, "Actual/365",
                                          future_principal=plan)
    # exactly the IRR of the flows built by hand (coupon on the balance before each instalment)…
    flows, bal = [(D(2025, 1, 15), -100000.0)], 100000.0
    for d, a in plan:
        flows.append((d, bal * 0.03 + a))
        bal -= a
    assert y == pytest.approx(bonds._xirr(flows, 4), abs=1e-12)
    # …which is the coupon, give or take the calendar (quarters of 90-92 days against a flat quarterly coupon)
    assert y == pytest.approx(0.12, abs=5e-4)
    # without the schedule the same position is a 2-year bullet: same yield, much longer life
    assert bonds.calc_position_yield_to_cost(txns, 0.12, "Quarterly", "2027-01-15", 10000.0) == pytest.approx(0.12, abs=2e-4)


def test_projection_pays_each_instalment_then_the_rest():
    s = bonds.generate_amortizing_schedule(3000, 0.12, "Monthly", "2027-06-10", 0, 0, as_of=D(2026, 11, 24),
                                           principal_plan=[(D(2027, 1, 10), 1000), (D(2027, 3, 10), 1000)])
    prin = {c["date"]: c["principal"] for c in s if c["principal"]}
    assert prin == {D(2027, 1, 10): 1000, D(2027, 3, 10): 1000, D(2027, 6, 10): 1000}
    assert next(c for c in s if c["date"] == D(2027, 2, 10))["coupon"] == pytest.approx(2000 * 0.01)


# ── the book ─────────────────────────────────────────────────────────────────
def test_schedule_replaces_the_inferred_cadence(book, frozen):
    from core.book import get_positions_dataframe
    from core.views import cashflow_projection
    before, _ = get_positions_dataframe()
    sch.replace_schedule(CEDAR, [(D(2025, 6, 10), 100), (D(2026, 6, 10), 100), (D(2027, 6, 10), 200),
                                 (D(2028, 6, 10), 200), (D(2028, 12, 10), 400)], source="test")
    df, _ = get_positions_dataframe()
    m = df[(df["bond_id"] == CEDAR) & (df["account"] == "MANTHAN")].iloc[0]
    assert m["has_schedule"] and m["principal_plan"] == [(D(2027, 6, 10), 2000), (D(2028, 6, 10), 2000),
                                                         (D(2028, 12, 10), 4000)]
    cdf, _mcf, has_amort = cashflow_projection(df)
    rows = cdf[(cdf["issuer"] == "Cedar Housing") & (cdf["account"] == "MANTHAN") & (cdf["principal"] > 0)]
    assert dict(zip(rows["date"].dt.date, rows["principal"])) == {D(2027, 6, 10): 2000, D(2028, 6, 10): 2000,
                                                                  D(2028, 12, 10): 4000}
    assert has_amort
    b = before[(before["bond_id"] == CEDAR) & (before["account"] == "MANTHAN")].iloc[0]
    assert m["macaulay_duration"] != pytest.approx(b["macaulay_duration"])   # a different stream, a different life
    other = df[df["bond_id"] == ALDER]
    assert other["principal_plan"].isna().all() and not other["has_schedule"].any()


# ── due, not recorded ────────────────────────────────────────────────────────
def test_due_lists_each_holding_account_once_and_skips_recorded(book):
    # 2025-06-10 and 2026-06-10 are recorded in the sample book; 2026-09-10 is not
    sch.replace_schedule(CEDAR, [(D(2025, 6, 10), 100), (D(2026, 6, 10), 100), (D(2026, 9, 10), 100),
                                 (D(2027, 6, 10), 100)])
    due = sch.due_unrecorded(D(2026, 11, 24))
    assert sorted(zip(due["account"], due["units"], due["amount"])) == [("HEMANG", 6.0, 600.0), ("MANTHAN", 10.0, 1000.0)]
    assert set(due["due_date"]) == {D(2026, 9, 10)}
    # a holder who bought after the date is not due anything for it
    sch.replace_schedule(ALDER, [(D(2024, 5, 15), 100)])
    due = sch.due_unrecorded(D(2026, 11, 24))
    assert list(due[due["bond_id"] == ALDER]["account"]) == ["REKHA"]       # HEMANG bought in June, MANTHAN in 2025


def test_record_due_steps_face_once_per_date_and_clears_the_list(book):
    sch.replace_schedule(CEDAR, [(D(2025, 6, 10), 100), (D(2026, 6, 10), 100), (D(2026, 9, 10), 100),
                                 (D(2026, 10, 10), 100)])
    due = sch.due_unrecorded(D(2026, 11, 24))
    assert len(due) == 4
    ok, msg = sch.record_due(due)
    assert ok and msg == "4 repayments recorded"
    con = sqlite3.connect(book)
    assert con.execute("SELECT face_value FROM securities WHERE bond_id=?", (CEDAR,)).fetchone()[0] == pytest.approx(600)
    owners = con.execute("SELECT trade_date, SUM(owns_face_adj) FROM transactions WHERE bond_id=? AND "
                         "transaction_type='Principal_Repayment' GROUP BY trade_date", (CEDAR,)).fetchall()
    assert all(n == 1 for _d, n in owners) and len(owners) == 4
    con.close()
    assert sch.due_unrecorded(D(2026, 11, 24)).empty
    assert sch.original_face(CEDAR) == pytest.approx(1000)


def test_schedule_changes_are_audited(book):
    from core.audit import audit_entries, audit_init
    assert audit_init()
    sch.replace_schedule(CEDAR, [(D(2027, 6, 10), 100)])
    log = audit_entries()
    assert "redemption_schedule" in set(log["table_name"])


def test_a_book_without_the_table_reads_as_no_schedules(tmp_path, monkeypatch):
    db = fixture_book.build(tmp_path / "old")
    fixture_book.nothing_matured(db)
    monkeypatch.setattr(core.db, "DB_FILE", str(db))
    assert sch.schedules() == {} and sch.due_unrecorded().empty and sch.schedule_frame(CEDAR).empty


# ── the pages ────────────────────────────────────────────────────────────────
@pytest.fixture
def app_book(tmp_path, monkeypatch):
    """The app on its own copy of the sample book, with one instalment of Cedar due and unrecorded."""
    db = fixture_book.build(tmp_path / "data")
    monkeypatch.setattr(core.db, "DB_FILE", str(db))
    core.db.db_init()
    fixture_book.nothing_matured(db)
    sch.schedule_init()
    sch.replace_schedule(CEDAR, [(D(2025, 6, 10), 100), (D(2026, 6, 10), 100), (D(2026, 9, 10), 100),
                                 (D(2028, 12, 10), 700)], source="test")
    import streamlit as st
    st.cache_data.clear()
    yield str(db)
    st.cache_data.clear()


def test_rail_and_record_page_list_the_due_instalment_and_record_it(app_book, apptest):
    at = apptest().run()
    _goto(at, "record-transaction")
    md = " ".join(m.value for m in at.markdown)
    assert "Scheduled Repayments Not Recorded" in md
    assert "Repayments due" not in md            # 4.0.1: that notice is under Today on the Overview only
    assert not at.exception
    assert next(b for b in at.button if b.label == "Record repayments").disabled      # 4.2.0: nothing ticked
    next(c for c in at.checkbox if "`Tick all 2`" in c.label).check().run()
    next(b for b in at.button if b.label.startswith("Record 2 repayments")).click().run()
    assert not at.exception
    md = " ".join(m.value for m in at.markdown)
    assert "2 repayments recorded" in md and "Scheduled Repayments Not Recorded" not in md
    assert sch.due_unrecorded().empty


def test_edit_security_saves_a_schedule_from_lines(app_book, apptest):
    at = apptest().run()
    _goto(at, "edit-security")
    box = next(s for s in at.selectbox if s.label == "Select Security")
    box.select(next(o for o in box.options if "Alder" in o)).run()
    assert not at.exception
    ta = next(t for t in at.text_area if t.label.startswith("One instalment per line"))
    ta.input("2027-03-15, 500\n2028-03-15, 500")
    next(b for b in at.button if b.label == "Save payment terms").click().run()
    assert not at.exception
    assert sch.schedules()[ALDER] == [(D(2027, 3, 15), 500.0), (D(2028, 3, 15), 500.0)]
    md = " ".join(m.value for m in at.markdown)
    assert "Payment terms saved for Alder Finance: 2 instalments" in md
    md = re.sub(r'<span class="phrase">(.*?)</span>', r"\1", md).replace("\xa0·", " ·")
    assert "REDEMPTION SCHEDULE · 2 instalments · ₹1,000.00 of ₹1,000.00 per bond" in md


def test_edit_security_rejects_a_schedule_past_maturity(app_book, apptest):
    at = apptest().run()
    _goto(at, "edit-security")
    box = next(s for s in at.selectbox if s.label == "Select Security")
    box.select(next(o for o in box.options if "Alder" in o)).run()
    next(t for t in at.text_area if t.label.startswith("One instalment per line")).input("2030-01-01, 1000")
    next(b for b in at.button if b.label == "Save payment terms").click().run()
    assert "after maturity" in " ".join(m.value for m in at.markdown)
    assert ALDER not in sch.schedules()


# ── Add Security takes the schedule ─────────────────────────────────────────
def _add(at, isin, *, lines="", quick=None):
    _goto(at, "add-security")
    ti = {t.label: t for t in at.text_input}
    ti["Issuer Name"].input("Juniper Finance")
    ti["ISIN"].input(isin)
    next(d for d in at.date_input if d.label == "Maturity Date").set_value(D(2028, 6, 15))
    next(n for n in at.number_input if n.label == "Face Value at Issue (per bond)").set_value(10000.0)
    next(n for n in at.number_input if n.label == "Coupon Rate (%)").set_value(11.0)
    if lines:
        next(t for t in at.text_area if t.label.startswith("One instalment per line")).input(lines)
    if quick:
        first, every, count = quick
        next(c for c in at.checkbox if c.label == "Fill equal instalments instead").check()
        next(d for d in at.date_input if d.label == "First instalment").set_value(first)
        next(s for s in at.selectbox if s.label == "Every").select(every)
        next(n for n in at.number_input if n.label == "Instalments").set_value(count)
    next(b for b in at.button if b.label == "Add security").click().run()
    return " ".join(m.value for m in at.markdown)


def _bid(isin):
    r = core.db.db_query("SELECT bond_id FROM securities WHERE isin=?", (isin,))
    return None if r.empty else r["bond_id"].iloc[0]


def test_add_security_with_a_schedule_saves_both(app_book, apptest):
    at = apptest().run()
    md = _add(at, "INE999J07013", lines="2027-12-15, 5000\n2028-06-15, 5000")
    assert not at.exception and "Juniper Finance" in md and "Repayment schedule: 2 instalments" in md
    assert sch.schedules()[_bid("INE999J07013")] == [(D(2027, 12, 15), 5000.0), (D(2028, 6, 15), 5000.0)]


def test_add_security_fills_equal_instalments(app_book, apptest):
    at = apptest().run()
    _add(at, "INE999J07021", quick=(D(2027, 9, 15), "Quarterly", 4))
    assert sch.schedules()[_bid("INE999J07021")] == [(D(2027, 9, 15), 2500.0), (D(2027, 12, 15), 2500.0),
                                                     (D(2028, 3, 15), 2500.0), (D(2028, 6, 15), 2500.0)]


def test_add_security_with_a_bad_schedule_adds_nothing(app_book, apptest):
    at = apptest().run()
    md = _add(at, "INE999J07039", lines="2027-12-15, 8000\n2028-06-15, 8000")
    assert "Security not added — repayment schedule" in md and "more than the current face" in md
    assert _bid("INE999J07039") is None


def test_add_security_without_a_schedule_is_a_bullet(app_book, apptest):
    at = apptest().run()
    md = _add(at, "INE999J07047")
    assert "Juniper Finance" in md and "Repayment schedule:" not in md
    assert _bid("INE999J07047") not in sch.schedules()


# ── payment terms: the interest day is a form field, not data only a script can set ──────────
def test_add_security_saves_the_interest_day(app_book, apptest):
    at = apptest().run()
    _goto(at, "add-security")
    next(s for s in at.selectbox if s.label == "Interest paid on").select("Last day of the month")
    _add(at, "INE999J07054")
    assert sch.coupon_days()[_bid("INE999J07054")] == 31


def test_edit_security_sets_and_clears_payment_terms(app_book, apptest):
    at = apptest().run()
    _goto(at, "edit-security")
    box = next(s for s in at.selectbox if s.label == "Select Security")
    box.select(next(o for o in box.options if "Cedar" in o)).run()
    assert next(s for s in at.selectbox if s.label == "Interest paid on").value == "Maturity date's day"
    next(s for s in at.selectbox if s.label == "Interest paid on").select("1st of the month")
    next(t for t in at.text_area if t.label.startswith("One instalment per line")).input("")
    next(b for b in at.button if b.label == "Save payment terms").click().run()
    assert not at.exception
    assert sch.coupon_days()[CEDAR] == 1 and CEDAR not in sch.schedules()     # empty schedule = repays at maturity
    assert "Payment terms saved for Cedar Housing: repays at maturity" in " ".join(m.value for m in at.markdown)


def test_edit_transaction_shows_the_type_but_does_not_offer_it(app_book, apptest):
    at = apptest().run()
    _goto(at, "edit-transaction")
    box = next(s for s in at.selectbox if s.label == "Select Transaction")
    box.select(box.options[0]).run()
    t = next(s for s in at.selectbox if s.label == "Type")
    assert t.disabled


def test_record_repayment_shows_what_is_scheduled(app_book, apptest):
    at = apptest().run()
    _goto(at, "record-transaction")
    box = next(s for s in at.selectbox if s.label == "Select Security")
    box.select(next(o for o in box.options if "Cedar" in o)).run()
    next(s for s in at.selectbox if s.label == "Transaction Type").select("Principal_Repayment").run()
    next(s for s in at.selectbox if s.label == "Account").select("MANTHAN").run()
    next(d for d in at.date_input if d.label == "Date").set_value(D(2026, 9, 12)).run()
    md = " ".join(m.value for m in at.markdown).replace("\u00a0", " ")
    assert "Expected ₹1,000.00: ₹100.00 per bond, scheduled for 10 Sep 2026" in md


def test_a_bond_repaid_in_full_leaves_the_book(book):
    """The last instalment recorded, the position is retired (as a sale of every unit would retire it)."""
    from core.book import get_positions_dataframe
    sch.replace_schedule(CEDAR, [(D(2025, 6, 10), 100), (D(2026, 6, 10), 100), (D(2026, 9, 10), 800)])
    assert sch.record_due(sch.due_unrecorded(D(2026, 11, 24)))[0]
    df, totals = get_positions_dataframe()
    assert CEDAR not in set(df["bond_id"]) and totals["Num Positions"] == len(df)


# ── 3.7.3: a step-down recorded for one holder is due to every holder ────────
def test_one_holders_redemption_makes_the_others_due(book):
    """Alder is a bullet held by REKHA 20, HEMANG 10, MANTHAN 5. REKHA's redemption at maturity steps the
    bond's face to zero for all; HEMANG and MANTHAN are listed as due, not silently retired, and recording
    them retires every position with what each was repaid."""
    import sqlite3
    from core.book import get_positions_dataframe
    from core.views import retired_positions
    ALDER = fixture_book._bid(1)
    con = sqlite3.connect(book)
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('r1', ?, 'REKHA', '2026-11-20', 'Principal_Repayment', 0, 1000, 20000)", (ALDER,))
    from core.db import claim_face_adjustment
    claim_face_adjustment(con.cursor(), ALDER, "2026-11-20", "r1", 1000.0)
    con.commit()
    con.close()
    due = sch.due_unrecorded(D(2026, 11, 24))
    a = due[due["bond_id"] == ALDER]
    assert sorted(zip(a["account"], a["units"], a["amount"])) == [("HEMANG", 10.0, 10000.0), ("MANTHAN", 5.0, 5000.0)]
    assert set(retired_positions()["account"]) == {"REKHA"}          # the others are due, not redeemed
    assert sch.record_due(a)[0]
    assert sch.due_unrecorded(D(2026, 11, 24)).empty
    df, _t = get_positions_dataframe()
    assert ALDER not in set(df["bond_id"])
    r = retired_positions()
    assert sorted(zip(r["account"], r["position_face_value"])) == [("HEMANG", 10000.0), ("MANTHAN", 5000.0), ("REKHA", 20000.0)]


def test_a_scheduled_instalment_and_its_recorded_step_are_one_instalment(book):
    """Cedar's schedule and its recorded step-downs fall on the same dates: each is counted once."""
    sch.replace_schedule(CEDAR, [(D(2025, 6, 10), 100), (D(2026, 6, 10), 100), (D(2028, 12, 10), 800)])
    assert sch.due_unrecorded(D(2026, 11, 24)).empty


def test_recorded_dues_say_what_they_are(book):
    """The note on a repayment recorded from Repayments due names the instalment: redeemed at maturity,
    a scheduled instalment, or a part repayment mirrored from the bond's other holders."""
    import sqlite3
    from core.db import claim_face_adjustment
    ALDER = fixture_book._bid(1)                             # bullet, matures 2028-03-15
    sch.replace_schedule(CEDAR, [(D(2025, 6, 10), 100), (D(2026, 6, 10), 100), (D(2026, 9, 10), 100)])
    con = sqlite3.connect(book)
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('p1', ?, 'REKHA', '2026-10-15', 'Principal_Repayment', 0, 200, 4000)", (ALDER,))
    claim_face_adjustment(con.cursor(), ALDER, "2026-10-15", "p1", 200.0)
    con.commit()
    con.close()
    assert sch.record_due(sch.due_unrecorded(D(2026, 11, 24)))[0]
    notes = dict(((b, a), n) for b, a, n in core.db.db_query(
        "SELECT bond_id, account, notes FROM transactions WHERE transaction_type='Principal_Repayment' "
        "AND trade_date IN ('2026-09-10', '2026-10-15')").itertuples(index=False))
    assert notes[(CEDAR, "MANTHAN")] == "Scheduled instalment"
    assert notes[(ALDER, "HEMANG")] == "Part repayment, as recorded for the bond's other holders"
    assert sch.due_note("repayment", D(2026, 12, 11), D(2026, 12, 11)) == "Redeemed at maturity"
