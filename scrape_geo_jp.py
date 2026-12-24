# -*- coding: utf-8 -*-
"""일본 지역별 매출 · 수주(受注高·受注残高) — 결산단신의 태그 없는 표에서(`geojp.py`).

  python scrape_geo_jp.py            최근 TDnet + 옛 공시 거슬러 받기(시간 예산 안에서)
  python scrape_geo_jp.py --probe 6503   한 종목만 받아 무엇을 읽는지 찍는다(저장 안 함)
  python scrape_geo_jp.py --txt 6103     한 종목의 결산단신 전부에서 수주(글·표)를 읽어 근거와 함께 찍는다(저장 안 함)

**두 길로 받는다.**
  1) **최근** — TDnet 목록(최근 며칠)의 결산단신 zip. 발표 당일 들어온다.
  2) **옛 공시** — 목록은 yanoshin TDnet API(2009년치부터), 파일은 JPX 공시 보관소
     (www2.jpx.co.jp/disc/{코드}0/{파일}, 5~6년치). 실시간 서버의 `jphist` 와 같은 길이다.
     TDnet 은 한 달치만 남기므로 이 길이 없으면 지역·수주 차트가 두어 칸에서 시작한다.
     시총 큰 순으로, 한 실행에 `GEO_SECS` 초만큼만 거슬러 간다(남의 서버다).

**담는 것은 원자료(누계)뿐이다.** 분기로 되돌리기·이름 맞추기·총매출 대보기는 build.py 가 한다 —
규칙을 고칠 때마다 다시 내려받지 않으려는 것이다(일본 부문 `raw` 와 같은 뜻). 다만 표를 읽는
규칙(geojp) 자체를 고치면 `RULE_VER` 를 올려 **통째로 다시 받는다** — 보관소는 늘 거기 있다
(회사 IR 월매출과 같은 판단).

**수주는 둘째 규칙으로 다시 읽는다(12/24, 회원님 "수주데이터 전부 다 채워버리자").** 첫 규칙(geojp.orders_from — 표만)은
글로만 적는 회사(오쿠마 6103 「当期の連結受注額は204,019百万円」)를 통째로 놓쳤고, 표에서도 소계·개별(모회사만)을 집은 곳이 있었다.
둘째 규칙(orders_text 글 · orders_tbl 표 · orders_pick 고르기)이 읽은 것은 raw[…]["t"] 에 따로 담는다 — 옛 칸(oh·ob)은 그대로 두고
build.py 가 t 를 먼저 쓴다. **RULE_VER 를 올리지 않는다**: 그러면 12만 건을 통째로 다시 받는다. 대신 `TXT_VER` 와 대상 목록
(data/ord_txt_jp.json — 수주를 적는 회사 + 옛 규칙이 수주를 읽었던 회사)으로 **그 회사들만** 다시 받는다(회사당 40건 남짓).
새 결산단신에서 수주가 읽히는 회사는 저절로 대상에 든다. 이미 손에서 다시 읽어 둔 회사(data/ord_jp_hist.json 의 codes)는 건너뛴다.

**지역도 둘째 규칙이 있다(geojp.geo_second).** 부문 × 지역 표(세키스이화학), 지역이 가로로 선 표(혼다), 海外売上高 표를 더 읽고, 2019~2022년
PDF 를 poppler 격자로 다시 읽는다. raw[…]["g"](고객 기준)·["gl"](소재지 기준)에 따로 담는다. 회사마다 넉 장만 떠보고(최근 분기·최근 연간·
2022년·2019년) **분기 지역 표가 걸린 회사만** 옛 공시를 다 읽는다(GEO2_VER). 지역 표가 있는 큰 회사는 열에 하나도 안 된다.

data/geo_jp.json
  raw["jp:6503"] = {"geo": {"시작/종료": {지역: 엔}}, "oh": {"시작/종료": 엔}, "ob": {"종료": 엔},
                    "t": {"oh"|"ob": 둘째 규칙(연결) · "ohl"|"obl": 이듬해 공시가 적은 전년 칸·기초 잔고 · 끝에 s 가 든 것(ohs·obs·ohsl·obsl)은 개별}}
     oh = 受注高(누계 흐름) · ob = 受注残高(그날 잔액)
     g = 지역 둘째 규칙(고객 기준) · gl = 소재지 기준 — geo 에 없는 기간만
  docs   = 읽은 zip 이름(다시 안 받는다) · codes = 옛 공시를 다 거슬러 받은 날 · tcodes = 수주를 다시 읽은 회사와 그때의 TXT_VER ·
  gcodes = 지역을 다시 읽은(또는 떠보니 없던) 회사와 그때의 GEO2_VER · ghit = 떠보니 있어서 다 읽을 회사
"""
import io
import json
import os
import zipfile
import re
import shutil
import sys
import threading
import time
import http.client
import urllib.error
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import geojp
import scrape_fin_jp as F
from markets import excluded

HERE = Path(__file__).parent
OUT = HERE / "data" / "geo_jp.json"
RULE_VER = 5      # 5: PDF 를 전체 목록에서 짝지음(미국 기준 회사) · 2: 옛 공시는 PDF 에서 지역 · 3: PDF 수주(확인 전 칸) · 4: 3개월치 표(우리 분기 매출로 맞춤)
# 수주 둘째 규칙의 번호 — 그 규칙을 고쳤을 때만 올린다. 대상 회사만 다시 받는다(위 설명)
TXT_VER = 1
TXT_LIST = HERE / "data" / "ord_txt_jp.json"
TXT_HIST = HERE / "data" / "ord_jp_hist.json"      # 이미 다시 읽어 둔 회사의 결과(고정 자료 — 이 수집기는 안 쓴다)
GEO2_VER = 1      # 지역 둘째 규칙의 번호 — 고치면 떠보기부터 다시 한다
SECS = float(os.environ.get("GEO_SECS", "1500"))
BACK_DAYS = int(os.environ.get("GEO_BACK_DAYS", "4"))
SINCE = "2016-10-01"            # 1Q18(1~3월)의 전년 같은 분기까지 — 2017년 연간·9개월 누계가 필요하다. JPX 보관소는 2016년치까지 있다(떠보기 11/02)
PAUSE = 0.35
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
T0 = time.time()


