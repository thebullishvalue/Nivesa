"""
Nivesa — Operations · Coupons: did the projected interest arrive?

Interest is projected from each bond's terms (core.views.past_cashflows), never booked as a transaction.
From the date tracking starts, each projected coupon is confirmed here — or by importing the platform's
statement (Import Statement) — and one still unconfirmed seven days after its date is called late, in
this page and in the notice rail. Confirming changes no figure in the book; it records that the money
came. An Account choice (3.9.9) narrows the page to one account's coupons. Every number comes from
``core.coupons``.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from core.coupons import GRACE_DAYS, confirm_coupons, coupon_status, set_tracking_from, tracking_from, unconfirm
from core.formatting import fmt_inr
from ui.components import (render_empty_state, render_kpi_strip, render_note, render_section_header,
                           render_table_panel)
from ui.notices import form_error, set_notification
from ui.pages._analytics import plural


def _label(r) -> str:
    return f"{r['due_date']:%d %b %Y} | {r['issuer']} ({r['isin']}) | {r['account']} | {fmt_inr(r['amount'])}"


def _tracking_form(since) -> None:
    with st.form("coupon_tracking"):
        c1, c2 = st.columns([2, 1], gap="small", vertical_alignment="bottom")   # 3.9.1: the button on the field's line
        with c1:
            d = st.date_input("Track Coupons From", format="DD/MM/YYYY", value=since or date.today().replace(day=1),
                              max_value=date.today() + timedelta(days=366),
                              help="Coupons dated from this day on are expected to be confirmed; earlier ones "
                                   "are left alone. Pick the date your statements are checked up to, or a "
                                   "date ahead to start then.")
        with c2:
            saved = st.form_submit_button("Save tracking date", type="primary" if since is None else "secondary")
        if saved:
            set_tracking_from(d)
            set_notification(f"Coupons are tracked from **{d:%d %b %Y}**.", "success")
            st.rerun()


_OPEN_COLS = (
    ("due_date", "Due", lambda v: f"{v:%d %b %Y}"),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("account", "Acct", None),
    ("status", "Status", lambda v: "Late" if v == "late" else "Awaited"),
    ("days_past", "Days past", lambda v: f"{int(v)}"),
    ("amount", "Projected", fmt_inr),
)
_DONE_COLS = (
    ("due_date", "Due", lambda v: f"{v:%d %b %Y}"),
    ("issuer", "Issuer", None),
    ("account", "Acct", None),
    ("amount", "Projected", fmt_inr),
    ("received_amount", "Received", fmt_inr),
    ("received_date", "Received on", lambda v: f"{pd.to_datetime(v):%d %b %Y}"),
)


def _table(frame, cols, key, context, label="issuer") -> None:
    render_table_panel(frame[[c for c, _h, _f in cols]].reset_index(drop=True), key, context=context,
                       label_col=label, col_labels={c: h for c, h, _f in cols},
                       col_format={c: f for c, _h, f in cols if f is not None})


def render_coupons_page() -> None:
    """Operations · Coupons — confirm the coupons that arrived; see the ones that are late."""
    since = tracking_from()
    title = "Coupons"
    if since is None:
        render_section_header(title, "Interest is projected from each bond's terms. Choose a date to start "
                              "tracking from, and every projected coupon from then on waits for your confirmation "
                              f"— one still unconfirmed {GRACE_DAYS} days after its date is flagged as late.",
                              icon="check-circle", accent="emerald")
        _tracking_form(None)
        render_empty_state("Coupon tracking is off", "Save a tracking date above to start.", eyebrow="Coupons")
        return

    cs = coupon_status()
    # One account's coupons — the ones its bank statement shows (3.9.9). The choice is every account with a
    # coupon since tracking began, so one that has sold out is still there while its coupons are open.
    options = ["All"] + (sorted(cs["account"].unique()) if not cs.empty else [])
    if st.session_state.get("cpn_acct") not in options:
        st.session_state["cpn_acct"] = "All"
    with st.container(key="filterbar"):
        c1, _c2 = st.columns([1, 3], gap="small")
        with c1:
            acct = st.selectbox("Account", options, key="cpn_acct",
                                help="One account's coupons, to check against its own bank statement; All "
                                     "shows every account. The tracking date applies to every account.")
    if acct != "All":
        cs = cs[cs["account"] == acct].reset_index(drop=True)
    who = "" if acct == "All" else f" · {acct}"
    title += who
    late = cs[cs["status"] == "late"] if not cs.empty else cs
    due = cs[cs["status"] == "due"] if not cs.empty else cs
    done = cs[cs["status"] == "received"] if not cs.empty else cs
    from datetime import date as _date
    if since > _date.today():
        answer = (f"Tracking starts on {since:%d %b %Y}: from then each projected coupon waits here for your "
                  f"confirmation, and one unconfirmed {GRACE_DAYS} days after its date is flagged as late. Nothing "
                  "to confirm before then; move the date below to start sooner.")
    else:
        answer = None
    answer = answer or (f"Since {since:%d %b %Y} the book projects {plural(len(cs), 'coupon')} · "
              f"{fmt_inr(cs['amount'].sum() if not cs.empty else 0)}: {len(done)} confirmed, "
              f"{len(late)} late, {len(due)} inside the {GRACE_DAYS}-day grace.")
    render_section_header(title, answer, icon="check-circle", accent="emerald")
    render_kpi_strip([
        {"label": "Projected", "value": fmt_inr(cs["amount"].sum() if not cs.empty else 0),
         "subtext": plural(len(cs), "coupon"), "color_class": "neutral",
         "tooltip": "Every coupon the terms and the units held say was due since tracking began."},
        {"label": "Confirmed", "value": fmt_inr(done["received_amount"].sum() if not done.empty else 0),
         "subtext": plural(len(done), "coupon"), "color_class": "success",
         "tooltip": "Coupons you, or an imported statement, confirmed as received — at the amount received."},
        {"label": "Late", "value": fmt_inr(late["amount"].sum() if not late.empty else 0),
         "subtext": f"{plural(len(late), 'coupon')} over {GRACE_DAYS} days",
         "color_class": "danger" if len(late) else "success",
         "tooltip": f"Projected coupons more than {GRACE_DAYS} days past their date with no confirmation."},
        {"label": "Awaited", "value": fmt_inr(due["amount"].sum() if not due.empty else 0),
         "subtext": f"{plural(len(due), 'coupon')} in grace", "color_class": "neutral",
         "tooltip": f"Projected coupons up to {GRACE_DAYS} days past their date."},
    ], max_cols=4, key="coupon-kpis")

    _tracking_form(since)

    open_ = cs[cs["status"] != "received"].sort_values(["status", "due_date"], ascending=[False, True]) \
        if not cs.empty else cs
    render_section_header("To Confirm", "Late first, oldest first. Confirm what your bank statement shows; to "
                          "confirm many at once, import the platform statement under Import Statement.",
                          icon="activity", accent="amber")
    if open_.empty:
        render_note("Every projected coupon since tracking began is confirmed." if not cs.empty
                    else f"No coupon has fallen due since {since:%d %b %Y}.{_next_coupon(acct)}")
    else:
        _table(open_, _OPEN_COLS, "coupons-open", f"{plural(len(open_), 'coupon')}{who} · "
                                                    f"{fmt_inr(open_['amount'].sum())} projected")
        opts = {_label(r): r for _, r in open_.iterrows()}
        with st.form("confirm_coupons"):
            pick = st.multiselect("Coupons to Confirm", list(opts), placeholder="Choose the coupons that arrived…")
            c1, c2 = st.columns([1, 2], gap="small")
            with c1:
                got = st.date_input("Received On", format="DD/MM/YYYY", value=None, max_value=date.today(),
                                    help="Leave empty to record each on its own date.")
            with c2:
                every_late = st.checkbox(f"Confirm every late coupon ({len(late)}) at its projected amount")
            if st.form_submit_button("Confirm received", type="primary"):
                rows = [opts[k] for k in pick] + ([r for _, r in late.iterrows()] if every_late else [])
                if not rows:
                    form_error("Choose at least one coupon, or tick the box for every late coupon.")
                    st.stop()
                n = confirm_coupons([(r["bond_id"], r["account"], r["due_date"], r["amount"], got) for r in rows])
                set_notification(f"{plural(n, 'coupon')} confirmed as received.", "success")
                st.rerun()
        with st.form("confirm_one"):
            render_note("A coupon that came in at a different amount")
            c1, c2, c3 = st.columns([3, 1, 1], gap="small")
            with c1:
                one = st.selectbox("Coupon", list(opts), index=None, placeholder="Choose…")
            with c2:
                amt = st.number_input("Amount Received", min_value=0.0, format="%.2f", value=None)
            with c3:
                when = st.date_input("Received", format="DD/MM/YYYY", value=None, max_value=date.today())
            if st.form_submit_button("Confirm with this amount"):
                if one is None or amt is None:
                    form_error("Choose the coupon and enter the amount received.")
                    st.stop()
                r = opts[one]
                confirm_coupons([(r["bond_id"], r["account"], r["due_date"], amt, when)])
                set_notification(f"Coupon confirmed: {r['issuer']} {r['account']} {fmt_inr(amt)}.", "success")
                st.rerun()

    render_section_header("Confirmed", "The coupons confirmed as received, newest first.", icon="check-circle",
                          accent="emerald")
    if done.empty:
        render_note("No coupon confirmed yet.")
        return
    recent = done.sort_values("due_date", ascending=False)
    _table(recent, _DONE_COLS, "coupons-done", f"{plural(len(recent), 'coupon')}{who} · "
                                                 f"{fmt_inr(recent['received_amount'].sum())} received")
    undo_opts = {_label(r): r["receipt_id"] for _, r in recent.iterrows()}
    with st.form("undo_coupon"):
        c1, c2 = st.columns([3, 1], gap="small", vertical_alignment="bottom")
        with c1:
            u = st.selectbox("Confirmed Coupon", list(undo_opts), index=None, placeholder="Choose one to undo…")
        with c2:
            if st.form_submit_button("Remove confirmation"):
                if u is None:
                    form_error("Choose the confirmation to remove.")
                    st.stop()
                unconfirm([undo_opts[u]])
                set_notification("Confirmation removed; the coupon is awaited again.", "success")
                st.rerun()


def _next_coupon(acct: str) -> str:
    """" The next is …" — the first projected coupon from today, so an empty list still says when (3.14.0)."""
    try:
        from core.views import cashflow_projection
        from ui.book import load_book
        df, _t = load_book()
        cdf = cashflow_projection(df, acct)[0]
        cdf = cdf[cdf["coupon"] > 0.005] if not cdf.empty else cdf
        if cdf.empty:
            return ""
        r = cdf.sort_values("date").iloc[0]
        return f" The next is {r['issuer']} ({r['account']}) on {r['date']:%d %b %Y}, {fmt_inr(r['coupon'])}."
    except Exception:  # noqa: BLE001 — the sentence is a convenience
        return ""
