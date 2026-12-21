# -*- coding: utf-8 -*-
"""**홍콩 회사 사업부를 2018년까지 거꾸로 채운다** — 홍콩거래소 옛 실적 공고를 AI 가 읽는다(회원님 12/17:
"우시앱텍, 우시바이오 뭐 이런 애들도 다 했어?" — 진스크립트처럼 1H18 부터).

ai_seg_hand.py 는 손값 '뒤'(새 기간)를 잇고, 이 파일은 손값 '앞'(옛 기간)과 손값이 아예 없는 회사를 채운다.
결과는 같은 data/seg_hand_ai.json 에 — 주인 워크플로도 같은 seg_hand_ai.yml 하나다.

**한 기간을 두 번 읽어 맞을 때만 싣는다.**
  기간 P 는 P 의 공고(이번 칸)와 P+1년 공고(전년 칸)에 두 번 실린다. 두 번 읽은 값이 줄마다 0.5% 안이면 싣는다.
  가장 최근 기간처럼 다음 해 공고가 아직 없으면, 그 공고의 전년 칸이 이미 실린 전년 값과 0.5% 안일 때만 싣는다.
  줄 합이 그 공고의 총매출과 3% 안이 아니면(빠진 줄·남는 줄) 버린다. 본문의 반올림 숫자도 버린다.
  공고는 '연초부터 누적'(1분기 3·반기 6·3분기 9·연간 12개월)으로 읽고, 분기·반기는 빼기로 만든다(2H = 연간 − 반기).

    python ai_seg_back.py hk:02359 hk:02269        # 이 회사들
    python ai_seg_back.py --list hk:02359          # 읽을 공고 목록만(AI 안 부름)
"""
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import date, datetime, timezone
from pathlib import Path

import ai_seg
import ai_seg_hand as H
import scrape_hk as hk

HERE = Path(__file__).parent
OUT = H.OUT
SECS = int(os.environ.get("SEGBACK_SECS", "1500"))
MAX_CALLS = int(os.environ.get("SEGBACK_MAX", "60"))
FROM = os.environ.get("SEGBACK_FROM", "20170601")       # 1H18 을 두 번 읽으려면 2018 공고부터면 되지만, 2017 연간의 전년 칸도 쓴다
# 바이오 밸류체인 홍콩 종목(12/17) — 우시 삼형제·크리스탈파이·CRO 동료들
DEFAULT = ["hk:02359", "hk:02269", "hk:02268", "hk:02228", "hk:03759", "hk:03347", "hk:06821", "hk:06127"]
NOT_RES = re.compile(r"poll|general\s+meeting|presentation|convening|holding of|estimat|voluntary|profit\s+warning|"
                     r"positive\s+profit|clarification|supplement|delay|postpone|date of board|board meeting|"
                     r"inside information|environmental|esg|sustainab|dividend only", re.I)
WANT = re.compile(r"results|quarterly report|interim report|annual report", re.I)


# 홍콩·본토 동시 상장 — 홍콩 상장 전 숫자는 본토 정기보고서(쥐차오 cninfo)에만 있다(12/17 회원님 "본토 공시로라도")
A_SHARE = {"hk:02359": "603259", "hk:03759": "300759", "hk:03347": "300347", "hk:06821": "002821", "hk:06127": "603127"}
# A+H 전부(data/ah_pairs.json — scrape_fin_cn_a.py 가 갱신, 211곳). 홍콩 공고에 없는 기간(홍콩 상장 전)을 본토 반기·연간 보고서로(12/21 회원님
# "중국에 상장돼 있으니 거기에도 breakdown 이 있을 텐데 다 체크 중이지?"). 본토 1·3분기 보고서엔 사업부 표가 없다(우시앱텍 2019 3Q 확인).
try:
    A_SHARE.update(json.loads((HERE / "data" / "ah_pairs.json").read_text(encoding="utf-8")).get("pairs") or {})
except (OSError, ValueError):
    pass
# 사업부 그림이 아예 없거나 2019년 뒤부터인 A+H 회사(금융 빼고 시총 100억 달러↑, 큰 순 — 12/21 index 기준). 이미 읽은 공고는 건너뛴다.
AH_QUEUE = ["hk:00941", "hk:03750", "hk:00883", "hk:01088", "hk:00300", "hk:02899", "hk:03308", "hk:01211", "hk:00981",
            "hk:00728", "hk:02475", "hk:01276", "hk:03993", "hk:02714", "hk:06809", "hk:06690", "hk:03986", "hk:02338",
            "hk:03288", "hk:01816", "hk:02384", "hk:01347", "hk:03606", "hk:01898", "hk:06031", "hk:06869", "hk:01171",
            "hk:06951", "hk:02476", "hk:02600", "hk:02050", "hk:00763", "hk:00902", "hk:00914", "hk:01880", "hk:03296",
            "hk:01138", "hk:00501"]
CN = "http://www.cninfo.com.cn"


def _cn_post(path, data):
    req = urllib.request.Request(CN + path, data=urllib.parse.urlencode(data).encode(), headers={
        "User-Agent": hk.UA, "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Accept": "application/json, text/javascript, */*; q=0.01", "X-Requested-With": "XMLHttpRequest",
        "Referer": CN + "/new/disclosure"})
    for w in (0, 5, 20):
        time.sleep(w)
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            err = e
    raise RuntimeError(f"cninfo {path}: {err}")


