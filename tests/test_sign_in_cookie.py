"""What a sign-in leaves in the browser: one line that writes a cookie, for how long, and over what. The same file is in
every app of the family that signs in with a password."""
from __future__ import annotations

import re
import time

import pytest

from ui import auth, usage

PW = "a long pass phrase"


@pytest.fixture()
def ss(monkeypatch):
    out: dict = {}
    monkeypatch.setattr(auth.st, "session_state", out)
    monkeypatch.setattr(auth, "configured_password", lambda: PW)
    monkeypatch.setattr(usage, "event", lambda *a, **k: None)
    monkeypatch.setattr(auth, "_cookie", lambda *a: None)
    return out


def _until(js: str) -> int:
    return int(re.search(auth._COOKIE + r"=(\d+)\.", js).group(1))


def test_a_visit_goes_with_the_browser_and_after_half_a_day_without_use(ss):
    auth._remember(PW, False)
    js = auth._script()
    assert "max-age" not in js and "if (document.cookie" not in js
    assert abs(_until(js) - time.time() - 12 * 3600) < 5


def test_a_stay_is_thirty_days(ss):
    auth._remember(PW, True)
    js = auth._script()
    assert abs(int(re.search(r"max-age=(\d+)", js).group(1)) - 30 * 86400) < 5 and abs(_until(js) - time.time() - 30 * 86400) < 5
    assert PW not in js


def test_the_line_stands_a_minute_and_then_leaves_the_page(ss, monkeypatch):
    auth._remember(PW, True)
    assert auth._script() and auth._script()                    # the next drawing keeps it
    now = time.time()
    monkeypatch.setattr(auth.time, "time", lambda: now + 61)
    assert auth._script() == "" and auth._script() == ""


def test_a_visit_in_use_is_renewed_only_over_its_own_cookie(ss, monkeypatch):
    ss[auth._OK] = True
    auth._remember(PW, False)
    now = time.time()
    monkeypatch.setattr(auth.time, "time", lambda: now + 600)
    assert auth._script() == ""                                 # ten minutes: not yet
    monkeypatch.setattr(auth.time, "time", lambda: now + 1900)
    js = auth._script()
    assert js.startswith("if (document.cookie") and f"<= {_until(js)};" in js and "max-age" not in js
    assert abs(_until(js) - now - 1900 - 12 * 3600) < 5


def test_a_stay_is_not_cut_short_by_use(ss, monkeypatch):
    ss[auth._OK] = True
    auth._remember(PW, True)
    now = time.time()
    monkeypatch.setattr(auth.time, "time", lambda: now + 7200)
    assert auth._script() == ""


@pytest.mark.parametrize("left, stays", [(20 * 86400, True), (3600, False)])
def test_coming_back_keeps_the_day_it_ends(ss, monkeypatch, left, stays):
    until = int(time.time()) + left
    monkeypatch.setattr(auth, "_cookie", lambda *a: auth._token(PW, until))
    assert auth.signed_in() and ss[auth._STAY] is stays
    js = auth._script()
    if stays:                   # written again, to the same day
        assert _until(js) == until and js.startswith("if (document.cookie") and "max-age" in js
    else:                       # a visit goes on from now
        assert _until(js) > until and "max-age" not in js


def test_signing_out_clears_it_and_the_old_cookie_no_longer_counts(ss, monkeypatch):
    monkeypatch.setattr(auth, "_cookie", lambda *a: auth._token(PW, int(time.time()) + 86400))
    assert auth.signed_in()
    ss[auth._OK], ss[auth._LEFT] = False, True
    auth._put("")
    assert not auth.signed_in()
    js = auth._script()
    assert f"{auth._COOKIE}=; path=/; max-age=0;" in js and "if (document.cookie" not in js
