"""
Nivesa — Analytics · Maturity: when does capital come back?

Reading order (Tattva's house grammar): ANSWER → ANCHOR → EVIDENCE → DETAIL.
  1. The answer for the whole book, with live numbers, and its KPI strip — weighted duration, average
     maturity, the next maturity, principal due in twelve months, matured positions not yet redeemed.
  2. The Ladder — the Account filter (2.8.0's "Filter by Account") directly above the 2.8.0 maturity
     ladder it filters: principal (cyan) and cost (slate) per bucket, Matured in amber.
  3. Cash Coming Back — the next months of that ladder, per account; Options Ahead — the dates that could
     change it; Bond by Bond — the 2.8.0 table, the detail, last (4.0.3).
Every figure comes from ``core.views`` (``maturity_ladder``, ``maturity_rows``, ``next_maturities``,
``matured_mask``, ``cashflow_projection`` / ``nearterm_cashflows`` / ``cashflow_totals``) or the
positions engine's totals; nothing here computes.
"""

from __future__ import annotations

import html
from datetime import date

import pandas as pd
import plotly.graph_objects as go

from core.formatting import fmt_inr, fmt_inr_short, fmt_pct, chart_unit
from core.views import redeploy_plan
from core.views import (cashflow_totals, is_empty_book, matured_mask, maturity_ladder,
                        maturity_rows, nearterm_cashflows, next_maturities, principal_ladder, retired_positions)
from ui.book import coming_cashflows, load_book
from ui.pages._forms import render_no_positions
from ui.components import render_chart_panel, render_empty_state, render_kpi_strip, render_section_header
from ui.components import render_note, render_table_panel
from ui.pages._analytics import account_filter, plural, scope_of
from ui.palette import UI_CHART_HEIGHT_LARGE
from ui.theme import chart_color, chart_layout, style_axes

#: How far ahead the reinvestment plan looks.
REDEPLOY_MONTHS = 6

TOOLTIPS = {
    "duration": "Macaulay duration of the remaining projected cashflows (amortization included), weighted by "
                "cost basis over positions with a solvable yield; modified duration beside it.",
    "maturity": "When the principal still outstanding comes back, in years, weighted by amount within each bond "
                "and by cost across the book — shorter than the time to final maturity for bonds that repay "
                "in instalments.",
    "next": "The soonest maturity date among live positions not yet matured, and who holds it.",
    "due": "Principal projected to be repaid in the next twelve months — maturities and amortization — "
           "from the same projection the Cashflows page draws.",
    "matured": "Live positions past their maturity date that still carry face. Record the principal "
               "repayment under Operations → Record Transaction to retire one.",
}

#: The ladder's buckets (``core.book._maturity_bucket``), for the chart footer.
BUCKET_RULE = ("Each repayment sits in the bucket of its own date — instalments as scheduled, the rest at maturity: "
               "0-3M ≤ 90 days · 3-6M ≤ 180 · 6-12M ≤ 365 · 1-2Y ≤ 730 · 2-3Y ≤ 1,095 · 3-5Y ≤ 1,825 · 5Y+ "
               "beyond; Matured = face still held past its maturity date.")


