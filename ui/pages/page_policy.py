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
import re

import pandas as pd
import streamlit as st

from core import intel, policy
from core.extras import set_setting, setting
from core.formatting import fmt_inr, fmt_inr_short, fmt_points, fmt_price, fmt_years
from ui.book import candidates, cash_waiting
from ui.pages._forms import form_foot, form_panel, render_no_positions
from ui.components import esc, render_empty_state, render_kpi_strip, render_note, render_section_header
from ui.components import render_sub_header, render_table_panel
from ui.notices import form_error, post_notice, say_here, set_notification
from ui.pages._analytics import plural

LAKH = policy.LAKH


def _ctx():
    """The book, the market and the policy's view of both, for this run."""
    from ui.book import policy_view
    return policy_view()


def _no_market(title: str = "", icon: str = "chart", accent: str = "") -> bool:
    if intel.available() and intel.market()["day"]:
        return False
    if title:
        render_section_header(title, icon=icon, accent=accent)
    from ui.pages._forms import render_no_intel
    render_no_intel(title.split(" — ")[0] if title else "Policy")
    return True


def _day(d) -> str:
    """The market's day (ISO) as every date reads: 24 Dec 2026."""
    from core.formatting import nice_dates
    return nice_dates(str(d)) if d else "—"


# ── Policy Monitor ───────────────────────────────────────────────────────────
def _pts(x) -> str:
    return fmt_points(x)


_ELY_HELP = "The yield less what the policy sets aside a year for losses at each bond's rating: its haircut, listed under Policy Numbers."


def render_monitor_page() -> None:
    title = "Policy Monitor — Is the Book Within Policy?"
    p, df, live, groups, book = _ctx()
    if not book:
        render_section_header(title, icon="shield", accent="violet")
        render_no_positions("Policy")
        return
    cash = cash_waiting(p)
    mon = policy.monitor(book, p, groups, cash=cash)
    f, fl = mon["family"], mon["floor"]
    rows = policy.findings(mon, p)
    broken = [r for r in rows if r["status"] == "Broken"]
    missed = [r for r in rows if r["status"] == "Missed"]
    ok_ret = min(f["coupon"], f["yield"]) >= p["family_floor"]
    render_section_header(title, f"The family earns {f['coupon']:.2f}% coupon and {f['yield']:.2f}% yield against the "
                          f"floor of {p['family_floor']:g}% ({'met' if ok_ret else 'not met'}); "
                          f"{plural(len(broken), 'limit')} broken today or within {p['forward_days']} days and "
                          f"{plural(len(missed), 'target')} missed. A new purchase must earn at least "
                          f"{fl['coupon']:.2f}% coupon and {fl['yield']:.2f}% yield.", icon="shield", accent="violet")
    render_kpi_strip([
        {"label": "Family coupon · yield", "value": f"{f['coupon']:.2f}% · {f['yield']:.2f}%",
         "subtext": f"floor {p['family_floor']:g}%, cushion {p['family_cushion']:g}%",
         "color_class": "success" if min(f["coupon"], f["yield"]) >= p["family_cushion"]
         else ("warning" if ok_ret else "danger")},
        {"label": "Expected-loss yield", "value": _pts(f["ely"]), "subtext": f"target {p['ely_target']:g}%",
         "tooltip": _ELY_HELP,
         "color_class": "success" if f["ely"] >= p["ely_target"] else "warning"},
        {"label": "Purchase floor", "tooltip": "The least coupon and yield a new purchase must earn, so that the family's return holds up as older bonds are "
                    f"repaid. It never goes below {p['floor_min']:g}% or above {p['floor_max']:g}%.",
         "value": f"{fl['coupon']:.2f}% · {fl['yield']:.2f}%",
         "subtext": f"coupon · yield; {fmt_inr_short(fl['due'])} due in {p['floor_months']} months",
         "color_class": "info"},
        {"label": "Rules broken", "value": str(len(broken)), "subtext": f"over today or in {p['forward_days']} days",
         "color_class": "danger" if broken else "success"},
        {"label": "Targets missed", "value": str(len(missed)), "subtext": "may bend, in the policy's order",
         "color_class": "warning" if missed else "success"},
    ], max_cols=5, key="policy-kpis")
    t = pd.DataFrame(rows)
    order = {"Broken": 0, "Missed": 1, "Met": 2}
    t = t.assign(o=t["status"].map(order)).sort_values(["o", "scope", "section"]).drop(columns=["o"]).reset_index(drop=True)
    render_section_header("Limits and Targets", f"Every rule and target of the policy for the family and each account: "
                          f"{len(broken)} broken, {len(missed)} missed, {len(t) - len(broken) - len(missed)} met. A "
                          "limit already broken is not a reason to sell: the pick puts no money into it and "
                          "maturities bring it down.", icon="list", accent="violet")
    render_table_panel(t[["status", "item", "value", "limit", "scope", "section", "kind"]], "policy-findings",
                       label_col="item",
                       context=f"POLICY · {plural(len(t), 'check')} · broken first",
                       col_labels={"status": "Status", "scope": "Applies to", "section": "Section", "item": "Item",
                                   "value": "Now", "limit": "Policy", "kind": "Rule or target"})
    acc = []
    for name, m in [("Family", f)] + list(mon["accounts"].items()):
        acc.append({"scope": name, "face": m["face"], "coupon": m["coupon"], "yield": m["yield"], "ely": m["ely"],
                    "anchor": m["anchor"], "low": m["low"], **{f"b{i}": s for i, s in enumerate(m["buckets"])},
                    "life": m["life"], "back12": m["back12_share"]})
    a = pd.DataFrame(acc)
    labels = {"scope": "Family or account", "face": "Face", "coupon": "Coupon", "yield": "Yield", "ely": "Expected-loss yield",
              "anchor": "A- or better", "low": f"{p['min_rating']} and below", "life": "Average life",
              "back12": "Back in 12 months"}
    fmts = {"face": fmt_inr, "life": fmt_years, **{k: fmt_points for k in ("coupon", "yield", "ely", "anchor", "low",
                                                                           "back12")}}
    for i, (lo, hi) in enumerate(p["buckets"]):
        labels[f"b{i}"] = f"Due in {lo}–{hi} months"
        fmts[f"b{i}"] = fmt_points
    render_section_header("Family and Accounts", "Returns, credit mix and maturity spread for the family and each "
                          "account, the figures the limits and targets above are read from.", icon="layers")
    render_table_panel(a, "policy-scopes", label_col="scope",
                       context=f"FAMILY AND ACCOUNTS · {plural(len(a) - 1, 'account')} · principal due within "
                               f"{p['repaid_soon_days']} days counted as repaid",
                       col_labels=labels, col_format=fmts, footer=esc(
                           (f"Issuer, group and {p['min_rating']} shares count {fmt_inr_short(sum(cash.values()))} of money "
                              "repaid and not yet reinvested with the bonds. " if cash else "")
                           + f"Shares are of face outstanding, with principal due within {p['repaid_soon_days']} days "
                           f"counted as repaid. Maturity buckets are shares of the principal due from "
                           f"{p['buckets'][0][0]} months on, as it is actually repaid. The family issuer limit follows "
                           "the issuer's lowest rating; a rating from Acuité, Infomerics or ACER alone counts one notch lower. "
                           "The expected-loss yield is the yield less the rating's haircut for losses."))
    _settings(p)


