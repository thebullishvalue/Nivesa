"""Links between pages (3.14.0).

app.py registers every page as it builds the navigation; a page then points at another with a real link
instead of naming its place in the rail ("Operations → Add Security"). Outside the running app (a page
rendered on its own) nothing is registered and no link is drawn.
"""
from __future__ import annotations

import streamlit as st

_PAGES: dict = {}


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
