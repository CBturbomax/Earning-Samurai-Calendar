"""야후 시세의 주식분할(markets.unsplit) — 분할 기록과 끊긴 자리가 둘 다 있을 때만 고친다."""
import copy
import unittest
from datetime import datetime, timezone

from markets import unsplit


def res(rows, splits=(), vol=1000):
    """rows = [(날짜, 종가[, 고가])], splits = [(날짜, 새 주식, 옛 주식)] -> 야후 chart.result[0] 모양."""
    t = lambda d: int(datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp())
    c = [r[1] for r in rows]
    return {"timestamp": [t(r[0]) for r in rows],
            "indicators": {"quote": [{"open": list(c), "high": [r[2] if len(r) > 2 else r[1] for r in rows], "low": list(c), "close": list(c),
                                      "volume": [vol] * len(rows)}]},
            "events": {"splits": {str(t(d)): {"date": t(d), "numerator": a, "denominator": b} for d, a, b in splits}}}


def close(r):
    return [c and round(c, 2) for c in r["indicators"]["quote"][0]["close"]]


SHIMAMURA = [("2026-02-13", 11050.0), ("2026-02-16", 10930.0), ("2026-02-17", 11040.0), ("2026-02-18", 3713.3333), ("2026-02-19", 3629.0)]


class UnsplitTest(unittest.TestCase):
    def test_shimamura(self):
        r = res(SHIMAMURA, [("2026-02-19", 3, 1)])
        self.assertEqual([("2026-02-19", 3.0)], unsplit(r))
        self.assertEqual([3683.33, 3643.33, 3680.0, 3713.33, 3629.0], close(r))
        self.assertEqual([3000, 3000, 3000, 1000, 1000], r["indicators"]["quote"][0]["volume"])
        once = copy.deepcopy(r)
        self.assertEqual([], unsplit(r))                     # 다시 불러도 또 나누지 않는다
        self.assertEqual(once, r)

    def test_already_adjusted_is_left_alone(self):
        rows = [("2026-02-16", 3643.0), ("2026-02-17", 3680.0), ("2026-02-18", 3713.0), ("2026-02-19", 3200.0), ("2026-02-20", 3250.0)]
        r = res(rows, [("2026-02-19", 3, 1)])
        self.assertEqual([], unsplit(r))
        self.assertEqual([c for _, c in rows], close(r))

    def test_real_crash_without_split_record(self):
        rows = [("2026-12-04", 23.6), ("2026-12-07", 22.3), ("2026-12-08", 10.0), ("2026-12-09", 5.7)]
        r = res(rows)
        self.assertEqual([], unsplit(r))
        self.assertEqual([c for _, c in rows], close(r))

    def test_weekly_bar_with_old_price_mixed_in(self):
        r = res([("2026-02-02", 10700.0, 10900.0), ("2026-02-09", 11050.0, 11080.0), ("2026-02-16", 3537.0, 11100.0), ("2026-02-23", 3500.0, 3600.0)],
                [("2026-02-19", 3, 1)])
        self.assertEqual(1, len(unsplit(r)))
        self.assertEqual([3633.33, 3693.33, 3700.0, 3600.0], [round(h, 2) for h in r["indicators"]["quote"][0]["high"]])

    def test_reverse_split_and_two_splits(self):
        r = res([("2026-03-02", 0.5), ("2026-03-03", 0.52), ("2026-03-04", 5.1), ("2026-03-05", 5.0)], [("2026-03-04", 1, 10)])
        self.assertEqual([("2026-03-04", 0.1)], unsplit(r))
        self.assertEqual([5.0, 5.2, 5.1, 5.0], close(r))
        r = res([("2024-02-19", 16000.0), ("2024-02-20", 16100.0), ("2024-02-21", 8000.0)] + SHIMAMURA, [("2024-02-21", 2, 1), ("2026-02-19", 3, 1)])
        self.assertEqual(2, len(unsplit(r)))
        self.assertEqual([2666.67, 2683.33, 2666.67], close(r)[:3])

    def test_one_broken_bar_is_dropped(self):
        """퓨처 4722 — 상장폐지 직전 1대 1,000만 병합을 야후가 한 봉에만 곱해 왔다."""
        r = res([("2026-12-07", 2433.0), ("2026-12-14", 2434.0), ("2026-12-21", 24350000000.0), ("2026-12-22", 2435.0)], [("2026-12-23", 1, 10000000)])
        self.assertEqual([], unsplit(r))
        self.assertEqual([2433.0, 2434.0, None, 2435.0], close(r))

    def test_small_stock_dividend_and_empty(self):
        r = res([("2026-05-01", 100.0), ("2026-05-04", 91.0)], [("2026-05-04", 11, 10)])
        self.assertEqual([], unsplit(r))
        self.assertEqual([100.0, 91.0], close(r))
        self.assertEqual([], unsplit({}))


if __name__ == "__main__":
    unittest.main()