def cn_listing(acode):
    """본토 정기보고서(연간·반기) — [(종료일, 누적 개월, 제목, 주소, 공고일)]. 요약본·영문판·취소된 것은 뺀다."""
    j = _cn_post("/new/information/topSearch/query", {"keyWord": acode, "maxNum": 10})
    org = next((x.get("orgId") for x in j or [] if x.get("code") == acode), None)
    if not org:
        raise RuntimeError(f"{acode} orgId 못 찾음")
    col = "szse" if acode[0] in "03" else "sse"
    out = {}
    for page in range(1, 6):
        j = _cn_post("/new/hisAnnouncement/query", {
            "pageNum": page, "pageSize": 30, "column": col, "tabName": "fulltext", "plate": "",
            "stock": f"{acode},{org}", "searchkey": "", "secid": "", "category": "category_ndbg_szsh;category_bndbg_szsh;",
            "trade": "", "seDate": f"{FROM[:4]}-{FROM[4:6]}-{FROM[6:]}~{date.today().isoformat()}",
            "sortName": "", "sortType": "", "isHLtitle": "true"})
        rows = j.get("announcements") or []
        for r in rows:
            t = re.sub(r"<[^>]+>", "", r.get("announcementTitle") or "")
            if re.search(r"摘要|英文|取消|更正前|已取消", t):
                continue
            m = re.search(r"(20\d\d)\s*年(半年度|年度)报告", t)
            if not m:
                continue
            y, L = int(m.group(1)), (6 if m.group(2) == "半年度" else 12)
            end = date(y, L, 30 if L == 6 else 31)
            d = time.strftime("%Y-%m-%d", time.gmtime((r.get("announcementTime") or 0) / 1000))
            u = "http://static.cninfo.com.cn/" + (r.get("adjunctUrl") or "")
            k = (end, L)
            if k not in out or "修订" in t:            # 고친 판이 있으면 그것
                out[k] = (end, L, "본토 " + t, u, d)
        if not j.get("hasMore"):
            break
    return sorted(out.values(), key=lambda x: (x[0], x[1]), reverse=True)


PROSPECTUS = re.compile(r"global\s+offering|prospectus|listing\s+document", re.I)


def stock_id(code):
    t = hk.get("https://www1.hkexnews.hk/search/prefix.do?" + urllib.parse.urlencode(
        {"callback": "callback", "lang": "EN", "type": "A", "name": code, "market": "SEHK", "_": int(time.time() * 1000)}))
    m = re.search(r"\((\{.*\})\)", t, re.S)
    for s in (json.loads(m.group(1)).get("stockInfo") or []) if m else []:
        if str(s.get("code")).zfill(5) == code:
            return s.get("stockId"), s.get("name")
    return None, None


def listing(code):
    """그 회사의 실적 공고(연초 누적 기간이 제목에서 읽히는 것) — [(종료일, 누적 개월, 제목, 주소, 공고일)] 최신부터."""
    sid, name = stock_id(code)
    if not sid:
        raise RuntimeError(f"{code} stockId 못 찾음")
    url = hk.SEARCH + "?" + urllib.parse.urlencode({
        "sortDir": 0, "sortByOptions": "DateTime", "category": 0, "market": "SEHK", "stockId": sid, "documentType": -1,
        "fromDate": FROM, "toDate": date.today().strftime("%Y%m%d"), "title": "", "searchType": 1,
        "t1code": -2, "t2Gcode": -2, "t2code": -2, "rowRange": 3000, "lang": "EN"})
    raw, _ = hk.unwrap(hk.get(url))
    got = {}
    for r in raw:
        title = re.sub(r"\s+", " ", __import__("html").unescape(r.get("TITLE") or "")).strip()
        link = r.get("FILE_LINK") or ""
        if link.lower().endswith(".pdf") and PROSPECTUS.search(title) and not re.search(r"supplement|allotment|results of|"
                                                                                           r"stabili|over-?allotment|lapse", title, re.I):
            d, _t = hk.norm_dt(r.get("DATE_TIME", ""))
            got.setdefault(("prospectus", d), (False, d, title, "https://www1.hkexnews.hk" + link))
            continue
        if not link.lower().endswith(".pdf") or not WANT.search(title) or NOT_RES.search(title):
            continue
        end, L = ytd_period(title)
        if not end:
            continue
        d, _t = hk.norm_dt(r.get("DATE_TIME", ""))
        if not d or not (end.isoformat() < d <= H._shift(end, 6).isoformat()):
            continue
        rep = bool(re.search(r"\breport\b", title, re.I)) and not re.search(r"results", title, re.I)
        k = (end, L)
        # 실적 공고(짧다)를 보고서(길다)보다 먼저. 같은 종류면 먼저 난 것.
        cand = (rep, d, title, "https://www1.hkexnews.hk" + link)
        if k not in got or cand < got[k]:
            got[k] = cand
    rows = [(e, L, c[2], c[3], c[1]) for (e, L), c in got.items() if e != "prospectus"]
    rows = sorted(rows, key=lambda x: (x[0], x[1]), reverse=True)
    # 투자설명서(상장 서류)는 상장 전 3년치를 담는다 — 맨 뒤에(가장 옛 자료로). 큰 회사(우시앱텍 등)는 이미 본토 공시로 채우니 첫 서류 하나만
    pro = sorted((c for (e, L), c in got.items() if e == "prospectus"), key=lambda c: c[1])
    if pro:
        c = pro[0]
        rows.append((None, None, c[2], c[3], c[1]))
    return rows, name


