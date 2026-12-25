# -*- coding: utf-8 -*-
"""segop.py 시험 — 이름 짝짓기 · 기간 이름 · 검산 · 반기 회사 · 두 시장 상장.

  python3 test_segop.py        (build 를 부르지 않는다. 자료는 다 지어낸 작은 표)
"""
import copy
import unittest

import segop

Q_END = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}


def ends(y0, n, step=1):
    """y0 년 1분기부터 n 분기(step=2 면 반기)의 (이름, 종료일)."""
    out = []
    for i in range(n):
        if step == 1:
            q, y = i % 4 + 1, y0 + i // 4
            out.append((f"{q}Q{y % 100}", f"{y}-{Q_END[q]}"))
        else:
            h, y = i % 2 + 1, y0 + i // 2
            out.append((f"{h}H{y % 100}", f"{y}-{Q_END[2 * h]}"))
    return out


def company(n=12, y0=2023, names=("North America", "AWS"), step=1):
    """매출 600·400(조금씩 큼), 이익률 5%·30%, 본사 비용 20 인 회사 — (RAW, 화면 실적, {종료일: 이름}, 매출 그림)."""
    es, pts, fp, seg = ends(y0, n, step), [], [], []
    for i, (lab, end) in enumerate(es):
        r = [(600 + 7 * i) * 1e6, (400 + 11 * i) * 1e6]
        o = [round(r[0] * .05), round(r[1] * .30)]
        pts.append([end, 3 * step, r, o])
        fp.append([lab, sum(r), sum(o) - 20e6])
        seg.append([lab, r[0], r[1]])
    raw = {"names": list(names), "b": "영업이익", "cur": "USD", "pts": pts, "marks": []}
    return raw, {"freq": "Q" if step == 1 else "H", "cur": "USD", "points": fp}, {e: lab for lab, e in es}, {"names": ["북미", "아마존웹서비스"], "pts": seg}


KO = {"North America": "북미", "AWS": "클라우드"}.get
ko = lambda n: KO(n) or n                                                                  # noqa: E731


def draw(raw, fp, e2l, sg=None, key="us:X", **kw):
    why = {}
    got, no = segop.picture(key, copy.deepcopy(raw), fp, e2l, sg, ko, why=why, **kw)
    return got, no, why


