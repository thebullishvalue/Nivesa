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
from intel.sources._match import isin_rows, issuer_for, reached

NAME = "IVR"
FEED = "https://cms.infomerics.com/api/companies/recent-ratings?page={page}&pageSize=50"
_PAGES = 60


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


_TABLE = re.compile(r"Instruments?\s*(?:/\s*Facilit\w+)?\s+Amount(.*?)(?:Refer Annex|Note:|\bRationale\b|Total\b|$)", re.I)
_RATED = re.compile(r"IVR\s*[A-D]{1,3}[+-]?\s*(?:/\s*\w+)?")


def debentures(flat: str) -> "list[tuple[str, tuple, bool]]":
    """The debenture rows of a release's instrument table: ``[(rating as written, parsed, withdrawn)]`` (4.7.2). A
    release rates the bank loans first and the debentures in a table of their own; each row ends at its regulator."""
    m = _TABLE.search(flat)
    out = []
    for row in re.split(r"\b(?:SEBI|RBI)\b", m.group(1)) if m else ():
        if re.search(r"debenture|\bNCDs?\b", row, re.I):
            r = _RATED.search(row)
            act = re.search(r"Ratings?\s+(?:Reaffirmed|Assigned|Upgraded|Downgraded|Revised)", row, re.I)
            out.append((r.group(0).strip() + (f" ({act.group(0)})" if act else "") if r else "", grades.parse(r.group(0)) if r else (None, None, None),
                        "withdraw" in row.lower()))
    return out


def headline(text: str) -> "tuple[str, tuple]":
    """What a press release says of the issuer's debentures, or its first rating line when it lists none:
    ``"IVR BBB-/Stable (Rating Assigned)"``. "(Withdrawn)" is written only when every debenture rating went: one
    release withdrew the bank loan's rating and reaffirmed the debentures', and the issuer's bonds had lost it (4.7.2)."""
    flat = re.sub(r"\s+", " ", text)
    rows = debentures(flat)
    if live := [r for r in rows if r[0] and not r[2]]:
        weak = max(live, key=lambda r: grades.rank(r[1][0]))
        return f"NCDs {weak[0]}", weak[1]
    if rows and all(r[2] for r in rows):
        return f"NCDs {rows[0][0]} (Withdrawn)".replace("  ", " "), rows[0][1]
    m = re.search(r"IVR\s*[A-D]{1,3}[+-]?\s*(?:/\s*\w+)?(?:\s*\([^)]{0,60}\))?", flat)
    if not m:
        return "", (None, None, None)
    line = m.group(0)
    if _TABLE.search(flat) or re.search(r"Bank Loan Facilit", flat[:m.start()], re.I):
        line = "bank loans " + re.sub(r"\(\s*withdrawn\s*\)", "withdrawn", line, flags=re.I)
    return line, grades.parse(m.group(0))


def collect(ctx) -> int:
    issuers = ctx.issuers()
    since = (date.today() - timedelta(days=ctx.lookback_days)).isoformat()
    n, oldest = 0, None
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
            if not e.get("offered") and store.put_action(
                                ctx.conn, agency=NAME, issuer=it["company"], action_date=it["date"], title=title,
                                grade=g, outlook=o, watch=w, link=it["url"], matched_issuer=e["issuer"]):
                n += 1
                if ctx.recent(it["date"]):
                    store.put_event(ctx.conn, kind="action", issuer=e["issuer"], source="Infomerics", ref=it["url"],
                                detail=f"Infomerics, {it['date']}: {title}")
            for isin, (gg, oo, ww, raw) in isin_rows(text, e["isins"], "IVR").items():
                n += store.put_rating(ctx.conn, isin=isin, agency=NAME, source=NAME, grade=gg, outlook=oo, watch=ww,
                                      rating_date=it["date"], text=raw)
        oldest = min((i["date"] for i in items if i["date"]), default=oldest)
        if oldest and oldest < since:
            break
    reached(oldest, since, "Infomerics")
    return n
