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
from core.db import _connect, claim_repayment_step, db_query, validate_ledger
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


def set_coupon_day(bond_id: str, day: "int | None", conn=None) -> None:
    """Set (1-31) or clear (None: the maturity date's day) a bond's interest day; in the caller's transaction when
    ``conn`` is given."""
    if conn is None:
        with closing(_connect()) as c, c:
            return set_coupon_day(bond_id, day, c)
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
    """Face per bond at issue: today's face plus every step-down a recorded repayment has made, and every
    instalment no account held (``face_steps``, 3.9.0)."""
    r = db_query(
        "SELECT s.face_value + COALESCE((SELECT SUM(price) FROM transactions t WHERE t.bond_id=s.bond_id "
        "AND t.transaction_type='Principal_Repayment' AND t.owns_face_adj=1), 0) AS f "
        "FROM securities s WHERE s.bond_id=?", (bond_id,))
    f = float(r["f"].iloc[0]) if not r.empty and pd.notna(r["f"].iloc[0]) else 0.0
    return f + sum(a for _d, a in face_steps().get(bond_id, []))


# ── instalments no account held (3.9.0) ──────────────────────────────────────
# The face is the BOND's, stepped down by each recorded repayment. A scheduled instalment paid while no
# account here held the bond can never be recorded as a repayment (there is nobody to record it for), so
# before 3.9.0 the face stayed at its old figure: a bond bought after such an instalment carried twice its
# face, its coupons and principal projected on it, and a yield to cost of 70%. Such an instalment now
# steps the face down by itself (``face_steps``); if an account is later found to have held the bond that
# day (a purchase recorded back-dated), its repayment takes the step over (core.db.claim_repayment_step).

def _has_steps(conn=None) -> bool:
    q = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='face_steps'"
    if conn is not None:
        return conn.execute(q).fetchone() is not None
    with closing(_connect()) as c:
        return c.execute(q).fetchone() is not None


def face_steps() -> "dict[str, list[tuple[date, float]]]":
    """``{bond_id: [(date, ₹ per bond)]}``: the instalments applied to the face with no account holding."""
    if not _has_steps():
        return {}
    out: dict = {}
    for r in db_query("SELECT bond_id, due_date, per_unit FROM face_steps ORDER BY due_date").itertuples():
        out.setdefault(r.bond_id, []).append((pd.Timestamp(r.due_date).date(), float(r.per_unit)))
    return out


def bond_steps() -> "dict[str, list[tuple[date, float]]]":
    """``{bond_id: [(date, ₹ per bond)]}``: every instalment that has stepped a bond's face down (4.7.0), once
    each — recorded by whichever account owns the step, or applied while no account held the bond.

    The face of a bond is one figure for every account, so what it was on a past day depends on ALL of these,
    not on the repayments of the account being looked at: one that sold before the bond was repaid had its
    past interest worked out on the face left today.

    An instalment recorded a few days after its scheduled date (when the bank credited it) stopped earning on
    the scheduled date, so it counts from there; one paid early counts from the day it was paid."""
    out: dict = {}
    plans = schedules()
    for r in db_query("SELECT bond_id, trade_date, price FROM transactions WHERE "
                      "transaction_type='Principal_Repayment' AND owns_face_adj=1").itertuples():
        d = pd.Timestamp(r.trade_date).date()
        near = min((due for due, _a in plans.get(r.bond_id, []) if abs((due - d).days) <= MATCH_DAYS),
                   key=lambda due: abs((due - d).days), default=d)
        out.setdefault(r.bond_id, []).append((min(d, near), float(r.price)))
    for bid, steps in face_steps().items():
        out.setdefault(bid, []).extend(steps)
    return {bid: sorted(v) for bid, v in out.items()}


def registered_on(conn, bond_id: str) -> "date | None":
    """The day the security was added here, from the audit trail (None when it predates the trail)."""
    try:
        r = conn.execute("SELECT MIN(changed_at) FROM audit_log WHERE table_name='securities' AND action='INSERT' "
                         "AND row_id=?", (bond_id,)).fetchone()
    except sqlite3.Error:
        return None
    # the trail keeps UTC; the app's days are India's (4.7.0)
    return (pd.Timestamp(r[0]).tz_localize(None) + pd.Timedelta(minutes=330)).date() if r and r[0] else None


