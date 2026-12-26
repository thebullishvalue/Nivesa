"""4.2.0: what each page's controls say, against what they do. Every case was reproduced on the sample book first."""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pandas as pd
import pytest

import core.db
import fixture_book
from core import coupons as cp
from core import policy
from core.extras import extras_init, issuer_groups, set_issuer_group
from core.schedule import replace_schedule, units_on
from tests.test_app import _goto, apptest  # noqa: F401
from tests.test_audit_fixes import _md, _valid, book  # noqa: F401

ALDER = "b0000001-0000-4000-8000-000000000001"
CEDAR = "b0000003-0000-4000-8000-000000000003"        # Manthan 10, Hemang 6; face 1000, now 800
CED_ISIN = "INE000C01013"
D = date


@pytest.fixture(autouse=True)
def _tables(book):                                    # noqa: F811
    extras_init()


def _q(sql, *p):
    return core.db.db_query(sql, p)


def _face(b=CEDAR) -> float:
    return float(_q("SELECT face_value f FROM securities WHERE bond_id=?", b).f[0])


def _repaid(day="2026-09-01") -> pd.DataFrame:
    return _q("SELECT account, trade_date, price, owns_face_adj o, transaction_id tid FROM transactions WHERE bond_id=? "
              "AND transaction_type='Principal_Repayment' AND trade_date>=? ORDER BY trade_date, account", CEDAR, day)


def _page(apptest, url):                              # noqa: F811
    at = apptest().run()
    _goto(at, url)
    return at


def _by(items, label):
    return next(x for x in items if x.label == label)


def _start(apptest, typ, acct, day, isin=CED_ISIN):   # noqa: F811
    at = _page(apptest, "record-transaction")
    box = _by(at.selectbox, "Select Security")
    box.select(next(o for o in box.options if isin in o)).run()
    _by(at.selectbox, "Transaction Type").select(typ).run()
    _by(at.selectbox, "Account").select(acct).run()
    _by(at.date_input, "Date").set_value(day).run()
    return at


def _repay(apptest, acct, day, amount, tick=None):    # noqa: F811
    at = _start(apptest, "Principal_Repayment", acct, day)
    _by(at.number_input, "Total Amount").set_value(amount).run()
    if tick:
        next(c for c in at.checkbox if c.label.startswith(tick)).check()
    _by(at.button, "Record transaction").click().run()
    assert not at.exception, [e.message for e in at.exception]
    return _md(at)


# ── repayments ───────────────────────────────────────────────────────────────
def test_one_instalment_credited_a_day_apart_steps_the_face_down_once(apptest):   # noqa: F811
    _repay(apptest, "MANTHAN", D(2026, 9, 10), 1000.0)
    _repay(apptest, "HEMANG", D(2026, 9, 11), 600.0)
    assert len(_repaid()) == 2 and _face() == 700.0


def test_the_last_instalment_can_be_recorded_for_both_accounts_a_day_apart(apptest):   # noqa: F811
    """The face is zero after the first account's entry; the second must not be refused as above the outstanding face."""
    replace_schedule(CEDAR, [(D(2026, 9, 10), 800.0)])
    _repay(apptest, "MANTHAN", D(2026, 9, 10), 8000.0)
    _repay(apptest, "HEMANG", D(2026, 9, 11), 4800.0)
    assert len(_repaid()) == 2 and _face() == 0.0


def test_the_next_instalment_soon_after_is_a_new_step(apptest):   # noqa: F811
    _repay(apptest, "MANTHAN", D(2026, 9, 10), 1000.0)
    _repay(apptest, "HEMANG", D(2026, 9, 11), 600.0)
    _repay(apptest, "MANTHAN", D(2026, 9, 25), 1000.0, tick="This is another repayment")
    assert _face() == 600.0


