"""
Nivesa — Operations · Add Security: register a bond in the securities master.

The 2.8.0 form, restyled: a panel form, Tattva input wells, the one primary action. Validation errors land
in the notice rail (``form_error``) instead of an ``st.error`` box. Since 3.4.0 the form also takes the
bond's repayment schedule (optional — empty for a bond that repays at maturity), checked BEFORE the
security is created, so a bond and its schedule are saved together or not at all; the 2.8.0 validations
and INSERTs are otherwise unchanged.
"""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import closing
from datetime import date

import streamlit as st

from core.config import BOND_TYPES, CREDIT_RATINGS, DAY_COUNT_CONVENTIONS, FREQUENCIES, logger
from ui.pages._forms import done_strip, form_foot, form_panel, rating_status_field
from core import schedule as sch
from core.db import _connect, db_query
from core.extras import set_rating_status
from core.formatting import fmt_inr
from core.validate import isin_problem, normalise_isin
from ui.components import plural, render_section_header, render_sub_header
from ui.notices import database_said, form_error, set_notification
from ui.pages._schedule import interest_day_field, schedule_fields, schedule_rows


def render_add_security_page():
    """Operations · Add Security — register a bond in the master before it can be transacted."""
    render_section_header("Add Security", "Register a bond in the securities master before recording a transaction against it. Start from its ISIN: the terms SMEST publishes fill the form, and you check them against the term sheet; anything a source does not give is entered by hand.", icon="cube", accent="cyan")

    dflt = _book_defaults()
    if (just := st.session_state.pop("add_just", None)):
        done_strip(f"{just[0]} ({just[1]}) is in the securities master. The form is clear for the next bond.",
                   ("record-transaction", f"Record the purchase of {just[0]}"))
    _fill_from_isin()
    with form_panel("add-sec", "New security · check each term against the term sheet"), st.form("add_sec"):
        c1, c2 = st.columns(2, gap="small")
        with c1:
            issuer = st.text_input("Issuer Name", help="Spelled as on the issuer's other bonds: two spellings count as two issuers in every limit.",
                                   **_kw("add_issuer"))
            isin = st.text_input("ISIN", **_kw("add_isin"))
            mat = st.date_input("Maturity Date", format="DD/MM/YYYY", **_kw("add_mat", value=None))
            freq = st.selectbox("Coupon Frequency", FREQUENCIES,
                                **_kw("add_freq", index=_at(FREQUENCIES, dflt.get("frequency"))))
        with c2:
            cpn = st.number_input("Coupon Rate (%)", 0.0, 100.0, step=0.01, format="%.2f", **_kw("add_cpn", value=None),
                                  placeholder="0 if none")
            fv = st.number_input("Face Value at Issue (per bond)", min_value=0.0, step=100.0,
                                 **_kw("add_fv", value=float(dflt.get("face_value") or 1000.0)),
                                 help="The face of one bond when it was issued. Instalments in the schedule below that are already past are taken off "
                                      "when the bond is added.")
            btype = st.selectbox("Bond Type", BOND_TYPES, index=_at(BOND_TYPES, dflt.get("bond_type")))
            cr = st.selectbox("Credit Rating", CREDIT_RATINGS,
                              **_kw("add_cr", index=_at(CREDIT_RATINGS, "Unrated")),
                              help="Used until the agencies' own rating of the bond is read; see Watch · Ratings.")

        c3, c4 = st.columns(2, gap="small")
        with c3:
            status = rating_status_field(None, key="add_status")
            sector = st.text_input("Sector", **_kw("add_sector", value=dflt.get("sector") or "Financials"))
            listing = st.selectbox("Listing", LISTINGS, **_kw("add_listing", index=_at(LISTINGS, dflt.get("listing"))),
                                   help="Where the bond is listed. The Tax Report uses it: a listed bond is long-term after 12 months, and a gain on an unlisted one is taxed as income.")
        with c4:
            idate = st.date_input("Issue Date", format="DD/MM/YYYY", **_kw("add_idate", value=None),
                                  help="The day the bond was issued: interest starts then, and no purchase can be dated before it.")
            dc = st.selectbox("Day Count", DAY_COUNT_CONVENTIONS,
                              **_kw("add_dc", index=_at(DAY_COUNT_CONVENTIONS, dflt.get("day_count") or "Actual/Actual")),
                              help="How the days between two coupons are counted. The term sheet names it; listed NCDs in India use Actual/Actual.")

        notes = st.text_area("Notes", **_kw("add_notes"))

        render_sub_header("Payment terms")
        cday = interest_day_field("add_sched")
        sched = schedule_fields("add_sched")
        with form_foot("add-sec"):
            submitted = st.form_submit_button("Add security", type="primary")

        if submitted:
            isin = normalise_isin(isin)
            issuer = _known_issuer(issuer)
            if not issuer or not isin:
                form_error("Enter the issuer and the ISIN.")
            elif not db_query("SELECT 1 FROM securities WHERE isin=?", (isin,)).empty:
                form_error(f"ISIN **{isin}** is in the securities master already. Correct it under Records · Edit Security.")
            elif (bad_isin := isin_problem(isin)) is not None:
                form_error(f"ISIN **{isin}** is not valid: {bad_isin}.")
            elif mat is None:                     # 4.2.0: left alone, it had been saved as today
                form_error("Enter the maturity date.")
            elif cpn is None:
                form_error("Enter the coupon rate, or 0 for a zero-coupon bond.")
            elif fv <= 0:
                form_error("Enter the face value of one bond at issue.")
            elif idate is not None and mat <= idate:
                form_error("The maturity date must be after the issue date.")
            elif (bad := _schedule_problem(sched, fv, idate, mat)) is not None:
                form_error(f"The repayment schedule: {bad}.")
            else:
                rows = schedule_rows(sched, fv)
                bid = str(uuid.uuid4())
                paid = 0.0
                # 4.7.2: the bond, its terms and its schedule in ONE transaction. They were saved one after another, so
                # a failure part-way left a bond in the master repaying everything at maturity.
                try:
                    with closing(_connect()) as conn, conn:
                        c = conn.cursor()
                        c.execute("INSERT INTO securities VALUES (?,?,?,?,?,?,?)",
                                  (bid, issuer, isin, mat.isoformat(), freq, cpn / 100, fv))
                        c.execute("INSERT INTO security_metadata "
                                  "(bond_id, bond_type, credit_rating, day_count, issue_date, listing, sector, notes) "
                                  "VALUES (?,?,?,?,?,?,?,?)",
                                  (bid, btype, cr, dc, idate.isoformat() if idate else None, listing, sector, notes))
                        sch.set_coupon_day(bid, cday, conn)
                        if status:
                            set_rating_status(c, bid, status)
                        if rows:
                            sch.replace_schedule(bid, rows, source=sched["source"] or "entered", conn=conn)
                            # The instalments already repaid come off the face now (3.9.0): the face is the
                            # bond's outstanding face per bond, and a bond bought after one is worth less.
                            paid = sch.apply_face_steps(c, sch.unheld_instalments(conn, bid, after=None))
                    ok = True
                except sqlite3.Error as e:
                    ok = False
                    form_error(database_said(e))
                    logger.error(f"Security add failed: {e}")
                if ok:
                    if rows:
                        for w in sch.check(rows, face=_face_today(rows, fv), issue=idate, maturity=mat)[1]:
                            set_notification(w[0].upper() + w[1:] + ".", "warning")
                    set_notification(f"Security **{issuer}** ({isin}) added."
                                     + (f" Repayment schedule: {plural(len(rows), 'instalment')}." if rows else "")
                                     + (f" {fmt_inr(paid)} per bond was repaid before today, so the face per bond "
                                        f"is now {fmt_inr(fv - paid)}." if paid else ""), "success", "security added")
                    # 3.14.0: a clean form for the next bond, and the next step for this one.
                    for k in (*_FILLED, "add_filled", "add_lookup"):
                        st.session_state.pop(k, None)
                    st.session_state["add_just"] = (issuer, isin)
                    st.session_state["rec_pick"] = isin
                    st.rerun()


