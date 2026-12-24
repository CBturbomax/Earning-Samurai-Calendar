# -*- coding: utf-8 -*-
"""**손으로 깐 홍콩 사업부 줄(data/seg_hand/hk_*.json)을 새 반기마다 AI 가 이어 채운다**(회원님 12/17:
"수집기가 쓰는 이름이 달라도 너가 알아서 채워넣어야지, AI 가 그걸 왜 못해").

손값은 우리가 붙인 한글 이름(「생명과학」·「프로바이오(위탁개발·생산)」)이라, 수집기(동화순 간체 이름)가 새 반기를
가져와도 이름이 안 맞아 저절로 안 붙었다. 여기서는 **새 실적 공고 PDF 를 AI 에게 통째로 읽히고 우리 이름에 맞춰
값을 받는다** — 이름이 아니라 뜻으로 짝짓는 일은 AI 가 한다.

**AI 숫자를 그대로 믿지 않는다(ai_seg.py 와 같은 잣대).**
  1. 같은 공고에 실린 **전년 같은 기간** 값을 같이 받는다. 그 합이 우리가 가진 손값 합과 1.5% 안,
     가장 큰 줄이 1% 안이어야 한다 — 열을 잘못 읽었거나 다른 표(부문 총매출·이익)를 읽었으면 여기서 걸린다.
  2. 이번 기간 '줄 합 ÷ 총매출' 비가 전년 비와 3%p 안이어야 한다(빠진 줄·남는 줄이 있으면 걸린다).
  3. 우리 실적 차트의 그 반기 총매출과 2% 안(있을 때만 — 기준이 다른 회사가 있어 없으면 건너뛴다).
  4. 연간 공고면 하반기 = 연간 − 같은 해 상반기(손값·AI 값). 상반기가 없으면 싣지 않는다.
  안 맞으면 안 싣는다. 한 번 물은 공고는 두 번까지만 다시 묻는다(`asked`).

결과: data/seg_hand_ai.json — build.py 가 손값 뒤에 같은 이름 칸으로 잇는다(손값이 늘 이긴다).

    python ai_seg_hand.py                         # 새 공고가 난 손값 회사 전부
    python ai_seg_hand.py hk:01548                # 몇 종목만
    python ai_seg_hand.py --replay hk:01548 URL   # 이미 손값이 있는 기간을 다시 읽혀 손값과 견준다(저장 안 함)
"""
import calendar
import json
import os
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

import ai_seg
import pdftext

HERE = Path(__file__).parent
OUT = HERE / "data" / "seg_hand_ai.json"
SECS = int(os.environ.get("SEGHAND_SECS", "900"))
MAX_CALLS = int(os.environ.get("SEGHAND_MAX", "30"))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
NOT_RESULTS = re.compile(r"profit\s+warning|inside\s+information|forecast|positive\s+alert|supplement|clarification|"
                         r"poll\s+results|general\s+meeting|delay|postpone|date\s+of\s+board", re.I)


def _read(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _num(x):
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, str):
        t = x.strip().replace(",", "").replace(" ", "")
        neg = t.startswith("(") and t.endswith(")")
        try:
            v = float(t.strip("()"))
        except ValueError:
            return None
        return -v if neg else v
    return None


def _shift(d, months):
    """날짜를 달 단위로 옮기고 그 달 말일로(반기 끝은 늘 월말이다)."""
    y, m = d.year, d.month + months
    while m <= 0:
        y, m = y - 1, m + 12
    while m > 12:
        y, m = y + 1, m - 12
    return date(y, m, calendar.monthrange(y, m)[1])


QWORD = {"first": 1, "second": 2, "third": 3, "fourth": 4}


