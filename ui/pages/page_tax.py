"""
Nivesa — Analytics · Tax Report: one financial year, per account, for the return. An Account choice
(3.9.0) narrows every figure, table and the download to one account — one taxpayer.

Interest by coupon date (confirmed amounts where confirmed, computed where not, projected for the rest of
the year), TDS estimated at 10%, the interest paid to sellers on the year's purchases, and the gains the
ledger realized, by holding period. Every figure comes from ``core.tax``; the download carries each
table as a sheet. Form 26AS / AIS is the record; this is the book's own count.
"""

from __future__ import annotations

import html
import io
from datetime import date

import pandas as pd
import streamlit as st

from core.formatting import fmt_inr
from core.tax import TDS_RATE, fy_bounds, fy_choices, fy_label, fy_start
from ui import usage
from ui.book import load_book, tax_year
from ui.components import render_empty_state, render_kpi_strip, render_section_header, render_sub_header, render_table_panel
from ui.pages._analytics import plural, remember, remembered

_ACCT_COLS = (
    ("account", "Account", None),
    ("interest", "Interest in the year", fmt_inr),
    ("interest_to_date", "Interest to date", fmt_inr),
    ("interest_to_come", "Still to come", lambda v: fmt_inr(v) if v > 0.005 else "—"),
    ("tds", f"TDS {TDS_RATE:.0%} (est.)", fmt_inr),
    ("after_tds", "After TDS", fmt_inr),
    ("short_term", "Short-term gains", lambda v: fmt_inr(v) if abs(v) > 0.005 else "—"),
    ("long_term", "Long-term gains", lambda v: fmt_inr(v) if abs(v) > 0.005 else "—"),
    ("unlisted", "Unlisted gains", lambda v: fmt_inr(v) if abs(v) > 0.005 else "—"),
    ("accrued_paid", "Accrued paid on buys", lambda v: fmt_inr(v) if abs(v) > 0.005 else "—"),
)
_INT_COLS = (
    ("account", "Account", None),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("amount", "Interest", fmt_inr),
    ("coupons", "Coupons", lambda v: f"{int(v)}"),
    ("projected", "Of which to come", lambda v: f"{int(v)}" if v else "—"),
)
_GAIN_COLS = (
    ("date", "Date", lambda v: f"{v:%d %b %Y}"),
    ("account", "Account", None),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("gain", "Gain", fmt_inr),
    ("term", "Term", None),
    ("proceeds", "Proceeds", fmt_inr),
    ("cost", "Cost", fmt_inr),
    ("kind", "Event", None),
    ("bought", "Bought", lambda v: f"{v:%d %b %Y}"),
    ("held_days", "Days held", lambda v: f"{int(v)}"),
)
_ACC_COLS = (
    ("date", "Bought", lambda v: f"{v:%d %b %Y}"),
    ("account", "Account", None),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("accrued", "Accrued paid", fmt_inr),
    ("basis", "Taken from", None),
)


def _table(frame, cols, key, context, label, **kw) -> None:
    render_table_panel(frame[[c for c, _h, _f in cols]].reset_index(drop=True), key, context=context,
                       label_col=label, col_labels={c: h for c, h, _f in cols},
                       col_format={c: f for c, _h, f in cols if f is not None}, **kw)


