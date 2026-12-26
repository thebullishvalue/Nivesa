"""4.6.2: the coupon shown is the coupon paid; bends read in what they measure."""
from __future__ import annotations

import pytest

from core import policy
from tests.test_policy import TODAY, C, P
from tests.test_position_size_4_5_0 import _big

L = policy.LAKH


def test_the_coupon_paid_is_kept_apart_from_the_floors():
    cs = [C("INEPAR000001", "PAR", yld=11.6, cpn=11.5, price=99.9), C("INEDIS000001", "DISCOUNT", yld=11.9, cpn=10.7, price=98.5)]
    ev = policy.Picker(_big(), "A", P, {}, TODAY).evaluate([(cs[0], 4 * L), (cs[1], 6 * L)])
    assert ev.pays == pytest.approx((4 * 11.5 + 6 * 10.7) / 10)
    assert ev.coupon == pytest.approx((4 * 11.5 + 6 * 11.9) / 10)
    fam = _big()
    face = sum(h.face for h in fam)
    assert ev.after["coupon"] == pytest.approx((sum(h.face * h.coupon for h in fam) + 10 * L * ev.pays) / (face + 10 * L))


def test_bends_read_back_as_the_change_they_are():
    b = {"life": 1.8, "buckets": [31.0, 30.0, 11.0, 28.0], "coupon": 11.7, "yield": 12.0, "anchor": 29.0, "ely": 11.2}
    a = {"life": 1.7, "buckets": [32.3, 30.0, 10.8, 26.9], "coupon": 11.65, "yield": 12.0, "anchor": 28.5, "ely": 11.15}
    got = {n: policy.bend_points(n, x, P) for bs in policy._bends(b, a, b, a, P).values() for n, x in bs}
    want = {"Average life (family)": (0.1, "years"), "Bucket 12–24 (family)": (1.3, "points"), "Bucket 36–48 (family)": (0.2, "points"),
            "Family cushion (coupon)": (0.05, "points"), "A- or better (family)": (0.5, "points"),
            "A- or better (account)": (0.5, "points"), "Family ELY": (0.05, "points")}
    assert set(got) == set(want)
    for n, (x, unit) in want.items():
        assert got[n] == (pytest.approx(x), unit), n
