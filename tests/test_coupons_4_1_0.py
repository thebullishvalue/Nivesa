"""4.1.0: tick, then say what happened. The sign-off, the credit date, the tax and the unreceived kept apart."""
from contextlib import closing
from datetime import date, timedelta

import pytest

from tests.test_app import _goto, _md, apptest  # noqa: F401
from tests.test_audit_fixes import book  # noqa: F401

T = date.today()


@pytest.fixture
def open_book(book):  # noqa: F811
    from core.coupons import set_tracking_from
    from core.extras import extras_init
    extras_init()
    set_tracking_from(T - timedelta(days=200))
    return book


def _row(r):
    return (r["bond_id"], r["account"], r["due_date"])


def _one(status="late"):
    from core.coupons import coupon_status
    cs = coupon_status()
    return cs[cs["status"] == status].sort_values("amount").iloc[-1]


def _state(key):
    from core.coupons import coupon_status
    cs = coupon_status()
    return cs[[k == key for k in zip(cs["bond_id"], cs["account"], cs["due_date"])]].iloc[0]


def _is_row(c) -> bool:
    """A coupon's row: seven cells, the last of them an amount (the heading has eight)."""
    return c.label.count("`") == 14


def _btn(at, label):
    return next(b for b in at.button if b.label == label)


def test_a_bank_credit_is_read_as_the_interest_before_tax():
    from core.coupons import gross_interest
    assert gross_interest(4520.55, 4068.50) == 4520.55              # less 10%
    assert gross_interest(4520.55, 4069.00) == 4520.55              # the TDS rounded to a rupee
    assert gross_interest(4520.55, 4520.55) == 4520.55              # no TDS
    assert gross_interest(4520.55, 2000.0, 222.22) == 2222.22       # a part payment, its TDS given
    assert gross_interest(4520.55, 4000.0, 0) == 4000.0
    with pytest.raises(ValueError):
        gross_interest(4520.55, 4000.0)                             # not guessed at


def test_a_net_credit_leaves_the_tax_report_alone(open_book):
    from core.coupons import after_tds, confirm_coupons, gross_interest
    from core.tax import fy_start, interest_rows
    r = _one()
    fy = fy_start(r["due_date"])
    before = interest_rows(fy)["amount"].sum()
    net = after_tds(r["amount"])
    confirm_coupons([(*_row(r), gross_interest(r["amount"], net), None, net)])
    assert interest_rows(fy)["amount"].sum() == pytest.approx(before, abs=0.02)
    got = _state(_row(r))
    assert got["received_amount"] == pytest.approx(r["amount"]) and got["credited"] == pytest.approx(net)


def test_the_sign_off_is_not_the_credit_date(open_book):
    from core.coupons import confirm_coupons
    r = _one()
    confirm_coupons([(*_row(r), r["amount"], None)])
    got = _state(_row(r))
    assert got["received_date"] is None and got["confirmed_at"][:4] == str(T.year)


def test_a_credit_date_must_be_possible():
    from core.coupons import credit_date_error
    due = date(2026, 11, 15)
    now = date(2026, 12, 25)
    assert credit_date_error(due, None, now) is None
    assert credit_date_error(due, date(2026, 11, 13), now) is None       # the last one, before a holiday
    assert "before the coupon was due" in credit_date_error(due, date(2026, 10, 1), now)
    assert "after today" in credit_date_error(due, date(2026, 12, 26), now)


