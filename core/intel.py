# -*- coding: utf-8 -*-
"""
Nivesa — what the public sources say about the book, read from ``intel.db``.

``intel.db`` is written by the scheduled collector (``intel.run``) into the private data repository and
downloaded beside the ledger (``ui.storage``); the app only reads it. Locally it is the file next to
``portfolio.db``. With no ``intel.db`` every function here answers "nothing known" and the app behaves
exactly as before.

    live_ratings()   ISIN → the rating the bond carries today (intel.derive: per agency the newest wins,
                     a withdrawn agency drops out, the lowest of the agencies counts)
    events()         what changed, newest first
    terms_check(df)  the ledger's terms against NSDL's record
    latest_prices()  ISIN → the newest platform price
    market_value(df) positions at those prices
    sources()        each source's last success and error; last_run()
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime
from functools import lru_cache

import pandas as pd

from core.config import logger
from intel import derive


def intel_file() -> str:
    """intel.db sits beside the ledger (core.db.DB_FILE), wherever that is."""
    import core.db as _db
    return os.path.join(os.path.dirname(_db.DB_FILE), "intel.db")

#: A price older than this many days is not used for market value (the bond shows as not priced).
PRICE_MAX_AGE_DAYS = 45


def _stamp() -> "tuple | None":
    try:
        f = intel_file()
        s = os.stat(f)
        return (f, s.st_mtime_ns, s.st_size)
    except OSError:
        return None


def available() -> bool:
    return _stamp() is not None


def signature() -> "tuple | None":
    """Changes whenever a new intel.db arrives — part of the book's cache key."""
    return _stamp()


def _rows(sql: str, params=()) -> "list[dict]":
    if not available():
        return []
    try:
        with closing(sqlite3.connect(f"file:{intel_file()}?mode=ro", uri=True)) as c:
            c.row_factory = sqlite3.Row
            return [dict(r) for r in c.execute(sql, params).fetchall()]
    except sqlite3.Error as e:
        logger.warning(f"intel.db not readable: {e}")
        return []


@lru_cache(maxsize=4)
def _live(stamp) -> dict:  # noqa: ARG001 — the cache key
    return derive.effective(_rows("SELECT * FROM rating_obs"), _rows("SELECT * FROM rating_action"),
                            {r["isin"]: r["issuer"] for r in _rows("SELECT isin, issuer FROM watch")})


def live_ratings() -> "dict[str, dict]":
    st = _stamp()
    return _live(st) if st else {}


def rating_history(isin: str) -> pd.DataFrame:
    return pd.DataFrame(_rows("SELECT agency, source, grade, outlook, watch, rating_date, first_seen, last_seen, text "
                              "FROM rating_obs WHERE isin = ? ORDER BY agency, COALESCE(NULLIF(rating_date,''), "
                              "first_seen) DESC", (isin,)))


def actions(issuer: "str | None" = None) -> pd.DataFrame:
    sql = "SELECT * FROM rating_action" + (" WHERE matched_issuer = ?" if issuer else "") + " ORDER BY action_date DESC"
    return pd.DataFrame(_rows(sql, (issuer,) if issuer else ()))


def events(limit: int = 200) -> pd.DataFrame:
    return pd.DataFrame(_rows("SELECT seen, kind, issuer, isin, detail, source, ref FROM event ORDER BY seen DESC, "
                              "id DESC LIMIT ?", (limit,)))


def sources() -> pd.DataFrame:
    return pd.DataFrame(_rows("SELECT source, last_ok, last_try, last_error, rows FROM source_status ORDER BY source"))


def last_run() -> "dict | None":
    r = _rows("SELECT * FROM run WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1")
    if not r:
        return None
    out = dict(r[0])
    try:
        out["detail"] = json.loads(out.get("detail") or "{}")
    except ValueError:
        out["detail"] = {}
    return out


def instruments() -> pd.DataFrame:
    return pd.DataFrame(_rows("SELECT * FROM instrument"))


# ── ratings for the book ─────────────────────────────────────────────────────
def apply_live_ratings(df: pd.DataFrame, overrides: "dict[str, dict] | None" = None) -> pd.DataFrame:
    """The positions with ``credit_rating`` taken from the live record. A hand override for the bond
    (``rating_override``) wins; with no live record the entered rating stays. Adds ``rating_entered``
    (what the ledger holds), ``rating_source`` (Override · the agency and where it was seen · Entered)
    and ``rating_date``."""
    if df is None or df.empty:
        return df
    live = live_ratings()
    overrides = overrides or {}
    if not live and not overrides:
        return df                         # nothing known: the book exactly as entered
    df = df.copy()
    df["rating_entered"] = df["credit_rating"]
    src, dates, out = [], [], []
    for bid, isin, entered in zip(df["bond_id"], df["isin"], df["credit_rating"]):
        ov = overrides.get(bid)
        lv = live.get(isin)
        if ov:
            out.append(ov["grade"]); src.append("Override"); dates.append(ov.get("set_on"))
        elif lv:
            out.append(lv["grade"]); src.append(f"{lv['agency']} · {lv['source']}"); dates.append(lv.get("rating_date"))
        else:
            out.append(entered); src.append("Entered"); dates.append(None)
    df["credit_rating"] = out
    df["rating_source"] = src
    df["rating_date"] = dates
    return df