def ytd_period(title):
    """제목 -> (종료일, 연초부터 누적 개월 3·6·9·12). 결산월 12월 회사만(바이오 홍콩 종목은 다 그렇다)."""
    t = title.lower()
    end, mm = H.title_period(title, 12)
    if re.search(r"nine[\s-]months|third\s+quarter|q3\b", t):
        L = 9
    elif re.search(r"first\s+quarter|q1\b|three[\s-]months", t) and not re.search(r"six[\s-]months", t):
        L = 3
    elif re.search(r"six[\s-]months|interim|half[\s-]?year", t):
        L = 6
    elif re.search(r"year\s+ended|annual|final|full\s+year|twelve", t):
        L = 12
    else:
        return None, None
    y = None
    if end:
        y = end.year
    else:
        ys = [int(v) for v in re.findall(r"(?<!\d)(20\d\d)(?!\d)", t)]
        y = max(ys) if ys else None
    if not y:
        return None, None
    mon = L                                         # 결산월 12월: 누적 L개월이면 L월 말
    import calendar
    return date(y, mon, calendar.monthrange(y, mon)[1]), L


PROMPT_VER = 2                                          # 12/21 본토 보고서 营业收入构成 안내를 더함
PROMPT = """You are reading a Hong Kong-listed company's results announcement / report (PDF text below, table columns separated by " | ").

Company: {name} ({code}).
Give the revenue breakdown by OPERATING SEGMENT (the segment note: "Sales to external customers" / "Revenue from external
customers"; if the company has one segment, use the business-line revenue breakdown in the MD&A, e.g. by service type) for:
  CURRENT = the cumulative period from the start of the financial year to {end} ({L} months)
  PRIOR   = the same {L}-month period one year earlier (the comparative column)
Row names: we label rows in Korean. Known names (reuse EXACTLY when the meaning is the same, even if the company renamed it slightly):
{names}
For a segment matching none of these, make a short Korean name (Korean only), e.g. "실험실 서비스".
Take numbers from the TABLE (exact figures), never rounded figures in the narrative. Convert to MILLIONS of the reporting
currency. Never estimate or compute anything that is not printed. Rows must be the parts that add up to total revenue
(no "of which" sub-lines, no inter-segment eliminations unless they are a printed line of the same table).
Mainland China (A-share) reports (12/21): use the "营业收入构成" table (分行业 / 分产品 / 分地区 rows with 合计 = total revenue);
if 分行业 has only one line, use 分产品 (by product, e.g. 动力电池系统 / 储能电池系统 / 电池材料及回收 / 其他). Never use the
"占公司营业收入10%以上" table alone, because it omits the small lines and does not add up to total revenue.
If the table prints only the CURRENT period (no comparative column — common in mainland China reports' "主营业务" tables),
give the current values and set every "prior" to null. If the document has no segment / business-line revenue table for
exactly that {L}-month cumulative period, answer {{"none": "why"}}.

Answer with ONLY a JSON object:
{{"currency": "CNY", "period_end": "YYYY-MM-DD", "months": {L}, "total_current": 0, "total_prior": 0,
  "rows": [{{"name": "...", "current": 0, "prior": 0}}]}}

DOCUMENT TEXT:
{text}"""


PROMPT_MULTI = """You are reading a Hong Kong listing document (prospectus) of {name} ({code}). Its financial information
section prints several historical periods side by side (e.g. three financial years and a recent stub period).
Give the revenue breakdown by OPERATING SEGMENT (or, for a single-segment company, the business-line revenue breakdown used
in the financial information / business section) for EVERY period printed in that table.
Row names: reuse EXACTLY these known Korean names when the meaning is the same: {names}
Otherwise make a short Korean name (Korean only). Exact table figures in MILLIONS of the reporting currency, never rounded
narrative figures, never estimates. Rows must add up to total revenue.
Answer with ONLY a JSON object:
{{"currency": "CNY", "periods": [{{"period_end": "YYYY-MM-DD", "months": 12, "total": 0, "rows": [{{"name": "...", "value": 0}}]}}]}}
If no such table, answer {{"none": "why"}}.

DOCUMENT TEXT:
{text}"""


def ask_multi(key, name, names, url):
    lines = H.fetch_text(url)
    if not lines:
        return None, "PDF 글자 없음"
    ans = ai_seg.claude(PROMPT_MULTI.format(name=name, code=key, names=json.dumps(names, ensure_ascii=False),
                                            text=H.focus(lines, 90000)))
    m = re.search(r"\{.*\}", ans or "", re.S)
    try:
        j = json.loads(m.group(0)) if m else {}
    except ValueError:
        return None, "JSON 깨짐"
    if not j or j.get("none"):
        return None, f"표 없음: {str(j.get('none'))[:70]}"
    out = []
    per = {}
    for p in j.get("periods") or []:
        try:
            e = date.fromisoformat(str(p.get("period_end"))[:10])
        except ValueError:
            continue
        L = int(p.get("months") or 0)
        if L not in (3, 6, 9, 12):
            continue
        v = {(r.get("name") or "").strip(): H._num(r.get("value")) for r in p.get("rows") or []}
        v.pop("", None)
        tot = H._num(p.get("total"))
        sm = sum(x for x in v.values() if x)
        if len([x for x in v.values() if x]) < 2 or (tot and sm and abs(sm / tot - 1) > 0.03):
            continue
        per[(e, L)] = (v, tot)
    for (e, L), (v, tot) in per.items():
        pe = (H._shift(e, -12), L)
        pv, pt = per.get(pe, ({}, None))
        out.append({"end": e.isoformat(), "L": L, "cur": v, "pri": pv, "tc": tot, "tp": pt, "ccy": j.get("currency"),
                    "url": url, "multi": 1})
    if not out:
        return None, "쓸 기간 없음"
    return out, None


