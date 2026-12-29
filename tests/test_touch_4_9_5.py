"""4.9.5: charts, fields, the menu and the two switches under a finger. Every figure here is invented."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from ui.pages.page_cashflows import MAX_LABELS, _label_months, _monthly_figure, _months_across

REPO = Path(__file__).resolve().parents[1]
CSS = (REPO / "ui" / "theme.css").read_text(encoding="utf-8")


def _months(n, first="2026-12"):
    mo = pd.period_range(first, periods=n, freq="M")
    return pd.DataFrame({"mo": mo, "Coupon": [1000.0] * n, "Principal": [5000.0] * n})


@pytest.mark.parametrize("n", [1, 3, 6, 8, 12, 13, 24, 36, 73, 120, 240])
def test_the_months_named_under_the_chart_have_room(n):
    fig = _monthly_figure(_months(n))
    ax = fig.layout.xaxis
    assert _months_across(pd.Series(_months(n)["mo"].dt.to_timestamp())) == n
    if n <= 12:                                     # every month, under its own bar
        assert ax.dtick == "M1" and ax.ticklabelmode == "period"
        assert ("<br>" in ax.tickformat) == (n <= MAX_LABELS)
    else:                                           # some of them, each in the middle of the month it names
        assert 1 <= len(ax.tickvals) <= MAX_LABELS
        for at, name in zip(ax.tickvals, ax.ticktext):
            assert pd.Timestamp(at).day == 15 and name.startswith(pd.Timestamp(at).strftime("%b"))
        assert re.search(r"\d{4}$", ax.ticktext[0]), "the first one says its year"


def test_named_months_are_evenly_apart_and_inside_the_window():
    at = _label_months(pd.Timestamp("2026-12-01"), pd.Timestamp("2032-12-01"))
    assert [f"{m:%b %Y}" for m in at] == [f"Jan {y}" for y in range(2027, 2033)]
    two = _label_months(pd.Timestamp("2026-12-01"), pd.Timestamp("2028-11-01"))
    assert [m.month for m in two] == [1, 4, 7, 10] * 2


def test_no_payments_still_draws():
    assert _monthly_figure(_months(1).iloc[:0]) is not None


def test_a_drag_on_a_chart_is_left_to_the_page():
    def page():
        import plotly.graph_objects as go
        from ui.components import render_chart_panel
        render_chart_panel(go.Figure(go.Bar(x=[1], y=[2])), "probe", context="Invented")
    at = AppTest.from_function(page).run(timeout=30)
    assert not at.exception
    fig = json.loads(at.get("plotly_chart")[0].proto.spec)
    assert fig["layout"]["dragmode"] is False
    from ui.theme import PLOTLY_CONFIG
    assert PLOTLY_CONFIG["showAxisDragHandles"] is False


def test_fields_are_16px_under_a_finger_inside_the_layer_that_wins():
    layer, depth = CSS[CSS.index("@layer family-inputs {"):], 0
    for i, c in enumerate(layer):
        depth += (c == "{") - (c == "}")
        if c == "}" and not depth:
            layer = layer[:i]
            break
    block = layer[layer.index("@media (pointer: coarse)"):]
    block = block[:block.index("16px !important")]
    for field in ("stSelectbox", "stMultiSelect", "stTextInput", "stDateInput", "stNumberInput", "stTextArea"):
        assert field in block


def test_the_menus_close_button_is_always_there_for_a_finger():
    rule = CSS[CSS.rindex('[data-testid="stSidebarCollapseButton"] {'):]
    assert "visibility: visible" in rule[:80]


def test_the_menu_script_never_opens_a_menu_already_closed():
    from ui.theme import _POPOVER_GUARD_HTML, _POPOVER_GUARD_JS
    assert '"' not in _POPOVER_GUARD_JS, "it is embedded in double quotes"
    assert "stSidebarNavLink" in _POPOVER_GUARD_JS and "[aria-expanded=true]" in _POPOVER_GUARD_JS
    assert _POPOVER_GUARD_JS in _POPOVER_GUARD_HTML


def test_the_chosen_window_tapped_again_stays_chosen():
    def page():
        import streamlit as st
        from ui.components import render_window_control
        render_window_control("probe")
        st.text(st.session_state["tf_selected"])
    at = AppTest.from_function(page).run(timeout=30)
    at.button_group[0].set_value(["1Y"]).run()
    assert at.text[0].value == "1Y"
    at.button_group[0].set_value([]).run()
    assert at.text[0].value == "1Y" and at.button_group[0].value in ("1Y", ["1Y"])


def test_the_menu_button_stands_on_a_bar_of_its_own():
    """4.10.1: it lay on the page. The bar is painted with a colour that exists, and is not drawn on paper."""
    rule = re.search(r'aria-expanded="false"\] ~ \* \[data-testid="stHeader"\] \{ ([^}]*)\}', CSS)[1]
    name = re.search(r"background: var\((--[\w-]+)\)", rule)[1]
    assert f"{name}:" in CSS and "height: 52px" in rule


def test_the_hosts_own_buttons_are_hidden():
    """Streamlit Cloud draws Share, star, edit and GitHub for the owner; the rest of the family hid them, Nivesa did not."""
    assert '[data-testid="stToolbarActions"] { display: none !important; }' in CSS
