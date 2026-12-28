"""
Nivesa — Analytics · Cashflows: what comes in, and when?

Reading order (Tattva's house grammar): ANSWER → ANCHOR → EVIDENCE → DETAIL.
  1. The answer for the whole book, with live numbers.
  2. The Account filter (2.8.0's "Filter by Account") — it sits ABOVE the KPI strip because, as in 2.8.0,
     the three cards (Coupons to Come · Principal to Come · Total to Come) are the chosen account's; the
     chart and the nearterm table below it follow the same choice.
  3. Month by Month — the projected monthly cashflows, coupon (emerald) stacked under principal (cyan).
     The window control in the panel header is a FORWARD horizon (3M/6M/1Y/2Y/ALL counted from this
     month, ``core.views.in_forward_window``); it slices the projection's months, it never re-projects.
  4. Near-term Cashflows — every payment in the next twelve months (``nearterm_cashflows``).
Every figure comes from ``core.views`` (``cashflow_projection``, ``cashflow_totals``,
``nearterm_cashflows``); nothing here computes.
"""

from __future__ import annotations

import html
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.formatting import fmt_inr, fmt_inr_short, chart_unit
from core.views import cashflows_ics
from core.views import (FORWARD_WINDOW_MONTHS, cashflow_totals, forward_window_end,
                        in_forward_window, is_empty_book, nearterm_cashflows)
from ui import usage
from ui.book import coming_cashflows, load_book, paid_cashflows
from ui.pages._forms import render_no_positions
from ui.components import WINDOWS, panel, render_chart_panel, render_empty_state, render_kpi_strip
from ui.components import render_section_header, render_table_panel
from ui.pages._analytics import account_filter, plural, scope_of
from ui.palette import UI_CHART_HEIGHT_LARGE
from ui.theme import chart_color, chart_layout, stack_totals, style_axes

TOOLTIPS = {
    "coupons": "Every coupon still to come to the chosen account, to each bond's last date, before TDS. A bond that repays in "
               "instalments pays interest only on what is left.",
    "principal": "Principal still to come back: on each bond's repayment schedule where it has one, else at maturity. Schedules are "
                 "entered under Records · Edit Security, Payment terms.",
    "total": "Coupons and principal together, before TDS, and the date of the last payment.",
}

WINDOW_HELP = "How far ahead the chart looks. The cards and the table on this page stay as they are."

#: How bonds that repay in instalments are projected (3.8.0: the 2.8.0 caveat said no schedule was stored).
AMORT_NOTE = ("Bonds that repay in instalments: principal on their stored repayment schedule, coupons on the "
              "declining balance. A bond with repayments recorded but no schedule is projected on the pattern of "
              "those repayments — an estimate until its schedule is entered under Records · Edit Security, Payment terms.")


#: The projection's payment types in the words the rest of the app uses (3.9.0: "Amortization" here,
#: "Principal Repayment" on the forms and "Principal" in the history for one thing).
_TYPE = {"Amortization": "Coupon + Principal", "Maturity + Coupon": "Coupon + Principal (maturity)"}


def cashflow_kpis(cdf) -> list[dict]:
    """2.8.0's three cashflow cards for a projection (the chosen account's), values exactly as printed,
    with the next-twelve-month share and the last payment beside them."""
    cpn, prin, tot = cashflow_totals(cdf)
    n_cpn, n_prin, _n_tot = cashflow_totals(nearterm_cashflows(cdf))
    last = cdf['date'].max()
    return [
        {"label": "Coupons to Come", "value": fmt_inr_short(cpn),
         "subtext": f"Next 12 months {fmt_inr_short(n_cpn)}", "color_class": "success",
         "tooltip": TOOLTIPS["coupons"]},
        {"label": "Principal to Come", "value": fmt_inr_short(prin),
         "subtext": f"Next 12 months {fmt_inr_short(n_prin)}", "color_class": "info",
         "tooltip": TOOLTIPS["principal"]},
        {"label": "Total to Come", "value": fmt_inr_short(tot),
         "subtext": f"Last payment {last:%d %b %Y}", "color_class": "neutral", "tooltip": TOOLTIPS["total"]},
    ]


def _answer(cdf_all) -> str:
    if cdf_all.empty:
        return "No bond held is projected to pay again."
    cpn, prin, tot = cashflow_totals(cdf_all)
    _c, _p, n_tot = cashflow_totals(nearterm_cashflows(cdf_all))
    return (f"{fmt_inr_short(tot)} is projected to come in across the book — {fmt_inr_short(cpn)} of coupons "
            f"and {fmt_inr_short(prin)} of principal — the last on {cdf_all['date'].max():%d %b %Y}; "
            f"{fmt_inr_short(n_tot)} of it lands in the next twelve months.")


