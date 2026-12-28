"""4.13.0: SMEST's offers read again from the app. SMEST here is invented, and nothing leaves the machine."""
from __future__ import annotations

import shutil
from contextlib import closing
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import core.db as _db
from core import intel, policy
from intel import refresh, store
from intel.sources import Ctx, market
from ui import storage
from ui.pages import page_policy

A, B, C, H = "INE000X07011", "INE000X07029", "INE000X07037", "INE000X07045"
OLD, NEW = "2026-12-04T01:00:00+00:00", "2026-12-04T09:00:00+00:00"


class Smest:
    """The two addresses a refresh asks: the list, and one page a bond."""
    def __init__(self, offers, down=(), grade="A"):
        self.offers, self.down, self.grade, self.asked, self.until = offers, set(down), grade, [], None

    def post_json(self, url, body):
        return [{"isin": i, "security_name": f"Sample {i}", "sell_price": "99.5", "sell_yield": y, "frequency_of_interest": f,
                 "secured_or_unsecured": "Senior Secured"} for i, y, f in self.offers]

    def json(self, url):
        i = url.rstrip("/").split("/")[-1]
        self.asked.append(i)
        if i in self.down:
            raise OSError("no answer")
        return {"data": {"isin": i, "issuerOfSecurity": {"issuerName": f"Sample {i} Limited"},
                         "quoteDetails": {"sellPrice": "99.5", "sellYield": "12", "maximumQuantity": 700000},
                         "ratingOrganizationMasters": [
                             {"rating": {"rating": f"{ag} {self.grade} / Stable"}, "organization": {"name": ag}, "ratingDate": "01/11/2026"}
                             for ag in ("CRISIL", "ICRA")]}}


@pytest.fixture
def file(tmp_path, monkeypatch):
    f = tmp_path / "intel.db"
    monkeypatch.setattr(_db, "DB_FILE", str(tmp_path / "portfolio.db"))
    monkeypatch.setattr(store, "today", lambda: "2026-12-04")
    with closing(store.connect(str(f))) as c:
        c.execute("INSERT INTO watch (isin, issuer, held) VALUES (?, 'HELD', 1)", (H,))
        _read(c, Smest([(A, 12, "Monthly"), (B, 12, "Monthly"), (H, 11, "Monthly"), (C, 9, "Yearly")]), OLD)
    return f


def _read(conn, site, at):
    store._RUN_SEEN = at
    market.read_offers(Ctx(conn=conn, fetch=site, watch=[{"isin": H, "issuer": "HELD", "held": 1}]), held_too=True)
    store.source_result(conn, market.NAME, True, 1)
    conn.execute("UPDATE source_status SET last_ok = ?", (at,))
    conn.commit()


def _q(f, sql, *a):
    with closing(store.connect(str(f))) as c:
        return [tuple(r) for r in c.execute(sql, a)]


def test_an_offer_gone_since_is_kept_for_the_day_but_not_on_sale(file):
    with closing(store.connect(str(file))) as c:
        _read(c, Smest([(A, 12.5, "Monthly")]), NEW)
    m = intel.market()
    assert [o["isin"] for o in m["offers"]] == [A] and {o["isin"] for o in m["gone"]} == {B, C, H}
    assert m["offers"][0]["yield"] == 12.5 and m["read"] == datetime(2026, 12, 4, 9, tzinfo=timezone.utc)
    assert len(intel.offer_yields()) == 4
    with closing(store.connect(str(file))) as c:                  # back on sale
        _read(c, Smest([(A, 12, "Monthly"), (B, 12, "Monthly")]), "2026-12-04T12:00:00+00:00")
    assert {o["isin"] for o in intel.market()["offers"]} == {A, B}


def test_a_file_from_before_reads_as_it_did(file):
    with closing(store.connect(str(file))) as c:
        c.execute("ALTER TABLE offer DROP COLUMN gone")
        c.commit()
    assert len(intel.market()["offers"]) == 4 and intel.market()["gone"] == []


