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
                           render_sub_header, render_table_panel)
from ui.notices import form_error, set_notification
from ui.pages._analytics import plural, remember, remembered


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


def _tick_list(open_, who: str) -> None:
    """4.0.0: each awaited coupon with a tick beside it, under its date as a bank statement lists them. Ticks are
    yours alone: nothing starts ticked, because only a statement shows that the money came."""
    rows = open_.sort_values(["due_date", "issuer", "account"])
    n = int(st.session_state.get("cpn_n", 0))           # new ticks after each save
    every = st.checkbox(f"Tick all {len(rows)} ({fmt_inr(rows['amount'].sum())}), then untick any that did not come",
                        key=f"cpn-all-{n}{who}")
    with st.form(f"confirm_coupons-{n}"):
        for d, day in rows.groupby("due_date", sort=True):
            past = int(day["days_past"].iloc[0])
            tag = f"late, {past} days" if day["status"].iloc[0] == "late" else "today" if past == 0 else f"{past} days ago"
            render_sub_header(f"{d:%d %b %Y} · {tag} · {fmt_inr(day['amount'].sum())}")
            cols = st.columns(2, gap="small")
            for i, r in enumerate(day.itertuples()):
                with cols[i % 2]:
                    st.checkbox(f"{r.issuer} · {r.account} · **{fmt_inr(r.amount)}**", value=every,
                                key=f"cpn-{n}-{int(every)}-{r.bond_id}-{r.account}-{d}", help=r.isin)
        c1, _c2 = st.columns([1, 2], gap="small")
        with c1:
            got = st.date_input("Received On", format="DD/MM/YYYY", value=None, max_value=date.today(),
                                key=f"cpn-got-{n}", help="Leave empty to record each on its own date.")
        if st.form_submit_button("Confirm the ticked coupons", type="primary"):
            hit = [r for r in rows.itertuples()
                   if st.session_state.get(f"cpn-{n}-{int(every)}-{r.bond_id}-{r.account}-{r.due_date}")]
            if not hit:
                form_error("Tick at least one coupon.")
                st.stop()
            done = confirm_coupons([(r.bond_id, r.account, r.due_date, r.amount, got) for r in hit])
            st.session_state["cpn_n"] = n + 1
            set_notification(f"{plural(done, 'coupon')} confirmed as received: "
                             f"{fmt_inr(sum(r.amount for r in hit))}.", "success")
            st.rerun()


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
    remembered("cpn_acct", options)
    head = st.container()          # the page's title and answer, above the filter that shapes them, as on every page
    with st.container(key="filterbar"):
        c1, _c2 = st.columns([1, 3], gap="small")
        with c1:
            acct = st.selectbox("Account", options, key="cpn_acct", on_change=remember, args=("cpn_acct",),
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
    with head:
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

    open_ = cs[cs["status"] != "received"].sort_values(["status", "due_date"], ascending=[False, True]) \
        if not cs.empty else cs
    render_section_header("To Confirm", "Oldest first. Tick what your bank statement shows, then confirm once; or "
                          "import the platform's statement under Import Statement and it is done for you.",
                          icon="activity", accent="amber")
    if open_.empty:
        render_note("Every projected coupon since tracking began is confirmed." if not cs.empty
                    else f"No coupon has fallen due since {since:%d %b %Y}.{_next_coupon(acct)}")
    else:
        _tick_list(open_, who)
        opts = {_label(r): r for _, r in open_.iterrows()}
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
        _tracking(since)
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
    _tracking(since)


def _tracking(since) -> None:
    render_section_header("Tracking Date", f"Coupons due from {since:%d %b %Y} on are checked here; earlier ones are "
                          "left alone.", icon="activity")
    _tracking_form(since)


def _next_coupon(acct: str) -> str:
    """" The next is …" — the first projected coupon from today, so an empty list still says when (3.14.0)."""
    try:
        from ui.book import coming_cashflows
        cdf = coming_cashflows(acct)[0]
        cdf = cdf[cdf["coupon"] > 0.005] if not cdf.empty else cdf
        if cdf.empty:
            return ""
        r = cdf.sort_values("date").iloc[0]
        return f" The next is {r['issuer']} ({r['account']}) on {r['date']:%d %b %Y}, {fmt_inr(r['coupon'])}."
    except Exception:  # noqa: BLE001 — the sentence is a convenience
        return ""
