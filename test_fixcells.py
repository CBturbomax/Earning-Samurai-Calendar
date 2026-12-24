"""이미 실려 있던 틀린 칸을 공시 값으로 고치는 층(fixcells.py · data/fix_cells.json, 12/24)."""
import json
import unittest
from datetime import date, timedelta

import fixcells as F


def q(end, rev, opi=None, gp=None, **k):
    return {"end": end, "rev": rev, "opi": opi, "gp": gp, **k}


class RawTest(unittest.TestCase):
    def setUp(self):
        self.out = {"us:A": {"freq": "Q", "points": [q("2024-03-31", 100, 10, 40), q("2024-06-29", 110, 11, 44), q("2024-09-30", 120, 12, 48)]}}

    def pts(self, key="us:A"):
        return {p["end"]: p for p in self.out[key]["points"]}

    def test_only_written_fields_change_and_dates_may_be_a_few_days_off(self):
        n = F.fin_raw(self.out, {"us:A": {"fin": {"2024-06-30": {"lab": "2Q24", "rev": 90}}}})
        self.assertEqual(n, 1)
        self.assertEqual(self.pts()["2024-06-29"], q("2024-06-29", 90, 11, 44))

    def test_drop_and_new_period(self):
        F.fin_raw(self.out, {"us:A": {"fin": {"2024-03-31": {"lab": "1Q24", "drop": True}, "2024-12-31": {"lab": "4Q24", "rev": 130, "opi": 13}}}})
        self.assertEqual(sorted(self.pts()), ["2024-06-29", "2024-09-30", "2024-12-31"])

    def test_new_period_needs_revenue_but_zero_and_negative_are_real(self):
        F.fin_raw(self.out, {"us:A": {"fin": {"2023-12-31": {"lab": "4Q23", "opi": 1}, "2023-09-30": {"lab": "3Q23", "rev": 0, "opi": -5}, "2023-06-30": {"lab": "2Q23", "rev": -7}}}})
        self.assertNotIn("2023-12-31", self.pts())
        self.assertEqual((self.pts()["2023-09-30"]["rev"], self.pts()["2023-09-30"]["opi"], self.pts()["2023-06-30"]["rev"]), (0, -5, -7))

    def test_half_year_company_flag(self):
        F.fin_raw(self.out, {"us:A": {"freq": "H"}})
        self.assertTrue(self.out["us:A"]["half_only"])
        self.assertEqual(len(self.out["us:A"]["points"]), 3)


class TwinTest(unittest.TestCase):
    def test_a_half_year_split_in_two_is_removed(self):
        out = {"jp:1": {"points": [q("2023-06-30", 50, 5), q("2023-09-30", 50, 5), q("2023-12-31", 70, 9), q("2024-03-31", 71, 9)]}}
        n, who = F.drop_twins(out)
        self.assertEqual((n, len(who)), (2, 1))
        self.assertEqual([p["end"] for p in out["jp:1"]["points"]], ["2023-12-31", "2024-03-31"])

    def test_same_revenue_with_other_profit_stays(self):
        out = {"jp:1": {"points": [q("2023-06-30", 50, 5), q("2023-09-30", 50, 6)]}}
        self.assertEqual(F.drop_twins(out)[0], 0)

    def test_rounding_and_long_identical_revenue(self):
        out = {"us:ODD": {"points": [q("2023-06-30", 3574660, 1795856), q("2023-09-30", 3574660, 1795855), q("2023-12-31", 4000000, 1)]},          # 홀수를 나눠 1 이 갈린 값
               "us:LONG": {"points": [q("2022-09-30", 2843776166, -69405881), q("2022-12-31", 2843776166, -58405881), q("2023-03-31", 2918000000, 1)]},  # 열 자리가 같은 매출
               "jp:REAL": {"points": [q("2024-03-31", 1405000000, 124000000), q("2024-06-30", 1405000000, 45000000)]}}                           # 네 자리 — 우연히 같을 수 있다
        F.drop_twins(out)
        self.assertEqual([len(out[k]["points"]) for k in ("us:ODD", "us:LONG", "jp:REAL")], [1, 1, 2])

    def test_company_that_folds_into_half_years_is_left_alone(self):
        out = {"hk:1": {"points": [q("2023-06-30", 50, 5), q("2023-09-30", 50, 5)]}}
        self.assertEqual(F.drop_twins(out, lambda p: True)[0], 0)
        self.assertEqual(len(out["hk:1"]["points"]), 2)


class ScreenTest(unittest.TestCase):
    def test_marks_and_a_quarter_that_came_back_in_the_old_definition(self):
        pk = {"hk:1": {"points": [["3Q25", 1, 1], ["4Q25", 5, 1], ["1Q26", 90, 1]], "gpm": ["3Q25", "Ѐ.Ѐ"]}}
        F.fin_pk(pk, {"hk:1": {"def": True, "marks": [["4Q25", "순액 기준으로 바뀜"]], "fin": {"2025-12-31": {"lab": "4Q25", "rev": 6, "gp": 3}}}})
        f = pk["hk:1"]
        self.assertEqual(f["points"][1], ["4Q25", 6, 1])
        self.assertEqual(f["marks"], [["4Q25", "순액 기준으로 바뀜"], ["1Q26", "매출 기준이 다름"]])
        self.assertEqual(f["gpm"], ["3Q25", "Ѐ" + chr(0x400 + 100) + "Ѐ"])

    def test_negative_revenue_has_no_margin(self):
        pk = {"hk:1": {"points": [["3Q26", 5, 1]]}}
        F.fin_pk(pk, {"hk:1": {"fin": {"2026-09-30": {"lab": "3Q26", "rev": -6, "gp": 3}}}})
        self.assertEqual(pk["hk:1"]["points"], [["3Q26", -6, 1]])
        self.assertNotIn("gpm", pk["hk:1"])


