"""일본 회사 GPM — 결산단신 첨부 손익계산서에서 매출총이익(없으면 매출 − 매출원가)을 읽어 분기로 되돌린다(12/22 회원님 "일본회사도 마찬가지").

발표 당일 수집(scrape_fin_jp.py)은 요약 장만 봐서 매출총이익이 없고, 서버의 옛 자료(financials_jp_old.json)는 이름 넷·연결만 본다.
그래서 여기서 따로 읽는다: 개별 재무제표만 내는 회사, 건설(완성공사총이익), 소매(영업총이익), 원가만 적는 회사까지.
2024년부터 중간기(2분기) 첨부의 문맥 이름이 `InterimDuration` 이다(Current 가 안 붙는다) — 이걸 몰라 2분기가 통째로 비었다.

    python scrape_gp_jp.py            # TDnet 최근 GP_DAYS 일의 결산단신 중 안 읽은 것만 → data/gp_jp.json
"""
import io
import json
import os
import re
import sys
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path

import scrape_fin_jp as F

OUT = Path(__file__).parent / "data" / "gp_jp.json"
DAYS = int(os.environ.get("GP_DAYS", "4"))
SECS = int(os.environ.get("GP_SECS", "1500"))
T0 = time.time()
CTX = re.compile(r"^(Current|Prior1|)(YTD|Year|Interim|AccumulatedQ[1-4])Duration(_NonConsolidatedMember|_ConsolidatedMember)?$")
CASH = re.compile(r"(qccf|accf|accs|cf\d\d|qncf|ancf|[a-z]cf)\d*-")
REV = ("NetSales", "OperatingRevenue1", "OperatingRevenue2", "OperatingRevenues", "RevenueIFRS", "Revenue2IFRS", "NetSalesIFRS", "OperatingRevenueIFRS",
       "OperatingRevenuesIFRS", "Revenue", "SalesRevenueIFRS", "NetSalesOfCompletedConstructionContractsCNS", "TotalNetRevenuesIFRS", "RevenuesUS",
       "NetSalesUS", "OperatingRevenueRWY", "GrossOperatingRevenue", "OperatingRevenueCMD", "OperatingRevenueELE", "OperatingRevenueGAS", "OperatingRevenueWAT", "BusinessRevenues", "RevenueFromExternalCustomersIFRS")
GROSS = {"gp": ("GrossProfit", "GrossProfitIFRS", "GrossProfitOrLossIFRS", "GrossProfitUS", "GrossProfitNet"),
         "ogp": ("OperatingGrossProfit", "OperatingGrossProfitIFRS", "OperatingGrossProfitNetGP"),
         "cns": ("GrossProfitOnCompletedConstructionContractsCNS",)}
COST = {"cost": ("CostOfSales", "CostOfSalesIFRS", "OperatingCost", "CostOfSalesUS", "CostOfRevenueIFRS", "CostOfSalesOfCompletedConstructionContractsCNS",
                 "OperatingCosts", "OperatingCostIFRS", "CostOfServicesIFRS", "CostOfRevenue", "CostOfRawMaterialsCOS"),
        "rwy": ("OperatingExpensesAndCostOfSalesOfTransportationRWY", "OperatingExpensesAndCostOfSalesOfTransportationOpeCFRWY")}
# 비용을 성질별로만 내는 회사(호야·DMG모리) — 원가 = 원재료비 + 재고 증감(비용 쪽 부호). 옛 소스는 -29%와 65%를 오갔다
MAT = {"7741", "6141"}
# 영업수익(임대·수수료 포함)과 매출액을 따로 적는 소매 — 소스가 3Q24 부터 둘을 섞어 매출이 틀어졌다(세븐앤아이 2,618 → 4,134 → 2,373).
# 매출 = 영업수익, 총이익 = 영업총이익으로 한 줄로 맞춘다(rec['v'] = 분기 영업수익).
OPR = {"3382", "8233", "8273"}
WAYS = ("gp", "ogp", "cns", "cost", "rwy")
# 원가 줄이 아예 없는데 다른 소스가 영업이익률이나 엉뚱한 값(163%·-28%)을 GPM 으로 준 회사 — 비운다(12/22 원문 대조)
NONE = {"4755", "2371", "9436", "547A", "7199", "471A", "7383", "5139", "9432", "4432", "5136", "4380", "6037"}