class Name(unittest.TestCase):
    def test_value_pair(self):
        """매출이 같은 줄이면 매출 그림의 이름과 색을 쓴다(번역표의 이름이 달라도)."""
        raw, fp, e, sg = company()
        sg = dict(sg, names=["북미", "아마존웹서비스"], ci=[3, 7])
        got, _no, _why = draw(raw, fp, e, sg)
        self.assertEqual(got["names"], ["북미", "아마존웹서비스"])
        self.assertEqual(got["ci"], [3, 7])

    def test_order_does_not_matter(self):
        raw, fp, e, sg = company()
        sg = {"names": ["아마존웹서비스", "북미"], "pts": [[r[0], r[2], r[1]] for r in sg["pts"]]}
        got, _no, _why = draw(raw, fp, e, sg)
        self.assertEqual((got["names"], got["ci"]), (["북미", "아마존웹서비스"], [1, 0]))

    def test_unmatched_uses_table_and_free_colour(self):
        """값이 안 맞으면 번역표 이름, 색은 매출 그림이 안 쓰는 번호."""
        raw, fp, e, sg = company()
        sg = {"names": ["제품", "서비스"], "pts": [[r[0], r[1] * .5, r[2] * 1.7] for r in sg["pts"]]}
        got, _no, _why = draw(raw, fp, e, sg)
        self.assertEqual(got["names"], ["북미", "클라우드"])
        self.assertFalse({0, 1} & set(got["ci"]))

    def test_two_rows_never_share_a_name(self):
        raw, fp, e, _sg = company(names=("Retail East", "Retail West"))
        got, no = segop.picture("us:X", raw, fp, e, None, lambda n: "소매")
        self.assertEqual(no, "")
        self.assertEqual(len(set(got["names"])), 2)

    def test_renamed_segment_is_one_row(self):
        """때가 안 겹치는 두 줄이 같은 이름이 되면(이름만 바뀐 사업부) 한 줄로 잇는다."""
        raw, fp, e, sg = company()
        old = [[p[0], 3, [p[2][0], p[2][1], None], [p[3][0], p[3][1], None]] if i < 6 else [p[0], 3, [p[2][0], None, p[2][1]], [p[3][0], None, p[3][1]]]
               for i, p in enumerate(raw["pts"])]
        got, _no, _why = draw(dict(raw, names=["North America", "Amazon Web Services", "AWS"], pts=old), fp, e, sg)
        self.assertEqual(got["names"], ["북미", "아마존웹서비스"])
        self.assertTrue(all(x is not None for r in got["pts"] for x in r[1:]))

    def test_kanji_left(self):
        raw, fp, e, _sg = company(names=("自動車", "AWS"))
        self.assertIsNone(draw(raw, fp, e)[0])

    def test_fragment_row(self):
        """재료가 못 이은 한두 칸짜리 토막 줄 — 매출 그림의 같은 줄과 값이 똑같으면 그 줄에 잇는다."""
        raw, fp, e, sg = company()
        raw["names"] = ["North America", "AWS", "AWS business (2)"]
        for i, p in enumerate(raw["pts"]):
            p[2], p[3] = (p[2] + [None], p[3] + [None]) if i != 7 else ([p[2][0], None, p[2][1]], [p[3][0], None, p[3][1]])
        got, _no, _why = draw(raw, fp, e, sg)
        self.assertEqual(got["names"], ["북미", "아마존웹서비스"])
        self.assertTrue(all(x is not None for r in got["pts"] for x in r[1:]))

    def test_names_that_only_start_like_corporate(self):
        """Corporate Payments 는 진짜 사업부다."""
        raw, fp, e, _sg = company(names=("Corporate Payments", "Total Wine"))
        self.assertEqual(draw(raw, fp, e)[0]["names"], ["Corporate Payments", "Total Wine"])

    def test_small_kanji_row(self):
        """한글로 못 옮긴 작은 줄은 그 줄만 뺀다."""
        raw, fp, e, sg = company()
        raw["names"].append("新規事業")
        for p in raw["pts"]:
            p[2].append(3e6)
            p[3].append(-1e6)
        self.assertEqual(draw(raw, fp, e, sg)[0]["names"], ["북미", "아마존웹서비스"])

    def test_outside_sales_picture(self):
        """매출 그림은 밖에 판 것만, 이익 표는 사업부끼리 판 것까지(늘 3% 크다) — 1% 로는 안 맞지만 같은 줄이다. 손값에는 안 쓴다."""
        raw, fp, e, sg = company(names=("四輪事業", "AWS"))
        sg = {"names": ["자동차 사업", "아마존웹서비스"], "pts": [[r[0], r[1] * .97, r[2]] for r in sg["pts"]]}
        self.assertEqual(segop.picture("us:X", raw, fp, e, sg, lambda n: {"四輪事業": "사륜"}.get(n, n))[0]["names"], ["자동차 사업", "아마존웹서비스"])
        self.assertEqual(segop.picture("us:X", dict(raw, names=["사륜", "AWS"], hand=1), fp, e, sg, ko)[0]["names"][0], "사륜")

    def test_cost_lines_are_not_segments(self):
        """비용 항목(도미노피자 'Cost of Sales Food')은 사업부가 아니다 — 비용 표뿐인 회사는 안 싣는다. 매출 항목 이름보다는 우리 이름을 쓴다."""
        raw, fp, e, sg = company()
        raw["names"] += ["Cost of Sales Food", "Lifo Impact"]
        for p in raw["pts"]:
            p[2] += [None, None]
            p[3] += [90e6, -3e6]
        self.assertEqual(draw(raw, fp, e, sg)[0]["names"], ["북미", "아마존웹서비스"])
        trial = dict(raw, names=["Early Stage", "Late Stage", "Depreciation Expense", "Overhead"], pts=[[p[0], 3, [None] * 4, [-9e6, -20e6, -1e6, -2e6]] for p in raw["pts"]])
        self.assertEqual(draw(trial, fp, e, sg)[1], "비용 항목뿐")
        self.assertEqual(draw(company()[0], fp, e, dict(sg, names=["북미 매출", "아마존웹서비스"]))[0]["names"], ["북미", "아마존웹서비스"])

    def test_two_names_in_turns(self):
        """서류마다 이름이 다른 한 사업부 — 꼬리 '(2)' 거나 닮은 이름이 번갈아 나오면 한 줄로. 안 닮았으면(삿포로 국내 ↔ 주류) 안 잇는다."""
        raw, fp, e, _sg = company(names=("북미", "간병 케어"))
        for i, p in enumerate(raw["pts"]):
            p[2], p[3] = ([p[2][0], p[2][1], None], [p[3][0], p[3][1], None]) if i % 2 else ([p[2][0], None, p[2][1]], [p[3][0], None, p[3][1]])
        see = lambda b, c: segop.picture("jp:1", copy.deepcopy(dict(raw, names=["북미", b, c])), fp, e, None, ko)[0]["names"]      # noqa: E731
        self.assertEqual(see("간병 케어 사업", "간병·재활 사업"), ["북미", "간병 케어 사업"])
        self.assertEqual(see("클라우드", "클라우드 (2)"), ["북미", "클라우드"])
        self.assertEqual(see("주류", "국내"), ["북미", "주류", "국내"])

    def test_name_of_today_wins(self):
        """매출 그림은 이름이 바뀐 해에 줄을 갈아탄다(DTS) — 옛 칸이 더 많이 맞아도 지금 칸이 맞는 줄의 이름을 쓴다. 옛 줄은 제 이름으로."""
        raw, fp, e, _sg = company(names=("업무 솔루션", "플랫폼 기술"))
        turn = {"names": ["기술 솔루션", "플랫폼 기술", "업무 솔루션"],
                "pts": [[p[0], p[2][0], p[2][1], None] if i < 8 else [p[0], p[2][1], None, p[2][0]] for i, p in enumerate(raw["pts"])]}
        turn["pts"] = [[q[0]] + r[1:] for q, r in zip(fp["points"], turn["pts"])]
        self.assertEqual(draw(raw, fp, e, turn)[0]["names"], ["업무 솔루션", "기술 솔루션"])

    def test_two_segments_under_one_name(self):
        """재료가 옛 '치료기기' 에 새 '소화기 솔루션' 을 이어 놓았다(올림푸스) — 매출 그림처럼 가르고, 옛 내시경은 소화기에 잇는다."""
        raw, fp, e, _sg = company(names=("治療機器", "内視鏡", "サージカル"))
        for i, p in enumerate(raw["pts"]):
            a, b = p[2]
            p[2], p[3] = ([a / 2, b, None], [a / 40, b / 4, None]) if i < 8 else ([b * 1.1, None, a / 2], [b / 4, None, a / 40])
            fp["points"][i][1:] = [sum(x or 0 for x in p[2]), sum(x or 0 for x in p[3]) - 10e6]
        sg = {"names": ["수술 솔루션", "소화기 솔루션"], "pts": [[q[0]] + ([p[2][0], p[2][1]] if i < 8 else [p[2][2], p[2][0]]) for i, (q, p) in enumerate(zip(fp["points"], raw["pts"]))]}
        got = draw(raw, fp, e, sg)[0]
        see = lambda i: dict(zip(got["names"], got["pts"][i][1:]))                           # noqa: E731
        a, b = 600e6, 400e6
        self.assertEqual(see(0), {"수술 솔루션": a / 40, "소화기 솔루션": b / 4})
        self.assertEqual(see(-1), {"수술 솔루션": round((a + 77e6) / 40), "소화기 솔루션": round((b + 121e6) / 4)})

    def test_new_segment_is_not_the_old_one(self):
        """사업부를 바꾼 뒤 첫 분기(마이크로소프트 3Q26) — 매출 그림이 새 사업부를 옛 이름에 얹어 놓았어도 이익은 새 이름으로 따로 그린다."""
        raw, fp, e, sg = company()
        raw["names"] = ["North America", "AWS", "Agents"]
        for i, p in enumerate(raw["pts"]):
            p[2], p[3] = (p[2] + [None], p[3] + [None]) if i < 11 else ([p[2][0], None, p[2][1]], [p[3][0], None, p[3][1]])
        self.assertEqual(draw(raw, fp, e, sg)[0]["names"], ["북미", "아마존웹서비스"])
        raw["marks"] = [[raw["pts"][11][0], "사업부 기준 바뀜"]]
        self.assertEqual(draw(raw, fp, e, sg)[0]["names"], ["북미", "아마존웹서비스", "Agents"])

    def test_country_is_not_a_segment(self):
        """카지노 하나뿐인 나라의 매출은 그 카지노의 매출과 똑같다(마리나 베이 샌즈 ↔ 싱가포르) — 지역 그림의 이름은 지역이 보고 부문일 때만 쓴다."""
        raw, fp, e, sg = company(names=("북미", "마리나 베이 샌즈"))
        geo = dict(sg, names=["미국·캐나다", "싱가포르"])
        self.assertEqual(draw(raw, fp, e, None, geo=geo)[0]["names"], ["미국·캐나다", "마리나 베이 샌즈"])

    def test_two_businesses_on_one_picture_line(self):
        """매출 그림이 딴 사업부 둘을 한 줄로 이어 놓았다(세이카산업 '전력' → '프로덕트') — 이름이 딴판이고 크기도 두 배 뛰면 옛 줄은 제 이름으로."""
        for k, names in ((2, ["북미", "프로덕트", "전력"]), (1, ["북미", "프로덕트"])):
            raw, fp, e, _sg = company(names=("북미", "전력", "프로덕트"))
            for i, p in enumerate(raw["pts"]):
                (a, b), (c, d) = p[2:]
                p[2], p[3] = ([a, b, None], [c, d, None]) if i < 6 else ([a, None, b * k], [c, None, d * k])
                fp["points"][i][1:] = [sum(x or 0 for x in p[2]), sum(x or 0 for x in p[3]) - 20e6]
            sg = {"names": ["북미", "프로덕트"], "pts": [[q[0], p[2][0], p[2][1] or p[2][2]] for q, p in zip(fp["points"], raw["pts"])]}
            self.assertEqual(sorted(draw(raw, fp, e, sg)[0]["names"]), sorted(names))

    def test_swapped_lines(self):
        """재료가 국내와 해외를 맞바꿔 이었다(데이터섹션) — 매출 그림이 매끄러우면 둘 다 갈라서 제 이름에 잇는다."""
        raw, fp, e, sg = company(names=("국내", "해외"))
        sg = dict(sg, names=["국내", "해외"], pts=[[r[0], r[1] * 2, r[2] * .8] for r in sg["pts"]])
        want = [[r[0]] + [round(r[1] * .05), round(r[2] * .3)] for r in sg["pts"]]
        for i, (p, r) in enumerate(zip(raw["pts"], sg["pts"])):
            p[2], p[3] = r[1:], [round(r[1] * .05), round(r[2] * .3)]
            fp["points"][i][1:] = [sum(p[2]), sum(p[3]) - 20e6]
            if i < 6:
                p[2], p[3] = p[2][::-1], p[3][::-1]
        got = draw(raw, fp, e, sg)[0]
        self.assertEqual((got["names"], got["pts"]), (["국내", "해외"], want))

    def test_picture_by_product(self):
        """매출을 상품별로 그린 회사 — 크기가 비슷하다고 '영국' 을 '가정용 유선' 이라 부르지 않는다(리버티글로벌). 줄 수가 같으면 같은 구분이다(혼다)."""
        raw, fp, e, sg = company(names=("영국·아일랜드", "광고"))
        near_ = [[r[0], r[1] * .9, r[2] * .2, r[2] * .1] for r in sg["pts"]]
        self.assertEqual(draw(raw, fp, e, {"names": ["가정용 유선", "기업용", "기타"], "pts": near_})[0]["names"], ["영국·아일랜드", "광고"])
        self.assertEqual(draw(raw, fp, e, {"names": ["가정용 유선", "기업용"], "pts": [r[:3] for r in near_]})[0]["names"], ["가정용 유선", "광고"])

    def test_untranslated_old_row(self):
        """옛 분기에만 있는 큰 사업부를 한글로 못 옮겼으면 그 분기만 뺀다(히타치 1Q18) — 회사를 통째로 빼지 않는다."""
        raw, fp, e, sg = company()
        raw["names"].append("電子装置")
        for i, p in enumerate(raw["pts"]):
            p[2].append(500e6 if i < 2 else None)
            p[3].append(50e6 if i < 2 else None)
        got = draw(raw, fp, e, sg)[0]
        self.assertEqual((got["names"], got["pts"][0][0]), (["북미", "아마존웹서비스"], "3Q23"))

    def test_corporate_and_total_rows(self):
        """조정·본사·합계 줄은 싣지 않는다."""
        raw, fp, e, _sg = company()
        raw["names"] += ["Corporate and Other", "Total Segments"]
        for p in raw["pts"]:
            p[2] += [None, sum(p[2])]
            p[3] += [-20e6, sum(p[3])]
        self.assertEqual(draw(raw, fp, e)[0]["names"], ["북미", "클라우드"])

    def test_hand_name_wins(self):
        """손값은 화면에 같은 이름이 있으면 그 이름을 그대로 쓴다."""
        raw, fp, e, sg = company(names=("북미", "아마존웹서비스"))
        got, _no, _why = draw(dict(raw, hand=1), fp, e, sg)
        self.assertEqual((got["names"], got["ci"]), (["북미", "아마존웹서비스"], [0, 1]))


