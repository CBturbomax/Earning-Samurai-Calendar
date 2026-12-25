# -*- coding: utf-8 -*-
"""홍콩 실적공고의 '제품별 매출총이익' 표를 **줄 이름으로** 읽는다 — handsop.py(작년 이익 + 작년 매출이 열쇠)가 못 읽는 곳의 두 번째 방법(12/25).

표에 매출이 같이 없거나(REPT배터로), 우리 한 줄이 공시의 여러 줄을 묶은 것이거나(궈샤테크), 새 사업부가 생긴 회사(YH엔터테인먼트)는
매출 열쇠를 못 쓴다. 이런 회사는 손값 파일(data/seg_hand)의 sop 에 줄 이름표를 적어 둔다:
    "rows": [["공시 줄 이름 정규식", "우리 이름"], …]          (위에서부터 먼저 맞는 것)
    "of":   {"우리 이름": ["매출 그림의 이름", …]}              (이익 줄 하나가 매출 줄 여럿일 때 — segop.hand 가 이익률 분모로 쓴다)

**이름만 믿지 않는다.** 셋이 다 맞아야 싣는다: ① 줄들의 합 = 표의 총계(두 해 모두) ② 모르는 이름의 줄이 없다
③ **작년 칸이 우리가 아는 작년 값과 이름마다 같다** — 단위(천·백만)도 이걸로 정한다. 하반기 = 연간 − 우리 상반기."""
import re

HEAD = re.compile(r"(gross profit (\(loss\) )?(and gross profit (\(loss\) )?margin )?(margin )?by |breakdown of (our |the Group.s )?gross profit|"
                  r"gross profit[^.]{0,70}by (business|product|segment))", re.I)
_NUM = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?%?|(?<=\s)[–—-](?=\s|$)|N/A")


def nums(s):
    """줄의 숫자 [(갈래, 값)] — n 금액 · p 비율 · z 빈칸(–). 괄호는 음수."""
    s = re.sub(r"\(\s*([\d,.]+)\s*%?\s*\)", lambda m: "-" + m[1] + ("%" if "%" in m[0] else ""), s)
    out = []
    for x in _NUM.findall(s):
        if x in ("–", "—", "-", "N/A"):
            out.append(("z", 0.0))
            continue
        v = float(x.rstrip("%").replace(",", ""))
        out.append(("p" if x.endswith("%") or "." in x and abs(v) <= 400 else "n", v))
    return out


def table(L, i):
    """제목 줄 i 뒤의 표 -> (해 [올해, 작년], 반기인가, [(줄 이름, 숫자들)…, 총계 줄]) 또는 None."""
    yrs, half, rows, pend = [], False, [], ""
    for ln in L[i:i + 60]:
        s = ln.strip()
        if not s:
            continue
        if not rows:
            half = half or bool(re.search(r"six months|30 June|June 30|30 September|September 30", s, re.I))
            y = [int(x) for x in re.findall(r"\b(20[12]\d)\b", s)]
            if len(y) >= 2 and len(s) < 150 and not re.search(r"(?:[a-z]{4,}.*){5}", s):
                yrs = y
        m = re.match(r"^(.*?[A-Za-z)）*”\"&:])\s{2,}(.*)$", s)
        lab, rest = (m[1], m[2]) if m else ("", s)
        n = nums(rest) if m or not re.search("[A-Za-z]{3}", s) else []
        if len(n) >= 2 and all(2015 <= v <= 2035 for _, v in n):
            continue
        if len(n) < 2 or not yrs:
            if yrs and len(s) < 70 and re.search("[A-Za-z]", s):
                pend = (pend + " " + s).strip() if not re.search(r"RMB|’000|'000|%|audited|margin", s, re.I) else ""
            if len(s) > 110 and rows:
                return None
            continue
        full = (pend + " " + lab).strip() if lab[:1].islower() or not lab else lab
        pend = ""
        rows.append((re.sub(r"^[–—•\-\s]+", "", full), n))
        if re.match(r"(Grand )?(Total|Overall)", full, re.I):
            return (yrs, half, rows) if len(yrs) == 2 and len(rows) > 2 else None
    return None


