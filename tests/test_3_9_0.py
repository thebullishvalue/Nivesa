"""
3.9.0: the findings of a from-scratch run of the app as its user — a bond bought after an instalment no
account held, a matured bullet bond missing from the repayments due, the same deal entered twice, a delete
in one click, and coupons before tracking confirmed on import.
"""
from __future__ import annotations

import datetime as _dt
import sqlite3

import pandas as pd
import pytest

import core.db
from core import schedule as sch
from test_app import _goto, apptest  # noqa: F401
from test_audit_fixes import ALDER, _md, _valid, book  # noqa: F401

D = _dt.date
TODAY = D.today()
ECHO = "echo-3-9-0"
FOX = _valid("INE0FOXT001")


def _add_echo(db, *, issue_face=200000.0, maturity=None, instalments=None):
    """A bond repaying half its face a year ago and half at maturity, held by nobody yet."""
    maturity = maturity or TODAY + _dt.timedelta(days=400)
    first = TODAY - _dt.timedelta(days=365)
    con = sqlite3.connect(db)
    con.execute("INSERT INTO securities VALUES (?,?,?,?,?,?,?)",
                (ECHO, "Echo Capital", "INE0ECHO0013", maturity.isoformat(), "Quarterly", 0.10, issue_face))
    con.execute("INSERT INTO security_metadata (bond_id, issue_date, day_count) VALUES (?,?,?)",
                (ECHO, (first - _dt.timedelta(days=365)).isoformat(), "Actual/Actual"))
    for d, a in instalments or [(first, issue_face / 2), (maturity, issue_face / 2)]:
        con.execute("INSERT INTO redemption_schedule (bond_id, due_date, principal_per_unit, source) "
                    "VALUES (?,?,?,'test')", (ECHO, d.isoformat(), a))
    con.commit()
    con.close()
    return first


def _face(bid=ECHO) -> float:
    return float(core.db.db_query("SELECT face_value FROM securities WHERE bond_id=?", (bid,))["face_value"].iloc[0])


def test_an_instalment_nobody_held_steps_the_face_down(book):
    """The audit's "Echo": added at its issue face with half already repaid, then bought. Before 3.9.0
    the face stayed at the issue face — twice the coupons and principal, a 70% yield to cost."""
    from core.extras import extras_init
    extras_init()
    first = _add_echo(book)
    from contextlib import closing
    with closing(core.db._connect()) as conn, conn:
        rows = sch.unheld_instalments(conn, ECHO, after=None)
        assert rows == [(ECHO, first, 100000.0)]
        assert sch.apply_face_steps(conn.cursor(), rows) == 100000.0
    assert _face() == 100000.0
    assert sch.original_face(ECHO) == 200000.0            # the face at issue is still known
    with closing(core.db._connect()) as conn:
        assert sch.unheld_instalments(conn, ECHO, after=None) == []   # applied once
    assert sch.due_unrecorded().query("bond_id == @ECHO").empty    # nobody held it: nothing to record

    # bought today: positions carry the reduced face, and a sane yield
    con = sqlite3.connect(book)
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('echo-buy', ?, 'REKHA', ?, 'Buy', 2, 100000, 200000)",
                (ECHO, TODAY.isoformat()))
    con.commit()
    con.close()
    from core.book import get_positions_dataframe
    df = get_positions_dataframe()[0]
    p = df[df["bond_id"] == ECHO].iloc[0]
    assert p["position_face_value"] == pytest.approx(200000.0)
    assert 0.05 < p["yield_to_cost"] < 0.15


