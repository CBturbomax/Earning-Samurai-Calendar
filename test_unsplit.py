"""야후 시세 바로잡기 — 주식분할(markets.unsplit · scrape_px.repair)은 분할 기록이 있고 일봉이 정말 그만큼 한 번 끊긴 회사만 고치고,
둘로 갈려 오는 이번 주(scrape_px.weeks_of)는 한 줄로 합친다. 숫자는 실제 시세."""
import copy
import unittest
from datetime import datetime, timedelta, timezone

import scrape_px
from markets import unsplit


def ts(d):
    return int(datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp())


def res(rows, splits=(), vol=1000):
    """rows = [(날짜, 종가[, 고가])], splits = [(날짜, 새 주식, 옛 주식)] -> 야후 chart.result[0] 모양."""
    c = [r[1] for r in rows]
    return {"timestamp": [ts(r[0]) for r in rows],
            "indicators": {"quote": [{"open": list(c), "high": [r[2] if len(r) > 2 else r[1] for r in rows], "low": list(c), "close": list(c),
                                      "volume": [vol] * len(rows)}]},
            "events": {"splits": {str(ts(d)): {"date": ts(d), "numerator": a, "denominator": b} for d, a, b in splits}}}


def col(r, k="close"):
    return [c and round(c, 2) for c in r["indicators"]["quote"][0][k]]


def weekly(rows):
    """일봉 -> 야후 주봉 모양(월요일 0시, 그 주 마지막 종가·최고 고가)."""
    out = {}
    for d, c in rows:
        mon = (datetime.fromisoformat(d) - timedelta(days=datetime.fromisoformat(d).weekday(), hours=9)).isoformat()
        out[mon] = (mon, c, max(c, out[mon][2]) if mon in out else c)
    return list(out.values())


SHIMAMURA = [("2026-02-13", 11050.0), ("2026-02-16", 10930.0), ("2026-02-17", 11040.0), ("2026-02-18", 3713.3333), ("2026-02-19", 3629.0)]
LINK = [("2025-10-13", 6.8467), ("2025-10-14", 7.8433), ("2025-10-15", 6.5533), ("2025-10-16", 6.4), ("2025-10-17", 5.9467), ("2025-10-20", 6.68),
        ("2025-10-21", 6.22), ("2025-10-22", 6.1933), ("2025-10-23", 6.6533), ("2025-10-24", 6.5267), ("2025-10-27", 6.5733), ("2025-10-28", 6.2533),
        ("2025-10-29", 6.27), ("2025-10-30", 6.46), ("2025-10-31", 6.3), ("2025-11-03", 6.16), ("2025-11-04", 5.57), ("2025-11-05", 5.25),
        ("2025-11-06", 5.185), ("2025-11-07", 5.08)]
REZI = [("2026-07-31", 23.8692), ("2026-08-03", 25.2122), ("2026-08-04", 26.17), ("2026-08-05", 26.24), ("2026-08-06", 26.07), ("2026-08-07", 26.08),
        ("2026-08-10", 24.21), ("2026-08-11", 24.24), ("2026-08-12", 25.71), ("2026-08-13", 20.46), ("2026-08-14", 20.5)]
CAN = [("2026-11-25", 0.125), ("2026-11-27", 0.129), ("2026-11-30", 0.123), ("2026-12-01", 0.131), ("2026-12-02", None), ("2026-12-03", None),
       ("2026-12-04", 2.54), ("2026-12-07", 1.95), ("2026-12-08", 1.2)]