def rating_table(df: pd.DataFrame) -> pd.DataFrame:
    """One row per bond held: live rating with agency, date and since; every agency's rating; what the
    ledger has entered; whether they differ; any agency action newer than the rating on file."""
    if df is None or df.empty:
        return pd.DataFrame()
    live = live_ratings()
    acts = actions()
    rows = []
    for _, p in df.drop_duplicates("bond_id").iterrows():
        lv = live.get(p["isin"])
        ags = "; ".join(f"{a} {r['grade']}{' ' + r['outlook'] if r.get('outlook') else ''}"
                        f"{' (' + r['rating_date'] + ')' if r.get('rating_date') else ''}"
                        for a, r in sorted((lv or {}).get("agencies", {}).items()))
        newer = ""
        if lv is not None and not acts.empty:
            mine = acts[acts["matched_issuer"] == p["issuer"]]
            for _, a in mine.iterrows():
                r = lv["agencies"].get(a["agency"])
                if r and a["action_date"] > (r.get("rating_date") or ""):
                    newer = f"{a['agency']} {a['action_date']}: {a['title']}"
                    break
        rows.append({"bond_id": p["bond_id"], "issuer": p["issuer"], "isin": p["isin"],
                     "live": lv["grade"] if lv else None,
                     "outlook": ((lv.get("watch") and f"Watch {lv['watch']}") or lv.get("outlook")) if lv else None,
                     "agency": lv["agency"] if lv else None, "rated_on": lv.get("rating_date") if lv else None,
                     "since": lv.get("since") if lv else None, "seen_on": lv.get("source") if lv else None,
                     "agencies": ags, "entered": p.get("rating_entered", p["credit_rating"]),
                     "in_use": p["credit_rating"], "basis": p.get("rating_source", "Entered"),
                     "withdrawn": ", ".join(f"{a} ({d})" for a, d in ((lv or {}).get("withdrawn") or {}).items()),
                     "newer_action": newer})
    t = pd.DataFrame(rows)
    t["differs"] = [bool(l) and str(e or "").split(" ")[0] != l for l, e in zip(t["live"], t["entered"])]
    return t.sort_values(["differs", "issuer"], ascending=[False, True]).reset_index(drop=True)


# ── terms against NSDL ───────────────────────────────────────────────────────
_FREQ = {"twelve times a year": "Monthly", "monthly": "Monthly", "quarterly": "Quarterly", "four times a year": "Quarterly",
         "half yearly": "Semi-Annual", "semi annual": "Semi-Annual", "twice a year": "Semi-Annual",
         "yearly": "Annual", "annual": "Annual", "once a year": "Annual", "cumulative": "Cumulative",
         "on maturity": "Cumulative"}


def _freq(s: "str | None") -> "str | None":
    t = (s or "").strip().lower()
    for k, v in _FREQ.items():
        if k in t:
            return v
    return None


def _norm_freq(s: "str | None") -> "str | None":
    t = (s or "").strip().lower().replace("-", " ")
    return {"monthly": "Monthly", "quarterly": "Quarterly", "semi annual": "Semi-Annual", "semiannual": "Semi-Annual",
            "half yearly": "Semi-Annual", "annual": "Annual", "yearly": "Annual",
            "cumulative": "Cumulative"}.get(t, s)


_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                         "dec"], 1)}


def option_dates(text: "str | None") -> "list[str]":
    """The ISO dates written in an NSDL put/call cell, in the forms filers use: 02/04/2027, 16.03.2027,
    "May 01, 2027", "21st June 2027", "11th April, 2027"."""
    t = str(text or "")
    out = []
    for d, m, y in re.findall(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b", t):
        out.append((int(y), int(m), int(d)))
    for d, mon, y in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3})[a-z]*,?\s+(\d{4})\b", t):
        if mon.lower() in _MONTHS:
            out.append((int(y), _MONTHS[mon.lower()], int(d)))
    for mon, d, y in re.findall(r"\b([A-Za-z]{3})[a-z]*\s+(\d{1,2}),?\s+(\d{4})\b", t):
        if mon.lower() in _MONTHS:
            out.append((int(y), _MONTHS[mon.lower()], int(d)))
    res = []
    for y, m, d in out:
        try:
            iso = date(y, m, d).isoformat()
        except ValueError:
            continue
        if iso not in res:
            res.append(iso)
    return sorted(res)


