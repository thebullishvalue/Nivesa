"""4.5.0: no small positions; the ladder is the family's; one account's pick knows what another has bought."""
from __future__ import annotations

import itertools
from datetime import timedelta

import pandas as pd
import pytest

from core import policy
from tests.test_app import apptest  # noqa: F401
from tests.test_audit_fixes import book  # noqa: F401,F811
from tests.test_policy import TODAY, C, H, P

L = policy.LAKH


def _big(extra=()):
    """A family of ₹4 crore, wide enough that a ₹5 lakh buy is inside every issuer limit."""
    hs = [H("A", f"AAA{i:02d}", 5 * L, 12, 12, "A-" if i % 2 else "BBB+", 1.5 + i % 4, isin=f"INEA{i:08d}") for i in range(16)]
    hs += [H("B", f"BBB{i:02d}", 10 * L, 12, 12, "A-" if i % 2 else "BBB+", 1.5 + i % 4, isin=f"INEB{i:08d}") for i in range(32)]
    return hs + list(extra)


def _legs(r):
    return {c.isin: f / L for c, f in r.chosen.legs}


def test_money_is_not_scattered_for_a_little_return():
    """Four bonds with ₹1–2 lakh in stock pay more; none can make a position, so none is bought."""
    scraps = [C(f"INESCR00000{i}", f"SCRAP{i}", yld=13.5, stock=1 + i % 2) for i in range(4)]
    r = policy.pick(_big(), "A", 5 * L, scraps + [C("INEFUL000001", "FULL", yld=12.2)], P, {}, TODAY)
    assert _legs(r) == {"INEFUL000001": 5}


def test_the_least_size_counts_what_the_account_already_holds():
    held = H("A", "SMALLONE", 2 * L, 12, 12, "BBB+", 3.0, isin="INESML000001")
    c = C("INESML000001", "SMALLONE", yld=12.4)
    r = policy.pick(_big([held]), "A", 1 * L, [c, C("INENEW000001", "FRESH", yld=13)], P, {}, TODAY)
    assert _legs(r) == {"INESML000001": 1}                       # ₹1 lakh takes it to ₹3 lakh
    other = H("B", "SMALLONE", 2 * L, 12, 12, "BBB+", 3.0, isin="INESML000001")
    r = policy.pick(_big([other]), "A", 1 * L, [c], P, {}, TODAY)
    assert not r.chosen and "cannot make a position of ₹3 lakh" in r.note      # another account's holding is no help


@pytest.mark.parametrize("gap,want", [(0.2, {"INEBIG000001": 5}), (0.6, {"INETOP000001": 3, "INESEC000001": 4})])
def test_five_lakh_is_preferred_only_while_it_is_cheap(gap, want):
    """₹7 lakh from three offers. One bond of ₹5 lakh or more costs ``gap`` of return against two smaller ones."""
    cs = [C("INETOP000001", "TOP", yld=12.0 + gap, stock=3), C("INESEC000001", "SEC", yld=12.0 + gap, stock=4),
          C("INEBIG000001", "BIG", yld=12.0)]
    amount = sum(want.values())
    if gap < 0.25:
        cs[0].stock, cs[1].stock = 3 * L, 4 * L
        r = policy.pick(_big(), "A", 7 * L, cs, P, {}, TODAY)
        assert r.chosen.under == 0 and _legs(r) == {"INEBIG000001": 7}
    else:
        r = policy.pick(_big(), "A", amount * L, cs, P, {}, TODAY)
        assert _legs(r) == want


def test_an_accounts_own_ladder_does_not_stop_a_buy_and_the_familys_does():
    """A's money all comes back at 1.5 years; the family's does not."""
    fam = [h for h in _big() if h.account == "B"]
    a = [H("A", f"AAA{i:02d}", 5 * L, 12, 12, "A-" if i % 2 else "BBB+", 1.5, isin=f"INEA{i:08d}") for i in range(8)]
    c = C("INESHO000001", "SHORT", yld=12.5, years=1.6)
    assert policy.pick(fam + a, "A", 5 * L, [c], P, {}, TODAY).chosen
    short = [H("B", f"SHT{i:02d}", 10 * L, 12, 12, "A-", 1.5, isin=f"INES{i:08d}") for i in range(20)]
    r = policy.pick(fam + a + short, "A", 5 * L, [c], P, {}, TODAY)
    assert not r.chosen and "of the family (crowded" in r.reasons[0][0]
    rows = policy.findings(policy.monitor(fam + a, P, {}, TODAY), P)
    assert {x["scope"] for x in rows if x["section"] == "Maturity spread"} == {"Family"}


def test_one_after_the_other_is_the_same_as_together_and_keeps_every_limit():
    fam = _big()
    cs = [C("INEONE000001", "ONE", yld=12.9), C("INETWO000001", "TWO", yld=12.6, grade="BBB"), C("INETHR000001", "THREE", yld=12.3),
          C("INEFOU000001", "FOUR", yld=12.1, stock=6)]
    asks = [("A", 10 * L), ("B", 15 * L)]
    both = policy.pick_many(fam, asks, cs, P, {}, TODAY)
    ways = []
    for order in itertools.permutations(asks):
        b, c, out = fam, cs, {}
        for acct, amt in order:
            r = policy.pick(b, acct, amt, c, P, {}, TODAY)
            out[acct], b, c = _legs(r), policy.apply_pick(b, r), policy.consume_stock(c, r)
        ways.append(out)
    assert {r.account: _legs(r) for r in both} in ways
    after = fam
    for r in both:
        after = policy.apply_pick(after, r)
        assert all(r.picker.have.get(c.isin, 0) + f >= 3 * L for c, f in r.chosen.legs)
    bad = lambda hs: {(x["scope"], x["item"]) for x in policy.findings(policy.monitor(hs, P, {}, TODAY), P)  # noqa: E731
                      if x["status"] == "Broken"}
    assert bad(after) <= bad(fam)
    taken = {}
    for r in both:
        for k, f in _legs(r).items():
            taken[k] = taken.get(k, 0) + f
    assert all(taken.get(c.isin, 0) * L <= c.stock for c in cs)


