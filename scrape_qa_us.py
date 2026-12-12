# -*- coding: utf-8 -*-
"""미국 회사 실적 컨퍼런스콜 원문 목록 — 모틀리풀(fool.com) 무료 공개 원문을 찾는다.

회원님(12/12): 일본 컨콜 탭처럼 미국 회사도 — 정리는 GPT(코덱스)로. 원문 출처는 모틀리풀("모틀리풀 써").
모틀리풀은 달마다 사이트맵(`/sitemap/YYYY/MM`)에 그달 글 주소를 다 싣는다. 컨콜 원문 주소는
`/earnings/call-transcripts/YYYY/MM/DD/<회사>-<티커>-q<분기>-<연도>-earnings-call-transcript/` 꼴이라
**사이트맵만 받으면 회사·날짜·분기가 다 나온다**(원문은 AI 정리 때만 받는다 — `ai_qa_us.py`).
실측(12/12): 2026/11 사이트맵 하나에 원문 2,071건(애플·엔비디아·월마트 다 있음).

  1. 대상: 시총 큰 순 미국 회사 `QA_N`(200)곳 — 은행·리츠(`markets.excluded`)·막은 종목은 뺀다.
     같은 회사 두 종목(GOOG·GOOGL)은 하나로 찾고 둘 다에 싣는다.
  2. 분기: 그 콜이 다루는 회사 분기의 끝 달 − 45일 = 달력 분기(`relabel` — 12/12 고침, 까닭은 그 함수 설명).
     8~10월 분기를 쓰는 엔비디아(11/18 콜)는 3Q26, 애플(10/30 콜)도 3Q26, 어도비 26/3/12 콜(2월 분기)은 1Q26.
  3. 지난달 것도 늦게 올라오니 최근 `QA_MONTHS`(2)달은 매번 다시 본다. 백필은 `QA_MONTHS=13`.

쓰는 파일: `data/qa_us.json` — {"docs": {티커: [{q, date, url, fq}]}, "alias": {티커: [같은 회사 다른 티커]}}

    python scrape_qa_us.py               # 최근 두 달
    QA_MONTHS=13 python scrape_qa_us.py  # 지난 1년
"""
import json
import os
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import markets
from scrape_qa_jp import _qname, cal_q, qkey

HERE = Path(__file__).resolve().parent
OUT = HERE / "data" / "qa_us.json"
VER = 1
QA_N = int(os.environ.get("QA_N", "100000"))   # 12/12 회원님 "시총 작은 회사까지 다" — 전체(정리는 시총 큰 순)
MONTHS = int(os.environ.get("QA_MONTHS", "2"))
KEEP_Q = 5                                   # 회사마다 최신 몇 분기까지 적어 두나
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
TR = re.compile(r"https://www\.fool\.com/earnings/call-transcripts/(20\d{2})/(\d{2})/(\d{2})/"
                r"([a-z0-9-]+?)-q([1-4])-(20\d{2})-(earnings(?:-call)?-transcript)/?(?=[<\s\"])")
# 12/12: 2026년 들어 주소 끝이 '-earnings-transcript' 인 원문이 많다(코스트코 3Q26 등) — 예전 정규식이 이걸 못 봐서 분기가 비었다


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:                              # noqa: BLE001
            if i == tries - 1:
                print(f"  ! {url} {e!r}"[:200])
                return ""
            time.sleep(3 * (i + 1))
    return ""


def _nm(s):
    s = re.sub(r"(?i)\b(inc|corp|corporation|co|company|ltd|plc|holdings?|group|class [a-c]|the)\b\.?", " ", s or "")
    return re.sub(r"[^a-z0-9]", "", s.lower())


