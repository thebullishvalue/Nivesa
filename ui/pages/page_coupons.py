"""
Nivesa — Operations · Coupons: did the projected interest arrive?

Interest is projected from each bond's terms (core.views.past_cashflows), never booked as a transaction.
From the date tracking starts, each projected coupon waits here until the user says what became of it.
Every number comes from ``core.coupons``.

Tick, then say what happened (4.1.0). One list, ticked beside one account's bank statement; the ticks mean
nothing until one of two buttons gives them a meaning: the money came, or it did not. The page keeps apart
what a bulk save used to blur:
  · the sign-off (today, recorded by itself) and the day the money came (left empty unless noted);
  · the interest before tax, which the tax report counts, and the bank credit after TDS;
  · a coupon nobody has checked and one that was looked for and was not there.
A date or an amount belongs to one payment, so it can be noted only when one coupon is ticked.

Reading order (4.0.2): the answer; then, once coupons have fallen due, the account, the figures, what is still to
settle (not received, then past the grace days, then inside them), what is confirmed; the tracking date, a setting,
last. Until then the tracking date is all there is to act on, so it follows the answer and nothing else is drawn.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from core.coupons import (GRACE_DAYS, after_tds, confirm_coupons, coupon_status, credit_date_error, gross_interest,
                          mark_missing, set_tracking_from, tracking_from, unconfirm, unmark_missing, unmatched_receipts)
from core.formatting import fmt_inr
from ui.components import (render_empty_state, render_kpi_strip, render_note, render_section_header,
                           render_sub_header, render_table_panel)
from ui.notices import form_error, set_notification
from ui.pages._analytics import plural, remember, remembered


def _label(r) -> str:
    return f"{r['due_date']:%d %b %Y} | {r['issuer']} ({r['isin']}) | {r['account']} | {fmt_inr(r['received_amount'])}"


def _ist(stamp) -> "pd.Timestamp | None":
    """A stored UTC moment as the family's clock reads it (the server's own day is five and a half hours behind)."""
    return pd.to_datetime(stamp, utc=True).tz_convert("Asia/Kolkata") if isinstance(stamp, str) and stamp else None


def _signed_off(r) -> str:
    t = _ist(r["confirmed_at"])
    return ("—" if t is None else f"{t:%d %b %Y}") + (" · statement" if r["source"] == "statement" else "")


def _diff(v) -> str:
    return "—" if abs(v) <= 1.0 else ("+" if v > 0 else "\u2212") + fmt_inr(abs(v))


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
            cs = coupon_status()
            open_ = cs[cs["status"] != "received"] if not cs.empty else cs
            set_notification(f"Coupons are tracked from **{d:%d %b %Y}**." + (
                f" {plural(len(open_), 'coupon')} since then to confirm, {fmt_inr(open_['amount'].sum())}."
                if len(open_) else ""), "success")
            st.rerun()


_DONE_COLS = (
    ("due_date", "Due", lambda v: f"{v:%d %b %Y}"),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("account", "Acct", None),
    ("amount", "Projected", fmt_inr),
    ("received_amount", "Received", fmt_inr),
    ("diff", "Difference", _diff),
    ("credited", "Bank credit", lambda v: "—" if pd.isna(v) else fmt_inr(v)),
    ("on", "Credited on", None),
    ("signed", "Confirmed on", None),
)
_LOST_COLS = (
    ("due_date", "Due", lambda v: f"{v:%d %b %Y}"),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("account", "Acct", None),
    ("received_amount", "Received", fmt_inr),
    ("signed", "Confirmed on", None),
)


def _table(frame, cols, key, context, label="issuer") -> None:
    render_table_panel(frame[[c for c, _h, _f in cols]].reset_index(drop=True), key, context=context,
                       label_col=label, col_labels={c: h for c, h, _f in cols},
                       col_format={c: f for c, _h, f in cols if f is not None})


#: The open states, the most serious first, and how each group is named.
_GROUPS = (("missing", "Not received"), ("late", f"Past {GRACE_DAYS} days"), ("due", f"Within {GRACE_DAYS} days"))


def _round() -> int:
    """New boxes after every save, so no browser brings an old tick back."""
    return int(st.session_state.get("cpn_n", 0))


def _key(r) -> str:
    return f"cpn{_round()}-{r.bond_id}-{r.account}-{r.due_date}"


def _set_all(master: str, keys: "list[str]") -> None:
    for k in keys:
        st.session_state[k] = st.session_state[master]


def _follow(master: str, keys: "list[str]") -> None:
    """A group's own box is ticked exactly when every coupon in it is."""
    st.session_state[master] = all(st.session_state.get(k) for k in keys)


