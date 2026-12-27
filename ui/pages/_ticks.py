"""
Nivesa — a table whose rows are ticked (4.2.1): Coupons' "To Confirm" and Record Transaction's scheduled repayments.

It reads as every other table of the app does (panel, context line, one heading row, aligned columns, data face,
hairlines). The tables themselves are iframes and cannot hold a widget, so each row here is a checkbox whose label is
the row: one ``code`` per cell, which theme.css (section "Tick table") lays out as columns. The whole row is the
target, and a screen reader hears it in full.

Seven columns, the same in both places, in the order the check is made (4.10.0): issuer, ISIN, account; the two figures
to hold against the bank statement; then when it was due and how long it has waited.
"""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st

from ui.components import panel

#: Rows shown before the table scrolls inside its panel (and half of the next, so it is seen to go on), and what one row and the heading measure (theme.css).
_ROWS, _ROW, _HEAD = 16, 32, 34


def _cell(text: str, tone: str = "") -> str:
    mark = {"danger": "**", "warning": "*"}.get(tone, "")
    return f"{mark}`{str(text).replace('`', '')}`{mark}"


def _set_all(master: str, keys: "list[str]") -> None:
    for k in keys:
        st.session_state[k] = st.session_state[master]


def _follow(master: str, keys: "list[str]") -> None:
    """The heading's box is ticked exactly when every row is."""
    st.session_state[master] = all(st.session_state.get(k) for k in keys)


def tick_table(key: str, rows: list, *, context: str, heads: "tuple[str, ...]", cells: Callable, row_key: Callable,
               actions: Callable, turn: int = 0) -> None:
    """``rows`` as a table with a box on each and one in the heading for all of them; ``actions(ticked)`` draws the
    panel's foot. ``cells(row)`` gives the seven cells, a cell being its text or ``(text, "danger" | "warning")``.
    ``turn`` goes up after a save, so that no browser brings an old tick back."""
    keys = [row_key(r) for r in rows]
    master = f"tick-all-{key}-{turn}"
    scroll = {"height": _HEAD + _ROWS * _ROW + _ROW // 2} if len(rows) > _ROWS else {}
    with panel(f"tick-{key}", context=context):
        with st.container(key=f"ticks-{key}", gap=None, **scroll):
            with st.container(key=f"tickhead-{key}"):
                st.checkbox(" ".join(_cell(h) for h in (*heads, f"Tick all {len(rows)}")), key=master,
                            on_change=_set_all, args=(master, keys))
            for r, k in zip(rows, keys):
                st.checkbox(" ".join(_cell(*c) if isinstance(c, tuple) else _cell(c) for c in cells(r)), key=k,
                            on_change=_follow, args=(master, keys))
        with st.container(key=f"tickfoot-{key}"):
            actions([r for r, k in zip(rows, keys) if st.session_state.get(k)])


def tick_total(text: str, detail: str = "") -> None:
    """What the ticked rows add up to, on the foot's left."""
    import html
    st.markdown(f'<div class="tick-total"><b>{html.escape(text)}</b>'
                + (f'<span>{html.escape(detail)}</span>' if detail else "") + '</div>', unsafe_allow_html=True)
