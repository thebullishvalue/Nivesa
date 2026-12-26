# -*- coding: utf-8 -*-
"""
Nivesa — number and text formatting: Indian-grouped rupees (₹1,23,456.78), the compact Cr/L
form, percentages, and the HTML escape. Moved byte-for-byte from the 2.8.0 single-file app; since
3.9.1 a negative figure carries the typographic minus (U+2212) ahead of the ₹, as every family number
does, and a figure that rounds to zero carries no sign.
"""

import html as _html

MINUS = "\u2212"   # the typographic minus every family number carries


def esc(text):
    """HTML-escape user-entered text before interpolating into raw-HTML
    tables (unsafe_allow_html). Issuer names with '&' or '<' (e.g. 'M&M
    Financial') otherwise corrupt the rendered markup."""
    return _html.escape(str(text)) if text is not None else ''

def fmt_inr(amount):
    """Indian numbering: ₹1,23,456.78"""
    try:
        amount = float(amount)
        neg = amount < 0
        amount = abs(amount)
        parts = f"{amount:,.2f}".split('.')
        digits = parts[0].replace(',', '')
        dec = parts[1]
        if len(digits) <= 3:
            fmt = digits
        else:
            fmt = digits[-3:]
            rem = digits[:-3]
            while rem:
                fmt = rem[-2:] + ',' + fmt
                rem = rem[:-2]
        neg = neg and any(c in "123456789" for c in fmt + dec)   # 3.9.1: no sign on a zero
        return f"{MINUS + '₹' if neg else '₹'}{fmt}.{dec}"     # 3.9.1: the typographic minus
    except (ValueError, TypeError):
        return "₹0.00"

def fmt_inr_short(amount):
    """Compact: ₹1.23 Cr, ₹4.56 L"""
    try:
        v = float(amount)
        if v <= -1e5:       return MINUS + fmt_inr_short(-v)   # 3.9.1: the sign ahead of the ₹
        if abs(v) >= 9999500: return f"₹{v/1e7:.2f} Cr"        # 4.7.0: from 99,99,500, which read "₹100.00 L"
        if abs(v) >= 1e5:   return f"₹{v/1e5:.2f} L"
        return fmt_inr(v)
    except (ValueError, TypeError):
        return "₹0"

def fmt_pct(value, decimals=2):
    try:
        s = f"{float(value)*100:.{decimals}f}%"
        if s.startswith("-"):   # 3.9.1: the typographic minus, and none on a figure that rounds to zero
            s = (MINUS + s[1:]) if any(c in "123456789" for c in s) else s[1:]
        return s
    except (ValueError, TypeError):
        return "0.00%"


import re as _re
from datetime import date as _date

#: An ISO date inside text (2026-12-24), not part of a longer number or an identifier.
_ISO = _re.compile(r"(?<![\w-])(\d{4})-(\d{2})-(\d{2})(?![\w-])")


def nice_dates(text):
    """3.13.0: every date the app shows reads one way — 24 Dec 2026 — prose and table text included, so
    a date carried through from a source (an agency's 2026-12-14, NSDL's file date) reads like the rest."""
    if not isinstance(text, str) or "-" not in text:
        return text

    def one(m):
        try:
            return _date(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime("%d %b %Y")
        except ValueError:
            return m.group(0)
    return _SIGN.sub(MINUS, _ISO.sub(one, text))


#: A hyphen-minus that signs a number in prose ("loss of -11.59 Cr"), not one inside a word, range or date.
_SIGN = _re.compile(r"(?<![\w.\-–])-(?=[\d₹])")


def fmt_points(value, decimals=2):
    """A figure already in per cent (11.94, as yields and shares are kept by the policy and the sources):
    11.94%, the typographic minus, "—" when missing. ``fmt_pct`` is for fractions."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "—"
    if v != v:
        return "—"
    s = f"{v:.{decimals}f}%"
    return (MINUS + s[1:]) if s.startswith("-") and any(c in "123456789" for c in s) else s.lstrip("-")


def fmt_price(value):
    """A clean price per 100 of face: 98.81."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "—"
    return "—" if v != v else f"{v:.2f}"


def fmt_years(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "—"
    return "—" if v != v else f"{v:.2f}y"


def chart_unit(largest: float) -> "tuple[float, str]":
    """The unit a chart's ₹ axis reads in (3.14.0): lakh for a book of lakhs, thousand below one lakh, so a
    small book never reads 0.005 on its axis. Returns (divisor, word)."""
    try:
        big = abs(float(largest))
    except (TypeError, ValueError):
        big = 0.0
    return (1e5, "lakh") if big >= 1e5 else (1e3, "thousand")
