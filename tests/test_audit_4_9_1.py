"""4.9.1: a third pass — connections, links and downloads. Every name, ISIN and figure here is invented."""
from __future__ import annotations

import ast
import re
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import core.config  # noqa: F401
from core import views
from core.store import StoreError, check_file
from intel import run as intel_run
from intel import store as intel_store
from intel.net import Fetcher, TooSlow
from intel.sources import Ctx, goldenpi
from tests.test_intel import intel_db  # noqa: F401
from tests.test_store import FakeGitHub, _db_bytes, _issuers, _replica, local, stored_book  # noqa: F401

REPO = Path(__file__).resolve().parents[1]


# ── the collector's time ────────────────────────────────────────────────────
def test_no_request_starts_after_the_sources_time():
    f = Fetcher(pause=0)
    asked = []
    f.s = SimpleNamespace(request=lambda *a, **k: asked.append(a) or SimpleNamespace(status_code=200, text=""))
    f.get("https://site.example/a")
    f.until = time.time() - 1
    with pytest.raises(TooSlow):
        f.get("https://site.example/b")
    assert len(asked) == 1 and f.late


def test_a_slow_source_is_failed_its_rows_kept_and_the_rest_still_read(tmp_path, monkeypatch):
    def slow(ctx):
        intel_store.put_price(ctx.conn, isin="INE000X07011", source="Slow", price_date="2026-01-01", kind="quote", clean_price=99.0)
        ctx.fetch.until = time.time() - 1
        try:
            ctx.fetch.get("https://site.example/next")
        except TooSlow:
            pass                                     # as the readers do: one page missing is not a failed source
        return 1
    seen = []
    monkeypatch.setattr(intel_run, "SOURCES", (("Slow", SimpleNamespace(collect=slow)),
                                               ("Next", SimpleNamespace(collect=lambda ctx: seen.append(ctx.fetch.until) or 0))))
    out = str(tmp_path / "intel.db")
    import fixture_book
    ledger = fixture_book.build(tmp_path / "book")
    assert intel_run.run(str(ledger), out) == 0
    con = sqlite3.connect(out)
    got = dict(con.execute("SELECT source, last_error FROM source_status").fetchall())
    assert "too slow" in got["Slow"] and got["Next"] is None and seen[0] > time.time()
    assert con.execute("SELECT COUNT(*) FROM price_obs WHERE source='Slow'").fetchone() == (1,)
    con.close()


def test_the_run_ends_before_its_job_is_stopped():
    assert intel_run.SOURCE_SECONDS < intel_run.RUN_SECONDS <= 25 * 60
    names = [n for n, _m in intel_run.SOURCES]
    assert names[-1] == "GoldenPi" and names.index("SMEST market") < names.index("CRISIL")


def test_goldenpi_reads_the_longest_unread_first(intel_db):  # noqa: F811
    for isin, day in (("INE000X07029", "2026-01-05"), ("INE000X07037", "2026-01-02")):
        intel_store.put_price(intel_db, isin=isin, source="GoldenPi", price_date=day, kind="quote", clean_price=99.0)
    asked = []
    fetch = SimpleNamespace(get=lambda u: asked.append(re.search(r"INE\w{9}", u).group()) or SimpleNamespace(status_code=404, text=""))
    goldenpi.collect(Ctx(conn=intel_db, fetch=fetch, watch=[{"isin": i, "issuer": "S", "legal": None, "held": 1}
                                                           for i in ("INE000X07011", "INE000X07029", "INE000X07037")]))
    assert asked == ["INE000X07037", "INE000X07029", "INE000X07011"]


