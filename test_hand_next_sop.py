# -*- coding: utf-8 -*-
"""hand_next.py 의 사업부별 이익(sop) 축 시험 — 표 모양 · 부호 · 누계 빼기 · 안 실어야 할 때.

  python3 test_hand_next_sop.py        (인터넷·저장소 자료를 안 쓴다. 표는 다 지어낸 작은 것)
"""
import unittest
from datetime import date

import hand_next as H
import handread as hr
import handsop as hs

NS = ["철강", "화학", "물류"]
V25, R25 = [120.5, -33.25, 18.875], [1500.25, 820.5, 310.125]       # 작년 상반기 이익·매출(백만)
V26, R26 = [141.625, -12.5, 22.75], [1610.5, 905.25, 333.375]        # 올해 상반기


def rec(ps, names=NS, cur="HKD", key="hk:09999"):
    """손값 한 회사 — ps = [(기간 끝, 달, 이익들, 매출들)]."""
    return {"key": key, "cur": cur, "sop": {"names": list(names), "basis": "부문이익", "periods": [
        {"end": e, "months": m, "v": dict(zip(names, v)), "r": {n: x for n, x in zip(names, r) if x is not None}, "src": "t"} for e, m, v, r in ps]}}


HALF = [("2024-12-31", 6, [101.0, -20.5, 12.25], [1400.0, 790.0, 280.5]), ("2025-06-30", 6, V25, R25),
        ("2025-12-31", 6, [130.0, -41.125, 25.5], [1555.5, 801.25, 322.75])]


def num(x, k=1000, loss="("):
    """백만 -> 천 단위 글자. 손실은 괄호(또는 △·−)."""
    s = f"{abs(round(x * k)):,}"
    return s if x >= 0 else f"({s})" if loss == "(" else loss + s


def line(lab, xs, w=14, at=34, **kw):
    return f"{lab:<{at}}" + "".join(f"{x if isinstance(x, str) else num(x, **kw):>{w}}" for x in xs)


def half(year, V, R, heads=("Steel", "Chemicals", "Logistics"), total=True, **kw):
    """가로 표 한 벌(칸 = 사업부) — 홍콩 공고의 부문 주석 꼴."""
    t = lambda xs: list(xs) + ([sum(xs)] if total else [])                                 # noqa: E731
    return "\n".join([f"Six months ended 30 June {year}", "", line("", list(heads) + ["Total"] * total), line("", ["HK$'000"] * (len(V) + total)), "",
                      line("Revenue from external customers", t(R)), "", line("Segment profit/(loss)", t(V), **kw), "",
                      line("Depreciation", t([x / 20 for x in R])), ""])


def side(V1, R1, V0, R0, names=("Steel", "Chemicals", "Logistics"), years=(2026, 2025), length="Six months ended 30 June"):
    """세로 표(줄 = 사업부, 매출 올해·작년 | 이익 올해·작년)."""
    return "\n".join([line("", ["Revenue", "", "Segment result", ""], 16), line("", [length, "", length, ""], 26),
                      line("", [str(y) for y in years] * 2, 16), line("", ["HK$'000"] * 4, 16), ""] +
                     [line(n, [a, b, c, d], 16) for n, a, b, c, d in zip(names, R1, R0, V1, V0)] +
                     ["", line("Total", [sum(R1), sum(R0), sum(V1), sum(V0)], 16)])


def read(ps, text, end, bar=False, rev=None, **kw):
    a = H.OpAxis(rec(ps, **kw))
    return H.read_sop(a, hr.Doc(text, bar), end, rev)


class Base(unittest.TestCase):
    def ok(self, got, V, R, names=NS):
        v, info = got
        self.assertIsNotNone(v, info)
        self.assertEqual({n: round(x, 3) for n, x in v["v"].items()}, dict(zip(names, V)))
        self.assertEqual({n: round(x, 3) for n, x in v["r"].items()}, {n: x for n, x in zip(names, R) if x is not None})
        return info

    def no(self, got, why="."):
        self.assertIsNone(got[0], got)
        self.assertRegex(got[1], why)


