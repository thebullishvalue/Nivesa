# -*- coding: utf-8 -*-
"""4.13.4: the help texts: plain words, and nothing said that the code does not do."""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from core import policy
from tests.test_audit_fixes import _goto, apptest, book  # noqa: F401 — the scratch book and the app over it

REPO = Path(__file__).resolve().parents[1]
FILES = [*sorted(REPO.glob("ui/*.py")), *sorted(REPO.glob("ui/pages/*.py")), REPO / "app.py"]
JARGON = re.compile(r"solvable|amortiz|declining balance|Macaulay|money-weighted|broken-period|consideration|metadata|"
                    r"frame the screen|row cap|full precision|the master\b", re.I)


def _text(n) -> str:
    if isinstance(n, ast.Constant):
        return str(n.value)
    if isinstance(n, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
    if isinstance(n, ast.BinOp):
        return _text(n.left) + _text(n.right)
    if isinstance(n, ast.IfExp):
        return _text(n.body) + " " + _text(n.orelse)
    return ""


def _helps(src: str):
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Call):
            yield from ((n.lineno, _text(k.value)) for k in n.keywords if k.arg in ("help", "tooltip"))
        elif isinstance(n, ast.Dict):
            yield from ((v.lineno, _text(v)) for k, v in zip(n.keys, n.values) if getattr(k, "value", "") == "tooltip")
        elif isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TOOLTIPS":
            yield from ((v.lineno, _text(v)) for v in n.value.values)


def test_help_is_in_plain_words():
    seen, bad = 0, []
    for f in FILES:
        for line, t in _helps(f.read_text(encoding="utf-8")):
            if t:
                seen += 1
                if JARGON.search(t) or not t.rstrip().endswith((".", "{}")) or not (t.lstrip()[0].isupper() or t.lstrip()[0] in "{0“"):
                    bad.append((f.name, line, t))
    assert seen > 80 and not bad, bad


def test_every_policy_number_says_what_it_does():
    from ui.pages.page_policy import _NUMBERS
    items = [i for _s, group in _NUMBERS for i in group]
    assert all(h.endswith(".") and len(h) > 20 for *_x, h in items)
    assert len({h for *_x, h in items}) == len(items)
    assert {k for k, *_ in items} <= set(policy.DEFAULTS)


def test_the_tables_named_in_the_help_can_be_typed(book, apptest):
    from ui.pages.page_policy import _IN_FORM, save_policy_numbers
    at = apptest().run()
    _goto(at, "policy")
    box = next(a for a in at.text_area if a.key == "policy-settings-text")
    names = re.search(r"The names: (.*?)\. The panels", box.help).group(1).split(", ")
    assert set(names) == set(policy.DEFAULTS) - _IN_FORM and "issuer_limit" in names
    for k in names:
        assert save_policy_numbers(json.dumps({k: policy.DEFAULTS[k]})) is None, k
    example = json.loads(box.placeholder)
    assert policy.params(example) != policy.params({}) and save_policy_numbers(box.placeholder) is None


@pytest.mark.parametrize("page, says", [("cashflows", "How far ahead the chart looks."), ("ledger", "How far back the table goes.")])
def test_the_window_says_what_it_changes_on_its_page(book, apptest, page, says):
    at = apptest().run()
    _goto(at, page)
    helps = [w.help for w in at.get("button_group") if (w.key or "").startswith("tf_")] or \
            [w.proto.help for w in at.get("button_group")]
    assert any((h or "").startswith(says) for h in helps), helps


def test_the_menu_button_and_help_marks_keep_their_ink():
    """Lost once in an edit of the rules beside them, and no test said so: the » that opens the menu on a phone was near-white on Paper."""
    css = (REPO / "ui/theme.css").read_text(encoding="utf-8")
    for rule in ('[data-testid="stExpandSidebarButton"] [data-testid="stIconMaterial"]',
                 '[data-testid="stTooltipIcon"] [data-testid="stIconMaterial"]',
                 '[data-testid="stMain"] [data-testid="stWidgetLabel"] p { color: var(--ink-secondary); }',
                 '[data-testid="stColumn"]:nth-last-child(even) .metric-card .metric-tooltip-text'):
        assert rule in css, rule