def targets():
    rows = json.loads((HERE / "data" / "earnings_us.json").read_text(encoding="utf-8"))["rows"]
    extra = json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8"))
    sects, inds = extra.get("sectors", {}), extra.get("industries", {})
    cap, name = {}, {}
    for r in sorted(rows, key=lambda r: r["date"]):         # 가장 최근 줄의 시총·이름
        if isinstance(r.get("cap"), (int, float)) and r["cap"] > 0:
            cap[r["code"]], name[r["code"]] = r["cap"], r.get("name", "")
    ends = {}
    for r in rows:                                          # 나스닥 캘린더의 '2026년 8월 분기' = 그 발표가 다루는 분기 끝 달
        m = re.match(r"(20\d{2})년\s*(\d{1,2})월", r.get("fy") or "")
        if m:
            ends.setdefault(r["code"], []).append((date.fromisoformat(r["date"]), int(m.group(1)), int(m.group(2))))
    out, alias, seen = [], {}, {}
    for code in sorted(cap, key=lambda c: -cap[c]):
        k = "us:" + code
        ind = inds.get(k, "")
        ind = "" if ind == "-" else ind
        if markets.excluded("us", name[code], sects.get(k, ""), ind, key=k) or markets.blocked("us", code):
            continue
        n = _nm(name[code])
        if n and n in seen:                                # GOOGL ↔ GOOG — 시총 큰 쪽으로 찾고 둘 다 싣는다
            alias.setdefault(seen[n], []).append(code)
            continue
        seen[n] = code
        out.append(code)
        if len(out) >= QA_N:
            break
    return out, alias, name, ends


def quarter(d, ends):
    """원문 날짜 → 달력 분기. 나스닥 캘린더에 그 무렵(원문 12일 전 ~ 3일 뒤) 발표 줄이 있으면 그 줄의 분기 끝 달로
    (끝 − 45일 — financials.md). 발표일 − 90일(`cal_q`)은 발표가 빠른 회사에서 틀린다:
    오라클 8월 분기(9/9 발표)가 2Q 로, 코스트코 11월 분기(12/11)가 3Q 로 나왔다(12/12 실측) — 둘 다 끝 달 기준이면 3Q·4Q."""
    best = None
    for x, y, m in ends or []:
        if -3 <= (d - x).days <= 12 and (best is None or abs((d - x).days) < abs((d - best[0]).days)):
            best = (x, y, m)
    if best:
        y, m = best[1], best[2]
        end = date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)
        return _qname(end)
    return cal_q(d)


