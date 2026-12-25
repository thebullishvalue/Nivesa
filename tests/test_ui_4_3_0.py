"""4.3.0: every page's forms, tables and buttons drawn as the app draws the rest."""
from __future__ import annotations

import ast
import pathlib

import pandas as pd
import pytest

from tests.test_app import _goto, apptest  # noqa: F401
from tests.test_audit_fixes import _md, book  # noqa: F401

PAGES = pathlib.Path(__file__).resolve().parent.parent / "ui" / "pages"


def _calls(tree, name):
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == name]


@pytest.mark.parametrize("path", sorted(PAGES.glob("*.py")), ids=lambda p: p.stem)
def test_every_form_is_a_panel_with_its_button_in_the_foot(path):
    tree = ast.parse(path.read_text())
    assert len(_calls(tree, "form")) == len(_calls(tree, "form_panel"))
    feet = [w for w in ast.walk(tree) if isinstance(w, ast.With)
            and any(isinstance(i.context_expr, ast.Call) and getattr(i.context_expr.func, "id", "") == "form_foot" for i in w.items)]
    inside = {id(c) for w in feet for c in _calls(w, "form_submit_button")}
    assert all(id(c) in inside for c in _calls(tree, "form_submit_button"))


@pytest.mark.parametrize("path", sorted(PAGES.glob("page_*.py")), ids=lambda p: p.stem)
def test_no_note_or_download_is_left_loose_under_a_table(path):
    """A table's note and its downloads stand on its own foot. Tax's file holds every table, so it stands on the strip."""
    for block in [b for n in ast.walk(ast.parse(path.read_text())) for b in (getattr(n, "body", None),) if isinstance(b, list)]:
        for a, b in zip(block, block[1:]):
            names = [getattr(getattr(getattr(x, "value", None), "func", None), "attr",
                             getattr(getattr(getattr(x, "value", None), "func", None), "id", "")) for x in (a, b)]
            assert not (names[0] == "render_table_panel" and names[1] in ("render_note", "download_button")), b.lineno


def test_the_foot_holds_the_note_and_the_buttons(monkeypatch):
    import ui.components as c
    drawn = []
    monkeypatch.setattr(c, "panel_foot", lambda key, note="": (drawn.append((key, note)), __import__("contextlib").nullcontext())[1])
    c.render_table_panel(pd.DataFrame({"a": [1]}), "t", footer="Why", actions=lambda: drawn.append("button"))
    assert drawn == [("t", "Why"), "button"]


def test_enter_in_the_edit_form_updates_and_does_not_delete(book, apptest):  # noqa: F811
    """A browser presses a form's first submit button on Enter."""
    at = apptest().run()
    _goto(at, "edit-transaction")
    box = next(s for s in at.selectbox if s.label == "Select Transaction")
    box.select(box.options[0]).run()
    assert not at.exception
    assert [b.label for b in at.button if b.label.endswith("transaction")] == ["Update transaction", "Delete transaction"]


def test_a_repayment_shows_what_was_held_and_what_it_is_per_bond(book, apptest):  # noqa: F811
    at = apptest().run()
    _goto(at, "record-transaction")
    box = next(s for s in at.selectbox if s.label == "Select Security")
    box.select(next(o for o in box.options if "Alder" in o)).run()
    next(s for s in at.selectbox if s.label == "Account").select("REKHA").run()
    next(s for s in at.selectbox if s.label == "Transaction Type").select("Principal_Repayment").run()
    md = _md(at)
    assert not at.exception and "REKHA held on" in md and "Per bond" in md


def test_policy_numbers_read_by_name_and_the_tables_apart():
    from ui.pages.page_policy import _shown
    assert _shown({"A": 5, "BBB": 3.5}) == "A 5 \u00b7 BBB 3.5"
    assert _shown([[12, 24], [24, 36]]) == "12\u201324, 24\u201336" and _shown(11.50) == "11.5"


def test_the_audit_trail_names_settings_and_contract_notes():
    from ui.pages.page_audit import _changes, _subject
    row = {"table_name": "book_settings", "row_id": "accounts", "action": "INSERT", "old_row": None,
           "new_row": '{"key": "accounts", "value": "[\\"A\\", \\"B\\"]"}'}
    assert _subject(row, {}) == "Accounts" and _changes(row) == "A, B"
    row.update(row_id="x", new_row='{"key": "coupon_tracking_from", "value": "2026-12-01"}')
    assert _subject(row, {}) == "Coupons tracked from"
    note = {"table_name": "trade_details", "row_id": "t-1", "action": "INSERT", "old_row": None,
            "new_row": '{"transaction_id": "t-1", "accrued_paid": 5}'}
    assert _subject(note, {"t-1": "Alder \u00b7 REKHA"}) == "Alder \u00b7 REKHA"
    step = {"table_name": "transactions", "row_id": "t-1", "action": "UPDATE", "old_row": '{"owns_face_adj": 0}',
            "new_row": '{"owns_face_adj": 1}'}
    assert "step-down" in _changes(step)


def test_each_month_bar_stands_over_its_name():
    from ui.pages.page_cashflows import _monthly_figure
    m = pd.DataFrame({"mo": pd.period_range("2027-01", periods=3, freq="M"), "Coupon": [1e5] * 3, "Principal": [0.0] * 3})
    f = _monthly_figure(m)
    assert all(t.xperiod == "M1" and t.xperiodalignment == "middle" for t in f.data)
    assert [str(pd.Timestamp(x).date()) for x in f.layout.xaxis.range] == ["2027-01-01", "2027-04-01"]
