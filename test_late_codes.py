"""맨 끝 분기만 빈 일본 회사를 언제 다시 받나."""
import unittest

from scrape_seg_jp_edinetdb import late_codes


class Late(unittest.TestCase):
    def go(self, got, today="2026-12-25", end="2026-09-30"):
        return late_codes({"jp:1942": end}, {"1942": got} if got else {}, today)

    def test_before_due(self):
        self.assertEqual(self.go("2026-08-20", today="2026-11-10"), set())

    def test_after_due(self):
        self.assertEqual(self.go("2026-08-20"), {"1942"})
        self.assertEqual(self.go(None), {"1942"})

    def test_no_daily_retry(self):
        self.assertEqual(self.go("2026-12-24"), set())
        self.assertEqual(self.go("2026-12-01"), {"1942"})

    def test_gives_up(self):
        self.assertEqual(self.go("2026-08-20", today="2027-04-01"), set())


if __name__ == "__main__":
    unittest.main()
