"""4.13.7: a chart's labels in words, and each naming what it measures. Every figure is invented."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from core.book import MATURITY_BUCKET_ORDER, _maturity_bucket
from ui.pages._analytics import BUCKET_NAMES, bucket_name
from ui.pages.page_cashflows import _monthly_figure
from ui.pages.page_maturity import BUCKET_RULE, _ladder_figure
from ui.pages.page_overview import _book_sits_figure

CODE = re.compile(r"\d[MY]\b|\d[MY]\+")
PAGES = Path(__file__).resolve().parents[1] / "ui" / "pages"


def _ladder(buckets):
    return pd.DataFrame({"Face": [1e5 * (i + 1) for i in range(len(buckets))], "Cost": [1e5] * len(buckets)}, index=buckets)


def _words(fig) -> str:
    bars = [t for t in fig.data if t.type == "bar"]
    return " ".join([*(str(t.name) for t in bars), *(t.hovertemplate for t in bars), *(str(x) for t in bars for x in t.x),
                     *(fig.layout.xaxis.ticktext or ()), str(fig.layout.yaxis.title.text)])


def test_every_bucket_has_a_name_that_says_where_it_ends():
    assert set(BUCKET_NAMES) == set(MATURITY_BUCKET_ORDER) - {"Matured"} and bucket_name("Matured") == "Matured"
    ends = [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\d", BUCKET_RULE)]
    assert ends == [90, 180, 365, 730, 1095, 1825]
    live = [b for b in MATURITY_BUCKET_ORDER if b != "Matured"]
    assert [_maturity_bucket(d) for d in ends] == live[:-1] and [_maturity_bucket(d + 1) for d in ends] == live[1:]


def test_no_chart_shows_the_codes():
    pv = pd.DataFrame([[1e5] * 8], index=["A"], columns=MATURITY_BUCKET_ORDER)
    for fig in (_ladder_figure(_ladder(MATURITY_BUCKET_ORDER)), _book_sits_figure(pv)):
        assert not CODE.search(_words(fig)), _words(fig)


def test_months_and_years_stand_under_their_own_bars():
    """With any bucket missing too: the unit sits at the middle of the bars it is said of, and every bar has its numbers."""
    for gone in ((), ("Matured",), ("0-3M", "2-3Y"), ("0-3M", "3-6M", "6-12M"), ("Matured", "1-2Y", "2-3Y", "3-5Y", "5Y+")):
        have = [b for b in MATURITY_BUCKET_ORDER if b not in gone]
        fig = _ladder_figure(_ladder(have))
        x = [bucket_name(b) for b in have]
        assert list(fig.layout.xaxis.tickvals) == x and len(fig.layout.xaxis.ticktext) == len(x)
        want = {u: [i for i, b in enumerate(x) if b.endswith(u)] for u in ("months", "years")}
        assert {a.text: a.x for a in fig.layout.annotations} == {u: (at[0] + at[-1]) / 2 for u, at in want.items() if at}


def test_an_axis_in_rupees_says_of_what():
    m = pd.DataFrame({"mo": pd.period_range("2027-01", periods=3, freq="M"), "Coupon": [1e5] * 3, "Principal": [0.0] * 3})
    pv = pd.DataFrame([[1e5]], index=["A"], columns=["0-3M"])
    titles = [f.layout.yaxis.title.text for f in (_ladder_figure(_ladder(["0-3M"])), _book_sits_figure(pv), _monthly_figure(m))]
    assert titles == ["principal (₹ lakh)", "cost (₹ lakh)", "₹ lakh per month"]
    assert "Share of all: %{customdata[2]}" in _ladder_figure(_ladder(["0-3M"])).data[0].hovertemplate


def test_this_months_bar_is_said_to_be_part_of_a_month():
    assert "counts only what is still to come" in (PAGES / "page_cashflows.py").read_text(encoding="utf-8")
