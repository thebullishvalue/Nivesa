# -*- coding: utf-8 -*-
"""
Nivesa — the investment policy (POLICY.md in the data repository), as code.

Given an amount and an account, ``pick`` decides which bonds to buy and how much of each, from the bonds
SMEST offers today (``core.intel``: offers, bond pages, issuer reports) and the live book. ``monitor``
holds the book itself to the same limits and targets. Every number the policy uses is in ``DEFAULTS``
and can be changed in the app (Policy · Settings, stored as the ``policy`` book setting); nothing else
is fixed here.

Sections, as in POLICY.md:
    §1 returns          family floor and cushion, account return, expected-loss yield (ELY), the
                        purchase floor from the 12-month outlook, recovery mode, discount and premium bonds
    §2 health check     the bond (monthly, senior secured, rating, documents, price, options, term, spread)
                        and the issuer (profit, size, payment record, group health)
    §3 issuer mix       issuer limits by rating, group limits, the BBB- share and the A- anchor, after the
                        pick and 90 days ahead, limits already broken grandfathered
    §4 position mix     top-ups and new positions, small accounts, one ISIN per issuer, at most four bonds,
                        stock, ₹1 lakh steps
    §5 maturity spread  rolling buckets 12–24 … 48–66 months, crowded and capped buckets, average life
    §6 choosing         rules; then the fewest and mildest bends of the return and credit targets (order 5
                        to 3); then the highest ELY; then the health score; then the least ladder bend
                        (orders 2 and 1); then entry size, then the emptiest bucket (3.15.3: return first)

Where the code has to choose what POLICY.md leaves open, it says so in a comment marked READING.
"""

from __future__ import annotations

import itertools
import json
import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import median

import pandas as pd

from intel import grades

LAKH = 100_000.0

DEFAULTS: dict = {
    # §1 returns (per cent, the app's basis: nominal annual, compounded monthly)
    "family_floor": 11.5, "family_cushion": 11.75, "account_return": 11.5, "ely_target": 11.25,
    "floor_outlook": 11.75, "floor_min": 11.0, "floor_max": 11.5, "floor_months": 12,
    "discount_price": 99.0, "premium_price": 100.0, "premium_min_yield": 11.0,
    # §2 the bond
    "frequency": "Monthly", "secured": "Senior Secured", "min_rating": "BBB-",
    "price_min": 96.0, "price_max": 101.0, "no_option_months": 12, "term_min_months": 15, "term_max_months": 66,
    "spread_points": 2.0,
    # §2 the issuer
    "revenue_keep": 0.8,
    # §2 rating treatment: family issuer limit (%) and ELY haircut (points a year)
    "issuer_limit": {"AAA": 5, "AA+": 5, "AA": 5, "AA-": 5, "A+": 5, "A": 5, "A-": 5, "BBB+": 4, "BBB": 4, "BBB-": 3},
    "haircut": {"AAA": 0.05, "AA+": 0.05, "AA": 0.05, "AA-": 0.05, "A+": 0.10, "A": 0.15, "A-": 0.25,
                "BBB+": 0.40, "BBB": 0.60, "BBB-": 0.90, "BB+": 1.50, "BB": 2.00, "BB-": 2.50},
    "one_notch_agencies": ["ACUITE", "IVR"], "ignored_agencies": ["BWR"],
    # §3 issuer mix
    "account_issuer": {"min": 10.0, "lakh": 6.0, "max": 12.5},
    "family_group": 7.5, "account_group": {"min": 15.0, "lakh": 9.0, "max": 18.0},
    "low_rated_max": 10.0, "anchor_min": 30.0, "forward_days": 90,
    # §4 position mix (₹ lakh)
    "new_position_aim": 5.0, "new_position_min": 1.0, "small_account": 40.0, "max_bonds": 4, "step": 1.0,
    # §5 maturity spread (months; per cent)
    "buckets": [[12, 24], [24, 36], [36, 48], [48, 66]], "bucket_low": 12.0, "bucket_high": 30.0,
    "crowded": 35.0, "bucket_cap": 45.0, "avg_life_min": 2.0, "account_ladder_min": 50.0,
    "repaid_soon_days": 30,
    # §6 choosing
    "bend_tie": 0.02, "health_tie": 0.10, "ely_tie": 0.02, "account_weight": 0.5,
    "weights": {"issuer": [4, 1.0], "buckets": [2, 5.0], "credit": [2, 1.0], "return": [2, 0.10], "life": [1, 0.25]},
    # search size: the most sets tried for one account (the shortlist shrinks to stay under it)
    "search_budget": 1_000_000,
}

#: POLICY.md §6 step 2: the order targets bend in, first to last.
BEND_ORDER = (("life", 1), ("buckets", 2), ("cushion", 3), ("account_return", 4), ("anchor_ely", 5))


def params(overrides: "dict | str | None" = None) -> dict:
    """The policy's numbers: DEFAULTS with the user's changes (a dict, or the JSON of the ``policy`` setting)."""
    p = json.loads(json.dumps(DEFAULTS))
    if isinstance(overrides, str):
        try:
            overrides = json.loads(overrides)
        except ValueError:
            overrides = {}
    for k, v in (overrides or {}).items():
        if k in p:
            p[k] = v
    return p


def saved_params() -> dict:
    from core.extras import setting
    return params(setting("policy"))


# ── yields and ratings ───────────────────────────────────────────────────────
def app_basis(quoted_pct: "float | None") -> "float | None":
    """A platform's effective annual yield on the app's basis (nominal annual, compounded monthly)."""
    if quoted_pct is None:
        return None
    return 12 * ((1 + quoted_pct / 100) ** (1 / 12) - 1) * 100


def notch_down(grade: str) -> str:
    i = grades.SCALE.index(grade) if grade in grades.SCALE else None
    return grades.SCALE[i + 1] if i is not None and i + 1 < len(grades.SCALE) else grade