class Shapes(Base):
    def test_across_two_tables(self):
        """가로 표 두 벌(올해 표 아래 작년 표)."""
        info = self.ok(read(HALF, half(2026, V26, R26) + "\n" + half(2025, V25, R25), "2026-06-30"), V26, R26)
        self.assertTrue(info["shape"].startswith("가로"))
        self.assertIn("이익 합계", info["ev"])

    def test_across_prior_first(self):
        """작년 표가 먼저 나오는 공시도."""
        self.ok(read(HALF, half(2025, V25, R25) + "\n" + half(2026, V26, R26), "2026-06-30"), V26, R26)

    def test_down(self):
        """세로 표 — 한 줄에 매출(올해·작년)과 이익(올해·작년)."""
        info = self.ok(read(HALF, side(V26, R26, V25, R25), "2026-06-30"), V26, R26)
        self.assertTrue(info["shape"].startswith("세로"))

    def test_down_older_year_left(self):
        """작년 칸이 왼쪽인 세로 표."""
        self.ok(read(HALF, side(V25, R25, V26, R26, years=(2025, 2026)), "2026-06-30"), V26, R26)

    def test_down_two_blocks(self):
        """매출 토막과 이익 토막이 위아래로 선 세로 표(줄 이름이 같다)."""
        block = lambda t, X1, X0: "\n".join([t] + [line("  " + n, [a, b], 16) for n, a, b in zip(("Steel", "Chemicals", "Logistics"), X1, X0)] +      # noqa: E731
                                           [line("", [sum(X1), sum(X0)], 16), ""])
        head = "\n".join(["Six months ended 30 June", line("", ["2026", "2025"], 16), line("", ["HK$'000"] * 2, 16), ""])
        self.ok(read(HALF, head + block("Segment revenue", R26, R25) + block("Segment profit/(loss)", V26, V25), "2026-06-30"), V26, R26)

    def test_sec_table(self):
        """SEC 문서의 표(칸이 ' | ') — 달러 표시와 떨어진 괄호 '( 12,500 )'."""
        row = lambda n, *x: " | ".join([n] + [num(v).replace("(", "( ").replace(")", " )") for v in x])      # noqa: E731
        t = "\n".join(["Three months ended June 30,", " | 2026 | 2025 | 2026 | 2025", " | Revenue | Revenue | Segment profit | Segment profit"] +
                      [row(n, a, b, c, d) for n, a, b, c, d in zip(("Steel", "Chemicals", "Logistics"), R26, R25, V26, V25)])
        ps = [(e, 3, v, r) for e, _m, v, r in HALF]
        self.ok(read(ps, t, "2026-06-30", True, cur="USD", key="us:ZZZ"), V26, R26)

    def test_xbrl(self):
        """20-F 의 XBRL — 이익 꼬리표와 매출 꼬리표가 같은 축·멤버에서 함께 맞는다. 합계 꼬리표가 어긋나면 안 싣는다."""
        fx = [(tag, d, 4, f"Segments={m};", x * 1e6) for tag, d, X in (("Rev", "20251231", R25), ("Rev", "20261231", R26), ("Op", "20251231", V25), ("Op", "20261231", V26))
              for m, x in zip("ABC", X)]
        ps = [("2025-06-30", 6, [0.0] * 3, [0.0] * 3), ("2025-12-31", 6, V25, R25), ("2026-06-30", 6, [0.0] * 3, [0.0] * 3)]
        run = lambda f: H.read_sop(H.OpAxis(rec(ps, cur="USD", key="us:ZZZ")), hr.Xb(f), "2026-12-31", None)      # noqa: E731
        self.ok(run(fx), V26, R26)
        self.no(run(fx + [("Op", "20251231", 4, "", sum(V25) * 1e6), ("Op", "20261231", 4, "", sum(V26) * 1e6 + 9e6)]), "합계")


SEG = ("Steel", "Chemicals", "Logistics")


