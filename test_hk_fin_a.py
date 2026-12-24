"""홍콩·본토 동시 상장 금융회사의 분기 실적을 본토 보고서 기준 하나로(hk_fin_a.py, 12/24)."""
import unittest

import hk_fin_a as A

ENDS = ("03-31", "06-30", "09-30", "12-31")


def cum(per, years, cost=False):
    """석 달에 per 씩 버는 회사의 누계 표."""
    return {f"{y}-01-01/{y}-{e}": {"营业额": per * (i + 1), "经营溢利": per * (i + 1) // 10, **({"毛利": 1} if cost else {})}
            for y in years for i, e in enumerate(ENDS)}


def rec(per, ends):
    return {"freq": "Q", "cur": "CNY", "src": "sa", "points": [{"end": e, "rev": per, "opi": 1} for e in ends]}


def label(end, mid=""):
    return f"{int(end[5:7]) // 3}Q{end[2:4]}"


class HkFinTest(unittest.TestCase):
    YEARS = (2023, 2024, 2025)
    ALL = [f"{y}-{e}" for y in YEARS for e in ENDS]

    def test_quarter_is_the_difference_of_cumulatives(self):
        q = A.quarters(cum(100, (2024,)))
        self.assertEqual(q, {f"2024-{e}": (100, 10) for e in ENDS})
        c = cum(100, (2024,))
        c.pop("2024-01-01/2024-06-30")                                   # 반기가 비면 3분기도 셈하지 않는다
        self.assertEqual(sorted(A.quarters(c)), ["2024-03-31", "2024-12-31"])

    def test_company_with_gross_profit_is_not_touched(self):
        out = {"hk:1": rec(50, self.ALL)}
        who, n = A.apply(out, {"hk:1": {"cum": cum(100, self.YEARS, cost=True)}}, label)
        self.assertEqual((who, n, out["hk:1"]["points"][0]["rev"]), ({"이은": [], "바꾼": []}, 0, 50))

    def test_same_basis_only_fills_missing_quarters(self):
        out = {"hk:1": rec(100, self.ALL[3:])}
        who, n = A.apply(out, {"hk:1": {"cum": cum(100, self.YEARS)}}, label)
        self.assertEqual((who["이은"], n, len(out["hk:1"]["points"]), out["hk:1"]["src"]), (["hk:1"], 3, 12, "sa"))
        self.assertEqual(out["hk:1"]["points"][3]["opi"], 1)             # 있던 칸은 그대로

    def test_other_basis_is_replaced_and_a_newer_quarter_gets_a_mark(self):
        out, short = {"hk:1": rec(130, self.ALL + ["2026-03-31"])}, {}
        who, n = A.apply(out, {"hk:1": {"cum": cum(100, self.YEARS)}}, label, short)
        r = out["hk:1"]
        self.assertEqual((who["바꾼"], n, r["src"]), (["hk:1"], 12, "em"))
        self.assertEqual([p["rev"] for p in r["points"]], [100] * 12 + [130])
        self.assertEqual(r["marks"], [["1Q26", "매출 기준이 다름"]])
        self.assertEqual(len(short["hk:1"]["points"]), 13)


if __name__ == "__main__":
    unittest.main()
