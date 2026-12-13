# -*- coding: utf-8 -*-
"""
Nivesa — the contractual redemption schedule: when a bond pays its principal back, and how much per
bond each time.

Many NCDs do not repay at maturity but in instalments (quarterly, half-yearly, …) set out in their
offer document. The ledger records what was RECEIVED (Principal_Repayment transactions, which step the
face value down); this table records what is DUE, once per security:

    redemption_schedule (schedule_id, bond_id, due_date, principal_per_unit, source, notes)

``principal_per_unit`` is rupees per bond on that date, against the bond's ORIGINAL face. The schedule
drives the projections (cashflows, yield to cost, duration) and the "repayments due" list: a scheduled
date that has passed with no repayment recorded for an account holding the bond on that date is shown,
and can be recorded for every such account in one step (``record_due``), through the same face
step-down and chronology check the Record Transaction form uses.
"""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import closing
from datetime import date, timedelta

import pandas as pd

from core.config import logger
from core.db import _connect, claim_face_adjustment, db_query, validate_ledger
from core.formatting import fmt_inr

_TABLE = """
CREATE TABLE IF NOT EXISTS redemption_schedule (
    schedule_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    bond_id            TEXT NOT NULL REFERENCES securities (bond_id),
    due_date           TEXT NOT NULL,
    principal_per_unit REAL NOT NULL CHECK (principal_per_unit > 0),
    source             TEXT,
    notes              TEXT,
    UNIQUE (bond_id, due_date)
)"""

#: The bond's interest day, when it is not the maturity date's day (1-31; 31 = month-end). One row per
#: bond that has one; none means interest falls on the maturity date's day each period.
_TERMS = """
CREATE TABLE IF NOT EXISTS bond_terms (
    bond_id    TEXT PRIMARY KEY REFERENCES securities (bond_id),
    coupon_day INTEGER CHECK (coupon_day BETWEEN 1 AND 31)
)"""

#: A recorded repayment this many days either side of a scheduled date counts as that instalment
#: (issuers pay on the next business day; entries are made on the day the money arrives).
MATCH_DAYS = 20


def schedule_init() -> bool:
    try:
        with closing(_connect()) as conn, conn:
            conn.execute(_TABLE)
            conn.execute(_TERMS)
        return True
    except sqlite3.Error as e:
        logger.error(f"Redemption schedule init failed: {e}")
        return False


def _exists() -> bool:
    try:
        with closing(_connect()) as conn:
            return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='redemption_schedule'"
                                ).fetchone() is not None
    except sqlite3.Error:
        return False


def schedules() -> "dict[str, list[tuple[date, float]]]":
    """Every bond's schedule: bond_id → [(due_date, principal_per_unit)], in date order (empty when the
    book has no schedule table yet)."""
    if not _exists():
        return {}
    df = db_query("SELECT bond_id, due_date, principal_per_unit FROM redemption_schedule ORDER BY bond_id, due_date")
    out: dict = {}
    for _, r in df.iterrows():
        out.setdefault(r["bond_id"], []).append((pd.to_datetime(r["due_date"]).date(), float(r["principal_per_unit"])))
    return out


def _terms_exist() -> bool:
    try:
        with closing(_connect()) as conn:
            return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bond_terms'").fetchone() is not None
    except sqlite3.Error:
        return False


def coupon_days() -> "dict[str, int]":
    """bond_id → interest day, for the bonds that have one (empty when the book has no terms table)."""
    if not _terms_exist():
        return {}
    df = db_query("SELECT bond_id, coupon_day FROM bond_terms WHERE coupon_day IS NOT NULL")
    return {r["bond_id"]: int(r["coupon_day"]) for _, r in df.iterrows()}


def set_coupon_day(bond_id: str, day: "int | None") -> None:
    """Set (1-31) or clear (None: the maturity date's day) a bond's interest day."""
    with closing(_connect()) as conn, conn:
        if day is None:
            conn.execute("DELETE FROM bond_terms WHERE bond_id=?", (bond_id,))
        else:
            conn.execute("INSERT INTO bond_terms (bond_id, coupon_day) VALUES (?, ?) "
                         "ON CONFLICT(bond_id) DO UPDATE SET coupon_day=excluded.coupon_day", (bond_id, int(day)))