class Heads(Base):
    """머리줄이 '올해 | 작년' 한 쌍이 아닌 표."""

    def test_year_over_three_columns(self):
        """연도 하나 밑에 칸 셋(매출 | 비용 | 이익) — 홍콩거래소 분기 공고."""
        t = "\n".join([line("", ["", "Six months ended 30 June 2026", "", "", "Six months ended 30 June 2025", ""], 16),
                       line("", ["Revenue", "Expenses", "Profit"] * 2, 16), ""] +
                      [line(n, [a, a - b, b, c, c - d, d], 16) for n, a, b, c, d in zip(SEG, R26, V26, R25, V25)])
        self.assertIn("옆-3", self.ok(read(HALF, t, "2026-06-30"), V26, R26)["shape"])

    def test_margin_column_repeats(self):
        """이익 | 이익률 | 이익 | 이익률 — % 표시는 머리줄에만 있고 이익률이 칸을 차지한다."""
        rv = [line("", ["2026", "2025"], 16), line("", ["HK$'000"] * 2, 16), ""] + [line(n, [a, b], 16) for n, a, b in zip(SEG, R26, R25)]
        op = ["", line("", ["2026", "", "2025", ""], 13), line("", ["HK$'000", "%"] * 2, 13), ""] + \
            [line(n, [a, f"{100 * a / b:.1f}", c, f"{100 * c / d:.1f}"], 13) for n, a, b, c, d in zip(SEG, V26, R26, V25, R25)]
        self.ok(read(HALF, "\n".join(["Six months ended 30 June"] + rv + op), "2026-06-30"), V26, R26)

    def test_quarters_side_by_side(self):
        """올해 석 달 칸이 둘(3월 | 12월 | 3월, Q2 | Q1 | Q2) — 연도만 같고 달이 다른 칸을 올해로 읽지 않는다(ASMPT 00522 · CAE)."""
        ps = [(e, 3, v, r) for e, _m, v, r in HALF]
        row = lambda n, *x: " | ".join([n] + [num(v) for v in x])                          # noqa: E731
        t = lambda h: "\n".join([" | Revenue | Revenue | Revenue | Segment profit | Segment profit | Segment profit", h] +      # noqa: E731
                                [row(n, a, b, c, d, e, f) for n, a, b, c, d, e, f in zip(SEG, R26, [x * 1.01 for x in R26], R25, V26, [x * 0.9 for x in V26], V25)])
        ask = lambda h, end: read(ps, t(h), end, True, cur="USD", key="us:ZZZ")             # noqa: E731
        self.ok(ask(" | 2Q26 | 1Q26 | 2Q25 | 2Q26 | 1Q26 | 2Q25", "2026-06-30"), V26, R26)
        self.ok(ask(" | Jun. 30 2026 | Mar. 31 2026 | Jun. 30 2025 | Jun. 30 2026 | Mar. 31 2026 | Jun. 30 2025", "2026-06-30"), V26, R26)
        self.no(ask(" | 1Q26 | 4Q25 | 2Q25 | 1Q26 | 4Q25 | 2Q25", "2026-06-30"))

    def test_months_down_the_page(self):
        """PDF 도 — 3월 | 12월 | 3월 표에 12월을 물으면 답이 없다."""
        ps = [("2024-12-31", 3, V25, R25)] + [(e, 3, v, r) for e, _m, v, r in HALF[2:]]
        t = "\n".join([line("", ["31 March", "31 December", "31 March"] * 2, 15), line("", ["2026", "2025", "2025"] * 2, 15), ""] +
                      [line(n, [a, a * 1.1, b, c, c * 1.2, d], 15) for n, a, b, c, d in zip(SEG, R26, R25, V26, V25)])
        self.no(read(ps, t, "2025-12-31"))

    def test_years_of_another_table(self):
        """머리줄에 연도가 없는 표 — 본문 너머 다른 표의 연도를 끌어다 쓰지 않는다(SBI 8473 — 위쪽 주식 수 줄)."""
        body = "The following discussion covers the operating performance of each of the reportable segments of the Group for the period under review,"
        t = lambda mid: "\n".join([line("Weighted shares", ["Six months 2026", "Six months 2025"], 16)] + mid + ["", line("", ["Revenue", "", "Profit", ""], 16)] +      # noqa: E731
                                  [line(n, [a, b, c, d], 16) for n, a, b, c, d in zip(SEG, R26, R25, V26, V25)])
        self.no(read(HALF, t([body]), "2026-06-30"), "증거")

    def test_words_instead_of_years(self):
        """머리말이 연도 대신 '이번 보고기간 | 작년 같은 기간'(A+H 상장사)."""
        tb = lambda t, X, Y: [t, line("", ["Current reporting period", "Same period last year"], 30)] + [line(n, [a, b], 30) for n, a, b in zip(SEG, X, Y)] + [""]      # noqa: E731
        self.ok(read(HALF, "\n".join(tb("Operating revenue", R26, R25) + tb("Gross profit", V26, V25)), "2026-06-30"), V26, R26)
        self.no(read(HALF, "\n".join(tb("Operating revenue", R26, R25) + tb("Gross profit", V26, V25)).replace("Same period last year", "Amount of adjustment "), "2026-06-30"))