def test_deleting_the_entry_that_made_the_step_hands_it_to_the_other_account(apptest):   # noqa: F811
    from contextlib import closing
    _repay(apptest, "MANTHAN", D(2026, 9, 10), 1000.0)
    _repay(apptest, "HEMANG", D(2026, 9, 11), 600.0)
    first, second = _repaid().itertuples()
    assert (first.o, second.o) == (1, 0)
    for row, want in ((first, 700.0), (second, 800.0)):       # one share left: still repaid; none left: not
        with closing(core.db._connect()) as c, c:
            core.db.release_repayment_step(c.cursor(), CEDAR, row.trade_date, row.tid, row.price)
            c.execute("DELETE FROM transactions WHERE transaction_id=?", (row.tid,))
        assert _face() == want


def test_a_repayment_moved_a_day_and_back_leaves_the_face_alone(apptest):   # noqa: F811
    tid = "c0000008-0000-4000-8000-000000000008"
    for day in (D(2025, 6, 9), D(2025, 6, 10)):
        at = _page(apptest, "edit-transaction")
        box = _by(at.selectbox, "Select Transaction")
        box.select(next(o for o in box.options if tid[:8] in str(o))).run()
        _by(at.date_input, "Date").set_value(day)
        _by(at.button, "Update transaction").click().run()
        assert "Transaction updated!" in _md(at) and _face() == 800.0
        assert _q("SELECT trade_date d FROM transactions WHERE transaction_id=?", tid).d[0] == day.isoformat()


def test_a_repayment_after_a_later_sale_uses_the_bonds_held_then(apptest):   # noqa: F811
    at = _start(apptest, "Sell", "MANTHAN", D(2026, 11, 1))
    _by(at.number_input, "Units").set_value(5)
    _by(at.number_input, "Price").set_value(800.0).run()
    _by(at.button, "Record transaction").click().run()
    assert units_on(CEDAR, "MANTHAN", D(2026, 9, 10)) == 10 and units_on(CEDAR, "MANTHAN", D(2026, 11, 2)) == 5
    _repay(apptest, "MANTHAN", D(2026, 9, 10), 1000.0)
    assert _repaid().price.tolist() == [100.0] and _face() == 700.0


def test_a_credit_with_interest_in_it_is_questioned(apptest):   # noqa: F811
    replace_schedule(CEDAR, [(D(2026, 9, 10), 100.0)])
    assert "not the expected principal" in _repay(apptest, "MANTHAN", D(2026, 9, 10), 1066.0)
    assert _repaid().empty and _face() == 800.0
    _repay(apptest, "MANTHAN", D(2026, 9, 10), 1066.0, tick="The principal alone")
    assert len(_repaid()) == 1


def test_the_same_repayment_twice_is_refused(apptest):   # noqa: F811
    _repay(apptest, "MANTHAN", D(2026, 9, 10), 1000.0)
    assert "already has a repayment of this bond" in _repay(apptest, "MANTHAN", D(2026, 9, 10), 1000.0)
    assert "looks already recorded" in _repay(apptest, "MANTHAN", D(2026, 9, 12), 1000.0)
    assert len(_repaid()) == 1 and _face() == 700.0


def test_only_the_ticked_repayments_are_recorded(apptest):   # noqa: F811
    fixture_book.nothing_matured(core.db.DB_FILE)
    replace_schedule(CEDAR, [(D(2026, 9, 10), 100.0)])
    at = _page(apptest, "record-transaction")
    assert _by(at.button, "Record repayments").disabled
    next(c for c in at.checkbox if "HEMANG" in c.label).check().run()
    next(b for b in at.button if b.label == "Record 1 repayment").click().run()
    assert _repaid().account.tolist() == ["HEMANG"] and "1 repayment" in _md(at)
    at = _page(apptest, "record-transaction")               # the other is still waiting, with nothing ticked
    assert [c.value for c in at.checkbox if "MANTHAN" in c.label] == [False]


def test_no_account_is_chosen_for_you(apptest):   # noqa: F811
    at = _page(apptest, "record-transaction")
    box = _by(at.selectbox, "Select Security")
    box.select(box.options[0]).run()
    assert _by(at.selectbox, "Account").value is None
    assert not any(b.label == "Record transaction" for b in at.button)