def test_a_holder_found_later_takes_the_step_over(book):
    """A purchase recorded back-dated before the instalment shows an account did hold the bond: its
    repayment, recorded from Repayments due, takes over the step instead of stepping the face down twice."""
    from core.extras import extras_init
    extras_init()
    first = _add_echo(book)
    from contextlib import closing
    with closing(core.db._connect()) as conn, conn:
        sch.apply_face_steps(conn.cursor(), sch.unheld_instalments(conn, ECHO, after=None))
    con = sqlite3.connect(book)
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('echo-old', ?, 'HEMANG', ?, 'Buy', 1, 200000, 200000)",
                (ECHO, (first - _dt.timedelta(days=60)).isoformat()))
    con.commit()
    con.close()
    due = sch.due_unrecorded().query("bond_id == @ECHO")
    assert list(due["account"]) == ["HEMANG"] and due["amount"].iloc[0] == 100000.0
    ok, _msg = sch.record_due(due)
    assert ok
    assert _face() == 100000.0                            # stepped once, not twice
    assert sch.face_steps().get(ECHO) is None             # the repayment owns the step now
    assert sch.original_face(ECHO) == 200000.0


def test_add_security_takes_the_face_at_issue(book, apptest):
    """Add Security asks for the face at issue and takes off the instalments already due (3.9.0: the
    form's face was ambiguous, and a schedule against today's face warned of a wrong remainder)."""
    from core.extras import extras_init
    extras_init()
    at = apptest().run()
    _goto(at, "add-security")
    first = TODAY - _dt.timedelta(days=180)
    mat = TODAY + _dt.timedelta(days=500)
    sets = {("text_input", "Issuer Name"): "Foxtrot Finance", ("text_input", "ISIN"): FOX,
            ("date_input", "Maturity Date"): mat, ("number_input", "Coupon Rate (%)"): 10.0,
            ("number_input", "Face Value at Issue (per bond)"): 100000.0,
            ("date_input", "Issue Date"): first - _dt.timedelta(days=200)}
    for (kind, label), v in sets.items():
        next(w for w in getattr(at, kind) if w.label == label).set_value(v)
    area = next(w for w in at.text_area if "instalment" in (w.label or "").lower() or "schedule" in (w.label or "").lower())
    area.set_value(f"{first.isoformat()}, 25000\n{mat.isoformat()}, 75000")
    next(b for b in at.button if b.label == "Add security").click().run()
    assert not at.exception, [e.message for e in at.exception]
    assert "the face per bond is now ₹75,000.00" in _md(at)
    bid = core.db.db_query("SELECT bond_id FROM securities WHERE isin=?", (FOX,))["bond_id"].iloc[0]
    assert _face(bid) == 75000.0
    assert "treated as repaid" not in _md(at)


def test_a_matured_bullet_bond_is_due(book):
    """3.9.0: a bullet bond past maturity, still held, with nothing recorded, is in the repayments due."""
    past = TODAY - _dt.timedelta(days=10)
    con = sqlite3.connect(book)
    con.execute("INSERT INTO securities VALUES ('golf', 'Golf Ltd', 'INE0GOLF0011', ?, 'Annual', 0.09, 1000)",
                (past.isoformat(),))
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('golf-buy', 'golf', 'MANTHAN', ?, 'Buy', 5, 1000, 5000)",
                ((past - _dt.timedelta(days=300)).isoformat(),))
    con.commit()
    con.close()
    due = sch.due_unrecorded().query("bond_id == 'golf'")
    assert len(due) == 1 and due["basis"].iloc[0] == "maturity" and due["amount"].iloc[0] == 5000.0
    assert sch.due_note("maturity", past, past) == "Redeemed at maturity"
    ok, _m = sch.record_due(due)
    assert ok and _face("golf") == 0.0
    assert sch.due_unrecorded().query("bond_id == 'golf'").empty


def _drop_replaced(at):
    """A save draws a new form (3.15.7). AppTest keeps the replaced form's widgets in its tree, where a browser
    drops them; their state is gone, so give them an empty value."""
    for w in at._tree:
        try:
            w.value
        except KeyError:
            w._value = None
        except Exception:  # noqa: BLE001 — not a widget
            pass