#: The policy's single numbers, by POLICY.md section, as the form shows them: (key, label, unit, help).
_NUMBERS = (
    ("§1 Returns", (
        ("family_floor", "Family floor", "%",
         "After a pick the family's coupon and yield must both be at least this."),
        ("family_cushion", "Family cushion", "%",
         "The level the family's coupon and yield aim to stay above."),
        ("account_return", "Account return target", "%",
         "What each account's own coupon and yield aim for."),
        ("ely_target", "Expected-loss yield target", "%",
         "What the family's yield aims for after taking off each rating's expected loss a year."),
        ("floor_outlook", "Purchase floor outlook", "%",
         "What the family's coupon and yield should still be when the money due soon has been put back to work. The purchase floor is worked out to keep it."),
        ("floor_min", "Purchase floor, lowest", "%",
         "The purchase floor is never below this."),
        ("floor_max", "Purchase floor, highest", "%",
         "The purchase floor is never above this."),
        ("floor_months", "Floor looks ahead", "months",
         "Principal due within this time is taken as put back to work at the purchase floor."),
        ("market_drop_max", "Market may lower returns by, at most", "points",
         "When BBB+ and BBB offers yield less than when these returns were set, all of them fall with the market, up to this."),
        ("market_days", "Market averaged over", "days",
         "How many days back the offers are averaged."),
        ("market_reads", "Market counts from", "days of offers",
         "With fewer days than this the returns stay as set."),
        ("discount_price", "Discount below price", "per 100",
         "A bond at this price or less may count its yield as its coupon for the purchase floor."),
        ("premium_price", "Premium above price", "per 100",
         "A bond above this price must yield at least the figure in the next field."),
        ("premium_min_yield", "Least yield at a premium", "%",
         "What a bond above the premium price must yield."))),
    ("§2 The bond and issuer", (
        ("price_min", "Lowest price", "per 100",
         "An offer below this is left out."),
        ("price_max", "Highest price", "per 100",
         "An offer above this is left out."),
        ("no_option_months", "No call or put within", "months",
         "A bond that can be called or put sooner than this is left out."),
        ("term_min_months", "Shortest term", "months",
         "A bond that matures sooner than this is left out."),
        ("term_max_months", "Longest term", "months",
         "A bond that matures later than this is left out."),
        ("spread_points", "Spread over the day's median", "points",
         "A bond yielding this much more than the middle offer of its rating is left out as a warning sign."),
        ("revenue_keep", "Revenue kept, at least", "× last year",
         "0.8: an issuer whose revenue fell below 80% of the year before is left out."))),
    ("§3 Issuer mix", (
        ("family_group", "Family group limit", "%",
         "The most one group's issuers together may be of the family's face and repaid money. Each account's own limit is account_group, in the tables."),
        ("low_rated_max", "Low-rated share, at most", "%",
         "The most that BBB- and below may be, of the family's and of each account's face and repaid money."),
        ("anchor_min", "A- or better, at least", "%",
         "The share of face the family and each account aim to hold in bonds rated A- or better."),
        ("forward_days", "Limits looked at ahead", "days",
         "The issuer, group and low-rated limits must also hold this many days ahead, after the principal due by then."),
        ("cash_days", "Repaid money counts for", "days",
         "Principal and sale money of this many past days, not yet spent on bonds, counts in the issuer, group and low-rated limits."))),
    ("§4 Position mix", (
        ("position_min", "Position, least", "₹ lakh",
         "What an account must hold of a bond after buying it."),
        ("position_aim", "Position, aim", "₹ lakh",
         "The size a pick prefers, when it costs little return."),
        ("aim_cost", "Return given up for the aim, at most", "points",
         "How much expected-loss yield a pick may give up to have fewer positions under the aim."),
        ("small_account", "Small account below", "₹ lakh",
         "An account smaller than this after a pick only adds to bonds it already holds."),
        ("max_bonds", "Bonds in one pick, at most", "",
         "The most different bonds one account's pick may have."),
        ("step", "Amount step", "₹ lakh",
         "Amounts of face go up in steps of this."))),
    ("§5 Maturity spread", (
        ("bucket_low", "Bucket share, low", "%",
         "The least of the family's principal that should come back in each stretch of the ladder. A target."),
        ("bucket_high", "Bucket share, high", "%",
         "The most of the family's principal that should come back in each stretch of the ladder. A target."),
        ("crowded", "Crowded bucket", "%",
         "A pick puts no money into a stretch of the ladder that would hold more than this after it."),
        ("bucket_cap", "Bucket cap", "%",
         "Policy Monitor calls a stretch of the ladder above this a broken rule."),
        ("avg_life_min", "Average life, least", "years",
         "How long the family's principal should take to come back, on average, at least. A target."),
        ("repaid_soon_days", "Counted as repaid within", "days",
         "Principal due within this time counts as already repaid in every share."))),
    ("§6 Choosing", (
        ("bend_tie", "Bend tie", "",
         "A miss of a target this small, as a part of the target's band, is not counted, and two misses this close are equal."),
        ("health_tie", "Health tie", "",
         "Two sets of bonds whose health scores are this close count as equal."),
        ("ely_tie", "Expected-loss yield tie", "points",
         "Two sets of bonds whose expected-loss yields are this close count as equal."),
        ("account_weight", "Account weight", "",
         "How much the account counts beside the family in the health score: 0.5 is half as much."),
        ("search_budget", "Sets tried, at most", "",
         "How many sets of bonds a pick tries for one account. When there are more, the offers with the least expected-loss yield are left out first."))),
)
_IN_FORM = {k for _s, items in _NUMBERS for k, *_ in items}


