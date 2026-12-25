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


class SameNameTest(unittest.TestCase):
    """번역하다 이름이 같아진 두 줄 — 둘째는 '이름#2' 로 가리킨다(드리콤 게임·콘텐츠)."""
    G = {"names": ["콘텐츠", "기타", "콘텐츠"], "pts": [["1Q26", 40, 1, 2], ["2Q26", 41, 1, 3]]}

    def test_each_line_gets_its_own_name(self):
        g = F.axis(self.G, {"rename": {"콘텐츠": "게임", "콘텐츠#2": "콘텐츠"}})
        self.assertEqual(g["names"], ["게임", "기타", "콘텐츠"])
        self.assertEqual(g["pts"][1], ["2Q26", 41, 1, 3])

    def test_untouched_names_come_back(self):
        self.assertEqual(F.axis(self.G, {"cells": {"1Q26": {"콘텐츠#2": 5}}})["names"], ["콘텐츠", "기타", "콘텐츠"])
        self.assertEqual(F.axis(self.G, {"cells": {"1Q26": {"콘텐츠#2": 5}}})["pts"][0], ["1Q26", 40, 1, 5])

    def test_second_line_joins_the_first(self):
        g = F.axis({"names": ["기타", "기타"], "pts": [["1Q17", None, 5], ["2Q17", 19, 20]]}, {"rename": {"기타#2": "기타"}})
        self.assertEqual((g["names"], g["pts"]), (["기타"], [["1Q17", 5], ["2Q17", 19]]))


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


class FullCoverTest(unittest.TestCase):
    """적은 칸만으로 매출이 다 차면 자동으로 온 딴 이름 줄은 뺀다(12/24 이스즈 지역 · 인스파이어드 4Q19)."""

    def pic(self):
        return {"names": ["일본", "북미"], "pts": [["1Q20", 60, 40], ["2Q20", 50, 50]]}

    def test_other_name_for_the_same_money(self):
        g = F.axis(self.pic(), {"cells": {"1Q20": {"국내": 60, "북미": 40}}}, {"1Q20": 100, "2Q20": 100})
        by = {r[0]: {n: v for n, v in zip(g["names"], r[1:]) if v is not None} for r in g["pts"]}
        self.assertEqual(by, {"1Q20": {"국내": 60, "북미": 40}, "2Q20": {"일본": 50, "북미": 50}})

    def test_a_missing_line_is_only_added(self):
        g = F.axis({"names": ["북미"], "pts": [["1Q20", 40]]}, {"cells": {"1Q20": {"국내": 60}}}, {"1Q20": 100})
        self.assertEqual(g["pts"], [["1Q20", 40, 60]])

    def test_without_revenue_nothing_is_removed(self):
        g = F.axis(self.pic(), {"cells": {"1Q20": {"국내": 60, "북미": 40}}})
        self.assertEqual(g["pts"][0], ["1Q20", 60, 40, 60])


