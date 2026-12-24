"""말이 안 되는 GPM 을 비운다(12/22 회원님 "못 채운 곳 전부 다 GPM 채워봐" 때 원문 대조로 찾음) — build.load_fin 이 채우기 앞뒤로 부른다.

- 100% 를 넘는 칸: 원가가 음수일 수는 없다. 연간에서 앞 분기를 뺄 때 기준이 달랐던 칸이다(풀트럭얼라이언스 4분기 189%).
- 다른 분기는 90% 아래인데 혼자 100% 인 칸(세리아 3분기): 원가 줄을 못 받아 매출이 그대로 총이익이 됐다.
- 일본·홍콩에서 혼자 -100% 밑인 칸: 같은 까닭.
- 홍콩 A+H 회사 중 1·3분기 보고와 반기·연간 보고의 毛利 기준이 다른 해(화넝전력 14·64·-35·110%): 석 달치를 그대로 낸 1분기만 남긴다.
"""
from datetime import date


def ratio(p):
    return p["gpr"] if p.get("gpr") is not None else p["gp"] / p["rev"] if p.get("gp") is not None and p.get("rev") else None


def _drop(p):
    p.pop("gp", None)
    p.pop("gpr", None)


def clean(points, low=False):
    """비운 칸 수. low: 혼자 -100% 밑인 칸도 비운다(미국은 막 팔기 시작한 회사가 실제로 그렇다)."""
    ps = [(p, g) for p in points if (g := ratio(p)) is not None]
    if not ps:
        return 0
    mid = sorted(g for _, g in ps)[len(ps) // 2]
    bad = [p for p, g in ps if g > 1.0005 or g > .9995 and mid < .9 or low and g < -1 and mid > 0]
    if low and mid > .1:                           # 바로 앞뒤가 100% 넘던 칸과 짝인 마이너스(차이나타워 143% 다음 -97%)
        ids = {id(p) for p in bad}
        ps.sort(key=lambda x: x[0].get("end") or "")
        bad += [p for i, (p, g) in enumerate(ps) if g < -.3 and id(p) not in ids and any(id(q) in ids for q, _ in ps[max(0, i - 1):i + 2])]
    for p in bad:
        _drop(p)
    return len(bad)


def mixed(points, cum):
    """홍콩: 누계 GPM 이 석 달 → 반년 → 아홉 달에서 15%p 넘게 갔다가 되돌아온 해의 2·3·4분기를 비운다."""
    by, n = {}, 0
    for k, v in cum.items():
        a, b = k.split("/")
        if v.get("毛利") is not None and v.get("营业额"):
            m = round((date.fromisoformat(b) - date.fromisoformat(a)).days / 30.4)
            by.setdefault(a, {})[m] = (b, v["毛利"] / v["营业额"])
    out = set()
    for m in by.values():
        r = [m[i][1] for i in (3, 6, 9, 12) if i in m]
        if any(abs(r[i] - r[i - 1]) > .15 and abs(r[i + 1] - r[i]) > .15 and (r[i] - r[i - 1]) * (r[i + 1] - r[i]) < 0 for i in range(1, len(r) - 1)):
            out |= {b for i, (b, _) in m.items() if i != 3}
    for p in points:
        if p.get("end") in out and ratio(p) is not None:
            _drop(p)
            n += 1
    return n
