"""주요 주주 조각 합치기 — 세션에서 MCP 로 뜬 조각(JSON)들을 data/holders.json 에 합친다.

쓰는 법: python tools/ai/holders_merge.py 조각1.json 조각2.json …
조각 꼴: {"co": {key: {"asof", "prev"?, "rows": [{"n","p","d"?,"f"?,"new"?,"v"?}]}}, "skip": {...}}
검사(지어 넣은 값·깨진 값을 거른다): 지분율 0~100, 합계 100 이하, 줄 6개 이하(공동창업자가 다른 가문이면 창업자 줄이 여럿일 수 있다),
d 는 −100~100, asof 는 YYYY-MM-DD. 걸린 회사는 싣지 않고 이유를 찍는다. 의도 docs/intent/shareholders.md
"""
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "data" / "holders.json"
DATE = re.compile(r"^\d{4}-\d\d-\d\d$")


def check(v):
    rows = v.get("rows") or []
    if not rows:
        return "줄 없음"
    if len(rows) > 6:
        return "줄 6개 넘음"
    if v.get("asof") and not DATE.match(v["asof"]):
        return "asof 날짜 꼴 아님"
    if v.get("prev") and not DATE.match(v["prev"]):
        return "prev 날짜 꼴 아님"
    tot = 0
    for r in rows:
        p = r.get("p")
        if not isinstance(p, (int, float)) or not 0 < p <= 100 or not r.get("n"):
            return "지분율·이름 이상: %r" % r
        tot += p
        d = r.get("d")
        if d is not None and (not isinstance(d, (int, float)) or abs(d) > 100):
            return "변화 이상: %r" % r
        if r.get("v") is not None and not 0 < r["v"] <= 100:
            return "의결권 이상: %r" % r
    if tot > 100.5:
        return "합계 100%% 넘음(%.1f)" % tot
    return None


def main(paths):
    cur = json.load(open(OUT, encoding="utf-8"))
    co = cur.setdefault("co", {})
    add = bad = 0
    for p in paths:
        part = json.load(open(p, encoding="utf-8"))
        for k, v in (part.get("co") or {}).items():
            why = check(v)
            if why:
                print("버림", k, why)
                bad += 1
                continue
            v["rows"] = sorted(v["rows"], key=lambda r: -r["p"])
            # 뱅가드는 2026년부터 13G 신고 주체가 Vanguard Group → Vanguard Capital Management 로 바뀌어
            # 줄어 보인다(실제 매도가 아닐 수 있다 — STX −5.95 등). 그 줄의 변화는 비운다.
            for r in v["rows"]:
                if k.startswith("us:") and "뱅가드" in r["n"]:
                    r.pop("d", None)
            co[k] = {x: v[x] for x in ("asof", "prev", "rows") if v.get(x)}
            add += 1
    cur["co"] = dict(sorted(co.items()))
    OUT.write_text(json.dumps(cur, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("실음 %d · 버림 %d · 전체 %d곳" % (add, bad, len(co)))


if __name__ == "__main__":
    main(sys.argv[1:])
