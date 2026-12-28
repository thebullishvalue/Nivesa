"""
Nivesa — the redemption schedule in the Operations pages.

  · ``render_schedule_editor`` (Edit Security): the bond's contractual instalments — what it pays back,
    when, per bond — with what has been paid, what is due and not recorded, and what is to come; entered
    as lines (``date, ₹ per bond``) or filled as N equal instalments, checked against the bond's terms.
  · ``render_due_repayments`` (Record Transaction): every scheduled instalment whose date has passed
    with no repayment recorded for an account that held the bond then — ticked against the bank statement
    and recorded together (4.2.0).
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date

import pandas as pd
import streamlit as st

from core import schedule as sch
from core.db import _connect
from core.formatting import fmt_inr
from ui.components import plural, render_section_header, render_table_panel
from ui.notices import database_said, form_error, form_warning, set_notification
from ui.pages._forms import form_foot, form_panel
from ui.pages._ticks import tick_table, tick_total

_EVERY = {"Monthly": 1, "Quarterly": 3, "Semi-Annual": 6, "Annual": 12}   # the coupon frequencies' words


def render_schedule_editor(bid: str, sec, meta) -> None:
    face = sch.original_face(bid)
    maturity = pd.to_datetime(sec["maturity_date"]).date()
    issue = pd.to_datetime(meta["issue_date"]).date() if meta is not None and pd.notna(meta["issue_date"]) else None
    cur = sch.schedule_frame(bid)
    due = sch.due_unrecorded()
    due = due[due["bond_id"] == bid] if not due.empty else due

    if not cur.empty:
        today = date.today()
        due_dates = set(due["due_date"]) if not due.empty else set()
        view = pd.DataFrame({
            "due": pd.to_datetime(cur["due_date"]),
            "per_bond": cur["principal_per_unit"],
            "share": cur["principal_per_unit"] / face if face else 0.0,
            "status": [("Due, not recorded" if pd.to_datetime(d).date() in due_dates else
                        ("Recorded" if pd.to_datetime(d).date() <= today else "To come")) for d in cur["due_date"]],
        })
        total = float(cur["principal_per_unit"].sum())
        render_table_panel(
            view, "schedule", context=f"REDEMPTION SCHEDULE · {plural(len(view), 'instalment')} · {fmt_inr(total)} of {fmt_inr(face)} "
                                      f"per bond · {cur['source'].iloc[0] or 'entered'}",
            max_height=360, label_col="due",
            col_labels={"due": "Due", "per_bond": "Per bond", "share": "Of face", "status": "Status"},
            col_format={"per_bond": fmt_inr, "share": lambda v: f"{v:.2%}"},
        )

    # 3.15.7: the fields are this bond's own. One key for every bond kept the last bond's instalments and
    # interest day on screen when another was chosen, and Save wrote them onto it.
    k = f"sched-{bid}"
    with form_panel("schedule", "Payment terms · when interest and principal are paid"), st.form("schedule_form"):
        day = interest_day_field(k, sch.coupon_days().get(bid))
        lines = "\n".join(f"{pd.to_datetime(r['due_date']):%Y-%m-%d}, {r['principal_per_unit']:.2f}"
                          for _, r in cur.iterrows())
        fields = schedule_fields(k, lines=lines,
                                 source=cur["source"].iloc[0] if not cur.empty and cur["source"].iloc[0] else "")
        with form_foot("schedule", "" if not cur.empty else
                       f"No schedule yet: the whole face, {fmt_inr(face)} per bond at issue, counts as repaid at maturity, "
                       "or on the pattern of the repayments recorded."):
            saved = st.form_submit_button("Save payment terms", type="primary")

        if not saved:
            return
        try:
            rows = schedule_rows(fields, face)
        except ValueError as e:
            form_error(f"The instalments: {e}.")
            st.stop()
        errors, warnings = sch.check(rows, face=float(sec["face_value"]), issue=issue, maturity=maturity)
        if errors:
            form_error("The repayment schedule: " + "; ".join(errors) + ".")
            st.stop()
        for w in warnings:
            form_warning(w[0].upper() + w[1:] + ".")
        try:                # the day and the schedule together, or neither (4.7.2)
            with closing(_connect()) as conn, conn:
                sch.set_coupon_day(bid, day, conn)
                sch.replace_schedule(bid, rows, source=fields["source"] or "entered", conn=conn)
        except sqlite3.Error as e:
            form_error(database_said(e))
            st.stop()
        what = plural(len(rows), "instalment") if rows else "repays at maturity"
        set_notification(f"Payment terms saved for **{sec['issuer']}**: {what}.", "success", "payment terms")
        st.rerun()


#: "Interest paid on": the maturity date's day (stored as none), a day of the month, or the month's last day.
INTEREST_DAYS = ["Maturity date's day"] + [f"{d}{'st' if d in (1, 21) else 'nd' if d in (2, 22) else 'rd' if d in (3, 23) else 'th'} of the month"
                                           for d in range(1, 31)] + ["Last day of the month"]


def interest_day_field(key: str, current: "int | None" = None) -> "int | None":
    """The bond's interest day, drawn inside the caller's form; None = the maturity date's day."""
    idx = 0 if current is None else (31 if int(current) >= 31 else int(current))
    pick = st.selectbox("Interest paid on", INTEREST_DAYS, key=f"{key}_day",
                        **({} if f"{key}_day" in st.session_state else {"index": idx}),
                        help="The day of the month the bond pays its interest. Most pay on the maturity date's day; many pay on the 1st or the last "
                             "day of the month, with a shorter last payment at maturity.")
    i = INTEREST_DAYS.index(pick)
    return None if i == 0 else i


