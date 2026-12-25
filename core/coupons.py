# -*- coding: utf-8 -*-
"""
Nivesa — coupon tracking (3.8.0): did the interest the book projects actually arrive?

Interest is never booked as a transaction: each coupon is worked out from the bond's terms and the
units held on its date (core.views.past_cashflows). From the date the user starts tracking
(``book_settings['coupon_tracking_from']``), every such coupon is either confirmed — the user, or an
imported statement, says the money came (core.extras.coupon_receipts) — or still awaited. One awaited
more than ``GRACE_DAYS`` after its date is late: the issuer may have missed it, or the entry was not
made. Nothing here changes the ledger or the projections.
"""

from __future__ import annotations

from contextlib import closing
from datetime import date, timedelta

import pandas as pd

from core.db import _connect, db_query
from core.extras import coupon_receipts, setting, set_setting

#: Days after its date a coupon may take to arrive (the issuer pays on the next business day; the
#: platform credits a day or two later) before it is called late.
GRACE_DAYS = 7

TRACK_KEY = "coupon_tracking_from"


def tracking_from() -> "date | None":
    v = setting(TRACK_KEY)
    return pd.to_datetime(v).date() if v else None


def set_tracking_from(d: "date | None") -> None:
    set_setting(TRACK_KEY, d.isoformat() if d else None)


def _bond_ids() -> dict:
    s = db_query("SELECT bond_id, isin FROM securities")
    return {} if s.empty else dict(zip(s["isin"], s["bond_id"]))


def expected_coupons(since: date, today: "date | None" = None, flt: str = "All") -> pd.DataFrame:
    """Every coupon the book projects from ``since`` to today: bond_id, isin, issuer, account, due_date,
    amount (gross)."""
    from core.views import past_cashflows
    today = today or date.today()
    cols = ["bond_id", "isin", "issuer", "account", "due_date", "amount"]
    if since > today:
        return pd.DataFrame(columns=cols)
    # past_cashflows counts back from the clock's today; reach back far enough for ``since`` either way
    pc = past_cashflows(flt, days=(max(today, date.today()) - since).days)
    if pc.empty:
        return pd.DataFrame(columns=cols)
    pc = pc[(pc["coupon"] > 0.005) & (pd.to_datetime(pc["date"]).dt.date <= today)]
    ids = _bond_ids()
    out = pd.DataFrame({"bond_id": pc["isin"].map(ids), "isin": pc["isin"], "issuer": pc["issuer"],
                        "account": pc["account"], "due_date": pd.to_datetime(pc["date"]).dt.date,
                        "amount": pc["coupon"].round(2)})
    return out[out["due_date"] >= since].reset_index(drop=True)


def coupon_status(today: "date | None" = None, flt: str = "All", since: "date | None" = None) -> pd.DataFrame:
    """The projected coupons since tracking began, each with its status: ``received`` (confirmed, with
    the amount and date received), ``late`` (more than GRACE_DAYS past, not confirmed) or ``due`` (inside
    the grace days). Empty when tracking has not been started."""
    today = today or date.today()
    since = since or tracking_from()
    if since is None:
        return pd.DataFrame()
    ex = expected_coupons(since, today, flt)
    rc = coupon_receipts()
    if not rc.empty:
        rc = rc.rename(columns={"amount": "received_amount"})
        ex = ex.merge(rc[["receipt_id", "bond_id", "account", "due_date", "received_amount", "received_date"]],
                      on=["bond_id", "account", "due_date"], how="left")
    else:
        ex = ex.assign(receipt_id=None, received_amount=None, received_date=None)
    late = [today - d > timedelta(days=GRACE_DAYS) for d in ex["due_date"]]
    ex["status"] = ["received" if pd.notna(r) else ("late" if lt else "due")
                    for r, lt in zip(ex["receipt_id"], late)]
    ex["days_past"] = [(today - d).days for d in ex["due_date"]]
    return ex.sort_values(["due_date", "issuer", "account"]).reset_index(drop=True)


def confirm_coupons(rows) -> int:
    """Confirm coupons as received: ``rows`` of (bond_id, account, due_date, amount, received_date).
    A coupon already confirmed is left as it is. Returns how many were added."""
    n = 0
    with closing(_connect()) as conn, conn:
        for bid, acct, due, amt, got in rows:
            cur = conn.execute(
                "INSERT INTO coupon_receipts (bond_id, account, due_date, amount, received_date) VALUES (?,?,?,?,?) "
                "ON CONFLICT (bond_id, account, due_date) DO NOTHING",
                (bid, acct, due.isoformat(), round(float(amt), 2), (got or due).isoformat()))
            n += cur.rowcount
    return n


def unconfirm(receipt_ids) -> None:
    with closing(_connect()) as conn, conn:
        conn.executemany("DELETE FROM coupon_receipts WHERE receipt_id=?", [(int(r),) for r in receipt_ids])


def late_coupon_notices(today: "date | None" = None) -> list[dict]:
    """The rail's caveat for coupons past their grace days with no confirmation."""
    try:
        st_ = coupon_status(today)
    except Exception:       # a notice must never take the page down
        return []
    if st_.empty:
        return []
    late = st_[st_["status"] == "late"]
    if late.empty:
        return []
    from core.formatting import fmt_inr
    per = late.groupby(["issuer", "isin"]).agg(n=("due_date", "count"), amt=("amount", "sum")).reset_index()
    names = "; ".join(f"{r['issuer']} {r['isin']} ({r['n']} coupon{'s' if r['n'] != 1 else ''}, {fmt_inr(r['amt'])})"
                      for _, r in per.sort_values("amt", ascending=False).head(3).iterrows())
    more = f" and {len(per) - 3} more" if len(per) > 3 else ""
    return [{"kind": "warning", "title": "Coupons not confirmed",
             "body": f"{len(late)} coupon{'s' if len(late) != 1 else ''} · {fmt_inr(late['amount'].sum())} more than "
                     f"{GRACE_DAYS} days past their date with no confirmation: {names}{more}. Tick them off against "
                     f"the bank statement, or import the platform's.", "go": ("coupons", "Confirm them", {})}]