class Apart(Base):
    """매출 표와 이익 표가 따로 선 공시."""
    HEAD = ["Six months ended 30 June", line("", ["2026", "2025"], 16), line("", ["HK$'000"] * 2, 16), ""]

    def test_revenue_two_pages_profit_side_by_side(self):
        """매출은 두 벌(올해 표 · 작년 표), 이익은 옆 칸(CK허치슨)."""
        rv = lambda y, X: [f"Six months ended 30 June {y}", line("", ["Goods", "Services", "Total"]), ""] + [line(n, [x * .75, x * .25, x]) for n, x in zip(SEG, X)] + [""]      # noqa: E731
        t = rv(2026, R26) + rv(2025, R25) + ["Segment results"] + self.HEAD + [line(n, [a, b], 16) for n, a, b in zip(SEG, V26, V25)]
        self.ok(read(HALF, "\n".join(t), "2026-06-30"), V26, R26)

    def test_subtotals_without_names(self):
        """사업부 줄이 이름 없는 소계(스와이어) — 묶음 이름으로 올해 표의 소계를 찾는다."""
        def page(y, V, R):
            out = [f"Six months ended 30 June {y}", line("", ["Revenue", "Profit"]), ""]
            for n, v, r in zip(SEG, V, R):
                out += [n, line("  Mainland", [r * .6, v - 3]), line("  Overseas", [r * .4, 3.0]), line("", [r, v])]
            return out + [""]
        self.ok(read(HALF, "\n".join(page(2026, V26, R26) + page(2025, V25, R25)), "2026-06-30"), V26, R26)

    def test_labels_differ(self):
        """매출 표의 줄은 'Subtotal', 이익 표의 줄은 사업부 이름 — 줄 차례와 값으로 잇는다. 작년 값이 같은 다른 줄이 올해 갈리면 안 싣는다."""
        rv = [x for n, a, b in zip(SEG, R26, R25) for x in (n, line("  Third parties", [a * .7, b * .7], 16), line("  Related parties", [a * .3, b * .3], 16), line("  Subtotal", [a, b], 16))]
        t = lambda sub: "\n".join(["Revenue"] + self.HEAD + rv + ["", "Gross profit"] + self.HEAD +      # noqa: E731
                                  [x for n, a, b in zip(SEG, V26, V25) for x in ([line(n, [a, b], 16)] + ([line("  of which domestic", [sub, b], 16)] if sub and n == "Steel" else []))])
        self.ok(read(HALF, t(None), "2026-06-30"), V26, R26)
        self.no(read(HALF, t(99.5), "2026-06-30"), "값이 같던 다른 줄")

    def test_prior_row_below(self):
        """이름표 있는 올해 줄 밑에 이름표 없는 작년 줄(인포시스) — 연도가 안 적혀 총매출로 확인될 때만."""
        t = "\n".join([line("Particulars", list(SEG)), line("Revenue", R26), line("", R25), line("Segment profit", V26), line("", V25)])

        class Rev:
            def pairs(self, key, cur, end, pend, months, half=False):
                return [(sum(R25), sum(R26))]
        self.ok(read(HALF, t, "2026-06-30", rev=Rev()), V26, R26)
        self.no(read(HALF, t, "2026-06-30"), "증거")

    def test_a_statement_for_each_segment(self):
        """사업부마다 손익표 하나 — 매출 줄 이름은 저마다 다르고 이익 줄 이름은 같다(데카르트). 작은 숫자가 아는 다른 기간과 우연히 같아도 읽는다."""
        V0, R0, V1, R1 = [139.1, 4.4, 1.7], [173.7, 12.1, 1.9], [162.2, 5.2, 2.8], [201.7, 13.8, 2.8]
        ps = [("2025-06-30", 3, V0, R0), ("2026-03-31", 3, [150.5, 5.2, 2.8], [190.5, 12.9, 3.0])]
        t = "\n".join([" | 2026 | 2025"] + [x for n, a, b, c, d in zip(SEG, R1, R0, V1, V0) for x in (
            n, f"{n} revenues | {a} | {b}", f"Cost of revenues | {a - c:.1f} | {b - d:.1f}", f"Gross margin | {c} | {d}", f"Gross margin percentage | {c / a:.0%} | {d / b:.0%}")])
        self.assertTrue(self.ok(read(ps, t, "2026-06-30", True, cur="USD", key="us:ZZZ"), V1, R1)["shape"].startswith("낱장"))

    def test_revenue_column_is_not_profit(self):
        """이익 자리로 옮겨 간 칸이 올해 매출이면 버린다."""
        t = ["Revenue"] + self.HEAD + [line(n, [a, b], 16) for n, a, b in zip(SEG, R26, R25)] + ["", "Overview"] + self.HEAD + \
            [line(n, [a, b], 16) for n, a, b in zip(SEG, R26, V25)]
        self.no(read(HALF, "\n".join(t), "2026-06-30"), "매출 칸")


