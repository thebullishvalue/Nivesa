"""
Nivesa — the sign-in gate: one shared password in front of the ledger. Signed out, the app shows its
landing page with the form in the sidebar; nothing of the ledger is loaded or named until it is right.

The password is read from ``NIVESA_PASSWORD`` (environment) or ``[auth] password`` in
``.streamlit/secrets.toml`` / the host's secrets panel — never from the repository. Set one wherever
the app is reachable by anyone but you: without it every page, the write forms included, is open.

  · compared in constant time (``hmac.compare_digest``);
  · after ``_FREE_TRIES`` wrong attempts in a session each further attempt waits ``_PENALTY_S`` longer;
  · "Sign out" in the rail ends the session's access, and a kept sign-in on that device;
  · "Keep me signed in" leaves a signed cookie on the device for 30 days (4.0.0): an expiry date and its
    signature, never the password. A new password ends every one.

With no password configured the app runs open, as before, and the notice rail says so on every page.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time

import streamlit as st

from core.config import logger
from ui.components import render_notice_rail

_OK = "_auth_ok"
_FAILS = "_auth_fails"
_FREE_TRIES = 3
_PENALTY_S = 2.0
_MAX_PENALTY_S = 10.0
#: 3.15.7: this server's failed sign-ins, whichever session made them (a fresh tab had reset the delay).
_RECENT: "list[float]" = []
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
    if not st.session_state.get(_LEFT) and _token_ok(_cookie(), configured_password() or ""):
        st.session_state[_OK] = True
        logger.info("Signed in by a trusted device.")
        return True
    return False


# ── a device that stays signed in (4.0.0) ──
_COOKIE = "nivesa_device"
_DAYS = 30
_KEEP = "_auth_keep"        # this session was asked to be kept: its cookie is written on the pages that follow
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


def render_device_cookie() -> None:
    """Write or clear the cookie this session decided on. The browser does it: Streamlit gives an app no way to
    send one. The value is digits and hex, made here."""
    from streamlit.components.v1 import html
    keep = st.session_state.get(_KEEP)
    if not keep and not st.session_state.get(_LEFT):
        return
    value, age = (keep, _DAYS * 86400) if keep else ("", 0)
    with st.container(key="device-cookie"):
        html(f"<script>document.cookie = '{_COOKIE}={value}; path=/; max-age={age}; SameSite=Lax' + "
             "(location.protocol === 'https:' || parent.location.protocol === 'https:' ? '; Secure' : '');</script>",
             height=0)


def render_sign_in() -> None:
    """The sign-in form, in the landing page's sidebar (3.16.0; it had been a screen of its own). The right
    password reruns the app, which then opens the ledger; a wrong one says so under the field."""
    pw = configured_password() or ""
    st.markdown('<div class="sidebar-title">Sign in</div>', unsafe_allow_html=True)
    with st.form("signin", border=False):
        given = st.text_input("Password", type="password", key="signin_pw")
        keep = st.checkbox("Keep me signed in", key="signin_keep",
                           help=f"On this device, for {_DAYS} days or until you sign out. Leave it off on a shared one.")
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
        st.session_state[_KEEP] = _token(pw, int(time.time()) + _DAYS * 86400) if keep else None
        _RECENT.clear()
        logger.info("Sign-in succeeded.")
        st.rerun()
    st.session_state[_FAILS] = fails + 1
    _RECENT.append(time.time())
    logger.warning(f"Sign-in failed ({fails + 1} in this session).")
    render_notice_rail([{"kind": "danger", "title": "Not signed in", "body": "That password is not right."}])


def render_sign_out() -> None:
    """The rail's Sign out button (only when a password is set)."""
    if is_locked() and st.button("Sign out", type="secondary", width="stretch", key="signout"):
        st.session_state[_OK] = False
        st.session_state[_KEEP] = None
        st.session_state[_LEFT] = True
        st.rerun()
