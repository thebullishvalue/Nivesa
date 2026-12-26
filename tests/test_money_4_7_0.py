"""4.7.0: the metrics audit. Each case was found by a calculator written apart from the app; the figures here are worked
by hand, on invented bonds."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from datetime import date as D
from pathlib import Path

import pytest

import core.db as db
from core import audit, bonds, book, extras, schedule, tax, views
from core.formatting import fmt_inr_short

TODAY = D(2026, 12, 26)


class _Clock(D):
    @classmethod
    def today(cls):
        return TODAY


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    """An empty ledger on 26 Dec 2026, with helpers to fill it."""
    monkeypatch.setattr(db, "DB_FILE", str(tmp_path / "t.db"))
    db.db_init(), schedule.schedule_init(), extras.extras_init(), audit.audit_init()
    for m in (bonds, book, views, tax, schedule):
        monkeypatch.setattr(m, "date", _Clock)
    con = sqlite3.connect(db.DB_FILE)
    n = [0]

    class L:
        def bond(self, bid, issue, mat, face=1000.0, rate=0.12, day=None, sched=()):
            con.execute("INSERT INTO securities VALUES (?,?,?,?,'Monthly',?,?)", (bid, f"{bid} Finance", bid, mat, rate, face))
            con.execute("INSERT INTO security_metadata (bond_id, day_count, issue_date, listing) VALUES (?,?,?,'BSE')",
                        (bid, "Actual/365", issue))
            if day:
                con.execute("INSERT INTO bond_terms (bond_id, coupon_day) VALUES (?,?)", (bid, day))
            for d, a in sched:
                con.execute("INSERT INTO redemption_schedule (bond_id, due_date, principal_per_unit) VALUES (?,?,?)", (bid, d, a))
            con.commit()

        def tx(self, bid, acct, day, units, price, kind="Buy", held=0, accrued=None):
            n[0] += 1
            tid, rep = f"t{n[0]}", kind == "Principal_Repayment"
            con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, price, "
                        "amount) VALUES (?,?,?,?,?,?,?,?)", (tid, bid, acct, day, kind, 0 if rep else units, price,
                                                             price * (held if rep else abs(units))))
            if rep:
                db.claim_repayment_step(con.cursor(), bid, day, tid, price)
            if accrued is not None:
                con.execute("INSERT INTO trade_details (transaction_id, accrued_paid) VALUES (?,?)", (tid, accrued))
            con.commit()
    yield L()
    con.close()


def _past(acct):
    p = views.past_cashflows(acct, days=3000)
    return {d.date(): round(c, 2) for d, c in zip(p["date"], p["coupon"]) if c > 0.005}


def test_the_day_is_indias_whatever_the_host_runs_on(tmp_path):
    code = ("import core.config, datetime as d; u = d.datetime.now(d.timezone.utc); "
            "print(round((d.datetime.now() - u.replace(tzinfo=None)).total_seconds()))")
    env = {**os.environ, "TZ": "UTC", "NIVESA_DATA_DIR": str(tmp_path)}
    env.pop("NIVESA_TZ", None)
    out = subprocess.run([sys.executable, "-c", code], env=env, cwd=Path(__file__).resolve().parents[1],
                         capture_output=True, text=True, check=True).stdout
    assert int(out.split()[-1]) == 19800


def test_past_interest_survives_another_accounts_repayment(ledger):
    """A sold out in June; B was repaid in full in November. A's interest up to June had vanished."""
    ledger.bond("ONE", "2026-01-15", "2026-11-15")
    for a in ("A", "B"):
        ledger.tx("ONE", a, "2026-02-15", 10, 1000)
    ledger.tx("ONE", "A", "2026-06-15", -10, 1000, "Sell")
    ledger.tx("ONE", "B", "2026-11-15", 0, 1000, "Principal_Repayment", held=10)
    a, b = _past("A"), _past("B")
    assert a[D(2026, 3, 15)] == b[D(2026, 3, 15)] == round(10000 * .12 * 28 / 365, 2)
    assert a[D(2026, 5, 15)] == round(10000 * .12 * 30 / 365, 2)
    assert b[D(2026, 11, 15)] == round(10000 * .12 * 31 / 365, 2)


def test_an_instalment_before_the_interest_day_earns_until_it_is_paid(ledger):
    """Half repaid on the 30th, interest on the 31st: 30 days on the whole face and one on the half."""
    ledger.bond("TWO", "2026-01-31", "2027-07-31", day=31, sched=[("2026-10-30", 500), ("2027-01-30", 250), ("2027-07-31", 250)])
    ledger.tx("TWO", "A", "2026-03-31", 10, 1000)
    ledger.tx("TWO", "A", "2026-10-30", 0, 500, "Principal_Repayment", held=10)
    assert _past("A")[D(2026, 10, 31)] == round(.12 / 365 * (10000 * 30 + 5000 * 1), 2)
    df, _t = book.get_positions_dataframe()
    c = views.cashflow_projection(df)[0].set_index("date")["coupon"]
    assert round(c["2027-01-31"], 2) == round(.12 / 365 * (5000 * 30 + 2500 * 1), 2)
    assert df["accrued_interest"].iloc[0] == pytest.approx(5000 * .12 * 26 / 365)
    assert df["yield_to_cost"].iloc[0] == pytest.approx(0.12, abs=3e-4)          # bought at par: its own coupon


