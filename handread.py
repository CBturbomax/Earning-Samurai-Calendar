# -*- coding: utf-8 -*-
"""**작년 숫자를 열쇠로 새 공시의 '올해' 칸을 읽는다**(12/24 — hand_next.py 가 쓴다, AI 없음).

실적 공시는 늘 '작년 같은 기간' 칸을 같이 싣는다. 손값(data/seg_hand)은 그 값을 이미 안다. 그래서 줄마다 작년 값을
단위 배수(1·1/1000·×100(億円)…)를 바꿔 가며 글에서 찾아 그 줄을 정하고, 같은 규칙으로 떨어진 '올해' 칸을 읽는다.
이름(우리가 붙인 한글)은 전혀 쓰지 않는다 — 숫자가 열쇠다.

표 모양은 셋이다(실제 공시에서 본 것 전부).
  세로 표   줄 = 사업부, 칸 = 올해 | 작년            → 작년 값들이 한 세로줄에 서고, 올해는 같은 줄의 몇 칸 옆(δ)
  가로 표   칸 = 사업부, 줄 = 외부 고객 매출(올해/작년 두 번) → 작년 값들이 한 줄에 서고, 올해는 이름표가 같은 다른 줄
  쌍둥이 표  올해 표와 작년 표가 따로                  → 이름표가 같은 줄의 같은 칸
검산(하나라도 어긋나면 None 과 까닭):
  ① 모든 줄이 한 표에서 같은 규칙으로 나온다  ② 작년 합과 같던 합계 칸이 모두 올해 합과 같고, 총매출과도 맞는다(verdict — 우리 총매출,
  아직 없으면 글에 찍힌 총매출. 소계만 맞은 값을 막는다)  ③ 그 칸이 정말 올해라는 증거 — 머리줄 연도, 또는 우리 실적 차트의 그 기간 총매출
  ④ 이미 아는 다른 기간의 값과 같은 칸은 버린다(직전 분기 칸)  ⑤ 두 표가 다른 답을 내면 싣지 않는다."""
import bisect
import re
import unicodedata
from datetime import date

REST = re.compile(r"기타|그 ?외|그 ?밖|조정|본사|전사|미배분|상계|제거")
SCALES = {"us": (1.0, 1e-3, 1e-6, 1e3), "hk": (1.0, 1e-3, 1e-6, 1e3, 0.01, 100.0), "jp": (1.0, 1e-3, 100.0, 1e-6, 1e3, 0.01)}   # 우리 값(백만) = 찍힌 값 × 이것
_NUM = re.compile(r"^([(\-−–△▲\[]{0,2})\s*(?:HK\$|US\$|RMB|NT\$|[$€£¥￥])?\s*([(\-−–△▲]?)(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*([)\]]?)(%?)([)\]]?)[*#†‡]{0,2}$")
_DASH = {"-", "–", "—", "−", "―", "－", "─", "nil", "Nil", "NIL", "—-"}
_MINUS = re.compile(r"([▲△▼])(\s+)(?=\d)")             # '6,573 ▲    792' — 부호와 숫자 사이가 떨어져 찍힌 음수(가와사키중공업 7012)
_CUR = {"$", "€", "£", "¥", "HK$", "US$", "RMB", "(", ")"}
_DIG = re.compile(r"\d|(?:^|\s)[-–—−]\s")
_YEAR = re.compile(r"(?<![\d,.$])(20[12]\d)(?![\d,]|\.\d)")
_LAB = re.compile(r"[^a-z一-鿿぀-ヿ가-힣]+")


class Tok:
    __slots__ = ("v", "d", "x", "pct", "dash", "i")

    def __init__(self, v, d, x, pct, dash=False):
        self.v, self.d, self.x, self.pct, self.dash, self.i = v, d, x, pct, dash, 0


class Line:
    __slots__ = ("n", "raw", "lab", "tok", "key", "years")


def _one(p, bare):
    """글 조각 하나 -> (값, 소수 자릿수, %인가, 줄표인가) 또는 None. bare = 앞에 글이 붙은 칸(연도·주석 번호를 숫자로 안 본다)."""
    if p in _DASH:
        return None if bare else (0.0, 0, False, True)
    m = _NUM.match(p)
    if not m:
        return None
    s = m.group(3)
    if bare and not ("," in s or "." in s or m.group(1) or m.group(4)) and len(s) < 5:
        return None
    if re.fullmatch(r"20[12]\d", s) and not (m.group(1) or m.group(2) or m.group(4)):
        return None                                      # 연도
    v = float(s.replace(",", ""))
    if m.group(1).strip("[") or m.group(2):
        v = -v
    return v, len(s.split(".")[1]) if "." in s else 0, bool(m.group(5)), False


def read_lines(text, bar):
    """글 -> Line 들. bar=True 면 칸이 ' | '(SEC HTML), 아니면 pdftotext -layout(빈칸 둘 이상이 칸 사이)."""
    out = []
    for n, raw in enumerate(text.split("\n")):
        if not raw.isascii():
            raw = unicodedata.normalize("NFKC", raw.replace("\u3000", "  ").replace("ᇞ", "△"))
            raw = _MINUS.sub(r"\2\1", raw)
        raw = raw.replace("\f", "")
        if not raw.strip():
            continue
        L = Line()
        L.n, L.raw, L.tok, L.years, L.key = n, raw, [], [], ""
        if not _DIG.search(raw):                           # 숫자 없는 줄(본문) — 칸을 가를 까닭이 없다
            L.lab = raw.strip()
            out.append(L)
            continue
        lab = []
        parts = []                                        # (글, 오른쪽 끝, 앞에 글이 붙었나)
        if bar:
            pos = 0
            for c in raw.split("|"):
                c = c.strip()
                pos += 1
                parts.append((c, pos))
        else:
            for m in re.finditer(r"\S+(?: \S+)*", raw):
                parts.append((m.group(0), m.end()))
        for c, end in parts:
            if not c or c in _CUR:
                continue
            ws = c.split(" ")
            got = []
            e = end
            k = len(ws)
            while k > 0:                                   # 칸의 오른쪽부터 숫자인 동안
                w = ws[k - 1]
                r = _one(w, False)
                if r is None:
                    if w in _CUR or w in ("%",):
                        if w == "%" and k > 1:
                            q = _one(ws[k - 2], False)
                            if q:
                                got.append((q[0], q[1], True, q[3], e))
                                e -= len(w) + len(ws[k - 2]) + 2
                                k -= 2
                                continue
                        e -= len(w) + 1
                        k -= 1
                        continue
                    break
                got.append((*r, e))
                e -= len(w) + 1
                k -= 1
            if k > 0:                                      # 앞에 글이 붙은 칸 — 숫자다운 것만
                keep = []
                for i, g in enumerate(got):
                    w = _one(ws[len(ws) - 1 - i], True) if len(ws) - 1 - i >= 0 else None
                    if w is None:
                        break
                    keep.append(g)
                if bar and len(c) > 60:
                    keep = []
                lab.append(" ".join(ws[:len(ws) - len(keep)]))
                got = keep
            for v, d, pct, dash, x in reversed(got):
                L.tok.append(Tok(v, d, x, pct, dash))
        L.lab = " ".join(lab)
        L.key = _LAB.sub("", L.lab.lower())
        if "20" in raw:
            L.years = [(int(m.group(1)), m.end()) for m in _YEAR.finditer(raw)]
        for i, t in enumerate(L.tok):
            t.i = i
        out.append(L)
    return out


