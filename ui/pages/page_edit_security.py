"""
Nivesa — Records · Edit Security: correct a bond's terms and metadata.

The 2.8.0 form, restyled. The submit handler (validation, both UPDATEs, the notification) is the 2.8.0
handler verbatim; its messages and the retroactive-change caution land in the notice rail.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing

import pandas as pd
import streamlit as st

from core.bonds import calc_days_to_maturity
from core.config import BOND_TYPES, CREDIT_RATINGS, DAY_COUNT_CONVENTIONS, FREQUENCIES, logger
from core.db import _connect, db_query, ensure_metadata
from core.formatting import fmt_inr, fmt_pct
from ui.components import plural, render_section_header
from ui.notices import database_said, form_error, set_notification
from ui.pages._forms import _safe_index, form_foot, form_panel, rating_status_field, render_no_securities, render_terms
from ui.pages._schedule import render_schedule_editor
from core.schedule import face_steps, terms_conflicts
from core.extras import carry_issuer_group, issuer_groups, rating_statuses, set_issuer_group, set_rating_status


def render_edit_security_page():
    """Records · Edit Security — correct a bond's terms and metadata."""
    render_section_header("Edit Security", "Correct a bond's terms or details. The ISIN is fixed; a change to face value or coupon changes every figure worked out from it.", icon="scale", accent="violet")

    secs = db_query("SELECT * FROM securities")
    if secs.empty:
        render_no_securities("Edit Security")
        return

    opts = {f"{r['issuer']} — {r['isin']}": r['bond_id'] for _, r in secs.iterrows()}
    with st.container(key="filterbar"):
        sel = st.selectbox("Select Security", opts.keys(), index=None, placeholder="Choose…")
    if not sel:
        return

    bid = opts[sel]
    sec = secs[secs['bond_id'] == bid].iloc[0]
    ensure_metadata(bid)

    meta_df = db_query("SELECT * FROM security_metadata WHERE bond_id=?", (bid,))
    meta = meta_df.iloc[0] if not meta_df.empty else None

    txn_count = db_query("SELECT COUNT(*) as c FROM transactions WHERE bond_id=?", (bid,))['c'].iloc[0]

    # Reactive holdings context panel
    holdings = db_query(
        "SELECT account, SUM(units) as units, SUM(amount) as cost "
        "FROM transactions WHERE bond_id=? AND transaction_type IN ('Buy', 'Sell') GROUP BY account HAVING SUM(units) > 0",
        (bid,),
    )
    dtm = calc_days_to_maturity(sec['maturity_date'])
    mat_str = pd.to_datetime(sec['maturity_date']).strftime('%d %b %Y')
    holders = " · ".join(
        f"{r['account']}: {int(r['units'])} units ({fmt_inr(r['cost'])})".replace(" ", "\u00a0")
        for _, r in holdings.iterrows()
    ) if not holdings.empty else "No holdings"
    render_terms([
        ("Coupon", fmt_pct(sec['coupon_rate'])), ("Face / unit", fmt_inr(sec['face_value'])),
        ("Maturity", f"{mat_str} · {dtm}d"), ("Transactions", str(int(txn_count))), ("Holdings", holders),
    ])

    # 4.0.3: what the sources say, then the bond's terms, then what depends on them (instalments, issuer group)
    _render_sources(sec, meta)

    listing_opts = ["Unlisted", "NSE", "BSE", "Both"]

    render_section_header("Correct This Bond", f"{sec['issuer']} · {sec['isin']}. Each part is saved by its own button.",
                          icon="scale", accent="violet")
    with form_panel("terms", f"Terms · ISIN {sec['isin']}, fixed"), st.form(f"edit_sec-{bid}"):   # each bond its own fields (3.15.7)
        n1, n2 = st.columns(2, gap="small")
        with n1:
            others = int((secs[secs['bond_id'] != bid]['issuer'] == sec['issuer']).sum())
            issuer = st.text_input("Issuer", value=sec['issuer'],
                                   help="Spelled as on the issuer's other bonds: two spellings count as two issuers in every limit.")
        with n2:
            cpn = st.number_input("Coupon (%)", 0.0, 100.0, step=0.01, format="%.2f", value=sec['coupon_rate'] * 100)
        # 4.3.0: on a line of its own; inside the first column it had pushed every field beside it out of line
        every = others > 0 and st.checkbox(
            f"If renamed, rename its {others} other bond{'s' if others != 1 else ''} too", key=f"rename_all-{bid}",
            help="Leave it empty if only this bond has the wrong issuer. Two spellings count as two issuers in every limit.")

        c1, c2 = st.columns(2, gap="small")
        with c1:
            mat = st.date_input("Maturity", format="DD/MM/YYYY", value=pd.to_datetime(sec['maturity_date']).date())
            freq = st.selectbox("Frequency", FREQUENCIES, index=FREQUENCIES.index(sec['frequency']))
        with c2:
            # Once a recorded repayment has stepped the face down, the face follows the ledger: typing a new
            # one would leave the repayments and the face disagreeing (3.6.0). Correct the repayments instead.
            # 3.9.0: so has an instalment applied while no account held the bond (core.schedule face_steps).
            stepped = not db_query("SELECT 1 FROM transactions WHERE bond_id=? AND transaction_type='Principal_Repayment' "
                                   "LIMIT 1", (bid,)).empty or bool(face_steps().get(bid))
            fv = st.number_input("Face Value", min_value=0.0, step=100.0, value=sec['face_value'], disabled=stepped,
                                 help=("It follows the principal repaid on this bond. To change it, correct the repayments under Records · Edit "
                                       "Transaction, or the repayment schedule below.") if stepped
                                 else ("Face value per bond today." + (
                                     f" {plural(txn_count, 'transaction')} use{'s' if txn_count == 1 else ''} it: a change applies to every figure "
                                     "worked out from the ledger, past ones included." if txn_count > 0 else "")))
            btype = st.selectbox(
                "Bond Type", BOND_TYPES,
                index=_safe_index(BOND_TYPES, meta['bond_type'] if meta is not None else None),
            )

        c3, c4 = st.columns(2, gap="small")
        with c3:
            cr = st.selectbox(
                "Credit Rating", CREDIT_RATINGS,
                index=_safe_index(CREDIT_RATINGS, meta['credit_rating'] if meta is not None else None, len(CREDIT_RATINGS) - 1),
                help=_rating_help(bid, sec['isin']),
            )
            status = rating_status_field(rating_statuses().get(bid))
            sector = st.text_input("Sector", value=meta['sector'] if meta is not None else 'Financials')
        with c4:
            listing = st.selectbox(
                "Listing", listing_opts,
                index=_safe_index(listing_opts, meta['listing'] if meta is not None else None),
                help="Where the bond is listed. The Tax Report uses it: a listed bond is long-term after 12 months, and a gain on an unlisted one is taxed as income.",
            )
            meta_idate = pd.to_datetime(meta['issue_date']).date() if meta is not None and pd.notna(meta['issue_date']) else None
            idate = st.date_input("Issue Date", format="DD/MM/YYYY", value=meta_idate,
                                  help="The day the bond was issued: interest starts then, and no purchase can be dated before it.")
            dc = st.selectbox(
                "Day Count", DAY_COUNT_CONVENTIONS,
                index=_safe_index(DAY_COUNT_CONVENTIONS, meta['day_count'] if meta is not None else None),
                help="How the days between two coupons are counted. The term sheet names it; listed NCDs in India use Actual/Actual.",
            )

        notes = st.text_area("Notes", value=meta['notes'] if meta is not None else '')

        # 3.9.0: the "N transactions exist" banner showed on every edit of every held bond, whatever was
        # changed; what it said is now the face field's help, where it applies.

        with form_foot("terms"):
            go = st.form_submit_button("Update security", type="primary")
        if go:
            issuer = " ".join(issuer.split())
            if not issuer:
                form_error("Enter the issuer's name.")
            elif fv <= 0 and not stepped:
                form_error("Enter the face value of one bond.")
            elif idate is not None and mat <= idate:
                form_error("The maturity date must be after the issue date.")
            elif conflicts := terms_conflicts(bid, idate, mat, float(fv)):
                form_error("The new dates contradict the ledger: " + "; ".join(conflicts) +
                           ". Correct those entries (or the payment terms) first.")
            else:
                # Both tables in ONE transaction (3.6.0): the two separate writes could leave the terms
                # changed and the metadata not, if the second failed.
                try:
                    with closing(_connect()) as conn, conn:
                        conn.execute(
                            "UPDATE securities SET issuer=?, maturity_date=?, frequency=?, coupon_rate=?, face_value=? WHERE bond_id=?",
                            (issuer, mat.isoformat(), freq, cpn / 100, fv, bid),
                        )
                        conn.execute(
                            "UPDATE security_metadata SET bond_type=?, credit_rating=?, day_count=?, issue_date=?, listing=?, sector=?, notes=? WHERE bond_id=?",
                            (btype, cr, dc, idate.isoformat() if idate else None, listing, sector, notes, bid),
                        )
                        set_rating_status(conn.cursor(), bid, status)
                        if issuer != sec['issuer']:
                            if every:
                                conn.execute("UPDATE securities SET issuer=? WHERE issuer=?", (issuer, sec['issuer']))
                            carry_issuer_group(conn, sec['issuer'], issuer)
                except sqlite3.Error as e:
                    form_error(database_said(e))
                    logger.error(f"Security update failed: {e}")
                    st.stop()
                left = others if issuer != sec['issuer'] and not every else 0
                set_notification(f"The terms of **{issuer}** ({sec['isin']}) are saved." + (
                    f" {left} other bond{'s are' if left != 1 else ' is'} still under {sec['issuer']}, counted as a separate "
                    "issuer." if left else ""), "success", "security updated")
                st.rerun()

    render_schedule_editor(bid, sec, meta)
    _render_risk_tags(bid, sec)

    # A security with no transactions — registered by mistake, or a bond never bought — can be removed
    # (3.8.0). One with entries cannot: its history is the ledger's, and the entries go first.
    if int(txn_count) == 0:
        _render_remove_security(bid, sec)


