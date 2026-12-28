"""4.13.5: a column's heading says what is under it, in whole words, on the page and in the file."""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pandas as pd

from core.views import positions_export
from ui.pages import page_audit, page_issuers, page_ledger, page_positions, page_securities

PAGES = Path(__file__).resolve().parents[1] / "ui" / "pages"
SHORT = re.compile(r"\b(Acct|WA|ELY|YTC|Avg|Mac|Mod|Inc|Freq)\b")


def _headings() -> "list[tuple[str, str]]":
    """Every heading written in a page: col_labels and heads, and the (column, heading, format) tables."""
    out = []
    for f in sorted(PAGES.glob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.keyword) and n.arg in ("col_labels", "heads"):
                out += [(f.name, c.value) for v in (getattr(n.value, "values", None) or getattr(n.value, "elts", None) or [])
                        for c in ast.walk(v) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
            if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("labels", "heads") and isinstance(n.value, ast.Dict):
                out += [(f.name, c.value) for v in n.value.values for c in ast.walk(v) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
            if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "").endswith("_COLS") and isinstance(n.value, ast.Tuple):
                out += [(f.name, t.elts[1].value) for t in n.value.elts if isinstance(t, ast.Tuple) and isinstance(t.elts[1], ast.Constant)]
    return out


def test_no_heading_is_an_abbreviation():
    heads = _headings()
    assert len(heads) > 150, "the headings were not found"
    assert not [h for h in heads if SHORT.search(h[1])]


def test_a_price_per_100_says_so():
    """The ledger's price is per unit (thousands of rupees); a platform's is per 100 of face. Neither is a bare "Price"."""
    assert not [h for h in _headings() if h[1] in ("Price", "Last price")]


def test_one_bonds_coupon_is_not_an_average():
    conc, one = ({c: h for c, h, _f in t} for t in (page_issuers._CONC_COLS, page_issuers._DETAIL_COLS))
    assert (conc["NY"], one["NY"]) == ("Average coupon", "Coupon")


def test_the_files_carry_the_tables_headings():
    assert list(page_ledger._FILE.values()) == [h for _c, h, _f in page_ledger._COLS]
    raw = ["issuer", "isin", "account", "credit_rating", "current_units", "cost_basis", "position_face_value", "nominal_yield", "yield_to_cost",
           "macaulay_duration", "modified_duration", "maturity_date", "annual_coupon_income", "interest_received", "days_to_maturity"]
    row = dict.fromkeys(raw, 1.0) | {"maturity_date": "2030-01-01"}
    was = positions_export(pd.DataFrame([row]))
    assert set(page_positions._FILE) <= set(was.columns), "a renamed heading the export does not have"
    heads = list(was.rename(columns=page_positions._FILE))
    assert "Yield to Cost (%)" in heads and "Interest to Date" in heads and not [h for h in heads if SHORT.search(h)]
    assert not [h for h in page_securities._EXPORT.values() if SHORT.search(h)]
    assert page_audit._FILE["changed_at"] == "When (UTC)"


def test_the_audit_file_names_every_column_it_has():
    import inspect

    from core.audit import audit_entries
    cols = re.search(r"SELECT (.*?) \"", inspect.getsource(audit_entries)).group(1).split(", ")
    assert cols == list(page_audit._FILE)
