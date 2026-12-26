# -*- coding: utf-8 -*-
"""
CRISIL — the daily list of rating rationales (upgrades, downgrades, reaffirmations, watches, "issuer
not cooperating"). Read back ``ctx.lookback_days`` each run, newest first, so a late or back-dated
release is still caught. For a watched issuer the rationale is opened and any watched ISIN in its
annexure is recorded with the rating CRISIL gives it.

    GET https://www.crisilratings.com/bin/crisil/listing/rating_sme_listing_service.json?cmd=RR&start=N&limit=M

``limit`` is the END of the window, not its size (4.7.3): start=100&limit=100 answers with nothing, and the reader had
seen the newest hundred actions only. Rationales of securitisation trusts are listed under the lender's name; they rate
the trust, not the lender's bonds, and are left out.
"""

from __future__ import annotations

import html as _html
import re
from datetime import date, datetime, timedelta
from urllib.parse import quote

from intel import grades, names, store
from intel.sources._match import isin_rows, issuer_for, reached

NAME = "CRISIL"
FEED = "https://www.crisilratings.com/bin/crisil/listing/rating_sme_listing_service.json?cmd=RR&start={start}&limit={end}"
DOC = "https://www.crisilratings.com/mnt/winshare/Ratings/RatingList/RatingDocs/{file}"
_STEP = 500
_PAGES = 40


def _d(s: str) -> "date | None":
    try:
        return datetime.strptime(s.strip(), "%b %d, %Y").date()
    except (ValueError, AttributeError):
        return None


def parse_feed(doc: dict) -> "list[dict]":
    out = []
    for r in doc.get("docs") or []:
        d = _d(r.get("ratingDate") or "")
        if not d:
            continue
        head = " ".join((r.get("heading") or "").split())
        # every long-term rating quoted (a trust's "(SO)" is not the company's), the weakest of them
        q = [grades.parse(x) for x in re.findall(r"['\u2018](Crisil [^'\u2019]+)['\u2019]", head) if "(SO)" not in x.upper()]
        g = max((x for x in q if x[0]), key=lambda x: grades.rank(x[0]), default=(None, None, None))
        out.append({"company": r.get("companyName") or "", "date": d, "title": head, "grade": g[0], "outlook": g[1],
                    "watch": g[2], "file": r.get("ratingFileName") or ""})
    return out


def subject(company: str, title: str) -> "str | None":
    """Whom a rationale rates: "own" (the company), "part" (one of its guaranteed issues), None (a trust or anyone else
    listed under the company's name)."""
    head = title.partition(":")[0]
    if names.key(head) == names.key(company):
        return "own"
    return "part" if names.same(head, company) else None


def collect(ctx) -> int:
    issuers = ctx.issuers()
    oldest = None
    since = date.today() - timedelta(days=ctx.lookback_days)
    n = 0
    for page in range(_PAGES):
        items = parse_feed(ctx.fetch.json(FEED.format(start=page * _STEP, end=(page + 1) * _STEP)))
        if not items:
            break
        for it in items:
            e = issuer_for(it["company"], issuers)
            whom = subject(it["company"], it["title"]) if e else None
            if not whom or it["date"] < since:
                continue
            if whom == "part":               # its withdrawal is not a withdrawal of the company's rating
                it["title"] = it["title"].strip() + " (this issue only)"
            link = DOC.format(file=quote(it["file"])) if it["file"] else None
            if not e.get("offered") and store.put_action(
                                ctx.conn, agency=NAME, issuer=it["company"], action_date=it["date"].isoformat(),
                                title=it["title"], grade=it["grade"], outlook=it["outlook"], watch=it["watch"],
                                link=link, matched_issuer=e["issuer"]):
                n += 1
                if ctx.recent(it["date"].isoformat()):
                    store.put_event(ctx.conn, kind="action", issuer=e["issuer"], source=NAME, ref=link,
                                detail=f"CRISIL, {it['date']:%d %b %Y}: {it['title']}")
            if link:
                try:
                    text = _html.unescape(re.sub(r"<[^>]+>", " | ", ctx.fetch.text(link)))
                except Exception as ex:  # noqa: BLE001
                    ctx.log.append(f"CRISIL rationale {it['company']}: {ex}")
                    continue
                for isin, (g, o, w, raw) in isin_rows(text, e["isins"], "Crisil").items():
                    n += store.put_rating(ctx.conn, isin=isin, agency=NAME, source=NAME, grade=g, outlook=o,
                                          watch=w, rating_date=it["date"].isoformat(), text=raw)
        oldest = min(i["date"] for i in items)
        if oldest < since:
            break
    reached(oldest, since, NAME)
    return n