# ── securities ───────────────────────────────────────────────────────────────
def test_a_bond_is_not_added_with_its_terms_left_alone(apptest):   # noqa: F811
    isin = _valid("INE999Z0703")
    at = _page(apptest, "add-security")
    _by(at.text_input, "Issuer Name").input("alder  finance")
    _by(at.text_input, "ISIN").input(isin)
    _by(at.button, "Add security").click().run()
    assert "Enter the maturity date" in _md(at)
    _by(at.date_input, "Maturity Date").set_value(D(2029, 3, 1))
    _by(at.button, "Add security").click().run()
    assert "Enter the coupon rate" in _md(at) and _q("SELECT 1 FROM securities WHERE isin=?", isin).empty
    next(n for n in at.number_input if n.label.startswith("Coupon")).set_value(0.0)
    _by(at.button, "Add security").click().run()
    assert _q("SELECT issuer FROM securities WHERE isin=?", isin).issuer.tolist() == ["Alder Finance"]   # as the book spells it


def _rename(apptest, everywhere):   # noqa: F811
    con = sqlite3.connect(core.db.DB_FILE)
    con.execute("INSERT INTO securities VALUES ('zz1','Cedar Housing','INE000C02012','2029-01-10','Monthly',0.1,1000)")
    con.commit(); con.close()
    set_issuer_group("Cedar Housing", "Forest")
    at = _page(apptest, "edit-security")
    box = _by(at.selectbox, "Select Security")
    box.select(next(o for o in box.options if CED_ISIN in o)).run()
    _by(at.text_input, "Issuer").input("Cedar Homes")
    if everywhere:
        next(c for c in at.checkbox if c.label.startswith("If renamed")).check()
    _by(at.button, "Update security").click().run()
    assert not at.exception
    return _md(at)


def test_a_rename_keeps_the_group_and_can_cover_every_bond(apptest):   # noqa: F811
    _rename(apptest, True)
    assert _q("SELECT 1 FROM securities WHERE issuer='Cedar Housing'").empty
    assert issuer_groups() == {"Cedar Homes": "Forest"}


def test_a_rename_of_one_bond_says_the_others_keep_the_old_name(apptest):   # noqa: F811
    assert "1 other bond is still under Cedar Housing" in _rename(apptest, False)
    assert issuer_groups() == {"Cedar Homes": "Forest", "Cedar Housing": "Forest"}


@pytest.mark.parametrize("url,label", (("ledger", "Search"), ("securities", "Search")))
def test_search_takes_an_isin_or_a_bracket(apptest, url, label):   # noqa: F811
    for text in (CED_ISIN.lower(), "(India)"):
        at = _page(apptest, url)
        next(t for t in at.text_input if t.placeholder == "An issuer name or an ISIN").input(text).run()
        assert not at.exception, [e.message for e in at.exception]


def test_matches():
    from ui.pages._analytics import matches
    df = pd.DataFrame({"issuer": ["Oak (India) Ltd", "Elm"], "isin": ["INE000A01011", "INE000E01015"]})
    assert [matches(df, t).tolist() for t in ("(india)", "e01015", "")] == [[True, False], [False, True], [True, True]]