def _shown(v) -> str:
    """A policy value as it reads: a number bare, a list or a table as its entries."""
    if isinstance(v, dict):
        return " · ".join(f"{k} {_shown(x)}" for k, x in v.items())
    if isinstance(v, (list, tuple)):
        return ", ".join("–".join(_shown(y) for y in x) if isinstance(x, (list, tuple)) else _shown(x) for x in v)
    return f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)


def _market_line(p: dict) -> str:
    """Whether the least returns stand at POLICY.md's or lower with the market, and why (4.6.0)."""
    saved = policy.saved_params()
    m = policy.market_state(intel.offer_yields(), saved)
    names = " and ".join(saved["market_base"])
    if not m["reads"]:
        return f"The least returns are as set: no day of offers has enough {names} bonds to read the market from."
    said = f"{names} offers average {m['level']:.2f}% over {plural(m['reads'], 'day')} of offers, against the " \
           f"{m['base']:.2f}% the returns were set in"
    if m["reads"] < saved["market_reads"]:
        return f"{said}. The least returns are as set until {plural(saved['market_reads'], 'day')} are in."
    if not m["shift"]:
        return f"{said}, so the least returns are as set."
    return f"{said}, so every least return is {-m['shift']:.2f} points lower than set."


def _settings(p: dict) -> None:
    render_section_header("Policy Numbers", "Every number the policy uses, by POLICY.md section. Change one and "
                          "every page — the monitor, candidates and pick — uses it from the next run; a number "
                          "left at POLICY.md's value is not stored. " + _market_line(p), icon="scale")
    saved = policy.params(setting("policy") or "{}")
    # 4.0.3: what is in use, then the form that changes it, as on Ratings and Edit Security
    # 4.3.0: each by the name the form gives it, not its key in the file; the tables in a panel of their own, as
    # their long values had set the width of every column.
    known = {k: (sec, label + (f" ({unit})" if unit else "")) for sec, items in _NUMBERS for k, label, unit, _h in items}
    rows = [{"name": known.get(k, ("", k.replace("_", " ").capitalize()))[1], "section": known.get(k, ("Set as JSON", ""))[0],
             "value": _shown(v), "default": _shown(policy.DEFAULTS[k]),
             "changed": "Yes" if saved[k] != policy.DEFAULTS[k] else ("By the market" if v != saved[k] else "—"),
             "table": isinstance(v, (dict, list))}
            for k, v in p.items()]
    every = pd.DataFrame(rows).sort_values("changed", key=lambda c: c.map({"Yes": 0, "By the market": 1}).fillna(2), kind="stable")
    heads = {"name": "Name", "section": "Section", "value": "In use", "default": "POLICY.md", "changed": "Changed"}
    for table, key, what in ((False, "policy-params", "number"), (True, "policy-tables", "table")):
        shown = every[every["table"] == table].reset_index(drop=True)
        if len(shown):
            render_table_panel(shown[["name", "changed", "value"] if table else
                                     ["name", "value", "default", "changed", "section"]],
                               key, label_col="name", max_height=380,
                               context=f"IN USE · {plural(len(shown), what)} · changed first", col_labels=heads)
    with form_panel("policy", "Change a number · every page uses it from the next run"), st.form("policy-numbers"):
        for sec, items in _NUMBERS:
            render_sub_header(sec)
            for i, (k, label, unit, hlp) in enumerate(items):
                if i % 4 == 0:      # a row at a time, boxes level: four long columns drifted apart under a two-line label, and a phone read them column by column
                    cols = st.columns(4, gap="small", vertical_alignment="bottom")
                dv = policy.DEFAULTS[k]
                with cols[i % 4]:
                    st.number_input(label + (f" ({unit})".replace(" ", "\u00a0").replace("\u00a0(", " (") if unit else ""), value=float(saved[k]),
                                    step=1.0 if isinstance(dv, int) else 0.05, key=f"pol-{k}",
                                    format="%g" if isinstance(dv, int) else "%.2f",
                                    help=(hlp + " " if hlp else "") + f"POLICY.md has {dv:g}.")
        render_sub_header("Tables (JSON)")
        st.text_area("Rating limits, haircuts, buckets, weights — only the ones you change", height=100,
                     value=json.dumps({k: v for k, v in json.loads(setting("policy") or "{}").items()
                                       if k not in _IN_FORM}) if setting("policy") else "",
                     placeholder='{"issuer_limit": {"BBB": 3}}', key="policy-settings-text",
                     help="A table by its name, then only the entries you change. The names: "
                          + ", ".join(k for k in policy.DEFAULTS if k not in _IN_FORM) + ". The panels above show what each one holds.")
        custom = json.loads(setting("policy") or "{}")
        sure = bool(custom) and st.checkbox(f"Drop the {plural(len(custom), 'changed number')} and go back to POLICY.md",
                                            key="policy-reset-sure")
        with form_foot("policy"):
            go = st.form_submit_button("Save", type="primary")
            reset = st.form_submit_button("Back to POLICY.md")
        if reset and custom and not sure:                 # 4.2.0: one click had dropped every change
            form_error("Tick the box above the buttons first, then press Back to POLICY.md.", "Not changed")
            st.stop()
        if reset:
            set_setting("policy", None)
            for _s, items in _NUMBERS:
                for k, *_ in items:
                    st.session_state.pop(f"pol-{k}", None)
            st.session_state.pop("policy-settings-text", None)
            set_notification("Policy numbers back to POLICY.md.", "success", "policy numbers reset")
            st.rerun()
        if go:
            try:
                changes = json.loads(st.session_state.get("policy-settings-text") or "{}") or {}
            except ValueError as e:
                form_error(f"The tables are not valid JSON: look at line {e.lineno}, column {e.colno}.")
                st.stop()
            if not isinstance(changes, dict):
                form_error("The tables must be names with values, in curly brackets.")
                st.stop()
            for _s, items in _NUMBERS:
                for k, *_ in items:
                    v = st.session_state.get(f"pol-{k}")
                    dv = policy.DEFAULTS[k]
                    v = int(round(v)) if isinstance(dv, int) else float(v)
                    if v != dv:
                        changes[k] = v
            err = save_policy_numbers(json.dumps(changes) if changes else "")
            if err:
                form_error(err)
                st.stop()
            set_notification(f"Policy numbers saved: {len(changes)} {'differs' if len(changes) == 1 else 'differ'} from POLICY.md." if changes
                             else "Policy numbers saved: all as POLICY.md.", "success", "policy numbers")
            st.rerun()


