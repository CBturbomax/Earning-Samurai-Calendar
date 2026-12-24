"""홍콩 회사의 빈 GPM — 이미 받아 둔 동방재부 손익표(financials_hk_em.json 의 cum: 毛利·营业额 누계)로 메운다(12/22).

매출은 stockanalysis·야후 값이고 동방재부는 전부 위안이라, **비율만** 옮긴다. 같은 기간인지는 매출끼리 대조해서 본다:
두 매출의 비(=환율)가 그 회사의 가운데 값에서 15% 안쪽인 칸만 쓴다. 이미 GPM 이 있는 칸들과 가운데 차이가 2%p 를 넘으면 그 회사는 통째로 안 쓴다.
"""
from datetime import date


def _m(a, b):
    return round((date.fromisoformat(b) - date.fromisoformat(a)).days / 30.4)


def spans(cum):
    """누계 → {(끝, 몇 달): (매출, 毛利)}. 같은 시작일의 누계끼리 뺀 기간도 다 만든다."""
    by, out = {}, {}
    for k, v in cum.items():
        a, b = k.split("/")
        if v.get("毛利") is not None and v.get("营业额"):
            by.setdefault(a, {})[_m(a, b)] = (b, v["营业额"], v["毛利"])
    for m in by.values():
        for n, (b, r, g) in m.items():
            out[b, n] = (r, g)
            for k in (3, 6):
                if n - k in m:
                    out.setdefault((b, k), (r - m[n - k][1], g - m[n - k][2]))
    return out


def fill(points, cum):
    """빈 칸에 gpr 를 넣고 몇 칸 넣었는지 돌려준다."""
    sp = spans(cum)
    ps = [p for p in points if p.get("end") and p.get("rev")]
    if not sp or len(ps) < 2:
        return 0
    hit = []
    for i, p in enumerate(ps):
        q = ps[i - 1] if i else ps[1]
        n = 6 if abs((date.fromisoformat(p["end"]) - date.fromisoformat(q["end"])).days) > 150 else 3
        v = sp.get((p["end"], n))
        if v and v[0] > 0 and -1 <= v[1] / v[0] <= 1:
            hit.append((p, p["rev"] / v[0], v[1] / v[0]))
    if len(hit) < 2:
        return 0
    mid = sorted(h[1] for h in hit)[len(hit) // 2]
    hit = [h for h in hit if abs(h[1] / mid - 1) <= .15]
    old = lambda p: p["gp"] / p["rev"] if p.get("gp") is not None else p.get("gpr")
    d = sorted(abs(old(p) - g) for p, _, g in hit if old(p) is not None)
    if len(hit) < 2 or d and d[len(d) // 2] > .02 or sorted(h[2] for h in hit)[len(hit) // 2] > .995:   # 전부 100% = 원가를 안 적는 회사(풍력·대부)
        return 0
    n = 0
    for p, _, g in hit:
        if old(p) is None:
            p["gpr"] = round(g, 4)
            n += 1
    return n
