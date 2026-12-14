"""
Nivesa — Operations · Add Security: register a bond in the securities master.

The 2.8.0 form, restyled: a panel form, Tattva input wells, the one primary action. Validation errors land
in the notice rail (``form_error``) instead of an ``st.error`` box. Since 3.4.0 the form also takes the
bond's repayment schedule (optional — empty for a bond that repays at maturity), checked BEFORE the
security is created, so a bond and its schedule are saved together or not at all; the 2.8.0 validations
and INSERTs are otherwise unchanged.
"""

from __future__ import annotations

import uuid
from datetime import date

import streamlit as st

from core.config import BOND_TYPES, CREDIT_RATINGS, DAY_COUNT_CONVENTIONS, FREQUENCIES, logger
from ui.pages._forms import rating_status_field
from core import schedule as sch
from core.db import db_execute, db_query
from core.formatting import fmt_inr
from core.validate import isin_problem, normalise_isin
from ui.components import render_section_header, render_sub_header
from ui.notices import form_error, set_notification
from ui.pages._schedule import interest_day_field, schedule_fields, schedule_rows


def render_add_security_page():
    """Operations · Add Security — register a bond in the master before it can be transacted."""
    render_section_header("Add Security", "Register a bond in the securities master before recording a transaction against it. Coupon is entered in percent; face value is per bond, as issued.", icon="cube", accent="cyan")

    dflt = _book_defaults()
    with st.form("add_sec"):
        c1, c2 = st.columns(2, gap="small")
        with c1:
            issuer = st.text_input("Issuer Name")
            isin = st.text_input("ISIN")
            mat = st.date_input("Maturity Date")
            freq = st.selectbox("Coupon Frequency", FREQUENCIES, index=_at(FREQUENCIES, dflt.get("frequency")))
        with c2:
            cpn = st.number_input("Coupon Rate (%)", 0.0, 100.0, step=0.01, format="%.2f")
            fv = st.number_input("Face Value at Issue (per bond)", min_value=0.0, step=100.0,
                                 value=float(dflt.get("face_value") or 1000.0),
                                 help="The face of one bond when it was issued, before any instalment was "
                                      "repaid. Instalments in the schedule below that have already fallen due "
                                      "are taken off it when the bond is added.")
            btype = st.selectbox("Bond Type", BOND_TYPES, index=_at(BOND_TYPES, dflt.get("bond_type")))
            cr = st.selectbox("Credit Rating", CREDIT_RATINGS)

        c3, c4 = st.columns(2, gap="small")
        with c3:
            status = rating_status_field(None)
            sector = st.text_input("Sector", value=dflt.get("sector") or "Financials")
            listing = st.selectbox("Listing", LISTINGS, index=_at(LISTINGS, dflt.get("listing")))
        with c4:
            idate = st.date_input("Issue Date", value=None)
            dc = st.selectbox("Day Count", DAY_COUNT_CONVENTIONS,
                              index=_at(DAY_COUNT_CONVENTIONS, dflt.get("day_count") or "Actual/Actual"))

        notes = st.text_area("Notes")

        render_sub_header("Payment terms")
        cday = interest_day_field("add_sched")
        sched = schedule_fields("add_sched")
        submitted = st.form_submit_button("Add security", type="primary")

        if submitted:
            isin = normalise_isin(isin)
            if not issuer or not isin:
                form_error("Issuer and ISIN are required.")
            elif not db_query("SELECT 1 FROM securities WHERE isin=?", (isin,)).empty:
                form_error(f"ISIN **{isin}** already exists in the securities master.")
            elif (bad_isin := isin_problem(isin)) is not None:
                form_error(f"ISIN **{isin}** is not valid: {bad_isin}.")
            elif idate is not None and mat <= idate:
                form_error("Maturity date must be after the issue date.")
            elif (bad := _schedule_problem(sched, fv, idate, mat)) is not None:
                form_error(f"Security not added — repayment schedule: {bad}.")
            else:
                rows = schedule_rows(sched, fv)
                bid = str(uuid.uuid4())
                ok = db_execute(
                    "INSERT INTO securities VALUES (?,?,?,?,?,?,?)",
                    (bid, issuer, isin, mat.isoformat(), freq, cpn / 100, fv),
                )
                if ok:
                    db_execute(
                        "INSERT INTO security_metadata "
                        "(bond_id, bond_type, credit_rating, day_count, issue_date, listing, sector, notes) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        (bid, btype, cr, dc, idate.isoformat() if idate else None, listing, sector, notes),
                    )
                    sch.set_coupon_day(bid, cday)
                    if status:
                        from contextlib import closing
                        from core.db import _connect
                        from core.extras import set_rating_status
                        with closing(_connect()) as conn, conn:
                            set_rating_status(conn.cursor(), bid, status)
                    paid = 0.0
                    if rows:
                        sch.replace_schedule(bid, rows, source=sched["source"] or "entered")
                        for w in sch.check(rows, face=_face_today(rows, fv), issue=idate, maturity=mat)[1]:
                            set_notification(w[0].upper() + w[1:] + ".", "warning")
                        # The instalments already repaid come off the face now (3.9.0): the face is the
                        # bond's outstanding face per bond, and a bond bought after one is worth less.
                        from contextlib import closing
                        from core.db import _connect
                        with closing(_connect()) as conn, conn:
                            paid = sch.apply_face_steps(conn.cursor(), sch.unheld_instalments(conn, bid, after=None))
                    set_notification(f"Security **{issuer}** ({isin}) added!"
                                     + (f" Repayment schedule: {len(rows)} instalments." if rows else "")
                                     + (f" {fmt_inr(paid)} per bond was repaid before today, so the face per bond "
                                        f"is now {fmt_inr(fv - paid)}." if paid else ""), "success")
                    logger.info(f"Added security: {isin}")
                    st.rerun()


LISTINGS = ["Unlisted", "NSE", "BSE", "Both"]


def _at(options, value) -> int:
    return options.index(value) if value in options else 0


def _book_defaults() -> dict:
    """The most common value of each field across the bonds already in the book (3.9.0: the form offered
    30/360, Unlisted and ₹1,000 against a book of Actual/Actual, listed, ₹1 lakh bonds)."""
    out = {}
    for col, sql in (("frequency", "SELECT frequency FROM securities"),
                     ("face_value", "SELECT face_value FROM securities WHERE face_value > 0"),
                     ("bond_type", "SELECT bond_type FROM security_metadata"),
                     ("day_count", "SELECT day_count FROM security_metadata"),
                     ("listing", "SELECT listing FROM security_metadata"),
                     ("sector", "SELECT sector FROM security_metadata")):
        df = db_query(sql)
        if not df.empty:
            vals = df.iloc[:, 0].dropna()
            vals = vals[vals.astype(str).str.strip() != ""]
            if not vals.empty:
                out[col] = vals.value_counts().index[0]
    return out


def _face_today(rows, face_at_issue: float) -> float:
    """The face per bond today: the face at issue less the instalments already due (3.9.0)."""
    return face_at_issue - sum(a for d, a in rows if d <= date.today())


def _schedule_problem(fields: dict, face: float, issue, maturity) -> "str | None":
    """Why the schedule in the form cannot be saved with this bond, or None (an empty schedule is fine)."""
    try:
        rows = schedule_rows(fields, face)
    except ValueError as e:
        return str(e)
    errors, _warnings = sch.check(rows, face=_face_today(rows, face), issue=issue, maturity=maturity)
    return "; ".join(errors) if errors else None