def terms_check(secs: pd.DataFrame) -> pd.DataFrame:
    """Each security the ledger holds against NSDL's record: coupon, maturity, interest frequency, put
    and call dates, the defaulted flag. One row per difference found; nothing when they agree."""
    ins = instruments()
    if ins.empty or secs is None or secs.empty:
        return pd.DataFrame()
    ins = ins.set_index("isin")
    out = []
    for _, s in secs.iterrows():
        if s["isin"] not in ins.index:
            continue
        n = ins.loc[s["isin"]]
        add = lambda field, ledger, nsdl: out.append({"issuer": s["issuer"], "isin": s["isin"], "field": field,  # noqa: E731
                                                        "ledger": ledger, "nsdl": nsdl, "file": n["file_date"]})
        if n["defaulted"]:
            add("Defaulted in redemption", "—", "Yes")
        try:
            lc = round(float(s["coupon_rate"]) * 100, 4)
            if n["coupon"] is not None and abs(lc - float(n["coupon"])) > 0.005:
                add("Coupon", f"{lc:g}%", f"{float(n['coupon']):g}%")
        except (TypeError, ValueError):
            pass
        pc = str(n["put_call"] or "")
        put_txt, _, call_txt = pc.partition("Call:")
        put_txt = put_txt.replace("Put:", "")
        puts, calls = option_dates(put_txt), option_dates(call_txt)
        lm = str(s["maturity_date"])[:10]
        if n["maturity"] and lm != n["maturity"]:
            if lm in puts or lm in calls:
                add("Maturity", lm, f"{n['maturity']} — the ledger's date is the "
                                    f"{'put' if lm in puts else 'call'} date, the bond's final maturity is later")
            else:
                add("Maturity", lm, n["maturity"])
        nf, lf = _freq(n["frequency"]), _norm_freq(s.get("frequency"))
        if nf and lf and nf != lf:
            add("Interest frequency", lf, n["frequency"])
        today = date.today().isoformat()
        for kind, dates, entered, txt in (("Put", puts, s.get("put_date"), put_txt),
                                          ("Call", calls, s.get("call_date"), call_txt)):
            if not txt.strip(" ;NA") or entered:
                continue
            ahead = [d for d in dates if d >= today]
            filed = (", ".join(ahead[:4]) + (" …" if len(ahead) > 4 else "")) if ahead else \
                (txt.strip(" ;")[:140] + ("…" if len(txt.strip(" ;")) > 140 else ""))
            add(f"{kind} option", "none entered", f"{kind} dates filed: {filed}")
    return pd.DataFrame(out)


# ── prices and market value ──────────────────────────────────────────────────
_SRC_ORDER = {"SMEST": 0, "GoldenPi": 1}


def latest_prices() -> "dict[str, dict]":
    """ISIN → the newest price: the latest day any platform priced it; on one day a live quote before a
    recorded history point, and SMEST before GoldenPi."""
    best: "dict[str, dict]" = {}
    for r in _rows("SELECT isin, source, price_date, kind, clean_price, ytm, stock FROM price_obs"):
        k = (r["price_date"], 1 if r["kind"] == "quote" else 0, -_SRC_ORDER.get(r["source"], 9))
        cur = best.get(r["isin"])
        if cur is None or k > cur["_k"]:
            best[r["isin"]] = {**r, "_k": k}
    return best


def market_value(df: pd.DataFrame, today: "date | None" = None, max_age: "int | None" = None) -> "tuple[pd.DataFrame, pd.DataFrame]":
    """(priced positions, positions with no price in the last PRICE_MAX_AGE_DAYS days). Market value is
    the position's current face at the clean price (per cent of face); unrealized is that less cost."""
    if df is None or df.empty:
        return pd.DataFrame(), pd.DataFrame()
    today = today or date.today()
    max_age = PRICE_MAX_AGE_DAYS if max_age is None else max_age
    px = latest_prices()
    priced, unpriced = [], []
    for _, p in df.iterrows():
        q = px.get(p["isin"])
        age = (today - datetime.strptime(q["price_date"], "%Y-%m-%d").date()).days if q else None
        base = {"issuer": p["issuer"], "isin": p["isin"], "account": p["account"], "face": p["position_face_value"],
                "cost_basis": p["cost_basis"], "accrued_interest": p["accrued_interest"]}
        if q is None or age > max_age:
            unpriced.append({**base, "last_price": q["clean_price"] if q else None,
                             "last_priced": q["price_date"] if q else None})
            continue
        mv = float(p["position_face_value"]) * float(q["clean_price"]) / 100.0
        priced.append({**base, "price": q["clean_price"], "ytm": q["ytm"], "as_of": q["price_date"],
                       "source": f"{q['source']} {'quote' if q['kind'] == 'quote' else 'recorded'}", "age_days": age,
                       "market_value": mv, "unrealized": mv - float(p["cost_basis"])})
    return pd.DataFrame(priced), pd.DataFrame(unpriced)


