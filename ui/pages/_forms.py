"""
Nivesa — what the Operations forms share: the security's terms read back above a form, the
option-index helper, and the empty state for a master with nothing in it yet.

The forms' write paths are the 2.8.0 handlers verbatim (``tests/test_source_identity.py`` compares
them); only the widgets around them are restyled.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.bonds import calc_days_to_maturity
from core.formatting import fmt_inr, fmt_pct
from ui.components import esc, render_empty_state, render_note


def _safe_index(options, value, default=0):
    """Return index of value in options list, or default if not found."""
    try:
        return options.index(value)
    except (ValueError, TypeError):
        return default


def render_terms(items: "list[tuple[str, str]]") -> None:
    """One k/v strip of a security's terms (or a position's holdings) — escaped, mono, tabular."""
    body = "".join(f'<span class="t-item"><span class="k">{esc(k)}</span><span class="v">{esc(v)}</span></span>'
                   for k, v in items if v not in (None, ""))
    if body:
        st.markdown(f'<div class="terms-strip">{body}</div>', unsafe_allow_html=True)


def security_terms(si, *, rating=True, freq=True) -> list[tuple[str, str]]:
    """The terms a form reads back: coupon, face per unit, frequency, maturity (days left), rating."""
    dtm = calc_days_to_maturity(si['maturity_date'])
    mat_str = pd.to_datetime(si['maturity_date']).strftime('%d %b %Y')
    items = [("Coupon", fmt_pct(si['coupon_rate'])), ("Face / unit", fmt_inr(si['face_value']))]
    if freq:
        items.append(("Frequency", str(si['frequency'])))
    items.append(("Maturity", f"{mat_str} · {dtm}d"))
    if rating:
        items.append(("Rating", str(si.get('credit_rating') or 'Unrated')))
    return items


def render_no_securities(page: str) -> None:
    """The master is empty — say so, and point at the page that fixes it."""
    render_empty_state(
        "No securities yet",
        "The securities master is empty, so there is nothing to pick here.",
        eyebrow=page,
        action_label="Add one under Operations → Add Security.",
    )


def render_no_transactions(page: str) -> None:
    render_empty_state(
        "No transactions yet",
        "The ledger is empty, so there is nothing to correct.",
        eyebrow=page,
        action_label="Record one under Operations → Record Transaction.",
    )


def rating_status_field(cur) -> "str | None":
    """The rating's status, as the agency states it beside the grade (3.8.2). An adverse one (negative,
    on watch, issuer not cooperating, withdrawn) puts the bond on the Issuers watch list."""
    from core.config import RATING_STATUSES
    opts = ["Not stated"] + RATING_STATUSES
    cur = cur if isinstance(cur, str) and cur in RATING_STATUSES else "Not stated"
    v = st.selectbox("Rating Status", opts, index=opts.index(cur),
                     help="From the rating rationale: the outlook, a rating watch, \"issuer not cooperating\" "
                          "(INC), or withdrawn. An adverse status puts the bond on the Issuers watch list.")
    return None if v == "Not stated" else v


def render_deal_fields(cur: dict, settle_date=None, computed: "float | None" = None,
                       consideration: float = 0.0) -> dict:
    """A purchase's contract-note details (core.extras.trade_details), all optional, inside the caller's
    form. ``cur`` holds the values recorded so far (empty for a new buy).

    The settlement date is the transaction's own Date (3.9.0: the ledger's date IS the settlement date,
    and two date fields on one buy invited two different answers); ``settle_date`` is stored with it.
    ``computed`` is the accrued interest the book works out for the buy, shown as a guide with the
    settlement amount it implies."""
    def _num(v):
        return None if v is None or pd.isna(v) else float(v)

    hint = "From the contract note — optional"
    if computed is not None and consideration > 0:
        hint += (f" · computed accrued {fmt_inr(computed)}, so settlement about "
                 f"{fmt_inr(consideration + computed)} before stamp duty")
    render_note(hint)
    d1, d2 = st.columns(2, gap="small")
    with d1:
        accrued = st.number_input("Accrued Interest Paid", format="%.2f",
                                  value=_num(cur.get("accrued_paid")),
                                  help="The interest paid to the seller on top of the price, from the contract "
                                       "note. Negative when bought ex-interest (the note shows it in brackets). "
                                       "When given and not negative, yield to cost uses it instead of the "
                                       "computed accrual.")
        settle = st.number_input("Settlement Amount", min_value=0.0, format="%.2f",
                                 value=_num(cur.get("settlement_amount")),
                                 help="The total debited: consideration + accrued interest + stamp duty.")
    with d2:
        ref = st.text_input("Deal Reference", value=cur.get("deal_ref") or "")
        dy = st.number_input("Deal Yield (%)", min_value=0.0, max_value=100.0, format="%.4f",
                             value=None if _num(cur.get("deal_yield")) is None else cur["deal_yield"] * 100,
                             help="The yield quoted on the deal sheet, kept for reference.")
    out = {"accrued_paid": accrued, "settlement_amount": settle, "deal_ref": ref.strip() or None,
           "deal_yield": None if dy is None else dy / 100}
    # the date is kept with the contract-note details, not as a detail of its own
    out["settlement_date"] = settle_date if any(v is not None for v in out.values()) else None
    return out


def deal_problem(deal: dict, consideration: float) -> "str | None":
    """The settlement amount must be the consideration plus the accrued interest (stamp duty and rounding
    allowed: within 1%). None when it is, or when either is not given."""
    settle, accrued = deal.get("settlement_amount"), deal.get("accrued_paid")
    if not settle or consideration <= 0:
        return None
    expect = consideration + (accrued or 0.0)
    if abs(settle - expect) > max(10.0, 0.01 * expect):
        return (f"Settlement amount {fmt_inr(settle)} does not match units × price {fmt_inr(consideration)}"
                + (f" + accrued {fmt_inr(accrued)}" if accrued else "") + f" = {fmt_inr(expect)}. "
                "Check the price, the units or the contract note.")
    return None
