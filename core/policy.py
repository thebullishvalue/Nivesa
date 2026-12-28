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
                        purchase floor from the 12-month outlook, recovery mode, discount and premium bonds;
                        all lowered together when the market yields less (4.6.0)
    §2 health check     the bond (monthly, senior secured, rating, documents, price, options, term, spread)
                        and the issuer (profit, size, payment record, group health)
    §3 issuer mix       issuer limits by rating, group limits, the BBB- share and the A- anchor, after the
                        pick and 90 days ahead, of the bonds and the cash waiting (4.6.0), limits already
                        broken grandfathered
    §4 position mix     top-ups and new positions, small accounts, one ISIN per issuer, at most four bonds,
                        stock, ₹1 lakh steps
    §5 maturity spread  rolling buckets 12–24 … 48–66 months, crowded and capped buckets, average life
    §6 choosing         rules; then the fewest and mildest bends of the return and credit targets (order 5
                        to 3); then the fewest positions under the aim, when that costs little return (4.5.0);
                        then the highest ELY; then the health score; then the least ladder bend (orders 2
                        and 1); then position size, then the emptiest bucket

Where the code has to choose what POLICY.md leaves open, it says so in a comment marked READING.
"""

from __future__ import annotations

import itertools
import json
import math
import re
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
    # §1 the market these returns were set in: the usual yield of each core rating, how many days of offers are
    # averaged, how many days it takes before they say anything, and the most the returns may be lowered (4.6.0)
    "market_base": {"BBB+": 11.5, "BBB": 12.0}, "market_days": 90, "market_reads": 10, "market_drop_max": 1.0,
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
    "one_notch_agencies": ["ACUITE", "IVR", "ACER"], "ignored_agencies": ["BWR"],
    # §3 issuer mix
    "account_issuer": {"min": 10.0, "lakh": 6.0, "max": 12.5},
    "family_group": 7.5, "account_group": {"min": 15.0, "lakh": 9.0, "max": 18.0},
    "low_rated_max": 10.0, "anchor_min": 30.0, "forward_days": 90,
    "cash_days": 180,       # how long money repaid and not reinvested still counts in the limits (4.6.1)
    # §4 position mix (₹ lakh). 4.5.0: a position is one ISIN in one account, measured after the buy
    "position_min": 3.0, "position_aim": 5.0, "aim_cost": 0.25, "small_account": 40.0, "max_bonds": 4, "step": 1.0,
    # §5 maturity spread (months; per cent)
    "buckets": [[12, 24], [24, 36], [36, 48], [48, 66]], "bucket_low": 12.0, "bucket_high": 30.0,
    "crowded": 45.0, "bucket_cap": 45.0, "avg_life_min": 2.0,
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
            # 4.2.0: a table changes only the entries given; giving one rating's limit had dropped all the others'
            p[k] = {**p[k], **v} if isinstance(p[k], dict) and isinstance(v, dict) else v
    return p


#: Numbers that are a lowest and a highest of the same thing.
_PAIRS = (("family_floor", "family_cushion"), ("floor_min", "floor_max"), ("price_min", "price_max"),
          ("term_min_months", "term_max_months"), ("position_min", "position_aim"), ("bucket_low", "bucket_high"))


def params_problem(changes: dict) -> "str | None":
    """Why these changes cannot be the policy's numbers, or None (4.2.0). They steer every page, so a value that
    cannot work is refused when it is saved, not found when a page breaks."""
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)  # noqa: E731
    for k, v in changes.items():
        dv = DEFAULTS[k]
        if num(dv):
            if v < 0 or (v == 0 and k in ("step", "max_bonds", "search_budget")):
                return f"{k} must be above zero" if k in ("step", "max_bonds", "search_budget") else f"{k} cannot be negative"
        elif isinstance(dv, dict):
            for name, x in v.items():
                if name not in dv:
                    return f"{k} has no entry {name}"
                want = dv[name]
                if num(want) and (not num(x) or x < 0):
                    return f"{k} {name} must be a number, zero or more"
                if isinstance(want, list) and not (isinstance(x, list) and len(x) == len(want) and all(num(i) for i in x)):
                    return f"{k} {name} must be a list of {len(want)} numbers"
        elif k == "buckets":
            if not v or not all(isinstance(b, list) and len(b) == 2 and num(b[0]) and num(b[1]) and b[0] < b[1] for b in v):
                return "buckets must be pairs of months, the lower first"
            if any(a[1] > b[0] for a, b in zip(v, v[1:])):
                return "buckets must follow each other without overlapping"
        elif isinstance(dv, list) and not all(isinstance(x, str) for x in v):
            return f"{k} must be a list of names"
    if changes.get("min_rating", DEFAULTS["min_rating"]) not in grades.SCALE:
        return "min_rating is not a rating"
    p = params(changes)
    for lo, hi in _PAIRS:
        if p[lo] > p[hi]:
            return f"{lo} ({p[lo]:g}) is above {hi} ({p[hi]:g})"
    return None


def saved_params() -> dict:
    from core.extras import setting
    return params(setting("policy"))


# ── the market's level ───────────────────────────────────────────────────────
#: §1: every least return, lowered together when the market pays less (4.6.0).
RETURN_KEYS = ("family_floor", "family_cushion", "account_return", "ely_target", "floor_outlook", "floor_min",
               "floor_max", "premium_min_yield")


def _offer_grade(text: "str | None", p: dict) -> "str | None":
    """The lowest grade in an offer's ratings as SMEST writes them ("ICRA AA Stable; CARE AA"), ignored agencies out."""
    skip = {"BRICKWORK" if a == "BWR" else a for a in p["ignored_agencies"]} | set(p["ignored_agencies"])
    got = [grades.parse(t)[0] for t in (text or "").split(";") if not any(a in t.upper() for a in skip)]
    return max((g for g in got if g), key=grades.rank, default=None)


