"""
Nivesa — Analytics · Bond (4.0.0): everything the system knows about one bond, on one page.

Who holds it and at what cost, what it is rated, what it has paid and will pay, every entry made on it, what
needs watching, and the links to act on it. Every figure comes from the function the page for that figure uses
(positions engine, projection, ratings, watch reasons), read here for one ISIN, so the two cannot disagree.

``render_finder`` is the box at the top of the rail that opens this page from anywhere.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from core import intel
from core.db import db_query
from core.formatting import fmt_inr, fmt_inr_short, fmt_pct, fmt_price
from core.schedule import coupon_days, schedule_frame
from core.views import cashflow_totals, positions_table, watch_list
from ui import nav
from ui.book import coming_cashflows, load_book, paid_cashflows
from ui.components import render_kpi_strip, render_notice_rail, render_section_header, render_table_panel
from ui.pages._analytics import plural
from ui.pages._forms import render_no_securities, render_terms, security_terms
from ui.pages._schedule import INTEREST_DAYS

_TITLE = "Bond — What Do We Know About This One?"


@st.cache_data(show_spinner=False, max_entries=4)
def _names(sig: tuple) -> "dict[str, str]":  # noqa: ARG001 — the cache key
    """``label → ISIN`` of every bond in the master: those held first, then the rest, each by issuer."""
    secs = db_query("SELECT isin, issuer, coupon_rate, maturity_date FROM securities")
    if secs.empty:
        return {}
    df, _t = load_book()
    held = set(df["isin"]) if len(df) else set()
    secs = secs.assign(o=[i not in held for i in secs["isin"]]).sort_values(["o", "issuer", "maturity_date"])
    return {f"{r.issuer} · {fmt_pct(r.coupon_rate)} · {pd.to_datetime(r.maturity_date):%b %Y} · {r.isin}"
            + (" · not held" if r.o else ""): r.isin for r in secs.itertuples()}


def bond_names() -> "dict[str, str]":
    from ui.book import _signature
    return _names(_signature())


def render_finder() -> None:
    """The rail's Find a bond: type a name or an ISIN, and its page opens."""
    names = bond_names()
    if not names:
        return
    n = int(st.session_state.get("find_n", 0))       # a new box after each use, so it is empty again
    with st.container(key="finder"):
        got = st.selectbox("Find a bond", list(names), index=None, placeholder="Find a bond…",
                           label_visibility="collapsed", key=f"find-{n}")
    if got:
        st.session_state["find_n"] = n + 1
        nav.open_page("bond", isin=names[got])


def _choose() -> "str | None":
    """The bond to show: handed over by another page, named in the address, or chosen here."""
    names = bond_names()
    labels = {v: k for k, v in names.items()}
    isin = nav.handed("bond").get("isin") or None
    if isin is None and "bond_pick" not in st.session_state:
        isin = st.query_params.get("isin")
    if isin in labels:
        st.session_state["bond_pick"] = labels[isin]
    elif st.session_state.get("bond_pick") not in names:
        st.session_state["bond_pick"] = None
    with st.container(key="filterbar"):
        got = st.selectbox("Bond", list(names), key="bond_pick", index=None, placeholder="A name or an ISIN…")
    if got is None:
        return None
    if st.query_params.get("isin") != names[got]:
        st.query_params["isin"] = names[got]
    return names[got]


def _rating(isin: str, si) -> str:
    r = intel.live_ratings().get(isin)
    if not r or not r.get("grade"):
        return str(si.get("credit_rating") or "Unrated")
    return " · ".join(x for x in (r["grade"], r.get("agency"), r.get("outlook")) if x)


