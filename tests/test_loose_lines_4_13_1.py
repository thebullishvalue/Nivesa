"""4.13.1: every line stands in a box: nothing here, just saved, refused."""
import ast
import inspect
from pathlib import Path

from ui import components, notices
from ui.pages import _forms, _schedule, page_policy

PAGES = Path(__file__).resolve().parents[1] / "ui" / "pages"
BOXES = ("panel", "form_panel", "form", "container", "strip")


def _calls(tree, names):
    """(call, whether it stands inside a ``with`` that draws a box) for each call of ``names``."""
    out = []

    def walk(node, boxed):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            boxed = False
        if isinstance(node, ast.With):
            for i in node.items:
                e = i.context_expr
                f = e.func if isinstance(e, ast.Call) else e
                name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                boxed = boxed or name in BOXES
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in names:
            out.append((node, boxed))
        for c in ast.iter_child_nodes(node):
            walk(c, boxed)
    walk(tree, False)
    return out


def test_no_note_or_refusal_is_drawn_outside_a_box():
    seen = 0
    for f in sorted(PAGES.glob("*.py")):
        for call, boxed in _calls(ast.parse(f.read_text(encoding="utf-8")), {"render_note", "form_error", "form_warning"}):
            seen += 1
            # the tick tables' foot is drawn by the panel that calls these
            assert boxed or f.name == "_schedule.py" and "Not recorded" in ast.dump(call), f"{f.name}:{call.lineno}"
    assert seen > 40


def test_the_check_above_sees_a_loose_line():
    tree = ast.parse("def p():\n    with st.container(key='x'):\n        render_note('in')\n    render_note('out')\n")
    assert [b for _c, b in _calls(tree, {"render_note"})] == [True, False]


def test_refusals_after_a_form_are_in_its_panel():
    for fn in (page_policy._settings, _schedule.render_schedule_editor):
        src = inspect.getsource(fn)
        assert not [b for _c, b in _calls(ast.parse(src), {"form_error"}) if not b]


def test_not_saved_is_said_once(monkeypatch):
    said = []
    monkeypatch.setattr(notices, "post_notice", lambda *a: said.append(a))
    monkeypatch.setattr(notices, "say_here", lambda *a: said.append(a))
    notices.form_error("Not saved — the tables are not JSON")
    notices.form_error("The file could not be read.", "Not read")
    assert said[0] == said[1] == ("danger", "Not saved", "The tables are not JSON")
    assert said[2] == ("danger", "Not read", "The file could not be read.")


def test_links_and_the_market_line_stand_in_their_boxes():
    assert "with box" in inspect.getsource(components.render_empty_state)
    assert 'key="filterbar-done"' in inspect.getsource(_forms.done_strip)
    css = (PAGES.parent / "theme.css").read_text(encoding="utf-8")
    assert '[data-testid="stPageLink"] a :is(p' in css, "a page link was pale on Paper"
