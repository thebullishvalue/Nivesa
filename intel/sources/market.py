# -*- coding: utf-8 -*-
"""
SMEST market — what is on sale today, each offered bond's page, and each issuer's report. Public, no
sign-in. This is what the policy's Candidates and Pick pages read (POLICY.md §7: "SMEST: offer list, bond
details, issuer report").

    POST https://admin-api.smestbonds.com/admin/quotes/filter/v2/            body {}  → today's offers
    GET  https://admin-api.smestbonds.com/admin/security_master/get/{ISIN}/            → the bond's page
    GET  https://admin-api.smestbonds.com/admin/issuer_master/get/analysisReport/{uuid}/ → issuer report

Every offer is kept for the day (``offer``). The page of every offer that pays monthly (the only kind the
policy buys) is read for its rating, quote, stock and terms (``bond``, ``rating_obs``, ``price_obs``).
The report of every issuer the book holds or the market offers is read when it is older than
REPORT_MAX_AGE_DAYS: payment record, yearly revenue and profit, pros and cons (``issuer_report``,
``issuer_fin``). A held issuer whose payment record stops reading "timely" is posted to the change feed.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

from intel import grades, store
from intel.sources import smest

NAME = "SMEST market"
OFFERS = "https://admin-api.smestbonds.com/admin/quotes/filter/v2/"
REPORT = "https://admin-api.smestbonds.com/admin/issuer_master/get/analysisReport/{uuid}/"

#: An issuer report is re-read when older than this (they change with results, a few times a year).
REPORT_MAX_AGE_DAYS = 3

#: Any of these beside "timely" means the record is not clean.
_NOT_TIMELY = re.compile(r"\b(no|not|never|cannot|without|except|barring|but|however|fail\w*|miss\w*|irregular\w*|overdue|"
                         r"late|untimely|unpaid|delay\w*|default\w*|restructur\w*)\b|n[’']t\b")


def _num(v) -> "float | None":
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def parse_offers(rows) -> "list[dict]":
    """The offer list as rows for ``offer``: price, quoted yield (effective annual), frequency, security,
    the date the yield runs to and whether it is a call, sector, and the agencies' ratings as listed."""
    out = []
    for o in rows or []:
        if not isinstance(o, dict) or not o.get("isin"):
            continue
        rat = []
        for r in o.get("ratings_org_name") or []:
            for k, v in r.items():
                if k != "rating_date":
                    rat.append(f"{v} {k}")
        out.append({"isin": o["isin"], "name": o.get("security_name"), "price": _num(o.get("sell_price")),
                    "yield": _num(o.get("sell_yield")), "frequency": o.get("frequency_of_interest"),
                    "secured": o.get("secured_or_unsecured"), "date_type": o.get("date_type"),
                    "to_date": smest._date(o.get("maturity_or_call_date")), "sector": o.get("sector"),
                    "ratings": "; ".join(rat)})
    return out


def fiscal_year(label: str) -> "str | None":
    """"FY26", "FY 2026", "FY 26" → "FY2026"; anything else (a half year, a blank) → None."""
    m = re.fullmatch(r"\s*FY\s*'?(\d{2}|\d{4})\s*", str(label or ""), re.I)
    if not m:
        return None
    y = int(m.group(1))
    return f"FY{y + 2000 if y < 100 else y}"


def parse_report(doc: dict) -> "dict | None":
    d = doc.get("data", doc) if isinstance(doc, dict) else {}
    if not isinstance(d, dict) or not d.get("issuer_master_uuid"):
        return None
    fins = []
    for r in d.get("quarterlyRevenues") or []:
        fy = fiscal_year(r.get("halfYear"))
        if not fy:
            continue
        fins.append({"period": fy, "serial": int(r.get("serial") or 0),
                     "revenue": _num(r.get("revenue")), "pat": _num(r.get("profitAfterTax"))})
    heads = lambda xs: json.dumps([str(x.get("heading") or "").strip() for x in xs or [] if x.get("heading")])  # noqa: E731
    return {"uuid": d["issuer_master_uuid"], "payment_score": str(d.get("interestPaymentHistory") or ""),
            "payment_text": (d.get("interestPaymentHistoryText") or "").strip(),
            "pros": heads(d.get("pros")), "cons": heads(d.get("cons")),
            "about": (d.get("aboutTheIssuer") or "").strip()[:1200],
            "holders": json.dumps([[s.get("tag"), s.get("value")] for s in d.get("shareholdingPatterns") or []]),
            "fins": [f for f in fins if f["period"]]}


def timely(text: "str | None") -> "bool | None":
    """Whether a payment-record text says payments were timely; None when there is no text. 4.7.2: "has NOT made
    timely payments", "failed to make timely payments" and "timely except in FY24" had all read as timely."""
    t = (text or "").lower()
    if not t:
        return None
    return "timely" in t and not _NOT_TIMELY.search(t)