def test_a_bond_that_left_the_list_still_counts_in_the_days_median():
    p = policy.DEFAULTS
    o = lambda i, y: {"isin": i, "name": i, "price": 99, "yield": y, "frequency": "Monthly"}  # noqa: E731
    b = lambda i: {"isin": i, "secured": p["secured"], "coupon": 12, "maturities": "[]"}  # noqa: E731
    ids = [f"X{i}" for i in range(4)]
    m = {"offers": [o("X0", 18)], "gone": [], "bonds": {i: b(i) for i in ids}, "quotes": {}, "reports": {}, "fins": {}}
    live = {i: {"grade": "A", "agency": "CRISIL", "agencies": {"CRISIL": {"grade": "A", "outlook": "Stable"}}} for i in ids}
    alone = policy.candidates(m, live, None, p)
    full = policy.candidates({**m, "gone": [o(i, 12) for i in ids[1:]]}, live, None, p)
    assert [c.isin for c in full] == ["X0"]
    assert not alone[0].spread_out and full[0].spread_out


def test_a_refresh_reads_held_bonds_too_and_leaves_the_file_alone(file):
    was, site = file.read_bytes(), Smest([(A, 12, "Monthly"), (H, 11, "Monthly"), (C, 9, "Yearly")])
    got = refresh.read(str(file), site)
    assert file.read_bytes() == was and (got["offers"], got["pages"], got["missed"]) == (3, 2, 0)
    assert set(site.asked) == {A, H}, "a held bond on sale has a stock and a price to read; a yearly one is not bought"
    seen = {r[0] for r in _q(got["file"], "SELECT DISTINCT last_seen FROM rating_obs WHERE isin = ?", A)}
    assert len(seen) == 1, "one look, one stamp: two would drop an agency"


@pytest.mark.parametrize("site", [Smest([]), Smest([(A, 12, "Monthly")], down=[A])])
def test_a_read_that_fails_leaves_nothing_behind(file, site):
    was = file.read_bytes()
    with pytest.raises(Exception):
        refresh.read(str(file), site)
    assert file.read_bytes() == was and [p.name for p in file.parent.glob("intel.db*")] == ["intel.db"]


def test_the_later_reading_stays_whichever_file_comes_last(file, tmp_path):
    late, coll = tmp_path / "late.db", tmp_path / "coll.db"
    shutil.copy(file, late), shutil.copy(file, coll)
    with closing(store.connect(str(late))) as c:
        _read(c, Smest([(A, 13, "Monthly"), (B, 12, "Monthly")], down=[B], grade="BBB"), NEW)
    with closing(store.connect(str(coll))) as c:              # a collector that read SMEST in between, with news of its own
        _read(c, Smest([(A, 12, "Monthly"), (B, 12, "Monthly"), (C, 9, "Yearly")], grade="A-"), "2026-12-04T05:00:00+00:00")
        c.execute("INSERT INTO event (seen, kind, detail) VALUES ('2026-12-04', 'rating', 'news')")
        c.commit()
    assert refresh.carry(str(late), str(coll)) is True
    assert _q(coll, "SELECT isin, yield FROM offer WHERE gone = 0 ORDER BY 1") == [(A, 13.0), (B, 12.0)]
    assert _q(coll, "SELECT count(*) FROM offer")[0][0] == 4 and _q(coll, "SELECT isin, detail FROM event") == [(None, "news")] + [
        (A, f"{ag} A- Stable → BBB Stable — downgrade, rated 2026-11-01 (seen on SMEST)") for ag in ("CRISIL", "ICRA")]
    from intel import derive
    with closing(store.connect(str(coll))) as c:
        eff = derive.effective(c.execute("SELECT * FROM rating_obs").fetchall())
    assert eff[A]["grade"] == "BBB" and set(eff[A]["agencies"]) == {"CRISIL", "ICRA"}
    assert eff[B]["grade"] == "A-" and set(eff[B]["agencies"]) == {"CRISIL", "ICRA"}, "its page was not read: the collector's stays"
    assert refresh.carry(str(late), str(coll)) is False, "once is enough"
    assert refresh.carry(str(file), str(coll)) is False, "an older reading never takes a newer one's place"