def schedule_frame(bond_id: str) -> pd.DataFrame:
    if not _exists():
        return pd.DataFrame(columns=["due_date", "principal_per_unit", "source", "notes"])
    return db_query("SELECT due_date, principal_per_unit, source, notes FROM redemption_schedule "
                    "WHERE bond_id=? ORDER BY due_date", (bond_id,))


def original_face(bond_id: str) -> float:
    """Face per bond at issue: today's face plus every step-down a recorded repayment has made."""
    r = db_query(
        "SELECT s.face_value + COALESCE((SELECT SUM(price) FROM transactions t WHERE t.bond_id=s.bond_id "
        "AND t.transaction_type='Principal_Repayment' AND t.owns_face_adj=1), 0) AS f "
        "FROM securities s WHERE s.bond_id=?", (bond_id,))
    return float(r["f"].iloc[0]) if not r.empty and pd.notna(r["f"].iloc[0]) else 0.0


def parse_lines(text: str) -> "list[tuple[date, float]]":
    """``YYYY-MM-DD, amount`` (or ``DD-MM-YYYY``; comma, tab or spaces) per line → [(date, amount)].
    Raises ValueError naming the first line it cannot read."""
    rows = []
    for n, line in enumerate((text or "").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p for p in line.replace("\t", ",").replace(";", ",").replace(" ", ",").split(",") if p]
        if len(parts) < 2:
            raise ValueError(f"line {n}: expected a date and an amount, got “{line}”")
        try:
            d = pd.to_datetime(parts[0], dayfirst=not parts[0][:4].isdigit()).date()
            a = float(parts[-1].replace("₹", "").replace("_", ""))
        except (ValueError, TypeError):
            raise ValueError(f"line {n}: could not read “{line}”") from None
        rows.append((d, a))
    return sorted(rows)


def equal_instalments(first: date, every_months: int, count: int, total: float) -> "list[tuple[date, float]]":
    """``count`` equal instalments of ``total`` every ``every_months`` months from ``first``, the last
    taking the rounding (amounts to the paisa)."""
    from dateutil.relativedelta import relativedelta
    each = round(total / count, 2)
    out = [(first + relativedelta(months=every_months * k), each) for k in range(count)]
    out[-1] = (out[-1][0], round(total - each * (count - 1), 2))
    return out


def check(rows, *, face: float, issue: "date | None", maturity: date,
          today: "date | None" = None) -> "tuple[list[str], list[str]]":
    """``(errors, warnings)`` for a schedule against the bond's terms.

    ``face`` is the bond's CURRENT face per bond — the one figure both the Add and the Edit form know.
    Instalments dated after ``today`` are what is still to be repaid, so they may not add up to more
    than it; if they add up to less, the rest is repaid at maturity. Instalments on or before today
    are already reflected in the current face (a bond added part-way through its life, or one whose
    repayments are recorded), so only their dates and amounts are checked."""
    today = today or date.today()
    errors, warnings = [], []
    if not rows:
        return errors, warnings
    dates = [d for d, _a in rows]
    if len(set(dates)) != len(dates):
        errors.append("a date appears twice")
    if any(a <= 0 for _d, a in rows):
        errors.append("every amount must be above zero")
    if any(d > maturity for d in dates):
        errors.append(f"a date falls after maturity ({maturity:%d %b %Y})")
    if issue is not None and any(d <= issue for d in dates):
        errors.append(f"a date falls on or before the issue date ({issue:%d %b %Y})")
    ahead = sum(a for d, a in rows if d > today)
    if face > 0 and ahead > face + 0.5:
        errors.append(f"the instalments still to come add up to {fmt_inr(ahead)}, more than the current face of "
                      f"{fmt_inr(face)}")
    elif face > 0 and face - ahead > 0.5:
        warnings.append(f"the instalments still to come add up to {fmt_inr(ahead)} of a {fmt_inr(face)} face; the "
                        f"remaining {fmt_inr(face - ahead)} is treated as repaid at maturity")
    return errors, warnings