def unheld_instalments(conn, bond_id: "str | None" = None, upto: "date | None" = None,
                       after: "date | str | None" = "registered") -> "list[tuple[str, date, float]]":
    """Scheduled instalments dated on or before ``upto`` (today) that no account held the bond for, that no
    recorded repayment answers (within MATCH_DAYS) and that are not yet applied: ``[(bond_id, date, ₹)]``.

    ``after`` bounds them from below: "registered" (the default) keeps only those after the day the bond
    was added here — an instalment before that is already in the face its user typed (a bond added
    part-way through its life, before 3.9.0) — and none for a bond added before the audit trail; a date
    keeps those after it; None keeps all (Add Security, which asks for the face at issue)."""
    upto = upto or date.today()
    if not _has_steps(conn):
        return []
    q = "SELECT bond_id, due_date, principal_per_unit FROM redemption_schedule WHERE due_date <= ?"
    params: list = [upto.isoformat()]
    if bond_id:
        q += " AND bond_id=?"
        params.append(bond_id)
    try:
        rows = conn.execute(q + " ORDER BY bond_id, due_date", params).fetchall()
    except sqlite3.Error:
        return []
    done = {(b, d) for b, d in conn.execute("SELECT bond_id, due_date FROM face_steps").fetchall()}
    out, floor = [], {}
    for bid, d, per in rows:
        if (bid, d) in done:
            continue
        if after == "registered":
            if bid not in floor:
                floor[bid] = registered_on(conn, bid)
            if floor[bid] is None or pd.Timestamp(d).date() <= floor[bid]:
                continue
        elif after is not None and pd.Timestamp(d).date() <= after:
            continue
        due = pd.Timestamp(d).date()
        lo, hi = (due - timedelta(days=MATCH_DAYS)).isoformat(), (due + timedelta(days=MATCH_DAYS)).isoformat()
        if conn.execute("SELECT 1 FROM transactions WHERE bond_id=? AND transaction_type='Principal_Repayment' "
                        "AND owns_face_adj=1 AND trade_date BETWEEN ? AND ?", (bid, lo, hi)).fetchone():
            continue
        held = conn.execute("SELECT COALESCE(SUM(units), 0) FROM transactions WHERE bond_id=? AND "
                            "transaction_type IN ('Buy','Sell') AND trade_date < ?", (bid, d)).fetchone()[0]
        if held > 1e-9:
            continue
        out.append((bid, due, float(per)))
    return out


def pending_instalments(bond_id: str) -> "list[date]":
    """The bond's scheduled instalments now under Repayments due (due, held, nothing recorded): their face
    has not been stepped down. Taken before a change to the ledger, for ``restore_face_steps``."""
    due = due_unrecorded()
    if due.empty:
        return []
    due = due[(due["bond_id"] == bond_id) & (due["basis"] == "schedule")]
    return sorted({pd.Timestamp(d).date() for d in due["due_date"]})


def restore_face_steps(conn, bond_id: str, dates) -> float:
    """After an entry is deleted or changed (3.9.0): each instalment at ``dates`` that no account now held
    the bond for, and that no repayment answers, steps the face down by itself.

    ``dates`` are the instalments whose face had not been stepped down by them: the date of a repayment
    being deleted or moved away (its step went back), and the instalments that were due and unrecorded
    before the change (``pending_instalments``). Before this, deleting a repayment that had taken over an
    unheld instalment's step — or the purchase under a due instalment — left the face up for good. An
    instalment an account still held stays under Repayments due instead. Only these dates are looked at:
    an older instalment is already in the face the bond was entered with. Runs inside the caller's
    transaction; returns the ₹ per bond applied."""
    near = [pd.Timestamp(d).date() for d in dates if d is not None]
    if not near:
        return 0.0
    rows = [r for r in unheld_instalments(conn, bond_id, after=None)
            if any(abs((r[1] - d).days) <= MATCH_DAYS for d in near)]
    return apply_face_steps(conn.cursor(), rows)


def apply_face_steps(c, rows) -> float:
    """Step each bond's face down by its unheld instalments, inside the caller's transaction (cursor ``c``).
    Returns the total per bond applied."""
    total = 0.0
    for bid, due, per in rows:
        c.execute("INSERT INTO face_steps (bond_id, due_date, per_unit) VALUES (?,?,?)", (bid, due.isoformat(), per))
        c.execute("UPDATE securities SET face_value = MAX(face_value - ?, 0) WHERE bond_id=?", (per, bid))
        total += per
    return total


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


def replace_schedule(bond_id: str, rows, source: str = "entered", notes: "str | None" = None,
                     conn=None) -> None:
    """Replace a bond's whole schedule in one transaction (an empty ``rows`` clears it): the caller's when ``conn``
    is given."""
    if conn is None:
        with closing(_connect()) as c, c:
            return replace_schedule(bond_id, rows, source, notes, c)
    conn.execute("DELETE FROM redemption_schedule WHERE bond_id=?", (bond_id,))
    conn.executemany(
        "INSERT INTO redemption_schedule (bond_id, due_date, principal_per_unit, source, notes) VALUES (?,?,?,?,?)",
        [(bond_id, d.isoformat(), float(a), source, notes) for d, a in rows])
    logger.info(f"Redemption schedule set: {len(rows)} instalments")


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
    # a bond past its maturity with face still outstanding and no instalment near maturity: the final
    # redemption (a bullet bond's whole face) is due (3.9.0; before, a matured bullet bond never showed)
    mat = db_query("SELECT bond_id, issuer, isin, maturity_date, face_value FROM securities "
                   "WHERE maturity_date <= ? AND face_value > 0.005", (today.isoformat(),))
    for r in mat.itertuples():
        d = pd.Timestamp(r.maturity_date)
        if not any(e[0] == r.bond_id and abs((e[3] - d).days) <= MATCH_DAYS for e in events):
            events.append((r.bond_id, r.issuer, r.isin, d, float(r.face_value), "maturity"))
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