def _record(at, units, price, tick=False):
    _drop_replaced(at)
    next(w for w in at.number_input if w.label == "Units").set_value(units)
    next(w for w in at.number_input if w.label == "Price").set_value(price)
    at.run()
    if tick:
        [c for c in at.checkbox if c.label.startswith("This is a separate deal")][0].check()
    next(b for b in at.button if b.label == "Record transaction").click().run()
    return _md(at)


def test_the_same_deal_twice_asks_first(book, apptest):
    def form():                 # a new session each time: AppTest holds on to the fields a save has replaced
        at = apptest().run()
        _goto(at, "record-transaction")
        box = next(s for s in at.selectbox if s.label == "Select Security")
        box.select(next(o for o in box.options if "Alder" in o)).run()
        next(s for s in at.selectbox if s.label == "Account").select("REKHA").run()          # 4.2.0: none preselected
        next(d for d in at.date_input if d.label == "Date").set_value(TODAY - _dt.timedelta(days=3))
        return at.run()
    n = lambda: len(core.db.db_query("SELECT 1 FROM transactions WHERE bond_id=?", (ALDER,)))
    before = n()
    assert "Buy recorded" in _record(form(), 4, 1000.0)
    assert n() == before + 1
    at = form()
    assert "already recorded" in _record(at, 4, 1000.0)          # the double click
    assert n() == before + 1
    assert "Buy recorded" in _record(at, 4, 1000.0, tick=True)   # a real second deal
    assert n() == before + 2


def test_a_delete_asks_first(book, apptest):
    at = apptest().run()
    _goto(at, "edit-transaction")
    box = next(s for s in at.selectbox if s.label == "Select Transaction")
    box.select(box.options[0]).run()
    n = len(core.db.db_query("SELECT 1 FROM transactions"))
    next(b for b in at.button if b.label == "Delete transaction").click().run()
    assert "Delete this entry for good" in _md(at) and len(core.db.db_query("SELECT 1 FROM transactions")) == n


def test_a_statement_coupon_before_tracking_is_not_confirmed(book):
    from core.coupons import set_tracking_from
    from core.extras import extras_init
    from core.statements import reconcile
    extras_init()
    set_tracking_from(TODAY - _dt.timedelta(days=30))
    isin = core.db.db_query("SELECT isin FROM securities WHERE bond_id=?", (ALDER,))["isin"].iloc[0]
    rows = pd.DataFrame([{"date": TODAY - _dt.timedelta(days=200), "isin": isin, "kind": "interest",
                          "amount": 100.0, "units": 20}])
    rec = reconcile(rows, "REKHA")
    assert rec["status"].iloc[0] == "before tracking"


def test_a_table_with_history_scrolls_inside_its_frame():
    """3.9.0: the scroll area was taller than the frame, so the last rows were cut off with no scroll."""
    import ui.components as c
    seen = {}
    orig = c._components_html
    c._components_html = lambda html, height, scrolling=False: seen.update(html=html, height=height)
    try:
        df = pd.DataFrame({"date": pd.date_range("2026-01-01", periods=30), "v": range(30)})
        c.render_table_panel(df, "t-crop", past_rows=20, label_col="date")
    finally:
        c._components_html = orig
    import re
    mh = int(re.search(r"\.tt-scroll \{[^}]*max-height:(\d+)px", seen["html"]).group(1))
    assert mh == seen["height"]                  # 4.3.0: no inset under the panel's header any more