def render_bond_page() -> None:
    if not bond_names():
        render_section_header(_TITLE, icon="database")
        render_no_securities("Bond")
        return
    isin = _choose()
    if isin is None:
        render_section_header(_TITLE, "Choose a bond above, or find one from the box at the top of the menu: who holds "
                              "it, its rating, what it pays and when, every entry made on it, and what to watch.",
                              icon="database")
        return
    si = db_query("SELECT s.*, m.issue_date, m.sector, m.notes, m.bond_type, m.day_count, m.listing, "
                  "COALESCE(m.credit_rating, 'Unrated') AS credit_rating FROM securities s "
                  "LEFT JOIN security_metadata m ON s.bond_id = m.bond_id WHERE s.isin=?", (isin,)).iloc[0]
    df, _t = load_book()
    held = df[df["isin"] == isin] if len(df) else df
    coming = coming_cashflows()[0]
    coming = coming[coming["isin"] == isin].sort_values("date") if len(coming) else coming
    paid = paid_cashflows()
    paid = paid[paid["isin"] == isin].sort_values("date") if len(paid) else paid

    render_section_header(f"{si['issuer']} — {isin}", _answer(si, held, coming), icon="database")
    day = coupon_days().get(si["bond_id"])
    terms = [(k, v) for k, v in security_terms(si, rating=False)]
    render_terms(terms + [("Rating", _rating(isin, si)),
                          ("Interest paid", INTEREST_DAYS[0 if day is None else 31 if day >= 31 else day]),
                          ("Sector", si.get("sector")), ("Type", si.get("bond_type"))])
    with st.container(key="bond-actions", horizontal=True, gap="small"):
        nav.go("record-transaction", "Record a transaction", key="bond-rec", isin=isin)
        nav.go("edit-security", "Correct its terms", key="bond-edit", isin=isin)

    if len(held):
        _held(isin, held, coming)
    _watch(isin, held)
    _money(coming, paid)
    _entries(si["bond_id"], isin)
    _sources(isin, si)


def _answer(si, held, coming) -> str:
    mat = f"{pd.to_datetime(si['maturity_date']):%d %b %Y}"
    if not len(held):
        return f"Not held today. Pays {fmt_pct(si['coupon_rate'])} and matures on {mat}."
    out = (f"{fmt_inr_short(held['position_face_value'].sum())} of face held by "
           f"{' and '.join([', '.join(held['account'].iloc[:-1]), held['account'].iloc[-1]]) if len(held) > 1 else held['account'].iloc[0]}"
           f", costing {fmt_inr_short(held['cost_basis'].sum())}.")
    if len(coming):
        d = coming.iloc[0]["date"]
        out += f" It pays next on {d:%d %b %Y}: {fmt_inr(coming[coming['date'] == d]['total'].sum())}."
    return out + f" It matures on {mat}."


def _held(isin: str, held, coming) -> None:
    cost = held["cost_basis"].sum()
    ys = held[held["yield_to_cost"] > 0]
    ytc = (ys["yield_to_cost"] * ys["cost_basis"]).sum() / ys["cost_basis"].sum() if len(ys) else 0.0
    cpn, prin, tot = cashflow_totals(coming) if len(coming) else (0.0, 0.0, 0.0)
    cards = [
        {"label": "Face held", "value": fmt_inr_short(held["position_face_value"].sum()),
         "subtext": f"{int(held['current_units'].sum()):,} bonds · {plural(len(held), 'account')}", "color_class": "neutral"},
        {"label": "Yield to cost", "value": fmt_pct(ytc) if ytc > 0 else "—",
         "subtext": f"cost {fmt_inr_short(cost)}", "color_class": "accent"},
        {"label": "Still to come", "value": fmt_inr_short(tot),
         "subtext": f"{fmt_inr_short(cpn)} interest · {fmt_inr_short(prin)} principal", "color_class": "success"},
    ]
    priced, _un = intel.market_value(held) if intel.available() else (pd.DataFrame(), None)
    if len(priced):
        gain = priced["unrealized"].sum()
        cards.append({"label": "Would fetch", "value": fmt_inr_short(priced["market_value"].sum()),
                      "subtext": f"{fmt_price(priced.iloc[0]['price'])} on {pd.to_datetime(priced.iloc[0]['as_of']):%d %b %Y} · "
                                 f"{'+' if gain >= 0 else '−'}{fmt_inr_short(abs(gain))}",
                      "color_class": "info"})
    render_kpi_strip(cards, max_cols=4, key="bond-kpis")
    view = positions_table(held)[["account", "current_units", "position_face_value", "cost_basis", "avg_buy_price",
                                  "yield_to_cost", "accrued_interest", "principal_repaid"]].reset_index(drop=True)
    render_table_panel(view, "bond-holders", context=f"HELD BY · {plural(len(view), 'account')}", label_col="account",
                       col_labels={"account": "Account", "current_units": "Bonds", "position_face_value": "Face",
                                   "cost_basis": "Cost", "avg_buy_price": "Average price",
                                   "yield_to_cost": "Yield to cost", "accrued_interest": "Accrued",
                                   "principal_repaid": "Repaid so far"},
                       col_format={"current_units": lambda v: f"{int(v):,}", "position_face_value": fmt_inr,
                                   "cost_basis": fmt_inr, "avg_buy_price": fmt_inr,
                                   "yield_to_cost": lambda v: fmt_pct(v) if v > 0 else "—",
                                   "accrued_interest": fmt_inr, "principal_repaid": fmt_inr})