def ask_back(key, name, names, url, end, L):
    lines = H.fetch_text(url)
    if not lines:
        return None, "PDF 글자 없음"
    ans = ai_seg.claude(PROMPT.format(name=name, code=key, end=end, L=L, names=json.dumps(names, ensure_ascii=False),
                                      text=H.focus(lines)))
    m = re.search(r"\{.*\}", ans or "", re.S)
    if not m:
        return None, "JSON 없음"
    try:
        j = json.loads(m.group(0))
    except ValueError:
        return None, "JSON 깨짐"
    if j.get("none"):
        return None, f"표 없음: {str(j['none'])[:70]}"
    try:
        e2 = date.fromisoformat(str(j.get("period_end"))[:10])
    except ValueError:
        return None, "기간 못 읽음"
    if e2 != end or j.get("months") not in (L, str(L)):
        return None, f"AI 기간 {e2}/{j.get('months')} ≠ {end}/{L}"
    cur = {(r.get("name") or "").strip(): H._num(r.get("current")) for r in j.get("rows") or []}
    pri = {(r.get("name") or "").strip(): H._num(r.get("prior")) for r in j.get("rows") or []}
    cur.pop("", None), pri.pop("", None)
    tc, tp = H._num(j.get("total_current")), H._num(j.get("total_prior"))
    if len([v for v in cur.values() if v]) < 2:
        return None, "줄이 둘 미만"
    for vals, tot, lab in ((cur, tc, "이번"), (pri, tp, "전년")):
        s = sum(v for v in vals.values() if v)
        if not s:
            continue                                   # 전년 칸이 없는 표(본토 보고서) — 이번 칸만. 다음 해 공고 전년 칸으로 검산된다
        if tot and s and abs(s / tot - 1) > 0.03:
            return None, f"{lab} 줄 합 {s:,.0f} ≠ 총매출 {tot:,.0f}"
    big = [v for v in cur.values() if v and abs(v) >= 1000]
    if len(big) >= 2 and all(abs(v - round(v, -2)) < 1e-6 for v in big):
        return None, "반올림한 숫자를 읽음"
    return {"end": end.isoformat(), "L": L, "cur": cur, "pri": pri, "tc": tc, "tp": tp,
            "ccy": j.get("currency"), "url": url}, None


def _agree(a, b, tol=0.005):
    """두 번 읽은 값이 맞나 — 총합 5% 넘는 줄은 모두 tol 안, 이름도 같은 줄끼리. 큰 줄 이름이 한쪽에만 있으면 안 맞음."""
    sa = sum(v for v in a.values() if v) or 1
    sb = sum(v for v in b.values() if v) or 1
    if abs(sa / sb - 1) > tol:
        return False
    for n in set(a) | set(b):
        va, vb = a.get(n), b.get(n)
        if max(abs(va or 0), abs(vb or 0)) <= 0.05 * sa:
            continue
        if va is None or vb is None or abs(va - vb) > tol * max(abs(va), abs(vb)):
            return False
    return True


def _agree_basis(a, b, tol=0.005):
    """회사가 옛 숫자를 다시 쓴 경우(우시앱텍 2025: 매각 사업을 '중단 사업'으로 뺌) — 두 번 읽은 값의 이름이 다르다.
    그럴 땐 **두 쪽에 다 있는 줄만** 견준다: 그 줄들이 양쪽 합의 절반 이상이고, 줄마다 tol 안이면 같은 표를 맞게 읽은 것.
    (각 읽기의 줄 합 = 그 공고 총매출 3% 안은 ask_back 이 이미 봤다.)"""
    com = [n for n in set(a) & set(b) if a.get(n) and b.get(n)]
    same = [n for n in com if abs(a[n] - b[n]) <= tol * max(abs(a[n]), abs(b[n]))]
    sa = sum(v for v in a.values() if v) or 1
    sb = sum(v for v in b.values() if v) or 1
    # 맞는 줄이 양쪽 합의 절반 이상이면 같은 표·같은 칸을 읽은 것(다시 쓴 줄 — 우시앱텍 테스트 사업부의 임상 매각분 — 은 다를 수 있다)
    cov_a, cov_b = sum(a[n] for n in same), sum(b[n] for n in same)
    # 줄을 합치거나 쪼갠 개편(아심켐 2025: 상업화+임상 CDMO → 소분자 CDMO)은 '한쪽에만 있는 줄들의 합'끼리 맞으면 같은 돈
    oa = sum(v for n, v in a.items() if v and n not in b)
    ob = sum(v for n, v in b.items() if v and n not in a)
    if oa and ob and abs(oa - ob) <= tol * max(oa, ob) and any(a[n] > 0.05 * sa for n in same):
        cov_a, cov_b = cov_a + oa, cov_b + ob
    if cov_a >= 0.5 * sa and cov_b >= 0.5 * sb:
        return True
    # 큰 줄(5%+) 둘 이상이 0.5% 안으로 딱 맞으면 같은 표를 맞게 읽은 것(파마론 2023: 실험실·바이오 줄만 다시 씀)
    return len([n for n in same if a[n] > 0.05 * sa]) >= 2