def _past_due() -> str:
    """3.15.0: principal already due with nothing recorded is not in the projection (it looks forward); say so,
    so the totals are not read as everything the book is owed."""
    try:
        from core.schedule import due_unrecorded
        d = due_unrecorded()
    except Exception as e:  # noqa: BLE001
        usage.event("source", "failed", "repayments due", once=True, why=f"{type(e).__name__}: {e}", instead="no note of them")
        return ""
    if d.empty:
        return ""
    names = ", ".join(f"{r['issuer']} ({r['due_date']:%d %b %Y})" for _, r in
                      d.sort_values("due_date").drop_duplicates("bond_id").head(3).iterrows())
    return (f" Not in these figures: {fmt_inr_short(d['amount'].sum())} of principal already due with no repayment "
            f"recorded — {names}.")


def _window() -> str:
    tf = st.session_state.get("tf_selected")
    return tf if tf in WINDOWS else "6M"


#: Month names that stand side by side across a phone.
MAX_LABELS = 8


def _months_across(x) -> int:
    """Calendar months from the first bar to the last, both counted."""
    if not len(x):
        return 0
    return (x.max().year - x.min().year) * 12 + x.max().month - x.min().month + 1


def _label_months(first, last) -> list:
    """The months named under a window of more than a year: every third, sixth or twelfth from January, so that
    no more than ``MAX_LABELS`` stand in a row (4.9.5: 73 names were drawn over one another)."""
    months = pd.date_range(first, last, freq="MS")
    for step in (3, 6, 12, 24, 60):
        at = [m for m in months if ((m.year * 12 + m.month - 1) % step) == 0]
        if len(at) <= MAX_LABELS:
            break
    return at


def _monthly_figure(mcf):
    """Coupon (emerald) stacked under principal (cyan), one bar per calendar month, in ₹ lakh."""
    x = mcf['mo'].dt.to_timestamp()
    div, word = chart_unit((mcf["Coupon"] + mcf["Principal"]).max() if not mcf.empty else 0)
    fig = go.Figure()
    for col, name, hue in (("Coupon", "Coupons", "emerald"), ("Principal", "Principal", "cyan")):
        vals = mcf[col].tolist()
        fig.add_trace(go.Bar(
            x=x, y=[v / div for v in vals], name=name, marker_color=chart_color(hue), marker_line_width=0,
            xperiod="M1", xperiodalignment="middle",     # 4.3.0: over its month's name, not half a month before it
            customdata=[[fmt_inr(v)] for v in vals],
            hovertemplate=f"{name}: %{{customdata[0]}}<extra></extra>",
        ))
    if 0 < len(x) <= 6:      # 4.10.0: what the month brings in all, over its bar; a longer window has no room
        tot = (mcf["Coupon"] + mcf["Principal"]).tolist()
        stack_totals(fig, x, [v / div for v in tot], xperiod="M1", xperiodalignment="middle")
    fig.update_layout(**chart_layout(height=UI_CHART_HEIGHT_LARGE), barmode="stack", bargap=0.3,
                      legend_traceorder="normal")
    style_axes(fig, y_title=f"₹ {word} per month")
    # One tick per month under its bar (3.14.0: auto ticks fell mid-month and named a month twice).
    months = _months_across(x)
    fig.update_xaxes(type="date", hoverformat="%b %Y", tickformat="%b<br>%Y" if months <= MAX_LABELS else "%b %Y",
                     dtick="M1", ticklabelmode="period", autotickangles=[0, 90])
    if months > 12:
        at = _label_months(x.min(), x.max())
        fig.update_xaxes(tickmode="array", tickvals=[m + pd.Timedelta(days=14) for m in at],
                         ticktext=[m.strftime("%b<br>%Y" if m.month == 1 or m == at[0] else "%b") for m in at], ticklabelmode="instant")
    if len(x):                   # whole months, the first and the last included
        fig.update_xaxes(range=[x.min(), x.max() + pd.offsets.MonthBegin(1)])
    return fig


def _window_bounds(wm, n_months):
    """The window's first and last month: the window itself (this month on), not the first and last month that
    happens to carry a payment (3.14.0: a 6M window read FEB → MAY in December)."""
    if n_months:
        first = pd.Timestamp.today().to_period("M")
        return first, first + (n_months - 1)
    return wm['mo'].iloc[0], wm['mo'].iloc[-1]


def _window_context(scope: str, tf: str, wm, n_months=None) -> str:
    if wm.empty:
        return f"{scope} · {tf}"
    _d, word = chart_unit((wm["Coupon"] + wm["Principal"]).max())
    first, last = _window_bounds(wm, n_months)
    return f"{scope} · {tf} · {first.strftime('%b %Y')} → {last.strftime('%b %Y')} · ₹ {word} per month"