def policy_rating(live: "dict | None", p: dict) -> "tuple[str | None, str]":
    """(grade for limits and ELY, why). The lowest agency, Brickwork-only ignored; a grade from Acuité or
    Infomerics alone counts one notch lower."""
    if not live:
        return None, "no rating"
    ags = {a: r for a, r in (live.get("agencies") or {}).items() if a not in p["ignored_agencies"]}
    if not ags:
        return None, "rated only by an ignored agency"
    low = max(ags.values(), key=lambda r: grades.rank(r["grade"]))
    g = low["grade"]
    if set(ags) <= set(p["one_notch_agencies"]):
        return notch_down(g), f"{g} from {'/'.join(sorted(ags))} only, counted one notch lower"
    return g, ""


def at_least(grade: "str | None", floor: str) -> bool:
    return bool(grade) and grades.rank(grade) <= grades.rank(floor)


def haircut(grade: "str | None", p: dict) -> float:
    if not grade:
        return max(p["haircut"].values())
    return float(p["haircut"].get(grade, max(p["haircut"].values())))


def issuer_limit(grade: "str | None", p: dict) -> float:
    return float(p["issuer_limit"].get(grade, 0.0)) if grade else 0.0


# ── principal flows ──────────────────────────────────────────────────────────
def _months(d: date, today: date) -> float:
    return (d - today).days / (365.25 / 12)


def bucket_of(months: float, p: dict) -> int:
    """-1 for 0–12 months (money coming back, shown only), else the index into p['buckets']; beyond the last
    bucket counts in the last."""
    bs = p["buckets"]
    if months < bs[0][0]:
        return -1
    for i, (lo, hi) in enumerate(bs):
        if lo <= months < hi:
            return i
    return len(bs) - 1


@dataclass
class Holding:
    """One position, or one bond in a pick, reduced to what the policy measures. ``flows`` are its future
    principal repayments [(date, ₹)], those within the repaid-soon window already dropped; ``face`` is
    what is left after them."""
    account: str
    issuer: str
    isin: str
    face: float
    cost: float
    coupon: float           # per cent
    yld: float              # per cent, app basis
    grade: "str | None"
    flows: list
    new: bool = False
    notched: bool = False   # graded only by an agency counted one notch lower (Acuité, Infomerics)


def held_flows(df: pd.DataFrame, today: date) -> "dict[tuple, list]":
    from core.bonds import generate_amortizing_schedule
    from core.views import _day
    out = {}
    for _, r in df.iterrows():
        flows = [(cf["date"], cf["principal"]) for cf in generate_amortizing_schedule(
            r["position_face_value"], r["coupon_rate"], r["frequency"], r["maturity_date"], r["amort_installment"],
            r["amort_months"], principal_plan=r.get("principal_plan"), coupon_day=_day(r.get("coupon_day")),
            coupon_dc=r.get("day_count"), issue_date=r.get("issue_date")) if cf["principal"] > 0]
        out[(r["bond_id"], r["account"])] = [(d if isinstance(d, date) else pd.Timestamp(d).date(), a) for d, a in flows]
    return out


def book_holdings(df: pd.DataFrame, live: dict, p: dict, today: "date | None" = None) -> "list[Holding]":
    today = today or date.today()
    soon = today + timedelta(days=p["repaid_soon_days"])
    flows = held_flows(df, today)
    out = []
    for _, r in df.iterrows():
        fl = [(d, a) for d, a in flows[(r["bond_id"], r["account"])] if d > soon]
        face = float(r["position_face_value"])
        left = sum(a for _, a in fl) if fl else 0.0
        if left <= 0:
            continue
        g, why = policy_rating(live.get(r["isin"]), p)
        notched = "notch lower" in why
        g = g or (grades.parse(str(r["credit_rating"]))[0])
        cost = float(r["cost_basis"]) * (left / face if face > 0 else 1.0)
        out.append(Holding(r["account"], r["issuer"], r["isin"], left, cost, float(r["coupon_rate"]) * 100,
                           float(r["yield_to_cost"]) * 100, g, fl, notched=notched))
    return out


# ── a scope's metrics ────────────────────────────────────────────────────────
def _agg(hs: "list[Holding]", p: dict, groups: dict, today: date) -> dict:
    """The additive sums behind a scope's metrics; two scopes' sums add (``_plus``)."""
    fwd = today + timedelta(days=p["forward_days"])
    nb = len(p["buckets"])
    a = {"F": 0.0, "C": 0.0, "Fc": 0.0, "Cy": 0.0, "Ce": 0.0, "F90": 0.0, "low": 0.0, "anchor": 0.0,
         "tot": 0.0, "life": 0.0, "back12": 0.0, "bk": [0.0] * nb, "iss": {}, "iss90": {}, "grp": {}, "grp90": {},
         "grade": {}, "grade_n": {}}
    for h in hs:
        f90 = sum(x for d, x in h.flows if d > fwd)
        a["F"] += h.face
        a["C"] += h.cost
        a["Fc"] += h.face * h.coupon
        a["Cy"] += h.cost * h.yld
        a["Ce"] += h.cost * (h.yld - haircut(h.grade, p))
        a["F90"] += f90
        a["iss"][h.issuer] = a["iss"].get(h.issuer, 0.0) + h.face
        a["iss90"][h.issuer] = a["iss90"].get(h.issuer, 0.0) + f90
        g = groups.get(h.issuer)
        if g:
            a["grp"][g] = a["grp"].get(g, 0.0) + h.face
            a["grp90"][g] = a["grp90"].get(g, 0.0) + f90
        # READING (3.15.3): an issuer's limit follows its lowest rating from an agency that counts in full;
        # a bond graded only by Acuité or Infomerics (one notch lower) sets the issuer's grade only when no
        # other agency rates the issuer — its notch is about that rating, not the issuer.
        gk = "grade_n" if h.notched else "grade"
        cur = a[gk].get(h.issuer)
        if h.grade and (cur is None or grades.rank(h.grade) > grades.rank(cur)):
            a[gk][h.issuer] = h.grade
        if not at_least(h.grade, p["min_rating"]) or h.grade == p["min_rating"]:
            a["low"] += h.face
        if at_least(h.grade, "A-"):
            a["anchor"] += h.face
        for d, x in h.flows:
            mo = _months(d, today)
            a["tot"] += x
            a["life"] += x * mo / 12
            b = bucket_of(mo, p)
            if b < 0:
                a["back12"] += x
            else:
                a["bk"][b] += x
    return a


