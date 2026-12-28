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
from core.formatting import fmt_inr, fmt_pct, nice_dates
from contextlib import contextmanager

from ui.components import esc, panel, panel_foot, plural, render_empty_state, render_sub_header


def _safe_index(options, value, default=0):
    """Return index of value in options list, or default if not found."""
    try:
        return options.index(value)
    except (ValueError, TypeError):
        return default


@contextmanager
def form_panel(key: str, context: str):
    """A form as every other panel of the app (4.3.0): the context strip says what it is for, its fields stand in the
    body, and ``form_foot`` closes it with the button. ``st.form`` goes inside; so may fields that must act at once."""
    with panel(f"form-{key}", context=context), st.container(key=f"formbody-{key}"):
        yield


def form_foot(key: str, note: str = ""):
    """The form's foot band: ``note`` on the left, the submit buttons the caller draws on the right. A refusal said
    after it still shows above it (theme.css)."""
    return panel_foot(f"form-{key}", esc(note))


def readout(label: str, value: str) -> None:
    """A figure the form works out, on the same line and at the same height as the fields it follows (4.3.0)."""
    st.markdown(f'<div class="readout"><span class="k">{esc(label)}</span><span class="v">{esc(value)}</span></div>',
                unsafe_allow_html=True)


def done_strip(said: str, *links: "tuple[str, str]") -> None:
    """What was just saved, with the pages it can be seen on or carried on from: one box, words left and links right."""
    from ui import nav
    from ui.components import render_note
    with st.container(key="filterbar-done"):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", gap="small"):
            render_note(said)
            with st.container(horizontal=True, gap="medium", width="content"):
                for url, label in links:
                    nav.link(url, label)


def render_terms(items: "list[tuple[str, str]]", note: str = "") -> None:
    """One k/v strip of a security's terms (or a position's holdings) — escaped, mono, tabular."""
    body = "".join(f'<span class="t-item"><span class="k">{esc(k)}</span><span class="v">{esc(v)}</span></span>'
                   for k, v in items if v not in (None, ""))
    if note:        # what else to know of the bond, a line of the same box
        body += f'<span class="t-note">{esc(nice_dates(note))}</span>'
    if body:
        st.markdown(f'<div class="terms-strip">{body}</div>', unsafe_allow_html=True)


def security_terms(si, *, rating=True, freq=True) -> list[tuple[str, str]]:
    """The terms a form reads back: coupon, face per unit, frequency, maturity (days left), rating."""
    dtm = calc_days_to_maturity(si['maturity_date'])
    mat_str = pd.to_datetime(si['maturity_date']).strftime('%d %b %Y')
    items = [("Coupon", fmt_pct(si['coupon_rate'])), ("Face / unit", fmt_inr(si['face_value']))]
    if freq:
        items.append(("Frequency", str(si['frequency'])))
    items.append(("Maturity", f"{mat_str} · {dtm:,}d"))
    if rating:
        items.append(("Rating", str(si.get('credit_rating') or 'Unrated')))
    return items


def render_no_securities(page: str) -> None:
    """The master is empty — say so, and point at the page that fixes it."""
    render_empty_state(
        "No securities yet",
        "The securities master is empty, so there is nothing to choose from here.",
        eyebrow=page,
        action_label="Add one under Operations · Add Security.",
        go=(("add-security", "Add Security"),),
    )


def render_no_positions(page: str) -> None:
    """The book holds nothing yet — one message on every reading page (3.14.0), with the way in."""
    render_empty_state(
        "No positions yet",
        "The ledger holds no live position, so there is nothing to read here yet.",
        eyebrow=page,
        action_label="Add the bond from its ISIN, then record its purchase.",
        go=(("add-security", "Add Security"), ("record-transaction", "Record Transaction")),
    )


def render_no_intel(page: str) -> None:
    """intel.db has not arrived — one message on every page that reads it (3.14.0)."""
    render_empty_state(
        "Waiting for the first collection",
        "This page reads what the collector gathers — SMEST offers and bond pages, issuer reports, the rating "
        "agencies, NSDL. It runs every morning and evening in the data repository and has delivered "
        "nothing to this server yet; the page fills after its next run. The ledger pages "
        "work without it.",
        eyebrow=page,
    )


