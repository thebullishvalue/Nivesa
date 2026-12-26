"""4.7.3: the rating feeds, a second pass. Every name, ISIN and figure here is invented."""
from __future__ import annotations

import re
from datetime import date, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

import core.config  # noqa: F401  (sets India's clock: before it, TODAY was the server's day)
from intel import derive, store
from intel.sources import Ctx, _match, crisil, icra, infomerics
from tests.test_intel import intel_db  # noqa: F401

I1, I2, NEW = "INE000X07011", "INE000X07029", "INE222Z07011"
TODAY = date.today()


def _row(company, title, days=0, file="a.html"):
    return {"companyName": company, "ratingDate": f"{TODAY - timedelta(days=days):%b %d, %Y}", "heading": title, "ratingFileName": file}


class Feed:
    """CRISIL's list as the site answers: rows ``start`` up to ``limit``, which is the END of the window."""
    count = 0

    def __init__(self, rows, docs=None, cap=None):
        self.rows, self.docs, self.cap = rows, docs or {}, cap

    def json(self, url):
        a, b = (int(re.search(k + r"=(\d+)", url).group(1)) for k in ("start", "limit"))
        return {"docs": self.rows[a:min(b, self.cap or b)]}

    def text(self, url):
        return self.docs.get(url.rsplit("/", 1)[1], "")


def _ctx(conn, fetch, legal="Sample Finvest Limited"):
    return Ctx(conn=conn, fetch=fetch, watch=[{"isin": I1, "issuer": "SAMPLE FINVEST", "legal": legal, "held": 1}])


