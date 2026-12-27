# -*- coding: utf-8 -*-
"""어닝콜 전문 나누기(transcript_us.py) 회귀 검사."""
import unittest

import transcript_us as T

LONG = "Revenue grew across every region this quarter. " * 80


def page(items, turns):
    return ("<h2 id='c'>CALL PARTICIPANTS</h2><ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul><h2>SUMMARY</h2><p>요약</p>"
            "<h2>Full Conference Call Transcript</h2>" + "".join(f"<p><strong>{s}:</strong> {t}</p>" for s, t in turns)
            + "</div><aside><h2>Read Next</h2><p><strong>AD:</strong> buy</p></aside>")


TURNS = [("Operator", "Welcome. We will open for questions after the remarks."), ("Ann Lee", LONG + "</p><p>Second &amp; last."),
         ("Operator", "Our first question comes from the line of Bob Ray."), ("Bob Ray", "How is demand?"), ("Ann Lee", "Strong."),
         ("Carl Doe", "I agree.")]


class TestTranscript(unittest.TestCase):
    def test_turns(self):
        for li in ("Chief Financial Officer - Ann Lee", "Chief Financial Officer — Ann Lee"):       # 2026년에 줄표가 바뀌었다
            d = T.parse(page([li], TURNS))
            self.assertEqual([t["k"] for t in d["turns"]], ["o", "", "o", "q", "a", ""])             # Carl 은 누군지 모르니 표시 없음
            self.assertEqual(d["qa"], 2)
            self.assertEqual(d["turns"][1]["r"], "Chief Financial Officer")
            self.assertEqual(d["turns"][1]["p"][-1], "Second & last.")
            self.assertEqual(d["turns"][-1]["s"], "Carl Doe")                                        # 옆 광고는 안 들어온다

    def test_not_transcript(self):
        self.assertIsNone(T.parse("<h2>Full Conference Call Transcript</h2><p>Coming soon</p>"))

    def test_url(self):
        good = "https://www.fool.com/earnings/call-transcripts/2026/11/18/nvidia-nvda-q3-2027-earnings-call-transcript/"
        self.assertTrue(T.ok(good))
        for u in ("", good + "?x=1", "https://www.fool.com.evil.com/earnings/call-transcripts/2026/11/18/a/", "http://localhost/",
                  "https://www.fool.com/earnings/call-transcripts/2026/11/18/../../../x/", good + "\n"):
            self.assertFalse(T.ok(u), u)


if __name__ == "__main__":
    unittest.main()
