# -*- coding: utf-8 -*-
"""handgp — 제품별 매출총이익 표를 줄 이름으로 읽기 · scrape_hk 의 같은 날 문서 고르기 · 이익률 분모 채우기."""
import json
import unittest
from datetime import date
from unittest import mock

import hand_next
import handgp as G
import scrape_hk
import segop

T = """
The following table sets out the gross profit by product for the periods indicated:
                                   Six months ended 30 June
                                2026                    2025
                         RMB'000        %        RMB'000        %
 EV batteries            1,500,000     15.0%      900,000     12.0%
 ESS products              387,000     10.1%     (100,000)   (3.0%)
 Others                     92,000     19.9%       50,000     13.5%
 Total                   1,979,000     13.3%      850,000      8.7%
"""
FY = T.replace("Six months ended 30 June", "Year ended 31 December")
ROWS = [["EV|ESS", "배터리"], ["Others", "기타"]]


class Read(unittest.TestCase):
    def test_half(self):                    # 두 줄을 한 줄로 묶고, 괄호는 음수
        v, why = G.read(T, ROWS, "2026-06-30", {"배터리": 800.0, "기타": 50.0}, 1)
        self.assertEqual((v, why), ({"배터리": 1887.0, "기타": 92.0}, None))

    def test_prior_year_must_match(self):
        self.assertEqual(G.read(T, ROWS, "2026-06-30", {"배터리": 790.0, "기타": 60.0}, 1), (None, "작년 칸이 우리 작년 값과 다름"))

    def test_unknown_row(self):
        self.assertIn("모르는 줄", G.read(T, ROWS[:1], "2026-06-30", {"배터리": 800.0}, 1)[1])

    def test_sum_must_match(self):
        self.assertIn("글에 없음", G.read(T.replace("1,979,000", "1,999,000"), ROWS, "2026-06-30", {"배터리": 800.0, "기타": 50.0}, 1)[1])

    def test_other_year(self):
        self.assertEqual(G.read(T, ROWS, "2027-06-30", {"배터리": 1887.0, "기타": 92.0}, 1)[1], "표의 기간이 다름")

    def test_second_half(self):             # 하반기 = 연간 − 상반기, 상반기 표를 연간으로 읽지 않는다
        prev = {"배터리": 800.0, "기타": 50.0}
        v, _ = G.read(FY, ROWS, "2026-12-31", prev, 2, {"배터리": 1000.0, "기타": 40.0})
        self.assertEqual(v, {"배터리": 887.0, "기타": 52.0})
        self.assertEqual(G.read(T, ROWS, "2026-12-31", prev, 2, {"배터리": 1000.0, "기타": 40.0})[1], "표의 기간이 다름")
        self.assertIn("하반기를 못 뺌", G.read(FY, ROWS, "2026-12-31", prev, 2, {"옛것": 1.0})[1])

    def test_collector_uses_it(self):
        rec = {"key": "hk:00001", "cur": "CNY", "sop": {"names": ["배터리", "기타"], "basis": "매출총이익", "rows": ROWS, "periods": [
            {"end": "2025-06-30", "months": 6, "v": {"배터리": 800.0, "기타": 50.0}}, {"end": "2025-12-31", "months": 6, "v": {"배터리": 900.0, "기타": 50.0}}]}}
        j = hand_next.Job(rec, {}, only_end=True, axes=["sop"])
        self.assertIn("sop", j.ax)                         # 매출을 몰라도 줄 이름표가 있으면 묻는다
        v, info = hand_next.read_gp(hand_next.OpAxis(rec), T, "2026-06-30")
        self.assertEqual((v["v"], v["r"], info["chk"]), ({"배터리": 1887.0, "기타": 92.0}, {}, True))


class Sales(unittest.TestCase):
    def rec(self, sales):
        return {"seg": {"periods": [{"end": "2026-06-30", "months": 6, "v": sales}]},
                "sop": {"names": ["배터리", "기타"], "rows": ROWS, "of": {"배터리": ["전기차", "ESS"]},
                        "periods": [{"end": "2026-06-30", "months": 6, "v": {"배터리": 10.0, "기타": 2.0}, "r": {}}]}}

    def test_fill(self):
        r = segop.hand({"hk:1": self.rec({"전기차": 60.0, "ESS": 40.0, "기타": 8.0})})["hk:1"]
        self.assertEqual(r["pts"][0][2], [1e8, 8e6])

    def test_profit_over_sales(self):       # 이익이 매출보다 크면 두 표의 갈래가 다른 것 — 분모를 비운다
        r = segop.hand({"hk:1": self.rec({"전기차": 60.0, "ESS": 40.0, "기타": 1.0})})["hk:1"]
        self.assertEqual(r["pts"][0][2], [None, None])


class Form(unittest.TestCase):
    def day(self, *rows):
        raw = [{"LONG_TEXT": f"Announcements and Notices - [{t}]", "TITLE": "INTERIM RESULTS ANNOUNCEMENT", "STOCK_CODE": "09923", "STOCK_NAME": "Y",
                "DATE_TIME": "27/08/2026 18:09", "FILE_LINK": f"/{i}.pdf"} for i, t in enumerate(rows)]
        body = json.dumps({"result": json.dumps(raw), "recordCnt": len(raw)})
        with mock.patch.object(scrape_hk, "get", return_value=body), mock.patch.object(scrape_hk, "unwrap", return_value=(raw, body)):
            return [r["link"][-6:] for r in scrape_hk.fetch_day(date(2026, 8, 27))]

    def test_dividend_form_is_not_results(self):
        self.assertEqual(self.day("Dividend or Distribution (Announcement Form)", "Interim Results &#x2f; Dividend or Distribution"), ["/1.pdf"])
        self.assertEqual(self.day("Dividend or Distribution (Announcement Form)"), [])

    def test_results_first(self):
        self.assertEqual(self.day("Other - Miscellaneous", "Interim Results"), ["/1.pdf"])


if __name__ == "__main__":
    unittest.main()