def _rating_help(bid: str, isin: str) -> str:
    """The rating typed here is the fallback; say so, and what is in use instead (4.2.0)."""
    from core.extras import rating_overrides
    from core.intel import live_ratings
    ov, live = rating_overrides().get(bid), live_ratings().get(isin)
    if ov:
        return f"Not in use now: Watch · Ratings holds an override, {ov['grade']}. Change or clear it there."
    if live:
        return (f"Not in use now: the live rating is {live['grade']} ({live['agency']}). This one is kept as the fallback. "
                "To fix a rating by hand, use Override under Watch · Ratings.")
    return "In use until a source rates the bond."


def _render_remove_security(bid: str, sec) -> None:
    with form_panel("remove", "Remove · no transaction was ever recorded against this bond"), st.form(f"remove_sec-{bid}"):
        sure = st.checkbox("Remove this security and its payment terms from the master")
        with form_foot("remove"):
            go = st.form_submit_button("Remove security")
        if go:
            if not sure:
                form_error("Tick the box above the button first, then press Remove security.", "Not removed")
                st.stop()
            try:
                with closing(_connect()) as conn, conn:
                    if conn.execute("SELECT 1 FROM transactions WHERE bond_id=? LIMIT 1", (bid,)).fetchone():
                        form_error("A transaction was recorded against it meanwhile.", "Not removed")
                        st.stop()
                    have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    for table in ("redemption_schedule", "bond_terms", "market_prices", "coupon_receipts", "coupon_misses", "rating_status",
                                  "rating_override", "face_steps",
                                  "security_metadata", "securities"):
                        if table in have:
                            conn.execute(f"DELETE FROM {table} WHERE bond_id=?", (bid,))
            except sqlite3.Error as e:
                form_error(database_said(e), "Not removed")
                logger.error(f"Security removal failed: {e}")
                st.stop()
            set_notification(f"**{sec['issuer']}** ({sec['isin']}) is out of the securities master.", "success", "security removed", "Removed")
            st.rerun()


