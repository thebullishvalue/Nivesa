"""
Nivesa — the sign-in gate: one shared password in front of the ledger. Signed out, the app shows its
name and the form, and nothing else; nothing of the ledger is loaded or named until it is right.

The password is read from ``NIVESA_PASSWORD`` (environment) or ``[auth] password`` in
``.streamlit/secrets.toml`` / the host's secrets panel — never from the repository. Set one wherever
the app is reachable by anyone but you: without it every page, the write forms included, is open.

  · compared in constant time (``hmac.compare_digest``);
  · after ``_FREE_TRIES`` wrong attempts in a session each further attempt waits ``_PENALTY_S`` longer;
  · "Sign out" in the rail ends the session's access, and a kept sign-in on that device;
  · every sign-in leaves a signed cookie on the device, an expiry date and its signature, never the password: for
    30 days with "Keep me signed in" (4.0.0), else until the browser is closed. A new password ends every one.

With no password configured the app runs open, as before, and the notice rail says so on every page.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time

import streamlit as st

import boot
from ui import usage
from ui.components import render_notice_rail

_OK = "_auth_ok"
_FAILS = "_auth_fails"
_FREE_TRIES = 3
_PENALTY_S = 2.0
_MAX_PENALTY_S = 10.0
#: 3.15.7: this server's failed sign-ins, whichever session made them (a fresh tab had reset the delay).
_RECENT: "list[float]" = boot.kept("wrong passwords", list)
_WINDOW_S = 900


def _recent_fails() -> int:
    _RECENT[:] = [t for t in _RECENT[-200:] if time.time() - t < _WINDOW_S]
    return len(_RECENT)


def configured_password() -> "str | None":
    """The password the app is locked with, or None when it runs open."""
    env = os.environ.get("NIVESA_PASSWORD")
    if env:
        return env
    try:
        pw = st.secrets.get("auth", {}).get("password")
    except Exception:  # noqa: BLE001 — no secrets file at all is the ordinary local case
        pw = None
    return str(pw) if pw else None


def is_locked() -> bool:
    return configured_password() is not None


def open_notice() -> "list[dict]":
    """The rail's standing caveat when no password is set (empty when one is)."""
    if is_locked():
        return []
    return [{"kind": "warning", "title": "Open",
             "body": "No password is set, so anyone who can reach this app can read and change the ledger. "
                     "Set NIVESA_PASSWORD or [auth] password in the app's secrets."}]


def signed_in() -> bool:
    """Whether this session may see the ledger (always, when no password is set)."""
    if not is_locked() or st.session_state.get(_OK):
        return True
    if not st.session_state.get(_LEFT) and _token_ok(kept := _cookie(), configured_password() or ""):
        st.session_state[_OK] = True
        _from_cookie(kept)
        usage.event("sign-in", "ok", "by this device's cookie", kept="30 days" if st.session_state[_STAY] else "this visit")
        return True
    return False


# ── a device that stays signed in (4.0.0) ──
_COOKIE = "nivesa_device"
_DAYS = 30
_KEEP = "_auth_keep"        # the cookie the browser is being given
_LEFT = "_auth_left"        # this session signed out: the cookie its connection opened with no longer counts


@st.cache_resource(show_spinner=False, max_entries=2)
def _key(pw: str) -> bytes:
    """The signing key, from the password alone: a new password ends every device's stay. Slow to derive on
    purpose, so a copied cookie is no quick way to guess the password."""
    return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), b"nivesa device sign-in", 600_000)


def _token(pw: str, until: int) -> str:
    return f"{until}.{hmac.new(_key(pw), str(until).encode(), hashlib.sha256).hexdigest()}"


def _token_ok(token: "str | None", pw: str) -> bool:
    until, _dot, _sig = (token or "").partition(".")
    if not (pw and until.isascii() and until.isdigit() and len(until) <= 12
            and time.time() < int(until) <= time.time() + (_DAYS + 1) * 86400):
        return False
    return hmac.compare_digest(str(token).encode("utf-8"), _token(pw, int(until)).encode("utf-8"))


def _cookie() -> "str | None":
    try:
        return st.context.cookies.get(_COOKIE)
    except Exception:  # noqa: BLE001 — no browser behind this run
        return None


# ── what the browser keeps ──
# As in Samhita. Every sign-in leaves a cookie, or a refresh, a lost connection or an update of the app asks for the
# password again. Asked to stay: 30 days. Not asked: a cookie without an age, which goes when the browser is closed, and
# whose token lasts half a day from the last use.
_STAY, _SINCE = "_auth_stay", "_auth_since"
_VISIT_S, _RENEW_S, _STANDS_S = 43200, 1800, 60


