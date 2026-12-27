# -*- coding: utf-8 -*-
"""
GoldenPi bond pages — GoldenPi's clean price and stock, and the rating and agency it shows (no rating
date), for any ISIN it carries.

    GET https://goldenpi.com/bonds/x/{ISIN}
"""

from __future__ import annotations

import html as _html
import json
import re

from intel import grades, store

NAME = "GoldenPi"
URL = "https://goldenpi.com/bonds/x/{isin}"


def _props(page: str) -> dict:
    p: dict = {}
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            stack = [json.loads(m.group(1))]
        except ValueError:
            continue
        while stack:
            o = stack.pop()
            if isinstance(o, dict):
                for pp in o.get("additionalProperty") or []:
                    if isinstance(pp, dict):
                        p[pp.get("name")] = pp.get("value")
                stack += list(o.values())
            elif isinstance(o, list):
                stack += o
    return p


def parse(page: str, today: str) -> dict:
    p = _props(page)
    out = {"ratings": [], "prices": []}
    if not p:
        return out
    g, o, w = grades.parse(str(p.get("Credit rating") or ""))
    ag = grades.agency(p.get("Rating agency"))
    if g and ag:
        out["ratings"].append({"agency": ag, "grade": g, "outlook": o, "watch": w,
                               "text": f"{p.get('Credit rating')} ({p.get('Rating agency')})", "rating_date": None})
    text = _html.unescape(re.sub(r"<[^>]+>", " | ", page))
    text = re.sub(r"(\s*\|\s*)+", " | ", text)
    cp = re.search(r"Clean Price \| ₹ ([\d.,]+)", text)
    status = str(p.get("Subscription status") or "")
    if cp:
        ytm = p.get("Yield to maturity (YTM)")
        out["prices"].append({"price_date": today, "kind": "quote",
                              "clean_price": float(cp.group(1).replace(",", "")),
                              "ytm": float(ytm) if ytm not in (None, "") else None,
                              "stock": 0.0 if "out of stock" in status.lower() else None})
    return out


def collect(ctx) -> int:
    n, answered, err = 0, 0, None
    today = store.today()
    # 4.9.1: a slow day is cut short, so the bonds listed here go first, longest unread on top; half were never listed
    seen = dict(ctx.conn.execute("SELECT isin, MAX(price_date) FROM price_obs WHERE source = ? GROUP BY isin", (NAME,)).fetchall())
    for w in sorted(ctx.watch, key=lambda w: seen.get(w["isin"]) or "9999"):
        try:
            r = ctx.fetch.get(URL.format(isin=w["isin"]))
        except Exception as e:  # noqa: BLE001
            ctx.log.append(f"GoldenPi {w['isin']}: {e}")
            err = e
            continue
        if r.status_code >= 500 or r.status_code == 429:
            err = RuntimeError(f"GoldenPi answered {r.status_code}")
            continue
        answered += 1            # a 404 is an answer: the bond is not listed there
        if r.status_code != 200:
            continue
        got = parse(r.text, today)
        for x in got["ratings"]:
            n += store.put_rating(ctx.conn, isin=w["isin"], source=NAME, **x)
        for x in got["prices"]:
            n += store.put_price(ctx.conn, isin=w["isin"], source=NAME, **x)
    if err is not None and not answered:
        raise err                # 3.15.7: every page refused or failed — the source failed
    return n
