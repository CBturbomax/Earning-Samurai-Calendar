# -*- coding: utf-8 -*-
"""hand_next.tail_recs — 손값 파일이 없는 회사의 뒤처진 그림을 손값처럼 내놓는가.  python3 test_tail_recs.py (지어낸 작은 자료만)"""
import json
import tempfile
import unittest
from pathlib import Path

import hand_next as H

ENDS = ["2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]
LAB = ["2Q25", "3Q25", "4Q25", "1Q26", "2Q26", "3Q26"]
REV = [100e6, 110e6, 120e6, 130e6, 140e6, 150e6]


class R:
    s = [{"jp:1111": ("JPY", {e: r / 1e6 for e, r in zip(ENDS, REV)})}]


def run(seg, only=(), have=()):
    p = {"fin": {k: {"freq": "Q", "cur": "JPY", "points": [[a, b, None] for a, b in zip(LAB, REV)]} for k in seg}, "seg": seg, "geo": {}}
    old = H.HERE
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "index.html").write_text('<script id="payload" type="application/json">' + json.dumps(p) + "</script>", encoding="utf-8")
        H.HERE = Path(d)
        try:
            return list(H.tail_recs(R, only, have))
        finally:
            H.HERE = old


def pts(n):
    return {"names": ["가", "나"], "pts": [[a, r * .6, r * .4] for a, r in zip(LAB[:n], REV)]}


class T(unittest.TestCase):
    def test_late(self):
        r, = run({"jp:1111": pts(4)})
        ps = r["seg"]["periods"]
        self.assertEqual([(p["end"], p["label"]) for p in ps], list(zip(ENDS[:4], LAB[:4])))
        self.assertEqual(ps[-1]["v"], {"가": 78.0, "나": 52.0})
        self.assertEqual({e for _, e in H.Job(r, {}).want} & set(ENDS), set(ENDS[4:]))

    def test_not_late(self):
        self.assertEqual(run({"jp:1111": pts(6)}), [])

    def test_hand_wins_and_market(self):
        self.assertEqual(run({"jp:1111": pts(4)}, have=[("jp:1111", "seg")]), [])
        self.assertEqual(run({"us:AAA": pts(4)}), [])

    def test_made_up_chart(self):
        self.assertEqual(run({"jp:1111": {**pts(4), "unitNote": "비중 × 매출"}}), [])


if __name__ == "__main__":
    unittest.main()
