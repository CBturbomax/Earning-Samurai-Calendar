"""분기 컨센서스를 묻는 순서 — 추정이 없는 종목이 맨 앞을 차지해 큰 회사가 멈추지 않는지(12/24)."""
import unittest

from scrape_cons_q import order


class OrderTest(unittest.TestCase):
    def setUp(self):
        self.caps = {f"us:HAVE{i}": 100 - i for i in range(30)} | {f"us:NONE{i}": 500 - i for i in range(60)}
        self.old = {f"us:HAVE{i}": {"mc": 1, "ts": f"2026-12-{10 + i % 15:02d}T00:00"} for i in range(30)}

    def test_known_companies_are_refreshed_even_when_most_have_no_estimate(self):
        first = order(list(self.caps), self.old, {}, self.caps)[:20]
        self.assertEqual(sum(k in self.old for k in first), 15)
        self.assertEqual(self.old[first[0]]["ts"][:10], "2026-12-10")     # 가장 오래된 것부터

    def test_everyone_is_asked_exactly_once(self):
        got = order(list(self.caps), self.old, {}, self.caps)
        self.assertEqual(sorted(got), sorted(self.caps))

    def test_recently_blank_company_waits_behind_the_unasked(self):
        rest = [k for k in order(list(self.caps), self.old, {"us:NONE0": "2026-12-24T00:00"}, self.caps) if k not in self.old]
        self.assertEqual(rest[0], "us:NONE1")
        self.assertEqual(rest[-1], "us:NONE0")


if __name__ == "__main__":
    unittest.main()
