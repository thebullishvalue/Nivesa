"""
Nivesa — Intelligence: what the public sources say about the book (3.10.0).

Four pages, each reading ``intel.db`` through ``core.intel`` (written on a schedule by ``intel.run`` from
SMEST, NSDL, GoldenPi, CRISIL, ICRA and Infomerics; the app never writes it):

    What Changed   the change feed — rating moves, agency actions, NSDL default flags — and each source's
                   last good read, so a stale source is visible
    Ratings        every bond's live rating (per agency the newest wins, the lowest agency counts), its
                   agencies, since when, what the ledger entered, and a hand override when one is needed
    Terms Check    the ledger's terms against NSDL's record of the ISIN
    Market Value   the positions at the newest platform price, with the price's date and source

With no intel.db yet each page says so and shows nothing invented.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, datetime

import pandas as pd
import streamlit as st

from core import intel
from core.config import CREDIT_RATINGS, logger
from core.db import _connect, db_query
from core.extras import rating_overrides, set_rating_override, setting
from core.formatting import fmt_inr
from ui.book import load_book
from ui.components import render_empty_state, render_kpi_strip, render_note, render_section_header
from ui.components import render_table_panel
from ui.notices import form_error, set_notification
from ui.pages._analytics import account_filter, plural, scope_of


def _no_intel() -> bool:
    if intel.available():
        return False
    render_empty_state("No intelligence yet",
                       "The scheduled collector has not delivered <strong>intel.db</strong> to this server yet. "
                       "It runs every morning in the data repository; the page fills on its next run.",
                       eyebrow="Intelligence")
    return True


def _d(s) -> str:
    if not s:
        return "—"
    try:
        return datetime.fromisoformat(str(s)[:19]).strftime("%d %b %Y")
    except ValueError:
        return str(s)


# ── What Changed ─────────────────────────────────────────────────────────────
_KIND = {"rating": "Rating", "action": "Agency action", "default": "Default flag"}


def render_changes_page() -> None:
    render_section_header("What Changed", "Rating moves, agency actions and NSDL flags on the bonds the book holds, "
                          "newest first, from the scheduled collector.", icon="activity", accent="cyan")
    if _no_intel():
        return
    run = intel.last_run()
    src = intel.sources()
    ev = intel.events(300)
    ok = int(src["last_error"].isna().sum()) if not src.empty else 0
    render_kpi_strip([
        {"label": "Last run", "value": _d(run["finished"]) if run else "—",
         "subtext": f"{run['detail'].get('watched', 0)} bonds watched" if run else "", "color_class": "info"},
        {"label": "Sources read", "value": f"{ok} of {len(src)}",
         "subtext": "all answered" if ok == len(src) else "see below",
         "color_class": "success" if ok == len(src) else "warning"},
        {"label": "Changes logged", "value": str(len(ev)),
         "subtext": f"{int((ev['kind'] == 'rating').sum())} rating moves" if len(ev) else "none yet",
         "color_class": "neutral"},
    ], key="intel-kpis")
    if ev.empty:
        render_note("Nothing has changed since the collector started watching. Rating moves, agency actions on a "
                    "held issuer and NSDL default flags appear here the morning after they are published.")
    else:
        t = ev.assign(seen=[_d(x) for x in ev["seen"]], kind=[_KIND.get(k, k) for k in ev["kind"]])
        render_table_panel(t[["seen", "kind", "issuer", "isin", "detail", "source"]], "intel-events",
                           "Change feed", context=plural(len(t), "entry", "entries"), label_col="issuer",
                           col_labels={"seen": "Seen", "kind": "Kind", "issuer": "Issuer", "isin": "ISIN",
                                       "detail": "What", "source": "Source"})
    if not src.empty:
        s = src.assign(state=["OK" if pd.isna(e) else "Failed" for e in src["last_error"]],
                       last_ok=[_d(x) for x in src["last_ok"]], last_try=[_d(x) for x in src["last_try"]],
                       last_error=src["last_error"].fillna(""))
        render_table_panel(s[["source", "state", "last_ok", "last_try", "last_error"]], "intel-sources",
                           "Sources", context="each source's last good read", label_col="source",
                           col_labels={"source": "Source", "state": "Last run", "last_ok": "Last good read",
                                       "last_try": "Last tried", "last_error": "Error"})
    render_note("Sources: SMEST bond pages (every agency's rating and date, prices), NSDL's debt list (terms, "
                "default flag, recorded ratings), GoldenPi (price, rating), CRISIL's rating actions, ICRA's company "
                "pages, Infomerics' press releases. Each daily feed is re-read ten days back, so a late filing is "
                "still caught.")


# ── Ratings ──────────────────────────────────────────────────────────────────
def render_ratings_page() -> None:
    render_section_header("Ratings", "Each bond's rating today: per agency the newest wins, a withdrawn agency drops "
                          "out, and the lowest agency counts. This is the rating every page of the book uses.",
                          icon="shield", accent="violet")
    if _no_intel():
        return
    df, _ = load_book()
    if df is None or df.empty:
        return
    t = intel.rating_table(df)
    live = int(t["live"].notna().sum())
    diff = int(t["differs"].sum())
    over = int((t["basis"] == "Override").sum())
    newer = int((t["newer_action"] != "").sum())
    render_kpi_strip([
        {"label": "Rated from sources", "value": f"{live} of {len(t)}", "subtext": "bonds with a live rating",
         "color_class": "info"},
        {"label": "Differ from entered", "value": str(diff), "subtext": "live rating ≠ the ledger's",
         "color_class": "warning" if diff else "success"},
        {"label": "Agency action newer", "value": str(newer), "subtext": "published after the rating on file",
         "color_class": "warning" if newer else "success"},
        {"label": "Overrides", "value": str(over), "subtext": "fixed by hand", "color_class": "neutral"},
    ], key="rating-kpis")
    view = t.assign(rated_on=[_d(x) for x in t["rated_on"]], since=[_d(x) for x in t["since"]],
                    differs=["Yes" if x else "" for x in t["differs"]])
    cols = ["issuer", "isin", "in_use", "basis", "live", "outlook", "agency", "rated_on", "since", "entered",
            "differs", "agencies", "withdrawn", "newer_action"]
    render_table_panel(view[cols], "rating-table", "Ratings in use", label_col="issuer",
                       context=f"{plural(len(view), 'bond')} · differences first",
                       col_labels={"issuer": "Issuer", "isin": "ISIN", "in_use": "In use", "basis": "Basis",
                                   "live": "Live", "outlook": "Outlook", "agency": "Lowest agency",
                                   "rated_on": "Rated on", "since": "Since", "entered": "Entered",
                                   "differs": "Differs", "agencies": "Every agency", "withdrawn": "Withdrawn",
                                   "newer_action": "Newer agency action"})
    _override_form(t)


def _override_form(t: pd.DataFrame) -> None:
    render_section_header("Override", "Fix a bond's rating by hand when you know better than the sources (for "
                          "example a rating action not yet on any page). Clear it to go back to the live rating.",
                          icon="scale")
    ov = rating_overrides()
    labels = {f"{r.issuer} · {r.isin}": r.bond_id for r in t.itertuples()}
    with st.form("rating-override"):
        pick = st.selectbox("Bond", list(labels))
        bid = labels[pick]
        cur = ov.get(bid)
        grade = st.selectbox("Rating", ["(live rating)"] + list(CREDIT_RATINGS),
                             index=(list(CREDIT_RATINGS).index(cur["grade"]) + 1)
                             if cur and cur["grade"] in CREDIT_RATINGS else 0)
        note = st.text_input("Why", value=(cur or {}).get("note") or "")
        if st.form_submit_button("Save", type="primary"):
            g = None if grade == "(live rating)" else grade
            if g and not note.strip():
                form_error("Say why the rating is fixed by hand, so the override can be reviewed later.")
                st.stop()
            try:
                with closing(_connect()) as conn, conn:
                    set_rating_override(conn.cursor(), bid, g, note.strip() or None)
            except sqlite3.Error as e:
                form_error(f"Not saved: {e}")
                logger.error(f"rating override failed: {e}")
                st.stop()
            set_notification(f"Rating for **{pick}** " + (f"fixed at {g}." if g else "back to the live rating."),
                             "success")
            st.rerun()


# ── Terms Check ──────────────────────────────────────────────────────────────
def render_terms_page() -> None:
    render_section_header("Terms Check", "The ledger's terms for each bond against NSDL's record of the ISIN: "
                          "coupon, maturity, interest frequency, put and call options, and the defaulted flag.",
                          icon="crosshair", accent="amber")
    if _no_intel():
        return
    secs = db_query("SELECT s.bond_id, s.issuer, s.isin, s.coupon_rate, s.maturity_date, s.frequency, "
                    "m.call_date, m.put_date FROM securities s LEFT JOIN security_metadata m USING (bond_id) "
                    "WHERE s.maturity_date >= ?", (date.today().isoformat(),))
    chk = intel.terms_check(secs)
    ins = intel.instruments()
    found = int(secs["isin"].isin(ins["isin"]).sum()) if not ins.empty else 0
    render_kpi_strip([
        {"label": "Found at NSDL", "value": f"{found} of {len(secs)}", "subtext": "live securities",
         "color_class": "info"},
        {"label": "Differences", "value": str(len(chk)), "subtext": "to review",
         "color_class": "warning" if len(chk) else "success"},
        {"label": "NSDL file", "value": _d(ins["file_date"].max()) if not ins.empty else "—",
         "subtext": "checked every run; imported when new", "color_class": "neutral"},
    ], key="terms-kpis")
    if chk.empty:
        render_note("Every live security agrees with NSDL's record.")
        return
    render_table_panel(chk, "terms-check", "Differences", label_col="issuer", context=plural(len(chk), "difference"),
                       col_labels={"issuer": "Issuer", "isin": "ISIN", "field": "Field", "ledger": "Ledger",
                                   "nsdl": "NSDL", "file": "NSDL file"})
    render_note("A difference is for review, never applied by itself: correct the ledger under Edit Security when "
                "NSDL is right. NSDL's put and call column lists every option date the issuer filed.")


# ── Market Value ─────────────────────────────────────────────────────────────
def render_value_page() -> None:
    render_section_header("Market Value", "What the positions would fetch at the newest price a platform shows "
                          "(SMEST or GoldenPi), against what they cost. Prices are per cent of face, clean.",
                          icon="trending", accent="emerald")
    if _no_intel():
        return
    df, _ = load_book()
    if df is None or df.empty:
        return
    acct = account_filter(df, "value-account")
    d = df if acct == "All" else df[df["account"] == acct]
    try:
        max_age = int(setting("price_max_age_days", str(intel.PRICE_MAX_AGE_DAYS)) or intel.PRICE_MAX_AGE_DAYS)
    except ValueError:
        max_age = intel.PRICE_MAX_AGE_DAYS
    priced, unpriced = intel.market_value(d, max_age=max_age)
    mv = priced["market_value"].sum() if len(priced) else 0.0
    cost = priced["cost_basis"].sum() if len(priced) else 0.0
    render_kpi_strip([
        {"label": "Market value", "value": fmt_inr(mv), "subtext": f"{plural(len(priced), 'position')} priced",
         "color_class": "info"},
        {"label": "Cost of those", "value": fmt_inr(cost), "subtext": "cost basis", "color_class": "neutral"},
        {"label": "Unrealized", "value": fmt_inr(mv - cost), "subtext": "before accrued interest",
         "color_class": "success" if mv >= cost else "danger"},
        {"label": "Not priced", "value": str(len(unpriced)), "subtext": f"no price in {max_age} days",
         "color_class": "warning" if len(unpriced) else "success"},
    ], key="value-kpis")
    if len(priced):
        v = priced.assign(as_of=[_d(x) for x in priced["as_of"]])
        render_table_panel(v[["issuer", "isin", "account", "face", "price", "ytm", "as_of", "source", "market_value",
                              "cost_basis", "unrealized", "accrued_interest"]], "market-value", "Priced positions",
                           label_col="issuer", context=f"{scope_of(acct)} · {plural(len(v), 'position')}",
                           col_labels={"issuer": "Issuer", "isin": "ISIN", "account": "Acct", "face": "Face",
                                       "price": "Price %", "ytm": "Yield %", "as_of": "As of", "source": "Source",
                                       "market_value": "Market value", "cost_basis": "Cost", "unrealized": "Unrealized",
                                       "accrued_interest": "Accrued"},
                           col_format={"face": fmt_inr, "market_value": fmt_inr, "cost_basis": fmt_inr,
                                       "unrealized": fmt_inr, "accrued_interest": fmt_inr},
                           sign_color_cols={"unrealized"},
                           footer=f"Market value {fmt_inr(mv)} against cost {fmt_inr(cost)}: unrealized "
                                  f"{fmt_inr(mv - cost)}, before accrued interest of "
                                  f"{fmt_inr(priced['accrued_interest'].sum())}.")
    if len(unpriced):
        u = unpriced.assign(last_priced=[_d(x) for x in unpriced["last_priced"]])
        render_table_panel(u[["issuer", "isin", "account", "face", "cost_basis", "last_price", "last_priced"]],
                           "unpriced", "Not priced", label_col="issuer",
                           context=f"no platform price in the last {max_age} days",
                           col_labels={"issuer": "Issuer", "isin": "ISIN", "account": "Acct", "face": "Face",
                                       "cost_basis": "Cost", "last_price": "Last price %", "last_priced": "Last priced"},
                           col_format={"face": fmt_inr, "cost_basis": fmt_inr})
    render_note("A platform's price is its offer price to buy, which is above what a sale would fetch; read the value "
                "as an indication, not a bid. Nothing here changes the ledger or its yields.")
