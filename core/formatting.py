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
        if abs(v) >= 1e7:   return f"₹{v/1e7:.2f} Cr"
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