class Sign(Base):
    def test_loss_marks(self):
        """손실 — 괄호 · 숫자와 떨어진 괄호 · 전각 괄호 · △ · −."""
        want = [141.625, -912.5, 22.75]
        t = half(2026, want, R26) + "\n" + half(2025, V25, R25)
        self.assertIn("(912,500)", t)
        for mark in ("(912,500)", "(   912,500)", "( 912,500 )", "（912,500）", "△912,500", "−912,500", "-912,500"):
            with self.subTest(mark):
                old = " " * max(0, len(mark) - 9) + "(912,500)"
                got = read(HALF, t.replace(old, mark.rjust(len(old))), "2026-06-30")
                if got[0]:                                 # 못 읽는 표기는 안 싣는 쪽이라야 한다 — 부호를 뒤집어 싣지만 않으면 된다
                    self.ok(got, want, R26)
                elif mark in ("(912,500)", "(   912,500)", "( 912,500 )", "-912,500"):
                    self.fail((mark, got))

    def test_turned_to_profit(self):
        """작년 손실이 올해 흑자."""
        want = [141.625, 7.125, 22.75]
        self.ok(read(HALF, half(2026, want, R26) + "\n" + half(2025, V25, R25), "2026-06-30"), want, R26)

    def test_prior_sign_must_match(self):
        """작년 값이 부호만 다르면(이익 줄이 아니라 손실을 양수로 적은 표) 안 싣는다."""
        self.no(read(HALF, half(2026, V26, R26) + "\n" + half(2025, [abs(x) for x in V25], R25), "2026-06-30"), "글에 없음|한 표에")


class Cumulative(Base):
    def test_year_minus_half(self):
        """연간 공시 — 하반기 = 연간 − 상반기."""
        ps = HALF[1:] + [("2026-06-30", 6, V26, R26)]
        y25 = [[a + b for a, b in zip(ps[0][i], ps[1][i])] for i in (2, 3)]
        h2 = [151.0, 18.25, 30.375], [1702.0, 911.5, 350.25]
        y26 = [[a + b for a, b in zip(x, y)] for x, y in zip((V26, R26), h2)]
        t = (half(2026, *y26) + "\n" + half(2025, *y25)).replace("Six months ended 30 June", "Year ended 31 December")
        info = self.ok(read(ps, t, "2026-12-31"), *h2)
        self.assertEqual(info["k"], 2)

    def test_first_half_missing(self):
        """올해 상반기를 모르면 연간에서 뺄 것이 없다 — 안 싣는다."""
        y25 = [[a + b for a, b in zip(HALF[1][i], HALF[2][i])] for i in (2, 3)]
        t = (half(2026, *y25) + "\n" + half(2025, *y25)).replace("Six months ended 30 June", "Year ended 31 December")
        self.no(read(HALF[1:], t, "2026-12-31"))

    def test_odd_difference(self):
        """앞 기간 손값과 연간 공시의 사업부 기준이 다르면 뺀 값이 이상해진다 — 안 싣는다."""
        ps = HALF[1:] + [("2026-06-30", 6, V26, [1610.5, 905.25, 660.0])]
        y25 = [[a + b for a, b in zip(ps[0][i], ps[1][i])] for i in (2, 3)]
        y26 = [292.625, 5.75, 53.125], [3312.5, 1816.75, 683.625]                          # 물류 매출 683.6 − 660 = 23.6(작년 322.75)
        t = (half(2026, *y26) + "\n" + half(2025, *y25)).replace("Six months ended 30 June", "Year ended 31 December")
        self.no(read(ps, t, "2026-12-31"), "작년과 너무 다름")