class AxisTest(unittest.TestCase):
    G = {"names": ["가", "나", "다"], "pts": [["1Q26", 1, 2, None], ["2Q26", 3, None, 4], ["4Q26", 5, 6, None]]}

    def g(self):
        return json.loads(json.dumps(self.G))

    def test_two_names_of_one_segment_join(self):
        g = F.axis(self.g(), {"rename": {"다": "나"}})
        self.assertEqual((g["names"], g["pts"][1]), (["가", "나"], ["2Q26", 3, 4]))

    def test_future_named_row_goes_only_while_it_is_the_value_we_saw(self):
        fx = {"drop": ["4Q26"], "was": {"4Q26": {"가": 5, "나": 6}}}
        self.assertEqual([r[0] for r in F.axis(self.g(), fx)["pts"]], ["1Q26", "2Q26"])
        real = self.g()
        real["pts"][2] = ["4Q26", 50, 60, None]                            # 그 분기가 진짜로 발표됐다
        self.assertEqual([r[0] for r in F.axis(real, fx)["pts"]], ["1Q26", "2Q26", "4Q26"])

    def test_replaced_picture_still_grows(self):
        rep = {"replace": {"names": ["가", "나"], "pts": [["1Q26", 10, 20], ["2Q26", 30, 40]]}}
        g = F.axis(self.g(), rep)
        self.assertEqual(g["pts"], [["1Q26", 10, 20], ["2Q26", 30, 40], ["4Q26", 5, 6]])

    def test_cells_relabel_and_marks(self):
        g = F.axis(self.g(), {"relabel": {"4Q26": "3Q26"}, "cells": {"2Q26": {"나": 9, "라": 7}}, "marks": [["2Q26", "기준 바뀜"]]})
        self.assertEqual([r[0] for r in g["pts"]], ["1Q26", "2Q26", "3Q26"])
        self.assertEqual(g["pts"][1], ["2Q26", 3, 9, 4, 7])
        self.assertEqual(g["marks"], [["2Q26", "기준 바뀜"]])


class DupTest(unittest.TestCase):
    """같은 부문이 두 이름으로 나란히 실려 막대가 매출의 두 배가 되는 것."""

    def test_same_values_in_three_quarters_become_one_line(self):
        g = {"names": ["건설", "건설 사업", "부동산"], "pts": [["1Q18", None, 90, 10], ["2Q18", 91, 91, 9], ["3Q18", 80, 80, 20], ["4Q18", 70, 70, 30], ["1Q19", 95, None, 5]]}
        got, why = F.dup_cols(g, {"1Q18": 100, "2Q18": 100, "3Q18": 100, "4Q18": 100, "1Q19": 100})
        self.assertEqual(len(got["names"]), 2)
        self.assertEqual([sum(v for v in r[1:] if v is not None) for r in got["pts"]], [100] * 5)
        self.assertEqual(len(why), 1)
        self.assertEqual(len(g["names"]), 3)                       # 원래 그림은 그대로

    def test_one_quarter_only_blanks_the_stranger(self):
        g = {"names": ["위탁 판매", "솔루션"], "pts": [["1Q18", None, 100], ["1Q26", 100, None], ["2Q26", 100, None], ["3Q26", 100, 100]]}
        got, _ = F.dup_cols(g, {"1Q18": 100, "1Q26": 100, "2Q26": 100, "3Q26": 100})
        self.assertEqual(got["pts"][-1], ["3Q26", 100, None])
        self.assertEqual(got["pts"][0], ["1Q18", None, 100])       # 옛 부문은 옛 자리에 남는다

    def test_real_equal_businesses_stay(self):
        g = {"names": ["가", "나"], "pts": [["1Q18", 50, 50], ["2Q18", 60, 60], ["3Q18", 40, 40]]}
        self.assertIsNone(F.dup_cols(g, {"1Q18": 100, "2Q18": 120, "3Q18": 80}))
        self.assertIsNone(F.dup_cols(g, {}))                       # 매출을 모르면 손대지 않는다


class DataTest(unittest.TestCase):
    """저장소에 든 고침 자료가 읽히는 꼴인가."""

    def test_file(self):
        recs = F.load()
        self.assertGreater(len(recs), 100)
        for key, r in recs.items():
            self.assertRegex(key, r"^(us|hk|jp|kr|eu):", key)
            for end, c in (r.get("fin") or {}).items():
                date.fromisoformat(end)
                self.assertNotEqual(F.lab_key(c["lab"]), (9999, 0), key)
                self.assertTrue(c.get("rev") is not None or "rev" not in c, (key, end))
                self.assertLessEqual(date.fromisoformat(end), date.today() + timedelta(days=1), (key, end))
            for ax in ("seg", "geo", "ord"):
                rep = (r.get(ax) or {}).get("replace")
                if rep:
                    self.assertTrue(all(len(p) == len(rep["names"]) + 1 for p in rep["pts"]), (key, ax))


if __name__ == "__main__":
    unittest.main()