def _restated(a, b, tol=0.005):
    """회사가 그 기간 숫자를 다시 썼을 때 — 총합이 0.5% 안이고 큰 줄(5%+) 하나 이상이 딱 맞으면 같은 기간·같은 칸을 읽은 것."""
    sa = sum(v for v in a.values() if v) or 1
    sb = sum(v for v in b.values() if v) or 1
    if abs(sa / sb - 1) > tol:
        return False
    return any(a.get(n) and b.get(n) and a[n] > 0.05 * sa and abs(a[n] - b[n]) <= tol * max(a[n], b[n]) for n in set(a) & set(b))


def _same(a, b):
    return _agree(a, b) or _agree_basis(a, b) or _restated(a, b)


def _norm(n):
    return re.sub(r"[\s·・]", "", ko_name(n))


def canon(reads):
    """같은 부문이 읽을 때마다 조금 다른 이름(실험실서비스(Laboratory services) / 실험실 서비스)으로 온다 — 하나로 묶는다.
    ① 띄어쓰기·영어 괄호를 뗀 이름이 같으면 같은 줄. ② 같은 기간을 두 번 읽었는데 이름만 다르고 값이 0.5% 안으로 딱 맞는
    줄이 한 쌍뿐이면 같은 줄(CMC 서비스 = CMC(저분자 CDMO)서비스). 새 공고 쪽 이름으로 통일한다."""
    rs = sorted(reads, key=lambda r: r["end"], reverse=True)
    alias = {}

    def name(n):
        k = _norm(n)
        return alias.setdefault(k, n)

    for r in rs:
        for part in ("cur", "pri"):
            r[part] = {name(n): v for n, v in r[part].items()}
    by_pri = {}
    for r in rs:
        if r.get("multi"):
            continue
        by_pri[(H._shift(date.fromisoformat(r["end"]), -12).isoformat(), r["L"])] = r
    for r in rs:                                     # 새 공고(전년 칸)의 이름 ← 옛 공고(이번 칸)의 이름
        nxt = by_pri.get((r["end"], r["L"]))
        if not nxt:
            continue
        a, b = r["cur"], nxt["pri"]
        oa = [n for n in a if n not in b and a[n]]
        ob = [n for n in b if n not in a and b[n]]
        for n in oa:
            hit = [m for m in ob if abs(a[n] - b[m]) <= 0.005 * max(abs(a[n]), abs(b[m]))]
            if len(hit) == 1:
                alias[_norm(n)] = hit[0]
    for r in rs:                                     # 붙인 별칭으로 다시
        for part in ("cur", "pri"):
            r[part] = {alias.get(_norm(n), n): v for n, v in r[part].items()}
    return rs