def collect(ctx) -> int:
    return read_offers(ctx)["rows"] + read_reports(ctx)


def read_offers(ctx, held_too: bool = False) -> dict:
    """The offer list and the page of each offer that pays monthly. ``held_too`` reads the pages of bonds in the ledger
    as well; the collector's SMEST source has read them already. ``{"rows", "offers", "pages", "missed"}``."""
    n = 0
    today = store.today()
    offers = parse_offers(ctx.fetch.post_json(OFFERS, {}))
    if not offers:
        raise RuntimeError("the offer list came back empty")
    # 4.13.0: an offer seen earlier in the day and gone since is kept, marked: the day's yields are judged on all of
    # them (a list still being filled one morning had taken the place of the full one), and only the latest are on sale
    ctx.conn.execute("UPDATE offer SET gone = 1 WHERE day = ?", (today,))
    for o in offers:
        ctx.conn.execute("INSERT OR REPLACE INTO offer (day, isin, name, price, yield, frequency, secured, date_type, to_date, "
                         "sector, ratings, gone) VALUES (?,?,?,?,?,?,?,?,?,?,?,0)", (today, *o.values()))
    n += len(offers)
    held = set() if held_too else {w["isin"] for w in ctx.watch}
    read, missed, err = 0, 0, None
    for o in offers:
        if (o["frequency"] or "").lower() != "monthly" or o["isin"] in held:
            continue                      # held ISINs were read by the SMEST source already
        try:
            doc = ctx.fetch.json(smest.URL.format(isin=o["isin"]))
        except Exception as e:  # noqa: BLE001 — one page missing is not a failed source
            ctx.log.append(f"SMEST market {o['isin']}: {e}")
            missed, err = missed + 1, e
            continue
        read += 1
        n += smest.store_page(ctx, o["isin"], doc, today)
    if err is not None and not read:
        raise err                 # 3.15.7: the offers are stored, but not one bond page could be read
    return {"rows": n, "offers": len(offers), "pages": read, "missed": missed}


def read_reports(ctx, only_missing: bool = False) -> int:
    """The report of every issuer the book holds or the market offers monthly, when it is older than
    REPORT_MAX_AGE_DAYS, or only of those never read."""
    n, today = 0, store.today()
    stale = "" if only_missing else (date.today() - timedelta(days=REPORT_MAX_AGE_DAYS)).isoformat()
    uuids = [r[0] for r in ctx.conn.execute(
        "SELECT DISTINCT b.issuer_uuid FROM bond b LEFT JOIN issuer_report r ON r.uuid = b.issuer_uuid "
        "WHERE b.issuer_uuid IS NOT NULL AND (r.fetched IS NULL OR r.fetched < ?)", (stale,))]
    held_uuids = {r[0] for r in ctx.conn.execute(
        "SELECT DISTINCT issuer_uuid FROM bond WHERE isin IN (SELECT isin FROM watch WHERE held = 1)")}
    for u in uuids:
        try:
            rep = parse_report(ctx.fetch.json(REPORT.format(uuid=u)))
        except Exception as e:  # noqa: BLE001
            ctx.log.append(f"SMEST report {u}: {e}")
            continue
        if not rep:
            continue
        old = ctx.conn.execute("SELECT payment_text FROM issuer_report WHERE uuid = ?", (u,)).fetchone()
        legal = (ctx.conn.execute("SELECT legal FROM bond WHERE issuer_uuid = ? LIMIT 1", (u,)).fetchone() or [None])[0]
        ctx.conn.execute("INSERT OR REPLACE INTO issuer_report (uuid, legal, payment_score, payment_text, pros, cons, "
                         "about, holders, fetched) VALUES (?,?,?,?,?,?,?,?,?)",
                         (u, legal, rep["payment_score"], rep["payment_text"], rep["pros"], rep["cons"], rep["about"],
                          rep["holders"], today))
        ctx.conn.execute("DELETE FROM issuer_fin WHERE uuid = ?", (u,))
        for f in rep["fins"]:
            ctx.conn.execute("INSERT OR REPLACE INTO issuer_fin (uuid, period, serial, revenue, pat) VALUES (?,?,?,?,?)",
                             (u, f["period"], f["serial"], f["revenue"], f["pat"]))
        n += 1
        if u in held_uuids and old and timely(old[0]) and timely(rep["payment_text"]) is False:
            issuer = next((w["issuer"] for w in ctx.watch if w.get("legal") == legal), legal)
            store.put_event(ctx.conn, kind="issuer", issuer=issuer, source="SMEST",
                            detail=f"Payment record now reads: {rep['payment_text'][:200]}")
    _ = grades  # ratings of offered bonds are parsed by smest.store_page
    return n
