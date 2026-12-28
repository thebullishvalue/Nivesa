"""
Nivesa — what the four Analytics pages share: the panel-scoped Account filter and the words a panel
uses for the slice of the book it shows.

The Account filter is 2.8.0's per-tab "Filter by Account" selectbox — the same options (All, then the
accounts that hold a position, from ``core.views.account_options``) — moved into a filterbar strip
directly above the first thing it filters, so its position states its scope.
"""

from __future__ import annotations

from hashlib import sha256

import streamlit as st

from core.views import account_options
from ui.theme import keep_choice, kept_choice

#: The command bar's scope word; a filtered panel names its account instead.
ALL_ACCOUNTS = "ALL ACCOUNTS"


#: The account last chosen on any page (4.0.0): a plain session key, so it outlives each page's own widget.
_ACCOUNT = "account_chosen"
#: ... and across a refresh (4.4.0), in this browser: a short code of the name, never the name.
_KEPT_ACCOUNT = "nivesa_account"


def _code(account: str) -> str:
    return "" if account == "All" else sha256(f"nivesa {account}".encode()).hexdigest()[:10]


def remember(key: str) -> None:
    """An Account filter's ``on_change``: the choice holds on every other page."""
    v = st.session_state.get(key)
    st.session_state[_ACCOUNT] = "All" if v in (None, "All accounts") else v


def remembered(key: str, options: list) -> None:
    """Before an Account filter is drawn: set it to the account chosen last, or to its first option (every
    account) when that one is not offered here."""
    if _ACCOUNT not in st.session_state:
        kept = kept_choice(_KEPT_ACCOUNT)
        found = next((o for o in options if kept and _code(o) == kept), None)
        if found is not None:
            st.session_state[_ACCOUNT] = found
    want = st.session_state.get(_ACCOUNT, "All")
    st.session_state[key] = want if want in options else options[0]


def account_filter(df, key: str, *, help: str = "") -> str:  # noqa: A002 — Streamlit's own name
    """The filterbar strip with the Account selectbox; returns the chosen option ('All' or an account).
    The choice is remembered across pages (4.0.0)."""
    options = account_options(df)
    remembered(key, options)
    with st.container(key="filterbar"):
        chosen = st.selectbox("Account", options, key=key, help=help or None, on_change=remember, args=(key,))
    if _ACCOUNT in st.session_state:
        keep_choice(_KEPT_ACCOUNT, _code(st.session_state[_ACCOUNT]))
    return chosen


def scope_of(acct: str) -> str:
    """The panel-context word for a filter choice: ALL ACCOUNTS, or the account's name."""
    return ALL_ACCOUNTS if acct == "All" else str(acct).upper()


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n:,} {word if n == 1 else (many or word + 's')}"


def matches(df, text: str):
    """Which rows' issuer or ISIN contain ``text`` as typed (4.2.0). The Securities search read it as a pattern, so an
    opening bracket, as in "(India)", stopped the page."""
    q = " ".join(text.split()).casefold()
    return (df["issuer"].astype(str).str.casefold().str.contains(q, regex=False)
            | df["isin"].astype(str).str.casefold().str.contains(q, regex=False))


#: The ladder's buckets as they are read (4.13.7: a chart's legend, axis and table had the code's own "0-3M" and "5Y+").
BUCKET_NAMES = {"0-3M": "0–3 months", "3-6M": "3–6 months", "6-12M": "6–12 months", "1-2Y": "1–2 years", "2-3Y": "2–3 years",
                "3-5Y": "3–5 years", "5Y+": "Over 5 years"}


def bucket_name(bucket) -> str:
    return BUCKET_NAMES.get(str(bucket), str(bucket))
