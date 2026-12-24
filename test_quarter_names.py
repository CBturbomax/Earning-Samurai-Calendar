"""분기 이름이 한 칸씩 밀리지 않는지, 홍콩 누계를 실제 회계연도로 푸는지(12/24 전체 점검)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build


def pt(end, rev, opi=1.0):
    return {"end": end, "rev": rev, "opi": opi, "label": build.q_label(end)}


YEAR = [pt("2025-03-31", 10.0), pt("2025-06-30", 20.0), pt("2025-09-30", 30.0), pt("2025-12-31", 40.0)]


class QuarterNameTest(unittest.TestCase):
    def names(self, points):
        return {p[0]: p[1] for p in build.pack_fin({"freq": "Q", "points": points})["points"]}

    def test_segment_names_survive_a_dropped_twin(self):
        # 같은 분기가 종료일만 달리 두 번(3/31·4/1) — 총매출은 하나로 합치고, 부문 이름도 그 뒤가 밀리면 안 된다
        fin = {"freq": "Q", "points": [YEAR[0], pt("2025-04-01", 10.0), *YEAR[1:]]}
        got = build.seg_align([[p["end"], p["rev"]] for p in YEAR], fin)
        self.assertEqual(got, [("1Q25", 10.0), ("2Q25", 20.0), ("3Q25", 30.0), ("4Q25", 40.0)])

    def test_one_bad_twin_does_not_shift_every_later_quarter(self):
        stray = pt("2025-04-03", 7.0, None)                       # 값이 다르고 영업이익이 없는 끼어든 점(테라다인)
        self.assertEqual(self.names([YEAR[0], stray, *YEAR[1:]]), {"1Q25": 10.0, "2Q25": 20.0, "3Q25": 30.0, "4Q25": 40.0})

    def test_merger_day_does_not_replace_the_quarter_end(self):
        merger = pt("2025-07-10", 24.0, -19.6)                    # 합병한 날에 끊긴 점(리페이)
        self.assertEqual(self.names([*YEAR[:2], merger, *YEAR[2:]])["2Q25"], 20.0)


class HongKongFiscalYearTest(unittest.TestCase):
    def test_march_year_end_first_half_is_april_to_september(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "data"
            data.mkdir()
            (data / "financials_hk_em.json").write_text(json.dumps(
                {"stocks": {"hk:00151": {"cum": {"2025-04-01/2026-03-31": {}, "2026-04-01/2026-09-30": {}}}}}))
            (data / "segments_hk.json").write_text(json.dumps({"stocks": {"00151": {"snaps": {
                "2025-09-30": [["가", 60], ["나", 40]], "2026-03-31": [["가", 50], ["나", 50]],
                "2026-09-30": [["가", 20], ["나", 80], ["&nbsp; &nbsp; (나의 세부)", 30]]}}}}))
            fin = {"hk:00151": {"points": [
                {"label": "2H25", "end": "2025-09-30", "rev": 100}, {"label": "1H26", "end": "2026-03-31", "rev": 100},
                {"label": "2H26", "end": "2026-09-30", "rev": 100}]}}
            with mock.patch.multiple(build, HERE=Path(d), FIN=fin):
                rec = build.hk_seg_records()["hk:00151"]
        got = {r[0]: dict(zip(rec["names"], r[1:])) for r in rec["pts"]}
        self.assertEqual(got["2025-09-30"], {"가": 60, "나": 40})
        self.assertEqual(got["2026-03-31"], {"가": 40, "나": 60})    # 한 해 누계 100/100 − 첫 반기 60/40
        self.assertEqual(got["2026-09-30"], {"가": 20, "나": 80})    # 새 회계연도의 첫 반기 — 비중 그대로


class PartTotalTest(unittest.TestCase):
    def test_subtotal_is_dropped_and_real_segments_stay(self):
        rec = {"names": ["제품", "폰", "맥", "서비스"],
               "pts": [[f"q{i}", 30 + i, 20 + i, 10, 5 + i] for i in range(5)]}
        self.assertEqual(build.drop_part_totals(rec)["names"], ["폰", "맥", "서비스"])
        rec["pts"] = [[f"q{i}", 31 + 3 * i, 20 + i, 10, 5 + i] for i in range(5)]
        self.assertEqual(build.drop_part_totals(rec)["names"], ["제품", "폰", "맥", "서비스"])


if __name__ == "__main__":
    unittest.main()
