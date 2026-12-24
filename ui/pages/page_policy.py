"""
Nivesa — Policy (3.11.0): the investment policy (POLICY.md), run on the live book and today's SMEST market.

    Policy Monitor   the family and each account against every limit and target (§1, §3, §5), the purchase
                     floor, and the policy's numbers, editable
    Issuer Health    each held issuer's SMEST report — payment record, revenue and profit — and its §2 checks
    Candidates       today's monthly SMEST offers, each with every §2 check it passes or fails
    Pick             an amount for one or more accounts → the bonds and amounts the policy chooses (§6), with
                     the book before and after, the bends, and a substitute for each bond

Everything reads ``core.policy`` (the rules) and ``core.intel`` (the market); nothing here decides.
"""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from core import intel, policy
from core.extras import issuer_groups, set_setting, setting
from core.formatting import fmt_inr
from ui.book import load_book
from ui.components import render_empty_state, render_kpi_strip, render_note, render_section_header
from ui.components import render_table_panel
from ui.notices import form_error, set_notification
from ui.pages._analytics import plural

LAKH = policy.LAKH


def _ctx():
    """The book, the market and the policy's view of both, for this run."""
    p = policy.saved_params()
    df, _ = load_book()
    live = intel.live_ratings()
    groups = issuer_groups()
    book = policy.book_holdings(df, live, p) if df is not None and len(df) else []
    return p, df, live, groups, book


def _no_market() -> bool:
    if intel.available() and intel.market()["day"]:
        return False
    render_empty_state("No market data yet",
                       "The scheduled collector has not delivered today's SMEST offers, bond pages and issuer "
                       "reports (<strong>intel.db</strong>) to this server yet. The page fills on its next run.",
                       eyebrow="Policy")
    return True


def _pct(x) -> str:
    return "—" if x is None else f"{x:.2f}%"


def _cands(p, df, live, groups):
    m = intel.market()
    cands = policy.candidates(m, live, df, p)
    hh = intel.issuer_health(df, p)
    held = {r.issuer: ([x for x in r.fails.split("; ") if x] if r.fails else []) for r in hh.itertuples()} if len(hh) else {}
    policy.group_health_fails(cands, held, groups)
    return m, cands