class UnsplitTest(unittest.TestCase):
    def test_shimamura(self):
        r = res(SHIMAMURA, [("2026-02-19", 3, 1)])
        self.assertEqual([("2026-02-19", 3.0)], unsplit(r))
        self.assertEqual([3683.33, 3643.33, 3680.0, 3713.33, 3629.0], col(r))
        self.assertEqual([3000, 3000, 3000, 1000, 1000], col(r, "volume"))
        once = copy.deepcopy(r)
        self.assertEqual([], unsplit(r))                     # 다시 불러도 또 나누지 않는다
        self.assertEqual(once, r)

    def test_break_ten_days_before_the_split(self):
        """딥제로 02723 — 10-16 에 10대1 인데 야후는 10-06 부터 나눈 값이다."""
        r = res([("2026-10-02", 696.5), ("2026-10-05", 747.0), ("2026-10-06", 70.65), ("2026-10-07", 73.55), ("2026-10-16", 52.6)], [("2026-10-16", 10, 1)])
        self.assertEqual([("2026-10-16", 10.0)], unsplit(r))
        self.assertEqual([69.65, 74.7, 70.65, 73.55, 52.6], col(r))

    def test_already_adjusted_is_left_alone(self):
        for rows, split in (([("2026-02-17", 3680.0), ("2026-02-18", 3713.0), ("2026-02-19", 3200.0), ("2026-02-20", 3250.0)], ("2026-02-19", 3, 1)),
                            (LINK, ("2025-10-29", 3, 2)), (REZI, ("2026-08-04", 1437, 1000))):
            r = res(rows, [split])
            self.assertEqual([], unsplit(r))
            self.assertEqual([round(c, 2) for _, c in rows], col(r))

    def test_two_day_dip_keeps_the_old_prices(self):
        """TOPIX ETF 1306 — 분할일과 다음 날만 두 번 나눠 왔다. 옛 시세는 멀쩡하니 나누면 안 된다."""
        rows = [("2026-03-26", 382.6), ("2026-03-27", 382.7), ("2026-03-30", 37.64), ("2026-03-31", 37.14), ("2026-04-01", 389.2), ("2026-04-02", 383.0)]
        r = res(rows, [("2026-03-30", 10, 1)])
        self.assertEqual([], unsplit(r))
        self.assertEqual([c for _, c in rows], col(r))

    def test_real_crash_without_split_record(self):
        rows = [("2026-12-04", 23.6), ("2026-12-07", 22.3), ("2026-12-08", 10.0), ("2026-12-09", 5.7)]
        r = res(rows)
        self.assertEqual([], unsplit(r))
        self.assertEqual([c for _, c in rows], col(r))

    def test_reverse_split_and_two_splits(self):
        r = res(CAN, [("2026-12-04", 1, 25)])                # 병합 앞 이틀은 야후에 종가가 없다
        self.assertEqual([("2026-12-04", 0.04)], unsplit(r))
        self.assertEqual([3.12, 3.23, 3.07, 3.27, None, None, 2.54, 1.95, 1.2], col(r))
        r = res([("2024-02-19", 16000.0), ("2024-02-20", 16100.0), ("2024-02-21", 8000.0)] + SHIMAMURA, [("2024-02-21", 2, 1), ("2026-02-19", 3, 1)])
        self.assertEqual(2, len(unsplit(r)))
        self.assertEqual([2666.67, 2683.33, 2666.67], col(r)[:3])

    def test_one_broken_bar_is_dropped(self):
        """퓨처 4722 — 상장폐지 직전 1대 1,000만 병합을 야후가 한 봉에만 곱해 왔다."""
        r = res([("2026-12-07", 2433.0), ("2026-12-14", 2434.0), ("2026-12-21", 24350000000.0), ("2026-12-22", 2435.0)], [("2026-12-23", 1, 10000000)])
        self.assertEqual([], unsplit(r))
        self.assertEqual([2433.0, 2434.0, None, 2435.0], col(r))

    def test_small_stock_dividend_and_empty(self):
        r = res([("2026-05-01", 100.0), ("2026-05-04", 91.0)], [("2026-05-04", 11, 10)])
        self.assertEqual([], unsplit(r))
        self.assertEqual([100.0, 91.0], col(r))
        self.assertEqual([], unsplit({}))


