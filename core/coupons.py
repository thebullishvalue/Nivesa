# -*- coding: utf-8 -*-
"""
Nivesa — coupon tracking (3.8.0): did the interest the book projects actually arrive?

Interest is never booked as a transaction: each coupon is worked out from the bond's terms and the
units held on its date (core.views.past_cashflows). From the date the user starts tracking
(``book_settings['coupon_tracking_from']``), every such coupon is either confirmed — the user, or an
imported statement, says the money came (core.extras.coupon_receipts) — or still awaited. One awaited
more than ``GRACE_DAYS`` after its date is late: the issuer may have missed it, or nobody has looked.

4.1.0: a coupon is in one of four states: ``received``; ``missing`` (the user looked and it was not there);
``late`` and ``due`` (nobody has said, past the grace days or inside them). Three things are kept apart:
the interest before tax, which the tax report counts, and what the bank credited after TDS; the day the
money came, and the day the user signed it off. Nothing here changes the ledger or the projections.
"""

from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from core.config import said
from core.db import _connect, db_query
from core.extras import coupon_misses, coupon_receipts, setting, set_setting
from core.tax import TDS_RATE

#: Days after its date a coupon may take to arrive (the issuer pays on the next business day; the
#: platform credits a day or two later) before it is called late.
GRACE_DAYS = 7

#: A record still belongs to a coupon whose date a corrected term has moved by up to this many days. The
#: shortest gap between two coupons of a bond is a month, so a record can never reach its neighbour.
MATCH_DAYS = 10

#: How long before its date a coupon can be paid: the last one comes with the principal, which is paid on the
#: working day BEFORE a holiday (SEBI's day-count circular, 11 Nov 2016); a long weekend is five days at most.
EARLY_DAYS = 5

#: Two figures within a rupee are the same payment, rounded.
ROUNDING = 1.0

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
    """The projected coupons since tracking began, each with its status: ``received`` (confirmed, with the
    interest, and the bank credit and date where noted), ``missing`` (looked for, not there), ``late`` (more than GRACE_DAYS past, not confirmed) or ``due`` (inside
    the grace days). Empty when tracking has not been started."""
    today = today or date.today()
    since = since or tracking_from()
    if since is None:
        return pd.DataFrame()
    ex = expected_coupons(since, today, flt)
    keys = list(zip(ex["bond_id"], ex["account"], ex["due_date"]))
    rc, ms = coupon_receipts(), coupon_misses()
    got, missed = match_records(keys, rc), match_records(keys, ms)

    def col(frame, hits, name):
        return pd.Series([frame[name].iloc[hits[k]] if k in hits else None for k in keys], index=ex.index, dtype=object)

    for name, src in (("receipt_id", "receipt_id"), ("received_amount", "amount"), ("received_date", "received_date"),
                      ("credited", "credited"), ("confirmed_at", "confirmed_at"), ("source", "source")):
        ex[name] = col(rc, got, src)
    for name in ("received_amount", "credited"):
        ex[name] = pd.to_numeric(ex[name])
    ex["checked_at"] = col(ms, missed, "checked_at")
    ex["status"] = ["received" if k in got else "missing" if k in missed
                    else "late" if today - k[2] > timedelta(days=GRACE_DAYS) else "due" for k in keys]
    ex["days_past"] = [(today - d).days for d in ex["due_date"]]
    return ex.sort_values(["due_date", "issuer", "account"]).reset_index(drop=True)


def match_records(keys, records: pd.DataFrame) -> dict:
    """Which record belongs to which coupon: ``{(bond_id, account, due_date): row number in records}``. The exact
    date first; then, for a coupon whose date a corrected term has moved, the nearest unclaimed record of the
    same bond and account within MATCH_DAYS."""
    keys = list(keys)
    if records.empty or not keys:
        return {}
    at = {k: n for n, k in enumerate(zip(records["bond_id"], records["account"], records["due_date"]))}
    out = {k: at[k] for k in keys if k in at}
    free: dict = {}
    for k, n in at.items():
        if k not in out:
            free.setdefault(k[:2], []).append((k[2], n))
    near = sorted((abs((k[2] - d).days), str(k), k, n) for k in keys if k not in out for d, n in free.get(k[:2], [])
                  if abs((k[2] - d).days) <= MATCH_DAYS)
    used = set()
    for _gap, _s, k, n in near:
        if k not in out and n not in used:
            out[k] = n
            used.add(n)
    return out


def unmatched_receipts(today: "date | None" = None, flt: str = "All") -> pd.DataFrame:
    """Confirmations since tracking began that no projected coupon answers to any more: the purchase was
    removed, or the terms changed by more than a few days. Shown so that they can be removed, never dropped."""
    since, rc = tracking_from(), coupon_receipts()
    if since is None or rc.empty:
        return pd.DataFrame()
    ex = expected_coupons(since - timedelta(days=MATCH_DAYS), today, flt)
    hit = set(match_records(zip(ex["bond_id"], ex["account"], ex["due_date"]), rc).values())
    out = rc[[n not in hit and d >= since and flt in ("All", a)
              for n, (d, a) in enumerate(zip(rc["due_date"], rc["account"]))]]
    s = db_query("SELECT bond_id, issuer, isin FROM securities")
    return out.merge(s, on="bond_id", how="left").reset_index(drop=True)


