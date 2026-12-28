"""4.10.0: each table's columns in the order of its job, and each chart's total in sight. Every figure is invented."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pytest

from ui.pages import page_coupons, page_import, page_intel, page_issuers, page_ledger, page_overview, page_positions, page_tax

REPO = Path(__file__).resolve().parents[1]
CSS = (REPO / "ui" / "theme.css").read_text(encoding="utf-8")


def _heads(cols):
    return [c[1] for c in cols]


@pytest.mark.parametrize("cols, first", [
    (page_coupons._DONE_COLS, ["Issuer", "ISIN", "Account", "Received", "Projected", "Difference"]),
    (page_coupons._LOST_COLS, ["Issuer", "ISIN", "Account"]),
    (page_import._COLS, ["Date", "Issuer", "ISIN", "Amount"]),
    (page_intel._WATCH_COLS, ["Issuer", "ISIN", "Why"]),
    (page_issuers._CONC_COLS, ["Issuer", "Share of cost", "Cost"]),
    (page_ledger._COLS, ["Date", "Issuer", "ISIN", "Account", "Type", "Amount"]),
    (page_overview._ALLOC_COLS, ["Account", "Cost", "Share of cost", "Yield to cost"]),
    (page_positions._COLS, ["Issuer", "ISIN", "Account", "Cost", "Face", "Yield to cost"]),
    (page_tax._ACCT_COLS, ["Account", "Interest in the year"]),
    (page_tax._INT_COLS, ["Account", "Issuer", "ISIN", "Interest"]),
])
def test_the_figure_a_table_is_opened_for_comes_first(cols, first):
    assert _heads(cols)[:len(first)] == first


@pytest.mark.parametrize("page, heads", [
    ("page_coupons.py", '("Issuer", "ISIN", "Account", "Interest", "After TDS", "Due", "Waiting")'),
    ("_schedule.py", '("Issuer", "ISIN", "Account", "Bonds × each", "Principal", "Due", "Waiting")'),
])
def test_a_tick_table_has_the_amounts_beside_the_account_and_isin(page, heads):
    assert f"heads={heads}" in (REPO / "ui" / "pages" / page).read_text(encoding="utf-8")


def test_the_phone_row_still_puts_each_cell_in_its_place():
    """The cells moved; on a phone each must land where it did: name and amount, date and account, ISIN and wait."""
    areas = dict(re.findall(r'label p > :nth-child\((\d)\)(?:, [^{]*)? \{ grid-area: (\w+);', CSS))
    assert areas == {"1": "iss", "2": "isin", "3": "acct", "4": "sub", "5": "amt", "6": "due", "7": "st"}


def test_the_bars_carry_their_totals():
    from ui.pages.page_cashflows import _monthly_figure
    from ui.pages.page_maturity import _ladder_figure
    m = pd.DataFrame({"mo": pd.period_range("2027-01", periods=3, freq="M"), "Coupon": [1e5, 2e5, 3e5], "Principal": [4e5, 0.0, 1e5]})
    text = [t for t in _monthly_figure(m).data if t.type == "scatter"][0]
    assert list(text.text) == ["5.00", "2.00", "4.00"]
    b = pd.DataFrame({"Face": [2e5, 6e5], "Cost": [1.9e5, 6.1e5]}, index=["Matured", "1-2Y"])
    f = _ladder_figure(b)
    bars = {t.name: t for t in f.data if t.type == "bar"}
    assert list(bars["Principal"].x) == ["1–2 years"] and list(bars["Matured"].x) == ["Matured"]
    assert bars["Principal"].customdata[0][1].startswith("₹6,10,000") and bars["Principal"].customdata[0][2] == "75.00%"
    assert list(f.layout.xaxis.categoryarray) == ["Matured", "1–2 years"]
    long = pd.DataFrame({"mo": pd.period_range("2027-01", periods=24, freq="M"), "Coupon": [1e5] * 24, "Principal": [0.0] * 24})
    assert not [t for t in _monthly_figure(long).data if t.type == "scatter"], "no room for a figure on each of 24"


def test_a_repayments_principal_stands_before_the_bonds_it_is_made_of():
    order = dict(re.findall(r'ticks-repayments"\] label p > :nth-child\(([\dn+]+)\) \{ order: (\d);', CSS))
    assert order == {"5": "1", "4": "2", "n+6": "3"}
