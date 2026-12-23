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


def pack_seg(cos=None):
    """data/kr_raw/seg/<코드>.json → data/segments_kr.json {stocks:{kr:코드:{seg:{names,pts},geo:{names,pts}}}}
    pts 는 [분기 이름, 값...](names 순서, 원). 분기는 시간순."""
    out = {}
    def order(lab):
        return (int(lab[2:]), int(lab[0]))
    for p in sorted((RAW / "seg").glob("[0-9]*.json")):
        rec = json.loads(p.read_text(encoding="utf-8"))
        if cos is not None and rec["code"] not in cos:      # 목록에서 뺀 회사(raw 만 남은 것)는 싣지 않는다
            continue
        one = {}
        gu = rec.get("geo_usd")                                   # 회원님이 준 USD 값 — DART 표가 없는 분기만 원화로 바꿔 채운다
        if gu:
            fx = json.loads((HERE / "data" / "fx_q.json").read_text(encoding="utf-8"))["rates"]["KRW"]
            g = rec.setdefault("geo", {"names": [], "q": {}})
            for nm, ln in gu.items():
                if not isinstance(ln, dict) or "usd" not in ln:
                    continue
                if nm not in g["names"]:
                    g["names"].append(nm)
                q0, y0 = int(ln["from"][0]), 2000 + int(ln["from"][2:])
                for n, v in enumerate(ln["usd"]):
                    i = y0 * 4 + q0 - 1 + n
                    lab, key = "%dQ%02d" % (i % 4 + 1, i // 4 % 100), "%d-%02d" % (i // 4, (i % 4 + 1) * 3)
                    r = fx.get(key) or fx[max(x for x in fx if x <= key)]
                    cell = g["q"].setdefault(lab, {})
                    if v is not None and cell.get(nm) is None:
                        cell[nm] = round(v * 1e6 * r)
            rest = gu.get("rest")                                 # 나머지 줄(국내) = 그 분기 연결 매출 − 채운 줄(해외)
            if rest:
                fin = json.loads((HERE / "data" / "financials_kr.json").read_text(encoding="utf-8"))["stocks"]
                rev = {p["label"]: p["rev"] for p in fin.get("kr:" + rec["code"], {}).get("points", [])}
                if rest["name"] not in g["names"]:
                    g["names"].insert(0, rest["name"])
                for lab, cell in g["q"].items():
                    o = cell.get(rest["of"])
                    if cell.get(rest["name"]) is None and o is not None and rev.get(lab) and rev[lab] > o:
                        cell[rest["name"]] = round(rev[lab] - o)
        for ax in ("seg", "geo", "ord"):
            g = rec.get(ax) or {}
            names, q = g.get("names") or [], g.get("q") or {}
            if len(names) < (1 if ax == "ord" else 2) or not q:   # 수주(ord)는 잔고 한 줄이어도 싣는다(삼성바이오 등, 12/17)
                continue
            # 누적에서 빼서 생긴 작은 음수(기준 차이)는 그리지 않는다
            pts = [[lab] + [(v if v is None or v >= 0 else None) for v in (q[lab].get(n) for n in names)]
                   for lab in sorted(q, key=order)]
            pts = [r for r in pts if any(v is not None for v in r[1:])]
            if len(pts) >= 2:
                one[ax] = {"names": names, "pts": pts}
                for k in ("ci", "marks"):                     # 색 번호 · 기준 바뀐 자리 점선(실리콘투 12/14) — 있으면 그대로 넘긴다
                    if g.get(k):
                        one[ax][k] = g[k]
        g = rec.get("geo2") or {}                             # 회사 IR 이 따로 낸 자세한 지역(휴젤 톡신·필러 — 공시엔 국내·국외뿐, 12/23)
        if g.get("names") and len(g.get("q") or {}) >= 2:      # 회사가 발표한 마이너스(재고 되사옴)는 그대로 둔다
            one["geo2"] = {"ax": g.get("ttl") or "지역", "names": g["names"],
                           "pts": [[lab] + [g["q"][lab].get(n) for n in g["names"]] for lab in sorted(g["q"], key=order)]}
            for k in ("ci", "marks", "yoyo", "fit", "ycap"):
                if g.get(k):
                    one["geo2"][k] = g[k]
        if one:
            out["kr:" + rec["code"]] = one
    return out


def pack_fcst(cos=None):
    """data/kr_raw/fcst.json → data/forecast_kr.json — 상세창 연간 표(직전 실적 · 당해 · 차기 · 차차기 컨센서스)."""
    p = RAW / "fcst.json"
    if not p.exists():
        return {}
    st = json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
    return {k: v for k, v in st.items() if cos is None or k in cos}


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
    seg = pack_seg(cos)
    (HERE / "data" / "segments_kr.json").write_text(json.dumps(
        {"source": "DART 정기보고서 영업부문 주석(K-IFRS 1108) — MCP 로 한 번 받은 것", "count": len(seg), "stocks": seg},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    fc = pack_fcst(cos)
    (HERE / "data" / "forecast_kr.json").write_text(json.dumps(
        {"source": "실적 DART · 컨센서스(MCP kr_consensus) — 한 번 받은 것", "count": len(fc), "stocks": fc},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"한국: 사업부 {len(seg)} · 연간 표 {len(fc)}")
    print(f"한국: 회사 {len(cos)} · 실적 {len(fin)} · 발표 행 {len(rows)}")


if __name__ == "__main__":
    main()
