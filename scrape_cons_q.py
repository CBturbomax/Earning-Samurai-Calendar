"""다음 분기 매출 컨센서스 — 실적 차트 맨 오른쪽 노란 E칸의 「컨센」(회원님 12/11~12).

회원님: "컨센·가이던스·추정치 채우는 거 더 해봐, 시총 상위부터" → "자동으로 수집도 하는 거지? 응."

소스: 야후 파이낸스 quoteSummary 의 earningsTrend(이번 분기 0q · 다음 분기 +1q 의 매출 추정 평균·애널리스트 수·기간 끝)와
financialData.financialCurrency(추정치 통화). 쿠키 + crumb 이 있어야 열린다(scrape_caps.py 와 같은 방식).
fcst.yml 의 stockanalysis 는 **연간**만 무료라 분기 E칸에는 못 쓴다(실측 12/12).

대상: caps.json 의 미국·일본·홍콩 중 시총 CONS_MIN_CAP(십억 달러, 기본 2) 이상 — 큰 회사부터, CONS_SECS 초 안에서.
결과: data/nq_cons_auto.json {"asof", "stocks": {key: {"cur", "src": "yahoo", "ts", "q": [{"end", "rev", "n"}, ...],
                                                        "y": [{"end", "rev", "eps", "ago", "n"}, ...], "px", "pcur"}},
                               "none": {key: 물어본 시각}}  ← y 는 연간 0y·+1y, px 는 주가(12/21) · none 은 추정이 없던 종목(12/24)
      이 파일의 주인은 cons.yml 하나다. 손으로 모은 스냅샷(data/nq_cons.json — 한국 FnGuide 포함)은 건드리지 않는다.
쓰는 곳: build.py attach_nq — 회사 가이던스가 없고, 우리 최신 분기 바로 다음 분기이고, 통화가 같고,
        직전 분기의 0.6~1.7배일 때만 붙인다. 애널리스트 2명 미만은 여기서 버린다.

조용한 0건 금지: 50곳 넘게 물었는데 하나도 못 받으면 파일을 안 쓰고 실패로 끝낸다(야후가 막은 것이다).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from http.cookiejar import CookieJar
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "data" / "nq_cons_auto.json"
CAPS = HERE / "data" / "caps.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
URL = "https://query1.finance.yahoo.com/v10/finance/quoteSummary/{sym}?modules=earningsTrend,financialData,price&crumb={crumb}"
MIN_CAP = float(os.environ.get("CONS_MIN_CAP", "0"))     # 회원님 12/12: 중소형까지 다 — 20억 달러 문턱에 미국 1,400·일본 2,000곳이 빠졌다
SECS = int(os.environ.get("CONS_SECS", "1200"))
PAUSE = float(os.environ.get("CONS_PAUSE", "0.35"))
KEEP_DAYS = 21          # 이번에 못 받은 종목은 이만큼 옛 값을 둔다(build 가 분기 이름으로 다시 거른다)
MIN_N = 2               # 애널리스트 1명은 컨센이라 부르기 어렵다

_op = None
_crumb = ""


def boot():
    global _op, _crumb
    _op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    _op.addheaders = [("User-Agent", UA), ("Accept", "*/*")]
    try:
        _op.open("https://fc.yahoo.com", timeout=30).read()
    except Exception:
        pass
    with _op.open("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=30) as r:
        _crumb = r.read().decode("utf-8", "replace").strip()
    if not _crumb or len(_crumb) > 40 or "<" in _crumb:
        raise RuntimeError(f"crumb 을 못 받았다: {_crumb[:60]!r}")
    print(f"  crumb 확보 ({len(_crumb)}자)", flush=True)


def ysym(key):
    m, code = key.split(":", 1)
    if m == "us":
        return code.replace(".", "-")
    if m == "jp":
        return code + ".T"
    if m == "hk":
        return f"{int(code):04d}.HK" if code.isdigit() else None
    if m == "eu":
        from companies_eu import COMPANIES as _EU
        return (_EU.get(code) or {}).get("yh")
    return None


def fetch(sym):
    """-> (통화, [{end, rev, n}]) 또는 None(추정 없음). 401·403 이면 crumb 을 다시 받고 한 번 더."""
    for attempt in range(2):
        try:
            with _op.open(URL.format(sym=urllib.parse.quote(sym), crumb=_crumb), timeout=30) as r:
                body = json.loads(r.read().decode("utf-8", "replace"))
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (401, 403) and attempt == 0:
                boot()
                continue
            raise
    res = ((body.get("quoteSummary") or {}).get("result") or [None])[0] or {}
    cur = ((res.get("financialData") or {}).get("financialCurrency")) or ""
    q, y = [], []
    for t in (res.get("earningsTrend") or {}).get("trend") or []:
        if t.get("period") not in ("0q", "+1q", "0y", "+1y") or not t.get("endDate"):
            continue
        re_ = t.get("revenueEstimate") or {}
        avg = (re_.get("avg") or {}).get("raw")
        n = (re_.get("numberOfAnalysts") or {}).get("raw")
        if t["period"].endswith("q"):
            if avg and avg > 0 and (n or 0) >= MIN_N:
                q.append({"end": t["endDate"], "rev": avg, "n": n})
            continue
        # 연간(올해 0y · 내년 +1y) — 상세창 연간 표의 당해·차기(stockanalysis 컨센서스가 없는 홍콩·일본 회사, 회원님 12/21 우시앱텍).
        # EPS 는 주식 수·통화를 몰라도 되게 '작년 EPS(ago) 대비 비율'로 쓴다(build.py ann_yahoo: 순이익 = 직전년도 순이익 × eps/ago).
        ee = t.get("earningsEstimate") or {}
        eps = (ee.get("avg") or {}).get("raw")
        ago = (ee.get("yearAgoEps") or {}).get("raw")
        ne = (ee.get("numberOfAnalysts") or {}).get("raw")
        row = {"end": t["endDate"], "n": max(n or 0, ne or 0)}
        if avg and avg > 0 and (n or 0) >= MIN_N:
            row["rev"] = avg
        if eps is not None and (ne or 0) >= MIN_N:
            row["eps"] = eps
            if ago is not None:
                row["ago"] = ago
        if "rev" in row or "eps" in row:
            y.append(row)
    if not cur or not (q or y):
        return None
    # 주가·주가 통화 — 연간 표에서 '추정 EPS × 주식 수'의 주식 수(= 시총 ÷ 주가)를 내려고(12/21).
    px = ((res.get("price") or {}).get("regularMarketPrice") or {}).get("raw") \
        or ((res.get("financialData") or {}).get("currentPrice") or {}).get("raw")
    pcur = (res.get("price") or {}).get("currency") or ""
    mc = ((res.get("price") or {}).get("marketCap") or {}).get("raw")     # 같은 순간의 시총(주가 통화) — 주식 수 = mc ÷ px
    return cur, q, y, ({"px": px, "pcur": pcur, **({"mc": mc} if mc else {})} if px and pcur else {})


def order(keys, old, none, caps):
    """물을 순서 — 받아 둔 종목 셋에 없던 종목 하나씩 섞는다. 각각 오래 안 물은 것부터(없던 쪽의 처음 묻는 종목은 시총 큰 순).

    12/24 까지는 '아직 안 받은 종목'이 늘 맨 앞이었다. 추정이 없는 약 5,800곳은 받을 수가 없으니 **실행마다 그들만 다시 물었고**,
    애플·엔비디아·도요타까지 12/21 값에 멈췄다(하루 세 번 2,900곳씩 물어 받은 것 4~5건, 0건이면 '실패'). 물은 시각을 none 에 적는다.
    """
    have = sorted((k for k in keys if k in old), key=lambda k: ("mc" in old[k], old[k].get("ts") or "", -(caps[k] or 0)))
    rest = sorted((k for k in keys if k not in old), key=lambda k: (none.get(k) or "", -(caps[k] or 0)))
    out, i, j = [], 0, 0
    while i < len(have) or j < len(rest):
        out += have[i:i + 3]
        out += rest[j:j + 1]
        i, j = i + 3, j + 1
    return out


def main():
    caps = dict(json.loads(CAPS.read_text(encoding="utf-8")).get("caps", {}))
    # 미국 시총은 caps.json 에 없다 — 나스닥 일정 줄(earnings_us.json 의 cap, 십억 달러)에서 가장 큰 값을 쓴다
    try:
        for r in json.loads((HERE / "data" / "earnings_us.json").read_text(encoding="utf-8")).get("rows") or []:
            k = "us:" + str(r.get("code") or "")
            if r.get("cap"):
                caps[k] = max(caps.get(k) or 0, float(r["cap"]))
    except (OSError, ValueError, TypeError):
        pass
    try:                                             # 유럽은 caps.json 에 없다 — 손으로 고른 목록 전부
        from companies_eu import COMPANIES as _EU
        for c in _EU:
            caps.setdefault("eu:" + c, 0)
    except ImportError:
        pass
    keys = sorted((k for k, v in caps.items() if k[:3] in ("us:", "jp:", "hk:", "eu:") and (v or 0) >= MIN_CAP),
                  key=lambda k: -caps[k])
    try:
        prev = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prev = {}
    old, blank = prev.get("stocks") or {}, dict(prev.get("none") or {})
    now = datetime.now(timezone.utc)
    # 한 번에 다 못 돌면 다음 실행이 이어 받는다.
    keys = order(keys, old, blank, caps)
    print(f"대상 {len(keys):,}종목(시총 {MIN_CAP:g}십억 달러 이상) · {SECS}초", flush=True)
    boot()
    t0, asked, got, none, err = time.time(), 0, 0, 0, 0
    out = dict(old)
    for k in keys:
        if time.time() - t0 > SECS:
            break
        sym = ysym(k)
        if not sym:
            continue
        asked += 1
        try:
            r = fetch(sym)
        except Exception as e:                       # noqa: BLE001 — 한 종목 실패로 멈추지 않는다
            err += 1
            if err <= 5:
                print(f"  {k} {sym}: {str(e)[:100]}", file=sys.stderr, flush=True)
            if err >= 30 and got == 0:
                break
            time.sleep(PAUSE * 4)
            continue
        if r:
            cur, q, y, px = r
            out[k] = {"cur": cur, "src": "yahoo", "ts": now.strftime("%Y-%m-%dT%H:%M"), "q": q, "y": y, **px}
            blank.pop(k, None)
            got += 1
        else:
            none += 1
            blank[k] = now.strftime("%Y-%m-%dT%H:%M")
            out.pop(k, None)                         # 추정이 사라졌으면 옛 값도 버린다
        time.sleep(PAUSE)
    print(f"물음 {asked:,} · 받음 {got:,} · 추정 없음 {none:,} · 오류 {err:,} · {time.time() - t0:.0f}초", flush=True)
    if asked >= 50 and got == 0:
        print("::error::하나도 못 받았다 — 야후가 막았거나 응답 형식이 바뀌었다. 파일을 안 쓴다.", flush=True)
        sys.exit(1)
    cut = (now - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    out = {k: v for k, v in out.items() if (v.get("ts") or "") >= cut}
    OUT.write_text(json.dumps({"asof": now.strftime("%Y-%m-%d %H:%M UTC"),
                               "note": "다음 분기 매출 애널리스트 평균(야후 earningsTrend 0q·+1q). build.py attach_nq 가 가이던스 없는 회사에 「컨센」으로 붙인다.",
                               "stocks": out,
                               "none": {k: v for k, v in blank.items() if k in caps}}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"→ {OUT.name} {len(out):,}종목", flush=True)


if __name__ == "__main__":
    main()
