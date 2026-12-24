# -*- coding: utf-8 -*-
"""
Infomerics — its list of recent press releases, read back ``ctx.lookback_days`` each run. For a
watched issuer the press release (PDF) is read: the action becomes an entry, and any watched ISIN in
its annexure is recorded with the IVR rating it carries.

    GET https://cms.infomerics.com/api/companies/recent-ratings?page=N&pageSize=50
"""

from __future__ import annotations

import io
import re
from datetime import date, timedelta

from intel import grades, store
from intel.sources._match import isin_ratings, issuer_for

NAME = "IVR"
FEED = "https://cms.infomerics.com/api/companies/recent-ratings?page={page}&pageSize=50"
_PAGES = 30


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)


def parse_feed(doc: dict) -> "list[dict]":
    out = []
    for r in doc.get("data") or []:
        pr = r.get("PressRelease") or {}
        f = ((pr.get("Document") or {}).get("DocumentFile") or {})
        out.append({"company": r.get("CompanyName") or "", "date": (r.get("Date") or pr.get("Date") or "")[:10],
                    "url": f.get("url")})
    return out


def headline(text: str) -> "tuple[str, tuple]":
    """The first rating line of a press release: ``"Long Term Rating IVR BBB-/Stable (Rating Assigned)"``."""
    flat = re.sub(r"\s+", " ", text)
    m = re.search(r"IVR\s*[A-D]{1,3}[+-]?\s*(?:/\s*\w+)?(?:\s*\([^)]{0,60}\))?", flat)
    if not m:
        return "", (None, None, None)
    return m.group(0), grades.parse(m.group(0))


def collect(ctx) -> int:
    issuers = ctx.issuers()
    since = (date.today() - timedelta(days=ctx.lookback_days)).isoformat()
    n = 0
    for page in range(1, _PAGES + 1):
        items = parse_feed(ctx.fetch.json(FEED.format(page=page)))
        if not items:
            break
        for it in items:
            e = issuer_for(it["company"], issuers)
            if not e or not it["url"] or it["date"] < since:
                continue
            try:
                text = pdf_text(ctx.fetch.content(it["url"]))
            except Exception as ex:  # noqa: BLE001
                ctx.log.append(f"IVR press release {it['company']}: {ex}")
                continue
            line, (g, o, w) = headline(text)
            title = f"{it['company']}: {line}" if line else f"{it['company']}: press release"
            if store.put_action(ctx.conn, agency=NAME, issuer=it["company"], action_date=it["date"], title=title,
                                grade=g, outlook=o, watch=w, link=it["url"], matched_issuer=e["issuer"]):
                n += 1
                if ctx.recent(it["date"]):
                    store.put_event(ctx.conn, kind="action", issuer=e["issuer"], source="Infomerics", ref=it["url"],
                                detail=f"Infomerics, {it['date']}: {title}")
            for isin, (gg, oo, ww) in isin_ratings(text, e["isins"], "IVR").items():
                n += store.put_rating(ctx.conn, isin=isin, agency=NAME, source=NAME, grade=gg, outlook=oo, watch=ww,
                                      rating_date=it["date"], text="Infomerics press release")
        if min(i["date"] for i in items if i["date"]) < since:
            break
    return n
