"""
Nivesa — Operations · Record Transaction: a buy, sell or principal repayment.

The 2.8.0 form, restyled (it no longer also lives in an expander on the ledger — recording has one
place). The submit handler — the date bounds, the fat-finger price confirmation, the units-held and
repayment-cap checks, the INSERT, the pro-rata face step-down and the chronology check that rolls
the whole entry back — is the 2.8.0 handler verbatim; its messages land in the notice rail.
"""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import closing
from datetime import date

import pandas as pd
import streamlit as st

from core.config import ACCOUNTS, TRANSACTION_TYPES, logger
from core.db import _connect, claim_repayment_step, db_query, face_claimed, validate_ledger
from core.formatting import fmt_inr
from ui.components import render_note, render_section_header
from ui.notices import form_error, form_warning, set_notification
from core.extras import save_trade_detail
from ui.pages._forms import deal_problem, form_foot, form_panel, readout, render_deal_fields, render_no_securities, render_terms, security_terms
from core.schedule import (apply_face_steps, expected_principal, pending_instalments, restore_face_steps,
                           same_account_repayments, unheld_instalments, units_on)
from core.views import retired_securities
from ui import nav
from ui.pages._analytics import _ACCOUNT
from ui.pages._schedule import render_due_repayments


def render_record_transaction_page():
    """Operations · Record Transaction — a buy, sell or principal repayment."""
    render_section_header("Record Transaction", "Record a buy, sell or principal repayment against a security in the master. Every entry is checked against the bond's dates, the units held and the running balance of every account before it is saved.", icon="zap", accent="emerald")

    if (done := st.session_state.pop("rec_done", None)):
        render_note(done)
        c1, c2, _c = st.columns([1, 1, 3])
        with c1:
            nav.link("positions", "See it in Positions")
        with c2:
            nav.link("ledger", "See it in the Ledger")

    secs = db_query("SELECT bond_id, issuer, isin FROM securities")
    if secs.empty:
        render_no_securities("Record Transaction")
        return

    # Instalments the redemption schedules say have fallen due, with nothing recorded yet.
    if render_due_repayments():
        render_section_header("New Entry", "Anything else: a purchase, a sale, or a repayment on another day or at another "
                              "amount.", icon="zap", accent="emerald")

    # A bond past its maturity with nothing left to record against it — none held, or its face repaid in
    # full — is history: it is left out of the list unless asked for (3.8.0; 72 securities on the live
    # book, four of them matured and never held here).
    done = set(retired_securities())
    with st.container(key="filterbar"):
        p1, p2 = st.columns([3, 1], gap="small")
        with p2:
            show_all = st.checkbox("Include matured bonds", key="rec_show_matured",
                                   help=f"{len(done)} matured bonds with nothing outstanding are hidden.")
        listed = secs if show_all else secs[~secs['bond_id'].isin(done)]
        opts = {f"{r['issuer']} — {r['isin']}": r['bond_id'] for _, r in listed.sort_values('issuer').iterrows()}
        # 3.14.0: arriving from Add Security, the bond just added is already chosen.
        pick = st.session_state.pop("rec_pick", None)
        if "rec_acct" not in st.session_state and st.session_state.get(_ACCOUNT) in ACCOUNTS:
            st.session_state["rec_acct"] = st.session_state[_ACCOUNT]
        if pick:
            st.session_state["rec_type"] = "Buy"
            st.session_state["rec_sec"] = next((o for o in opts if o.endswith(f"— {pick}")), None)
        with p1:
            sel = st.selectbox("Select Security", opts.keys(), index=None, placeholder="Choose…", key="rec_sec")
    if not sel:
        return

    bid = opts[sel]
    saves = int(st.session_state.get("rec_saves", 0))

    # Show selected security context (reactive to dropdown change)
    sec_info = db_query(
        "SELECT s.coupon_rate, s.face_value, s.frequency, s.maturity_date, "
        "COALESCE(m.credit_rating, 'Unrated') as credit_rating, m.issue_date "
        "FROM securities s LEFT JOIN security_metadata m ON s.bond_id=m.bond_id "
        "WHERE s.bond_id=?", (bid,),
    )
    if not sec_info.empty:
        si = sec_info.iloc[0]
        render_terms(security_terms(si))
        from core.intel import market_note
        isin = secs.loc[secs["bond_id"] == bid, "isin"].iloc[0]
        if (note := market_note(isin, float(si["face_value"] or 0))):
            render_note(note)

    with form_panel("record", f"New entry · {sel}"):
        # Account and date outside the form so changes trigger immediate rerun
        with st.container():    # the controls that shape the form: its first row
            sel_c1, sel_c2, sel_c3 = st.columns(3, gap="small")
            with sel_c1:
                # Interest is projected from each bond's terms (and confirmed under Coupons), not booked as a
                # transaction: offering it here mixed two ways of counting income for one bond (3.8.0).
                ttype = st.selectbox("Transaction Type", [t for t in TRANSACTION_TYPES if t != "Interest_Receipt"],
                                     key="rec_type",
                                     format_func=lambda t: t.replace("_", " "))
            with sel_c2:
                account = st.selectbox("Account", ACCOUNTS, key="rec_acct", **({} if "rec_acct" in st.session_state
                                                                                        else {"index": None}),
                                       placeholder="Choose…", help="Whose bonds these are.")
            with sel_c3:
                tdate = st.date_input("Date", format="DD/MM/YYYY", max_value=date.today(), key="rec_date",
                                      help="The settlement date: the day the bonds and the money changed hands "
                                           "(on a contract note, its settlement date, not the trade date).")

        if account is None:           # 4.2.0: no account is chosen for you; the first in the list had been
            render_note("Choose whose account this is for.")
            return

        just = st.session_state.pop("rec_just", "")

        # Units and price outside the form, so the amount follows them as they are typed
        # (3.9.0: inside the form the amount stayed ₹0.00 until saved).
        if ttype in ["Buy", "Sell"]:
            u1, u2, u3 = st.columns(3, gap="small")
            with u1:
                units = st.number_input("Units", min_value=1, step=1, key="rec_units",
                                        help="The number of bonds, as on the contract note.")
            with u2:
                price = st.number_input("Price", min_value=0.0, format="%.4f", key="rec_price",
                                        help="Rupees per bond, clean (without accrued interest), as on the contract "
                                             "note: a price of 100.73 per 100 of face on a ₹10,000 bond is ₹10,073.00.")
            amount = units * price
            with u3:
                readout("Amount", fmt_inr(amount))
            # The same deal entered twice (a double click, a re-run of the same contract note) is caught here.
            same = db_query("SELECT COUNT(*) AS n FROM transactions WHERE bond_id=? AND account=? AND trade_date=? AND "
                            "transaction_type=? AND ABS(ABS(units) - ?) < 1e-9 AND ABS(price - ?) < 1e-6 "
                            "AND transaction_id != ?",
                            (bid, account, tdate.isoformat(), ttype, float(units), float(price), just))
            dup = int(same['n'].iloc[0]) if not same.empty else 0

        # For principal repayment, show live units context (reactive to account change)
        if ttype == 'Principal_Repayment':
            # 4.2.0: the bonds held on the repayment's date, not today's: a later sale does not change what was repaid
            current_units = units_on(bid, account, tdate)
            expect = expected_principal(bid, tdate)
            again = same_account_repayments(bid, account, tdate, just)
            r1, r2, r3 = st.columns(3, gap="small")
            with r1:
                readout(f"{account} held on {tdate:%d %b %Y}", f"{current_units:,.0f} bond{'' if current_units == 1 else 's'}")
            with r2:
                amount = st.number_input("Total Amount", min_value=0.0, format="%.2f", key=f"rec_total-{saves}",
                                         help="The principal only. On a repayment date the bank credit often includes the "
                                              "last interest, after TDS: leave that out, it is confirmed under Coupons.")
            with r3:
                readout("Per bond", fmt_inr(amount / current_units) if current_units > 0 and amount > 0 else "—")
            off = expect is not None and current_units > 0 and amount > 0 and abs(amount - expect[0] * current_units) > 1.0

        # 3.15.7: a new form after each save — the last deal's accrued interest, reference, notes and ticked
        # confirmations had stayed in the fields, ready to be saved with the next purchase.
        with st.form(f"rec_txn-{saves}"):
            if ttype in ["Buy", "Sell"]:
                if ttype == "Buy":
                    deal = render_deal_fields({}, settle_date=tdate)
                if dup:
                    form_warning(f"{account} already has {'this entry' if dup == 1 else f'{dup} such entries'}: "
                                 f"{ttype.lower()} of {units:.0f} at {fmt_inr(price)} on {tdate:%d %b %Y}.")
                    st.checkbox("This is a separate deal, not the same one again", key=f"confirm_dup_rec-{saves}")
            
                # Fat-finger pricing check warning
                price_dev = abs(price - si['face_value']) / si['face_value'] if si['face_value'] > 0 else 0.0
                if price_dev > 0.5 and price > 0:
                    form_warning(f"Warning: Price {fmt_inr(price)} deviates by >50% from par value {fmt_inr(si['face_value'])}.")
                    st.checkbox("Confirm this price deviation is correct", key=f"confirm_price_rec-{saves}")
            elif ttype == 'Principal_Repayment':
                if expect is not None and current_units > 0:
                    render_note(f"Expected {fmt_inr(expect[0] * current_units)}: {fmt_inr(expect[0])} per bond, {expect[1]}")
                if off:
                    form_warning(f"{fmt_inr(amount)} is not the expected {fmt_inr(expect[0] * current_units)}. If the bank "
                                 "credit included interest, enter the principal alone.")
                    st.checkbox("The principal alone is this amount", key=f"confirm_principal_rec-{saves}")
                if len(again):
                    form_warning(f"{account} already has a repayment of {fmt_inr(again['amount'].iloc[0])} on "
                                 f"{pd.to_datetime(again['trade_date'].iloc[0]):%d %b %Y}.")
                    st.checkbox("This is another repayment, not the same one again", key=f"confirm_rep_rec-{saves}")
                units = 0.0
                price = 0.0
            else:
                amount = st.number_input("Amount", min_value=0.0, format="%.2f")
                units = 0.0
                price = 0.0

            notes = st.text_area("Notes")

            # 4.2.0: what is about to be saved, read back in one line: the account and the date are easy to leave as they were
            what = (f"{ttype.lower()} of {units:,.0f} at {fmt_inr(price)}, {fmt_inr(amount)}" if ttype in ["Buy", "Sell"]
                    else f"repayment of {fmt_inr(amount)} of principal")
            with form_foot("record", f"To be saved: {what} · {sel} · {account} · {'settled' if ttype in ['Buy', 'Sell'] else 'paid'} on "
                           f"{tdate:%d %b %Y}" if amount > 0 else ""):
                go = st.form_submit_button("Record transaction", type="primary")
            if go:
                # 1. Date boundaries check
                issue_date = pd.to_datetime(si['issue_date']).date() if pd.notna(si['issue_date']) else None
                maturity_date = pd.to_datetime(si['maturity_date']).date()
                if issue_date is not None and tdate < issue_date:
                    form_error(f"Transaction date ({tdate}) cannot be before the bond's issue date ({issue_date}).")
                    st.stop()
                if tdate > maturity_date:
                    form_error(f"Transaction date ({tdate}) cannot be after the bond's maturity date ({maturity_date}).")
                    st.stop()

                # 1b. A price or an amount of zero is a field left empty (3.15.7)
                if ttype in ["Buy", "Sell"] and price <= 0:
                    form_error("Enter the price per bond.")
                    st.stop()
                if ttype == 'Principal_Repayment' and amount <= 0:
                    form_error("Enter the amount repaid.")
                    st.stop()

                # 2. Fat-finger check confirmation
                if ttype in ["Buy", "Sell"]:
                    price_dev = abs(price - si['face_value']) / si['face_value'] if si['face_value'] > 0 else 0.0
                    if price_dev > 0.5 and not st.session_state.get(f"confirm_price_rec-{saves}", False):
                        form_error("Please check the confirmation box to verify the unusual transaction price.")
                        st.stop()

                # 2b. The same deal twice (3.9.0)
                if ttype in ["Buy", "Sell"] and dup and not st.session_state.get(f"confirm_dup_rec-{saves}", False):
                    form_error("This entry is already recorded. Tick the box if it is a separate deal.")
                    st.stop()

                # 2c. A repayment that is not the expected principal, or one already recorded (4.2.0)
                if ttype == 'Principal_Repayment':
                    if len(again) and (pd.to_datetime(again['trade_date']).dt.date == tdate).any():
                        form_error(f"{account} already has a repayment of this bond on {tdate:%d %b %Y}. If more was repaid that "
                                   "day, change that entry's amount under Edit Transaction.")
                        st.stop()
                    if len(again) and not st.session_state.get(f"confirm_rep_rec-{saves}", False):
                        form_error("This repayment looks already recorded. Tick the box if it is another one.")
                        st.stop()
                    if off and not st.session_state.get(f"confirm_principal_rec-{saves}", False):
                        form_error("The amount is not the expected principal. Correct it, or tick the box if it is right.")
                        st.stop()

                # 3. Sell validation: check sufficient units
                if ttype == 'Sell':
                    held = db_query(
                        "SELECT SUM(units) as total FROM transactions WHERE bond_id=? AND account=? AND transaction_type IN ('Buy', 'Sell')",
                        (bid, account),
                    )
                    raw = held['total'].iloc[0] if not held.empty else 0
                    available = float(raw) if pd.notna(raw) else 0.0
                    if units > available:
                        form_error(f"Insufficient units. Available: **{available:.0f}**, trying to sell: **{units:.0f}**")
                        st.stop()

                # 4. Repayment cap check
                if ttype == 'Principal_Repayment':
                    # face_value holds the CURRENT outstanding face per unit, so the
                    # maximum still repayable is units*face_value. (Subtracting the
                    # prior repaid total here as well double-counted amortization and
                    # wrongly blocked legitimate repayments.)
                    #
                    # But a bond redeemed pro-rata across several accounts on the
                    # same date steps face_value down only ONCE, when the first
                    # account's entry claims it. Measuring the later accounts against
                    # the already-reduced face rejected their legitimate share — on a
                    # full redemption face_value hits 0 and the second account could
                    # never record anything. Add the claimed step-down back so every
                    # account in the group is checked against the same pre-redemption
                    # face.
                    outstanding_face = current_units * (si['face_value'] + face_claimed(bid, tdate.isoformat(), account=account))
                    if amount > outstanding_face + 1e-2:
                        form_error(f"Repayment amount ({fmt_inr(amount)}) cannot exceed outstanding face value ({fmt_inr(outstanding_face)}).")
                        st.stop()

                deal = deal if ttype == "Buy" else {}
                if problem := deal_problem(deal, units * price):
                    form_error(problem)
                    st.stop()

                tid = str(uuid.uuid4())
                stored_units = -abs(units) if ttype == 'Sell' else abs(units)

                # Compute per-unit adjustment for principal repayment
                if ttype == 'Principal_Repayment':
                    price = amount / current_units if current_units > 0 else 0.0

                stored_amount = units * price if ttype in ["Buy", "Sell"] else amount

                # a back-dated sale can leave an instalment that was due with no holder (3.9.0)
                pending = pending_instalments(bid) if ttype == 'Sell' else []
                try:
                    with closing(_connect()) as conn, conn:
                        c = conn.cursor()
                        c.execute(
                            "INSERT INTO transactions "
                            "(transaction_id, bond_id, account, trade_date, transaction_type, units, price, amount, notes) "
                            "VALUES (?,?,?,?,?,?,?,?,?)",
                            (tid, bid, account, tdate.isoformat(), ttype, stored_units, price, stored_amount, notes)
                        )

                        # Principal repayments amortize the bond: step the security's
                        # outstanding face value per unit down by this repayment's
                        # per-unit amount, so it stays the "CURRENT outstanding face
                        # per unit" that positions, YTC, and the repayment cap check
                        # all assume it already is. A bond redeemed pro-rata across
                        # multiple accounts on the same date must only apply this
                        # step-down once (see claim_face_adjustment).
                        if ttype == 'Principal_Repayment':
                            claim_repayment_step(c, bid, tdate.isoformat(), tid, price)
                        if deal:
                            save_trade_detail(c, tid, **deal)
                        # Instalments paid while no account held the bond step its face down before it is
                        # bought (3.9.0: a bond bought after one kept its full face — double the coupons,
                        # double the principal, a 70% yield to cost).
                        stepped = 0.0
                        if ttype == 'Buy':
                            stepped = apply_face_steps(c, unheld_instalments(conn, bid, upto=tdate))
                        elif pending:
                            restore_face_steps(conn, bid, pending)

                        # 5. Chronological balance check
                        problem = validate_ledger(bid, conn)
                        if problem:
                            form_error(f"Transaction rejected. {problem}")
                            st.stop()
                        
                        conn.commit()

                    set_notification(f"**{ttype.replace('_', ' ')}** recorded!"
                                     + (f" The face per bond is now {fmt_inr(float(si['face_value']) - stepped)}: "
                                        f"instalments of {fmt_inr(stepped)} were repaid before this purchase, while "
                                        "no account here held the bond." if stepped else ""), "success",
                                     f"transaction recorded · {ttype.replace('_', ' ').lower()}")
                    st.session_state["rec_saves"] = saves + 1
                    for k in ("rec_units", "rec_price"):        # 4.0.0: nor the last deal's units and price
                        st.session_state.pop(k, None)
                    st.session_state["rec_just"] = tid     # the page after the save does not call it a duplicate
                    # 3.14.0: what was saved, in words, and where it now shows.
                    st.session_state["rec_done"] = (
                        f"Principal repayment of {fmt_inr(amount)} on {sel.split(' — ')[0]} for {account} on "
                        f"{tdate:%d %b %Y} ({fmt_inr(price)} per bond) is in the ledger."
                    ) if ttype == 'Principal_Repayment' else (
                        f"{ttype.replace('_', ' ')} of {int(units):,} {sel.split(' — ')[0]} for {account} on "
                        f"{tdate:%d %b %Y} at {fmt_inr(price)} per bond ({fmt_inr(units * price)}) is in the ledger.")
                    st.rerun()
                except sqlite3.Error as e:
                    form_error(f"Transaction failed: {e}")
                    logger.error(f"Transaction failed: {e}")
