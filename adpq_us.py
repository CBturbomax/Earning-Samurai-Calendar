# -*- coding: utf-8 -*-
"""메타 광고 노출량(Q)·광고 단가(P) 증가율 — 실적 보도자료(8-K EX-99.1)에서 분기마다 한 줄씩 잇는다(회원님 12/23).

회사가 보도자료에 글로 적는 값이라 XBRL 에는 없다. 옛 분기(1Q16~3Q26)는 실적 발표 콜 발언을 한 분기씩 대조해 넣었고,
새 분기는 scrape_pr_us.py(fresh.yml 3분 루프)가 돌 때마다 run() 이 접수번호가 바뀌었는지만 보고, 바뀌었으면 받아 읽는다.

4분기 보도자료에는 연간 값이 같이 적힌다("increased by 18% and 12% … for the fourth quarter and full year") — 먼저 나오는 쪽이 분기다.
그래도 잘못 읽으면 빈칸보다 나쁘므로 (1+Q)(1+P)−1 을 같은 글의 총매출 증가율과 견줘 6%p 넘게 어긋나면 싣지 않는다.
"""
import json
import os
import re
import time
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "data" / "adpq_us.json"
VER = 1          # 읽는 규칙을 고치면 올린다 — 못 읽은 보도자료를 다시 읽는다
TRIES = 5
SYM = "META"

ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4}
TITLE = re.compile(r"Reports\s+(First|Second|Third|Fourth)\s+Quarter\s+(?:and\s+Full\s+Year\s+)?(20\d\d)\s+Results", re.I)
MOVE = r"\s+(?:(increased|decreased)\s+by\s+(\d+)\s*%|(?:was|were|remained)\s+(?:relatively\s+)?(flat|unchanged))"
Q_RE = re.compile(r"ad\s+impressions\s+delivered\s+across\s+our\s+Family\s+of\s+Apps" + MOVE, re.I)
P_RE = re.compile(r"average\s+price\s+per\s+ad" + MOVE, re.I)
REV = re.compile(r"Revenue\s+was\s+\$.{0,120}?\b(increase|decrease)[sd]?\s+(?:of|by)\s+(\d+)\s*%", re.I)
REV_TAB = re.compile(r"\bRevenue\s*\$\s*([\d,]{5,})\s*\$\s*([\d,]{5,})")      # 맨 위 표: 이번 분기 · 전년 같은 분기


def _val(m):
    if m.group(3):
        return 0.0
    return (1 if m.group(1).lower() == "increased" else -1) * int(m.group(2)) / 100


def parse(txt):
    """보도자료 글 -> (분기, Q, P) 또는 (None, 까닭)."""
    t, q, p = TITLE.search(txt), Q_RE.search(txt), P_RE.search(txt)
    if not t:
        return None, "분기 제목을 못 찾음"
    if not q or not p:
        return None, "노출량·단가 문장을 못 찾음"
    qv, pv = _val(q), _val(p)
    tab, r = REV_TAB.search(txt), REV.search(txt)
    if tab:
        rv = int(tab.group(1).replace(",", "")) / int(tab.group(2).replace(",", "")) - 1
    elif r:
        rv = (1 if r.group(1).lower() == "increase" else -1) * int(r.group(2)) / 100
    else:
        return None, "검산할 매출 증가율을 못 찾음"
    if abs((1 + qv) * (1 + pv) - 1 - rv) > 0.06:
        return None, f"검산 실패 — Q {qv:+.0%} · P {pv:+.0%} 인데 매출 {rv:+.0%}"
    return (f"{ORD[t.group(1).lower()]}Q{t.group(2)[2:]}", qv, pv), ""


def _load(name):
    try:
        return json.loads((HERE / "data" / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def run(fetch):
    """fetch(접수번호) -> 보도자료 글. 새 접수번호가 없으면 요청을 한 번도 안 보낸다."""
    db = _load("adpq_us.json")
    rec = (db.get("stocks") or {}).get(SYM)
    if not rec:
        print("::warning::adpq_us.json 을 못 읽었다 — 건드리지 않는다")
        return
    seen, bad = rec.setdefault("seen", []), rec.setdefault("bad", {})
    accs = [((_load(n).get("stocks") or {}).get(SYM) or {}).get("acc") for n in ("live_us.json", "briefs_us.json")]
    changed = False
    for acc in dict.fromkeys(a.replace("-", "") for a in accs if a):
        key = f"{acc}|{VER}"
        if acc in seen or bad.get(key, 0) >= TRIES:
            continue
        got, why = parse(fetch(acc) or "")
        changed = True
        if not got:
            bad[key] = bad.get(key, 0) + 1
            print(f"::warning::{SYM} 광고 P·Q 를 못 읽음({acc}): {why}")
            continue
        lab, qv, pv = got
        by = {r[0]: r for r in rec["pts"]}
        by[lab] = [lab, qv, pv]
        rec["pts"] = sorted(by.values(), key=lambda r: (r[0][2:], r[0][0]))
        seen.append(acc)
        rec["ts"] = time.strftime("%Y-%m-%d")
        print(f"  {SYM} 광고 {lab}: 노출량 {qv:+.0%} · 단가 {pv:+.0%}")
    if changed:
        tmp = OUT.with_suffix(".tmp")
        tmp.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, OUT)