def _plus(a: dict, b: dict, only_b: bool = False) -> dict:
    """Two scopes' sums added. ``only_b`` keeps, in the issuer and group sums, just the names in ``b`` (a
    pick's own): all the search reads of them (3.15.3, for speed — the family's dicts are not copied)."""
    out = {k: a[k] + b[k] for k in ("F", "C", "Fc", "Cy", "Ce", "F90", "low", "anchor", "tot", "life", "back12")}
    out["bk"] = [x + y for x, y in zip(a["bk"], b["bk"])]
    for k in ("iss", "iss90", "grp", "grp90"):
        if only_b:
            out[k] = {i: a[k].get(i, 0.0) + v for i, v in b[k].items()}
            continue
        d = dict(a[k])
        for i, v in b[k].items():
            d[i] = d.get(i, 0.0) + v
        out[k] = d
    for gk in ("grade", "grade_n"):
        g = dict(a[gk])
        for i, v in b[gk].items():
            if i not in g or grades.rank(v) > grades.rank(g[i]):
                g[i] = v
        out[gk] = g
    return out


def _finish(a: dict, only: "set | None" = None) -> dict:
    """Shares from sums. ``only`` limits the issuer and group shares worked out to those names (the search
    needs only the pick's own; the others can only fall when money is added elsewhere)."""
    F, F90 = a["F"], a["F90"]
    sel = (lambda d: d) if only is None else (lambda d: {k: v for k, v in d.items() if k in only})
    ladder = sum(a["bk"])
    return {"face": F, "cost": a["C"], "coupon": a["Fc"] / F if F else 0.0, "yield": a["Cy"] / a["C"] if a["C"] else 0.0,
            "ely": a["Ce"] / a["C"] if a["C"] else 0.0,
            "issuer": {k: v / F * 100 for k, v in sel(a["iss"]).items()} if F else {},
            "issuer90": {k: (v / F90 * 100 if F90 else 0.0) for k, v in sel(a["iss90"]).items()},
            "group": {k: v / F * 100 for k, v in sel(a["grp"]).items()} if F else {},
            "group90": {k: (v / F90 * 100 if F90 else 0.0) for k, v in sel(a["grp90"]).items()},
            "issuer_grade": {**a["grade_n"], **a["grade"]}, "low": a["low"] / F * 100 if F else 0.0,
            "anchor": a["anchor"] / F * 100 if F else 0.0,
            "buckets": [b / ladder * 100 if ladder else 0.0 for b in a["bk"]], "bucket_rupees": list(a["bk"]),
            "back12": a["back12"], "back12_share": a["back12"] / a["tot"] * 100 if a["tot"] else 0.0,
            "life": a["life"] / a["tot"] if a["tot"] else 0.0, "face90": F90}


def metrics(hs: "list[Holding]", p: dict, groups: dict, today: "date | None" = None) -> dict:
    """Everything §1–§5 measure for one scope (the family, or one account)."""
    return _finish(_agg(hs, p, groups, today or date.today()))


def account_issuer_limit(face: float, p: dict) -> float:
    a = p["account_issuer"]
    return min(a["max"], max(a["min"], a["lakh"] * LAKH / face * 100 if face else a["max"]))


def account_group_limit(face: float, p: dict) -> float:
    a = p["account_group"]
    return min(a["max"], max(a["min"], a["lakh"] * LAKH / face * 100 if face else a["max"]))


def purchase_floor(hs: "list[Holding]", p: dict, today: "date | None" = None) -> dict:
    """§1: the rate that keeps the family's 12-month outlook at ``floor_outlook``: the book less all principal
    due in ``floor_months``, that principal reinvested at the floor; clamped to [floor_min, floor_max]. Coupon
    on face, yield on cost."""
    today = today or date.today()
    end = today + timedelta(days=round(p["floor_months"] * 365.25 / 12))
    F = sum(h.face for h in hs)
    C = sum(h.cost for h in hs)
    due_f = sum(a for h in hs for d, a in h.flows if d <= end)
    due_c = sum(h.cost * (sum(a for d, a in h.flows if d <= end) / h.face) for h in hs if h.face)
    keep_c = sum(h.coupon * (h.face - sum(a for d, a in h.flows if d <= end)) for h in hs)
    keep_y = sum(h.yld * (h.cost - h.cost * sum(a for d, a in h.flows if d <= end) / h.face) for h in hs if h.face)
    tgt = p["floor_outlook"]
    out = {}
    for k, keep, base, due in (("coupon", keep_c, F, due_f), ("yield", keep_y, C, due_c)):
        x = (tgt * base - keep) / due if due > 0 else p["floor_min"]
        out[k] = min(p["floor_max"], max(p["floor_min"], x))
        out[k + "_raw"] = x
        out[k + "_outlook_at_min"] = (keep + due * p["floor_min"]) / base if base else 0.0
    out["due"] = due_f
    return out


# ── the market: candidates and their checks ──────────────────────────────────
@dataclass
class Candidate:
    isin: str
    issuer: str            # the ledger's name when the book holds the issuer, else SMEST's legal name
    legal: str
    name: str
    price: float
    yld: float             # app basis
    quoted: float
    coupon: float
    grade: "str | None"
    grade_note: str
    outlook: "str | None"
    watch: "str | None"
    stock: float           # ₹ face on offer
    face_unit: float
    out_frac: float        # face outstanding per unit as a share of original face
    flows_per_face: list   # [(date, share of the outstanding face)]
    calls: list
    puts: list
    final: "date | None"
    fails: list = field(default_factory=list)        # [(check, why)] — any one rules it out
    notes: list = field(default_factory=list)
    spread_out: bool = False

    @property
    def ely(self) -> float:
        return self.yld - self._hc

    _hc: float = 0.0