class Doc:
    """공시 한 건 — 숫자 찾기표를 한 번만 만든다."""

    def __init__(self, text, bar):
        self.bar = bar
        self.L = read_lines(text, bar)
        ix = []
        for li, l in enumerate(self.L):
            for ti, t in enumerate(l.tok):
                if not t.pct and not t.dash and t.v:
                    ix.append((abs(t.v), li, ti))
        ix.sort()
        self.ix = ix
        self.vals = [a for a, _, _ in ix]
        self.by = {}
        for li, l in enumerate(self.L):
            if l.key and l.tok:
                self.by.setdefault(l.key, []).append(li)

    def find(self, want, sc, own, strict=False):
        """want(백만) 과 같은 숫자 자리 [(줄, 칸)] — 찍힌 자릿수와 우리 값 자릿수의 반올림까지만 허락한다. own = 우리 값의 반올림 폭.
        strict = 끝자리까지 같아야(총매출로 못 견주는 물음)."""
        t = abs(want) / sc
        w = 0.55 * (1 + own / sc) + 1e-9
        a, b = bisect.bisect_left(self.vals, t - w), bisect.bisect_right(self.vals, t + w)
        out = []
        for v, li, ti in self.ix[a:b]:
            tk = self.L[li].tok[ti]
            if abs(v - t) <= (0.55 * max(10 ** -tk.d, own / sc) if strict else 0.55 * 10 ** -tk.d + 0.55 * own / sc) + 1e-9 and (tk.v > 0) == (want > 0) and \
                    (sc <= 1 or v * 10 ** tk.d >= 25):       # 十億·億 단위에서 한두 자리 숫자는 아무 데나 맞는다
                out.append((li, ti))
        return out


    def agree(self, prior, expect, scs, own, tol):
        """글 전체에서 작년 합계(prior)가 찍힌 자리마다 같은 줄(또는 같은 세로줄)에 올해 합계(expect)가 같이 있나 -> (있는 줄 수, 없는 줄 수).
        **소계 함정**을 잡는다: 작년엔 소계 = 총계였는데 올해 새 사업이 소계 밖에 생기면(앨리슨 오프하이웨이, 03868 전기공사)
        가까운 소계는 맞아도 손익계산서 매출 줄에는 다른 올해 값이 있다."""
        yes, no = set(), set()
        for sc in scs:
            ok = lambda t: not t.pct and not t.dash and (t.v > 0) == (expect > 0) and abs(t.v * sc - expect) <= tol + 0.55 * sc * 10 ** -t.d
            for li, ti in self.find(prior, sc, own):
                l = self.L[li]
                k = l.tok[ti]
                if len(str(int(abs(k.v) * 10 ** k.d))) < 4:   # 자릿수가 짧은 숫자는 아무 데나 맞는다
                    continue
                if any(ok(t) for t in l.tok if t.i != ti):
                    yes.add(li)
                    continue
                for i in range(max(0, li - 60), min(len(self.L), li + 61)):
                    tk = self.L[i].tok
                    if i != li and (len(tk) == len(l.tok) and ok(tk[ti]) or not self.bar and any(abs(t.x - k.x) <= 3 and ok(t) for t in tk)):
                        yes.add(li)
                        break
                else:
                    if sum(1 for t in l.tok if not t.pct and t.v) >= 2:
                        no.add(li)
        return len(yes), len(no - yes)


def step_of(v):
    """우리 값에 적힌 자릿수 -> 반올림 폭(백만 단위). 60386 -> 1, 4761.02 -> 0.01."""
    s = repr(float(v))
    if s.endswith(".0"):
        return 1.0 if abs(v) < 1e15 else 0.0
    return 10.0 ** -min(6, len(s.split(".")[1]) if "." in s and "e" not in s else 6)


def _same(a, b, tol=0.002):
    return abs(a - b) <= tol * max(abs(a), abs(b), 1e-9)


# ── 머리줄 연도 ───────────────────────────────────────────────────────
_PRI = re.compile(r"前\s*(?:第|中間|連結|事業|年|期|四半期)|上年|去年|上期")
_CUR_W = re.compile(r"当\s*(?:第|中間|連結|事業|年|期|四半期)|本年|本期|今年")


def head_years(doc, top, xc, xp, ncol, ic, ip):
    """세로 표 머리줄에서 (올해 칸 연도, 작년 칸 연도). 못 읽으면 (None, None)."""
    L = doc.L
    for li in range(top, max(-1, top - 45), -1):
        l = L[li]
        ys = l.years
        if len(ys) < 2 or len({y for y, _ in ys}) < 2 or len(l.raw) - len("".join(str(y) for y, _ in ys)) > 260:
            continue
        if li == top and l.tok and len(l.tok) >= 2 and l.lab and not doc.bar:
            continue
        if ic < 0:
            if doc.bar:
                return None, None
        if doc.bar:
            if "|" not in l.raw:
                continue
            if len(ys) == ncol:
                return _pair([y for y, _ in ys], ic, ip)
            if sorted((ic, ip)) == [0, 1]:                 # 칸 수가 다르면(% 칸이 섞임) 맨 앞 두 칸만 믿는다
                return _pair([y for y, _ in ys], ic, ip)
            continue
        a = min(ys, key=lambda y: abs(y[1] - xc))
        b = min(ys, key=lambda y: abs(y[1] - xp))
        sub = _sublab(doc, li, top, xc, xp)                # 연도 밑의 둘째 머리줄(매출 | 원가, 금액 | 대수, 실적 | 예상)
        if sub == "다름":
            return 1, 1
        far = 11 if sub is None else 22
        if a is b or abs(a[1] - xc) > far or abs(b[1] - xp) > far:
            continue
        return _pair([y for y, _ in ys], ys.index(a), ys.index(b))
    return None, None


_SUBSKIP = re.compile(r"audited|restated|note|附註|審核|审核|重列|重述|千|百万|億|[%％]|^\W*$", re.I)
_PLAN = re.compile(r"予想|計画|見通|見込|目標|forecast|guidance|budget", re.I)


def _sublab(doc, li, top, xc, xp):
    """연도 머리줄과 표 사이 둘째 머리줄에서 두 칸의 이름 — "같음" · "다름"(다른 양을 재는 칸·예상 칸) · None(둘째 머리줄이 없다)."""
    out = None
    for i in range(li + 1, top):
        l = doc.L[i]
        if l.tok and l.lab or l.years:
            continue
        seg = [(m.start(), m.end(), m.group(0).strip()) for m in re.finditer(r"\S+(?: \S+)*", l.raw)]
        if len(seg) < 3:
            continue
        near = lambda x: min(seg, key=lambda g: 0 if g[0] <= x <= g[1] + 3 else min(abs(g[0] - x), abs(g[1] - x)))
        a, b = near(xc), near(xp)
        if a is b or any(min(abs(g[0] - x), abs(g[1] - x)) > 9 and not g[0] <= x <= g[1] for g, x in ((a, xc), (b, xp))):
            continue
        if _PLAN.search(a[2]) or _PLAN.search(b[2]):
            return "다름"
        if _SUBSKIP.search(a[2]) or _SUBSKIP.search(b[2]):
            continue
        if re.sub(r"\W|\d", "", a[2]).lower() != re.sub(r"\W|\d", "", b[2]).lower():
            return "다름"
        out = "같음"
    return out


def _pair(ys, ic, ip):
    """머리줄 연도 차례에서 (올해 칸, 작년 칸) 연도. 석 달·누계가 나란하면(2026 2025 2026 2025) 같은 순번끼리만 짝이다 — 아니면 (1, 1)."""
    yc, yp = ys[ic], ys[ip]
    a, b = [i for i, y in enumerate(ys) if y == yc], [i for i, y in enumerate(ys) if y == yp]
    if len(a) == len(b) and a.index(ic) != b.index(ip):
        return 1, 1
    if len(a) > 1 and len(a) != len(b):                    # 올해 칸이 여럿인데 작년과 짝이 안 맞는다(작년 3분기 | 올해 2분기 | 올해 3분기 | 달러) — 연도만으론 못 가린다
        return None, None
    return yc, yp