# ── Policy Monitor ───────────────────────────────────────────────────────────
def render_monitor_page() -> None:
    render_section_header("Policy Monitor", "The book held to the policy every day: returns, issuer mix and maturity "
                          "spread for the family and each account, the purchase floor, and the policy's numbers.",
                          icon="shield", accent="violet")
    p, df, live, groups, book = _ctx()
    if not book:
        render_empty_state("No positions", "The monitor needs a book to measure.", eyebrow="Policy")
        return
    mon = policy.monitor(book, p, groups)
    f, fl = mon["family"], mon["floor"]
    rows = policy.findings(mon, p)
    broken = [r for r in rows if r["status"] == "Broken"]
    missed = [r for r in rows if r["status"] == "Missed"]
    render_kpi_strip([
        {"label": "Family coupon · yield", "value": f"{f['coupon']:.2f}% · {f['yield']:.2f}%",
         "subtext": f"floor {p['family_floor']}%, cushion {p['family_cushion']}%",
         "color_class": "success" if min(f["coupon"], f["yield"]) >= p["family_cushion"] else "warning"},
        {"label": "Expected-loss yield", "value": _pct(f["ely"]), "subtext": f"target {p['ely_target']}%",
         "color_class": "success" if f["ely"] >= p["ely_target"] else "warning"},
        {"label": "Purchase floor", "value": f"{fl['coupon']:.2f}% · {fl['yield']:.2f}%",
         "subtext": f"coupon · yield; ₹{fl['due'] / LAKH:,.1f} lakh due in {p['floor_months']} months",
         "color_class": "info"},
        {"label": "Rules broken", "value": str(len(broken)), "subtext": "limits over today or in 90 days",
         "color_class": "danger" if broken else "success"},
        {"label": "Targets missed", "value": str(len(missed)), "subtext": "may bend, in the policy's order",
         "color_class": "warning" if missed else "success"},
    ], key="policy-kpis")
    t = pd.DataFrame(rows)
    order = {"Broken": 0, "Missed": 1, "Met": 2}
    t = t.assign(o=t["status"].map(order)).sort_values(["o", "scope", "section"]).drop(columns=["o"])
    render_table_panel(t[["status", "scope", "section", "item", "value", "limit", "kind"]], "policy-findings",
                       "Limits and targets", label_col="item",
                       context=f"{len(broken)} broken · {len(missed)} missed · {plural(len(t), 'check')}",
                       col_labels={"status": "Status", "scope": "Scope", "section": "Section", "item": "Item",
                                   "value": "Now", "limit": "Policy", "kind": "Kind"})
    acc = []
    for name, m in [("Family", f)] + list(mon["accounts"].items()):
        acc.append({"scope": name, "face": m["face"], "coupon": m["coupon"], "yield": m["yield"], "ely": m["ely"],
                    "anchor": m["anchor"], "low": m["low"], **{f"b{i}": s for i, s in enumerate(m["buckets"])},
                    "life": m["life"], "back12": m["back12_share"]})
    a = pd.DataFrame(acc)
    labels = {"scope": "Scope", "face": "Face", "coupon": "Coupon %", "yield": "Yield %", "ely": "ELY %",
              "anchor": "A- or better %", "low": f"{p['min_rating']} and below %", "life": "Avg life (yrs)",
              "back12": "Back in 12 months %"}
    for i, (lo, hi) in enumerate(p["buckets"]):
        labels[f"b{i}"] = f"{lo}–{hi} m %"
    render_table_panel(a, "policy-scopes", "Family and accounts", label_col="scope", context="after repaid-soon principal",
                       col_labels=labels, col_format={"face": fmt_inr})
    render_note(f"Shares are of face outstanding, with principal due within {p['repaid_soon_days']} days counted as "
                f"repaid. Maturity buckets are shares of the principal due from {p['buckets'][0][0]} months on, as it "
                "is actually repaid. The family issuer limit follows the issuer's lowest rating; a rating from "
                "Acuité or Infomerics alone counts one notch lower. A limit already broken is not a reason to sell: "
                "the pick puts no money into it and maturities bring it down.")
    _settings(p)


def _settings(p: dict) -> None:
    render_section_header("Policy numbers", "Every number the policy uses. Change one here and every page — the "
                          "monitor, candidates and pick — uses it from the next run. Clear the box to go back to "
                          "POLICY.md's numbers.", icon="scale")
    cur = setting("policy") or ""
    with st.form("policy-settings"):
        st.text_area("Changes from POLICY.md (JSON: only the numbers you change)", value=cur, height=120,
                     placeholder='{"family_floor": 11.5, "issuer_limit": {"BBB-": 3}}', key="policy-settings-text")
        if st.form_submit_button("Save", type="primary"):
            err = save_policy_numbers(st.session_state.get("policy-settings-text") or "")
            if err:
                form_error(f"Not saved — {err}")
                st.stop()
            set_notification("Policy numbers saved.", "success")
            st.rerun()
    shown = pd.DataFrame([{"name": k, "value": json.dumps(v) if isinstance(v, (dict, list)) else str(v),
                           "default": json.dumps(policy.DEFAULTS[k]) if isinstance(policy.DEFAULTS[k], (dict, list))
                           else str(policy.DEFAULTS[k])} for k, v in p.items()])
    shown["changed"] = ["Yes" if a != b else "" for a, b in zip(shown["value"], shown["default"])]
    render_table_panel(shown, "policy-params", "In use", label_col="name", context=plural(len(shown), "number"),
                       col_labels={"name": "Name", "value": "In use", "default": "POLICY.md", "changed": "Changed"})