def vals(n, pair):
    """줄에서 두 해의 매출총이익 — 금액이 둘이면 그대로, pair(매출·이익이 나란한 표)면 넷 가운데 뒤의 것."""
    a = []
    for j, (t, v) in enumerate(n):
        if t == "p" or t == "z" and j and n[j - 1][0] == "z":
            continue
        a.append(v)
    return [a[1], a[3]] if pair and len(a) == 4 else a if len(a) == 2 else None


def leaves(rows):
    """소계와 그 속 갈래를 겹쳐 세지 않은 줄들 [(이름, [값, 값])] — 두 해 모두 합이 총계와 같을 때만, 아니면 None."""
    pair = sum(t == "n" for t, _ in rows[-1][1]) == 4
    r = [(lab, vals(n, pair)) for lab, n in rows]
    if any(v is None for _, v in r):
        return None
    tot, body = r[-1][1], [x for x in r[:-1] if not re.match(r"sub-?\s?total", x[0], re.I)]
    fits = lambda x, t, d: all(abs(sum(v[c] for _, v in x) - t[c]) <= d for c in (0, 1))      # noqa: E731
    if fits(body, tot, 3):
        return body
    out, i = [], 0
    while i < len(body):                                   # 큰 줄 뒤에 그 속 갈래가 오는 꼴
        j = next((j for j in range(i + 3, len(body) + 1) if fits(body[i + 1:j], body[i][1], 2)), i + 1)
        out.append(body[i])
        i = j
    return out if fits(out, tot, 3) else None


def tables(text):
    """글 속의 제품별 매출총이익 표마다 (해, 반기인가, 줄들)."""
    L = text.split("\n")
    for i, ln in enumerate(L):
        if HEAD.search(ln) or i + 1 < len(L) and HEAD.search(ln.strip() + " " + L[i + 1].strip()):
            t = table(L, i)
            b = t and leaves(t[2])
            if b:
                yield t[0], t[1], b


def read(text, rows, end, prev, k, base=None):
    """-> ({이름: 값(백만)}, None) 또는 (None, 까닭).
    end 기간 끝 · prev 작년 같은 누계의 우리 값 · k 반기 수(1 상반기, 2 연간) · base k=2 일 때 올해 상반기의 우리 값."""
    why, y = "제품별 매출총이익 표가 글에 없음", int(end[:4])
    for yrs, half, body in tables(text):
        if sorted(yrs) != [y - 1, y] or half != (k == 1):
            why = "표의 기간이 다름"
            continue
        c, now, old, bad = yrs.index(y), {}, {}, None
        for lab, v in body:
            n = next((n for rx, n in rows if re.search(rx, lab)), None)
            if n is None and any(v):
                bad = lab
                break
            if n and v[c]:
                now[n] = now.get(n, 0) + v[c]
            if n and v[1 - c]:
                old[n] = old.get(n, 0) + v[1 - c]
        if bad:
            why = f"모르는 줄({bad[:40]})"
            continue
        want = {n: x for n, x in prev.items() if x}
        size = sum(map(abs, want.values()))
        for u in (1e-3, 1, 1e-6):
            if set(old) == set(want) and all(abs(old[n] * u - x) <= max(0.0005 * size, 0.002) for n, x in want.items()):
                break
        else:
            why = "작년 칸이 우리 작년 값과 다름"
            continue
        now = {n: x * u for n, x in now.items()}
        if k == 2:
            if base is None or not {n for n, x in base.items() if x} <= set(now):
                return None, "상반기와 줄이 달라 하반기를 못 뺌"
            now = {n: x - base.get(n, 0) for n, x in now.items()}
        if len(now) < 2:
            why = "줄이 둘 미만"
            continue
        return {n: round(x, 3) for n, x in now.items()}, None
    return None, why