def maturity_kpis(df, totals: dict) -> list[dict]:
    """The book's maturity KPI strip."""
    nxt = next_maturities(df)
    if nxt.empty:
        nxt_value, nxt_sub = "—", "nothing left to mature"
    else:
        first = nxt.iloc[0]
        nxt_value = f"{pd.to_datetime(first['maturity_date']):%d %b %Y}"
        nxt_sub = f"{first['issuer']} · {first['account']}"
        if len(nxt) > 1:
            nxt_sub += f" · +{len(nxt) - 1} more"
    cdf, _mcf, _amort = coming_cashflows()
    prin12 = cashflow_totals(nearterm_cashflows(cdf))[1] if not cdf.empty else 0.0
    face = totals['Total Face Value']
    n_matured = int(matured_mask(df).sum())
    _mat_df, buckets = maturity_ladder(df)
    matured_face = float(buckets.loc["Matured", "Face"]) if "Matured" in buckets.index else 0.0
    return [
        {"label": "Weighted Duration", "value": f"{totals['Weighted Mac Duration']:.2f}y",
         "subtext": f"Modified {totals['Weighted Mod Duration']:.2f}y", "color_class": "neutral",
         "tooltip": TOOLTIPS["duration"]},
        {"label": "Avg Life", "value": f"{totals['Weighted Avg Life']:.2f}y",
         "subtext": f"final maturity {totals['Weighted Avg Maturity']:.2f}y", "color_class": "neutral",
         "tooltip": TOOLTIPS["maturity"]},
        {"label": "Next Maturity", "value": nxt_value, "subtext": nxt_sub, "color_class": "info",
         "tooltip": TOOLTIPS["next"]},
        {"label": "Principal Due in 12M", "value": fmt_inr_short(prin12),
         "subtext": f"{fmt_pct(prin12 / face if face > 0 else 0)} of face outstanding", "color_class": "info",
         "tooltip": TOOLTIPS["due"]},
        {"label": "Matured, Unredeemed", "value": str(n_matured),
         "subtext": (f"{fmt_inr_short(matured_face)} of face still on the book" if n_matured
                     else "every matured bond is retired"),
         "color_class": "warning" if n_matured else "success", "tooltip": TOOLTIPS["matured"]},
    ]


def _answer(df, totals) -> str:
    cdf, _mcf, _amort = coming_cashflows()
    prin12 = cashflow_totals(nearterm_cashflows(cdf))[1] if not cdf.empty else 0.0
    face = totals['Total Face Value']
    out = (f"Weighted duration {totals['Weighted Mac Duration']:.2f}y against an average life of "
           f"{totals['Weighted Avg Life']:.2f}y (final maturity {totals['Weighted Avg Maturity']:.2f}y). "
           f"{fmt_inr_short(prin12)} of principal comes back in the next "
           f"twelve months ({fmt_pct(prin12 / face if face > 0 else 0)} of face)")
    nxt = next_maturities(df)
    if not nxt.empty:
        first = nxt.iloc[0]
        out += (f"; the next bond to mature is {first['issuer']} ({first['account']}) on "
                f"{pd.to_datetime(first['maturity_date']):%d %b %Y}")
    n_matured = int(matured_mask(df).sum())
    out += (f". {plural(n_matured, 'position')} past maturity still carr{'ies' if n_matured == 1 else 'y'} face."
            if n_matured else ". Nothing past maturity is left unredeemed.")
    return out


def _ladder_figure(buckets):
    """2.8.0's maturity profile: face and cost per bucket, grouped, labelled in the short form."""
    x = list(buckets.index)
    div, word = chart_unit(max(buckets["Face"].max(), buckets["Cost"].max()) if not buckets.empty else 0)
    fig = go.Figure()
    face_hues = [chart_color("amber") if b == "Matured" else chart_color("cyan") for b in x]
    for col, name, hues in (("Face", "Principal", face_hues), ("Cost", "Cost Basis", chart_color("slate"))):
        vals = buckets[col].tolist()
        fig.add_trace(go.Bar(
            x=x, y=[v / div for v in vals], name=name, marker_color=hues, marker_line_width=0,
            customdata=[[fmt_inr(v)] for v in vals],
            hovertemplate=f"{name}: %{{customdata[0]}}<extra></extra>", showlegend=False,
        ))
    # One figure a bucket, the principal's, over the pair: a figure on every bar was shrunk to 5px on a phone.
    fig.add_trace(go.Scatter(x=x, y=buckets[["Face", "Cost"]].max(axis=1) / div, mode="text", showlegend=False, hoverinfo="skip",
                             text=[f"{v / div:,.2f}" for v in buckets["Face"]], textposition="top center", cliponaxis=False,
                             textfont=dict(size=12, family="JetBrains Mono, monospace", color=chart_color("slate"))))
    # The legend names each colour once. Plotly draws a bar trace's swatch from its first bar, which is the amber
    # Matured bucket whenever there is one: the legend then called the cyan principal bars amber.
    keys = [("Principal", chart_color("cyan")), ("Cost Basis", chart_color("slate"))]
    if "Matured" in x:
        keys.append(("Matured", chart_color("amber")))
    for name, hue in keys:
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=name, hoverinfo="skip",
                                 marker=dict(symbol="square", size=10, color=hue)))
    fig.update_layout(**chart_layout(height=UI_CHART_HEIGHT_LARGE), barmode="group", bargap=0.3,
                      bargroupgap=0.06, legend_traceorder="normal")
    style_axes(fig, y_title=f"₹ {word}")
    top = max(buckets["Face"].max(), buckets["Cost"].max()) / div if not buckets.empty else 1.0
    fig.update_yaxes(range=[0, top * 1.14 if top > 0 else 1])
    return fig