def pl_rows(blob):
    """결산단신 zip → {'시작/종료|C 또는 N': {항목: 값}} — 첨부의 기간 값 중 회원사·부문 축이 없는 것 전부(현금흐름 장은 뺀다)."""
    z = zipfile.ZipFile(io.BytesIO(blob))
    docs = {n: z.read(n).decode("utf-8", "replace") for n in z.namelist()
            if n.lower().endswith(("ixbrl.htm", ".xbrl")) and "Attachment" in n}
    per = {}
    for t in docs.values():
        for cid, body in F.CTX_RE.findall(t):
            d = {k.lower(): v for k, v in F.DATE_TAG.findall(body)}
            if d.get("startdate") and d.get("enddate"):
                per.setdefault(cid, d["startdate"] + "/" + d["enddate"])
    out = {}
    for n, t in docs.items():
        if CASH.search(n.rsplit("/", 1)[-1]):
            continue
        for attrs, inner in F.IX_FACT.findall(F.IX_EMPTY.sub("", t)):
            a = dict(F.IX_ATTR.findall(attrs))
            cid, unit = a.get("contextRef") or "", a.get("unitRef") or ""
            m = CTX.match(cid)
            if not m or cid not in per or a.get("xsi:nil") == "true" or "ecimal" in unit or "Shares" in unit:
                continue
            dg = re.sub(r"[^\d.-]", "", F.TAGS.sub("", inner))
            if not re.fullmatch(r"-?\d+(\.\d+)?", dg or ""):
                continue
            v = float(dg) * 10 ** int(a.get("scale") or 0) * (-1 if a.get("sign") == "-" else 1)
            name = (a.get("name") or "").rsplit(":", 1)[-1]
            out.setdefault(per[cid] + ("|N" if m.group(3) == "_NonConsolidatedMember" else "|C"), {}).setdefault(name, v)
    return out


def gross(d, way):
    """한 기간의 항목들 → (매출, 매출총이익). 그 방법으로 못 구하면 None."""
    def first(ns):
        return next((d[n] for n in ns if n in d), None)
    rev = first(REV)
    if way == "opr":
        rev, g, c = d.get("OperatingRevenue1"), d.get("OperatingGrossProfit"), d.get("CostOfSales")
        if rev is None and d.get("NetSales") and d.get("OperatingRevenue2"):
            rev = d["NetSales"] + d["OperatingRevenue2"]
        g = g if g is not None else rev - c if rev and c else None
        return (rev, g) if rev and g is not None else None
    if way == "mat":
        c = d.get("RawMaterialsAndConsumablesUsedIFRS")
        g = next((v for k, v in d.items() if k.startswith("ChangesIn") and ("WorkInProgress" in k or "WorkInProces" in k)), 0)
        return (rev, rev - c - g) if c and rev else None
    if way in GROSS:
        g = first(GROSS[way])
        return (rev, g) if g is not None and rev else None
    c = first(COST[way])
    return (rev, rev - c) if c is not None and rev else None


def months(a, b):
    return round((date.fromisoformat(b) - date.fromisoformat(a)).days / 30.4)      # 20일 마감 회사(2/21~5/20)도 석 달로


def quarters(cum):
    """{'시작/종료': [매출, 총이익]} 누계 → {분기 종료일: GPM}. 석 달치는 그대로, 나머지는 앞 누계를 뺀다."""
    by, q = {}, {}
    for k, v in cum.items():
        a, b = k.split("/")
        by.setdefault(a, {})[months(a, b)] = (b, v)
    for m in by.values():
        for n, (b, (rv, g)) in m.items():
            if n != 3:
                if n - 3 not in m or b in q:
                    continue
                p = m[n - 3][1]
                d = rv - p[0]
                if d <= 0 or d < .65 * p[0] / ((n - 3) / 3) and abs((g - p[1]) / d - g / rv) > .2:
                    continue                      # 사업을 떼어 내고 누계를 다시 쓴 해(레조낙 3Q26: 64%) — 뺄셈이 안 맞는다
                rv, g = d, g - p[1]
            if rv > 0 and -1 <= g / rv <= 1:
                q[b] = round(g / rv, 4)
    return q


def add(rec, rows, code=""):
    """새 결산단신 한 장을 그 회사 기록에 더한다. rec = {q: 분기 GPM, c: 최근 누계, w: 방법('Cgp' 따위)}."""
    side = "C" if any(k.endswith("|C") and any(n in d for n in REV) for k, d in rows.items()) else "N"
    old = rec.get("w") or ""
    if old and old[0] != side:                    # 연결을 새로 내거나 그만둔 회사 — 두 기준의 누계를 서로 빼지 않는다
        rec["c"] = {}
    ways = ["mat"] if code in MAT else ["opr"] if code in OPR else [old[1:], *WAYS] if old else WAYS
    for w in ways:
        got = {k[:-2]: g for k, d in rows.items() if k[-1] == side and (g := gross(d, w))}
        if got:
            break
    else:
        return False
    rec["w"] = side + w
    c = rec.setdefault("c", {})
    for k, v in got.items():
        c.setdefault(k, list(v))                  # 처음 낸 값 — 다음 해 서류의 전년 칸(다시 쓴 값)과 섞지 않는다
    top = max(k[-10:] for k in c)
    rec["c"] = {k: v for k, v in sorted(c.items()) if k[-10:] >= f"{int(top[:4]) - 2}{top[4:]}"}
    rec["q"] = dict(sorted({**quarters(rec["c"]), **rec.get("q", {})}.items()))
    if code in OPR:
        rec["v"] = dict(sorted({**revs(rec["c"]), **rec.get("v", {})}.items()))
    return True


