# -*- coding: utf-8 -*-
"""
Nivesa — the financial-year view (3.8.0): what each account earned in interest and realized in gains,
for the return.

Indian financial years run 1 April – 31 March. Interest is counted by the coupon's date: the coupons
past are the ones the book projects for the units held (core.views.past_cashflows) — at the amount
received where a coupon has been confirmed (core.coupons) — and the rest of the year is projected
(core.views.cashflow_projection). TDS is ESTIMATED at 10% of the gross (the rate on listed debentures
since 1 April 2023); Form 26AS / AIS is the record. The interest paid to sellers on purchases in the
year (the contract note's accrued interest where recorded, else computed) is listed beside it.

Gains follow the return's own rule for demat holdings (4.7.0): the bonds bought first are the ones sold
first, each purchase with its own cost and holding period, one row per purchase. Repayments come off each
purchase's cost, and count as a gain beyond it; on a bond repaid in full the cost left is a loss. The
Positions page's realized figure uses the running average cost (core.book), so while some of the bonds are
still held the two can differ; over the life of a holding they add up to the same. A listed bond
held more than 12 months is long-term. Nothing here is tax advice.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from core.config import FLOW_ORDER
from core.db import db_query

TDS_RATE = 0.10


def fy_start(d: date) -> int:
    """The calendar year a date's financial year starts in (FY 2026-27 → 2026)."""
    return d.year if d.month >= 4 else d.year - 1


def fy_label(start: int) -> str:
    return f"FY {start}-{str(start + 1)[-2:]}"


def fy_bounds(start: int) -> "tuple[date, date]":
    return date(start, 4, 1), date(start + 1, 3, 31)


def fy_choices() -> "list[int]":
    """Every financial year from the first transaction to the current one."""
    first = db_query("SELECT MIN(trade_date) AS d FROM transactions")["d"].iloc[0]
    now = fy_start(date.today())
    if first is None or pd.isna(first):
        return [now]
    return list(range(now, fy_start(pd.to_datetime(first).date()) - 1, -1))


# ── interest ─────────────────────────────────────────────────────────────────
def interest_rows(start: int, df: "pd.DataFrame | None" = None) -> pd.DataFrame:
    """Every coupon in the year: date, account, issuer, isin, amount, basis (confirmed · computed · not received ·
    projected). A coupon marked as not received still counts, as interest due in the year."""
    from core.coupons import coupon_receipts, match_records
    from core.extras import coupon_misses
    from core.views import cashflow_projection, past_cashflows
    lo, hi = fy_bounds(start)
    today = date.today()
    rows = []
    if lo <= today:
        pc = past_cashflows(days=(today - lo).days + 1)
        if not pc.empty:
            pc = pc[(pc["coupon"] > 0.005)]
            when = pd.to_datetime(pc["date"])      # 4.7.0: a mask, not a list — an empty list picked no COLUMNS
            pc = pc[(when >= pd.Timestamp(lo)) & (when <= pd.Timestamp(min(hi, today)))]
            ids = dict(zip(*db_query("SELECT isin, bond_id FROM securities").T.values))
            rc = coupon_receipts()
            # 4.1.0: a confirmation follows its coupon when a corrected term moves the date
            keys = [(ids.get(i), a, pd.to_datetime(d).date()) for i, a, d in zip(pc["isin"], pc["account"], pc["date"])]
            got = {} if rc.empty else {k: float(rc["amount"].iloc[n]) for k, n in match_records(keys, rc).items()}
            missed = set(match_records(keys, coupon_misses()))
            for _, r in pc.iterrows():
                k = (ids.get(r["isin"]), r["account"], pd.to_datetime(r["date"]).date())
                rows.append({"date": pd.to_datetime(r["date"]).date(), "account": r["account"], "issuer": r["issuer"],
                             "isin": r["isin"], "amount": float(got.get(k, r["coupon"])),
                             "basis": "confirmed" if k in got else "not received" if k in missed else "computed"})
    if hi > today:
        if df is None:
            from core.book import get_positions_dataframe
            df, _t = get_positions_dataframe()
        if df is not None and not df.empty:
            cdf, _m, _a = cashflow_projection(df)
            if not cdf.empty:
                cdf = cdf[(cdf["coupon"] > 0.005)]
                for _, r in cdf.iterrows():
                    d = r["date"].date()
                    if max(lo, today + timedelta(days=1)) <= d <= hi:
                        rows.append({"date": d, "account": r["account"], "issuer": r["issuer"], "isin": r["isin"],
                                     "amount": float(r["coupon"]), "basis": "projected"})
    return pd.DataFrame(rows, columns=["date", "account", "issuer", "isin", "amount", "basis"])


