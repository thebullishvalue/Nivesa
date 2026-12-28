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
from datetime import date, datetime, timedelta
from functools import lru_cache

import pandas as pd

from core.config import said
from intel import derive, grades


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
        said("source", "failed", "intel.db", why=str(e), once="intel.db")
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


def event_counts() -> "dict[str, int]":
    """How many changes of each kind are logged, all of them (``events`` stops at its limit)."""
    return {r["kind"]: int(r["n"]) for r in _rows("SELECT kind, COUNT(*) AS n FROM event GROUP BY kind")}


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


def outdated_overrides(df: pd.DataFrame) -> "dict[str, str]":
    """bond_id → why the hand override of a bond in ``df`` (the bonds held) needs another look (4.2.0): an agency has
    since given a different rating. The override still wins, which is what it is for; without this it could hide a
    downgrade for good."""
    from core.extras import rating_overrides
    ov = rating_overrides()
    if not ov:
        return {}
    ids = dict(zip(df["bond_id"], df["isin"]))
    live, out = live_ratings(), {}
    for bid, o in ov.items():
        lv = live.get(ids.get(bid)) or {}
        on, was = str(lv.get("rating_date") or "")[:10], str(o.get("set_on") or "")[:10]
        if lv.get("grade") and lv["grade"] != o["grade"] and on > was:
            out[bid] = f"rated {lv['grade']} by {lv['agency']} on {on}, after it was fixed by hand at {o['grade']} on {was}"
    return out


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
    t = (s or "").strip().lower().replace("-", " ").replace("semiannual", "semi annual")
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


def nsdl_options(put_call: "str | None") -> "dict[str, tuple[list[str], list[str]]]":
    """An NSDL put/call cell read field by field (3.15.1). Each side is ``option date(s); notice date or
    period; …; remarks``: only the first field holds the dates the option falls on, and the dates after it
    are the notice dates around them (``Put: 15/06/2027;01/05/2027;16/03/2027;NA`` is a put
    on 15 Jun 2027 with notice dates 16 Mar and 1 May). ``{"Put": (option dates, notice dates), "Call": …}``."""
    put_txt, _, call_txt = str(put_call or "").partition("Call:")
    out = {}
    for kind, txt in (("Put", put_txt.replace("Put:", "")), ("Call", call_txt)):
        first, _, rest = txt.partition(";")
        dates = option_dates(first)
        out[kind] = (dates, [d for d in option_dates(rest) if d not in dates])
    return out