def test_an_instalment_credited_late_stops_earning_on_its_date(ledger):
    ledger.bond("LAT", "2026-01-31", "2027-07-31", day=31, sched=[("2026-10-31", 500), ("2027-07-31", 500)])
    ledger.tx("LAT", "A", "2026-03-31", 10, 1000)
    ledger.tx("LAT", "A", "2026-11-03", 0, 500, "Principal_Repayment", held=10)
    p = _past("A")
    assert p[D(2026, 10, 31)] == round(10000 * .12 * 31 / 365, 2) and p[D(2026, 11, 30)] == round(5000 * .12 * 30 / 365, 2)


def test_redeemed_early_the_last_interest_comes_with_the_principal(ledger):
    """Due Sunday 27 December, paid on the 24th: 27 days' interest, which had been left out."""
    ledger.bond("RED", "2025-12-27", "2026-12-27")
    ledger.tx("RED", "A", "2026-01-27", 10, 1000)
    ledger.tx("RED", "A", "2026-12-24", 0, 1000, "Principal_Repayment", held=10)
    p = _past("A")
    assert p[D(2026, 12, 24)] == round(10000 * .12 * 27 / 365, 2) and D(2026, 12, 27) not in p


@pytest.mark.parametrize("accrued, gets", [(None, False), (-26.3, False), (75.62, True)])
def test_the_contract_note_says_whose_coupon_it_is(ledger, accrued, gets):
    """Bought eight days before a coupon: the seller's by the record date, the buyer's when the note charges for it."""
    ledger.bond("CUM", "2026-01-31", "2028-01-31", day=31)
    ledger.tx("CUM", "A", "2026-10-23", 10, 1000, accrued=accrued)
    assert (D(2026, 10, 31) in _past("A")) is gets and D(2026, 11, 30) in _past("A")


def test_bonds_bought_ex_interest_accrue_nothing_until_that_coupon(ledger):
    """Two lots, one bought ex-interest two days ago: only the older one is running up this coupon."""
    ledger.bond("EXI", "2026-01-31", "2028-01-31", day=1)
    ledger.tx("EXI", "A", "2026-10-01", 10, 1000)
    ledger.tx("EXI", "A", "2026-12-24", 30, 990, accrued=-78.9)
    df, _t = book.get_positions_dataframe()
    assert df["accrued_interest"].iloc[0] == pytest.approx(10000 * .12 * 25 / 365)


def test_a_first_coupon_of_fourteen_days_is_paid_on_its_own(ledger):
    p14 = bonds._coupon_periods(D(2028, 1, 31), 1, D(2026, 10, 17), 31, D(2026, 10, 17))
    p13 = bonds._coupon_periods(D(2028, 1, 31), 1, D(2026, 10, 18), 31, D(2026, 10, 18))
    assert p14[0] == (D(2026, 10, 17), D(2026, 10, 31)) and p13[0] == (D(2026, 10, 18), D(2026, 11, 30))


def test_sold_in_full_inside_the_record_window_the_coupon_is_still_coming(ledger):
    ledger.bond("EXT", "2026-01-31", "2028-01-31", day=1)
    ledger.bond("KEP", "2026-01-31", "2028-01-31", day=1)
    ledger.tx("KEP", "A", "2026-10-01", 1, 1000)
    ledger.tx("EXT", "A", "2026-10-01", 10, 1000)
    ledger.tx("EXT", "A", "2026-12-22", -10, 1000, "Sell")
    c = views.cashflow_projection(book.get_positions_dataframe()[0])[0]
    c = c[c["isin"] == "EXT"]
    assert len(c) == 1 and c["date"].iloc[0].date() == D(2027, 1, 1)
    assert c["coupon"].iloc[0] == pytest.approx(10000 * .12 * 31 / 365) and c["principal"].iloc[0] == 0


def test_gains_sell_the_first_bought_first(ledger):
    ledger.bond("FIF", "2025-01-15", "2028-11-15")
    ledger.tx("FIF", "A", "2025-02-01", 10, 900)
    ledger.tx("FIF", "A", "2026-09-01", 10, 1000)
    ledger.tx("FIF", "A", "2026-10-01", -15, 1010, "Sell")
    e = tax.realized_events()
    assert list(e["gain"]) == [1100.0, 50.0] and list(e["term"]) == ["Long-term", "Short-term"]


@pytest.mark.parametrize("sold, term", [("2028-06-01", "Short-term"), ("2028-06-02", "Long-term")])
def test_twelve_months_is_counted_by_the_calendar(ledger, sold, term):
    """Across 29 February twelve months is 366 days: sold on the anniversary, a bond was held for not more than that."""
    ledger.bond("LEA", "2027-01-15", "2030-11-15")
    ledger.tx("LEA", "A", "2027-06-01", 10, 1000)
    ledger.tx("LEA", "A", sold, -10, 1010, "Sell")
    assert tax.realized_events()["term"].iloc[0] == term


def test_a_year_with_principal_back_but_no_coupon_can_be_drawn(ledger):
    ledger.bond("NOC", "2025-01-15", "2027-01-15")
    con = sqlite3.connect(db.DB_FILE)
    con.execute("UPDATE securities SET coupon_rate=0")
    con.commit(), con.close()
    ledger.tx("NOC", "A", "2026-05-01", 10, 900)
    ledger.tx("NOC", "A", "2026-11-15", 0, 500, "Principal_Repayment", held=10)
    s = tax.fy_summary(2026)
    assert s["interest"].empty and s["by_account"]["interest"].sum() == 0


def test_a_figure_that_rounds_to_a_crore_says_so():
    assert fmt_inr_short(9999499) == "₹99.99 L" and fmt_inr_short(9999600) == "₹1.00 Cr" and fmt_inr_short(-9999999) == "−₹1.00 Cr"