def accept(reads):
    """읽은 것들 -> {(종료일, 누적 개월): 값}. 아래 둘 중 하나면 싣는다.
    ① 그 기간을 두 번 읽은 값(그 해 공고 이번 칸 · 다음 해 공고 전년 칸)이 맞음
    ② 그 공고의 전년 칸이 이미 실린 1년 전 값과 맞음 — 같은 표·같은 칸 방향을 맞게 읽었다는 뜻(최신 기간, 다시 쓴 해)
    '맞음' = 줄마다 0.5% 안 · 다시 쓴 해는 맞는 줄이 절반 이상 / 큰 줄 둘 이상 딱 맞음 / 총합 같고 큰 줄 하나 딱 맞음."""
    # 같은 기간을 정기 공고와 투자설명서가 둘 다 담으면 정기 공고 쪽을 '이번 칸'으로
    by_cur = {}
    for r in sorted(reads, key=lambda r: bool(r.get("multi")), reverse=True):
        by_cur[(r["end"], r["L"])] = r
    by_pri = {}
    for r in reads:
        if r.get("multi"):
            continue                                   # 투자설명서의 '전년'은 같은 서류 안이라 독립된 두 번째 읽기가 아니다
        pe = H._shift(date.fromisoformat(r["end"]), -12).isoformat()
        by_pri[(pe, r["L"])] = r
    ok, why = {}, {}
    for k in sorted(by_cur):
        r = by_cur[k]
        nxt = by_pri.get(k)
        pe = (H._shift(date.fromisoformat(k[0]), -12).isoformat(), k[1])
        if (nxt and _same(r["cur"], nxt["pri"])) or (pe in ok and _same(ok[pe], r["pri"])):
            ok[k] = r["cur"]
        else:
            why[k] = "두 번 읽은 값이 다름" if nxt else "다음 해 공고 없음 + 전년 칸이 이어지지 않음"
    # ③ 전년 칸이 없는 본토 표(이번 칸만 — 칸을 헷갈릴 일이 없다)는 줄 합이 그 서류 총매출과 2% 안이면 싣는다
    #    (본토 반기·연간 '主营业务' 표는 전년 칸이 없어 ①·②로 못 잇던 것 — 타이거메드 1H18·1H19 · 파마론 2018, 12/17)
    for k in sorted(by_cur):
        r = by_cur[k]
        if k in ok or r.get("multi") or any(v for v in r["pri"].values()):
            continue
        sm = sum(v for v in r["cur"].values() if v)
        if r.get("tc") and sm and abs(sm / r["tc"] - 1) <= 0.02:
            ok[k] = r["cur"]
            why.pop(k, None)
    # 투자설명서: 그 서류의 한 기간이라도 정기 공고(다른 서류)와 맞았으면 그 서류를 믿고 나머지 기간도 싣는다(합=총매출 3% 안은 이미 봤다)
    trusted = {r["url"] for r in reads if r.get("multi") and (r["end"], r["L"]) in ok and by_cur.get((r["end"], r["L"])) is r}
    for r in reads:
        if r.get("multi"):
            k = (r["end"], r["L"])
            nxt = by_pri.get(k)
            if nxt and nxt["url"] != r["url"] and _same(r["cur"], nxt["pri"]):
                trusted.add(r["url"])
    for r in reads:
        k = (r["end"], r["L"])
        if r.get("multi") and r["url"] in trusted and k not in ok and by_cur.get(k) is r:
            ok[k] = r["cur"]
            why.pop(k, None)
    # 기준이 바뀐 해: 새 기준 첫해 공고의 전년 칸은 회사가 '새 기준으로 다시 쓴' 1년 전 숫자다(아심켐 2025: 상업화·임상 CDMO
    # → 소분자 CDMO). 옛 기준 값과 총합이 같고 큰 줄 하나가 딱 맞으면(_restated) 그 1년 전 칸을 새 기준 값으로 바꿔 끼운다 —
    # 그래야 새 기준 줄이 한 해 더 길어진다. 바꾸는 건 새 기준 이름이 옛 값에 거의 없을 때만.
    cands = {}
    for k in sorted(ok, reverse=True):
        r = by_cur.get(k)
        if not r:
            continue
        pe = (H._shift(date.fromisoformat(k[0]), -12).isoformat(), k[1])
        old, new = ok.get(pe), r["pri"]
        if not old or set(old) == set(new):
            continue
        tot = sum(v for v in new.values() if v) or 1
        so = sum(v for v in old.values() if v) or 1
        disjoint = not (_bigset(old) & _bigset(new))
        if sum(v for n, v in new.items() if v and n in old) < 0.5 * tot and (
                _restated(old, new) or (disjoint and abs(so / tot - 1) <= 0.005)):
            # 이름이 하나도 안 겹치는 개편(우시앱텍 2021: 지역별 실험실 → 화학·테스트·생물학)은 총합이 같으면 회사가 다시 쓴 숫자로
            cands[pe] = {n: v for n, v in new.items() if v is not None}
    # 한 해 안의 누적(반기·연간)을 다 바꿀 수 있을 때만 바꾼다 — 반만 바꾸면 '새 기준 연간 − 옛 기준 반기'가 돼 하반기가 빈다(타이거메드 2019)
    for y in {k[0][:4] for k in cands}:
        yk = [k for k in ok if k[0][:4] == y]
        newn = {n for k in yk if k in cands for n in cands[k]}
        if all(k in cands or _bigset(ok[k]) <= newn for k in yk):
            for k in yk:
                if k in cands:
                    ok[k] = cands[k]
    # 다시 쓴 1년 전 누적(다음 해 공고 전년 칸) — 같은 해 안에서 기준이 바뀐 회사(우시앱텍: 3분기 보고서는 옛 기준, 연간은 매각
    # 사업을 뺀 새 기준)의 4분기를 '새 기준 연간 − 새 기준 9개월'로 빼려고 둔다. 이미 실린 값과 맞는(_same) 것만.
    alt = {}
    for r in reads:
        pe = (H._shift(date.fromisoformat(r["end"]), -12).isoformat(), r["L"])
        if pe in ok and ok[pe] != r["pri"] and _same(ok[pe], r["pri"]):
            alt[pe] = {n: v for n, v in r["pri"].items() if v is not None}
    accept.alt = alt
    return ok, why


def _bigset(v, th=0.01):
    t = sum(x for x in v.values() if x) or 1
    return {n for n, x in v.items() if x and x > th * t}


def derive(ok, cad, alt=None):
    """누적 -> 분기(cad 3) 또는 반기(cad 6). 빼기는 같은 해 두 누적이 다 있을 때만."""
    out = {}
    steps = [3, 6, 9, 12] if cad == 3 else [6, 12]
    years = sorted({k[0][:4] for k in ok})
    for y in years:
        prev = None
        for L in steps:
            e = H._shift(date(int(y), 1, 31), L - 1).isoformat()
            cur = ok.get((e, L))
            if cur is None:
                prev = None
                continue
            if L == steps[0]:
                v = {n: x for n, x in cur.items() if x is not None}
            elif prev is None:
                continue
            else:
                if _bigset(cur) != _bigset(prev):          # 두 누적의 기준이 다르면 빼지 않는다(섞인 4분기를 만들지 않게)
                    pk = (H._shift(date(int(y), 1, 31), steps[steps.index(L) - 1] - 1).isoformat(), steps[steps.index(L) - 1])
                    a2 = (alt or {}).get(pk)
                    if a2 and _bigset(a2) == _bigset(cur):
                        prev = a2
                    else:
                        prev = cur
                        continue
                tot = sum(x for x in cur.values() if x) or 1
                v, bad = {}, False
                for n, x in cur.items():
                    if x is None:
                        continue
                    p = prev.get(n)
                    if p is None:
                        if x > 0.05 * tot:
                            bad = True            # 큰 줄이 앞 누적에 없다 — 이름이 어긋났을 수 있다. 연간을 반기로 앉히지 않는다
                            break
                        p = 0.0
                    d = x - p
                    if d < 0 and abs(d) > 0.01 * tot:
                        bad = True
                        break
                    v[n] = max(d, 0.0)
                if bad:
                    prev = cur
                    continue
            out[(e, cad)] = {n: round(x, 3) for n, x in v.items()}
            prev = cur
    return out


