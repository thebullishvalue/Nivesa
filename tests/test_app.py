"""
The app, end to end through Streamlit's AppTest (1.52.2), against a throwaway copy of the book:

  · navigation is exactly the twelve pages, in the specified order and sections, Overview default;
  · every registered page renders with zero exceptions, under the page shell (tape → command bar →
    notice rail), opening with its own section header, with no "nan"/"None" text and none of the
    retired disclosure widgets (rule 133: no expander, tabs, caption, info/warning/success/error box,
    metric or dataframe);
  · the form pages render their forms once a security / transaction is picked (nothing is submitted
    against the book); a rejected entry lands in the notice rail, not in an error box;
  · an empty book is a cold start (masthead + landing) on Overview, while Operations stays reachable.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
APP = str(REPO / "app.py")

# 3.12.0: the rail follows the work — read the book, watch it, invest, operate, then the records kept.
NAV = [("", "Overview"), ("Analytics", "Positions"), ("Analytics", "Bond"), ("Analytics", "Cashflows"), ("Analytics", "Maturity"),
       ("Analytics", "Issuers"), ("Analytics", "Market Value"), ("Analytics", "Tax Report"),
       ("Watch", "Watch List"), ("Watch", "Ratings"), ("Watch", "Issuer Health"), ("Watch", "Terms Check"),
       ("Invest", "Pick"), ("Invest", "Candidates"), ("Invest", "Policy Monitor"),
       ("Operations", "Record Transaction"), ("Operations", "Add Security"), ("Operations", "Import Statement"),
       ("Operations", "Coupons"), ("Records", "Ledger"), ("Records", "Edit Transaction"),
       ("Records", "Securities"), ("Records", "Edit Security"), ("Records", "Audit Trail")]
ICONS = [":material/dashboard:", ":material/table_rows:", ":material/article:", ":material/payments:", ":material/event:",
         ":material/domain:", ":material/price_change:", ":material/receipt:", ":material/notifications:",
         ":material/verified:", ":material/health_and_safety:", ":material/fact_check:", ":material/shopping_cart:",
         ":material/manage_search:", ":material/rule:", ":material/add_card:", ":material/library_add:",
         ":material/upload_file:", ":material/task_alt:", ":material/receipt_long:", ":material/edit:",
         ":material/inventory_2:", ":material/edit_note:", ":material/history:"]
FIRST_HEADER = {"overview": "Capital Allocation", "positions": "Positions — What Exactly Do We Hold?",
                "bond": "Bond — What Do We Know About This One?",
                "cashflows": "Cashflows — What Comes In, and When?",
                "maturity": "Maturity — When Does Capital Come Back?",
                "issuers": "Issuers — Where Is the Book Concentrated?",
                "market-value": "Waiting for the first collection", "tax": "Tax Report",
                "watch": "Watch List", "ratings": "Waiting for the first collection",
                "issuer-health": "Waiting for the first collection", "terms-check": "Waiting for the first collection",
                "pick": "Waiting for the first collection", "candidates": "Waiting for the first collection", "policy": "Policy Monitor",
                "record-transaction": "Record Transaction", "add-security": "Add Security",
                "import": "Import Statement", "coupons": "Coupons",
                "ledger": "Ledger — What Has Been Recorded?", "edit-transaction": "Edit Transaction",
                "securities": "Securities — Which Bonds Are Registered?", "edit-security": "Edit Security",
                "audit": "Audit Trail"}
PICKERS = {"record-transaction": "Select Security", "edit-security": "Select Security",
           "edit-transaction": "Select Transaction"}


@pytest.fixture
def apptest(monkeypatch):
    """AppTest with the segmented-control shim: AppTest 1.52.2 reads every button group's value as a
    LIST, but a single-select st.segmented_control (Appearance) holds a scalar, which AppTest would
    iterate character by character on the next run. Test-harness shim only — the app is unchanged."""
    from streamlit.testing.v1 import AppTest
    from streamlit.testing.v1 import element_tree as et

    def _indices(self):
        v = self.value
        vals = v if isinstance(v, (list, tuple)) else ([] if v is None else [v])
        return [self.options.index(self.format_func(x)) for x in vals]

    monkeypatch.setattr(et.ButtonGroup, "indices", property(_indices))
    return lambda: AppTest.from_file(APP, default_timeout=120)


def _md(at) -> str:
    """Every markdown block's HTML, the injected stylesheet excluded (it names every class)."""
    return " ".join(m.value for m in at.markdown if not m.value.lstrip().startswith("<style"))


def _text(md: str) -> str:
    return re.sub(r"<style.*?</style>|<[^>]+>", " ", md, flags=re.S)


def _assert_clean(at, where: str) -> str:
    import html
    assert not at.exception, (where, [e.message for e in at.exception])
    md = _md(at)
    assert "could not be drawn" not in md, where
    low = f" {html.unescape(_text(md)).lower()} "
    for bad in ("+nan", " nan ", " none ", "n/a"):
        assert bad not in low, (where, bad)
    assert not (at.expander or at.tabs or at.caption or at.info or at.warning or at.success or at.error
                or at.metric or at.dataframe or at.toast), (where, "rule 133")
    return md