def replace_schedule(bond_id: str, rows, source: str = "entered", notes: "str | None" = None) -> None:
    """Replace a bond's whole schedule in one transaction (an empty ``rows`` clears it)."""
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM redemption_schedule WHERE bond_id=?", (bond_id,))
        conn.executemany(
            "INSERT INTO redemption_schedule (bond_id, due_date, principal_per_unit, source, notes) VALUES (?,?,?,?,?)",
            [(bond_id, d.isoformat(), float(a), source, notes) for d, a in rows])
    logger.info(f"Redemption schedule set for {bond_id}: {len(rows)} instalments")


def due_unrecorded(today: "date | None" = None) -> pd.DataFrame:
    """Principal an account was due and has no repayment recorded for (within ``MATCH_DAYS``): one row
    per (bond, date, account) with the units held then and the amount due; empty when all is recorded.

    Two things make principal due:
      · a scheduled instalment (``redemption_schedule``) on or before ``today``;
      · a step-down already recorded for the bond (3.7.3). The face value is the BOND's, one figure for
        every account: when one account's repayment steps it down — a maturity recorded for one holder —
        every other account holding the bond that day was repaid the same per bond. Before this, the
        first holder's entry took the face to zero for all, and the others' positions left the book
        with nothing recorded and no warning.
    The two are one instalment when they fall within ``MATCH_DAYS`` of each other (the schedule's date
    and amount are kept)."""
    today = today or date.today()
    cols = ["bond_id", "issuer", "isin", "due_date", "account", "units", "principal_per_unit", "amount", "basis"]
    events = []                                  # (bond_id, issuer, isin, due Timestamp, per unit, basis)
    if _exists():
        sch = db_query("SELECT r.bond_id, r.due_date, r.principal_per_unit, s.issuer, s.isin "
                       "FROM redemption_schedule r JOIN securities s USING (bond_id) WHERE r.due_date <= ?",
                       (today.isoformat(),))
        events += [(r.bond_id, r.issuer, r.isin, pd.Timestamp(r.due_date), float(r.principal_per_unit), "schedule")
                   for r in sch.itertuples()]
    steps = db_query("SELECT t.bond_id, t.trade_date, t.price, s.issuer, s.isin FROM transactions t JOIN securities s "
                     "USING (bond_id) WHERE t.transaction_type='Principal_Repayment' AND t.owns_face_adj=1 "
                     "AND t.trade_date <= ?", (today.isoformat(),))
    for r in steps.itertuples():
        d = pd.Timestamp(r.trade_date)
        if not any(e[0] == r.bond_id and abs((e[3] - d).days) <= MATCH_DAYS for e in events):
            events.append((r.bond_id, r.issuer, r.isin, d, float(r.price), "repayment"))
    if not events:
        return pd.DataFrame(columns=cols)
    bonds = sorted({e[0] for e in events})
    tx = db_query("SELECT bond_id, account, trade_date, transaction_type, units FROM transactions "
                  "WHERE bond_id IN (%s)" % ",".join("?" * len(bonds)), tuple(bonds))
    tx["trade_date"] = pd.to_datetime(tx["trade_date"])
    out = []
    for bid, issuer, isin, due, per_unit, basis in sorted(events, key=lambda e: (e[1], e[3])):
        t = tx[tx["bond_id"] == bid]
        # units held at the start of the due date (a sale on the day still had the bonds on record)
        held = t[t["transaction_type"].isin(["Buy", "Sell"]) & (t["trade_date"] < due)].groupby("account")["units"].sum()
        reps = t[t["transaction_type"] == "Principal_Repayment"]
        for acct, units in held.items():
            if units <= 1e-9:
                continue
            near = reps[(reps["account"] == acct) & ((reps["trade_date"] - due).abs() <= timedelta(days=MATCH_DAYS))]
            if near.empty:
                out.append({"bond_id": bid, "issuer": issuer, "isin": isin, "due_date": due.date(), "account": acct,
                            "units": float(units), "principal_per_unit": per_unit,
                            "amount": round(float(units) * per_unit, 2), "basis": basis})
    return pd.DataFrame(out, columns=cols)