@pytest.fixture
def button(file, monkeypatch):
    calls = []
    real = refresh.read

    def read(path, fetch=None):
        calls.append(path)
        return real(path, storage_site[0])
    storage_site = [Smest([(A, 12, "Monthly")])]
    monkeypatch.setattr(refresh, "read", read)
    monkeypatch.setitem(storage._FAILED, "at", 0.0)
    return SimpleNamespace(calls=calls, site=storage_site)


def test_the_button_puts_the_new_list_in_place_then_waits(file, button):
    assert storage.refresh_offers() == (True, "")
    assert [o["isin"] for o in intel.market()["offers"]] == [A]
    done, said = storage.refresh_offers()
    assert not done and "next read can be made from" in said and len(button.calls) == 1
    assert [p.name for p in file.parent.glob("intel.db*")] == ["intel.db"]


def test_when_smest_does_not_answer_the_last_list_stays_and_the_page_says_so(file, button):
    button.site[0] = Smest([])
    done, said = storage.refresh_offers()
    assert not done and "04 Dec 2026" in said and len(intel.market()["offers"]) == 4
    assert "Try again in a minute" in storage.refresh_offers()[1] and len(button.calls) == 1


def test_a_page_missed_is_said(file, button):
    button.site[0] = Smest([(A, 12, "Monthly"), (B, 12, "Monthly")], down=[B])
    done, said = storage.refresh_offers()
    assert done and said.startswith("1 of 2 bond pages not read")
    read = intel.offers_read()
    assert storage.offers_missed(read) == said, "to whoever opens the page, also when the one who pressed has left it"
    assert storage.offers_missed(read.replace(year=2027)) == "", "and not of another list"


def test_two_presses_at_once_read_once(file, button):
    assert storage._READING.acquire(blocking=False)
    try:
        assert "being read already" in storage.refresh_offers()[1] and not button.calls
    finally:
        storage._READING.release()


def test_a_collectors_older_file_does_not_undo_a_refresh(file, button, monkeypatch):
    older = file.read_bytes()
    assert storage.refresh_offers()[0]
    monkeypatch.setattr(storage, "settings", lambda: {"repo": "o/r", "token": "t", "path": "portfolio.db", "branch": None})
    monkeypatch.setattr(storage, "_INTEL", {"at": 0.0, "sha": None, "error": None})
    monkeypatch.setattr(storage.GitHubStore, "fetch", lambda self: (older, "sha"))
    storage.refresh_intel(force=True)
    assert storage._INTEL["error"] is None and [o["isin"] for o in intel.market()["offers"]] == [A]


def _c(isin, yld, fails=()):
    return SimpleNamespace(isin=isin, issuer=f"SAMPLE {isin[-2:]}", yld=yld, fails=list(fails))


def test_the_changes_name_the_new_the_lost_and_the_moved():
    bad = [("Price", "clean price 95.00")]
    rows = page_policy.offer_changes([_c(A, 12), _c(B, 12), _c(C, 12), _c("GONEFAIL", 12, bad), _c("SAME", 12)],
                                     [_c(A, 12.4), _c(C, 12, bad), _c(H, 13), _c("SAME", 12.001)])
    assert [(r["isin"], r["change"], r["why"]) for r in rows] == [
        (H, "New on sale", "—"), (B, "Off sale", "—"), (C, "Fails now", "Price: clean price 95.00"), (A, "Yield moved", "—")]
    assert (rows[3]["before"], rows[3]["yield"]) == (12, 12.4)


def test_times_read_on_the_users_clock():
    t = datetime(2026, 12, 28, 4, 19, tzinfo=timezone.utc)
    assert page_policy._read_at(t) == "28 Dec 2026, 09:49 IST" and page_policy._read_at(None) == "—"


def test_pick_draws_its_boxes_before_the_refresh_can_start_the_page_again():
    import inspect
    src = inspect.getsource(page_policy.render_pick_page)
    assert src.index("st.number_input(") < src.index("_offers_strip(") and " value=0.0" not in src


