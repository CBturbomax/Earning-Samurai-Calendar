"""소스가 막혔을 때 가진 것을 지우거나, 못 받은 것을 '봤다'고 적거나, 오래 붙들지 않는지(12/24 전체 점검)."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import scrape_caps
import scrape_desc
import scrape_fcst
import scrape_fin
import scrape_fin_jp
import scrape_us
import scrape_us_fpi
from markets import NASDAQ_UA


def quiet():
    return contextlib.redirect_stderr(io.StringIO())


class NasdaqCalendarTest(unittest.TestCase):
    def test_past_day_fetched_before_it_ended_is_fetched_again(self):
        today = date(2026, 12, 24)
        self.assertTrue(scrape_us.stale("2026-12-18", {"2026-12-18": "2026-12-17T14:56:34+00:00"}, today))
        self.assertFalse(scrape_us.stale("2026-12-18", {"2026-12-18": "2026-12-19T23:10:00+00:00"}, today))
        self.assertFalse(scrape_us.stale("2026-12-18", {}, today))

    def test_long_dead_source_is_knocked_once_and_reported(self):
        today, old = date.today(), datetime.now(timezone.utc) - timedelta(days=7)
        days = [(today + timedelta(days=i)).isoformat() for i in range(5)]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "us.json"
            out.write_text(json.dumps({"ok_days": days, "rows": [], "seen": {k: old.isoformat() for k in days}}))
            get = mock.Mock(side_effect=TimeoutError("timed out"))
            with mock.patch.object(scrape_us, "OUT", out), mock.patch.object(scrape_us, "get", get), \
                    mock.patch.object(scrape_us.time, "sleep"), quiet(), \
                    contextlib.redirect_stdout(io.StringIO()) as said, self.assertRaises(SystemExit):
                scrape_us.main(today, today + timedelta(days=4))
        self.assertEqual(get.call_count, 1)
        self.assertIn("::error::", said.getvalue())


class NasdaqNameTest(unittest.TestCase):
    def test_every_nasdaq_request_gives_our_own_name(self):
        """브라우저인 척하면 답을 안 준다(12/17~24). 나스닥을 부르는 곳을 새로 만들면 여기에도 넣는다."""
        for ask in (lambda: scrape_us.get(scrape_us.BASE + "?date=2026-12-28", 1), lambda: scrape_fin.reported("AAPL"),
                    lambda: scrape_us_fpi.screener({}), scrape_caps.us_sectors, lambda: scrape_desc.us_desc("AAPL"),
                    lambda: scrape_fcst.nasdaq_years("AAPL")):
            with mock.patch("urllib.request.urlopen", side_effect=OSError("막힘")) as net, quiet(), contextlib.suppress(Exception):
                ask()
            sent = net.call_args.args[0]
            self.assertIn("//api.nasdaq.com/", sent.full_url)
            self.assertEqual(sent.get_header("User-agent"), NASDAQ_UA, sent.full_url)


class ForeignFilerTest(unittest.TestCase):
    def test_dead_screener_does_not_stop_sec_filings(self):
        old = {"screen": {"ts": "2026-12-17T05:16:00+00:00", "rows": {"UL": [150, "Unilever", "", ""]}}}
        with mock.patch.object(scrape_us_fpi, "get", side_effect=TimeoutError("timed out")) as get, quiet():
            first = scrape_us_fpi.screener(old)
            scrape_us_fpi.screener({"screen": first})
            self.assertEqual(first["rows"], old["screen"]["rows"])
            self.assertEqual(get.call_count, 1)             # 3분마다 다시 두드리지 않는다
            with self.assertRaises(TimeoutError):
                scrape_us_fpi.screener({})


class KeepWhatWeHaveTest(unittest.TestCase):
    def test_eps_history_survives_a_nasdaq_outage(self):
        eps = {"done": [{"period": "Sep 2026", "consensus": 1.0, "actual": 1.1}], "upcoming": None}
        points = [{"end": "2026-09-30", "label": "3Q26", "rev": 100}]
        rec = {"freq": "Q", "cur": "USD", "src": "sec", "points": points}

        def get(url, ua, timeout=30):
            if "tickers" in url:
                return {"0": {"ticker": "ABC", "cik_str": 1}}
            raise scrape_fin.Throttled("HTTP 403")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "fin.json"
            out.write_text(json.dumps({"stocks": {"ABC": dict(rec, eps=eps, ts="2026-12-01T00:00")}}))
            with mock.patch.multiple(scrape_fin, OUT=out, OUT_W=out, BACKFILL=Path(d) / "no", EPS_KEEP=Path(d) / "no",
                                     get=get, series=lambda *a: dict(rec), targets=lambda: {}, queue=lambda *a: ["ABC"]), \
                    mock.patch.object(scrape_fin.time, "sleep"), quiet(), contextlib.redirect_stdout(io.StringIO()):
                scrape_fin.main()
            self.assertEqual(json.loads(out.read_text())["stocks"]["ABC"]["eps"], eps)

    def test_blocked_japanese_filing_is_tried_again(self):
        saved = {}
        row = {"code": "8281", "name": "X", "title": "決算短信", "zip": "a.zip", "time": "13:00", "pdf": ""}
        with mock.patch.multiple(scrape_fin_jp, PAUSE=0, BACK_DAYS=1, announcements=lambda day: [row],
                                 get=mock.Mock(side_effect=scrape_fin_jp.Throttled("HTTP 503")),
                                 save=lambda stocks, done, *a, **k: saved.update(done=set(done))), \
                quiet(), contextlib.redirect_stdout(io.StringIO()):
            scrape_fin_jp.collect()
        self.assertNotIn("a.zip", saved["done"])


if __name__ == "__main__":
    unittest.main()
