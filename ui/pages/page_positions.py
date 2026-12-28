"""
Nivesa — Analytics · Positions: what exactly do we hold?

Reading order (Tattva's house grammar): ANSWER → ANCHOR → DETAIL.
  1. The answer, with live numbers, and the book's KPI strip — positions, cost, face, yield to cost,
     accrued interest, realized P&L — all from the positions engine's totals (the whole book).
  2. Position by Position — the Account filter (2.8.0's "Filter by Account": All + the accounts that hold
     a position) directly above the 2.8.0 positions table it filters, then the CSV export of exactly
     those rows (``positions_export``, unchanged).
Every figure comes from ``core.views`` / ``core.book``; nothing here computes.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.formatting import fmt_inr, fmt_inr_short, fmt_pct
from core.views import add_weight_columns, is_empty_book, positions_export, positions_table, with_interest_paid
from ui import usage
from ui.book import load_book, paid_cashflows
from ui.components import render_empty_state, render_kpi_strip, render_section_header
from ui.components import render_table_panel
from ui.pages._analytics import account_filter, plural, scope_of

TOOLTIPS = {
    "positions": "Live positions — one per security per account — and how many issuers and accounts "
                 "hold them.",
    "cost": "Running average-cost basis of every live position, net of principal already returned; the "
            "principal returned so far is beside it.",
    "face": "What the issuers still owe: units × face value, less principal already repaid. Average life is "
            "when that principal comes back (instalments included); maturity is to each bond's final date — "
            "both cost-weighted.",
    "yield": "Yield to cost, weighted by cost basis: each position's money-weighted yield on its actual "
             "cashflows, nominal at its own coupon frequency. Positions whose yield cannot be solved are "
             "left out of the average.",
    "accrued": "Coupon earned since each position's last coupon date and not yet paid, at today's face. "
               "Received: every coupon paid since each purchase, worked out from the bonds held on each date, less any marked as not received "
               "(interest is not recorded; the Cashflows history lists them).",
    "pnl": "Realized P&L on sales (against the running average cost at the time of sale) and on capital "
           "returned beyond cost — positions since sold or repaid in full included.",
}


def _signed_inr(v) -> str:
    """Rupees with a sign: +₹… / −₹… ; zero carries none."""
    v = float(v)
    if abs(v) < 0.005:
        return fmt_inr(0)
    return ("+" if v > 0 else "−") + fmt_inr(abs(v))


def _signed_inr_short(v) -> str:
    v = float(v)
    if abs(v) < 0.005:
        return fmt_inr_short(0)
    return ("+" if v > 0 else "−") + fmt_inr_short(abs(v))


def positions_kpis(totals: dict, received: "float | None" = None) -> list[dict]:
    """The book's KPI strip, from the positions engine's totals. ``received`` — the coupons the book has
    been paid since each purchase (``core.views.past_cashflows``: interest is worked out, not recorded)."""
    wytc = totals['Weighted YTC']
    pnl = totals['Total Realized PnL']
    return [
        {"label": "Positions", "value": str(totals['Num Positions']),
         "subtext": f"{plural(totals['Num Issuers'], 'issuer')} · {plural(totals['Num Accounts'], 'account')}",
         "color_class": "neutral", "tooltip": TOOLTIPS["positions"]},
        {"label": "Cost Basis", "value": fmt_inr_short(totals['Total Cost Basis']),
         "subtext": f"Repaid {fmt_inr_short(totals['Total Principal Repaid'])}",
         "color_class": "neutral", "tooltip": TOOLTIPS["cost"]},
        {"label": "Face Outstanding", "value": fmt_inr_short(totals['Total Face Value']),
         "subtext": f"Avg life {totals.get('Weighted Avg Life', 0):.2f}y · maturity {totals['Weighted Avg Maturity']:.2f}y",
         "color_class": "info",
         "tooltip": TOOLTIPS["face"]},
        {"label": "Yield to Cost (WA)", "value": fmt_pct(wytc) if wytc > 0 else "—",
         "subtext": f"Coupon {fmt_pct(totals['Weighted Nominal Yield'])}" if wytc > 0
         else f"Coupon {fmt_pct(totals['Weighted Nominal Yield'])} · no solvable yield",
         "color_class": "accent", "tooltip": TOOLTIPS["yield"]},
        {"label": "Accrued Interest", "value": fmt_inr_short(totals['Total Accrued Interest']),
         "subtext": f"Received {fmt_inr_short(received if received is not None else totals['Total Interest Received'])} to date",
         "color_class": "success", "tooltip": TOOLTIPS["accrued"]},
        {"label": "Realized P&L", "value": _signed_inr_short(pnl),
         "subtext": "sales and repayments, closed positions included",
         "color_class": "success" if pnl > 0.005 else "danger" if pnl < -0.005 else "neutral",
         "tooltip": TOOLTIPS["pnl"]},
    ]


def _answer(df, totals) -> str:
    wytc = totals['Weighted YTC']
    earns = f"yielding {fmt_pct(wytc)} to cost" if wytc > 0 else "with no yield to cost to work out"
    top = positions_table(df).iloc[0]
    return (f"{plural(int(totals['Num Positions']), 'live position')} across {plural(totals['Num Accounts'], 'account')} and "
            f"{plural(totals['Num Issuers'], 'issuer')}: {fmt_inr_short(totals['Total Cost Basis'])} at cost against "
            f"{fmt_inr_short(totals['Total Face Value'])} of face, {earns}. The largest single holding is "
            f"{top['issuer']} in {top['account']}, {fmt_inr_short(top['cost_basis'])} at cost.")


#: The positions table: (source column, header, formatter) — 2.8.0's columns, the security split into
#: issuer and ISIN. Yield to cost and duration print "—" where 2.8.0 printed "N/A". Realized P&L
#: (``_PNL``, sign-coloured) joins them whenever a position in view carries any.
_COLS = (
    ("issuer", "Issuer", None),
    ("isin", "ISIN", None),
    ("account", "Acct", None),
    ("cost_basis", "Cost", fmt_inr),
    ("position_face_value", "Face", fmt_inr),
    ("yield_to_cost", "Yield to cost", lambda v: fmt_pct(v) if v > 0 else "—"),
    ("nominal_yield", "Coupon", fmt_pct),
    ("annual_coupon_income", "Annual income", fmt_inr),
    ("maturity_date", "Maturity", None),
    ("credit_rating", "Rating", None),
    ("macaulay_duration", "Duration", lambda v: f"{v:.2f}y" if v > 0 else "—"),
    ("current_units", "Units", lambda v: f"{int(v)}"),
)
_PNL = ("realized_pnl", "Realized P&L", _signed_inr)


def render_positions_page() -> None:
    """Analytics · Positions — what exactly do we hold?"""
    df, totals = load_book()
    if is_empty_book(df):
        render_section_header("Positions — What Exactly Do We Hold?", icon="layers")
        from ui.pages._forms import render_no_positions
        render_no_positions("Positions")
        return
    df = add_weight_columns(df)

    render_section_header("Positions — What Exactly Do We Hold?", _answer(df, totals), icon="layers")
    _paid = paid_cashflows()
    render_kpi_strip(positions_kpis(totals, float(_paid.loc[~_paid["missing"], "coupon"].sum()) if not _paid.empty else 0.0),
                     max_cols=6, key="positions-kpis")

    render_section_header(
        "Position by Position",
        "One row per security per account, largest cost first. Yield to cost and duration read — where "
        "no yield can be solved (nothing left to receive); realized P&L gets a column, signed, once a "
        "position in view has any. The export carries every row the table shows.",
        icon="database")
    acct = account_filter(df, "pf", help="Which account's positions the table and the export show.")
    filtered = positions_table(df, acct)
    scope = scope_of(acct)
    if filtered.empty:
        render_empty_state("No positions in this account", "Choose another account above.",
                           eyebrow="Positions")
        return
    cols = _COLS + ((_PNL,) if (filtered["realized_pnl"].abs() >= 0.005).any() else ())
    view = filtered[[c for c, _h, _f in cols]].reset_index(drop=True)
    view["maturity_date"] = pd.to_datetime(view["maturity_date"])
    exp = positions_export(with_interest_paid(filtered, _paid))
    render_table_panel(
        view, "positions-table",
        context=f"{scope} · {plural(len(view), 'position')} · largest cost first",
        label_col="issuer",
        col_labels={c: h for c, h, _f in cols},
        col_format={c: f for c, _h, f in cols if f is not None},
        sign_color_cols={"realized_pnl"},
        footer="The file has yields in percent, and adds modified duration, interest received on each and days to maturity.",
        actions=lambda: st.download_button("Download positions (CSV)", usage.file("positions as CSV", lambda: exp.to_csv(index=False)), "nivesa_positions.csv",
                                           "text/csv", key="dl-positions",
                                           on_click="ignore"),
    )