def _called(k: str) -> str:
    """A policy number by the name its field has on the form; anything else as it is."""
    return next((f"“{label}”" for _s, items in _NUMBERS for key, label, *_ in items if key == k), k)


def save_policy_numbers(text: str) -> "str | None":
    """Validate and store the policy changes; returns an error message, or None when saved."""
    t = (text or "").strip()
    if not t:
        set_setting("policy", None)
        return None
    try:
        d = json.loads(t)
    except ValueError as e:
        return f"Not valid JSON: look at line {e.lineno}, column {e.colno}."
    if not isinstance(d, dict):
        return "The tables must be names with values, in curly brackets."
    for k, v in d.items():
        if k not in policy.DEFAULTS:
            return f"{k} is not one of the policy's numbers."
        dv = policy.DEFAULTS[k]
        if isinstance(dv, (int, float)) and not isinstance(dv, bool) and not isinstance(v, (int, float)):
            return f"{_called(k)} must be a number."
        if isinstance(dv, (dict, list, str)) and not isinstance(v, type(dv)):
            return f"{_called(k)} must be " + ("a table in curly brackets." if isinstance(dv, dict) else "a list in square brackets." if isinstance(dv, list) else "text in quotes.")
    if problem := policy.params_problem(d):
        return re.sub(r"\b[a-z]+(?:_[a-z]+)*\b", lambda m: _called(m[0]), problem) + "."
    set_setting("policy", json.dumps(d))
    return None


# ── Issuer Health ────────────────────────────────────────────────────────────
def render_health_page() -> None:
    title = "Issuer Health — Are the Issuers Still Sound?"
    if _no_market(title, "activity", "emerald"):
        return
    p, df, live, groups, book = _ctx()
    h = intel.issuer_health(df, p)
    if h.empty:
        render_section_header(title, icon="activity", accent="emerald")
        render_empty_state("No reports yet", "No held issuer has a report on SMEST yet.", eyebrow="Issuer Health")
        return
    bad = h[h["checks"] == "Fail"]
    nrep = int((h["checks"] != "No report").sum())
    # 3.15.0: an issuer with no report cannot be checked — it is not counted as failing
    unknown = f" {plural(len(h) - nrep, 'issuer')} without one cannot be checked." if nrep < len(h) else ""
    render_section_header(title, f"{nrep} of {plural(len(h), 'held issuer')} {'has' if nrep == 1 else 'have'} a report on SMEST; "
                          + (f"{len(bad)} {'fails' if len(bad) == 1 else 'fail'} a check, {fmt_inr_short(bad['face'].sum())} of face: "
                             f"{', '.join(bad['issuer'].head(3))}{' and others' if len(bad) > 3 else ''}."
                             if len(bad) else ("every one with a report passes the policy's issuer checks."
                                               if nrep else "none can be checked."))
                          + unknown,
                          icon="activity", accent="emerald")
    render_kpi_strip([
        {"label": "Held issuers", "value": str(len(h)), "subtext": f"{nrep} with a SMEST report", "color_class": "info"},
        {"label": "Fail a check", "value": str(len(bad)),
         "subtext": f"{fmt_inr_short(bad['face'].sum())} of face" if len(bad) else "profit, size, payment record",
         "color_class": "warning" if len(bad) else "success"},
        {"label": "Newest report", "value": _day(max((d for d in h["report_date"] if isinstance(d, str)), default=None)), "subtext": "latest date on any of them",
         "color_class": "neutral"},
    ], key="health-kpis")
    render_section_header("Issuer by Issuer", "Payment record, revenue and profit after tax (₹ crore) for the last "
                          "three years SMEST shows, and the checks; failing first.", icon="list", accent="emerald")
    v = h.assign(pat=[str(x).replace("-", "−") for x in h["pat"]])
    render_table_panel(v[["issuer", "checks", "fails", "face", "years", "revenue", "pat", "payment", "cons", "pros"]],
                       "issuer-health", label_col="issuer",
                       context=f"ISSUER HEALTH · {plural(len(h), 'issuer')} · failing first",
                       col_labels={"issuer": "Issuer", "checks": "Checks", "fails": "What fails", "years": "Years",
                                   "revenue": "Revenue (₹ Cr)", "pat": "Profit after tax (₹ Cr)",
                                   "payment": "Payment record", "face": "Face held", "pros": "Strengths",
                                   "cons": "Concerns"},
                       col_format={"face": fmt_inr}, footer=esc(
                           "A held issuer that fails its checks is not sold: the policy stops buying it, and stops buying "
                           "any other issuer in its group. The figures are SMEST's, as the issuer report shows them; a "
                           "lender's loan book is not shown there, so size is read from revenue."))


