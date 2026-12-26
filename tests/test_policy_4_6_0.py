"""4.6.0: least returns follow the market down; issuer limits count cash waiting; a bucket may fill to 45%."""
from __future__ import annotations

from datetime import timedelta

import pytest

from core import extras, policy
from tests.test_app import apptest  # noqa: F401
from tests.test_audit_fixes import book  # noqa: F401,F811
from tests.test_policy import TODAY, C, H, P
from tests.test_position_size_4_5_0 import _big

L = policy.LAKH


def _quoted(app):
    """What SMEST would quote (effective annual) for a yield on the app's basis."""
    return ((1 + app / 1200) ** 12 - 1) * 100


def _days(n, lower=0.0, bbbs=3):
    out = []
    for k in range(n):
        day = (TODAY - timedelta(days=k)).isoformat()
        for g, y, many in (("BBB+", 11.5, 3), ("BBB", 12.0, bbbs)):
            for j in range(many):
                out.append({"day": day, "yield": _quoted(y - lower + (j - (many - 1) / 2) * 0.1), "frequency": "Monthly",
                            "secured": "Senior Secured", "ratings": f"ICRA A Stable; CARE {g} Stable"})
    return out


@pytest.mark.parametrize("n,lower,shift", [
    (12, 0.0, 0.0), (12, -0.8, 0.0),              # at its base, or above it: nothing moves
    (12, 0.42, -0.40), (12, 0.04, 0.0),           # in whole steps of 0.05, the smaller way
    (9, 0.42, 0.0), (12, 3.0, -1.0)])             # too few days; no more than a point
def test_least_returns_follow_the_market_down_only(n, lower, shift):
    m = policy.market_state(_days(n, lower), P, TODAY)
    assert m["reads"] == n and m["level"] == pytest.approx(11.75 - lower, abs=1e-6)
    assert m["shift"] == pytest.approx(shift)
    p = policy.in_force(P, m["shift"])
    assert all(p[k] == pytest.approx(P[k] + shift) for k in policy.RETURN_KEYS)
    assert {k for k in P if p[k] != P[k]} == (set(policy.RETURN_KEYS) if shift else set())


def test_more_bonds_of_one_rating_are_not_a_fall():
    """Each rating is compared with itself: many BBB+ and few BBB is not a cheaper market."""
    assert policy.market_state(_days(12, 0.0, bbbs=9), P, TODAY)["shift"] == 0
    assert policy.market_state(_days(12, 0.5, bbbs=2), P, TODAY)["reads"] == 0      # too few BBB to say
    other = [{**o, "secured": "Unsecured"} for o in _days(12, 1.0)] + [{**o, "frequency": "Yearly"} for o in _days(12, 1.0)]
    assert policy.market_state(other, P, TODAY)["reads"] == 0
    old = [{**o, "day": "2026-01-01"} for o in _days(1, 1.0)]
    assert policy.market_state(old, P, TODAY)["reads"] == 0 and policy.market_state([], P, TODAY)["level"] is None


def test_a_bond_a_lower_market_offers_can_be_bought():
    fam = [H("A", f"AAA{i:02d}", 5 * L, 11.4, 11.4, "A-" if i % 2 else "BBB+", 1.5 + i % 4, isin=f"INEA{i:08d}") for i in range(40)]
    c = [C("INENEW000001", "FRESH", yld=10.9, cpn=10.9)]
    assert policy.pick(fam, "A", 5 * L, c, P, {}, TODAY).chosen is None
    assert policy.pick(fam, "A", 5 * L, c, policy.in_force(P, -0.5), {}, TODAY).amount == 5 * L


def _three(extra=()):
    """₹1 crore in one account, plus what is given."""
    return [H("A", f"AAA{i:02d}", 5 * L, 12, 12, "A-" if i % 2 else "BBB+", 1.5 + i % 4, isin=f"INEA{i:08d}") for i in range(20)] + list(extra)


def test_limits_are_of_bonds_and_cash():
    """₹5 lakh in one BBB+ issuer is 4.8% of ₹1.05 crore, over 4%; with ₹30 lakh waiting it is 3.8%."""
    b, c = _three(), [C("INENEW000001", "FRESH", yld=12.2)]
    assert policy.pick(b, "A", 5 * L, c, P, {}, TODAY).amount == 4 * L
    r = policy.pick(b, "A", 5 * L, c, P, {}, TODAY, {"A": 30 * L})
    assert r.amount == 5 * L
    assert r.chosen.after["issuer"]["FRESH"] == pytest.approx(5 / 130 * 100)        # the pick's own money is not counted twice
    # another account's cash counts for the family, not for this account
    r = policy.pick(b, "A", 5 * L, c, P, {}, TODAY, {"B": 30 * L})
    assert r.chosen.after["issuer"]["FRESH"] == pytest.approx(5 / 135 * 100)
    assert r.chosen.acc_after["issuer"]["FRESH"] == pytest.approx(5 / 105 * 100)
    # cash smaller than the pick is all spent by it, never negative
    assert policy.pick(b, "A", 5 * L, c, P, {}, TODAY, {"A": 2 * L}).amount == 4 * L


