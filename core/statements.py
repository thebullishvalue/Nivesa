# -*- coding: utf-8 -*-
"""
Nivesa — reading a platform's cashflow statement (3.8.0) and checking the book against it.

Two formats are read:
  · the platform's "Cashflow View All" export (.xlsx or .csv): one row per payment — ISIN, Security Name,
    Amount, Amount After TDS, Type (Interest / Maturity), No. of Bonds, Date;
  · GoldenPi's per-ISIN cashflow (.csv): the ISIN and units held in its header, then "Interest Receivable
    Due Dates" — Date, Face Value (the principal repaid that day), Total Interest, …

Both become rows of (isin, date, kind ∈ {interest, principal}, amount, units). ``reconcile`` lays each
row beside the book for one account — a past coupon to confirm, a past repayment recorded or not, a
future repayment matching the bond's schedule or not — and nothing is written until the user applies
the preview: coupons are confirmed (core.coupons) and differing schedules replaced (core.schedule).
Only payment data is read; the investor's name, PAN, phone and e-mail in a GoldenPi header are skipped.
"""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta

import pandas as pd

from core.db import db_query

#: A statement's date and the book's may differ by a holiday or a credit delay.
COUPON_MATCH_DAYS = 10
PRINCIPAL_MATCH_DAYS = 20

COLS = ["isin", "date", "kind", "amount", "units"]


def _signed(x: float) -> str:
    """A difference with its sign, the typographic minus (U+2212) as every family number (3.9.1)."""
    return f"{x:+,.2f}".replace("-", "\u2212")


def _num(v) -> float:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return 0.0
    s = str(v).replace(",", "").replace("₹", "").strip()
    return float(s) if s not in ("", "-", "nan") else 0.0


def _from_table(df: pd.DataFrame) -> pd.DataFrame:
    """The "Cashflow View All" table, wherever its header row sits."""
    for i in range(min(len(df), 15)):
        row = [str(x).strip() for x in df.iloc[i].tolist()]
        if "ISIN" in row and "Type" in row and "Date" in row:
            body = df.iloc[i + 1:].copy()
            body.columns = row
            break
    else:
        raise ValueError("no header row with ISIN, Type and Date was found")
    body = body[body["ISIN"].astype(str).str.strip().str.len() == 12]
    kind = body["Type"].astype(str).str.strip().str.lower().map(
        lambda t: "interest" if t.startswith("interest") else ("principal" if t.startswith(("maturity", "principal",
                                                                                            "redemption")) else None))
    out = pd.DataFrame({"isin": body["ISIN"].astype(str).str.strip().str.upper(),
                        "date": pd.to_datetime(body["Date"], dayfirst=True, errors="coerce").dt.date,
                        "kind": kind, "amount": body["Amount"].map(_num),
                        "units": body["No. of Bonds"].map(_num) if "No. of Bonds" in body else 0.0})
    return out.dropna(subset=["date", "kind"]).reset_index(drop=True)


def _from_goldenpi(text: str) -> pd.DataFrame:
    rows = list(csv.reader(io.StringIO(text)))
    isin, units, out, in_sched = None, 0.0, [], False
    for r in rows:
        cells = [c.strip() for c in r]
        if not cells or not any(cells):
            continue
        head = cells[0]
        if head == "ISIN" and len(cells) > 1:
            isin = cells[1].upper()
        elif head.startswith("Number of Outstanding Units") and len(cells) > 1:
            units = _num(cells[1])
        elif head.startswith("Interest Receivable Due Dates"):
            in_sched = True
        elif in_sched and head == "Date":
            continue
        elif in_sched:
            d = pd.to_datetime(head, dayfirst=True, errors="coerce")
            if pd.isna(d):
                in_sched = False
                continue
            principal, interest = _num(cells[1] if len(cells) > 1 else 0), _num(cells[2] if len(cells) > 2 else 0)
            if interest > 0:
                out.append((isin, d.date(), "interest", interest, units))
            if principal > 0:
                out.append((isin, d.date(), "principal", principal, units))
    if not isin:
        raise ValueError("the GoldenPi file names no ISIN")
    return pd.DataFrame(out, columns=COLS)