#: The ladder table: 2.8.0's seven columns.
_COLS = (
    ("mb", "Bucket", None),
    ("maturity_date", "Maturity", None),
    ("days_to_maturity", "Days left", lambda v: f"{int(v):,}d" if v > 0 else "Due"),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("account", "Acct", None),
    ("position_face_value", "Face", fmt_inr),
    ("coupon_rate", "Coupon", fmt_pct),
)


def render_maturity_page() -> None:
    """Analytics · Maturity — when does capital come back?"""
    title = "Maturity — When Does Capital Come Back?"
    df, totals = load_book()
    if is_empty_book(df):
        render_section_header(title, icon="target")
        render_no_positions("Maturity")
        return

    render_section_header(title, _answer(df, totals), icon="target")
    render_kpi_strip(maturity_kpis(df, totals), max_cols=5, key="maturity-kpis")

    render_section_header(
        "The Ladder",
        "Principal (blue) and the cost behind it (grey) by when it comes back — instalments on their own "
        "dates, the rest at maturity — for the account chosen below. A bond past its maturity date that "
        "still carries face sits in Matured, in amber, until its principal repayment is recorded.",
        icon="bar-chart", accent="cyan")
    acct = account_filter(df, "mat_acct", help="Which account the ladder and every section below it show.")
    scope = scope_of(acct)
    mat_df, _final = maturity_ladder(df, acct)
    buckets = principal_ladder(df, acct)
    if mat_df.empty or buckets.empty:
        render_empty_state("No positions in this account", "Choose another account above.", eyebrow="Maturity")
        return
    render_chart_panel(
        _ladder_figure(buckets), "maturity-ladder",
        context=f"{scope} · {plural(len(buckets), 'bucket')} · principal and cost by when it comes back · ₹ "
                f"{chart_unit(max(buckets['Face'].max(), buckets['Cost'].max()) if not buckets.empty else 0)[1]}",
        footer=html.escape(BUCKET_RULE),
    )
    mine = df if acct == "All" else df[df["account"] == acct]
    _render_redeploy(mine, scope, acct)
    _render_options(mine, scope)
    _render_bonds(mat_df, acct, scope)


def _render_bonds(mat_df, acct: str, scope: str) -> None:
    """The ladder's detail, last on the page (4.0.3): each position held, and those that have left the book."""
    render_section_header("Bond by Bond", "Every position by its final maturity, soonest first within a bucket. Scroll "
                          "up for the bonds that have left the book, dimmed above today.", icon="layers")
    rows = maturity_rows(mat_df)
    view = rows[[c for c, _h, _f in _COLS]].reset_index(drop=True)
    # Above today: positions that have left the book (every bond sold, or the whole face repaid), oldest
    # exit first, with the principal that came back — dimmed, one scroll up (3.7.0).
    gone = retired_positions(acct)
    if not gone.empty:
        gone = gone.assign(mb=[f"{m} {d:%d %b %Y}" for m, d in zip(gone["mb"], gone["exit_date"])])
        view = pd.concat([gone[[c for c, _h, _f in _COLS]], view], ignore_index=True)
    view["maturity_date"] = pd.to_datetime(view["maturity_date"])
    render_table_panel(
        view, "maturity-rows",
        past_rows=len(gone),
        today_label=f"Today · {date.today():%d %b %Y} · left the book above, held below",
        context=f"{scope} · {plural(len(view) - len(gone), 'position')} · by final maturity, soonest first within a "
                f"bucket" + (f" · {len(gone)} retired above" if len(gone) else ""),
        label_col="issuer",
        col_labels={c: h for c, h, _f in _COLS},
        col_format={c: f for c, _h, f in _COLS if f is not None},
    )