def title_period(title, fy_end=12):
    """공고 제목 -> (그 공고 기간의 종료일, 개월 수 3·6·12). 못 읽으면 (None, None).
    날짜가 박혀 있으면 그대로('SIX MONTHS ENDED JUNE 30, 2025'), 없으면 연도+종류로 짐작한다('2025 Interim Results' ->
    결산월이 12월이면 2025-06-30). 짐작한 날짜는 AI 가 읽은 기간 끝과 같아야만 싣는다(judge)."""
    t = title.lower()
    if re.search(r"presentation|convening|holding of|estimated|voluntary|phase\s+\d|profit\s+warning|poll|meeting", t):
        return None, None
    mm = None
    if re.search(r"quarter|\bq[1-4]\b|three[\s-]months?", t):
        mm = 3
    elif re.search(r"six[\s-]months?|6\s+months|interim|half[\s-]?year|period ended june", t):
        mm = 6
    elif re.search(r"year\s+ended|annual|final|full\s+year|twelve[\s-]month", t):
        mm = 12
    if re.search(r"full\s+year|annual", t) and mm == 3:
        mm = 12                                   # 'FOURTH QUARTER AND FULL YEAR' — 연간 표가 기준(분기 회사는 judge 가 3개월로 다시 묻는다)
    d = None
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)\s*,?\s+(\d{4})", t)
    if m and m.group(2) in MONTHS:
        d = (int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))
    else:
        m = re.search(r"([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?\s*,?\s+(\d{4})", t)
        if m and m.group(1) in MONTHS:
            d = (int(m.group(3)), MONTHS[m.group(1)], int(m.group(2)))
    if d:
        try:
            return date(*d), mm
        except ValueError:
            return None, mm
    if not mm:
        return None, None
    yrs = [int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", t)]
    yrs += [2000 + int(y) for y in re.findall(r"20\d\d\s*/\s*(\d\d)(?!\d)", t)]
    if not yrs:
        return None, None
    y = max(yrs)
    mq = re.search(r"\b(" + "|".join(m_ for m_ in MONTHS if len(m_) > 3) + r")\s+quarter", t)
    if mm == 3 and mq:
        mon = MONTHS[mq.group(1)]
    elif mm == 3:
        q = re.search(r"\b(first|second|third|fourth)\s+quarter|\bq([1-4])\b", t)
        if not q:
            return None, None
        n = QWORD.get(q.group(1)) or int(q.group(2))
        mon = (fy_end + 3 * n - 1) % 12 + 1
        if fy_end != 12 and mon > fy_end:
            y -= 1
    elif mm == 12:
        mon = fy_end
    else:
        mon = (fy_end + 5) % 12 + 1
        if fy_end != 12 and mon > fy_end:
            y -= 1
    return date(y, mon, calendar.monthrange(y, mon)[1]), mm


def hand_recs(only=()):
    """손값 홍콩 회사 — 사업부 줄이 있는 것만. AI 가 앞서 채운 기간을 합친 모양으로 돌려준다."""
    ai = (_read(OUT, {}).get("stocks") or {})
    files = set()        # 손값 사업부가 있는 회사. 지역·수주·실적만 든 손값 파일(12/24)은 여기 안 든다 — AI 가 이은 사업부가 계속 자란다
    for p in sorted((HERE / "data" / "seg_hand").glob("hk_*.json")):
        rec = _read(p, {})
        key = rec.get("key")
        g = rec.get("seg") or {}
        if not key or not g.get("names") or not g.get("periods"):
            continue
        files.add(key)
        if only and key not in only:
            continue
        names = list(g["names"])
        per = {(r["end"], r.get("months")): dict(r.get("v") or {}) for r in g["periods"] if r.get("end")}
        for r in (ai.get(key) or {}).get("periods") or []:
            per.setdefault((r["end"], r.get("months")), dict(r.get("v") or {}))
            for n in r.get("v") or {}:
                if n not in names:
                    names.append(n)
        yield key, rec, names, per
    # 손값 파일이 없고 AI 가 옛 공고로 처음 만든 회사(ai_seg_back.py — 파마론 등)도 새 기간을 잇는다
    for key, st in ai.items():
        if key in files or not st.get("names") or not st.get("periods") or (only and key not in only):
            continue
        per = {(r["end"], r.get("months")): dict(r.get("v") or {}) for r in st["periods"]}
        yield key, {"key": key, "cur": st.get("cur"), "name": st.get("name"), "seg": {}}, list(st["names"]), per


def cadence(per):
    """손값의 한 칸 길이(3·6)와 결산월 — 반기 끝달이 {6,12} 면 12월, {3,9} 면 3월."""
    last = max(per)
    cad = last[1] or 6
    mons = {int(e[5:7]) for e, _ in per}
    fy = 12 if 12 in mons else 3 if 3 in mons else 6 if 6 in mons else None
    return cad, fy


def announcements(code):
    rows = _read(HERE / "data" / "earnings_hk.json", {}).get("rows") or []
    out = []
    for r in rows:
        if r.get("code") != code or r.get("kind") not in ("중간결산", "본결산"):
            continue
        t = r.get("fy") or ""
        if not re.search(r"results", t, re.I) or NOT_RESULTS.search(t) or not (r.get("link") or "").lower().endswith(".pdf"):
            continue
        out.append(r)
    return sorted(out, key=lambda r: (r.get("date") or "", r.get("time") or ""))


def fetch_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for wait in (0, 10, 40):
        time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            break
        except Exception as e:      # 남의 서버 — 몇 번 물러났다 다시
            err = e
    else:
        raise RuntimeError(f"PDF 못 받음: {err}")
    lines = pdftext.layout_lines(data, 80) or pdftext.extract_lines(data, 80)
    return lines


def focus(lines, limit=60000):
    """부문 표가 있을 만한 곳만 — 프롬프트를 짧게(한도를 아낀다)."""
    hit = re.compile(r"segment|external customer|revenue by|disaggregat|分部|外部客戶|外部客户|operating\s+segments|"
                     r"主营业务|主營業務|分产品|分行业|分業務|分业务|营业收入构成|收入构成", re.I)
    keep = set()
    for i, ln in enumerate(lines):
        if hit.search(ln):
            keep.update(range(max(0, i - 15), min(len(lines), i + 45)))
    picked = [lines[i] for i in sorted(keep)] if keep else lines
    txt = "\n".join(picked)
    return txt[:limit]


PROMPT = """You are reading a Hong Kong-listed company's results announcement (PDF text below, table columns separated by " | ").

Company: {name} ({code}). We keep a revenue breakdown for it in {cur}, values in MILLIONS of {cur}.
Our rows (Korean names) and what we hold for the comparable period one year earlier ("prior_ours", millions; null = we lack it):
{rows}
Notes we keep about how these rows are defined (Korean):
{note}

Task: find the operating-segment table (or the revenue-breakdown table these rows come from). For EACH of our rows give the
revenue from EXTERNAL customers ("Sales to external customers" / "Revenue from external customers"; if only segment revenue is
shown, use that) for:
  CURRENT = {want}
  PRIOR   = the comparative period printed next to it (same length, one year earlier)
Match our rows by MEANING, not spelling (our names are Korean translations; the announcement is English or Chinese).
If one of our rows has no counterpart, use null. If the announcement has a segment that is none of our rows, put it in
"unmapped" with a short Korean name ("name_ko") and its CURRENT and PRIOR values.
Convert the announcement's unit to MILLIONS of {cur}. Never estimate or compute anything that is not printed.
Take the numbers from the TABLE (exact figures, e.g. RMB'000), never the rounded figures in the narrative text ("RMB29.3 billion").
If the announcement does not print figures for exactly that period length, answer {{"none": "why"}}.
Also give the group's total revenue for CURRENT and PRIOR, the CURRENT period end date and its length in months.

Answer with ONLY a JSON object:
{{"period_end": "YYYY-MM-DD", "months": {mm}, "total_current": 0, "total_prior": 0,
  "current": {{"<our row>": 0}}, "prior": {{"<our row>": 0}},
  "unmapped": [{{"name_ko": "...", "current": 0, "prior": 0}}]}}

ANNOUNCEMENT TEXT:
{text}"""


def prior_of(per, end, mm, cad):
    """전년 같은 기간의 손값 — 연간(12개월)을 반기 손값으로 볼 땐 두 반기를 더한다."""
    pend = _shift(end, -12)
    if mm == cad:
        return per.get((pend.isoformat(), cad))
    if mm == 12 and cad == 6:
        a, b = per.get((_shift(pend, -6).isoformat(), 6)), per.get((pend.isoformat(), 6))
        if a and b:
            return {n: (a.get(n) or 0) + (b.get(n) or 0) for n in set(a) | set(b)}
    return None


def judge(key, rec, names, per, ans, t_end, mm, cad):
    """AI 답 -> (넣을 기록 목록, None) 또는 (None, 까닭). mm = 물은 기간 길이(3·6·12), cad = 손값 한 칸 길이(3·6)."""
    if ans.get("none"):
        return None, f"공고에 그 기간 없음: {str(ans['none'])[:60]}"
    try:
        end = date.fromisoformat(str(ans.get("period_end"))[:10])
    except ValueError:
        return None, "기간 못 읽음"
    if t_end and end != t_end:
        return None, f"AI 가 읽은 기간 끝 {end} ≠ 제목 {t_end}"
    if ans.get("months") not in (mm, str(mm)):
        return None, f"기간 길이 {ans.get('months')} ≠ {mm}"
    cur = {n: _num((ans.get("current") or {}).get(n)) for n in names}
    pri = {n: _num((ans.get("prior") or {}).get(n)) for n in names}
    tc, tp = _num(ans.get("total_current")), _num(ans.get("total_prior"))
    # 총매출 2% 미만 자잘한 부문(경영관리·조정)은 줄로 만들지 않는다 — 손값도 그렇게 뺀 회사가 많다
    for u in ans.get("unmapped") or []:
        if (_num(u.get("current")) or 0) > 0.02 * (tc or 0):
            nm = (u.get("name_ko") or "").strip()
            if not nm:
                return None, "이름 없는 새 부문"
            cur[nm], pri[nm] = _num(u.get("current")), _num(u.get("prior"))
    # 1) 전년 같은 기간 — 우리 손값과 맞아야 한다
    ours = prior_of(per, end, mm, cad)
    if not ours:
        return None, f"전년 같은 기간 손값 없음 ({_shift(end, -12)})"
    s_ours = sum(v for v in ours.values() if v)
    s_ai = sum(v for n, v in pri.items() if v and n in names)
    if not s_ours or not s_ai or abs(s_ai / s_ours - 1) > 0.015:
        return None, f"전년 합 안 맞음 (우리 {s_ours:,.1f} · AI {s_ai:,.1f})"
    # 줄마다도 — 전년 매출의 5% 넘는 줄은 하나하나 2% 안. 다만 우리가 손으로 한 줄을 둘로 쪼갠 것(진스크립트: 프로바이오에서
    # 일회성 라이선스를 뗌)은 공고에 한 줄로만 나온다 — AI 값이 '그 줄 + AI 가 비운 우리 줄들'의 합과 1% 안이면 한 묶음으로 본다
    # (absorb). 그 기간 값은 묶음 이름(큰 줄) 하나에 담긴다.
    absorb = {}
    none_rows = [m for m in names if pri.get(m) is None and ours.get(m)]
    for n, v in sorted(ours.items(), key=lambda x: -(x[1] or 0)):
        if not v or v <= 0.05 * s_ours or pri.get(n) is None:
            continue
        if abs(pri[n] / v - 1) <= 0.02:
            continue
        free = [m for m in none_rows if m != n and not any(m in g for g in absorb.values())]
        if free and abs(pri[n] / (v + sum(ours[m] for m in free)) - 1) <= 0.01:
            absorb[n] = free
            continue
        return None, f"전년 {n} 안 맞음 (우리 {v:,.1f} · AI {pri[n]})"
    merged = {m for g in absorb.values() for m in g}
    for n in none_rows:                  # AI 가 비운 큰 줄 — 다른 줄에 묶인 게 아니면 못 믿는다
        if ours[n] > 0.05 * s_ours and n not in merged:
            return None, f"전년 {n} 를 AI 가 못 찾음 (우리 {ours[n]:,.1f})"
    # 반올림 숫자(본문의 '293억 위안' 같은 것)를 읽어 왔으면 버린다 — 표 숫자가 아니다(12/17 징둥헬스 29300·6000)
    def _round(v):
        return v is not None and abs(v) >= 1000 and abs(v - round(v, -2)) < 1e-6
    big_c = [v for v in cur.values() if v is not None and abs(v) >= 1000]
    if len(big_c) >= 2 and all(_round(v) for v in big_c) and not all(_round(v) for v in ours.values() if v and abs(v) >= 1000):
        return None, "반올림한 숫자를 읽음(표 숫자 아님)"
    # 2) 이번 기간 줄 합 ÷ 총매출 — 전년 비와 같아야 한다(빠진 줄·남는 줄)
    s_cur = sum(v for v in cur.values() if v and v > 0)
    if tc and tp:
        r_now, r_pri = s_cur / tc, sum(v for v in pri.values() if v and v > 0) / tp
        if abs(r_now - r_pri) > 0.03:
            return None, f"줄 합/총매출 비가 다름 ({r_now:.3f} vs 전년 {r_pri:.3f})"
    # 3) 손값 칸 길이로
    src = "AI 판독: 실적 공고 외부 고객 매출"
    if mm == cad:
        v2 = {n: v for n, v in cur.items() if v is not None and v >= 0}
    else:                                # 연간 − 상반기
        h1 = per.get((_shift(end, -6).isoformat(), 6))
        if not h1:
            return None, f"같은 해 상반기 {_shift(end, -6)} 없음 — 하반기를 못 뺀다"
        s_h1 = sum(x for x in h1.values() if x) or 1
        for n, h in h1.items():          # 상반기에 큰 줄이 연간 답에 없으면 다른 줄에 섞였을 수 있다(진스크립트 라이선스)
            if h and h > 0.02 * s_h1 and cur.get(n) is None and n not in merged:
                return None, f"상반기 {n} 가 연간 답에 없음 — 다른 줄에 섞였을 수 있다"
        v2 = {}
        for n, v in cur.items():
            if v is None:
                continue
            h = h1.get(n)
            if h is not None and absorb.get(n):
                h += sum(h1.get(m) or 0 for m in absorb[n])
            if h is None:
                if any(n in r for r in per.values()):
                    continue             # 상반기 칸이 빈 줄은 하반기도 비운다(연간을 반기로 앉히지 않는다)
                h = 0.0                  # 이번에 새로 생긴 부문
            d = v - h
            if d < 0:
                if abs(d) > 0.01 * (tc or s_cur):
                    return None, f"하반기 {n} 음수 ({d:,.1f})"
                continue
            v2[n] = d
        src += " (연간 − 상반기)"
    if len([x for x in v2.values() if x]) < 2:
        return None, "값 있는 줄이 둘 미만"
    return [{"end": end.isoformat(), "months": cad, "v": {n: round(x, 3) for n, x in v2.items()}, "src": src}], None


def ask(key, rec, names, per, url, t_end, mm, cad, title):
    lines = fetch_text(url)
    if not lines:
        return None, "PDF 글자 없음"
    prior = prior_of(per, t_end, mm, cad) or {}
    rows = json.dumps([{"name": n, "prior_ours": None if prior.get(n) is None else round(prior[n], 3)} for n in names],
                      ensure_ascii=False)
    want = {3: "the THREE-MONTH quarter", 6: "the SIX-MONTH period", 12: "the full YEAR (twelve months)"}[mm] + f" ended {t_end}"
    ans = ai_seg.claude(PROMPT.format(name=rec.get("name") or title, code=key, cur=rec.get("cur") or "?", rows=rows, want=want,
                                      mm=mm, note=(rec.get("note") or "")[:2500], text=focus(lines)))
    m = re.search(r"\{.*\}", ans or "", re.S)
    if not m:
        return None, "JSON 없음"
    try:
        j = json.loads(m.group(0))
    except ValueError:
        return None, "JSON 깨짐"
    return judge(key, rec, names, per, j, t_end, mm, cad)


def todo(key, per, row):
    """이 공고를 물을까 -> (종료일, 물을 기간 길이, 손값 칸 길이) 또는 None."""
    cad, fy = cadence(per)
    last = max(e for e, _ in per)
    t_end, t_mm = title_period(row.get("fy") or "", fy or 12)
    if not t_mm:
        return None
    if cad == 3:
        # 분기 회사 — 손값 다음 분기 하나만 묻는다. 제목에 날짜가 없으면(결산월이 3월인 회사의 'FY2025/26' 등) 짐작하지 않고
        # 다음 분기 끝을 그대로 쓴다. 어느 공고든 '그 분기 3개월'만 묻고, 공고에 없으면 AI 가 none.
        nxt = _shift(date.fromisoformat(last), 3)
        if not re.search(r"\d{1,2}(?:st|nd|rd|th)?\s+[a-z]+\s*,?\s+\d{4}|[a-z]+\s+\d{1,2},?\s+\d{4}", (row.get("fy") or "").lower()):
            t_end = nxt
        if t_end != nxt:
            return None
    else:
        if t_mm == 3 or not fy:
            return None          # 반기 회사의 분기 공고 — 반기 칸에 못 앉힌다
        if not t_end or t_end.isoformat() <= last or (t_mm == 12 and (t_end.isoformat(), 6) in per):
            return None
    d = row.get("date") or ""
    if not (t_end.isoformat() < d <= _shift(t_end, 5).isoformat()):
        return None              # 공고 날짜가 기간 끝 뒤 다섯 달 안이 아니면 다른 기간 공고다
    return t_end, (3 if cad == 3 else t_mm), cad


def main():
    args = sys.argv[1:]
    replay = None
    if args[:1] == ["--replay"]:
        replay, args = (args[1], args[2]), args[3:]
    only = set(a for a in args if ":" in a)
    store = _read(OUT, {}) or {}
    store.setdefault("v", 1)
    store.setdefault("note", "손값 홍콩 회사(data/seg_hand/hk_*.json)의 새 기간을 AI 가 실적 공고에서 우리 이름으로 읽은 것 — ai_seg_hand.py. "
                              "전년 같은 기간 값이 손값과 맞고 줄 합/총매출 비가 전년과 같을 때만. build.py 가 손값 뒤에 잇는다(손값이 이긴다).")
    stocks = store.setdefault("stocks", {})
    asked = store.setdefault("asked", {})
    t0, calls, put = time.time(), 0, 0
    if replay:                   # 이미 손값이 있는 기간을 그 기간만 빼고 다시 읽혀 손값과 견준다
        key, url = replay
        for k, rec, names, per in hand_recs({key}):
            row = next((r for r in announcements(k.split(":")[1]) if r.get("link") == url), {"fy": ""})
            cad, fy = cadence(per)
            t_end, t_mm = title_period(row.get("fy") or "", fy or 12)
            mm = 3 if cad == 3 else t_mm
            keep = per.pop((t_end.isoformat(), cad), None) if t_end else None
            got, why = ask(k, rec, names, per, url, t_end, mm, cad, row.get("fy") or "")
            print(f"{k} {row.get('fy')} → {why or '통과'}")
            for r in got or []:
                for n, v in r["v"].items():
                    o = (keep or {}).get(n)
                    print(f"   {r['end']} {n}: AI {v:,.3f} · 손값 {o if o is None else f'{o:,.3f}'}"
                          + ("" if not o else f"  ({(v / o - 1) * 100:+.2f}%)"))
        return
    for key, rec, names, per in hand_recs(only):
        for row in announcements(key.split(":")[1]):
            url = row["link"]
            job = todo(key, per, row)
            if not job:
                continue
            t_end, mm, cad = job
            if (t_end.isoformat(), cad) in per:
                continue
            a = asked.get(url) or {}
            if a.get("ok") or a.get("n", 0) >= 2:
                continue
            if time.time() - t0 > SECS or calls >= MAX_CALLS:
                print(f"  시간·횟수 다 씀 — 다음 실행이 잇는다 ({calls}번 물음)")
                break
            calls += 1
            try:
                got, why = ask(key, rec, names, per, url, t_end, mm, cad, row.get("fy") or "")
            except ai_seg.Limited as e:
                print(f"  ! 한도 — 여기서 멈춤: {str(e)[:160]}")
                break
            except Exception as e:
                got, why = None, f"오류 {type(e).__name__}: {str(e)[:120]}"
            asked[url] = {"key": key, "at": date.today().isoformat(), "ok": bool(got), "why": why or "", "n": a.get("n", 0) + 1}
            print(f"  {key} {row.get('date')} {(row.get('fy') or '')[:60]} → {why or '통과 ' + ', '.join(r['end'] for r in got)}")
            for r in got or []:
                r["src"] += f" · {url}"
                lst = stocks.setdefault(key, {}).setdefault("periods", [])
                if (r["end"], r["months"]) not in per:
                    lst.append(r)
                    lst.sort(key=lambda x: x["end"])
                    per[(r["end"], r["months"])] = r["v"]
                    put += 1
        else:
            continue
        break
    store["ts"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    OUT.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"손값 홍콩 이어 채우기: {calls}번 물어 {put}기간 실음 · 토큰 {ai_seg.USED}")


if __name__ == "__main__":
    main()