def near_year(doc, li, back=70):
    """가로 표·쌍둥이 표 — 그 줄에 딸린 연도(이름표 안 → 위로 가장 가까운 머리말). ('Y', 연도) · ('W', 'cur'|'pri') · None."""
    L = doc.L
    for i in range(li, max(-1, li - back), -1):
        l = L[i]
        s = l.raw
        a, b = _PRI.search(s), _CUR_W.search(s)
        if (a or b) and not (a and b) and len(s.strip()) < 120:
            return ("W", "pri" if a else "cur")
        ys = {y for y, _ in l.years}
        if ys and len(s.strip()) < 170:
            return ("Y", max(ys)) if len(ys) == 1 or re.search(r"至|to |~|–|から|まで", s) else ("M", tuple(sorted(ys)))
    return None


# ── 풀기 ─────────────────────────────────────────────────────────────
class Want:
    """물음 하나: 작년 값 P(이름 -> 백만), 반올림 폭 own, 알고 있는 다른 기간들 known([값표]),
    총매출 rp(작년)·rc(올해) — 모르면 None. sums = 이미 아는 다른 기간의 합계들(작년 연간·앞 분기 …)."""

    def __init__(self, P, own, known, year, rp=None, rc=None, k=1, mk="hk", cad=3, end="", pend="", ax="seg", sums=()):
        self.P = {n: v for n, v in P.items() if v}
        self.own, self.known, self.year, self.rp, self.rc, self.k, self.mk = own, known, year, rp, rc, k, mk
        self.cad, self.end, self.pend, self.ax, self.sums = cad, end, pend, ax, sums


def solve(doc, w, deltas=(-1, 1, -2, 2, -3, 3, -4, 4, -5, 5, -6, 6, -7, 7, -8, 8)):
    """-> (답 목록, 까닭 글). 답 = {"v": {이름: 올해 백만}, "tot": 합계 칸|None, "ev": 증거들, "sc", "where"}"""
    if len(w.P) < 2:
        return [], "작년 값 있는 줄이 둘 미만"
    sols, why = _solve(doc, w, w.P, None, deltas)
    if not sols and len(w.P) >= 2:                         # 우리 한 줄이 공시의 두세 줄을 더한 것일 수 있다
        t = sum(abs(x) for x in w.P.values())
        for n in sorted(w.P, key=lambda n: abs(w.P[n])):
            if len(w.P) == 2 or abs(w.P[n]) <= 0.7 * t:
                s2, _ = _solve(doc, w, {m: v for m, v in w.P.items() if m != n}, None, deltas, n)
                if s2:
                    return s2, ""
    if not sols and len(w.P) >= 3:                         # 「기타」는 우리가 합계에서 뺀 나머지일 수 있다 — 그 줄만 합계 − 나머지로
        t = sum(abs(x) for x in w.P.values())
        for n in [n for n in w.P if REST.search(n) and abs(w.P[n]) <= 0.2 * t]:
            s2, y2 = _solve(doc, w, {m: v for m, v in w.P.items() if m != n}, n, deltas)
            if s2:
                return s2, ""
    return sols, why


def _solve(doc, w, P, rest, deltas, split=None):
    sols, why, won, lost = [], {}, set(), set()
    best_hit = 0
    for sc in SCALES[w.mk]:
        cand = {n: doc.find(v, sc, w.own, not (w.rp and w.rc) and w.k == 1) for n, v in P.items()}
        hit = sum(1 for c in cand.values() if c)
        best_hit = max(best_hit, hit)
        if hit < len(P):
            continue
        digits = sum(len(str(int(max(1, abs(v) / sc)))) for v in P.values())
        if digits < 5:
            continue
        for place, mode in _places(doc, cand, P):
            if not split:
                got = _apply(doc, w, P, rest, place, mode, sc, deltas, why)
                real = any("연도" in g["ev"] or w.rp and w.rc and abs(g["sum"] / w.rc - sum(P.values()) / w.rp) <= 0.002 for g in got)
                (won if real else lost).add(mode)
                sols += got
                continue
            for extra in _split(doc, place, mode, w.P[split], sc, w.own):
                P2, pl2 = dict(P), dict(place)
                for i, (li, ti) in enumerate(extra):
                    P2[(split, i)], pl2[(split, i)] = doc.L[li].tok[ti].v * sc, (li, ti)
                for s in _apply(doc, w, P2, None, pl2, mode, sc, deltas, why):
                    s["v"][split] = sum(s["v"].pop((split, i)) for i in range(len(extra)))
                    if not 0.4 <= (s["v"][split] / s["sum"]) / (w.P[split] / sum(w.P.values())) <= 2.5:
                        continue                           # 그 줄 몫이 확 바뀌었다 — 짝이 틀렸거나 줄의 뜻이 달라졌다
                    s["ev"] = s["ev"] | {"나눠 적힌 줄"}
                    sols.append(s)
    if sols and len(P) == 2 and len(won) == 1 and lost - won:
        # 두 줄뿐이면 상품별 표와 부문별 표의 작년 값이 우연히 같을 수 있다(09963 — 작년엔 부문마다 한 상품뿐). 한쪽만 풀렸으면 어느 쪽이 우리 줄인지 모른다
        return [], "두 가지 표에서 작년 값이 맞는데 한쪽만 읽혀 못 가름"
    if not sols:
        if best_hit < len(P):
            return [], f"작년 값이 글에 없음({best_hit}/{len(P)}줄)"
        return [], max(why, key=why.get) if why else "작년 값은 있으나 한 표에 안 모임"
    return sols, ""


def _places(doc, cand, P):
    """줄마다 작년 값 자리를 하나씩 골라 한 표로 모은다 — [( {이름: (줄, 칸)}, 'V'|'H' )]."""
    names = sorted(P, key=lambda n: (len(cand[n]), -abs(P[n])))
    a, rest = names[0], names[1:]
    seen, out = set(), []
    L = doc.L
    for li, ti in cand[a][:60]:
        xa = L[li].tok[ti].x
        # 가로: 모두 한 줄
        used, pl = {ti}, {a: (li, ti)}
        for n in rest:
            c = [t for l2, t in cand[n] if l2 == li and t not in used]
            if not c:
                break
            pl[n] = (li, c[0])
            used.add(c[0])
        else:
            key = tuple(sorted(pl.values()))
            if key not in seen and rest:
                seen.add(key)
                out.append((pl, "H"))
        # 세로: 한 세로줄에
        used, pl = {li}, {a: (li, ti)}
        for n in rest:
            c = [(abs(l2 - li), l2, t) for l2, t in cand[n] if l2 not in used and abs(l2 - li) <= 90
                 and (t == ti if doc.bar else abs(L[l2].tok[t].x - xa) <= 3 or t == ti and len(L[l2].tok) == len(L[li].tok))]
            if not c:
                break
            _, l2, t = min(c)
            pl[n] = (l2, t)
            used.add(l2)
        else:
            key = tuple(sorted(pl.values()))
            if key not in seen:
                seen.add(key)
                out.append((pl, "V"))
    return out


def _split(doc, pl, mode, want, sc, own):
    """want 를 이루는 같은 표의 안 쓴 칸 두세 개 — 가로 표는 같은 줄, 세로 표는 같은 세로줄(표 위아래 여섯 줄까지). 딱 하나로 정해질 때만."""
    from itertools import combinations
    L, used = doc.L, set(pl.values())
    lines = sorted({li for li, _ in used})
    if mode == "H":
        pool = [(lines[0], t.i) for t in L[lines[0]].tok if (lines[0], t.i) not in used and not t.pct and t.v]
    else:
        li0, ti0 = next(iter(used))
        x0, m = L[li0].tok[ti0].x, len(L[li0].tok)
        pool = []
        for li in range(max(0, lines[0] - 6), min(len(L), lines[-1] + 7)):
            if li in lines:
                continue
            tk = L[li].tok
            t = tk[ti0] if len(tk) == m else None if doc.bar else next((t for t in tk if abs(t.x - x0) <= 3), None)
            if t and not t.pct and t.v:
                pool.append((li, t.i))
    pool = pool[:22]
    got = []
    for r in (2, 3):
        n = len(pool) * (len(pool) - 1) // 2 * (1 if r == 2 else max(1, len(pool) - 2) / 3)
        if n * r * sc > 0.2 * abs(want):                   # 고를 짝이 많은데 숫자 자릿수가 짧으면 우연히 맞는다
            break
        for c in combinations(pool, r):
            tk = [L[li].tok[ti] for li, ti in c]
            if abs(sum(t.v for t in tk) * sc - want) <= 0.55 * r * sc * 10 ** -min(t.d for t in tk) + 0.55 * own:
                got.append(c)
        if got:
            break
    return got if len(got) == 1 else []