def due_note(basis: str, due: date, maturity: date) -> str:
    """What a repayment recorded from Repayments due says it is (3.7.4): the instalment's own nature."""
    if due == maturity:
        return "Redeemed at maturity"
    if basis == "schedule":
        return "Scheduled instalment"
    return "Part repayment, as recorded for the bond's other holders"


def record_due(rows: pd.DataFrame) -> "tuple[bool, str]":
    """Record ``rows`` (from ``due_unrecorded``) as Principal_Repayment entries in ONE transaction, in
    date order, each through the face step-down claim and the chronology check — all or nothing."""
    if rows is None or rows.empty:
        return False, "nothing to record"
    rows = rows.sort_values(["due_date", "account"])
    try:
        with closing(_connect()) as conn, conn:
            c = conn.cursor()
            mats = dict(c.execute("SELECT bond_id, maturity_date FROM securities").fetchall())
            for _, r in rows.iterrows():
                tid, d = str(uuid.uuid4()), pd.Timestamp(r["due_date"]).date().isoformat()
                note = due_note(r.get("basis", "schedule"), pd.Timestamp(r["due_date"]).date(),
                                pd.to_datetime(mats.get(r["bond_id"])).date())
                c.execute("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, "
                          "units, price, amount, notes) VALUES (?,?,?,?,?,?,?,?,?)",
                          (tid, r["bond_id"], r["account"], d, "Principal_Repayment", 0.0,
                           float(r["principal_per_unit"]), float(r["amount"]), note))
                claim_face_adjustment(c, r["bond_id"], d, tid, float(r["principal_per_unit"]))
            for bid in rows["bond_id"].unique():
                problem = validate_ledger(bid, conn)       # the same rules every form's save keeps
                if problem:
                    raise sqlite3.IntegrityError(problem.replace("**", ""))
        n = len(rows)
        logger.info(f"Recorded {n} scheduled repayment(s)")
        return True, f"{n} repayment{'s' if n != 1 else ''} recorded"
    except sqlite3.Error as e:
        logger.error(f"Recording scheduled repayments failed: {e}")
        return False, str(e)


def terms_conflicts(bond_id: str, issue: "date | None", maturity: date, face: float) -> "list[str]":
    """What a change to a bond's issue date or maturity would contradict (3.8.0): a purchase or sale
    before the issue date, any entry after maturity, or a repayment schedule outside the new dates.
    Edit Security refuses the change while any remain."""
    out = []
    tx = db_query("SELECT account, trade_date, transaction_type FROM transactions WHERE bond_id=?", (bond_id,))
    if not tx.empty:
        tx["d"] = pd.to_datetime(tx["trade_date"]).dt.date
        if issue is not None:
            early = tx[tx["transaction_type"].isin(["Buy", "Sell"]) & (tx["d"] < issue)]
            if not early.empty:
                r = early.sort_values("d").iloc[0]
                out.append(f"{len(early)} purchase or sale entr{'ies' if len(early) != 1 else 'y'} fall before the "
                           f"issue date (the first: {r['account']}, {r['d']:%d %b %Y})")
        late = tx[tx["d"] > maturity]
        if not late.empty:
            r = late.sort_values("d").iloc[0]
            out.append(f"{len(late)} entr{'ies' if len(late) != 1 else 'y'} fall after the maturity date "
                       f"(the first: {r['account']}, {r['d']:%d %b %Y})")
    rows = schedules().get(bond_id, [])
    if rows:
        errors, _w = check(rows, face=face, issue=issue, maturity=maturity, today=date.min)
        out += [f"the repayment schedule: {e}" for e in errors if "more than the current face" not in e]
    return out