def accrued_paid_rows(start: int) -> pd.DataFrame:
    """The interest paid to sellers on the year's purchases: the contract note's figure where recorded,
    else the accrual the yield engine computes for that buy."""
    from core.bonds import RECORD_DAYS, accrued_at, coupon_fraction
    from core.extras import trade_details
    from core.schedule import coupon_days
    lo, hi = fy_bounds(start)
    buys = db_query(
        "SELECT t.transaction_id, t.bond_id, t.account, t.trade_date, t.units, s.issuer, s.isin, s.coupon_rate, "
        "s.frequency, s.maturity_date, s.face_value, m.day_count, m.issue_date FROM transactions t "
        "JOIN securities s USING (bond_id) LEFT JOIN security_metadata m USING (bond_id) "
        "WHERE t.transaction_type='Buy' AND t.trade_date BETWEEN ? AND ?", (lo.isoformat(), hi.isoformat()))
    cols = ["date", "account", "issuer", "isin", "accrued", "basis"]
    if buys.empty:
        return pd.DataFrame(columns=cols)
    td = trade_details()
    noted = {} if td.empty else {t: a for t, a in zip(td["transaction_id"], td["accrued_paid"]) if pd.notna(a)}
    cdays = coupon_days()
    from core.schedule import bond_steps
    fsteps = bond_steps()
    rows = []
    for _, b in buys.iterrows():
        d = pd.to_datetime(b["trade_date"]).date()
        if b["transaction_id"] in noted:
            acc, basis = float(noted[b["transaction_id"]]), "contract note"
        else:
            steps, n = fsteps.get(b["bond_id"], []), abs(b["units"])
            face = float(b["face_value"]) + sum(a for sd, a in steps if sd >= d)
            issue = pd.to_datetime(b["issue_date"]).date() if pd.notna(b["issue_date"]) else None
            acc = accrued_at(n * face, b["coupon_rate"], b["frequency"], b["maturity_date"], d,
                             b["day_count"] or "Actual/365", cdays.get(b["bond_id"]), issue,
                             steps=[(sd, a * n) for sd, a in steps if sd < d])
            basis = "computed"
            # 3.15.0: settled within the record window of the next coupon, the bond is bought ex-interest — the
            # seller keeps that coupon (the Cashflows and interest rows already leave it out) and the buyer is
            # paid the interest from settlement to the coupon date: a negative accrued, as on a contract note.
            nxt = _next_coupon(b, d, cdays.get(b["bond_id"]), issue)
            if nxt is not None and (nxt - d).days < RECORD_DAYS:
                acc = -n * face * float(b["coupon_rate"]) * coupon_fraction(
                    d, nxt, b["day_count"] or "Actual/365")
                basis = "computed, ex-interest"
        rows.append({"date": d, "account": b["account"], "issuer": b["issuer"], "isin": b["isin"],
                     "accrued": round(float(acc), 2), "basis": basis})
    return pd.DataFrame(rows, columns=cols)


def _next_coupon(b, d, coupon_day, issue):
    """The bond's first coupon date after ``d`` (its maturity-anchored grid)."""
    from core.bonds import _coupon_periods
    from core.config import FREQ_MAP
    try:
        months = 12 // FREQ_MAP.get(b["frequency"], 1)
        per = _coupon_periods(pd.to_datetime(b["maturity_date"]).date(), months, d, coupon_day, issue)
        return per[0][1] if per else None
    except (ValueError, TypeError, KeyError):
        return None