def test_the_scheduled_collector_reads_as_before(file):
    """Held bonds are left to its own SMEST source, and an old report is read again; a refresh reads only a missing one."""
    site = Smest([(A, 12, "Monthly"), (H, 11, "Monthly")])
    with closing(store.connect(str(file))) as c:
        store.begin_look()
        assert market.collect(Ctx(conn=c, fetch=site, watch=[{"isin": H, "issuer": "HELD", "held": 1}])) >= 2
        assert site.asked == [A]
        c.execute("UPDATE bond SET issuer_uuid = 'u-' || isin")
        c.execute("INSERT INTO issuer_report (uuid, fetched) VALUES (?, '2020-01-01')", (f"u-{A}",))
        n = c.execute("SELECT count(*) FROM bond").fetchone()[0]
        for only, asked in ((True, n - 1), (False, n)):
            reports = Smest([])
            reports.json = lambda url, r=reports: r.asked.append(url) or {}
            market.read_reports(Ctx(conn=c, fetch=reports, watch=[]), only_missing=only)
            assert len(reports.asked) == asked


# ── where a refresh is felt ──────────────────────────────────────────────────
def _book():
    import pandas as pd
    return pd.DataFrame([{"isin": H, "issuer": "HELD", "account": "HIMA", "position_face_value": 100000.0, "cost_basis": 100000.0,
                          "accrued_interest": 0.0, "bond_id": "b", "credit_rating": "A", "maturity_date": pd.Timestamp("2028-01-01")}])


def test_a_downgrade_seen_by_a_refresh_is_told_as_the_collector_tells_it(file, button):
    from datetime import date
    button.site[0] = Smest([(A, 12, "Monthly"), (H, 11, "Monthly")], grade="BB+")
    before = intel.latest_prices(date(2026, 12, 4))[H]["clean_price"]
    assert storage.refresh_offers()[0]
    assert intel.live_ratings()[H]["grade"] == "BB+" and before == intel.latest_prices(date(2026, 12, 4))[H]["clean_price"] == 99.5
    told = [n for n in intel.notices(_book(), date(2026, 12, 4)) if n["title"] == "HELD — rating"]
    assert len(told) == 2 and "downgrade" in told[0]["body"]
    ev = intel.events()
    assert set(ev[ev["isin"] == H]["issuer"]) == {"HELD"}
    storage.refresh_offers()
    assert len(intel.events()) == len(ev), "said once"


def test_a_late_collector_is_not_said_of_offers_read_since(file):
    with closing(store.connect(str(file))) as c:
        c.execute("INSERT INTO run (started, finished, status) VALUES (?, '2026-12-01T00:00:00+00:00', 'ok')", (OLD,))
        c.commit()
    body = next(n["body"] for n in intel.notices(_book()) if n["title"] == "Sources not refreshed")
    assert "01 Dec 05:30 IST" in body and "SMEST's offers of 04 Dec 06:30 IST" in body
    with closing(store.connect(str(file))) as c:
        c.execute("UPDATE source_status SET last_ok = '2026-11-30T00:00:00+00:00'")
        c.commit()
    body = next(n["body"] for n in intel.notices(_book()) if n["title"] == "Sources not refreshed")
    assert "ratings, prices and offers are as of then" in body


def test_a_pick_is_kept_by_the_numbers_as_set_not_as_the_market_moves_them():
    """A new list can move the least returns; a pick keyed by them left the page without a word."""
    import inspect
    src = inspect.getsource(page_policy.render_pick_page)
    assert "policy.saved_params(), sort_keys" in src and "json.dumps(p," not in src


def test_a_refused_press_is_said_beside_the_button_and_logged(file, button, monkeypatch):
    lines = []
    monkeypatch.setattr(storage, "said", lambda *a, **k: lines.append((a[1], k)))
    assert storage.refresh_offers()[0] and not storage.refresh_offers()[0]
    assert [x[0] for x in lines] == ["live", "skipped"] and lines[0][1]["took"] >= 0
    import inspect
    assert "say_here(" in inspect.getsource(page_policy._offers_strip)


def test_nothing_of_the_refresh_is_loose_on_the_page():
    """What changed and what was missed stood under the box, between it and the cards."""
    import inspect
    src = inspect.getsource(page_policy._offers_strip)
    assert src.count("render_note(") == 1 and src.index("st.container(key=") < src.index("render_note(")
    for page in (page_policy.render_pick_page, page_policy._render_result):
        assert "render_note(" not in inspect.getsource(page), "what else to know of a pick is in its table's foot"
