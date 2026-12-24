"""결산월을 바꾼 일본 회사의 옛 사업부 분기가 제 날짜에 서는지(12/24)."""
import unittest

import build


def total(fy, q, shift=0):
    """분기마다 다른 총매출 — 같은 값이 우연히 맞지 않게 한다."""
    return 1000 + (fy * 4 + q + shift) * 37 % 400


def company(spans):
    """[(결산월, 첫 해, 끝 해)] → (사업부 이력, 총매출)."""
    per, fin = {}, {}
    for m, a, b in spans:
        for fy in range(a, b + 1):
            for q in (1, 2, 3, 4):
                t = total(fy, q, m)
                per[(fy, q)] = {"가": t * .6, "나": t * .4}
                fin[build.jp_hist_end(fy, q, m)] = t
    return per, fin


class MonthsTest(unittest.TestCase):
    def test_company_that_never_changed(self):
        per, fin = company([(3, 2016, 2026)])
        self.assertEqual(build.jp_hist_months(per, fin, 3), {})

    def test_old_years_get_the_old_month(self):
        per, fin = company([(3, 2016, 2019), (12, 2021, 2026)])
        self.assertEqual(build.jp_hist_months(per, fin, 12), {y: 3 for y in range(2016, 2020)})

    def test_new_years_get_the_new_month(self):
        per, fin = company([(9, 2016, 2023), (12, 2025, 2026)])
        self.assertEqual(build.jp_hist_months(per, fin, 9), {2025: 12, 2026: 12})

    def test_two_matching_quarters_are_not_enough(self):
        per, fin = company([(3, 2016, 2024)])
        per[(2025, 1)], per[(2025, 2)] = {"가": 555.0}, {"가": 777.0}
        fin[build.jp_hist_end(2025, 1, 10)], fin[build.jp_hist_end(2025, 2, 10)] = 555.0, 777.0
        self.assertEqual(build.jp_hist_months(per, fin, 3), {})

    def test_segment_sum_that_never_equals_the_total_is_left_alone(self):
        per, fin = company([(3, 2016, 2026)])
        self.assertEqual(build.jp_hist_months(per, {e: v * 1.05 for e, v in fin.items()}, 3), {})


if __name__ == "__main__":
    unittest.main()
