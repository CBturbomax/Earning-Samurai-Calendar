# -*- coding: utf-8 -*-
"""콘퍼런스 수집(conf_us.py) 회귀 검사 — 망을 쓰지 않는다."""
import base64
import unittest
from datetime import date, timedelta
from unittest import mock

import conf_us as C


class TestConf(unittest.TestCase):
    def test_windows(self):
        w = C.windows(date(2026, 9, 1), date(2026, 11, 10))
        self.assertEqual((w[0][0], w[-1][1]), ("2026-09-01", "2026-11-10"))
        self.assertTrue(all(a[1] == b[0] for a, b in zip(w, w[1:])))
        self.assertTrue(all((date.fromisoformat(b) - date.fromisoformat(a)).days <= 30 for a, b in w))

    def test_pick(self):
        r = lambda i, c="KO", d="2026-12-02T15:00:00+00:00", t="MS Consumer": {"id": i, "ticker": c, "callDate": d, "title": t}
        rows = [r("a"), r("b", t="MS  consumer"), r("c", c="ZZZ"), r("d", d="2027-01-05T00:00:00+00:00"), r("e", t="다른 행사"), r("f", t="셋째"), r("g", d=None)]
        got = C.pick(rows, lambda c: c == "KO", {"f": 1}, "2026-12-28")
        self.assertEqual([x["id"] for x in got], ["a", "e"])       # 겹친 것·남의 회사·앞날·이미 한 것·날짜 없는 것은 빠진다

    def test_script(self):
        t = lambda n: {"speakerName": n, "speakerRole": "CFO", "text": "hi"}
        full = [{"data": [t("Ann")], "hasMore": True, "totalTurnCount": 2}, {"data": [t("Bob")], "hasMore": False, "totalTurnCount": 2}]
        with mock.patch.object(C, "api", side_effect=full):
            self.assertEqual(C.script("x"), "Ann (CFO): hi\nBob (CFO): hi")
        with mock.patch.object(C, "api", return_value={"data": [t("Ann")], "hasMore": False, "totalTurnCount": 9}):
            self.assertEqual(C.script("x"), "")                    # 덜 온 대본은 쓰지 않는다

    def test_merge(self):
        ev = lambda i: {"id": str(i), "date": (date(2026, 1, 1) + timedelta(days=i)).isoformat()}
        got = C.merge({"events": [ev(i) for i in range(1, C.KEEP + 1)]}, ev(200))
        self.assertEqual((len(got), got[0]["id"], got[-1]["id"]), (C.KEEP, "200", "2"))
        self.assertEqual(len(C.merge({"events": got}, ev(200))), C.KEEP)

    def test_seal(self):
        with mock.patch.dict("os.environ", {"EQUIBLES_KEY": "test-key-1234567890"}):
            s = C.seal({"code": "KO", "x": "비밀 글"})
            self.assertNotIn("비밀 글".encode(), base64.b64decode(s))
            self.assertEqual(C.unseal(s)["x"], "비밀 글")
        with mock.patch.dict("os.environ", {"EQUIBLES_KEY": "other-key-1234567890"}):
            with self.assertRaises((RuntimeError, ValueError)):
                C.unseal(s)                                        # 열쇠가 바뀌면 덮어쓰지 않고 멈춘다

    def test_budget(self):
        with mock.patch.dict("os.environ", {"EQUIBLES_KEY": "x"}), mock.patch.object(C, "USED", [C.REQS]):
            with self.assertRaises(C.Budget):
                C.api("investor-events/recent")

    def test_no_leak(self):
        src = (C.HERE / "conf_us.py").read_text(encoding="utf-8")
        for line in src.splitlines():
            if "print(" in line:
                self.assertNotRegex(line, r"\bt\[|text|ans\b(?!w)|_why")  # 공개 로그에 회사·대본을 찍지 않는다


if __name__ == "__main__":
    unittest.main()
