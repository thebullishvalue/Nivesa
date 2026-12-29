"""
Nivesa — the UI's components: the design-system primitives (vendored verbatim from Tattva 2.8.0
"Graphite" by way of Nishkarsh 2.5) plus the escaping / formatting helpers.
निवेसा · Bond Portfolio Ledger

Every function here emits markup for classes defined in ui/theme.css and nothing else: no
inline colours, no inline type (the only inline values are data — a bar width, the tape's
duration). If a component needs a new look, the rule belongs in the stylesheet, so Paper keeps
working as a token swap.

Honesty rules that bind every caller (spec §4):
  · ``esc()`` every interpolated data/user string; ``render_note``, ``render_notice_rail`` and
    ``render_control_hint`` escape for you, ``render_empty_state``/``render_interpretation_card``
    bodies and panel footers accept trusted inline HTML — escape what you put in them;
  · missing numbers render "—", never "nan"/"None"/"N/A" (``fmt``, ``signed``, ``num``).
Nothing here computes a number about the book: values come from ``core.views`` and are only
formatted, sorted, windowed or worded.

Changes from Nishkarsh 2.5 (renames and the ledger's needs only): brand mark split NIV/ESA;
``render_top_bar`` names its eyebrow ("Book") and takes a pre-formatted value (rupees are
Indian-grouped, not ``1,234.56``); ``render_ticker`` reads the projected-cashflow tape from
``core.views.tape_items``; ``render_data_table`` takes per-column formatters (``col_format``) so
rupee columns keep Nivesa's grouping while staying numeric (right-aligned, sign-coloured), and can
keep the FIRST ``max_rows`` (newest-first ledgers); the window control's options are this module's
own ``WINDOWS``. The engine-specific read card and edge panel are not carried.
"""

from __future__ import annotations

import datetime as _dt
import html as html_mod
import re as _re
import math
import re
from contextlib import contextmanager as _contextmanager
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
from streamlit.components.v1 import html as _components_html



# ═══════════════════════════════════════════════════════════════════════
#  ESCAPING + NUMBER FORMATTING
# ═══════════════════════════════════════════════════════════════════════

def _nice(text: str) -> str:
    from core.formatting import nice_dates
    return nice_dates(text)


def esc(x) -> str:
    """HTML-escape ANY data/user string before it reaches ``unsafe_allow_html``."""
    return html_mod.escape("" if x is None else str(x), quote=True)


def num(x) -> float | None:
    """``x`` as a finite float, else None (bool, None, NaN, ±inf, non-numeric → None)."""
    if x is None or isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def fmt(x, spec: str = "+.2f", dash: str = "—", suffix: str = "") -> str:
    """Format a number; every None / NaN / inf / garbage renders as ``dash`` (never "+nan")."""
    v = num(x)
    if v is None:
        return dash
    try:
        return format(v, spec) + suffix
    except (TypeError, ValueError):
        return dash


def _d(x) -> dict:
    return x if isinstance(x, dict) else {}


def _list(x) -> list:
    return list(x) if isinstance(x, (list, tuple)) else []


def _str(x, default: str = "") -> str:
    if x is None or isinstance(x, (float, int)) and num(x) is None:
        return default
    s = str(x).strip()
    return s if s and s.lower() not in ("nan", "none", "inf", "-inf", "+inf") else default