class Refuse(Base):
    def test_prior_profit_differs(self):
        """작년 이익이 하나라도 안 맞으면(다시 쓴 값·다른 기준) 안 싣는다."""
        for i in range(3):
            bad = [x + (4.0 if j == i else 0) for j, x in enumerate(V25)]
            self.no(read(HALF, half(2026, V26, R26) + "\n" + half(2025, bad, R25), "2026-06-30"), "글에 없음|한 표에")

    def test_revenue_differs(self):
        """이익은 다 맞는데 매출이 안 맞으면 안 싣는다."""
        bad = [x * 1.07 for x in R25]
        self.no(read(HALF, half(2026, V26, R26) + "\n" + half(2025, V25, bad), "2026-06-30"), "글에 없음|한 표에")

    def test_one_segment_is_not_enough(self):
        """이익과 매출을 다 아는 사업부가 하나뿐이면 묻지 않는다."""
        ps = [(e, m, v, [r[0], None, None]) for e, m, v, r in HALF]
        self.no(read(ps, half(2026, V26, R26) + "\n" + half(2025, V25, R25), "2026-06-30"), "둘 미만")

    def test_new_segment(self):
        """올해 표에 새 사업부 칸이 생기면(칸 수가 다르다) 그대로 옮기지 않는다."""
        t = half(2026, V26 + [9.5], R26 + [77.0], ("Steel", "Chemicals", "Logistics", "Energy")) + "\n" + half(2025, V25, R25)
        self.no(read(HALF, t, "2026-06-30"))

    def test_column_that_was_empty_last_year(self):
        """작년엔 줄표이던 칸이 올해 차면(새 사업) 합계 칸이 없는 표에서도 안 싣는다."""
        hs4 = SEG + ("Energy",)
        t = lambda e: (half(2026, V26 + [e], R26 + [e * 9], hs4, total=False) + "\n" + half(2025, V25 + [0], R25 + [0], hs4, total=False)).replace(" 0", " –")      # noqa: E731
        self.ok(read(HALF, t(0), "2026-06-30"), V26, R26)
        self.no(read(HALF, t(9.5), "2026-06-30"), "작년엔 없던 줄")

    def test_bracket_left_open(self):
        """괄호가 한쪽만 읽힌 이익 줄 — 부호를 모르니 안 싣는다."""
        t = half(2026, V26, R26, total=False) + "\n" + half(2025, V25, R25, total=False)
        self.ok(read(HALF, t, "2026-06-30"), V26, R26)
        self.no(read(HALF, t.replace("(12,500)", "(12,500 "), "2026-06-30"), "괄호")

    def test_profit_table_without_years(self):
        """매출 표에만 연도가 있고 이익 표는 칸 틀이 다르다 — 이익 칸이 올해라는 말이 없으면 안 싣는다."""
        t = ["Revenue"] + Apart.HEAD + [line(n, [a, b], 16) for n, a, b in zip(SEG, R26, R25)] + ["", "Segment profit"] + \
            [line(n, [a, a * 1.3, b], 16) for n, a, b in zip(SEG, V26, V25)]
        self.no(read(HALF, "\n".join(t), "2026-06-30"), "증거")

    def test_garbled_twin_row(self):
        """작년엔 '외부 매출' 과 '매출' 이 같고 매출 줄 한 칸이 깨져 안 읽혔다(타이힝 06811) — 올해 두 줄이 갈리면 안 싣는다."""
        def page(y, V, R, inner):
            a = half(y, V, R, total=False).split("\n")
            i = next(i for i, x in enumerate(a) if x.startswith("Revenue"))
            a[i + 1] = line("Segment turnover", [("l," + num(R[0])[2:]) if y == 2025 else num(R[0]), R[1] + inner, R[2]])
            return "\n".join(a)
        self.ok(read(HALF, page(2026, V26, R26, 0) + "\n" + page(2025, V25, R25, 0), "2026-06-30"), V26, R26)
        self.no(read(HALF, page(2026, V26, R26, 16.5) + "\n" + page(2025, V25, R25, 0), "2026-06-30"), "값이 같던 다른 줄")

    def test_renamed_columns(self):
        """칸 수는 같은데 사업부가 바뀐 표(신련신 01866)."""
        t = half(2026, V26, R26, ("Steel", "Ammonia", "Shipping")) + "\n" + half(2025, V25, R25, ("Steel", "Furfuryl", "Trading"))
        self.no(read(HALF, t, "2026-06-30"), "사업부 이름이")

    def test_total_does_not_add_up(self):
        """작년엔 합계 칸이 우리 합과 같았는데 올해는 다르다 — 줄이 하나 더 있거나 부호를 잘못 읽은 것."""
        t = half(2026, V26, R26) + "\n" + half(2025, V25, R25)
        s = num(sum(V26))
        self.assertIn(s, t)
        self.no(read(HALF, t.replace(s, num(sum(V26) + 20)), "2026-06-30"), "합")

    def test_same_year_columns(self):
        """옆 칸이 같은 해면(석 달 칸 · 이익률 칸) 올해로 보지 않는다."""
        self.no(read(HALF, side(V26, R26, V25, R25, years=(2025, 2025)), "2026-06-30"))

    def test_two_years_back(self):
        """작년 공시(올해 칸 = 2025, 작년 칸 = 2024)에 2026 을 물으면 답이 없어야 한다."""
        old = [101.5, -8.25, 11.0], [1390.0, 777.5, 299.25]
        self.no(read(HALF, half(2025, V25, R25) + "\n" + half(2024, *old), "2026-06-30"))
        self.no(read(HALF, side(V25, R25, *old, years=(2025, 2024)), "2026-06-30"))

    def test_margin_column_without_percent(self):
        """% 표시가 지워진 이익률 칸을 이익으로 읽지 않는다(아머스포츠 — 126.5 옆의 18.8). 매출 표와 이익 표는 칸 수도 다르다."""
        ns = ["테크니컬", "볼"]
        P, Q, N, M = [71.8, 13.2], [508.9, 313.7], [126.5, 67.2], [674.2, 389.9]
        rev_ = ["For the three months ended June 30,", "In millions | 2026 | 2025 | % Change"] + \
            [f"{n} | {a} | {b} | {100 * a / b - 100:.1f}" for n, a, b in zip(("Technical Apparel", "Ball & Racquet Sports"), M, Q)]
        op = lambda h: ["", "SEGMENT ADJUSTED OPERATING PROFIT", "For the three months ended June 30,", h] + \
            [f"{n} | {a} | {100 * a / m:.1f} | {b} | {100 * b / q:.1f}" for n, a, b, m, q in zip(("Technical Apparel", "Ball & Racquet Sports"), N, P, M, Q)]      # noqa: E731
        ps = [("2025-06-30", 3, P, Q), ("2025-09-30", 3, [61.0, 70.5], [700.0, 395.5])]
        run = lambda h: read(ps, "\n".join(rev_ + op(h)), "2026-06-30", True, names=ns, cur="USD", key="us:ZZZ")      # noqa: E731
        self.ok(run("In millions | 2026 | % of Segment Revenues | 2025 | % of Segment Revenues"), N, M, ns)
        self.no(run("In millions | Amount | % of Segment Revenues | Amount | % of Segment Revenues"))      # 이익 표가 올해라는 말이 없으면 안 싣는다

    def test_two_tables_disagree(self):
        """작년 값은 같은데 올해 값이 다른 표가 또 있으면(汇量 01860) 안 싣는다."""
        other = [V26[0] - 1.25, V26[1] - 0.5, V26[2]]
        extra = "\n".join(["", "Segment results are as follows:", "Six months ended 30 June", line("", ["2026", "2025"], 16)] +
                          [line(n, [a, b], 16) for n, a, b in zip(("Steel", "Chemicals", "Logistics"), other, V25)])
        self.no(read(HALF, half(2026, V26, R26) + "\n" + half(2025, V25, R25) + "\n" + extra, "2026-06-30"), "다르게")

    def test_new_revenue_line_outside_the_table(self):
        """작년엔 부문 매출 합 = 총매출이었는데 올해는 손익계산서 매출이 더 크다(라이선스 수입이 새로 생긴 스야오 01093) — 총매출이 아직 없어도 글로 안다."""
        t = half(2026, V26, R26) + "\n" + half(2025, V25, R25)
        pl = lambda x: "\n".join(["Six months ended 30 June", line("", ["2026", "2025"], 16), line("Turnover", [x, sum(R25)], 16), line("Cost of sales", [x * .8, sum(R25) * .81], 16), "", ""])      # noqa: E731
        self.ok(read(HALF, pl(sum(R26)) + t, "2026-06-30"), V26, R26)
        self.no(read(HALF, pl(sum(R26) + 77) + t, "2026-06-30"), "작년 매출 합 옆에")

    def test_group_revenue_disagrees(self):
        """머리줄은 맞아도 매출 합이 우리 총매출과 어긋나면 안 싣는다."""
        class Rev:
            def pairs(self, key, cur, end, pend, months, half=False):
                return [(sum(R25), sum(R26) * 1.3)]
        self.no(read(HALF, half(2026, V26, R26) + "\n" + half(2025, V25, R25), "2026-06-30", rev=Rev()), "총매출")