@st.fragment
def _tick_list(open_) -> None:
    """Each open coupon with a box, nothing ticked to begin with: only a statement shows that money came. A
    fragment, so a tick redraws the list and its total and not the page. A line leads with the amount, the way
    a line of a bank statement is matched, before and after TDS; the ISIN is on it because one issuer can pay
    twice in a day."""
    rows = open_.sort_values(["due_date", "issuer", "account", "isin"])
    for s, name in _GROUPS:
        g = rows[rows["status"] == s]
        if g.empty:
            continue
        keys = [_key(r) for r in g.itertuples()]
        st.markdown(f"**{name}** · {plural(len(g), 'coupon')} · {fmt_inr(g['amount'].sum())}")
        master = f"cpn-all-{s}-{_round()}"
        if len(g) > 1:
            st.checkbox(f"Tick all {len(g)}, then untick any you do not see", key=master, on_change=_set_all,
                        args=(master, keys))
        for d, day in g.groupby("due_date", sort=True):
            past = int(day["days_past"].iloc[0])
            render_sub_header(f"{d:%d %b %Y} · {'today' if past == 0 else plural(past, 'day') + ' ago'} · "
                              f"{fmt_inr(day['amount'].sum())}")
            cols = st.columns(2, gap="small")
            for i, r in enumerate(day.itertuples()):
                with cols[i % 2]:
                    st.checkbox(f"**{fmt_inr(r.amount)}** ({fmt_inr(after_tds(r.amount))} after TDS) · {r.issuer} · "
                                f"{r.account} · {r.isin}", key=_key(r), on_change=_follow, args=(master, keys))
    with st.container(key="cpn-bar"):
        _act([r for r in rows.itertuples() if st.session_state.get(_key(r))])


def _act(hit: list) -> None:
    """What the ticked coupons add up to, and the two things that can be said of them."""
    gross = sum(r.amount for r in hit)
    accts = sorted({r.account for r in hit})
    credit = tds = when = None
    said = st.session_state.pop("cpn_said", None)       # the rail under the command bar is out of sight from here
    if said:
        st.markdown(f"**{said[0]}** · {said[1]}")
    if not hit:
        if not said:
            render_note("Nothing ticked yet. Tick what your bank statement shows, then say what happened.")
    else:
        st.markdown(f"**{plural(len(hit), 'coupon')} ticked** · {fmt_inr(gross)} · "
                    f"{fmt_inr(sum(after_tds(r.amount) for r in hit))} after TDS · {', '.join(accts)}")
    if len(hit) == 1 and st.checkbox("It came at a different amount, or note the day it came",
                                     key=f"more-{_key(hit[0])}"):
        r = hit[0]
        c1, c2, c3 = st.columns(3, gap="small")
        with c1:
            credit = st.number_input("Bank Credit (optional)", min_value=0.0, format="%.2f", value=None,
                                     key=f"credit-{_key(r)}", help="What the bank statement shows. Leave empty when it is "
                                     "either of the two amounts on the line.")
        with c2:
            tds = st.number_input("TDS Deducted (optional)", min_value=0.0, format="%.2f", value=None, key=f"tds-{_key(r)}",
                                  help="Needed only when the credit is neither the whole coupon nor the coupon less "
                                       "10%. The tax report counts the credit plus this.")
        with c3:
            when = st.date_input("Credited On (optional)", format="DD/MM/YYYY", value=None, key=f"on-{_key(r)}",
                                 help="The day the money came, from the bank statement. Today's sign-off is recorded "
                                      "by itself.")
    elif len(hit) > 1:
        render_note("To note a different amount or the day the money came, tick that coupon alone.")
    c1, c2, _c3 = st.columns([1.4, 1, 1.6], gap="small")
    with c1:
        yes = st.button(f"Confirm {plural(len(hit), 'coupon')} received" if hit else "Confirm received", type="primary",
                        disabled=not hit, key="cpn-yes", width="stretch")
    back = bool(hit) and all(r.status == "missing" for r in hit)
    with c2:
        no = st.button("Put back to check" if back else "Did not come", disabled=not hit, key="cpn-no", width="stretch",
                       help="Not in the statement: the bond goes on the Watch List until the money comes.")
    if yes:
        _confirm(hit, credit, tds, when)
    elif no and back:
        unmark_missing([(r.bond_id, r.account, r.due_date) for r in hit])
        _saved(f"{plural(len(hit), 'coupon')} back among those to check.")
    elif no:
        early = [r for r in hit if r.status == "due"]
        if early:
            _refuse(f"{plural(len(early), 'ticked coupon')} fell due in the last {GRACE_DAYS} days and may still come. "
                    "Untick what is under Within " + f"{GRACE_DAYS} days.")
        mark_missing([(r.bond_id, r.account, r.due_date) for r in hit])
        _saved(f"{plural(len(hit), 'coupon')} marked as not received: {fmt_inr(gross)}. "
                    f"{'It stays' if len(hit) == 1 else 'They stay'} at the top of this page and on the Watch List "
                    "until the money comes.")