# ── the offers, read again (4.13.0) ──────────────────────────────────────────
_BEFORE = "offers-before"


def _read_at(t) -> str:
    """When the offers were read, on the user's clock: 28 Dec 2026, 09:49 IST."""
    return f"{t.astimezone():%d %b %Y, %H:%M} IST" if t else "—"


def offer_changes(before: list, after: list) -> "list[dict]":
    """What a fresh read changed among the offers that pass: ``before`` and ``after`` are lists of candidates. New ones
    first, then those lost and why, then those whose yield moved."""
    was, now = {c.isin: c for c in before}, {c.isin: c for c in after}
    new, lost, moved = [], [], []
    for i, c in now.items():
        o = was.get(i)
        if not c.fails and (o is None or o.fails):
            new.append({"issuer": c.issuer, "isin": i, "change": "New on sale" if o is None else "Passes now", "why": "—",
                        "before": o.yld if o else None, "yield": c.yld})
        elif not c.fails and round(c.yld, 2) != round(o.yld, 2):
            moved.append({"issuer": c.issuer, "isin": i, "change": "Yield moved", "why": "—", "before": o.yld, "yield": c.yld})
    for i, o in was.items():
        if o.fails or (i in now and not now[i].fails):
            continue
        c = now.get(i)
        lost.append({"issuer": o.issuer, "isin": i, "before": o.yld, "yield": c.yld if c else None,
                     "change": "Off sale" if c is None else "Fails now", "why": "; ".join(f"{k}: {w}" for k, w in c.fails) if c else "—"})
    return [*new, *lost, *moved]


def _more(n: int, was: int) -> str:
    return "as before" if n == was else f"{abs(n - was)} {'more' if n > was else 'fewer'}"


def _offers_strip(m: dict, cands: list, where: str) -> "list[dict]":
    """When SMEST's offers were read, and the button that reads them now. Returns what changed since the list this
    session last pressed it on; kept from before the read, so leaving the page while it runs loses nothing."""
    from ui.storage import offers_missed, refresh_offers
    n, good = len(m["offers"]), sum(not c.fails for c in cands)
    lines, changed = [f"SMEST read {_read_at(m['read'])} · {plural(n, 'offer')}, {good} passing"], []
    was = st.session_state.get(_BEFORE)
    if was and m["read"] and (not was["read"] or m["read"] > was["read"]):
        changed = offer_changes(was["cands"], cands)
        lines.append(f"Since {_read_at(was['read'])} · offers {_more(n, was['offers'])}, "
                     f"passing {_more(good, sum(not c.fails for c in was['cands']))}"
                     + (f" · {plural(len(changed), 'change')} listed under Candidates" if changed and where == "pick" else ""))
    if gap := offers_missed(m["read"]):
        lines.append(gap)
    with st.container(key=f"filterbar-offers-{where}"):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", gap="small"):
            render_note(*lines)         # all of it in the box: said under it, it was loose on the page
            press = st.button("Refresh offers", key=f"offers-{where}",
                              help="Reads what SMEST has on sale now, with prices, stock and ratings; about two minutes. "
                                   "The ledger is not touched.")
        if press:
            old = st.session_state.get(_BEFORE)
            st.session_state[_BEFORE] = {"read": m["read"], "offers": n, "cands": cands}
            with st.spinner("Reading SMEST: the offers, then each bond's page. About two minutes when the list is full."):
                done, note = refresh_offers()
            if done:
                st.rerun()
            st.session_state[_BEFORE] = old             # nothing was read: what the press before it changed still stands
            post_notice("warning", "Offers not refreshed", note)
            say_here("warning", "Not refreshed", note)
    return changed


