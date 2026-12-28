"""
Nivesa — Operations · Import Statement: check the book against a platform's cashflow statement.

The user picks the account the statement belongs to and uploads it (the platform's "Cashflow View All"
export, or a GoldenPi per-ISIN cashflow). Each payment is laid beside the book (core.statements) and
nothing is written until Apply: the past coupons it lists are confirmed when the user has seen the money (core.coupons), and a bond whose
future repayments differ from its schedule gets the statement's schedule (core.schedule, checked against
the bond's terms first). Repayments the ledger is missing are listed, to record under Record Transaction.
The file is read in memory and never stored; only payment rows are read from it.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from core.config import ACCOUNTS
from core.coupons import confirm_coupons
from core.db import db_query
from core.formatting import fmt_inr
from core.schedule import check, replace_schedule
from core.statements import parse_statement, reconcile, statement_schedules, statement_owner
from ui import usage
from ui.components import render_empty_state, render_kpi_strip, render_note, render_section_header, render_table_panel
from ui.notices import form_error, form_warning, set_notification
from ui.pages._analytics import plural
from ui.pages._forms import form_foot, form_panel

#: How each status reads, and whether it needs the user (shown first).
_STATUS = {"to confirm": ("Coupon to confirm", 1), "confirmed": ("Coupon already confirmed", 4),
           "unmatched": ("Coupon not projected", 0), "recorded": ("Repayment recorded", 4),
           "not recorded": ("Repayment not recorded", 0), "in schedule": ("Matches schedule", 5),
           "schedule differs": ("Schedule differs", 1), "future": ("Future coupon", 6),
           "unknown": ("ISIN not in the book", 0), "before tracking": ("Before coupon tracking", 6)}

_COLS = (
    ("date", "Date", lambda v: f"{v:%d %b %Y}"),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("amount", "Amount", fmt_inr),
    ("kind", "Payment", lambda v: "Interest" if v == "interest" else "Principal"),
    ("label", "Status", None),
    ("note", "Check", None),
)


def render_import_page() -> None:
    """Operations · Import Statement — reconcile a platform statement and apply what it confirms."""
    render_section_header(
        "Import Statement",
        "Upload a platform's cashflow statement for one account. Every payment in it is checked against the "
        "book — coupons against the projection, repayments against the ledger, future repayments against "
        "each bond's schedule — and nothing changes until you apply it.", icon="download", accent="cobalt")
    strip = st.container(key="filterbar")
    with strip:
        c1, c2 = st.columns([1, 3], gap="small")
        with c1:
            acct = st.selectbox("Account", ACCOUNTS, index=None, placeholder="Whose statement?", key="imp_acct",
                                help="Whose holdings the file lists. Coupons are confirmed for this account only.")
        with c2:
            up = st.file_uploader("Statement File", type=["xlsx", "xls", "csv"],
                                  help="The platform's Cashflow View All export, or a GoldenPi cashflow CSV.")
    if acct is None or up is None:
        with strip:
            render_note("Choose the account and the file. The file is read here and not kept.")
        return
    try:
        rows = parse_statement(up.getvalue(), up.name)
    except ValueError as e:
        with strip:
            form_error(f"The file is not a statement the app knows: {e}.", "Not read")
        return
    if rows.empty:
        with strip:
            form_error("The statement holds no payment rows.", "Not read")
        return
    if (whose := statement_owner(rows, acct)):
        with strip:
            form_warning(f"The bonds and units in this file fit {whose}, not {acct}. Check the account before applying anything.")
    rec = reconcile(rows, acct)
    usage.event("source", "ok", "statement read", once=True, rows=len(rows))
    render_import_preview(rec, acct)


def render_import_preview(rec: pd.DataFrame, acct: str) -> None:
    counts = rec["status"].value_counts().to_dict()
    to_confirm = rec[rec["status"] == "to confirm"]
    plans = statement_schedules(rec)
    attention = sum(counts.get(s, 0) for s in ("unmatched", "not recorded", "unknown"))
    render_kpi_strip([
        {"label": "Payments", "value": str(len(rec)), "subtext": f"{rec['isin'].nunique()} ISINs · {acct}",
         "color_class": "neutral", "tooltip": "Payments listed in the file, past and to come."},
        {"label": "Coupons to Confirm", "value": str(len(to_confirm)),
         "subtext": fmt_inr(to_confirm["amount"].sum()), "color_class": "success" if len(to_confirm) else "neutral",
         "tooltip": "Past coupons in the file that the ledger also expects and that are not confirmed yet."},
        {"label": "Schedules to Update", "value": str(len(plans)), "subtext": "future repayments differ",
         "color_class": "warning" if plans else "neutral",
         "tooltip": "Bonds whose repayments to come are not the same in the file as in the schedule kept here."},
        {"label": "Need a Look", "value": str(attention),
         "subtext": "unmatched · unrecorded · unknown", "color_class": "danger" if attention else "success",
         "tooltip": "Coupons the ledger does not expect, repayments not recorded, and bonds not in the ledger."},
    ], max_cols=4, key="import-kpis")

    view = rec.assign(label=[_STATUS[s][0] for s in rec["status"]], rank=[_STATUS[s][1] for s in rec["status"]])
    render_section_header("Row by Row", "Each payment in the file beside what the book says of it; what needs you first.",
                          icon="list", accent="cobalt")
    with st.container(key="filterbar-import"):
        show_all = st.checkbox("Show future coupons and rows that already match", key="imp_all")
    if not show_all:
        view = view[view["rank"] <= 1]
    view = view.sort_values(["rank", "date"])
    if view.empty:
        render_empty_state("Nothing needs you", "Every row matches the book, or is still to come.", eyebrow="Import Statement")
    else:
        render_table_panel(view[[c for c, _h, _f in _COLS]].reset_index(drop=True), "import-preview",
                           context=f"{acct} · {plural(len(view), 'row')}" + ("" if show_all else " needing you"),
                           label_col="issuer", col_labels={c: h for c, h, _f in _COLS},
                           col_format={c: f for c, _h, f in _COLS if f is not None})

    if to_confirm.empty and not plans:
        return
    names = db_query("SELECT bond_id, issuer, isin, maturity_date, face_value FROM securities").set_index("bond_id")
    meta = db_query("SELECT bond_id, issue_date FROM security_metadata").set_index("bond_id")["issue_date"]
    off = int(to_confirm["note"].str.contains("differs").sum())
    render_section_header("Apply", "Tick what the book should take from the file. The file lists what fell due, not what was "
                          "paid: confirm coupons only after seeing the money in the bank.", icon="check-circle",
                          accent="emerald")
    with form_panel("import", f"{acct} · nothing changes until you press Apply"), st.form("apply_import"):
        do_c = not to_confirm.empty and st.checkbox(
            f"Confirm {plural(len(to_confirm), 'coupon')} · {fmt_inr(to_confirm['amount'].sum())} as received, at the "
            "file's amounts" + (f" ({off} differ from the projection)" if off else ""), value=False)
        # 4.2.0: a box for each bond; one box had replaced them all together
        do_s = [b for b in plans if st.checkbox(f"Replace the schedule of {names.loc[b, 'issuer']} · {names.loc[b, 'isin']} "
                                                "with the file's future repayments, for every account",
                                                value=False, key=f"imp-sched-{b}")]
        with form_foot("import"):
            go = st.form_submit_button("Apply", type="primary")
        if go:
            done, left = [], []
            if do_c and not to_confirm.empty:
                n = confirm_coupons([(r["bond_id"], acct, r["due_date"], r["amount"], None)
                                     for _, r in to_confirm.iterrows()], source="statement")
                done.append(f"{plural(n, 'coupon')} confirmed")
            if do_s:
                for bid, sched in ((b, plans[b]) for b in do_s):
                    s = names.loc[bid]
                    issue = pd.to_datetime(meta.get(bid)).date() if pd.notna(meta.get(bid)) else None
                    errors, _w = check(sched, face=float(s["face_value"]), issue=issue,
                                       maturity=pd.to_datetime(s["maturity_date"]).date(), today=date.today())
                    if errors:
                        left.append(f"{s['issuer']} {s['isin']}: " + "; ".join(errors))
                        continue
                    replace_schedule(bid, sched, source="statement",
                                     notes=f"from the {acct} statement, {date.today():%d %b %Y}")
                    done.append(f"{s['issuer']} schedule replaced")
            if not (do_c and len(to_confirm)) and not do_s:
                form_error("Nothing is ticked.", "Not applied")
            if left:            # with something else applied the page is drawn again, and this was lost (4.13.2)
                why = "The schedule was not replaced. " + ". ".join(left) + "."
                set_notification(why, "error", title="Not applied") if done else form_error(why, "Not applied")
            if done:
                set_notification("Statement applied: " + "; ".join(done) + ".", "success", "statement applied")
                st.rerun()
