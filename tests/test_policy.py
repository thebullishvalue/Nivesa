# -*- coding: utf-8 -*-
"""The policy engine (core/policy.py) and the SMEST market parsers, on an invented book and invented offers."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from core import policy
from intel.sources import market

TODAY = date(2027, 1, 15)
P = policy.params()


def _flows(face, years):
    return [(TODAY + timedelta(days=round(365.25 * years)), face)]


def H(account, issuer, face, cpn, yld, grade, years, isin=None):
    return policy.Holding(account, issuer, isin or f"INE{issuer[:3].upper()}{account[:1]}0001", face, face, cpn, yld,
                          grade, _flows(face, years))


def _book():
    """Two accounts, A ₹60 lakh and B ₹30 lakh, spread over the four buckets."""
    hs = []
    for i, yrs in enumerate((1.5, 2.5, 3.5, 4.5, 1.6, 2.6, 3.6, 4.6, 2.0, 3.0, 4.0, 5.0)):
        hs.append(H("A", f"ISSUER{i:02d}", 5 * policy.LAKH, 12.0, 12.0, "A-" if i % 3 == 0 else "BBB+", yrs))
    for i, yrs in enumerate((1.5, 2.5, 3.5, 4.5, 2.0, 3.0)):
        hs.append(H("B", f"OTHER{i:02d}", 5 * policy.LAKH, 12.0, 12.0, "A-" if i % 2 == 0 else "BBB+", yrs))
    return hs


def C(isin, issuer, *, yld=12.5, cpn=12.0, price=99.5, grade="BBB+", years=3.0, stock=50, fails=None):
    c = policy.Candidate(isin=isin, issuer=issuer, legal=issuer, name=issuer, price=price, yld=yld, quoted=yld,
                         coupon=cpn, grade=grade, grade_note="", outlook="Stable", watch=None, stock=stock * policy.LAKH,
                         face_unit=1e5, out_frac=1.0,
                         flows_per_face=[(TODAY + timedelta(days=round(365.25 * years)), 1.0)], calls=[], puts=[],
                         final=TODAY + timedelta(days=round(365.25 * years)))
    c._hc = policy.haircut(grade, P)
    c.fails = list(fails or [])
    return c


# ── basics ───────────────────────────────────────────────────────────────────
def test_app_basis_matches_policy_examples():
    assert policy.app_basis(11.57) == pytest.approx(11.0, abs=0.01)
    assert policy.app_basis(12.13) == pytest.approx(11.5, abs=0.01)
    assert policy.app_basis(12.00) == pytest.approx(11.39, abs=0.01)


def test_policy_rating_lowest_and_one_notch():
    live = {"agencies": {"CRISIL": {"grade": "A"}, "IVR": {"grade": "BBB+"}}}
    assert policy.policy_rating(live, P) == ("BBB+", "")
    g, why = policy.policy_rating({"agencies": {"IVR": {"grade": "A-"}, "ACUITE": {"grade": "A"}}}, P)
    assert g == "BBB+" and "one notch" in why
    assert policy.policy_rating({"agencies": {"BWR": {"grade": "A"}}}, P)[0] is None


def test_params_overrides_and_settings_validation(monkeypatch):
    p = policy.params('{"family_floor": 11.0, "nonsense": 1}')
    assert p["family_floor"] == 11.0 and "nonsense" not in p and policy.DEFAULTS["family_floor"] == 11.5
    from ui.pages import page_policy
    saved = {}
    monkeypatch.setattr(page_policy, "set_setting", lambda k, v: saved.__setitem__(k, v))
    assert "not one of" in page_policy.save_policy_numbers('{"x": 1}')
    assert "number" in page_policy.save_policy_numbers('{"family_floor": "high"}')
    assert page_policy.save_policy_numbers('{"family_floor": 11.25}') is None
    assert json.loads(saved["policy"]) == {"family_floor": 11.25}
    assert page_policy.save_policy_numbers("") is None and saved["policy"] is None


def test_metrics_buckets_life_and_forward_shares():
    hs = [H("A", "X", 10e5, 12, 12, "A", 1.5), H("A", "Y", 10e5, 11, 11, "BBB-", 4.0),
          policy.Holding("A", "Z", "INEZ", 10e5, 10e5, 13, 13, "BBB", [(TODAY + timedelta(days=60), 10e5)])]
    m = policy.metrics(hs, P, {}, TODAY)
    assert m["coupon"] == pytest.approx(12.0)
    assert m["low"] == pytest.approx(100 / 3)               # BBB- counts as "BBB- and below"
    assert m["anchor"] == pytest.approx(100 / 3)
    assert m["buckets"][0] == pytest.approx(50) and m["buckets"][3] == pytest.approx(50)   # Z repays within 12 m
    assert m["issuer90"]["Z"] == 0.0 and m["issuer90"]["X"] == pytest.approx(50)


def test_purchase_floor_is_clamped():
    hs = [H("A", "X", 10e5, 12, 12, "A", 0.5), H("A", "Y", 10e5, 12, 12, "A", 3.0)]
    f = policy.purchase_floor(hs, P, TODAY)
    # keeping 11.75% on ₹20 lakh with ₹10 lakh at 12% leaves 11.5% for the reinvested half: at the ceiling
    assert f["coupon_raw"] == pytest.approx(11.5) and f["coupon"] == 11.5
    lo = policy.purchase_floor([H("A", "X", 10e5, 14, 14, "A", 0.5), H("A", "Y", 10e5, 14, 14, "A", 3.0)], P, TODAY)
    assert lo["coupon"] == P["floor_min"]


# ── the issuer checks ────────────────────────────────────────────────────────
def test_issuer_checks():
    rep = {"payment_text": "The issuer has made timely interest payments."}
    fy = lambda *pats, rev=(100, 100, 100): [{"period": f"FY{2023 + i}", "pat": x, "revenue": r}  # noqa: E731
                                            for i, (x, r) in enumerate(zip(pats, rev))]
    assert policy.issuer_checks(fy(5, 6, 7), rep, P) == []
    assert policy.issuer_checks(fy(5, 6, -1), rep, P)[0][0] == "Profit"
    assert policy.issuer_checks(fy(-5, -6, 7), rep, P)[0][0] == "Profit"
    assert policy.issuer_checks(fy(5, 6, 7, rev=(100, 100, 70)), rep, P)[0][0] == "Size"
    assert policy.issuer_checks(fy(5, 6, 7), {"payment_text": "Delays in interest payment"}, P)[0][0] == "Payment record"
    assert policy.issuer_checks([], None, P)[0][0] == "Issuer report"


def test_market_parsers():
    offers = market.parse_offers([{"isin": "INE000X07011", "security_name": "12% Sample 2029", "sell_price": "99.5",
                                   "sell_yield": "12.9", "frequency_of_interest": "Monthly",
                                   "secured_or_unsecured": "Senior Secured", "date_type": "maturityDate",
                                   "maturity_or_call_date": "15/12/2029", "sector": "NBFC",
                                   "ratings_org_name": [{"BBB+ Stable": "CRISIL", "rating_date": "01/01/2026"}]}])
    assert offers[0]["to_date"] == "2029-12-15" and offers[0]["ratings"] == "CRISIL BBB+ Stable"
    rep = market.parse_report({"issuer_master_uuid": "u1", "interestPaymentHistoryText": "Timely payments",
                               "quarterlyRevenues": [{"halfYear": "FY 25", "revenue": "10", "profitAfterTax": "1",
                                                      "serial": 1}, {"halfYear": "H1FY26", "revenue": "6",
                                                                     "profitAfterTax": "0.5", "serial": 2}],
                               "pros": [{"heading": "Strong parent"}]})
    assert [f["period"] for f in rep["fins"]] == ["FY2025"] and json.loads(rep["pros"]) == ["Strong parent"]
    assert market.fiscal_year("FY26") == "FY2026" and market.fiscal_year("FY 2024") == "FY2024"
    assert market.timely("The issuer has made timely interest payments.") is True
    assert market.timely("Delay in payment") is False and market.timely("") is None


# ── picking ──────────────────────────────────────────────────────────────────
def test_pick_prefers_return_within_the_rules():
    book = _book()
    cands = [C("INEHI0000001", "HIGH", yld=12.6, stock=3), C("INEMI0000001", "MID", yld=12.2),
             C("INELO0000001", "LOW", yld=11.2), C("INEBAD000001", "BAD", yld=14.0, fails=[("Profit", "loss")])]
    r = policy.pick(book, "A", 6 * policy.LAKH, cands, P, {}, TODAY)        # 4.5.0: two positions of the least size
    assert r.chosen and r.amount == 6 * policy.LAKH
    legs = {c.isin: f for c, f in r.chosen.legs}
    assert "INEBAD000001" not in legs and legs.get("INEHI0000001", 0) <= 3 * policy.LAKH   # stock respected
    assert sum(legs.values()) == 6 * policy.LAKH
    assert any(c.isin == "INEBAD000001" for c, _ in r.ruled_out)


def test_family_issuer_limit_blocks_and_partial_amount():
    book = _book()                    # face ₹90 lakh; BBB+ limit 4% ≈ ₹3.6 lakh for a new issuer
    cands = [C("INEONE000001", "ONE", yld=12.6)]
    r = policy.pick(book, "A", 6 * policy.LAKH, cands, P, {}, TODAY)
    assert r.chosen and r.amount == 3 * policy.LAKH and "largest amount" in r.note
    ev = policy.Picker(book, "A", P, {}, TODAY).evaluate([(cands[0], 4 * policy.LAKH)])
    assert not ev.ok and "limit 4%" in ev.why


def test_purchase_floor_and_premium_rules():
    book = _book()
    pk = policy.Picker(book, "A", P, {}, TODAY)
    low = C("INELOW000001", "LOWY", yld=10.0, cpn=10.0)
    ev = pk.evaluate([(low, 3 * policy.LAKH)])
    assert not ev.ok and "purchase floor" in ev.why
    disc = C("INEDIS000001", "DISC", yld=12.5, cpn=10.5, price=97.0)
    assert pk.evaluate([(disc, 3 * policy.LAKH)]).ok       # a discount bond counts its yield as its coupon


def test_small_account_takes_top_ups_only():
    # B holds ₹30 lakh, below ₹40 lakh; a large account D keeps every issuer under its family limit
    # (twelve ₹2.5 lakh positions, so a ₹1 lakh top-up stays inside the account's 12.5% issuer limit)
    book = [h for h in _book() if h.account != "B"]
    book += [H("B", f"SMALL{i:02d}", 2.5e5, 12, 12, "A-" if i % 2 else "BBB+", 1.5 + (i % 4)) for i in range(12)]
    book += [H("D", f"BIG{i:02d}", 10e5, 12, 12, "A-", 1.5 + (i % 4)) for i in range(20)]
    held = next(h for h in book if h.account == "B")
    cands = [C("INENEW000001", "FRESH", yld=12.6), C(held.isin, held.issuer, yld=12.4)]
    r = policy.pick(book, "B", 1 * policy.LAKH, cands, P, {}, TODAY)
    assert r.chosen and [c.isin for c, _ in r.chosen.legs] == [held.isin]


def test_one_isin_per_issuer_and_group_limit():
    book = _book()
    cands = [C("INESAM000001", "SAME", yld=12.6), C("INESAM000002", "SAME", yld=12.5)]
    r = policy.pick(book, "A", 3 * policy.LAKH, cands, P, {}, TODAY)
    assert len({c.issuer for c, _ in r.chosen.legs}) == len(r.chosen.legs) == 1
    groups = {"ISSUER01": "G", "GROUPED": "G"}        # ISSUER01 already ₹5 lakh of ₹90 lakh: 5.6%
    ev = policy.Picker(book, "A", P, groups, TODAY).evaluate([(C("INEGRP000001", "GROUPED"), 3 * policy.LAKH)])
    assert not ev.ok and "group" in ev.why


def test_pick_many_shares_stock():
    book = _book() + [H("C", f"THIRD{i}", 10e5, 12, 12, "A-" if i % 2 else "BBB+", 1.5 + i) for i in range(5)]
    cands = [C("INEONLY00001", "ONLY", yld=12.8, stock=3), C("INEALT000001", "ALT", yld=12.1)]
    res = policy.pick_many(book, [("A", 3 * policy.LAKH), ("C", 3 * policy.LAKH)], cands, P, {}, TODAY)
    took = sum(f for r in res if r.chosen for c, f in r.chosen.legs if c.isin == "INEONLY00001")
    assert took <= 3 * policy.LAKH and [r.account for r in res] == ["A", "C"]


def test_candidate_checks_from_market_rows():
    def bond(**kw):
        b = {"legal": "Sample Finance Limited", "issuer_uuid": "u1", "coupon": 12.0, "frequency": "Monthly",
             "secured": "Senior Secured", "face": 100000.0, "im": 1, "rationale": 1,
             "maturities": json.dumps([[(date.today() + timedelta(days=900)).isoformat(), 100.0]]),
             "calls": "[]", "puts": "[]"}
        b.update(kw)
        return b
    good_fin = [{"period": "FY2024", "pat": 5, "revenue": 100}, {"period": "FY2025", "pat": 6, "revenue": 110}]
    mk = {"offers": [{"isin": "INE000X07011", "name": "x", "price": 99.5, "yield": 12.9, "frequency": "Monthly"},
                     {"isin": "INE000X07029", "name": "y", "price": 95.0, "yield": 12.9, "frequency": "Quarterly"}],
          "bonds": {"INE000X07011": bond(), "INE000X07029": bond(im=0)},
          "quotes": {"INE000X07011": {"stock": 500000.0}, "INE000X07029": {"stock": 0}},
          "reports": {"u1": {"payment_text": "timely payments"}}, "fins": {"u1": good_fin}}
    live = {"INE000X07011": {"agencies": {"CRISIL": {"grade": "BBB+"}}, "outlook": "Stable"},
            "INE000X07029": {"agencies": {"CRISIL": {"grade": "BB"}}}}
    import pandas as pd
    cs = {c.isin: c for c in policy.candidates(mk, live, pd.DataFrame({"issuer": []}), P)}
    assert cs["INE000X07011"].fails == []
    kinds = {k for k, _ in cs["INE000X07029"].fails}
    assert {"Coupon", "Rating", "Documents", "Price", "Stock"} <= kinds


def test_findings_flag_a_broken_limit():
    book = _book() + [H("A", "BIG", 8e5, 12, 12, "BBB", 3.0)]
    rows = policy.findings(policy.monitor(book, P, {}, TODAY), P)
    assert any(r["item"] == "BIG" and r["status"] == "Broken" and r["scope"] == "Family" for r in rows)


def test_policy_numbers_form_covers_every_single_number():
    """3.13.0: every number of the policy that is a single figure has a labelled field; only the tables stay
    JSON."""
    from ui.pages import page_policy
    scalars = {k for k, v in policy.DEFAULTS.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    assert page_policy._IN_FORM == scalars


# ── 3.15.3: return first; a notched bond does not set its issuer's limit ─────
def test_a_notched_bond_does_not_lower_its_issuers_limit():
    """An issuer A- by a full agency keeps its 5% limit though another of its bonds is graded only by
    Infomerics (counted one notch lower, BBB+); with no full-agency grade the notched one sets it."""
    book = _book()
    book.append(policy.Holding("B", "SPLIT", "INESPL000001", 3e5, 3e5, 12, 12, "BBB+", _flows(3e5, 2.5), notched=True))
    m = policy.metrics(book, P, {}, TODAY)
    assert m["issuer_grade"]["SPLIT"] == "BBB+"
    book.append(H("B", "SPLIT", 1e5, 12, 12, "A-", 3.0, isin="INESPL000002"))
    m = policy.metrics(book, P, {}, TODAY)
    assert m["issuer_grade"]["SPLIT"] == "A-" and policy.issuer_limit(m["issuer_grade"]["SPLIT"], P) == 5


def _ev(ely, ladder, shortfall=0.0):
    e = policy.Evaluated(legs=(), ok=True, bends={o: [] for o in (1, 2, 3, 4, 5)}, score=1.0, ely=ely,
                         shortfall=shortfall)
    if ladder:
        e.bends[2] = [("Bucket 12–24 (family)", ladder)]
    return e


def test_return_ranks_ahead_of_the_ladder_targets():
    """POLICY.md §6 (3.15.3): once the rules and the return and credit targets hold, the higher ELY wins
    over a smaller ladder bend; the ladder decides only between sets equal on return."""
    hi, lo = _ev(11.47, 0.14), _ev(10.63, 0.07)
    assert policy.choose([lo, hi], P)[0] is hi
    a, b = _ev(11.47, 0.14), _ev(11.46, 0.07)          # within the 0.02 ELY tie: the ladder decides
    assert policy.choose([a, b], P)[0] is b
    e = _ev(11.0, 0.015)                                 # a hair (within 0.02) is not counted as a bend
    assert policy._n_bends(e, 2, P) == 0


def test_return_targets_still_rank_ahead_of_return():
    """An account-return bend (order 4) still outranks a higher ELY."""
    bent, kept = _ev(11.9, 0.0), _ev(11.2, 0.0)
    bent.bends[4] = [("Account return (coupon)", 0.5)]
    assert policy.choose([bent, kept], P)[0] is kept
