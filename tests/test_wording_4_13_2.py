# -*- coding: utf-8 -*-
"""4.13.2: what the pages say. Every message is read from the code: plain words, one way to name a page, no program
error in place of a sentence, no title repeated under itself, and a count that agrees with its noun."""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FILES = sorted([*REPO.glob("ui/*.py"), *REPO.glob("ui/pages/*.py"), *REPO.glob("core/*.py"), REPO / "app.py"])
CALLS = ("form_error", "form_warning", "set_notification", "say_here", "render_note", "render_empty_state",
         "render_section_header", "done_strip")


def _text(node) -> str:
    """A string as it is written, with {} for each value put in it."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else ""
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    if isinstance(node, ast.BinOp):
        return _text(node.left) + _text(node.right)
    if isinstance(node, ast.IfExp):
        return _text(node.body)
    return "{}"


def _strings(tree):
    """Every string of a file that is not a docstring."""
    docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    inner = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
    for n in ast.walk(tree):
        if isinstance(n, (ast.Constant, ast.JoinedStr)) and id(n) not in docs and id(n) not in inner and _text(n):
            yield n.lineno, _text(n)


def faults(src: str) -> "list[tuple[int, str, str]]":
    tree, out = ast.parse(src), []
    for line, t in _strings(tree):
        if re.search(r"(Operations|Records|Analytics|Watch|Policy|Edit Security) → [A-Z]", t):
            out.append((line, "a page is named Section · Page", t))
        if re.search(r"\b(metadata|par value|negative holdings|Insufficient)\b", t) and " " in t.strip():
            out.append((line, "a word of the program, not the reader's", t))
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and getattr(n.func, "id", "") in CALLS and n.args):
            continue
        said = [_text(a) for a in n.args if _text(a).strip("{}")]
        for t in said:
            if re.search(r"[A-Za-z0-9)}]!(\s|$)", t):
                out.append((n.lineno, "an exclamation mark", t))
            if re.match(r"(Not (saved|updated|removed|added|recorded|deleted)\b|\w+ (failed|rejected|not added|update failed))", t) \
                    and n.func.id in ("form_error", "form_warning") and t != _text(n.args[-1]):
                out.append((n.lineno, "the title said again", t))
            if re.search(r"(failed|not added|not saved|rejected): \{\}$", t, re.I):
                out.append((n.lineno, "a program error for a message", t))
        if n.func.id in ("render_empty_state", "render_section_header") and _text(n.args[0]).endswith("."):
            out.append((n.lineno, "a heading ends without a full stop", _text(n.args[0])))
        if n.func.id == "form_error" and isinstance(n.args[0], ast.Call) and getattr(n.args[0].func, "id", "") == "str":
            out.append((n.lineno, "a program error for a message", "str(e)"))
    return out


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(REPO)))
def test_what_the_pages_say(path):
    assert not faults(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("bad", [
    'form_error(f"Update failed: {e}")', 'form_error("Transaction rejected. No.", "x")', 'set_notification("Sell recorded!")',
    'x = "under Operations → Coupons"', 'render_empty_state("No future cashflows to project.", "b")',
    'form_error("Insufficient units")', 'form_error(str(e))'])
def test_the_reading_finds_what_it_looks_for(bad):
    assert faults(bad)


@pytest.mark.parametrize("text, said", [
    ('{"step": 0}', "“Amount step” must be above zero."),
    ('{"family_floor": 13, "family_cushion": 12}', "“Family floor” (13) is above “Family cushion” (12)."),
    ('{"family_floor": "x"}', "“Family floor” must be a number."),
    ('{"min_rating"', "Not valid JSON: look at line 1, column 14."),
])
def test_a_policy_refusal_names_the_field_on_the_form(text, said):
    from ui.pages.page_policy import save_policy_numbers
    assert save_policy_numbers(text) == said


def test_a_schedule_refused_beside_something_saved_is_still_said():
    """The page is drawn again after a save, and a refusal written on the old page was gone before it was read."""
    src = (REPO / "ui/pages/page_import.py").read_text(encoding="utf-8")
    assert 'set_notification(why, "error", title="Not applied") if done' in src


def test_a_notice_carries_its_own_title(monkeypatch):
    import streamlit as st

    from ui import notices
    monkeypatch.setattr(st, "session_state", {})
    notices.set_notification("Gone.", title="Deleted")
    notices.set_notification("Kept.")
    assert [n["title"] for n in next(iter(st.session_state.values()))] == ["Deleted", None]


def test_a_refusal_of_nothing_held_does_not_count_to_zero():
    from ui.pages._forms import too_few, too_much
    assert too_few("REKHA", 0, 3) == "REKHA holds none of this bond, so none can be sold."
    assert too_few("REKHA", 1, 3) == "REKHA holds 1 bond of this issue, so 3 cannot be sold."
    assert too_much("REKHA", 0.0, 500) == "REKHA is owed no principal on this bond."
    assert too_much("REKHA", 400, 500) == "₹500.00 is more than the ₹400.00 of principal REKHA is still owed on this bond."
