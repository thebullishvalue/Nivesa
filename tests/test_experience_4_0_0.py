# -*- coding: utf-8 -*-
"""4.0.0 — the working day in the app: one place that says what needs doing, one page per bond, facts carried from
page to page, and a device that stays signed in. Invented bonds throughout."""
from __future__ import annotations

import time

import pytest

from test_3_9_0 import _goto, book  # noqa: F401
from test_app import _md, apptest  # noqa: F401


def _button(at, label):
    return next(b for b in at.button if b.label == label)


# ── a device that stays signed in ────────────────────────────────────────────
def test_a_device_token_holds_only_for_its_password_and_its_time():
    import ui.auth as a
    now = int(time.time())
    good = a._token("right", now + 86400)
    assert a._token_ok(good, "right")
    assert "right" not in good
    assert not a._token_ok(good, "changed")                                     # a new password ends every stay
    assert not a._token_ok(a._token("right", now - 1), "right")                 # over
    assert not a._token_ok(a._token("right", now + 400 * 86400), "right")       # longer than the app ever gives
    until, sig = good.split(".")
    for bad in (None, "", ".", until, f"{int(until) + 1}.{sig}", f"{until}.{'0' * 64}", f"{until}.é", f"²{until}.{sig}"):
        assert not a._token_ok(bad, "right"), bad
    assert not a._token_ok(good, "")


@pytest.mark.parametrize("cookie,left,inside", [("good", False, True), ("good", True, False),
                                                ("forged", False, False), (None, False, False)])
def test_the_cookie_opens_the_app_unless_this_session_signed_out(monkeypatch, cookie, left, inside):
    import ui.auth as a
    value = {"good": a._token("right", int(time.time()) + 86400), "forged": f"{int(time.time()) + 9999}.{'0' * 64}"}
    monkeypatch.setattr(a, "is_locked", lambda: True)
    monkeypatch.setattr(a, "configured_password", lambda: "right")
    monkeypatch.setattr(a, "_cookie", lambda: value.get(cookie))
    monkeypatch.setattr(a.st, "session_state", {a._LEFT: left})
    assert a.signed_in() is inside


# ── one page per bond ────────────────────────────────────────────────────────
def test_every_bond_has_its_page(book, apptest):  # noqa: F811
    at = apptest().run()
    _goto(at, "bond")
    box = next(s for s in at.main.get("selectbox") if s.label == "Bond")
    names = list(box.options)
    assert len(names) > 3
    for n in names:
        next(s for s in at.main.get("selectbox") if s.label == "Bond").select(n).run()
        md = _md(at)
        assert not at.exception and "could not be drawn" not in md, n
        assert n.split(" · ")[3] in md, n


def test_find_a_bond_opens_it_and_recording_starts_from_it(book, apptest):  # noqa: F811
    at = apptest().run()
    box = next(s for s in at.sidebar.get("selectbox") if s.label == "Find a bond")
    name = box.options[1]
    isin = name.split(" · ")[3]
    box.select(name).run()
    assert not at.exception and f"— {isin}" in _md(at)
    _goto(at, "bond")                    # AppTest does not follow the app to another page by itself
    _button(at, "Record a transaction").click().run()
    assert not at.exception
    assert isin in next(s for s in at.main.get("selectbox") if s.label == "Select Security").value


# ── today ────────────────────────────────────────────────────────────────────
def test_notices_are_read_in_full_on_the_overview_only(book, apptest):  # noqa: F811
    from ui.book import shell_context
    at = apptest().run()
    acts = [n for n in shell_context()["notices"] if n["kind"] == "warning"]
    md = _md(at)
    assert "Today — What Needs Doing?" in md
    for n in acts:
        assert md.count(n["title"]) == 1, n["title"]
    _goto(at, "positions")
    md = _md(at)
    assert not any(n["title"] in md for n in acts)
    lines = [e.proto.label for e in at.main.get("page_link")]
    assert (len([x for x in lines if "to act on" in x]) == 1) is bool(acts)


def test_every_notice_leads_to_a_page_that_exists(book):  # noqa: F811
    import app
    from ui.book import shell_context
    urls = {p[3] for p in app.PAGES}
    for n in shell_context()["notices"]:
        if n.get("go"):
            assert n["go"][0] in urls and n["go"][1], n


def test_facts_are_handed_over_once_and_to_one_page(monkeypatch):
    from ui import nav
    state = {nav._HANDED: ("bond", {"isin": "INE000A01011"})}
    monkeypatch.setattr(nav.st, "session_state", state)
    assert nav.handed("add-security") == {}
    assert nav.handed("bond") == {"isin": "INE000A01011"}
    assert nav.handed("bond") == {}


def test_an_empty_journal_is_not_a_change(book):  # noqa: F811
    """An empty -wal file comes and goes as connections open and close; the engine ran again on every page."""
    from pathlib import Path

    from ui.book import _signature
    wal = Path(book + "-wal")
    wal.unlink(missing_ok=True)
    before = _signature()
    wal.write_bytes(b"")
    assert _signature() == before
    wal.write_bytes(b"x" * 64)
    assert _signature() != before
    wal.unlink()