class Period(unittest.TestCase):
    def test_same_label_as_income_chart(self):
        """회계연도가 어긋난 회사 — 실적 차트가 붙인 이름을 따른다(종료일 ±20일)."""
        raw, fp, e, sg = company()
        moved = {end: lab for end, lab in e.items()}
        for p in raw["pts"]:
            p[0] = p[0][:8] + "2" + p[0][9:]               # 재료 쪽 종료일이 며칠 다르다(52주 결산)
        got, _no, _why = draw(raw, fp, moved, sg)
        self.assertEqual([r[0] for r in got["pts"]], [p[0] for p in fp["points"]])

    def test_half_names(self):
        for end, lab in (("2025-06-30", "1H25"), ("2025-12-31", "2H25"), ("2025-03-31", "1H25"), ("2025-09-30", "2H25"),
                         ("2025-02-28", "2H24"), ("2025-08-31", "1H25"), ("2025-01-31", "2H24")):
            self.assertEqual((end, segop.h_name(end)), (end, lab)) if end != "2025-03-31" else None

    def test_half_company(self):
        """반기 회사 — 1H/2H 이름, 셋부터 싣는다."""
        raw, fp, e, sg = company(n=6, step=2)
        got, _no, _why = draw(raw, fp, e, sg)
        self.assertEqual([r[0] for r in got["pts"]], ["1H23", "2H23", "1H24", "2H24", "1H25", "2H25"])
        self.assertIsNotNone(draw(dict(raw, pts=raw["pts"][-3:]), fp, e, sg)[0])
        self.assertIsNone(draw(dict(raw, pts=raw["pts"][-2:]), fp, e, sg)[0])

    def test_half_values_in_quarter_company(self):
        """실적은 분기인데 부문 이익이 반기뿐인 회사 — 그 그림만 반기 축, 이름·색은 분기 매출 그림의 두 분기 합으로 짝짓는다."""
        raw, fp, e, sg = company()
        p = raw["pts"]
        half = [[b[0], 6, [x + y for x, y in zip(a[2], b[2])], [x + y for x, y in zip(a[3], b[3])]] for a, b in zip(p[::2], p[1::2])]
        got, _no, why = draw(dict(raw, pts=half), fp, e, sg)
        self.assertEqual([r[0] for r in got["pts"]], ["1H23", "2H23", "1H24", "2H24", "1H25", "2H25"])
        self.assertEqual(got["names"], ["북미", "아마존웹서비스"])
        self.assertFalse(why)

    def test_quarters_join_halves(self):
        """옛날은 반기, 요즘은 분기로 낸 회사 — 긴 쪽(반기)으로 그리고 분기 둘은 더한다."""
        raw, fp, e, sg = company(n=16, y0=2022)
        p = raw["pts"]
        half = [[b[0], 6, [x + y for x, y in zip(a[2], b[2])], [x + y for x, y in zip(a[3], b[3])]] for a, b in zip(p[:12:2], p[1:12:2])]
        got, _no, _why = draw(dict(raw, pts=half + p[12:]), fp, e, sg)
        self.assertEqual([r[0] for r in got["pts"]], ["1H22", "2H22", "1H23", "2H23", "1H24", "2H24", "1H25", "2H25"])

    def test_from_2018_and_no_dropped_quarter(self):
        raw, fp, e, sg = company(n=16, y0=2016)
        fp["points"] = fp["points"]
        got, _no, _why = draw(raw, fp, e, sg, drop={"3Q18"})
        self.assertEqual([r[0] for r in got["pts"]][:3], ["1Q18", "2Q18", "4Q18"])

    def test_marks(self):
        raw, fp, e, sg = company()
        got, _no, _why = draw(dict(raw, marks=[["2024-03-31", "사업부 기준 바뀜"], ["2023-03-31", "첫 분기라 안 그린다"]]), fp, e, sg)
        self.assertEqual(got["marks"], [["1Q24", "사업부 기준 바뀜"]])


