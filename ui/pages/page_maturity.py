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
from ui.components import render_table_panel
from ui.pages._analytics import account_filter, bucket_name, plural, scope_of
from ui.palette import UI_CHART_HEIGHT_LARGE
from ui.theme import chart_color, chart_layout, stack_totals, style_axes

#: How far ahead the reinvestment plan looks.
REDEPLOY_MONTHS = 6

TOOLTIPS = {
    "duration": "How long, on average, the money still to come takes to arrive, each payment counted at its value today, weighted by "
                "cost. Modified, beside it: about how many percent the book's value falls if yields rise by one point.",
    "maturity": "Average life: how long until the principal is back, instalments included, weighted by cost. It is shorter than the time "
                "to final maturity where a bond repays in instalments.",
    "next": "The next bond to reach its last date, and who holds it.",
    "due": "Principal due back in the next twelve months, instalments and maturities, as on Cashflows.",
    "matured": "Bonds past their maturity date with principal still shown as owed. If it came, record the repayment under "
               "Operations · Record Transaction.",
}

#: The ladder's buckets (``core.book._maturity_bucket``), for the chart footer.
BUCKET_RULE = ("Each repayment sits in the bucket of its own date: instalments as scheduled, the rest at maturity. The buckets end "
               "90, 180, 365, 730, 1,095 and 1,825 days from today. Matured, or past due, is principal still owed after the maturity date.")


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
        {"label": "Duration", "value": f"{totals['Weighted Mac Duration']:.2f}y",
         "subtext": f"Modified {totals['Weighted Mod Duration']:.2f}y", "color_class": "neutral",
         "tooltip": TOOLTIPS["duration"]},
        {"label": "Average Life", "value": f"{totals['Weighted Avg Life']:.2f}y",
         "subtext": f"final maturity {totals['Weighted Avg Maturity']:.2f}y", "color_class": "neutral",
         "tooltip": TOOLTIPS["maturity"]},
        {"label": "Next Maturity", "value": nxt_value, "subtext": nxt_sub, "color_class": "info",
         "tooltip": TOOLTIPS["next"]},
        {"label": "Principal Due in 12 Months", "value": fmt_inr_short(prin12),
         "subtext": f"{fmt_pct(prin12 / face if face > 0 else 0)} of face outstanding", "color_class": "info",
         "tooltip": TOOLTIPS["due"]},
        {"label": "Matured, Not Repaid", "value": str(n_matured),
         "subtext": (f"{fmt_inr_short(matured_face)} of face still on the book" if n_matured
                     else "no matured bond still owes principal"),
         "color_class": "warning" if n_matured else "success", "tooltip": TOOLTIPS["matured"]},
    ]