def parse_statement(data: bytes, name: str) -> pd.DataFrame:
    """A statement file's payments as rows of (isin, date, kind, amount, units). ValueError when the file
    is neither format."""
    low = name.lower()
    try:
        if low.endswith((".xlsx", ".xls")):
            return _from_table(pd.read_excel(io.BytesIO(data), header=None))
        text = data.decode("utf-8-sig", errors="replace")
        if "Interest Receivable Due Dates" in text:
            return _from_goldenpi(text)
        return _from_table(pd.read_csv(io.StringIO(text), header=None, dtype=str))
    except ValueError:
        raise
    except Exception as e:      # an unreadable file is the user's to fix, not a crash
        raise ValueError(f"it does not open as an Excel or CSV file ({e})") from e


def reconcile(rows: pd.DataFrame, account: str, today: "date | None" = None) -> pd.DataFrame:
    """Each statement row beside the book for ``account``: bond_id, issuer, status, note, and for a coupon
    the projected due date it matches (``due_date``) and the projected amount."""
    from core.coupons import coupon_receipts, expected_coupons, match_records, tracking_from
    from core.schedule import schedules
    today = today or date.today()
    secs = db_query("SELECT bond_id, isin, issuer, maturity_date, face_value FROM securities")
    terms = {r["bond_id"]: (pd.to_datetime(r["maturity_date"]).date(), float(r["face_value"])) for _, r in secs.iterrows()}
    by_isin = {r["isin"]: (r["bond_id"], r["issuer"]) for _, r in secs.iterrows()}
    out = rows.copy()
    out["bond_id"] = [by_isin.get(i, (None, None))[0] for i in out["isin"]]
    out["issuer"] = [by_isin.get(i, (None, ""))[1] for i in out["isin"]]
    past = out[(out["kind"] == "interest") & (out["date"] <= today)]
    since = (min(past["date"]) - timedelta(days=COUPON_MATCH_DAYS)) if not past.empty else today
    ex = expected_coupons(since, today, account)
    rc = coupon_receipts()
    got = set(match_records(zip(ex["bond_id"], ex["account"], ex["due_date"]), rc))
    reps = db_query("SELECT bond_id, trade_date, amount FROM transactions WHERE account=? AND "
                    "transaction_type='Principal_Repayment'", (account,))
    reps["trade_date"] = pd.to_datetime(reps["trade_date"]).dt.date if not reps.empty else []
    plans = schedules()
    start = tracking_from()
    status, note, due, proj = [], [], [], []
    used = set()
    for _, r in out.iterrows():
        s, n, dd, pa = "", "", None, None
        if r["bond_id"] is None:
            s, n = "unknown", "ISIN not in the securities master"
        elif r["kind"] == "interest" and r["date"] > today:
            s, n = "future", "future coupon"
        elif r["kind"] == "interest" and start is not None and r["date"] < start:
            # 3.9.0: coupons before tracking starts are not followed, so they are not confirmed either
            s, n = "before tracking", f"before coupon tracking starts ({start:%d %b %Y})"
        elif r["kind"] == "interest":
            cand = ex[(ex["bond_id"] == r["bond_id"])]
            cand = cand[[abs((d - r["date"]).days) <= COUPON_MATCH_DAYS and (r["bond_id"], d) not in used
                         for d in cand["due_date"]]] if not cand.empty else cand
            if cand.empty:
                s, n = "unmatched", "no projected coupon near this date — check the holding or the terms"
            else:
                c = cand.iloc[min(range(len(cand)), key=lambda k: abs((cand["due_date"].iloc[k] - r["date"]).days))]
                dd, pa = c["due_date"], float(c["amount"])
                used.add((r["bond_id"], dd))
                if (r["bond_id"], account, dd) in got:
                    s, n = "confirmed", "already confirmed"
                else:
                    s = "to confirm"
                    diff = r["amount"] - pa
                    # 3.15.0: within a rupee (rounding); 0.5% let a ₹17.81 shortfall on a ₹5,917.81 coupon pass
                    n = "matches the projection" if abs(diff) <= 1.0 else \
                        f"projection {pa:,.2f} — differs by {_signed(diff)}"
        elif r["date"] <= today:
            g = reps[(reps["bond_id"] == r["bond_id"])] if not reps.empty else reps
            hit = g[[abs((d - r["date"]).days) <= PRINCIPAL_MATCH_DAYS for d in g["trade_date"]]] if not g.empty else g
            if hit.empty:
                s, n = "not recorded", "repayment not in the ledger — record it under Record Transaction"
            else:
                diff = r["amount"] - float(hit["amount"].sum())
                s, n = "recorded", "recorded" if abs(diff) < 1.0 else f"recorded, differs by {_signed(diff)}"
        else:
            per = r["amount"] / r["units"] if r["units"] else None
            plan = plans.get(r["bond_id"], [])
            mat, face = terms[r["bond_id"]]
            near = [a for d, a in plan if abs((d - r["date"]).days) <= PRINCIPAL_MATCH_DAYS]
            if not near and abs((mat - r["date"]).days) <= PRINCIPAL_MATCH_DAYS:
                # at maturity the bond repays what its schedule has not: today's face less what is still due
                near = [face - sum(a for d, a in plan if today < d and (mat - d).days > PRINCIPAL_MATCH_DAYS)]
            if per is None:
                s, n = "future", "units not given"
            elif near and abs(near[0] - per) < 0.01:
                s, n = "in schedule", "matches the schedule"
            else:
                s, n = "schedule differs", (f"schedule has {near[0]:,.2f} per bond" if near
                                            else "not in the bond's schedule") + f"; statement {per:,.2f} per bond"
        status.append(s)
        note.append(n)
        due.append(dd)
        proj.append(pa)
    out["status"], out["note"], out["due_date"], out["projected"] = status, note, due, proj
    return out.sort_values(["date", "isin", "kind"]).reset_index(drop=True)


