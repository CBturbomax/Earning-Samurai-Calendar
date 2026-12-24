# -*- coding: utf-8 -*-
"""
미국 현금흐름 수집 — 조정 EBITDA · FCF · FCF−SBC 마진 차트용(회원님 12/17 로블록스).

영업이익이 늘 적자인 회사(로블록스)는 영업이익률 선이 뜻이 없다. 그래서 상세창 실적 차트 밑에
세 선을 하나 더 그린다 — 조정 EBITDA %, FCF %, FCF−SBC %(최근 4분기 합 기준). 그 재료를 받는다.

출처: SEC XBRL companyfacts(회사당 한 번). 현금흐름 항목은 10-Q 에 **누적치(YTD)** 로만 실리므로
scrape_fin.quarters() 로 분기 값을 되살린다(9개월 − 6개월 = 3분기).

  ocf   영업활동 현금흐름          NetCashProvidedByUsedInOperatingActivities
  capex 설비투자(+ 자체 개발 소프트웨어)  PaymentsToAcquirePropertyPlantAndEquipment (+ PaymentsToDevelopSoftware)
  sbc   주식보상비                  ShareBasedCompensation
  da    감가상각비                  DepreciationDepletionAndAmortization 외
  drev  이연매출 증감(부킹 회사만)    IncreaseDecreaseInDeferredRevenue
  dcost 이연원가 증감(부킹 회사만)    IncreaseDecreaseInDeferredCharges

FCF = ocf − capex(회원님 그림 1Q21 142·91 과 맞음). 계산과 대상 고르기는 build.py 가 한다.

결과: data/cashflow.json  {"v", "updated", "stocks": {티커: {"ts", "last", "tags", "q": [[종료일, ocf, capex, sbc, da(, drev, dcost)]...]}}}
"""
import gzip
import json
import os
import sys
import time
import http.client
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from scrape_fin import FACTS, SEC_UA, TICKERS, Throttled, cik_of, get, quarters, targets

HERE = Path(__file__).parent
OUT = HERE / "data" / "cashflow.json"
FIN = HERE / "data" / "financials.json"
CF_VER = 1
SECS = float(os.environ.get("CF_SECS", "1200"))       # 이 실행이 쓸 시간(초) — 다음 실행이 이어 받는다
GAP = float(os.environ.get("CF_GAP", "0.15"))          # 요청 사이 쉼(SEC 한도 초당 10건의 절반 아래)
STALE_DAYS = 45                                        # 새 분기가 없어도 이만큼 지나면 다시(정정 반영)

# 부킹(매출 + 이연매출 증감)을 회사가 주 지표로 내는 곳 — 분모를 부킹으로(회원님 12/17). build.py 의 MG_BOOK 와 같은 목록.
BOOKINGS = {"RBLX"}