def test_no_cash_entered_changes_nothing_and_money_is_spent_once():
    cs = [C(f"INENEW{i:06d}", f"FRESH{i}", yld=12 + i / 10, stock=5) for i in range(4)]
    legs = lambda r: [(c.isin, f) for c, f in r.chosen.legs]  # noqa: E731
    a, b = policy.pick(_big(), "A", 8 * L, cs, P, {}, TODAY), policy.pick(_big(), "A", 8 * L, cs, P, {}, TODAY, {})
    assert legs(a) == legs(b) and a.chosen.after == b.chosen.after
    both = policy.pick_many(_big(), [("A", 5 * L), ("B", 5 * L)], cs, P, {}, TODAY, {"A": 20 * L, "B": 9 * L})
    assert sorted(r.chosen.after["cash"] / L for r in both) == [19, 24]      # 29 less 5, then less 5 more


def test_the_monitor_counts_the_cash_and_only_in_the_issuer_mix():
    b = _three([H("A", "HEAVY", 5 * L, 12, 12, "BBB+", 3, isin="INEHVY000001")])
    broken = lambda cash: [r for r in policy.findings(policy.monitor(b, P, {}, TODAY, cash), P)  # noqa: E731
                           if r["status"] == "Broken" and r["item"] == "HEAVY" and r["scope"] == "Family"]
    assert broken(None) and not broken({"A": 30 * L})
    a, c = (policy.monitor(b, P, {}, TODAY, x)["family"] for x in (None, {"A": 30 * L}))
    assert all(a[k] == c[k] for k in ("face", "coupon", "yield", "ely", "anchor", "buckets", "life"))


def test_a_bucket_fills_to_45_percent():
    assert P["crowded"] == P["bucket_cap"] == 45
    def fam(n):
        return [H("A", f"AAA{i:02d}", 5 * L, 12, 12, "A-" if i % 2 else "BBB+", 3.5 if i < n else 1.5 + i % 2, isin=f"INEA{i:08d}")
                for i in range(40)]
    c = [C("INENEW000001", "FRESH", yld=12.2, years=3.5)]
    assert policy.pick(fam(16), "A", 5 * L, c, P, {}, TODAY).amount == 5 * L        # 41.5% after
    r = policy.pick(fam(18), "A", 5 * L, c, P, {}, TODAY)                           # 46.3%
    assert not r.chosen and "crowded above 45%" in r.note


def test_cash_entered_falls_with_buys_and_lapses(monkeypatch):
    kept, paid = {}, {"A": 100 * L, "B": 0.0}
    monkeypatch.setattr(extras, "setting", lambda k, d=None: kept.get(k))
    monkeypatch.setattr(extras, "set_setting", lambda k, v: kept.__setitem__(k, v))
    monkeypatch.setattr(extras, "_bought", lambda a: paid[a])
    extras.set_cash_waiting({"A": 10 * L, "B": 3 * L}, TODAY)
    now = lambda d=0: extras.cash_waiting(30, TODAY + timedelta(days=d))  # noqa: E731
    assert now()["A"]["left"] == 10 * L and now(30)["A"]["counts"] and not now(31)["A"]["counts"]
    paid["A"] += 4 * L
    assert now()["A"]["left"] == 6 * L and now()["B"]["left"] == 3 * L
    paid["A"] -= 9 * L                                   # an old buy deleted is not new cash
    assert now()["A"]["left"] == 10 * L
    paid["A"] += 50 * L
    assert now()["A"]["left"] == 0 and not now()["A"]["counts"]
    extras.set_cash_waiting({"A": 5 * L}, TODAY)
    assert now()["A"]["left"] == 5 * L and now()["B"]["left"] == 3 * L
    extras.set_cash_waiting({"A": 0, "B": 0}, TODAY)
    assert kept[extras.CASH_KEY] is None


def test_the_ledger_takes_recorded_buys_off_the_cash(book):  # noqa: F811
    import sqlite3
    extras.extras_init()
    extras.set_cash_waiting({"REKHA": 10 * L})
    assert extras.cash_waiting(30)["REKHA"]["left"] == 10 * L
    con = sqlite3.connect(book)
    bond = con.execute("SELECT bond_id FROM securities LIMIT 1").fetchone()[0]
    con.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, price, amount) "
                "VALUES ('new-buy', ?, 'REKHA', '2026-12-20', 'Buy', 10, 30000, 300000)", (bond,))
    con.commit()
    con.close()
    assert extras.cash_waiting(30)["REKHA"]["left"] == pytest.approx(7 * L)


def test_the_log_reads_the_cash_in_words():
    from ui.pages.page_audit import _setting_value
    said = _setting_value('{"REKHA": {"amount": 1000000.0, "on": "2026-12-26", "bought": 5.0}}')
    assert "REKHA" in said and "10,00,000" in said and "{" not in said
