"""환율 이름 — 야후가 'JPY=X' 를 가끔 'USDJPY=X' 로 돌려준다. 그대로 담으면 엔 환율이 빠져 일본 회사의 연간 표가 통째로 사라진다."""
import unittest

import scrape_caps as S


class RateNameTest(unittest.TestCase):
    def test_usd_prefix_is_dropped(self):
        keep, S.fetch = S.fetch, lambda syms: [{"symbol": "USDJPY=X", "regularMarketPrice": 161.9}, {"symbol": "HKD=X", "regularMarketPrice": 7.8}]
        try:
            self.assertEqual(S.fx_rates({"JPY", "HKD", "USD"}), {"USD": 1.0, "JPY": 161.9, "HKD": 7.8})
        finally:
            S.fetch = keep


if __name__ == "__main__":
    unittest.main()
