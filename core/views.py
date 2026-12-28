# -*- coding: utf-8 -*-
"""
Nivesa — the views the UI reads: every aggregate the 2.8.0 dashboard computed inline, lifted into
pure functions, plus the shell's data (tape, command bar, freshness chip, notices, rail readout).

The aggregate bodies are the 2.8.0 ``page_dashboard`` / ``page_view_transactions`` /
``page_securities_master`` statements, verbatim: every statement line in the lifted functions below
appears character-for-character in ``tests/golden/app_2_8_0.py`` (``tests/test_source_identity.py``
asserts it). Lines that only adapt a statement to a function boundary (a parameter default, a
``return``) carry ``# seam``. ``tests/test_golden.py`` checks their output against the original code
path's values, captured with the date frozen.

Nothing here draws. ``date`` is a module global on purpose: the golden test freezes it.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from core.bonds import calc_days_to_maturity, generate_amortizing_schedule
from core.book import MATURITY_BUCKET_ORDER, _maturity_bucket, get_transaction_ledger_dataframe
from core.db import db_query
from core.config import FREQ_MAP, said
from core.formatting import fmt_inr, fmt_inr_short, fmt_pct

__all__ = [
    "add_weight_columns", "capital_allocation", "issuer_concentration", "positions_table", "positions_export",
    "maturity_ladder", "maturity_rows", "cashflow_projection", "cashflow_totals", "nearterm_cashflows",
    "issuer_detail", "ledger_tab", "ledger_page", "securities_master", "account_options",
    "allocation_by_bucket", "matured_mask", "maturing_soon", "tape_items", "command_bar", "book_notices",
    "is_empty_book", "due_repayment_notices", "repayment_mismatch_notices", "principal_ladder", "past_cashflows", "retired_positions",
    "FORWARD_WINDOW_MONTHS", "forward_window_end", "in_forward_window", "CONCENTRATION_CAUTION",
    "CONCENTRATION_DANGER", "concentration_tier", "top_issuers", "top_share", "next_maturities",
]


# ═══════════════════════════════════════════════════════════════════════
# DASHBOARD AGGREGATES (2.8.0 page_dashboard, lifted verbatim)
# ═══════════════════════════════════════════════════════════════════════

def add_weight_columns(df):
    """The cost-weighting helper columns every grouped yield reads (mutates and returns ``df``)."""
    # Precompute weighted-yield helper columns (used across tabs)
    df['ny_c'] = df['nominal_yield'] * df['cost_basis']
    # YTC weighting excludes N/A (ytc<=0) positions from BOTH the numerator and
    # the denominator, matching the headline Weighted YTC. Zeroing only one side
    # would let a negative/NA position corrupt the group average.
    df['ytc_c'] = (df['yield_to_cost'] * df['cost_basis']).where(df['yield_to_cost'] > 0, 0.0)
    df['ytc_valid_c'] = df['cost_basis'].where(df['yield_to_cost'] > 0, 0.0)
    return df  # seam


def account_options(df):
    """The account filter's options: 'All' then the accounts that hold a position."""
    return ['All'] + sorted(df['account'].unique().tolist())  # seam


def capital_allocation(df):
    """Capital by account (positive cost basis only). Empty frame when nothing has a positive cost."""
    sb = df[df['cost_basis'] > 0].copy()
    if sb.empty:  # seam
        return pd.DataFrame()  # seam
    # Use positive-cost-basis total for accurate weight calculation
    total_cost_alloc = sb['cost_basis'].sum()
    acct_agg = sb.groupby('account').agg(
        Cost=('cost_basis', 'sum'),
        Face=('position_face_value', 'sum'),
        NY=('ny_c', 'sum'),
        YC=('ytc_c', 'sum'),
        ValidC=('ytc_valid_c', 'sum'),
        Pos=('bond_id', 'count'),
        Issuers=('issuer', 'nunique'),
        Inc=('annual_coupon_income', 'sum'),
    ).reset_index()
    acct_agg['Wt'] = acct_agg['Cost'] / total_cost_alloc if total_cost_alloc > 0 else 0
    acct_agg['NY'] = acct_agg.apply(lambda r: r['NY'] / r['Cost'] if r['Cost'] > 0 else 0, axis=1)
    acct_agg['YC'] = acct_agg.apply(lambda r: r['YC'] / r['ValidC'] if r['ValidC'] > 0 else 0, axis=1)
    acct_agg = acct_agg.sort_values('Cost', ascending=False)
    return acct_agg  # seam


def issuer_concentration(df, conc_filter='All'):  # seam
    """Cost by issuer within the account filter, heaviest first (the Concentration Risk table)."""
    conc_df = df if conc_filter == 'All' else df[df['account'] == conc_filter]
    total_cost_conc = conc_df['cost_basis'].sum()

    ir = conc_df.groupby('issuer').agg(
        Cost=('cost_basis', 'sum'),
        Face=('position_face_value', 'sum'),
        NY=('ny_c', 'sum'),
        YC=('ytc_c', 'sum'),
        ValidC=('ytc_valid_c', 'sum'),
        Pos=('bond_id', 'count'),
    ).reset_index()
    ir['Wt'] = ir['Cost'] / total_cost_conc if total_cost_conc > 0 else 0
    ir['NY'] = ir.apply(lambda r: r['NY'] / r['Cost'] if r['Cost'] > 0 else 0, axis=1)
    ir['YC'] = ir.apply(lambda r: r['YC'] / r['ValidC'] if r['ValidC'] > 0 else 0, axis=1)
    ir = ir.sort_values('Cost', ascending=False)
    return ir  # seam


def positions_table(df, acct_filter='All'):  # seam
    """The positions within the account filter, largest cost first."""
    filtered = df if acct_filter == 'All' else df[df['account'] == acct_filter]
    filtered = filtered.sort_values('cost_basis', ascending=False)
    return filtered  # seam


def with_interest_paid(filtered, paid):
    """The positions with ``interest_received`` as the coupons each was paid (``past_cashflows``, "not received" ones
    marked ``missing``). Interest is worked out, not recorded, so the export's column read 0 on every row while the
    page named the sum (4.9.1)."""
    got = paid[~paid["missing"].astype(bool)] if "missing" in paid else paid
    got = got.groupby(["isin", "account"])["coupon"].sum() if len(got) else {}
    return filtered.assign(interest_received=[round(float(got.get(k, 0.0)), 2)
                                              for k in zip(filtered["isin"], filtered["account"])])


