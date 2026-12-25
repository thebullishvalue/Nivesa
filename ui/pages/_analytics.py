"""
Nivesa — what the four Analytics pages share: the panel-scoped Account filter and the words a panel
uses for the slice of the book it shows.

The Account filter is 2.8.0's per-tab "Filter by Account" selectbox — the same options (All, then the
accounts that hold a position, from ``core.views.account_options``) — moved into a filterbar strip
directly above the first thing it filters, so its position states its scope.
"""

from __future__ import annotations

import streamlit as st

from core.views import account_options

#: The command bar's scope word; a filtered panel names its account instead.
ALL_ACCOUNTS = "ALL ACCOUNTS"


#: The account last chosen on any page (4.0.0): a plain session key, so it outlives each page's own widget.
_ACCOUNT = "account_chosen"


def remember(key: str) -> None:
    """An Account filter's ``on_change``: the choice holds on every other page."""
    v = st.session_state.get(key)
    st.session_state[_ACCOUNT] = "All" if v in (None, "All accounts") else v


def remembered(key: str, options: list) -> None:
    """Before an Account filter is drawn: set it to the account chosen last, or to its first option (every
    account) when that one is not offered here."""
    want = st.session_state.get(_ACCOUNT, "All")
    st.session_state[key] = want if want in options else options[0]


def account_filter(df, key: str, *, help: str = "") -> str:  # noqa: A002 — Streamlit's own name
    """The filterbar strip with the Account selectbox; returns the chosen option ('All' or an account).
    The choice is remembered across pages (4.0.0)."""
    options = account_options(df)
    remembered(key, options)
    with st.container(key="filterbar"):
        return st.selectbox("Account", options, key=key, help=help or None, on_change=remember, args=(key,))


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