# ── notices (the rail) ───────────────────────────────────────────────────────
#: How long a downgrade stays in the notice rail after the collector saw it.
NOTICE_DAYS = 14


def notices(df: pd.DataFrame, today: "date | None" = None) -> "list[dict]":
    """Rail notices for the bonds held: an NSDL default flag (always), and a downgrade or a move onto
    negative watch seen in the last NOTICE_DAYS days."""
    if df is None or df.empty or not available():
        return []
    today = today or date.today()
    held = set(df["isin"])
    out = []
    ev = events(500)
    if ev.empty:
        return []
    for _, e in ev[ev["isin"].isin(held)].iterrows():
        if e["kind"] == "default":
            out.append({"kind": "danger", "title": f"{e['issuer']} — defaulted",
                        "body": f"{e['isin']}: {e['detail']} (NSDL, seen {e['seen'][:10]}). See Intelligence · What Changed."})
        elif e["kind"] == "rating" and ("downgrade" in e["detail"] or "watch negative" in e["detail"]):
            try:
                age = (today - date.fromisoformat(str(e["seen"])[:10])).days
            except ValueError:
                continue
            if age <= NOTICE_DAYS:
                out.append({"kind": "warning", "title": f"{e['issuer']} — rating",
                            "body": f"{e['isin']}: {e['detail']}. See Intelligence · Ratings."})
    return out


# ── the market (3.11.0): offers, bond terms, issuer reports ──────────────────
def market() -> dict:
    """What the policy reads: the newest day's SMEST offers, each bond's terms, its newest SMEST quote (stock
    in ₹ face), and each issuer's report with its yearly figures oldest first."""
    day = (_rows("SELECT MAX(day) AS d FROM offer") or [{"d": None}])[0]["d"]
    if not day:
        return {"day": None, "offers": [], "bonds": {}, "quotes": {}, "reports": {}, "fins": {}}
    offers = _rows("SELECT * FROM offer WHERE day = ?", (day,))
    bonds = {r["isin"]: r for r in _rows("SELECT * FROM bond")}
    quotes = {}
    for r in _rows("SELECT isin, price_date, clean_price, ytm, stock FROM price_obs WHERE source = 'SMEST' "
                   "AND kind = 'quote' ORDER BY price_date"):
        quotes[r["isin"]] = r
    reports = {r["uuid"]: r for r in _rows("SELECT * FROM issuer_report")}
    fins: dict = {}
    for r in _rows("SELECT uuid, period, revenue, pat FROM issuer_fin ORDER BY uuid, period"):
        fins.setdefault(r["uuid"], []).append(r)
    return {"day": day, "offers": offers, "bonds": bonds, "quotes": quotes, "reports": reports, "fins": fins}


def issuer_health(book: pd.DataFrame, p: dict) -> pd.DataFrame:
    """Each held issuer's SMEST report: payment record, the last years' revenue and profit, and the §2
    issuer checks (profit, size, payment record) with what fails."""
    from core.policy import issuer_checks
    if book is None or book.empty:
        return pd.DataFrame()
    m = market()
    by_isin = m["bonds"]
    rows = []
    for issuer, g in book.groupby("issuer"):
        uuid = next((by_isin[i]["issuer_uuid"] for i in g["isin"] if i in by_isin and by_isin[i].get("issuer_uuid")), None)
        rep = m["reports"].get(uuid) if uuid else None
        fins = m["fins"].get(uuid, []) if uuid else []
        fails = issuer_checks(fins, rep, p) if uuid else [("Issuer report", "not on SMEST")]
        last = fins[-3:]
        rows.append({"issuer": issuer, "face": float(g["position_face_value"].sum()),
                     "years": " · ".join(f["period"].replace("FY20", "FY") for f in last),
                     "revenue": " · ".join("—" if f["revenue"] is None else f"{f['revenue']:,.0f}" for f in last),
                     "pat": " · ".join("—" if f["pat"] is None else f"{f['pat']:,.1f}" for f in last),
                     "payment": (rep or {}).get("payment_text") or "—",
                     "pros": ", ".join(json.loads((rep or {}).get("pros") or "[]")[:3]),
                     "cons": ", ".join(json.loads((rep or {}).get("cons") or "[]")[:3]),
                     "checks": "Pass" if not fails else "Fail", "fails": "; ".join(f"{k}: {w}" for k, w in fails),
                     "report_date": (rep or {}).get("fetched")})
    return pd.DataFrame(rows).sort_values(["checks", "face"], ascending=[True, False]).reset_index(drop=True)