def _refuse(why: str) -> None:
    """Say why nothing was saved, and keep the ticks and what was typed."""
    set_notification(why, "error")
    st.session_state["cpn_said"] = ("Not saved", why)
    st.rerun()


def _saved(message: str) -> None:
    st.session_state["cpn_n"] = _round() + 1
    set_notification(message, "success")
    st.session_state["cpn_said"] = ("Saved", message)
    st.rerun()


def _confirm(hit, credit, tds, when) -> None:
    amounts = {_key(r): r.amount for r in hit}
    if len(hit) == 1:
        r = hit[0]
        wrong = credit_date_error(r.due_date, when)
        if wrong:
            _refuse(wrong)
        if credit is None and tds is not None:
            _refuse("Enter the bank credit as well as the TDS.")
        if credit is not None:
            if credit <= 0:
                _refuse("A credit of nothing is a coupon that did not come: use Did not come.")
            try:
                amounts[_key(r)] = gross_interest(r.amount, credit, tds)
            except ValueError:
                _refuse(f"{fmt_inr(credit)} is neither the coupon ({fmt_inr(r.amount)}) nor the coupon after 10% TDS "
                        f"({fmt_inr(after_tds(r.amount))}). Enter the TDS deducted, 0 if none, so that the interest in "
                        "the tax report is right.")
    done = confirm_coupons([(r.bond_id, r.account, r.due_date, amounts[_key(r)], when, credit) for r in hit])
    already = len(hit) - done
    _saved((f"{plural(done, 'coupon')} confirmed as received: {fmt_inr(sum(amounts.values()))} before TDS, signed off "
                 "today." if not already else f"{plural(done, 'coupon')} confirmed as received.")
           + (f" {already} had been confirmed meanwhile and {'was' if already == 1 else 'were'} left alone."
              if already else ""))


def render_coupons_page() -> None:
    """Operations · Coupons — confirm the coupons that arrived; see the ones that are late."""
    since = tracking_from()
    title = "Coupons — Did the Interest Arrive?"
    if since is None:
        render_section_header(title, "Interest is projected from each bond's terms. Choose a date to start "
                              "tracking from, and every projected coupon from then on waits for your confirmation "
                              f"— one still unconfirmed {GRACE_DAYS} days after its date is flagged as late.",
                              icon="check-circle", accent="emerald")
        _tracking_form(None)
        render_empty_state("Coupon tracking is off", "Save a tracking date above to start.", eyebrow="Coupons")
        return

    cs = coupon_status()
    if cs.empty:
        first = _next_coupon("All", since)
        render_section_header(title, (f"Tracking starts on {since:%d %b %Y}." if since > date.today() else
                                      f"No coupon has fallen due since {since:%d %b %Y}.") + first +
                              f" Each coupon waits here for your confirmation from its date on; one unconfirmed "
                              f"{GRACE_DAYS} days after its date is late.", icon="check-circle", accent="emerald")
        _tracking(since)
        return
    # One account's coupons — the ones its bank statement shows (3.9.9). The choice is every account with a
    # coupon since tracking began, so one that has sold out is still there while its coupons are open.
    options = ["All"] + sorted(cs["account"].unique())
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
    gone, late, due, done = (cs[cs["status"] == s] for s in ("missing", "late", "due", "received"))
    wait = cs[cs["status"].isin(["late", "due"])]
    answer = (f"{'All accounts' if acct == 'All' else acct}, since {since:%d %b %Y}: {plural(len(cs), 'coupon')} fell "
              f"due, {fmt_inr(cs['amount'].sum())}. {len(done)} received, {len(wait)} to check"
              + (f", {len(gone)} not received." if len(gone) else "."))
    with head:
        render_section_header(title, answer, icon="check-circle", accent="emerald")
    render_kpi_strip([
        {"label": "Fell due", "value": fmt_inr(cs["amount"].sum()),
         "subtext": plural(len(cs), "coupon"), "color_class": "neutral",
         "tooltip": "Every coupon the terms and the units held say was due since tracking began, before TDS."},
        {"label": "Not received", "value": fmt_inr(gone["amount"].sum()),
         "subtext": plural(len(gone), "coupon"), "color_class": "danger" if len(gone) else "success",
         "tooltip": "Coupons you looked for and did not find."},
        {"label": "To check", "value": fmt_inr(wait["amount"].sum()),
         "subtext": f"{plural(len(wait), 'coupon')}, {len(late)} past {GRACE_DAYS} days",
         "color_class": "warning" if len(late) else "neutral",
         "tooltip": f"Coupons nobody has checked yet. A payment can take up to {GRACE_DAYS} days to show."},
        {"label": "Received", "value": fmt_inr(done["received_amount"].sum()),
         "subtext": plural(len(done), "coupon"), "color_class": "success",
         "tooltip": "Interest you confirmed as received, before TDS."},
    ], max_cols=4, key="coupon-kpis")

    open_ = cs[cs["status"] != "received"]
    render_section_header("To Confirm", "Tick, then say what happened. "
                          + ("Choose one account above to work beside its bank statement. " if acct == "All" and
                             open_["account"].nunique() > 1 else "")
                          + "Your sign-off is dated today by itself; it is not the day the money came.",
                          icon="activity", accent="amber")
    if open_.empty:
        render_note(f"Every coupon that fell due is confirmed.{_next_coupon(acct, since)}")
    else:
        _tick_list(open_)
    _received(done, unmatched_receipts(flt=acct), who)
    _tracking(since)