def save_policy_numbers(text: str) -> "str | None":
    """Validate and store the policy changes; returns an error message, or None when saved."""
    t = (text or "").strip()
    if not t:
        set_setting("policy", None)
        return None
    try:
        d = json.loads(t)
    except ValueError as e:
        return f"Not JSON: {e}"
    if not isinstance(d, dict):
        return "Give an object of name: value."
    for k, v in d.items():
        if k not in policy.DEFAULTS:
            return f"{k} is not one of the policy's numbers."
        dv = policy.DEFAULTS[k]
        if isinstance(dv, (int, float)) and not isinstance(dv, bool) and not isinstance(v, (int, float)):
            return f"{k} must be a number."
        if isinstance(dv, (dict, list, str)) and not isinstance(v, type(dv)):
            return f"{k} must be a {type(dv).__name__}."
    set_setting("policy", json.dumps(d))
    return None


# ── Issuer Health ────────────────────────────────────────────────────────────
def render_health_page() -> None:
    render_section_header("Issuer Health", "Each held issuer's report on SMEST: payment record, revenue and profit "
                          "(₹ crore) for the last three years shown, and the policy's issuer checks.",
                          icon="activity", accent="emerald")
    if _no_market():
        return
    p, df, live, groups, book = _ctx()
    h = intel.issuer_health(df, p)
    if h.empty:
        render_note("No held issuer has a report on SMEST yet.")
        return
    fails = int((h["checks"] == "Fail").sum())
    render_kpi_strip([
        {"label": "Held issuers", "value": str(len(h)), "subtext": "with positions", "color_class": "info"},
        {"label": "Fail a check", "value": str(fails), "subtext": "profit, size or payment record",
         "color_class": "warning" if fails else "success"},
        {"label": "Reports read", "value": intel.market()["day"] or "—", "subtext": "SMEST market, newest",
         "color_class": "neutral"},
    ], key="health-kpis")
    render_table_panel(h[["issuer", "checks", "fails", "years", "revenue", "pat", "payment", "pros", "cons", "face"]],
                       "issuer-health", "Held issuers", label_col="issuer", context="failing first",
                       col_labels={"issuer": "Issuer", "checks": "Checks", "fails": "What fails", "years": "Years",
                                   "revenue": "Revenue (₹ Cr)", "pat": "Profit after tax (₹ Cr)",
                                   "payment": "Payment record", "pros": "Strengths", "cons": "Concerns", "face": "Face"},
                       col_format={"face": fmt_inr})
    render_note("A held issuer that fails its checks is not sold: the policy stops buying it, and stops buying any "
                "other issuer in its group. The figures are SMEST's, as the issuer report shows them; a lender's loan "
                "book is not shown there, so size is read from revenue.")


# ── Candidates ───────────────────────────────────────────────────────────────
def render_candidates_page() -> None:
    render_section_header("Candidates", "Today's monthly SMEST offers with every bond and issuer check of the policy. "
                          "Those that pass are what the Pick page chooses from.", icon="target", accent="cyan")
    if _no_market():
        return
    p, df, live, groups, book = _ctx()
    m, cands = _cands(p, df, live, groups)
    good = [c for c in cands if not c.fails]
    held = set(df["isin"]) if df is not None and len(df) else set()
    rows = [{"issuer": c.issuer, "isin": c.isin, "result": "Pass" if not c.fails else "Fail",
             "fails": "; ".join(f"{k}: {w}" for k, w in c.fails), "rating": c.grade or "—",
             "note": "; ".join(c.notes), "price": c.price, "yield": c.yld, "ely": c.ely, "coupon": c.coupon,
             "years": ((c.final - pd.Timestamp.today().date()).days / 365.25) if c.final else None,
             "stock": c.stock, "held": "Held" if c.isin in held else ""} for c in cands]
    t = pd.DataFrame(rows).sort_values(["result", "ely"], ascending=[False, False])
    render_kpi_strip([
        {"label": "Monthly offers", "value": str(len(cands)), "subtext": f"of {len(m['offers'])} on SMEST, {m['day']}",
         "color_class": "info"},
        {"label": "Pass every check", "value": str(len(good)), "subtext": "eligible to pick",
         "color_class": "success" if good else "warning"},
        {"label": "Best ELY passing", "value": _pct(max((c.ely for c in good), default=None)),
         "subtext": "yield less the rating's haircut", "color_class": "neutral"},
    ], key="cand-kpis")
    render_table_panel(t, "candidates", "Offers", label_col="issuer", context="passing first, by ELY",
                       col_labels={"issuer": "Issuer", "isin": "ISIN", "result": "Checks", "fails": "What fails",
                                   "rating": "Rating (policy)", "note": "Note", "price": "Price %", "yield": "Yield %",
                                   "ely": "ELY %", "coupon": "Coupon %", "years": "Years", "stock": "Stock (face)",
                                   "held": "Book"},
                       col_format={"stock": fmt_inr})
    render_note("Yields are on the app's basis (SMEST quotes effective annual; the app's is nominal, compounded "
                "monthly) and run to the date SMEST quotes, a call date when the bond has one. The spread check leaves "
                f"out a bond yielding more than {p['spread_points']:g} points over the day's median for its rating.")