def _mend(mi):
    """달 번호(연×12 + 월 − 1) → 그달 마지막 날."""
    return date((mi + 1) // 12, (mi + 1) % 12 + 1, 1) - timedelta(days=1)


def _fqn(fq):
    m = re.match(r"Q([1-4]) (20\d{2})$", fq or "")
    return int(m.group(2)) * 4 + int(m.group(1)) if m else None


def relabel(docs, ends):
    """원문마다 달력 분기를 다시 붙인다(끝 − 45일 → 이름). 닻은 나스닥 캘린더(5월~)에 짝이 있는 원문의 분기 끝 달.
      1. 회계 분기 표기(주소의 q4-2026)가 닻에서 몇 칸 떨어졌나로 끝 달을 센다(한 칸 = 석 달).
         센 끝 달이 콜 날짜보다 10일 늦거나 90일 넘게 이르면 표기가 어긋난 것 — 뉴몬트 26/4/21 콜(1분기)이 q4-2025,
         ASE 26/1/27 콜(4분기)이 q3-2025 로 붙어 있었다(12/12).
      2. 그럴 땐 그 회사 분기 끝 달 주기(2·5·8·11월 같은)에서 콜보다 7일 이상 앞선 가장 가까운 달.
      3. 캘린더에 그 회사가 없으면 발표일 − 90일(`quarter`).
    12/12 실측: 3 만 쓰던 때 어도비 26년 3월 콜(2월 분기 = 1Q26)이 4Q25, 25년 12월 콜(11월 분기 = 4Q25)이 3Q25 로 —
    발표가 빠른 회사(어도비·오라클·코스트코·마이크론 등)의 옛 분기가 한 칸씩 밀렸다.
    2 만 쓰면 코스트코(2월 15일께 끝, 3/5 콜)처럼 끝이 달 중간인 회사가 한 칸 밀린다 — 그래서 1 이 먼저다."""
    anchors = []
    for d in docs:
        dd = date.fromisoformat(d["date"])
        best = None
        for x, y, m in ends or []:
            if -3 <= (dd - x).days <= 12 and (best is None or abs((dd - x).days) < abs((dd - best[0]).days)):
                best = (x, y, m)
        n = _fqn(d.get("fq"))
        if best and n is not None:
            anchors.append((dd, n, best[1] * 12 + best[2] - 1))
    cyc = None
    for _x, y, m in ends or []:
        cyc = (y * 12 + m - 1) % 3
    for d in docs:
        dd = date.fromisoformat(d["date"])
        n = _fqn(d.get("fq"))
        q = None
        if anchors and n is not None:
            a = min(anchors, key=lambda a: abs((a[0] - dd).days))
            end = _mend(a[2] + 3 * (n - a[1]))
            if -10 <= (dd - end).days <= 90:
                q = _qname(end)
        if not q and cyc is not None:
            for k in range(5):
                mi = dd.year * 12 + dd.month - 1 - k
                if mi % 3 == cyc and (dd - _mend(mi)).days >= 7:
                    q = _qname(_mend(mi))
                    break
        d["q"] = q or quarter(dd, ends)


def slug_keys(code):
    c = code.lower()
    return {c, c.replace(".", "-"), c.replace(".", ""), c.replace("-", "")}


def months(today, n):
    y, m = today.year, today.month
    for _ in range(n):
        yield y, m
        m -= 1
        if m == 0:
            y, m = y - 1, 12


def main():
    today = date.today()
    codes, alias, names, ends = targets()
    want = {}
    for c in codes:
        for s in slug_keys(c):
            want.setdefault(s, c)
        for a in alias.get(c, []):
            for s in slug_keys(a):
                want.setdefault(s, c)
    try:
        cur = json.loads(OUT.read_text(encoding="utf-8"))
        if cur.get("v") != VER:
            cur = {}
    except (OSError, ValueError):
        cur = {}
    docs = {c: list(v) for c, v in (cur.get("docs") or {}).items() if c in codes}
    seen_urls = {d["url"] for v in docs.values() for d in v}
    total, hit, added = 0, set(), 0
    for y, m in months(today, MONTHS):
        sm = get(f"https://www.fool.com/sitemap/{y}/{m:02d}")
        found = TR.findall(sm)
        if not sm or (not found and "<urlset" not in sm):
            print(f"  ! 사이트맵 {y}/{m:02d} 이 비었다 — 이번엔 그대로 둔다")
            continue
        total += len(found)
        for yy, mm, dd, slug, fq, fy, tail in found:
            parts = slug.split("-")
            tick = want.get("-".join(parts[-2:])) if len(parts) >= 3 else None   # brk-b 같은 두 조각 티커 먼저
            tick = tick or want.get(parts[-1])
            if not tick:
                continue
            url = f"https://www.fool.com/earnings/call-transcripts/{yy}/{mm}/{dd}/{slug}-q{fq}-{fy}-{tail}/"
            hit.add(tick)
            if url in seen_urls:
                continue
            d = date(int(yy), int(mm), int(dd))
            docs.setdefault(tick, []).append({"q": quarter(d, ends.get(tick)), "date": d.isoformat(), "url": url, "fq": f"Q{fq} {fy}"})
            seen_urls.add(url)
            added += 1
        print(f"  사이트맵 {y}/{m:02d}: 원문 {len(found):,}건")
    for c, v in docs.items():                       # 분기 이름은 매번 다시 붙인다(옛 줄도 — 12/12 고침)
        relabel(v, ends.get(c))
    for c, v in docs.items():                       # 한 분기에 둘이면(정정본 등) 늦은 것 하나 — 최신 KEEP_Q 분기만
        by = {}
        for d in sorted(v, key=lambda d: d["date"]):
            by[d["q"]] = d
        docs[c] = sorted(by.values(), key=lambda d: qkey(d["q"]), reverse=True)[:KEEP_Q]
    have = sum(1 for c in codes if docs.get(c))
    print(f"미국 컨콜 원문: 대상 {len(codes)}곳 중 {have}곳 · 이번에 본 원문 {total:,}건 · 새로 {added}건")
    miss = [c for c in codes[:60] if not docs.get(c)]
    if miss:
        print("  시총 상위 60 중 못 찾음: " + " ".join(miss))
    if total == 0 and not docs:
        print("  ! 원문을 하나도 못 찾았다 — 파일을 덮어쓰지 않는다")
        sys.exit(0)
    out = {"v": VER, "ts": datetime.now(timezone.utc).isoformat(timespec="minutes"), "source": "fool.com",
           "docs": dict(sorted(docs.items())), "alias": {c: a for c, a in alias.items() if c in codes},
           "names": {c: names.get(c, "") for c in codes}}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