# ── realized gains ───────────────────────────────────────────────────────────
def realized_events() -> pd.DataFrame:
    """Every gain or loss the ledger has realized, one row per event: date, account, issuer, isin,
    listing, kind, proceeds, cost, gain, bought, held_days, term."""
    tx = db_query("SELECT t.*, s.issuer, s.isin, s.face_value, m.listing FROM transactions t "
                  "JOIN securities s USING (bond_id) LEFT JOIN security_metadata m USING (bond_id)")
    cols = ["date", "account", "issuer", "isin", "listing", "kind", "proceeds", "cost", "gain", "bought",
            "held_days", "term"]
    if tx.empty:
        return pd.DataFrame(columns=cols)
    tx["trade_date"] = pd.to_datetime(tx["trade_date"]).dt.date
    out = []
    for (bid, acct), g in tx.groupby(["bond_id", "account"]):
        g = g[g["transaction_type"].isin(FLOW_ORDER)].assign(_o=lambda x: x["transaction_type"].map(FLOW_ORDER))
        g = g.sort_values(["trade_date", "_o"])
        if g.empty:
            continue
        first = g.iloc[0]
        listed = str(first["listing"] or "Unlisted") != "Unlisted"
        lots: list = []       # [bought, units, cost], oldest first
        last_rep = None

        def ev(d, kind, proceeds, c, bought):
            term = ("Unlisted" if not listed else
                    "Long-term" if d > (pd.Timestamp(bought) + pd.DateOffset(months=12)).date() else "Short-term")
            out.append({"date": d, "account": acct, "issuer": first["issuer"], "isin": first["isin"],
                        "listing": first["listing"] or "Unlisted", "kind": kind, "proceeds": round(proceeds, 2),
                        "cost": round(c, 2), "gain": round(proceeds - c, 2), "bought": bought,
                        "held_days": (d - bought).days, "term": term})

        for _, t in g.iterrows():
            tt, d = t["transaction_type"], t["trade_date"]
            if tt == "Buy":
                if lots and lots[-1][0] == d:
                    lots[-1][1] += abs(t["units"])
                    lots[-1][2] += t["amount"]
                else:
                    lots.append([d, abs(t["units"]), float(t["amount"])])
            elif tt == "Principal_Repayment":
                held = sum(lot[1] for lot in lots)
                last_rep = d
                for lot in lots:
                    share = t["amount"] * lot[1] / held if held > 0 else 0.0
                    applied = min(share, lot[2])
                    lot[2] -= applied
                    if share - applied > 0.005:
                        ev(d, "Repayment above cost", share - applied, 0.0, lot[0])
            else:
                su = left = abs(t["units"])
                while left > 1e-9 and lots:
                    lot = lots[0]
                    take = min(left, lot[1])
                    c = lot[2] * take / lot[1]
                    ev(d, "Sale", t["amount"] * take / su, c, lot[0])
                    lot[1] -= take
                    lot[2] -= c
                    left -= take
                    if lot[1] <= 1e-9:
                        lots.pop(0)
        if float(first["face_value"]) <= 1e-6 and last_rep is not None:
            for lot in lots:
                if lot[1] > 1e-9 and lot[2] > 0.005:
                    ev(last_rep, "Redeemed below cost", 0.0, lot[2], lot[0])
    return pd.DataFrame(out, columns=cols).sort_values(["date", "account"]).reset_index(drop=True)


# ── the year's summary ───────────────────────────────────────────────────────
def fy_summary(start: int, df: "pd.DataFrame | None" = None) -> "dict[str, pd.DataFrame]":
    """The year by account (``by_account``), and its detail: ``interest`` (by security), ``accrued``
    (purchases) and ``gains`` (realized events)."""
    lo, hi = fy_bounds(start)
    it = interest_rows(start, df)
    ac = accrued_paid_rows(start)
    ev = realized_events()
    ev = ev[[lo <= d <= hi for d in ev["date"]]] if not ev.empty else ev
    accts = sorted(set(it["account"]) | set(ac["account"]) | set(ev["account"]))
    rows = []
    for a in accts:
        i = it[it["account"] == a]
        e = ev[ev["account"] == a]
        got = i.loc[i["basis"] != "projected", "amount"].sum()
        rest = i.loc[i["basis"] == "projected", "amount"].sum()
        rows.append({"account": a, "interest_to_date": got, "interest_to_come": rest, "interest": got + rest,
                     "tds": (got + rest) * TDS_RATE, "after_tds": (got + rest) * (1 - TDS_RATE),
                     "not_received": i.loc[i["basis"] == "not received", "amount"].sum(),
                     "accrued_paid": ac.loc[ac["account"] == a, "accrued"].sum(),
                     "short_term": e.loc[e["term"] == "Short-term", "gain"].sum(),
                     "long_term": e.loc[e["term"] == "Long-term", "gain"].sum(),
                     "unlisted": e.loc[e["term"] == "Unlisted", "gain"].sum()})
    by = pd.DataFrame(rows, columns=["account", "interest_to_date", "interest_to_come", "interest", "tds",
                                     "after_tds", "not_received", "accrued_paid", "short_term", "long_term", "unlisted"])
    per_sec = (it.groupby(["account", "issuer", "isin"]).agg(amount=("amount", "sum"), coupons=("amount", "count"),
                                                             projected=("basis", lambda s: (s == "projected").sum()))
               .reset_index().sort_values(["account", "amount"], ascending=[True, False])) if not it.empty else \
        pd.DataFrame(columns=["account", "issuer", "isin", "amount", "coupons", "projected"])
    return {"by_account": by, "interest": per_sec, "accrued": ac, "gains": ev.reset_index(drop=True)}