class Check(unittest.TestCase):
    def test_marks_where_nothing_changed(self):
        """자동 자료의 점선은 줄이 정말 바뀐 자리만 — 이름만 바뀐 사업부를 값으로 이은 뒤에는 바뀐 것이 없다."""
        raw, fp, e, sg = company()
        raw["marks"] = [[p[0], "사업부 기준 바뀜"] for p in raw["pts"][2:9]]
        self.assertNotIn("marks", draw(raw, fp, e, sg)[0])
        split = copy.deepcopy(raw)
        split["names"] = ["North America", "AWS", "Ads"]
        for i, p in enumerate(split["pts"]):
            p[2], p[3] = (p[2] + [None], p[3] + [None]) if i < 6 else (p[2][:1] + [p[2][1] * .5] * 2, p[3][:1] + [p[3][1] * .5] * 2)
        self.assertEqual([m[0] for m in draw(split, fp, e)[0]["marks"]], ["3Q24"])

    def test_clean_company_is_untouched(self):
        raw, fp, e, sg = company()
        got, _no, why = draw(raw, fp, e, sg)
        self.assertEqual(why, {})
        self.assertEqual(got["pts"][0], ["1Q23", 30000000, 120000000])
        self.assertEqual(got["m"][0], ["1Q23", 5.0, 30.0])

    def test_loss_is_normal(self):
        """적자 사업부는 지우지 않는다."""
        raw, fp, e, sg = company()
        for i, p in enumerate(raw["pts"]):
            p[3][0] = -round(p[2][0] * (.1 + .02 * (i % 3)))
            fp["points"][i][2] = sum(p[3]) - 20e6
        got, _no, why = draw(raw, fp, e, sg)
        self.assertEqual(why, {})
        self.assertLess(got["m"][0][1], 0)

    def test_copied_quarter(self):
        """작년 같은 분기의 칸을 올해로 읽은 줄."""
        raw, fp, e, sg = company()
        raw["pts"][9][2], raw["pts"][9][3] = list(raw["pts"][5][2]), list(raw["pts"][5][3])
        got, _no, _why = draw(raw, fp, e, sg)
        labs = [r[0] for r in got["pts"]]
        self.assertIn("2Q24", labs)
        self.assertNotIn("2Q25", labs)

    def test_copied_quarter_with_swapped_names(self):
        """줄 이름이 서로 바뀐 채 베낀 분기도 잡는다(다카쇼 1Q26 = 1Q25, 한국과 기타가 자리바꿈)."""
        raw, fp, e, sg = company()
        raw["pts"][-1][2:4] = [raw["pts"][-5][2][::-1], raw["pts"][-5][3][::-1]]
        got, _no, why = draw(raw, fp, e, None)
        self.assertEqual(got["pts"][-1][0], "3Q25")
        self.assertTrue(any("베낀" in w for w in why))

    def test_quarter_shifted_by_one(self):
        """종료일을 석 달 잘못 셈한 재료 — 매출이 매출 그림의 바로 앞 칸과 똑같으면 되돌린다."""
        raw, fp, e, sg = company()
        moved = [[a[0], 3, b[2], b[3]] for a, b in zip(raw["pts"][1:], raw["pts"][:-1])]
        fp = dict(fp, points=[[lab, r * 1.02, o] for lab, r, o in fp["points"]])        # 총매출로는 모를 때(부문 합이 총매출과 다른 회사)
        got, _no, why = draw(dict(raw, pts=moved), fp, e, sg)
        self.assertEqual(got["pts"][0], ["1Q23", 30000000, 120000000])
        self.assertEqual([r[0] for r in got["pts"]], [p[0] for p in fp["points"][:-1]])
        self.assertIn("한 기간 밀린 줄을 되돌림", why)

    def test_total_revenue_is_the_judge(self):
        """매출 그림 쪽 이름이 한 칸 밀려 있을 때도 있다(유글레나) — 우리 합이 제 기간 총매출과 똑같으면 매출 그림을 따라가지 않는다."""
        raw, fp, e, sg = company()
        late = dict(sg, pts=[[a[0]] + b[1:] for a, b in zip(sg["pts"][1:], sg["pts"][:-1])])
        got, _no, why = draw(raw, fp, e, late)
        self.assertEqual([r[0] for r in got["pts"]], [p[0] for p in fp["points"]])
        self.assertNotIn("한 기간 밀린 줄을 되돌림", why)

    def test_old_part_shifted_by_a_year(self):
        """결산월을 바꾼 회사 — 옛 토막의 종료일이 한 해씩 앞서 있다. 합이 네 분기 뒤 총매출과 똑같으면 그 토막만 옮기고, 매출 그림이 없어도 된다."""
        raw, fp, e, _sg = company(n=16, y0=2022)
        pts = raw["pts"]
        moved = [[pts[i][0], 3, pts[i + 4][2], pts[i + 4][3]] for i in range(8)] + pts[12:]      # 옛 여덟 칸이 네 분기 앞 날짜를 달았다
        got, _no, why = draw(dict(raw, pts=moved), fp, e, None)
        self.assertEqual([r[0] for r in got["pts"]], [p[0] for p in fp["points"][4:]])
        self.assertEqual(got["pts"], draw(raw, fp, e, None)[0]["pts"][4:])
        self.assertIn("몇 분기 밀린 줄을 되돌림", why)
        self.assertNotIn("몇 분기 밀린 줄을 되돌림", draw(raw, fp, e, None)[2])

    def test_negative_revenue(self):
        """이름이 어긋난 채 연간 − 9개월을 뺀 결산 분기 — 합은 총매출과 맞지만 한 줄이 음수다."""
        raw, fp, e, sg = company()
        a, b = raw["pts"][7][2]
        raw["pts"][7][2] = [a + 3 * b, -2 * b]
        self.assertNotIn("4Q24", [r[0] for r in draw(raw, fp, e, sg)[0]["pts"]])

    def test_row_unlike_the_revenue_picture(self):
        """평소 매출 그림과 같던 줄이 한 분기만 다르고 우리 쪽이 튀면 그 줄을 비운다. 다시 쓴 기준(이웃과 이어짐)은 둔다."""
        raw, fp, e, sg = company()
        a, b = raw["pts"][6][2]
        raw["pts"][6][2] = [a - .6 * b, 1.6 * b]
        self.assertNotIn("3Q24", [r[0] for r in draw(raw, fp, e, sg)[0]["pts"]])

    def test_cumulative_read_as_quarter(self):
        """아홉 달 누계를 석 달로 읽은 줄."""
        raw, fp, e, sg = company()
        p = raw["pts"]
        p[6][2] = [sum(x) for x in zip(*(q[2] for q in p[4:7]))]
        p[6][3] = [sum(x) for x in zip(*(q[3] for q in p[4:7]))]
        self.assertNotIn("3Q24", [r[0] for r in draw(raw, fp, e, sg)[0]["pts"]])

    def test_sum_moves_without_company(self):
        """회사 영업이익은 그대로인데 부문 이익 합만 뛴 줄 — 비운다. 회사도 함께 움직였으면(진짜 적자) 둔다."""
        raw, fp, e, sg = company()
        raw["pts"][7][3][:] = [300e6, -900e6]
        self.assertNotIn("4Q24", [r[0] for r in draw(raw, fp, e, sg)[0]["pts"]])
        fp["points"][7][2] = raw["pts"][7][3][0] - 900000000 - 20e6
        self.assertIn("4Q24", [r[0] for r in draw(raw, fp, e, sg)[0]["pts"]])

    def test_screen_leaves_out_an_impairment(self):
        """화면의 영업이익은 손상차손을 뺀 값이고 공시 누계에서 뺀 값과는 맞는 분기(니콘 4Q25) — 부문 이익은 그대로 둔다."""
        raw, fp, e, sg = company()
        raw["pts"][7][3][1] -= 500e6
        lab, _rev, opi = fp["points"][7]
        self.assertNotIn(lab, [r[0] for r in draw(raw, fp, e, sg)[0]["pts"]])
        got = draw(raw, fp, e, sg, op={raw["pts"][7][0]: opi - 500e6})[0]
        self.assertEqual(got["pts"][7], [lab] + [round(x) for x in raw["pts"][7][3]])

    def test_one_time_loss_with_a_witness(self):
        """화면 영업이익은 손상차손을 뺀 값이라 안 움직였지만 순이익은 같이 무너진 분기(달러트리 4Q23) — 진짜 손실이다."""
        raw, fp, e, sg = company()
        raw["pts"][7][3][:] = [300e6, -900e6]
        net = {p[0]: (o[2] or 0) * .8 for p, o in zip(raw["pts"], fp["points"])}
        self.assertNotIn("4Q24", [r[0] for r in draw(raw, fp, e, sg, ni=net)[0]["pts"]])
        net[raw["pts"][7][0]] = -850e6
        self.assertIn("4Q24", [r[0] for r in draw(raw, fp, e, sg, ni=net)[0]["pts"]])

    def test_investing_segment_may_have_negative_revenue(self):
        """투자 사업의 매출은 평가손이면 음수가 된다(SBI) — 사업 이름으로 가린다."""
        raw, fp, e, _sg = company(names=("금융서비스", "PE투자"))
        raw["pts"][7][2][1], raw["pts"][7][3][1] = -90e6, -110e6
        fp["points"][7][1:] = [sum(raw["pts"][7][2]), sum(raw["pts"][7][3]) - 20e6]
        self.assertIn("4Q24", [r[0] for r in draw(raw, fp, e)[0]["pts"]])
        self.assertNotIn("4Q24", [r[0] for r in draw(dict(raw, names=["금융서비스", "물류"]), fp, e, key="jp:X")[0]["pts"]])
        self.assertIn("4Q24", [r[0] for r in draw(dict(raw, names=["금융서비스", "온라인 도박"]), fp, e)[0]["pts"]])      # 미국은 석 달 값이 공시에 그대로 있다(시저스 디지털 1Q22)

    def test_small_revenue_line(self):
        """매출 줄을 수수료 매출만으로 골랐다(어슈런트) — 매출 그림의 매출로 이익률을 셈한다."""
        raw, fp, e, sg = company()
        for p in raw["pts"][:10]:
            p[2] = [x * .1 for x in p[2]]
        got, _no, why = draw(raw, fp, e, dict(sg, names=["북미", "클라우드"]))
        self.assertEqual(got["m"][0], ["1Q23", 5.0, 30.0])
        self.assertIn("매출을 매출 그림 것으로 바꾼 줄", why)

    def test_not_a_profit(self):
        """이익이 아닌 칸을 읽은 분기(도쿄해상 1Q25 −6조 엔) — 회사 영업이익도 순이익도 안 그러면 비운다. 순이익이 같이 무너졌으면 진짜다."""
        raw, fp, e, sg = company()
        raw["pts"][7][3] = [-3e9, -3e9]
        self.assertNotIn("4Q24", [r[0] for r in draw(raw, fp, e, sg)[0]["pts"]])
        self.assertIn("4Q24", [r[0] for r in draw(raw, fp, e, sg, ni={end: -4e9 if lab == "4Q24" else 90e6 for end, lab in e.items()})[0]["pts"]])

    def test_revenue_in_the_profit_cell(self):
        """이익 자리에 매출이 그대로 든 칸(서버번프로판 1Q22) — 그 칸만 비운다."""
        raw, fp, e, _sg = company(names=("North America", "AWS", "Ads"))
        for i, p in enumerate(raw["pts"]):
            p[2], p[3] = p[2] + [120e6], p[3] + [12e6 if i != 7 else 120e6]
            fp["points"][i][1:] = [sum(p[2]), sum(p[3][:2]) - 8e6]
        self.assertEqual(draw(raw, fp, e)[0]["pts"][7], ["4Q24"] + raw["pts"][7][3][:2] + [None])

    def test_same_profit_by_chance(self):
        """사업부가 둘뿐인 회사의 두 분기 이익이 우연히 같다(SAIC) — 매출이 다르고 총매출과 맞으면 베낀 것이 아니다."""
        raw, fp, e, sg = company()
        raw["pts"][7][3] = list(raw["pts"][6][3])
        self.assertEqual(len(draw(raw, fp, e, sg)[0]["pts"]), 12)
        raw["pts"][7][2] = list(raw["pts"][6][2])
        self.assertNotIn("4Q24", [r[0] for r in draw(raw, fp, e, sg)[0]["pts"]])

    def test_short_quarter(self):
        """결산월을 바꾼 해의 두 달짜리 '분기'(퍼거슨 4Q25) — 총매출은 석 달인데 모든 사업부가 같은 비율로 모자란다."""
        raw, fp, e, _sg = company()
        raw["pts"][7][2], raw["pts"][7][3] = ([x * 2 / 3 for x in raw["pts"][7][z]] for z in (2, 3))
        self.assertNotIn("4Q24", [r[0] for r in draw(raw, fp, e)[0]["pts"]])

    def test_dividend_from_subsidiaries(self):
        """지주회사가 자회사에서 받은 배당(마쓰키요코코카라 '관리 서포트') — 그 칸만 비우고 나머지 사업부는 둔다. 회사 영업이익이 같이 뛰었으면 진짜다."""
        raw, fp, e, _sg = company(names=("소매", "관리 서포트"))
        for p in raw["pts"]:
            p[2][1], p[3][1] = 60e6, 3e6
        for i, p in enumerate(raw["pts"]):
            fp["points"][i][1:] = [sum(p[2]), sum(p[3]) - 5e6]
        raw["pts"][7][3][1] = 400e6
        self.assertEqual(draw(raw, fp, e)[0]["pts"][7], ["4Q24", raw["pts"][7][3][0], None])
        fp["points"][7][2] += 397e6
        self.assertEqual(draw(raw, fp, e)[0]["pts"][7][2], 400e6)

    def test_our_row_is_right(self):
        """매출 그림의 그 분기가 옛 구분이라 어긋난 것(GS유아사 3Q25) — 우리 합이 총매출 그대로이고 본사 비용도 몫도 평소와 같으면 우리 줄을 둔다."""
        raw, fp, e, sg = company()
        a, b = sg["pts"][6][1:]
        sg["pts"][6][1:] = [a - .3 * b, 1.3 * b]
        self.assertEqual(len(draw(raw, fp, e, sg)[0]["pts"]), 12)

    def test_our_row_before_the_split(self):
        """사업부를 새로 나누기 직전 분기(SWCC 1Q19) — 몫은 같은 구분을 쓴 분기끼리만 견준다. 새 구분과 견주면 멀쩡한 줄이 튀어 보인다."""
        raw, fp, e, sg = company()
        raw["names"] += ["Studio"]
        sg["names"] = sg["names"] + ["스튜디오"]
        for i, p in enumerate(raw["pts"]):
            a = p[2][0]
            p[2][0], p[3][0] = (a, p[3][0]) if i < 4 else (a * .4, p[3][0] * .4)
            p[2].append(None if i < 4 else a * .6)
            p[3].append(None if i < 4 else round(a * .03))
            sg["pts"][i][1:] = p[2][:]
        a, b = raw["pts"][3][2][:2]
        sg["pts"][3][1:] = [a - .3 * b, 1.3 * b, None]
        self.assertEqual(len(draw(raw, fp, e, sg, "jp:X")[0]["pts"]), 12)

    def test_names_swapped_in_the_half_year_table(self):
        """해마다 반년 누계표에서 두 사업부의 이름이 뒤바뀐 재료(닛토보) — 그 분기와 다음 분기의 매출·이익을 함께 되돌린다. 매출 그림이 없는 해도 같은 자리면 되돌린다."""
        raw, fp, e, sg = company()
        want = [p[3][:] for p in raw["pts"]]
        for i in (0, 4, 8):
            for w in (2, 3):
                q = [raw["pts"][i + k][w][:] for k in range(3)]
                half, nine = [q[0][j] + q[1][j] for j in (0, 1)], [q[0][j] + q[1][j] + q[2][j] for j in (0, 1)]
                raw["pts"][i + 1][w] = [half[1] - q[0][0], half[0] - q[0][1]]
                raw["pts"][i + 2][w] = [nine[0] - half[1], nine[1] - half[0]]
        sg["pts"] = [r for i, r in enumerate(sg["pts"]) if i not in (9, 10)]
        got, _no, why = draw(raw, fp, e, sg, "jp:X")
        self.assertEqual([r[1:] for r in got["pts"]], want)
        self.assertEqual(why["맞바뀐 이름을 되돌린 줄"][0], 12)

    def test_names_swapped_in_the_picture(self):
        """뒤집힌 쪽이 매출 그림이면(라인야후 2Q18, 옴론 2Q19) 우리 이익은 그대로 둔다 — 이익률이 이웃 분기와 이어지는 쪽이 옳다."""
        raw, fp, e, sg = company()
        for i in (2, 6, 10):
            sg["pts"][i][1:] = sg["pts"][i][:0:-1]
        got, _no, why = draw(raw, fp, e, sg, "jp:X")
        self.assertEqual([r[1:] for r in got["pts"]], [p[3] for p in raw["pts"]])
        self.assertNotIn("맞바뀐 이름을 되돌린 줄", why)

    def test_profit_that_leaked_into_the_rest(self):
        """식품에서 빠진 만큼 '기타' 에 얹힌 칸(아사히 4Q19) — 식품만 비우면 기타가 부푼 채 남는다. 두 칸을 함께 비운다."""
        raw, fp, e, sg = company()
        raw["names"] += ["Food", "Etc"]
        sg["names"] = sg["names"] + ["식품", "기타 사업"]
        for i, p in enumerate(raw["pts"]):
            p[2] += [100e6, 60e6]
            p[3] += [10e6, 3e6]
            sg["pts"][i][1:] = p[2][:]
            fp["points"][i][1:] = [sum(p[2]), sum(p[3]) - 20e6]
        raw["pts"][6][2][2:], raw["pts"][6][3][2:] = [56e6, 104e6], [6e6, 7e6]
        got = draw(raw, fp, e, sg, "jp:X")[0]
        self.assertEqual([r[3:] for r in got["pts"][5:8]], [[10000000, 3000000], [None, None], [10000000, 3000000]])

    def test_revenue_equal_to_profit(self):
        """매출 자리에 이익이 든 작은 줄(라스베이거스 샌즈 '페리' 4Q23 6 = 6) — 100% 로 솟은 이익률만 빼고 이익은 둔다. 늘 100% 인 줄(지분법)은 그대로."""
        raw, fp, e, _sg = company(names=("North America", "Ferry"))
        for i, p in enumerate(raw["pts"]):
            p[2][1], p[3][1] = 6e6 if i == 7 else 25e6, 6e6
            fp["points"][i][1:] = [sum(p[2]), sum(p[3]) - 20e6]
        got = draw(raw, fp, e)[0]
        self.assertEqual((got["pts"][7][2], got["m"][7][2], got["m"][6][2]), (6000000, None, 24.0))
        for p in raw["pts"]:
            p[2][1] = 6e6
        self.assertEqual({r[2] for r in draw(raw, fp, e)[0]["m"]}, {100.0})

    def test_margin_of_the_known_segment(self):
        """옛 구분의 매출을 몇 사업부만 아는 칸(코닝 '광통신') — 매출이 매출 그림과 같으면 그 사업부의 이익률은 둔다."""
        raw, fp, e, sg = company()
        raw["names"] += ["Display"]
        for i, p in enumerate(raw["pts"]):
            p[2].append(900e6 if i > 5 else None)
            p[3].append(200e6)
            fp["points"][i][1:] = [sum(x or 0 for x in p[2]) + (900e6 if i < 6 else 0), sum(p[3]) - 20e6]
        got = draw(raw, fp, e, sg)[0]
        self.assertEqual(got["m"][0], ["1Q23", 5.0, 30.0, None])

    def test_swapped_revenue(self):
        """매출만 자리가 바뀐 분기(테슬라 1Q22)는 되돌리고, 이름이 뒤섞였는데 못 가리면(AMD 2021~22년) 그 줄과 바로 뒤 결산 분기를 비운다."""
        raw, fp, e, sg = company()
        raw["pts"][5][2] = raw["pts"][5][2][::-1]
        got = draw(raw, fp, e, sg)[0]
        self.assertEqual((got["pts"][5], got["m"][5]), (["2Q24"] + raw["pts"][5][3], ["2Q24", 5.0, 30.0]))
        three = {"names": ["북미", "아마존웹서비스", "광고"], "pts": [r + [250e6] for r in sg["pts"]]}
        raw, fp, e, _sg = company(names=("North America", "AWS", "Ads"))
        for i, p in enumerate(raw["pts"]):
            p[2], p[3] = p[2] + [250e6], p[3] + [40e6]
            fp["points"][i][1:] = [sum(p[2]), sum(p[3]) - 20e6]
        a, b, c = raw["pts"][6][2]
        raw["pts"][6][2], raw["pts"][6][3] = [c, a - 60e6, b + 60e6], [40e6, 90e6, 70e6]
        a, b, c = raw["pts"][7][2]
        raw["pts"][7][2] = [a + 80e6, b, c - 80e6]
        self.assertEqual([r[0] for r in draw(raw, fp, e, three)[0]["pts"]], [p[0] for p in fp["points"] if p[0] not in ("3Q24", "4Q24")])

    def test_only_the_small_segments(self):
        """큰 사업부의 이익이 빠진 분기(GM 2024년 전 — 금융만)는 비운다. 내내 빠진 회사(콘에디슨)는 안 싣는다."""
        raw, fp, e, sg = company(names=("North America", "AWS", "Ads"))
        for i, p in enumerate(raw["pts"]):
            p[2], p[3] = p[2] + [30e6], p[3] + [9e6]
            fp["points"][i][1:] = [sum(p[2]), sum(p[3]) - 20e6]
        sg = {"names": sg["names"] + ["광고"], "pts": [r + [30e6] for r in sg["pts"]]}
        part = copy.deepcopy(raw)
        for p in part["pts"][:4]:
            p[3][0] = None
        self.assertEqual(draw(part, fp, e, sg)[0]["pts"][0][0], "1Q24")
        for p in raw["pts"]:
            p[3][0] = p[2][0] = None
            p[2][1], p[3][1] = 40e6, 2e6
        self.assertIsNone(draw(raw, fp, e)[0])

    def test_subtotal_row(self):
        """다른 줄의 합과 늘 같은 줄(레나 '주택건설 계') — 막대가 두 배가 되므로 비운다."""
        raw, fp, e, sg = company()
        raw["names"].append("Homebuilding")
        for p in raw["pts"]:
            p[2].append(sum(p[2]))
            p[3].append(sum(p[3]))
        self.assertEqual(draw(raw, fp, e, sg)[0]["names"], ["북미", "아마존웹서비스"])

    def test_holding_and_its_subsidiaries(self):
        """아래 회사 셋의 합과 늘 비슷한 줄(엑셀론 '페프코 홀딩스') — 매출 그림에 위의 것만 있으면 아래 셋을 비운다."""
        raw, fp, e, sg = company()
        raw["names"] += ["Pepco", "Delmarva", "Atlantic"]
        for p in raw["pts"]:
            a, b = p[2][1], p[3][1]
            p[2] += [a * .5, a * .3, a * .23]
            p[3] += [b * .45, b * .3, b * .2]
        self.assertEqual(draw(raw, fp, e, sg)[0]["names"], ["북미", "아마존웹서비스"])

    def test_sold_business(self):
        """판 사업(3M 헬스케어) — 회사 총매출이 뺀 뒤의 값으로 고쳐졌으면 그 분기의 그 사업부도 비운다. 매출이 사내 거래뿐인 진짜 사업부(인텔 파운드리)는 둔다."""
        for gone in (True, False):
            raw, fp, e, sg = company()
            raw["names"].append("Health")
            for i, p in enumerate(raw["pts"]):
                p[2].append(300e6)
                p[3].append(60e6 if gone else -60e6)
                if i < 6 or not gone:
                    fp["points"][i][2] += p[3][2]
                if i < 6:
                    fp["points"][i][1] += 300e6
            sg = {"names": sg["names"] + ["헬스"], "pts": [r + [300e6 if i < 6 else None] for i, r in enumerate(sg["pts"])]}
            got = draw(raw, fp, e, sg)[0]
            self.assertEqual(sum(r[3] is not None for r in got["pts"]), 6 if gone else 12)

    def test_margin_without_meaning(self):
        """매출이 거의 없는 연구개발 부문 — 이익은 두고 이익률 줄만 뺀다."""
        raw, fp, e, sg = company()
        for i, p in enumerate(raw["pts"]):
            p[2][1], p[3][1] = 5e6, -90e6 - i * 1e6
            fp["points"][i][1:] = [sum(p[2]), sum(p[3]) - 20e6]
        got, _no, _why = draw(raw, fp, e, None)
        self.assertTrue(all(r[2] is not None for r in got["pts"]))
        self.assertTrue(all(r[2] is None for r in got["m"]))

    def test_hand_is_trusted(self):
        """손값은 원문을 보고 적은 것 — 한 분기 큰 손상차손을 지우지 않는다."""
        raw, fp, e, sg = company()
        raw["pts"][7][3][1] = -900000000
        self.assertIn("4Q24", [r[0] for r in draw(dict(raw, hand=1), fp, e, sg)[0]["pts"]])