def market_state(offers: "list[dict]", p: dict, today: "date | None" = None) -> dict:
    """§1 (4.6.0): how far the market is from the one the returns were set in. Each day's middle yield of the monthly
    senior secured offers, for each rating in ``market_base``, less that rating's base; their mean, averaged over the
    days read. Ratings are compared each with itself, so a day with more of one is not read as a fall. ``shift`` is
    what the least returns move by: never up, never by more than ``market_drop_max``, nothing until
    ``market_reads`` days are in, and in whole steps of 0.05 so a page's figures do not flicker."""
    today = today or date.today()
    since = (today - timedelta(days=p["market_days"])).isoformat()
    days: dict = {}
    for o in offers:
        if o["day"] < since or (o.get("frequency") or "").lower() != p["frequency"].lower() or o.get("secured") != p["secured"]:
            continue
        g, y = _offer_grade(o.get("ratings"), p), app_basis(o.get("yield"))
        if g in p["market_base"] and y:
            days.setdefault(o["day"], {}).setdefault(g, []).append(y)
    # READING: a day counts when each of the ratings has three offers, as the spread check asks (§2)
    gaps = [sum(median(d[g]) - b for g, b in p["market_base"].items()) / len(p["market_base"])
            for d in days.values() if all(len(d.get(g, ())) >= 3 for g in p["market_base"])] if p["market_base"] else []
    gap = sum(gaps) / len(gaps) if gaps else 0.0
    drop = min(p["market_drop_max"], max(0.0, -gap)) if len(gaps) >= p["market_reads"] else 0.0
    base = sum(p["market_base"].values()) / len(p["market_base"]) if p["market_base"] else 0.0
    return {"reads": len(gaps), "level": base + gap if gaps else None, "base": base,
            "shift": -math.floor(drop / 0.05 + 1e-9) * 0.05}


def in_force(p: dict, shift: float) -> dict:
    """The policy's numbers with every least return moved by the market's ``shift`` (zero or less)."""
    return {**p, **{k: round(p[k] + shift, 4) for k in RETURN_KEYS}} if shift else p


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
    """(grade for limits and ELY, why). The lowest agency, Brickwork-only ignored; a grade from Acuité,
    Infomerics or ACER (4.7.3) alone counts one notch lower."""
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


def counted(live: "dict | None", p: dict) -> dict:
    """The agencies whose ratings count (3.15.7 for outlook and watch: they had come from the overall lowest
    agency, which could be an ignored one)."""
    return {a: r for a, r in ((live or {}).get("agencies") or {}).items() if a not in p["ignored_agencies"]}


def outlook_watch(live: "dict | None", p: dict) -> "tuple[str | None, str | None]":
    """(outlook, watch) for §2: the worst outlook among the counted agencies at the lowest grade, and any
    counted agency's watch. READING: an outlook no source states is not adverse; it is noted, not failed."""
    ags = list(counted(live, p).values())
    if not ags:
        return None, None
    low = max(grades.rank(r["grade"]) for r in ags)
    outs = [r.get("outlook") for r in ags if grades.rank(r["grade"]) == low and r.get("outlook")]
    bad = [o for o in outs if o.lower() not in ("stable", "positive")]
    return (bad or outs or [None])[0], next((r["watch"] for r in ags if r.get("watch")), None)


_CE = re.compile(r"\((CE|SO)\)", re.I)


def own_credit(live: "dict | None", others: "list[dict]", p: dict) -> "tuple[dict | None, str]":
    """§7: a credit-enhanced "(CE)" rating counts only through the issuer's own, unenhanced one. ``live``
    without its (CE) ratings; when nothing is left, the lowest-rated record among the issuer's ``others``
    that carries none; else None. With what was done, in words."""
    ags = (live or {}).get("agencies") or {}
    if not any(_CE.search(r.get("text") or "") for r in ags.values()):
        return live, ""
    own = {a: r for a, r in ags.items() if not _CE.search(r.get("text") or "")}
    if any(a not in p["ignored_agencies"] for a in own):
        return {**live, "agencies": own}, "credit-enhanced (CE) rating left out"
    plain = [o for o in others if counted(o, p)
             and not any(_CE.search(r.get("text") or "") for r in o["agencies"].values())]
    if not plain:
        return None, "only a credit-enhanced (CE) rating, and the issuer has no rating of its own"
    return (max(plain, key=lambda o: max(grades.rank(r["grade"]) for r in counted(o, p).values())),
            "credit-enhanced (CE); the issuer's own rating used")


def monthly_basis(y_pct: float, frequency: str) -> float:
    """A yield nominal at its bond's own frequency, on the policy's basis: nominal, compounded monthly."""
    from core.config import FREQ_MAP
    m = FREQ_MAP.get(frequency, 12)
    return y_pct if m == 12 else 12 * ((1 + y_pct / 100 / m) ** (m / 12) - 1) * 100


def interest_day(next_ip: "date | None", end: "date | None") -> "int | None":
    """The day of the month a bond pays interest, from its next interest date; None = its maturity date's day."""
    if next_ip is None or end is None or next_ip.day == end.day:
        return None
    last = (next_ip + timedelta(days=1)).day == 1
    return 31 if last and next_ip.day >= 28 else next_ip.day


