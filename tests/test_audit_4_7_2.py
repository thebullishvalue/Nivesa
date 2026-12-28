"""4.7.2: the collector, its readers and the bond forms. Every name, ISIN and figure here is invented."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from intel import derive, grades, run, store
from intel.sources import infomerics, nsdl
from intel.sources.market import timely
from tests.test_app import _goto, _md, apptest  # noqa: F401
from tests.test_audit_fixes import _valid, book  # noqa: F401
from tests.test_intel import intel_db  # noqa: F401

I1 = "INE000X07011"
LOAN = "Press Release Rating Action Total Bank Loan Facilities Rated Rs. 70.00 Crore Regulator^ Long Term Rating IVR BBB+/ Stable {} RBI "
NCD = "Instrument Amount (Rs. crore) Ratings Rating Action Regulator^ {} Total 80.00 (Rupees Eighty Crore Only) Refer Annexures"


def test_a_release_is_read_for_its_debentures():
    row = "Non-Convertible Debentures (NCDs) 80.00 IVR BBB+/ Stable Rating Reaffirmed SEBI Proposed NCDs 0.00 Withdrawn^ Rating Withdrawn SEBI"
    line, g = infomerics.headline(LOAN.format("(Withdrawn) (Rating Reaffirmed and simultaneously withdrawn)") + NCD.format(row))
    assert line == "NCDs IVR BBB+/ Stable (Rating Reaffirmed)" and g[0] == "BBB+" and not derive._WITHDRAWN.search(line)
    line, _ = infomerics.headline(LOAN.format("(Rating Reaffirmed)") + NCD.format("NCDs 0.00 IVR BBB+/ Stable (Withdrawn) Rating Withdrawn SEBI"))
    assert derive._WITHDRAWN.search(line)
    line, _ = infomerics.headline(LOAN.format("(Withdrawn)"))                  # the loans alone say nothing of the bonds
    assert line.startswith("bank loans") and not derive._WITHDRAWN.search(line)
    two = "NCDs 10.00 IVR A-/Stable Rating Assigned SEBI Subordinated NCDs 5.00 IVR BBB+/Stable Rating Assigned SEBI"
    assert infomerics.headline(LOAN.format("") + NCD.format(two))[1][0] == "BBB+"


@pytest.mark.parametrize("text,want", [
    ("The issuer has made timely interest payments.", True), ("The issuer has not made timely interest payments.", False),
    ("The issuer hasn't made timely payments", False), ("Failed to make timely payments", False),
    ("Timely payments except in FY24", False), ("Payments were timely, with one delay", False), ("Delayed", False), ("", None)])
def test_payment_record(text, want):
    assert timely(text) is want


@pytest.mark.parametrize("text,want", [("CRISIL A1+", None), ("[ICRA]A4", None), ("IVR A 2", None), ("A (Stable)/A1", "A"),
                                       ("[ICRA]A- (Stable)", "A-"), ("CARE A; Stable", "A"), ("AA+", "AA+")])
def test_a_short_term_rating_is_not_a_grade(text, want):
    assert grades.parse(text)[0] == want


def test_two_grades_side_by_side_take_the_weaker():
    r = lambda g, first: dict(isin=I1, agency="CARE", source="SMEST", grade=g, outlook="", watch="",  # noqa: E731
                              rating_date="2026-05-01", first_seen=first, last_seen="2026-12-26")
    for rows in ([r("A-", "2026-12-20"), r("BBB", "2026-12-01")], [r("BBB", "2026-12-01"), r("A-", "2026-12-20")]):
        assert derive.effective(rows)[I1]["grade"] == "BBB"


def test_the_defaulted_flag_counts_on_any_row():
    head = "ISIN\tCOMPANY\tCOUPON_RATE\tFREQUENCY_OF_THE_INTEREST_PAYMENT\tDATE_OF_ALLOTMENT\tREDEMPTION\tDEFAULTED_IN_REDEMPTION\n"
    rows = "".join(f"{I1}\tSAMPLE\t10\tMonthly\t01-01-2025\t01-01-2028\t{f}\n" for f in ("No", "Yes"))
    assert nsdl.parse_rows((head + rows).encode(), {I1})[I1]["terms"]["defaulted"] == 1


def test_a_document_read_again_replaces_its_first_reading(intel_db):  # noqa: F811
    kw = dict(agency="IVR", issuer="Sample Finance Limited", action_date="2026-12-15", link="https://x/1.pdf",
              matched_issuer="SAMPLE FINANCE")
    assert store.put_action(intel_db, title="Sample: IVR BBB (Withdrawn)", **kw)
    store.put_event(intel_db, kind="action", detail="old", issuer="SAMPLE FINANCE", ref="https://x/1.pdf")
    assert store.put_action(intel_db, title="Sample: NCDs IVR BBB", **kw) and not store.put_action(intel_db, title="Sample: NCDs IVR BBB", **kw)
    assert [r[0] for r in intel_db.execute("SELECT title FROM rating_action")] == ["Sample: NCDs IVR BBB"]
    assert intel_db.execute("SELECT COUNT(*) FROM event").fetchone()[0] == 0


def test_a_renamed_issuer_keeps_its_actions(intel_db):  # noqa: F811
    store.put_action(intel_db, agency="IVR", issuer="Sample Finance Limited", action_date="2026-12-15", title="x (Withdrawn)",
                     matched_issuer="SAMPEL FINANCE")
    run._rematch_actions(intel_db, [{"issuer": "SAMPLE FINANCE", "legal": "Sample Finance Limited", "isins": [I1]}])
    assert derive.withdrawals(intel_db.execute("SELECT * FROM rating_action")) == {("SAMPLE FINANCE", "IVR"): "2026-12-15"}


def test_feeds_are_read_back_to_the_last_good_read(intel_db):  # noqa: F811
    assert run._lookback(intel_db, "CRISIL", 10) == 10
    for days, want in ((1, 10), (20, 23), (400, 90)):
        intel_db.execute("INSERT OR REPLACE INTO source_status (source, last_ok) VALUES ('CRISIL', ?)",
                         ((date.today() - timedelta(days=days)).isoformat() + "T01:00:00+00:00",))
        assert run._lookback(intel_db, "CRISIL", 10) == want


def test_an_out_of_stock_price_comes_last_and_says_so(intel_db):  # noqa: F811
    from core import intel
    day = lambda n: (date.today() - timedelta(days=n)).isoformat()  # noqa: E731
    put = lambda isin, src, n, kind, px, stock=None: store.put_price(  # noqa: E731
        intel_db, isin=isin, source=src, price_date=day(n), kind=kind, clean_price=px, stock=stock)
    put(I1, "GoldenPi", 0, "quote", 99.0, 0.0), put(I1, "SMEST", 20, "history", 102.0)
    put("INE222Z07011", "GoldenPi", 0, "quote", 99.0, 0.0), put("INE222Z07011", "SMEST", 60, "history", 102.0)
    intel_db.commit()
    df = pd.DataFrame({"issuer": ["A", "B"], "isin": [I1, "INE222Z07011"], "account": ["X", "X"],
                       "position_face_value": [1e5, 1e5], "cost_basis": [1e5, 1e5], "accrued_interest": [0.0, 0.0]})
    priced, _ = intel.market_value(df)
    assert priced["price"].tolist() == [102.0, 99.0] and priced["source"].tolist() == ["SMEST recorded", "GoldenPi out of stock"]


def test_a_source_left_behind_is_named_and_a_lifted_default_is_not(intel_db):  # noqa: F811
    from core import intel
    now = datetime.now(timezone.utc)
    iso = lambda h: (now - timedelta(hours=h)).isoformat()  # noqa: E731
    intel_db.execute("INSERT INTO run (started, finished, status) VALUES (?,?,'ok')", (iso(1), iso(1)))
    intel_db.executemany("INSERT INTO source_status (source, last_ok) VALUES (?,?)", [("NSDL", iso(1)), ("SMEST market", iso(50))])
    store.put_event(intel_db, kind="default", isin=I1, issuer="SAMPLE", detail="flagged once", source="NSDL")
    intel_db.execute("INSERT INTO instrument (isin, defaulted, file_date) VALUES (?, 0, '2026-12-23')", (I1,))
    intel_db.commit()
    got = intel.notices(pd.DataFrame({"isin": [I1], "issuer": ["SAMPLE"]}))
    assert [n["title"] for n in got] == ["A source is not refreshed"]
    assert "SMEST market" in got[0]["body"] and "Pick" in got[0]["body"] and "NSDL" not in got[0]["body"]


# ── the bond forms ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("table", ["security_metadata", "bond_terms", "redemption_schedule", "face_steps"])
def test_a_bond_is_added_whole_or_not_at_all(book, apptest, table):  # noqa: F811
    import core.db
    isin = _valid("INE999J0701")
    count = lambda t: int(core.db.db_query(f"SELECT COUNT(*) AS n FROM {t}")["n"].iloc[0])  # noqa: E731
    tables = ("securities", "security_metadata", "bond_terms", "redemption_schedule", "face_steps")
    at = apptest().run()
    was = [count(t) for t in tables]

    def add():
        _goto(at, "add-security")
        by = lambda xs, label: next(x for x in xs if x.label == label)  # noqa: E731
        by(at.text_input, "Issuer Name").input("Juniper Finance")
        by(at.text_input, "ISIN").input(isin)
        by(at.date_input, "Maturity Date").set_value(date.today() + timedelta(days=400))
        by(at.date_input, "Issue Date").set_value(date.today() - timedelta(days=400))
        by(at.number_input, "Coupon Rate (%)").set_value(10.0)
        by(at.number_input, "Face Value at Issue (per bond)").set_value(1000.0)
        day = by(at.selectbox, "Interest paid on")
        day.select(day.options[-1])
        at.text_area(key="add_sched_lines").input(f"{date.today() - timedelta(days=100)}, 400\n{date.today() + timedelta(days=100)}, 600")
        by(at.button, "Add security").click().run()

    with sqlite3.connect(core.db.DB_FILE) as c:
        c.execute(f"CREATE TRIGGER boom BEFORE INSERT ON {table} BEGIN SELECT RAISE(ABORT, 'disk trouble'); END")
    add()
    assert "The database did not take it, so nothing was changed" in _md(at) and [count(t) for t in tables] == was
    with sqlite3.connect(core.db.DB_FILE) as c:
        c.execute("DROP TRIGGER boom")
    add()
    assert [count(t) for t in tables] == [n + k for n, k in zip(was, (1, 1, 1, 2, 1))]
    assert core.db.db_query("SELECT face_value FROM securities WHERE isin=?", (isin,))["face_value"].tolist() == [600.0]


def test_a_group_joins_the_one_it_matches(book):  # noqa: F811
    from core.extras import extras_init, issuer_groups, set_issuer_group
    extras_init()
    set_issuer_group("ONE", "Harbour Group")
    set_issuer_group("TWO", " harbour  group ")
    assert set(issuer_groups().values()) == {"Harbour Group"}
    set_issuer_group("TWO", "")
    set_issuer_group("ONE", "HARBOUR GROUP")                    # its only member may still respell it
    assert issuer_groups() == {"ONE": "HARBOUR GROUP"}
