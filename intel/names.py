# -*- coding: utf-8 -*-
"""
Nivesa intel — matching an issuer's name across sources.

The ledger writes ``SAMPLE FINVEST (INDIA)``; agencies write ``Sample Finvest India Limited``; SMEST
writes ``Sample Finvest (India) Limited``. ``key`` reduces a name to its distinctive words so the three
compare equal, and ``same`` decides a match.
"""

from __future__ import annotations

import re

_DROP = {"LIMITED", "LTD", "PRIVATE", "PVT", "THE", "AND", "OF", "CO", "COMPANY", "CORPORATION",
         "CORP", "INC", "LLP", "INDIA", "NBFC"}


def key(name: "str | None") -> str:
    """Distinctive words of a name, upper case, in order: ``Sample Finvest (India) Ltd.`` → ``SAMPLE FINVEST``."""
    up = re.sub(r"[^A-Z0-9 ]", " ", str(name or "").upper().replace("&", " AND "))
    return " ".join(w for w in up.split() if w not in _DROP)


def same(a: "str | None", b: "str | None") -> bool:
    """Do two names denote the same issuer? Equal keys, or one key a word-prefix of the other with at
    least two words in common (``MUTHOOT FINCORP`` and ``MUTHOOT FINCORP``; never ``MUTHOOT`` alone)."""
    ka, kb = key(a).split(), key(b).split()
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    n = min(len(ka), len(kb))
    return n >= 2 and ka[:n] == kb[:n]