def yield_to(price: float, coupon: float, flows: "list[tuple[date, float]]", end: date, today: date,
             day: "int | None" = None) -> float:
    """Nominal yield (%, monthly) of a monthly bond bought at a clean ``price`` per 100 of outstanding face and
    repaid by ``flows`` [(date, share)] up to ``end``, when everything still outstanding is paid at par.

    Dated (4.7.1): each coupon falls on the bond's interest ``day`` and pays the actual days since the last one on
    the balance of those days; the price has the interest run up so far added. Counting in average months had
    missed an instalment or an interest day that is not the maturity's by up to 0.15."""
    from core.bonds import _coupon_grid, _lift, prev_coupon_date
    pays = sorted((d, s) for d, s in flows if today < d < end)
    left = 1 - sum(s for _, s in pays)
    dates = sorted(_coupon_grid(end, 1, today, day))
    prev = prev_coupon_date(end, None, today, months=1, coupon_day=day)
    cash = [(d, 100 * s) for d, s in pays] + [(end, 100 * left)]
    dirty = price + coupon * (today - prev).days / 365
    for d in dates:
        bal = left + sum(s for x, s in pays if x >= d) + _lift(pays, prev, d)
        cash.append((d, bal * coupon * (d - prev).days / 365))
        prev = d
    ts = [((d - today).days * 12 / 365, a) for d, a in cash]
    lo, hi = -50.0, 200.0
    for _ in range(60):
        mid = (lo + hi) / 2
        v = 1 + mid / 1200
        lo, hi = (mid, hi) if sum(a / v ** t for t, a in ts) > dirty else (lo, mid)
    return (lo + hi) / 2


def to_worst(quoted: float, price: float, coupon: float, flows: list, calls: list, final: "date | None",
             today: date, day: "int | None" = None) -> "tuple[float, date | None]":
    """§7 yield to worst: the lowest of the platform's yield, the yield to maturity and the yield to each call;
    with the date it falls on when that is lower than the quote. The date a platform says it quotes to is not
    relied on: on two bonds of 25 Dec 2026 it named the call and gave the yield to maturity. Nor is the figure, call
    or none (4.7.1): one bond above par was quoted at its coupon, compounded, whatever the price. A difference
    within 0.02 is day-counting, not a lower yield."""
    if final is None or price <= 0 or coupon <= 0 or final <= today:
        return quoted, None
    ends = sorted({d for d in [*calls, final] if d and today < d <= final})
    day = day or final.day                # a call keeps the bond's own interest day, not the call's
    worst, at = min((yield_to(price, coupon, flows, d, today, day), d) for d in ends)
    return (worst, at) if worst < quoted - 0.02 else (quoted, None)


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
    notched: bool = False   # graded only by an agency counted one notch lower (Acuité, Infomerics, ACER)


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
        # 3.15.7: a rating fixed by hand wins here as it does on every page
        if r.get("rating_source") == "Override":
            g, notched = grades.parse(str(r["credit_rating"]))[0], False
        # READING: a held bond rated only "(CE)" keeps that rating here (it is not sold for it); buying more of
        # it is what §7 stops (candidates).
        g = g or (grades.parse(str(r["credit_rating"]))[0])
        cost = float(r["cost_basis"]) * (left / face if face > 0 else 1.0)
        out.append(Holding(r["account"], r["issuer"], r["isin"], left, cost, float(r["coupon_rate"]) * 100,
                           monthly_basis(float(r["yield_to_cost"]) * 100, r["frequency"]), g, fl, notched=notched))
    return out