def _render_risk_tags(bid: str, sec) -> None:
    """The issuer's group (3.8.0): issuers under one parent are counted together on Issuers. (3.8.2: the
    watch flag is gone; 3.9.0: so is the market price — Issuers works the watch list out from the book.)"""
    groups = issuer_groups()
    known = sorted(set(groups.values()))
    with form_panel("group", f"Issuer group · every bond of {sec['issuer']}"), st.form(f"risk_tags-{bid}"):
        group = st.text_input("Issuer Group", value=groups.get(sec['issuer'], ""),
                              placeholder="e.g. Embassy",
                              help="Issuers given the same group are counted together for concentration. "
                                   "Applies to every bond of this issuer." +
                              (f" Groups so far: {', '.join(known)}." if known else ""))
        with form_foot("group"):
            go = st.form_submit_button("Save issuer group")
        if go:
            try:
                set_issuer_group(sec['issuer'], group)
            except sqlite3.Error as e:
                form_error(database_said(e))
                st.stop()
            set_notification(f"Issuer group saved for **{sec['issuer']}**.", "success", "issuer group")
            st.rerun()


def _render_sources(sec, meta) -> None:
    """3.12.0: the bond as SMEST and NSDL hold it, beside the ledger, so a correction below can be checked."""
    from core.intel import source_terms
    from ui.components import render_table_panel
    t = source_terms({"isin": sec["isin"], "coupon_rate": sec["coupon_rate"], "maturity_date": sec["maturity_date"],
                      "frequency": sec["frequency"], "face_value": sec["face_value"],
                      "credit_rating": meta["credit_rating"] if meta is not None else None})
    if t.empty:
        return
    render_section_header("What the Sources Hold", "The bond's terms on SMEST and in NSDL's record, beside the "
                          "ledger's. Nothing here changes the ledger: correct it in the form below if a source is "
                          "right.", icon="database")
    render_table_panel(t, "edit-sec-sources", label_col="field", context=f"{sec['isin']} · ledger · SMEST · NSDL",
                       col_labels={"field": "Field", "ledger": "Ledger", "smest": "SMEST", "nsdl": "NSDL",
                                   "check": "Check"})
