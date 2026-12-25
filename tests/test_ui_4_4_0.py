"""4.4.0: what a refresh keeps, tables that sort, message boxes without a bar, figures that fill their row."""

import re
from pathlib import Path

import pandas as pd
import pytest

from ui import components, theme
from ui.pages import _analytics

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "ui" / "theme.css").read_text(encoding="utf-8")


@pytest.fixture
def drawn(monkeypatch):
    out = []
    monkeypatch.setattr(components, "_components_html", lambda html, **kw: out.append((html, kw)))
    return out


def test_appearance_is_the_one_kept_and_nothing_else(monkeypatch):
    for kept, want in (("Slate", "Slate"), ("Paper", "Paper"), ("", "Paper"), ("<script>", "Paper")):
        monkeypatch.setattr(theme, "kept_choice", lambda name, k=kept: k)
        assert theme.kept_appearance(("Paper", "Slate")) == want


def test_a_kept_choice_cannot_carry_script(monkeypatch):
    out = []
    monkeypatch.setattr("streamlit.components.v1.html", lambda html, **kw: out.append(html))
    theme.keep_choice("a';alert(1)//", "x</script><b>;1")
    assert "'aalert1=xscriptb1; path=/" in out[0]


def test_the_account_is_kept_as_a_code_not_a_name():
    code = _analytics._code("REKHA")
    assert re.fullmatch(r"[0-9a-f]{10}", code) and code != _analytics._code("HIMA")
    assert _analytics._code("All") == ""


def test_a_table_sorts_on_the_unrounded_value_and_has_exactly_its_height(drawn):
    df = pd.DataFrame({"issuer": list("abcde"), "cost": [1.004, 1.001, 3.0, None, 2.0]})
    components.render_data_table(df, label_col="issuer")
    html, kw = drawn[0]
    assert 'data-v="1.004"' in html and 'data-v="1.001"' in html
    assert "aria-sort" in html and ".stay" in html
    assert kw["height"] == 30 + 5 * 30 + 4


def test_a_cell_cannot_break_out_of_its_sort_value(drawn):
    components.render_data_table(pd.DataFrame({"issuer": ['a" onclick="x', "<b>"], "n": [1, 2]}), label_col="issuer")
    assert 'onclick="x"' not in drawn[0][0] and "<b>" not in drawn[0][0].split("<tbody>")[1]


def test_zero_rupees_is_not_a_gain(monkeypatch):
    out = []
    monkeypatch.setattr(components.st, "markdown", lambda html, **kw: out.append(html))
    components.render_metric_card("Received", "₹0.00", color_class="success")
    components.render_metric_card("Received", "₹0.10", color_class="success")
    assert "metric-card neutral" in out[0] and "metric-card success" in out[1]


def test_no_message_box_has_a_bar():
    block = CSS[CSS.index("A message box has no accent bar"):]
    assert ".notice, .warning-box, .hero-limit, [data-testid=\"stAlertContainer\"]" in block
    assert "border-left-width: 1px !important" in block


def test_the_turn_guard_can_be_embedded():
    assert '"' not in theme._TURN_GUARD_JS and "innerWidth" not in theme._TURN_GUARD_JS