def revs(cum):
    """누계 → {분기 종료일: 매출}."""
    by = {}
    for k, v in cum.items():
        a, b = k.split("/")
        by.setdefault(a, {})[months(a, b)] = (b, v[0])
    return {b: v - (m[n - 3][1] if n > 3 else 0) for m in by.values() for n, (b, v) in m.items() if n == 3 or n - 3 in m}


def put(points, code, q, rev=None):
    """build.load_fin 이 부른다 — 빈 분기를 채우고, 원문과 크게 다른 칸은 원문으로 바꾼다.
    바꾸는 조건: 다른 분기는 두 값이 같은 회사(가운데 차이 1%p 안)인데 이 칸만 3%p 넘게 다르고, 앞뒤 1년 원문 값과도 더 멀 때."""
    from scrape_gp_us import fill
    if code in NONE or code in MAT:
        for p in points:
            p.pop("gp", None)
            p.pop("gpr", None)
    if code in NONE:
        return 0
    if code in OPR:                               # 매출부터 바로잡고, 원문이 있는 분기의 GPM 은 원문으로
        for p in points:
            p.pop("gp", None)
            p.pop("gpr", None)
            v = next((v for e, v in (rev or {}).items() if p.get("end") and abs((date.fromisoformat(e) - date.fromisoformat(p["end"])).days) <= 10), None)
            if v and p.get("rev") and abs(p["rev"] / v - 1) > .02:
                p["rev"] = v
    day = {e: date.fromisoformat(e) for e in q}
    both = []
    for p in points:
        g = p.get("gpr") if p.get("gpr") is not None else p["gp"] / p["rev"] if p.get("gp") is not None and p.get("rev") else None
        e = min(day, key=lambda e: abs((day[e] - date.fromisoformat(p["end"])).days)) if g is not None and p.get("end") and day else None
        if e and abs((day[e] - date.fromisoformat(p["end"])).days) <= 10:
            both.append((p, g, e))
    n, dif = 0, sorted(abs(g - q[e]) for _, g, e in both)
    if len(dif) >= 5 and dif[len(dif) // 2] < .01:
        for p, g, e in both:
            near = sorted(v for k, v in q.items() if k != e and abs((day[k] - day[e]).days) < 400)
            mid = near[len(near) // 2] if near else q[e]
            if abs(g - q[e]) > .03 and abs(g - mid) > abs(q[e] - mid):
                p.pop("gp", None)
                p["gpr"] = q[e]
                n += 1
    fill(points, q)
    return n


def main():
    try:
        db = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        db = {"stocks": {}, "docs": []}
    seen, st, n, fail = set(db["docs"]), db["stocks"], 0, 0
    todo = []
    for back in range(DAYS, -1, -1):              # 오래된 날부터 — 정정 전 첫 값이 먼저 들어간다
        day = (date.today() - timedelta(days=back)).isoformat()
        try:
            todo += [r for r in F.announcements(day) if r["zip"] not in seen]
        except F.Throttled as e:
            print(f"  ! {day} 목록 실패: {e}")
    print(f"안 읽은 결산단신 {len(todo)}건")
    for r in todo:
        if time.time() - T0 > SECS or fail >= 8:
            print("시간이 다 됐거나 막혔다 — 다음에 이어서")
            break
        try:
            blob = F.get("https://www.release.tdnet.info/inbs/" + r["zip"], binary=True)
            rows = pl_rows(blob) if blob else {}
            fail = 0
        except (F.Throttled, zipfile.BadZipFile) as e:
            fail += 1
            print(f"  ! {r['code']}: {e}")
            continue
        db["docs"].append(r["zip"])
        rec = st.get(r["code"]) or {"q": {}}
        if rows and add(rec, rows, r["code"]):
            st[r["code"]] = rec
            n += 1
        time.sleep(F.PAUSE)
    db["docs"] = db["docs"][-6000:]
    db["note"] = "scrape_gp_jp.py — q: 분기 종료일별 GPM, c: 최근 누계 [매출, 총이익], w: 읽는 방법(C 연결·N 개별 + gp/ogp/cns/cost/rwy)"
    OUT.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"일본 GPM: 새로 {n}장 · {len(st)}곳")


if __name__ == "__main__":
    sys.exit(main())