def same_basis(got, per, cad):
    """뒤 기간과 같은 기준으로 이어지는 옛 기간만 남긴다(12/17 우시바이오: 손값은 'CRDMO/상품', 옛 공고는 '임상 단계별'이라
    이름이 하나도 안 겹친다 — 섞으면 그림이 엉킨다). 최신부터 거꾸로 가며, 큰 줄(5%+) 값의 절반 이상이 바로 뒤 기간의 이름과
    겹쳐야 잇는다. 한 번 끊기면 그 앞은 버린다."""
    # 12/17 회원님 "1H18 부터 채우라니까" — 기준이 바뀌어도 버리지 않는다. 화면이 바뀐 자리에 점선을 긋는다(build.py marks).
    return {k: v for k, v in got.items() if k not in per}


def ko_name(n):
    """AI 가 지은 '실험실서비스(Laboratory services)' → '실험실서비스'. 끝의 영어 괄호만 뗀다(한글이 남을 때만)."""
    n = n.strip()
    if n.endswith(")"):
        d = 0
        for i in range(len(n) - 1, -1, -1):
            d += {")": 1, "(": -1}.get(n[i], 0)
            if d == 0:
                head, tail = n[:i].strip(), n[i + 1:-1]
                if head and re.search(r"[가-힣]", head) and not re.search(r"[가-힣]", tail):
                    return head
                break
    return n