def _goto(at, url: str):
    from streamlit.util import calc_md5
    at._page_hash = "" if url == "overview" else calc_md5(url)
    return at.run()


def test_navigation_registry_is_the_specified_order():
    import app as app_module
    assert [(p[0], p[1]) for p in app_module.PAGES] == NAV
    assert [p[2] for p in app_module.PAGES] == ICONS
    assert [p[3] for p in app_module.PAGES] == list(FIRST_HEADER)
    windowed = {p[3] for p in app_module.PAGES if p[5]}
    assert windowed == {"cashflows", "ledger"}
    assert app_module.APPEARANCES == ("Paper", "Slate")


def test_every_page_renders_under_the_shell(apptest):
    import html

    import app as app_module
    at = apptest()
    at.run()
    _assert_clean(at, "first run")
    # the rail holds controls only: Session · Appearance, brand above the nav, no readout
    # (the book is on every page's command bar)
    rail = " ".join(m.value for m in at.sidebar.markdown if not m.value.lstrip().startswith("<style"))
    assert "nav-brand" in rail and "NIV" in rail and "rail-readout" not in rail
    assert rail.index(">Session<") < rail.index(">Appearance<")
    assert [b.label for b in at.sidebar.button] == ["Refresh"]
    for _section, title, _icon, url, _fn, windowed in app_module.PAGES:
        _goto(at, url)
        md = _assert_clean(at, title)
        assert 'class="command-bar' in md and 'class="ticker"' in md, title
        i_tape, i_bar = md.index('class="ticker"'), md.index('class="command-bar')
        assert i_tape < i_bar, title
        if "notice-rail" in md:
            assert i_bar < md.index('class="notice-rail"'), title
        assert ">NIV<" in md and "ALL ACCOUNTS" in md, title
        assert ('<span class="k">Window</span>' in md) is windowed, title
        assert FIRST_HEADER[url] in html.unescape(md), title
        assert "premium-header" not in md, title           # masthead only on cold start
    _goto(at, "overview")
    md = _md(at)
    for label in ("Total Invested (Cost)", "Yield to Cost (WA)", "Annual Coupon Income", "Weighted Duration",
                  "Positions"):
        assert f">{label}<" in md, label
    from core.config import VERSION
    assert "app-footer" in md and "@thebullishvalue" in md and f"v{VERSION}" in md and " IST" in md


@pytest.mark.parametrize("url", list(PICKERS))
def test_form_pages_render_their_forms(apptest, url):
    at = apptest()
    at.run()
    _goto(at, url)
    _assert_clean(at, url)
    pick = [s for s in at.selectbox if s.label == PICKERS[url]]
    assert pick, url
    pick[0].select(pick[0].options[0]).run()
    md = _assert_clean(at, f"{url} picked")
    assert "terms-strip" in md, url
    assert at.button, f"{url}: the form's submit is missing"


def test_add_security_form_renders_and_rejects_into_the_notice_rail(apptest):
    at = apptest()
    at.run()
    _goto(at, "add-security")
    _assert_clean(at, "add-security")
    assert {t.label for t in at.text_input} >= {"Issuer Name", "ISIN", "Sector"}
    submit = [b for b in at.button if b.label == "Add security"]
    assert submit
    submit[0].click().run()                    # empty issuer/ISIN: rejected before any write
    md = _assert_clean(at, "add-security rejected")
    assert 'class="notice danger"' in md and "Issuer and ISIN are required." in md


def test_empty_book_is_a_cold_start(apptest, monkeypatch, tmp_path):
    import core.db
    monkeypatch.setattr(core.db, "DB_FILE", str(tmp_path / "empty.db"))
    at = apptest()
    at.run()
    md = _assert_clean(at, "cold start")
    assert "premium-header" in md and "lede-claim" in md and "outcome-grid" in md
    assert 'class="command-bar' not in md
    assert "Start Here" in md and "ISIN and press Fill" in md
    _goto(at, "add-security")
    md = _assert_clean(at, "cold add-security")
    assert 'class="command-bar' in md and "NO POSITIONS" in md
    _goto(at, "record-transaction")
    md = _assert_clean(at, "cold record-transaction")
    assert "No securities yet" in md


def test_tracked_data_is_never_the_test_database():
    import os

    import core.db
    assert Path(core.db.DB_FILE).resolve() != (REPO / "data" / "db" / "portfolio.db").resolve()
    assert Path(os.environ["NIVESA_DATA_DIR"]).resolve() != (REPO / "data").resolve()


def test_sample_book_builds_where_asked(tmp_path):
    """Sanity for anyone extending the suite: tests reach a book only through the sample-book builder."""
    import fixture_book
    assert fixture_book.build(tmp_path / "data") == tmp_path / "data" / "db" / "portfolio.db"
    assert (tmp_path / "data" / "db" / "portfolio.db").exists()
