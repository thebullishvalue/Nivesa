# -*- coding: utf-8 -*-
"""The intel collector (intel/) and its reader (core/intel.py), on invented samples only: no source is
reached and no family data is used. Each sample has the shape the live source returns."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import date, timedelta

import pandas as pd
import pytest

from intel import derive, grades, names, store
from intel.sources import Ctx, goldenpi, icra, infomerics, nsdl, smest
from intel.sources._match import isin_ratings, issuer_for

TODAY = date.today().isoformat()


# ── grades and names ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("text, want", [
    ("A -", ("A-", None, None)),
    ("BBB +", ("BBB+", None, None)),
    ("A+ /Stable", ("A+", "Stable", None)),
    ("[ICRA]A- (Stable)", ("A-", "Stable", None)),
    ("Crisil BBB+/Stable", ("BBB+", "Stable", None)),
    ("IVR BBB-/ Stable (Withdrawn)", ("BBB-", "Stable", None)),
    ("BBB Rating Watch with Negative Implications", ("BBB", None, "Negative")),
    ("AA (CE) Stable", ("AA", "Stable", None)),
    ("", (None, None, None)),
])
def test_grade_parse(text, want):
    assert grades.parse(text) == want


def test_grade_rank_and_agency():
    assert grades.rank("A-") > grades.rank("A") > grades.rank("AA")
    assert grades.rank("??") > grades.rank("D")
    assert grades.agency("INDIA RATING AND RESEARCH PVT. LTD") == "IND"
    assert grades.agency("Infomerics Valuation and Rating Pvt. Ltd") == "IVR"
    assert grades.agency("Acuité Ratings") == "ACUITE"
    assert grades.agency("nobody") is None


def test_names_same():
    assert names.same("Sample Finance Private Limited", "SAMPLE FINANCE")
    assert names.same("Demo Capital (India) Ltd", "DEMO CAPITAL (INDIA)")
    assert not names.same("Sample Finance", "Sample Fincorp")
    assert not names.same("Sample", "Sample Housing Finance")          # one word is not enough
    assert issuer_for("Sample Finance Limited", [{"issuer": "SAMPLE FINANCE", "legal": None}])["issuer"] == \
        "SAMPLE FINANCE"


def test_isin_ratings_in_an_annexure():
    text = ("Annexure: INE000X07011 NCD 100 CRISIL BBB+/Stable (Reaffirmed) INE000X07029 NCD 50 "
            "CRISIL BBB/Stable INE000X07037 Proposed NCD 20 Withdrawn")
    got = isin_ratings(text, {"INE000X07011", "INE000X07029", "INE000X07037"}, "CRISIL")
    assert got["INE000X07011"][0] == "BBB+" and got["INE000X07029"][0] == "BBB"
    assert "INE000X07037" not in got


# ── source parsers ───────────────────────────────────────────────────────────
SMEST_DOC = {"data": {
    "issuerOfSecurity": {"issuerName": "Sample Finance Private Limited"},
    "ratingOrganizationMasters": [
        {"organization": {"name": "CRISIL"}, "rating": {"rating": "A -"}, "ratingDate": "05/11/2026"},
        {"organization": {"name": "Infomerics"}, "rating": {"rating": "BBB+ Stable"}, "ratingDate": "01/02/2026"}],
    "quoteDetails": {"sellPrice": "100.42", "sellYield": "11.1", "maximumQuantity": "40"},
    "securityPriceHistory": [{"price": "99.9", "priceRecordedAt": "2026-10-01T10:00:00", "securityYield": "11.3"}],
}}


def test_smest_parse():
    got = smest.parse(SMEST_DOC, TODAY)
    assert got["legal"] == "Sample Finance Private Limited"
    assert [(r["agency"], r["grade"], r["rating_date"]) for r in got["ratings"]] == \
        [("CRISIL", "A-", "2026-11-05"), ("IVR", "BBB+", "2026-02-01")]
    q, h = got["prices"]
    assert (q["kind"], q["clean_price"], q["ytm"], q["stock"], q["price_date"]) == ("quote", 100.42, 11.1, 40.0, TODAY)
    assert (h["kind"], h["clean_price"], h["price_date"]) == ("history", 99.9, "2026-10-01")


GP_PAGE = ('<html><script type="application/ld+json">' + json.dumps({"@type": "Product", "additionalProperty": [
    {"name": "Credit rating", "value": "BBB+"}, {"name": "Rating agency", "value": "CARE"},
    {"name": "Subscription status", "value": "Out of stock"}, {"name": "Yield to maturity (YTM)", "value": "12.4"}]})
           + '</script><div><span>Clean Price</span><span>₹ 1,00.75</span></div></html>')


def test_goldenpi_parse():
    got = goldenpi.parse(GP_PAGE, TODAY)
    assert got["ratings"][0]["agency"] == "CARE" and got["ratings"][0]["grade"] == "BBB+"
    assert got["ratings"][0]["rating_date"] is None
    p = got["prices"][0]
    assert (p["clean_price"], p["ytm"], p["stock"]) == (100.75, 12.4, 0.0)
    assert goldenpi.parse("<html>no data</html>", TODAY) == {"ratings": [], "prices": []}


def test_nsdl_parsers():
    page = '<a href="/nsdl/2026-12/Download_the_entire_list_of_Debt_Instruments_%28including_Redeemed%29_as_on_23.12.2026.xls">x</a>'
    url, fdate = nsdl.latest_file(page)
    assert fdate == "2026-12-23" and url.startswith("http")
    r = nsdl.parse_rating("A- INDIA RATING AND RESEARCH PVT. LTD DT 04-03-2025")
    assert (r["agency"], r["grade"], r["rating_date"]) == ("IND", "A-", "2025-03-04")
    assert nsdl.parse_rating("") is None
    head = ["COMPANY", "ISIN", "COUPON_RATE", "FREQUENCY_OF_THE_INTEREST_PAYMENT", "DATE_OF_ALLOTMENT",
            "REDEMPTION", "PUT_CALL_OPTION", "TOTAL_ISSUE_SIZE", "DEFAULTED_IN_REDEMPTION",
            "CREDIT_RATING_CREDIT_RATING_AGENCY"]
    rows = [["SAMPLE FINANCE", "INE000X07011", "11.5", "Monthly", "21 June 2025", "21 June 2028", "Put: NA; Call: NA",
             "100", "No", "BBB+ CRISIL RATINGS LIMITED DT 16-12-2025"],
            ["SAMPLE FINANCE", "INE000X07011", "11.5", "Monthly", "21 June 2025", "21 June 2028", "Put: NA; Call: NA",
             "100", "No", "BBB ACUITE RATINGS AND RESEARCH LIMITED DT 01-01-2025"],
            ["OTHER", "INE999Z07011", "9", "Annual", "", "", "", "", "Yes", ""]]
    raw = ("\t".join(head) + "\n" + "\n".join("\t".join(r) for r in rows)).encode()
    got = nsdl.parse_rows(raw, {"INE000X07011"})
    assert list(got) == ["INE000X07011"]
    assert {(r["agency"], r["grade"]) for r in got["INE000X07011"]["ratings"]} == {("CRISIL", "BBB+"), ("ACUITE", "BBB")}
    t = got["INE000X07011"]["terms"]
    assert t["coupon"] == 11.5 and t["maturity"] == "2028-06-21" and not t["defaulted"]


def test_icra_page_and_infomerics_headline():
    page = "<script>var RatingDetails = " + json.dumps({
        "LatestRationalReportDetails": {"CompanyName": "Sample Finance Private Limited", "RationalDate": "2026-10-15T00:00:00",
                                        "RationaleTitle": "Sample Finance: rating reaffirmed", "RationalId": 123},
        "LstRatingInstrumentData": [
            {"Instrument": "Subordinated Debt", "Long": "[ICRA]BBB+", "LongOutlook": "(Stable)"},
            {"Instrument": "Non-convertible Debenture", "Long": "[ICRA]A-", "LongOutlook": "(Stable)"}]}) + ";</script>"
    got = icra.parse_page(page)
    assert got["date"] == "2026-10-15" and got["id"] == 123 and got["ncd"] == ("A-", "Stable", None)
    assert icra.parse_page("<html></html>") is None
    line, g = infomerics.headline("Facilities  Long Term Rating\nIVR BBB-/Stable (Rating Assigned) more text")
    assert line.startswith("IVR BBB-/Stable") and g == ("BBB-", "Stable", None)


# ── the derivation rule ──────────────────────────────────────────────────────
def _obs(agency, source, grade, rating_date="", seen=TODAY, isin="INE000X07011", **kw):
    return {"isin": isin, "agency": agency, "source": source, "grade": grade, "outlook": kw.get("outlook", ""),
            "watch": kw.get("watch", ""), "rating_date": rating_date, "text": "", "first_seen": seen, "last_seen": seen}


def test_newest_rating_per_agency_wins_and_lowest_agency_counts():
    rows = [_obs("CRISIL", "NSDL", "A", "2025-01-01"), _obs("CRISIL", "SMEST", "BBB+", "2026-06-01"),
            _obs("IVR", "SMEST", "A-", "2026-01-01"), _obs("CRISIL", "GoldenPi", "AA")]
    e = derive.effective(rows)["INE000X07011"]
    assert e["agencies"]["CRISIL"]["grade"] == "BBB+"           # newer date beats the older NSDL record
    assert e["grade"] == "BBB+" and e["agency"] == "CRISIL"     # lowest of BBB+ and A-


def test_dateless_counts_only_without_a_dated_one_and_ties_prefer_the_agency():
    e = derive.effective([_obs("CARE", "GoldenPi", "BBB")])["INE000X07011"]
    assert e["grade"] == "BBB" and e["rating_date"] is None
    e = derive.effective([_obs("CARE", "GoldenPi", "BB"), _obs("CARE", "NSDL", "BBB", "2025-01-01")])["INE000X07011"]
    assert e["grade"] == "BBB"
    e = derive.effective([_obs("ICRA", "SMEST", "BBB", "2026-01-01"), _obs("ICRA", "ICRA", "BBB+", "2026-01-01")])
    assert e["INE000X07011"]["source"] == "ICRA"


def test_a_rating_a_platform_dropped_is_not_carried_forward():
    old = (date.today() - timedelta(days=5)).isoformat()
    rows = [_obs("IND", "SMEST", "BB", "2026-01-01", seen=old), _obs("CRISIL", "SMEST", "A", "2026-02-01")]
    e = derive.effective(rows)["INE000X07011"]
    assert set(e["agencies"]) == {"CRISIL"} and e["grade"] == "A"


def test_a_withdrawn_agency_drops_out():
    rows = [_obs("IVR", "SMEST", "BBB", "2026-01-08"), _obs("ACUITE", "SMEST", "A-", "2026-04-07")]
    acts = [{"agency": "IVR", "matched_issuer": "SAMPLE FINANCE", "action_date": "2026-12-15",
             "title": "Sample Finance Limited: IVR BBB/ Stable (Withdrawn)"}]
    e = derive.effective(rows, acts, {"INE000X07011": "SAMPLE FINANCE"})["INE000X07011"]
    assert e["grade"] == "A-" and e["withdrawn"] == {"IVR": "2026-12-15"}
    # a withdrawal older than the agency's newest rating does not count
    acts[0]["action_date"] = "2025-12-01"
    assert derive.effective(rows, acts, {"INE000X07011": "SAMPLE FINANCE"})["INE000X07011"]["grade"] == "BBB"


# ── store ────────────────────────────────────────────────────────────────────
def test_store_new_values_and_same_day_quotes(tmp_path):
    c = store.connect(str(tmp_path / "i.db"))
    kw = dict(isin="INE000X07011", agency="CRISIL", source="SMEST", grade="A", outlook="Stable", watch=None,
              rating_date="2026-01-01", text="A Stable")
    assert store.put_rating(c, **kw) and not store.put_rating(c, **kw)
    p = dict(isin="INE000X07011", source="SMEST", price_date=TODAY, kind="quote", ytm=11.0, stock=1)
    store.put_price(c, clean_price=100.0, **p)
    store.put_price(c, clean_price=100.5, **p)
    assert [tuple(r) for r in c.execute("SELECT clean_price FROM price_obs")] == [(100.5,)]
    assert store.put_event(c, kind="rating", isin="X", issuer="I", detail="d", source="s")
    assert not store.put_event(c, kind="rating", isin="X", issuer="I", detail="d", source="s")


def test_ctx_recent():
    ctx = Ctx(conn=None, fetch=None, watch=[], lookback_days=10)
    assert ctx.recent(TODAY) and not ctx.recent("2000-01-01") and not ctx.recent(None)


# ── a whole run, sources faked ───────────────────────────────────────────────
def _ledger(path):
    with closing(sqlite3.connect(path)) as c, c:
        c.execute("CREATE TABLE securities (bond_id TEXT, issuer TEXT, isin TEXT, maturity_date TEXT, "
                  "face_value REAL DEFAULT 1000)")
        c.execute("CREATE TABLE transactions (bond_id TEXT, transaction_type TEXT, units REAL)")
        far = (date.today() + timedelta(days=700)).isoformat()
        c.executemany("INSERT INTO securities (bond_id, issuer, isin, maturity_date) VALUES (?,?,?,?)",
                      [("B1", "SAMPLE FINANCE", "INE000X07011", far), ("B2", "OLD CO", "INE111Y07011", "2000-01-01")])
        c.execute("INSERT INTO transactions VALUES ('B1', 'Buy', 10)")


def test_run_records_changes_and_isolates_a_failing_source(tmp_path, monkeypatch):
    from intel import run as runmod
    ledger, out = str(tmp_path / "p.db"), str(tmp_path / "i.db")
    _ledger(ledger)
    grade = {"g": "A"}

    class Good:
        @staticmethod
        def collect(ctx):
            assert [w["isin"] for w in ctx.watch] == ["INE000X07011"]      # matured bond not watched
            return store.put_rating(ctx.conn, isin="INE000X07011", agency="CRISIL", source="SMEST", grade=grade["g"],
                                    outlook="Stable", watch=None, rating_date=TODAY, text=grade["g"])

    class Broken:
        @staticmethod
        def collect(ctx):
            raise RuntimeError("site changed")

    monkeypatch.setattr(runmod, "SOURCES", (("Good", Good), ("Broken", Broken)))
    assert runmod.run(ledger, out) == 0
    grade["g"] = "BBB+"
    import time
    time.sleep(1.1)                       # the second run of the day: a later run stamp
    assert runmod.run(ledger, out) == 0
    with closing(sqlite3.connect(out)) as c:
        ev = c.execute("SELECT kind, detail FROM event").fetchall()
        st = dict(c.execute("SELECT source, last_error FROM source_status").fetchall())
    assert ev == [("rating", f"CRISIL A Stable → BBB+ Stable — downgrade, rated {TODAY} (seen on SMEST)")]
    assert st["Good"] is None and "site changed" in st["Broken"]


# ── the app's reader ─────────────────────────────────────────────────────────
@pytest.fixture
def intel_db(tmp_path, monkeypatch):
    import core.db as _db
    monkeypatch.setattr(_db, "DB_FILE", str(tmp_path / "portfolio.db"))
    c = store.connect(str(tmp_path / "intel.db"))
    return c


def test_reader_is_silent_without_intel(tmp_path, monkeypatch):
    import core.db as _db
    from core import intel
    monkeypatch.setattr(_db, "DB_FILE", str(tmp_path / "portfolio.db"))
    df = pd.DataFrame({"bond_id": ["B1"], "isin": ["INE000X07011"], "credit_rating": ["A"]})
    assert not intel.available()
    assert intel.apply_live_ratings(df).equals(df)
    assert intel.notices(df) == [] and intel.live_ratings() == {}


def test_reader_applies_live_ratings_and_overrides(intel_db):
    from core import intel
    store.put_rating(intel_db, isin="INE000X07011", agency="CRISIL", source="SMEST", grade="BBB+", outlook="Stable",
                     watch=None, rating_date="2026-06-01", text="")
    intel_db.commit()
    df = pd.DataFrame({"bond_id": ["B1", "B2"], "isin": ["INE000X07011", "INE222Z07011"], "credit_rating": ["A", "AA"],
                       "issuer": ["SAMPLE FINANCE", "OTHER"]})
    got = intel.apply_live_ratings(df)
    assert list(got["credit_rating"]) == ["BBB+", "AA"]
    assert list(got["rating_source"]) == ["CRISIL · SMEST", "Entered"]
    got = intel.apply_live_ratings(df, {"B1": {"grade": "BBB", "set_on": TODAY}})
    assert got["credit_rating"][0] == "BBB" and got["rating_source"][0] == "Override"
    t = intel.rating_table(intel.apply_live_ratings(df))
    assert bool(t.loc[t["isin"] == "INE000X07011", "differs"].iloc[0])


def test_terms_check_against_nsdl(intel_db):
    from core import intel
    intel_db.execute("INSERT INTO instrument (isin, company, coupon, frequency, maturity, put_call, defaulted, file_date, "
                     "last_seen) VALUES (?,?,?,?,?,?,?,?,?)",
                     ("INE000X07011", "SAMPLE", 11.5, "Monthly", "2028-06-21",
                      "Put: 21/06/2027;NA; Call: NA", 1, "2026-12-23", TODAY))
    intel_db.commit()
    secs = pd.DataFrame([{"issuer": "SAMPLE FINANCE", "isin": "INE000X07011", "coupon_rate": 0.115,
                          "maturity_date": "2027-06-21", "frequency": "Monthly", "put_date": None, "call_date": None}])
    chk = intel.terms_check(secs)
    fields = dict(zip(chk["field"], chk["nsdl"]))
    assert set(fields) == {"Defaulted in redemption", "Maturity"}        # option dates: Maturity page (3.12.0)
    assert "put date" in fields["Maturity"]
    assert intel.option_dates("May 01, 2027 , 21st June 2027; 16.03.2027") == ["2027-03-16", "2027-05-01", "2027-06-21"]


def test_market_value_uses_the_newest_price(intel_db):
    from core import intel
    old = (date.today() - timedelta(days=100)).isoformat()
    for src, d, kind, px in (("SMEST", old, "history", 98.0), ("GoldenPi", TODAY, "quote", 101.0),
                             ("SMEST", TODAY, "history", 100.0)):
        store.put_price(intel_db, isin="INE000X07011", source=src, price_date=d, kind=kind, clean_price=px, ytm=None,
                        stock=None)
    store.put_price(intel_db, isin="INE222Z07011", source="SMEST", price_date=old, kind="quote", clean_price=90.0,
                    ytm=None, stock=None)
    intel_db.commit()
    df = pd.DataFrame({"issuer": ["A", "B"], "isin": ["INE000X07011", "INE222Z07011"], "account": ["X", "X"],
                       "position_face_value": [100000.0, 50000.0], "cost_basis": [99000.0, 50000.0],
                       "accrued_interest": [10.0, 5.0]})
    priced, unpriced = intel.market_value(df)
    assert priced["market_value"].tolist() == [101000.0] and priced["unrealized"].tolist() == [2000.0]
    assert priced["source"].tolist() == ["GoldenPi quote"]
    assert unpriced["isin"].tolist() == ["INE222Z07011"] and unpriced["last_price"].tolist() == [90.0]


def test_notices_for_default_and_recent_downgrade(intel_db):
    from core import intel
    store.put_event(intel_db, kind="default", isin="INE000X07011", issuer="SAMPLE", detail="Defaulted in redemption",
                    source="NSDL")
    store.put_event(intel_db, kind="rating", isin="INE000X07011", issuer="SAMPLE", detail="CRISIL A → BBB+ — downgrade",
                    source="SMEST")
    store.put_event(intel_db, kind="rating", isin="INE000X07011", issuer="SAMPLE", detail="CRISIL BBB+ → A — upgrade",
                    source="SMEST")
    intel_db.commit()
    df = pd.DataFrame({"isin": ["INE000X07011"]})
    kinds = [n["kind"] for n in intel.notices(df)]
    assert sorted(kinds) == ["danger", "warning"]


def test_options_ahead_and_watch_reasons(intel_db):
    """3.12.0: call and put dates from NSDL and SMEST, merged per bond and date; a close one joins the watch."""
    from core import intel
    soon = (date.today() + timedelta(days=10)).isoformat()
    later = (date.today() + timedelta(days=200)).isoformat()
    d = lambda iso: f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"  # noqa: E731
    intel_db.execute("INSERT INTO instrument (isin, company, coupon, frequency, maturity, put_call, defaulted, file_date, "
                     "last_seen) VALUES (?,?,?,?,?,?,?,?,?)",
                     ("INE000X07011", "SAMPLE", 11.5, "Monthly", "2029-06-21",
                      f"Put: NA; Call: {d(soon)}, {d(later)}", 0, "2026-12-23", TODAY))
    intel_db.execute("INSERT INTO bond (isin, legal, calls, puts, maturities) VALUES (?,?,?,?,?)",
                     ("INE000X07011", "SAMPLE FINANCE LIMITED", json.dumps([later]), "[]", "[]"))
    intel_db.commit()
    df = pd.DataFrame({"bond_id": ["b1"], "issuer": ["SAMPLE FINANCE"], "isin": ["INE000X07011"], "account": ["X"],
                       "position_face_value": [100000.0]})
    o = intel.options_ahead(df)
    assert o["date"].astype(str).tolist() == [soon, later] and o["source"].tolist() == ["NSDL", "NSDL · SMEST"]
    assert any("call date" in r for r in intel.watch_reasons(df)["b1"])
    assert any("call" in n["title"] for n in intel.notices(df))


def test_lookup_fills_the_form_from_the_collected_page_and_flags_nsdl(intel_db):
    """3.13.0: data first — every field SMEST's page gives is mapped to the form's own options; where NSDL's
    record disagrees, the lookup says so."""
    from core import intel
    intel_db.execute("INSERT INTO bond (isin, legal, coupon, frequency, secured, face, issue_date, maturities, calls, "
                     "puts, guarantee, issue_size, sector, mode, day_count, listing, next_ip, updated) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     ("INE000X07011", "Sample Finvest Limited", 11.5, "Monthly", "Senior Secured", 1000.0,
                      "2025-06-21", json.dumps([["2027-06-21", 50.0], ["2028-06-21", 50.0]]), "[]",
                      json.dumps(["2027-06-21"]), "Non-Guaranteed", "25 Crs.", "NBFC", "Private Placement",
                      "Actual/Actual", "BSE", "2027-01-31", TODAY))
    intel_db.execute("INSERT INTO instrument (isin, company, coupon, frequency, maturity, put_call, defaulted, file_date, "
                     "last_seen) VALUES (?,?,?,?,?,?,?,?,?)",
                     ("INE000X07011", "SAMPLE", 11.5, "Monthly", "2029-06-21", "Put: 21/06/2028; Call: NA", 0,
                      "2026-12-23", TODAY))
    intel_db.commit()
    got = intel.lookup_isin("ine000x07011", live_fetch=False)
    assert got["issuer"] == "SAMPLE FINVEST" and got["frequency"] == "Monthly" and got["face"] == 1000.0
    assert got["maturity"] == "2028-06-21" and got["schedule"] == [("2027-06-21", 500.0), ("2028-06-21", 500.0)]
    assert got["day_count"] == "Actual/Actual" and got["listing"] == "BSE" and got["interest_day"] == 31
    assert got["notes"] == "Senior Secured; issue size 25 Crs.; Private Placement"     # no "Non-Guaranteed by"
    assert got["source"].startswith("SMEST, as collected")
    assert got["conflicts"] == ["NSDL's record gives maturity 2029-06-21; SMEST's date is a put or call date"]
    assert intel.lookup_isin("INE999Z07011", live_fetch=False) is None


def test_every_date_reads_one_way():
    from core.formatting import fmt_points, fmt_price, fmt_years, nice_dates
    assert nice_dates("Infomerics, 2026-12-14: loss of -11.59 Cr; FY 2024-2025") == \
        "Infomerics, 14 Dec 2026: loss of −11.59 Cr; FY 2024-2025"
    assert nice_dates("INE0IID07744 · 2026-13-40") == "INE0IID07744 · 2026-13-40"
    assert fmt_points(11.937) == "11.94%" and fmt_points(-0.001) == "0.00%" and fmt_points(None) == "—"
    assert fmt_price(98.8095) == "98.81" and fmt_years(2.245) == "2.25y"


def test_nsdl_option_fields_and_the_rail_wording(intel_db):
    """3.15.1: only the first field of an NSDL put/call side is the option date; the later dates are notice
    dates. The rail says what the ledger already assumes, against the ledger's maturity."""
    from core import intel
    o = intel.nsdl_options("Put: 15/06/2027;01/05/2027;16/03/2027;NA Call:")
    assert o["Put"] == (["2027-06-15"], ["2027-03-16", "2027-05-01"]) and o["Call"] == ([], [])
    c = intel.nsdl_options("Put:  Call: 20/09/2027;21/08/2027;30 Days;Issuers right")
    assert c["Call"] == (["2027-09-20"], ["2027-08-21"])
    put = (date.today() + timedelta(days=60)).isoformat()
    note = (date.today() + timedelta(days=8)).isoformat()
    d = lambda iso: f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"  # noqa: E731
    intel_db.execute("INSERT INTO instrument (isin, company, coupon, frequency, maturity, put_call, defaulted, file_date, "
                     "last_seen) VALUES (?,?,?,?,?,?,?,?,?)",
                     ("INE000X07011", "SAMPLE", 11.5, "Monthly", "2029-06-21",
                      f"Put: {d(put)};{d(note)};NA Call:", 0, "2026-12-23", TODAY))
    intel_db.commit()
    df = pd.DataFrame({"bond_id": ["b1"], "issuer": ["SAMPLE FINANCE"], "isin": ["INE000X07011"], "account": ["X"],
                       "position_face_value": [100000.0], "maturity_date": [pd.Timestamp(put)]})
    opts = intel.options_ahead(df, intel.OPTION_NOTICE_DAYS)     # the put is 60 days out; its notice date, 8
    assert opts["date"].astype(str).tolist() == [put] and opts["notice"].iloc[0]
    body = [n["body"] for n in intel.notices(df) if "put" in n["title"]][0]
    assert "already repays it on this date" in body and "notice dates" in body
    df["maturity_date"] = pd.Timestamp("2029-06-21")
    body = [n["body"] for n in intel.notices(df) if "put" in n["title"]][0]
    assert "set the maturity to this date and record the repayment" in body