class RepairTest(unittest.TestCase):
    """주봉·3개월봉 — 주봉에서는 후보만 고르고 일봉으로 확인한다."""

    def run_repair(self, week, quarter, daily, split):
        asked, keep = [], scrape_px.get
        w, m = ({"chart": {"result": [res(x, [split])]}} for x in (week, quarter))

        def fake(url):
            asked.append(url)
            if daily is None:
                raise OSError("막힘")
            return {"chart": {"result": [res(daily, [split])]}}
        scrape_px.get = fake
        try:
            scrape_px.repair("x", "http://y", w, m)
        finally:
            scrape_px.get = keep
        return scrape_px.res(w), scrape_px.res(m), asked

    def test_natural_fall_after_a_split_is_not_a_split(self):
        for rows, split in ((LINK, ("2025-10-29", 3, 2)), (REZI, ("2026-08-04", 1437, 1000))):
            week, quarter = weekly(rows), [("2025-07-01", 30.0, 33.0), ("2025-10-01", 20.0, 31.0), ("2026-01-01", 14.0, 21.0)]
            w, m, asked = self.run_repair(week, quarter, rows, split)
            self.assertEqual(1, len(asked))                  # 주봉만 보면 분할처럼 생겼다 — 일봉으로 확인한다
            self.assertEqual([round(x[1], 2) for x in week], col(w))
            self.assertEqual([33.0, 31.0, 21.0], col(m, "high"))

    def test_shimamura_week_and_quarter(self):
        week = [("2026-02-01T15:00:00", 10700.0, 10900.0), ("2026-02-08T15:00:00", 11050.0, 11080.0), ("2026-02-15T15:00:00", 3537.0, 11100.0),
                ("2026-02-22T15:00:00", 3500.0, 3600.0)]
        quarter = [("2025-09-30T15:00:00", 10800.0, 11600.0), ("2025-12-31T15:00:00", 3400.0, 11400.0), ("2026-03-31T15:00:00", 3300.0, 3500.0)]
        w, m, _ = self.run_repair(week, quarter, SHIMAMURA, ("2026-02-19", 3, 1))
        self.assertEqual([3566.67, 3683.33, 3537.0, 3500.0], col(w))
        self.assertEqual([3633.33, 3693.33, 3700.0, 3600.0], col(w, "high"))     # 끊긴 주의 고가는 나누기 전 값이다
        self.assertEqual([3866.67, 3800.0, 3500.0], col(m, "high"))

    def test_no_daily_answer_changes_nothing(self):
        week = [("2026-02-08T15:00:00", 11050.0), ("2026-02-15T15:00:00", 3537.0), ("2026-02-22T15:00:00", 3500.0)]
        w, _, asked = self.run_repair(week, week, None, ("2026-02-19", 3, 1))
        self.assertEqual((1, [11050.0, 3537.0, 3500.0]), (len(asked), col(w)))

    def test_all_time_high_is_never_below_the_52_week_high(self):
        day = datetime(2026, 12, 21, tzinfo=timezone.utc)
        rows = [((day - timedelta(weeks=60 - i)).date().isoformat(), 100.0, 150.0 if i == 40 else 101.0) for i in range(61)]
        s = scrape_px.summary({"chart": {"result": [res(rows)]}}, {"chart": {"result": [res([("2026-07-01", 100.0, 120.0), ("2026-10-01", 100.0, 110.0)])]}})
        self.assertEqual((33.3, 33.3), (s[7], s[8]))


class ThisWeekTest(unittest.TestCase):
    """야후는 이번 주를 「어제까지의 봉」과 「오늘 시세」 두 줄로 준다."""
    MSFT = [("2026-09-14", 493.78), ("2026-09-21", 516.17), ("2026-09-28", 517.53), ("2026-10-05", 535.07), ("2026-10-12", 529.05),
            ("2026-10-19", 524.51), ("2026-10-26", 521.91), ("2026-11-02", 530.61), ("2026-11-09", 523.88), ("2026-11-16", 484.52),
            ("2026-11-23", 492.85), ("2026-11-30", 450.0), ("2026-12-07", 439.91), ("2026-12-14", 452.15)]

    def summary(self, rows):
        return scrape_px.summary({"chart": {"result": [res([(d + "T05:00:00" if len(d) == 10 else d, *x) for d, *x in rows])]}})

    def test_four_weeks_ago_is_four_weeks_ago(self):
        split = self.summary(self.MSFT + [("2026-12-21", 458.91), ("2026-12-23T21:00:01", 460.21)])
        self.assertEqual(["2026-12-23", 460.21, -6.6, -10.8], split[:4])        # 합치기 전에는 +2.3 · -11.1 이었다
        whole = self.summary(self.MSFT + [("2026-12-21", 460.21)])
        self.assertEqual(split[1:4], whole[1:4])                                # 한 줄로 온 주도 그대로

    def test_high_earlier_this_week_is_a_new_high(self):
        """그레이미디어 GTN — 이번 주 고가 8.19 가 석 달 최고인데, 오늘 줄만 보면 신고가가 아니었다."""
        rows = [(d, 6.0, 6.3) for d, _ in self.MSFT] + [("2026-12-21", 7.77, 8.19), ("2026-12-23T21:00:02", 7.77, 7.8)]
        self.assertEqual(0, self.summary(rows)[6])


if __name__ == "__main__":
    unittest.main()