def left():
    return SECS - (time.time() - T0)


def get(url, binary=True, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ja,en;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read()
            return b if binary else b.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise F.Throttled(f"HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException) as e:
        raise F.Throttled(str(e))


def spans_of(vals, solo=False):
    """요약 XBRL -> {(시작, 종료): 누계 매출}. 연결 우선, 예상은 뺀다(실시간 서버 jp_fin_spans 와 같은 셈).
    solo=True 는 비연결 회사(연결재무제표가 없는 회사)용 — 연결 문맥이 하나라도 있으면 빈 것을 준다."""
    out = {}
    if solo and any(not F.NONCONS_CTX.search(cid) and F.DUR_CTX.search(cid) and v
                    for hits in (vals or {}).values() for cid, v, _se in hits):
        return out
    for nm in F.NAME_REV:
        hits = [(cid, v, se) for cid, v, se in (vals or {}).get(nm, [])
                if not F.FORECAST_CTX.search(cid) and F.DUR_CTX.search(cid) and se and se[0] and se[1]
                and bool(F.NONCONS_CTX.search(cid)) == solo and v > 0]
        if hits:
            for _cid, v, se in hits:
                out.setdefault(tuple(se), v)
            break
    return out


def fix_spans(spans, title, day):
    """요약 XBRL 의 날짜가 틀린 공시를 바로잡는다. 제목이 「第３四半期決算短信」 인데 기간이 석 달이면(규덴코 1959 2023-01 은 끝날을,
    4828 2023-11 은 시작날을 잘못 적었다 — 8,056건 가운데 둘) 누계 값이 1분기 칸을 덮는다. 발표일 직전에 끝나는 쪽이 맞는 날이다.
    어느 쪽도 안 맞으면 빈 것을 준다(그 공시는 안 쓴다)."""
    m = re.search(r"第\s*([1-3１-３])\s*四半期", title or "")
    if not spans or not (m or "中間" in (title or "")):
        return spans
    n = 3 * int(m.group(1).translate(str.maketrans("１２３", "123"))) if m else 6
    iso = date.fromisoformat
    cur = max(spans, key=lambda s_: (s_[1], (iso(s_[1]) - iso(s_[0])).days))
    if abs((iso(cur[1]) - iso(cur[0])).days - 30.4 * n) <= 25:
        return spans

    def shift(d, k):                                             # 달만 옮긴다. 말일은 말일로
        x = iso(d)
        y, mo = divmod(x.year * 12 + x.month - 1 + k, 12)
        last = (date(y + (mo == 11), (mo + 1) % 12 + 1, 1) - timedelta(days=1)).day
        eom = (x + timedelta(days=1)).month != x.month
        return date(y, mo + 1, last if eom else min(x.day, last)).isoformat()

    late = lambda e: 10 <= (iso(day[:10]) - iso(e)).days <= 100  # noqa: E731
    try:
        end = (iso(shift(cur[0], n)) - timedelta(days=1)).isoformat()
        if late(cur[1]):                                         # 끝날이 맞다 — 시작날을 다시 센다
            start = shift((iso(cur[1]) + timedelta(days=1)).isoformat(), -n)
            f = lambda s_: ((start, cur[1]) if s_ == cur else (_yago(start), _yago(cur[1])) if s_[1] == _yago(cur[1]) else None)  # noqa: E731
        elif late(end):                                          # 시작날이 맞다
            f = lambda s_: ((cur[0], end) if s_ == cur else (s_[0], _yago(end)) if s_[0] == _yago(cur[0]) else None)  # noqa: E731
        else:
            return {}
    except ValueError:
        return {}
    print(f"  요약의 기간을 바로잡음: {title[:24]} {cur[0]}~{cur[1]} -> {f(cur)}")
    return {f(s_): v for s_, v in spans.items() if f(s_)}


def _yago(d):
    try:
        x = date.fromisoformat(d)
        return x.replace(year=x.year - 1).isoformat()
    except ValueError:                 # 2월 29일
        return (date.fromisoformat(d) - timedelta(days=365)).isoformat()


def has_body(blob):
    """zip 에 본문(qualitative·세그먼트 장)이 있나. 2019~2022년쯤 zip 에는 재무제표 장만 있다."""
    try:
        return any("qualitative" in n or "sg" in n.rsplit("/", 1)[-1][:16]
                   for n in zipfile.ZipFile(io.BytesIO(blob)).namelist())
    except zipfile.BadZipFile:
        return False


_QREV = {}


def quarter_revs(code):
    """우리가 이미 가진 그 회사의 **분기(3개월) 매출** {(시작, 종료): 매출} — 3개월치 표만 싣는 공시(미쓰비시전기 2019~2022 PDF)를
    맞춰 볼 잣대. 결산단신 요약에는 누계만 있어서 이게 없으면 그 표를 못 읽는다."""
    if not _QREV:
        from scrape_fin_intl import stocks_of
        for name in ("financials_jp.json", "financials_intl.json", "financials_jp_old.json"):
            try:
                if name == "financials_intl.json":
                    d = stocks_of(HERE / "data" / name)
                else:
                    d = json.loads((HERE / "data" / name).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            st = d.get("stocks", d) if isinstance(d, dict) else {}
            for k, rec in st.items():
                if not str(k).startswith("jp:") or not isinstance(rec, dict):
                    continue
                for p_ in rec.get("points") or []:
                    e, r = p_.get("end"), p_.get("rev")
                    if not e or not r:
                        continue
                    y, m = int(e[:4]), int(e[5:7]) - 2
                    if m <= 0:
                        y, m = y - 1, m + 12
                    _QREV.setdefault(k[3:], {}).setdefault((f"{y}-{m:02d}-01", e), r)
        # 옛 결산단신 누계(실시간 서버가 JPX 보관소에서 뽑아 둔 것) — 같은 시작일의 앞 누계를 빼서 3개월치로
        try:
            old = json.loads((HERE / "data" / "financials_jp_old.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        for k, spans_ in old.items():
            by = {}
            for key, row in (spans_ or {}).items():
                st_, _, en_ = key.partition("/")
                if st_ and en_ and (row or {}).get("rev"):
                    by.setdefault(st_, []).append((en_, row["rev"]))
            for st_, lst in by.items():
                lst.sort()
                prev_e, prev_v = None, None
                for en_, v in lst:
                    d0 = (date.fromisoformat(en_) - date.fromisoformat(st_)).days
                    if d0 <= 100:
                        _QREV.setdefault(k[3:], {}).setdefault((st_, en_), v)
                    elif prev_e and 80 <= (date.fromisoformat(en_) - date.fromisoformat(prev_e)).days <= 100 and v > prev_v:
                        qs = (date.fromisoformat(prev_e) + timedelta(days=1)).isoformat()
                        _QREV.setdefault(k[3:], {}).setdefault((qs, en_), v - prev_v)
                    prev_e, prev_v = en_, v
        _QREV.setdefault("_", {})
    return _QREV.get(code, {})


def with_quarters(spans, code):
    """누계 매출에 우리가 가진 석 달치 매출을 더한 잣대 — 석 달치 지역 표(미쓰비시전기 2019~2022 PDF)용. 이 공시의 끝날에 끝난 분기만."""
    out = dict(spans)
    ends = [date.fromisoformat(e) for _s, e in spans]
    for (qs, qe), r in (quarter_revs(code) if code else {}).items():
        if any(abs((date.fromisoformat(qe) - e).days) <= 7 for e in ends):
            out.setdefault((qs, qe), r)
    return out


def geo_again(blob, lines, spans, code):
    """지역 둘째 규칙 -> {"g": {"시작/종료": {지역: 엔}}, "gl": {…}}. lines = PDF 줄(본문이 zip 에 있으면 None)."""
    a, b = geojp.geo_second(geojp.tables(blob) if lines is None else geojp.geo_grids(lines), with_quarters(spans, code), lines is not None)
    return {k: {f"{st}/{en}": {n: round(v) for n, v in row.items()} for (st, en), row in by.items()}
            for k, by in (("g", a), ("gl", b)) if by}


def order_src(blob, pdf=None, lines=None):
    """수주를 읽을 재료 -> (표들, 글). 본문이 PDF 에만 있던 해(2019~2022년쯤)는 PDF 에서(poppler 가 있어야 표까지 읽는다 — geo_jp.yml 이 깐다).
    수주라는 말이 아예 없는 공시(대부분)는 표를 돌려주지 않는다."""
    if pdf and not has_body(blob):
        return geojp.pdf_src(pdf, lines)
    txt = geojp.text_of(blob)
    if pdf:                                                      # 본문은 있는데 수주 표만 PDF 에 있는 공시(geojp.toc_only)
        return geojp.pdf_src(pdf, lines)[0], txt
    tb = geojp.tables(blob)
    return ([] if not geojp.ORD_ANY.search(txt) and not any(geojp.ORD_ANY.search(b + " ".join(" ".join(r) for r in rows)) for b, rows in tb) else tb), txt


def orders_of(tb, txt, spans, code, alone, trace=None):
    """수주 둘째 규칙 -> {"oh": {"시작/종료": 엔}, "ob": {종료: 엔}, …l: 전년 칸, …s: 개별}. 아무것도 못 읽으면 {}.
    alone = 비연결 회사 — 회사 전체가 곧 개별이라 개별로 읽힌 것도 그냥 그 회사 값이다."""
    cur = max(spans, key=lambda s_: (s_[1], (date.fromisoformat(s_[1]) - date.fromisoformat(s_[0])).days))
    rec = geojp.orders_tbl(tb, spans) if tb else []
    texts = geojp.orders_text(txt, geojp.ORD_OK.get(code), solo=True, rev=spans.get(cur)) if geojp.ORD_ANY.search(txt) else []
    if (date.fromisoformat(cur[1]) - date.fromisoformat(cur[0])).days <= 125:
        for r in rec + texts:                                    # 1분기는 석 달치가 곧 누계다
            r["q"] = False
            r.pop("amb", None)
    # 문장에 적힌 매출로 한 번 더 — 연결 매출과 다르면 사업부 문장이라 버리고, 누계 매출과 같으면 수주도 누계다
    # (앞 문장의 「当第３四半期連結会計期間」 에 속지 않는다 — 다이후쿠). 개별 문장의 매출은 모회사 것이라 안 본다
    keep = []
    for r in texts:
        if not r.get("solo") or alone:
            if geojp.says_rev(r["src"], spans.values()) is False:
                continue
            if (r["q"] or r.get("amb")) and geojp.says_rev(r["src"], [spans.get(cur)]):
                r["q"] = False
                r.pop("amb", None)
        keep.append(r)
    texts = keep
    got = geojp.orders_pick(rec, texts, spans.get(cur))
    if trace is not None:
        trace += [rec, texts, got]
    st, en = cur
    yst, yen_ = _yago(st), _yago(en)
    open_ = (date.fromisoformat(st) - timedelta(days=1)).isoformat()
    out = {}
    if "ohq" in got:                                             # 석 달치 — 「시작/종료」 가 석 달인 칸으로(1분기는 누계와 같아 안 생긴다)
        qst = (date.fromisoformat(en) + timedelta(days=1)).replace(day=1) if (date.fromisoformat(en) + timedelta(days=1)).day == 1 else None
        g = got.pop("ohq")
        if qst and (date.fromisoformat(en) - date.fromisoformat(st)).days > 125:
            y, m = qst.year, qst.month - 3
            y, m = (y - 1, m + 12) if m < 1 else (y, m)
            out["oh"] = {f"{y}-{m:02d}-01/{en}": round(g["cur"])}
    for key, g in got.items():
        base = key[:2]
        k = base if alone else key
        flow = base == "oh"
        out.setdefault(k, {}).setdefault(f"{st}/{en}" if flow else en, round(g["cur"]))
        if g.get("prev"):
            out.setdefault(k + "l", {}).setdefault(f"{yst}/{yen_}" if flow else yen_, round(g["prev"]))
        if g.get("fy") and flow:                                 # 지난 회계연도 한 해치 칸
            out.setdefault(k + "l", {}).setdefault(f"{yst}/{open_}", round(g["fy"]))
        if g.get("open") and not flow:
            out.setdefault(k + "l", {}).setdefault(open_, round(g["open"]))
    return out


def read(blob, pdf_url=None, code=None, title="", day="", sup=None):
    """zip 한 개 -> {"geo": {...}, "oh": {...}, "ob": {...}} (비면 {}).

    **zip 에 본문이 없으면 같은 공시의 PDF 를 읽는다**(pdf_url) — 지역만. 수주는 PDF 에서 칸 이름(当·前)을
    가를 수 없어 예상·누계를 집는다(구덴코 418,000 은 통기 예상이었다). 틀린 숫자보다 빈칸이 낫다.
    수주 둘째 규칙은 PDF 도 읽는다. sup = 본문이 zip 에 있을 때도 열어 볼 PDF — 차례에만 있는 수주 표(geojp.toc_only)를 읽는 데만 쓴다."""
    vals = F.read_summary(blob)
    spans = spans_of(vals)
    alone = not spans                                            # 비연결 회사(ジャパンエンジン 6016·ナカボーテック 1787) — 예전에는 통째로 건너뛰었다
    if alone:
        spans = spans_of(vals, solo=True)
    spans = fix_spans(spans, title, day)
    if not spans:
        return {}
    cum = dict(spans)                                            # 요약의 누계만(수주 둘째 규칙의 잣대)
    spans = with_quarters(spans, code)                           # 3개월치 표용 잣대
    tb = geojp.tables(blob)
    out = {}
    if pdf_url and not has_body(blob):
        try:
            pdf = get(pdf_url, timeout=60)
        except F.Throttled:
            pdf = None
        geo = geojp.geo_from(geojp.pdf_tables(pdf), spans) if pdf else {}
        lines = geojp.pdf_lines(pdf) if pdf else []
        t = orders_of(*order_src(blob, pdf, lines), cum, code, alone) if pdf else {}
        if t:
            out["t"] = t
        out.update(geo_again(blob, lines, cum, code))
        if geo:
            out["geo"] = {f"{st}/{en}": {k: round(v) for k, v in row.items()} for (st, en), row in geo.items()}
        # PDF 수주는 '확인 전' 칸(ohp·obp)에 공시마다 하나씩 쌓는다 — build.py 가 두 공시가 맞을 때만 싣는다
        cur = max(spans, key=lambda s_: (s_[1], -len(s_[0])))
        prior = (_yago(cur[0]), _yago(cur[1]))
        for rec in (geojp.pdf_orders(pdf) if pdf else []):
            if rec["kind"] == "受注高":
                o = out.setdefault("ohp", {})
                o[f"{cur[0]}/{cur[1]}"] = round(rec["cur"] * 1e6)
                if rec["prev"]:
                    o[f"{prior[0]}/{prior[1]}"] = round(rec["prev"] * 1e6)
            else:
                o = out.setdefault("obp", {})
                o[cur[1]] = round(rec["cur"] * 1e6)
                if rec["prev"]:
                    o[prior[1]] = round(rec["prev"] * 1e6)
        return out
    pdf = None
    if (pdf_url or sup) and geojp.toc_only(tb, geojp.text_of(blob)):
        try:
            pdf = get(pdf_url or sup, timeout=60)
        except F.Throttled as e:
            print(f"  {code} 수주 표 PDF 실패: {e}")
    t = orders_of(*order_src(blob, pdf), cum, code, alone)
    if t:
        out["t"] = t
    out.update(geo_again(blob, None, cum, code))
    geo = geojp.geo_from(tb, spans)
    if geo:
        out["geo"] = {f"{st}/{en}": {k: round(v) for k, v in row.items()} for (st, en), row in geo.items()}
    cur = max(spans, key=lambda s: (s[1], -len(s[0])))          # 이번 누계(가장 늦게 끝나는 것)
    prior = (_yago(cur[0]), _yago(cur[1]))
    seen = set()
    for rec in geojp.orders_from(tb):
        if rec["kind"] in seen:                                  # 첫 표(회사 전체 수주 표)만
            continue
        seen.add(rec["kind"])
        pv, cv = rec["prev"], rec["cur"]
        sc = 1e6 if not re.search(r"億円", rec["before"] + rec["head"]) else 1e8
        if re.search(r"千円", rec["before"] + rec["head"]):
            sc = 1e3
        if rec["kind"] == "受注高":
            o = out.setdefault("oh", {})
            o[f"{cur[0]}/{cur[1]}"] = round(cv * sc)
            if pv:
                o.setdefault(f"{prior[0]}/{prior[1]}", round(pv * sc))
        else:
            o = out.setdefault("ob", {})
            o[cur[1]] = round(cv * sc)
            if pv:
                o.setdefault(prior[1], round(pv * sc))
    return out


def absorb(db, code, got):
    if not got:
        return False
    slot = db["raw"].setdefault("jp:" + code, {})
    for kind, by in got.items():
        dst = slot.setdefault(kind, {})
        if kind == "t":                                          # 수주 둘째 규칙 — 한 겹 더 들어 있다
            for k2, by2 in by.items():
                dst.setdefault(k2, {}).update(by2)
            continue
        for k, v in by.items():
            if kind.endswith("p"):                               # 확인 전(PDF) — 공시마다 따로 남겨 서로 맞춰 본다
                dst.setdefault(k, []).append(v)                 # 같은 값이 두 공시에서 오면 두 번 — 그게 확인이다
            else:
                dst[k] = v                                       # 나중에 낸 공시(정정·재표시)가 이긴다
    return True


def load():
    try:
        d = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if d.get("rv") != RULE_VER:
        if d:
            print(f"  표 읽는 규칙이 바뀌었다(rv{d.get('rv')} -> rv{RULE_VER}). 통째로 다시 받는다.")
        d = {}
    d.setdefault("raw", {})
    d.setdefault("docs", [])
    d.setdefault("codes", {})
    for k in ("tcodes", "ttry", "gcodes"):
        d.setdefault(k, {})
    d.setdefault("ghit", [])
    try:                                                         # 다시 읽어 둔 회사는 또 받지 않는다
        h = json.loads(TXT_HIST.read_text(encoding="utf-8"))
        if h.get("ver") == TXT_VER:
            for c in h.get("codes") or []:
                d["tcodes"].setdefault(str(c), TXT_VER)
    except (OSError, ValueError):
        pass
    d["rv"] = RULE_VER
    return d


def save(db):
    db["source"] = "TDnet 결산단신 첨부(태그 없는 HTML 표) · JPX 공시 보관소"
    db["note"] = ("geo=지역별 매출 누계 · g·gl=지역 둘째 규칙(고객·소재지 기준) · oh=受注高 누계 · ob=受注残高 잔액 · t=수주 둘째 규칙(글+표). 값은 엔. "
                  "분기로 되돌리기는 build.py 가 한다.")
    db["ts"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    db["docs"] = sorted(set(db["docs"]))[-200000:]
    db["count"] = len(db["raw"])
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(OUT)


def universe():
    """캘린더에 오르는 일본 종목, 시총 큰 순."""
    codes, out = set(), set()
    for name in ("earnings.json", "earnings_jp_past.json", "earnings_jp_sched.json"):
        try:
            d = json.loads((HERE / "data" / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for r in d.get("rows", []):
            if not isinstance(r, dict) or not r.get("code"):
                continue
            c = str(r["code"])
            codes.add(c)
            # 은행·리츠 등은 화면에 안 싣는다(markets.excluded) — 받을 까닭이 없다
            if excluded("jp", r.get("name") or "", r.get("sector") or ""):
                out.add(c)
    codes -= out
    try:
        caps = json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8")).get("caps", {})
    except (OSError, ValueError):
        caps = {}
    return sorted(codes, key=lambda c: -(caps.get("jp:" + c) or 0))


def recent(db, done):
    """최근 며칠 TDnet 결산단신."""
    n = hit = 0
    for back in range(BACK_DAYS):
        if left() < 60:
            break
        day = (date.today() - timedelta(days=back)).isoformat()
        try:
            rows = F.announcements(day)
        except F.Throttled as e:
            print(f"  {day} 목록 실패: {e}")
            continue
        for r in rows:
            fn = r["zip"].rsplit("/", 1)[-1]
            if fn in done or left() < 60:
                continue
            try:
                blob = get("https://www.release.tdnet.info/inbs/" + r["zip"])
            except F.Throttled as e:
                print(f"  {r['code']} zip 실패: {e}")
                continue
            done.add(fn)
            n += 1
            sup = "https://www.release.tdnet.info/inbs/" + r["pdf"] if (r.get("pdf") or "").lower().endswith(".pdf") else None
            if blob and absorb(db, r["code"], read(blob, None, r["code"], r["title"], day, sup)):
                hit += 1
            time.sleep(PAUSE)
    print(f"  최근 {BACK_DAYS}일: 결산단신 {n:,}건 · 지역/수주를 읽은 것 {hit:,}")


WORKERS = int(os.environ.get("GEO_WORKERS", "3"))
_YANO = threading.Lock()
_yano_t = [0.0]


def listing(code):
    """yanoshin 목록 — 한 사람이 돌리는 무료 API 라 0.4초에 한 번만(실시간 서버 jphist 와 같은 예절)."""
    with _YANO:
        wait = 0.4 - (time.time() - _yano_t[0])
        if wait > 0:
            time.sleep(wait)
        _yano_t[0] = time.time()
    j = json.loads(get(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{code}.json?limit=300&hasXBRL=1",
                       binary=False, timeout=30) or "{}")
    items = [it.get("Tdnet", it) for it in (j.get("items") or [])]
    out = sorted((it for it in items
                  if (it.get("pubdate") or "")[:10] >= SINCE and it.get("url_xbrl")
                  and F.TANSHIN.search(it.get("title") or "")
                  and not F.NOT_TANSHIN.search(it.get("title") or "")),
                 key=lambda it: it["pubdate"])
    # XBRL 목록의 document_url 은 zip 이다 — PDF 는 전체 목록에서 같은 날 결산단신 줄을 짝짓는다(11/02).
    # 미국 기준 회사(도요타·고마쓰)는 zip 에 첨부가 없고 PDF 번호도 zip 과 달라, 2018~2022 지역 표를 통째로 못 읽었다.
    try:
        with _YANO:
            wait = 0.4 - (time.time() - _yano_t[0])
            if wait > 0:
                time.sleep(wait)
            _yano_t[0] = time.time()
        a = json.loads(get(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{code}.json?limit=600",
                           binary=False, timeout=30) or "{}")
        pdfs = {}
        for it in (x.get("Tdnet", x) for x in (a.get("items") or [])):
            du = it.get("document_url") or ""
            if du.lower().endswith(".pdf") and F.TANSHIN.search(it.get("title") or "") \
                    and not F.NOT_TANSHIN.search(it.get("title") or ""):
                pdfs.setdefault((it.get("pubdate") or "")[:10], du.rsplit("/", 1)[-1])
        for it in out:
            it["pdf_name"] = pdfs.get(it["pubdate"][:10], "")
    except (F.Throttled, ValueError):
        pass
    return out


def one_code(code, done):
    """한 종목의 옛 결산단신 전부 -> (code, 다 받았나, [(zip 이름, 읽은 것)]). db 는 안 만진다(갈래끼리 안 부딪히게)."""
    items = listing(code)
    got, complete = [], True
    for it in items:
        fn = it["url_xbrl"].rsplit("/", 1)[-1]
        if fn in done:
            continue
        if left() < 60:
            complete = False
            break
        try:
            blob = get(f"https://www2.jpx.co.jp/disc/{code}0/{fn}", timeout=60)
        except F.Throttled as e:
            print(f"  {code} {fn} 실패: {e}")
            complete = False
            continue
        pn = it.get("pdf_name") or ""                                # 미국 기준 회사(도요타·고마쓰)는 zip 과 PDF 번호가 다르다
        if not pn.lower().endswith(".pdf"):
            pn = fn.replace("0812", "1401", 1) if fn.startswith("0812") else ""
        pdf = f"https://www2.jpx.co.jp/disc/{code}0/{pn}" if pn else None
        try:
            r = read(blob, pdf, code, it.get("title") or "", it["pubdate"]) if blob else {}
        except Exception as e:                       # noqa: BLE001 — 깨진 공시 하나가 실행을 죽이지 않게
            print(f"  {code} {fn} 읽기 실패: {e!r}"[:160])
            r = {}
        got.append((fn, r))
        time.sleep(PAUSE)
    return code, complete, got


def backfill(db, done):
    """옛 결산단신 — 시총 큰 순으로, 아직 안 거슬러 간 종목부터. **세 갈래로 동시에** 받는다
    (한 종목에 결산단신이 40건쯤이라 한 줄로는 전 종목이 사흘 걸렸다)."""
    todo = [c for c in universe() if c not in db["codes"]]
    print(f"  옛 공시: 남은 종목 {len(todo):,} · {WORKERS}갈래")
    n_codes = n_docs = hit = fails = 0
    it = iter(todo)
    with ThreadPoolExecutor(WORKERS) as ex:
        live = set()
        while True:
            while len(live) < WORKERS and left() > 120:
                c = next(it, None)
                if c is None:
                    break
                live.add(ex.submit(one_code, c, frozenset(done)))
            if not live:
                break
            fin, live = wait(live, return_when=FIRST_COMPLETED)
            for f in fin:
                try:
                    code, complete, got = f.result()
                except (F.Throttled, ValueError) as e:
                    fails += 1
                    print(f"  목록 실패: {e}")
                    if fails >= 8:
                        print("  목록이 연달아 막힌다 — 새로 넣지 않는다.")
                        it = iter(())
                    continue
                for fn, r in got:
                    done.add(fn)
                    n_docs += 1
                    hit += bool(absorb(db, code, r))
                if complete:
                    db["codes"][code] = date.today().isoformat()
                    n_codes += 1
                    if n_codes % 20 == 0:
                        db["docs"] = list(done)
                        save(db)
    print(f"  옛 공시: 종목 {n_codes:,} 끝 · 결산단신 {n_docs:,}건 · 지역/수주를 읽은 것 {hit:,}")


def targets(db):
    """수주를 다시 읽을 회사 — 목록 파일(차례 그대로: 틀린 값이 실려 있던 곳 먼저), 그다음 수주가 읽힌 적 있는 회사(시총 큰 순)."""
    try:
        first = [str(c) for c in json.loads(TXT_LIST.read_text(encoding="utf-8")).get("codes") or []]
    except (OSError, ValueError):
        first = []
        print("  ⚠ data/ord_txt_jp.json 을 못 읽었다 — 수주가 읽힌 적 있는 회사만 다시 읽는다")
    uni = universe()
    ok = set(uni)
    had = {k[3:] for k, v in db["raw"].items() if any(v.get(x) for x in ("t", "oh", "ob", "ohp", "obp"))}
    seen, out = set(), []
    for c in first + [c for c in uni if c in had]:
        if c in ok and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _long(key):
    """「시작/종료」 가 한 해치인가."""
    a, b = key.split("/")
    return (date.fromisoformat(b) - date.fromisoformat(a)).days > 290


def again_list(db):
    """다시 읽을 회사 -> [(코드, 떠보기인가)]. 수주 목록(틀린 값이 실려 있던 곳 먼저) → 분기 지역이 있는 곳 → 나머지는 넉 장만 떠본다."""
    out = [(c, False) for c in targets(db) if db["tcodes"].get(c) != TXT_VER]
    seen = {c for c, _ in out}
    todo = [c for c in universe() if db["gcodes"].get(c) != GEO2_VER and c not in seen]
    hit = set(db["ghit"])
    has = lambda c: any(not _long(k) for box in ("geo", "g", "gl") for k in (db["raw"].get("jp:" + c) or {}).get(box) or {})  # noqa: E731
    full = [c for c in todo if c in hit or has(c)]
    return out + [(c, False) for c in full] + [(c, True) for c in todo if c not in set(full)]


def few(items):
    """떠볼 넉 장 — 최근 분기 · 최근 연간 · 2022년 11월 무렵 · 2019년 11월 무렵(본문이 PDF 에만 있던 때 둘)."""
    qs = [it for it in items if re.search(r"四半期|中間", it.get("title") or "")]
    ys = [it for it in items if it not in qs]
    pick = qs[-1:] + ys[-1:]
    for want in ("2022-11-10", "2019-11-10"):
        near_ = lambda it: abs((date.fromisoformat(it["pubdate"][:10]) - date.fromisoformat(want)).days)  # noqa: E731,B023
        pick += [it for it in sorted(qs, key=near_)[:1] if near_(it) <= 100 and it not in pick]
    return pick


def one_code_again(code, taste=False):
    """한 종목의 옛 결산단신에서 수주·지역을 둘째 규칙으로 다시 읽는다 -> (코드, 다 받았나, 읽은 건수, {"t": …, "g": …, "gl": …}).
    첫 규칙의 칸은 안 건드린다(PDF '확인 전' 칸은 공시마다 하나씩 쌓는 것이라 같은 공시를 다시 읽으면 스스로를 확인해 버린다)."""
    got, n, miss = {}, 0, 0
    items = listing(code)
    for it in few(items) if taste else items:
        fn = it["url_xbrl"].rsplit("/", 1)[-1]
        if left() < 45:
            return code, False, n, got
        fresh = it["pubdate"][:10] >= (date.today() - timedelta(days=32)).isoformat()
        urls = [f"https://www2.jpx.co.jp/disc/{code}0/{fn}"]
        if fresh:                                                # 한 달 안의 공시는 보관소에 아직 없다
            urls.insert(0, f"https://www.release.tdnet.info/inbs/{fn}")
        blob, err = None, fresh                                  # 묵은 공시가 404 면 보관소에 없는 것이다 — 다시 와도 없다
        for u in urls:
            try:
                blob = get(u, timeout=60)
            except F.Throttled as e:
                print(f"  {code} {fn} 실패: {e}")
                err = True
            if blob:
                break
        time.sleep(PAUSE)
        if not blob:
            miss += err
            continue
        pn = it.get("pdf_name") or ""
        if not pn.lower().endswith(".pdf"):
            pn = fn.replace("0812", "1401", 1) if fn.startswith("0812") else ""
        try:
            vals = F.read_summary(blob)
            spans = spans_of(vals)
            alone = not spans
            if alone:
                spans = spans_of(vals, solo=True)
            spans = fix_spans(spans, it.get("title") or "", it["pubdate"])
            if not spans:
                continue
            pdf, lines, body = None, None, has_body(blob)
            if not body or geojp.toc_only(geojp.tables(blob), geojp.text_of(blob)):
                pdf = get(f"https://www2.jpx.co.jp/disc/{code}0/{pn}", timeout=60) if pn else None
                lines = geojp.pdf_lines(pdf) if pdf else []
                time.sleep(PAUSE)
            t = orders_of(*order_src(blob, pdf, lines), spans, code, alone)
            geo = geo_again(blob, None if body else lines, spans, code) or (geo_again(blob, lines, spans, code) if body and lines else {})
        except F.Throttled as e:
            print(f"  {code} {pn} 실패: {e}")
            miss += 1
            continue
        except Exception as e:                       # noqa: BLE001 — 깨진 공시 하나가 실행을 죽이지 않게
            print(f"  {code} {fn} 다시 읽기 실패: {e!r}"[:160])
            continue
        n += 1
        for k, by in t.items():                      # 목록이 날짜 차례라 나중에 낸 공시가 이긴다
            got.setdefault("t", {}).setdefault(k, {}).update(by)
        for k, by in geo.items():
            got.setdefault(k, {}).update(by)
    return code, miss == 0, n, got


def backfill_again(db):
    """옛 결산단신을 둘째 규칙(수주·지역)으로 다시 읽는다. 다 읽은 회사만 갈아 끼운다 — 읽다 만 것은 다음 실행에서 처음부터.
    받지 못한 공시가 있으면 두 번 더 해 보고, 그래도 안 되면 읽은 만큼 쓴다."""
    if not shutil.which("pdftotext"):                            # 2023년까지의 본문은 PDF 에만 있다 — 없이 돌리면 '수주 없음' 으로 굳는다
        print("  ⚠ poppler(pdftotext)가 없다 — 옛 결산단신 다시 읽기를 건너뛴다")
        return
    todo = again_list(db)
    print(f"  다시 읽을 회사 {sum(not t for _, t in todo):,} · 지역을 떠볼 회사 {sum(t for _, t in todo):,}")
    if not todo or left() < 150:
        return
    n_full = n_taste = n_docs = hit_t = hit_g = fails = 0
    it = iter(todo)
    with ThreadPoolExecutor(WORKERS) as ex:
        live = {}
        while True:
            while len(live) < WORKERS and left() > 150:
                c = next(it, None)
                if c is None:
                    break
                live[ex.submit(one_code_again, *c)] = c
            if not live:
                break
            fin, _ = wait(live, return_when=FIRST_COMPLETED)
            for f in fin:
                c, taste = live.pop(f)
                try:
                    code, complete, n, got = f.result()
                except (F.Throttled, ValueError) as e:
                    fails += 1
                    print(f"  {c} 목록 실패: {e}")
                    if fails >= 8:
                        print("  목록이 연달아 막힌다 — 새로 넣지 않는다.")
                        it = iter(())
                    continue
                n_docs += n
                if not complete and left() >= 45:                # 시간이 아니라 못 받은 공시 때문
                    db["ttry"][code] = db["ttry"].get(code, 0) + 1
                    complete = n > 0 and db["ttry"][code] >= 3
                if not complete:
                    continue
                db["ttry"].pop(code, None)
                slot = db["raw"].get("jp:" + code) or {}
                for k in ("g", "gl"):                            # 첫 규칙이 이미 읽은 기간은 안 담는다
                    got[k] = {sp: row for sp, row in got.get(k, {}).items() if sp not in (slot.get("geo") or {})}
                if taste:
                    n_taste += 1
                    if any(not _long(sp) for k in ("g", "gl") for sp in got[k]):
                        db["ghit"] = sorted(set(db["ghit"]) | {code})        # 다음 차례에 옛 공시를 다 읽는다
                    else:
                        db["gcodes"][code] = GEO2_VER
                    if got.get("t"):                             # 목록에 없던 회사가 수주를 적는다 — 저절로 대상이 된다
                        absorb(db, code, {"t": got["t"]})
                else:
                    n_full += 1
                    for k in ("t", "g", "gl"):
                        if got.get(k):
                            slot[k] = got[k]
                        else:
                            slot.pop(k, None)
                    if slot:
                        db["raw"]["jp:" + code] = slot
                    else:
                        db["raw"].pop("jp:" + code, None)
                    hit_t += bool(got.get("t"))
                    hit_g += bool(got.get("g") or got.get("gl"))
                    db["tcodes"][code] = TXT_VER
                    db["gcodes"][code] = GEO2_VER
                    db["ghit"] = [x for x in db["ghit"] if x != code]
                if (n_full + n_taste) % 20 == 0:
                    save(db)
    print(f"  다시 읽기: 회사 {n_full:,} 끝(수주 {hit_t:,} · 지역이 는 곳 {hit_g:,}) · 떠본 회사 {n_taste:,}(걸린 곳 {len(db['ghit']):,}) · "
          f"결산단신 {n_docs:,}건")


def probe_txt(code):
    """한 종목의 결산단신을 늦은 것부터 훑어 수주를 읽은 값·근거를 찍는다. 저장하지 않는다."""
    f = lambda v: None if v is None else round(v / 1e6, 1)                                        # noqa: E731
    for it in reversed(listing(code)):
        fn = it["url_xbrl"].rsplit("/", 1)[-1]
        blob = get(f"https://www2.jpx.co.jp/disc/{code}0/{fn}", timeout=60) or get(f"https://www.release.tdnet.info/inbs/{fn}")
        if not blob:
            print(it["pubdate"][:10], fn, "못 받음")
            continue
        vals = F.read_summary(blob)
        spans = spans_of(vals)
        alone = not spans
        spans = fix_spans(spans or spans_of(vals, solo=True), it.get("title") or "", it["pubdate"])
        pdf = None
        if it.get("pdf_name") and not has_body(blob):
            pdf = get(f"https://www2.jpx.co.jp/disc/{code}0/{it['pdf_name']}", timeout=60)
        tr = []
        if spans:
            orders_of(*order_src(blob, pdf), spans, code, alone, tr)
        got = tr[2] if tr else {}
        print(it["pubdate"][:10], it["title"][:30], "비연결" if alone else "", "PDF" if pdf else "",
              {k: (f(g["cur"]), f(g["prev"]), f(g["open"]), g["ev"]) for k, g in got.items()})
        for r in (tr[1] if tr else [])[:4]:
            print("      글", r["kind"], f(r["v"]), "개별" if r.get("solo") else "", "석달" if r["q"] else "", r["src"][:90])


def probe(code):
    j = json.loads(get(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{code}.json?limit=300&hasXBRL=1",
                       binary=False) or "{}")
    items = [it.get("Tdnet", it) for it in (j.get("items") or [])]
    items = [it for it in items if F.TANSHIN.search(it.get("title") or "")
             and not F.NOT_TANSHIN.search(it.get("title") or "") and it.get("url_xbrl")][:6]
    for it in items:
        fn = it["url_xbrl"].rsplit("/", 1)[-1]
        blob = get(f"https://www2.jpx.co.jp/disc/{code}0/{fn}")
        print(it["pubdate"][:10], it["title"][:40])
        print("   ", json.dumps(read(blob) if blob else "없음", ensure_ascii=False)[:600])


def main():
    if "--probe" in sys.argv:
        probe(sys.argv[sys.argv.index("--probe") + 1])
        return
    if "--txt" in sys.argv:
        probe_txt(sys.argv[sys.argv.index("--txt") + 1])
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    db = load()
    done = set(db["docs"])
    recent(db, done)
    backfill(db, done)
    db["docs"] = list(done)
    save(db)
    backfill_again(db)
    save(db)
    raw = db["raw"]
    print(f"  지역 {sum(1 for v in raw.values() if v.get('geo') or v.get('g') or v.get('gl')):,}종목 · "
          f"수주 {sum(1 for v in raw.values() if v.get('t') or v.get('oh') or v.get('ob')):,}종목 · "
          f"옛 공시를 다 받은 종목 {len(db['codes']):,} · 수주를 다시 읽은 종목 {len(db['tcodes']):,}")


if __name__ == "__main__":
    main()
