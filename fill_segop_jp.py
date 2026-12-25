# -*- coding: utf-8 -*-
"""일본 사업부별 이익 뒤채움 — 2024년 4월 뒤 결산단신 중 아직 안 읽은 것만 거래소 보관소에서 받는다(12/25).

2024년 4월에 일본이 분기보고서를 없애 EDINET 이력에는 그 뒤 1·3분기가 없다. 결산단신 부문 표에는 있다.
처음 뒤채움(data/segop_jp.json)은 큰 회사까지만 읽어 925곳이 공시 한 건으로 남아 있었다.
2024년 4월 앞의 빈 분기(절반이 1분기)는 "want" 에 적힌 발표일 창 안의 결산단신만 받는다.
받을 회사와 이미 읽은 발표일: data/segop_fill.json "codes". 읽은 표는 같은 파일의 "stocks"(segop_jp.json 과 같은 꼴), 본 서류는 "seen".
세션에서 segop_jp.json 에 합친 뒤 이 파일을 비운다. segop_fill.yml 만 부른다.
"""
import json
import os
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import scrape_fin_jp as F
from scrape_geo_jp import get

FILE = Path(__file__).parent / "data" / "segop_fill.json"
SINCE, SECS, T0 = "2024-04-01", float(os.environ.get("FILL_SECS", "4800")), time.time()
LOCK, NEXT = threading.Lock(), [0.0]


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
            yield d, it["url_xbrl"].rsplit("/", 1)[-1]


def patient(f):
    for i in range(3):
        try:
            return f()
        except (F.Throttled, ValueError):
            if i == 2:
                raise
            time.sleep(3 * (i + 1))


def one(code, held, seen, want=()):
    """한 회사 -> (읽은 표 [(발표일, 표)], 본 서류 {이름: 1 읽음 | 0 표 없음}, 센 것)"""
    got, saw, n = [], {}, Counter()
    if left() < 30:
        return got, saw, Counter(시간없음=1)
    try:
        items = patient(lambda: list(listing(code, want)))
    except (F.Throttled, ValueError):
        return got, saw, Counter(목록실패=1)
    n["목록없음"] += not items
    for d, fn in items:
        if d in held or fn in seen or left() < 30:
            continue
        try:
            blob = patient(lambda: get(f"https://www2.jpx.co.jp/disc/{code}0/{fn}", timeout=60))
        except F.Throttled:
            n["받기실패"] += 1
            continue
        if not blob:
            n["보관소에없음"] += 1
            continue
        try:
            doc = F.read_seg_op(blob)
        except Exception as e:                                    # noqa: BLE001 — 깨진 공시 하나가 실행을 죽이지 않게
            print(f"  {code} {fn} 읽기 실패: {e!r}"[:160])
            n["읽기실패"] += 1
            continue
        saw[fn] = int(bool(doc))
        n["표있음" if doc else "표없음"] += 1
        if doc:
            got.append((d, doc))
    return got, saw, n


def main():
    db = json.loads(FILE.read_text(encoding="utf-8"))
    stocks, seen, tot = db.setdefault("stocks", {}), db.setdefault("seen", {}), Counter()
    with ThreadPoolExecutor(6) as ex:
        jobs = {c: ex.submit(one, c, set(h), set(seen.get(c, {})), db.get("want", {}).get(c, ())) for c, h in db["codes"].items()}
        for i, (c, j) in enumerate(jobs.items(), 1):
            got, saw, n = j.result()
            tot += n
            for d, doc in sorted(got, key=lambda x: x[0]):
                F.seg_op_put(stocks.setdefault("jp:" + c, {}), doc, d, keep=60)
            if saw:
                seen.setdefault(c, {}).update(saw)
            if i % 100 == 0:
                print(f"  {i:,}/{len(jobs):,}곳 · {time.time() - T0:,.0f}초 · {dict(tot)}", flush=True)
    FILE.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"끝: {len(stocks):,}곳 · 표 {sum(map(len, stocks.values())):,}건 · {dict(tot)}")
    if not tot["표있음"]:
        raise SystemExit("읽은 표가 0건이다 — 조용히 넘기지 않는다")


if __name__ == "__main__":
    main()