def test_a_coupon_not_received_is_watched_until_it_comes(open_book):
    from core.book import get_positions_dataframe
    from core.coupons import confirm_coupons, coupon_misses, late_coupon_notices, mark_missing
    from core.views import watch_reasons
    df, _t = get_positions_dataframe()
    held = set(df["bond_id"])
    from core.coupons import coupon_status
    cs = coupon_status()
    r = cs[(cs["status"] == "late") & cs["bond_id"].isin(held)].iloc[-1]
    assert mark_missing([_row(r)]) == 1 and mark_missing([_row(r)]) == 0
    assert _state(_row(r))["status"] == "missing"
    assert any("not received" in x for x in watch_reasons(df)[r["bond_id"]])
    assert [n["kind"] for n in late_coupon_notices() if n["title"] == "Coupons not received"] == ["danger"]
    confirm_coupons([(*_row(r), r["amount"], None)])
    assert _state(_row(r))["status"] == "received" and coupon_misses().empty


def test_a_confirmation_follows_a_corrected_date_and_never_a_neighbour():
    import pandas as pd

    from core.coupons import match_records
    rec = pd.DataFrame([("b", "A", date(2026, 11, 15)), ("b", "A", date(2026, 10, 15))],
                       columns=["bond_id", "account", "due_date"])
    moved = [("b", "A", date(2026, 10, 20)), ("b", "A", date(2026, 11, 20)), ("b", "A", date(2026, 12, 20)),
             ("b", "B", date(2026, 11, 15))]
    assert match_records(moved, rec) == {moved[0]: 1, moved[1]: 0}


def test_a_corrected_interest_day_keeps_the_confirmation(open_book):
    import core.db
    from core.coupons import confirm_coupons, coupon_status, unmatched_receipts
    r = _one()
    confirm_coupons([(*_row(r), r["amount"], None)])
    day = r["due_date"].day
    with closing(core.db._connect()) as conn, conn:
        conn.execute("INSERT INTO bond_terms (bond_id, coupon_day) VALUES (?,?) ON CONFLICT (bond_id) DO UPDATE SET "
                     "coupon_day=excluded.coupon_day", (r["bond_id"], day + 3 if day < 20 else day - 3))
    cs = coupon_status()
    assert (cs["status"] == "received").sum() == 1 and unmatched_receipts().empty


def test_a_confirmation_without_its_purchase_is_shown(open_book, apptest):  # noqa: F811
    import core.db
    from core.coupons import confirm_coupons, unmatched_receipts
    r = _one()
    confirm_coupons([(*_row(r), r["amount"], None)])
    with closing(core.db._connect()) as conn, conn:
        conn.execute("DELETE FROM transactions WHERE bond_id=? AND account=?", _row(r)[:2])
    assert len(unmatched_receipts()) == 1
    at = apptest().run()
    _goto(at, "coupons")
    assert not at.exception and "Confirmed, but no longer in the projection" in _md(at)
    box = next(s for s in at.selectbox if s.label == "Undo a Confirmation")
    box.select(box.options[0])
    _btn(at, "Remove confirmation").click().run()
    assert unmatched_receipts().empty


def test_an_older_book_keeps_its_confirmations(open_book):
    import core.db
    from core.audit import audit_entries, audit_init
    from core.extras import coupon_receipts, extras_init
    r = _one()
    with closing(core.db._connect()) as conn, conn:
        conn.execute("DROP TABLE coupon_receipts")
        conn.execute("CREATE TABLE coupon_receipts (receipt_id INTEGER PRIMARY KEY AUTOINCREMENT, bond_id TEXT NOT NULL, "
                     "account TEXT NOT NULL, due_date TEXT NOT NULL, amount REAL NOT NULL, received_date TEXT NOT NULL, "
                     "notes TEXT, UNIQUE (bond_id, account, due_date))")
        conn.execute("INSERT INTO coupon_receipts VALUES (7,?,?,?,10,'2026-10-16',NULL)",
                     (r["bond_id"], r["account"], r["due_date"].isoformat()))
    assert extras_init() and extras_init() and audit_init()
    rc = coupon_receipts()
    assert list(rc["receipt_id"]) == [7] and rc["received_date"].iloc[0] == date(2026, 10, 16)
    assert rc["confirmed_at"].isna().all()
    from core.coupons import unconfirm
    unconfirm([7])
    assert audit_entries(1)["table_name"].iloc[0] == "coupon_receipts"


