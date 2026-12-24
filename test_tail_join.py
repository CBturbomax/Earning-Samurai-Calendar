"""손으로 모은 그림 뒤에 수집기의 새 분기를 잇는 규칙(12/24 — HCA 67%·GE헬스케어 30% 로 막대가 반 토막 났던 것)과 그 이웃 규칙."""
import unittest

import build
import markets

REV = {f"{q}Q{y}": 100.0 for y in (24, 25, 26) for q in (1, 2, 3, 4)}


def hand(names, rows):
    return {"names": list(names), "pts": [list(r) for r in rows]}


class TailTest(unittest.TestCase):
    def join(self, h, old, word="사업부", **kw):
        return build._tail_join(h, old, build._lab_key(h["pts"][-1][0]), REV, word, **kw)

    def test_new_division_comes_in_with_a_mark(self):
        """회사가 나눔을 바꿔 짝 없는 줄이 생기면 그 줄까지 이어 합이 매출과 맞게 한다."""
        h = hand(["영상", "초음파"], [["1Q25", 60, 40], ["2Q25", 61, 39], ["3Q25", 59, 41]])
        cut = self.join(h, {"names": ["영상", "첨단 초음파"], "pts": [["2Q25", 61, None], ["4Q25", 58, 42], ["1Q26", 57, 43]]})
        self.assertEqual([], cut)
        self.assertEqual(["영상", "초음파", "첨단 초음파"], h["names"])
        self.assertEqual([["4Q25", 58, None, 42], ["1Q26", 57, None, 43]], h["pts"][-2:])
        self.assertEqual([["4Q25", "사업부 기준 바뀜"]], h["marks"])

    def test_half_a_bar_is_not_drawn(self):
        """더해도 합이 매출과 안 맞으면 그 분기는 잇지 않는다 — 반쪽 막대보다 빈칸이 낫다."""
        h = hand(["영상", "초음파"], [["1Q25", 60, 40], ["2Q25", 61, 39], ["3Q25", 59, 41]])
        self.assertEqual(["4Q25"], self.join(h, {"names": ["영상", "서비스"], "pts": [["4Q25", 30, 130]]}))
        self.assertEqual("3Q25", h["pts"][-1][0])

    def test_names_that_differ_only_in_spaces_are_one_line(self):
        h = hand(["IT 서비스", "사회 인프라 사업"], [["1Q25", 60, 40], ["2Q25", 61, 39]])
        self.join(h, {"names": ["IT서비스", "사회 인프라"], "pts": [["3Q25", 62, 38]]})
        self.assertEqual((["IT 서비스", "사회 인프라 사업"], ["3Q25", 62, 38]), (h["names"], h["pts"][-1]))
        self.assertNotIn("marks", h)

    def test_regions_do_not_enter_a_division_picture(self):
        h = hand(["영상", "초음파"], [["1Q25", 60, 40], ["2Q25", 61, 39], ["3Q25", 59, 41]])
        self.assertEqual(["4Q25"], self.join(h, {"names": ["미국", "유럽"], "pts": [["4Q25", 70, 30]]}))
        self.assertEqual(["영상", "초음파"], h["names"])

    def test_hong_kong_needs_half_of_the_bar_already_matched(self):
        rows = [["1Q25", 60, 40], ["2Q25", 61, 39], ["3Q25", 59, 41]]
        old = {"names": ["영상", "임대 수입"], "pts": [["4Q25", 20, 80]]}
        h = hand(["영상", "초음파"], rows)
        self.assertEqual(["4Q25"], self.join(h, old, strict=True))
        self.assertEqual([], self.join(h, old))


    def test_new_line_only_where_it_helps(self):
        """부문 간 거래를 빼기 전인 해(에코스타 2025)에는 새 줄이 합을 넘치게 한다 — 그 분기는 비워 둔다."""
        h = hand(["방송", "무선"], [["1Q25", 60, 40], ["2Q25", 61, 39], ["3Q25", 59, 41]])
        self.assertEqual([], self.join(h, {"names": ["방송", "무선", "기타"], "pts": [["4Q25", 60, 40, 3], ["1Q26", 57, 40, 3]]}))
        self.assertEqual([["4Q25", 60, 40, None], ["1Q26", 57, 40, 3]], h["pts"][-2:])


class YearEndTest(unittest.TestCase):
    """결산 분기에 몰리는 부문(공사) — 연간이 아홉 달 누계의 두 배를 넘어도 이름이 똑같으면 받아 두고 부르는 쪽이 합을 본다."""
    ROWS = [(2024, q, n, "", v, None, "", "") for q, a, b in ((1, 10, 100), (2, 20, 200), (3, 30, 300)) for n, v in (("工事", a), ("販売", b))]
    YEAR = [(2024, "工事", 90, None), (2024, "販売", 410, None)]

    def test_big_last_quarter(self):
        self.assertNotIn("工事", build.jp_hist_quarters(self.ROWS, self.YEAR).get((2024, 4), {}))
        big = set()
        self.assertEqual({"工事": 60, "販売": 110}, build.jp_hist_quarters(self.ROWS, self.YEAR, big)[2024, 4])
        self.assertEqual({(2024, 4)}, big)


class ReitNameTest(unittest.TestCase):
    def test_apartment_reits_without_the_word(self):
        for name in ("AvalonBay Communities, Inc.", "Equity Residential", "Modiv Industrial, Inc.", "Elme Communities"):
            self.assertTrue(markets.excluded("us", name, "Real Estate"), name)
        self.assertFalse(markets.excluded("us", "CBRE Group, Inc.", "Real Estate"))
        self.assertFalse(markets.excluded("us", "Green Brick Residential Builders", "Consumer Discretionary"))


if __name__ == "__main__":
    unittest.main()