def positions_export(filtered):
    """The positions CSV export frame (yields scaled to percent to match their '(%)' labels)."""
    export_cols = [
        'issuer', 'isin', 'account', 'credit_rating', 'current_units',
        'cost_basis', 'position_face_value', 'nominal_yield', 'yield_to_cost',
        'macaulay_duration', 'modified_duration', 'maturity_date',
        'annual_coupon_income', 'interest_received', 'days_to_maturity',
    ]
    col_map = {
        'issuer': 'Issuer', 'isin': 'ISIN', 'account': 'Account',
        'credit_rating': 'Rating', 'current_units': 'Units',
        'cost_basis': 'Cost Basis', 'position_face_value': 'Face Value',
        'nominal_yield': 'Coupon Rate (%)', 'yield_to_cost': 'YTC (%)',
        'macaulay_duration': 'Mac Duration', 'modified_duration': 'Mod Duration',
        'maturity_date': 'Maturity Date', 'annual_coupon_income': 'Annual Income',
        'interest_received': 'Interest Received', 'days_to_maturity': 'Days Left'
    }
    exp = filtered[export_cols].copy()
    exp['maturity_date'] = pd.to_datetime(exp['maturity_date']).dt.strftime('%Y-%m-%d')
    # Yield columns are stored as decimal fractions; the export labels
    # them '(%)', so scale to percent to match the label.
    exp['nominal_yield'] = (exp['nominal_yield'] * 100).round(4)
    exp['yield_to_cost'] = (exp['yield_to_cost'] * 100).round(4)
    exp = exp.rename(columns=col_map)
    return exp  # seam


def maturity_ladder(df, mat_filter='All'):  # seam
    """``(mat_df, bucket_agg)``: positions tagged with their ladder bucket (``mb``), and cost / face /
    count per bucket for the buckets that hold something, in ladder order."""
    mat_df = df.copy() if mat_filter == 'All' else df[df['account'] == mat_filter].copy()

    _today_ts = pd.Timestamp(date.today())
    mat_df['mb'] = mat_df.apply(
        lambda p: _maturity_bucket(
            p['days_to_maturity'],
            matured=pd.to_datetime(p['maturity_date']) < _today_ts,
        ),
        axis=1,
    )
    # Only show buckets that actually hold something, in ladder order.
    present = [b for b in MATURITY_BUCKET_ORDER if (mat_df['mb'] == b).any()]
    bucket_agg = (
        mat_df.groupby('mb')
        .agg(Cost=('cost_basis', 'sum'), Face=('position_face_value', 'sum'), N=('bond_id', 'count'))
        .reindex(present)
        .fillna(0)
    )
    return mat_df, bucket_agg  # seam


def maturity_rows(mat_df):
    """The ladder table's rows: bucket by bucket in ladder order, soonest first within a bucket."""
    parts = []  # seam
    for bucket in MATURITY_BUCKET_ORDER:
        parts.append(mat_df[mat_df['mb'] == bucket].sort_values('days_to_maturity'))  # seam
    return pd.concat(parts) if parts else mat_df.iloc[0:0]  # seam


def _day(v):
    """An interest day from the positions frame (pandas holds a missing one as NaN) → int or None."""
    return None if v is None or pd.isna(v) else int(v)


def _recent_lots(today: "date | None" = None) -> dict:
    """``{(bond_id, account): [(trade_date, units, accrued on the contract note)]}`` for the buys and sales
    of the last year and a bit: the ones that can fall inside the running interest period."""
    from core.extras import trade_details
    today = today or date.today()
    tx = db_query("SELECT transaction_id, bond_id, account, trade_date, units FROM transactions WHERE "
                  "transaction_type IN ('Buy','Sell') AND trade_date > ?", ((today - timedelta(days=400)).isoformat(),))
    td = trade_details()
    note = {} if td.empty else dict(zip(td["transaction_id"], td["accrued_paid"]))
    out: dict = {}
    for r in tx.itertuples():
        out.setdefault((r.bond_id, r.account), []).append(
            (pd.Timestamp(r.trade_date).date(), float(r.units), note.get(r.transaction_id)))
    return out


def ex_interest(schedule: list, p, lots) -> list:
    """Take out of each projected coupon the bonds that settle inside its record window (3.9.10).

    Bonds settled within RECORD_DAYS of a coupon go ex-interest: the coupon is paid to whoever held them
    on the record date. The history (``past_cashflows``) always counted coupons this way, but the
    projection paid every coupon on the whole position — a purchase settled three days before a coupon
    was shown receiving it, though that coupon is the seller's. A sale inside the
    window works the other way: the seller still receives that coupon on the bonds sold. ``lots`` are the
    position's recent (date, units[, accrued]) — buys positive, sales negative; core.bonds.entitled decides.
    A date left with nothing to pay is dropped."""
    from core.bonds import entitled
    units = float(p['current_units'])
    if not lots or units <= 1e-9:
        return schedule
    for cf in schedule:
        if cf.get('coupon', 0) <= 0:
            continue
        d = pd.Timestamp(cf['date']).date()
        ps = cf.get('start') or d
        late = sum(lot[1] for lot in lots) - entitled(lots, ps, d)
        if abs(late) > 1e-9:
            share = max(units - late, 0.0) / units
            cf['coupon'] = cf['coupon'] * share
            cf['total'] = cf['coupon'] + cf.get('principal', 0.0)
    return [cf for cf in schedule if cf['total'] > 0.005]


def _coupons_after_exit(df, recent, flt='All') -> list:
    """The coupon still to come on bonds sold in full inside its record window (4.7.0): the position has left the
    book, but the seller was the holder on the record date and is paid it — also when it was the account's only
    one (4.7.1). ``flt`` is the account asked for."""
    from core.bonds import entitled, generate_amortizing_schedule as project
    from core.schedule import bond_steps, coupon_days, schedules
    held = set(zip(df['bond_id'], df['account'])) if len(df) else set()
    gone = [k for k, lots in recent.items() if k not in held and flt in ('All', k[1]) and any(lot[1] < 0 for lot in lots)]
    if not gone:
        return []
    secs = db_query("SELECT * FROM securities LEFT JOIN security_metadata USING (bond_id)").set_index("bond_id")
    tx = db_query("SELECT bond_id, account, trade_date, units FROM transactions WHERE transaction_type IN ('Buy','Sell')")
    steps, days, plans, today, out = bond_steps(), coupon_days(), schedules(), date.today(), []
    for bid, acct in gone:
        s, lots = secs.loc[bid], list(recent[(bid, acct)])
        whole = tx[(tx["bond_id"] == bid) & (tx["account"] == acct)]["units"].sum()
        old = whole - sum(lot[1] for lot in lots)            # bought before ``recent`` reaches back
        if abs(whole) > 1e-9:
            continue
        proj = project(s["face_value"], s["coupon_rate"], s["frequency"], s["maturity_date"], 0, 0,
                       principal_plan=plans.get(bid), coupon_day=days.get(bid),
                       coupon_dc=s["day_count"] if pd.notna(s["day_count"]) else "Actual/365",
                       issue_date=s["issue_date"], paid_steps=[(d, a) for d, a in steps.get(bid, []) if d <= today])
        cf = next((c for c in proj if c['start'] is not None), None)
        units = 0.0 if cf is None else old + entitled(lots, cf['start'], cf['date'])
        if units > 1e-9 and cf['coupon'] * units > 0.005:
            out.append({'date': cf['date'], 'coupon': cf['coupon'] * units, 'principal': 0.0,
                        'total': cf['coupon'] * units, 'type': 'Coupon', 'issuer': s['issuer'], 'account': acct,
                        'isin': s['isin']})
    return out