def _d(s) -> "date | None":
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def issuer_checks(fins: "list[dict]", report: "dict | None", p: dict) -> "list[tuple[str, str]]":
    """§2 the issuer: profit, size, payment record. ``fins`` are [{period, revenue, pat}] oldest first."""
    fails = []
    if not report:
        return [("Issuer report", "SMEST shows no issuer report")]
    pats = [f["pat"] for f in fins if f.get("pat") is not None]
    if not pats:
        fails.append(("Profit", "no profit figure"))
    else:
        last3 = pats[-3:]
        if pats[-1] <= 0:
            fails.append(("Profit", f"loss in the latest year ({fins[-1]['period']}: {pats[-1]:g} Cr)"))
        elif sum(1 for x in last3 if x > 0) < min(2, len(last3)):
            fails.append(("Profit", "profitable in fewer than two of the last three years"))
    revs = [f["revenue"] for f in fins if f.get("revenue") is not None]
    if len(revs) >= 2 and revs[-2] > 0 and revs[-1] < p["revenue_keep"] * revs[-2]:
        fails.append(("Size", f"revenue fell to {revs[-1] / revs[-2]:.0%} of the year before"))
    from intel.sources.market import timely
    t = timely(report.get("payment_text"))
    if t is False:
        fails.append(("Payment record", report.get("payment_text") or "not timely"))
    elif t is None:
        fails.append(("Payment record", "no payment record shown"))
    return fails


def candidates(market: dict, live: dict, book: pd.DataFrame, p: dict, today: "date | None" = None) -> "list[Candidate]":
    """Today's monthly offers with every §2 check. ``market`` is core.intel.market()."""
    from intel import names
    today = today or date.today()
    held_names = sorted(set(book["issuer"])) if book is not None and len(book) else []
    out = []
    for o in market["offers"]:
        b = market["bonds"].get(o["isin"])
        if not b:
            continue
        legal = b.get("legal") or o.get("name") or ""
        issuer = next((h for h in held_names if names.same(h, legal)), legal.upper())
        mats = [(_d(d), a) for d, a in json.loads(b.get("maturities") or "[]")]
        fut = [(d, a) for d, a in mats if d and d > today and a]
        frac = sum(a for _, a in fut) / 100 if fut else 0.0
        q = market["quotes"].get(o["isin"]) or {}
        g, note = policy_rating(live.get(o["isin"]), p)
        lv = live.get(o["isin"]) or {}
        c = Candidate(
            isin=o["isin"], issuer=issuer, legal=legal, name=o.get("name") or "", price=float(o.get("price") or 0),
            yld=app_basis(o.get("yield")) or 0.0, quoted=float(o.get("yield") or 0), coupon=float(b.get("coupon") or 0),
            grade=g, grade_note=note, outlook=lv.get("outlook"), watch=lv.get("watch"),
            stock=float(q.get("stock") or 0.0), face_unit=float(b.get("face") or 0) * frac, out_frac=frac,
            flows_per_face=[(d, a / (frac * 100)) for d, a in fut] if frac else [],
            calls=[x for x in (_d(s) for s in json.loads(b.get("calls") or "[]")) if x],
            puts=[x for x in (_d(s) for s in json.loads(b.get("puts") or "[]")) if x],
            final=max((d for d, _ in fut), default=None))
        c._hc = haircut(g, p)
        if note:
            c.notes.append(note)
        f = c.fails
        if (o.get("frequency") or "").lower() != p["frequency"].lower():
            f.append(("Coupon", f"pays {o.get('frequency')}"))
        if (b.get("secured") or "") != p["secured"]:
            f.append(("Security", b.get("secured") or "not stated"))
        if not g or not at_least(g, p["min_rating"]):
            f.append(("Rating", f"{g or 'unrated'} is below {p['min_rating']}"))
        if (c.outlook or "").lower() == "negative" or c.watch:
            f.append(("Rating", f"outlook {c.outlook or ''} {('watch ' + c.watch) if c.watch else ''}".strip()))
        if not (b.get("im") and b.get("rationale")):
            f.append(("Documents", "information memorandum or rating rationale not on SMEST"))
        if not (p["price_min"] <= c.price <= p["price_max"]):
            f.append(("Price", f"clean price {c.price:.2f}"))
        soon = today + timedelta(days=round(p["no_option_months"] * 365.25 / 12))
        opt = [x for x in c.calls + c.puts if today < x <= soon]
        if opt:
            f.append(("Call or put", f"option on {min(opt):%d %b %Y}"))
        if c.final is None:
            f.append(("Term", "no maturity on SMEST"))
        else:
            mo = _months(c.final, today)
            if not (p["term_min_months"] <= mo <= p["term_max_months"]):
                f.append(("Term", f"{mo / 12:.1f} years to final maturity"))
        if c.price > p["premium_price"] and c.yld < p["premium_min_yield"]:
            f.append(("Premium bond", f"yield {c.yld:.2f}% above par"))
        if c.stock <= 0:
            f.append(("Stock", "none on offer"))
        rep = market["reports"].get(b.get("issuer_uuid"))
        f.extend(issuer_checks(market["fins"].get(b.get("issuer_uuid"), []), rep, p))
        out.append(c)
    # §2 spread check: median yield of the day's monthly secured offers of the same grade
    by_grade: dict = {}
    for c in out:
        if not any(k in ("Coupon", "Security") for k, _ in c.fails) and c.grade:
            by_grade.setdefault(c.grade, []).append(c.yld)
    for c in out:
        ys = by_grade.get(c.grade) or []
        if len(ys) >= 3 and c.yld > median(ys) + p["spread_points"]:
            c.spread_out = True
            c.fails.append(("Spread", f"yield {c.yld:.2f}% is {c.yld - median(ys):.2f} points above the {c.grade} "
                                      f"median {median(ys):.2f}%"))
    return out


def group_health_fails(cands: "list[Candidate]", held_health: "dict[str, list]", groups: dict) -> None:
    """§2 group health: an issuer whose group includes a held issuer failing its own checks is left out."""
    for c in cands:
        g = groups.get(c.issuer)
        if not g:
            continue
        bad = [i for i, fails in held_health.items() if groups.get(i) == g and i != c.issuer and fails]
        if bad:
            c.fails.append(("Group health", f"{', '.join(bad)} in the {g} group fails its own checks"))


