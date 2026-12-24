#!/usr/bin/env python3
"""홍콩·본토에 함께 상장한 **금융회사(증권·보험·선물)의 분기 실적은 본토 보고서 기준 하나로**(12/24).

이 회사들은 매출원가가 없고 '매출' 정의가 소스마다 다르다. stockanalysis·야후는 홍콩 공고의 총수입에서 이자비용이나 투자손익을 제 방식으로 더하고
빼서 분기마다 회사 발표와 5~40% 어긋났다(중국생명보험 3Q26: 화면 −302억, 공시 −665억 위안 · 중금공사 4Q21 110억, 공시 84억). 본토 분기보고서의
영업수입(营业收入)·영업이익(营业利润)은 2016년부터 석 달마다 같은 정의로 있고, 공시를 읽은 사람들도 이 기준으로 옮겼다(핑안·궈타이하이퉁·화타이…).

규칙
 · 본토 누계(data/financials_cn_a.json — numbers.yml 이 이레마다 새로 받는다)에 매출총이익 칸이 없는 회사 = 금융회사.
 · 화면 매출과 본토 분기 매출이 80% 넘게 1% 안에서 같으면 이미 같은 기준 — **없는 분기만** 잇는다(다시 낸 값으로 옛 칸을 바꾸지 않는다).
 · 아니면 2017년부터 통째로 본토 값으로 바꾼다. 본토 누계보다 뒤에 다른 소스가 먼저 넣은 분기는 남기고 그 자리에 점선을 긋는다(이레 안에 바뀐다).
 · 석 달 값 = 누계 − 앞 누계. 회사가 한 해 가운데서 기준을 바꾼 분기(상품거래를 순액으로 — 2024년)는 공시로 확인해 data/fix_cells.json 이 뒤에서 고친다.
"""
from __future__ import annotations

from datetime import date, timedelta


def months(k):
    a, b = k.split("/")
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7]) + 1


def quarters(cum):
    """{"시작/끝": {항목: 위안}} -> {분기 끝: (영업수입, 영업이익)}"""
    by, out = {}, {}
    for k, v in cum.items():
        by.setdefault(k.split("/")[0], {})[months(k)] = (k.split("/")[1], v)
    for g in by.values():
        for n in (3, 6, 9, 12):
            if n not in g or (n > 3 and n - 3 not in g):
                continue
            end, v = g[n]
            w = g[n - 3][1] if n > 3 else {}
            got = []
            for a in ("营业额", "经营溢利"):
                x, y = v.get(a), w.get(a) if n > 3 else 0
                got.append(None if x is None or y is None else round(x - y))
            if got[0] is not None:
                out[end] = tuple(got)
    return out


def is_fin(cum):
    return len(cum) >= 8 and sum(v.get("毛利") is None for v in cum.values()) >= 0.7 * len(cum)


def _near(ends, e, tol=7):
    d = date.fromisoformat(e)
    return next((x for x in ends if abs((date.fromisoformat(x) - d).days) <= tol), None)


def apply(out, stocks, label, short=None, since="2017-01-01"):
    """out(열쇠 → 실적 기록)을 고친다. label(끝, 가운데) = 분기 이름. short = '정체·적자' 규칙이 볼 옛 기록을 넣어 둘 곳.
    ({"이은": [...], "바꾼": [...]}, 칸 수)를 돌려준다."""
    who, n = {"이은": [], "바꾼": []}, 0
    for key, r in stocks.items():
        cum, cur = r.get("cum") or {}, out.get(key)
        if not is_fin(cum) or not cur or cur.get("freq") != "Q" or cur.get("cur") != "CNY" or not cur.get("points"):
            continue
        q = {e: v for e, v in quarters(cum).items() if e >= since}
        pts = [dict(p) for p in cur["points"] if p.get("end")]
        both = [(p, q[e]) for p in pts if p.get("rev") for e in [_near(q, p["end"])] if e]
        if len(q) < 8 or not both:
            continue

        def point(e):
            mid = (date.fromisoformat(e) - timedelta(days=45)).isoformat()
            return {"label": label(e, mid), "end": e, "mid": mid, "rev": q[e][0], "opi": q[e][1], "gp": None}
        have = [p["end"] for p in pts]
        extra = {}
        if sum(abs(v[0] / p["rev"] - 1) <= .01 for p, v in both) >= .8 * len(both):
            add = [point(e) for e in q if not _near(have, e)]
            if not add:
                continue
            new, src = pts + add, cur.get("src")
            who["이은"].append(key)
            n += len(add)
        else:
            tail = [p for p in pts if p["end"] > max(q) and not _near(q, p["end"])]
            new, src = [point(e) for e in q] + tail, "em"
            if tail:
                extra["marks"] = [[label(tail[0]["end"], tail[0].get("mid", "")), "매출 기준이 다름"]]
            who["바꾼"].append(key)
            n += len(q)
        if short is not None:
            short.setdefault(key, dict(cur))
        out[key] = dict(cur, **extra, src=src, points=sorted(new, key=lambda p: p["end"]))
    return who, n