def cashflow_projection(df, cf_filter='All'):  # seam
    """``(cdf, mcf, has_amort)``: every projected future cashflow (one row per position-date, with
    issuer/account), the monthly coupon/principal series, and whether any position amortizes.
    ``cdf``/``mcf`` are empty frames when nothing is projected."""
    cf_df = df if cf_filter == 'All' else df[df['account'] == cf_filter]

    # No recorded-receipt dedup is needed here: transaction dates are
    # capped at today (date_input max_value) while the projected schedule
    # emits only strictly-future dates, so the two sets can never overlap.
    # A dedup-by-exact-date block previously here was provably dead code.
    all_cf = []
    has_amort = False
    recent = _recent_lots()  # seam
    for _, p in cf_df.iterrows():
        # One projection entry point for every position — the SAME stream
        # the duration engine discounts. generate_amortizing_schedule steps
        # the balance down when a cadence was inferred and degenerates to a
        # bullet when it wasn't, so the two views can no longer diverge.
        if p['principal_repaid'] > 0 or p.get('principal_plan'):
            has_amort = True
        schedule = generate_amortizing_schedule(
            p['position_face_value'], p['coupon_rate'], p['frequency'],
            p['maturity_date'], p['amort_installment'], p['amort_months'],
            principal_plan=p.get('principal_plan'),
            coupon_day=_day(p.get('coupon_day')), coupon_dc=p.get('day_count'),
            issue_date=p.get('issue_date'), paid_steps=p.get('paid_steps'),
        )
        schedule = ex_interest(schedule, p, recent.get((p['bond_id'], p['account']), []))  # seam
        for cf in schedule:
            cf.pop('start', None)
            cf['issuer'] = p['issuer']
            cf['account'] = p['account']
            cf['isin'] = p['isin']          # 3.7.1: issuer and account do not name a bond (15 issuers hold several)
            all_cf.append(cf)

    all_cf += _coupons_after_exit(cf_df, recent, cf_filter)
    if not all_cf:  # seam
        return pd.DataFrame(), pd.DataFrame(), has_amort  # seam
    cdf = pd.DataFrame(all_cf)
    cdf['date'] = pd.to_datetime(cdf['date'])
    cdf = cdf.sort_values('date')
    cdf['mo'] = cdf['date'].dt.to_period('M')

    mcf = cdf.groupby('mo').agg(
        Coupon=('coupon', 'sum'), Principal=('principal', 'sum'),
    ).reset_index()
    mcf['ms'] = mcf['mo'].astype(str)
    return cdf, mcf, has_amort  # seam


def cashflow_totals(cdf):
    """``(future coupons, principal due, total future cashflow)`` over a projection."""
    total_cpn = cdf['coupon'].sum()
    total_prin = cdf['principal'].sum()
    return total_cpn, total_prin, total_cpn + total_prin  # seam


def nearterm_cashflows(cdf):
    """The projected cashflows dated within the next 365 days."""
    cutoff = pd.to_datetime(date.today() + timedelta(days=365))
    n12 = cdf[cdf['date'] <= cutoff]
    return n12  # seam


def issuer_detail(df, iss_filter='All'):  # seam
    """Cost / face / yields / units / income by (issuer, ISIN) within the filter, heaviest first."""
    iss_df = df if iss_filter == 'All' else df[df['account'] == iss_filter]

    idd = iss_df.groupby(['issuer', 'isin']).agg(
        Cost=('cost_basis', 'sum'),
        Face=('position_face_value', 'sum'),
        NY=('ny_c', 'sum'),
        YC=('ytc_c', 'sum'),
        ValidC=('ytc_valid_c', 'sum'),
        Units=('current_units', 'sum'),
        Inc=('annual_coupon_income', 'sum'),
    )
    total_cost_iss = iss_df['cost_basis'].sum()
    idd['Wt'] = idd['Cost'] / total_cost_iss if total_cost_iss > 0 else 0
    idd['NY'] = idd.apply(lambda r: r['NY'] / r['Cost'] if r['Cost'] > 0 else 0, axis=1)
    idd['YC'] = idd.apply(lambda r: r['YC'] / r['ValidC'] if r['ValidC'] > 0 else 0, axis=1)
    idd = idd.sort_values('Cost', ascending=False)
    return idd  # seam


def ledger_tab(led_filter='All'):  # seam
    """The dashboard's Transaction Ledger tab: every transaction with its security, newest first."""
    ltdf = get_transaction_ledger_dataframe()
    filt_ledger = ltdf if led_filter == 'All' else ltdf[ltdf['account'] == led_filter]
    return filt_ledger  # seam


# ═══════════════════════════════════════════════════════════════════════
# LEDGER & SECURITIES PAGES (2.8.0 page_view_transactions / page_securities_master)
# ═══════════════════════════════════════════════════════════════════════

def ledger_page(filter_acct='All', filter_type='All', filter_search=''):  # seam
    """The Transaction Ledger page's query: account / type / issuer-search filters, newest first.
    Raw rows (``trade_date`` as stored); the page formats them."""
    query = (
        "SELECT t.trade_date, s.issuer, s.isin, t.account, t.transaction_type, "
        "t.units, t.price, t.amount, t.notes "
        "FROM transactions t JOIN securities s ON t.bond_id=s.bond_id WHERE 1=1"
    )
    params = []
    if filter_acct != 'All':
        query += " AND t.account=?"
        params.append(filter_acct)
    if filter_type != 'All':
        query += " AND t.transaction_type=?"
        params.append(filter_type)
    if filter_search:
        query += " AND s.issuer LIKE ?"
        params.append(f"%{filter_search}%")
    query += " ORDER BY t.trade_date DESC"

    ledger = db_query(query, tuple(params))
    return ledger  # seam


