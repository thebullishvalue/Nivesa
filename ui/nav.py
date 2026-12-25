"""Links between pages (3.14.0), and what one page hands to the next (4.0.0).

app.py registers every page as it builds the navigation; a page then points at another with a real link
instead of naming its place in the rail ("Operations → Add Security"). Outside the running app (a page
rendered on its own) nothing is registered and no link is drawn.

``go`` is a link that carries facts: the bond, the account, the units. They travel in the session, never in
the address (an address is kept in browser history and server logs). The page they are for takes them once.
The Bond page alone also reads ``?isin=``, so one bond can be bookmarked.
"""
from __future__ import annotations

import streamlit as st

_PAGES: dict = {}
_HANDED = "_handed_over"


def register(url: str, page) -> None:
    _PAGES[url] = page


def link(url: str, label: str, icon: "str | None" = None) -> None:
    """A link to the page at ``url``, labelled ``label``; nothing when that page is not registered."""
    page = _PAGES.get(url)
    if page is None:
        return
    try:
        st.page_link(page, label=label, icon=icon or ":material/arrow_forward:")
    except Exception:  # noqa: BLE001 — a link is a convenience; the page still reads without it
        pass


def open_page(url: str, **facts) -> None:
    """Go to the page at ``url`` now, handing it ``facts``. Nothing when that page is not registered."""
    page = _PAGES.get(url)
    if page is None:
        return
    st.session_state[_HANDED] = (url, facts)
    st.switch_page(page)


def go(url: str, label: str, *, key: str, **facts) -> None:
    """A button that opens the page at ``url`` with ``facts`` already filled in."""
    if url in _PAGES and st.button(label, key=key, icon=":material/arrow_forward:", type="secondary"):
        open_page(url, **facts)


def handed(url: str) -> dict:
    """What another page handed to the page at ``url``: read once, empty when it was opened plainly."""
    got = st.session_state.get(_HANDED)
    if not got or got[0] != url:
        return {}
    st.session_state.pop(_HANDED, None)
    return dict(got[1])