def test_crisil_is_read_back_to_the_day_asked_for(intel_db):  # noqa: F811
    rows = [_row("Other Limited", "Other Limited:Rating reaffirmed", i // 150) for i in range(150 * 13)]
    rows[1200] = _row("Sample Finvest Limited", "Sample Finvest Limited:Rating downgraded to 'Crisil BBB/Stable'", 8)
    assert crisil.collect(_ctx(intel_db, Feed(rows, {"a.html": f"<td>{I1}</td><td>NCD</td><td>Crisil BBB/Stable</td>"}))) == 2
    assert intel_db.execute("SELECT grade, source, text FROM rating_obs WHERE isin=?", (I1,)).fetchall()[0][:] == ("BBB", "CRISIL", "Crisil BBB/Stable")
    with pytest.raises(RuntimeError, match="read back to"):
        crisil.collect(_ctx(intel_db, Feed(rows, cap=100)))
    with pytest.raises(RuntimeError, match="empty"):
        crisil.collect(_ctx(intel_db, Feed([])))


def test_a_list_that_holds_no_more_has_been_read():
    _match.reached(TODAY - timedelta(days=80), TODAY - timedelta(days=90), "X")
    with pytest.raises(RuntimeError):
        _match.reached(TODAY - timedelta(days=5), TODAY - timedelta(days=10), "X")


def test_infomerics_stopping_short_is_a_failure(intel_db):  # noqa: F811
    page = {"data": [{"CompanyName": "Other", "Date": TODAY.isoformat()}]}
    with pytest.raises(RuntimeError):
        infomerics.collect(_ctx(intel_db, SimpleNamespace(json=lambda u: page if "page=1&" in u else {"data": []})))


def test_a_trust_is_not_the_lender(intel_db):  # noqa: F811
    co = "Sample Finvest Limited"
    rows = [_row(co, "Paper Boat 2026:Rating Withdrawn ", file="t.html"), _row(co, "Paper Boat 2027:'Crisil A+ (SO)' assigned", file="u.html"),
            _row(co, "Sample Finvest Limited_Partial Guarantee :Rating Withdrawn", file="p.html"), _row("Old", "Old:x", 20)]
    crisil.collect(_ctx(intel_db, Feed(rows)))
    acts = intel_db.execute("SELECT * FROM rating_action").fetchall()
    assert [a["title"] for a in acts] == ["Sample Finvest Limited_Partial Guarantee :Rating Withdrawn (this issue only)"]
    assert derive.withdrawals(acts) == {}
    own = [_row(co, "Sample Finvest Limited:Rating Withdrawn", file="w.html"), _row("Old", "Old:x", 20)]
    crisil.collect(_ctx(intel_db, Feed(own)))
    assert ("SAMPLE FINVEST", "CRISIL") in derive.withdrawals(intel_db.execute("SELECT * FROM rating_action").fetchall())


@pytest.mark.parametrize("title,want", [
    ("X:Rating upgraded to \u2018Crisil BBB/Stable'", "BBB"), ("X:'Crisil BBB+/Stable' assigned to NCDs; 'Crisil A2+' assigned to CP", "BBB+"),
    ("X:'Crisil A+/Stable/Crisil A1+' reaffirmed", "A+"), ("X:'Crisil A1+' reaffirmed", None), ("T:'Crisil AA+ (SO)' assigned", None)])
def test_crisil_headings(title, want):
    assert crisil.parse_feed({"docs": [_row("X", title)]})[0]["grade"] == want


def test_annexure_rows():
    doc = f"{I1} NCD 10 Rating Withdrawn NA Term loan 5 Crisil A/Stable {I2} NCD 20 Crisil A (CE) /Stable SEBI"
    got = _match.isin_rows(doc, [I1, I2], "Crisil")
    assert I1 not in got and got[I2][:3] == ("A", "Stable", None) and "(CE)" in got[I2][3]
    assert _match.isin_ratings(doc, [I1, I2], "Crisil") == {I2: ("A", "Stable", None)}


def test_the_words_of_a_rating_are_kept_up_to_date(intel_db):  # noqa: F811
    kw = dict(isin=I1, agency="IVR", source="IVR", grade="A", outlook="Stable", rating_date="2026-11-01")
    assert store.put_rating(intel_db, **kw, text="press release") and not store.put_rating(intel_db, **kw, text="IVR A (CE)/Stable")
    assert intel_db.execute("SELECT text FROM rating_obs").fetchall()[0][0] == "IVR A (CE)/Stable"


def test_icra_takes_the_weakest_debenture_line():
    page = ('var RatingDetails = {"LstRatingInstrumentData": [{"Instrument": "Non-Convertible Debenture", "Long": "[ICRA]A(CE)", "LongOutlook": "(Stable)"},'
            '{"Instrument": "NCD", "Long": "[ICRA]BBB+", "LongOutlook": "(Negative)"}, {"Instrument": "Term loan", "Long": "[ICRA]BB"}]};')
    got = icra.parse_page(page)
    assert got["ncd"] == ("BBB+", "Negative", None) and got["text"] == "[ICRA]BBB+ (Negative)"


def test_bonds_on_offer_are_rated_by_the_agencies_too(intel_db):  # noqa: F811
    day = TODAY.isoformat()
    for isin, legal, freq in ((NEW, "Cedar Credit Limited", "Monthly"), (I2, "Sample Finvest Limited", "monthly"), ("INE333Z07011", "Yearly Limited", "Yearly")):
        intel_db.execute("INSERT INTO offer (day, isin, frequency) VALUES (?,?,?)", (day, isin, freq))
        intel_db.execute("INSERT INTO bond (isin, legal) VALUES (?,?)", (isin, legal))
    rows = [_row("Cedar Credit Limited", "Cedar Credit Limited:Rating downgraded to 'Crisil BB/Stable'"), _row("Old", "Old:x", 20)]
    ctx = _ctx(intel_db, Feed(rows, {"a.html": f"{NEW} NCD Crisil BB/Stable"}))
    assert {e["issuer"]: (e["isins"], e.get("offered")) for e in ctx.issuers()} == {
        "SAMPLE FINVEST": ([I1, I2], None), "Cedar Credit Limited": ([NEW], True)}
    crisil.collect(ctx)
    assert intel_db.execute("SELECT grade FROM rating_obs WHERE isin=?", (NEW,)).fetchall()[0][0] == "BB"
    assert not intel_db.execute("SELECT 1 FROM rating_action").fetchall() and not intel_db.execute("SELECT 1 FROM event").fetchall()


def test_a_weaker_word_on_the_issuer_is_watched(intel_db):  # noqa: F811
    from core import intel
    df = pd.DataFrame({"bond_id": ["B1"], "isin": [I1], "issuer": ["SAMPLE FINVEST"], "credit_rating": ["BBB"]})
    store.put_rating(intel_db, isin=I1, agency="CARE", source="SMEST", grade="BBB", rating_date="2026-06-01")
    act = dict(agency="CRISIL", issuer="Sample Finvest Limited", matched_issuer="SAMPLE FINVEST")
    store.put_action(intel_db, **act, action_date="2026-10-01", title="a", grade="BBB-", link="a")
    intel_db.commit()
    assert intel.watch_reasons(df)["B1"] == ["CRISIL rated the issuer BBB- on 01 Oct 2026, weaker than the BBB in use"]
    store.put_action(intel_db, **act, action_date="2026-11-01", title="b", grade="BBB", link="b")     # since raised
    intel_db.commit()
    assert intel.watch_reasons(df) == {}


def test_a_call_date_used_as_maturity_is_named(intel_db):  # noqa: F811
    from core import intel
    intel_db.execute("INSERT INTO instrument (isin, coupon, frequency, maturity, put_call, defaulted, file_date) VALUES (?,10,'Monthly','2029-05-21','Put: Call: on the 13th month',0,'2026-12-01')", (I1,))
    intel_db.execute("INSERT INTO bond (isin, puts, calls) VALUES (?, '[]', '[\"2028-06-21\"]')", (I1,))
    intel_db.commit()
    t = intel.terms_check(pd.DataFrame([{"isin": I1, "issuer": "S", "coupon_rate": .10, "frequency": "Monthly", "maturity_date": "2028-06-21"}]))
    assert list(t["field"]) == ["Maturity"] and "if the issuer does not call" in t["nsdl"].iloc[0]


def test_an_option_stays_listed_from_its_first_notice_date(intel_db):  # noqa: F811
    from core import intel
    on = lambda d: f"{TODAY + timedelta(days=d):%d/%m/%Y}"  # noqa: E731
    df = pd.DataFrame({"bond_id": ["B1"], "isin": [I1], "issuer": ["S"], "account": ["A"], "position_face_value": [1000.0]})
    for first, last, put, listed in ((-14, 31, 76, True), (-60, -10, 40, True), (31, 60, 90, False), (30, 60, 90, True), (-90, -60, -1, False)):
        intel_db.execute("INSERT OR REPLACE INTO instrument (isin, put_call) VALUES (?,?)", (I1, f"Put: {on(put)};{on(last)};{on(first)};NA Call:"))
        intel_db.commit()
        assert len(intel.options_ahead(df, 30)) == int(listed), (first, last, put)


def test_acer_alone_counts_one_notch_lower():
    from core import policy
    p = policy.params()
    assert policy.policy_rating({"agencies": {"ACER": {"grade": "BBB"}}}, p)[0] == "BBB-"
    assert policy.policy_rating({"agencies": {"ACER": {"grade": "BBB"}, "CARE": {"grade": "A"}}}, p)[0] == "BBB"