# ── evaluating a set ─────────────────────────────────────────────────────────
def _bends(before: dict, after: dict, acc_before: dict, acc_after: dict, acct_ladder: bool, p: dict) -> dict:
    """{order: [(target, bend)]}: each target's miss after, less what it already missed before."""
    out = {o: [] for _, o in BEND_ORDER}

    def add(order, name, mb, ma, band):
        bend = ma if mb <= 1e-9 else max(0.0, ma - mb)
        if bend > 1e-9:
            out[order].append((name, bend / band))

    def life(m):
        return max(0.0, p["avg_life_min"] - m["life"])

    def bucket(m, i):
        s = m["buckets"][i]
        return max(0.0, p["bucket_low"] - s, s - p["bucket_high"])

    band = p["bucket_high"] - p["bucket_low"]
    sc = p["weights"]
    add(1, "Average life (family)", life(before), life(after), sc["life"][1])
    for i, (lo, hi) in enumerate(p["buckets"]):
        add(2, f"Bucket {lo}–{hi} (family)", bucket(before, i), bucket(after, i), band)
    if acct_ladder:
        add(1, "Average life (account)", life(acc_before), life(acc_after), sc["life"][1])
        for i, (lo, hi) in enumerate(p["buckets"]):
            add(2, f"Bucket {lo}–{hi} (account)", bucket(acc_before, i), bucket(acc_after, i), band)
    for k in ("coupon", "yield"):
        add(3, f"Family cushion ({k})", max(0, p["family_cushion"] - before[k]), max(0, p["family_cushion"] - after[k]),
            sc["return"][1])
        add(4, f"Account return ({k})", max(0, p["account_return"] - acc_before[k]),
            max(0, p["account_return"] - acc_after[k]), sc["return"][1])
    add(5, "A- or better (family)", max(0, p["anchor_min"] - before["anchor"]), max(0, p["anchor_min"] - after["anchor"]), 1.0)
    add(5, "A- or better (account)", max(0, p["anchor_min"] - acc_before["anchor"]),
        max(0, p["anchor_min"] - acc_after["anchor"]), 1.0)
    add(5, "Family ELY", max(0, p["ely_target"] - before["ely"]), max(0, p["ely_target"] - after["ely"]), sc["return"][1])
    return out


def health(m: dict, p: dict, *, account: bool, limit_fn=None, ladder: bool = True) -> float:
    """§6 step 3: the target misses of one scope, each over its scale, weighted."""
    w = p["weights"]
    iss = 0.0
    for key in ("issuer", "issuer90"):
        tot = 0.0
        for i, s in m[key].items():
            lim = limit_fn(i) if limit_fn else issuer_limit(m["issuer_grade"].get(i), p)
            tot += max(0.0, s - lim)
        iss = max(iss, tot)
    bk = sum(max(0.0, p["bucket_low"] - s, s - p["bucket_high"]) for s in m["buckets"]) if ladder else 0.0
    cr = max(0.0, p["anchor_min"] - m["anchor"]) + max(0.0, m["low"] - p["low_rated_max"])
    tgt = p["account_return"] if account else p["family_cushion"]
    rt = max(0.0, tgt - m["coupon"]) + max(0.0, tgt - m["yield"])
    lf = max(0.0, p["avg_life_min"] - m["life"]) if ladder else 0.0
    return (w["issuer"][0] * iss / w["issuer"][1] + w["buckets"][0] * bk / w["buckets"][1]
            + w["credit"][0] * cr / w["credit"][1] + w["return"][0] * rt / w["return"][1] + w["life"][0] * lf / w["life"][1])


@dataclass
class Evaluated:
    legs: tuple                       # ((Candidate, face ₹), ...)
    ok: bool
    why: str = ""
    after: dict = field(default_factory=dict)
    acc_after: dict = field(default_factory=dict)
    bends: dict = field(default_factory=dict)
    score: float = 0.0
    ely: float = 0.0
    coupon: float = 0.0
    yld: float = 0.0
    shortfall: float = 0.0
    empty_fill: float = 0.0


def _holding(c: Candidate, account: str, face: float, held_isins: set) -> Holding:
    return Holding(account, c.issuer, c.isin, face, face * c.price / 100, c.coupon, c.yld, c.grade,
                   [(d, face * s) for d, s in c.flows_per_face], new=c.isin not in held_isins,
                   notched="notch lower" in (c.grade_note or ""))