class NearNameTest(unittest.TestCase):
    """띄어쓰기·가운뎃점·'사업' 만 다른 이름은 같은 줄이다(12/24)."""

    def test_split_line_becomes_one_with_the_newest_name(self):
        g = {"names": ["영국", "펌프", "영국 사업"], "ci": [0, 1, 2], "marks": [["2Q18", "사업부 기준 바뀜"], ["3Q18", "펌프 인수"]],
             "pts": [["1Q18", 40, 60, None], ["2Q18", None, 61, 39], ["3Q18", None, 70, 41]]}
        got, done = F.same_names(g)
        self.assertEqual((["영국 사업", "펌프"], [["1Q18", 40, 60], ["2Q18", 39, 61], ["3Q18", 41, 70]]), (got["names"], got["pts"]))
        self.assertEqual([["3Q18", "펌프 인수"]], got["marks"])         # 이름만 갈린 자리의 점선은 뗀다
        self.assertNotIn("ci", got)
        self.assertEqual(["영국→영국 사업"], done)

    def test_doubled_quarters_count_once(self):
        g = {"names": ["솔루션서비스", "설계", "솔루션 서비스 사업"], "pts": [["1Q22", 70, 30, 70], ["2Q22", 71, 29, 71], ["3Q22", 72, 28, None]]}
        self.assertEqual([["1Q22", 70, 30], ["2Q22", 71, 29], ["3Q22", 72, 28]], F.same_names(g)[0]["pts"])

    def test_a_name_on_the_wrong_line_is_left_alone(self):
        """아킬레스 「신발 사업부」(20억)와 「신발 사업」(120억) — 크기가 안 이어지면 이름이 틀린 것이다."""
        self.assertIsNone(F.same_names({"names": ["신발 사업부", "신발 사업"], "pts": [["4Q25", 23, None], ["1Q26", None, 131]]}))
        self.assertIsNone(F.same_names({"names": ["기타", "기타 사업"], "pts": [["4Q25", 23, 24], ["1Q26", 22, 23]]}))      # 둘 다 있는 딴 줄

    def test_fix_cells_find_the_line_by_loose_name(self):
        g = {"names": ["라이선스 & 로열티"], "pts": [["1Q25", 8], ["2Q25", None], ["3Q25", 90]]}
        got = F.axis(g, {"cells": {"1Q25": {"라이선스·로열티": 8}, "2Q25": {"라이선스·로열티": 2}, "3Q25": {"라이선스·로열티": 7}}})
        self.assertEqual((["라이선스 & 로열티", "라이선스·로열티"], [["1Q25", 8, None], ["2Q25", 2, None], ["3Q25", 90, 7]]), (got["names"], got["pts"]))

    def test_a_half_read_quarter_is_not_attached(self):
        """토카로 — 수집기가 몇 줄을 못 읽은 새 분기(합이 매출의 7할)를 손으로 적은 그림 뒤에 붙이지 않는다. 이름은 띄어쓰기만 달라도 같은 줄이다."""
        fx = {"replace": {"names": ["표면 처리", "국내 자회사"], "pts": [["1Q26", 70, 30], ["2Q26", 71, 30]]}}
        rev = {"1Q26": 100, "2Q26": 101, "3Q26": 102, "4Q26": 103}
        g = {"names": ["표면처리 사업", "국내 자회사"], "pts": [["3Q26", 72, None], ["4Q26", 73, 30]]}
        self.assertEqual([["1Q26", 70, 30], ["2Q26", 71, 30], ["4Q26", 73, 30]], F.axis(g, fx, rev)["pts"])
        self.assertEqual(4, len(F.axis(g, fx)["pts"]))                       # 매출을 모르면 예전대로

    def test_axis_title_and_coverage(self):
        got = F.axis({"names": ["가"], "pts": [["1Q25", 1]], "ax": "제품", "cov": 1}, {"ax": "채널", "cov": None})
        self.assertEqual("채널", got["ax"])
        self.assertNotIn("cov", got)


class DataTest(unittest.TestCase):
    """저장소에 든 고침 자료가 읽히는 꼴인가."""

    def test_file(self):
        recs = F.load()
        self.assertGreater(len(recs), 100)
        for key, r in recs.items():
            self.assertRegex(key, r"^(us|hk|jp|kr|eu):", key)
            for end, c in (r.get("fin") or {}).items():
                date.fromisoformat(end)
                if c.get("drop") and "lab" not in c:               # 같은 분기에 옳은 기록이 따로 있어 이름 없이 뺀 옛 결산일
                    continue
                self.assertNotEqual(F.lab_key(c["lab"]), (9999, 0), key)
                self.assertTrue(c.get("rev") is not None or "rev" not in c, (key, end))
                if not c.get("drop"):                 # 앞날로 잘못 적힌 자동 점을 빼는 칸은 날짜가 앞날이다(jp:4055)
                    self.assertLessEqual(date.fromisoformat(end), date.today() + timedelta(days=1), (key, end))
            for ax in ("seg", "geo", "ord"):
                rep = (r.get(ax) or {}).get("replace")
                if rep:
                    self.assertTrue(all(len(p) == len(rep["names"]) + 1 for p in rep["pts"]), (key, ax))


if __name__ == "__main__":
    unittest.main()