class Whole(unittest.TestCase):
    def test_not_drawn(self):
        raw, fp, e, sg = company()
        self.assertEqual(draw(dict(raw, cur="EUR"), fp, e, sg)[1], "통화 EUR≠USD")
        self.assertEqual(draw(dict(raw, names=["AWS"], pts=[[p[0], 3, p[2][1:], p[3][1:]] for p in raw["pts"]]), fp, e, sg)[1], "줄이 하나")
        self.assertEqual(draw(dict(raw, pts=raw["pts"][-3:]), fp, e, sg)[1], "기간이 적음")
        self.assertEqual(draw(dict(raw, pts=raw["pts"][:2] + raw["pts"][:3]), fp, e, sg)[1], "기간이 적음")
        long_, fp2, e2, sg2 = company(n=24, y0=2020)
        self.assertEqual(draw(dict(long_, pts=long_["pts"][:12]), fp2, e2, sg2)[1], "두 해 넘게 멈춤")

    def test_hand_axis(self):
        """손값 파일의 sop 축(백만) -> RAW(원 단위)."""
        rec = {"key": "hk:1", "cur": "CNY", "sop": {"names": ["가", "나"], "basis": "부문이익", "marks": [["1H25", "기준 바뀜"]],
               "periods": [{"end": "2025-06-30", "months": 6, "v": {"가": 3, "나": -1.5}, "r": {"가": 10}}]}}
        got = segop.hand({"hk:1": rec, "hk:2": {"cur": "CNY", "seg": {}}})
        self.assertEqual(list(got), ["hk:1"])
        self.assertEqual(got["hk:1"]["pts"][0][:4], ["2025-06-30", 6, [10e6, None], [3e6, -1.5e6]])

    def test_order_of_sources_and_twins(self):
        """앞 재료가 이긴다 · 두 시장에 상장한 같은 회사는 긴 쪽을 나눠 쓴다(이름은 제 매출 그림 것)."""
        raw, fp, e, sg = company()
        other = dict(raw, b="부문이익")
        pk, sgs = {"hk:1": fp, "us:X": fp}, {"hk:1": sg, "us:X": dict(sg, names=["미주", "클라우드"])}
        log = []
        run = lambda raws: segop.build(raws, pk, sgs, lambda k: e, ko, {"hk:1", "us:X"}, [("hk:1", "us:X")], lambda a, b: True, say=log.append)   # noqa: E731
        got = run([{"hk:1": raw}, {"hk:1": other}, {}])
        self.assertEqual(got["hk:1"]["b"], "영업이익")
        self.assertEqual(got["us:X"]["names"], ["미주", "클라우드"])
        self.assertEqual(list(got), ["us:X", "hk:1"])
        got = run([{"hk:1": raw, "us:X": dict(other, pts=raw["pts"][-6:])}])
        self.assertEqual((len(got["us:X"]["pts"]), got["us:X"]["b"]), (12, "영업이익"))

    def test_wrong_server_translation(self):
        """서버가 옮긴 이름이 틀린 것은 우리 표(RENAME)가 이긴다 — EQT 의 가스 수송관이 '변속기' 였다."""
        raw, fp, e, _sg = company(names=("North America", "Transmission"))
        got = segop.build([{"us:X": raw}], {"us:X": fp}, {}, lambda _k: e, {"North America": "북미", "Transmission": "변속기"}.get, {"us:X"}, say=lambda *_: None)
        self.assertEqual(got["us:X"]["names"], ["북미", "송전·수송"])

    def test_gross_profit_is_named_so(self):
        """부문 합이 회사 매출총이익 그대로면 이익 이름을 '매출총이익' 으로(일본). 미국의 '영업이익' 은 회사가 단 태그라 그대로 둔다."""
        raw, fp, e, sg = company()
        gp = {p[0]: sum(p[3]) for p in raw["pts"]}
        fp = dict(fp, points=[[lab, r, sum(p[3]) * .4] for (lab, r, _o), p in zip(fp["points"], raw["pts"])])
        run = lambda k, g: segop.build([{k: raw}], {k: fp}, {k: sg}, lambda _k: e, ko, {k}, gps={k: g}, say=lambda *_: None)[k]["b"]      # noqa: E731
        self.assertEqual(run("jp:1", gp), "매출총이익")
        self.assertEqual(run("jp:1", {k: v * 1.3 for k, v in gp.items()}), "영업이익")
        self.assertEqual(run("us:X", gp), "영업이익")

    def test_missing_module(self):
        """재료 모듈이 없으면 조용히, 있는데 0곳이면 크게 찍는다."""
        log = []
        self.assertEqual(segop.auto("segop_nope", say=log.append), {})
        self.assertEqual(log, [])


