# -*- coding: utf-8 -*-
"""4.0.0 — the working day in the app: one place that says what needs doing, and a device that stays signed in. Invented bonds throughout."""
from __future__ import annotations

import time

import pytest

from test_3_9_0 import _goto, book  # noqa: F401
from test_app import _md, apptest  # noqa: F401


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


# ── today ────────────────────────────────────────────────────────────────────
def test_notices_are_read_in_full_on_the_overview_only(book, apptest):  # noqa: F811
    from ui.book import shell_context
    at = apptest().run()
    acts = [n for n in shell_context()["notices"] if n["kind"] == "warning"]
    md = _md(at)
    assert "Today — What Needs Doing?" in md
    assert not at.main.get("button")                    # 4.0.1: the notices are read, with no buttons beside them
    for n in acts:
        assert md.count(n["title"]) == 1, n["title"]
    _goto(at, "positions")
    md = _md(at)
    assert not any(n["title"] in md for n in acts)
    assert not at.main.get("page_link")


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


# ── coupons: the sections in the order the work is done (4.0.2) ─────────────
def _heads(at):
    import re
    md = _md(at).replace("\u00a0", " ")
    return [x for x in ("Did the Interest Arrive?", "To Confirm",
                        "The coupons confirmed as received", "Tracking Date") if re.search(re.escape(x), md)], md


def test_coupon_sections_follow_the_work(book, apptest):  # noqa: F811
    from datetime import date, timedelta

    from core.coupons import confirm_coupons, coupon_status, set_tracking_from
    from core.extras import extras_init
    extras_init()
    set_tracking_from(date.today() + timedelta(days=20))      # not started: the date, and nothing else
    at = apptest().run()
    _goto(at, "coupons")
    seen, md = _heads(at)
    assert not at.exception and seen == ["Did the Interest Arrive?", "Tracking Date"]
    import re
    m = re.search(r"The next is .*? on (\d\d \w{3} \d{4})", md)
    from datetime import datetime
    assert m and datetime.strptime(m[1], "%d %b %Y").date() >= date.today() + timedelta(days=20)
    set_tracking_from(date.today() - timedelta(days=200))
    cs = coupon_status()
    r = cs[cs["status"] == "late"].iloc[0]
    confirm_coupons([(r["bond_id"], r["account"], r["due_date"], r["amount"], None)])
    at = apptest().run()
    _goto(at, "coupons")
    seen, md = _heads(at)
    want = ["Did the Interest Arrive?", "To Confirm", "The coupons confirmed as received", "Tracking Date"]
    assert not at.exception and seen == want
    assert [md.index(x) for x in want] == sorted(md.index(x) for x in want)
    # 4.2.1: one table; those past the grace days stand above those inside them
    late = ["*`" in c.label for c in at.checkbox if c.label.count("`") == 14]
    assert late and late == sorted(late, reverse=True)


# ── every other page: the general before the detail, the read before the change (4.0.3) ─────────────────────
@pytest.mark.parametrize("url,order", [
    ("maturity", ["When Does Capital Come Back?", "The Ladder", "Cash Coming Back", "Bond by Bond"]),
    ("issuers", ["Where Is the Book Concentrated?", "Concentration by Issuer", "Concentration by Group",
                 "Security by Security", "Credit Quality and Sectors"]),
    ("tax", ["What Is Taxable", "By account", "Interest by security", "Accrued interest paid on purchases",
             "Realized gains"]),
    ("policy", ["Is the Book Within Policy?", "Limits and Targets", "Family and Accounts", "Policy Numbers", "IN USE",
                "Change a number"]),
    ("edit-security", ["Edit Security", "Correct This Bond", "Terms · ISIN", "Payment terms", "Issuer group"]),
])
def test_sections_are_in_the_order_they_are_used(book, apptest, url, order):  # noqa: F811
    import html
    import re
    at = apptest().run()
    _goto(at, url)
    if url == "edit-security":
        box = next(s for s in at.selectbox if s.label == "Select Security")
        box.select(box.options[0]).run()
    assert not at.exception
    heads = [re.sub(r"<[^>]+>", " ", html.unescape(re.sub(r'<span class="phrase">(.*?)</span>', r"\1", m.value)).replace("\xa0", " ")) for m in at.main.markdown
             if 'class="section-hdr' in m.value or 'class="sub-head"' in m.value or 'class="panel-hdr' in m.value]
    at_ = [next((i for i, h in enumerate(heads) if h.strip() == x),
                next((i for i, h in enumerate(heads) if x in h), None)) for x in order]
    assert None not in at_, (order, heads)
    assert at_ == sorted(at_) and len(set(at_)) == len(at_), heads