def render_no_transactions(page: str) -> None:
    render_empty_state(
        "No transactions yet",
        "The ledger is empty, so there is nothing to correct.",
        eyebrow=page,
        action_label="Record one under Operations · Record Transaction.",
        go=(("record-transaction", "Record Transaction"),),
    )


def rating_status_field(cur, key: "str | None" = None) -> "str | None":
    """The rating's status, as the agency states it beside the grade (3.8.2). An adverse one (negative,
    on watch, issuer not cooperating, withdrawn) puts the bond on the Issuers watch list."""
    from core.config import RATING_STATUSES
    opts = ["Not stated"] + RATING_STATUSES
    cur = cur if isinstance(cur, str) and cur in RATING_STATUSES else "Not stated"
    kw = {"key": key} if key and key in st.session_state else {"key": key, "index": opts.index(cur)}
    v = st.selectbox("Rating Status", opts, **kw,
                     help="What the agency says beside the grade: the outlook, a rating watch, issuer not cooperating (INC), or withdrawn. A bad "
                          "one puts the bond on the Watch List.")
    return None if v == "Not stated" else v


def render_deal_fields(cur: dict, settle_date=None) -> dict:
    """A purchase's contract-note details (core.extras.trade_details), all optional, inside the caller's
    form. ``cur`` holds the values recorded so far (empty for a new buy).

    The settlement date is the transaction's own Date (3.9.0: the ledger's date IS the settlement date,
    and two date fields on one buy invited two different answers); ``settle_date`` is stored with it."""
    def _num(v):
        return None if v is None or pd.isna(v) else float(v)

    render_sub_header("From the contract note, optional")
    d1, d2 = st.columns(2, gap="small")
    with d1:
        accrued = st.number_input("Accrued Interest Paid", format="%.2f",
                                  value=_num(cur.get("accrued_paid")),
                                  help="The interest paid to the seller on top of the price, from the contract note. Enter it as negative when the note shows it in "
                                       "brackets (bought ex-interest). Left empty, it is worked out.")
        settle = st.number_input("Settlement Amount", min_value=0.0, format="%.2f",
                                 value=_num(cur.get("settlement_amount")),
                                 help="The whole amount paid: units × price, plus accrued interest and stamp duty.")
    with d2:
        ref = st.text_input("Deal Reference", value=cur.get("deal_ref") or "",
                            help="The deal or order number on the contract note, kept for reference.")
        dy = st.number_input("Deal Yield (%)", min_value=0.0, max_value=100.0, format="%.4f",
                             value=None if _num(cur.get("deal_yield")) is None else cur["deal_yield"] * 100,
                             help="The yield on the deal sheet. Kept for reference; no figure here uses it.")
    out = {"accrued_paid": accrued, "settlement_amount": settle, "deal_ref": ref.strip() or None,
           "deal_yield": None if dy is None else dy / 100}
    # the date is kept with the contract-note details, not as a detail of its own
    out["settlement_date"] = settle_date if any(v is not None for v in out.values()) else None
    return out


def too_few(account: str, held: float, want: float) -> str:
    """A sale of more bonds than the account holds (4.13.2)."""
    return (f"{account} holds none of this bond, so none can be sold." if held < 1 else
            f"{account} holds {plural(held, 'bond')} of this issue, so {want:,.0f} cannot be sold.")


def too_much(account: str, owed: float, paid: float) -> str:
    """A repayment above what the bond still owes the account (4.13.2)."""
    return (f"{account} is owed no principal on this bond." if owed <= 0.01 else
            f"{fmt_inr(paid)} is more than the {fmt_inr(owed)} of principal {account} is still owed on this bond.")


def deal_problem(deal: dict, consideration: float) -> "str | None":
    """The settlement amount must be the consideration plus the accrued interest (stamp duty and rounding
    allowed: within 1%). None when it is, or when either is not given."""
    settle, accrued = deal.get("settlement_amount"), deal.get("accrued_paid")
    if not settle or consideration <= 0:
        return None
    expect = consideration + (accrued or 0.0)
    if abs(settle - expect) > max(10.0, 0.01 * expect):
        return (f"The settlement amount, {fmt_inr(settle)}, does not match units × price {fmt_inr(consideration)}"
                + (f" + accrued {fmt_inr(accrued)}" if accrued else "") + f" = {fmt_inr(expect)}. "
                "Check the price, the units or the contract note.")
    return None