class Picker:
    """One account's search. Built once per pick; ``evaluate`` tests one set against every rule."""

    def __init__(self, book: "list[Holding]", account: str, p: dict, groups: dict, today: "date | None" = None):
        self.p, self.groups, self.account = p, groups, account
        self.today = today or date.today()
        self.book = book
        self.acc = [h for h in book if h.account == account]
        self.held_isins = {h.isin for h in self.acc}
        self._fam = _agg(book, p, groups, self.today)
        self._acc = _agg(self.acc, p, groups, self.today)
        self.before = _finish(self._fam)
        self.acc_before = _finish(self._acc)
        self._leg: dict = {}
        self.floor = purchase_floor(book, p, self.today)
        self.recovery = self.before["coupon"] < p["family_floor"] or self.before["yield"] < p["family_floor"]
        empt = min(range(len(p["buckets"])), key=lambda i: self.before["buckets"][i])
        self.emptiest = empt

    @staticmethod
    def _full(before: dict, after: dict) -> dict:
        m = dict(after)
        for key, fk in (("issuer", "face"), ("issuer90", "face90"), ("group", "face"), ("group90", "face90")):
            r = before[fk] / after[fk] if after[fk] else 0.0
            d = {k: v * r for k, v in before[key].items()}
            d.update(after[key])
            m[key] = d
        return m

    def acc_ladder(self, face: float) -> bool:
        return face >= self.p["account_ladder_min"] * LAKH

    def evaluate(self, legs) -> Evaluated:
        p = self.p
        ev = Evaluated(legs=tuple(legs), ok=False)
        # §1 the purchase floor first: it needs only the legs, and most sets fail here (3.15.3, for speed)
        total_f = sum(f for _, f in legs)
        cost = sum(f * c.price / 100 for c, f in legs)
        cpn = sum((c.yld if c.price <= p["discount_price"] else c.coupon) * f for c, f in legs) / total_f
        yl = sum(f * c.price / 100 * c.yld for c, f in legs) / cost
        if cpn < self.floor["coupon"] - 1e-9 or yl < self.floor["yield"] - 1e-9:
            ev.coupon, ev.yld = cpn, yl
            ev.why = f"below the purchase floor ({cpn:.2f}% / {yl:.2f}% against {self.floor['coupon']:.2f}% / " \
                     f"{self.floor['yield']:.2f}%)"
            return ev
        add = [_holding(c, self.account, f, self.held_isins) for c, f in legs]
        leg_agg = None
        for (c, f), h in zip(legs, add):
            k = (c.isin, f)
            if k not in self._leg:
                self._leg[k] = _agg([h], p, self.groups, self.today)
            leg_agg = self._leg[k] if leg_agg is None else _plus(leg_agg, self._leg[k])
        # §1 the pick's own averages (a discount bond may count its yield as its coupon), checked above
        ev.coupon, ev.yld = cpn, yl
        ev.ely = sum(h.cost * (h.yld - haircut(h.grade, p)) for h in add) / cost
        names_ = {h.issuer for h in add} | {self.groups[h.issuer] for h in add if h.issuer in self.groups}
        after = _finish(_plus(self._fam, leg_agg, only_b=True), names_)
        acc_after = _finish(_plus(self._acc, leg_agg, only_b=True), names_)
        ev.after, ev.acc_after = after, acc_after
        if self.recovery:
            if cpn < p["family_floor"] or yl < p["family_floor"] or after["coupon"] < self.before["coupon"] - 1e-9 \
                    or after["yield"] < self.before["yield"] - 1e-9:
                ev.why = "recovery mode: the pick must lift the family back toward the floor"
                return ev
        elif after["coupon"] < p["family_floor"] - 1e-9 or after["yield"] < p["family_floor"] - 1e-9:
            ev.why = f"family below {p['family_floor']}% after the pick"
            return ev
        # §4 small accounts take top-ups only
        if acc_after["face"] < p["small_account"] * LAKH and any(h.new for h in add):
            ev.why = f"account below ₹{p['small_account']:g} lakh takes top-ups only"
            return ev
        # §3 issuer and group limits, after and 90 days ahead; a limit already broken is grandfathered
        acc_lim = account_issuer_limit(acc_after["face"], p)
        acc_glim = account_group_limit(acc_after["face"], p)
        for h in add:
            i = h.issuer
            for scope, b, a, lim in (("family", self.before, after, issuer_limit(after["issuer_grade"].get(i), p)),
                                     ("account", self.acc_before, acc_after, acc_lim)):
                for key in ("issuer", "issuer90"):
                    if a[key].get(i, 0) > lim + 1e-9:
                        ev.why = f"{i} would be {a[key][i]:.1f}% of the {scope}" \
                                 f"{' in 90 days' if key == 'issuer90' else ''} (limit {lim:g}%)"
                        return ev
            g = self.groups.get(i)
            if g:
                for scope, a, lim in (("family", after, p["family_group"]), ("account", acc_after, acc_glim)):
                    for key in ("group", "group90"):
                        if a[key].get(g, 0) > lim + 1e-9:
                            ev.why = f"the {g} group would be {a[key][g]:.1f}% of the {scope} (limit {lim:g}%)"
                            return ev
        if any(not at_least(h.grade, p["min_rating"]) or h.grade == p["min_rating"] for h in add):
            for scope, b, a in (("family", self.before, after), ("account", self.acc_before, acc_after)):
                if a["low"] > p["low_rated_max"] + 1e-9:
                    ev.why = f"{p['min_rating']} and below would be {a['low']:.1f}% of the {scope}"
                    return ev
        # §5 crowded and capped buckets (the account's ladder only from account_ladder_min)
        scopes = [("family", self.before, after)]
        if self.acc_ladder(acc_after["face"]):
            scopes.append(("account", self.acc_before, acc_after))
        into = set()
        for h in add:
            for d, a in h.flows:
                b = bucket_of(_months(d, self.today), p)
                if b >= 0 and a > 0:
                    into.add(b)
        for scope, b, a in scopes:
            for i in into:
                lo, hi = p["buckets"][i]
                if a["buckets"][i] > p["crowded"] + 1e-9:
                    ev.why = f"bucket {lo}–{hi} months would be {a['buckets'][i]:.1f}% of the {scope} (crowded above " \
                             f"{p['crowded']:g}%)"
                    return ev
        ev.ok = True
        ev.bends = _bends(self.before, after, self.acc_before, acc_after, self.acc_ladder(acc_after["face"]), p)
        # READING: the issuer-mix miss counts every issuer; those outside the pick keep their sums, so their
        # shares are the before-shares scaled by the face before over the face after.
        ev.score = health(self._full(self.before, after), p, account=False) + p["account_weight"] * health(
            self._full(self.acc_before, acc_after), p, account=True, limit_fn=lambda _i: acc_lim,
            ladder=self.acc_ladder(acc_after["face"]))
        ev.shortfall = sum(max(0.0, p["new_position_aim"] - f / LAKH) / p["new_position_aim"]
                           for (c, f), h in zip(legs, add) if h.new)
        ev.empty_fill = sum(a for h in add for d, a in h.flows if bucket_of(_months(d, self.today), p) == self.emptiest)
        return ev


#: 3.15.3: the targets compared before return (POLICY.md §6 step 2); the ladder targets (orders 2 and 1) are
#: compared after it (step 5). The ladder's hard limits (crowded and capped buckets) are rules and always hold.
BEFORE_RETURN = (5, 4, 3)
LADDER = (2, 1)


def choose(evs: "list[Evaluated]", p: dict) -> "list[Evaluated]":
    """§6 steps 2–6: the passing sets in the policy's order of preference (best first)."""
    pool = [e for e in evs if e.ok]
    if not pool:
        return []
    for order in BEFORE_RETURN:
        # a bend within the tie (0.02) is a hair, not a bend: it is not counted, though its amount is
        cnt = {id(e): _n_bends(e, order, p) for e in pool}
        lo = min(cnt.values())
        pool = [e for e in pool if cnt[id(e)] == lo]
        amt = {id(e): sum(b for _, b in e.bends[order]) for e in pool}
        lo = min(amt.values())
        pool = [e for e in pool if amt[id(e)] <= lo + p["bend_tie"]]
    top = max(e.ely for e in pool)
    pool = [e for e in pool if e.ely >= top - p["ely_tie"]]
    best = min(e.score for e in pool)
    pool = [e for e in pool if e.score <= best + p["health_tie"]]
    pool.sort(key=lambda e: (round(_ladder(e) / p["bend_tie"]), round(e.shortfall, 6), -e.empty_fill, -e.ely))
    return pool