# ── Candidates ───────────────────────────────────────────────────────────────
def render_candidates_page() -> None:
    title = "Candidates — What Could We Buy Today?"
    if _no_market(title, "target", "cyan"):
        return
    p, df, live, groups, book = _ctx()
    m, cands = candidates()
    good = [c for c in cands if not c.fails]
    held = set(df["isin"]) if df is not None and len(df) else set()
    rows = [{"issuer": c.issuer, "isin": c.isin, "result": "Pass" if not c.fails else "Fail",
             "fails": "; ".join(f"{k}: {w}" for k, w in c.fails), "rating": c.grade or "—",
             "note": "; ".join(c.notes), "price": c.price, "yield": c.yld, "ely": c.ely, "coupon": c.coupon,
             "years": ((c.final - pd.Timestamp.today().date()).days / 365.25) if c.final else None,
             "stock": c.stock, "held": "Yes" if c.isin in held else "No"} for c in cands]
    t = pd.DataFrame(rows).sort_values(["result", "ely"], ascending=[False, False]).reset_index(drop=True)
    best = max(good, key=lambda c: c.ely) if good else None
    fails = pd.Series([k for c in cands for k, _w in c.fails]).value_counts()
    render_section_header(title, f"{len(good)} of SMEST's {len(cands)} monthly-interest offers on {_day(m['day'])} pass "
                          "every bond and issuer check"
                          + (f"; the best expected-loss yield is {best.ely:.2f}%, {best.issuer}" if best else "")
                          + (f". The check that rules out most is {fails.index[0]} ({fails.iloc[0]})." if len(fails)
                             else "."), icon="target", accent="cyan")
    changed = _offers_strip(m, cands, "candidates")
    render_kpi_strip([
        {"label": "Monthly-interest offers", "value": str(len(cands)), "subtext": f"of {len(m['offers'])} on SMEST",
         "color_class": "info"},
        {"label": "Pass every check", "value": str(len(good)), "subtext": "what Pick chooses from",
         "color_class": "success" if good else "warning"},
        {"label": "Best expected-loss yield", "value": fmt_points(best.ely if best else None),
         "subtext": "among those that pass",
         "tooltip": _ELY_HELP, "color_class": "neutral"},
        {"label": "Offers as of", "value": _day(m["day"]), "subtext": f"SMEST, read at {m['read'].astimezone():%H:%M} IST" if m["read"] else "SMEST, newest read", "color_class": "neutral"},
    ], key="cand-kpis")
    if changed:
        render_section_header("What Changed on SMEST", f"{plural(len(changed), 'change')} among the offers that pass: new ones, "
                              "then those lost, then yields that moved.", icon="activity", accent="cyan")
        render_table_panel(pd.DataFrame(changed)[["issuer", "change", "before", "yield", "isin", "why"]], "offer-changes", label_col="issuer",
                           context=f"SINCE {_read_at(st.session_state[_BEFORE]['read'])} · {plural(len(changed), 'change')}",
                           col_labels={"issuer": "Issuer", "isin": "ISIN", "change": "Change", "before": "Yield before", "yield": "Yield now", "why": "What fails"},
                           col_format={"before": lambda v: fmt_points(None if pd.isna(v) else v),
                                       "yield": lambda v: fmt_points(None if pd.isna(v) else v)})
    render_section_header("Offer by Offer", "Each offer with the policy's rating, price, yields and term; passing "
                          "first by expected-loss yield, then what fails for the rest.", icon="list", accent="cyan")
    t = t[["issuer", "isin", "result", "yield", "ely", "rating", "years", "price", "coupon", "stock", "held", "fails",
           "note"]]
    render_table_panel(t, "candidates", label_col="issuer",
                       context=f"OFFERS · {plural(len(t), 'offer')} · {len(good)} passing first, by expected-loss yield",
                       col_labels={"issuer": "Issuer", "isin": "ISIN", "result": "Checks", "fails": "What fails",
                                   "rating": "Rating (policy)", "note": "Note", "price": "Price per 100", "yield": "Yield",
                                   "ely": "Expected-loss yield", "coupon": "Coupon", "years": "Years left", "stock": "Stock (face)",
                                   "held": "Held"},
                       col_format={"stock": fmt_inr, "price": fmt_price, "yield": fmt_points, "ely": fmt_points,
                                   "coupon": fmt_points, "years": fmt_years}, footer=esc(
                           "Price is clean, per 100 of face. Yields are on the app's basis (SMEST quotes effective "
                           "annual; the app's is nominal, compounded monthly) and are the lowest of the quote, the yield "
                           "to maturity and the yield to each call. The expected-loss yield is the yield less the rating's haircut for losses. The "
                           f"spread check leaves out a bond yielding more than {p['spread_points']:g} points over the "
                           "day's median for its rating."))


# ── Pick ─────────────────────────────────────────────────────────────────────
def render_pick_page() -> None:
    title = "Pick — What Should This Money Buy?"
    if _no_market(title, "crosshair", "amber"):
        return
    p, df, live, groups, book = _ctx()
    if not book:
        render_section_header(title, icon="crosshair", accent="amber")
        render_no_positions("Pick")
        return
    render_section_header(title, "Give the face value to buy for one or more accounts. It is not the cash: the bonds may cost more or less than "
                          "their face, and the accrued interest is paid on top. The policy tests every set of today's "
                          "passing offers and chooses, in its own order: every rule kept, the fewest bends of the "
                          "return and credit targets, then full-size positions and the highest return, then the book's health and the "
                          "maturity ladder.", icon="crosshair", accent="amber")
    market, offered = candidates()
    strip = st.container()          # filled once the form is drawn: a refresh starts the page again, and boxes not yet drawn lose their amounts
    accounts = sorted(df["account"].unique())
    # 4.0.0: coming back from recording one of its bonds, the last pick and its amounts are still here
    # (4.6.1: of every account; the first one put back had stopped the rest, and with them the pick itself)
    if "pick-result" in st.session_state and not any(f"pick-amt-{a}" in st.session_state for a in accounts):
        for a, x in st.session_state["pick-result"][0][0]:
            if a in accounts:
                st.session_state[f"pick-amt-{a}"] = x / LAKH
    with form_panel("pick", "Face value to buy · ₹ lakh"), st.form("pick-form"):
        cols = st.columns(len(accounts), gap="small")
        for col, a in zip(cols, accounts):
            with col:
                st.session_state.setdefault(f"pick-amt-{a}", 0.0)      # not value=: with an amount put back above, Streamlit warned over the box
                st.number_input(a, min_value=0.0, max_value=500.0, step=float(p["step"]),
                                key=f"pick-amt-{a}",
                                help=f"Face value to buy for {a}, in steps of ₹{p['step']:g} lakh; 0 leaves the "
                                     "account out.")
        with form_foot("pick", "Several accounts are picked together, and never take the same stock twice."):
            go = st.form_submit_button("Pick", type="primary")
        if go and not any(st.session_state.get(f"pick-amt-{a}") for a in accounts):
            form_error("Give an amount for at least one account.", "Not picked")
    with strip:
        _offers_strip(market, offered, "pick")
    asks = [(a, float(st.session_state.get(f"pick-amt-{a}") or 0) * LAKH) for a in accounts]
    asks = [(a, x) for a, x in asks if x > 0]
    from ui.book import _signature
    # 4.13.0: the numbers as set, not as the market moves them: a new list that moved them took the pick off the page unsaid
    key = (tuple(asks), json.dumps(policy.saved_params(), sort_keys=True), json.dumps(groups, sort_keys=True))
    if go:
        if not asks:
            st.stop()
        m, cands = candidates()
        with st.spinner("Testing every set…"):
            res = policy.pick_many(book, asks, cands, p, groups, cash=cash_waiting(p))
        st.session_state["pick-result"] = (key, res, m["day"], _signature(), m["read"])
    saved = st.session_state.get("pick-result")
    if not saved or saved[0] != key:
        return
    _, res, day, made_on, read = saved
    # 4.0.0: a pick of several bonds is acted on one at a time, and each entry changes the ledger; it stays up,
    # and says its figures are from before (3.15.7 had cleared it, and the bonds still to record with it).
    if read != market["read"]:
        post_notice("warning", "Made from an earlier list", f"SMEST's offers were read again after this pick, which used those of "
                    f"{_read_at(read)}. Press Pick for one from the list of {_read_at(market['read'])}.")
    elif made_on != _signature():
        post_notice("warning", "Made before the last change", "The ledger or the sources changed after this pick, so its "
                    "before-and-after figures are from then. Press Pick for a fresh one.")
    asked = dict(saved[0][0])
    last = next((r for r in reversed(res) if r.chosen), None)
    for r in res:           # what else to know of a pick stands in its table's foot: under it, it was loose on the page
        want = asked.get(r.account, r.amount)
        notes = [_wait(df, r.account, want - r.amount, p)] if want - r.amount > 0.5 else []
        if r is last:
            notes.append("To act on it: a bond not yet in the ledger is added under Operations · Add Security (its terms fill "
                         "from the ISIN), then each buy is recorded under Operations · Record Transaction. Record them before the "
                         "next pick for any account: a pick knows only what the ledger holds.")
        _render_result(r, p, day, want, notes)
    if res:
        _ruled(res[-1])


