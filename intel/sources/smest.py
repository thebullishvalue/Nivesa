# -*- coding: utf-8 -*-
"""
SMEST bond pages — every agency's rating with its date, the live quote, and the recorded price history,
for any ISIN SMEST carries (on sale or not). Public, no sign-in.

    GET https://admin-api.smestbonds.com/admin/security_master/get/{ISIN}/
"""

from __future__ import annotations

import json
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


def _dmy(s) -> "str | None":
    return _date(s)


def terms(doc: dict) -> "dict | None":
    """The bond's terms from its page, for the ``bond`` table: coupon (%), frequency, security, face per
    unit (₹), the information memorandum and rationale flags, the principal schedule ``[(date, % of
    face)]``, call and put dates, the guarantee, and the issuer's SMEST id."""
    d = doc.get("data", doc) if isinstance(doc, dict) else {}
    if not d.get("isin"):
        return None
    iss = d.get("issuerOfSecurity") or {}
    cps = sorted(d.get("coupons") or [], key=lambda c: _date(c.get("date")) or "")
    try:
        face = float(str(d.get("faceValue") or "").split()[0])
    except (ValueError, IndexError):
        face = None
    mats = sorted(((_date(m.get("date")), _num(m.get("amount"))) for m in d.get("maturities") or []
                   if _date(m.get("date"))), key=lambda x: x[0])
    calls = sorted(x for x in (_date(c.get("date")) for c in d.get("callOptions") or []) if x)
    puts = sorted(x for x in (_date(c.get("date")) for c in d.get("putOptions") or []) if x)
    return {"isin": d["isin"], "legal": iss.get("issuerName"), "issuer_uuid": iss.get("uuid"),
            "coupon": _num(cps[-1].get("rate")) if cps else None, "frequency": d.get("frequencyOfInterest"),
            "secured": d.get("securedOrUnsecured"), "face": face, "issue_date": d.get("issueDate"),
            "im": int(bool(d.get("isIMUploaded"))), "rationale": int(bool(d.get("isRationaleUploaded"))),
            "maturities": json.dumps(mats), "calls": json.dumps(calls), "puts": json.dumps(puts),
            "guarantee": d.get("guaranteeType"), "issue_size": d.get("issueSize"), "sector": d.get("sector"),
            "mode": d.get("modeOfIssue"),
            # 3.13.0: what the Add Security form can take from the page
            "day_count": d.get("interestDays"), "listing": d.get("exchange"), "next_ip": d.get("nextIPDate"),
            "guarantor": d.get("guaranteeDetails"), "security_name": d.get("securityName")}


def put_terms(conn, t: dict) -> None:
    cols = list(t) + ["updated"]
    conn.execute(f"INSERT OR REPLACE INTO bond ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                 (*t.values(), store.today()))


def store_page(ctx, isin: str, doc: dict, today: str) -> int:
    """Everything one bond page gives: ratings, prices, terms."""
    n = 0
    got = parse(doc, today)
    for r in got["ratings"]:
        n += store.put_rating(ctx.conn, isin=isin, source=NAME, **r)
    for p in got["prices"]:
        n += store.put_price(ctx.conn, isin=isin, source=NAME, **p)
    t = terms(doc)
    if t:
        put_terms(ctx.conn, t)
    return n


def collect(ctx) -> int:
    n, read, err = 0, 0, None
    today = store.today()
    for w in ctx.watch:
        try:
            doc = ctx.fetch.json(URL.format(isin=w["isin"]))
        except Exception as e:  # noqa: BLE001 — one ISIN missing on SMEST is not a failed source
            ctx.log.append(f"SMEST {w['isin']}: {e}")
            err = e
            continue
        read += 1
        got = parse(doc, today)
        if got["legal"]:
            w["legal"] = w.get("legal") or got["legal"]
            ctx.conn.execute("UPDATE watch SET legal = COALESCE(legal, ?) WHERE isin = ?", (got["legal"], w["isin"]))
        n += store_page(ctx, w["isin"], doc, today)
    if err is not None and not read:
        raise err            # 3.15.7: not one page could be read — the source failed, it did not find nothing
    return n