def run(keys, list_only=False):
    store = H._read(OUT, {}) or {}
    store.setdefault("v", 1)
    stocks = store.setdefault("stocks", {})
    back = store.setdefault("back", {})
    t0, calls = time.time(), 0
    hand = {k: (rec, names, per) for k, rec, names, per in H.hand_recs(set(keys))}
    for key in keys:
        code = key.split(":")[1]
        try:
            rows, hname = listing(code)
        except Exception as e:
            print(f"  {key} 공고 목록 못 받음: {e}")
            continue
        if key in A_SHARE and not list_only or (list_only and key in A_SHARE):
            try:
                have_k = {(e, L) for e, L, *_ in rows if e}
                cn = [r_ for r_ in cn_listing(A_SHARE[key]) if (r_[0], r_[1]) not in have_k]
                rows = [r_ for r_ in rows if r_[0]] + cn + [r_ for r_ in rows if not r_[0]]
                print(f"  {key} 본토 정기보고서 {len(cn)}건 더함")
            except Exception as e:
                print(f"  {key} 본토 공시 목록 못 받음: {e}")
        b = back.setdefault(key, {"names": [], "reads": {}, "tried": {}})
        if b.get("pv", 1) < PROMPT_VER:                # 프롬프트를 고치면 못 읽은 공고를 한 번 더 읽힌다
            b["tried"], b["pv"] = {}, PROMPT_VER
        rec, hnames, per = hand.get(key, ({}, [], {}))
        # '손값' = 손값 파일 + 앞으로 이은 AI 기간. 앞서 이 파일이 만든 옛 기간·이름은 빼고 다시 계산한다(매번 같은 결과)
        fwd = [r for r in (stocks.get(key) or {}).get("periods") or [] if not r.get("back")]
        hseg = rec.get("seg") or {}
        hnames = list(hseg.get("names") or [])
        per = {(r["end"], r.get("months")): r.get("v") or {} for r in (hseg.get("periods") or []) + fwd}
        for r in fwd:
            hnames += [n for n in r.get("v") or {} if n not in hnames]
        cad = H.cadence(per)[0] if per else 6
        b["cad"] = cad
        name = rec.get("name") or hname or key
        names = list(dict.fromkeys(hnames + b["names"]))
        print(f"{key} {name}: 공고 {len(rows)}건 · 칸 {cad}개월 · 손값 {len(per)}칸")
        if list_only:
            for e, L, t, u, d in rows:
                print(f"   {e} {L}개월 {d} {t[:80]}")
            continue
        for e, L, t, u, d in rows:                     # 최신부터 — 이름이 새 공고에서 옛 공고로 이어지게
            if u in b["reads"] or b["tried"].get(u, 0) >= 2:
                continue
            if e is None:                              # 투자설명서 — 상장 전 몇 해치를 한 번에
                if any(x.startswith(u) for x in b["reads"]) or b["tried"].get(u, 0) >= 2 or A_SHARE.get(key):
                    continue
                if time.time() - t0 > SECS or calls >= MAX_CALLS:
                    break
                calls += 1
                try:
                    got, why = ask_multi(key, name, names, u)
                except ai_seg.Limited as ex:
                    print(f"  ! 한도 — 멈춤: {str(ex)[:150]}")
                    calls = MAX_CALLS
                    break
                except Exception as ex:
                    got, why = None, f"오류 {type(ex).__name__}: {str(ex)[:100]}"
                print(f"   투자설명서 {t[:50]} → {why or '읽음 ' + ', '.join(sorted({g['end'] + '/' + str(g['L']) for g in got}))}")
                if got:
                    for i, g in enumerate(got):
                        b["reads"][u + f"#{i}"] = g
                        for n in g["cur"]:
                            if n not in names:
                                names.append(n)
                else:
                    b["tried"][u] = b["tried"].get(u, 0) + 1
                continue
            if e.year < 2018 and L != 12:
                continue
            if cad == 6 and L in (3, 9):
                continue                               # 반기 회사 — 분기 보고서는 안 읽는다(한도 아끼기)
            if time.time() - t0 > SECS or calls >= MAX_CALLS:
                print("  시간·횟수 다 씀 — 다음 실행이 잇는다")
                break
            calls += 1
            try:
                got, why = ask_back(key, name, names, u, e, L)
            except ai_seg.Limited as ex:
                print(f"  ! 한도 — 멈춤: {str(ex)[:150]}")
                calls = MAX_CALLS
                break
            except Exception as ex:
                got, why = None, f"오류 {type(ex).__name__}: {str(ex)[:100]}"
            print(f"   {e} {L:>2}개월 {t[:55]} → {why or '읽음 ' + ', '.join(n for n in got['cur'] if got['cur'][n])[:90]}")
            if got:
                b["reads"][u] = got
                b.setdefault("ccy", got.get("ccy"))
                for n in got["cur"]:
                    if n not in names:
                        names.append(n)
            else:
                b["tried"][u] = b["tried"].get(u, 0) + 1
        b["names"] = [n for n in names if n not in hnames]
        ok, why = accept(canon([json.loads(json.dumps(r)) for r in b["reads"].values()]))
        got = derive(ok, cad, getattr(accept, "alt", {}))
        if cad == 3:
            # 분기 회사라도 옛 해는 분기 사업부가 없다(우시앱텍 2018~21: 분기 보고서에 사업부 표 없음) — 반기로도 만들어 둔다.
            # 화면은 분기 그림 밑에 '반기 사업부' 긴 그림(1H18~)을 따로 그린다(build.py seg.h).
            q_years = {e[:4] for (e, m) in got}
            for (e, m), v in derive(ok, 6, getattr(accept, "alt", {})).items():
                if e[:4] not in q_years:
                    got[(e, 6)] = v
        b["why"] = {f"{k[0]}/{k[1]}": w for k, w in why.items()}
        lst = [r for r in (stocks.get(key) or {}).get("periods") or [] if not r.get("back")]
        hp = ((rec.get("seg") or {}).get("periods") or []) if rec.get("seg") else []
        hper = {(r["end"], r.get("months")): r.get("v") or {} for r in hp + lst}     # 손값 + 앞으로 이은 AI(옛 기간 것은 빼고)
        got = same_basis(got, hper, cad)
        have = {(r["end"], r["months"]) for r in lst} | {(r["end"], r.get("months")) for r in hp}
        n_new = 0
        hn = set(hnames)
        rn = {n: (n if n in hn else ko_name(n)) for v in got.values() for n in v}       # 손값 이름은 그대로
        # 어느 기간에도 1.5% 안 되는 자잘한 줄(기타 1·2억 위안)은 싣지 않는다 — 성장률 그림에서 수백 %로 튄다
        share = {}
        for v in got.values():
            t = sum(x for x in v.values() if x) or 1
            for n, x in v.items():
                share[n] = max(share.get(n, 0), (x or 0) / t)
        for (e, m), v in sorted(got.items()):
            if (e, m) in have:
                continue
            v = {rn[n]: x for n, x in v.items() if n in hn or share.get(n, 0) >= 0.015}
            if len([x for x in v.values() if x]) < 2:
                continue
            lst.append({"end": e, "months": m, "v": v, "src": "AI 판독(옛 공고 두 번 읽어 맞춤)", "back": 1})
            n_new += 1
        lst.sort(key=lambda r: r["end"])
        st = stocks.setdefault(key, {})
        st["periods"] = lst
        if not rec.get("seg"):                        # 손값이 없는 회사 — build 가 이걸로 새 줄을 만든다
            st["names"] = list(dict.fromkeys(n for r in sorted(lst, key=lambda r: r["end"], reverse=True) for n in r["v"]))
            st["cur"] = b.get("ccy") or "CNY"
            st["name"] = name
        print(f"  → {key}: 누적 기간 {len(ok)}개 통과 · {n_new}칸 실음 · 못 실은 기간 {len(why)}")
        if calls >= MAX_CALLS or time.time() - t0 > SECS:
            break
    if not list_only:
        store["ts"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
        OUT.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"옛 기간 채우기: {calls}번 물음 · 토큰 {ai_seg.USED}")
    return calls >= MAX_CALLS or time.time() - t0 > SECS


if __name__ == "__main__":
    a = sys.argv[1:]
    lo = "--list" in a
    keys = [x for x in a if ":" in x] or (DEFAULT + [k for k in AH_QUEUE if k not in DEFAULT])
    more = run(keys, lo)
    if os.environ.get("GITHUB_OUTPUT") and more:
        open(os.environ["GITHUB_OUTPUT"], "a").write("more=1\n")