def _ladder(e: Evaluated) -> float:
    return sum(b for o in LADDER for _, b in e.bends[o])


def _n_bends(e: Evaluated, order: int, p: dict) -> int:
    return sum(1 for _, b in e.bends[order] if b > p["bend_tie"] + 1e-12)


def rank_key(e: Evaluated, p: dict) -> tuple:
    """A total order close to ``choose``'s (return and credit bends, ELY, health, ladder bends, entry size), for
    ranking every passing set — used to find substitutes. Amounts are rounded to the ties the policy allows."""
    k = []
    for order in BEFORE_RETURN:
        k += [_n_bends(e, order, p), round(sum(b for _, b in e.bends[order]) / p["bend_tie"])]
    return tuple(k) + (-round(e.ely / p["ely_tie"]), round(e.score / p["health_tie"]), round(_ladder(e) / p["bend_tie"]),
                       round(e.shortfall, 6), -e.empty_fill)


def consume_stock(cands: "list[Candidate]", res: "PickResult") -> "list[Candidate]":
    """The candidates with a pick's amounts taken off their stock, for picking the next account."""
    import copy
    taken = {c.isin: f for c, f in (res.chosen.legs if res.chosen else ())}
    out = []
    for c in cands:
        if c.isin in taken:
            c = copy.copy(c)
            c.stock = max(0.0, c.stock - taken[c.isin])
        out.append(c)
    return out


def pick_many(book: "list[Holding]", asks: "list[tuple[str, float]]", cands: "list[Candidate]", p: dict, groups: dict,
              today: "date | None" = None) -> "list[PickResult]":
    """Several accounts. POLICY.md §6 searches them together; this picks them one after another, each
    against the book with the earlier picks added and the stock they took removed, so they never compete
    for the same stock."""
    def run(order):
        out, b, c = [], book, cands
        for acct, amt in order:
            r = pick(b, acct, amt, c, p, groups, today)
            out.append(r)
            b = apply_pick(b, r)
            c = consume_stock(c, r)
        return out

    def merit(res):
        # 3.15.3: the orders are compared the way §6 compares sets — most placed, then the return and credit
        # bends (order 5 to 3: count, then amount), then the expected-loss yield, then the ladder bends
        placed = sum(r.amount for r in res)
        key = [-placed]
        for order in BEFORE_RETURN:
            key += [sum(_n_bends(r.chosen, order, p) for r in res if r.chosen),
                    round(sum(b for r in res if r.chosen for _, b in r.chosen.bends[order]) / p["bend_tie"])]
        cost = sum(c.price / 100 * f for r in res if r.chosen for c, f in r.chosen.legs)
        ely = sum(c.price / 100 * f * c.ely for r in res if r.chosen for c, f in r.chosen.legs) / cost if cost else 0
        lad = sum(_ladder(r.chosen) for r in res if r.chosen)
        return tuple(key) + (-round(ely / p["ely_tie"]), round(lad / p["bend_tie"]))

    # READING: with up to three accounts every order is tried and the one that places the most money (then
    # bends least, then earns the most) is kept, so one account's pick does not starve another's.
    orders = list(itertools.permutations(asks)) if len(asks) <= 3 else [tuple(sorted(asks, key=lambda x: -x[1]))]
    best = min((run(o) for o in orders), key=merit)
    pos = {a: i for i, (a, _) in enumerate(asks)}
    return sorted(best, key=lambda r: pos[r.account])


def _compositions(total: int, k: int, caps: "list[int]"):
    """Ways to split ``total`` steps over ``k`` bonds, each at least one step and at most its cap."""
    if k == 1:
        if 1 <= total <= caps[0]:
            yield (total,)
        return
    for first in range(1, min(caps[0], total - (k - 1)) + 1):
        for rest in _compositions(total - first, k - 1, caps[1:]):
            yield (first,) + rest


def _count(n: int, steps: int, kmax: int) -> int:
    return sum(math.comb(n, k) * math.comb(steps - 1, k - 1) for k in range(1, min(kmax, n, steps) + 1))


@dataclass
class PickResult:
    account: str
    amount: float
    chosen: "Evaluated | None"
    ranked: list
    picker: "Picker"
    shortlist: list
    ruled_out: list               # [(Candidate, reason)] — candidates that fail a §2 check
    tried: int
    substitutes: dict             # isin → Candidate
    note: str = ""