def interest_day_check(secs: pd.DataFrame, today: "date | None" = None) -> pd.DataFrame:
    """Each security whose next interest date on SMEST is not one of the ledger's own coupon dates (3.15.7):
    its interest day needs setting, or every projected coupon falls on the wrong day. ``secs``: bond_id, isin,
    issuer, maturity_date, frequency. A date already past says nothing and is left out."""
    from core.bonds import _coupon_grid
    from core.config import FREQ_MAP
    from core.schedule import coupon_days
    if secs is None or secs.empty or not available():
        return pd.DataFrame()
    today = today or date.today()
    nxt = {r["isin"]: (r["next_ip"], r["updated"]) for r in _rows("SELECT isin, next_ip, updated FROM bond")}
    days, out = coupon_days(), []
    for _, s in secs.iterrows():
        ip, seen = nxt.get(s["isin"]) or (None, None)
        try:
            ip = date.fromisoformat(str(ip or "")[:10])
        except ValueError:
            continue
        mat, freq = pd.to_datetime(s["maturity_date"]).date(), FREQ_MAP.get(s["frequency"])
        if not freq or not today <= ip <= mat:
            continue
        cd = days.get(s["bond_id"])
        cd = None if cd is None or pd.isna(cd) else int(cd)
        grid = _coupon_grid(mat, 12 // freq, today - timedelta(days=1), cd)
        if ip not in grid:
            mine = min(grid, key=lambda d: abs((d - ip).days))
            out.append({"issuer": s["issuer"], "isin": s["isin"], "field": "Interest day",
                        "ledger": f"{mine:%d %b %Y}", "nsdl": f"{ip:%d %b %Y}", "source": "SMEST", "file": seen})
    return pd.DataFrame(out)


def terms_check(secs: pd.DataFrame) -> pd.DataFrame:
    """Each security the ledger holds against NSDL's record: coupon, maturity, interest frequency, the
    defaulted flag. One row per difference found; nothing when they agree. A ledger maturity that is one
    of the bond's put or call dates is said so."""
    ins = instruments()
    if ins.empty or secs is None or secs.empty:
        return pd.DataFrame()
    ins = ins.set_index("isin")
    out = []
    smest = {r["isin"]: (json.loads(r["puts"] or "[]"), json.loads(r["calls"] or "[]"))
             for r in _rows("SELECT isin, puts, calls FROM bond")}
    for _, s in secs.iterrows():
        if s["isin"] not in ins.index:
            continue
        n = ins.loc[s["isin"]]
        add = lambda field, ledger, nsdl: out.append({"issuer": s["issuer"], "isin": s["isin"], "field": field,  # noqa: E731
                                                        "ledger": ledger, "nsdl": nsdl, "source": "NSDL",
                                                        "file": n["file_date"]})
        if n["defaulted"]:
            add("Defaulted in redemption", "—", "Yes")
        try:
            lc = round(float(s["coupon_rate"]) * 100, 4)
            if n["coupon"] is not None and abs(lc - float(n["coupon"])) > 0.005:
                add("Coupon", f"{lc:g}%", f"{float(n['coupon']):g}%")
        except (TypeError, ValueError):
            pass
        opt = nsdl_options(n["put_call"])
        more = smest.get(s["isin"], ([], []))     # 4.7.3: NSDL often writes the date in words
        puts, calls = opt["Put"][0] + more[0], opt["Call"][0] + more[1]
        lm = str(s["maturity_date"])[:10]
        if n["maturity"] and lm != n["maturity"]:
            if lm in puts or lm in calls:
                add("Maturity", lm, f"{n['maturity']} — the ledger's date is the "
                                    + ("put date, the bond's final maturity is later" if lm in puts else
                                       "call date: if the issuer does not call, the money comes back later"))
            else:
                add("Maturity", lm, n["maturity"])
        nf, lf = _freq(n["frequency"]), _norm_freq(s.get("frequency"))
        if nf and lf and nf != lf:
            add("Interest frequency", lf, n["frequency"])
        # 3.12.0: call and put dates are not asked of the ledger (it has no field for them): they are listed
        # on the Maturity page under "Options ahead" and named in the rail when close.
    return pd.DataFrame(out)


# ── prices and market value ──────────────────────────────────────────────────
_SRC_ORDER = {"SMEST": 0, "GoldenPi": 1}


def latest_prices(today: "date | None" = None, max_age: int = PRICE_MAX_AGE_DAYS) -> "dict[str, dict]":
    """ISIN → the newest price: the latest day any platform priced it; on one day a live quote before a
    recorded history point, and SMEST before GoldenPi. A price shown for a bond that is out of stock comes last,
    after any other of the last ``max_age`` days (4.7.2): the page keeps the last one on it, and it had passed for
    today's, before a price SMEST had recorded since."""
    recent = ((today or date.today()) - timedelta(days=max_age)).isoformat()
    best: "dict[str, dict]" = {}
    for r in _rows("SELECT isin, source, price_date, kind, clean_price, ytm, stock FROM price_obs"):
        k = (r["stock"] != 0 and r["price_date"] >= recent, r["price_date"], 1 if r["kind"] == "quote" else 0, -_SRC_ORDER.get(r["source"], 9))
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
    px = latest_prices(today, max_age)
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
                       "source": f"{q['source']} {'out of stock' if q['stock'] == 0 else 'quote' if q['kind'] == 'quote' else 'recorded'}", "age_days": age,
                       "market_value": mv, "unrealized": mv - float(p["cost_basis"])})
    return pd.DataFrame(priced), pd.DataFrame(unpriced)


# ── notices (the rail) ───────────────────────────────────────────────────────
#: How long a downgrade stays in the notice rail after the collector saw it.
NOTICE_DAYS = 14