# ── Pick ─────────────────────────────────────────────────────────────────────
def render_pick_page() -> None:
    render_section_header("Pick", "Give an amount for one or more accounts. The policy tests every set of today's "
                          "passing offers and chooses, by its own order: every rule, the fewest bends, health, then "
                          "return.", icon="crosshair", accent="amber")
    if _no_market():
        return
    p, df, live, groups, book = _ctx()
    if not book:
        render_empty_state("No positions", "The pick is made against the book.", eyebrow="Policy")
        return
    accounts = sorted(df["account"].unique())
    with st.form("pick-form"):
        cols = st.columns(len(accounts))
        for col, a in zip(cols, accounts):
            with col:
                st.number_input(f"{a} (₹ lakh)", min_value=0.0, max_value=500.0, step=float(p["step"]), value=0.0,
                                key=f"pick-amt-{a}")
        go = st.form_submit_button("Pick", type="primary")
    asks = [(a, float(st.session_state.get(f"pick-amt-{a}") or 0) * LAKH) for a in accounts]
    asks = [(a, x) for a, x in asks if x > 0]
    key = (tuple(asks), intel.signature(), json.dumps(p, sort_keys=True))
    if go:
        if not asks:
            form_error("Give an amount for at least one account.")
            st.stop()
        m, cands = _cands(p, df, live, groups)
        with st.spinner("Testing every set…"):
            res = policy.pick_many(book, asks, cands, p, groups)
        st.session_state["pick-result"] = (key, res, m["day"])
    saved = st.session_state.get("pick-result")
    if not saved or saved[0] != key:
        render_note("Amounts are face value in ₹ lakh steps. Several accounts are picked one after another, the "
                    "largest first, so they never take the same stock twice.")
        return
    _, res, day = saved
    for r in res:
        _render_result(r, p, day)


