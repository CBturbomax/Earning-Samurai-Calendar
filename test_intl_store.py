"""해외 실적을 큰 파일(하루 한 번)과 작은 파일(그날 바뀐 회사·확인 시각)로 나눠 적어도 읽는 쪽이 같은 값을 보는지(12/24)."""
import contextlib
import io
import json
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import scrape_fin_intl as si


def rec(rev, end="2026-06-30", **more):
    return dict({"v": si.INTL_VER, "freq": "Q", "cur": "JPY", "src": "sa",
                 "points": [{"label": "2Q26", "end": end, "rev": rev, "opi": 1.0, "ni": None, "gp": None}], "gpv": 1}, **more)


class IntlStoreTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.big, self.new = Path(d.name) / "financials_intl.json", Path(d.name) / "financials_intl_new.json"

    def run_on(self, day, answers):
        """그날 한 번 돌린다. answers = {회사 코드: 받은 기록(없으면 None)}."""
        class Day(date):
            @classmethod
            def today(cls):
                return cls.fromisoformat(day)
        with mock.patch.multiple(si, OUT=self.big, NEW=self.new, PAUSE=0, date=Day, targets=dict, announcements=dict,
                                 queue=lambda old, *a: self.seen.update(old) or list(answers), url_for=lambda m, c: f"{m}:{c}",
                                 series=lambda u: answers[u] and dict(answers[u]), write_gp=lambda have: None,
                                 now_stamp=lambda: day + "T05:00"), \
                mock.patch.object(si.sys, "argv", ["x"]), contextlib.redirect_stdout(io.StringIO()):
            self.seen = {}
            si.main()
        return {k: r["points"][-1]["rev"] if r.get("points") else None for k, r in si.stocks_of(self.big).items()}

    def test_big_file_is_rewritten_once_a_day_and_readers_see_everything(self):
        self.big.write_text(json.dumps({"stocks": {"jp:1": rec(10.0, ts="2026-12-23T01:00"), "jp:2": rec(20.0, ts="2026-12-23T02:00"),
                                                   "hk:3": {"none": 1, "v": 2, "ts": "2026-12-23T03:00"}}}))
        self.assertEqual(self.run_on("2026-12-24", {"jp:1": rec(10.0), "hk:3": None}), {"jp:1": 10.0, "jp:2": 20.0, "hk:3": None})
        first = self.big.read_bytes()                          # 옛 꼴 → 시각을 떼고 한 번 옮겨 적는다
        self.assertNotIn(b'"ts"', first)
        self.assertEqual(json.loads(self.new.read_text())["stocks"], {})
        self.assertEqual(json.loads(self.new.read_text())["ts"],
                         {"jp:1": "2026-12-24T05:00", "jp:2": "2026-12-23T02:00", "hk:3": "2026-12-24T05:00"})

        now = self.run_on("2026-12-24", {"jp:2": rec(21.0, "2026-09-30"), "jp:4": rec(40.0)})
        self.assertEqual(now, {"jp:1": 10.0, "jp:2": 21.0, "hk:3": None, "jp:4": 40.0})
        self.assertEqual(self.seen["jp:2"]["ts"], "2026-12-23T02:00")      # 대기줄은 확인 시각을 그대로 본다
        self.assertEqual(self.big.read_bytes(), first)                     # 같은 날엔 큰 파일을 안 건드린다
        self.assertEqual(set(json.loads(self.new.read_text())["stocks"]), {"jp:2", "jp:4"})

        self.assertEqual(self.run_on("2026-12-25", {}), now)               # 이튿날 첫 실행이 합친다
        self.assertEqual(json.loads(self.new.read_text())["stocks"], {})
        self.assertEqual(json.loads(self.big.read_text())["stocks"]["jp:2"], rec(21.0, "2026-09-30"))

    def test_stale_or_broken_small_file_never_overrides_the_big_one(self):
        self.big.write_text(json.dumps({"day": "2026-12-25", "stocks": {"jp:1": rec(2.0)}}))
        self.new.write_text(json.dumps({"day": "2026-12-24", "stocks": {"jp:1": rec(1.0)}, "ts": {}}))
        self.assertEqual(si.stocks_of(self.big)["jp:1"], rec(2.0))
        self.new.write_text('{"day": "2026-12-2')
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(si.stocks_of(self.big)["jp:1"], rec(2.0))

    def test_quarters_pushed_out_of_the_source_window_are_kept(self):
        """소스가 최근 20분기만 주어도 앞서 받은 옛 분기는 남는다 — 통화·기준이 바뀐 회사는 잇지 않는다."""
        ends = [f"{y}-{m}" for y in range(2020, 2027) for m in ("03-31", "06-30", "09-30", "12-31")]
        full = lambda es, k=1.0, **more: dict(rec(1.0), points=[{"end": e, "rev": 100.0 * k + i, "opi": 1.0} for i, e in es], **more)
        e = list(enumerate(ends))
        prev, new = full(e[:20]), full(e[1:21])
        self.assertEqual([p["end"] for p in si.keep_old(prev, new)["points"]], ends[:21])
        self.assertEqual(si.keep_old(None, new), new)
        self.assertEqual(si.keep_old(full(e[:20], 3.0), new), new)                      # 매출 기준이 통째로 달라짐
        self.assertEqual(si.keep_old(dict(prev, cur="USD"), new), new)
        self.assertEqual(si.keep_old(full(e[:3]), new), new)                            # 겹치는 분기가 넷이 안 됨
        self.big.write_text(json.dumps({"stocks": {"jp:1": dict(prev, ts="2026-12-23T01:00")}}))
        self.run_on("2026-12-24", {"jp:1": new})
        self.assertEqual(len(si.stocks_of(self.big)["jp:1"]["points"]), 21)

    def test_every_reader_goes_through_stocks_of(self):
        """파일을 바로 열면 그날 바뀐 회사가 빠진다."""
        root = Path(si.__file__).parent
        for p in sorted(root.glob("*.py")):
            code = re.sub(r'"""[\s\S]*?"""|#.*', "", p.read_text(encoding="utf-8"))
            if "financials_intl.json" in code and p.name != Path(__file__).name:
                self.assertIn("stocks_of", code, p.name)


if __name__ == "__main__":
    unittest.main()
