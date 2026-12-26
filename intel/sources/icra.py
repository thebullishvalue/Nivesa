# -*- coding: utf-8 -*-
"""
ICRA — each watched issuer's current ICRA ratings, from ICRA's company page, with the date of its
latest rationale. The non-convertible debenture line is recorded against the issuer's ISINs that ICRA
rates (as SMEST or NSDL name the agency); the latest rationale becomes an action.

    GET https://www.icra.in/Rating/GetRatingCompanys?Term={name}
    GET https://www.icra.in/Rating/RatingDetails?CompanyId={id}&CompanyName={name}
"""

from __future__ import annotations

import json
from urllib.parse import quote

from intel import grades, names, store

NAME = "ICRA"
SEARCH = "https://www.icra.in/Rating/GetRatingCompanys?Term={term}"
PAGE = "https://www.icra.in/Rating/RatingDetails?CompanyId={id}&CompanyName={name}"


def parse_page(page: str) -> "dict | None":
    i = page.find("var RatingDetails")
    if i < 0:
        return None
    j = page.find("=", i) + 1
    try:
        o, _ = json.JSONDecoder().raw_decode(page[j:].lstrip())
    except ValueError:
        return None
    latest = o.get("LatestRationalReportDetails") or {}
    ncd, raw = None, None
    for r in o.get("LstRatingInstrumentData") or []:
        inst = (r.get("Instrument") or "").lower()
        if ("debenture" in inst or "ncd" in inst) and "subordinat" not in inst and r.get("Long"):
            txt = f"{r.get('Long')} {r.get('LongOutlook') or ''}".strip()
            g = grades.parse(txt)
            if g[0] and (ncd is None or grades.rank(g[0]) > grades.rank(ncd[0])):     # 4.7.3: the weakest debenture line
                ncd, raw = g, txt
    return {"company": latest.get("CompanyName"), "date": (latest.get("RationalDate") or "")[:10] or None,
            "title": latest.get("RationaleTitle"), "id": latest.get("RationalId"), "ncd": ncd, "text": raw}


def collect(ctx) -> int:
    n = 0
    rated = {r[0] for r in ctx.conn.execute("SELECT DISTINCT isin FROM rating_obs WHERE agency = 'ICRA'")}
    for e in ctx.issuers():
        mine = [i for i in e["isins"] if i in rated]
        if not mine:
            continue
        name = e.get("legal") or e["issuer"]
        term = " ".join(names.key(name).split()[:2]) or name
        hits = [h for h in ctx.fetch.json(SEARCH.format(term=quote(term)))
                if str(h.get("id", "")).isdigit() and names.same(h.get("label"), name)]
        if not hits:
            ctx.log.append(f"ICRA: no company page for {name}")
            continue
        h = hits[0]
        got = parse_page(ctx.fetch.text(PAGE.format(id=h["id"], name=quote(h["label"]))))
        if not got or not names.same(got["company"], name):
            continue
        link = f"https://www.icra.in/Rating/GetRationalReportFilePdf?Id={got['id']}" if got["id"] else None
        if not e.get("offered") and got["date"] and got["title"] and store.put_action(
                ctx.conn, agency=NAME, issuer=got["company"], action_date=got["date"], title=got["title"],
                grade=got["ncd"][0] if got["ncd"] else None, link=link, matched_issuer=e["issuer"]):
            n += 1
            if ctx.recent(got["date"]):
                store.put_event(ctx.conn, kind="action", issuer=e["issuer"], source=NAME, ref=link,
                            detail=f"ICRA, {got['date']}: {got['title']}")
        if got["ncd"] and got["ncd"][0]:
            g, o, w = got["ncd"]
            for isin in mine:
                n += store.put_rating(ctx.conn, isin=isin, agency=NAME, source=NAME, grade=g, outlook=o, watch=w,
                                      rating_date=got["date"], text=got["text"])
    return n
