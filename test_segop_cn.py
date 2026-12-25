# -*- coding: utf-8 -*-
"""segop_cn — 본토 제품별 매출총이익을 반기로 쪼개는 규칙."""
import unittest

import segop_cn as M



class Tidy(unittest.TestCase):
    def setUp(self):
        self.old = M.MAP.get("hk:T")
        M.MAP["hk:T"] = ("2", M.GP, [("갑", "甲"), ("을", "乙"), ("기타", "其他")], None)

    def tearDown(self):
        del M.MAP["hk:T"]

    def row(self, n, rev, cost, tot=1000):
        return [n, rev, cost, None, tot]

    def test_ok(self):
        v, tot = M.tidy("hk:T", [self.row("甲", 600, 400), self.row("乙", 400, 300)], 300)
        self.assertEqual((v["갑"], v["을"], tot), ([600, 200], [400, 100], 1000))

    def test_unknown_line(self):
        self.assertIn("모르는 줄", M.tidy("hk:T", [self.row("甲", 600, 400), self.row("丙", 400, 300)], 300))

    def test_sum_vs_revenue(self):
        self.assertEqual(M.tidy("hk:T", [self.row("甲", 600, 400), self.row("乙", 300, 200)], 300), "합이 매출과 다름")

    def test_firm_profit(self):             # 매출은 맞는데 이익 합이 손익계산서와 다르면(기준이 바뀐 서류) 버린다
        self.assertEqual(M.tidy("hk:T", [self.row("甲", 600, 400), self.row("乙", 400, 300)], 350), "이익 합이 회사 매출총이익과 다름")

    def test_missing_cost_filled(self):     # 작은 한 줄만 원가가 비면 회사 이익에서 뺀 나머지
        v, _ = M.tidy("hk:T", [self.row("甲", 900, 600), self.row("乙", 100, None)], 340)
        self.assertEqual(v["을"], [100, 40])

    def test_missing_big_cost_kept_blank(self):
        v, _ = M.tidy("hk:T", [self.row("甲", 600, 400), self.row("乙", 400, None)], 300)
        self.assertIsNone(v["을"][1])

    def rows(self, end, a, b, tot):
        return [["2", end, *self.row("甲", *a, tot)], ["2", end, *self.row("乙", *b, tot)]]

    def test_second_half(self):
        r = self.rows("2025-06-30", (600, 400), (400, 300), 1000) + self.rows("2025-12-31", (1300, 900), (900, 700), 2200)
        out, why = M.halves("hk:T", r, {"2025-06-30": 300, "2025-12-31": 600})
        self.assertEqual(why, {})
        self.assertEqual(out, [["2025-06-30", 6, {"갑": [600, 200], "을": [400, 100]}], ["2025-12-31", 6, {"갑": [700, 200], "을": [500, 100]}]])

    def test_no_first_half(self):           # 연간만 있으면 하반기를 지어내지 않는다
        out, why = M.halves("hk:T", self.rows("2025-12-31", (1300, 900), (900, 700), 2200), {"2025-12-31": 600})
        self.assertEqual((out, list(why)), ([], ["상반기 없음"]))

    def test_restated_year(self):           # 상반기만 옛 기준이면 하반기를 빼서 만들지 않는다
        M.AS_FILED["hk:T"] = ("2024-06-30",)
        try:
            r = self.rows("2024-06-30", (600, 380), (400, 290), 1000) + self.rows("2024-12-31", (1300, 900), (900, 700), 2200)
            out, why = M.halves("hk:T", r, {"2024-06-30": 300, "2024-12-31": 600})
        finally:
            del M.AS_FILED["hk:T"]
        self.assertEqual(([e for e, _, _ in out], list(why)), (["2024-06-30"], ["상반기와 회계 기준이 다름"]))


if __name__ == "__main__":
    unittest.main()