# ── a rating fixed by hand ───────────────────────────────────────────────────
def test_an_override_older_than_the_agency_is_flagged(apptest, monkeypatch):   # noqa: F811
    import core.extras as ex
    import core.intel as intel
    live = {CED_ISIN: {"grade": "BB", "agency": "CRISIL", "source": "SMEST", "rating_date": "2026-11-20", "agencies": {}}}
    monkeypatch.setattr(intel, "live_ratings", lambda *a, **k: live)
    monkeypatch.setattr(intel, "available", lambda: True)
    held = pd.DataFrame([{"bond_id": CEDAR, "isin": CED_ISIN, "issuer": "Cedar Housing", "credit_rating": "A",
                          "maturity_date": "2028-12-10"}])
    for set_on, n in (("2026-01-05", 1), ("2026-11-21", 0)):
        monkeypatch.setattr(ex, "rating_overrides", lambda s=set_on: {CEDAR: {"grade": "A", "set_on": s}})
        assert len(intel.outdated_overrides(held)) == n
        assert any("fixed by hand" in r for r in intel.watch_reasons(held).get(CEDAR, [])) == bool(n)
    monkeypatch.setattr(ex, "rating_overrides", lambda: {CEDAR: {"grade": "BB", "set_on": "2026-01-05"}})
    assert intel.outdated_overrides(held) == {}                # they agree: nothing to look at
    monkeypatch.setattr(ex, "rating_overrides", lambda: {"gone": {"grade": "A", "set_on": "2020-01-05"}})
    assert intel.outdated_overrides(held) == {}                # a bond no longer held is not counted


# ── a coupon marked as not received ──────────────────────────────────────────
def test_not_received_is_not_money_received_but_still_taxed():
    import streamlit as st
    from core.tax import fy_summary
    from core.book import get_positions_dataframe
    from ui.book import paid_cashflows
    today = D.today()
    cp.set_tracking_from(today - timedelta(days=100))
    r = cp.coupon_status().query("status == 'late'").iloc[0]
    due = pd.Timestamp(r.due_date)
    fy = due.year - (due.month < 4)
    before = fy_summary(fy, get_positions_dataframe()[0])["by_account"]["interest"].sum()
    cp.mark_missing([(r.bond_id, r.account, r.due_date)])
    st.cache_data.clear()
    pc = paid_cashflows()
    assert pc.loc[pc["missing"], "coupon"].sum() == pytest.approx(r.amount, abs=0.02)
    s = fy_summary(fy, get_positions_dataframe()[0])["by_account"]
    assert s["interest"].sum() == pytest.approx(before) and s["not_received"].sum() == pytest.approx(r.amount, abs=0.02)


# ── a statement under the wrong account ──────────────────────────────────────
def test_a_statement_filed_under_the_wrong_account_is_noticed():
    from core.statements import statement_owner
    rows = pd.DataFrame({"isin": ["INE000A01011"] * 2, "date": [D(2026, 9, 15), D(2027, 9, 15)], "kind": "interest",
                         "amount": 172.6, "units": 20.0})
    assert statement_owner(rows, "HEMANG") == "REKHA" and statement_owner(rows, "REKHA") is None
    assert statement_owner(rows.assign(units=99.0), "HEMANG") is None              # fits nobody: nothing to say


# ── policy numbers ───────────────────────────────────────────────────────────
def test_a_table_changes_only_the_entries_given():
    p = policy.params({"issuer_limit": {"BBB-": 2}})
    assert p["issuer_limit"] == {**policy.DEFAULTS["issuer_limit"], "BBB-": 2}
    assert policy.params_problem({}) is None and policy.params_problem(policy.DEFAULTS) is None


@pytest.mark.parametrize("bad", ({"price_min": 105}, {"family_floor": -5}, {"buckets": [[24, 12]]}, {"step": 0},
                                 {"issuer_limit": {"BBB-": "x"}}, {"issuer_limit": {"ZZ": 3}}, {"min_rating": "good"},
                                 {"weights": {"issuer": 4}}, {"buckets": [[12, 24], [20, 30]]}))
def test_numbers_that_cannot_work_are_refused(bad):
    assert policy.params_problem(bad)


def test_back_to_policy_md_asks_first(apptest):   # noqa: F811
    from core.extras import set_setting, setting
    set_setting("policy", '{"family_floor": 11.4}')
    at = _page(apptest, "policy")
    _by(at.button, "Back to POLICY.md").click().run()
    assert "11.4" in (setting("policy") or "") and "Tick the box" in _md(at)
    next(c for c in at.checkbox if c.label.startswith("Drop the")).check()
    _by(at.button, "Back to POLICY.md").click().run()
    assert "11.4" not in (setting("policy") or "") and not at.exception