def notices(df: pd.DataFrame, today: "date | None" = None) -> "list[dict]":
    """Rail notices for the bonds held: an NSDL default flag (always), a downgrade or a move onto negative
    watch seen in the last NOTICE_DAYS days, a call or put within OPTION_NOTICE_DAYS, and a collector that
    has not run for STALE_HOURS."""
    if df is None or df.empty or not available():
        return []
    today = today or date.today()
    held = set(df["isin"])
    out = []
    # 4.7.2: from NSDL's record as it stands, not from the change feed, which drops old entries and keeps a flag
    # NSDL has since lifted
    names = dict(zip(df["isin"], df["issuer"]))
    for r in _rows("SELECT isin, file_date FROM instrument WHERE defaulted = 1 ORDER BY isin"):
        if r["isin"] in held:
            out.append({"kind": "danger", "title": f"{names[r['isin']]} — defaulted",
                        "body": f"{r['isin']}: NSDL lists it as defaulted in redemption (file of {r['file_date']}). "
                                "See Watch · Watch List."})
    ev = events(500)
    for _, e in (ev[ev["isin"].isin(held)].iterrows() if len(ev) else ()):
        if e["kind"] == "rating" and ("downgrade" in e["detail"] or "watch negative" in e["detail"]):
            try:
                age = (today - date.fromisoformat(str(e["seen"])[:10])).days
            except ValueError:
                continue
            if age <= NOTICE_DAYS:
                out.append({"kind": "warning", "title": f"{e['issuer']} — rating",
                            "body": f"{e['isin']}: {e['detail']}. See Watch · Ratings."})
    opts = options_ahead(df, OPTION_NOTICE_DAYS, today)
    for r in opts.itertuples() if len(opts) else ():
        out.append({"kind": "warning", "title": f"{r.issuer} — {r.kind.lower()} {r.date:%d %b %Y}",
                    "body": option_note(r)})
    fr = freshness()
    if fr and fr["hours"] > STALE_HOURS:
        # 4.13.0: the offers may have been read since, by Refresh offers; and the time is India's
        read = offers_read()
        what = (f"other ratings and prices are as of then, SMEST's offers of {read.astimezone():%d %b %H:%M} IST."
                if read and read > fr["finished"] else "ratings, prices and offers are as of then.")
        out.append({"kind": "warning", "title": "Sources not refreshed",
                    "body": f"The collector last ran {fr['hours']:.0f} hours ago ({fr['finished'].astimezone():%d %b %H:%M} IST); "
                            f"{what} Check the intel workflow in the data repository."})
    elif fr:            # 4.7.2: the run was fine but one source in it has not been read for as long
        late = []
        for s in _rows("SELECT source, last_ok FROM source_status ORDER BY source"):
            try:
                ok = datetime.fromisoformat(str(s["last_ok"]).replace("Z", "+00:00"))
            except ValueError:
                late.append(f"{s['source']} (never read)")
                continue
            if (fr["finished"] - ok).total_seconds() / 3600 > STALE_HOURS:
                late.append(f"{s['source']} (last read {ok.astimezone():%d %b})")
        if late:
            out.append({"kind": "warning", "title": "A source is not refreshed",
                        "body": f"{', '.join(late)}: what it supplies is as of then. "
                                + ("Candidates and Pick use its offers and prices. " if any("SMEST market" in x for x in late)
                                   else "") + "See Watch · Watch List for the error."})
    return out


def fmt_face(x) -> str:
    from core.formatting import fmt_inr_short
    return fmt_inr_short(x)


# ── the market (3.11.0): offers, bond terms, issuer reports ──────────────────
def market() -> dict:
    """What the policy reads: the newest day's SMEST offers, each bond's terms, its newest SMEST quote (stock
    in ₹ face), and each issuer's report with its yearly figures oldest first. ``read`` is when the list was read, ``gone``
    the day's offers no longer on it (4.13.0)."""
    day = (_rows("SELECT MAX(day) AS d FROM offer") or [{"d": None}])[0]["d"]
    if not day:
        return {"day": None, "read": None, "offers": [], "gone": [], "bonds": {}, "quotes": {}, "reports": {}, "fins": {}}
    seen = _rows("SELECT * FROM offer WHERE day = ?", (day,))
    offers = [o for o in seen if not o.get("gone")]
    bonds = {r["isin"]: r for r in _rows("SELECT * FROM bond")}
    quotes = {}
    for r in _rows("SELECT isin, price_date, clean_price, ytm, stock FROM price_obs WHERE source = 'SMEST' "
                   "AND kind = 'quote' ORDER BY price_date"):
        quotes[r["isin"]] = r
    reports = {r["uuid"]: r for r in _rows("SELECT * FROM issuer_report")}
    fins: dict = {}
    for r in _rows("SELECT uuid, period, revenue, pat FROM issuer_fin ORDER BY uuid, period"):
        fins.setdefault(r["uuid"], []).append(r)
    return {"day": day, "read": offers_read(), "offers": offers, "gone": [o for o in seen if o.get("gone")], "bonds": bonds, "quotes": quotes, "reports": reports, "fins": fins}