def _watch(isin: str, held) -> None:
    """What needs watching on this bond, one reason a row; one line when nothing does."""
    if not len(held):
        return
    rows = []
    w = watch_list(held)
    why = [x.strip() for r in w.itertuples() for x in str(r.why).split(";") if x.strip()] if len(w) else []
    if why:
        rows.append({"kind": "warning", "title": "On the watch list", "body": "; ".join(why) + "."})
    if intel.available():
        o = intel.options_ahead(held, 3650)
        rows += [{"kind": "info", "title": f"{r.kind} {r.date:%d %b %Y}", "body": intel.option_note(r)}
                 for r in (o.itertuples() if len(o) else ())]
    render_section_header("What to Watch", f"{plural(len(rows), 'thing')} to know about this bond." if rows
                          else "Nothing on this bond needs watching today.", icon="alert-triangle",
                          accent="amber" if rows else "emerald")
    render_notice_rail(rows)


def _money(coming, paid) -> None:
    if not len(coming) and not len(paid):
        return
    got = float(paid["total"].sum()) if len(paid) else 0.0
    due = float(coming["total"].sum()) if len(coming) else 0.0
    render_section_header("Money In", f"{fmt_inr_short(got)} received so far and {fmt_inr_short(due)} still to come. "
                          "Scroll up for what was received.", icon="activity", accent="emerald")
    cols = ["date", "account", "type", "coupon", "principal", "total"]
    parts = [x[cols] for x in (paid, coming) if len(x)]
    words = {"Principal_Repayment": "Principal", "Coupon": "Interest"}
    render_table_panel(pd.concat(parts, ignore_index=True), "bond-money",
                       context=f"{plural(len(coming), 'payment')} to come · {len(paid)} received above",
                       past_rows=len(paid), today_label=f"Today · {date.today():%d %b %Y} · received above, due below",
                       label_col="date", max_height=360,
                       col_labels={"date": "Date", "account": "Account", "type": "Type", "coupon": "Interest",
                                   "principal": "Principal", "total": "Total"},
                       col_format={"coupon": lambda v: fmt_inr(v) if v > 0 else "—",
                                   "principal": lambda v: fmt_inr(v) if v > 0 else "—", "total": fmt_inr,
                                   "type": lambda v: words.get(v, str(v).replace("_", " "))})