def units_on(bond_id: str, account: str, day: date, exclude: "str | None" = None) -> float:
    """The bonds ``account`` was repaid on at ``day`` (4.2.0): those held at the start of it, a sale on the day
    still counting, or failing that at its end. A repayment entered after a later sale was divided by the bonds
    left, so the face per bond fell by too much."""
    q = ("SELECT COALESCE(SUM(units), 0) AS u FROM transactions WHERE bond_id=? AND account=? AND "
         "transaction_type IN ('Buy','Sell') AND transaction_id IS NOT ? AND trade_date {} ?")
    for op in ("<", "<="):
        u = db_query(q.format(op), (bond_id, account, exclude, day.isoformat()))
        if not u.empty and float(u["u"].iloc[0]) > 1e-9:
            return float(u["u"].iloc[0])
    return 0.0


def expected_principal(bond_id: str, day: date, exclude: "str | None" = None) -> "tuple[float, str] | None":
    """What one bond pays back around ``day`` and how that is known (4.2.0): the schedule, what the other holders
    were recorded as repaid, or the whole face at maturity; None when nothing says."""
    plan = [(abs((d - day).days), a, d) for d, a in schedules().get(bond_id, []) if abs((d - day).days) <= MATCH_DAYS]
    if plan:
        _n, a, d = min(plan)
        return a, f"scheduled for {d:%d %b %Y}"
    r = db_query("SELECT price, trade_date, account FROM transactions WHERE bond_id=? AND "
                 "transaction_type='Principal_Repayment' AND transaction_id IS NOT ? AND "
                 "ABS(julianday(trade_date) - julianday(?)) <= ? ORDER BY ABS(julianday(trade_date) - julianday(?)) LIMIT 1",
                 (bond_id, exclude, day.isoformat(), MATCH_DAYS, day.isoformat()))
    if not r.empty:
        return float(r["price"].iloc[0]), f"recorded for {r['account'].iloc[0]} on {pd.to_datetime(r['trade_date'].iloc[0]):%d %b %Y}"
    m = db_query("SELECT maturity_date, face_value FROM securities WHERE bond_id=?", (bond_id,))
    if not m.empty and float(m["face_value"].iloc[0]) > 0.005 and \
            abs((pd.to_datetime(m["maturity_date"].iloc[0]).date() - day).days) <= MATCH_DAYS:
        return float(m["face_value"].iloc[0]), "the whole face, at maturity"
    return None


def same_account_repayments(bond_id: str, account: str, day: date, exclude: "str | None" = None) -> pd.DataFrame:
    """The account's own repayments recorded within MATCH_DAYS of ``day``: the same credit entered again, unless
    the user says otherwise (4.2.0)."""
    return db_query("SELECT trade_date, amount FROM transactions WHERE bond_id=? AND account=? AND "
                    "transaction_type='Principal_Repayment' AND transaction_id IS NOT ? AND "
                    "ABS(julianday(trade_date) - julianday(?)) <= ? ORDER BY trade_date", (bond_id, account, exclude, day.isoformat(), MATCH_DAYS))


def due_note(basis: str, due: date, maturity: date) -> str:
    """What a repayment recorded from Repayments due says it is (3.7.4): the instalment's own nature."""
    if due == maturity:
        return "Redeemed at maturity"
    if basis in ("schedule", "maturity"):
        return "Scheduled instalment"
    return "Part repayment, as recorded for the bond's other holders"


class _Refused(sqlite3.IntegrityError):
    """A rule of the ledger said no: its words are for the reader."""


def record_due(rows: pd.DataFrame) -> "tuple[bool, str]":
    """Record ``rows`` (from ``due_unrecorded``) as Principal_Repayment entries in ONE transaction, in
    date order, each through the face step-down claim and the chronology check — all or nothing."""
    if rows is None or rows.empty:
        return False, "Nothing to record."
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
                claim_repayment_step(c, r["bond_id"], d, tid, float(r["principal_per_unit"]))
            for bid in rows["bond_id"].unique():
                problem = validate_ledger(bid, conn)       # the same rules every form's save keeps
                if problem:
                    raise _Refused(problem)
        n = len(rows)
        logger.info(f"Recorded {n} scheduled repayment(s)")
        return True, f"{n} repayment{'s' if n != 1 else ''} recorded"
    except _Refused as e:
        logger.error(f"Recording scheduled repayments refused: {e}")
        return False, str(e)
    except sqlite3.Error as e:
        logger.error(f"Recording scheduled repayments failed: {e}")
        return False, f"The database did not take it, so nothing was changed ({e}). Try again in a moment."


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