class After(unittest.TestCase):
    """다 그린 뒤 — 공시로 확인한 칸을 고치고(fix), 매출 그림의 빈 분기를 이익 자료의 매출로 채운다(lend)."""

    def test_fixed_cells(self):
        out = {"us:X": {"names": ["가", "나"], "pts": [["1Q25", 10, 20], ["2Q25", 11, 21]], "m": [["1Q25", 10.0, 20.0], ["2Q25", 11.0, 21.0]],
                        "_r": [["1Q25", 100, 100], ["2Q25", 100, 100]], "ci": [0, 1], "b": "부문이익", "marks": [["2Q25", "사업부 기준 바뀜"]]}}
        pic = {"us:X": {"names": ["가", "나", "다"], "pts": [["4Q24", None, None, 50], ["1Q25", 100, 100, None], ["2Q25", 100, None, 80]]}}
        fx = {"cells": {"2Q25": {"나": None, "다": 8}, "4Q24": {"다": [5, 25]}}, "unmark": ["2Q25"], "marks": [["1Q25", "새 구분"]]}
        self.assertEqual(1, segop.fix({"us:X": {"sop": fx}, "us:Y": {"sop": fx}}, out, pic, {}, say=lambda *_: None))
        g = out["us:X"]
        self.assertEqual((["가", "나", "다"], [["4Q24", None, None, 5], ["1Q25", 10, 20, None], ["2Q25", 11, None, 8]]), (g["names"], g["pts"]))
        self.assertEqual([["4Q24", None, None, 20.0], ["1Q25", 10.0, 20.0, None], ["2Q25", 11.0, None, 10.0]], g["m"])      # 적은 매출이 먼저, 없으면 매출 그림
        self.assertEqual(([["1Q25", "새 구분"]], [0, 1, 2]), (g["marks"], g["ci"]))

    def test_names_follow_the_revenue_picture(self):
        """'에너지·기능성 소재' 와 '에너지 & 기능성 소재' — 같은 줄이 두 그림에서 딴 색이 되면 안 된다. 고칠 칸도 그 이름으로 찾는다."""
        g = {"names": ["에너지·기능성 소재", "권원보험"], "pts": [["1Q25", 10, 20]], "m": [["1Q25", 10.0, 20.0]], "ci": [2, 3], "b": "영업이익"}
        pic = {"us:X": {"names": ["에너지 & 기능성 소재", "타이틀보험"], "pts": [["1Q25", 100, 100]]}}
        out = {"us:X": g}
        segop.fix({"us:X": {"sop": {"rename": {"권원보험": "타이틀보험"}, "cells": {"1Q25": {"에너지 및 기능성 소재": 12}}}}}, out, pic, {}, say=lambda *_: None)
        self.assertEqual((["에너지·기능성 소재", "타이틀보험"], [["1Q25", 12, 20]]), (g["names"], g["pts"]))
        self.assertEqual(1, segop.align(out, pic, say=lambda *_: None))
        self.assertEqual((["에너지 & 기능성 소재", "타이틀보험"], [0, 1]), (g["names"], g["ci"]))

    def lend(self, pts, rows):
        labs = [f"{q}Q{y}" for y in (24, 25) for q in (1, 2, 3, 4)]
        s = {"names": ["가", "나"], "pts": [[lab, 1, 1] for lab in labs], "_r": [[lab, *v] for lab, v in zip(labs, rows)], "ci": [0, 1]}
        pic = {"us:X": {"names": ["가", "나"], "pts": pts}} if pts else {}
        segop.lend({"us:X": s}, pic, {}, {"us:X": {"points": [[lab, 100, 5] for lab in labs]}}, say=lambda *_: None)
        return pic

    def test_blank_quarters_are_filled(self):
        rows = [[60, 40]] * 8
        got = self.lend([[f"{q}Q25", 60, 40] for q in (1, 2, 3, 4)], rows)["us:X"]["pts"]
        self.assertEqual((8, ["1Q24", 60, 40]), (len(got), got[0]))
        self.assertEqual(8, len(self.lend(None, rows)["us:X"]["pts"]))                                                    # 그림이 아예 없던 회사(콴타)

    def test_a_different_basis_is_not_lent(self):
        rows = [[60, 40]] * 8
        got = self.lend([[f"{q}Q25", 50, 50] for q in (1, 2, 3, 4)], rows)["us:X"]["pts"]                                 # 겹치는 값이 다르다
        self.assertEqual(["1Q25", "2Q25", "3Q25", "4Q25"], [r[0] for r in got])
        self.assertEqual({}, self.lend(None, [[60, 20]] * 8))                                                             # 합이 회사 매출과 다르다

    def right(self, now, rows, rev=100):
        labs = [f"{q}Q{y}" for y in (24, 25) for q in (1, 2, 3, 4)]
        s = {"names": ["가", "나", "다"], "_r": [[lab, *r] for lab, r in zip(labs, rows) if r], "pts": [], "m": []}
        pic = {"us:X": {"names": ["가", "나", "다"], "pts": [[lab, *r] for lab, r in zip(labs, now)]}}
        segop.right({"us:X": s}, pic, {}, {"us:X": {"points": [[lab, rev, 5] for lab in labs]}}, say=lambda *_: None)
        return [r[1:] for r in pic["us:X"]["pts"]]

    def test_one_quarter_mixed_from_two_bases(self):
        """마이크로소프트 2Q23 — 새 기준 연간에서 옛 기준 아홉 달을 빼 한 분기만 비중이 튄다. 합은 매출과 맞는다."""
        good = [[30, 40, 30]] * 8
        now = [list(r) for r in good]
        now[3] = [75, 15, 10]
        self.assertEqual(good, self.right(now, good))

    def test_a_real_change_is_kept(self):
        now = [[30, 40, 30]] * 4 + [[50, 30, 20]] * 4                 # 나눔이 바뀐 자리: 뒤 분기와 닮았으면 둔다
        rows = [[30, 40, 30]] * 8
        self.assertEqual(now, self.right(now, rows))
        now = [[30, 40, 30]] * 3 + [[75, 15, 10]] + [[30, 40, 30]] * 4
        self.assertEqual(now, self.right(now, [None if i == 3 else [30, 40, 30] for i in range(8)]))      # 이익 자료에 그 분기가 없다
        self.assertEqual(now, self.right(now, [[60, 80, 60] if i == 3 else [30, 40, 30] for i in range(8)]))   # 합이 회사 매출과 다르다


if __name__ == "__main__":
    unittest.main()
