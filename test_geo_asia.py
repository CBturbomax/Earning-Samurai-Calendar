# -*- coding: utf-8 -*-
"""일본·홍콩 연간 지역 매출(scrape_geo_asia.py) — 이름 옮기기 · 표 읽기 · 이웃 해가 섞이지 않는지."""
import unittest

import scrape_geo_asia as g


class Names(unittest.TestCase):
    def test_ko(self):
        for m, k in (("アジア（日本・中国以外）", "아시아(일본·중국 제외)"), ("欧州・CIS", "유럽·CIS"), ("米州その他", "기타 미주"), ("その他の地域", "기타 지역"), ("日本以外", "해외"),
                     ("PRC 中國", "중국"), ("Asian countries (other than PRC)", "아시아(중국 제외)"), ("Hong Kong (place of domicile)", "홍콩"),
                     ("Other parts of the PRC", "중국(홍콩 제외)"), ("Mainland China . . . . . .", "중국 본토"), ("The People’s Republic of China (including Hong Kong)", "중국(홍콩 포함)")):
            self.assertEqual(g.ko(m), k, m)

    def test_not_a_place(self):
        for m in ("国内建設", "国内人材紹介事業", "営業債権及びその他の債権の増減額", "国内航空券 取扱高", "China Civil Engineering", "Macao)", "is listed on the Shanghai Stock Exchange until"):
            self.assertIsNone(g.ko(m), m)


def read(txt, cand, mk="jp"):
    o = {}
    g.scan(txt, cand, "x", o, mk)
    return {k: {g.ko(m): round(x / 1e6) for m, x in h[0]["v"].items()} for k, h in o.items()}


FY = {("2025-12-31", 12): 4429452e6, ("2024-12-31", 12): 4430096e6}


class Tables(unittest.TestCase):
    ROWS = """
日本                                          596,346                620,385
アジア・大洋州・インド・中国                              677,329                667,905
米州                                        2,284,216              2,242,988
 (うち米国)                                   (1,857,570)            (1,843,920)
欧州・中近東・アフリカ                                 872,206                898,173
"""

    def test_neighbour_years(self):
        """매출이 0.02% 밖에 안 다른 두 해 — 작년 칸이 올해로 들어가면 안 된다."""
        for tail in ("合計                                        4,430,096              4,429,452\n", ""):
            r = read(self.ROWS + tail, FY)
            self.assertEqual(r["2025-12-31/12"]["일본"], 620385)
            self.assertEqual(r["2024-12-31/12"]["일본"], 596346)

    def test_grouped_header(self):
        """米州 아래 米国·その他 — 숫자가 왼쪽으로 몰려 머리글과 자리가 어긋난 표."""
        t = """（単位：百万円）
                   米州
  日本                                  欧州               アジア              その他の地域          合計
            米国          その他
   73,125 11,046  2,390   6,041  44,298                                     1,279       138,182
"""
        r = read(t, {("2026-03-31", 12): 138182e6})["2026-03-31/12"]
        self.assertEqual(r, {"일본": 73125, "미국": 11046, "기타 미주": 2390, "유럽": 6041, "아시아": 44298, "기타 지역": 1279})

    def test_two_line_name(self):
        t = """
     The PRC                          1,276,787         1,329,281
     Other Asian countries
       (excluding the PRC)               71,961            56,799
                                      1,348,748         1,386,080
"""
        self.assertEqual(read(t, {("2025-12-31", 12): 1348748e3}, "hk")["2025-12-31/12"], {"중국": 1277, "기타 아시아(중국 제외)": 72})

    def test_share(self):
        o = {}
        c = {("2025-12-31", 12): 100e9, ("2024-12-31", 12): 80e9}
        g.share("In 2025, 63% (2024: 72%) of the Group’s operating income was derived from customers in Mainland China.", c, "x", o)
        self.assertEqual({k: [round(x / 1e9, 1) for x in h[0]["v"].values()] for k, h in o.items()}, {"2025-12-31/12": [63.0, 37.0], "2024-12-31/12": [57.6, 22.4]})
        o = {}
        g.share("In 2024, 63% (2023: 72%) of the Group’s operating income was derived from customers in Mainland China.", c, "x", o)
        self.assertEqual(o, {})                          # 글이 말하는 해와 매출의 해가 다르다


if __name__ == "__main__":
    unittest.main()