def render_cashflows_page() -> None:
    """Analytics · Cashflows — what comes in, and when?"""
    title = "Cashflows — What Comes In, and When?"
    df, _totals = load_book()
    if is_empty_book(df):
        render_section_header(title, icon="activity", accent="emerald")
        render_no_positions("Cashflows")
        return

    cdf_all, _mcf_all, _amort_all = coming_cashflows()
    render_section_header(title, _answer(cdf_all) + _past_due(), icon="activity", accent="emerald")
    acct = account_filter(df, "cf_acct",
                          help="Whose payments this page shows: the cards, the chart and the table.")
    scope = scope_of(acct)
    cdf, mcf, has_amort = cdf_all, _mcf_all, _amort_all
    if acct != "All":
        cdf, mcf, has_amort = coming_cashflows(acct)
    if cdf.empty:
        render_empty_state("Nothing more to come",
                           "No bond held in this account is projected to pay again.", eyebrow="Cashflows")
        return

    render_kpi_strip(cashflow_kpis(cdf), max_cols=3, key="cashflow-kpis")

    tf = _window()
    n_months = FORWARD_WINDOW_MONTHS.get(tf)
    horizon = (f"this month and the {n_months - 1} after it" if n_months else "every projected month")
    render_section_header(
        "Month by Month",
        f"Projected coupon and principal per calendar month, coupons beneath. The window looks forward from "
        f"today — it shows {horizon}; the cards above count every month to the last maturity.",
        icon="bar-chart", accent="emerald")
    wm = in_forward_window(mcf, tf)
    wc = in_forward_window(cdf, tf)
    ctx = _window_context(scope, tf, wm, n_months)
    foot = ""
    if not wc.empty:
        w_cpn, w_prin, w_tot = cashflow_totals(wc)
        foot = (f"In this window: {fmt_inr_short(w_cpn)} of coupons and {fmt_inr_short(w_prin)} of principal, "
                f"{fmt_inr_short(w_tot)} in all.")
        now = pd.Timestamp.today().to_period("M")
        if (wm["mo"] == now).any():      # 4.13.7: its bar leaves out what was due earlier in the month
            foot += f" {now.strftime('%b %Y')} counts only what is still to come."
    if has_amort:
        foot = f"{foot} {AMORT_NOTE}".strip()
    if wm.empty:
        end = forward_window_end(tf)
        with panel("cashflow-monthly", context=ctx, footer=html.escape(foot), window=WINDOW_HELP):
            render_empty_state("Nothing due in this window",
                               html.escape(f"No coupon or principal falls before {end.strftime('%b %Y')}; "
                                           f"widen the window."),
                               eyebrow="Cashflows")
    else:
        fig = _monthly_figure(wm)
        if n_months:   # the whole window on the axis, a month without a payment included
            lo, hi = _window_bounds(wm, n_months)
            fig.update_xaxes(range=[lo.to_timestamp(), (hi + 1).to_timestamp()])
        render_chart_panel(fig, "cashflow-monthly", context=ctx, footer=html.escape(foot),
                           window=WINDOW_HELP)

    n12 = nearterm_cashflows(cdf)
    past = paid_cashflows(acct, days=365)
    if n12.empty and past.empty:
        render_section_header("Near-term Cashflows", "Nothing is due in the next twelve months.", icon="activity",
                              accent="cyan")
        return
    n_cpn, n_prin, n_tot = cashflow_totals(n12) if not n12.empty else (0.0, 0.0, 0.0)
    p_tot = float(past["total"].sum() - past.loc[past["missing"], "coupon"].sum()) if not past.empty else 0.0
    if not past.empty:
        past = past.assign(type=[f"{_TYPE.get(t, t)}, not received" if m else t for t, m in zip(past["type"], past["missing"])])
    render_section_header(
        "Near-term Cashflows",
        f"Every payment due in the next twelve months, soonest first: {fmt_inr_short(n_tot)} — "
        f"{fmt_inr_short(n_cpn)} of coupons and {fmt_inr_short(n_prin)} of principal. Scroll up for the last "
        f"twelve months ({fmt_inr_short(p_tot)} received), dimmed above today.",
        icon="activity", accent="cyan")
    cols = ["date", "issuer", "isin", "account", "total", "coupon", "principal", "type"]
    view = pd.concat([past[cols], n12[cols]], ignore_index=True) if not past.empty else n12[cols].reset_index(drop=True)
    ics = cashflows_ics(cdf)
    render_table_panel(
        view, "cashflow-nearterm",
        actions=(lambda: st.download_button(
            "Add the projected payments to a calendar (.ics)", usage.file("payments as a calendar", ics),
            f"nivesa_cashflows{'' if acct == 'All' else '_' + acct.lower()}.ics", "text/calendar",
            key="cashflow-ics", on_click="ignore",
            help="One all-day event for each date and account, naming each bond and amount, for Google Calendar, Outlook or Apple "
                 "Calendar. Add a new file after the ledger changes.")) if ics else None,
        context=f"{scope} · next 12 months · {plural(len(n12), 'payment')} · {len(past)} in the last 12 above",
        past_rows=len(past),
        today_label=f"Today · {date.today():%d %b %Y} · received above, due below",
        footer=html.escape("Above today: principal as recorded; coupons worked out from what each account held on "
                           "each date (interest is not recorded), ex-interest when bought within 15 days of a coupon. One marked as not "
                           "received under Coupons is listed and left out of the total."),
        label_col="date",
        col_labels={"date": "Date", "issuer": "Issuer", "isin": "ISIN", "account": "Account", "type": "Type", "coupon": "Interest",
                    "principal": "Principal", "total": "Total"},
        col_format={"coupon": fmt_inr, "principal": lambda v: fmt_inr(v) if v > 0 else "—", "total": fmt_inr,
                    "type": lambda v: _TYPE.get(v, v)},
    )