def statement_owner(rows: pd.DataFrame, account: str) -> "str | None":
    """Another account this file fits better than ``account`` (4.2.0), or None: each past or present holding of an
    ISIN at the units the file names counts one. A statement filed under the wrong account would confirm that
    account's coupons on somebody else's payments."""
    lots = db_query("SELECT s.isin, t.account, t.units, t.trade_date FROM transactions t JOIN securities s USING (bond_id) "
                    "WHERE t.transaction_type IN ('Buy','Sell')")
    if lots.empty or rows.empty:
        return None
    lots["trade_date"] = pd.to_datetime(lots["trade_date"]).dt.date
    today = date.today()
    named = {(r.isin, min(r.date, today), float(r.units)) for r in rows.itertuples() if r.units}
    score = {a: sum(abs(g.loc[(g["isin"] == i) & (g["trade_date"] <= d), "units"].sum() - u) < 1e-6 for i, d, u in named)
             for a, g in lots.groupby("account")}
    best = max(score, key=score.get)
    return best if score[best] > score.get(account, 0) else None


def statement_schedules(rec: pd.DataFrame, today: "date | None" = None) -> "dict[str, list[tuple[date, float]]]":
    """For each bond whose future repayments differ from its schedule: the schedule the statement implies —
    instalments already past kept from the current schedule, the future ones per bond from the statement."""
    from core.schedule import schedules
    today = today or date.today()
    plans = schedules()
    out = {}
    for bid in rec.loc[rec["status"] == "schedule differs", "bond_id"].unique():
        fut = rec[(rec["bond_id"] == bid) & (rec["kind"] == "principal") & (rec["date"] > today) & (rec["units"] > 0)]
        rows = [(d, a) for d, a in plans.get(bid, []) if d <= today]
        rows += [(d, round(a / u, 6)) for d, a, u in zip(fut["date"], fut["amount"], fut["units"])]
        out[bid] = sorted(dict(rows).items())
    return out