def test_a_buy_since_the_offers_were_read_comes_off_the_stock(monkeypatch):
    """SMEST's figure is a day's read; the ledger knows of the first account's buy at once."""
    asked = []
    monkeypatch.setattr("core.db.db_query", lambda q, a=(): (asked.append(a), pd.DataFrame({"isin": ["INEONE000001"], "face": [2 * L]}))[1])
    cs = [C("INEONE000001", "ONE", stock=3), C("INETWO000001", "TWO", stock=4)]
    policy.less_bought(cs, "2027-01-15")
    assert [c.stock / L for c in cs] == [1, 4] and asked == [("2027-01-15",)]


def test_the_stock_query_reads_the_ledger(book):  # noqa: F811
    from core.db import db_query
    row = db_query("SELECT s.isin, s.face_value, t.units, t.trade_date FROM transactions t JOIN securities s USING (bond_id) "
                   "WHERE t.transaction_type = 'Buy' ORDER BY t.trade_date DESC LIMIT 1").iloc[0]
    c = C(row["isin"], "HELD", stock=500)
    got = db_query("SELECT SUM(units) AS u FROM transactions t JOIN securities s USING (bond_id) WHERE transaction_type = 'Buy' "
                   "AND s.isin = ? AND t.trade_date >= ?", (row["isin"], row["trade_date"]))["u"].iloc[0]
    policy.less_bought([c], row["trade_date"])
    assert c.stock == pytest.approx(500 * L - got * row["face_value"])
    day = (pd.Timestamp(row["trade_date"]) + timedelta(days=1)).date().isoformat()
    d = C(row["isin"], "HELD", stock=500)
    assert policy.less_bought([d], day)[0].stock == 500 * L


def test_the_search_count_is_exact():
    """The budget counts the sets it would try; checked against listing them."""
    spans = [(3, 5), (1, 4), (2, 9), (3, 3)]
    for steps in (3, 6, 9):
        n = 0
        for k in range(1, 5):
            for combo in itertools.combinations(spans, k):
                n += sum(1 for _ in policy._compositions(steps, k, [h for _, h in combo], [x for x, _ in combo]))
        assert policy._within_budget(spans, steps, 4, n) == 4
        assert policy._within_budget(spans, steps, 4, n - 1) < 4 or n == 0


def test_money_too_small_says_when_it_will_be_enough():
    from ui.pages import page_policy
    cdf = pd.DataFrame({"date": pd.to_datetime(["2027-02-01", "2027-03-01"]), "coupon": [2e4, 2e4], "principal": [0.0, 1e5]})
    import core.views
    orig = core.views.cashflow_projection
    core.views.cashflow_projection = lambda df, a: (cdf, None, False)
    try:
        assert "by 01 Mar 2027" in page_policy._wait(None, "A", 2 * L, P)
        enough = page_policy._wait(None, "A", 4 * L, P)
        assert "Hold it for a later pick" in enough and "it reaches" not in enough and "2027" not in enough
    finally:
        core.views.cashflow_projection = orig


@pytest.mark.parametrize("amount", [4, 7, 9, 13])
def test_the_sets_not_tried_could_not_have_passed(amount):
    """A bond's share cannot pass its issuer's limit, so sets over it are not tried; the pick is the one that trying
    every set finds, and every passing set is still among those tried."""
    held = H("A", "ONE", 4 * L, 12, 12, "BBB+", 3.0, isin="INEONE000001")
    fam = _big([held])
    cs = [C("INEONE000001", "ONE", yld=12.9), C("INETWO000001", "TWO", yld=12.6, grade="BBB"), C("INETHR000001", "THREE", yld=12.3, stock=5),
          C("INEFOU000001", "FOUR", yld=12.1, stock=6), C("INEFIV000001", "FIVE", yld=13.0, grade="BBB-")]
    pk = policy.Picker(fam, "A", P, {}, TODAY)
    every = [pk.evaluate([(c, f * L) for c, f in zip(combo, split)]) for k in range(1, 5) for combo in itertools.combinations(cs, k)
             for split in policy._compositions(amount, k, [int(c.stock // L) for c in combo])]
    for e in every:
        assert not e.ok or all(f <= pk.most_steps(c, amount) * L for c, f in e.legs)
    r = policy.pick(fam, "A", amount * L, cs, P, {}, TODAY)
    best = policy.choose(every, P)[0]
    assert _legs(r) == {c.isin: f / L for c, f in best.legs} and r.chosen.after["yield"] == best.after["yield"]


@pytest.mark.parametrize("asked,placed", [(1.5, 1), (3.5, 3), (4.99, 4), (5, 5), (0.5, 0)])
def test_a_pick_never_buys_more_than_was_asked(asked, placed):
    """4.5.1: half steps had been rounded up, ₹1.5 lakh to ₹2 lakh."""
    held = H("A", "ONE", 3 * L, 12, 12, "BBB+", 3.0, isin="INEONE000001")
    r = policy.pick(_big([held]), "A", asked * L, [C("INEONE000001", "ONE", yld=12.4)], P, {}, TODAY)
    assert r.amount == placed * L
