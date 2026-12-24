# -*- coding: utf-8 -*-
"""
SMEST bond pages — every agency's rating with its date, the live quote, and the recorded price history,
for any ISIN SMEST carries (on sale or not). Public, no sign-in.

    GET https://admin-api.smestbonds.com/admin/security_master/get/{ISIN}/
"""

from __future__ import annotations

from datetime import datetime

from intel import grades, store

NAME = "SMEST"
URL = "https://admin-api.smestbonds.com/admin/security_master/get/{isin}/"


def _date(s: "str | None") -> "str | None":
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(s)[:10], fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _num(v) -> "float | None":
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse(doc: dict, today: str) -> dict:
    """``{"legal", "ratings": [...], "prices": [...]}`` from one bond page."""
    d = doc.get("data", doc) if isinstance(doc, dict) else {}
    out = {"legal": (d.get("issuerOfSecurity") or {}).get("issuerName"), "ratings": [], "prices": []}
    for r in d.get("ratingOrganizationMasters") or []:
        text = ((r.get("rating") or {}).get("rating") or "").strip()
        ag = grades.agency((r.get("organization") or {}).get("name"))
        g, o, w = grades.parse(text)
        if ag and g:
            out["ratings"].append({"agency": ag, "grade": g, "outlook": o, "watch": w, "text": text,
                                   "rating_date": _date(r.get("ratingDate"))})
    q = d.get("quoteDetails") or {}
    p = _num(q.get("sellPrice"))
    if p:
        out["prices"].append({"price_date": today, "kind": "quote", "clean_price": p,
                              "ytm": _num(q.get("sellYield")), "stock": _num(q.get("maximumQuantity"))})
    for h in d.get("securityPriceHistory") or []:
        p, dt = _num(h.get("price")), _date(h.get("priceRecordedAt"))
        if p and dt:
            out["prices"].append({"price_date": dt, "kind": "history", "clean_price": p,
                                  "ytm": _num(h.get("securityYield")), "stock": None})
    return out


def collect(ctx) -> int:
    n = 0
    today = store.today()
    for w in ctx.watch:
        try:
            doc = ctx.fetch.json(URL.format(isin=w["isin"]))
        except Exception as e:  # noqa: BLE001 — one ISIN missing on SMEST is not a failed source
            ctx.log.append(f"SMEST {w['isin']}: {e}")
            continue
        got = parse(doc, today)
        if got["legal"]:
            w["legal"] = w.get("legal") or got["legal"]
            ctx.conn.execute("UPDATE watch SET legal = COALESCE(legal, ?) WHERE isin = ?", (got["legal"], w["isin"]))
        for r in got["ratings"]:
            n += store.put_rating(ctx.conn, isin=w["isin"], source=NAME, **r)
        for p in got["prices"]:
            n += store.put_price(ctx.conn, isin=w["isin"], source=NAME, **p)
    return n
