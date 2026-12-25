# -*- coding: utf-8 -*-
"""scrape_mon_ov — 해외 월매출 읽기. 표는 실제 공시의 모양(좌표째)을 줄인 것이다."""
import unittest

import scrape_mon_ov as S


def row(*cells, y=0):
    return [[x, x + 20, t] for x, t in cells]


def line(name, vals, x0=100, step=40):
    return [[10, 60, name]] + [[x0 + step * i, x0 + step * i + 20, v] for i, v in enumerate(vals) if v]


class Ov(unittest.TestCase):
    def test_wacoal_quarter_total_does_not_leak_into_next_month(self):
        """11월까지 낸 표 — 12월은 비고 「3Q期間」·「통기누계」 값이 바로 온다. 왼쪽부터 세면 누계 125 가 12월로 들어간다."""
        head = line("", ["4月", "5月", "6月", "1Q期間", "7月", "8月", "9月", "2Q期間", "10月", "11月", "12月", "3Q期間"])[1:]
        us = line("ワコールインターナショナル（米国）", ["129", "122", "119", "124", "123", "133", "107", "121", "125", "126", "", "125"])
        got = S.p3591([head, us], 2025)["us"]
        self.assertEqual(got["2025-11"][0], 126)
        self.assertEqual(got["2025-06"][0], 119)
        self.assertNotIn("2025-12", got)

    def test_tokyo_base_total_and_same_store(self):
        head = line("", ["2月", "3月", "4月", "1Q", "5月"])[1:]
        pages = [head, line("売上高合計", ["138.0%"]), line("日本合計", ["136.9%", "120.7%"]), line("海外合計", ["148.7%", "147.9%"]),
                 line("日本合計", ["120.7%", "103.4%"]), line("海外合計", ["110.3%", "133.2%"]), line("店舗数合計", ["106", "113"]), line("海外合計", ["16", "15"])]
        got = S.p3415(pages, "2026-04-02", "")
        self.assertEqual(got["ov"], {"2026-02": [148.7, None], "2026-03": [147.9, None]})
        self.assertEqual(got["ov2"]["2026-03"][0], 133.2)
        self.assertEqual(got["home"]["2026-02"][0], 136.9)

    def test_aeon_fantasy_skips_last_year_table(self):
        head = line("区分", ["３月度", "４月度", "５月度", "上半期計"])
        pages = [[[0, 80, "２）海外"]], head, line("海外計", ["114.0", "82.9", "", "96.5"]), [[0, 90, "（参考情報）2026年２月期月次売上高の既存比"]],
                 head, line("海外計", ["83.7", "99.6", "95.2", "94.8"])]
        self.assertEqual(S.p4343(pages, "2026-05-15", "４月度の売上概況")["ov"], {"2026-03": [114.0, None], "2026-04": [82.9, None]})

    def test_asmo_reads_month_not_cumulative_and_skips_future_zero(self):
        mons = [[100 + 90 * i, 120 + 90 * i, f"{m}月"] for i, m in enumerate((4, 5, 6, 7, 8, 9))]
        sub = [[100 + 30 * i, 120 + 30 * i, ("前期", "今期", "前期比")[i % 3]] for i in range(18)]
        v = lambda n, xs: [[10, 60, n]] + [[100 + 30 * i, 120 + 30 * i, x] for i, x in enumerate(xs)]
        pages = [mons, sub, v("アスモ", ["204", "220", "107.9%", "217", "212", "97.7%", "203", "0", "0.0%"]),
                 v("ケータリング香港", ["204", "220", "107.9%", "421", "433", "102.6%", "625", "0", "0.0%"])]
        self.assertEqual(S.p2654(pages, "2026-06-12", "")["hk"], {"2026-04": [107.9, 220000000], "2026-05": [97.7, 212000000]})

    def test_single_month_title_must_match_release(self):
        self.assertEqual(S.single("2026-06-01", "2027年1月期４月度 月次業績"), "2026-04")
        self.assertEqual(S.single("2026-01-06", "月次速報（12月）"), "2025-12")
        self.assertIsNone(S.single("2026-06-01", "８月度 月次業績"))

    def test_conflicting_values_are_dropped(self):
        b = S.Bag()
        b.put("ov", "2026-01", 100)
        b.put("ov", "2026-01", 120)
        self.assertEqual(b.out(), {"ov": {}} if "ov" in b.out() else {})

    def test_yoy_from_amounts(self):
        s = {"m": {"2025-11": [None, 1000, "d"], "2026-11": [None, 871, "d"], "2024-11": [None, 0, "d"]}}
        S.from_amounts(s)
        self.assertEqual((s["m"]["2026-11"][0], s["m"]["2025-11"][0]), (87.1, None))

    def test_seven_other_companies_are_ignored(self):
        sh = [[["B12", "国内事業"], ["G12", "3月"], ["H12", "4月"], ["I12", "5月"]],
              [["B13", "セブン‐イレブン・"], ["C13", "既存店"], ["D13", "売上"], ["G13", "103.7"]], [["B14", "ジャパン"], ["E14", "客数"], ["G14", "99"]],
              [["C16", "チェーン全店"], ["D16", "売上"], ["G16", "103.5"]],
              [["B18", "ヨークベニマル"], ["C18", "既存店"], ["D18", "売上"], ["G18", "90"]],
              [["B31", "海外事業"], ["G31", "1月"], ["H31", "2月"], ["I31", "3月"]],
              [["B32", "7-Eleven, Inc."], ["C32", "米国内既存店"], ["D32", "商品売上"], ["G32", "101.9"]],
              [["B33", "（ドルベース）"], ["C33", "チェーン全店"], ["D33", "総売上計"], ["G33", "92.3"]], [["E34", "商品売上"], ["G34", "101.6"]]]
        got = S.p3382(sh, 2026)
        self.assertEqual(got, {"home2": {"2025-03": [103.7, None]}, "home": {"2025-03": [103.5, None]},
                               "us2": {"2025-01": [101.9, None]}, "us": {"2025-01": [101.6, None]}})

    def test_hand_file_shape(self):
        import json
        from pathlib import Path
        d = Path(__file__).parent / "data"
        hand = json.loads((d / "monthly_ov_hand.json").read_text(encoding="utf-8"))["codes"]
        auto = json.loads((d / "monthly_ov_jp.json").read_text(encoding="utf-8"))["codes"]
        for code in set(hand) & set(auto):                   # 자동으로 모으는 회사는 자동이 비운 옛 달만 손 파일에 둔다
            have = {x["id"]: x["m"] for x in auto[code]["series"]}
            for x in hand[code]["series"]:
                self.assertIn(x["id"], have)
                self.assertFalse(set(x["m"]) & set(have[x["id"]]), f"{code} {x['id']}")
        for code, rec in hand.items():
            self.assertTrue(rec["page"].startswith("https://"))
            need = {"ov"} if rec.get("ext") or code in auto else {"ov", "home"}
            self.assertTrue(need <= {s["side"] for s in rec["series"]}, code)
            for s in rec["series"]:
                for ym, (yoy, amt, day) in s["m"].items():
                    self.assertRegex(ym, r"^20\d\d-(0[1-9]|1[0-2])$")
                    self.assertTrue(yoy is not None or amt is not None)
                    self.assertTrue(yoy is None or 30 < yoy < 400, (code, ym, yoy))


if __name__ == "__main__":
    unittest.main()
