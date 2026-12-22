# -*- coding: utf-8 -*-
"""
유럽 피어 회사(companies_eu.py) — 분기(반기) 실적 · 다음 발표일 · 시총. 출처: stockanalysis.com
(회원님 12/9 · docs/intent/europe.md). 일본·홍콩을 받는 scrape_fin_intl.py 와 같은 곳·같은 읽기(parse)를 쓴다.

  data/financials_eu.json   {stocks: {eu:코드: {freq, cur, src, points:[{label,end,rev,opi,ni,gp}]}}}
                            반기만 이익을 내는 회사(로레알·에르메스 등)는 stockanalysis 가 반기로 준다 — build.py 의
                            pack_fin 이 점 사이가 반년이면 알아서 '반기'로 적는다.
  data/earnings_eu.json     {companies: {코드: {name, en, sector, cap, cur}}, rows: [다음 발표일]}
                            지난 발표일은 받을 곳이 없어 싣지 않는다(지어 넣지 않는다). 앞날만 '예정'으로.

못 받은 회사는 **지난번 값을 그대로 둔다**(조용한 0건 금지 — 받은 회사 수를 로그에 센다).
"""
import json
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import companies_eu
from scrape_fin_intl import Throttled, get, parse, unflatten, label_of

HERE = Path(__file__).parent
FIN_OUT = HERE / "data" / "financials_eu.json"
ERN_OUT = HERE / "data" / "earnings_eu.json"
SA_Q = "https://stockanalysis.com/quote/{sa}/financials/income-statement/__data.json?p=quarterly"   # 12/9 무렵 /financials/ 는 요약만 남았다(12/22)
SA_OV = "https://stockanalysis.com/quote/{sa}/__data.json"
PAUSE = 1.0
MON = {m: i + 1 for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                       "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}
DATE_TXT = re.compile(r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d{1,2}), (20\d\d)$")


def fetch(url):
    for wait in (0, 5, 20):
        if wait:
            time.sleep(wait)
        try:
            return get(url)
        except Throttled as e:
            print(f"    막힘({e}) — {wait}초 뒤 다시", file=sys.stderr)
    return None


def overview(txt):
    """개요 페이지 → (다음 발표일 'YYYY-MM-DD' 또는 '', 예상치인가, 시총, 통화). 못 찾으면 빈 값 — 지어내지 않는다."""
    body = json.loads(txt)
    found = {"date": "", "est": False, "cap": None, "cur": ""}

    def walk(o, key="", depth=0):
        if depth > 12:
            return
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "marketCap" and isinstance(v, (int, float)) and not found["cap"]:
                    found["cap"] = float(v)
                if k in ("curr", "currency") and isinstance(v, dict):
                    c = v.get("main") or v.get("financial")
                    if isinstance(c, str) and not found["cur"]:
                        found["cur"] = c
                walk(v, k, depth + 1)
        elif isinstance(o, list):
            for v in o:
                walk(v, key, depth + 1)
        elif isinstance(o, str) and "earn" in key.lower():
            m = DATE_TXT.match(o.strip())
            if m and not found["date"]:
                found["date"] = date(int(m.group(3)), MON[m.group(1)], int(m.group(2))).isoformat()
                found["est"] = "est" in key.lower()

    for node in body.get("nodes") or []:
        if isinstance(node, dict) and isinstance(node.get("data"), list):
            walk(unflatten(node["data"]))
    if not found["date"]:                       # 열쇠 이름을 못 맞혔을 때 — 'Earnings Date' 바로 뒤 날짜 글자
        m = re.search(r'Earnings[^"]{0,20}"\s*,\s*"(?:[^"]{0,10}")?\s*,?\s*"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}, 20\d\d)"', txt)
        if m:
            mm = DATE_TXT.match(m.group(1))
            found["date"] = date(int(mm.group(3)), MON[mm.group(1)], int(mm.group(2))).isoformat()
    return found


HAND = HERE / "data" / "eu_hand"


def _days(a, b):
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def merge_hand(code, rec):
    """data/eu_hand/<코드>.json(회사 발표에서 손으로 모은 2018~ 값, 백만 단위)을 stockanalysis 값과 합친다.
    - 분기(months 3): stockanalysis 에 없는 분기만 더한다(겹치면 stockanalysis 가 이긴다 — 날짜 20일 안이면 같은 분기).
    - 반기만 이익을 내는 회사: stockanalysis 가 반기로 준다. 그때는 손으로 모은 **분기 매출**을 points 로 세우고
      (영업이익은 비움 — 분기 이익은 발표가 없다), 반기 손익은 half 에 따로 둔다(상세창이 반기 차트를 하나 더 그린다).
      분기 매출도 안 내는 회사(론자)는 반기를 points 로 세운다 — half 까지 두면 같은 그림이 두 번 나온다.
    - "win": true — 손값이 이긴다(론자: 사업을 팔 때마다 회사가 기준을 바꿔 다시 냈는데 stockanalysis 는 그걸 섞고,
      다시 낸 반기는 빈칸으로 둔다). 손값 마지막 기간 **뒤** 새 반기는 stockanalysis 로 저절로 이어진다.
    - "marks": [[기간, 사건 이름]] · "yoyo": {기간: 비율|null} — 기준이 바뀐 자리 점선과, 같은 기준끼리 견준 전년비."""
    try:
        h = json.loads((HAND / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return rec
    mul = 1e6 if (h.get("unit") or "million") == "million" else 1.0
    def pt(x):
        f = lambda v: None if v is None else float(v) * mul
        return {"label": label_of(x["end"]), "end": x["end"], "rev": f(x.get("rev")), "opi": f(x.get("op")),
                "ni": f(x.get("ni")), "gp": f(x.get("gp")), "hand": 1}
    hq = [pt(x) for x in h.get("periods") or [] if x.get("months") == 3 and x.get("rev") is not None]
    hh = [pt(x) for x in h.get("periods") or [] if x.get("months") == 6 and x.get("rev") is not None]
    rec = dict(rec or {"freq": "Q", "cur": h.get("cur", ""), "src": "hand", "gpv": 1, "points": []})
    sa = rec.get("points") or []
    win = bool(h.get("win"))
    if win:                          # 손값 마지막 기간 뒤 것만 받는다
        last = max((x["end"] for x in h.get("periods") or []), default="")
        sa = [p for p in sa if p["end"] > last and _days(p["end"], last) > 20]
        rec["src"] = "hand"
    ends = sorted(p["end"] for p in sa)
    gaps = sorted(_days(a, b) for a, b in zip(ends, ends[1:]))
    semi = bool(gaps) and 150 <= gaps[len(gaps) // 2] <= 220 or (win and not hq)
    def union(base, extra):
        out = list(base)
        for e in extra:
            if not any(_days(e["end"], b["end"]) <= 20 for b in base):
                out.append(e)
        return sorted(out, key=lambda p: p["end"])
    if semi:
        rec["half"] = union(sa, hh)
        if len(hq) >= 4:
            rec["points"] = [dict(p, opi=None, ni=None) for p in sorted(hq, key=lambda p: p["end"])]
            rec["qrev_only"] = 1
        else:
            rec["points"] = rec.pop("half")
    else:
        rec["points"] = union(sa, hq)
    rec["hand_basis"] = h.get("basis", "")
    for f_ in ("marks", "yoyo"):
        if h.get(f_):
            rec[f_] = h[f_]
    return rec


def load(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main():
    old_fin = load(FIN_OUT).get("stocks", {})
    old_ern = load(ERN_OUT)
    old_cos = old_ern.get("companies", {})
    old_rows = {r["code"]: r for r in old_ern.get("rows", [])}
    fin, cos, rows = {}, {}, []
    ok_fin = ok_ov = 0
    today = date.today().isoformat()
    for code, c in companies_eu.COMPANIES.items():
        k = "eu:" + code
        rec = None
        txt = fetch(SA_Q.format(sa=c["sa"]))
        if txt:
            try:
                got, cur = parse(txt)
            except (ValueError, TypeError) as e:
                got, cur = {}, ""
                print(f"  ! {code} 실적 못 읽음: {e}")
            if got:
                rec = {"freq": "Q", "cur": cur, "src": "sa", "gpv": 1,
                       "points": [{"label": label_of(e), "end": e, "rev": v[0], "opi": v[1], "ni": v[2], "gp": v[3]}
                                  for e, v in sorted(got.items())]}
                ok_fin += 1
        # 못 받았으면 지난 값. 지난 값도 없으면 손으로 모은 값만이라도 싣는다(론자).
        fin[k] = merge_hand(code, rec) if rec else (old_fin.get(k) or merge_hand(code, None))
        time.sleep(PAUSE)
        ov = None
        txt = fetch(SA_OV.format(sa=c["sa"]))
        if txt:
            try:
                ov = overview(txt)
                ok_ov += 1
            except (ValueError, TypeError) as e:
                print(f"  ! {code} 개요 못 읽음: {e}")
        time.sleep(PAUSE)
        prev = old_cos.get(code, {})
        cur = (rec or {}).get("cur") or (ov or {}).get("cur") or prev.get("cur", "")
        cos[code] = {"name": c["name"], "en": c["en"], "sector": c["sector"], "cur": cur,
                     "cap": (ov or {}).get("cap") or prev.get("cap")}
        nd = (ov or {}).get("date") or ""
        if nd and nd >= today:
            rows.append({"date": nd, "code": code, "name": c["en"], "sector": c["sector"], "upcoming": True,
                         "est": bool((ov or {}).get("est"))})
        elif not ov and code in old_rows and old_rows[code]["date"] >= today:
            rows.append(old_rows[code])
        last = (fin[k] or {}).get("points", [{}])[-1] if fin.get(k) else {}
        print(f"  {code:6s} {c['name']:10s} 실적 {'받음' if rec else '못 받음(지난 값)'}"
              f" {len((fin[k] or {}).get('points') or [])}점 ~{last.get('end', '')} · 다음 발표 {nd or '-'}")
    fin = {k: v for k, v in fin.items() if v}
    print(f"유럽: 실적 {ok_fin}/{len(companies_eu.COMPANIES)} · 개요 {ok_ov}/{len(companies_eu.COMPANIES)} · 다음 발표일 {len(rows)}")
    if ok_fin == 0 and ok_ov == 0:
        print("::error::유럽 — 하나도 못 받았다(막혔거나 주소가 바뀜). 지난 파일을 그대로 둔다.")
        sys.exit(1)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    FIN_OUT.write_text(json.dumps({"source": "stockanalysis.com (유럽 피어, scrape_eu.py)", "ts": now,
                                   "count": len(fin), "stocks": fin}, ensure_ascii=False, separators=(",", ":")),
                       encoding="utf-8")
    ERN_OUT.write_text(json.dumps({"source": "stockanalysis.com 개요 페이지의 다음 발표일 (scrape_eu.py)", "ts": now,
                                   "companies": cos, "rows": sorted(rows, key=lambda r: (r["date"], r["code"]))},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
    # 발표일은 받았는데 실적만 0곳 — 주소가 바뀐 것이다(12/9~12/21 에 열흘 넘게 이랬는데 초록불이라 몰랐다).
    # 파일은 저장하고(발표일은 새 것이다) 단계만 빨갛게 끝낸다 — eu.yml 의 저장 단계는 always() 다.
    if ok_fin < len(companies_eu.COMPANIES) // 2:
        print(f"::error::유럽 실적 — {ok_fin}곳만 받았다. stockanalysis 손익 페이지 주소나 모양을 확인할 것(SA_Q).")
        sys.exit(1)


if __name__ == "__main__":
    main()