class Plumbing(Base):
    """hand_next 의 이음새 — 축별 판 · 같은 공시를 다시 안 여는 것 · 적는 꼴."""

    def setUp(self):
        self.keep = H.docs_of, H.Store.save, H.date
        H.date = type("D", (date,), {"today": classmethod(lambda c: date(2026, 9, 1))})
        self.n, self.text = 0, half(2026, V26, R26) + "\n" + half(2025, V25, R25)

        def docs(job, _cik):
            def op():
                self.n += 1
                return hr.Doc(self.text, False), self.text
            return [("2026-08-20", "u1", "Interim results 2026", op)]
        H.docs_of = docs
        H.Store.save = lambda s, force=True: None
        self.st = H.Store()
        self.st.st, self.st.asked, self.st.look, self.st.n = {}, {}, {}, {"공시": 0, "칸": 0, "실패": 0}

    def tearDown(self):
        H.docs_of, H.Store.save, H.date = self.keep

    def run_one(self, r):
        class Rev:
            def pairs(self, *a):
                return []

            sums = pairs
            s = []

            def span(self, *a):
                return None
        j = H.Job(r, self.st.st.get(r["key"]) or {})
        if j.want:
            H.one(j, self.st, Rev(), {}, lambda: 999)
        return j

    def test_writes_what_segop_reads(self):
        import segop
        r = rec(HALF)
        self.run_one(r)
        got = self.st.st["hk:09999"]["sop"]["periods"]
        self.assertEqual([(p["end"], p["months"]) for p in got], [("2026-06-30", 6)])
        self.assertEqual(got[0]["r"]["화학"], R26[1])
        r["sop"]["periods"] += got
        out = segop.hand({"hk:09999": r})["hk:09999"]
        self.assertEqual(out["pts"][-1][0], "2026-06-30")
        self.assertEqual(out["pts"][-1][3], [round(x * 1e6) for x in V26])

    def test_not_opened_twice(self):
        """못 읽은 공시는 까닭을 적고 다시 안 연다. sop 판(SVER)만 올리면 그 축만 다시 본다."""
        self.text = "nothing here"
        r = rec(HALF[1:])
        r["seg"] = {"names": NS, "periods": [{"end": p["end"], "months": 6, "v": p["r"]} for p in r["sop"]["periods"]]}
        self.run_one(r)
        a = self.st.asked["u1"]
        self.assertEqual((self.n, sorted(a["why"]), a["v"], a["s"]), (1, ["seg", "sop"], H.VER, H.SVER))
        self.run_one(r)
        self.assertEqual(self.n, 1)
        del a["s"]                                         # sop 를 보기 전에 적힌 기록
        seen, keep = [], H.read_doc
        H.read_doc = lambda job, src, d, ends, rev, prev=(): seen.append(sorted(ends)) or keep(job, src, d, ends, rev, prev)
        try:
            self.run_one(r)
        finally:
            H.read_doc = keep
        self.assertEqual((self.n, seen), (2, [["sop"]]))
        self.assertEqual(sorted(self.st.asked["u1"]["why"]), ["seg", "sop"])


if __name__ == "__main__":
    unittest.main()
