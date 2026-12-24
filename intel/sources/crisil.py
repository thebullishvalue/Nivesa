# -*- coding: utf-8 -*-
"""
CRISIL — the daily list of rating rationales (upgrades, downgrades, reaffirmations, watches, "issuer
not cooperating"). Read back ``ctx.lookback_days`` each run, newest first, so a late or back-dated
release is still caught. For a watched issuer the rationale is opened and any watched ISIN in its
annexure is recorded with the rating CRISIL gives it.

    GET https://www.crisilratings.com/bin/crisil/listing/rating_sme_listing_service.json?cmd=RR&start=N&limit=100
"""

from __future__ import annotations

import html as _html
import re
from datetime import date, datetime, timedelta
from urllib.parse import quote

from intel import grades, store
from intel.sources._match import isin_ratings, issuer_for

NAME = "CRISIL"
FEED = "https://www.crisilratings.com/bin/crisil/listing/rating_sme_listing_service.json?cmd=RR&start={start}&limit=100"
DOC = "https://www.crisilratings.com/mnt/winshare/Ratings/RatingList/RatingDocs/{file}"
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
        head = r.get("heading") or ""
        q = re.findall(r"'(Crisil [^']+)'", head)
        g = grades.parse(q[-1]) if q else (None, None, None)
        out.append({"company": r.get("companyName") or "", "date": d, "title": head, "grade": g[0], "outlook": g[1],
                    "watch": g[2], "file": r.get("ratingFileName") or ""})
    return out


def collect(ctx) -> int:
    issuers = ctx.issuers()
    since = date.today() - timedelta(days=ctx.lookback_days)
    n = 0
    for page in range(_PAGES):
        items = parse_feed(ctx.fetch.json(FEED.format(start=page * 100)))
        if not items:
            break
        for it in items:
            e = issuer_for(it["company"], issuers)
            if not e or it["date"] < since:
                continue
            link = DOC.format(file=quote(it["file"])) if it["file"] else None
            if store.put_action(ctx.conn, agency=NAME, issuer=it["company"], action_date=it["date"].isoformat(),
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
                for isin, (g, o, w) in isin_ratings(text, e["isins"], "Crisil").items():
                    n += store.put_rating(ctx.conn, isin=isin, agency=NAME, source=NAME, grade=g, outlook=o,
                                          watch=w, rating_date=it["date"].isoformat(), text=f"CRISIL rationale")
        if min(i["date"] for i in items) < since:
            break
    return n
