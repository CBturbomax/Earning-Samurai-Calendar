# -*- coding: utf-8 -*-
"""연간 지역 매출·분기 비중(scrape_geo_year.py) — 이름 옮기기 · 겹치는 줄 고르기 · 비중 문장 · 결산 분기 = 연간 − 앞 세 분기."""
import unittest

import scrape_geo_year as g


class Names(unittest.TestCase):
    def test_ko(self):
        for m, k in (("US", "미국"), ("NonUs", "해외"), ("AllOtherCountries", "기타 국가"), ("OtherForeignCountries", "기타 해외"),
                     ("AsiaPacificExcludingJapan", "아시아태평양(일본 제외)"), ("UnitedKingdomAndIreland", "영국·아일랜드"), ("LocationsOtherThanUnitedStates", "해외")):
            self.assertEqual(g.ko(m), k, m)

    def test_not_a_place(self):
        for m in ("MidlandBasin", "Matrix", "Corporate", "SouthernRegion", "SegmentGeographicalGroupsOfCountriesGroupThree"):
            self.assertIsNone(g.ko(m), m)


class Picture(unittest.TestCase):
    def rec(self, *vs):
        return {"cur": "USD", "y": {f"{2023 + i}-12-31": {"tot": 100e6, "v": v, "f": "x"} for i, v in enumerate(vs)}}

    def test_overlap(self):
        """미주 안에 미국이 또 있으면 겹치지 않게 고른다 — 합이 총매출이어야 한다."""
        v = {"Americas": 60e6, "US": 50e6, "EMEA": 25e6, "Asia": 15e6}
        p = g.picture(self.rec(v, v, v))
        self.assertEqual([sum(r[1:]) for r in p["pts"]], [100e6] * 3)
        self.assertEqual([r[0] for r in p["pts"]], ["FY23", "FY24", "FY25"])

    def test_junk_member(self):
        v = {"MidlandBasin": 60e6, "DelawareBasin": 40e6}
        self.assertIsNone(g.picture(self.rec(v, v, v)))


class Percent(unittest.TestCase):
    def test_sentences(self):
        self.assertEqual(g.read_pct("AMD", "International sales as a percent of net revenue were 57% and 64% for the third quarter of 2026 and 2025."), 0.57)
        self.assertEqual(g.read_pct("GHC", "In the third quarter of 2020 the Company generated 83% and 80% of its revenues from U.S. domestic sales."), 0.83)
        self.assertIsNone(g.read_pct("AMD", "Gross margin was 52% for the quarter."))

    def test_fourth_quarter(self):
        pts = [("1Q25", "2025-03-31", 100), ("2Q25", "2025-06-30", 100), ("3Q25", "2025-09-30", 100), ("4Q25", "2025-12-31", 200)]
        rec = {"y": {"2025-12-31": {"tot": 500, "v": {"US": 200, "NonUs": 300}}}}
        q = g.quarters("AMD", rec, {"2025-03-31": .7, "2025-06-30": .7, "2025-09-30": .5}, pts)
        self.assertEqual(q["names"], ["해외", "미국"])
        self.assertEqual(q["pts"][-1], ["4Q25", 110, 90])

    def test_no_guess(self):
        """앞 분기 비중이 하나라도 없으면 결산 분기를 짓지 않는다."""
        pts = [("1Q25", "2025-03-31", 100), ("2Q25", "2025-06-30", 100), ("3Q25", "2025-09-30", 100), ("4Q25", "2025-12-31", 200)]
        rec = {"y": {"2025-12-31": {"tot": 500, "v": {"US": 200, "NonUs": 300}}}}
        self.assertIsNone(g.quarters("AMD", rec, {"2025-03-31": .7, "2025-09-30": .5}, pts))


if __name__ == "__main__":
    unittest.main()
