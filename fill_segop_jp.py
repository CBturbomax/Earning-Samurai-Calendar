# -*- coding: utf-8 -*-
"""일본 사업부별 이익 뒤채움 — 2024년 4월 뒤 결산단신 중 아직 안 읽은 것만 거래소 보관소에서 받는다(12/25).

2024년 4월에 일본이 분기보고서를 없애 EDINET 이력에는 그 뒤 1·3분기가 없다. 결산단신 부문 표에는 있다.
처음 뒤채움(data/segop_jp.json)은 큰 회사까지만 읽어 925곳이 공시 한 건으로 남아 있었다.
2024년 4월 앞의 빈 분기(절반이 1분기)는 "want" 에 적힌 발표일 창 안의 결산단신만 받는다.
(뒤채움 3) 2024년 6월 앞 단신은 zip 에 부문 장이 없다(4,741건 모두) — 같은 공시의 PDF 에서 부문표 둘레 글만 "txt" 에 담는다.
받을 회사와 이미 읽은 발표일: data/segop_fill.json "codes". 읽은 표는 같은 파일의 "stocks"(segop_jp.json 과 같은 꼴), 본 서류는 "seen".
세션에서 segop_jp.json 에 합친 뒤 이 파일을 비운다. segop_fill.yml 만 부른다.
"""
import json
import os
import re
import subprocess
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import scrape_fin_jp as F
from scrape_geo_jp import get

FILE = Path(__file__).parent / "data" / "segop_fill.json"
SINCE, SECS, T0 = "2024-04-01", float(os.environ.get("FILL_SECS", "4800")), time.time()
LOCK, NEXT, PDFS = threading.Lock(), [0.0], {}


def left():
    return SECS - (time.time() - T0)


def listing(code, want):
    """yanoshin 목록에서 결산단신 zip — 무료 API 라 0.4초에 한 번만(scrape_geo_jp 와 같은 예절)."""
    with LOCK:
        t = max(time.time(), NEXT[0])
        NEXT[0] = t + .4
    time.sleep(max(0, t - time.time()))
    j = json.loads(get(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{code}.json?limit={100 if want else 60}&hasXBRL=1", binary=False, timeout=30) or "{}")
    for it in (x.get("Tdnet", x) for x in j.get("items") or []):
        title, d = it.get("title") or "", (it.get("pubdate") or "")[:10]
        if (any(a <= d <= b for a, b in want) if want else d >= SINCE) and it.get("url_xbrl") and F.TANSHIN.search(title) and not F.NOT_TANSHIN.search(title):
            u = (it.get("document_url") or "").rsplit("/", 1)[-1]
            if u.endswith(".pdf"):
                PDFS[(code, d)] = u
            yield d, it["url_xbrl"].rsplit("/", 1)[-1]


def patient(f):
    for i in range(3):
        try:
            return f()
        except (F.Throttled, ValueError):
            if i == 2:
                raise
            time.sleep(3 * (i + 1))


KEY = re.compile(r"利\s*益|損\s*失|損\s*益")


def windows(pdf):
    """결산단신 PDF -> 부문표 둘레의 글 [[줄…]…]. 「外部顧客」·「外部収益」 줄부터 이익 줄 뒤 다섯 줄까지 — 숫자를 맞춰 보는 일은 세션에서 한다."""
    r = subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf, capture_output=True, timeout=60)
    L = [re.sub(r"\s{2,}", "  ", x.strip()) for x in r.stdout.decode("utf-8", "replace").splitlines()]
    L, out, i = [x for x in L if x], [], 0
    while i < len(L):
        if not re.search(r"外\s*部\s*(顧\s*客|収\s*益|売\s*上)", L[i]):
            i += 1
            continue
        j = next((j for j in range(i + 1, min(i + 22, len(L))) if KEY.search(L[j]) and "調整" not in L[j]), None)
        if j is None:
            i += 1
            continue
        out.append([x[:260] for x in L[max(0, i - 14):j + 6]])
        i = j + 1
    return out[:6]


def one(code, held, seen, want=()):
    """한 회사 -> (읽은 글 {서류: [발표일, [창…]]}, 센 것)"""
    got, n = {}, Counter()
    if left() < 30:
        return got, Counter(시간없음=1)
    try:
        items = patient(lambda: list(listing(code, want)))
    except (F.Throttled, ValueError):
        return got, Counter(목록실패=1)
    n["목록없음"] += not items
    for d, fn in items:
        if fn in seen or left() < 30:
            continue
        pn = PDFS.get((code, d)) or (fn.replace("0812", "1401", 1)[:-4] + ".pdf")
        try:
            pdf = patient(lambda: get(f"https://www2.jpx.co.jp/disc/{code}0/{pn}", timeout=60))
        except F.Throttled:
            n["받기실패"] += 1
            continue
        if not pdf:
            n["보관소에없음"] += 1
            continue
        try:
            w = windows(pdf)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"  {code} {pn} 읽기 실패: {e!r}"[:160])
            n["읽기실패"] += 1
            continue
        n["표있음" if w else "표없음"] += 1
        got[fn] = [d, w]
    return got, n


def main():
    db = json.loads(FILE.read_text(encoding="utf-8"))
    txt, tot = db.setdefault("txt", {}), Counter()
    with ThreadPoolExecutor(6) as ex:
        jobs = {c: ex.submit(one, c, set(h), set(txt.get(c, {})), db["want"][c]) for c, h in db["codes"].items()}
        for i, (c, j) in enumerate(jobs.items(), 1):
            got, n = j.result()
            tot += n
            if got:
                txt.setdefault(c, {}).update(got)
            if i % 100 == 0:
                print(f"  {i:,}/{len(jobs):,}곳 · {time.time() - T0:,.0f}초 · {dict(tot)}", flush=True)
    FILE.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"끝: {len(txt):,}곳 · {FILE.stat().st_size / 1e6:.1f}MB · {dict(tot)}")
    if not tot["표있음"]:
        raise SystemExit("읽은 표가 0건이다 — 조용히 넘기지 않는다")


if __name__ == "__main__":
    main()