def _xlsx(fy: str, parts: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, cols, frame in (("By account", _ACCT_COLS, parts["by_account"]),
                                  ("Interest by security", _INT_COLS, parts["interest"]),
                                  ("Accrued paid", _ACC_COLS, parts["accrued"]),
                                  ("Realized gains", _GAIN_COLS, parts["gains"])):
            out = frame[[c for c, _h, _f in cols]].rename(columns={c: h for c, h, _f in cols})
            out.to_excel(xw, sheet_name=name, index=False)
    return buf.getvalue()


def render_tax_page() -> None:
    """Analytics · Tax Report — a financial year's interest and gains, per account."""
    choices = fy_choices()
    head = st.container()   # 3.14.0: the title and its answer above the year and account they depend on
    with st.container(key="filterbar"):
        c1, c2, c3 = st.columns([1, 1, 2], gap="small", vertical_alignment="bottom")
        with c1:
            start = st.selectbox("Financial Year", choices, format_func=fy_label, key="tax_fy", help="April to March.",
                                 index=choices.index(fy_start(date.today())) if fy_start(date.today()) in choices else 0)
        lo, hi = fy_bounds(start)
        df, _t = load_book()
        parts = tax_year(start)
        # Each account is its own taxpayer: one account's year is what goes to its return. The choice is every
        # account with anything in the year — interest, a purchase or a realized gain — so one that sold all
        # its bonds during the year is still offered (the other pages offer accounts holding a position today).
        options = ["All"] + list(parts["by_account"]["account"])
        remembered("tax_acct", options)
        with c2:
            acct = st.selectbox("Account", options, key="tax_acct", on_change=remember, args=("tax_acct",),
                                help="Each account files its own return: choose one for its year alone, or All.")
    if acct != "All":
        parts = {k: v[v["account"] == acct].reset_index(drop=True) for k, v in parts.items()}
    by = parts["by_account"]
    label = fy_label(start)
    who = "" if acct == "All" else f" · {acct}"
    gains = parts["gains"]
    tot_int = by["interest"].sum() if not by.empty else 0.0
    to_come = by["interest_to_come"].sum() if not by.empty else 0.0
    open_year = hi > date.today()
    gone = by["not_received"].sum() if not by.empty else 0.0
    with head:
        render_section_header(
            f"Tax Report — What Is Taxable in {label}?{who}",
            f"{lo:%d %b %Y} to {hi:%d %b %Y}. Interest {fmt_inr(tot_int)}"
            + (f", of which {fmt_inr(to_come)} is still to come" if open_year and to_come > 0.005 else "")
            + (f" and {fmt_inr(gone)} was due but not received" if gone > 0.005 else "")
            + f"; TDS at {TDS_RATE:.0%} would be {fmt_inr(tot_int * TDS_RATE)}; "
            + (f"{plural(len(gains), 'realized event')} net {fmt_inr(gains['gain'].sum())}." if not gains.empty
               else "no gain or loss realized."),
            icon="briefcase", accent="violet")
    render_kpi_strip([
        {"label": "Interest", "value": fmt_inr(tot_int), "subtext": "to date + still to come" if open_year
         else "the year", "color_class": "neutral",
         "tooltip": "Coupons dated in the year, before TDS: the amount confirmed under Operations · Coupons, else what the bonds held "
                    "should have paid. In a year not yet over, those still to come are included."},
        {"label": f"TDS {TDS_RATE:.0%} (est.)", "value": fmt_inr(tot_int * TDS_RATE), "subtext": "check Form 26AS / AIS",
         "color_class": "neutral", "tooltip": "An estimate, 10% of the interest. What was really deducted is in Form 26AS."},
        {"label": "Accrued Paid on Buys", "value": fmt_inr(by["accrued_paid"].sum() if not by.empty else 0),
         "subtext": "interest paid to sellers", "color_class": "neutral",
         "tooltip": "Interest paid to sellers on the year's purchases: the contract note's figure, or worked out if it was not entered. It "
                    "is commonly set against the interest received; ask your adviser."},
        {"label": "Realized Gains", "value": fmt_inr(gains["gain"].sum() if not gains.empty else 0),
         "subtext": plural(len(gains), "event"), "color_class": "success" if gains.empty or gains["gain"].sum() >= 0
         else "danger", "tooltip": "Sales, counting the bonds bought first as sold first, as the return asks; repayments beyond cost; and the "
                                   "loss where a bond repaid less than it cost."},
    ], max_cols=4, key="tax-kpis")
    if by.empty:
        render_empty_state(f"Nothing in {label}", "No interest, purchase or gain falls in the year.", eyebrow="Tax")
        return
    # 4.3.0: on the strip that chooses the year and the account, as the file holds that choice's every table
    stem = label.replace(' ', '_') + ("" if acct == "All" else f"_{acct}")
    with c3:
        st.download_button(f"Download {label}{who} (Excel)", usage.file("tax year as Excel", lambda: _xlsx(label, parts)), f"nivesa_{stem}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="tax-xlsx",
                           on_click="ignore", help="Every table on this page, for the year and the account chosen.")
    render_sub_header("By account")
    _table(by, _ACCT_COLS, "tax-accounts", f"{label}{who} · {plural(len(by), 'account')}", "account",
           footer=html.escape("Interest is the book's count by coupon date, not the bank's: confirm coupons under "
                              "Operations · Coupons to use the amounts received. One marked as not received "
                              "still counts here, as interest due in the year; ask your adviser whether to leave it out. Gains: the bonds bought first count as "
                              "sold first (Positions shows gains on average cost); listed bonds held over 12 months are long-term; gains on unlisted bonds are taxed as income."))
    render_sub_header("Interest by security")
    _table(parts["interest"], _INT_COLS, "tax-interest", f"{label}{who} · {plural(len(parts['interest']), 'holding')}",
           "issuer")
    render_sub_header("Accrued interest paid on purchases")
    acc = parts["accrued"]
    if acc.empty:
        render_empty_state("No purchases", f"Nothing was bought in {label}.")
    else:
        _table(acc, _ACC_COLS, "tax-accrued", f"{label}{who} · {plural(len(acc), 'purchase')}", "issuer")
    render_sub_header("Realized gains")
    if gains.empty:
        render_empty_state("No realized gains", f"No sale or redemption realized a gain or loss in {label}.")
    else:
        _table(gains, _GAIN_COLS, "tax-gains", f"{label}{who} · {plural(len(gains), 'event')}", "issuer",
               sign_color_cols={"gain"})