def test_deleting_the_repayment_that_took_a_step_puts_the_step_back(book, apptest):
    """3.9.0: a repayment that took over an unheld instalment's step, then deleted with its back-dated
    purchase, left the face up. With no account holding the bond that day, the step comes back."""
    from contextlib import closing
    from core.extras import extras_init
    extras_init()
    first = _add_echo(book)
    with closing(core.db._connect()) as conn, conn:
        sch.apply_face_steps(conn.cursor(), sch.unheld_instalments(conn, ECHO, after=None))
    con = sqlite3.connect(book)
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('echo-old', ?, 'HEMANG', ?, 'Buy', 1, 200000, 200000)",
                (ECHO, (first - _dt.timedelta(days=60)).isoformat()))
    con.commit()
    con.close()
    assert sch.record_due(sch.due_unrecorded().query("bond_id == @ECHO"))[0]
    assert _face() == 100000.0 and sch.face_steps().get(ECHO) is None

    def delete(kind):
        at = apptest().run()
        _goto(at, "edit-transaction")
        box = next(s for s in at.selectbox if s.label == "Select Transaction")
        box.select(next(o for o in box.options if "Echo" in o and kind in o)).run()
        next(c for c in at.checkbox if c.label == "Delete this entry for good").check()
        next(b for b in at.button if b.label == "Delete transaction").click().run()
        assert not at.exception, [e.message for e in at.exception]
        assert "is out of the ledger" in _md(at)

    delete("Principal Repayment")
    # HEMANG still held it that day: the face is back up and the instalment is due again
    assert _face() == 200000.0
    assert list(sch.due_unrecorded().query("bond_id == @ECHO")["account"]) == ["HEMANG"]
    delete("Buy")
    # now nobody held it that day: the instalment steps the face down by itself again
    assert _face() == 100000.0 and sch.face_steps()[ECHO] == [(first, 100000.0)]
    assert sch.due_unrecorded().query("bond_id == @ECHO").empty


def test_coupon_tracking_can_start_on_a_date_ahead(book, apptest):
    from core.coupons import coupon_status, set_tracking_from, tracking_from
    from core.extras import extras_init
    extras_init()
    ahead = TODAY + _dt.timedelta(days=20)
    at = apptest().run()
    _goto(at, "coupons")
    next(d for d in at.date_input if d.label == "Track Coupons From").set_value(ahead)
    next(b for b in at.button if b.label == "Save tracking date").click().run()
    assert not at.exception and tracking_from() == ahead
    assert coupon_status().empty or (coupon_status()["due_date"] >= ahead).all()
    _goto(at, "coupons")
    assert not at.exception


def test_the_tax_report_narrows_to_one_account(book, apptest):
    """3.9.0: each account is its own taxpayer. Choosing one narrows the headline, the tables and the
    download to it; the choice offers every account with anything in the year, not only those holding."""
    import io
    from core.tax import fy_start, fy_summary
    start = fy_start(TODAY)
    everyone = fy_summary(start)
    accts = list(everyone["by_account"]["account"])
    assert len(accts) > 1
    at = apptest().run()
    _goto(at, "tax")
    box = next(s for s in at.selectbox if s.label == "Account")
    assert list(box.options) == ["All"] + accts and box.value == "All"
    one = accts[0]
    box.select(one).run()
    assert not at.exception, [e.message for e in at.exception]
    md = _md(at)
    assert f"· {one}" in md
    from core.formatting import fmt_inr
    mine = float(everyone["by_account"].set_index("account").loc[one, "interest"])
    total = float(everyone["by_account"]["interest"].sum())
    assert mine != pytest.approx(total)
    assert f"Interest {fmt_inr(mine)}" in md and f"Interest {fmt_inr(total)}" not in md
    # the download is that account's alone
    dl = next(d for d in at.get("download_button"))
    assert dl.proto.label.endswith(f"· {one} (Excel)")


def test_an_account_that_sold_out_is_still_offered(book):
    """An account with a gain in the year but no position today is in the year's accounts."""
    from core.tax import fy_start, fy_summary
    con = sqlite3.connect(book)
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('hima-b', ?, 'HIMA', ?, 'Buy', 2, 1000, 2000)",
                (ALDER, (TODAY - _dt.timedelta(days=40)).isoformat()))
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('hima-s', ?, 'HIMA', ?, 'Sell', -2, 1100, 2200)",
                (ALDER, (TODAY - _dt.timedelta(days=5)).isoformat()))
    con.commit()
    con.close()
    by = fy_summary(fy_start(TODAY))["by_account"].set_index("account")
    if fy_start(TODAY - _dt.timedelta(days=40)) == fy_start(TODAY):
        assert "HIMA" in by.index and by.loc["HIMA", "short_term"] + by.loc["HIMA", "unlisted"] == pytest.approx(200.0)