def _wait(df: pd.DataFrame, account: str, left: float, p: dict) -> str:
    """What to do with money a pick did not place: hold it, and when the account's own payments make it a position."""
    from core.views import cashflow_projection
    need = p["position_min"] * LAKH
    cdf = cashflow_projection(df, account)[0]
    said = f"₹{left / LAKH:g} lakh is not placed. Hold it for a later pick: the offers are read again twice a day, and Refresh offers reads them at any time."
    if cdf.empty or left >= need:
        return said
    total = left + (cdf["coupon"] + cdf["principal"]).cumsum()
    hit = cdf.loc[total.values >= need, "date"]
    return said + (f" With {account}'s next interest and principal it reaches the ₹{p['position_min']:g} lakh a new "
                   f"position needs by {hit.iloc[0]:%d %b %Y} (projected, before TDS)." if len(hit) else "")


#: As the order is placed: which bond, how much, at what price; why it is good; then what else to know of it.
_LEG_ORDER = ("issuer", "isin", "amount", "units", "price", "cost", "yield", "coupon", "ely", "rating", "kind", "position",
              "stock", "ledger", "substitute")


def _render_result(r: "policy.PickResult", p: dict, day: str, asked: "float | None" = None, notes: "list[str] | tuple" = ()) -> None:
    pk = r.picker
    e = r.chosen
    if not e:
        # 3.15.0: the amount asked, not the ₹0 placed
        render_section_header(f"{r.account} — ₹{(asked or r.amount) / LAKH:g} lakh asked, nothing placed",
                              f"Nothing placed from the offers of {_day(day)}. "
                              + (("The one set tried does not keep" if r.tried == 1 else f"None of the {r.tried:,} sets tried keeps") + " every rule. The commonest reasons are below."
                                 if r.reasons else " ".join([r.note or "No set keeps every rule.", *notes])), icon="target")
        if r.reasons:      # 4.3.0: a table; it had been one long sentence of percentages under the heading
            tot = sum(n for _w, n in r.reasons)
            render_table_panel(pd.DataFrame([{"why": w, "sets": n, "share": n / tot} for w, n in r.reasons[:8]]),
                               f"pick-why-{r.account}", label_col="why",
                               context=f"{r.account} · why sets fail · commonest first",
                               col_labels={"why": "Rule broken", "sets": "Sets", "share": "Of all sets"},
                               col_format={"sets": lambda v: f"{int(v):,}", "share": lambda v: f"{v:.1%}"}, footer=esc(" ".join(notes)))
        return
    floor_ok = e.coupon >= pk.floor["coupon"] and e.yld >= pk.floor["yield"]
    nb = sum(len(v) for v in e.bends.values())
    as_yield = abs(e.coupon - e.pays) >= 0.005       # 4.6.2: the floor's figure had been shown as the coupon
    render_section_header(f"{r.account} — ₹{r.amount / LAKH:g} lakh",
                          f"{plural(len(e.legs), 'bond')} at {e.pays:.2f}% coupon and {e.yld:.2f}% yield "
                          f"({'passes' if floor_ok else 'fails'} the {pk.floor['coupon']:.2f}% · {pk.floor['yield']:.2f}% "
                          f"purchase floor), {plural(nb, 'target')} bent; chosen from {plural(r.tried, 'set')} of "
                          f"{plural(len(r.shortlist), 'passing offer')} on {_day(day)}.", icon="target")
    notes = [*([r.note] if r.note else []), *notes]
    if as_yield:
        notes.insert(0, f"The coupon is what the bonds pay. For the purchase floor alone, a bond at {p['discount_price']:g} or less "
                    f"counts its yield as its coupon, which makes this pick's {e.coupon:.2f}% there.")
    from core.db import db_query
    known = set(db_query("SELECT isin FROM securities")["isin"])
    legs = []
    for c, f in e.legs:
        sub = r.substitutes.get(c.isin)
        units = f / c.face_unit if c.face_unit else None
        legs.append({"issuer": c.issuer, "isin": c.isin,
                     "kind": "Top-up" if c.isin in pk.held_isins else "New",
                     "ledger": "Yes" if c.isin in known else "Add Security first",
                     "rating": c.grade or "—", "amount": f, "position": pk.have.get(c.isin, 0.0) + f,
                     "units": (f"{units:,.0f}" if units is not None and abs(units - round(units)) < 1e-6
                               else (f"{units:,.2f} — not whole" if units is not None else "—")),
                     "cost": f * c.price / 100, "coupon": c.coupon, "price": c.price, "yield": c.yld, "ely": c.ely,
                     "stock": c.stock,
                     "substitute": f"{sub.issuer} · {sub.isin}" if sub else "—"})
    cost = sum(x["cost"] for x in legs)
    render_kpi_strip([
        {"label": "Pick coupon · yield", "value": f"{e.pays:.2f}% · {e.yld:.2f}%",
         "subtext": f"floor {pk.floor['coupon']:.2f}% · {pk.floor['yield']:.2f}%"
                    + (f"; coupon counts as {e.coupon:.2f}%" if as_yield else ""),
         "color_class": "success" if floor_ok else "danger"},
        {"label": "Expected-loss yield", "value": fmt_points(e.ely), "subtext": "yield less rating haircut",
         "tooltip": _ELY_HELP, "color_class": "info"},
        {"label": "Cost", "value": fmt_inr_short(cost), "subtext": f"for {fmt_inr_short(r.amount)} of face, plus accrued interest",
         "color_class": "neutral"},
        {"label": "Targets bent", "value": str(nb), "subtext": "missed or made worse by this pick",
         "color_class": "warning" if nb else "success"},
    ], key=f"pick-kpis-{r.account}")
    render_sub_header("Buy")
    render_table_panel(pd.DataFrame(legs)[list(_LEG_ORDER)], f"pick-legs-{r.account}", label_col="issuer",
                       context=f"{r.account} · {plural(len(legs), 'bond')} · {fmt_inr(r.amount)} of face",
                       col_labels={"issuer": "Issuer", "isin": "ISIN", "amount": "Face", "position": "Held after", "units": "Units",
                                   "ledger": "In ledger", "kind": "Kind", "rating": "Rating", "price": "Price per 100",
                                   "yield": "Yield", "coupon": "Coupon", "ely": "Expected-loss yield", "cost": "Cost",
                                   "stock": "Stock (face)", "substitute": "Substitute"},
                       col_format={"amount": fmt_inr, "position": fmt_inr, "cost": fmt_inr, "stock": fmt_inr, "price": fmt_price,
                                   "yield": fmt_points, "coupon": fmt_points, "ely": fmt_points}, footer=esc(" ".join(notes)))
    full_f = pk._full(pk.before, e.after)
    full_a = pk._full(pk.acc_before, e.acc_after)
    rows = []
    for label, get, fm in (("Coupon", lambda m: m["coupon"], fmt_points), ("Yield", lambda m: m["yield"], fmt_points),
                           ("Expected-loss yield", lambda m: m["ely"], fmt_points), ("A- or better", lambda m: m["anchor"], fmt_points),
                           (f"{p['min_rating']} and below", lambda m: m["low"], fmt_points),
                           ("Average life", lambda m: m["life"], fmt_years)):
        rows.append({"metric": label, **{k: fm(get(m)) for k, m in (("fam_before", pk.before), ("fam_after", full_f),
                                                                     ("acc_before", pk.acc_before),
                                                                     ("acc_after", full_a))}})
    for i, (lo, hi) in enumerate(p["buckets"]):
        rows.append({"metric": f"Due in {lo}–{hi} months", **{k: fmt_points(m["buckets"][i]) for k, m in
                                                       (("fam_before", pk.before), ("fam_after", full_f),
                                                        ("acc_before", pk.acc_before), ("acc_after", full_a))}})
    for c, _ in e.legs:
        rows.append({"metric": c.issuer, **{k: fmt_points(m["issuer"].get(c.issuer, 0.0)) for k, m in
                                            (("fam_before", pk.before), ("fam_after", full_f),
                                             ("acc_before", pk.acc_before), ("acc_after", full_a))}})
    render_sub_header("Before and after")
    render_table_panel(pd.DataFrame(rows)[["metric", "acc_before", "acc_after", "fam_before", "fam_after"]], f"pick-ba-{r.account}", label_col="metric",
                       context=f"{r.account} · FAMILY · shares of face; issuers last"
                               + (f" · issuers and {p['min_rating']} of bonds and repaid money" if pk.cash + pk.others else ""),
                       col_labels={"metric": "Measure", "fam_before": "Family before", "fam_after": "Family after",
                                   "acc_before": f"{r.account} before", "acc_after": f"{r.account} after"})
    # The name first, as in every table here: led by the bare order number, the table opened on a blank-looking gutter.
    # 4.6.2: in what each target measures; the score the search weighs had been shown as points
    bends = [{"target": n.replace("ELY", "expected-loss yield"), "order": o, "bend": "{:.2f} {}".format(*policy.bend_points(n, b, p))}
             for o, bs in sorted(e.bends.items()) for n, b in bs]
    if bends:
        render_sub_header("Targets bent")
        render_table_panel(pd.DataFrame(bends)[["target", "bend", "order"]], f"pick-bends-{r.account}", label_col="target",
                           context=f"{r.account} · {plural(len(bends), 'target')} · orders 1–2 (ladder) weigh after return",
                           col_labels={"order": "Policy order", "target": "Target", "bend": "Worse by"})


def _ruled(r: "policy.PickResult") -> None:
    if not r.ruled_out:
        return
    t = pd.DataFrame([{"issuer": c.issuer, "isin": c.isin, "yield": c.yld, "why": why} for c, why in r.ruled_out])
    t = t.sort_values("yield", ascending=False).reset_index(drop=True)
    render_section_header("Left Out", f"{plural(len(t), 'offer')} failed a bond or issuer check, so no pick could "
                          "use them; highest yield first.", icon="list")
    render_table_panel(t, "pick-ruled", label_col="issuer",
                       context=f"LEFT OUT · {plural(len(t), 'offer')} · highest yield first",
                       col_labels={"issuer": "Issuer", "isin": "ISIN", "yield": "Yield", "why": "Why"},
                       col_format={"yield": fmt_points})