def _date(x) -> str:
    """'YYYY-MM-DD…' strings (or timestamps) only; anything else → ''."""
    if hasattr(x, "strftime"):
        try:
            return x.strftime("%Y-%m-%d")
        except (TypeError, ValueError):
            return ""
    s = x.strip() if isinstance(x, str) else ""
    return s[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", s) else ""


def pretty_date(x) -> str:
    """'2026-11-09' → '9 Nov 2026'; anything unparseable → '—'."""
    d = _date(x)
    if not d:
        return "—"
    try:
        dt = datetime.strptime(d, "%Y-%m-%d")
    except ValueError:
        return "—"
    return f"{dt.day} {dt:%b %Y}"


def asof_date(x) -> str:
    """The command bar's as-of form: '2026-11-09' → '09 Nov 2026'; unparseable → ''."""
    d = _date(x)
    if not d:
        return ""
    try:
        return datetime.strptime(d, "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        return ""


def signed(x, spec: str = "+.2f") -> str:
    """``fmt`` with a typographic minus (−) for display; a value that rounds to zero carries no sign."""
    v, plain = num(x), spec.replace("+", "")
    try:
        if v is not None and float(fmt(v, plain).replace(",", "")) == 0:
            return fmt(0.0, plain)
    except ValueError:
        pass
    return fmt(x, spec).replace("-", "−")


def plural(n, word: str) -> str:
    v = num(n)
    if v is None:
        return f"— {word}s"
    k = int(round(v))
    return f"{k:,} {word}" + ("" if k == 1 else "s")
def tone_of(x, band: float = 0.0) -> str:
    """Metric-card tone by sign of a bullish-positive quantity: success / danger / neutral."""
    v = num(x)
    if v is None:
        return "neutral"
    return "success" if v > band else "danger" if v < -band else "neutral"


# ── SVG Icons (inline, no external deps) — with ARIA labels for accessibility

ICONS = {
    "chart":      '<svg aria-label="Chart icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>',
    "cube":       '<svg aria-label="Cube icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/></svg>',
    "target":     '<svg aria-label="Target icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/></svg>',
    "layers":     '<svg aria-label="Layers icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>',
    "bar-chart":  '<svg aria-label="Bar chart icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>',
    "activity":   '<svg aria-label="Activity icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>',
    "crosshair":  '<svg aria-label="Crosshair icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="12" cy="12" r="10"/><line x1="22" y1="12" x2="18" y2="12"/><line x1="6" y1="12" x2="2" y2="12"/><line x1="12" y1="6" x2="12" y2="2"/><line x1="12" y1="22" x2="12" y2="18"/></svg>',
    "cpu":        '<svg aria-label="CPU icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="4" y="4" width="16" height="16" rx="2" ry="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/><line x1="20" y1="9" x2="23" y2="9"/><line x1="20" y1="14" x2="23" y2="14"/><line x1="1" y1="9" x2="4" y2="9"/><line x1="1" y1="14" x2="4" y2="14"/></svg>',
    "zap":        '<svg aria-label="Zap icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    "shield":     '<svg aria-label="Shield icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
    "grid":       '<svg aria-label="Grid icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/></svg>',
    "database":   '<svg aria-label="Database icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/></svg>',
    "trending":   '<svg aria-label="Trending icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><polyline points="23 6 13.5 15.5 8.5 10.5 1 18"/><polyline points="17 6 23 6 23 12"/></svg>',
    "eye":        '<svg aria-label="Eye icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>',
    "play":       '<svg aria-label="Play icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><polygon points="10 8 16 12 10 16 10 8"/></svg>',
    "chevron-right": '<svg aria-label="Expand icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="9 18 15 12 9 6"/></svg>',
    "sun":        '<svg aria-label="Light mode icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>',
    "moon":       '<svg aria-label="Dark mode icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>',
    "download":   '<svg aria-label="Download icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>',
    "briefcase":  '<svg aria-label="Portfolio icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2" y="7" width="20" height="14" rx="2" ry="2"/><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/></svg>',
    "compass":    '<svg aria-label="Regime icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="12" cy="12" r="10"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/></svg>',
    "rocket":     '<svg aria-label="Strong Bull icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09z"/><path d="m12 15-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-3 11a22.35 22.35 0 0 1-4 2z"/><path d="M9 12H4s.55-3.03 2-4.5c1.62-1.63 5-2.5 5-2.5"/><path d="M12 15v5s3.03-.55 4.5-2c1.63-1.62 2.5-5 2.5-5"/></svg>',
    "trending-up": '<svg aria-label="Bull icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>',
    "trending-down": '<svg aria-label="Bear icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 17 13.5 8.5 8.5 13.5 2 7"/><polyline points="16 17 22 17 22 11"/></svg>',
    "arrow-up-right": '<svg aria-label="Weak Bull icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><line x1="7" y1="17" x2="17" y2="7"/><polyline points="7 7 17 7 17 17"/></svg>',
    "arrow-down-right": '<svg aria-label="Weak Bear icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><line x1="7" y1="7" x2="17" y2="17"/><polyline points="17 7 17 17 7 17"/></svg>',
    "arrow-up":   '<svg aria-label="Up" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="19" x2="12" y2="5"/><polyline points="5 12 12 5 19 12"/></svg>',
    "arrow-down": '<svg aria-label="Down" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="5" x2="12" y2="19"/><polyline points="19 12 12 19 5 12"/></svg>',
    "move-horizontal": '<svg aria-label="Chop icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="18 8 22 12 18 16"/><polyline points="6 8 2 12 6 16"/><line x1="2" y1="12" x2="22" y2="12"/></svg>',
    "alert-triangle": '<svg aria-label="Crisis icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    "help-circle": '<svg aria-label="Unknown icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    "circle":     '<svg aria-label="Circle" role="img" viewBox="0 0 24 24" fill="currentColor" stroke="none"><circle cx="12" cy="12" r="10"/></svg>',
    "check-circle": '<svg aria-label="Check" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>',
    "scale":      '<svg aria-label="Weighting icon" role="img" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="m16 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="m2 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="M7 21h10"/><path d="M12 3v18"/><path d="M3 7h18"/></svg>',
}


#: The app's single icon drawing style. Every icon is normalised to these by
#: ``get_icon`` regardless of what its own SVG literal declares — the set was
#: pasted in over time and carries three different stroke weights and a mix of
#: butt/round terminals, which is exactly how an icon set stops reading as a
#: set. One weight, round terminals, no fills.
ICON_STROKE = 1.6
_ICON_LINECAP = "round"


def get_icon(name: str, size: int = 18, stroke_width: float | None = None) -> str:
    """Return an SVG icon normalised to the app's one icon style.

    ``stroke_width`` is accepted for call sites that predate ``ICON_STROKE``
    but is deliberately clamped: the two callers that passed 1.8 and 2 were
    drawing the same icons as everything else, one and two notches heavier,
    inside components that sat side by side.
    """
    import re
    base_svg = ICONS.get(name, ICONS["chart"])

    # Strip whatever the literal declared, so the result cannot inherit a
    # per-icon weight or terminal style.
    # Only on the outer <svg> tag: <rect> carries its own width/height, and
    # stripping those drew the cpu / grid / briefcase icons blank or dotted.
    head, sep, body = base_svg.partition(">")
    for attr in ("width", "height", "stroke-width", "stroke-linecap", "stroke-linejoin"):
        head = re.sub(rf'\s+{attr}="[^"]*"', "", head)
    for attr in ("stroke-width", "stroke-linecap", "stroke-linejoin"):
        body = re.sub(rf'\s+{attr}="[^"]*"', "", body)
    base_svg = head + sep + body

    sw = ICON_STROKE if stroke_width is None else min(float(stroke_width), 1.75)
    return base_svg.replace(
        "<svg",
        f'<svg width="{size}" height="{size}" stroke-width="{sw}" '
        f'stroke-linecap="{_ICON_LINECAP}" stroke-linejoin="{_ICON_LINECAP}"',
    )



def render_section_header(
    title: str,
    description: str = "",
    icon: str = "chart",
    accent: str = "",
) -> None:
    """Render a styled section header with icon, title, and optional description.

    Args:
        title: Section title (rendered uppercase).
        description: Optional one-line description below title.
        icon: Key from ICONS dict.
        accent: CSS color class — "", "cyan", "emerald", "violet", "rose".
    """
    svg = get_icon(icon, size=16)
    icon_class = f"icon {accent}" if accent else "icon"
    hdr_class = f"section-hdr {accent}" if accent else "section-hdr"
    # `.desc` is a DIRECT child of the header, not nested inside `.text`. The
    # header is a two-row grid — icon and title on row 1, description on row 2
    # under the title — and a nested description is not a grid item, so it
    # could not be placed and fell back to flowing under the title with its
    # own margin. That is the gap that made the subtitle read as a detached
    # paragraph.
    from core.formatting import nice_dates
    desc_html = f'<div class="desc">{_glue(html_mod.escape(nice_dates(description)))}</div>' if description else ""
    st.markdown(
        f'<div class="{hdr_class}">'
        f'<div class="{icon_class}">{svg}</div>'
        f'<div class="text"><h3>{_glue(html_mod.escape(title))}</h3></div>'
        f'{desc_html}'
        f'</div>',
        unsafe_allow_html=True,
    )


def render_sub_header(title: str) -> None:
    """A labelled division INSIDE a section — one tier below a section header.

    Mono micro-label, no icon, no rule. Used where a section has two named
    parts (Diagnostics' "Importance Over Time" above its history table), which
    the tab files had been hand-rolling as inline-styled divs at three
    different sizes.
    """
    st.markdown(f'<div class="sub-head">{_glue(html_mod.escape(title))}</div>',
                unsafe_allow_html=True)


def render_control_hint(text: str) -> None:
    """Render the canonical terse helper caption beneath a control.

    This is the single source of truth for the "sub-control hint" tier — the
    uppercase micro-caption used by e.g. the rail's "Shared Google Sheet ·
    CSV export" hint. Use it instead of ``st.caption``
    for control helper text so the sidebar/tab fine-print stays one coherent
    visual hierarchy. Keep the text terse and ``·``-separated.
    """
    st.markdown(
        f'<div class="control-hint">{_glue(html_mod.escape(text))}</div>',
        unsafe_allow_html=True,
    )


def render_note(*lines: str) -> None:
    """The one caption tier — a note under a chart, table or control.

    Replaces bare ``st.caption`` everywhere. Streamlit's caption renders in
    its own sans face at its own size with its own margin, so eight of them
    scattered across four tab files read as eight different kinds of aside.
    This is the same object as ``render_control_hint`` (identical styling on
    purpose) named for its other use, so a reader of the tab code does not
    have to know that "control hint" also means "chart footnote".

    Escapes its text (Tattva 2.8.0 did not; Nivesa notes carry data). Several lines are facts of one box, each broken at its dots.
    """
    from core.formatting import nice_dates
    st.markdown(
        "".join(f'<div class="control-hint">{_phrases(nice_dates(x)) if len(lines) > 1 else _glue(html_mod.escape(nice_dates(str(x))))}</div>'
                for x in lines),
        unsafe_allow_html=True,
    )


# ═══════════════════════════════════════════════════════════════════════
#  PANEL SYSTEM — one anatomy for every framed thing in the app
# ═══════════════════════════════════════════════════════════════════════
#
# A panel is: header (title / context, meta and chip right) · body · footer.
# Charts, tables and embedded iframes all use it, so a screen mixing them
# reads as one grid instead of as several products sharing a page.
#
# It is a real ``st.container`` rather than an HTML string because the body
# holds WIDGETS — a Plotly figure, a components.v1 iframe — which no amount
# of markdown can wrap. The container carries `key="panel-<id>"`, and
# theme.css styles `[class*="st-key-panel-"]`.

def _glue(html: str) -> str:
    """Running text that breaks after a dot, never before it, and never inside a date, a "\u2265 1" or a rupee figure."""
    html = re.sub(r"(\u20b9[\d.,]+) (L|Cr)\b", "\\1\u00a0\\2", html)
    html = re.sub(r"\b(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b(?: (\d{4}|\d{2})\b(?![.,:]\d))?",
                  lambda m: "\u00a0".join(g for g in m.groups() if g), html)
    html = re.sub(r"(?:(?<= )([A-Za-z]) )?([\u2265\u2264]) (?=[\d\u20b9])",
                  lambda m: (m[1] + "\u00a0" if m[1] else "") + m[2] + "\u00a0", html)
    html = re.sub(r"(?<=[ (])([tp]) (?=[+\u2212-]?\d)", "\\1\u00a0", html)
    return re.sub(r"([+\u2212-])\u20b9", "\\1\u2060\u20b9", html).replace(" \u00b7 ", "\u00a0\u00b7 ")


def _own_case(html: str) -> str:
    """Escaped heading text whose Greek letters keep their case: headings are set in capitals, and σ became Σ, a sum."""
    # The mono face draws a combining hat beside its letter, so the hat is laid over it.
    html = re.sub(r"([α-ω])\u0302", r'\1<span style="position:absolute;left:0">ˆ</span>', html)
    return re.sub(r"[α-ω](<span [^>]*>ˆ</span>)?", r'<span style="text-transform:none;position:relative">\g<0></span>', html)


def _phrases(text) -> str:
    """Escaped, with each part of "A · B · C" kept whole, so a line that wraps breaks at a dot."""
    parts = _own_case(html_mod.escape(str(text))).split(" · ")
    if len(parts) == 1:
        return parts[0]
    return " ".join(f'<span class="phrase">{p}{chr(0xa0) + "·" if i < len(parts) - 1 else ""}</span>'
                    for i, p in enumerate(parts))


def render_panel_header(
    title: str = "",
    *,
    context: str = "",
    meta: str = "",
    chip: "tuple[str, str] | None" = None,
) -> None:
    """Render a panel header.

    ``title`` — what the panel shows. Omit it when the section header
    directly above already names the panel; a panel header that restates the
    section header is a second title, not a header.
    ``context`` — the panel's own metadata (instrument, window, units).
    ``meta``/``chip`` — right-aligned status: as-of, source, freshness.
    """
    if not (title or context or meta or chip):
        return
    left = ""
    if title:
        left += f'<span class="ph-title">{html_mod.escape(title)}</span>'
    if context:
        from core.formatting import nice_dates
        left += f'<span class="ph-context">{_phrases(nice_dates(context))}</span>'
    right = ""
    if meta:
        right += f'<span>{html_mod.escape(meta)}</span>'
    if chip:
        right += render_chip(chip[0], chip[1], as_html=True) or ""
    st.markdown(
        f'<div class="panel-hdr"><div class="ph-left">{left}</div>'
        f'<div class="ph-right{" on" if right else ""}">{right}</div></div>',
        unsafe_allow_html=True,
    )


@_contextmanager
def panel(
    key: str,
    title: str = "",
    *,
    context: str = "",
    meta: str = "",
    chip: "tuple[str, str] | None" = None,
    footer: str = "",
    window: "bool | str" = False,
    actions=None,
):
    """Context manager wrapping any content in the shared panel chrome.

    ``actions`` (4.3.0) draws the buttons that act on what the panel holds, such as a table's downloads, on
    the panel's foot band; ``footer`` then stands on the same band, to their left.

    ``with panel("fvo-fairvalue", context="GOLD · 6M"): st.plotly_chart(...)``

    Use it directly for anything that is neither a chart nor a table (an
    embedded widget, a bespoke layout) so that thing still belongs to the
    system rather than sitting on the page unframed.
    """
    with st.container(key=f"panel-{key}"):
        if window:
            # A widget cannot live inside the header's HTML string, so the
            # header and the control are emitted as two siblings of one
            # container, and `.st-key-panelrow-*` turns that container's
            # vertical block into a centred row. Columns were the obvious
            # choice here and the wrong one: `stColumn` computes to zero
            # height, so the header hung 8px off the control's centre line and
            # no amount of override CSS pulled it back. Siblings in a single
            # flex row centre against each other by construction.
            with st.container(key=f"panelrow-{key}"):
                render_panel_header(title, context=context, meta=meta, chip=chip)
                render_window_control(key, window)
        else:
            render_panel_header(title, context=context, meta=meta, chip=chip)
        yield
        if actions:
            with panel_foot(key, footer):
                actions()
        elif footer:
            from core.formatting import nice_dates
            st.markdown(f'<div class="panel-foot">{nice_dates(footer)}</div>', unsafe_allow_html=True)


def panel_foot(key: str, note: str = ""):
    """The band that closes a panel holding something to press: ``note`` (escaped HTML) on the left, what the
    caller draws on the right (4.3.0). One foot for tables' downloads and for forms' submit buttons."""
    from core.formatting import nice_dates
    foot = st.container(key=f"footband-{key}", horizontal=True, gap="small", vertical_alignment="center",
                        horizontal_alignment="right")
    if note:
        foot.markdown(f'<div class="foot-note">{_glue(nice_dates(note))}</div>', unsafe_allow_html=True)
    return foot


def default_chart_context(units: str = "", windowed: bool = True) -> str:
    """The context line every chart panel gets for free: instrument · window.

    Read from session state rather than threaded through every call site,
    which is both less plumbing and strictly more correct — a context built
    from the same keys the command bar reads cannot disagree with it.

    ``windowed=False`` for panels the chart window does not frame (an edge
    graded over the whole history, today's driver snapshot): they used to
    print "6M" in their header like every other panel, a claim about the
    data on them that was false.
    """
    parts = [
        str(st.session_state.get("active_target", "") or "").upper(),
        str(st.session_state.get("tf_selected", "") or "") if windowed else "full history",
    ]
    if units:
        parts.append(units)
    return " · ".join(p for p in parts if p)


def render_chart_panel(
    fig,
    key: str,
    title: str = "",
    *,
    units: str = "",
    context: str | None = None,
    meta: str = "",
    chip: "tuple[str, str] | None" = None,
    footer: str = "",
    window: "bool | str" = False,
    windowed: bool = True,
) -> None:
    """Render a Plotly figure inside the shared panel chrome.

    The ONE way a chart reaches the screen in this app. Every call passes the
    same ``PLOTLY_CONFIG``, which is what removes the stock Plotly toolbar and
    its logo — previously eighteen of the app's charts shipped Plotly's own
    chrome, complete with a link out to plotly.com.

    ``title`` is normally EMPTY. Every chart in Nivesa already sits under a
    ``render_section_header`` that names it and explains how to read it; a
    panel title would be that title again, four pixels lower. What the section
    header cannot say is which instrument and window the plot is actually
    drawn on, so that is what the panel header carries — supplied
    automatically from session state, with ``units`` appended.
    """
    from ui.theme import PLOTLY_CONFIG, fix_hover_formats   # local: avoids a circular import
    ctx = default_chart_context(units, windowed) if context is None else context
    with panel(key, title, context=ctx, meta=meta, chip=chip, footer=footer,
               window=window):
        fix_hover_formats(fig)
        # 4.9.5: a finger passing over a chart drew a zoom box and the page stood still. A drag does nothing until
        # Zoom or Pan is chosen in the chart's toolbar.
        fig.update_layout(dragmode=False)
        st.plotly_chart(fig, width="stretch", key=f"chart-{key}", config=PLOTLY_CONFIG)


#: Calendar span of each chart window. Charts cut on calendar time (a 6M
#: window is six calendar months whatever the instrument's session count);
#: TIMEFRAME_TRADING_DAYS is the same windows in sessions, for the one path
#: that has no dates. Keyed identically — asserted — so the two cannot drift.
_WINDOW_MONTHS = {"3M": 3, "6M": 6, "1Y": 12, "2Y": 24}


#: The window options, in control order ("ALL" = no cut).
WINDOWS = (*_WINDOW_MONTHS, "ALL")


def window_cutoff(last, tf: str | None):
    """First date shown under chart window ``tf`` ending at ``last``; None = all."""
    if not tf or tf not in _WINDOW_MONTHS or last is None or pd.isna(last):
        return None
    return pd.Timestamp(last) - pd.DateOffset(months=_WINDOW_MONTHS[tf])


def render_window_control(key: str = "window", said: "str | bool" = "") -> None:
    """The chart-window selector, rendered inside a panel header.

    It used to sit in a toolbar strip docked under the command bar — page
    chrome, physically distant from the thing it changes. A control that
    reframes a chart belongs ON that chart, so it now renders in the panel
    header, right-aligned opposite the panel's context line.

    All charts on a page share one window, so exactly one panel per page
    carries the control (``render_chart_panel(..., window=True)``). It writes
    the shared ``tf_selected`` key that the page's series filtering reads.
    """
    options = list(WINDOWS)
    if st.session_state.get("tf_selected") not in options:
        st.session_state["tf_selected"] = "6M"
    # The choice lives in a plain session key (tf_selected); each panel's control only shows it.
    # As the widget's own key, the choice was dropped on any page that does not draw the control
    # (Streamlit deletes the state of a widget a run does not reach, and keys a widget by page),
    # so a window picked on one page came back as the default after a visit to another. Each
    # panel's control now has its own key, starts from the choice and writes it back, and the
    # chosen segment cannot be clicked off.
    choice = st.session_state["tf_selected"]
    wkey = f"tf_{key}"

    st.session_state[wkey] = choice      # the lit segment pressed again gives None: it stays lit (no default: Streamlit then warns)

    def _sync() -> None:
        picked = st.session_state.get(wkey)
        if picked is not None:
            st.session_state["tf_selected"] = picked

    picked = st.segmented_control(
        "Window", options, key=wkey, label_visibility="collapsed", on_change=_sync,
        # 4.13.4: what it changes is the page's to say: Cashflows looks ahead and its table stays, the Ledger looks back
        help=said if isinstance(said, str) and said else "How much time the chart shows.",
    )
    if picked != choice:            # the chosen segment clicked off, or a stale state: show the choice
        del st.session_state[wkey]
        st.rerun()


def render_table_panel(
    df,
    key: str,
    title: str = "",
    *,
    units: str = "",
    context: str | None = None,
    meta: str = "",
    chip: "tuple[str, str] | None" = None,
    footer: str = "",
    window: "bool | str" = False,
    windowed: bool = True,
    actions=None,
    **table_kwargs,
) -> None:
    """Render a DataFrame inside the shared panel chrome.

    Same header anatomy — and the same ``units``/``context`` contract — as
    ``render_chart_panel``, deliberately, so a table and a chart sitting side
    by side are visibly the same kind of object.

    ``units`` MUST be declared here rather than left to ``**table_kwargs``:
    without it, every ``units=`` at a call site fell through to
    ``render_data_table``, which has no such parameter, and the page died with
    ``render_data_table() got an unexpected keyword argument 'units'``.
    Remaining kwargs still pass through to the table renderer.
    """
    ctx = default_chart_context(units, windowed) if context is None else context
    with panel(key, title, context=ctx, meta=meta, chip=chip, footer=footer,
               window=window, actions=actions):
        render_data_table(df, **table_kwargs)



def render_chip(label: str, tone: str = "neutral", *, as_html: bool = False) -> str | None:
    """Render (or return) a status chip — one badge system for the whole app.

    ``tone``: ``accent`` / ``success`` / ``danger`` / ``warning`` / ``info`` /
    ``neutral``. Used for analog-tier badges, session/freshness state, and
    any other "state in a word" reading (previously several one-off HTML
    blocks with their own colour logic). Pass ``as_html=True`` to get the raw
    ``<span>`` back for composition inside a larger ``st.markdown`` call
    (e.g. ``render_top_bar``) instead of rendering it standalone.
    """
    html = f'<span class="chip chip-{html_mod.escape(tone)}">{html_mod.escape(label)}</span>'
    if as_html:
        return html
    st.markdown(html, unsafe_allow_html=True)
    return None


def _figure(value) -> str:
    """A card's value, with its longest word's length: theme.css sets the row smaller when that would not fit."""
    text = str(value)
    longest = min(20, max((len(word) for word in text.split(" ")), default=0))
    return f'<h2 class="n{longest}" data-n="{longest}"><span>{html_mod.escape(text)}</span></h2>'


def render_metric_card(
    label: str,
    value: str,
    subtext: str = "",
    color_class: str = "neutral",
    tooltip: str = "",
    icon: str = "",
) -> None:
    """Render a terminal-styled metric card with optional tooltip.

    Args:
        label: Card label (rendered uppercase).
        value: Primary metric value.
        subtext: Optional secondary description below value.
        color_class: Semantic color — "neutral", "success", "danger", "warning", "info", "violet".
        tooltip: Optional hover explanation text.
        icon: Optional ICONS key — small icon inlined before the label.
    """
    # 4.4.0: a figure that reads zero is not a gain or a loss, so it is not drawn as one.
    if color_class in ("success", "danger") and "₹" in value and not _NONZERO.search(value):
        color_class = "neutral"
    tooltip_html = ""
    if tooltip:
        tooltip_html = (
            f'<div class="metric-tooltip" data-tooltip="{html_mod.escape(tooltip)}">'
            f'<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">'
            f'<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/>'
            f'<line x1="12" y1="17" x2="12.01" y2="17"/></svg>'
            f'<span class="metric-tooltip-text">{html_mod.escape(tooltip)}</span>'
            f'</div>'
        )

    sub_metric_html = f'<div class="sub-metric">{_glue(html_mod.escape(subtext))}</div>' if subtext else ""
    icon_html = f'<span class="card-icon">{get_icon(icon, size=12)}</span> ' if icon else ""
    st.markdown(
        f'<div class="metric-card {html_mod.escape(color_class)}">'
        f'<span class="label">{icon_html}{_own_case(_glue(html_mod.escape(label)))}</span>'
        f"{_figure(value)}"
        f"{sub_metric_html}"
        f"{tooltip_html}"
        f"</div>",
        unsafe_allow_html=True,
    )


def render_kpi_strip(items: list[dict], *, max_cols: int = 5, key: str = "kpi-strip") -> None:
    """Lay out ``render_metric_card`` items in rows of at most ``max_cols``.

    Each item is the keyword set ``render_metric_card`` takes: ``label``,
    ``value``, and optionally ``subtext``/``color_class``/``tooltip``/
    ``icon``. Used for the Overview page's KPI row — caps row width so cards
    never squeeze past legibility (wraps to a second row instead of the
    6-wide layouts elsewhere in the app that get tight on narrow viewports).
    """
    if not items:
        return
    with st.container(key=key):
        for i in range(0, len(items), max_cols):
            row = items[i:i + max_cols]
            cols = st.columns(len(row), gap="small")
            for c, item in zip(cols, row):
                with c:
                    from core.formatting import nice_dates
                    render_metric_card(
                        label=item.get("label", ""),
                        value=nice_dates(item.get("value", "")),
                        subtext=nice_dates(item.get("subtext", "")),
                        color_class=item.get("color_class", "neutral"),
                        tooltip=item.get("tooltip", ""),
                        icon=item.get("icon", ""),
                    )



def render_header(title: str, tagline: str, split: int = 3) -> None:
    """Render the cold-start masthead.

    Stacked, not inline: the mark reads at display size on its own line and
    the tagline sits under it as a rule-delimited subtitle. Inline (the
    previous arrangement) the two competed for the same optical line and the
    mark ended up the same size as a section heading — which is what a
    masthead must not be, since it is the only thing on a cold-start screen
    that says what the application is.
    """
    head, tail = (title[:split], title[split:]) if len(title) > split else (title, "")
    st.markdown(
        f'<div class="premium-header">'
        f'<div class="title">{html_mod.escape(head)}'
        f'<span class="accent-ink">{html_mod.escape(tail)}</span></div>'
        f'<div class="tagline">{html_mod.escape(tagline)}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def render_nav_brand(title: str = "NIVESA", tagline: str = "निवेसा · Bond Portfolio Ledger",
                     split: int = 3) -> None:
    """Render the control rail's brand block.

    The mark is split so the second half carries the accent — a product mark
    that is one flat colour reads as a heading, not as a mark. Left-aligned
    (not centred) because everything below it in the rail is left-aligned,
    and a centred mark over a left-aligned column is the single most common
    tell of a template. NIVESA splits as Tattva's mark does, 3 / rest: NIV | ESA.
    """
    head, tail = (title[:split], title[split:]) if len(title) > split else (title, "")
    own, _, what = tagline.partition(" · ")
    st.markdown(
        f'<div class="nav-brand">'
        f'<div class="mark">{html_mod.escape(head)}'
        f'<span class="accent-ink">{html_mod.escape(tail)}</span></div>'
        f'<div class="tagline"><span>{html_mod.escape(own)}</span><span class="what"> · {html_mod.escape(what)}</span></div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def _short(words: "str | tuple[str, str] | None") -> str:
    """A fact's shorter name, and shorter value, for the band alone: the bar itself does not show them."""
    label, value = words if isinstance(words, tuple) else (words, "")
    return "".join(f'<span class="{c}">{html_mod.escape(w)}</span>' for c, w in (("cb-short", label), ("cb-brief", value)) if w)


def render_top_bar(
    *,
    target: str = "",
    eyebrow: str = "Book",
    value_text: str = "",
    price: float | None = None,
    change_pct: float | None = None,
    status_label: str = "",
    status_tone: str = "neutral",
    meta: str = "",
    meta_items: "list[tuple[str, str]] | None" = None,
    open_strip: bool = False,
    band: "dict[str, str | tuple[str, str]] | None" = None,
    band_keep: bool = False,
) -> None:
    """Render the command bar — the first element on every page.

    Reading order left to right is *identity → value → trust*: which book,
    what it is worth, and whether anything in it needs attention. Nothing
    renders above this bar except the tape; notices hang below it in the
    notice rail, so the book is always the first thing on screen.

    ``eyebrow``/``target`` name what the bar describes ("Book" · "ALL
    ACCOUNTS"). ``value_text`` is the headline value, pre-formatted by the
    caller (Nivesa's rupees are Indian-grouped, so the component does not
    format them); ``price``/``change_pct`` remain for a quoted instrument and
    print ``1,234.56 ▲ 0.42%``. ``status_label``/``status_tone`` render as one
    chip; ``meta_items`` are the facts, a row of key/value cells; ``meta`` is
    the legacy single-caption form and is folded into them.

    ``band`` names the facts that go up with the headline value to the band over the page once this bar has scrolled away
    (theme.py, _BAND_JS), each with the shorter label it takes there ("" for its own), or that and a shorter value for a phone. ``band_keep``: the status is not
    about the data's age, so on a phone it does not take a fact's place.
    """
    instrument_html = ""
    if target:
        instrument_html = (
            f'<div class="cb-instrument">'
            f'<span class="eyebrow">{html_mod.escape(eyebrow)}</span>'
            f'<span class="sym">{_phrases(target)}</span>'
            f'</div>'
        )
    quote_html = ""
    if value_text:
        quote_html = f'<div class="cb-quote"><span class="px">{html_mod.escape(value_text)}</span></div>'
    elif price is not None and num(price) is not None:
        # `change_pct` is in PERCENT POINTS (-0.42 == -0.42%). Arrow carries the
        # sign, so the number is unsigned; direction is never colour alone.
        chg = change_pct if change_pct is not None else 0.0
        chg_cls = "up" if chg > 0.005 else "down" if chg < -0.005 else "flat"
        arrow = "▲" if chg_cls == "up" else "▼" if chg_cls == "down" else "▬"
        chg_html = (
            f'<span class="chg {chg_cls}">{arrow} {abs(chg):.2f}%</span>'
            if change_pct is not None else ""
        )
        quote_html = f'<div class="cb-quote"><span class="px">{price:,.2f}</span>{chg_html}</div>'

    items = list(meta_items or [])
    band = band or {}
    if meta:
        items.append(("As of", meta.replace("As of ", "")))
    meta_html = "".join(
        f'<div class="cb-meta{" lead" * (k in band)}"><span class="k">{html_mod.escape(str(k))}</span>'
        f'{_short(band.get(k))}'
        f'<span class="v">{_phrases(v)}</span></div>'
        for k, v in items if v
    )
    chip_html = render_chip(status_label, status_tone, as_html=True) if status_label else ""
    status_html = f'<div class="cb-status">{chip_html}</div>' if chip_html else ""
    facts_html = f'<div class="cb-facts of{meta_html.count("cb-meta")}">{meta_html}</div>' if meta_html else ""
    open_cls = " open" if open_strip else ""
    st.markdown(
        f'<div class="command-bar{open_cls}{" keep" * band_keep}"><div class="cb-in">'
        f'<div class="cb-head">'
        f'<div class="cb-brand"><span class="mark">NIV<span class="accent-ink">ESA</span></span>'
        f'<span class="sub">निवेसा</span></div>'
        f'{instrument_html}{quote_html}'
        f'{status_html}'
        f'</div>'
        f'{facts_html}'
        f'</div></div>',
        unsafe_allow_html=True,
    )


def render_notice_rail(notices: "list[dict] | None") -> None:
    """Render queued data-quality notices as a compact rail under the chrome.

    Each notice is ``{"kind": "warning"|"info", "title": str, "body": str}``.
    These used to render as full-width boxes at the very top of the page —
    three of them (stale source, partial session, carried-forward
    predictors) pushed the instrument itself below the fold, so on exactly
    the days the data most needed scrutiny the interface led with an apology
    instead of a price. One row each, severity on the left rule, title and
    explanation on one line: same information, a third of the vertical cost,
    and now BELOW the thing it qualifies rather than above it. Bodies are escaped
    (they carry run warnings, which can quote sheet text).
    """
    if not notices:
        return
    rows = "".join(
        f'<div class="notice {html_mod.escape(n.get("kind", "info"))}">'
        f'<div class="n-title">{html_mod.escape(n.get("title", ""))}</div>'
        f'<div class="n-body">{_glue(html_mod.escape(_nice(str(n.get("body", "")))))}</div>'
        f'</div>'
        for n in notices
    )
    st.markdown(f'<div class="notice-rail">{rows}</div>', unsafe_allow_html=True)


def render_rail_readout(rows: "list[tuple[str, str, str]]") -> None:
    """Render the rail's session readout — ``(label, value, tone)`` rows.

    ``tone`` is "" / "accent" / "long" / "short" / "caution". Values are
    right-aligned and tabular so a changed number is seen rather than read.
    """
    if not rows:
        return
    body = "".join(
        f'<div class="row"><span class="k">{html_mod.escape(str(k))}</span>'
        f'<span class="v {html_mod.escape(tone)}">{html_mod.escape(str(v))}</span></div>'
        for k, v, tone in rows
    )
    st.markdown(f'<div class="rail-readout">{body}</div>', unsafe_allow_html=True)



def render_ticker(tape: "list[dict] | None", seconds_per_item: float = 3.6) -> None:
    """Render the running tape: the book's next projected cashflows, nearest first.

    ``tape`` is ``[{date, issuer, amount, leg}]`` from ``core.views.tape_items`` —
    ``14 NOV · ISSUER  ₹15,000 ▲ CPN`` — every leg an inflow (▲, the long hue). No
    arithmetic here beyond laying the items out. Omitted when nothing is projected.

    The track is emitted TWICE and animated to -50%, which is what makes the loop
    seamless — at the moment the first copy leaves the viewport the second is exactly
    where the first began. Duration scales with item count (never under 40s) so the
    scroll speed stays constant. Direction is carried by the arrow glyph as well as by
    colour (red/green deficiency).
    """
    items: list[str] = []
    for it in tape or []:
        if not isinstance(it, dict):
            continue
        d, issuer, amount, leg = (_str(it.get(k)) for k in ("date", "issuer", "amount", "leg"))
        if not (d and issuer and amount and leg):
            continue
        items.append(
            f'<span class="tt-item">'
            f'<span class="tt-sym">{html_mod.escape(d)} · {html_mod.escape(issuer)}</span>'
            f'<span class="tt-px">{html_mod.escape(amount)}</span>'
            f'<span class="tt-chg up" data-arrow="▲">{html_mod.escape(leg)}</span>'
            f'</span><span class="tt-sep">|</span>'
        )
    if not items:
        return
    run = "".join(items)
    duration = max(40.0, len(items) * float(seconds_per_item))
    st.markdown(
        f'<div class="ticker" role="marquee" aria-label="Next projected cashflows">'
        f'<details class="tt-hold"><summary aria-label="Pause the tape" title="Pause the tape"></summary></details>'
        f'<div class="tt-track" style="--tt-duration:{duration:.0f}s">{run}<span class="tt-copy" aria-hidden="true">{run}</span></div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def render_empty_state(
    title: str,
    body: str,
    *,
    eyebrow: str = "",
    action_label: str = "",
    go: "tuple[tuple[str, str], ...]" = (),
) -> None:
    """Render a professional, icon-free empty/degraded state.

    One system for every "nothing to show yet" moment in the app — cold
    start (no data loaded), "no weights yet", "no usable precedent", short-
    history guards — rather than each tab hand-rolling its own notice.
    ``body`` may carry simple inline HTML (``<strong>``, line breaks), same
    convention as ``render_interpretation_card``. ``action_label`` is a short
    hint at what to do next (e.g. "Pick a target in the sidebar, then Run
    Analysis"), not a real button — the actual control lives wherever it
    already does (sidebar, etc.); this just points at it.
    """
    eyebrow_html = f'<div class="es-eyebrow">{html_mod.escape(eyebrow)}</div>' if eyebrow else ""
    action_html = f'<div class="es-action">{html_mod.escape(action_label)}</div>' if action_label else ""
    box = st.container(border=True, key=f"emptybox-{re.sub('[^a-z]+', '-', title.lower())}") if go else st
    box.markdown(
        f'<div class="empty-state">'
        f'{eyebrow_html}'
        f'<div class="es-title">{html_mod.escape(title)}</div>'
        f'<div class="es-body">{body}</div>'
        f'{action_html}'
        f'</div>',
        unsafe_allow_html=True,
    )
    if go:  # real links to the pages the hint names (3.14.0)
        from ui import nav
        with box, st.container(horizontal=True, gap="medium"):      # in the box: under it they were loose on the page
            for url, label in go:
                nav.link(url, label)


def render_info_box(title: str, content: str, color: str = "cyan") -> None:
    """Render an info box. ``color`` is applied as a modifier class (cyan / amber /
    emerald / rose / violet) so callers can theme it; was previously ignored."""
    st.markdown(
        f'<div class="info-box {html_mod.escape(color)}">'
        f"<h4>{html_mod.escape(title)}</h4>"
        f"<p>{_glue(html_mod.escape(content))}</p>"
        f"</div>",
        unsafe_allow_html=True,
    )


def render_interpretation_card(
    title: str,
    body: str,
    color: str = "neutral",
) -> None:
    """Render a state-aware interpretation card — terminal readout style.

    Args:
        title: Short state label (e.g. "NEUTRAL", "STRONG OVERSOLD").
        body: One-paragraph explanation (raw HTML allowed — caller is trusted).
        color: Semantic color — "neutral", "success", "danger", "warning", "info".
    """
    st.markdown(
        f'<div class="interp-card {html_mod.escape(color)}">'
        f'<div class="interp-title">{html_mod.escape(title)}</div>'
        f'<div class="interp-body">{body}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )



# ── Data-table styling tokens ──────────────────────────────────────────
# render_data_table renders into an isolated components.v1.html iframe, which
# does NOT inherit the app's CSS variables — so the theme values it needs are
# mirrored here as literals, in BOTH a dark and light set. Any change to the
# corresponding --token in theme.css/ui.theme.LIGHT_TOKENS has to be made
# here too; there is no way around that while the table lives in an iframe,
# and a stale colour here is the visible symptom. Header rule/hover use the
# primary ACCENT (not amber — amber is caution/warning only in this system).
_TABLE_TOKENS_DARK = {
    "ink_primary":   "#E1E7F0",   # --ink
    "ink_tertiary":  "#B0B9C6",   # --ink-tertiary
    "border":        "rgba(255, 255, 255, 0.14)",   # --line
    "border_subtle": "rgba(255, 255, 255, 0.07)",   # --line-faint
    "accent":        "#9DBDF9",   # --accent
    "emerald":       "#5CDDBB",   # --long   (positive numeric cells)
    "rose":          "#F4A39C",   # --short  (negative numeric cells)
    "accent_border": "rgba(157, 189, 249, 0.34)",
    "accent_hover":  "rgba(157, 189, 249, 0.08)",
    "row_odd":       "rgba(255, 255, 255, 0.015)",
    "row_even":      "transparent",
    "surface_a":     "#1C2025",   # --surface-1
    "surface_b":     "#1C2025",
    "header_a":      "#262B32",   # --surface-2
    "header_b":      "#262B32",
}
_TABLE_TOKENS_LIGHT = {
    "ink_primary":   "#141920",   # --ink
    "ink_tertiary":  "#444E5B",   # --ink-tertiary
    "border":        "rgba(15, 23, 42, 0.18)",   # --line
    "border_subtle": "rgba(15, 23, 42, 0.08)",   # --line-faint
    "accent":        "#114C8C",   # --accent
    "emerald":       "#07594A",   # --long   (positive numeric cells)
    "rose":          "#8A1F3B",   # --short  (negative numeric cells)
    "accent_border": "rgba(17, 76, 140, 0.34)",
    "accent_hover":  "rgba(17, 76, 140, 0.08)",
    "row_odd":       "rgba(15, 23, 42, 0.022)",
    "row_even":      "transparent",
    "surface_a":     "#FFFFFF",   # --surface-1
    "surface_b":     "#FFFFFF",
    "header_a":      "#F3F5F8",   # --surface-2
    "header_b":      "#F3F5F8",
}


def _table_tokens() -> dict:
    """Active-theme token set for the iframe-isolated data table."""
    return _TABLE_TOKENS_LIGHT if st.session_state.get("theme") == "light" else _TABLE_TOKENS_DARK

#: Webfont the iframe must import for itself, for the same isolation reason.
_TABLE_FONTS = ("https://fonts.googleapis.com/css2?"
                "family=JetBrains+Mono:wght@400..700&display=swap")

#: The signs those files leave out, ₹ among them: the page's own block (ui/theme.css, SIGNS).
_TABLE_SIGNS = _re.search(r"/\* SIGNS.*?\*/(.*?)/\* end of SIGNS", Path(__file__).with_name("theme.css").read_text(encoding="utf-8"), _re.S)[1]



def _fmt_cell(value, precision: int) -> str:
    """Format one cell value for display (NaN → em dash; floats to `precision`).

    Dates render date-only: the book is a DAILY ledger, so a Timestamp's
    ``00:00:00`` time component is noise — never shown.
    """
    if value is None or (isinstance(value, str) and not value.strip()):    # an empty cell says so
        return "—"
    # Date-only for any datetime-like (pd.Timestamp subclasses datetime.date).
    if isinstance(value, (pd.Timestamp, _dt.date)):
        try:
            if pd.isna(value):
                return "—"
        except (TypeError, ValueError):
            pass
        return value.strftime("%d %b %Y")   # 3.9.0: as every form and note writes a date
    # Signed figures carry the typographic minus (U+2212), as every family table writes them;
    # a hyphen between digits (a date, a range) is not a sign and stays.
    if isinstance(value, float):
        if value != value:            # NaN
            return "—"
        s = f"{value:,.{precision}f}"
        if not _NONZERO.search(s):                 # rounds to zero: no sign, as it takes no colour
            s = s.lstrip("-")
        return s.replace("-", "\u2212")
    if isinstance(value, (int,)) and not isinstance(value, bool):
        return f"{value:,}".replace("-", "\u2212")
    try:
        if pd.isna(value):
            return "—"
    except (TypeError, ValueError):
        pass
    from core.formatting import nice_dates
    return _SIGNED.sub("\u2212", html_mod.escape(nice_dates(str(value))))


_SIGNED = _re.compile(r"(?<![\w.])-(?=[₹$€£]?\d)")     # a hyphen-minus that signs a number (or a ₹ amount)
_NONZERO = _re.compile(r"[1-9]")                  # a figure with no other digit reads as zero


# A number written as text: optional sign or ≈/±, optional currency, digits with
# separators and decimals, an optional unit (%, ×, σ, pts, pp, L, Cr, y, d …), optionally a
# range to a second such number, optionally a parenthetical ("1,625.48 (−14.5%)").
# y and d are the book's years and days ("2.26y", "446d"): a Before-and-After column with an average
# life in it had read as text, its percentages set left.
import re as _nre
_NUM = r"[+\-−±≈~]?\s*[₹$]?\s*\d[\d,]*(?:\.\d+)?\s*(?:%|×|x|σ|pts|pp|bps|u|L|Cr|K|M|B|y|d)?"
_NUM_TEXT = _nre.compile(rf"^{_NUM}(?:\s*–\s*{_NUM})?(?:\s*\([^)]*\))?$")
_EMPTY_TEXT = {"", "—", "–", "-"}


def _is_numeric_text(s: "pd.Series") -> bool:
    """Is this object column a column of numbers written as text?

    Every non-empty value must read as a number (dashes for missing are allowed),
    and at least one must be present: a column of dashes is not evidence either way.
    """
    if s.dtype != object:
        return False
    seen = False
    for v in s:
        if v is None or (isinstance(v, float) and v != v):
            continue
        if not isinstance(v, str):
            return False
        t = v.strip()
        if t in _EMPTY_TEXT:
            continue
        if not _NUM_TEXT.match(t):
            return False
        seen = True
    return seen


# Column-name tokens that must stay UPPER-CASE when a raw column name is
# prettified into a professional header ("MSF_Osc" → "MSF Osc", not "Msf Osc").
# (Deliberately NOT including "OSC" — an oscillator column reads more
# professionally as "Osc" than "OSC", matching the source design.)
_HEADER_ACRONYMS = {
    "RSI", "MA", "MSF", "MMR", "VAP", "IC", "HR", "HMM", "GARCH", "CUSUM",
    "ADF", "KPSS", "DDM", "OU", "PCA", "US", "FX", "ID", "N", "T", "Z", "R2",
    "OHLC", "OHLCV", "ATR", "MACD", "EMA", "SMA", "YTC", "ISIN", "WA", "CF",
}


def _prettify_header(name: str) -> str:
    """Turn a raw column/field name into a professional table header.

    ``divergence_type`` → ``Divergence Type``; ``MSF_Osc`` → ``MSF Osc``;
    ``Change_Point`` → ``Change Point``; ``val_ic`` → ``Val IC``. Already-clean
    headers ("Buy Avg Δ", "Period") pass through with only per-word acronym
    casing applied.
    """
    raw = str(name).replace("_", " ").strip()
    if not raw:
        return ""
    out = []
    for word in raw.split():
        up = word.upper()
        if up in _HEADER_ACRONYMS:
            out.append(up)
        elif word.isupper() and len(word) <= 4:   # keep short all-caps as-is
            out.append(word)
        elif any(ch.isdigit() for ch in word) and word.isupper():
            out.append(word)
        else:
            out.append(word[:1].upper() + word[1:])
        # Preserve non-alphanumeric tokens verbatim (Δ, %, etc.)
        if not word[:1].isalnum() or "α" <= word[:1] <= "ω":
            out[-1] = word
    return " ".join(out)


def _sort_key(val) -> str:
    """The unrounded value of a cell, for the headings to sort on (`_table_extras`)."""
    return f' data-v="{html_mod.escape(str(val), quote=True)}"'


def _table_extras(t: dict) -> str:
    """What every table can do, added to its frame: headings sort their column in the browser, on the unrounded
    values, and a name in the first column stays in view when the table scrolls sideways.

    A number starts from its largest and a name from A; a second press turns it round and a third gives the table's
    own order back. A dash is always last. A table of fewer than four rows, or one with a rule across it (history
    above today), keeps its order. A first column wider than half the frame does not stay: it would hide the rest.

    Where the table is wider than its frame, on a tablet and a computer, the column that names the row stays in view
    wherever it stands (``data-pin``); a long name or explanation is wrapped, where it had run on one line for up to
    eight screens, and the explanations share the room the figures leave, so that a row is seen whole where it can be;
    and the frame grows with the rows (to ``data-most``). A phone is as before."""
    css = f"""
    th button {{ all:unset; cursor:pointer; }}
    th button:hover, th[aria-sort] button {{ color:{t['ink_primary']}; }}
    th button:focus-visible {{ outline:2px solid {t['accent']}; outline-offset:3px; border-radius:2px; }}
    th[aria-sort=ascending] button::after {{ content:" \u2191"; }}
    th[aria-sort=descending] button::after {{ content:" \u2193"; }}
    @media (pointer:coarse) {{ th button {{ padding:8px 0; margin:-8px 0; }} }}
    .stay td.lbl:first-child {{ position:sticky; left:0; z-index:1; background:{t['surface_a']}; }}
    .stay th.lbl:first-child {{ left:0; z-index:3; }}
    .stay tbody tr:hover td.lbl:first-child {{ background:linear-gradient({t['accent_hover']},{t['accent_hover']}),{t['surface_a']}; }}
    .stay tr.past td.lbl:first-child, .tab tr.past td.pin {{ opacity:1; color:{t['ink_tertiary']}; }}   /* see-through, it had let the row slide under its text */
    .tab td.pin {{ position:sticky; left:0; z-index:1; background:{t['surface_a']}; box-shadow:1px 0 0 {t['border_subtle']}; }}
    .tab th.pin {{ left:0; z-index:3; box-shadow:1px 0 0 {t['border_subtle']}; }}
    .tab tbody tr:hover td.pin {{ background:linear-gradient({t['accent_hover']},{t['accent_hover']}),{t['surface_a']}; }}
    .tab td.wrap {{ white-space:normal; overflow-wrap:anywhere; }}
    .tab.tall td {{ vertical-align:top; }}"""
    js = """(function () {
      const box = document.querySelector('.tt-scroll'), body = document.querySelector('tbody'), heads = [...document.querySelectorAll('thead th')];
      if (!box || !body) return;
      const fit = () => { const c = body.querySelector('td.lbl:first-child'); box.classList.toggle('stay', !!c && c.offsetWidth < box.clientWidth / 2); };
      // the frame, and the box around it that the page sizes for it
      const held = (frame, h) => { if (!frame) return; frame.style.height = h;
        const own = frame.closest('[data-testid=stElementContainer]'); if (own) own.style.height = h && 'auto'; };
      const tablet = () => {
        const cells = i => [heads[i], ...[...body.rows].filter(r => r.cells.length === heads.length).map(r => r.cells[i])];
        let screen = window.innerWidth, frame = null;
        try { screen = window.parent.innerWidth; frame = window.frameElement; } catch (e) { /* on its own: the frame is the screen */ }
        box.classList.remove('tab', 'tall'); box.style.maxHeight = ''; held(frame, '');
        box.querySelectorAll('.pin, .wrap').forEach(c => { c.classList.remove('pin', 'wrap'); c.style.minWidth = ''; });
        const wide = box.clientWidth, pin = Number(box.dataset.pin);
        if (screen < 761 || box.scrollWidth <= wide + 1 || !heads[pin]) return false;
        const long = heads.map(h => h.offsetWidth), wrap = (i, w) => cells(i).forEach((c, n) => { if (n) c.classList.add('wrap'); c.style.minWidth = w + 'px'; });
        box.classList.remove('stay'); box.classList.add('tab'); cells(pin).forEach(c => c.classList.add('pin'));
        const name = Math.min(long[pin], Math.max(170, Math.round(wide * 0.32)));
        if (long[pin] > name) wrap(pin, name);
        const text = heads.map((h, i) => i).filter(i => i !== pin && !heads[i].classList.contains('num') && long[i] > 340);
        // on a desk the sentences share the room the figures leave, so that the row is seen whole where it can be
        const rest = wide - long.reduce((n, w, i) => n + (i === pin ? name : text.includes(i) ? 0 : w), 0) - 2;
        const share = Math.floor(rest / (text.length || 1)), desk = screen > 1359;
        // a column that starts at or past the frame's edge runs wide too: wrapped, it made a row tall for a sentence nobody could see
        const off = i => long.slice(0, i).reduce((a, b) => a + b, 0) > wide - 260;
        // where they do not all fit, the first is kept narrow beside the row and the others, off the frame, run wide: narrow, they made every row in sight tall
        text.forEach((i, n) => { wrap(i, Math.min(long[i], desk && share >= 220 ? share : off(i) ? 640 : !desk ? Math.max(260, Math.min(440, wide - name - 16)) : n ? 640 : 260)); box.classList.add('tall'); });
        const tall = document.querySelector('table').offsetHeight, most = Number(box.dataset.most), h = tall <= most + 66 ? tall : most;
        if (h > box.clientHeight + 1) { box.style.maxHeight = h + 'px'; held(frame, h + 'px'); }
        return true;
      };
      let was = 0;
      const lay = again => { if (again !== true && was === window.innerWidth) return; was = window.innerWidth; if (!tablet()) fit(); };
      lay(true); window.addEventListener('resize', lay); if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => lay(true));
      const own = [...body.rows];
      if (own.length < 4 || own.some(r => r.cells.length !== heads.length)) return;
      const raw = (r, i) => { const c = r.cells[i], v = c.dataset.v; return v === undefined ? c.textContent.trim() : v; };
      const gone = v => /^(|\u2014|nan|none|nat|<na>)$/i.test(v.trim());
      const unit = { k: 1e3, l: 1e5, lakh: 1e5, m: 1e6, cr: 1e7, crore: 1e7, b: 1e9 };
      const number = v => { const x = Number(v); if (!Number.isNaN(x)) return x;
        const m = v.replace(/\u2212/g, '-').replace(/[\u20b9$,+\\s]/g, '').match(/^-?\\d*\\.?\\d+/); if (!m) return NaN;
        const u = v.trim().match(/\\d\\s*([a-z]+)$/i); return parseFloat(m[0]) * (u && unit[u[1].toLowerCase()] || 1); };
      const date = v => /^\\d{1,2} [A-Z][a-z]{2} \\d{4}|^\\d{4}-\\d\\d-\\d\\d/.test(v) ? Date.parse(v) : NaN;
      heads.forEach((th, i) => {
        if (!th.textContent.trim()) return;
        const b = document.createElement('button'); b.type = 'button'; b.append(...th.childNodes); th.append(b);
        b.onclick = () => {
          const vals = own.map(r => raw(r, i)), some = vals.filter(v => !gone(v)), isNum = th.classList.contains('num');
          const read = some.length && some.every(v => !Number.isNaN(date(v))) ? date : isNum && some.every(v => !Number.isNaN(number(v))) ? number : null;
          const first = read === number ? 'descending' : 'ascending', now = th.getAttribute('aria-sort');
          const next = !now ? first : now === first ? (first === 'ascending' ? 'descending' : 'ascending') : null;
          heads.forEach(h => h.removeAttribute('aria-sort'));
          if (!next) { own.forEach(r => body.append(r)); return; }
          th.setAttribute('aria-sort', next); const up = next === 'ascending' ? 1 : -1;
          [...own].sort((x, y) => { const a = raw(x, i), c = raw(y, i); if (gone(a) || gone(c)) return gone(a) - gone(c);
            return (read ? read(a) - read(c) : a.localeCompare(c, undefined, { numeric: true })) * up; }).forEach(r => body.append(r));
        };
      });
    })();"""
    return f"<style>{css}</style><script>{js}</script>"


def render_data_table(
    df: "pd.DataFrame",
    *,
    index_label: str | None = None,
    show_index: bool | None = None,
    max_rows: int | None = None,
    precision: int = 2,
    col_precision: dict[str, int] | None = None,
    sign_color_cols: "set[str] | None" = None,
    label_col: str | None = None,
    col_labels: dict[str, str] | None = None,
    max_height: int = 520,
    row_height: int = 33,
    col_format: "dict[str, object] | None" = None,
    keep: str = "last",
    past_rows: int = 0,
    today_label: str = "",
) -> None:
    """Render a DataFrame as the app's one institutional table.

    The only table primitive in Nivesa — there is no bare ``st.dataframe``
    anywhere, because Streamlit's grid brings its own typeface, row height,
    header treatment and hover, none of which can be reached from the app's
    stylesheet. Sticky muted header, hairline row rules, right-aligned tabular
    numerics, a bolder "label" column, and horizontal/vertical scroll under a
    fixed ``max_height`` — safe on both the 10-row divergence table and the
    full dataset viewer.

    Rows are 27px (was 42): the old height came from 0.6rem cell padding at a
    0.75rem font, which is a comfortable READING density, not a scanning one.
    A table a trader scans should fit twice as many rows in the same panel.

    Wrap it in ``render_table_panel`` rather than calling it directly, so the
    table gets the same header anatomy as every chart.

    Parameters
    ----------
    index_label : shown as the first column header when the index is rendered;
        also forces the index to render.
    show_index : override index rendering (default: auto — shown when the index
        is not a plain 0..N RangeIndex, i.e. it carries dates/labels).
    max_rows : cap to the LAST ``max_rows`` rows (tables are newest-relevant).
    precision / col_precision : default and per-column float precision.
    sign_color_cols : numeric columns whose values are tinted emerald/rose by
        sign (the "signal" colouring from Pragyam's per-signal columns).
    label_col : the column to style as the bold Space-Grotesk label (default:
        the index if shown, else the first column).
    col_labels : explicit header overrides ``{raw_name: display}``; any column
        not listed is auto-prettified (``MSF_Osc`` → ``MSF Osc``).
    col_format : ``{column: callable}`` — the cell text for that column (Nivesa's
        rupees and percentages); the column stays numeric for alignment and sign
        colouring. A missing value still renders "—".
    keep : with ``max_rows``, keep the ``"last"`` rows (time-ascending tables) or
        the ``"first"`` (newest-first ledgers).
    past_rows : the first ``past_rows`` rows are history: drawn dimmed, above a "today" rule
        (``today_label``), and the table opens scrolled to that rule — the rows from today on are
        the default view, the history is one scroll up. The visible height is sized to the rows from
        today on, so the history never shows unasked.
    """
    if df is None or getattr(df, "empty", True):
        st.markdown('<div class="panel-state">No rows to display.</div>',
                    unsafe_allow_html=True)
        return

    if max_rows:
        view = (df.head(max_rows) if keep == "first" else df.tail(max_rows)).copy()
    else:
        view = df.copy()
    col_format = col_format or {}
    if isinstance(view.columns, pd.MultiIndex):
        view.columns = [" · ".join(str(x) for x in c) for c in view.columns]

    if show_index is None:
        show_index = index_label is not None or not isinstance(view.index, pd.RangeIndex)
    idx_header = (index_label or _prettify_header(view.index.name or "")) if show_index else ""
    col_labels = col_labels or {}

    def _header(c: str) -> str:
        return col_labels.get(c) or _prettify_header(c)

    cols = list(view.columns)
    numeric_cols = {c for c in cols if pd.api.types.is_numeric_dtype(view[c])}
    # A column of numbers already formatted as text ("1,901.70", "+₹25,575", "+3.4%",
    # "1,625.48 (−14.5%)", "325 (1 lot)") is still a column of numbers: right-aligned in
    # the primary ink. Read by dtype alone it was text — left-aligned and tertiary, so a
    # table of prices and P&L read as prose. The label column is never a numeric column.
    _lbl = label_col if label_col is not None else ("__index__" if show_index else (cols[0] if cols else None))
    text_numeric = {c for c in cols if c not in numeric_cols and c != _lbl and _is_numeric_text(view[c])}
    numeric_cols |= text_numeric
    sign_cols = (sign_color_cols or set()) & numeric_cols
    col_precision = col_precision or {}
    # The label column: explicit, else the index (when shown), else first column.
    if label_col is None:
        label_col = "__index__" if show_index else (cols[0] if cols else None)

    t = _table_tokens()

    def _header_cells() -> str:
        cells = []
        if show_index:
            cells.append(f'<th class="lbl">{html_mod.escape(str(idx_header))}</th>')
        for c in cols:
            cls = "num" if c in numeric_cols and c != label_col else "lbl" if c == label_col else "txt"
            cells.append(f'<th class="{cls}">{_own_case(html_mod.escape(_header(c)))}</th>')
        return "".join(cells)

    def _value_html(c: str, val) -> str:
        p = col_precision.get(c, precision)
        text = _fmt_cell(val, p)
        if c in col_format and text != "—":
            # 3.9.1: the column's own text before the zero test: a zero rupee figure reads ₹0.00, not 0.00
            text = _SIGNED.sub("\u2212", html_mod.escape(str(col_format[c](val))))   # 3.14.0: −₹45.00, not -₹45.00
        if c in sign_cols and text != "—" and not _NONZERO.search(text):
            # Zero on screen is zero: no sign and no colour, whatever the unrounded value was
            # (+0.004 shown as 0.00 took the gain colour, a row of "zeros" read as a split).
            shown = text[1:] if text[:1] in "+-\u2212" else text
            return f'<span style="color:{t["ink_tertiary"]};font-weight:600;">{shown}</span>'
        if c in sign_cols and c in text_numeric and text != "—":
            # A formatted number carries its sign as its first character.
            s = str(val).strip()[:1]
            sgn = 1 if s == "+" else -1 if s in ("−", "-") else 0
            color = t["emerald"] if sgn > 0 else t["rose"] if sgn < 0 else t["ink_tertiary"]
            return f'<span style="color:{color};font-weight:600;">{text}</span>'
        if c in sign_cols and text != "—":
            try:
                fv = float(val)
                color = (t["emerald"] if fv > 1e-12 else t["rose"] if fv < -1e-12
                         else t["ink_tertiary"])
                return f'<span style="color:{color};font-weight:600;">{text}</span>'
            except (TypeError, ValueError):
                pass
        return text

    past_rows = max(0, min(int(past_rows or 0), len(view)))
    n_cols = len(cols) + (1 if show_index else 0)
    body_rows = []
    for i, (idx, row) in enumerate(view.iterrows()):
        if past_rows and i == past_rows:
            body_rows.append(f'<tr class="today"><td colspan="{n_cols}">{html_mod.escape(today_label or "Today")}</td></tr>')
        tds = []
        if show_index:
            tds.append(f'<td class="lbl">{_fmt_cell(idx, precision)}</td>')
        for c in cols:
            cls = "num" if c in numeric_cols and c != label_col else "lbl" if c == label_col else "txt"
            tds.append(f'<td class="{cls}"{_sort_key(row[c])}>{_value_html(c, row[c])}</td>')
        attr = ' class="past"' if i < past_rows else ""
        body_rows.append(f"<tr{attr}>{''.join(tds)}</tr>")
    if past_rows and past_rows == len(view):          # nothing from today on: the rule closes the history
        body_rows.append(f'<tr class="today"><td colspan="{n_cols}">{html_mod.escape(today_label or "Today")}</td></tr>')

    n_rows = len(view)
    _HEADER_H = 33                      # sticky header row, matches the CSS above
    _pad_v = max(0.0, (row_height - 21) / 2)   # 20px line box + 1px row rule
    _RULE_H = 24 if past_rows else 0    # the "today" rule
    content_h = _HEADER_H + n_rows * row_height + _RULE_H + 4
    # With history, the visible height is the rows from today on (the history is above the fold).
    shown_h = _HEADER_H + max(n_rows - past_rows, 3) * row_height + _RULE_H + 4 if past_rows else content_h
    # A longer table stops half-way down a row, so it is plain there are more; one or two rows over, it is shown whole.
    iframe_h = min(content_h, shown_h) if min(content_h, shown_h) <= max_height + 2 * row_height else int(_HEADER_H + (max(1, round((max_height - _HEADER_H) / row_height)) - 0.5) * row_height)
    _shown = (["__index__"] if show_index else []) + cols
    _pin = _shown.index("issuer" if "issuer" in cols else label_col) if "issuer" in cols or label_col in _shown else 0
    _pad_x = "0.5rem" if len(cols) + bool(show_index) > 10 else "0.75rem"     # many columns: a desk shows them all

    # The iframe cannot see the app's stylesheet, so the design tokens it needs
    # are restated here as literals (see _TABLE_TOKENS_*). Values below mirror
    # theme.css exactly: --fs-2xs header, --fs-xs body, s2/s3 cell padding,
    # hairline rules. Nothing here is a one-off number.
    table_html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    @import url('{_TABLE_FONTS}');
    {_TABLE_SIGNS}
    * {{ margin:0; padding:0; box-sizing:border-box; }}
    html {{ -webkit-text-size-adjust:100%; text-size-adjust:100%; }}   /* iOS keeps the type scale as written (theme.css: "Text keeps its size on a phone") */
    /* JetBrains Mono — the app's data face, and the one _TABLE_FONTS actually
       imports. This said 'IBM Plex Mono' while importing JetBrains, so the
       declared family was never loaded and every table in the app fell through
       to the system default (Menlo/Courier). Tables were the one surface
       rendering in a typeface the rest of the UI does not use. */
    body {{ font-family:'JetBrains Mono',Inter,ui-monospace,SFMono-Regular,Menlo,monospace;
            background:transparent; color:{t['ink_primary']};
            font-variant-numeric:tabular-nums; font-feature-settings:"tnum" 1,"zero" 1; }}
    /* No top padding: the panel's header band above this iframe ends in its
       own rule, so the sticky header sits flush under it. The 2px that once
       kept the two apart showed the panel's surface as a white strip between
       two grey header rows (Vyāpti's Daily Breadth, on a phone). */
    .tt-scroll {{ padding-top:0; max-height:{iframe_h}px; overflow:auto;
                  scrollbar-width:thin; scrollbar-color:{t['ink_tertiary']} transparent; }}
    .tt-scroll::-webkit-scrollbar {{ width:9px; height:9px; }}
    .tt-scroll::-webkit-scrollbar-track {{ background:transparent; }}
    .tt-scroll::-webkit-scrollbar-thumb {{ background:{t['border']}; border-radius:100px; }}
    .tt-scroll::-webkit-scrollbar-thumb:hover {{ background:{t['ink_tertiary']}; }}
    .tt-scroll::-webkit-scrollbar-corner {{ background:transparent; }}
    table {{ width:100%; border-collapse:collapse; }}
    /* Header: muted, uppercase, hairline rule. It was a 2px accent-coloured
       rule with an accent-coloured first cell — the heaviest horizontal line
       in the app, sitting under its quietest content. A header is a label for
       a column, not a claim about it. */
    thead th {{ position:sticky; top:0; z-index:2;
        background:{t['header_a']};
        color:{t['ink_tertiary']}; font-size:0.75rem; font-weight:600;
        text-transform:uppercase; letter-spacing:0.06em; padding:0.5rem {_pad_x}; line-height:16px;
        border-bottom:1px solid {t['border']}; text-align:left; white-space:nowrap; }}
    thead th.num {{ text-align:right; }}
    /* Row separation is a hairline OR a tint, never both — the two together
       are what made this read as a spreadsheet export. */
    tbody tr {{ border-bottom:1px solid {t['border_subtle']};
                transition:background 120ms cubic-bezier(0.2,0,0,1); }}
    tbody tr:last-child {{ border-bottom:none; }}
    tbody tr:hover {{ background:{t['accent_hover']}; }}
    /* Vertical padding is derived from row_height so a row really is
       row_height tall (20px line + 1px rule + 2 x pad) — a fixed 0.4rem
       pad rendered ~30px rows against a 27px budget and clipped the last row
       of every short table. */
    tbody td {{ padding:{_pad_v}px {_pad_x}; color:{t['ink_primary']}; font-size:0.875rem;
                line-height:20px; vertical-align:middle; white-space:nowrap; }}
    tbody td.num {{ text-align:right; }}
    tbody td.lbl {{ font-weight:600; color:{t['ink_primary']}; }}
    tbody td.txt {{ color:{t['ink_tertiary']}; }}
    /* History above the "today" rule: the same rows, quieter — read on purpose, never mistaken for
       what is still to come. */
    tbody tr.past td {{ opacity:0.5; }}
    tbody tr.past td.lbl {{ font-weight:500; }}
    tbody tr.today td {{ padding:0.3rem 0.75rem; font-size:0.75rem; line-height:16px; font-weight:600; letter-spacing:0.06em;
                         text-transform:uppercase; color:{t['ink_tertiary']}; background:{t['header_a']};
                         border-top:1px solid {t['border']}; border-bottom:1px solid {t['border']}; }}
    tbody tr.today:hover {{ background:transparent; }}
    </style></head><body>
    <div class="tt-scroll" data-pin="{_pin}" data-most="{iframe_h if iframe_h < content_h else max(iframe_h, max_height)}"><table>
    <thead><tr>{_header_cells()}</tr></thead>
    <tbody>{''.join(body_rows)}</tbody>
    </table></div>
    <script>
    // Open at today: the rule sits just under the sticky header; the history is one scroll up.
    (function () {{
      var rule = document.querySelector('tr.today'), box = document.querySelector('.tt-scroll');
      if (!rule || !box) return;
      var head = document.querySelector('thead');
      function go() {{ box.scrollTop = Math.max(0, rule.offsetTop - (head ? head.offsetHeight : 0)); }}
      go(); window.addEventListener('load', go);
      if (document.fonts && document.fonts.ready) document.fonts.ready.then(go);
    }})();
    </script>{_table_extras(t)}</body></html>"""

    # 4.3.0: exactly the table's height. The 8px once added for an inset under the panel's header are gone with
    # the inset, which had tucked the top of every heading row beneath the band above it.
    _components_html(table_html, height=iframe_h, scrolling=False)


def render_warning_box(title: str, content: str) -> None:
    """Render a themed alert/warning box."""
    st.markdown(
        f"""
        <div class="warning-box">
            <div class="icon"></div>
            <div>
                <div class="title">{html_mod.escape(title)}</div>
                <div class="content">{_glue(html_mod.escape(content))}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ── The landing's segments ───────────────────────────────────────────────────────
# Every member's cold start reads as Arthagati's: Engines (three panels), Inputs & Scope
# (render_kpi_strip), Run Outputs (four cards). Panels and cards are static text, so each
# set is ONE grid of plain divs, styled in the fidelity block of ui/theme.css: equal
# heights and one baseline for the spec rows by construction.
def render_system_grid(panels) -> None:
    """Engines: one ``(name, kicker, body, ((label, value), ...))`` per panel, three of them."""
    esc = html_mod.escape
    st.markdown(
        '<div class="system-grid">' + "".join(
            '<div class="system-panel"><div class="panel-hdr"><div class="ph-left">'
            f'<span class="ph-title">{esc(name)}</span><span class="ph-context">{_phrases(kicker)}</span>'
            f'</div></div><div class="panel-copy">{esc(body)}</div><div class="panel-specs">'
            + "".join(f'<div class="lookback-row"><span class="lbl">{esc(k)}</span>'
                      f'<span class="val">{_phrases(v)}</span></div>' for k, v in specs)
            + "</div></div>" for name, kicker, body, specs in panels) + "</div>",
        unsafe_allow_html=True)


def render_outcome_grid(cards) -> None:
    """Run Outputs: one ``(title, description)`` per card; four, laid out 4-up, 2-up or 1-up."""
    esc = html_mod.escape
    st.markdown('<div class="outcome-grid">' + "".join(
        f'<div class="outcome"><div class="o-t">{esc(t)}</div><div class="o-d">{esc(d)}</div></div>'
        for t, d in cards) + "</div>", unsafe_allow_html=True)