def test_coupons_narrow_to_one_account(book, apptest):
    """3.9.9: the Coupons page takes an Account choice; "Tick all" then confirms that
    account's coupons and no other's."""
    from core.coupons import coupon_status, set_tracking_from
    from core.extras import extras_init
    extras_init()
    set_tracking_from(TODAY - _dt.timedelta(days=200))
    cs = coupon_status()
    late = cs[cs["status"] == "late"]
    accts = sorted(late["account"].unique())
    assert len(accts) > 1, "the sample book needs late coupons in two accounts"
    one, other = accts[0], accts[1]
    at = apptest().run()
    _goto(at, "coupons")
    box = next(s for s in at.selectbox if s.label == "Account")
    assert list(box.options) == ["All"] + sorted(cs["account"].unique())
    box.select(one).run()
    assert not at.exception, [e.message for e in at.exception]
    mine = cs[cs["account"] == one]
    assert f": {len(mine)} coupon" in _md(at) and f"{one}, since" in _md(at)
    n_other = len(late[late["account"] == other])
    next(c for c in at.checkbox if "`Tick all " in c.label).check().run()
    next(b for b in at.button if b.label.startswith("Confirm ") and b.label.endswith(" received")).click().run()
    after = coupon_status()
    assert after[(after["account"] == one) & (after["status"] == "late")].empty
    assert len(after[(after["account"] == other) & (after["status"] == "late")]) == n_other


def test_a_projected_coupon_skips_bonds_bought_ex_interest(book):
    """3.9.10: bonds settled within RECORD_DAYS of a coupon go ex-interest — the projection no longer pays
    that coupon on them (the history always did this). A sale inside the window keeps the coupon."""
    from core.views import cashflow_projection, ex_interest
    nxt = TODAY + _dt.timedelta(days=4)
    p = {"current_units": 30.0}
    sched = [{"date": nxt, "coupon": 300.0, "principal": 0.0, "total": 300.0},
             {"date": nxt + _dt.timedelta(days=31), "coupon": 300.0, "principal": 0.0, "total": 300.0}]
    out = ex_interest([dict(c) for c in sched], p, [(TODAY - _dt.timedelta(days=1), 30.0)])
    assert [c["date"] for c in out] == [nxt + _dt.timedelta(days=31)]          # all 30 bought ex: dropped
    out = ex_interest([dict(c) for c in sched], p, [(TODAY - _dt.timedelta(days=1), 10.0)])
    assert out[0]["coupon"] == pytest.approx(200.0) and out[1]["coupon"] == 300.0
    out = ex_interest([dict(c) for c in sched], p, [(TODAY - _dt.timedelta(days=1), -10.0)])
    assert out[0]["coupon"] == pytest.approx(400.0)                             # 40 held on the record date
    # through the projection: a monthly bond paying in 4 days, bought yesterday
    mat = (TODAY + _dt.timedelta(days=4)).replace(year=TODAY.year + 2)
    con = sqlite3.connect(book)
    con.execute("INSERT INTO securities VALUES ('kilo', 'Kilo Finance', 'INE0KILO0015', ?, 'Monthly', 0.12, 10000)",
                (mat.isoformat(),))
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, "
                "price, amount) VALUES ('kilo-b', 'kilo', 'HIMA', ?, 'Buy', 30, 10000, 300000)",
                ((TODAY - _dt.timedelta(days=1)).isoformat(),))
    con.commit()
    con.close()
    from core.book import get_positions_dataframe
    cdf, _m, _a = cashflow_projection(get_positions_dataframe()[0])
    k = cdf[cdf["issuer"] == "Kilo Finance"]
    assert k["date"].min().date() > TODAY + _dt.timedelta(days=4)
