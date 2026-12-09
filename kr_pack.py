# -*- coding: utf-8 -*-
"""
한국 회사 실적 묶기 — 회원님 12/9 ("일단 지난 실적 받는걸로 하고, API는 귀찮거든").

한국은 수집기가 없다. 실적은 대화 세션에서 MCP(StockNow 분기 손익 · DART 공시 목록)로 한 번 받아
날것(raw)을 data/kr_raw/ 에 두고, 이 스크립트가 사이트가 읽는 꼴로 바꾼다.

    python kr_pack.py            # data/kr_raw/*.json → data/financials_kr.json · data/earnings_kr.json

data/kr_raw/<코드>.json  {"code","name","sector","mkt":"KOSPI|KOSDAQ","cap_krw","basis","src",
                          "q":[{"end","fy","fq","rev","cost","gp","op","ni"}]}
data/kr_raw/dates.json    {"rows":[{"code","q":"3Q26","date","time","kind","rcept_no","upcoming"}]}

분기 이름은 기간 끝 달로 정한다(3월 끝 → 1Q, 12월 끝 → 4Q) — 사이트의 다른 시장과 같은 달력 분기.
숫자는 받은 그대로(원). 없는 분기는 만들지 않는다.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
RAW = HERE / "data" / "kr_raw"
Q_OF_MONTH = {3: 1, 6: 2, 9: 3, 12: 4}


def label_of(end: str):
    y, m = int(end[:4]), int(end[5:7])
    q = Q_OF_MONTH.get(m)
    return f"{q}Q{y % 100:02d}" if q else None


def companies():
    out = {}
    for p in sorted(RAW.glob("[0-9]*.json")):
        rec = json.loads(p.read_text(encoding="utf-8"))
        out[rec["code"]] = rec
    return out


def pack_fin(cos):
    stocks = {}
    for code, rec in cos.items():
        pts = []
        for r in sorted(rec.get("q") or [], key=lambda r: r["end"]):
            lab = label_of(r["end"])
            if not lab or r.get("rev") is None:
                continue
            pts.append({"label": lab, "end": r["end"], "rev": float(r["rev"]),
                        "opi": None if r.get("op") is None else float(r["op"]),
                        "ni": None if r.get("ni") is None else float(r["ni"]),
                        "gp": None if r.get("gp") is None else float(r["gp"])})
        if pts:
            stocks[f"kr:{code}"] = {"v": 2, "freq": "Q", "cur": "KRW",
                                    "src": "dart" if rec.get("src") == "dart12" else "stocknow",
                                    "basis": rec.get("basis", "CFS"), "points": pts, "gpv": 1}
    return stocks


def pack_rows(cos):
    p = RAW / "dates.json"
    rows = json.loads(p.read_text(encoding="utf-8")).get("rows", []) if p.exists() else []
    out = []
    for r in rows:
        c = cos.get(r["code"])
        if not c:
            continue
        lab = r.get("q") or ""
        out.append({"date": r["date"], "time": r.get("time"), "code": r["code"], "name": c["name"],
                    "q": lab, "kind": r.get("kind", ""), "sector": c.get("sector", ""),
                    "market": c.get("mkt", ""), "rcept_no": r.get("rcept_no"),
                    "upcoming": bool(r.get("upcoming"))})
    out.sort(key=lambda r: (r["date"], r["code"]))
    return out


def main():
    cos = companies()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    fin = pack_fin(cos)
    (HERE / "data" / "financials_kr.json").write_text(json.dumps(
        {"source": "StockNow 분기 손익(K-IFRS 연결) · MCP 로 한 번 받은 것", "note": "kr_pack.py 가 data/kr_raw 에서 만든다",
         "count": len(fin), "stocks": fin}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    rows = pack_rows(cos)
    days = sorted({r["date"] for r in rows})
    per = {}
    for r in rows:
        per[r["date"]] = per.get(r["date"], 0) + 1
    (HERE / "data" / "earnings_kr.json").write_text(json.dumps(
        {"v": 1, "source": "DART 공시(잠정실적·정기보고서 접수일)", "source_url": "https://dart.fss.or.kr",
         "range": [days[0], days[-1]] if days else [], "count": len(rows), "ok_days": days, "per_day": per,
         "companies": {c: {"name": r["name"], "sector": r.get("sector", ""), "mkt": r.get("mkt", ""),
                           "cap_krw": r.get("cap_krw")} for c, r in cos.items()},
         "ts": now, "rows": rows}, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"한국: 회사 {len(cos)} · 실적 {len(fin)} · 발표 행 {len(rows)}")


if __name__ == "__main__":
    main()