def _received(done, lost, who: str) -> None:
    """What is confirmed, and the way back: a whole save at once, or one coupon."""
    if done.empty and lost.empty:
        return
    odd = int((~(done["received_amount"] - done["amount"]).abs().le(1.0)).sum()) if len(done) else 0
    render_section_header("Confirmed", "The coupons confirmed as received, newest first, before TDS."
                          + (f" {odd} differ{'s' if odd == 1 else ''} from the projection." if odd else "")
                          + " Confirmed on is your sign-off; Credited on is the day the money came, where you noted it.",
                          icon="check-circle", accent="emerald")
    if len(done):
        recent = done.sort_values("due_date", ascending=False)
        view = recent.assign(diff=recent["received_amount"] - recent["amount"],
                             on=[f"{d:%d %b %Y}" if d else "—" for d in recent["received_date"]],
                             signed=[_signed_off(r) for _, r in recent.iterrows()])
        _table(view, _DONE_COLS, "coupons-done", f"{plural(len(recent), 'coupon')}{who} · "
                                                 f"{fmt_inr(recent['received_amount'].sum())} received")
    else:
        recent = done
    if len(lost):
        lost = lost.rename(columns={"amount": "received_amount"})
        lost = lost.assign(signed=[_signed_off(r) for _, r in lost.iterrows()])
        render_sub_header("Confirmed, but no longer in the projection")
        _table(lost, _LOST_COLS, "coupons-lost", plural(len(lost), "confirmation") + who)
        render_note("The purchase or the terms behind these changed after they were confirmed. Check the ledger, or "
                    "remove the confirmation below.")
    cols = ["receipt_id", "due_date", "issuer", "isin", "account", "received_amount", "confirmed_at"]
    every = pd.concat([f[cols] for f in (recent, lost) if len(f)], ignore_index=True)
    undo = {}
    for stamp, g in sorted(every.dropna(subset=["confirmed_at"]).groupby("confirmed_at"), reverse=True):
        if len(g) > 1:
            undo[f"All {len(g)} confirmed on {_ist(stamp):%d %b %Y at %H:%M:%S} | "
                 f"{fmt_inr(g['received_amount'].sum())}{who}"] = list(g["receipt_id"])
    undo.update({_label(r): [r["receipt_id"]] for _, r in every.iterrows()})
    with st.form("undo_coupon"):
        c1, c2 = st.columns([3, 1], gap="small", vertical_alignment="bottom")
        with c1:
            u = st.selectbox("Undo a Confirmation", list(undo), index=None,
                             placeholder="Choose one coupon, or everything saved together…")
        with c2:
            if st.form_submit_button("Remove confirmation"):
                if u is None:
                    form_error("Choose the confirmation to remove.")
                    st.stop()
                unconfirm(undo[u])
                set_notification(f"{plural(len(undo[u]), 'confirmation')} removed.", "success")
                st.rerun()


def _tracking(since) -> None:
    render_section_header("Tracking Date", f"Coupons due from {since:%d %b %Y} on are checked here; earlier ones are "
                          "left alone.", icon="activity")
    _tracking_form(since)


def _next_coupon(acct: str, since: date) -> str:
    """" The next is …" — the first projected coupon from today and not before tracking starts, so an empty list still says when (3.14.0)."""
    try:
        from ui.book import coming_cashflows
        cdf = coming_cashflows(acct)[0]
        cdf = cdf[(cdf["coupon"] > 0.005) & (pd.to_datetime(cdf["date"]).dt.date >= since)] if not cdf.empty else cdf
        if cdf.empty:
            return ""
        r = cdf.sort_values("date").iloc[0]
        return f" The next is {r['issuer']} ({r['account']}) on {r['date']:%d %b %Y}, {fmt_inr(r['coupon'])}."
    except Exception:  # noqa: BLE001 — the sentence is a convenience
        return ""