# ── a damaged download ──────────────────────────────────────────────────────
def test_a_damaged_ledger_is_refused_and_the_copy_kept(local, stored_book):  # noqa: F811
    for bad in (b"<html>not a database</html>", b"", stored_book[: len(stored_book) // 2]):
        gh = FakeGitHub({"portfolio.db": bad})
        rep = _replica(gh, local)
        before = Path(local).read_bytes()
        assert not rep.pull() and rep.pull_error and Path(local).read_bytes() == before
        assert not rep.push_if_changed() and gh.puts() == []
        gh.files["portfolio.db"] = stored_book            # put right: the same server then loads it
        assert rep.pull() and "Stored Copy Ltd" in _issuers(local)


def test_a_damaged_ratings_file_never_replaces_the_good_one(tmp_path, monkeypatch):
    from core import intel as core_intel
    from ui import storage
    good = tmp_path / "intel.db"
    intel_store.connect(str(good)).close()
    was, answer = good.read_bytes(), {}
    monkeypatch.setattr(core_intel, "intel_file", lambda: str(good))
    monkeypatch.setattr(storage, "settings", lambda: {"repo": "x/y", "token": "t", "path": "portfolio.db", "branch": None})
    monkeypatch.setattr(storage, "GitHubStore", lambda *a, **k: SimpleNamespace(fetch=lambda: answer["it"]))
    monkeypatch.setattr(storage, "_INTEL", {"at": 0.0, "sha": None, "error": None})
    for n, bad in enumerate((b"<html>busy</html>", was[: len(was) // 2])):
        answer["it"] = (bad, f"bad{n}")
        storage.refresh_intel(force=True)
        assert good.read_bytes() == was and storage._INTEL["error"] and storage._INTEL["sha"] is None
    answer["it"] = (was, "good")
    storage.refresh_intel(force=True)
    assert storage._INTEL["error"] is None and storage._INTEL["sha"] == "good"


def test_a_sound_file_of_the_wrong_kind_is_refused(stored_book):  # noqa: F811
    check_file(stored_book, "securities")
    with pytest.raises(StoreError, match="no rating_obs table"):
        check_file(stored_book, "rating_obs")


# ── the downloads ───────────────────────────────────────────────────────────
def test_the_positions_file_carries_each_ones_interest():
    pos = pd.DataFrame({"isin": ["A", "A", "B"], "account": ["X", "Y", "X"], "interest_received": 0.0})
    paid = pd.DataFrame({"isin": ["A", "A", "A", "A"], "account": ["X", "X", "Y", "X"], "coupon": [10.004, 5.0, 7.0, 99.0],
                         "missing": [False, False, False, True]})
    assert list(views.with_interest_paid(pos, paid)["interest_received"]) == [15.0, 7.0, 0.0]
    assert list(views.with_interest_paid(pos, paid.iloc[:0])["interest_received"]) == [0.0] * 3


def test_calendar_lines_are_75_bytes_at_most_and_unfold_whole():
    row = {"date": pd.Timestamp("2027-01-05"), "account": "X", "isin": "INE000X07011", "coupon": 1234.5, "principal": 1000.0}
    text = views.cashflows_ics(pd.DataFrame([{**row, "issuer": f"SAMPLE FINVEST {i}"} for i in range(6)]))
    assert text.endswith("END:VCALENDAR\r\n") and max(len(x.encode()) for x in text.split("\r\n")) <= 75
    whole = text.replace("\r\n ", "")
    assert all(f"SAMPLE FINVEST {i} INE000X07011: ₹2\\,234.50 (principal ₹1\\,000.00)" in whole for i in range(6))


# ── the links ───────────────────────────────────────────────────────────────
def _strings():
    for f in [REPO / "app.py", *sorted((REPO / "ui").rglob("*.py")), *sorted((REPO / "core").rglob("*.py"))]:
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                yield f.name, n.value


def test_every_page_named_in_the_text_is_where_the_text_says():
    import app
    where = {title: section for section, title, *_ in app.PAGES}
    sections = "|".join(sorted({s for s in where.values() if s}))
    titles = "|".join(sorted(map(re.escape, where), key=len, reverse=True))
    wrong, found = [], 0
    for f, s in _strings():
        for sec, title in re.findall(rf"\b({sections}) (?:·|→|›|>) ({titles})\b", s):
            found += 1
            if where[title] != sec:
                wrong.append((f, sec, title))
    assert found > 10 and wrong == []


def test_the_newest_entry_of_a_day_is_on_top(tmp_path, monkeypatch):
    import core.db
    import fixture_book
    from streamlit.testing.v1 import AppTest
    db = fixture_book.build(tmp_path / "book")
    con = sqlite3.connect(db)
    bond, acct = con.execute("SELECT bond_id, account FROM transactions LIMIT 1").fetchone()
    ids = ["zz-first", "mm-second", "aa-third"]
    con.executemany("INSERT INTO transactions (transaction_id, bond_id, account, trade_date, transaction_type, units, price, amount) "
                    "VALUES (?,?,?,'2099-01-01','Buy',1,1000,1000)", [(i, bond, acct) for i in ids])
    con.commit()
    con.close()
    monkeypatch.setattr(core.db, "DB_FILE", str(db))
    at = AppTest.from_string("from core.extras import extras_init\nfrom core.schedule import schedule_init\nschedule_init()\n"
                             "extras_init()\nfrom ui.pages.page_edit_transaction import render_edit_transaction_page as f\nf()",
                             default_timeout=60).run()
    assert not at.exception
    opts = next(x for x in at.selectbox if x.label == "Select Transaction").options
    assert [o.rsplit("| ", 1)[1] for o in opts[:3]] == [i[:8] for i in reversed(ids)]


def test_the_tick_table_scrolls_above_a_phones_width_and_only_there():
    """4.9.2: on a tablet its columns had shrunk to "₹4,…" with nothing to swipe to. A phone keeps its three lines."""
    css = (REPO / "ui/theme.css").read_text(encoding="utf-8")
    part = css[css.index("/* Tick table (4.2.1"):css.index("/* Its foot: what is ticked")]
    base = part[: part.index("@media (min-width: 761px)")]
    assert "overflow-x" not in base and "overflow-x: auto !important" in part
    cols = re.search(r"grid-template-columns: ([^;]+);", part).group(1)
    assert "minmax(0" not in cols                    # no column may shrink below its text
    phone = css[css.index("/* On a phone a row is three short lines"):]
    assert '"iss iss amt" "due acct sub" "isin isin st"' in phone[:900]


def test_a_tablet_keeps_the_issuer_in_view(monkeypatch):
    """4.9.3: the column that stays is the issuer's wherever it stands, or else the row's name; a table already cut to
    its height is not made taller."""
    from ui import components
    seen = {}
    monkeypatch.setattr(components, "_components_html", lambda html, **k: seen.update(html=html, **k))

    def drawn(df, **k):
        components.render_data_table(df, **k)
        m = re.search(r'class="tt-scroll" data-pin="(\d+)" data-most="(\d+)"', seen["html"])
        return int(m.group(1)), int(m.group(2)), seen["height"]
    row = {"date": "01 Jan 2027", "issuer": "SAMPLE FINVEST", "amount": 1.0}
    pin, most, high = drawn(pd.DataFrame([row] * 3), label_col="date")
    assert pin == 1 and most == 520 > high
    pin, most, high = drawn(pd.DataFrame([row] * 90), label_col="date")
    assert pin == 1 and most == high
    assert drawn(pd.DataFrame([{"kind": "x", "name": "y"}] * 3), label_col="name")[0] == 1
    assert drawn(pd.DataFrame({"a": [1.0]}, index=["Row"]), index_label="Name")[0] == 0