def securities_master(sm_type='All', sm_rating='All', sm_search=''):  # seam
    """The securities registry joined with its metadata, by issuer, under the page's filters; ``days``
    is days to maturity (floored at 0, as displayed). Empty frame when nothing is registered."""
    secs = db_query(
        "SELECT s.*, m.bond_type, m.credit_rating, m.sector, m.listing "
        "FROM securities s LEFT JOIN security_metadata m ON s.bond_id=m.bond_id "
        "ORDER BY s.issuer"
    )
    if secs.empty:  # seam
        return secs  # seam
    filtered_secs = secs.copy()
    if sm_type != 'All':
        filtered_secs = filtered_secs[filtered_secs['bond_type'] == sm_type]
    if sm_rating != 'All':
        filtered_secs = filtered_secs[filtered_secs['credit_rating'] == sm_rating]
    if sm_search:
        filtered_secs = filtered_secs[filtered_secs['issuer'].str.contains(sm_search, case=False, na=False, regex=False)]  # seam
    filtered_secs['days'] = [calc_days_to_maturity(m) for m in filtered_secs['maturity_date']]  # seam
    return filtered_secs  # seam


# ═══════════════════════════════════════════════════════════════════════
# ANALYTICS SLICES — new in 3.0: windows, top-N and the concentration lines over the aggregates
# above. Slicing and classification only; every amount is one the lifted functions computed.
# ═══════════════════════════════════════════════════════════════════════

#: The Cashflows page's FORWARD windows, in calendar months. A window of n months is this month and
#: the n − 1 that follow (3M on 10 Nov = Nov · Dec · Jan), so each bar it keeps is a whole month of
#: the projection exactly as ``cashflow_projection`` summed it. "ALL" (any other key) keeps every month.
FORWARD_WINDOW_MONTHS = {"3M": 3, "6M": 6, "1Y": 12, "2Y": 24}


def forward_window_end(tf):
    """The first calendar month AFTER forward window ``tf`` (a monthly ``pd.Period``); None = no cut."""
    n = FORWARD_WINDOW_MONTHS.get(tf)
    if n is None:
        return None
    return pd.Timestamp(date.today()).to_period("M") + n


def in_forward_window(frame, tf):
    """The rows of a projection frame — ``cdf`` or ``mcf`` from ``cashflow_projection``, both carry the
    month ``mo`` — inside forward window ``tf``, unchanged. The projection itself is untouched."""
    end = forward_window_end(tf)
    if end is None or frame is None or frame.empty:
        return frame
    return frame[frame["mo"] < end]


#: Issuer concentration lines, as a share of cost basis within the account filter: caution from 5%,
#: danger from 10%. Below the caution line an issuer is unremarkable.
CONCENTRATION_CAUTION = 0.05
CONCENTRATION_DANGER = 0.10


def concentration_tier(weight) -> str:
    """``"danger"`` at or above the danger line, ``"caution"`` at or above the caution line, else
    ``"neutral"`` (a missing weight is neutral)."""
    try:
        w = round(float(weight), 12)
    except (TypeError, ValueError):
        return "neutral"
    if w != w:
        return "neutral"
    if w >= CONCENTRATION_DANGER:
        return "danger"
    if w >= CONCENTRATION_CAUTION:
        return "caution"
    return "neutral"


def top_issuers(ir, n: int = 15):
    """The ``n`` heaviest rows of an ``issuer_concentration`` frame (it is already heaviest first)."""
    return ir.head(n)


def top_share(ir, n: int = 5) -> float:
    """The combined share of cost of the ``n`` heaviest issuers: their ``Wt``, added."""
    if ir is None or ir.empty:
        return 0.0
    return float(ir["Wt"].head(n).sum())


def next_maturities(df) -> pd.DataFrame:
    """The live positions that mature next — the maturity ladder's own rows (``maturity_ladder`` /
    ``maturity_rows``) outside the Matured bucket, on the soonest maturity date. Empty when nothing
    is left to mature."""
    mat_df, _ = maturity_ladder(df)
    rows = maturity_rows(mat_df)
    live = rows[rows["mb"] != "Matured"]
    if live.empty:
        return live
    when = pd.to_datetime(live["maturity_date"])
    return live[when == when.min()]


# ═══════════════════════════════════════════════════════════════════════
# SHELL DATA — new in 3.0 (presentation of the numbers above; no new maths)
# ═══════════════════════════════════════════════════════════════════════

def is_empty_book(df) -> bool:
    """True when the ledger holds no live position (cold start)."""
    return df is None or df.empty


def allocation_by_bucket(df) -> pd.DataFrame:
    """Cost basis by account × ladder bucket (accounts as rows, buckets as ladder-ordered columns), by WHEN
    THE PRINCIPAL COMES BACK — the Maturity page's ``principal_ladder``, per account (3.8.0: this read the
    final-maturity ladder, so the Overview and the Maturity page answered one question two ways)."""
    rows = {a: principal_ladder(df, a)["Cost"] for a in sorted(df["account"].unique())}
    pv = pd.DataFrame(rows).T.fillna(0.0)
    cols = [b for b in MATURITY_BUCKET_ORDER if b in pv.columns]
    pv = pv[cols]
    pv.index.name = "account"
    return pv.loc[pv.sum(axis=1).sort_values(ascending=False).index]


def matured_mask(df) -> pd.Series:
    """Positions past maturity that still carry face outstanding — the ladder's own ``matured`` test
    (maturity strictly before today) on a live position."""
    today_ts = pd.Timestamp(date.today())
    return (pd.to_datetime(df["maturity_date"]) < today_ts) & (df["position_face_value"] > 0)


def maturing_soon(df, days: int = 30) -> pd.DataFrame:
    """Live positions maturing within ``days`` (not yet matured), soonest first."""
    m = matured_mask(df)
    soon = df[~m & (pd.to_datetime(df["maturity_date"]) >= pd.Timestamp(date.today()))
              & (df["days_to_maturity"] <= days)]
    return soon.sort_values("days_to_maturity")


def tape_items(df, limit: int = 18) -> list[dict]:
    """The next projected cashflows for the running tape, nearest first: one item per (date, issuer,
    leg) — coupon legs ``CPN``, principal legs ``PRIN`` — summed across the accounts that hold it.
    Read from the same projection the Cashflows page draws (``cashflow_projection``)."""
    if is_empty_book(df):
        return []
    cdf, _, _ = cashflow_projection(df)
    if cdf.empty:
        return []
    g = cdf.groupby(["date", "issuer"], sort=True).agg(coupon=("coupon", "sum"), principal=("principal", "sum"))
    out: list[dict] = []
    for (d, issuer), r in g.iterrows():
        for leg, amt in (("CPN", r["coupon"]), ("PRIN", r["principal"])):
            if amt > 0:
                out.append({"date": pd.Timestamp(d).strftime("%d %b").upper(), "issuer": str(issuer).upper(),
                            "amount": fmt_inr(amt).replace(".00", ""), "leg": leg, "iso": pd.Timestamp(d).date()})
        if len(out) >= limit:
            break
    return out[:limit]