def pick(book: "list[Holding]", account: str, amount: float, cands: "list[Candidate]", p: dict, groups: dict,
         today: "date | None" = None) -> PickResult:
    """POLICY.md §6 for one account. ``amount`` in ₹. When nothing passes for the full amount, the largest
    amount in steps for which a set passes, chosen the same way."""
    pk = Picker(book, account, p, groups, today)
    step = p["step"] * LAKH
    good = [c for c in cands if not c.fails]
    ruled = [(c, "; ".join(f"{k}: {w}" for k, w in c.fails)) for c in cands if c.fails]
    # one ISIN per issuer: keep each issuer's best ISINs (a held ISIN is a top-up, so it always stays)
    good.sort(key=lambda c: (-(c.isin in pk.held_isins), -c.ely))
    steps_full = int(round(amount / step))
    result = None
    for steps in range(steps_full, 0, -1):
        n = len(good)
        while n > 1 and _count(n, steps, p["max_bonds"]) > p["search_budget"]:
            n -= 1
        short = good[:n]
        # READING: a shortlist cut by ELY alone would drop the A- or better bonds the anchor target may
        # need; the best few of them are always kept, in place of the shortlist's weakest.
        keep = [c for c in good if at_least(c.grade, "A-") and c not in short][:max(0, min(3, n - 1))]
        if keep:
            short = short[:n - len(keep)] + keep
        caps = [max(0, int(c.stock // step)) for c in short]
        evs = []
        for k in range(1, min(p["max_bonds"], len(short), steps) + 1):
            for combo in itertools.combinations(range(len(short)), k):
                iss = [short[i].issuer for i in combo]
                if len(set(iss)) < k:
                    continue
                for split in _compositions(steps, k, [caps[i] for i in combo]):
                    evs.append(pk.evaluate([(short[i], s * step) for i, s in zip(combo, split)]))
        ranked = choose(evs, p)
        if ranked:
            best = ranked[0]
            # a ready substitute for each bond: the most preferred passing set that swaps that bond alone
            order = sorted((e for e in evs if e.ok), key=lambda e: rank_key(e, p))
            subs = {}
            for c, f in best.legs:
                rest = {(x.isin, y) for x, y in best.legs if x.isin != c.isin}
                for e in order:
                    legs = {(x.isin, y) for x, y in e.legs}
                    if len(legs) == len(best.legs) and rest <= legs and (c.isin, f) not in legs:
                        alt = [x for x, y in e.legs if (x.isin, y) not in rest]
                        if alt and alt[0].isin != c.isin:
                            subs[c.isin] = alt[0]
                            break
            note = "" if steps == steps_full else (f"Nothing passes for the full ₹{amount / LAKH:g} lakh: this is the "
                                                    f"largest amount that does, ₹{steps * p['step']:g} lakh.")
            return PickResult(account, steps * step, best, ranked, pk, short, ruled, len(evs), subs, note)
        if result is None:
            fails = {}
            for e in evs:
                fails[e.why] = fails.get(e.why, 0) + 1
            result = (evs, fails, short)
    evs, fails, short = result or ([], {}, [])
    tot = sum(fails.values())
    why = "; ".join(f"{w} ({n:,} of {tot:,} {'set' if tot == 1 else 'sets'})" for w, n in sorted(fails.items(), key=lambda x: -x[1])[:5])
    return PickResult(account, 0.0, None, [], pk, short, ruled, len(evs), {},
                      (f"No set of bonds passes every rule. The reasons sets fail, most common first: {why}." if why
                       else "No set of bonds passes every rule: no offer passes the bond and issuer checks."))


def apply_pick(book: "list[Holding]", res: PickResult) -> "list[Holding]":
    """The book with a pick added, for picking the next account against it."""
    if not res.chosen:
        return book
    held = {h.isin for h in book if h.account == res.account}
    return book + [_holding(c, res.account, f, held) for c, f in res.chosen.legs]


# ── the book against the policy ──────────────────────────────────────────────
def monitor(book: "list[Holding]", p: dict, groups: dict, today: "date | None" = None) -> dict:
    """The family and each account held to §1, §3 and §5: every limit and target, met or missed."""
    today = today or date.today()
    out = {"family": metrics(book, p, groups, today), "accounts": {}, "floor": purchase_floor(book, p, today)}
    for a in sorted({h.account for h in book}):
        out["accounts"][a] = metrics([h for h in book if h.account == a], p, groups, today)
    return out


def findings(mon: dict, p: dict) -> "list[dict]":
    """One row per limit or target, per scope: {scope, section, item, value, limit, status, kind}."""
    rows = []

    def row(scope, sec, item, value, limit, ok, kind, fmt="{:.2f}%"):
        rows.append({"scope": scope, "section": sec, "item": item, "value": fmt.format(value) if value is not None else "—",
                     "limit": limit, "status": "Met" if ok else ("Broken" if kind == "rule" else "Missed"), "kind": kind})

    fam = mon["family"]
    scopes = [("Family", fam, False)] + [(a, m, True) for a, m in mon["accounts"].items()]
    for name, m, acct in scopes:
        if m["face"] <= 0:
            continue
        if not acct:
            for k in ("coupon", "yield"):
                row(name, "Returns", f"{k.title()} floor", m[k], f"≥ {p['family_floor']}%", m[k] >= p["family_floor"], "rule")
                row(name, "Returns", f"{k.title()} cushion", m[k], f"≥ {p['family_cushion']}%",
                    m[k] >= p["family_cushion"], "target")
            row(name, "Returns", "Expected-loss yield", m["ely"], f"≥ {p['ely_target']}%", m["ely"] >= p["ely_target"],
                "target")
        else:
            for k in ("coupon", "yield"):
                row(name, "Returns", f"Account {k}", m[k], f"≥ {p['account_return']}%", m[k] >= p["account_return"],
                    "target")
        for kn, k90, what in (("issuer", "issuer90", ""), ("group", "group90", " group")):
            for i in sorted(set(m[kn]) | set(m[k90]), key=lambda x: -m[kn].get(x, 0)):
                if what:
                    lim = account_group_limit(m["face"], p) if acct else p["family_group"]
                else:
                    lim = account_issuer_limit(m["face"], p) if acct else issuer_limit(m["issuer_grade"].get(i), p)
                now, later = m[kn].get(i, 0.0), m[k90].get(i, 0.0)
                if max(now, later) > lim + 1e-9:
                    lim_txt = f"not bought below {p['min_rating']}" if lim <= 0 else f"≤ {lim:.1f}%"
                    rows.append({"scope": name, "section": "Issuer mix", "item": f"{i}{what}",
                                 "value": f"{now:.2f}% · {later:.2f}% in 90 days", "limit": lim_txt,
                                 "status": "Broken", "kind": "rule"})
        row(name, "Issuer mix", f"{p['min_rating']} and below", m["low"], f"≤ {p['low_rated_max']:g}%",
            m["low"] <= p["low_rated_max"], "rule")
        row(name, "Issuer mix", "A- or better", m["anchor"], f"≥ {p['anchor_min']:g}%", m["anchor"] >= p["anchor_min"],
            "target")
        ladder = (not acct) or m["face"] >= p["account_ladder_min"] * LAKH
        if ladder:
            for (lo, hi), s in zip(p["buckets"], m["buckets"]):
                row(name, "Maturity spread", f"{lo}–{hi} months", s, f"{p['bucket_low']:g}–{p['bucket_high']:g}%",
                    p["bucket_low"] <= s <= p["bucket_high"], "target")
                if s > p["bucket_cap"]:
                    row(name, "Maturity spread", f"{lo}–{hi} months cap", s, f"≤ {p['bucket_cap']:g}%", False, "rule")
            row(name, "Maturity spread", "Average life", m["life"], f"≥ {p['avg_life_min']:g} years",
                m["life"] >= p["avg_life_min"], "target", fmt="{:.2f} years")
    return rows
