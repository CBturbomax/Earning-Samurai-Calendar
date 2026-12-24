#!/usr/bin/env python3
"""화면에 이미 실린 틀린 칸을 공시 값으로 고치는 층 — data/fix_cells.json (12/24).

회원님 12/24 "빈 칸들 싹 다 채워버리자"를 하며 공시를 다시 읽어 보니, 이미 실려 있던 값 가운데 틀린 칸이 있었다. 반기를 둘로 나눈 가짜 분기,
다시 낸 연간에서 옛 기준 9개월을 뺀 4분기, 매각한 사업이 한 분기만 빠진 매출, 옆 부문과 자리가 바뀐 사업부 값들이다. 회사마다 까닭이 달라
규칙으로 못 고치는 것을 **공시를 보고 한 칸씩** 적었다. 규칙으로 되는 것은 여기 넣지 않는다.

파일 꼴 {"stocks": {"us:BC": {
   "fin": {"2018-03-31": {"lab": "1Q18", "rev": 원 단위, "opi": …, "gp": …}},      # 적은 것만 바꾼다. null 이면 비운다. {"drop": true} 면 그 분기를 뺀다
   "seg"|"geo"|"ord": {"rename": {옛 이름: 새 이름 — 같은 이름의 둘째 줄은 '이름#2'}, "relabel": {옛 분기: 새 분기}, "drop": [분기], "cells": {분기: {이름: 값|null}},
                       "marks": [[분기, 글]], "replace": {"names": […], "pts": [[분기, 값…]], "marks": […]},
                       "ax": 축 이름|null, "cov": …|null,
                       "was": {분기: {이름: 값}}},      # 뺄 분기가 고친 날의 최근 실적보다 뒤(앞날 이름을 단 옛 값)면 이 값 그대로일 때만 뺀다
   "marks": [["1Q24", "순액 기준으로 바뀜"]],            # 매출·영업이익 그림의 점선(회사가 기준을 바꾼 자리)
   "def": true,                                        # 매출 정의를 통째로 바꾼 회사 — 고친 분기 뒤에 자동 수집이 옛 정의로 이으면 그 자리에 점선
   "freq": "H",                                        # 반기만 내는 회사인데 점이 띄엄띄엄해 분기로 서던 곳
   "src": ["10-Q 2019-05-02 …"]}}}

매출이 0 이거나 음수인 기간도 회사가 그렇게 냈으면 그대로 싣는다(신약 개발사의 매출 없는 반기 · 투자 평가손을 매출에 넣는 투자회사 · 보험사).

부르는 곳은 둘이다. load_fin 끝에서 fin_raw(종료일로 찾아 바꾼다 — 사업부 검산이 고친 매출로 돌게), 화면 자료를 다 만든 뒤 late(분기 이름으로 한 번 더).
**자동 수집이 이 칸을 다시 채워도 여기 값이 이긴다.** 새로 나오는 분기는 이 파일이 건드리지 않는다.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(path=None):
    try:
        return json.loads(Path(path or HERE / "data" / "fix_cells.json").read_text(encoding="utf-8")).get("stocks") or {}
    except (OSError, ValueError):
        return {}


def lab_key(lab):
    """'3Q21' · '2H21' 을 시간 순서로."""
    m = re.match(r"([1-4])([QH])(\d\d)$", str(lab))
    if not m:
        return (9999, 0)
    return (2000 + int(m.group(3)), int(m.group(1)) * (1 if m.group(2) == "Q" else 2))


def _near(pts, end, days=7):
    e = date.fromisoformat(end)
    best = None
    for p in pts:
        try:
            d = abs((date.fromisoformat(p["end"]) - e).days)
        except (KeyError, ValueError, TypeError):
            continue
        if d <= days and (best is None or d < best[0]):
            best = (d, p)
    return best[1] if best else None


def fin_raw(out, recs):
    """실적 원자료(FIN — 종료일이 있는 점들)에서 틀린 칸을 바꾼다. 바꾼 칸 수를 돌려준다."""
    n = 0
    for key, rec in recs.items():
        fx = rec.get("fin") or {}
        r = out.get(key)
        if not (fx or rec.get("freq")) or not r or not r.get("points"):
            continue
        pts = [dict(p) for p in r["points"]]
        for end, c in fx.items():
            q = _near(pts, end)
            if c.get("drop"):
                if q:
                    pts = [p for p in pts if p is not q]
                    n += 1
                continue
            if q is None:
                if c.get("rev") is not None:                       # 화면에 없던 기간 — 매출을 적었을 때만 새 점으로(0·음수도 공시 값이면)
                    pts.append({"end": end, "rev": c["rev"], "opi": c.get("opi"), "gp": c.get("gp")})
                    n += 1
                continue
            for f in ("rev", "opi", "gp"):
                if f in c:
                    q[f] = c[f]
                    n += 1
                    if f == "gp":
                        q.pop("gpr", None)
        out[key] = dict(r, points=sorted(pts, key=lambda p: p.get("end") or ""))
        if rec.get("freq") == "H":
            out[key]["half_only"] = True                           # build.pack_fin 이 반기로 이름 붙인다
    return n


def drop_twins(out, half=None):
    """**반기를 둘로 나눠 넣은 가짜 분기를 뺀다**(12/24) — 이웃한 두 분기의 매출·영업이익·매출총이익·순이익이 원 단위까지 똑같으면 회사가 낸 값이 아니다.

    stockanalysis 는 상장 앞 반기만 있는 회사도 분기 칸을 채운다: 반기를 절반으로 갈라 두 분기에 같은 값을 넣는다(CRH 2022년, 일본 새내기 상장사
    95곳). 화면에서는 두 분기가 나란히 같은 막대로 서고, 다음 해 성장률도 엉뚱하게 나온다. 실제 석 달 값을 공시에서 찾은 곳은 fix_cells.json 이
    먼저 바꿔 놓으므로 여기 걸리지 않는다. 최근 여섯 점이 이런 회사는 원래 반기 회사다 — build.fold_fake_quarters 가 두 분기를 더해 반기로 접으므로
    손대지 않는다(half(점들) 이 참인 회사. 처음에 이것을 빼먹어 반기로 접히던 7곳이 줄었다).
    (뺀 분기 수, [(열쇠, 종료일, 종료일)])을 돌려준다."""
    who = []
    for key, r in out.items():
        pts = (r or {}).get("points")
        if not pts or (half and half(pts)):
            continue
        q = sorted((p for p in pts if p.get("end")), key=lambda p: p["end"])
        bad = set()
        for a, b in zip(q, q[1:]):
            try:
                gap = (date.fromisoformat(b["end"]) - date.fromisoformat(a["end"])).days
            except ValueError:
                continue
            ra, rb = a.get("rev") or 0, b.get("rev") or 0
            odd = 1 if abs(ra) >= 1e5 else 0                                            # 홀수를 둘로 나누면 1 이 갈린다
            if not 80 <= gap <= 100 or abs(ra - rb) > odd:
                continue
            both = [f for f in ("opi", "gp", "ni") if a.get(f) is not None and b.get(f) is not None]
            # 매출이 일곱 자리까지 똑같으면 다른 칸이 조금 달라도 나눈 값이다(플러터 2022년 하반기 28억4,377만6,166 이 두 번)
            if any(abs(a[f] - b[f]) > odd for f in both) and not (ra == rb and len(f"{abs(ra):.0f}".rstrip("0")) >= 7):
                continue
            # 매출이 있으면 매출이 같은 것으로 충분하고(다른 칸이 있으면 그것도 다 같아야 한다), 매출이 없으면 이익이 0 이 아닌 같은 값이어야 한다
            if a.get("rev") or any(a[f] for f in both):
                bad |= {id(a), id(b)}
                who.append((key, a["end"], b["end"]))
        if bad:
            out[key] = dict(r, points=[p for p in pts if id(p) not in bad])
    return 2 * len(who), who


def fin_pk(pk, recs):
    """화면 실적(FIN_PK — [분기 이름, 매출, 영업이익] 과 GPM 글자열)에서 한 번 더. 뒤에 도는 다른 층이 옛 값으로 되돌린 칸을 바로잡는다."""
    n = 0
    for key, rec in recs.items():
        fp = pk.get(key)
        fx = rec.get("fin") or {}
        if not fp or not fp.get("points"):
            continue
        mk = [list(m) for m in rec.get("marks") or []]
        if rec.get("def") and fx:                                  # 정의를 바꾼 회사 — 고친 마지막 분기 뒤에 옛 정의로 붙은 첫 분기
            last = max(lab_key(c["lab"]) for c in fx.values() if c.get("lab") and not c.get("drop"))
            nxt = next((p[0] for p in fp["points"] if lab_key(p[0]) > last), None)
            if nxt:
                mk.append([nxt, "매출 기준이 다름"])
        if mk:
            have = {m[0] for m in mk}
            fp["marks"] = sorted([m for m in fp.get("marks") or [] if m[0] not in have] + mk, key=lambda m: lab_key(m[0]))
        if not fx:
            continue
        by = {c["lab"]: c for c in fx.values() if c.get("lab")}
        drop = {lab for lab, c in by.items() if c.get("drop")}
        if drop:
            fp["points"] = [p for p in fp["points"] if p[0] not in drop]
        g = fp.get("gpm")
        cell = {}
        if g:
            i0 = _idx(g[0])
            cell = {i0 + i: c for i, c in enumerate(g[1]) if c != "."}
        touched = False
        for p in fp["points"]:
            c = by.get(p[0])
            if not c or c.get("drop"):
                continue
            if c.get("rev") is not None and p[1] != c["rev"]:
                p[1] = c["rev"]
                n += 1
            if "opi" in c and p[2] != c["opi"]:
                p[2] = c["opi"]
                n += 1
            if "gp" in c:
                i = _idx(p[0])
                if c["gp"] is None:
                    touched |= cell.pop(i, None) is not None
                elif p[1] and p[1] > 0 and -1 <= c["gp"] / p[1] <= 1:
                    ch = chr(0x400 + round(c["gp"] / p[1] * 200))
                    touched |= cell.get(i) != ch
                    cell[i] = ch
        for lab in drop:
            touched |= cell.pop(_idx(lab), None) is not None
        if touched:
            n += 1
            if cell:
                a, b = min(cell), max(cell)
                fp["gpm"] = [_name(a, fp["points"][0][0][1]), "".join(cell.get(i, ".") for i in range(a, b + 1))]
            else:
                fp.pop("gpm", None)
    return n


def _idx(lab):
    """이어진 번호 — 분기는 한 해 넷, 반기는 한 해 둘(build.per_index 와 같은 간격)."""
    n, k, y = int(lab[0]), lab[1], int(lab[2:])
    return y * 4 + n - 1 if k == "Q" else y * 2 + n - 1


def _name(i, k):
    return f"{i % 4 + 1}Q{i // 4:02d}" if k == "Q" else f"{i % 2 + 1}H{i // 2:02d}"


def flat(name):
    """띄어쓰기·가운뎃점·'및'·끝의 '사업(부)'·'부문' 만 다른 이름을 한 가지로 — 'IT 서비스' = 'IT서비스', '제련 제품' = '제련제품 사업'."""
    return re.sub(r"[ ·,&/()\-]|및|사업부?$|부문$", "", name)


def axis(g, fx, rev=None):
    """그림 하나(names·pts·marks)에 고침을 얹은 새 그림을 돌려준다. g 가 없고 replace 도 없으면 None. rev 는 {기간: 회사 매출}(사업부·지역일 때만)."""
    rep = fx.get("replace")
    if rep:
        # 통째로 다시 적은 그림 — **적은 마지막 분기보다 뒤에 새로 붙은 분기는 이름이 맞는 칸만 이어 붙인다.** 안 그러면 다음 실적부터 그림이 멈춘다.
        last = max(lab_key(r[0]) for r in rep["pts"])
        onm = list((g or {}).get("names") or [])
        newer = [r for r in (g or {}).get("pts") or [] if lab_key(r[0]) > last]
        names = list(rep["names"])
        pts = [list(r) for r in rep["pts"]]
        same, tot = {flat(n): n for n in reversed(names)}, lambda vs: sum(x for x in vs if x is not None)
        # 적은 그림의 평소 '합 ÷ 매출'. 새 분기가 그 90% 에 못 미치면 수집기가 몇 줄을 못 읽은 것이다(토카로 0.68~0.74) — 반 토막 막대를 붙이느니 비운다
        part = sorted(tot(r[1:]) / rev[r[0]] for r in sorted(pts, key=lambda r: lab_key(r[0]))[-8:] if (rev or {}).get(r[0], 0) > 0)
        for r in newer:
            v = {n if n in names else same.get(flat(n), n): x for n, x in zip(onm, r[1:]) if x is not None}
            if v and set(v) <= set(names) and not (part and (rev.get(r[0]) or 0) > 0 and tot(v.values()) / rev[r[0]] < .9 * part[len(part) // 2]):
                pts.append([r[0]] + [v.get(n) for n in names])
        g = dict(g or {}, names=names, pts=pts)
        g.pop("marks", None)
        if rep.get("marks"):
            g["marks"] = [list(m) for m in rep["marks"]]
    if not g:
        return None
    g = dict(g, names=list(g["names"]), pts=[list(r) for r in g["pts"]])
    twin = {}                                                      # 번역하다 이름이 같아진 두 줄(원래는 다른 줄이다) — 둘째부터 '이름#2' 로 가리킨다. 안 고친 것은 끝에서 되돌린다
    for i, n in enumerate(g["names"]):
        k = g["names"][:i].count(n) + sum(1 for t in twin.values() if t == n) + 1
        if k > 1:
            twin[f"{n}#{k}"] = n
            g["names"][i] = f"{n}#{k}"
    for old, new in (fx.get("rename") or {}).items():
        if old not in g["names"] or old == new:
            continue
        i = g["names"].index(old)
        if new in g["names"]:                                      # 같은 줄이 두 이름으로 갈라진 것 — 빈칸만 옮기고 옛 줄을 뺀다
            j = g["names"].index(new)
            for r in g["pts"]:
                if r[j + 1] is None:
                    r[j + 1] = r[i + 1]
                del r[i + 1]
            del g["names"][i]
        else:
            g["names"][i] = new
    rl = fx.get("relabel") or {}
    if rl:
        rows = {}
        for r in sorted(g["pts"], key=lambda r: r[0] in rl):       # 제자리 줄이 먼저, 옮겨 온 줄은 빈칸만 메운다
            lab = rl.get(r[0], r[0])
            if lab in rows:
                rows[lab] = [lab] + [a if a is not None else b for a, b in zip(rows[lab][1:], r[1:])]
            else:
                rows[lab] = [lab] + r[1:]
        g["pts"] = list(rows.values())
    gone, was = set(fx.get("drop") or []), fx.get("was") or {}

    def seen(r):                                                   # 앞날 이름을 단 옛 값인가 — 그 분기가 진짜로 오면(값이 다르면) 빼지 않는다
        w = was.get(r[0])
        return w is None or sorted(round(v) for v in r[1:] if v is not None) == sorted(round(v) for v in w.values() if v is not None)
    g["pts"] = [r for r in g["pts"] if r[0] not in gone or not seen(r)]
    for lab, cells in (fx.get("cells") or {}).items():
        row = next((r for r in g["pts"] if r[0] == lab), None)
        if row is None:
            row = [lab] + [None] * len(g["names"])
            g["pts"].append(row)
        wrote = set()
        for nm, v in cells.items():
            if nm not in g["names"]:
                if v is None:
                    continue
                w = next((w for w in g["names"] if flat(w) == flat(nm) != "" and w not in cells), None)      # 같은 줄을 띄어쓰기·가운뎃점만 다르게 적었다
                x = row[g["names"].index(w) + 1] if w else 0
                if w and (x is None or abs(x - v) <= .01 * abs(v)):
                    row[g["names"].index(w) + 1] = v
                    wrote.add(w)
                    continue
                g["names"].append(nm)
                for r in g["pts"]:
                    r.append(None)
            row[g["names"].index(nm) + 1] = v
            wrote.add(nm)
        # **적은 칸만으로 매출이 다 차면, 자동으로 온 딴 이름 줄은 같은 돈을 두 번 센 것이다**(이스즈 지역 '국내'↔'일본', 인스파이어드 4Q19 제품 줄) — 그 분기에서 뺀다
        have, rv = [v for v in cells.values() if v is not None], (rev or {}).get(lab) or 0
        if rv > 0 and len(have) > 1 and .97 <= sum(have) / rv <= 1.03 and sum(x for x in row[1:] if x is not None) / rv > 1.05:
            for i, n in enumerate(g["names"]):
                if n not in wrote:
                    row[i + 1] = None
    if fx.get("marks"):
        have = {m[0] for m in g.get("marks") or []}
        g["marks"] = sorted((g.get("marks") or []) + [list(m) for m in fx["marks"] if m[0] not in have], key=lambda m: lab_key(m[0]))
    for f in ("ax", "cov"):                                        # 그림 제목이 되는 축 이름 · 반쪽만 덮는다는 표시 — null 이면 뗀다
        if f in fx:
            g.pop(f, None)
            if fx[f] is not None:
                g[f] = fx[f]
    g["names"] = [twin.get(n, n) for n in g["names"]]
    keep = [j for j in range(len(g["names"])) if any(r[j + 1] is not None for r in g["pts"])]
    if len(keep) < len(g["names"]):
        g["names"] = [g["names"][j] for j in keep]
        g["pts"] = [[r[0]] + [r[j + 1] for j in keep] for r in g["pts"]]
    g["pts"] = sorted((r for r in g["pts"] if any(v is not None for v in r[1:])), key=lambda r: lab_key(r[0]))
    return g if g["names"] and g["pts"] else None


def dup_cols(g, rev):
    """두 이름에 **같은 값이 나란히** 실린 줄은 하나로(다이이치건설공업 「건설」·「건설 사업」 — 막대가 매출의 두 배였다). 고칠 것이 없으면 None, 있으면 (새 그림, [글]).
    소스마다 이름 번역이 달라 뒤 층(옛 이력·AI)이 같은 부문을 딴 줄로 다시 넣은 것이다. 이름은 안 보고 값으로만 짝짓는다: 둘 다 있는 분기에서 모두 0.1% 안에서 같고
    (0 은 증거로 안 친다) 한 줄을 빼야 합이 회사 매출과 맞을 때만. 겹친 분기가 셋 이상이면 같은 줄로 보고 합치고, 한두 분기뿐이면 그 분기에서 앞뒤에 안 이어지는 쪽만 비운다
    (비드코퍼레이션처럼 다른 부문이 한 분기만 잘못 적힌 것을 통째로 합치면 옛 값이 딴 이름에 앉는다)."""
    names, pts = list(g["names"]), [list(r) for r in g["pts"]]
    done, i = [], 0

    def over(r, v):                                                # 한 줄을 빼야 매출과 맞는가
        s, a = sum(x for x in r[1:] if x is not None), rev.get(r[0])
        return bool(a) and a > 0 and abs(s - v - a) < min(abs(s - a), .03 * a)
    while i < len(names):
        j = i + 1
        while j < len(names):
            both = [r for r in pts if r[i + 1] is not None and r[j + 1] is not None]
            real = [r for r in both if r[i + 1]]
            same = real and all(abs(r[i + 1] - r[j + 1]) <= .001 * abs(r[i + 1]) for r in real) and all(r[j + 1] in (0, None) for r in both if not r[i + 1])
            hit = [r for r in real if over(r, r[i + 1])] if same else []
            if hit and len(real) >= 3 and len(hit) >= .6 * len(real):
                keep, gone = (i, j) if sum(r[i + 1] is not None for r in pts) >= sum(r[j + 1] is not None for r in pts) else (j, i)
                for r in pts:
                    if r[keep + 1] is None:
                        r[keep + 1] = r[gone + 1]
                    del r[gone + 1]
                done.append(f"{names[gone]}→{names[keep]}")
                del names[gone]
                if gone == i:
                    j = i + 1
                    continue
                continue
            for r in hit:
                at = pts.index(r)
                nb = [q for q in pts[max(0, at - 2):at] + pts[at + 1:at + 3] if not (q[i + 1] is not None and q[j + 1] is not None)]
                a, b = sum(q[i + 1] is not None for q in nb), sum(q[j + 1] is not None for q in nb)
                if a != b:                                         # 앞뒤 두 분기에 늘 있는 쪽을 남긴다. 똑같으면 어느 쪽인지 모르므로 손대지 않는다
                    r[(j if a > b else i) + 1] = None
                    done.append(f"{r[0]} {names[j if a > b else i]} 비움({names[i if a > b else j]} 과 같은 값)")
            j += 1
        i += 1
    if not done:
        return None
    live = [j for j in range(len(names)) if any(r[j + 1] is not None for r in pts)]
    out = dict(g, names=[names[j] for j in live], pts=[[r[0]] + [r[j + 1] for j in live] for r in pts])
    if len(out["names"]) != len(g["names"]):
        out.pop("ci", None)
    return out, done


def same_names(g):
    """**이름이 띄어쓰기만 다른 같은 줄을 하나로**(콘크리트펌핑 「영국 사업」·「영국」, STM 「아날로그·MEMS·센서」·「… 사업」 — 62줄, 12/24). 소스마다 번역이 조금씩 달라
    한 사업부가 중간에 색을 바꿨고, 두 이름으로 겹쳐 실린 분기(오요기술 다섯 분기)는 막대가 두 배였다. 겹친 분기의 값이 모두 같고,
    한 줄에서 다른 줄로 넘어가는 자리마다 크기가 0.4~2.5배로 이어질 때만 — 5.6배로 뛰는 곳(아킬레스 「신발」)은 딴 줄에 붙은 이름이다."""
    names, pts, done, i = list(g["names"]), [list(r) for r in g["pts"]], [], 0
    pts.sort(key=lambda r: lab_key(r[0]))
    while i < len(names):
        j = i + 1
        while j < len(names):
            a, b, ok = i + 1, j + 1, flat(names[i]) == flat(names[j]) != ""
            both = [r for r in pts if r[a] is not None and r[b] is not None] if ok else []
            ok = ok and all(abs(r[a] - r[b]) <= .001 * abs(r[a]) for r in both)
            run = [r for r in pts if r[a] is not None or r[b] is not None] if ok else []
            for p, q in zip(run, run[1:]):
                if (p[a] is None) != (q[a] is None) or (p[b] is None) != (q[b] is None):
                    x, y = (r[a] if r[a] is not None else r[b] for r in (p, q))
                    ok = ok and x and y and .4 <= y / x <= 2.5
            if not ok or not run:
                j += 1
                continue
            k = j if run[-1][a] is None else i                     # 지금 쓰는 이름을 남긴다
            done.append(f"{names[i + j - k]}→{names[k]}")
            names[i] = names[k]
            del names[j]
            for r in pts:
                r[a] = r[a] if r[a] is not None else r[b]
                del r[b]
        i += 1
    if not done:
        return None
    out = dict(g, names=names, pts=pts)
    out.pop("ci", None)
    has = {r[0]: {n for n, v in zip(names, r[1:]) if v} for r in pts}
    labs = list(has)
    keep = [m for m in g.get("marks") or [] if not (m[1] in ("사업부 기준 바뀜", "지역 기준 바뀜") and m[0] in labs[1:] and has[m[0]] == has[labs[labs.index(m[0]) - 1]])]
    if keep != (g.get("marks") or []):                             # 이름만 갈려 '기준 바뀜' 으로 보이던 자리
        out["marks"] = keep
        if not keep:
            del out["marks"]
    return out, done


def late(recs, pk, seg, geo, ord_):
    """화면 자료를 다 만든 뒤 한 번. (고친 실적 칸 수, 고친 그림 수)"""
    n = 0
    for key, rec in recs.items():
        for ax, G in (("seg", seg), ("geo", geo), ("ord", ord_)):
            fx = rec.get(ax)
            if not fx or (not G.get(key) and not fx.get("replace")):
                continue
            rev = None if ax == "ord" else {p[0]: p[1] for p in (pk.get(key) or {}).get("points") or [] if len(p) > 1 and p[1] is not None}
            g = axis(G.get(key), fx, rev)
            if g:
                G[key] = g
                n += 1
            else:
                G.pop(key, None)
    return fin_pk(pk, recs), n