def command_bar(df, totals: dict) -> dict:
    """Everything the command bar prints, computed once: the book's value (cost basis), its yield,
    duration, position count, as-of date and the maturity chip."""
    today = date.today()
    asof = today.strftime("%d %b %Y")
    if is_empty_book(df):
        return {"value": "—", "yield": "—", "duration": "—", "positions": "0", "as_of": asof,
                "chip": ("NO POSITIONS", "neutral"), "matured": 0}
    wytc = totals.get("Weighted YTC", 0) or 0
    mac = totals.get("Weighted Mac Duration", 0) or 0
    n_matured = int(matured_mask(df).sum())
    return {
        "value": fmt_inr_short(totals["Total Cost Basis"]),
        "yield": fmt_pct(wytc) if wytc > 0 else "—",
        "duration": f"{mac:.2f}Y" if mac > 0 else "—",
        "positions": str(int(totals["Num Positions"])),
        "as_of": asof,
        "chip": ("CURRENT", "success") if n_matured == 0 else (f"{n_matured} MATURED", "warning"),
        "matured": n_matured,
    }


def book_notices(df, exclude=()) -> list[dict]:
    """The book's standing notices: matured positions still carrying face (warning) and positions
    maturing within 30 days (info). Each names the positions and the fix. ``exclude`` — (bond_id, account)
    pairs whose redemption the Repayments-due notice already lists (3.6.0: one warning per position, the
    one that can record it)."""
    if is_empty_book(df):
        return []
    notices: list[dict] = []
    m = df[matured_mask(df)].sort_values("maturity_date")
    if len(exclude):
        m = m[[(b, a) not in set(exclude) for b, a in zip(m["bond_id"], m["account"])]]
    if not m.empty:
        names = "; ".join(f"{r['issuer']} ({r['account']}, {pd.to_datetime(r['maturity_date']):%d %b %Y})"
                          for _, r in m.iterrows())
        n = len(m)
        notices.append({
            "kind": "warning", "title": "Matured, not redeemed",
            "body": (f"{n} position{'s' if n != 1 else ''} past maturity still carr{'y' if n != 1 else 'ies'} "
                     f"{fmt_inr(m['position_face_value'].sum())} of face: {names}. Record the principal "
                     f"repayment under Operations · Record Transaction to take {'it' if n == 1 else 'them'} off the book."),
        })
    s = maturing_soon(df)
    if not s.empty:
        names = "; ".join(f"{r['issuer']} ({r['account']}, {pd.to_datetime(r['maturity_date']):%d %b %Y})"
                          for _, r in s.iterrows())
        n = len(s)
        notices.append({
            "kind": "info", "title": "Maturing within 30 days",
            "body": f"{n} position{'s' if n != 1 else ''} · {fmt_inr(s['position_face_value'].sum())} of face: "
                    f"{names}.",
        })
    return notices


def repayment_mismatch_notices() -> list[dict]:
    """Repayments whose amount is not the per-bond principal times the bonds the ledger says were held that day
    (4.7.1): a purchase back-dated, or its units corrected, after the repayment was recorded leaves it covering the
    old number of bonds. What the bank paid is the user's to say, so it is named, not rewritten."""
    from core.schedule import units_on
    reps = db_query("SELECT t.bond_id, t.account, t.trade_date, t.price, t.amount, s.issuer, s.isin FROM transactions t "
                    "JOIN securities s USING (bond_id) WHERE t.transaction_type='Principal_Repayment' ORDER BY t.trade_date")
    off = []
    for r in reps.itertuples():
        day = pd.Timestamp(r.trade_date).date()
        held = units_on(r.bond_id, r.account, day)
        want = held * float(r.price)
        if abs(want - float(r.amount)) > 1.0 + 0.005 * held:
            off.append(f"{r.issuer} {r.isin} ({r.account}, {day:%d %b %Y}): {fmt_inr(r.amount)} recorded, "
                       f"{fmt_inr(want)} for the {held:,.0f} bond{'' if held == 1 else 's'} held")
    if not off:
        return []
    return [{"kind": "warning", "title": "Repayments that do not fit the bonds held",
             "body": "; ".join(off) + ". The bonds held on those dates were changed after the repayment was recorded. Correct "
                     "the amount, or the purchase, under Records · Edit Transaction."}]


def due_repayment_notices() -> list[dict]:
    """The rail's caveat for scheduled instalments past their date with nothing recorded (core.schedule)."""
    from core.schedule import due_unrecorded
    due = due_unrecorded(date.today())
    if due.empty:
        return []
    per = due.groupby(["issuer", "isin"]).agg(n=("due_date", "nunique"), amt=("amount", "sum")).reset_index()
    names = "; ".join(f"{r['issuer']} {r['isin']} ({r['n']} date{'s' if r['n'] != 1 else ''}, {fmt_inr(r['amt'])})"
                      for _, r in per.iterrows())
    return [{"kind": "warning", "title": "Repayments due",
             "body": f"{fmt_inr(due['amount'].sum())} of scheduled principal has no entry: {names}. Check your "
                     f"bank statement, then record them under Operations · Record Transaction."}]


def principal_ladder(df, flt='All'):
    """Face and cost per ladder bucket by WHEN THE PRINCIPAL COMES BACK (3.5.0): each position's projected
    principal flows (instalments and the final redemption — the stream the Cashflows page shows) land in
    the bucket of their own date, and its cost is spread over them in proportion; a position past maturity
    still carrying face sits in Matured. For a bullet bond this is the 2.8.0 ladder exactly; for a bond
    that repays in instalments it is where its capital actually returns. Indexed in ladder order by the
    buckets that hold something; columns Cost, Face, N (positions with principal in the bucket)."""
    sub = df if flt == 'All' else df[df['account'] == flt]
    today = date.today()
    mat = matured_mask(sub)
    rows = []                                   # (bucket, cost, face, position key)
    for _, p in sub.iterrows():
        pkey = (p['bond_id'], p['account'])
        if mat.loc[p.name]:
            rows.append(("Matured", p['cost_basis'], p['position_face_value'], pkey))
            continue
        flows = [(cf['date'], cf['principal']) for cf in generate_amortizing_schedule(
            p['position_face_value'], p['coupon_rate'], p['frequency'], p['maturity_date'],
            p['amort_installment'], p['amort_months'], principal_plan=p.get('principal_plan'),
            coupon_day=_day(p.get('coupon_day')), coupon_dc=p.get('day_count'), issue_date=p.get('issue_date'),
        ) if cf['principal'] > 0]
        if not flows and p['position_face_value'] > 0:
            flows = [(today, p['position_face_value'])]     # 3.15.7: it matures today — due now, not gone
        total = sum(a for _d, a in flows)
        for d, a in flows:
            share = a / total if total > 0 else 0.0
            rows.append((_maturity_bucket((d - today).days), p['cost_basis'] * share, a, pkey))
    if not rows:
        return pd.DataFrame(columns=["Cost", "Face", "N"])
    t = pd.DataFrame(rows, columns=["mb", "Cost", "Face", "pos"])
    present = [b for b in MATURITY_BUCKET_ORDER if (t['mb'] == b).any()]
    return t.groupby('mb').agg(Cost=('Cost', 'sum'), Face=('Face', 'sum'), N=('pos', 'nunique')).reindex(present)