def offers_read() -> "datetime | None":
    """When SMEST's offers were last read, by the collector or the Refresh offers button."""
    r = _rows("SELECT last_ok FROM source_status WHERE source = 'SMEST market'")
    try:
        return datetime.fromisoformat(str(r[0]["last_ok"]).replace("Z", "+00:00")) if r else None
    except ValueError:
        return None


def offer_yields() -> "list[dict]":
    """Every day's offers the collector has kept, as the market's level is read from them (4.6.0)."""
    return _rows("SELECT day, yield, frequency, secured, ratings FROM offer ORDER BY day")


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
                     "checks": ("No report" if not uuid else "Pass" if not fails else "Fail"), "fails": "; ".join(f"{k}: {w}" for k, w in fails),
                     "report_date": (rep or {}).get("fetched")})
    return pd.DataFrame(rows).sort_values(["checks", "face"], ascending=[True, False]).reset_index(drop=True)


# ── 3.12.0: what the sources add to the rest of the app ──────────────────────
#: The collector runs twice a day; a last run older than this is named in the rail as stale.
STALE_HOURS = 36
#: Call and put dates this close are named in the rail; the Maturity page lists those within a year.
OPTION_NOTICE_DAYS = 30


def freshness(now: "datetime | None" = None) -> "dict | None":
    """{finished, hours} of the last collector run, or None when there is none."""
    r = last_run()
    if not r or not r.get("finished"):
        return None
    try:
        fin = datetime.fromisoformat(str(r["finished"]).replace("Z", "+00:00"))
    except ValueError:
        return None
    from datetime import timezone
    now = now or datetime.now(timezone.utc)
    if fin.tzinfo is None:
        fin = fin.replace(tzinfo=timezone.utc)
    return {"finished": fin, "hours": (now - fin).total_seconds() / 3600}


def options_ahead(df: pd.DataFrame, days: int = 365, today: "date | None" = None) -> pd.DataFrame:
    """Call and put dates of the bonds held, from today to ``days`` ahead: SMEST's bond page and NSDL's
    record together, one row per bond and date, with who filed it. A row is also kept while one of its NSDL
    notice dates has come or falls in the window, even if the option itself is further out (3.15.1). Columns: date,
    kind, issuer, isin, face, accounts, days, source, notice (the notice dates, "" if none), maturity (the
    ledger's maturity, when ``df`` carries it). A call can return the principal early; a put lets the holder
    ask for it."""
    if df is None or df.empty or not available() or not {"isin", "issuer", "account", "position_face_value"} <= set(df):
        return pd.DataFrame()
    today = today or date.today()
    end = today.toordinal() + days
    agg = dict(issuer=("issuer", "first"), face=("position_face_value", "sum"),
               accounts=("account", lambda s: " · ".join(sorted(set(s)))))
    if "maturity_date" in df:
        agg["maturity"] = ("maturity_date", "first")
    held = df.groupby("isin").agg(**agg).reset_index()
    bonds = {r["isin"]: r for r in _rows("SELECT isin, calls, puts FROM bond")}
    ins = {r["isin"]: r for r in _rows("SELECT isin, put_call FROM instrument")}
    rows = []
    for _, h in held.iterrows():
        found: "dict[tuple, set]" = {}
        notice: "dict[tuple, list]" = {}
        b = bonds.get(h["isin"])
        if b:
            for kind, col in (("Call", "calls"), ("Put", "puts")):
                for d in json.loads(b[col] or "[]"):
                    found.setdefault((kind, d), set()).add("SMEST")
        n = ins.get(h["isin"])
        if n and n["put_call"]:
            for kind, (dates, notes) in nsdl_options(n["put_call"]).items():
                for d in dates:
                    found.setdefault((kind, d), set()).add("NSDL")
                    notice[(kind, d)] = notes if len(dates) == 1 else []   # several dates: which notice is whose is unclear
        mat = pd.to_datetime(h["maturity"]).date() if "maturity" in h and pd.notna(h["maturity"]) else None
        for (kind, d), srcs in found.items():
            try:
                dd = date.fromisoformat(d)
                nds = sorted(date.fromisoformat(x) for x in notice.get((kind, d), []))
            except ValueError:
                continue
            near = today <= dd and dd.toordinal() <= end
            # 4.7.3: and all the way from its first notice date to the option: between two notice dates the row had
            # dropped out, just while notice could be given
            near_notice = today <= dd and bool(nds) and nds[0].toordinal() <= end
            if near or near_notice:
                rows.append({"date": dd, "kind": kind, "issuer": h["issuer"], "isin": h["isin"], "face": h["face"],
                             "accounts": h["accounts"], "days": (dd - today).days, "source": " · ".join(sorted(srcs)),
                             "notice": " · ".join(f"{x:%d %b %Y}" for x in nds), "maturity": mat})
    return pd.DataFrame(rows).sort_values("date").reset_index(drop=True) if rows else pd.DataFrame()