# ── a scope's metrics ────────────────────────────────────────────────────────
def _agg(hs: "list[Holding]", p: dict, groups: dict, today: date) -> dict:
    """The additive sums behind a scope's metrics; two scopes' sums add (``_plus``)."""
    fwd = today + timedelta(days=p["forward_days"])
    nb = len(p["buckets"])
    a = {"F": 0.0, "C": 0.0, "Fc": 0.0, "Cy": 0.0, "Ce": 0.0, "F90": 0.0, "low": 0.0, "low90": 0.0, "anchor": 0.0,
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
        # a bond graded only by Acuité, Infomerics or ACER (one notch lower) sets the issuer's grade only when no
        # other agency rates the issuer — its notch is about that rating, not the issuer.
        gk = "grade_n" if h.notched else "grade"
        cur = a[gk].get(h.issuer)
        if h.grade and (cur is None or grades.rank(h.grade) > grades.rank(cur)):
            a[gk][h.issuer] = h.grade
        if not at_least(h.grade, p["min_rating"]) or h.grade == p["min_rating"]:
            a["low"] += h.face
            a["low90"] += f90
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
    out = {k: a[k] + b[k] for k in ("F", "C", "Fc", "Cy", "Ce", "F90", "low", "low90", "anchor", "tot", "life", "back12")}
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


def _finish(a: dict, only: "set | None" = None, cash: float = 0.0) -> dict:
    """Shares from sums. ``only`` limits the issuer and group shares worked out to those names (the search
    needs only the pick's own; the others can only fall when money is added elsewhere). ``cash`` is the money
    waiting to be invested: §3's shares are of the bonds and it together, now and 90 days ahead (4.6.0). Of the
    bonds alone, a limit shrank as they repaid, and stopped the buying that would have put it right."""
    F = a["F"]
    B, B90 = F + cash, a["F90"] + cash
    sel = (lambda d: d) if only is None else (lambda d: {k: v for k, v in d.items() if k in only})
    ladder = sum(a["bk"])
    return {"face": F, "cost": a["C"], "coupon": a["Fc"] / F if F else 0.0, "yield": a["Cy"] / a["C"] if a["C"] else 0.0,
            "ely": a["Ce"] / a["C"] if a["C"] else 0.0,
            "issuer": {k: v / B * 100 for k, v in sel(a["iss"]).items()} if B else {},
            "issuer90": {k: (v / B90 * 100 if B90 else 0.0) for k, v in sel(a["iss90"]).items()},
            "group": {k: v / B * 100 for k, v in sel(a["grp"]).items()} if B else {},
            "group90": {k: (v / B90 * 100 if B90 else 0.0) for k, v in sel(a["grp90"]).items()},
            "issuer_grade": {**a["grade_n"], **a["grade"]}, "low": a["low"] / B * 100 if B else 0.0,
            "low90": a["low90"] / B90 * 100 if B90 else 0.0,
            "anchor": a["anchor"] / F * 100 if F else 0.0,
            "buckets": [b / ladder * 100 if ladder else 0.0 for b in a["bk"]], "bucket_rupees": list(a["bk"]),
            "back12": a["back12"], "back12_share": a["back12"] / a["tot"] * 100 if a["tot"] else 0.0,
            "life": a["life"] / a["tot"] if a["tot"] else 0.0, "cash": cash, "base": B, "base90": B90}


def metrics(hs: "list[Holding]", p: dict, groups: dict, today: "date | None" = None, cash: float = 0.0) -> dict:
    """Everything §1–§5 measure for one scope (the family, or one account)."""
    return _finish(_agg(hs, p, groups, today or date.today()), cash=cash)


def account_issuer_limit(face: float, p: dict) -> float:
    a = p["account_issuer"]
    return min(a["max"], max(a["min"], a["lakh"] * LAKH / face * 100 if face else a["max"]))


def account_group_limit(face: float, p: dict) -> float:
    a = p["account_group"]
    return min(a["max"], max(a["min"], a["lakh"] * LAKH / face * 100 if face else a["max"]))


def repaid_waiting(entries: "list[dict]", p: dict, today: "date | None" = None) -> dict:
    """``{account: ₹}``: money the bonds gave back in the last ``cash_days`` and not yet spent on bonds, from the
    ledger alone (4.6.1). A running balance, by date: repayments and sales in, buys out, never below zero, so a buy
    made with new money does not cancel what comes back after it. Interest is left out: the ledger projects it."""
    today = today or date.today()
    since, until = (today - timedelta(days=p["cash_days"])).isoformat(), today.isoformat()
    out: dict = {}
    sign = {"Principal_Repayment": 1, "Sell": 1, "Buy": -1}
    rows = [(str(e["trade_date"])[:10], -sign[e["transaction_type"]], e["account"], abs(float(e["amount"])))
            for e in entries if e["transaction_type"] in sign and since <= str(e["trade_date"])[:10] <= until]
    for _d, s, a, x in sorted(rows):                      # on one day, money in before money out
        out[a] = max(0.0, out.get(a, 0.0) - s * x)
    return {a: x for a, x in out.items() if x > 0}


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
            yr = next(f["period"] for f in reversed(fins) if f.get("pat") is not None)
            fails.append(("Profit", f"loss in the latest year ({yr}: {pats[-1]:g} Cr)"))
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
    fixed = {r["isin"]: r["credit_rating"] for _, r in book.iterrows() if r.get("rating_source") == "Override"} \
        if book is not None and len(book) else {}
    by_issuer: dict = {}
    for i, b in market["bonds"].items():
        if b.get("issuer_uuid") and i in live:
            by_issuer.setdefault(b["issuer_uuid"], []).append((i, live[i]))
    out = []
    gone = {o["isin"] for o in market.get("gone", ())}      # 4.13.0: off the list since; they count in the day's median only
    for o in [*market["offers"], *market.get("gone", ())]:
        b = market["bonds"].get(o["isin"])
        if not b:
            continue
        legal = b.get("legal") or o.get("name") or ""
        issuer = next((h for h in held_names if names.same(h, legal)), legal.upper())
        mats = [(_d(d), a) for d, a in json.loads(b.get("maturities") or "[]")]
        fut = [(d, a) for d, a in mats if d and d > today and a]
        frac = sum(a for _, a in fut) / 100 if fut else 0.0
        q = market["quotes"].get(o["isin"]) or {}
        lv, ce = own_credit(live.get(o["isin"]), [x for i, x in by_issuer.get(b.get("issuer_uuid"), ())
                                                  if i != o["isin"]], p)
        g, note = policy_rating(lv, p)
        note = "; ".join(x for x in (ce, note if lv or not ce else "") if x)
        outlook, watch = outlook_watch(lv, p)
        if o["isin"] in fixed:
            g, note = grades.parse(str(fixed[o["isin"]]))[0], "rating fixed by hand"
        final = max((d for d, _ in fut), default=None)
        flows = [(d, a / (frac * 100)) for d, a in fut] if frac else []
        calls = [x for x in (_d(s) for s in json.loads(b.get("calls") or "[]")) if x]
        quoted_app = app_basis(o.get("yield")) or 0.0
        yld, worst_at = to_worst(quoted_app, float(o.get("price") or 0),
                                 float(b.get("coupon") or 0), flows, calls, final, today,
                                 interest_day(_d(b.get("next_ip")), final))
        c = Candidate(
            isin=o["isin"], issuer=issuer, legal=legal, name=o.get("name") or "", price=float(o.get("price") or 0),
            yld=yld, quoted=float(o.get("yield") or 0), coupon=float(b.get("coupon") or 0),
            grade=g, grade_note=note, outlook=outlook, watch=watch,
            stock=float(q.get("stock") or 0.0), face_unit=float(b.get("face") or 0),       # SMEST's face is what is outstanding (3.15.7)
            out_frac=frac, flows_per_face=flows, calls=calls,
            puts=[x for x in (_d(s) for s in json.loads(b.get("puts") or "[]")) if x],
            final=final)
        c._hc = haircut(g, p)
        if note:
            c.notes.append(note)
        if worst_at:
            c.notes.append(f"yield to worst, on {worst_at:%d %b %Y} (quoted {quoted_app:.2f}%)")
        if g and not outlook and not watch:
            c.notes.append("outlook not stated")
        f = c.fails
        if (o.get("frequency") or "").lower() != p["frequency"].lower():
            f.append(("Coupon", f"pays {o.get('frequency')}"))
        if (b.get("secured") or "") != p["secured"]:
            f.append(("Security", b.get("secured") or "not stated"))
        if not g or not at_least(g, p["min_rating"]):
            f.append(("Rating", f"{g or 'unrated'} is below {p['min_rating']}"))
        if (c.outlook or "stable").lower() not in ("stable", "positive") or c.watch:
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
    return [c for c in out if c.isin not in gone]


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
def _bends(before: dict, after: dict, acc_before: dict, acc_after: dict, p: dict) -> dict:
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


def bend_points(name: str, bend: float, p: dict) -> "tuple[float, str]":
    """A bend as ``_bends`` names it, back in what it measures: (how much worse, unit) (4.6.2)."""
    if name.startswith("Average life"):
        return bend * p["weights"]["life"][1], "years"
    if name.startswith("Bucket"):
        return bend * (p["bucket_high"] - p["bucket_low"]), "points"
    return bend * (1.0 if name.startswith("A- or better") else p["weights"]["return"][1]), "points"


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
    coupon: float = 0.0               # as the floor counts it: a discount bond's yield stands for its coupon
    pays: float = 0.0                 # the coupon the bonds pay, by face (4.6.2)
    yld: float = 0.0
    shortfall: float = 0.0
    under: int = 0                    # positions still under the aim after the buy (4.5.0)
    empty_fill: float = 0.0


def _holding(c: Candidate, account: str, face: float, held_isins: set) -> Holding:
    return Holding(account, c.issuer, c.isin, face, face * c.price / 100, c.coupon, c.yld, c.grade,
                   [(d, face * s) for d, s in c.flows_per_face], new=c.isin not in held_isins,
                   notched="notch lower" in (c.grade_note or ""))


class Picker:
    """One account's search. Built once per pick; ``evaluate`` tests one set against every rule."""

    def __init__(self, book: "list[Holding]", account: str, p: dict, groups: dict, today: "date | None" = None,
                 cash: "dict | None" = None):
        self.p, self.groups, self.account = p, groups, account
        self.today = today or date.today()
        self.book = book
        self.acc = [h for h in book if h.account == account]
        self.held_isins = {h.isin for h in self.acc}
        self.have: dict = {}
        for h in self.acc:
            self.have[h.isin] = self.have.get(h.isin, 0.0) + h.face
        self._fam = _agg(book, p, groups, self.today)
        self._acc = _agg(self.acc, p, groups, self.today)
        # money waiting: the account's own, which a pick spends, and the rest of the family's (4.6.0)
        self.cash = float((cash or {}).get(account, 0.0))
        self.others = float(sum((cash or {}).values())) - self.cash
        self.before = _finish(self._fam, cash=self.others + self.cash)
        self.acc_before = _finish(self._acc, cash=self.cash)
        self._leg: dict = {}
        self._grade: dict = {}
        self.floor = purchase_floor(book, p, self.today)
        self.recovery = self.before["coupon"] < p["family_floor"] or self.before["yield"] < p["family_floor"]
        empt = min(range(len(p["buckets"])), key=lambda i: self.before["buckets"][i])
        self.emptiest = empt

    @staticmethod
    def _full(before: dict, after: dict) -> dict:
        m = dict(after)
        for key, fk in (("issuer", "base"), ("issuer90", "base90"), ("group", "base"), ("group90", "base90")):
            r = before[fk] / after[fk] if after[fk] else 0.0
            d = {k: v * r for k, v in before[key].items()}
            d.update(after[key])
            m[key] = d
        return m

    def left(self, face: float) -> float:
        """The account's cash still waiting after a pick of ``face``. READING: a pick's face stands for its cost
        (prices are 96 to 101), so the shares depend on its amount alone, as ``most_steps`` needs."""
        return max(0.0, self.cash - face)

    def least_steps(self, c: Candidate) -> int:
        """The fewest amount steps of ``c`` that leave the account a position of ``position_min`` in it (§4)."""
        step = self.p["step"] * LAKH
        return max(1, math.ceil((self.p["position_min"] * LAKH - self.have.get(c.isin, 0.0)) / step - 1e-9))

    def most_steps(self, c: Candidate, steps: int) -> int:
        """The most steps of ``c`` a pick of ``steps`` in all may hold: its stock, and its issuer's limit in the
        family and the account (§3). The totals after a pick depend only on its amount, so a set over this cannot
        pass whatever else is in it, and need not be tried (4.5.0)."""
        p, step = self.p, self.p["step"] * LAKH
        if c.isin not in self._grade:
            one = _finish(_plus(self._fam, _agg([_holding(c, self.account, step, self.held_isins)], p, self.groups,
                                                self.today), only_b=True), {c.issuer})
            self._grade[c.isin] = issuer_limit(one["issuer_grade"].get(c.issuer), p)
        room = float(c.stock)
        left = self.left(steps * step)
        fam, acc = self._fam["F"] + steps * step + self.others + left, self._acc["F"] + steps * step + left
        for a, base, lim in ((self._fam, fam, self._grade[c.isin]), (self._acc, acc, account_issuer_limit(acc, p))):
            room = min(room, lim / 100 * base - a["iss"].get(c.issuer, 0.0))
        return min(steps, max(0, int(room / step + 1e-6)))

    def evaluate(self, legs) -> Evaluated:
        p = self.p
        ev = Evaluated(legs=tuple(legs), ok=False)
        # §4 no small positions: what the account holds of each bond after the buy (4.5.0)
        sizes = [self.have.get(c.isin, 0.0) + f for c, f in legs]
        for (c, _), size in zip(legs, sizes):
            if size < p["position_min"] * LAKH - 0.5:
                ev.why = f"a position would be under ₹{p['position_min']:g} lakh"
                return ev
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
        ev.pays = sum(c.coupon * f for c, f in legs) / total_f
        ev.ely = sum(h.cost * (h.yld - haircut(h.grade, p)) for h in add) / cost
        names_ = {h.issuer for h in add} | {self.groups[h.issuer] for h in add if h.issuer in self.groups}
        left = self.left(total_f)
        after = _finish(_plus(self._fam, leg_agg, only_b=True), names_, self.others + left)
        acc_after = _finish(_plus(self._acc, leg_agg, only_b=True), names_, left)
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
        acc_lim = account_issuer_limit(acc_after["base"], p)
        acc_glim = account_group_limit(acc_after["base"], p)
        for h in add:
            i = h.issuer
            for scope, b, a, lim in (("family", self.before, after, issuer_limit(after["issuer_grade"].get(i), p)),
                                     ("account", self.acc_before, acc_after, acc_lim)):
                for key in ("issuer", "issuer90"):
                    if a[key].get(i, 0) > lim + 1e-9:
                        ev.why = f"{i} would be {a[key][i]:.1f}% of the {scope}" \
                                 f"{' in 90 days' if key == 'issuer90' else ''} (limit {round(lim, 1):g}%)"
                        return ev
            g = self.groups.get(i)
            if g:
                for scope, a, lim in (("family", after, p["family_group"]), ("account", acc_after, acc_glim)):
                    for key in ("group", "group90"):
                        if a[key].get(g, 0) > lim + 1e-9:
                            ev.why = f"the {g} group would be {a[key][g]:.1f}% of the {scope} (limit {round(lim, 1):g}%)"
                            return ev
        if any(not at_least(h.grade, p["min_rating"]) or h.grade == p["min_rating"] for h in add):
            for scope, b, a in (("family", self.before, after), ("account", self.acc_before, acc_after)):
                for key in ("low", "low90"):         # 3.15.7: 90 days ahead too, as every §3 limit
                    if a[key] > p["low_rated_max"] + 1e-9:
                        ev.why = f"{p['min_rating']} and below would be {a[key]:.1f}% of the {scope}" \
                                 f"{' in 90 days' if key == 'low90' else ''}"
                        return ev
        # §5 crowded and capped buckets
        # 4.5.0: the ladder is the family's. Held to it alone, an account whose money comes back in one stretch
        # could buy only in scraps.
        into = set()
        for h in add:
            for d, a in h.flows:
                b = bucket_of(_months(d, self.today), p)
                if b >= 0 and a > 0:
                    into.add(b)
        for i in into:
            lo, hi = p["buckets"][i]
            if after["buckets"][i] > p["crowded"] + 1e-9:
                ev.why = f"bucket {lo}–{hi} months would be {after['buckets'][i]:.1f}% of the family (crowded above " \
                         f"{p['crowded']:g}%)"
                return ev
        ev.ok = True
        ev.bends = _bends(self.before, after, self.acc_before, acc_after, p)
        # READING: the issuer-mix miss counts every issuer; those outside the pick keep their sums, so their
        # shares are the before-shares scaled by the face before over the face after.
        ev.score = health(self._full(self.before, after), p, account=False) + p["account_weight"] * health(
            self._full(self.acc_before, acc_after), p, account=True, limit_fn=lambda _i: acc_lim, ladder=False)
        ev.under = sum(1 for s in sizes if s < p["position_aim"] * LAKH - 0.5)
        ev.shortfall = sum(max(0.0, 1 - s / (p["position_aim"] * LAKH)) for s in sizes)
        ev.empty_fill = sum(a for h in add for d, a in h.flows if bucket_of(_months(d, self.today), p) == self.emptiest)
        return ev


#: 3.15.3: the targets compared before return (POLICY.md §6 step 2); the ladder targets (orders 2 and 1) are
#: compared after it (step 5). The ladder's hard limits (crowded and capped buckets) are rules and always hold.
BEFORE_RETURN = (5, 4, 3)
LADDER = (2, 1)


def choose(evs: "list[Evaluated]", p: dict) -> "list[Evaluated]":
    """§6 steps 2–7: the passing sets in the policy's order of preference (best first)."""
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
    # 4.5.0 (§6 step 3): fewer positions under the aim, as long as it costs no more than aim_cost of return
    top = max(e.ely for e in pool)
    near = [e for e in pool if e.ely >= top - p["aim_cost"] - 1e-9]
    lo = min(e.under for e in near)
    pool = [e for e in near if e.under == lo]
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


def less_bought(cands: "list[Candidate]", day: "str | None") -> "list[Candidate]":
    """The offers with what the family has bought since they were read taken off their stock (4.5.0): the ledger
    knows a buy at once, SMEST's figure only at the next read, so a second account's pick the same day was offered
    the same bonds again."""
    from core.db import db_query
    if not day:
        return cands
    got = db_query("SELECT s.isin, SUM(t.units * s.face_value) AS face FROM transactions t JOIN securities s USING (bond_id) "
                   "WHERE t.transaction_type = 'Buy' AND t.trade_date >= ? GROUP BY s.isin", (str(day)[:10],))
    for isin, face in zip(got["isin"], got["face"]):
        for c in cands:
            if c.isin == isin:
                c.stock = max(0.0, c.stock - float(face))
    return cands


def pick_many(book: "list[Holding]", asks: "list[tuple[str, float]]", cands: "list[Candidate]", p: dict, groups: dict,
              today: "date | None" = None, cash: "dict | None" = None) -> "list[PickResult]":
    """Several accounts. POLICY.md §6 searches them together; this picks them one after another, each
    against the book with the earlier picks added and the stock they took removed, so they never compete
    for the same stock."""
    def run(order):
        out, b, c, w = [], book, cands, dict(cash or {})
        for acct, amt in order:
            r = pick(b, acct, amt, c, p, groups, today, w)
            w[acct] = max(0.0, w.get(acct, 0.0) - r.amount)          # 4.6.0: what this pick spends is waiting no more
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
        return tuple(key)

    def finer(res):
        cost = sum(c.price / 100 * f for r in res if r.chosen for c, f in r.chosen.legs)
        ely = sum(c.price / 100 * f * c.ely for r in res if r.chosen for c, f in r.chosen.legs) / cost if cost else 0
        lad = sum(_ladder(r.chosen) for r in res if r.chosen)
        return ely, sum(r.chosen.under for r in res if r.chosen), lad

    # READING: with up to three accounts every order is tried and the one that places the most money (then
    # bends least, then earns the most) is kept, so one account's pick does not starve another's.
    orders = list(itertools.permutations(asks)) if len(asks) <= 3 else [tuple(sorted(asks, key=lambda x: -x[1]))]
    runs = [run(o) for o in orders]
    keys = [merit(r) for r in runs]
    runs = [(r, *finer(r)) for r, k in zip(runs, keys) if k == min(keys)]
    top = max(e for _, e, _, _ in runs)               # 4.5.0: position size weighed here as within one account
    runs = [x for x in runs if x[1] >= top - p["aim_cost"] - 1e-9]
    best = min(runs, key=lambda x: (x[2], -round(x[1] / p["ely_tie"]), round(x[3] / p["bend_tie"])))[0]
    pos = {a: i for i, (a, _) in enumerate(asks)}
    return sorted(best, key=lambda r: pos[r.account])


def _compositions(total: int, k: int, caps: "list[int]", least: "list[int] | None" = None):
    """Ways to split ``total`` steps over ``k`` bonds, each at least its least and at most its cap."""
    least = least or [1] * k
    if k == 1:
        if least[0] <= total <= caps[0]:
            yield (total,)
        return
    for first in range(max(least[0], total - sum(caps[1:])), min(caps[0], total - sum(least[1:])) + 1):
        for rest in _compositions(total - first, k - 1, caps[1:], least[1:]):
            yield (first,) + rest


def _within_budget(spans: "list[tuple[int, int]]", steps: int, kmax: int, budget: int) -> int:
    """How many of the offers, best first, can be searched together before the sets pass ``budget``. ``spans``
    is each offer's fewest and most steps (4.5.0: counted with them, so a least size widens the search)."""
    ways = [[1] + [0] * steps] + [[0] * (steps + 1) for _ in range(kmax)]     # [bonds][steps placed] → sets
    for n, (lo, hi) in enumerate(spans):
        for k in range(kmax, 0, -1):
            run = list(itertools.accumulate(ways[k - 1], initial=0))
            ways[k] = [w + (run[s - lo + 1] - run[max(0, s - hi)] if s >= lo else 0) for s, w in enumerate(ways[k])]
        if n and sum(w[steps] for w in ways[1:]) > budget:
            return n
    return len(spans)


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
    reasons: tuple = ()           # nothing placed: ((why, sets it ruled out), …), commonest first


def pick(book: "list[Holding]", account: str, amount: float, cands: "list[Candidate]", p: dict, groups: dict,
         today: "date | None" = None, cash: "dict | None" = None) -> PickResult:
    """POLICY.md §6 for one account. ``amount`` in ₹. When nothing passes for the full amount, the largest
    amount in steps for which a set passes, chosen the same way. ``cash`` is what waits to be invested in each
    account, this pick's money included (₹)."""
    pk = Picker(book, account, p, groups, today, cash)
    step = p["step"] * LAKH
    good = [c for c in cands if not c.fails]
    ruled = [(c, "; ".join(f"{k}: {w}" for k, w in c.fails)) for c in cands if c.fails]
    # one ISIN per issuer: keep each issuer's best ISINs (a held ISIN is a top-up, so it always stays)
    good.sort(key=lambda c: (-(c.isin in pk.held_isins), -c.ely))
    steps_full = int(amount / step + 1e-6)          # 4.5.1: whole steps within the amount; ₹1.5 lakh had become ₹2 lakh
    # 4.5.0: an offer whose stock cannot make a position of the least size is no use to this account
    span = {c.isin: (pk.least_steps(c), int(c.stock // step)) for c in good}
    small = sum(1 for c in good if span[c.isin][0] > span[c.isin][1])
    good = [c for c in good if span[c.isin][0] <= span[c.isin][1]]

    def search(steps, offers, spans, budget):
        """Every set of ``steps`` within ``budget``: (those that pass, {why: how many fail}, the offers used)."""
        n = _within_budget([spans[c.isin] for c in offers], steps, p["max_bonds"], budget)
        short = offers[:n]
        # READING: a shortlist cut by ELY alone would drop the A- or better bonds the anchor target may
        # need; the best few of them are always kept, in place of the shortlist's weakest.
        keep = [c for c in offers if at_least(c.grade, "A-") and c not in short][:max(0, min(3, n - 1))]
        if keep:
            short = short[:n - len(keep)] + keep
        least, caps = [spans[c.isin][0] for c in short], [spans[c.isin][1] for c in short]
        passing, fails = [], {}
        for k in range(1, min(p["max_bonds"], len(short), steps) + 1):
            for combo in itertools.combinations(range(len(short)), k):
                iss = [short[i].issuer for i in combo]
                if len(set(iss)) < k:
                    continue
                for split in _compositions(steps, k, [caps[i] for i in combo], [least[i] for i in combo]):
                    e = pk.evaluate([(short[i], s * step) for i, s in zip(combo, split)])
                    if e.ok:
                        # the shares after are worked out again for the set chosen: a hundred thousand of them
                        # held at once is more memory than the server has (4.5.0)
                        e.after = e.acc_after = None
                        passing.append(e)
                    else:
                        fails[e.why] = fails.get(e.why, 0) + 1
        return passing, fails, short

    tried = 0
    for steps in range(steps_full, 0, -1):
        spans = {c.isin: (span[c.isin][0], pk.most_steps(c, steps)) for c in good}
        fit = [c for c in good if spans[c.isin][0] <= spans[c.isin][1]]
        if sum(sorted((spans[c.isin][1] for c in fit), reverse=True)[:p["max_bonds"]]) < steps:
            continue
        evs, fails, short = search(steps, fit, spans, p["search_budget"])
        tried += len(evs) + sum(fails.values())
        ranked = choose(evs, p)
        if ranked:
            best = ranked[0] = pk.evaluate(ranked[0].legs)
            # a ready substitute for each bond: the most preferred passing set that swaps that bond alone
            order = sorted(evs, key=lambda e: rank_key(e, p))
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
            return PickResult(account, steps * step, best, ranked, pk, short, ruled, tried, subs, note)
    # nothing at any amount: why, from the sets the limits were spared (a sample of them is enough to say)
    _e, fails, short = search(steps_full, good, span, min(p["search_budget"], 50_000)) if good else ([], {}, [])
    tot = sum(fails.values())
    why = "; ".join(f"{w} ({n:,} of {tot:,} {'set' if tot == 1 else 'sets'})" for w, n in sorted(fails.items(), key=lambda x: -x[1])[:5])
    if why:
        none = f"No set of bonds passes every rule. The reasons sets fail, most common first: {why}."
    elif good or small:
        none = (f"₹{amount / LAKH:g} lakh cannot make a position of ₹{max(p['position_min'], p['step']):g} lakh in any bond that passes "
                "the checks, and no bond held here can be topped up to it.")
    else:
        none = "No set of bonds passes every rule: no offer passes the bond and issuer checks."
    return PickResult(account, 0.0, None, [], pk, short, ruled, tried or sum(fails.values()), {}, none,
                      tuple(sorted(fails.items(), key=lambda x: -x[1])))


def apply_pick(book: "list[Holding]", res: PickResult) -> "list[Holding]":
    """The book with a pick added, for picking the next account against it."""
    if not res.chosen:
        return book
    held = {h.isin for h in book if h.account == res.account}
    return book + [_holding(c, res.account, f, held) for c, f in res.chosen.legs]


# ── the book against the policy ──────────────────────────────────────────────
def monitor(book: "list[Holding]", p: dict, groups: dict, today: "date | None" = None, cash: "dict | None" = None) -> dict:
    """The family and each account held to §1, §3 and §5: every limit and target, met or missed."""
    today = today or date.today()
    cash = cash or {}
    out = {"family": metrics(book, p, groups, today, sum(cash.values())), "accounts": {}, "floor": purchase_floor(book, p, today)}
    for a in sorted({h.account for h in book}):
        out["accounts"][a] = metrics([h for h in book if h.account == a], p, groups, today, cash.get(a, 0.0))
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
            for i in sorted(set(m[kn]) | set(m[k90]), key=lambda x: (-m[kn].get(x, 0), str(x))):
                if what:
                    lim = account_group_limit(m["base"], p) if acct else p["family_group"]
                else:
                    lim = account_issuer_limit(m["base"], p) if acct else issuer_limit(m["issuer_grade"].get(i), p)
                now, later = m[kn].get(i, 0.0), m[k90].get(i, 0.0)
                if max(now, later) > lim + 1e-9:
                    lim_txt = f"not bought below {p['min_rating']}" if lim <= 0 else f"≤ {lim:.1f}%"
                    rows.append({"scope": name, "section": "Issuer mix", "item": f"{i}{what}",
                                 "value": f"{now:.2f}% · {later:.2f}% in {p['forward_days']} days", "limit": lim_txt,
                                 "status": "Broken", "kind": "rule"})
        rows.append({"scope": name, "section": "Issuer mix", "item": f"{p['min_rating']} and below",
                     "value": f"{m['low']:.2f}% · {m['low90']:.2f}% in {p['forward_days']} days",
                     "limit": f"≤ {p['low_rated_max']:g}%", "kind": "rule",
                     "status": "Met" if max(m["low"], m["low90"]) <= p["low_rated_max"] else "Broken"})
        row(name, "Issuer mix", "A- or better", m["anchor"], f"≥ {p['anchor_min']:g}%", m["anchor"] >= p["anchor_min"],
            "target")
        if not acct:          # 4.5.0: the ladder is the family's; each account's is shown, and held to nothing
            for (lo, hi), s in zip(p["buckets"], m["buckets"]):
                row(name, "Maturity spread", f"{lo}–{hi} months", s, f"{p['bucket_low']:g}–{p['bucket_high']:g}%",
                    p["bucket_low"] <= s <= p["bucket_high"], "target")
                if s > p["bucket_cap"]:
                    row(name, "Maturity spread", f"{lo}–{hi} months cap", s, f"≤ {p['bucket_cap']:g}%", False, "rule")
            row(name, "Maturity spread", "Average life", m["life"], f"≥ {p['avg_life_min']:g} years",
                m["life"] >= p["avg_life_min"], "target", fmt="{:.2f} years")
    return rows