_TIMING = re.compile(r"point\s+in\s+time|over\s*time|一時点|一定(?:の)?期間|時點|时点|一段時間|隨時間|随时间", re.I)


def _apply(doc, w, P, rest, pl, mode, sc, deltas, why):
    L = doc.L
    names = list(P)
    lines = sorted({li for li, _ in pl.values()})
    top, bot = lines[0], lines[-1]
    out = []
    if mode == "V" and any(_TIMING.search(L[li].lab) for li in lines):
        why["매출 인식 시점 표"] = why.get("매출 인식 시점 표", 0) + 1   # 제품 = 한 시점, 용역 = 기간 — 작년 값이 같을 수 있지만 우리 줄이 아니다(동인당 03613)
        return out
    if mode == "V" and w.ax == "geo" and any(_TIMING.search(L[li].lab) for li in range(top, bot + 1)):
        why["매출 인식 시점 표"] = why.get("매출 인식 시점 표", 0) + 1   # 지역 물음에 상품·라이선스 표(이노벤트 01801 — 선급 라이선스 줄이 작년 미국 매출과 같았다)
        return out
    if mode == "V" and w.ax == "geo" and any(isinstance(n, str) and misnamed(n, L[li].lab.strip()) for n, (li, _) in pl.items()):
        why["지역 이름표가 다름"] = why.get("지역 이름표가 다름", 0) + 1
        return out

    def no(x):
        why[x] = why.get(x, 0) + 1

    def judge(get, shape, yc, yp, tot_of, fresh=lambda lim: False):
        """get(이름) -> 올해 토큰. 검산하고 답을 out 에."""
        toks = {n: get(n) for n in names}
        if any(t is None for t in toks.values()):
            return no("올해 칸이 빈 줄 있음")
        if any(t.pct for t in toks.values()) or all(t.dash or not t.v for t in toks.values()):
            return
        v = {n: t.v * sc for n, t in toks.items()}
        big = [n for n in names if abs(P[n]) >= 0.02 * sum(abs(x) for x in P.values())]
        if sum(_same(v[n], P[n]) for n in big) >= max(2, 0.6 * len(big)):
            return                                        # 작년 칸이 두 번 찍힌 것
        if sum(abs(P[n]) for n in names if not v[n]) >= 0.3 * sum(abs(x) for x in P.values()):
            return no("작년에 크던 줄이 올해 0")
        if any(P[n] > 0 > v[n] and P[n] >= 0.05 * sum(abs(x) for x in P.values()) for n in names):
            return no("작년에 크던 줄이 올해 음수")
        for K in w.known:
            m = [n for n in (big if len(big) > 1 else names) if K.get(n)]
            if len(m) >= 2 and sum(_same(v[n], K[n]) for n in m) >= 0.7 * len(m):
                return no("이미 아는 다른 기간 칸")
        sp, sv = sum(w.P.values()), sum(v.values())
        res = 0.5 * sc * 10 ** -min(t.d for t in toks.values() if not t.dash)
        tol = res * (len(names) + 1) + 1e-9
        if rest:                                           # 나머지 줄 = 같은 표 합계 − 읽은 줄들. 합계 칸이 있어야만
            ts = tot_of(sp, tol + 0.5 * w.own * (len(names) + 1))
            if not ts:
                return no("나머지 줄을 뺄 합계 칸이 없음")
            t = ts[0]
            if any(abs(x - t) * sc > tol for x in ts):
                return no("작년에 같던 합계 칸들이 올해는 서로 다름")
            if fresh(0.003 * abs(t)):
                return no("작년엔 없던 줄이 나머지에 섞임")    # 스카이워드 — 새로 생긴 인수 수수료 줄
            x = t * sc - sv
            r0, r1 = w.P[rest] / sp, x / (t * sc) if t else 0
            if not r0 or not 0.5 <= r1 / r0 <= 2:
                return no("나머지 줄 몫이 작년과 크게 다름")
            if tol > 0.005 * abs(x):
                return no("나머지 줄이 반올림 오차에 묻힘")
            v[rest] = x
            sv += x
        if not sp or not sv or not 0.2 <= sv / sp <= 5:    # 총매출로 못 견주면 verdict 가 0.55~1.8 로 더 좁게 본다
            return no("올해 합이 작년의 0.2~5배 밖")
        ev = {"나머지"} if rest else set()
        tot = None
        ts = tot_of(sp, tol + 0.5 * w.own * (len(names) + 1))
        if ts:                                             # 작년 합과 같던 칸은 **모두** 올해 합과 같아야 한다 — 하나만 맞으면 소계일 수 있다
            tot = ts[0] * sc
            if any(abs(t * sc - sv) > tol * 1.05 for t in ts):
                return no("올해 줄 합 ≠ 같은 표 합계(새 줄이 생겼거나 다른 기준)")
            ev.add("합계")
        if yc and yp:
            if yc - yp == 1 and yc in (w.year, w.year + 1):
                ev.add("연도")
            else:
                return no(f"머리줄 연도가 올해·작년이 아님")
        out.append({"v": v, "tot": tot, "sum": sv, "ev": ev, "sc": sc, "shape": shape, "where": L[top].n, "res": res,
                    "fresh": not rest and fresh(max(0.0005 * abs(sv / sc), tol / sc))})

    # ① 같은 줄 δ 칸 옆
    for d in deltas:
        x0 = None
        ok = True
        cur = {}
        for n in names:
            li, ti = pl[n]
            tk = L[li].tok
            j = ti + d
            t = tk[j] if 0 <= j < len(tk) else None
            if t is None or (mode == "H" and (li, j) in pl.values()):
                ok = False
                break
            cur[n] = t
        if ok and mode == "V" and not doc.bar:             # PDF — 올해 칸도 한 세로줄이어야 한다
            xs = sorted(t.x for t in cur.values())
            x0 = xs[len(xs) // 2]
            if xs[-1] - xs[0] > 5 and len({len(L[pl[n][0]].tok) for n in names}) > 1:   # 칸 수가 다 같으면 차례가 맞다(글자 자리는 조금씩 밀린다)
                for n in names:
                    li, _ = pl[n]
                    c = [t for t in L[li].tok if abs(t.x - x0) <= 4]
                    if not c:
                        ok = False
                        break
                    cur[n] = c[0]
        if not ok:
            why.setdefault("올해 칸이 옆에 없음", 0)
            continue
        def dup(n):
            """작년 칸이 똑같은 다른 줄(가로 표면 다른 칸)이 옆에 있는데 올해 칸은 다른가 — 작년엔 한 품목뿐이라 소계와 같았던 것(09689·02181)."""
            li, ti = pl[n]
            t0, j = L[li].tok[ti], cur[n].i
            if abs(t0.v) * 10 ** t0.d < 100:
                return False
            if mode == "H":
                tk = L[li].tok
                return any((li, o.i) not in pl.values() and o.v == t0.v and 0 <= o.i + d < len(tk) and tk[o.i + d].v != cur[n].v for o in tk)
            for l2 in range(max(0, top - 12), min(len(L), bot + 16)):
                tk = L[l2].tok
                if l2 not in lines and len(tk) == len(L[li].tok) and tk[ti].v == t0.v and tk[j].v != cur[n].v:
                    return True
            return False
        twice = any(dup(n) for n in names)
        a = pl[names[0]]
        if mode == "V":
            l0 = L[a[0]]
            xp = l0.tok[a[1]].x
            real = [t.i for t in l0.tok if not t.pct]       # % 칸을 뺀 칸 차례
            yc, yp = head_years(doc, top, x0 or cur[names[0]].x, xp, len(real), real.index(a[1] + d) if a[1] + d in real else -1,
                                real.index(a[1]))

            def tot_of(sp, tol, d=d, x0=x0, xp=xp):
                got = []
                for li in list(range(bot + 1, min(len(L), bot + 16))) + list(range(top - 1, max(-1, top - 12), -1)) + \
                        [i for i in range(top, bot) if i not in lines]:
                    tk = L[li].tok
                    if doc.bar:
                        j = a[1]
                        if 0 <= j < len(tk) and 0 <= j + d < len(tk) and abs(tk[j].v * sc - sp) <= tol and not tk[j + d].pct:
                            got.append(tk[j + d].v)
                    else:
                        p = [t for t in tk if abs(t.x - xp) <= 3 and abs(t.v * sc - sp) <= tol]
                        c = [t for t in tk if abs(t.x - x0) <= 4]
                        if p and c:
                            got.append(c[0].v)
                return got
        else:
            yc = yp = None

            def tot_of(sp, tol, d=d):
                tk = L[top].tok
                return [tk[j + d].v for j, t in enumerate(tk)
                        if (top, j) not in pl.values() and abs(t.v * sc - sp) <= tol and 0 <= j + d < len(tk) and not tk[j + d].pct]
        def fresh(lim, d=d, x0=x0):
            """표 안에 작년 칸은 비고(줄표) 올해 칸만 찬 줄이 있나."""
            if mode != "V":
                return False
            li0, ti0 = a
            for li in range(max(0, top - 4), min(len(L), bot + 10)):
                tk = L[li].tok
                if li in lines or len(tk) != len(L[li0].tok) or not 0 <= ti0 + d < len(tk):
                    continue
                if (tk[ti0].dash or not tk[ti0].v) and abs(tk[ti0 + d].v) > lim and not tk[ti0 + d].pct:
                    return True
            return False
        n0 = len(out)
        judge(lambda n: cur[n], f"{mode}{d:+d}", yc, yp, tot_of, fresh)
        for o in out[n0:]:
            o["dup"] = twice

    # ② 이름표가 같은 다른 줄의 같은 칸(가로 표 두 줄 · 쌍둥이 표)
    for sgn in (-1, 1):
        mp = _twin(doc, lines, sgn, mode, no)
        if mp:
            sh = [mp[li] - li for li in lines]
            if not doc.bar and any(abs(a.x - b.x) > 14 for li in lines for a, b in zip(L[li].tok, L[mp[li]].tok)):
                no("쌍둥이 표 칸 자리가 안 맞음")
                continue
            t2 = min(mp.values())
            if {near_dur(doc, t2), near_dur(doc, top)} - {None} and near_dur(doc, t2) != near_dur(doc, top):
                no("쌍둥이 표 기간 길이가 다름")            # 석 달 표와 누계 표(스탠더드에어로 — 2025 석 달 옆에 2026 여섯 달)
                continue
            yc, yp = near_year(doc, t2), near_year(doc, top)
            a = b = None
            if yc and yp:
                if yc[0] == "W" and yp[0] == "W":
                    a, b = (w.year, w.year - 1) if (yc[1], yp[1]) == ("cur", "pri") else (1, 1)
                elif yc[0] == "Y" and yp[0] == "Y":
                    a, b = yc[1], yp[1]

            def tot_of(sp, tol):
                if mode == "H":
                    return [L[mp[top]].tok[j].v for j, t in enumerate(L[top].tok)
                            if (top, j) not in pl.values() and abs(t.v * sc - sp) <= tol]
                ti, got = pl[names[0]][1], []
                for li in range(bot + 1, min(len(L), bot + 12)):
                    tk = L[li].tok
                    if len(tk) > ti and abs(tk[ti].v * sc - sp) <= tol and L[li].key:
                        for i in doc.by.get(L[li].key) or []:
                            if abs((i - li) - sh[-1]) <= 6 and len(L[i].tok) > ti:
                                got.append(L[i].tok[ti].v)
                                break
                # 이름 없는 합계 줄 — 두 표 저마다 마지막 줄 밑에서 처음 만나는 이름 없는 숫자 줄끼리 짝이다(01521 — 새 줄이 생기면 자리가 밀린다)
                f = lambda b: next((i for i in range(b + 1, min(len(L), b + 9)) if not L[i].key and len(L[i].tok) > ti), None)
                a0, b0 = f(bot), f(mp[bot])
                if a0 is not None and b0 is not None and abs(L[a0].tok[ti].v * sc - sp) <= tol:
                    got.append(L[b0].tok[ti].v)
                return got

            def fresh2(lim):
                """올해 표에만 있는 줄 — 올해 표의 첫 줄과 끝 줄 사이에 작년 줄과 짝이 없는 숫자 줄."""
                if mode != "V":
                    return False
                ti, used = pl[names[0]][1], set(mp.values())
                return any(i not in used and len(L[i].tok) == len(L[lines[0]].tok) and not L[i].tok[ti].pct and abs(L[i].tok[ti].v) > lim and L[i].key
                           and not any(abs((i - x) - sh[0]) <= 8 for x in doc.by.get(L[i].key) or []) for i in range(min(used), max(used)))
            judge(lambda n: L[mp[pl[n][0]]].tok[pl[n][1]], f"{mode}{'위' if sgn < 0 else '아래'}", a, b, tot_of, fresh2)
    return out


_DUR = re.compile(r"\b(three|six|nine|twelve)[\s-]+months?\b|\b(fiscal year|year|years|quarter|half[- ]year)\s+ended\b", re.I)


def near_dur(doc, li):
    """표 위쪽에서 가장 가까운 기간 길이 글('Three months ended')."""
    for i in range(li - 1, max(-1, li - 14), -1):
        m = _DUR.search(doc.L[i].raw)
        if m:
            return (m.group(1) or m.group(2)).lower().replace("quarter", "three").replace("half-year", "six").replace("years", "year").replace("twelve", "year").replace("fiscal year", "year")
    return None


def _twin(doc, lines, sgn, mode, no):
    """작년 줄들과 이름표가 같은 다른 줄들 — 줄 차례가 그대로 옮겨진 가장 가까운 자리(sgn 방향). {줄: 짝} 또는 None."""
    L = doc.L

    def pool(li, a, b):
        l = L[li]
        if not l.key and mode != "H":
            return []
        c = doc.by.get(l.key) or [] if l.key else range(max(0, a), min(len(L), b + 1))
        return [i for i in c if a <= i <= b and i not in lines and L[i].key == l.key and len(L[i].tok) == len(l.tok)]
    l0 = lines[0]
    first = pool(l0, l0 - 170, l0 - 1) if sgn < 0 else pool(l0, l0 + 1, l0 + 170)
    for f in sorted(first, key=lambda i: abs(i - l0)):
        mp, s = {l0: f}, f - l0
        for li in lines[1:]:
            c = [i for i in pool(li, li + s - 8, li + s + 8) if i > max(mp.values())]
            if not c:
                break
            mp[li] = min(c, key=lambda i: abs(i - li - s))
            s = mp[li] - li
        else:
            return mp
    if first:
        no("쌍둥이 표 줄 차례가 안 맞음")
    return None


def tied(w):
    """작년 값이 똑같은 두 줄 — 숫자만으로는 어느 줄이 어느 줄인지 못 가른다(아스테라랩스 1Q25 미국 3.3 · 기타 3.3)."""
    vs = sorted(w.P.values())
    return any(b - a <= 1.1 * w.own and abs(b) > 0 for a, b in zip(vs, vs[1:]))


def agree(src, w, s, prior, expect, tol):
    """글(또는 XBRL) 전체에서 작년 합계 prior 옆에 올해 합계 expect 가 있나 -> (있음, 없음)."""
    if isinstance(src, Xb):
        return src.agree(w, prior, expect, tol)
    return src.agree(prior, expect, sorted({s["sc"], 1e-6, 1e-3, 1.0}) if w.mk != "jp" else sorted({s["sc"], 1e-3, 1.0}), w.own, tol)


def verdict(sols, w, src):
    """답들 -> (쓸 답, 까닭). **총매출과 맞아야 싣는다.** 셋 중 하나:
      매출    우리 실적 차트의 올해 총매출과 맞음(합/매출 비가 작년과 0.2% 안에서 같음)
      글매출  우리 총매출이 아직 없다(공시 직후) — 작년 총매출이 글에 찍힌 자리마다 우리가 읽은 올해 합이 옆에 있음. 나중에 우리 총매출로 다시 잰다
      글합계  총매출과 기준이 다른 표(부문 간 매출이 든 것) — 작년 합이 찍힌 자리마다 올해 합이 옆에 있음
    서로 다른 답이 나오면 버린다."""
    good, why = [], {}
    sp = sum(w.P.values())
    nn = len(w.P) + 1

    def no(x):
        why[x] = why.get(x, 0) + 1
    for s in sols:
        ev, sv = set(s["ev"]), s["sum"]
        if ev & {"나머지", "나눠 적힌 줄"} and "연도" not in ev:   # 덜 단단한 짝 — 머리줄 연도까지 있어야
            no("올해 칸이라는 증거 없음")
            continue
        if len(w.P) == 2 and isinstance(src, Doc) and any(src.agree(x, s["v"][n], [s["sc"]], w.own, s["res"] * nn)[1] for n, x in w.P.items() if n in s["v"]):
            no("두 줄뿐인데 다른 표의 올해 값이 다름")       # 줄이 둘이면 뜻이 다른 표와 작년 값이 우연히 맞는다 — 글 어디서나 같은 답이어야
            continue
        r0 = sp / w.rp if w.rp else 0
        whole = lambda: agree(src, w, s, sp, sv, s["res"] * nn)
        if w.rp and w.rc and abs(sv / w.rc / r0 - 1) <= 0.002 + s["res"] * nn / w.rc / r0:
            ev |= {"매출"}
        else:
            if w.k > 1 and not (w.rp and w.rc):
                no("올해 총매출이 아직 없음")                # 누계 − 앞 기간은 그 사이 중단영업으로 다시 낸 해에 엉뚱한 값이 된다(06680 · 00656 · 01066) — 총매출로 재야만
                continue
            if any(_same(sv, x, 5e-4) for x in w.sums):
                no("이미 아는 다른 기간의 합")               # 다이킨 6368 — [전년 3Q | 전년 통기 | 올해 3Q | 예상] 에서 전년 통기를 집었다
                continue
            if s.get("fresh"):
                no("작년엔 없던 줄이 표에 있음")
                continue
            if not {"합계", "연도"} <= ev and not (w.rp and not w.rc and "연도" in ev):
                no("올해 총매출이 아직 없음" if w.rp and not w.rc else "올해 합이 우리 총매출과 안 맞음" if w.rp else "합을 견줄 데가 없음")
                continue
            if w.rp and w.rc:
                if abs(r0 - 1) <= 0.03 and abs(sv / w.rc - r0) > 0.02 or abs(sv / w.rc / r0 - 1) > 0.15:   # 작년엔 매출과 맞던 표가 올해는 안 맞는다(액셀러런트)
                    no("올해 합이 우리 총매출과 안 맞음")
                    continue
                y, n = whole()
                if not y or n:
                    no("작년 합 옆에 올해 합이 없는 자리가 있음")
                    continue
                ev |= {"글합계"}
            elif w.rp:
                if w.mk == "jp":                           # 일본 표는 통기 예상·전년 통기 칸이 섞인다 — 총매출이 올 때까지 기다린다(대개 같은 날)
                    no("올해 총매출이 아직 없음")
                    continue
                one = abs(r0 - 1) <= 1e-4 + s["res"] * nn / w.rp
                y, n = agree(src, w, s, w.rp, sv / r0, s["res"] * nn if one else 0.002 * abs(sv / r0))
                if not y or n:
                    no("올해 총매출이 아직 없음" if not y else "작년 총매출 옆에 올해 합이 없는 자리가 있음(소계일 수 있다)")
                    continue
                y, n = whole()
                if n:
                    no("작년 합 옆에 올해 합이 없는 자리가 있음")
                    continue
                ev |= {"글매출"}
            else:
                y, n = whole()
                if y < 2 or n:
                    no("총매출을 모르고 글의 합계로도 못 믿음")
                    continue
                ev |= {"글합계"}
        if not ev & {"연도", "매출"}:
            why["올해 칸이라는 증거 없음"] = why.get("올해 칸이라는 증거 없음", 0) + 1
            continue
        if not ev & {"연도", "합계"} and s["res"] * (len(w.P) + 1) > 0.001 * abs(s["sum"]):
            why["어림수라 총매출만으론 못 믿음"] = why.get("어림수라 총매출만으론 못 믿음", 0) + 1
            continue
        if "매출" in ev and not 0.4 <= s["sum"] / sp <= 2.5 and not {"합계", "연도"} <= ev:
            why["크게 바뀌었는데 증거가 모자람"] = why.get("크게 바뀌었는데 증거가 모자람", 0) + 1
            continue
        if "매출" not in ev and not 0.55 <= s["sum"] / sp <= 1.8:       # 총매출로 못 견주면 누계 칸을 집었을 수 있다
            why["올해 합이 작년의 0.55~1.8배 밖(총매출로 못 견줌)"] = why.get("올해 합이 작년의 0.55~1.8배 밖(총매출로 못 견줌)", 0) + 1
            continue
        good.append((len(ev), s, ev))
    if not good:
        return None, max(why, key=why.get) if why else "답 없음"
    if any("매출" in e for _, _, e in good):              # 우리 총매출과 맞은 것이 있으면 그것만
        good = [g for g in good if "매출" in g[2]]
    if all(g[1].get("dup") for g in good):
        return None, "작년 값이 같은 줄이 둘이라 못 가름"
    good.sort(key=lambda g: (bool(g[1].get("dup")), -g[0], g[1]["res"]))
    s = good[0][1]
    for _, o, _ in good[1:]:
        tol = lambda n: max(o["res"], s["res"]) * 2.2 + 1e-9
        if any(abs(o["v"][n] - s["v"][n]) > tol(n) for n in s["v"]):
            return None, "두 표가 서로 다른 답"
    s["ev"] = good[0][2]
    if tied(w):
        ns = sorted(w.P, key=lambda n: w.P[n])
        for a, b in zip(ns, ns[1:]):
            if w.P[b] - w.P[a] <= 1.1 * w.own and abs(s["v"].get(a, 0) - s["v"].get(b, 0)) > 2.2 * s["res"]:
                return None, "작년 값이 같은 줄이 둘이라 못 가름"
    return s, ""


# ── XBRL(미국 10-Q·10-K·20-F) — 글자 대신 꼬리표 달린 숫자 ──────────────────
_CC = {"미국": "US", "캐나다": "CA", "멕시코": "MX", "브라질": "BR", "영국": "GB", "독일": "DE", "프랑스": "FR", "이탈리아": "IT", "스페인": "ES", "네덜란드": "NL",
       "스위스": "CH", "아일랜드": "IE", "이스라엘": "IL", "중국": "CN", "홍콩": "HK", "대만": "TW", "일본": "JP", "한국": "KR", "인도": "IN", "싱가포르": "SG",
       "말레이시아": "MY", "태국": "TH", "베트남": "VN", "호주": "AU"}


_CC2 = {v: k for k, v in _CC.items()}
_AREA = [(re.compile(k), re.compile(e, re.I)) for k, e in (
    ("유럽|EMEA|영국|독일|프랑스|이탈리아|스페인|네덜란드|스위스|아일랜드", "Europe|EMEA|EU\\b|United ?Kingdom|German|欧州|歐洲|欧洲"),
    ("아시아|아태|APAC|중국|중화|일본|한국|홍콩|대만|인도|싱가포르|말레이시아|태국|베트남", "Asia|APAC|China|PRC|Japan|Korea|Hong ?Kong|Taiwan|India\\b|Singapore|アジア|亞洲|亚洲|日本|中国|中國|韓国|台湾|香港"),
    ("미주|아메리카|북미|남미|라틴|미국|캐나다|멕시코|브라질", "America|United ?States|\\bU\\.?S\\.?A?\\b|LATAM|Canad|Mexic|Brazil|米国|北米|米州|美國|美国|北美|美洲|中南米"),
    ("중동|아프리카|EMEA|이스라엘", "Middle ?East|Africa|EMEA|Israel|中東"))]


def misnamed(name, lab):
    """지역 이름(우리 한글)과 공시의 이름표가 **서로 다른 곳을 뜻하는가**. 하나라도 모르는 말이면 False(모르면 막지 않는다).
    숫자만 보고 찾으므로, 회사가 작년 칸의 두 지역을 바꿔 달면 올해 값도 바뀐다(INOD 2Q24 캐나다·네덜란드, WOLF 2Q25 유럽·아시아)."""
    lab = re.split(r"Excluding|excluding|除く", lab)[0] if not lab.endswith("除く") else ""
    lab = {"UK": "GB"}.get(lab, lab)
    if re.fullmatch(r"[A-Z]{2}", lab):
        if name in _CC:
            return _CC[name] != lab
        lab = _CC2.get(lab, "")
        b = {i for i, (k, _) in enumerate(_AREA) if lab and k.search(lab)}
    else:
        if re.search(r"Non|Other|Rest|Foreign|Outside|その他|其他", lab, re.I):
            return False
        b = {i for i, (_, e) in enumerate(_AREA) if e.search(lab)}
    if re.search("기타|해외|비 |그 밖|제외|외$", name):
        return False
    a = {i for i, (k, _) in enumerate(_AREA) if k.search(name)}
    return bool(a and b and not a & b)


class Xb:
    """SEC 인스턴스의 매출 따위 사실들. facts = [(꼬리표, 'YYYYMMDD' 끝날, 분기 수, '축=멤버;축=멤버;', 값)].
    기간이 꼬리표에 적혀 있어 '올해 칸' 을 짐작할 일이 없다 — 작년 값과 같은 (꼬리표·축·멤버)를 찾아 그 올해 값을 읽는다."""

    def __init__(self, facts):
        self.t = {}
        for tag, d, q, dims, v in facts:
            if q:
                self.t.setdefault((tag, dims), {})[(d, q)] = v
        self.fam = {}
        self.tot = {}                                      # 축 없는(또는 나머지 축만 있는) 사실 — 합계 후보
        for tag, dims in self.t:
            self.tot.setdefault(dims, []).append((tag, dims))
            ps = [p for p in dims.split(";") if p]
            for i, p in enumerate(ps):
                r = ";".join(ps[:i] + ps[i + 1:])
                for tg in (tag, "*"):                      # * = 멤버마다 꼬리표가 다른 회사(PTC 의 LicenseRevenue·SupportRevenue)
                    self.fam.setdefault((tg, p.split("=")[0], r), []).append((tag, dims))

    def at(self, key, end, q):
        w = date.fromisoformat(end)
        for (d, qq), v in self.t.get(key, {}).items():
            if qq == q and abs((date(int(d[:4]), int(d[4:6]), int(d[6:8])) - w).days) <= 16:
                return v / 1e6
        return None

    def agree(self, w, prior, expect, tol):
        """축 없는 사실 가운데 작년 값이 prior 인 것마다 올해 값이 expect 인가 -> (같은 것, 다른 것)."""
        yes = no = 0
        for k in self.tot.get("", []):
            x = self.at(k, w.pend, w.k * w.cad // 3)
            if x and abs(x - prior) <= 0.55 * w.own + 2e-6 * abs(prior) + 1e-6:
                y = self.at(k, w.end, w.k * w.cad // 3)
                if y is not None:
                    yes, no = (yes + 1, no) if abs(y - expect) <= tol + 1e-6 * abs(expect) + 1e-6 else (yes, no + 1)
        return yes, no

    def solve(self, w):
        P, q = w.P, w.k * w.cad // 3
        t = sum(abs(x) for x in P.values())
        sols, why, best, bad_ax, ok_ax = [], {}, 0, set(), set()

        def no(x):
            why[x] = why.get(x, 0) + 1
            bad_ax.add(ax)
        for (tag, ax, rest), keys in sorted(self.fam.items(), key=lambda f: f[0][0] == "*"):
            if len(keys) < 2 or tag == "*" and sols or ax.startswith("Timing") or \
                    w.ax == "geo" and ax.startswith("ProductOrService"):   # 상품 축은 지역이 아니다(우라늄로열티 — 판매·로열티가 캐나다·나미비아와 우연히 같았다)
                continue
            pri = {k: self.at(k, w.pend, q) for k in keys}
            pri = {k: v for k, v in pri.items() if v}
            used, pick, miss, amb = set(), {}, [], None
            for n in sorted(P, key=lambda n: -abs(P[n])):
                c = [k for k, v in pri.items() if k not in used and abs(v - P[n]) <= 0.55 * w.own + 1e-6 * abs(v)]
                if len(c) > 1 and len({None if (y := self.at(k, w.end, q)) is None else round(y, 6) for k in c}) > 1:
                    amb = n                                # 작년엔 한 품목뿐이라 소계와 값이 같았다(미럼 — 제품 매출 68.9 를 리브마를리로 읽었다)
                    break
                if c:
                    pick[n] = [min(c, key=lambda k: abs(pri[k] - P[n]))]
                    used.add(pick[n][0])
                else:
                    miss.append(n)
            best = max(best, len(pick))
            if amb:
                no("작년 값이 같은 멤버가 둘(올해 값이 다름)")
                continue
            if not pick:
                continue
            if w.ax == "geo" and any(misnamed(n, ks[0][1].split(ax + "=")[-1].split(";")[0]) for n, ks in pick.items() if len(ks) == 1):
                no("지역 이름표가 다름")
                continue
            if any(re.fullmatch(r"[A-Za-z]{6,}", n) and n[:5].lower() not in ks[0][1].lower() for n, ks in pick.items() if len(ks) == 1):
                no("제품 이름과 멤버 이름이 다름")            # 아센디스 — 첫 약 하나뿐이던 '상업 매출' 에 새 약이 섞였다(SKYTROFA 66.5 → 실제 65.0)
                continue
            sp = sum(P.values())
            tots = []                                      # [(작년 합계, 올해 합계)] — 같은 꼬리표 먼저, 그다음 작년 값이 우리 합과 같은 것
            for d in dict.fromkeys((rest + ";" if rest else "", "")):
                for k in self.tot.get(d, []):
                    x, y = self.at(k, w.pend, q), self.at(k, w.end, q)
                    if x and y and (k[0] == tag or abs(x - sp) <= 0.55 * w.own * (len(P) + 1) + 1e-6 * x):
                        tots.append((x, y))
            tots.sort(key=lambda z: abs(z[0] - sp))
            tp, tc = tots[0] if tots else (None, None)
            resid = None
            for n in list(miss):                           # 우리 한 줄 = 멤버 두세 개의 합
                from itertools import combinations
                pool = [k for k in pri if k not in used][:18]
                got = []
                for r in (2, 3):
                    got = [c for c in combinations(pool, r) if abs(sum(pri[k] for k in c) - P[n]) <= 0.55 * w.own + 1e-6 * abs(P[n])]
                    if got:
                        break
                if len(got) == 1 and len(miss) == 1:
                    pick[n] = list(got[0])
                    miss.remove(n)
            if len(miss) == 1 and len(P) >= 3 and REST.search(miss[0]) and abs(P[miss[0]]) <= 0.2 * t and tp and \
                    abs(tp - sum(P.values())) <= 0.55 * w.own * (len(P) + 1):
                resid = miss.pop()
            if miss:
                continue
            v = {}
            for n, ks in pick.items():
                xs = [self.at(k, w.end, q) for k in ks]
                if any(x is None for x in xs):
                    v = None
                    break
                v[n] = sum(xs)
            if v is None:
                no("올해 값이 없는 줄 있음")
                continue
            if resid:
                v[resid] = tc - sum(v.values())
                r0, r1 = P[resid] / tp, v[resid] / tc
                if not 0.5 <= r1 / r0 <= 2:
                    no("나머지 줄 몫이 작년과 크게 다름")
                    continue
            sv = sum(v.values())
            if not sp or not 0.2 <= sv / sp <= 5:
                no("올해 합이 작년과 너무 다름")
                continue
            ev = {"연도"}
            if tp and tc:
                if abs(tp - sp) <= 0.55 * w.own * (len(P) + 1) + 1e-6 * tp:
                    if not all(abs(y - sv) <= 1e-4 * abs(y) + 0.002 for x, y in tots if abs(x - tp) <= 1e-6 * tp):   # 하나라도 다르면 소계다(앨리슨)
                        no("올해 줄 합 ≠ 합계(새 줄이 생겼거나 다른 기준)")
                        continue
                    ev.add("합계")
                elif abs(sp / tp - sv / tc) <= 0.002:
                    ev.add("합계 비")
            if resid:
                ev.add("나머지")
            ok_ax.add(ax)
            sols.append({"v": v, "tot": tc, "sum": sv, "ev": ev, "sc": 1e-6, "shape": "XBRL " + ax + (" +" + rest if rest else ""), "where": tag, "res": 1e-6})
        if sols and bad_ax - ok_ax:                        # 다른 축에서도 작년 값이 다 맞았는데 올해가 안 맞았다 — 어느 축이 우리 축인지 모른다(아이렌)
            return [], "두 축에서 작년 값이 맞아 못 가름"
        if not sols:
            return [], (max(why, key=why.get) if why else f"작년 값이 XBRL 에 없음({best}/{len(P)}줄)")
        return sols, ""


def answer(src, w):
    """물음 하나의 답 — 글(Doc)이든 XBRL(Xb)이든. (답, 까닭)."""
    if len(w.P) < 2:
        return None, "작년 값 있는 줄이 둘 미만"
    sols, why = src.solve(w) if isinstance(src, Xb) else solve(src, w)
    return verdict(sols, w, src) if sols else (None, why)


# ── 수주(ord) — 값이 하나라 열쇠가 약하다: 줄 이름에 수주 낱말이 있어야 하고 올해라는 증거(머리줄 연도·찍힌 증감)가 있어야 한다 ─────────
ORD = {"us": re.compile(r"backlog|\borders?\b|\bbookings?\b|\bawards?\b|orders?book", re.I),
       "jp": re.compile(r"受注|契約残|契約高|繰越|手持"), "hk": re.compile(r"backlog|\borders?\b|\bcontracts?\b|訂單|订单|新簽|新签|合約|合同|手持", re.I)}


def pull(rules, text, step=False):
    """회사별 문장·표 규칙(ord.find) -> 백만. 첫 묶음 숫자, 둘째 묶음 billion|million. step=True 면 (값, 찍힌 자릿수의 반올림 폭)."""
    for r in rules or []:
        try:
            m = re.search(r["re"], text, re.I | re.M)
        except re.error:
            continue
        if m:
            try:
                v = float(m.group(1).replace(",", ""))
            except (ValueError, AttributeError, IndexError):
                continue
            u = (m.group(2) or "").lower() if m.lastindex and m.lastindex > 1 else ""
            f = (1000 if u.startswith("b") else 1) * r.get("mul", 1)
            if step:
                g = m.group(1)
                return round(v * f, 3), 0.5 * abs(f) * 10 ** -(len(g.split(".")[1]) if "." in g else 0)
            return round(v * f, 3)
    return (None, 0.0) if step else None


def solve_ord(doc, want, own, year, mk, known):
    """작년 값 want(백만)를 수주 줄에서 찾아 그 줄의 올해 칸 -> (값, 까닭). 올해 증거 = 미국은 머리줄 연도, 일본·홍콩은 찍힌 증감."""
    got, seen, doubt = [], False, []
    L, rx = doc.L, ORD[mk]
    for sc in SCALES[mk]:
        for li, ti in doc.find(want, sc, own):
            l = L[li]
            tk = l.tok[ti]
            if tk.v * 10 ** tk.d < (100 if mk == "us" else 1000):   # 자릿수가 짧은 숫자는 아무 데나 맞는다
                continue
            if mk != "us" and not re.search(r"合計|總計|总计|総計|計$|受注|連結|全社|訂單|订单|新簽|新签|total|backlog|order", l.key):
                continue                                   # 한 사업부 줄이 우연히 같은 숫자(에쿠시오 NTT 설비 2,407)
            near = [l.lab] + [L[i].raw for i in range(li - 1, max(-1, li - (4 if mk == "us" else 16)), -1)]
            if not rx.search(l.lab) and (l.lab and mk == "us" and not re.search(r"total|consolidated", l.lab, re.I) or not any(rx.search(x) for x in near)):
                if mk == "us" or not re.search(r"計$", l.key):
                    continue
                here = doubt                               # 수주라는 말이 없는 합계 줄 — 답으로는 안 쓰고, 다른 답이 나오면 못 믿는 표시로만
            else:
                seen, here = True, got
            real = [t.i for t in l.tok if not t.pct]
            for t in l.tok:
                if t.pct or t.dash or t.i == ti or not t.v:
                    continue
                if mk != "us":
                    # 일본·홍콩 표는 끝에 통기 예상 칸이, 앞에 다시 낸 작년 칸이 붙는다(에바라·미쓰비시중공업) — 연도 대신
                    # **같은 줄에 찍힌 증감**(올해 − 작년, 또는 증감률·전년비)이 우리 셈과 맞는 칸만 믿는다
                    df, u = t.v - tk.v, 1.1 * 10 ** -min(t.d, tk.d)
                    pc = (t.v / tk.v - 1) * 100
                    if any(abs(o.v - tk.v - t.v) <= u for o in l.tok if o.i not in (t.i, ti)):
                        continue                           # t 가 증감 칸이다(간덴코 — 세 배 가까이 늘어 증감률 188.3% 가 전년비처럼 보였다)
                    if abs(df) < 3 * u or t.v * 10 ** t.d < 1000 or not 0.4 <= t.v / tk.v <= 2.5 or not any(o.i > max(t.i, ti) and o.v and (
                            abs(o.v - df) <= u and abs(o.v) * 10 ** o.d >= 10 or o.d >= 1 and abs(pc) >= 1 and
                            (abs(o.v - pc) <= 0.11 or abs(o.v - pc - 100) <= 0.11)) for o in l.tok):
                        continue
                else:
                    yc, yp = head_years(doc, li, t.x, tk.x, len(real), real.index(t.i), real.index(ti))
                    if not (yc and yp and yc - yp == 1 and yc in (year, year + 1)):
                        continue
                v = t.v * sc
                if not 0.2 <= v / want <= 5 or any(_same(v, k, 1e-4) for k in known):
                    continue
                here.append((v, 0.5 * sc * 10 ** -t.d))
    if not got:
        return None, "수주 줄은 있으나 올해 칸을 못 가림" if seen else "작년 값이 수주 줄에 없음"
    v, r = min(got, key=lambda g: g[1])
    if any(abs(x - v) > 1.1 * (r + s) for x, s in got + doubt):
        return None, "수주 칸이 서로 다른 답"
    return v, ""
