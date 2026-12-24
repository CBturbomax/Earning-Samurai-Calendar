"""일본 부문 이름(scrape_fin_jp.seg_clean) — 끝 번호가 달라 누계를 못 빼던 것."""
import unittest

import scrape_fin_jp as fj

P = "tse-%sedjpfr-82270%sReportableSegmentsMember"


class SegCleanTest(unittest.TestCase):
    def test_shimamura_third_quarter_is_three_months(self):
        """1분기·3분기 단신은 Japan, 반기보고서 양식은 Japan001 — 이름이 갈려 아홉 달 누계 5,375억 엔이 석 달 칸에 앉았다(12/24)."""
        rows = [("2026-05-20", {P % ("qc", "Japan"): 1791, P % ("qc", "Overseas"): 25}),
                ("2026-08-20", {P % ("sc", "Japan001"): 3518, P % ("sc", "Overseas002"): 55}),
                ("2026-11-20", {P % ("qc", "Japan"): 5375, P % ("qc", "Overseas"): 80})]
        q = fj.seg_quarters([("2026-02-21", en, fj.seg_clean(r)) for en, r in rows])
        self.assertEqual({"Japan": 1857, "Overseas": 25}, q["2026-11-20"])
        self.assertEqual({"Japan": 1727, "Overseas": 30}, q["2026-08-20"])

    def test_numbers_that_tell_segments_apart_stay(self):
        row = {"tse-qcedjpfr-66350JAPAN001ReportableSegmentsMember": 10, "tse-qcedjpfr-66350JAPAN002ReportableSegmentsMember": 20}
        self.assertEqual(sorted(row.values()), sorted(fj.seg_clean(row).values()))
        self.assertEqual(2, len(fj.seg_clean(row)))


if __name__ == "__main__":
    unittest.main()