def option_note(r) -> str:
    """One option row (from ``options_ahead``) in words for the rail: what may happen, its notice dates, and
    what the ledger assumes, so it is clear whether anything needs recording once the date passes."""
    who = "the issuer may call it" if r.kind == "Call" else "holders may ask to be repaid"
    s = f"{r.isin}: {who} on {r.date:%d %b %Y} ({r.source}), on {fmt_face(r.face)} face held by {r.accounts}."
    if getattr(r, "notice", ""):
        s += f" NSDL's notice dates: {r.notice}."
    mat = getattr(r, "maturity", None)
    if mat is not None and pd.notna(mat):
        if mat == r.date:
            s += (" The ledger already repays it on this date" +
                  (", which needs the put exercised." if r.kind == "Put" else "."))
        elif mat > r.date:
            s += (f" The ledger counts it to {mat:%d %b %Y}: if it is "
                  f"{'called' if r.kind == 'Call' else 'put'}, set the maturity to this date and record the repayment.")
    else:
        s += " The ledger counts it to maturity."
    return s


def watch_reasons(df: pd.DataFrame, today: "date | None" = None) -> "dict[str, list[str]]":
    """What the sources say needs watching, per bond held: an NSDL default flag, a negative outlook or
    watch on the live rating, an agency's withdrawal, a held issuer failing the policy's issuer checks,
    and a call or put within OPTION_NOTICE_DAYS. ``{bond_id: [reasons]}``."""
    if df is None or df.empty or not available():
        return {}
    today = today or date.today()
    why: "dict[str, list[str]]" = {}
    by_isin: "dict[str, list[str]]" = {}
    for bid, isin in zip(df["bond_id"], df["isin"]):
        by_isin.setdefault(isin, []).append(bid)

    def add(isin, text):
        for bid in by_isin.get(isin, []):
            if text not in why.setdefault(bid, []):
                why[bid].append(text)

    for bid, text in outdated_overrides(df).items():
        why.setdefault(bid, []).append(text)
    ins = {r["isin"]: r for r in _rows("SELECT isin, defaulted FROM instrument")}
    live = live_ratings()
    # 4.7.3: an agency's latest word on the issuer, newer than what the bond carries from it and weaker than the
    # rating in use, whether or not that agency rates this bond
    told: "dict[tuple, dict]" = {}
    acts = actions()
    for a in acts.to_dict("records") if len(acts) else ():
        if a.get("grade") and a.get("matched_issuer"):
            told.setdefault((a["matched_issuer"], a["agency"]), a)
    for isin, iss in dict(zip(df["isin"], df["issuer"])).items():
        lv = live.get(isin) or {}
        for (who, ag), a in told.items():
            on = ((lv.get("agencies") or {}).get(ag) or {}).get("rating_date") or ""
            if who == iss and lv.get("grade") and a["action_date"] > on and grades.rank(a["grade"]) > grades.rank(lv["grade"]):
                add(isin, f"{ag} rated the issuer {a['grade']} on {date.fromisoformat(a['action_date'][:10]):%d %b %Y}, "
                          f"weaker than the {lv['grade']} in use")
    for isin in by_isin:
        if (ins.get(isin) or {}).get("defaulted"):
            add(isin, "NSDL lists it as defaulted in redemption")
        lv = live.get(isin) or {}
        for a, r in (lv.get("agencies") or {}).items():
            if (r.get("outlook") or "").lower() == "negative":
                add(isin, f"{a} outlook negative")
            if r.get("watch"):
                w = str(r["watch"])
                add(isin, f"{a} rating on watch" + (f" ({w.lower()})" if w.lower() in ("negative", "positive",
                                                                                        "developing") else ""))
        for a, d in (lv.get("withdrawn") or {}).items():
            add(isin, f"{a} withdrew its rating ({d})")
    try:
        from core.policy import saved_params
        h = issuer_health(df, saved_params())
    except Exception as e:  # noqa: BLE001 — the watch list must draw without the market tables
        said("source", "failed", "issuer health", why=f"{type(e).__name__}: {e}", once="health", instead="the watch list without it")
        h = pd.DataFrame()
    if len(h):
        bad = {r.issuer: r.fails for r in h.itertuples() if r.checks == "Fail" and "not on SMEST" not in r.fails}
        for isin, iss in zip(df["isin"], df["issuer"]):
            if iss in bad:
                add(isin, f"issuer check: {bad[iss]}")
    opts = options_ahead(df, OPTION_NOTICE_DAYS, today)
    for r in opts.itertuples() if len(opts) else ():
        add(r.isin, f"{r.kind.lower()} date {r.date:%d %b %Y} ({r.source})")
    return why