def after_tds(gross: float) -> float:
    """What the bank shows for a coupon when TDS is deducted."""
    return round(float(gross) * (1 - TDS_RATE), 2)


def gross_interest(projected: float, credited: float, tds: "float | None" = None) -> float:
    """The interest before tax behind a bank credit. With the TDS given it is the sum of the two. Without it, a
    credit equal to the coupon had no TDS and one equal to the coupon less 10% had it; any other figure is not
    guessed at (ValueError), because the tax report would carry the guess."""
    if tds is not None:
        return round(credited + tds, 2)
    whole, net = abs(credited - projected), abs(credited - after_tds(projected))
    if min(whole, net) > ROUNDING:
        raise ValueError("neither the whole coupon nor the coupon less 10% TDS")
    return round(credited, 2) if whole <= net else round(float(projected), 2)


def credit_date_error(due: date, got: "date | None", today: "date | None" = None) -> "str | None":
    """Why ``got`` cannot be the day this coupon's money came, or None when it can."""
    if got is None:
        return None
    if got > (today or date.today()):
        return "The credit date is after today."
    if got < due - timedelta(days=EARLY_DAYS):
        return f"The credit date is more than {EARLY_DAYS} days before the coupon was due ({due:%d %b %Y})."
    return None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def confirm_coupons(rows, source: str = "you") -> int:
    """Confirm coupons as received: ``rows`` of (bond_id, account, due_date, interest before tax, date received
    or None when not noted[, bank credit]). All of one call carry one sign-off time, so they can be undone
    together. A coupon already confirmed is left as it is. Returns how many were added."""
    n, now = 0, _now()
    with closing(_connect()) as conn, conn:
        for bid, acct, due, amt, got, *more in rows:
            credit = more[0] if more else None
            cur = conn.execute(
                "INSERT INTO coupon_receipts (bond_id, account, due_date, amount, received_date, credited, confirmed_at, "
                "source) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT (bond_id, account, due_date) DO NOTHING",
                (bid, acct, due.isoformat(), round(float(amt), 2), got.isoformat() if got else None,
                 None if credit is None else round(float(credit), 2), now, source))
            n += cur.rowcount
            _clear_miss(conn, bid, acct, due)
    return n


def _clear_miss(conn, bid, acct, due) -> None:
    conn.execute("DELETE FROM coupon_misses WHERE bond_id=? AND account=? AND "
                 "ABS(JULIANDAY(due_date) - JULIANDAY(?)) <= ?", (bid, acct, due.isoformat(), MATCH_DAYS))


def mark_missing(rows) -> int:
    """Record that coupons were looked for and had not come: ``rows`` of (bond_id, account, due_date)."""
    n, now = 0, _now()
    with closing(_connect()) as conn, conn:
        for bid, acct, due in rows:
            n += conn.execute("INSERT INTO coupon_misses (bond_id, account, due_date, checked_at) VALUES (?,?,?,?) "
                              "ON CONFLICT (bond_id, account, due_date) DO NOTHING",
                              (bid, acct, due.isoformat(), now)).rowcount
    return n


def unmark_missing(rows) -> None:
    """Put coupons marked as not received back among those to check."""
    with closing(_connect()) as conn, conn:
        for bid, acct, due in rows:
            _clear_miss(conn, bid, acct, due)


def unconfirm(receipt_ids) -> None:
    with closing(_connect()) as conn, conn:
        conn.executemany("DELETE FROM coupon_receipts WHERE receipt_id=?", [(int(r),) for r in receipt_ids])


def late_coupon_notices(today: "date | None" = None) -> list[dict]:
    """The rail's caveat for coupons past their grace days with no confirmation."""
    try:
        st_ = coupon_status(today)
    except Exception as e:       # a notice must never take the page down
        said("source", "failed", "coupon status", why=f"{type(e).__name__}: {e}", once="late coupons", instead="no late-coupon notice")
        return []
    if st_.empty:
        return []
    from core.formatting import fmt_inr

    def lines(g) -> str:
        per = g.groupby(["issuer", "isin"]).agg(n=("due_date", "count"), amt=("amount", "sum")).reset_index()
        names = "; ".join(f"{r['issuer']} {r['isin']} ({r['n']} coupon{'s' if r['n'] != 1 else ''}, {fmt_inr(r['amt'])})"
                          for _, r in per.sort_values("amt", ascending=False).head(3).iterrows())
        return names + (f" and {len(per) - 3} more" if len(per) > 3 else "")

    out = []
    gone, late = st_[st_["status"] == "missing"], st_[st_["status"] == "late"]
    if len(gone):
        out.append({"kind": "danger", "title": "Coupons not received",
                    "body": f"{len(gone)} coupon{'s' if len(gone) != 1 else ''} · {fmt_inr(gone['amount'].sum())} looked "
                            f"for and not found: {lines(gone)}. Ask the platform or the debenture trustee; tick "
                            f"{'it' if len(gone) == 1 else 'them'} under Operations · Coupons when the money comes."})
    if len(late):
        out.append({"kind": "warning", "title": "Coupons not confirmed",
                    "body": f"{len(late)} coupon{'s' if len(late) != 1 else ''} · {fmt_inr(late['amount'].sum())} more than "
                            f"{GRACE_DAYS} days past their date and not checked yet: {lines(late)}. Tick them off "
                            f"against the bank statement under Operations · Coupons."})
    return out