def _render_result(r: "policy.PickResult", p: dict, day: str) -> None:
    pk = r.picker
    render_section_header(f"{r.account} — ₹{r.amount / LAKH:g} lakh", f"Offers of {day}; {r.tried:,} sets tested from "
                          f"{plural(len(r.shortlist), 'passing offer')}.", icon="target")
    if r.note:
        render_note(r.note)
    if not r.chosen:
        _ruled(r)
        return
    e = r.chosen
    from core.db import db_query
    known = set(db_query("SELECT isin FROM securities")["isin"])
    legs = []
    for c, f in e.legs:
        sub = r.substitutes.get(c.isin)
        units = f / c.face_unit if c.face_unit else None
        legs.append({"issuer": c.issuer, "isin": c.isin, "amount": f,
                     "units": (f"{units:,.0f}" if units is not None and abs(units - round(units)) < 1e-6
                               else (f"{units:,.2f} — not whole" if units is not None else "—")),
                     "ledger": "Yes" if c.isin in known else "Add Security first",
                     "kind": "Top-up" if c.isin in pk.held_isins else "New",
                     "rating": c.grade or "—", "price": c.price, "yield": c.yld, "coupon": c.coupon, "ely": c.ely,
                     "cost": f * c.price / 100, "stock": c.stock,
                     "substitute": f"{sub.issuer} · {sub.isin}" if sub else "—"})
    render_kpi_strip([
        {"label": "Pick coupon · yield", "value": f"{e.coupon:.2f}% · {e.yld:.2f}%",
         "subtext": f"floor {pk.floor['coupon']:.2f}% · {pk.floor['yield']:.2f}%", "color_class": "success"},
        {"label": "Pick ELY", "value": _pct(e.ely), "subtext": "yield less rating haircut", "color_class": "info"},
        {"label": "Cost", "value": fmt_inr(sum(x["cost"] for x in legs)), "subtext": "clean, before accrued",
         "color_class": "neutral"},
        {"label": "Bends", "value": str(sum(len(v) for v in e.bends.values())), "subtext": "targets missed by more",
         "color_class": "warning" if any(e.bends.values()) else "success"},
    ], key=f"pick-kpis-{r.account}")
    render_table_panel(pd.DataFrame(legs), f"pick-legs-{r.account}", "Buy", label_col="issuer",
                       context=plural(len(legs), "bond"),
                       col_labels={"issuer": "Issuer", "isin": "ISIN", "amount": "Face", "units": "Units",
                                   "ledger": "In ledger", "kind": "Kind",
                                   "rating": "Rating", "price": "Price %", "yield": "Yield %", "coupon": "Coupon %",
                                   "ely": "ELY %", "cost": "Cost", "stock": "Stock", "substitute": "Substitute"},
                       col_format={"amount": fmt_inr, "cost": fmt_inr, "stock": fmt_inr})
    full_f = pk._full(pk.before, e.after)
    full_a = pk._full(pk.acc_before, e.acc_after)
    rows = []
    for label, get in (("Coupon %", lambda m: m["coupon"]), ("Yield %", lambda m: m["yield"]), ("ELY %", lambda m: m["ely"]),
                       ("A- or better %", lambda m: m["anchor"]), (f"{p['min_rating']} and below %", lambda m: m["low"]),
                       ("Average life (yrs)", lambda m: m["life"])):
        rows.append({"metric": label, "fam_before": get(pk.before), "fam_after": get(full_f),
                     "acc_before": get(pk.acc_before), "acc_after": get(full_a)})
    for i, (lo, hi) in enumerate(p["buckets"]):
        rows.append({"metric": f"{lo}–{hi} months %", "fam_before": pk.before["buckets"][i],
                     "fam_after": full_f["buckets"][i], "acc_before": pk.acc_before["buckets"][i],
                     "acc_after": full_a["buckets"][i]})
    for c, _ in e.legs:
        rows.append({"metric": f"{c.issuer} %", "fam_before": pk.before["issuer"].get(c.issuer, 0.0),
                     "fam_after": full_f["issuer"].get(c.issuer, 0.0),
                     "acc_before": pk.acc_before["issuer"].get(c.issuer, 0.0),
                     "acc_after": full_a["issuer"].get(c.issuer, 0.0)})
    render_table_panel(pd.DataFrame(rows), f"pick-ba-{r.account}", "Before and after", label_col="metric",
                       context="family · account",
                       col_labels={"metric": "Metric", "fam_before": "Family before", "fam_after": "Family after",
                                   "acc_before": f"{r.account} before", "acc_after": f"{r.account} after"})
    bends = [{"order": o, "target": n, "bend": b} for o, bs in sorted(e.bends.items()) for n, b in bs]
    if bends:
        render_table_panel(pd.DataFrame(bends), f"pick-bends-{r.account}", "Bends", label_col="target",
                           context="miss over the target's band; order 1 bends first",
                           col_labels={"order": "Order", "target": "Target", "bend": "Bend"})
    render_note("To act on it: a bond not yet in the ledger is added under Operations · Add Security (its terms fill "
                "from the ISIN), then each buy is recorded under Operations · Record Transaction once it settles.")
    _ruled(r)


def _ruled(r: "policy.PickResult") -> None:
    if not r.ruled_out:
        return
    t = pd.DataFrame([{"issuer": c.issuer, "isin": c.isin, "yield": c.yld, "why": why} for c, why in r.ruled_out])
    t = t.sort_values("yield", ascending=False)
    render_table_panel(t, f"pick-ruled-{r.account}", "Left out", label_col="issuer",
                       context=f"{plural(len(t), 'offer')} failing a bond or issuer check",
                       col_labels={"issuer": "Issuer", "isin": "ISIN", "yield": "Yield %", "why": "Why"})