def _entries(bond_id: str, isin: str) -> None:
    t = db_query("SELECT transaction_id, trade_date, account, transaction_type, units, price, amount, notes "
                 "FROM transactions WHERE bond_id=? ORDER BY trade_date DESC, rowid DESC", (bond_id,))
    if t.empty:
        render_section_header("Entries", "No transaction is recorded on this bond yet.", icon="list")
        return
    render_section_header("Entries", f"{plural(len(t), 'entry', 'entries')} in the ledger on this bond, newest first.",
                          icon="list")
    v = t.drop(columns=["transaction_id"])
    v["trade_date"] = pd.to_datetime(v["trade_date"])
    v["transaction_type"] = v["transaction_type"].str.replace("_", " ")
    v["notes"] = v["notes"].map(lambda s: s if isinstance(s, str) and s.strip() else "—")
    render_table_panel(v, "bond-entries", context=f"LEDGER · {plural(len(t), 'entry', 'entries')}", label_col="trade_date",
                       col_labels={"trade_date": "Date", "account": "Account", "transaction_type": "Type",
                                   "units": "Bonds", "price": "Per bond", "amount": "Amount", "notes": "Notes"},
                       col_format={"units": lambda x: f"{x:+,.0f}" if x else "—", "price": fmt_inr, "amount": fmt_inr})
    names = {f"{pd.to_datetime(r.trade_date):%d %b %Y} · {r.transaction_type.replace('_', ' ')} · {r.account} · "
             f"{fmt_inr(r.amount)} · {r.transaction_id[:4]}": r.transaction_id for r in t.itertuples()}
    with st.container(key="filterbar-bond-entry"):
        c1, c2 = st.columns([3, 1], gap="small", vertical_alignment="bottom")
        with c1:
            e = st.selectbox("Correct an entry", list(names), index=None, placeholder="Choose the entry…",
                             key=f"bond-entry-{isin}")
        with c2:
            if st.button("Open it", key="bond-entry-go", disabled=e is None, width="stretch"):
                nav.open_page("edit-transaction", transaction_id=names[e])


def _sources(isin: str, si) -> None:
    """The ledger's terms beside SMEST's and NSDL's, and the repayment schedule where there is one."""
    sched = schedule_frame(si["bond_id"])
    if len(sched):
        s = sched[["due_date", "principal_per_unit"]].copy()
        s["due_date"] = pd.to_datetime(s["due_date"])
        render_section_header("Repayment Schedule", f"The face comes back in {plural(len(s), 'instalment')}.",
                              icon="layers")
        render_table_panel(s.reset_index(drop=True), "bond-schedule", context=f"SCHEDULE · {plural(len(s), 'instalment')} · per bond",
                           max_height=300, label_col="due_date",
                           col_labels={"due_date": "Due", "principal_per_unit": "Principal per bond"},
                           col_format={"principal_per_unit": fmt_inr})
    if not intel.available():
        return
    t = intel.source_terms(si.to_dict())
    if len(t):
        n = int((t["check"].astype(str).str.strip() != "").sum())
        render_section_header("What the Sources Hold", "The ledger's terms beside SMEST's page and NSDL's record: "
                              + (f"{plural(n, 'difference')}." if n else "no difference."), icon="scale")
        render_table_panel(t, "bond-sources", context="LEDGER · SMEST · NSDL", label_col="field",
                           col_labels={"field": "Term", "ledger": "Ledger", "smest": "SMEST", "nsdl": "NSDL",
                                       "check": "Check"})
    h = intel.rating_history(isin)
    if len(h):
        h = h[["agency", "grade", "outlook", "rating_date", "source", "last_seen"]].copy()
        h["last_seen"] = h["last_seen"].str[:10]
        h = h.replace("", "—").fillna("—").sort_values("rating_date", ascending=False).reset_index(drop=True)
        render_section_header("Ratings", "Every rating each source has shown, newest first. The rating in use follows the "
                              "rule on the Ratings page: the newest from each agency, then the lowest.", icon="shield")
        render_table_panel(h, "bond-ratings", context=f"RATINGS · {plural(len(h), 'line')}", label_col="agency",
                           col_labels={"agency": "Agency", "grade": "Grade", "outlook": "Outlook",
                                       "rating_date": "Rated on", "source": "Seen on", "last_seen": "Last seen"})