def schedule_fields(key: str, *, lines: str = "", source: str = "") -> dict:
    """The schedule inputs, drawn inside the caller's form (Add Security and Edit Security share them):
    instalment lines, the equal-instalments fill, and the source. Returns their values."""
    seeded = lambda k, v: {} if k in st.session_state else {"value": v}  # noqa: E731 — set by a lookup (3.12.0)
    text = st.text_area("One instalment per line: date, ₹ per bond", height=140, **seeded(f"{key}_lines", lines),
                        key=f"{key}_lines", placeholder="2027-03-27, 2500\n2027-06-27, 2500",
                        help="Leave empty for a bond that repays everything at maturity. One line for each date, as 27-06-2027 or 2027-06-27, "
                             "then the rupees repaid on one bond. What is still to come cannot add up to more than today's face; "
                             "any rest is repaid at maturity.")
    q1, q2, q3, q4 = st.columns(4, gap="small")
    with q1:
        quick = st.checkbox("Fill equal instalments instead", key=f"{key}_quick",
                            help="Splits the face at issue into equal parts from the first date, in place of the lines above.")
    with q2:
        first = st.date_input("First instalment", format="DD/MM/YYYY", value=None, key=f"{key}_first")
    with q3:
        every = st.selectbox("Every", list(_EVERY), index=1, key=f"{key}_every")
    with q4:
        count = st.number_input("Instalments", min_value=1, max_value=120, value=4, step=1, key=f"{key}_count")
    src = st.text_input("Schedule source", **seeded(f"{key}_source", source), key=f"{key}_source",
                        placeholder="e.g. Key Information Document", help="Where the dates come from; it is shown with the schedule.")
    return {"text": text, "quick": quick, "first": first, "every": every, "count": int(count), "source": src.strip()}


def schedule_rows(fields: dict, face_at_issue: float) -> "list[tuple]":
    """The instalments the fields describe: N equal parts of ``face_at_issue`` from the first date, or the
    lines as typed (empty: no schedule). Raises ValueError with what to fix."""
    if fields["quick"]:
        if fields["first"] is None:
            raise ValueError("choose the date of the first one to fill equal instalments")
        return sch.equal_instalments(fields["first"], _EVERY[fields["every"]], fields["count"], face_at_issue)
    return sch.parse_lines(fields["text"])


def render_due_repayments() -> bool:
    """The scheduled repayments with no entry yet, to tick; whether there were any."""
    due = sch.due_unrecorded()
    if due.empty:
        return False
    render_section_header("Scheduled Repayments Not Recorded", "Past their scheduled date, with no repayment recorded for an account that held the bond then. Tick what "
                "your bank statement shows. Amounts are principal only: the credit may include the last interest, after TDS.", icon="activity", accent="amber")
    # 4.2.0: a box for each, none ticked. One click had recorded every one of them, seen in the bank or not.
    n = int(st.session_state.get("due_n", 0))
    rows = list(due.sort_values(["due_date", "issuer", "account"]).itertuples())
    today = date.today()

    def ago(r) -> str:
        k = (today - pd.to_datetime(r.due_date).date()).days
        return "Due today" if k == 0 else f"{k} day{'s' if k != 1 else ''} ago"

    def actions(hit: list) -> None:
        with st.container(horizontal=True, gap="small", vertical_alignment="center", horizontal_alignment="right"):
            if hit:
                tick_total(f"{len(hit)} repayment{'s' if len(hit) != 1 else ''} ticked",
                           f"{fmt_inr(sum(r.amount for r in hit))} · {', '.join(sorted({r.account for r in hit}))}")
            else:
                tick_total("Nothing ticked", "Each is recorded on its scheduled date, at its scheduled amount")
            go = st.button(f"Record {len(hit)} repayment{'s' if len(hit) != 1 else ''}" if hit else "Record repayments",
                           type="primary", key="due_record", disabled=not hit)
        if go:
            ok, msg = sch.record_due(due.loc[[r.Index for r in hit]])
            if ok:
                st.session_state["due_n"] = n + 1
                set_notification(f"Scheduled repayments: {msg}.", "success", "scheduled repayments recorded")
                st.rerun()
            form_error(msg, "Not recorded")

    tick_table("repayments", rows, turn=n, actions=actions,
               row_key=lambda r: f"due{n}-{r.bond_id}-{r.account}-{r.due_date}",
               context=f"Repayments · {len(rows)} not recorded · {fmt_inr(due['amount'].sum())} · oldest first",
               heads=("Issuer", "ISIN", "Account", "Bonds × each", "Principal", "Due", "Waiting"),
               cells=lambda r: (r.issuer, r.isin, r.account, f"{r.units:,.0f} × {fmt_inr(r.principal_per_unit)}",
                                fmt_inr(r.amount), f"{pd.to_datetime(r.due_date):%d %b %Y}", ago(r)))
    return True
