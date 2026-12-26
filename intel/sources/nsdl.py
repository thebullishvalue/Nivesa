# -*- coding: utf-8 -*-
"""
NSDL — the detailed list of debt instruments: terms for every ISIN held at NSDL, the "defaulted in
redemption" flag, and each agency's rating as NSDL records it (often the rating at issue, with its date).

NSDL posts a new file every week or two on no fixed day. The listing page is read every run; the file
(about 30 MB) is downloaded only when its date is newer than the last one imported.

    https://nsdl.com/resources/data/detailed-list-debt-instruments
"""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime

from intel import grades, store

NAME = "NSDL"
PAGE = "https://nsdl.com/resources/data/detailed-list-debt-instruments"
BASE = "https://nsdl.com"


def latest_file(page: str) -> "tuple[str, str] | None":
    """``(url, file date ISO)`` of the full debt list (including redeemed) linked from the page."""
    m = re.search(r'href="([^"]*Download_the_entire_list_of_Debt_Instruments[^"]*?(\d{2})\.(\d{2})\.(\d{4})[^"]*)"',
                  page)
    if not m:
        return None
    url = m.group(1)
    return (url if url.startswith("http") else BASE + url), f"{m.group(4)}-{m.group(3)}-{m.group(2)}"


def _d(s: "str | None") -> "str | None":
    s = (s or "").strip()
    for fmt in ("%d %B %Y", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def parse_rating(text: "str | None") -> "dict | None":
    """``"A- INDIA RATING AND RESEARCH PVT. LTD DT 04-03-2025"`` → agency, grade, outlook, watch, date."""
    if not text or not str(text).strip():
        return None
    t = str(text)
    m = re.search(r"\bDT\s*([\d]{1,2}[-/][\d]{1,2}[-/][\d]{4})", t)
    body = t[:m.start()] if m else t
    g, o, w = grades.parse(body)
    ag = grades.agency(body)
    if not (g and ag):
        return None
    return {"agency": ag, "grade": g, "outlook": o, "watch": w, "text": t.strip(),
            "rating_date": _d(m.group(1).replace("/", "-")) if m else None}


def parse_rows(raw: bytes, isins: "set[str]") -> "dict[str, dict]":
    """Rows of the tab-separated file for the given ISINs: ``{isin: {"terms": {...}, "ratings": [...]}}``.
    NSDL repeats an ISIN once per recorded rating."""
    out: "dict[str, dict]" = {}
    f = io.StringIO(raw.decode("utf-8", errors="ignore"))
    for row in csv.DictReader(f, delimiter="\t"):
        isin = (row.get("ISIN") or "").strip()
        if isin not in isins:
            continue
        e = out.setdefault(isin, {"terms": None, "ratings": []})
        if e["terms"] is None:
            try:
                cpn = float(row.get("COUPON_RATE") or "")
            except ValueError:
                cpn = None
            e["terms"] = {"company": (row.get("COMPANY") or "").strip(), "coupon": cpn,
                          "frequency": (row.get("FREQUENCY_OF_THE_INTEREST_PAYMENT") or "").strip(),
                          "allotment": _d(row.get("DATE_OF_ALLOTMENT")), "maturity": _d(row.get("REDEMPTION")),
                          "put_call": (row.get("PUT_CALL_OPTION") or "").strip(),
                          "issue_size": (row.get("TOTAL_ISSUE_SIZE") or "").strip(),
                          "defaulted": 1 if (row.get("DEFAULTED_IN_REDEMPTION") or "").strip().lower()
                          .startswith("y") else 0}
        elif (row.get("DEFAULTED_IN_REDEMPTION") or "").strip().lower().startswith("y"):
            e["terms"]["defaulted"] = 1          # 4.7.2: the flag on any of the ISIN's rows counts, not the first's alone
        r = parse_rating(row.get("CREDIT_RATING_CREDIT_RATING_AGENCY"))
        if r:
            e["ratings"].append(r)
    return out


def collect(ctx) -> int:
    found = latest_file(ctx.fetch.text(PAGE))
    if not found:
        raise RuntimeError("the debt-list link was not found on NSDL's page")
    url, fdate = found
    done = ctx.conn.execute("SELECT v FROM meta WHERE k = 'nsdl_file_date'").fetchone()
    isins = {w["isin"] for w in ctx.watch}
    have = {r[0] for r in ctx.conn.execute("SELECT isin FROM instrument")}
    if done and done[0] >= fdate and isins <= have:
        ctx.log.append(f"NSDL file of {fdate} already imported")
        return 0
    rows = parse_rows(ctx.fetch.content(url), isins)
    n = 0
    for isin, e in rows.items():
        t = e["terms"]
        old = ctx.conn.execute("SELECT defaulted FROM instrument WHERE isin = ?", (isin,)).fetchone()
        ctx.conn.execute(
            "INSERT OR REPLACE INTO instrument (isin, company, coupon, frequency, allotment, maturity, put_call, "
            "issue_size, defaulted, file_date, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (isin, t["company"], t["coupon"], t["frequency"], t["allotment"], t["maturity"], t["put_call"],
             t["issue_size"], t["defaulted"], fdate, store.today()))
        n += 1
        if t["defaulted"] and not (old and old[0]):
            issuer = next((w["issuer"] for w in ctx.watch if w["isin"] == isin), None)
            store.put_event(ctx.conn, kind="default", isin=isin, issuer=issuer, source=NAME, ref=fdate,
                            detail=f"NSDL flags {isin} as defaulted in redemption (file of {fdate})")
        for r in e["ratings"]:
            n += store.put_rating(ctx.conn, isin=isin, source=NAME, **r)
    ctx.conn.execute("INSERT OR REPLACE INTO meta (k, v) VALUES ('nsdl_file_date', ?)", (fdate,))
    return n
