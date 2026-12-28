"""4.13.6: a card's label says what its figure is, in whole words."""
from __future__ import annotations

import ast
import re
import sqlite3
from pathlib import Path

import pandas as pd

from core import intel

REPO = Path(__file__).resolve().parents[1]
SHORT = re.compile(r"\b(WA|CF|ELY|YTC|Avg|avg|Top-\d|\d+M)\b|≠")


def _cards() -> "list[tuple[str, str]]":
    """Every label and every line under a figure, in every page's cards."""
    out = []
    for f in [REPO / "app.py", *sorted((REPO / "ui" / "pages").glob("*.py"))]:
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Dict):
                continue
            got = {k.value: v for k, v in zip(n.keys, n.values) if isinstance(k, ast.Constant)}
            if {"label", "value"} <= set(got):
                out += [(f.name, c.value) for part in ("label", "subtext") if part in got for c in ast.walk(got[part])
                        if isinstance(c, ast.Constant) and isinstance(c.value, str)]
    return out


def test_no_card_is_written_in_short_forms():
    cards = _cards()
    assert len(cards) > 100, "the cards were not found"
    # a dictionary key inside an f-string ("Weighted YTC") is not shown
    assert not [c for c in cards if SHORT.search(c[1]) and not c[1].startswith("Weighted ")]


def test_the_books_cost_has_one_name():
    names = {f: [t for g, t in _cards() if g == f and t in ("Total Cost", "Cost Basis", "Total Invested (Cost)")]
             for f in ("page_overview.py", "page_positions.py")}
    assert names == {"page_overview.py": ["Total Cost"], "page_positions.py": ["Total Cost"]}
    assert 'eyebrow="Book at cost"' in (REPO / "app.py").read_text(encoding="utf-8")


def test_every_logged_change_is_counted(monkeypatch):
    """The table stops at its limit; the count beside it must not."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE event (id INTEGER PRIMARY KEY, seen, kind, issuer, isin, detail, source, ref)")
    con.executemany("INSERT INTO event (seen, kind) VALUES ('2026-12-01', ?)", [("rating",)] * 310 + [("action",)] * 5)
    monkeypatch.setattr(intel, "_rows", lambda sql, args=(): [dict(r) for r in con.execute(sql, args)])
    assert intel.event_counts() == {"rating": 310, "action": 5}
    assert len(intel.events(300)) == 300


def test_an_option_far_off_is_near_by_its_notice(monkeypatch):
    """What the Watch card counts: the option is months away, its notice date is not. The label may not say "in 30 days"."""
    import datetime as dt
    today = dt.date(2026, 12, 28)
    rows = {"bond": [], "instrument": [{"isin": "INE000X07011", "put_call": "x"}]}
    monkeypatch.setattr(intel, "available", lambda: True)
    monkeypatch.setattr(intel, "_rows", lambda sql, args=(): rows["bond" if "FROM bond" in sql else "instrument"])
    monkeypatch.setattr(intel, "nsdl_options", lambda s: {"Put": (["2027-04-12"], ["2027-01-20"])})
    df = pd.DataFrame([{"isin": "INE000X07011", "issuer": "Cedar", "account": "A", "position_face_value": 1e5}])
    got = intel.options_ahead(df, intel.OPTION_NOTICE_DAYS, today)
    assert len(got) == 1 and int(got.iloc[0]["days"]) == 105
    assert not [t for _f, t in _cards() if "Calls and puts in" in t]
