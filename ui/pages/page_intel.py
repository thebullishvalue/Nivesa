"""
Nivesa — Intelligence: what the public sources say about the book (3.10.0).

Four pages, each reading ``intel.db`` through ``core.intel`` (written on a schedule by ``intel.run`` from
SMEST, NSDL, GoldenPi, CRISIL, ICRA and Infomerics; the app never writes it):

    Watch List     what needs watching now (book and sources), the change feed, and each source's
                   last good read, so a stale source is visible
    Ratings        every bond's live rating (per agency the newest wins, the lowest agency counts), its
                   agencies, since when, what the ledger entered, and a hand override when one is needed
    Terms Check    the ledger's terms against NSDL's record, its interest day against SMEST's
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
from core.formatting import fmt_inr, fmt_inr_short, fmt_points, fmt_price
from ui.book import load_book
from ui.pages._forms import form_foot, form_panel, render_no_positions
from ui.components import esc, render_empty_state, render_kpi_strip, render_section_header
from ui.components import render_sub_header
from ui.components import render_table_panel
from ui.notices import database_said, form_error, set_notification
from ui.pages._analytics import account_filter, plural, scope_of


def _no_intel(title: str = "", icon: str = "chart", accent: str = "") -> bool:
    if intel.available():
        return False
    if title:
        render_section_header(title, icon=icon, accent=accent)
    from ui.pages._forms import render_no_intel
    render_no_intel(title.split(" — ")[0] if title else "Intelligence")
    return True


def _d(s) -> str:
    if not s:
        return "—"
    try:
        return datetime.fromisoformat(str(s)[:19]).strftime("%d %b %Y")
    except ValueError:
        return str(s)


# ── Watch List ───────────────────────────────────────────────────────────────
_KIND = {"rating": "Rating", "action": "Agency action", "default": "Default flag", "issuer": "Issuer report"}


_WATCH_COLS = (
    ("issuer", "Issuer", None), ("isin", "ISIN", None), ("why", "Why", None),     # which bond, and the reason
    ("Cost", "Cost", fmt_inr), ("accounts", "Held in", None), ("rating", "Rating", None),
    ("maturity", "Maturity", lambda v: f"{v:%d %b %Y}"),
)


def render_watch_page() -> None:
    """Watch · Watch List — what needs attention now, then what changed, then whether the sources answered."""
    from core.views import WATCH_COUPON_DAYS, WATCH_OVERDUE_DAYS, watch_list
    title = "Watch List — What Needs Attention?"
    df, _ = load_book()
    if df is None or df.empty:
        render_section_header(title, icon="alert-triangle", accent="rose")
        render_no_positions("Watch")
        return
    w = watch_list(df)
    has = intel.available()
    run = intel.last_run() if has else None
    src = intel.sources() if has else pd.DataFrame()
    ev = intel.events(300) if has else pd.DataFrame()
    logged = intel.event_counts() if has else {}      # 4.13.6: the card had counted the 300 the table shows
    ok = int(src["last_error"].isna().sum()) if not src.empty else 0
    opts = intel.options_ahead(df, intel.OPTION_NOTICE_DAYS) if has else pd.DataFrame()
    if len(w):
        top = w.iloc[0]
        answer = (f"{plural(len(w), 'bond')} to watch, {fmt_inr_short(w['Cost'].sum())} of cost; the heaviest is "
                  f"{top['issuer']} ({fmt_inr_short(top['Cost'])}): {top['why'].split(';')[0]}.")
    else:
        answer = "Nothing to watch: no bond meets any watch reason today."
    if has and len(src) and ok < len(src):
        answer += f" {len(src) - ok} of {len(src)} sources failed on the last run."
    render_section_header(title, answer, icon="alert-triangle", accent="rose")
    render_kpi_strip([
        {"label": "To watch", "value": str(len(w)),
         "subtext": f"{fmt_inr_short(w['Cost'].sum())} of cost" if len(w) else "nothing flagged",
         "color_class": "warning" if len(w) else "success"},
        {"label": "Calls and puts near", "value": str(len(opts)),
         "subtext": f"date or notice in {intel.OPTION_NOTICE_DAYS} days; see Maturity", "color_class": "warning" if len(opts) else "neutral"},
        {"label": "Changes logged", "value": f"{sum(logged.values()):,}",
         "subtext": plural(logged.get("rating", 0), "rating move") if logged else "nothing yet",
         "color_class": "neutral"},
        {"label": "Sources read", "value": f"{ok} of {len(src)}" if len(src) else "—",
         "subtext": f"last run {_d(run['finished'])}" if run else "no collector run yet",
         "color_class": "success" if len(src) and ok == len(src) else "warning"},
    ], key="watch-kpis")
    render_section_header("Bond by Bond", "Each bond held that meets a watch reason, heaviest first, with every "
                          "reason it meets.", icon="list", accent="rose")
    why = (f"From the book: a rating of BB+ or lower; an adverse rating status entered with the rating; a "
           f"repayment more than {WATCH_OVERDUE_DAYS} days past its date with nothing recorded; a coupon not "
           f"confirmed {WATCH_COUPON_DAYS} days after its date, or marked as not received; a rating fixed by hand "
           f"that an agency has since changed. From the sources: an NSDL default flag, a "
           f"negative outlook or rating watch, an agency's withdrawal, a held issuer failing the policy's issuer "
           f"checks, a call or put whose date or notice falls within {intel.OPTION_NOTICE_DAYS} days.")
    if w.empty:
        render_empty_state("Nothing to watch", "No bond held meets a watch reason. " + esc(why), eyebrow="Watch List")
    else:
        render_table_panel(w[[c for c, _h, _f in _WATCH_COLS]], "watch-list", label_col="issuer",
                           context=f"WATCH LIST · {plural(len(w), 'bond')} · heaviest first",
                           col_labels={c: h for c, h, _f in _WATCH_COLS},
                           col_format={c: f for c, _h, f in _WATCH_COLS if f is not None}, footer=esc(why))
    if not has:
        return
    if len(ev):
        latest = _d(ev["seen"].max())
        n_log = sum(logged.values())
        # Every kind logged is counted (the issuer-report kind had been left out), each with its own plural.
        kinds = ", ".join(plural(logged[k], w) for k, w in
                          (("rating", "rating move"), ("action", "agency action"), ("default", "default flag"),
                           ("issuer", "issuer report change")) if logged.get(k))
        render_section_header("What Changed", f"{plural(n_log, 'change')} logged, the newest on {latest}"
                              + (f": {kinds}." if kinds else "."), icon="activity")
        t = ev.assign(seen=[_d(x) for x in ev["seen"]], kind=[_KIND.get(k, k) for k in ev["kind"]])
        render_table_panel(t[["seen", "issuer", "isin", "detail", "kind", "source"]], "intel-events",
                           context="CHANGE LOG · " + (f"newest {len(t):,} of {n_log:,} entries" if n_log > len(t)
                                                      else f"{plural(len(t), 'entry', 'entries')} · newest first"),
                           label_col="issuer",
                           col_labels={"seen": "Seen", "kind": "Kind", "issuer": "Issuer", "isin": "ISIN",
                                       "detail": "What", "source": "Source"})
    if not src.empty:
        render_section_header("Sources", (f"All {len(src)} sources answered on the last run." if ok == len(src)
                                          else f"{len(src) - ok} of {len(src)} sources failed on the last run; "
                                               "what they hold is as of their last good read."), icon="database")
        s = src.assign(state=["OK" if pd.isna(e) else "Failed" for e in src["last_error"]],
                       last_ok=[_d(x) for x in src["last_ok"]], last_try=[_d(x) for x in src["last_try"]],
                       last_error=src["last_error"].fillna("—"))
        render_table_panel(s[["source", "state", "last_ok", "last_try", "last_error"]], "intel-sources",
                           context=f"SOURCES · {plural(len(s), 'source')} · each one's last good read",
                           label_col="source",
                           col_labels={"source": "Source", "state": "Last run", "last_ok": "Last good read",
                                       "last_try": "Last tried", "last_error": "Error"},
                           footer=esc("SMEST (every agency's rating and date, prices, offers, issuer reports), NSDL's debt "
                                      "list (terms, default flag, recorded ratings, put and call dates), GoldenPi (price, "
                                      "rating), CRISIL's rating actions, ICRA's company pages, Infomerics' press releases. "
                                      "Each daily feed is re-read ten days back, so a late filing is still caught."))


# ── Ratings ──────────────────────────────────────────────────────────────────
def render_ratings_page() -> None:
    title = "Ratings — What Is Each Bond Rated Today?"
    if _no_intel(title, "shield", "violet"):
        return
    df, _ = load_book()
    if df is None or df.empty:
        render_section_header(title, icon="shield", accent="violet")
        render_no_positions("Ratings")
        return
    t = intel.rating_table(df)
    live = int(t["live"].notna().sum())
    diff = int(t["differs"].sum())
    over = int((t["basis"] == "Override").sum())
    old = intel.outdated_overrides(t)
    if old:                                       # 4.2.0: first, whatever their issuer is called
        t = t.assign(_o=~t["bond_id"].isin(set(old))).sort_values("_o", kind="stable").drop(columns="_o").reset_index(drop=True)
    newer = int((t["newer_action"] != "").sum())
    wd = int((t["withdrawn"] != "").sum())
    render_section_header(title, f"{live} of {plural(len(t), 'bond')} {'carries' if live == 1 else 'carry'} a live rating from the sources; "
                          f"{diff} {'differs' if diff == 1 else 'differ'} from the rating entered with the bond, {newer} {'has' if newer == 1 else 'have'} an "
                          f"agency action newer than the rating on file and {wd} an agency's withdrawal. "
                          + (f"{len(old)} fixed by hand {'has' if len(old) == 1 else 'have'} since been rated differently by an "
                             "agency: see Notes. " if old else "") + "This is the rating every page "
                          "of the book uses.", icon="shield", accent="violet")
    render_kpi_strip([
        {"label": "Rated from sources", "value": f"{live} of {len(t)}", "subtext": "bonds with a live rating",
         "color_class": "info"},
        {"label": "Differ from entered", "value": str(diff), "subtext": "live rating is not the one entered",
         "color_class": "warning" if diff else "success"},
        {"label": "Newer agency action", "value": str(newer), "subtext": "published after the rating on file",
         "color_class": "warning" if newer else "success"},
        {"label": "Fixed by hand", "value": str(over), "subtext": f"{len(old)} older than the agency's rating" if old
         else "rating set below, over the agencies'", "color_class": "warning" if old else "neutral"},
    ], key="rating-kpis")
    render_section_header("Bond by Bond", "The rating in use and where it comes from, what was entered, and every "
                          "agency's rating with its date; differences first.", icon="list", accent="violet")
    notes = [" · ".join(x for x in (f"withdrawn: {w}" if w else "", f"newer action: {n}" if n else "",
                                    old.get(b, "")) if x)
             for w, n, b in zip(t["withdrawn"], t["newer_action"], t["bond_id"])]
    view = t.assign(rated_on=[_d(x) for x in t["rated_on"]], differs=["Yes" if x else "No" for x in t["differs"]],
                    source=[("Override" if b == "Override" else (a or "Entered")) for b, a in zip(t["basis"], t["agency"])],
                    notes=notes)
    cols = ["issuer", "isin", "in_use", "source", "outlook", "rated_on", "entered", "differs", "agencies", "notes"]
    render_table_panel(view[cols], "rating-table", label_col="issuer",
                       context=f"RATINGS · {plural(len(view), 'bond')} · differences first",
                       col_labels={"issuer": "Issuer", "isin": "ISIN", "in_use": "Rating in use", "source": "Agency",
                                   "outlook": "Outlook", "rated_on": "Rated on", "entered": "Rating entered",
                                   "differs": "Differs", "agencies": "Every agency", "notes": "Notes"},
                       footer="Per agency the newest rating wins; an agency that withdrew drops out; the lowest agency "
                              "counts. Agency names the one whose rating is in use. A rating fixed by hand below wins "
                              "over all of them.")
    _override_form(t)


def _override_form(t: pd.DataFrame) -> None:
    render_section_header("Override", "Fix a bond's rating by hand when you know better than the sources (for "
                          "example a rating action not yet on any page). Clear it to go back to the live rating.",
                          icon="scale")
    ov = rating_overrides()
    labels = {f"{r.issuer} — {r.isin}": r.bond_id for r in t.itertuples()}
    # 3.15.7: the bond is chosen outside the form, so the fields show ITS override (they had shown the first
    # bond's, and saving "(live rating)" could clear an override that was never on screen).
    with st.container(key="filterbar-ovr"):
        pick = st.selectbox("Select Security", list(labels), key="ovr-bond", index=None, placeholder="Choose…",
                            help="Every bond held. Those whose rating differs from the one entered come first.")
    if not pick:                                    # 4.0.3: no bond is chosen for you, as on the edit pages
        return
    bid = labels[pick]
    cur = ov.get(bid)
    with form_panel("override", f"Override · {pick}"), st.form(f"rating-override-{bid}"):
        grade = st.selectbox("Rating", ["(live rating)"] + list(CREDIT_RATINGS), key=f"ovr-grade-{bid}",
                             index=(list(CREDIT_RATINGS).index(cur["grade"]) + 1)
                             if cur and cur["grade"] in CREDIT_RATINGS else 0,
                             help="Choose a grade to fix it by hand on every page. “(live rating)” removes it, and the agencies' rating applies again.")
        note = st.text_input("Why", value=(cur or {}).get("note") or "", key=f"ovr-why-{bid}",
                             help="Needed when you fix a grade: where you read it, so it can be checked later.")
        with form_foot("override"):
            go = st.form_submit_button("Save", type="primary")
        if go:
            g = None if grade == "(live rating)" else grade
            if g and not note.strip():
                form_error("Say why the rating is fixed by hand, so the override can be reviewed later.")
                st.stop()
            try:
                with closing(_connect()) as conn, conn:
                    set_rating_override(conn.cursor(), bid, g, note.strip() or None)
            except sqlite3.Error as e:
                form_error(database_said(e))
                logger.error(f"rating override failed: {e}")
                st.stop()
            set_notification(f"Rating for **{pick}** " + (f"fixed at {g}." if g else "back to the live rating."),
                             "success", "rating override" if g else "rating override cleared")
            st.rerun()


# ── Terms Check ──────────────────────────────────────────────────────────────
def render_terms_page() -> None:
    title = "Terms Check — Does the Ledger Match the Sources?"
    if _no_intel(title, "crosshair", "amber"):
        return
    secs = db_query("SELECT s.bond_id, s.issuer, s.isin, s.coupon_rate, s.maturity_date, s.frequency, "
                    "m.call_date, m.put_date FROM securities s LEFT JOIN security_metadata m USING (bond_id) "
                    "WHERE s.maturity_date >= ?", (date.today().isoformat(),))
    chk = intel.terms_check(secs)
    days = intel.interest_day_check(secs)       # 3.15.7: the interest day, against SMEST's next interest date
    if len(days):
        chk = pd.concat([chk, days], ignore_index=True)
    ins = intel.instruments()
    found = int(secs["isin"].isin(ins["isin"]).sum()) if not ins.empty else 0
    bonds = chk["isin"].nunique() if len(chk) else 0
    render_section_header(title, (f"{found} of {len(secs)} live securities are on NSDL's record; "
                                  + (f"{plural(len(chk), 'difference')} on {plural(bonds, 'bond')} to review."
                                     if len(chk) else "every one agrees with it, and with SMEST's interest dates.")),
                          icon="crosshair", accent="amber")
    render_kpi_strip([
        {"label": "Found at NSDL", "value": f"{found} of {len(secs)}", "subtext": "live securities",
         "color_class": "info"},
        {"label": "Differences", "value": str(len(chk)), "subtext": f"on {plural(bonds, 'bond')}",
         "color_class": "warning" if len(chk) else "success"},
        {"label": "NSDL file", "value": _d(ins["file_date"].max()) if not ins.empty else "—",
         "subtext": "checked every run; imported when new", "color_class": "neutral"},
    ], key="terms-kpis")
    if chk.empty:
        return          # the heading has said that every one agrees
    render_section_header("Differences", "Coupon, maturity, interest frequency and the defaulted flag against NSDL; "
                          "the day interest is paid against SMEST's next interest date.", icon="list", accent="amber")
    render_table_panel(chk.assign(file=[_d(x) for x in chk["file"]]), "terms-check", label_col="issuer",
                       context=f"TERMS CHECK · {plural(len(chk), 'difference')}",
                       col_labels={"issuer": "Issuer", "isin": "ISIN", "field": "Field", "ledger": "Ledger",
                                   "nsdl": "Source says", "source": "Source",
                                   "file": "As of"},
                       footer=esc("A difference is for review, never applied by itself: correct the ledger under Records · "
                                  "Edit Security when the source is right (it shows SMEST's terms beside NSDL's); the "
                                  "interest day is under Payment terms there. Put and call dates are listed on Maturity "
                                  "under Options Ahead."))


# ── Market Value ─────────────────────────────────────────────────────────────
def render_value_page() -> None:
    title = "Market Value — What Would the Book Fetch?"
    if _no_intel(title, "trending", "emerald"):
        return
    df, _ = load_book()
    if df is None or df.empty:
        render_section_header(title, icon="trending", accent="emerald")
        render_no_positions("Market Value")
        return
    try:
        max_age = int(setting("price_max_age_days", str(intel.PRICE_MAX_AGE_DAYS)) or intel.PRICE_MAX_AGE_DAYS)
    except ValueError:
        max_age = intel.PRICE_MAX_AGE_DAYS
    priced, unpriced = intel.market_value(df, max_age=max_age)          # the cards: the whole book
    mv = priced["market_value"].sum() if len(priced) else 0.0
    cost = priced["cost_basis"].sum() if len(priced) else 0.0
    render_section_header(title, f"At the newest platform price, the {plural(len(priced), 'position')} priced would "
                          f"fetch {fmt_inr_short(mv)} against {fmt_inr_short(cost)} of cost, "
                          f"{'a gain' if mv >= cost else 'a loss'} of {fmt_inr_short(abs(mv - cost))} before accrued "
                          f"interest; {plural(len(unpriced), 'position')} had no price in {max_age} days.",
                          icon="trending", accent="emerald")
    render_kpi_strip([
        {"label": "Market value", "value": fmt_inr_short(mv), "subtext": f"{plural(len(priced), 'position')} priced",
         "color_class": "info"},
        {"label": "Cost of those priced", "value": fmt_inr_short(cost), "subtext": "the same positions", "color_class": "neutral"},
        {"label": "Unrealized gain", "value": fmt_inr_short(mv - cost), "subtext": "before accrued interest",
         "color_class": "success" if mv >= cost else "danger"},
        {"label": "Not priced", "value": str(len(unpriced)), "subtext": f"no price in {max_age} days",
         "color_class": "warning" if len(unpriced) else "success"},
    ], key="value-kpis")
    render_section_header("Position by Position", "Each position priced, at the clean price per 100 of face and "
                          "the yield the platform quotes, largest value first.", icon="list", accent="emerald")
    acct = account_filter(df, "value-account", help="Whose bonds the tables below show; the cards above count every account.")
    if acct != "All":
        priced, unpriced = intel.market_value(df[df["account"] == acct], max_age=max_age)
    old = int(priced["source"].str.endswith("out of stock").sum()) if len(priced) else 0
    caveat = ((f"{plural(old, 'position')} marked out of stock: the platform shows its last price, of a day it does not "
               "give. " if old else "") + "A platform's price is its offer price to buy, which is above what a sale would fetch; read the value as an "
              "indication, not a bid. Nothing here changes the ledger or its yields.")
    if len(priced):
        v = priced.assign(as_of=[_d(x) for x in priced["as_of"]]).sort_values("market_value", ascending=False).reset_index(drop=True)
        render_table_panel(v[["issuer", "isin", "account", "market_value", "cost_basis", "unrealized", "price", "as_of",
                              "ytm", "accrued_interest", "face", "source"]], "market-value",
                           label_col="issuer",
                           context=f"{scope_of(acct)} · {plural(len(v), 'position')} priced · largest value first",
                           col_labels={"issuer": "Issuer", "isin": "ISIN", "account": "Account", "face": "Face",
                                       "price": "Price per 100", "ytm": "Yield to maturity", "as_of": "As of", "source": "Source",
                                       "market_value": "Market value", "cost_basis": "Cost", "unrealized": "Unrealized gain",
                                       "accrued_interest": "Accrued interest"},
                           col_format={"face": fmt_inr, "market_value": fmt_inr, "cost_basis": fmt_inr,
                                       "unrealized": fmt_inr, "accrued_interest": fmt_inr, "price": fmt_price,
                                       "ytm": fmt_points},
                           sign_color_cols={"unrealized"},
                           footer=f"In this view: market value {fmt_inr(v['market_value'].sum())} against cost "
                                  f"{fmt_inr(v['cost_basis'].sum())}, unrealized {fmt_inr(v['unrealized'].sum())}, "
                                  f"before accrued interest of {fmt_inr(v['accrued_interest'].sum())}. " + esc(caveat))
    if len(unpriced):
        render_sub_header("Not priced")
        u = unpriced.assign(last_priced=[_d(x) for x in unpriced["last_priced"]])
        render_table_panel(u[["issuer", "isin", "account", "last_price", "last_priced", "cost_basis", "face"]],
                           "unpriced", label_col="issuer",
                           context=f"{scope_of(acct)} · {plural(len(u), 'position')} · no platform price in the last "
                                   f"{max_age} days",
                           col_labels={"issuer": "Issuer", "isin": "ISIN", "account": "Account", "face": "Face",
                                       "cost_basis": "Cost", "last_price": "Last price per 100", "last_priced": "Last priced"},
                           col_format={"face": fmt_inr, "cost_basis": fmt_inr, "last_price": fmt_price})