# ═══════════════════════════════════════════════════════════════════════
# HISTORY (3.7.0): what the book has already paid, and what has left it
# ═══════════════════════════════════════════════════════════════════════

def _ledger_frames():
    """(securities with their terms, transactions) — the raw ledger the history is read from."""
    from core.schedule import coupon_days
    secs = db_query("SELECT s.bond_id, s.issuer, s.isin, s.maturity_date, s.frequency, s.coupon_rate, s.face_value, "
                    "m.day_count, m.issue_date FROM securities s LEFT JOIN security_metadata m USING (bond_id)")
    tx = db_query("SELECT transaction_id, bond_id, account, trade_date, transaction_type, units, price, amount "
                  "FROM transactions")
    if not secs.empty:
        days = coupon_days()
        secs["coupon_day"] = secs["bond_id"].map(days)
    return secs, tx


def past_cashflows(flt='All', days: int = 365) -> pd.DataFrame:
    """Every payment the book received in the last ``days`` days, oldest first, in the Nearterm table's
    columns (date, issuer, account, type, coupon, principal, total).

    Principal is what the ledger records (each Principal_Repayment). Coupons are not recorded, so each is
    worked out the way the projections are (core.bonds): on the bonds the account held on its date, at
    the face per bond that period carried, for the actual days it covers on the bond's interest day."""
    from core.bonds import _coupon, _coupon_periods, _lift, entitled
    from dateutil.relativedelta import relativedelta
    cols = ["date", "issuer", "account", "type", "coupon", "principal", "total"]
    secs, tx = _ledger_frames()
    if secs.empty or tx.empty:
        return pd.DataFrame(columns=cols)
    today, start = date.today(), date.today() - timedelta(days=days)
    if flt != 'All':
        tx = tx[tx["account"] == flt]
    tx = tx.assign(trade_date=pd.to_datetime(tx["trade_date"]).dt.date)
    from core.extras import trade_details
    from core.schedule import bond_steps
    fsteps = bond_steps()
    td = trade_details()
    note = {} if td.empty else dict(zip(td["transaction_id"], td["accrued_paid"]))
    out = []
    for (bid, acct), g in tx.groupby(["bond_id", "account"]):
        s = secs[secs["bond_id"] == bid]
        if s.empty:
            continue
        s = s.iloc[0]
        freq = FREQ_MAP.get(s["frequency"], 1)
        mat = pd.to_datetime(s["maturity_date"]).date()
        lots = [(d, u, note.get(i)) for d, t, u, i in
                zip(g["trade_date"], g["transaction_type"], g["units"], g["transaction_id"]) if t in ("Buy", "Sell")]
        if not lots:
            continue
        reps = [(d, a) for d, t, a in zip(g["trade_date"], g["transaction_type"], g["amount"]) if t == "Principal_Repayment"]
        issue = pd.to_datetime(s["issue_date"]).date() if pd.notna(s["issue_date"]) else None
        cday = _day(s["coupon_day"])
        dc = s["day_count"] if pd.notna(s["day_count"]) else "Actual/365"
        first = min(lot[0] for lot in lots)
        steps = fsteps.get(bid, [])
        # repaid in full before its date (called, put, or paid on the working day before a holiday): the last
        # interest comes with the principal, up to that day (4.7.0)
        closed = steps[-1][0] if steps and float(s["face_value"]) <= 1e-6 else None
        rows = {}
        for ps, d in _coupon_periods(mat, 12 // freq, max(first, start) - relativedelta(days=1), cday, issue):
            if closed is not None and ps < closed < d:
                d = closed
            if d > today or d < start:
                continue
            # the contract note, else the record date, says whose coupon it was (core.bonds.entitled); the
            # face is the bond's on each day of the period, whichever account recorded its repayments
            held = entitled(lots, ps, d)
            face_pu = float(s["face_value"]) + sum(a for sd, a in steps if sd >= d) + _lift(steps, ps, d)
            if held > 1e-9 and face_pu > 0:
                rows.setdefault(d, [0.0, 0.0])[0] += _coupon(held * face_pu, s["coupon_rate"], freq, ps, d, dc)
        for rd, a in reps:
            if start <= rd <= today:
                rows.setdefault(rd, [0.0, 0.0])[1] += float(a)
        for d, (c, p) in rows.items():
            kind = "Coupon + Principal" if c and p else ("Principal" if p else "Coupon")
            out.append({"date": pd.Timestamp(d), "issuer": s["issuer"], "account": acct, "type": kind,
                        "coupon": c, "principal": p, "total": c + p, "isin": s["isin"]})
    if not out:
        return pd.DataFrame(columns=cols + ["isin"])
    return pd.DataFrame(out)[cols + ["isin"]].sort_values(["date", "issuer", "account"]).reset_index(drop=True)


def retired_positions(flt='All') -> pd.DataFrame:
    """Positions that have left the book — every bond sold, or its whole face repaid — oldest exit first,
    in the Maturity table's columns: ``mb`` (Sold / Redeemed), issuer, account, ``position_face_value``
    (the principal that came back: sale proceeds or repayments), coupon_rate, maturity_date, plus
    ``exit_date``. ``days_to_maturity`` is left empty: there is nothing left to mature."""
    cols = ["mb", "issuer", "isin", "account", "position_face_value", "coupon_rate", "maturity_date",
            "days_to_maturity", "exit_date"]
    secs, tx = _ledger_frames()
    if secs.empty or tx.empty:
        return pd.DataFrame(columns=cols)
    if flt != 'All':
        tx = tx[tx["account"] == flt]
    out = []
    for (bid, acct), g in tx.groupby(["bond_id", "account"]):
        s = secs[secs["bond_id"] == bid]
        trades = g[g["transaction_type"].isin(["Buy", "Sell"])]
        if s.empty or trades.empty:
            continue
        s = s.iloc[0]
        units = trades["units"].sum()
        sells = g[g["transaction_type"] == "Sell"]
        reps = g[g["transaction_type"] == "Principal_Repayment"]
        if units > 1e-9 and float(s["face_value"]) > 1e-6:
            continue                                               # still held: a live position
        if units > 1e-9 and reps.empty:
            continue       # the face reached zero on another holder's repayment: this one is due, not redeemed
        sold = units <= 1e-9
        exit_dt = pd.to_datetime((sells if sold and not sells.empty else reps if not reps.empty else g)["trade_date"]).max()
        back = float(sells["amount"].sum()) + float(reps["amount"].sum())
        out.append({"mb": "Sold" if sold and not sells.empty else "Redeemed", "issuer": s["issuer"], "isin": s["isin"],
                    "account": acct,
                    "position_face_value": back, "coupon_rate": s["coupon_rate"],
                    "maturity_date": pd.to_datetime(s["maturity_date"]), "days_to_maturity": float("nan"),
                    "exit_date": exit_dt})
    if not out:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame(out)[cols].sort_values("exit_date").reset_index(drop=True)


def retired_securities() -> "list[str]":
    """Bonds past maturity with nothing left to record against them: no units held in any account, or
    their face repaid in full (3.8.0). Pickers leave them out unless asked; the ledger keeps them."""
    df = db_query(
        "SELECT s.bond_id, s.maturity_date, s.face_value, COALESCE(SUM(CASE WHEN t.transaction_type IN "
        "('Buy','Sell') THEN t.units END), 0) AS u FROM securities s LEFT JOIN transactions t "
        "ON t.bond_id = s.bond_id GROUP BY s.bond_id")
    if df.empty:
        return []
    past = pd.to_datetime(df["maturity_date"]).dt.date < date.today()
    return df.loc[past & ((df["u"] <= 0) | (df["face_value"] <= 1e-6)), "bond_id"].tolist()


# ── risk views (3.8.0) ───────────────────────────────────────────────────────
#: Rating bands, best first. "BB+ and below" is below investment grade.
RATING_BANDS = ["AAA", "AA", "A", "BBB", "BB+ and below", "Unrated"]


def rating_band(rating) -> str:
    r = str(rating or "").strip().upper()
    if not r or r == "UNRATED" or r == "NAN":
        return "Unrated"
    if r.startswith("AAA"):
        return "AAA"
    if r.startswith("AA"):
        return "AA"
    if r.startswith("A"):
        return "A"
    if r.startswith("BBB"):
        return "BBB"
    return "BB+ and below"


def _scoped(df, acct):
    return df if acct == "All" else df[df["account"] == acct]


def group_concentration(df, acct="All", groups=None) -> pd.DataFrame:
    """Cost by issuer GROUP (core.extras.issuer_groups: issuers under one parent), heaviest first: group,
    members (the issuers held), Cost, Wt, Pos. An issuer in no group is its own group."""
    from core.extras import issuer_groups
    groups = issuer_groups() if groups is None else groups
    d = _scoped(df, acct)
    total = d["cost_basis"].sum()
    if d.empty or total <= 0:
        return pd.DataFrame(columns=["group", "members", "n", "Cost", "Wt", "Pos"])
    d = d.assign(group=[groups.get(i) or i for i in d["issuer"]])
    out = d.groupby("group").agg(Cost=("cost_basis", "sum"), Pos=("bond_id", "count"),
                                 members=("issuer", lambda s: " · ".join(sorted(set(s)))),
                                 n=("issuer", "nunique")).reset_index()
    out["Wt"] = out["Cost"] / total
    return out.sort_values("Cost", ascending=False).reset_index(drop=True)


def named_groups(df, acct="All", groups=None) -> pd.DataFrame:
    """The groups the user has named that hold more than one issuer in the book (the rows a group view
    adds over the issuer view)."""
    from core.extras import issuer_groups
    groups = issuer_groups() if groups is None else groups
    g = group_concentration(df, acct, groups)
    return g[g["group"].isin(set(groups.values())) & (g["n"] > 1)].reset_index(drop=True)


def mix(df, column: str, order=None) -> pd.DataFrame:
    """Share of cost by ``column`` for each account and for the book: rows are the values (in ``order``
    when given, else heaviest first), columns the accounts then "All"."""
    if df.empty:
        return pd.DataFrame()
    piv = df.pivot_table(index=column, columns="account", values="cost_basis", aggfunc="sum", fill_value=0.0)
    piv["All"] = piv.sum(axis=1)
    shares = piv / piv.sum(axis=0).replace(0, float("nan"))
    if order:
        shares = shares.reindex([o for o in order if o in shares.index])
    else:
        shares = shares.sort_values("All", ascending=False)
    shares.columns.name = None
    return shares.fillna(0.0)


def rating_mix(df) -> pd.DataFrame:
    return mix(df.assign(band=[rating_band(r) for r in df["credit_rating"]]), "band", RATING_BANDS)


def sector_mix(df) -> pd.DataFrame:
    return mix(df.assign(sector=df["sector"].fillna("Unclassified").replace("", "Unclassified")), "sector")


def below_investment_grade_share(df, acct="All") -> float:
    """Share of cost in the BBB band (BBB+ to BBB-) or lower, or unrated: the book's weaker credit."""
    d = _scoped(df, acct)
    total = d["cost_basis"].sum()
    if total <= 0:
        return 0.0
    weak = d[[rating_band(r) in ("BBB", "BB+ and below", "Unrated") for r in d["credit_rating"]]]
    return float(weak["cost_basis"].sum() / total)


#: How far past its date a scheduled repayment may go unrecorded before the bond is watched (3.8.2).
WATCH_OVERDUE_DAYS = 15
#: How far past its date a coupon may go unconfirmed before the bond is watched (3.9.0: a coupon a few
#: days late is usually one not yet confirmed, not one the issuer missed).
WATCH_COUPON_DAYS = 30


def watch_reasons(df, today: "date | None" = None) -> "dict[str, list[str]]":
    """Why each held bond needs watching, worked out from the book (3.8.2) — nothing is flagged by hand:

      · the rating is BB+ or lower (below investment grade);
      · the rating's status is adverse: outlook negative, on watch (negative), issuer not cooperating with
        the agency, or withdrawn (core.extras.rating_status, entered with the rating);
      · a scheduled repayment is more than WATCH_OVERDUE_DAYS past its date with nothing recorded;
      · a coupon under coupon tracking (core.coupons) is more than WATCH_COUPON_DAYS past its date and
        not confirmed as received, or was looked for and marked as not received (4.1.0);

    ``{bond_id: [reasons]}`` for the bonds in ``df`` with at least one."""
    from core.config import ADVERSE_RATING_STATUSES
    from core.coupons import coupon_status
    from core.extras import rating_statuses
    from core.formatting import fmt_inr
    from core.schedule import due_unrecorded
    today = today or date.today()
    held = set(df["bond_id"])
    why: "dict[str, list[str]]" = {}

    def add(bid, text):
        if bid in held and text not in why.setdefault(bid, []):
            why[bid].append(text)

    for bid, rating in zip(df["bond_id"], df["credit_rating"]):
        if rating_band(rating) == "BB+ and below":
            add(bid, f"rated {rating}, below investment grade")
    for bid, status in rating_statuses().items():
        if status in ADVERSE_RATING_STATUSES:
            add(bid, f"rating: {status[0].lower() + status[1:]}")
    due = due_unrecorded(today)
    if not due.empty:
        old = due[[(today - d).days > WATCH_OVERDUE_DAYS for d in due["due_date"]]]
        for bid, g in old.groupby("bond_id"):
            add(bid, f"repayment due {min(g['due_date']):%d %b %Y} not recorded")
    try:
        cs = coupon_status(today)
    except Exception as e:
        said("source", "failed", "coupon status", why=f"{type(e).__name__}: {e}", once="coupons", instead="no coupon reasons")
        cs = pd.DataFrame()
    if not cs.empty:
        for bid, g in cs[cs["status"] == "missing"].groupby("bond_id"):       # 4.1.0: looked for, not there
            add(bid, f"{len(g)} coupon{'s' if len(g) != 1 else ''} not received, the earliest due "
                     f"{min(g['due_date']):%d %b %Y} ({fmt_inr(g['amount'].sum())})")
        old = cs[(cs["status"] == "late") & (cs["days_past"] > WATCH_COUPON_DAYS)]
        for bid, g in old.groupby("bond_id"):
            add(bid, f"{len(g)} coupon{'s' if len(g) != 1 else ''} not confirmed {WATCH_COUPON_DAYS}+ days after "
                     f"the date ({fmt_inr(g['amount'].sum())})")
    # 3.12.0: what the public sources say (core.intel): defaults, negative outlooks and watches,
    # withdrawals, failed issuer checks, calls and puts close by. Nothing when there is no intel.db.
    from core.intel import watch_reasons as intel_reasons
    for bid, texts in intel_reasons(df, today).items():
        for t in texts:
            add(bid, t)
    # 3.15.0: the most serious reason first — the Watch List's sentence quotes a bond's first reason, and a
    # missed repayment or a default flag outranks a low rating.
    def rank(t: str) -> int:
        s = t.lower()
        for i, keys in enumerate((("default",), ("repayment due",), ("not received",), ("not confirmed",), ("withdr",),
                                  ("negative", "watch", "not cooperating", "fixed by hand"), ("issuer check", "fails"),
                                  ("below investment grade",))):
            if any(k in s for k in keys):
                return i
        return 9
    return {b: sorted(ts, key=rank) for b, ts in why.items()}


def watch_list(df, today: "date | None" = None) -> pd.DataFrame:
    """The bonds ``watch_reasons`` finds, one row per bond: the accounts holding it, cost, face, maturity and
    why, heaviest first."""
    if df.empty:
        return pd.DataFrame()
    why = watch_reasons(df, today)
    d = df[df["bond_id"].isin(list(why))]
    if d.empty:
        return pd.DataFrame()
    rows = []
    for bid, g in d.groupby("bond_id"):
        f = g.iloc[0]
        rows.append({"issuer": f["issuer"], "isin": f["isin"], "rating": f["credit_rating"],
                     "accounts": " · ".join(sorted(g["account"])), "Cost": g["cost_basis"].sum(),
                     "Face": g["position_face_value"].sum(), "maturity": pd.to_datetime(f["maturity_date"]),
                     "why": "; ".join(why[bid])})
    return pd.DataFrame(rows).sort_values("Cost", ascending=False).reset_index(drop=True)


# ── planning (3.8.0) ─────────────────────────────────────────────────────────
def redeploy_plan(df, months: int = 6, flt: str = 'All') -> pd.DataFrame:
    """The cash each account gets back over the next ``months`` months, month by month: rows are months
    (``mo``), with principal, coupon and total per account. Principal is the money to put back to work.
    ``flt`` names the account when ``df`` holds one account's positions."""
    cdf, _m, _a = cashflow_projection(df, flt)
    if cdf.empty:
        return pd.DataFrame()
    today = pd.Timestamp(date.today())
    end = (today + pd.DateOffset(months=months)).to_period("M")
    c = cdf[(cdf["date"] > today) & (cdf["mo"] <= end)]
    if c.empty:
        return pd.DataFrame()
    return c.groupby(["mo", "account"]).agg(principal=("principal", "sum"), coupon=("coupon", "sum"),
                                            total=("total", "sum")).reset_index()


def cashflows_ics(cdf, name: str = "Nivesa") -> str:
    """The projected cashflows as an iCalendar file: one all-day event per date and account, naming each
    bond and amount, so payments can be followed in any calendar."""
    if cdf is None or cdf.empty:
        return ""
    stamp = pd.Timestamp.now(tz="UTC").strftime("%Y%m%dT%H%M%SZ")

    def esc(s: str) -> str:
        return str(s).replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,").replace("\n", r"\n")

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//{name}//Bond cashflows//EN", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{name} cashflows"]
    for (d, acct), g in cdf.groupby([cdf["date"].dt.date, "account"]):
        prin, cpn = g["principal"].sum(), g["coupon"].sum()
        what = "principal + coupon" if prin > 0.005 and cpn > 0.005 else ("principal" if prin > 0.005 else "coupon")
        detail = "\n".join(f"{r['issuer']} {r['isin']}: {fmt_inr(r['coupon'] + r['principal'])}"
                           + (f" (principal {fmt_inr(r['principal'])})" if r['principal'] > 0.005 else "")
                           for _, r in g.iterrows())
        nxt = d + timedelta(days=1)
        lines += ["BEGIN:VEVENT", f"UID:{d:%Y%m%d}-{acct}@nivesa", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{nxt:%Y%m%d}",
                  f"SUMMARY:{esc(f'{acct}: {fmt_inr(prin + cpn)} {what}')}",
                  f"DESCRIPTION:{esc(detail)}", "TRANSP:TRANSPARENT", "END:VEVENT"]
    lines.append("END:VCALENDAR")

    def fold(s: str) -> str:
        """No line over 75 bytes (RFC 5545, 3.1): the rest follows on lines that start with a space (4.9.1)."""
        out, cur = [], ""
        for ch in s:
            if len((cur + ch).encode()) > 74:
                out.append(cur)
                cur = ""
            cur += ch
        return "\r\n ".join([*out, cur])

    return "\r\n".join(fold(x) for x in lines) + "\r\n"
