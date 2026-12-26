# -*- coding: utf-8 -*-
"""3.15.7 — the whole-system audit's findings, each held by a test, on invented bonds."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import date, timedelta

import pandas as pd
import pytest

import core.db
from core import intel, policy
from intel import store as istore
from test_app import apptest  # noqa: F401 — the suite's AppTest fixture
from test_store import FakeGitHub, _issuers, local, stored_book  # noqa: F401
from test_intel import intel_db  # noqa: F401
from test_3_9_0 import _goto, book  # noqa: F401

P = policy.params()
TODAY = date.today()


# ── the store: a 409 that is not a conflict ──────────────────────────────────
class _Scripted(FakeGitHub):
    """Answers the next PUTs as told: "busy" refuses without storing, "lost" stores but loses the answer."""
    script: list

    def put(self, url, headers, json, timeout=None):
        import requests
        step = self.script.pop(0) if self.script else None
        if step == "busy":
            from test_store import _Resp
            return _Resp(409)
        r = super().put(url, headers, json, timeout)
        if step == "lost":
            raise requests.ConnectionError("answer lost")
        return r


def _replica(files, script):
    from core.store import GitHubStore, Replica
    gh = _Scripted(files)
    gh.script = list(script)
    return gh, Replica(GitHubStore("fam/nivesa-data", "t", http=gh), lambda: core.db.DB_FILE)


def _rename(name):
    with closing(sqlite3.connect(core.db.DB_FILE)) as c, c:
        c.execute("UPDATE securities SET issuer=? WHERE rowid=(SELECT MIN(rowid) FROM securities)", (name,))


def test_a_commit_race_is_not_a_conflict(local, stored_book):  # noqa: F811
    gh, rep = _replica({"portfolio.db": stored_book}, ["busy"])
    assert rep.pull()
    _rename("Raced Ltd")
    assert rep.push_if_changed() and not rep.conflict and rep.push_error is None
    gh.script = ["busy", "busy"]                       # still busy: kept and retried, not given up
    _rename("Raced Again Ltd")
    assert not rep.push_if_changed() and not rep.conflict and "busy" in rep.push_error
    assert rep.push_if_changed() and rep.push_error is None


def test_an_upload_whose_answer_was_lost_is_recognised(local, stored_book, tmp_path):  # noqa: F811
    gh, rep = _replica({"portfolio.db": stored_book}, ["lost"])
    assert rep.pull()
    _rename("Landed Ltd")
    assert not rep.push_if_changed() and rep.push_error
    _rename("Then Changed Ltd")                        # another entry before the retry
    assert rep.push_if_changed() and not rep.conflict
    f = tmp_path / "check.db"
    f.write_bytes(gh.files["portfolio.db"])
    assert "Then Changed Ltd" in _issuers(f)


def test_a_failing_first_save_is_not_hidden(monkeypatch):
    import ui.storage as us

    class Rep:
        created, conflict, push_error = True, False, "GitHub answered 403"
        store = type("S", (), {"repo": "fam/data", "path": "portfolio.db"})
    monkeypatch.setattr(us, "replica", lambda: Rep)
    monkeypatch.setattr(us, "_has_securities", lambda _f: True)
    assert us.notices()[0]["title"] == "Not saved"


# ── the collector ────────────────────────────────────────────────────────────
def test_watch_list_counts_sales_and_repaid_face(tmp_path):
    from intel.run import watch_list
    f = str(tmp_path / "p.db")
    far = (TODAY + timedelta(days=700)).isoformat()
    with closing(sqlite3.connect(f)) as c, c:
        c.execute("CREATE TABLE securities (bond_id, issuer, isin, maturity_date, face_value REAL)")
        c.execute("CREATE TABLE transactions (bond_id, transaction_type, units REAL)")
        c.executemany("INSERT INTO securities VALUES (?,?,?,?,?)", [
            ("SOLD", "A", "INE000X07011", far, 1000), ("PART", "B", "INE000X07029", far, 1000),
            ("PAID", "C", "INE000X07037", far, 0), ("NEVER", "D", "INE000X07045", far, 1000)])
        c.executemany("INSERT INTO transactions VALUES (?,?,?)", [
            ("SOLD", "Buy", 10), ("SOLD", "Sell", -10), ("PART", "Buy", 10), ("PART", "Sell", -4), ("PAID", "Buy", 5)])
    assert {w["issuer"]: w["held"] for w in watch_list(f)} == {"A": 0, "B": 1, "C": 0, "D": 0}


@pytest.mark.parametrize("name", ["smest", "goldenpi"])
def test_a_source_that_reads_nothing_fails(name, tmp_path):
    import importlib
    from intel.net import Blocked
    from intel.sources import Ctx
    mod = importlib.import_module(f"intel.sources.{name}")

    class Shut:
        def get(self, *_a, **_k):
            raise Blocked("refused (403)")
        json = get

    class NotListed:
        def get(self, *_a, **_k):
            return type("R", (), {"status_code": 404, "text": ""})
    watch = [{"isin": "INE000X07011", "issuer": "A", "legal": None, "held": 1}]
    conn = istore.connect(str(tmp_path / "i.db"))
    with pytest.raises(Blocked):
        mod.collect(Ctx(conn=conn, fetch=Shut(), watch=watch, lookback_days=1))
    if name == "goldenpi":
        assert mod.collect(Ctx(conn=conn, fetch=NotListed(), watch=watch, lookback_days=1)) == 0


# ── terms ────────────────────────────────────────────────────────────────────
def test_semi_annual_is_not_annual():
    assert intel._freq("Semi-Annual") == "Semi-Annual" and intel._freq("SEMIANNUAL") == "Semi-Annual"
    assert intel._freq("Annual") == "Annual" and intel._freq("Half-Yearly") == "Semi-Annual"


def test_face_at_issue_from_the_face_outstanding():
    m = [("2026-03-01", 25.0), ("2026-06-01", 25.0), ("2026-09-01", 25.0), ("2026-12-01", 25.0)]
    f = lambda face, d: intel.face_at_issue(face, m, date.fromisoformat(d))  # noqa: E731
    assert f(10000.0, "2026-01-01") == (10000.0, True)
    assert f(7500.0, "2026-04-01") == (10000.0, True)
    assert f(5000.0, "2026-05-30") == (10000.0, True)          # taken off two days early
    assert intel.face_at_issue(33333.34, [("2026-01-01", 33.33), ("2026-02-01", 33.33), ("2026-12-01", 33.34)],
                               date(2026, 6, 1)) == (100000.0, True)
    assert intel.face_at_issue(6123.45, m, date(2026, 4, 1)) == (6123.45, False)


def test_interest_day_is_checked_against_smest(intel_db, monkeypatch):  # noqa: F811
    mat = date(TODAY.year + 2, 3, 12)
    nxt = (TODAY.replace(day=1) + timedelta(days=62)).replace(day=1)          # a 1st, about two months on
    for isin in ("INE000X07011", "INE000X07029"):
        intel_db.execute("INSERT INTO bond (isin, legal, next_ip, updated) VALUES (?,?,?,?)",
                         (isin, "S", nxt.isoformat(), TODAY.isoformat()))
    intel_db.commit()
    import core.schedule
    monkeypatch.setattr(core.schedule, "coupon_days", lambda: {"set": 1})
    secs = pd.DataFrame({"bond_id": ["unset", "set"], "issuer": ["U", "S"], "isin": ["INE000X07011", "INE000X07029"],
                         "maturity_date": [mat.isoformat()] * 2, "frequency": ["Monthly"] * 2})
    t = intel.interest_day_check(secs)
    assert t["issuer"].tolist() == ["U"] and t["nsdl"].iloc[0] == f"{nxt:%d %b %Y}"


# ── Edit Security: one bond's payment terms never on another ─────────────────
def test_payment_terms_follow_the_bond_chosen(book, apptest):  # noqa: F811
    from core.schedule import replace_schedule, schedules
    bid = core.db.db_query("SELECT bond_id FROM securities WHERE maturity_date > date('now', '+400 day') LIMIT 1")
    bid = bid["bond_id"].iloc[0]
    replace_schedule(bid, [(TODAY + timedelta(days=100), 10.0), (TODAY + timedelta(days=200), 10.0)], source="test")
    at = apptest().run()
    _goto(at, "edit-security")
    secs = core.db.db_query("SELECT bond_id, isin FROM securities")
    sch = schedules()
    withs = [r for r in secs.itertuples() if sch.get(r.bond_id)]
    without = [r for r in secs.itertuples() if not sch.get(r.bond_id)]
    assert withs and without
    for r in (withs[0], without[0]):
        box = next(s for s in at.selectbox if s.label == "Select Security")
        box.select(next(o for o in box.options if r.isin in o)).run()
        area = next(a for a in at.text_area if a.label.startswith("One instalment per line"))
        assert len([x for x in area.value.splitlines() if x.strip()]) == len(sch.get(r.bond_id) or [])


# ── the policy ───────────────────────────────────────────────────────────────
def _flows(days):
    return [(TODAY + timedelta(days=days), 1.0)]


def test_yield_to_is_the_coupon_at_par_and_moves_with_price():
    end = TODAY + timedelta(days=900)
    assert policy.yield_to(100, 12.0, _flows(900), end, TODAY) == pytest.approx(12.0, abs=0.05)
    assert policy.yield_to(97, 12.0, _flows(900), end, TODAY) > 13
    half = [(TODAY + timedelta(days=450), 0.5), (end, 0.5)]
    assert policy.yield_to(97, 12.0, half, end, TODAY) > policy.yield_to(97, 12.0, _flows(900), end, TODAY)


def test_yield_to_worst():
    call, end = TODAY + timedelta(days=500), TODAY + timedelta(days=1500)
    w = lambda quoted, price, calls=(call,): policy.to_worst(quoted, price, 12.0, _flows(1500), list(calls), end, TODAY)  # noqa: E731
    to = lambda price, d: policy.yield_to(price, 12.0, _flows(1500), d, TODAY, end.day)  # noqa: E731
    y, at = w(to(97, call), 97)             # a discount quoted to its call earns less held to maturity
    assert y == pytest.approx(to(97, end)) and at == end
    y, at = w(to(100.9, end), 100.9)        # a premium quoted to maturity earns less if called
    assert y == pytest.approx(to(100.9, call)) and at == call
    assert w(to(97, end), 97) == (to(97, end), None) and w(12.0, 100.0)[1] is None
    y, at = w(15.0, 97, ())                 # 4.7.1: no call, but no bond at that price earns the quote
    assert y == pytest.approx(to(97, end)) and at == end


def test_outlook_and_watch_come_from_the_agencies_that_count():
    ags = {"BWR": {"grade": "BB", "outlook": "Negative"}, "CRISIL": {"grade": "BBB", "outlook": "Stable"},
           "ICRA": {"grade": "BBB", "outlook": "Negative"}, "IVR": {"grade": "A", "watch": None}}
    assert policy.outlook_watch({"agencies": ags}, P) == ("Negative", None)
    del ags["ICRA"]
    assert policy.outlook_watch({"agencies": ags}, P) == ("Stable", None)
    ags["IVR"]["watch"] = "Developing"
    assert policy.outlook_watch({"agencies": ags}, P)[1] == "Developing"


def test_a_ce_rating_counts_only_through_the_issuers_own():
    ce = {"agencies": {"CRISIL": {"grade": "A", "text": "A (CE)/Stable"}}}
    own = {"agencies": {"ICRA": {"grade": "BBB", "text": "BBB Stable"}}}
    assert policy.own_credit(ce, [], P)[0] is None
    assert policy.own_credit(ce, [ce, own], P)[0] is own
    assert policy.own_credit(own, [], P) == (own, "")
    both = {"agencies": {**ce["agencies"], **own["agencies"]}}
    assert set(policy.own_credit(both, [], P)[0]["agencies"]) == {"ICRA"}


def test_low_rated_limit_holds_90_days_ahead():
    def h(iss, face, grade, days):
        return policy.Holding("A", iss, f"INE{iss}", face, face, 12.0, 12.0, grade, [(TODAY + timedelta(days=days), face)])
    book = [h("LOW", 9e5, "BBB-", 900), h("RUN", 40e5, "A", 60), h("KEEP", 51e5, "A", 1200)]
    m = policy.metrics(book, P, {}, TODAY)
    assert m["low"] == pytest.approx(9.0) and m["low90"] == pytest.approx(15.0)
    row = next(r for r in policy.findings(policy.monitor(book, P, {}, TODAY), P)
               if r["scope"] == "Family" and r["item"] == "BBB- and below")
    assert row["status"] == "Broken"


def test_loss_year_named_is_the_year_of_the_figure():
    fins = [{"period": "FY2024", "pat": 3, "revenue": 10}, {"period": "FY2025", "pat": -2, "revenue": 10},
            {"period": "FY2026", "pat": None, "revenue": 11}]
    assert "FY2025" in dict(policy.issuer_checks(fins, {"payment_text": "timely payments"}, P))["Profit"]


def test_monthly_basis():
    assert policy.monthly_basis(12.0, "Monthly") == 12.0
    assert policy.monthly_basis(12.0, "Annual") == pytest.approx(policy.app_basis(12.0))


def test_a_candidates_unit_is_smests_outstanding_face():
    b = {"legal": "S Limited", "issuer_uuid": "u", "coupon": 12.0, "secured": "Senior Secured", "face": 7500.0,
         "im": 1, "rationale": 1, "calls": "[]", "puts": "[]",
         "maturities": json.dumps([[(TODAY - timedelta(days=30)).isoformat(), 25.0],
                                   [(TODAY + timedelta(days=900)).isoformat(), 75.0]])}
    mk = {"offers": [{"isin": "INE000X07011", "name": "x", "price": 99.5, "yield": 12.9, "frequency": "Monthly"}],
          "bonds": {"INE000X07011": b}, "quotes": {}, "reports": {}, "fins": {}}
    c = policy.candidates(mk, {"INE000X07011": {"agencies": {"CRISIL": {"grade": "A"}}}}, pd.DataFrame(), P)[0]
    assert c.face_unit == 7500.0 and c.flows_per_face[0][1] == pytest.approx(1.0)


# ── the book ─────────────────────────────────────────────────────────────────
def test_a_bond_maturing_today_stays_on_the_ladder():
    from core.views import principal_ladder
    df = pd.DataFrame([{"bond_id": "b", "account": "X", "position_face_value": 1000.0, "cost_basis": 990.0,
                        "coupon_rate": 0.12, "frequency": "Monthly", "maturity_date": TODAY.isoformat(),
                        "amort_installment": 0.0, "amort_months": 0, "principal_plan": None, "coupon_day": None,
                        "day_count": "Actual/Actual", "issue_date": None}])
    t = principal_ladder(df)
    assert t["Face"].sum() == 1000.0 and t.index.tolist() == ["0-3M"]


# ── sign-in ──────────────────────────────────────────────────────────────────
def test_failed_sign_ins_are_counted_across_sessions(monkeypatch):
    import ui.auth as a
    monkeypatch.setattr(a, "_RECENT", [0.0, 1000.0, 1500.0])
    monkeypatch.setattr(a.time, "time", lambda: 1600.0)
    assert a._recent_fails() == 2