def face_at_issue(face: "float | None", mats: "list[tuple[str, float]]",
                  today: "date | None" = None) -> "tuple[float | None, bool]":
    """``(face per bond at issue, whether it is certain)`` from the face outstanding today and the schedule
    [(ISO date, % of the face at issue)] (3.15.7). SMEST may take an instalment off a little before or after
    its date, so the instalments counted as repaid are those that make the face at issue a round amount
    (a thousand or hundred rupees), nearest to the ones dated up to today; on a tie, the later."""
    iso = (today or date.today()).isoformat()
    mats = sorted(mats)
    paid = sum(1 for d, _ in mats if d <= iso)
    if not face or not mats or (paid == 0 and len(mats) == 1):
        return face, True
    step = 1000 if face >= 1000 else 100
    for k in sorted(range(len(mats)), key=lambda k: (abs(k - paid), -k)):
        left = 1 - sum(a for _, a in mats[:k]) / 100
        if left <= 1e-6:
            continue
        whole = round(face / left / step) * step
        if whole and abs(whole * left - face) <= max(0.02, whole * 1e-4):
            return float(whole), True
    return face, paid == 0


def lookup_isin(isin: str, live_fetch: bool = True) -> "dict | None":
    """Terms of an ISIN for the Add Security form, data first: SMEST's public bond page read now (only the
    ISIN is sent), else the collector's copy in intel.db. ``{issuer, coupon, frequency, face, issue_date,
    maturity, schedule [(date, ₹ per bond)], rating, rating_status, day_count, listing, interest_day, sector,
    notes, calls, puts, source}``; a field the page does not give is None and stays for the hand."""
    import calendar
    isin = (isin or "").strip().upper()
    if not isin:
        return None
    row, src, page_ratings = None, "", []
    if live_fetch:
        try:
            from intel.net import Fetcher
            from intel.sources import smest
            doc = Fetcher().json(smest.URL.format(isin=isin))
            row = smest.terms(doc)
            src = "SMEST, read now"
            # The ratings on the same page, for when the collector has not recorded the bond yet (3.14.0).
            now = date.today().isoformat()
            page_ratings = [dict(r, isin=isin, source=smest.NAME, first_seen=now, last_seen=now)
                            for r in smest.parse(doc, now)["ratings"]]
        except Exception as e:  # noqa: BLE001 — not found, or the site unreachable
            said("source", "failed", "ISIN lookup", why=type(e).__name__, instead="the collector's copy")
            row = None
    if not row:
        row = (_rows("SELECT * FROM bond WHERE isin = ?", (isin,)) or [None])[0]
        src = f"SMEST, as collected on {row.get('updated')}" if row else ""
    if not row:
        return None
    mats = [(d, float(a)) for d, a in json.loads(row.get("maturities") or "[]") if d and a]
    face = row.get("face")
    # 3.15.7: SMEST's face is what is outstanding today; the form and the schedule want the face at issue
    today_face = face
    face, face_ok = face_at_issue(face, mats)
    sched = [(d, round(face * a / 100, 2)) for d, a in mats] if face and face_ok and len(mats) > 1 else []
    maturity = max((d for d, _ in mats), default=None)
    lv = live_ratings().get(isin)
    if lv is None and page_ratings:
        from intel import derive
        lv = derive.effective(page_ratings).get(isin)
    freq = {"monthly": "Monthly", "quarterly": "Quarterly", "half yearly": "Semi-Annual", "yearly": "Annual",
            "annual": "Annual"}.get(str(row.get("frequency") or "").strip().lower())
    issuer = str(row.get("legal") or "").upper()
    for suffix in (" PRIVATE LIMITED", " PVT LTD", " LIMITED", " LTD"):
        if issuer.endswith(suffix):
            issuer = issuer[: -len(suffix)]
            break
    # The ledger's own spelling when the issuer is already in it, so one issuer is never two (3.13.0).
    try:
        from core.db import db_query
        from intel.names import same
        for known in db_query("SELECT DISTINCT issuer FROM securities")["issuer"]:
            if same(known, issuer):
                issuer = known
                break
    except Exception:  # noqa: BLE001 — a lookup without a ledger still fills the form
        pass
    # The day of the month the coupon falls on: the next interest date's, unless it is the maturity date's
    # day (the form's default) or the month's last day.
    iday = None
    try:
        nxt = date.fromisoformat(str(row.get("next_ip") or "")[:10])
        last = calendar.monthrange(nxt.year, nxt.month)[1]
        if maturity and nxt.day == date.fromisoformat(maturity).day:
            iday = None
        elif nxt.day == last and nxt.day >= 28:
            iday = 31
        else:
            iday = nxt.day
    except ValueError:
        iday = None
    status = None
    if lv:
        r = (lv.get("agencies") or {}).get(lv.get("agency")) or {}
        if r.get("watch"):
            status = "On watch (negative)" if "neg" in str(r["watch"]).lower() else None
        elif (r.get("outlook") or "").capitalize() in ("Stable", "Positive", "Negative"):
            status = r["outlook"].capitalize()
    listing = {"BSE": "BSE", "NSE": "NSE", "BOTH": "Both"}.get(str(row.get("listing") or "").strip().upper())
    dc = {"actual/actual": "Actual/Actual", "actual/365": "Actual/365", "actual/360": "Actual/360",
          "30/360": "30/360"}.get(str(row.get("day_count") or "").strip().lower())
    notes = "; ".join(x for x in (
        row.get("secured"),
        (f"{row['guarantee']}" + (f" by {row['guarantor']}" if row.get("guarantor") else ""))
        if row.get("guarantee") and not str(row["guarantee"]).lower().startswith(("none", "non", "not")) else "",
        f"rated {lv['agency']} {lv['grade']}" if lv else "",
        f"issue size {row['issue_size']}" if row.get("issue_size") else "",
        row.get("mode")) if x)
    return {"isin": isin, "issuer": issuer, "coupon": row.get("coupon"), "frequency": freq, "face": face,
            "issue_date": row.get("issue_date"), "maturity": maturity, "schedule": sched,
            "rating": lv["grade"] if lv else None, "rating_status": status, "day_count": dc, "listing": listing,
            "interest_day": iday, "sector": row.get("sector"), "notes": notes,
            "calls": json.loads(row.get("calls") or "[]"), "puts": json.loads(row.get("puts") or "[]"),
            "source": src, "conflicts": _nsdl_conflicts(isin, maturity, row.get("coupon")) + (
                [] if face_ok else [f"SMEST shows ₹{today_face:,.2f} outstanding per bond, which does not fit its own "
                                    "repayment schedule: enter the face at issue and the schedule from the term sheet"])}