def _put(token: str, until: int = 0, renew: bool = False) -> None:
    """What the browser is to be given. ``renew``: only over a cookie of ours that ends no later, so a tab left open
    neither undoes a sign-out in another tab nor cuts short a longer stay."""
    left = until - time.time()
    st.session_state[_KEEP] = {"token": token, "since": time.time(), "until": until if renew else 0,
                               "age": "" if token and left <= _VISIT_S else f" max-age={max(int(left), 0)};"}


def _remember(pw: str, stay: bool, renew: bool = False) -> None:
    ss = st.session_state
    until = int(time.time()) + (_DAYS * 86400 if stay else _VISIT_S)
    ss[_STAY], ss[_SINCE] = stay, time.time()
    _put(_token(pw, until), until, renew)


def _from_cookie(token: str) -> None:
    """This device was let in by its cookie. A stay is written again to the same day (Safari drops after a week what a
    script wrote); a visit is renewed by the next page."""
    ss, until = st.session_state, int(token.partition(".")[0])
    ss[_STAY] = until - time.time() > _VISIT_S
    if ss[_STAY]:
        _put(token, until, renew=True)


def _script() -> str:
    """The line that writes the cookie. It stands on the page for a minute: one that the next drawing took away at once
    was not always run, and the device was forgotten."""
    ss = st.session_state
    if ss.get(_OK) and is_locked() and not ss.get(_STAY) and time.time() - ss.get(_SINCE, 0) > _RENEW_S:
        _remember(configured_password() or "", False, renew=True)       # in use still
    put = ss.get(_KEEP)
    if not put or time.time() - put["since"] > _STANDS_S:
        ss[_KEEP] = None
        return ""
    only = (f"if (document.cookie.split('; ').some(function (c) {{ return c.indexOf('{_COOKIE}=') === 0 && "
            f"+c.slice({len(_COOKIE) + 1}).split('.')[0] <= {put['until']}; }})) ") if put["until"] else ""
    return (f"{only}document.cookie = '{_COOKIE}={put['token']}; path=/;{put['age']} SameSite=Lax' + "
            "(location.protocol === 'https:' || parent.location.protocol === 'https:' ? '; Secure' : '');")


def render_device_cookie() -> None:
    """Write or clear the cookie this session decided on. The browser does it: Streamlit gives an app no way to
    send one. The value is digits and hex, made here."""
    from streamlit.components.v1 import html
    if not is_locked():
        return
    with st.container(key="device-cookie"):         # always there, so what follows keeps its place on the page
        if js := _script():
            html(f"<script>{js}</script>", height=0)
        else:
            st.empty()


def render_sign_in() -> None:
    """The sign-in form, a screen of its own again (4.9.0; from 3.16.0 it stood in a sidebar). The right
    password reruns the app, which then opens the ledger; a wrong one says so under the field."""
    pw = configured_password() or ""
    with st.form("signin", border=True):
        given = st.text_input("Password", type="password", key="signin_pw", autocomplete="current-password")
        keep = st.checkbox("Keep me signed in", key="signin_keep",
                           help=f"For {_DAYS} days on this device, or until you sign out. Without it you stay signed in until the browser is closed, or for half a day without use.")
        submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
    if not submitted:
        return
    fails = max(int(st.session_state.get(_FAILS, 0)), _recent_fails())
    if fails >= _FREE_TRIES:
        time.sleep(min(_MAX_PENALTY_S, _PENALTY_S * (fails - _FREE_TRIES + 1)))
    if pw and hmac.compare_digest(given.encode("utf-8"), pw.encode("utf-8")):
        st.session_state[_OK] = True
        st.session_state[_FAILS] = 0
        st.session_state[_LEFT] = False
        _remember(pw, keep)
        _RECENT.clear()
        usage.event("sign-in", "ok", kept=f"{_DAYS} days" if keep else "this visit")
        st.rerun()
    st.session_state[_FAILS] = fails + 1
    _RECENT.append(time.time())
    usage.event("sign-in", "refused", "password", why="wrong password", tries=fails + 1)
    render_notice_rail([{"kind": "danger", "title": "Not signed in", "body": "That password is not right."}])


def render_sign_out() -> None:
    """The rail's Sign out button (only when a password is set)."""
    if is_locked() and st.button("Sign out", type="secondary", width="stretch", key="signout"):
        st.session_state[_OK] = False
        st.session_state[_LEFT] = True
        _put("")
        usage.event("sign-in", "reset", "signed out")
        st.rerun()