def _answer(df, totals) -> str:
    cdf, _mcf, _amort = coming_cashflows()
    prin12 = cashflow_totals(nearterm_cashflows(cdf))[1] if not cdf.empty else 0.0
    face = totals['Total Face Value']
    out = (f"Duration {totals['Weighted Mac Duration']:.2f}y against an average life of "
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


def _name_buckets(fig, x: "list[str]") -> None:
    """Under each bar its numbers alone, and "months" or "years" once under the bars it is said of: the whole name under each
    ran into the next on a phone. The hover has the name whole."""
    fig.update_xaxes(tickmode="array", tickvals=x, tickangle=0,
                     ticktext=["5+" if b == "Over 5 years" else "past<br>due" if b == "Matured" else b.removesuffix(" months").removesuffix(" years") for b in x])
    for unit in ("months", "years"):
        at = [i for i, b in enumerate(x) if b.endswith(unit)]
        if at:
            fig.add_annotation(x=(at[0] + at[-1]) / 2, y=0, yref="paper", yanchor="top", yshift=-24, text=unit, showarrow=False,
                               font=dict(size=12, family="JetBrains Mono, monospace", color=chart_color("slate")))
    fig.update_layout(margin_b=52)


def _ladder_figure(buckets):
    """The principal that comes back in each bucket. 4.10.0: its cost, within a few per cent of it, had a bar of its own
    beside each one; it is in the figures a bar shows."""
    x, face, cost = [bucket_name(b) for b in buckets.index], buckets["Face"].tolist(), buckets["Cost"].tolist()
    div, word = chart_unit(max(face) if face else 0)
    whole = sum(face)
    fig = go.Figure()
    for name, hue, mine in (("Principal", "cyan", [b != "Matured" for b in x]), ("Matured", "amber", [b == "Matured" for b in x])):
        if not any(mine):
            continue
        fig.add_trace(go.Bar(
            x=[b for b, m in zip(x, mine) if m], y=[v / div for v, m in zip(face, mine) if m], name=name,
            marker_color=chart_color(hue), marker_line_width=0, showlegend="Matured" in x,
            customdata=[[fmt_inr(v), fmt_inr(c), fmt_pct(v / whole if whole else 0), "Past maturity" if b == "Matured" else f"Due in {b.lower()}"]
                        for b, v, c, m in zip(x, face, cost, mine) if m],
            hovertemplate="%{customdata[3]}<br>Principal: %{customdata[0]}<br>Share of all: %{customdata[2]}<br>Cost: %{customdata[1]}<extra></extra>",
        ))
    fig.update_layout(**chart_layout(height=UI_CHART_HEIGHT_LARGE), barmode="stack", bargap=0.3, legend_traceorder="normal")
    fig.update_xaxes(categoryorder="array", categoryarray=x)
    style_axes(fig, y_title=f"principal (₹ {word})")
    _name_buckets(fig, x)
    if x:
        stack_totals(fig, x, [v / div for v in face])
    return fig


#: The ladder table: 2.8.0's seven columns.
_COLS = (
    ("mb", "Bucket", None),
    ("maturity_date", "Maturity", None),
    ("days_to_maturity", "Days left", lambda v: f"{int(v):,}d" if v > 0 else "Due"),
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("account", "Account", None),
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
        "Principal by when it comes back — instalments on their own "
        "dates, the rest at maturity — for the account chosen below. A bond past its maturity date that "
        "still carries face sits in Matured, in amber, until its principal repayment is recorded.",
        icon="bar-chart", accent="cyan")
    acct = account_filter(df, "mat_acct", help="Whose bonds the ladder and everything below it show; the cards above count every account.")
    scope = scope_of(acct)
    mat_df, _final = maturity_ladder(df, acct)
    buckets = principal_ladder(df, acct)
    if mat_df.empty or buckets.empty:
        render_empty_state("No positions in this account", "Choose another account above.", eyebrow="Maturity")
        return
    render_chart_panel(
        _ladder_figure(buckets), "maturity-ladder",
        context=f"{scope} · {plural(len(buckets), 'bucket')} · principal by when it comes back · ₹ "
                f"{chart_unit(buckets['Face'].max() if not buckets.empty else 0)[1]}",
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
    view["mb"] = view["mb"].map(bucket_name)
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
        render_empty_state("Nothing comes back", f"No principal or coupon is due in the next {REDEPLOY_MONTHS} months.",
                           eyebrow="Cash Coming Back")
        return
    tot = plan.pivot_table(index="mo", columns="account", values="total", aggfunc="sum", fill_value=0.0)
    tot["Principal"] = plan.groupby("mo")["principal"].sum()
    tot["All"] = plan.groupby("mo")["total"].sum()
    tot.loc["Total"] = tot.sum()
    view = tot.reset_index()
    view["mo"] = [m if m == "Total" else f"{m.to_timestamp():%b %Y}" for m in view["mo"]]
    view.columns.name = None
    each = [c for c in view.columns if c not in ("mo", "All", "Principal")]
    view = view[["mo", "All", "Principal", *(each if len(each) > 1 else [])]]      # one account is its own total
    money = {c: (lambda v: fmt_inr(v) if v > 0.005 else "—") for c in view.columns if c != "mo"}
    per = plan.groupby("account")["principal"].sum()
    render_table_panel(view, "redeploy", label_col="mo",
                       context=f"{scope} · this month and the next {REDEPLOY_MONTHS} · cash back per account",
                       col_labels={"mo": "Month", "Principal": "Of which principal", "All": "All accounts" if acct == "All" else "Cash back"},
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
    cols = ["date", "days", "kind", "issuer", "isin", "notice", "accounts", "face", "source"]     # a notice missed is the option lost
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