def _render_redeploy(df, scope, acct) -> None:
    """The cash each account gets back over the next six months — what there will be to reinvest (3.8.0)."""
    plan = redeploy_plan(df, REDEPLOY_MONTHS, acct)
    render_section_header(
        "Cash Coming Back",
        f"What each account receives over the rest of this month and the next {REDEPLOY_MONTHS}, month by month — principal and coupons "
        "together — and how much of it is principal: the money to put back to work.", icon="trending-up",
        accent="emerald")
    if plan.empty:
        render_note(f"Nothing comes back in the next {REDEPLOY_MONTHS} months.")
        return
    tot = plan.pivot_table(index="mo", columns="account", values="total", aggfunc="sum", fill_value=0.0)
    tot["Principal"] = plan.groupby("mo")["principal"].sum()
    tot["All"] = plan.groupby("mo")["total"].sum()
    tot.loc["Total"] = tot.sum()
    view = tot.reset_index()
    view["mo"] = [m if m == "Total" else f"{m.to_timestamp():%b %Y}" for m in view["mo"]]
    view.columns.name = None
    money = {c: (lambda v: fmt_inr(v) if v > 0.005 else "—") for c in view.columns if c != "mo"}
    per = plan.groupby("account")["principal"].sum()
    render_table_panel(view, "redeploy", label_col="mo",
                       context=f"{scope} · this month and the next {REDEPLOY_MONTHS} · cash back per account",
                       col_labels={"mo": "Month", "Principal": "Of which principal", "All": "All accounts"},
                       col_format=money,
                       footer=html.escape("Principal to reinvest: " + " · ".join(
                           f"{a} {fmt_inr(v)}" for a, v in per.items() if v > 0.005) + "."
                           if (per > 0.005).any() else "No principal comes back in these months."))


def _render_options(df, scope) -> None:
    """3.12.0: call and put dates the issuers filed (SMEST, NSDL), within a year. The ledger counts every
    bond to its maturity date; a call can return the principal sooner, a put lets the holder ask for it."""
    from core import intel
    o = intel.options_ahead(df, 365)
    if o.empty:
        return
    render_section_header("Options Ahead", f"{plural(len(o), 'call or put date')} filed for bonds held, within a "
                          "year. The ladder above counts each bond to its maturity; a call can bring principal back "
                          "early, a put lets the holder ask for it.", icon="alert-triangle", accent="amber")
    cols = ["date", "days", "kind", "issuer", "isin", "accounts", "face", "notice", "source"]
    # No notice dates filed is "—", as every empty cell here; an empty string left the column blank.
    render_table_panel(o[[c for c in cols if c in o]].assign(
                           date=pd.to_datetime(o["date"]),
                           **({"notice": o["notice"].replace("", "—")} if "notice" in o else {})),
                       "options-ahead", label_col="issuer",
                       context=f"{scope} · soonest first",
                       col_labels={"date": "Date", "kind": "Option", "issuer": "Issuer", "isin": "ISIN", "face": "Face",
                                   "accounts": "Held in", "days": "Days left", "notice": "Notice dates (NSDL)",
                                   "source": "Filed with"},
                       col_format={"face": fmt_inr, "date": lambda v: f"{v:%d %b %Y}", "days": lambda v: f"{int(v):,}d"})
