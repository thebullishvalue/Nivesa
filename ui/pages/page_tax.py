"""
Nivesa — Analytics · Tax Report: one financial year, per account, for the return.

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
from core.tax import TDS_RATE, fy_bounds, fy_choices, fy_label, fy_start, fy_summary
from ui.book import load_book
from ui.components import render_kpi_strip, render_note, render_section_header, render_sub_header, render_table_panel
from ui.pages._analytics import plural

_ACCT_COLS = (
    ("account", "Account", None),
    ("interest_to_date", "Interest to date", fmt_inr),
    ("interest_to_come", "Still to come", lambda v: fmt_inr(v) if v > 0.005 else "—"),
    ("interest", "Interest (year)", fmt_inr),
    ("tds", f"TDS {TDS_RATE:.0%} (est.)", fmt_inr),
    ("after_tds", "After TDS", fmt_inr),
    ("accrued_paid", "Accrued paid on buys", lambda v: fmt_inr(v) if abs(v) > 0.005 else "—"),
    ("short_term", "Short-term gains", lambda v: fmt_inr(v) if abs(v) > 0.005 else "—"),
    ("long_term", "Long-term gains", lambda v: fmt_inr(v) if abs(v) > 0.005 else "—"),
    ("unlisted", "Unlisted gains", lambda v: fmt_inr(v) if abs(v) > 0.005 else "—"),
)
_INT_COLS = (
    ("account", "Acct", None),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("coupons", "Coupons", lambda v: f"{int(v)}"),
    ("projected", "Of which projected", lambda v: f"{int(v)}" if v else "—"),
    ("amount", "Interest", fmt_inr),
)
_GAIN_COLS = (
    ("date", "Date", lambda v: f"{v:%d %b %Y}"),
    ("account", "Acct", None),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("kind", "Event", None),
    ("proceeds", "Proceeds", fmt_inr),
    ("cost", "Cost", fmt_inr),
    ("gain", "Gain", fmt_inr),
    ("held_days", "Days held", lambda v: f"{int(v)}"),
    ("term", "Term", None),
)
_ACC_COLS = (
    ("date", "Bought", lambda v: f"{v:%d %b %Y}"),
    ("account", "Acct", None),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("accrued", "Accrued paid", fmt_inr),
    ("basis", "From", None),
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
    with st.container(key="filterbar"):
        c1, _c2 = st.columns([1, 3], gap="small")
        with c1:
            start = st.selectbox("Financial Year", choices, format_func=fy_label, key="tax_fy",
                                 index=choices.index(fy_start(date.today())) if fy_start(date.today()) in choices else 0)
    lo, hi = fy_bounds(start)
    df, _t = load_book()
    parts = fy_summary(start, df)
    by = parts["by_account"]
    label = fy_label(start)
    gains = parts["gains"]
    tot_int = by["interest"].sum() if not by.empty else 0.0
    to_come = by["interest_to_come"].sum() if not by.empty else 0.0
    open_year = hi > date.today()
    render_section_header(
        f"Tax Report — {label}",
        f"{lo:%d %b %Y} to {hi:%d %b %Y}. Interest {fmt_inr(tot_int)}"
        + (f", of which {fmt_inr(to_come)} is still to come" if open_year and to_come > 0.005 else "")
        + f"; TDS at {TDS_RATE:.0%} would be {fmt_inr(tot_int * TDS_RATE)}; "
        + (f"{plural(len(gains), 'realized event')} net {fmt_inr(gains['gain'].sum())}." if not gains.empty
           else "no gain or loss realized."),
        icon="briefcase", accent="violet")
    render_kpi_strip([
        {"label": "Interest", "value": fmt_inr(tot_int), "subtext": "to date + still to come" if open_year
         else "the year", "color_class": "neutral",
         "tooltip": "Coupons dated in the year: confirmed amounts where confirmed, computed from the units held "
                    "where not, projected for the rest of an open year."},
        {"label": f"TDS {TDS_RATE:.0%} (est.)", "value": fmt_inr(tot_int * TDS_RATE), "subtext": "check Form 26AS / AIS",
         "color_class": "neutral", "tooltip": "An estimate at 10% of the gross; the deducted figure is in Form 26AS."},
        {"label": "Accrued Paid on Buys", "value": fmt_inr(by["accrued_paid"].sum() if not by.empty else 0),
         "subtext": "interest paid to sellers", "color_class": "neutral",
         "tooltip": "Broken-period interest paid on the year's purchases — the contract note's figure where "
                    "recorded, else computed. Commonly set against the interest received; ask your adviser."},
        {"label": "Realized Gains", "value": fmt_inr(gains["gain"].sum() if not gains.empty else 0),
         "subtext": plural(len(gains), "event"), "color_class": "success" if gains.empty or gains["gain"].sum() >= 0
         else "danger", "tooltip": "Sales against average cost, repayments beyond cost, and the cost left on a "
                                   "bond repaid in full."},
    ], max_cols=4, key="tax-kpis")
    if by.empty:
        render_note(f"Nothing in {label}.")
        return
    _table(by, _ACCT_COLS, "tax-accounts", f"{label} · {plural(len(by), 'account')}", "account",
           footer=html.escape("Interest is the book's count by coupon date, not the bank's: confirm coupons under "
                              "Operations → Coupons to use the amounts received. Gains: listed bonds held over "
                              "12 months are long-term; gains on unlisted bonds are taxed as income."))
    st.download_button(f"Download {label} (Excel)", _xlsx(label, parts), f"nivesa_{label.replace(' ', '_')}.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="tax-xlsx",
                       on_click="ignore")
    render_sub_header("Interest by security")
    _table(parts["interest"], _INT_COLS, "tax-interest", f"{label} · {plural(len(parts['interest']), 'holding')}",
           "issuer")
    render_sub_header("Realized gains")
    if gains.empty:
        render_note(f"No sale or redemption realized a gain or loss in {label}.")
    else:
        _table(gains, _GAIN_COLS, "tax-gains", f"{label} · {plural(len(gains), 'event')}", "issuer",
               sign_color_cols={"gain"})
    render_sub_header("Accrued interest paid on purchases")
    acc = parts["accrued"]
    if acc.empty:
        render_note(f"No purchase in {label}.")
    else:
        _table(acc, _ACC_COLS, "tax-accrued", f"{label} · {plural(len(acc), 'purchase')}", "issuer")