def test_ticks_then_what_happened(open_book, apptest):  # noqa: F811
    from core.coupons import coupon_status
    at = apptest().run()
    _goto(at, "coupons")
    rows = [c for c in at.checkbox if _is_row(c)]
    rows[0].check().run()
    rows = [c for c in at.checkbox if _is_row(c)]
    rows[1].check().run()
    assert "2 coupons ticked" in _md(at) and not at.date_input[0].label.startswith("Credited")
    _btn(at, "Did not come").click().run()
    assert not at.exception and "2 coupons marked as not received" in _md(at)
    assert (coupon_status()["status"] == "missing").sum() == 2
    at = apptest().run()
    _goto(at, "coupons")
    assert sum("**`Not received`**" in c.label for c in at.checkbox) == 2
    next(c for c in at.checkbox if _is_row(c)).check().run()
    _btn(at, "Put back to check").click().run()
    assert (coupon_status()["status"] == "missing").sum() == 1


def test_a_group_box_follows_its_coupons(open_book, apptest):  # noqa: F811
    at = apptest().run()
    _goto(at, "coupons")

    def master():
        return next(c for c in at.checkbox if "`Tick all " in c.label)
    n = int(master().label.split("Tick all ")[1].rstrip("`"))
    master().check().run()
    assert f"{n} coupons ticked" in _md(at)
    next(c for c in at.checkbox if _is_row(c)).uncheck().run()
    assert f"{n - 1} coupons ticked" in _md(at) and not master().value


def test_one_coupon_at_another_amount(open_book, apptest):  # noqa: F811
    from core.coupons import coupon_status
    at = apptest().run()
    _goto(at, "coupons")
    next(c for c in at.checkbox if _is_row(c)).check().run()
    next(c for c in at.checkbox if c.label.startswith("It came at")).check().run()
    next(x for x in at.number_input if x.label.startswith("Bank Credit")).set_value(1.0).run()
    _btn(at, "Confirm 1 coupon received").click().run()
    assert "Enter the TDS deducted" in _md(at) and not (coupon_status()["status"] == "received").any()
    assert "1 coupon ticked" in _md(at)                              # the tick is kept
    next(x for x in at.number_input if x.label.startswith("TDS")).set_value(0.5).run()
    _btn(at, "Confirm 1 coupon received").click().run()
    cs = coupon_status()
    got = cs[cs["status"] == "received"].iloc[0]
    assert not at.exception and got["received_amount"] == 1.5 and got["credited"] == 1.0
    assert "1 differs from the projection" in _md(at)


def test_a_coupon_still_in_its_grace_days_has_not_failed_to_come(open_book, apptest):  # noqa: F811
    from core.coupons import coupon_status, mark_missing  # noqa: F401
    import core.coupons as cp
    cs = coupon_status()
    if not (cs["status"] == "due").any():
        pytest.skip("no coupon of the sample book is inside its grace days today")
    at = apptest().run()
    _goto(at, "coupons")
    [c for c in at.checkbox if _is_row(c)][-1].check().run()
    _btn(at, "Did not come").click().run()
    assert "may still come" in _md(at) and cp.coupon_misses().empty


def test_a_whole_save_is_undone_at_once(open_book, apptest):  # noqa: F811
    from core.coupons import confirm_coupons, coupon_status
    cs = coupon_status().head(3)
    confirm_coupons([(*_row(r), r["amount"], None) for _, r in cs.iterrows()])
    at = apptest().run()
    _goto(at, "coupons")
    box = next(s for s in at.selectbox if s.label == "Undo a Confirmation")
    assert box.options[0].startswith("All 3 confirmed on ")
    box.select(box.options[0])
    _btn(at, "Remove confirmation").click().run()
    assert "3 confirmations removed" in _md(at) and not (coupon_status()["status"] == "received").any()