TAGS = {
    "ocf": ["NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "ppe": ["PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets"],
    "sw": ["PaymentsToDevelopSoftware", "PaymentsForSoftware"],
    "sbc": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
    "da": ["DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet",
           "DepreciationAndAmortization", "DepreciationAmortizationAndOther"],
    "dep": ["Depreciation"],
    "amo": ["AmortizationOfIntangibleAssets"],
    "drev": ["IncreaseDecreaseInContractWithCustomerLiability", "IncreaseDecreaseInDeferredRevenue"],
    "dcost": ["IncreaseDecreaseInDeferredCharges", "IncreaseDecreaseInDeferredCostsOfRevenue"],
}


def facts_of(cik):
    """companyfacts 를 gzip 으로 받는다(큰 회사는 풀면 수십 MB). 404 면 None."""
    req = urllib.request.Request(FACTS.format(cik=cik), headers={
        "User-Agent": SEC_UA, "Accept": "application/json", "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            return json.loads(raw.decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise Throttled(f"HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException) as e:
        raise Throttled(str(e))


def best(gaap, names):
    """여러 이름 중 **가장 최근까지·가장 많이** 이어진 줄을 뼈대로, 빈 분기만 다음 줄로 메운다.
    줄마다 정의가 조금씩 다를 수 있어 앞선 이름을 무조건 쓰지 않는다(옛 이름에서 새 이름으로 갈아탄 회사)."""
    got = []
    for nm in names:
        u = ((gaap.get(nm) or {}).get("units") or {}).get("USD") or []
        if not u:
            continue
        q, _a = quarters(u)
        if q:
            got.append((max(q), len(q), nm, q))
    got.sort(reverse=True)
    out, used = {}, []
    for _e, _n, nm, q in got:
        add = {k: v[0] for k, v in q.items() if k not in out}
        if add:
            used.append(nm)
            out.update(add)
    return out, used


def near(series, end, days=7):
    """종료일이 하루이틀 어긋난 같은 분기(52/53주 회계력·태그마다 다른 날짜)."""
    if end in series:
        return series[end]
    e0 = date.fromisoformat(end)
    for k, v in series.items():
        if abs((date.fromisoformat(k) - e0).days) <= days:
            return v
    return None


def collect(sym, cik):
    f = facts_of(cik)
    if not f:
        return None
    gaap = (f.get("facts") or {}).get("us-gaap") or {}
    s, tags = {}, {}
    for k, names in TAGS.items():
        if k in ("drev", "dcost") and sym not in BOOKINGS:
            continue
        s[k], tags[k] = best(gaap, names)
    if not s["ocf"]:
        return {"q": [], "tags": {}}
    rows = []
    for e in sorted(s["ocf"]):
        ocf = s["ocf"][e]
        ppe = near(s["ppe"], e)
        if ppe is None:
            continue                                     # 설비투자를 모르면 FCF 를 지어내지 않는다
        sw = near(s["sw"], e) if "PaymentsToAcquireProductiveAssets" not in tags["ppe"] else None
        capex = ppe + (sw or 0)
        sbc = near(s["sbc"], e)
        da = near(s["da"], e)
        if da is None:
            dep = near(s["dep"], e)
            if dep is not None:
                da = dep + (near(s["amo"], e) or 0)
        r = [e, round(ocf), round(capex), None if sbc is None else round(sbc), None if da is None else round(da)]
        if sym in BOOKINGS:
            dr, dc = near(s["drev"], e), near(s["dcost"], e)
            r += [None if dr is None else round(dr), None if dc is None else round(dc)]
        rows.append(r)
    return {"q": rows, "tags": {k: v for k, v in tags.items() if v}}


def main():
    t0 = time.time()
    old = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8")).get("stocks", {})
        except (ValueError, OSError):
            pass
    fin = json.loads(FIN.read_text(encoding="utf-8")).get("stocks", {})
    caps = targets()
    only = [a.upper() for a in sys.argv[1:] if not a.startswith("-")]
    # 분기 실적이 있는 미국 회사만(달러·SEC). 받은 실적의 최신 분기보다 현금흐름이 뒤처지면 다시 받는다.
    univ = only or [s for s, r in fin.items() if r.get("freq") == "Q" and r.get("cur") == "USD" and r.get("src") == "sec"]
    now = datetime.now(timezone.utc)

    def due(s):
        o = old.get(s)
        if not o:
            return 0
        last_fin = max((p.get("end") or "" for p in fin.get(s, {}).get("points") or []), default="")
        if last_fin and last_fin > (o.get("last") or ""):
            # 새 분기가 실적에 들어왔다 — 10-Q 의 현금흐름표도 같은 날 나온다. 다만 하루 한 번까지만(아직 XBRL 에 없을 수 있다)
            try:
                if now - datetime.fromisoformat(o["ts"]).replace(tzinfo=timezone.utc) < timedelta(hours=12):
                    return None
            except (KeyError, ValueError):
                pass
            return 1
        try:
            age = now - datetime.fromisoformat(o["ts"]).replace(tzinfo=timezone.utc)
        except (KeyError, ValueError):
            return 2
        return 2 if age > timedelta(days=STALE_DAYS) else None

    pend = [(due(s), -(caps.get(s, (0, 0))[0] or 0), s) for s in univ]
    pend = [p for p in pend if p[0] is not None or only]
    pend.sort(key=lambda p: (p[0] or 0, p[1]))
    print(f"  대상 {len(univ):,}곳 중 받을 것 {len(pend):,}곳 (가진 것 {len(old):,})", flush=True)

    cikmap = {v["ticker"].upper(): v["cik_str"] for v in get(TICKERS, SEC_UA).values()}
    stocks = dict(old)
    done = fail = streak = tried = 0
    for _d, _c, sym in pend:
        if time.time() - t0 > SECS:
            break
        tried += 1                                   # CIK 없는 회사(상장폐지·합병 — WBD·KVUE 등 97곳)·깨진 회사도 '본 것'으로 센다
        cik = cik_of(cikmap, sym)
        if not cik:
            continue
        try:
            rec = collect(sym, cik)
            streak = 0
        except Throttled as e:
            fail += 1
            streak += 1
            print(f"    {sym} SEC 가 막았다: {e}", file=sys.stderr, flush=True)
            if streak >= 5:
                print("  연속 다섯 번 막혔다 — 이번 실행은 접는다", file=sys.stderr)
                break
            time.sleep(5 * streak)
            continue
        except Exception as e:                       # noqa: BLE001 — 한 회사가 깨져도 나머지는 간다
            print(f"    {sym} 실패: {e!r}", file=sys.stderr)
            continue
        if rec is None:
            rec = {"q": [], "tags": {}}
        rec["ts"] = now.strftime("%Y-%m-%dT%H:%M")
        rec["last"] = rec["q"][-1][0] if rec["q"] else ""
        stocks[sym] = rec
        done += 1
        if done % 100 == 0:
            print(f"  {done}곳 · {int(time.time() - t0)}초", flush=True)
        time.sleep(GAP)
    OUT.write_text(json.dumps({"v": CF_VER, "updated": now.strftime("%Y-%m-%dT%H:%M"), "stocks": stocks},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # 남음 = 시간이 모자라 아예 못 본 회사만. 예전엔 CIK 없는 97곳이 늘 남아 이어달리기가 30초마다 끝없이 돌았다(12/17).
    left = len(pend) - tried
    print(f"  받음 {done} · 막힘 {fail} · 남음 {max(0, left)} · {int(time.time() - t0)}초")
    gho = os.environ.get("GITHUB_OUTPUT")
    if gho:
        with open(gho, "a") as fh:
            fh.write(f"updated={done}\nleft={max(0, left)}\n")


if __name__ == "__main__":
    main()
