"""일본 업적예상(가이던스) 수정 공시 알림 — 회원님 12/24: "가이던스 상향 공시도 바로 알림 오게 해줘" · 12/25: "하향도 바로 받기".

상향·하향이면 분기 숫자를 안 기다리고 바로 보내는지, 그대로인 것·사이트에서 뺀 회사·확인 안 된 숫자는 안 나가는지, 결산단신 알림과 서로 막거나
겹치지 않는지 본다. 텔레그램·그림·AI·인터넷은 가짜다.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.update(DATA_DIR=tempfile.mkdtemp(), TG_BOT_TOKEN="", OPENROUTER_API_KEY="", LATE_MAX_H="999999")
sys.path.insert(0, str(Path(__file__).parent / "realtime"))
import app                                                       # noqa: E402
import brief                                                     # noqa: E402

fj = app.fj
FY, H1 = ("2026-04-01", "2027-03-31"), ("2026-04-01", "2026-09-30")


def xbrl(**items):
    """칸 이름=(직전, 새) -> read_summary 모양. 값이 (아래, 위) 짝이면 범위 예상. 이름 앞 H1_ 은 상반기, Non_ 은 개별."""
    out = {}
    for k, (prev, now) in items.items():
        per, cons = (H1, "AccumulatedQ2") if "H1_" in k else (FY, "Year"), "Non" if "Non_" in k else ""
        for side, v in (("Previous", prev), ("Current", now)):
            pairs = (("Lower", v[0]), ("Upper", v[1])) if isinstance(v, tuple) else (("Forecast", v),)
            out.setdefault(k.split("_")[-1], []).extend(
                (f"Current{per[1]}Duration_{cons}ConsolidatedMember_{side}Member_{s}Member", x, per[0]) for s, x in pairs if x is not None)
    return out


def rows(**kw):
    ko = {"rev": "매출", "op": "영업이익", "ord": "경상이익", "ni": "순이익"}
    return [{"n": ko[k], "prev": a, "now": b} for k, (a, b) in kw.items()]


class RevisionAlertTest(unittest.TestCase):
    def setUp(self):
        self.sent, self.log = [], []
        app.H.D = {"usdKrw": 1400, "fin": {"jp:1111": {"freq": "Q", "cur": "JPY", "points": [["1Q26", 1e10], ["2Q26", 1e10], ["3Q26", 1e10]]}}}
        app.H.rows_by_key = {"jp:1111": [["2026-11-10", "1111", "시험상사", "", "", "소매", "", "", "", "jp", "", 2.0]]}
        app.H.html = "x"
        app.S.events, app.S.seen = [], set()
        for d in (app.TGDAY, app.SENDING, app.PEND, app.TAN):
            d.clear()
        app.GD.rev, app.GD.own = {}, {}
        fake = {"log": lambda *a: self.log.append(" ".join(map(str, a))), "price_history": lambda k: None, "live_hist": lambda *a: None, "http_get": self.no_net}
        for k, v in fake.items():
            self.swap(app, k, v)
        self.swap(app.TG, "send_album", lambda cap, pngs: (self.sent.append(cap), {1: 1})[1])
        self.swap(app.shot, "render", lambda *a: [b"png"])

    def swap(self, obj, name, new):
        self.addCleanup(setattr, obj, name, getattr(obj, name))
        setattr(obj, name, new)

    def no_net(self, url, **k):
        raise RuntimeError("인터넷 없음 " + url)

    def event(self, rs, day="2026-12-22", what="가이던스 수정", **kw):
        ev = app.base_event("jp", "1111", "시험상사", f"{day} 15:30", app.JST, "TDnet 적시공시", "https://x/a.pdf", "業績予想の修正に関するお知らせ")
        if rs:
            ev["preInfo"] = dict({"what": what, "period": "2027년 3월기 연간", "rows": rs}, **kw)
        app.pre_id(ev)
        return ev

    def test_xbrl(self):
        got = fj.revised_from(xbrl(NetSales=(100, 110), OrdinaryIncome=(10, 12), H1_NetSales=(50, 50), Non_NetSales=(9, 1)))
        self.assertEqual([(r["cons"], r["kind"], r["end"]) for r in got], [(True, "FY", "2027-03-31"), (True, "H1", "2026-09-30"), (False, "FY", "2027-03-31")])
        self.assertEqual((got[0]["prev"], got[0]["now"]), ({"rev": 100, "ord": 10}, {"rev": 110, "ord": 12}))      # 경상이익을 영업이익 자리에 안 넣는다
        r = fj.revised_from(xbrl(OperatingIncome=((8, 10), (19, 21))))[0]
        self.assertEqual((r["prev"]["opi"], r["now"]["opi"], r["was"]["opi"], r["range"]["opi"]), (9, 20, [8, 10], [19, 21]))
        info = app.rev_info(fj.revised_from(xbrl(NetSales=(100, 100), H1_NetSales=(50, 60))))                         # 연간은 그대로, 상반기만 움직임
        self.assertEqual((info["period"], info["rows"][0]["now"]), ("2027년 3월기 상반기", 60))
        half = {"cons": True, "kind": "H1", "start": "2026-11-21", "end": "2027-05-20", "prev": {"rev": 1}, "now": {"rev": 2}, "range": {}, "was": {}}
        self.assertEqual(app.rev_info([half])["period"], "2027년 11월기 상반기")                                       # 11/20 에 결산하는 조지루시 — 10월기가 아니다
        r = fj.revised_from(xbrl(NetSales=(100, 110), OperatingRevenues=(-22, -17)))[0]                                # 영업이익을 '영업수익' 칸에 넣은 공시(하트시드 219A)
        self.assertEqual(r["now"], {"rev": 110, "opi": -17})
        self.assertEqual(fj.revised_from(xbrl(OperatingRevenues=(100, 110)))[0]["now"], {"rev": 110})                  # 진짜 영업수익(철도 등)

    def test_only_parent_company_numbers(self):
        recs = fj.revised_from(xbrl(Non_NetSales=(9, 10)))
        self.assertEqual(app.rev_use(recs, "通期連結業績予想の修正"), [])         # 연결 예상은 글에만 있다 — 개별 칸을 쓰면 틀린다
        self.assertEqual(app.rev_use(recs, "通期業績予想(非連結)の修正"), recs)
        self.assertEqual(app.rev_use(recs, ""), [])                              # 글을 못 읽었으면 모른다
        self.assertEqual(app.rev_use(recs, "a 2027 3 12,000 " * 50), [])         # 글꼴이 깨져 숫자만 남은 글도 못 읽은 것이다

    def test_titles(self):
        ok = lambda t: bool(app.PRE_RE.search(t) and not app.PRE_SKIP.search(t))   # noqa: E731
        self.assertTrue(ok("通期業績予想の修正に関するお知らせ"))
        self.assertTrue(ok("通期連結業績予想及び配当予想の修正に関するお知らせ"))     # 예전엔 배당만 바뀐 공시로 보고 버렸다(233건 가운데 22건)
        self.assertFalse(ok("配当予想の修正に関するお知らせ"))
        self.assertFalse(ok("（訂正）業績予想の修正に関するお知らせ"))

    def test_direction(self):
        way = lambda rs, **k: app.rev_dir(self.event(rs, **k))                    # noqa: E731
        self.assertEqual(way(rows(rev=(100, 97), op=(10, 10), ord=(10, 16))), 1)     # 영업이익이 그대로면 그다음 움직인 것(3111)
        self.assertEqual(way(rows(rev=(100, 110), op=(10, 8))), -1)
        self.assertEqual(way(rows(rev=(100, 100.2), op=(None, 8))), 0)
        self.assertEqual(way(rows(op=(-5, 3))), 1)
        self.assertEqual(way(rows(op=(10, 20)), unsure=True), 0)                    # AI 가 읽은 숫자가 원문에 없다

    def test_numbers_must_be_in_the_filing(self):
        text = "売上高 百万円 前回発表予想 11,500 今回修正予想 12,000"
        self.assertTrue(brief.nums_in(rows(rev=(11500e6, 12000e6)), text))
        self.assertFalse(brief.nums_in(rows(rev=(11500e6, 12500e6)), text))
        self.assertFalse(brief.nums_in(rows(rev=(11500e3, 12000e3)), text))          # 단위를 놓쳤다
        text = "営業利益 百万円 前回発表予想 2,000 今回修正予想 1,500 増減額 △500"
        self.assertTrue(brief.nums_in(rows(op=(2000e6, 1500e6)), text))
        self.assertFalse(brief.nums_in(rows(op=(1500e6, 2000e6)), text))             # 직전·새를 바꿔 읽었다 — 하향이 상향으로 나갈 뻔한 것
        text = "営業利益 百万円 前回発表予想 △536 今回修正予想 110 増減額 646"
        self.assertTrue(brief.nums_in(rows(op=(-536e6, 110e6)), text))
        self.assertFalse(brief.nums_in(rows(op=(536e6, 110e6)), text))               # △(적자)를 놓쳤다

    def read(self, title, answer, text="通期連結業績予想 百万円 560 600 625 180 200 230", pdf="a.pdf"):
        """AI 가 읽는 길(XBRL 없는 공시) — answer 가 AI 의 답. 알림까지 흘리고 그 사건을 돌려준다."""
        got, finish = [], app.finish
        self.swap(app, "finish", lambda ev, p: (got.append(ev), finish(ev, p)))
        for k, v in {"enabled": lambda: True, "_ask": lambda *a, **k: json.dumps(answer), "pdf_text": lambda *a: text * 3}.items():
            self.swap(brief, k, v)
        self.swap(app, "http_get", lambda *a, **k: b"")
        app.jp_pre_process({"code": "1111", "name": "시험상사", "time": "15:30", "title": title, "pdf": pdf, "zip": ""}, "2026-12-22")
        return got and got[-1]

    def test_range_forecast(self):
        """직전 예상이 범위였던 상향(애니컬러 5032) — 숫자 하나만 받던 때는 직전이 비어 상향으로 안 쳤다."""
        ev = self.read("通期業績予想の修正に関するお知らせ", {"what": "가이던스 수정", "period": "2027년 4월기 연간", "rows": [
            {"n": "매출", "prev": [560e6, 600e6], "now": 625e6}, {"n": "영업이익", "prev": [180e6, 200e6], "now": 230e6}]})
        self.assertFalse(ev["preInfo"]["unsure"], self.log)                           # 가운데 값(190)은 원문에 없다 — 양끝으로 확인한다
        self.assertEqual(len(self.sent), 1, self.log)
        self.assertIn("영업이익 1.8억~2억 엔 → 2.3억 엔 (가운데 값 +21.1%)", self.sent[0])

    def test_title_decides_what_it_is(self):
        a = {"what": "실적 미리보기", "period": "2027년 3월기 상반기", "rows": [{"n": "영업이익", "prev": 180e6, "now": 230e6}]}
        self.assertTrue(app.is_rev(self.read("第2四半期（中間期）業績予想の修正に関するお知らせ", a)))       # 막 끝난 상반기 예상을 올렸다(7305)
        app.S.events, a["what"] = [], "가이던스 수정"
        self.assertFalse(app.is_rev(self.read("第2四半期業績予想と実績値との差異に関するお知らせ", a)))      # 이건 실적이다
        app.S.events, a["what"], a["period"] = [], "실적 미리보기", "2027년 3월기 연간"
        self.assertTrue(app.is_rev(self.read("中間業績予想と実績値との差異及び通期業績予想の修正に関するお知らせ", a)))   # 섞인 공시에서 연간 예상을 읽었다(니덱 6594)

    def test_two_filings_in_the_same_minute(self):
        """같은 분에 상반기 하향과 연간 상향을 따로 냈다 — 먼저 나간 하향이 상향을 막지 않는다."""
        t, a = "業績予想の修正に関するお知らせ", {"what": "가이던스 수정", "period": "2027년 3월기 상반기", "rows": [{"n": "영업이익", "prev": 230e6, "now": 180e6}]}
        self.read(t, a)
        self.assertEqual(len(self.sent), 1, self.log)
        self.read(t, a, pdf="c.pdf")                                                 # 같은 쪽은 하루 한 번
        self.assertEqual(len(self.sent), 1, self.log)
        a = dict(a, period="2027년 3월기 연간", rows=[{"n": "영업이익", "prev": 180e6, "now": 230e6}])
        self.read(t, a, pdf="b.pdf")
        self.assertEqual(len(self.sent), 2, self.log)
        self.assertFalse(self.read(t, a, pdf="b.pdf"))                               # 켤 때 다시 훑어도 같은 문서는 안 본다
        self.assertEqual(sum(1 for e in app.S.events if e.get("t_tg")), 2)

    def test_unread_filing_is_read_again(self):
        """AI 계정이 모두 한도로 쉬거나 원문을 못 받은 공시 — '숫자 없음'으로 끝내지 않고 풀리면 다시 읽는다."""
        later, tok = [], "t"

        class Timer:
            def __init__(self, sec, fn, args):
                later.append((sec, args[2:]))

            def start(self):
                pass
        self.swap(app.threading, "Timer", Timer)
        self.swap(brief, "CC_TOKENS", [tok])
        self.swap(brief, "_REST", {tok: app.time.time() + 3600})
        self.swap(brief, "pdf_text", lambda *a: "通期連結業績予想 百万円 200 230" * 5)
        row = {"code": "1111", "name": "시험상사", "time": "15:30", "title": "業績予想の修正に関するお知らせ", "pdf": "a.pdf", "zip": ""}
        app.jp_pre_process(row, "2026-12-22")                                        # 원문을 못 받았다(no_net)
        self.swap(app, "http_get", lambda *a, **k: b"")
        for ans in ("", "숫자가 없습니다", '{"rows": []}'):                             # 답 없음 · 답이 깨짐 · 읽었는데 숫자가 없음
            self.swap(brief, "_ask", lambda *a, **k: ans)
            app.jp_pre_process(row, "2026-12-22")
        self.assertEqual(len(later), 3, self.log)                                    # 마지막 것은 다시 읽을 까닭이 없다
        self.assertTrue(all(3600 < sec < 3700 and args == (row, "2026-12-22", False, 1) for sec, args in later), later)
        self.swap(brief, "_REST", {})
        self.assertEqual(brief.rest_left(), 0)

    def test_up_goes_out_now(self):
        ev = self.event(rows(rev=(4e10, 4e10), op=(2e9, 2.4e9)))
        app.finish(ev)
        self.assertEqual(len(self.sent), 1, self.log)
        self.assertIn("영업이익 20억 엔 → 24억 엔 (+20.0%)", self.sent[0])
        self.assertIn("상향", self.sent[0])
        self.assertFalse(ev.get("point") or ev.get("hold") or app.PEND)               # 지어낸 이번 분기도, 숫자 대기도 없다
        app.finish(self.event(ev["preInfo"]["rows"]))
        self.assertEqual(len(self.sent), 1)                                           # 같은 공시를 또 보내지 않는다

    def test_down_goes_out_now(self):
        ev = self.event(rows(rev=(4e10, 3e10), op=(2e9, 1e9)))
        app.finish(ev)
        self.assertEqual(len(self.sent), 1, self.log)
        self.assertIn("영업이익 20억 엔 → 10억 엔 (-50.0%)", self.sent[0])
        self.assertIn("하향", self.sent[0])
        self.assertFalse(ev.get("point") or ev.get("hold") or app.PEND)
        self.assertEqual(app.TGDAY, {"jp:1111/pre-|2026-12-22"})

    def test_same_cut_is_not_told_twice(self):
        app.GD.rev = {"1111": {"2027-03": [["2026-12-22", [4e10, 1e9, 5e8]]]}}
        app.TGDAY.add("jp:1111/pre-|2026-12-22")
        tan = dict(self.event(None, day="2027-02-10"), guide={"end": "2027-03-31", "prev": [4e10, 2e9, 1e9], "now": [4e10, 1e9, 5e8]})
        app.guide_told(tan)
        self.assertEqual(app.guide_status(tan)[0], "유지")

    def test_unchanged_or_unread_stays_on_site(self):
        for rs, kw, why in ((rows(op=(2e9, 2e9)), {}, "가이던스 그대로"), (rows(op=(2e9, 1e9)), {"unsure": True}, "원문에서 숫자 확인 못 함")):
            app.S.events, app.S.seen = [], set()
            ev = self.event(rs, **kw)
            app.finish(ev)
            self.assertEqual((self.sent, ev["tg"], ev["tgWhy"], app.PEND), ([], False, why, {}))
        self.assertIs(app.S.get(ev["id"]), ev)                                       # 사이트에는 남는다

    def test_undelivered_one_is_not_judged_again(self):
        """보내기로 한 하향 알림이 텔레그램에만 못 닿았다 — 다시 보낼 때 다시 판정해 접지 않는다."""
        ev = self.event(rows(op=(3e9, 2e9)))
        app.finish(dict(ev, _pend=True, tgTry=1), None)
        self.assertEqual(len(self.sent), 1, self.log)

    def test_second_copy_leaves_the_record_alone(self):
        """켤 때 「마저 보내기」와 「목록 첫 훑기」가 같은 공시를 함께 다룬다 — 늦은 쪽이 '이미 보냄'으로 덮으면 텔레그램이 죽은 동안의 다시 보내기가 막힌다."""
        ev = self.event(rows(op=(2e9, 3e9)))
        self.swap(app.shot, "render", lambda *a: (app.TGDAY.add(app._tgday_key(ev)), [b"png"])[1])      # 그림을 그리는 사이 다른 갈래가 보내기 시작했다
        app.S.add(dict(ev, tg=True, tgWhy="2.8조 원"))
        app.finish(dict(ev), None)
        self.assertEqual((app.S.get(ev["id"])["tg"], self.sent), (True, []))
        app.TGDAY.clear()
        app.S.events = [dict(ev, hold=True)]                                         # 숫자를 기다리다 풀린 것은 예전처럼 사유를 적는다
        app.finish(dict(ev, _pend=True), None)
        self.assertEqual((app.S.get(ev["id"])["tgWhy"], self.sent), ("이미 보냄", []))

    def test_sector_from_an_earlier_event(self):
        """결산을 낸 뒤 달력 줄에 업종이 비는 회사(4465 화학) — 앞서 본 사건의 업종으로 거른다."""
        app.H.rows_by_key["jp:1111"][0][5] = ""
        app.S.events = [{"id": "앞 결산", "key": "jp:1111", "sector": "화학"}]
        a = {"what": "가이던스 수정", "period": "2027년 3월기 연간", "rows": [{"n": "영업이익", "prev": 200e6, "now": 230e6}]}
        ev = self.read("業績予想の修正に関するお知らせ", a)
        self.assertEqual((ev["sector"], ev["tgWhy"], self.sent), ("화학", "업종 제외", []))

    def test_left_out_company(self):
        app.H.D["out"] = ["jp:1111"]
        ev = self.event(rows(op=(1e9, 3e9)))                                         # +200% 여도
        app.finish(ev)
        self.assertEqual((self.sent, ev["tg"]), ([], False))

    def test_with_earnings_report(self):
        rev, tan = self.event(rows(op=(2e9, 3e9))), self.event(None)
        self.assertNotEqual(rev["id"], tan["id"])                                    # 같은 분에 나와도 다른 사건
        app.TGDAY.add(app._tgday_key(rev))
        self.assertFalse(app._tg_already(tan))                                       # 먼저 나간 수정 공시가 결산 알림을 막지 않는다
        self.assertFalse(app._tg_already(self.event(rows(op=(2e9, 3e9)), day="2026-12-23")))
        app.TGDAY.clear()
        app.TGDAY.add(app._tgday_key(tan))
        self.assertTrue(app._tg_already(rev))                                        # 결산 알림에 이미 실렸다
        new = dict(rev, guide={"end": "2027-03-31", "prev": [4e10, 2e9, 1e9], "now": [4e10, 3e9, 2e9]})
        app.S.events = [dict(tan, t_tg="x")]
        self.assertTrue(app._tg_already(new))                                        # 같은 분이면 그 알림에 실린다
        app.S.events = [dict(tan, t_tg="x", time="11:30")]
        self.assertTrue(app._tg_already(rev))                                        # 결산 뒤에 냈어도 숫자가 같으면(guide 없음) 새 소식이 아니다
        self.assertFalse(app._tg_already(new))                                       # 11:30 결산은 예상 그대로, 15:30 에 올렸다
        app.TGDAY.add(app._tgday_key(rev))
        self.assertTrue(app._tg_already(new))                                        # 수정은 하루 한 번

    def test_flash_and_revision_on_the_same_day(self):
        """실적 속보와 예상 상향을 같은 날 따로 냈다 — 서로 다른 소식이라 막지 않는다."""
        flash, rev = self.event(rows(op=(1e9, 2e9)), what="실적 미리보기"), self.event(rows(op=(2e9, 3e9)))
        for a, b in ((flash, rev), (rev, flash)):
            app.TGDAY.clear()
            app.TGDAY.add(app._tgday_key(a))
            app.S.events = [dict(a, t_tg="x", id="앞엣것")]
            self.assertTrue(app._tg_already(a))
            self.assertFalse(app._tg_already(b))

    def test_same_raise_is_not_told_twice(self):
        app.GD.rev = {"1111": {"2027-03": [["2026-12-22", [4e10, 3e9, 2e9]]]}}
        tan = dict(self.event(None, day="2027-02-10"), guide={"end": "2027-03-31", "prev": [4e10, 2e9, 1e9], "now": [4e10, 3e9, 2e9]})
        app.guide_told(tan)
        self.assertEqual(tan["guide"]["prev"][1], 2e9)                               # 알린 적 없으면 앞 결산단신과 견준다
        app.TGDAY.add("jp:1111/pre|2026-12-22")
        app.H.rows_by_key["jp:1111"].append(["2027-02-08", "1111", "시험상사", "", "", "소매", "", "", "", "jp", "", 2.0, "", "", 0])   # 예정일(이틀 전)에 안 나왔다
        app.guide_told(tan)
        self.assertEqual((tan["guide"]["prev"][1], app.guide_status(tan)[0]), (3e9, "유지"))
        self.assertIn("급상향 (순이익 +100.0%)", app.tg_pick(tan, [])[1])              # 급상향이라 알리던 작은 회사의 결산 알림은 예전처럼 간다
        app.GD.rev["1111"]["2027-03"][0][1][1] = None                                # 영업이익을 안 적은 수정 공시
        tan["guide"]["prev"] = [4e10, 2e9, 1e9]
        app.guide_told(tan)
        self.assertEqual(tan["guide"]["prev"], [4e10, 2e9, 2e9])                     # 없는 칸은 앞 결산 값과 견준다

    def test_same_raise_on_the_day_of_earnings(self):
        """결산이 분기 숫자를 기다리는 사이 수정이 먼저 나갔다 — 장부에는 결산 값만 있어도 같은 상향을 또 말하지 않는다."""
        rev = dict(self.event([dict(r) for r in rows(rev=(4e10, 4e10), op=(2e9, 3e9), ni=(1e9, 2e9))]), t_tg="x")
        app.S.events = [rev]
        app.TGDAY.add(app._tgday_key(rev))
        guide = {"end": "2027-03-31", "prev": [4e10, 2e9, 1e9], "now": [4e10, 3e9, 2e9]}
        tan = dict(self.event(None), guide=dict(guide))
        app.guide_told(tan)
        self.assertEqual((tan["guide"]["prev"], app.guide_status(tan)[0]), ([4e10, 3e9, 2e9], "유지"))
        nxt = dict(self.event(None), guide=dict(guide, end="2028-03-31"))             # 본결산 날 — 알린 것은 막 끝난 해의 수정이다
        app.guide_told(nxt)
        self.assertEqual(nxt["guide"]["prev"], [4e10, 2e9, 1e9])

    def test_ledger_answers_the_same_twice(self):
        """서버가 다시 켜지면 오늘 공시를 처음부터 다시 읽는다 — 이미 적은 것도 새 예상을 돌려줘야 사이트에 얹힌다. 빈 순이익은 원문 값으로 채운다."""
        app.GD.own = {"1111": {"2027-03": {"2Q": [4e10, 2e9, 1e9]}}}
        add = lambda ni, rev=4e10: app.GD.add_rev("1111", {"end": "2027-03-31", "rev": rev, "opi": 3e9, "ni": ni}, "2026-12-22")   # noqa: E731
        first = add(None)
        self.assertEqual((first["prev"], first["now"]), ([4e10, 2e9, 1e9], [4e10, 3e9, None]))
        self.assertEqual(add(2e9), dict(first, now=[4e10, 3e9, 2e9]))                # AI 가 순이익을 빼먹은 것
        self.assertEqual(add(None)["now"], [4e10, 3e9, 2e9])                         # 채운 것을 다시 비우지 않는다
        self.assertIsNone(add(2e9, rev=5e10))                                        # 같은 날 다른 값은 안 덮는다
        self.assertEqual(app.GD.rev["1111"]["2027-03"], [["2026-12-22", [4e10, 3e9, 2e9]]])

    def test_catch_up_on_missed_filings(self):
        """예전 판이 놓친 수정 공시를 원문으로 채운다 — 알림은 안 나가고, 한 번 본 공시는 다시 안 받는다."""
        today = f"{app.datetime.now(app.JST):%Y-%m-%d}"
        docs = {"순이익만.zip": ("1111", "業績予想の修正に関するお知らせ", xbrl(NetSales=(4e10, 4e10), OperatingIncome=(2e9, 2e9), NetIncome=(1e9, 3e9))),
                "개별_모름.zip": ("2222", "業績予想の修正に関するお知らせ", xbrl(Non_NetSales=(9e9, 8e9), Non_OperatingIncome=(5e8, 4e8))),
                "개별_아는값.zip": ("3333", "業績予想の修正に関するお知らせ", xbrl(Non_NetSales=(9e9, 9.9e9), Non_OperatingIncome=(5e8, 6e8))),
                "배당만.zip": ("4444", "配当予想の修正に関するお知らせ", {})}
        app.GD.own = {"1111": {"2027-03": {"2Q": [4e10, 2e9, 1e9]}}, "2222": {"2027-03": {"2Q": [3e10, 2e9, 1e9]}}, "3333": {"2027-03": {"2Q": [9e9, 5e8, 3e8]}}}
        got = []
        self.swap(fj, "listing", lambda day, page=1: [{"code": c, "title": t, "zip": z, "time": "15:30", "name": "", "pdf": ""} for z, (c, t, _) in docs.items()]
                  if (day, page) == (today, 1) else [])
        self.swap(app, "http_get", lambda url, **k: (got.append(url), url.rsplit("/", 1)[-1])[1])
        self.swap(fj, "read_summary", lambda blob: docs[blob][2])
        self.swap(app.time, "sleep", lambda s: None)
        for _ in range(2):
            app.rev_catch()
        self.assertEqual((len(got), self.sent, app.S.events), (3, [], []))
        self.assertEqual(app.GD.rev["1111"]["2027-03"], [[today, [4e10, 2e9, 3e9]]])
        self.assertEqual(app.GD.rev["3333"]["2027-03"], [[today, [9.9e9, 6e8, None]]])
        self.assertNotIn("2222", app.GD.rev)                                         # 연결 예상이 글에만 있는 회사일 수 있다


if __name__ == "__main__":
    unittest.main()