LISTINGS = ["Unlisted", "NSE", "BSE", "Both"]

#: The form's fields a lookup fills (3.12.0).
_FILLED = ("add_issuer", "add_isin", "add_mat", "add_freq", "add_cpn", "add_fv", "add_cr", "add_idate", "add_sector",
           "add_sched_lines", "add_sched_source", "add_status", "add_listing", "add_dc", "add_notes", "add_sched_day")


def _kw(key: str, **default) -> dict:
    """A widget's key, with its default only while the lookup has not set it (Streamlit refuses both)."""
    return {"key": key} if key in st.session_state else {"key": key, **default}


def _fill_from_isin() -> None:
    """3.12.0: the bond's terms from its ISIN — the collector's copy of SMEST's page, or SMEST read now — put
    into the form below for checking. Nothing is saved until Add security."""
    from core import intel
    from core.validate import isin_problem, normalise_isin
    strip = st.container(key="filterbar")
    with strip:
        a, b = st.columns([3, 1], gap="small", vertical_alignment="bottom")
        with a:
            look = st.text_input("Fill from ISIN", key="add_lookup", placeholder="INE…",
                                 help="Fills the form from the bond's page on SMEST: terms, repayment schedule and rating. Only the ISIN is sent, and nothing "
                                           "is saved until you press Add security.")
        with b:
            go = st.button("Fill", key="add_lookup_go")
    filled = st.session_state.get("add_filled")
    if filled and not go:
        from ui.components import render_note
        with strip:
            render_note(f"Filled from {filled[0]} for {filled[1]}: {', '.join(filled[2])}. Check each against the term "
                        "sheet before adding; a field not listed is yours to enter.")
        if len(filled) > 3 and filled[3]:
            from ui.notices import form_warning
            with strip:
                form_warning("Sources disagree — " + "; ".join(filled[3]) + ". Use the term sheet's date.")
    if not go:
        return
    isin = normalise_isin(look or "")
    if (bad := isin_problem(isin)) is not None:
        with strip:
            form_error(f"ISIN **{isin}** is not valid: {bad}.", "Not filled")
        return
    got = intel.lookup_isin(isin)
    if not got:
        st.session_state.pop("add_filled", None)
        with strip:
            form_error(f"SMEST has no page for **{isin}** or could not be reached. Enter its terms by hand.", "Not filled")
        return
    for k in _FILLED:
        st.session_state.pop(k, None)
    ss = st.session_state
    ss["add_isin"] = isin
    ss["add_issuer"] = got["issuer"]
    if got.get("maturity"):
        ss["add_mat"] = date.fromisoformat(got["maturity"])
    if got.get("frequency") in FREQUENCIES:
        ss["add_freq"] = got["frequency"]
    if got.get("coupon") is not None:
        ss["add_cpn"] = float(got["coupon"])
    if got.get("face"):
        ss["add_fv"] = float(got["face"])
    if got.get("rating") in CREDIT_RATINGS:
        ss["add_cr"] = got["rating"]
    if got.get("issue_date"):
        try:
            ss["add_idate"] = date.fromisoformat(str(got["issue_date"])[:10])
        except ValueError:
            pass
    if got.get("sector"):
        ss["add_sector"] = got["sector"]
    from core.config import RATING_STATUSES
    if got.get("rating_status") in RATING_STATUSES:
        ss["add_status"] = got["rating_status"]
    if got.get("listing") in LISTINGS:
        ss["add_listing"] = got["listing"]
    if got.get("day_count") in DAY_COUNT_CONVENTIONS:
        ss["add_dc"] = got["day_count"]
    if got.get("notes"):
        ss["add_notes"] = got["notes"]
    from ui.pages._schedule import INTEREST_DAYS
    ss["add_sched_day"] = INTEREST_DAYS[got["interest_day"] or 0]
    if got.get("schedule"):
        ss["add_sched_lines"] = "\n".join(f"{d}, {a:g}" for d, a in got["schedule"])
        ss["add_sched_source"] = "SMEST repayment schedule"
    names = {"add_issuer": "issuer", "add_mat": "maturity", "add_freq": "frequency", "add_cpn": "coupon",
             "add_fv": "face", "add_cr": "rating", "add_idate": "issue date", "add_sector": "sector",
             "add_sched_lines": "repayment schedule", "add_status": "rating status", "add_listing": "listing",
             "add_dc": "day count", "add_notes": "notes", "add_sched_day": "interest day"}
    ss["add_filled"] = (got["source"], isin, [n for k, n in names.items() if k in ss], got.get("conflicts") or [])
    opts = [f"call {d}" for d in got.get("calls") or []] + [f"put {d}" for d in got.get("puts") or []]
    if opts:
        set_notification(f"**{got['issuer']}** ({isin}) has options filed: {', '.join(opts)}. The ledger counts it "
                         "to maturity; the dates are listed on Maturity under Options Ahead once it is held.", "info")
    st.rerun()


def _known_issuer(name: str) -> str:
    """The issuer's name as the book already spells it (4.2.0): "ABC  Finance" beside "ABC FINANCE" would be counted
    as two issuers against every limit."""
    name = " ".join((name or "").split())
    for known in db_query("SELECT DISTINCT issuer FROM securities")["issuer"]:
        if " ".join(str(known).split()).casefold() == name.casefold():
            return known
    return name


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
