# -*- coding: utf-8 -*-
"""
분기 평균 환율 — 실적 비교 화면(「비교」 탭)이 모든 회사 숫자를 mil USD 로 통일할 때 쓴다(회원님 12/8, docs/intent/compare.md).

통화마다 야후 `{통화}=X`(1 달러가 몇 그 통화인가)의 주봉 종가를 받아 달력 분기마다 평균을 낸다. 2016 년부터.
결과: data/fx_q.json — {"rates": {"JPY": {"2016-03": 115.3, "2016-06": 108.1, ...}, ...}, "ts": ...}
  열쇠 "YYYY-MM" 은 분기 끝 달(03·06·09·12). 값은 '1 USD = x 통화'.

통화 목록은 사이트가 가진 실적의 통화(data/financials*.json 의 cur)에서 뽑는다. 하루 한 번만 다시 받는다.
표준 라이브러리만 쓴다.
"""
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "data" / "fx_q.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
START = 2016
# 사이트 실적에 흔한 통화 — 파일에서 못 뽑을 때도 이것은 받는다
BASE = ["JPY", "HKD", "CNY", "EUR", "GBP", "CAD", "AUD", "CHF", "TWD", "KRW", "BRL", "MXN", "INR",
        "SEK", "DKK", "NOK", "SGD", "ZAR", "ILS", "IDR", "MYR", "THB", "PHP", "CLP", "COP", "PEN", "ARS", "TRY", "KZT", "NZD"]


def currencies():
    out = set(BASE)
    for fn in ("financials.json", "financials_intl.json", "financials_jp.json", "financials_fpi.json", "financials_kr.json"):
        try:
            st = json.loads((HERE / "data" / fn).read_text(encoding="utf-8")).get("stocks", {})
        except (OSError, ValueError):
            continue
        for v in st.values():
            c = isinstance(v, dict) and v.get("cur")
            if isinstance(c, str) and len(c) == 3 and c.isalpha() and c.isupper() and c != "USD":
                out.add(c)
    return sorted(out)


def quarter_end(ts):
    d = datetime.fromtimestamp(ts, timezone.utc)
    m = ((d.month - 1) // 3 + 1) * 3
    return f"{d.year}-{m:02d}"


def fetch(cur):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{cur}=X?range=15y&interval=1wk"
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        j = json.loads(r.read())
    res = j["chart"]["result"][0]
    ts = res.get("timestamp") or []
    cl = res["indicators"]["quote"][0].get("close") or []
    good = sorted(c for c in cl if c and c > 0)
    med = good[len(good) // 2] if good else 0
    acc = {}
    for t, c in zip(ts, cl):
        # 야후 환율에 가끔 엉뚱한 점이 섞인다(USD/KRW 가 0.11 로 찍힌 달들) — 가운뎃값에서 한 자릿수 넘게 벗어난 점은 버린다
        if c is None or c <= 0 or (med and not (med / 5 < c < med * 5)):
            continue
        q = quarter_end(t)
        if int(q[:4]) < START:
            continue
        acc.setdefault(q, []).append(c)
    return {q: round(sum(v) / len(v), 6) for q, v in sorted(acc.items()) if len(v) >= 3}


def main():
    old = {}
    try:
        old = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if old.get("ts", "")[:10] == today and old.get("rates"):
        print("환율: 오늘 이미 받았다 — 건너뜀")
        return
    rates = dict(old.get("rates") or {})
    got, fails = 0, 0
    for cur in currencies():
        try:
            q = fetch(cur)
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError) as e:
            fails += 1
            print(f"  ! {cur}: {e}")
            if fails >= 8 and not got:
                print("  ! 연달아 실패 — 멈춘다(받아 둔 것은 그대로 둔다)")
                break
            continue
        if len(q) >= 4:
            rates[cur] = q
            got += 1
        time.sleep(0.4)
    if not got:
        print("환율: 하나도 못 받았다 — 파일을 안 건드린다")
        return
    OUT.write_text(json.dumps({"source": "Yahoo Finance {CUR}=X 주봉 종가의 달력 분기 평균 — 1 USD = x 통화",
                               "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rates": rates},
                              ensure_ascii=False), encoding="utf-8")
    print(f"환율: {got}개 통화 · 분기 {sum(len(v) for v in rates.values()):,}칸")


if __name__ == "__main__":
    main()