def _nsdl_conflicts(isin: str, maturity: "str | None", coupon) -> "list[str]":
    """Where NSDL's record of the ISIN disagrees with what SMEST gave the form."""
    n = (_rows("SELECT maturity, coupon, put_call FROM instrument WHERE isin = ?", (isin,)) or [None])[0]
    if not n:
        return []
    out = []
    if maturity and n.get("maturity") and n["maturity"] != maturity:
        o = nsdl_options(n.get("put_call"))
        opt = maturity in o["Put"][0] + o["Call"][0]
        out.append(f"NSDL's record gives maturity {n['maturity']}"
                   + ("; SMEST's date is a put or call date" if opt else ""))
    if coupon is not None and n.get("coupon") is not None and abs(float(n["coupon"]) - float(coupon)) > 1e-6:
        out.append(f"NSDL's record gives coupon {float(n['coupon']):g}%")
    return out


def source_terms(sec: dict) -> pd.DataFrame:
    """One bond's terms as the ledger, SMEST and NSDL hold them, side by side, for Edit Security. ``sec``:
    isin, coupon_rate (fraction), maturity_date, frequency, face_value. Rows where a source differs are
    marked; the ledger is never changed from here."""
    isin = sec.get("isin")
    if not isin or not available():
        return pd.DataFrame()
    b = (_rows("SELECT * FROM bond WHERE isin = ?", (isin,)) or [{}])[0]
    n = (_rows("SELECT * FROM instrument WHERE isin = ?", (isin,)) or [{}])[0]
    if not b and not n:
        return pd.DataFrame()
    mats = [(d, a) for d, a in json.loads(b.get("maturities") or "[]")] if b else []
    lv = live_ratings().get(isin) or {}
    led_cpn = round(float(sec.get("coupon_rate") or 0) * 100, 4)
    rows = [
        ("Coupon %", f"{led_cpn:g}", f"{b['coupon']:g}" if b.get("coupon") is not None else "—",
         f"{float(n['coupon']):g}" if n.get("coupon") is not None else "—"),
        ("Maturity", str(sec.get("maturity_date") or "")[:10], max((d for d, _ in mats), default="—") if mats else "—",
         n.get("maturity") or "—"),
        ("Frequency", sec.get("frequency") or "—", b.get("frequency") or "—", n.get("frequency") or "—"),
        ("Face per bond today", f"{float(sec.get('face_value') or 0):,.0f}", f"{b['face']:,.0f}" if b.get("face") else "—",
         "—"),
        ("Repayment schedule", "—", f"{len(mats)} dates" if len(mats) > 1 else ("at maturity" if mats else "—"), "—"),
        # Both sources read one way, each date named call or put: SMEST's two lists had run together unlabelled,
        # and NSDL's raw cell ("Put: 14/01/2027;NA; Call: NA") showed where 3.15.1 reads it field by field.
        ("Calls · puts", "not held",
         " · ".join(f"{k} {', '.join(v)}" for k, v in (("call", json.loads(b.get("calls") or "[]")),
                                                        ("put", json.loads(b.get("puts") or "[]"))) if v) or "none",
         (" · ".join(f"{k.lower()} {', '.join(v[0])}" for k, v in nsdl_options(n["put_call"]).items() if v[0])
          or "none") if n.get("put_call") else ("none" if n else "—")),
        ("Rating in use", sec.get("credit_rating") or "—", f"{lv.get('grade')} ({lv.get('agency')})" if lv else "—", "—"),
        ("Defaulted", "—", "—", "Yes" if n.get("defaulted") else ("No" if n else "—")),
    ]
    t = pd.DataFrame(rows, columns=["field", "ledger", "smest", "nsdl"])

    def norm(x):
        return re.sub(r"\.0+$", "", str(x).strip().lower())

    t["check"] = ["differs" if f in ("Coupon %", "Maturity") and any(
        v not in ("—",) and norm(v) != norm(led) for v in (sm, ns)) else "" for f, led, sm, ns in
        zip(t["field"], t["ledger"], t["smest"], t["nsdl"])]
    return t


def market_note(isin: str, face: float = 0.0) -> "str | None":
    """Today's SMEST offer for an ISIN, for Record Transaction: price, yield, stock, as of the quote."""
    q = (_rows("SELECT price_date, clean_price, ytm, stock FROM price_obs WHERE isin = ? AND source = 'SMEST' AND "
               "kind = 'quote' ORDER BY price_date DESC LIMIT 1", (isin,)) or [None])[0]
    if not q:
        return None
    from core.formatting import fmt_inr
    per = f" (₹{face * q['clean_price'] / 100:,.2f} per bond)" if face else ""
    return (f"SMEST offer on {q['price_date']}: clean price {q['clean_price']:.4f} per 100 of face{per}, yield "
            f"{q['ytm']:.2f}% (effective annual)" + (f", {fmt_inr(q['stock'])} face in stock" if q.get("stock") else "")
            + ". For reference only: record the price on the deal sheet.")
