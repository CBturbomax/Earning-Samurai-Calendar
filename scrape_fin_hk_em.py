"""홍콩 실적 긴 이력 — 동방재부(Eastmoney) F10 손익표에서 2016년치부터.

회원님(11/01): "홍콩 회사들이 너무 엉망. 분기 내는 회사(CATL 같은)는 1Q18 부터 분기로,
안 되면 반기(1H18·2H18)로라도." stockanalysis 는 20기간이 무료 한도라 반기 회사는 2021년,
분기 회사도 3Q21 부터밖에 없었다.

동방재부 `RPT_HKF10_FN_INCOME_PC` 는 회사가 낸 보고기간마다 **누계**를 준다(1분기·반기·9개월·연간,
시작일 START_DATE 가 같이 온다). 같은 시작일의 앞 누계를 빼서 기간값으로 되돌린다.
  - 그 회사가 1분기·9개월 누계를 낸 적이 있으면 **분기**로(텐센트·BYD·CATL)
  - 아니면 **반기**로(상반기 = 6개월 누계, 하반기 = 연간 − 상반기)
숫자는 **전부 위안**이다(원래 홍콩달러·달러로 보고하는 회사도 위안으로 바꿔 준다 — CURRENCY 칸의
'HKD' 는 틀린 값). 그래서 달별 환율(fx)을 같이 담고, build.py 가 stockanalysis 기록의 통화로 되돌려
**겹치는 기간 값이 맞을 때만** 붙인다. 안 맞으면 안 쓴다.

    python scrape_fin_hk_em.py            # 한 바퀴(EM_SECS 초 안에서)
    python scrape_fin_hk_em.py 00700 03750  # 몇 종목만 보고 찍는다
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "data" / "financials_hk_em.json"
SINCE = "2016-01-01"                     # 2017년 반기·분기를 되돌리려면 그 앞 누계가 필요 없다(시작일이 같은 것끼리 뺀다)
SECS = int(os.environ.get("EM_SECS", "240"))
FRESH_DAYS = 10                          # 이 안에 받은 것은 다시 안 받는다(발표 언저리는 아래에서 따로)
NEAR_DAYS = 4                            # 홍콩 캘린더에 최근 발표가 있으면 하루만 지나도 다시
API = ("https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_HKF10_FN_INCOME_PC"
       "&columns=REPORT_DATE,START_DATE,STD_ITEM_NAME,AMOUNT&pageNumber=1&pageSize=500&sortTypes=-1"
       "&sortColumns=REPORT_DATE&source=F10&client=PC&filter=")
ITEMS = ("营业额", "营运收入", "经营溢利", "股东应占溢利",
         # 본업 영업이익 = 毛利 − 销售及分销费用 − 行政开支 − 研发费用(build.py). 经营溢利 는 회사가 적은 '경영이익'이라
         # 투자 처분익·공정가치 평가익(其他收益)이 들어 있다 — 우시앱텍 4Q25 이익률이 70% 로 찍혔다(회원님 12/17 "OPM 맞아?").
         "毛利", "销售及分销费用", "行政开支", "研发费用")
VER = 2                                  # 항목을 늘리면 올린다 — 옛 판으로 받은 종목은 다시 받는다
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}


def months(a, b):
    """시작일·종료일 사이 달 수(2026-01-01 ~ 2026-06-30 = 6)."""
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7]) + 1


def fetch(code):
    f = '(SECUCODE="%s.HK")(REPORT_DATE>=\'%s\')(STD_ITEM_NAME in (%s))' % (
        code, SINCE, ",".join('"%s"' % x for x in ITEMS))
    with urllib.request.urlopen(urllib.request.Request(API + urllib.parse.quote(f), headers=UA), timeout=25) as r:
        j = json.loads(r.read())
    if not j.get("success", True) and j.get("code") not in (9201,):      # 9201 = 자료 없음
        raise RuntimeError(j.get("message"))
    return (j.get("result") or {}).get("data") or []


def periods(rows):
    """누계 행 -> {(시작, 끝): {항목: 값}} -> 기간값 점 목록과 주기('Q'·'H')."""
    cum = {}
    for r in rows:
        st, en = (r.get("START_DATE") or "")[:10], (r.get("REPORT_DATE") or "")[:10]
        if not st or not en or r.get("AMOUNT") is None:
            continue
        cum.setdefault((st, en), {})[r["STD_ITEM_NAME"]] = float(r["AMOUNT"])
    spans = {(st, en): months(st, en) for st, en in cum}
    quarterly = any(m in (3, 9) for m in spans.values())
    step = 3 if quarterly else 6
    pts = []
    for (st, en), v in cum.items():
        m = spans[(st, en)]
        if m % step or m > 12:
            continue
        if m == step:
            val = dict(v)
        else:                                    # 같은 시작일의 바로 앞 누계를 뺀다
            prev = next((cum[k] for k in cum if k[0] == st and spans[k] == m - step), None)
            if prev is None:
                continue
            val = {k: v[k] - prev[k] for k in v if k in prev}
        e = date.fromisoformat(en)
        pts.append({"end": en, "mid": (e - timedelta(days=45 if quarterly else 90)).isoformat(),
                    "rev": val.get("营业额"), "rev2": val.get("营运收入"),
                    "opi": val.get("经营溢利"), "ni": val.get("股东应占溢利")})
    pts.sort(key=lambda p: p["end"])
    return ("Q" if quarterly else "H"), [p for p in pts if (p["rev"] or p["rev2"])]


def fx_table():
    """위안 -> 각 통화 달별 환율 {통화: {"YYYY-MM": [달 평균, 달 끝]}} — 유럽중앙은행 기준환율(frankfurter.app).
    동방재부는 **모든 회사 숫자를 위안으로 바꿔서** 준다(CK허치슨 홍콩달러·레노버 달러도 위안). 원래 통화로
    되돌리려면 그 기간 환율이 있어야 한다. 어느 환율(기간 평균·기간 끝)을 썼는지는 build.py 가 겹치는
    기간 값으로 맞춰 본다."""
    u = "https://api.frankfurter.app/2015-12-01..?from=CNY&to=USD,HKD,SGD,JPY,EUR,GBP,MYR,TWD,AUD,CAD"
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r:
        rates = json.loads(r.read()).get("rates") or {}
    out = {}
    for d in sorted(rates):
        for cur, v in rates[d].items():
            m = out.setdefault(cur, {}).setdefault(d[:7], [0.0, 0, 0.0])
            m[0] += v
            m[1] += 1
            m[2] = v
    return {c: {ym: [round(a / n, 6), round(e, 6)] for ym, (a, n, e) in ms.items()} for c, ms in out.items()}


def universe():
    """캘린더에 뜬 홍콩 종목 — 최근 발표일을 같이 돌려준다(발표 언저리는 빨리 다시 받는다)."""
    try:
        rows = json.loads((HERE / "data" / "earnings_hk.json").read_text(encoding="utf-8")).get("rows") or []
    except (OSError, ValueError):
        rows = []
    last = {}
    for r in rows:
        c = r.get("code")
        if c and r.get("date", "") > last.get(c, ""):
            last[c] = r["date"]
    try:
        caps = json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8"))
        cap = {k[3:]: v for k, v in (caps.get("caps") or caps).items() if str(k).startswith("hk:")} if isinstance(caps, dict) else {}
    except (OSError, ValueError):
        cap = {}
    order = sorted(last, key=lambda c: -(cap.get(c) or 0) if isinstance(cap.get(c), (int, float)) else 0)
    return order, last


def main():
    try:
        db = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        db = {}
    st = db.setdefault("stocks", {})
    now = datetime.now(timezone.utc)
    only = [a.zfill(5) for a in sys.argv[1:]]
    order, last = universe()
    if only:
        order = only
    today = now.date().isoformat()

    def stale(c):
        rec = st.get("hk:" + c)
        if not rec or not rec.get("ts") or "cum" not in rec or rec.get("v", 1) < VER:
            return True
        age = (now - datetime.fromisoformat(rec["ts"])).total_seconds() / 86400
        near = last.get(c) and (date.fromisoformat(today) - date.fromisoformat(last[c])).days <= NEAR_DAYS
        return age > (0.25 if near else FRESH_DAYS)
    todo = [c for c in order if only or stale(c)]
    t0, got, fail = time.time(), 0, 0
    for c in todo:
        if not only and time.time() - t0 > SECS:
            break
        try:
            rows = fetch(c)
            freq, pts = periods(rows)
        except Exception as e:                                   # noqa: BLE001
            fail += 1
            print(f"  ! {c} {e!r}"[:160])
            if fail >= 15 and got == 0:
                print("  ! 연속 실패 — 이번 바퀴는 접는다")
                break
            continue
        cum = {}
        for r in rows:                                   # 누계 원자료 — 환율을 누계마다 따로 걸어야 해서 남긴다(build.py)
            stt, en = (r.get("START_DATE") or "")[:10], (r.get("REPORT_DATE") or "")[:10]
            if stt and en and r.get("AMOUNT") is not None:
                cum.setdefault(stt + "/" + en, {})[r["STD_ITEM_NAME"]] = float(r["AMOUNT"])
        st["hk:" + c] = {"freq": freq, "src": "em", "points": pts, "cum": cum, "ts": now.isoformat(timespec="minutes"), "v": VER}
        got += 1
        if only:
            print(c, freq, len(pts), pts[:2], pts[-2:])
        time.sleep(0.25)
    if db.get("fx_ts", "")[:10] != today:
        try:
            db["fx"] = fx_table()
            db["fx_ts"] = now.isoformat(timespec="minutes")
        except Exception as e:                                   # noqa: BLE001
            print(f"  ! 환율 받기 실패 {e!r}"[:160])
    db["count"] = sum(1 for v in st.values() if v.get("points"))
    OUT.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"홍콩 긴 이력(동방재부): 이번 {got}종목 · 남은 {max(len(todo) - got - fail, 0)} · 실패 {fail} · 전체 {db['count']}")


if __name__ == "__main__":
    main()
