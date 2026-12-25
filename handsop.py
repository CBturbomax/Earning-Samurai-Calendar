# -*- coding: utf-8 -*-
"""**사업부별 이익(sop)의 새 기간을 새 공시에서 읽는다 — 작년 이익과 작년 매출을 함께 열쇠로**(12/24, hand_next.py 가 쓴다. AI 없음).

매출(handread.py)은 읽은 합이 총매출과 맞는지로 끝에 걸러지지만 이익은 그럴 데가 없다. 부호가 갈리고, 값이 작아 우연히 맞고,
본사 비용 때문에 합이 회사 영업이익과도 다르다. 그래서 **이익과 매출이 같은 표의 같은 칸에서 함께 맞는 줄만** 믿는다.

표 모양(실제 공시에서 본 것 전부)
  가로   칸 = 사업부. 매출 줄과 이익 줄이 위아래로 선다(홍콩 공고의 열에 여덟) — 올해는 이름표가 같은 다른 줄(표가 두 벌), 옆 칸, 또는 바로 윗줄(인포시스)
  세로   줄 = 사업부. 매출 칸과 이익 칸이 한 줄에(매출 | 원가 | 총이익), 또는 매출 토막과 이익 토막이 위아래로. 토막마다 올해로 옮기는 길이
         다를 수 있고(CK허치슨 — 매출은 두 벌, 이익은 옆 칸), 줄 이름표가 다르면('Subtotal' ↔ 사업부 이름) 줄 차례와 값으로 잇는다
  낱장   사업부마다 표가 하나. 이름표가 같은 이익 줄이 사업부 수만큼 되풀이된다
우리 한 줄이 공시의 두세 칸을 더한 것이면(기업금융 = 자문 + 자기자본투자) **이익과 매출이 같은 칸 묶음으로 함께 맞을 때만** 푼다.

검산(하나라도 어긋나면 안 싣고 까닭을 준다)
  ① 작년 이익·작년 매출이 모두 맞는다(찍힌 자릿수의 반올림까지, 부호까지). 둘 다 맞은 사업부가 둘 이상
  ② 작년에 합계와 같던 칸은 올해도 합계와 같고, 작년에 '앞 칸들의 합 = 끝 칸' 이던 줄은 올해도 그렇다(괄호를 못 읽은 음수·새 사업부를 잡는다)
  ③ 올해 칸이라는 증거 — 머리줄의 연도·달·기간 길이(본문 너머 딴 표의 연도는 안 본다), 또는 매출 합/총매출이 작년과 같은 비
  ④ 총매출이 아직 없으면 글로 — 작년 매출 합이 찍힌 자리마다 올해 합이 옆에 있어야 한다(표 밖에 새 매출 줄·새 사업부가 생긴 것을 잡는다)
  ⑤ 이미 아는 다른 기간의 값, 매출과 똑같은 이익, 이익률 칸이면 버린다
  ⑥ 작년 값이 같던 다른 줄·다른 표의 올해 값이 갈리면(작년엔 같던 '부문이익' 과 '영업이익') 어느 쪽인지 모르니 버린다."""
import re
from itertools import combinations

import handread as hr

NEAR = 45                                                  # 매출 줄과 이익 줄이 이만큼(줄) 안이면 한 표
_PL = re.compile(r"(loss(?:es)?|profits?|gains?|earnings|溢利|虧損|亏损|盈利|利潤|利润)")
_DUR = re.compile(r"\b(three|six|nine|twelve)[\s-]+months?\b|\b(3|6|9|12)[\s-]+months?\s+(?:period\s+)?end(?:ed|ing)\b|\b(year|quarter|half[- ]year|first half|second half)\b[^.]{0,12}\bended\b|止(三|六|九|十二)個月|止(三|六|九|十二)个月|止(年度)|"
                  r"\b(three|six|nine|twelve)-month\b", re.I)
_LEN = {"three": 3, "quarter": 3, "三": 3, "six": 6, "half-year": 6, "half year": 6, "first half": 6, "second half": 6, "六": 6, "nine": 9, "九": 9,
        "twelve": 12, "year": 12, "十二": 12, "年度": 12, "3": 3, "6": 6, "9": 9, "12": 12}
_BADLAB = re.compile(r"depreciation|amorti[sz]ation|\bassets?\b|liabilit|capital expenditure|additions? to|折舊|折旧|攤銷|摊销|資產|资产|負債|负债|資本開支", re.I)
_OKLAB = re.compile(r"profit|loss|result|ebit|earning|income|contribution|margin|before|after|溢利|業績|业绩|利潤|利润|毛利", re.I)


class Ask:
    """물음 하나. V·R = 작년 이익·매출 {이름: 백만}. R 이 None 인 이름은 매출을 모르는 줄이다. ov·orr = 우리 값의 반올림 폭,
    known = 이미 아는 다른 기간들 [(이익표, 매출표)], pairs = 총매출 [(작년, 올해|None)], year = 올해 기간 끝의 해, months = 물은 길이."""

    def __init__(self, V, R, ov, orr, known, pairs, year, months, mk, end="", pend=""):
        self.names = [n for n, x in V.items() if x or R.get(n)]
        self.mute = [n for n, x in V.items() if n not in self.names]       # 작년 이익도 매출도 0 인 줄 — 어느 칸인지 모른다
        self.V, self.R, self.ov, self.orr = V, {n: R.get(n) for n in V}, ov, orr
        self.known, self.pairs, self.year, self.months, self.mk, self.end, self.pend = known, pairs, year, months, mk, end, pend
        self.both = [n for n in self.names if self.V[n] and self.R[n]]
        self.seg = {}                                      # {이름: 올해 매출} — 사업부 매출 축이 이미 아는 값(작년 값이 R 과 같은 이름만)


# ── 괄호 ─────────────────────────────────────────────────────────────
# '(     307,238 )' 는 −307,238 이다. 매출만 읽을 때는 음수가 없어 handread 가 그 괄호를 그냥 지나친다 — 이익에서는 부호가 뒤집힌다
# (골드윈드 02208 2019 상반기 풍력터빈 −3.07억, 미국 6-K 는 63곳이 '( 302 )' 로 적는다).
_GAP = re.compile(r"\(([ \t]+)(\d[\d,.]*)([ \t]*)\)|\((\d[\d,.]*)([ \t]+)\)")
_GAPB = re.compile(r"\([ \t]*(?:\|[ \t]*)?(?=\d)")
_DONE = re.compile(r"\([^()\d]*\)|\((?:HK\$|US\$|RMB|[$€£¥￥])?\s*\d[\d,.]*\s*%?\s*\)")
_STRAY = re.compile(r"\(\s*$|\(\s{2,}|\(\s*\|?\s*\d|\d\s*\)|^\s*\)|\s{3,}\)")


def tidy(doc):
    """떨어진 괄호를 숫자에 붙인 글(글자 자리는 그대로). 고칠 것이 없으면 받은 그대로."""
    d = getattr(doc, "sop", None)
    if d is None:
        def fix(m):
            n = m.group(2) or m.group(4)
            return "(" + n + ")" if doc.bar else " " * (len(m.group(0)) - len(n) - 2) + "(" + n + ")"
        raw = [_GAP.sub(fix, l.raw) if "(" in l.raw else l.raw for l in doc.L]
        if doc.bar:
            raw = [_GAPB.sub("(", x) if "(" in x else x for x in raw]
        d = doc
        if any(x != l.raw for x, l in zip(raw, doc.L)):
            d = hr.Doc("\n".join(raw), doc.bar)
            for l, l0 in zip(d.L, doc.L):
                l.n = l0.n
        doc.sop = d
    return d


def stray(doc, li):
    """그 줄(과 바로 위아래)에 숫자와 짝이 안 맞는 괄호가 남았나 — 부호를 믿을 수 없다."""
    L = doc.L
    s = _DONE.sub(" ", L[li].raw)
    if _STRAY.search(re.sub(r"\((?=\d[\d,.]*\s*(?:\||$))", " ", s) if doc.bar else s):
        return True
    return not doc.bar and any(0 <= i < len(L) and re.fullmatch(r"[()\s]+", L[i].raw) for i in (li - 1, li + 1))


# ── 작은 도구 ─────────────────────────────────────────────────────────
def hit(t, x, sc, own):
    """토큰 t 가 우리 값 x(백만)와 같은가 — 부호까지, 찍힌 자릿수와 우리 자릿수의 반올림까지."""
    return t is not None and not t.pct and not t.dash and t.v != 0 and (t.v > 0) == (x > 0) and \
        abs(abs(t.v) - abs(x) / sc) <= 0.55 * 10 ** -t.d + 0.55 * own / sc + 1e-9 and (sc <= 1 or abs(t.v) * 10 ** t.d >= 25)


def nil(t):
    return t is None or t.dash or t.v == 0


def pkey(l):
    """이익 줄 이름표 — 'Segment profit/(loss)' 와 'Segment (loss)/profit' 는 같은 줄이다."""
    return re.sub(r"[^a-z一-鿿가-힣]+", "", _PL.sub("", l.lab.lower())) + ("*" if _PL.search(l.lab.lower()) else "")


def key_at(doc, i, f):
    """줄 이름표. 이름표 없이 숫자만 있으면(긴 이름이 윗줄에서 꺾인 표) 바로 윗줄 글."""
    k = f(doc.L[i])
    if k:
        return k
    for j in range(i - 1, max(-1, i - 3), -1):
        if not doc.L[j].tok and doc.L[j].lab:
            return "^" + f(doc.L[j])
    return ""


def sect(doc, i):
    """이름표 없는 소계 줄이 딸린 묶음 이름(스와이어 — 'Beverages' 밑의 줄들과 이름 없는 합)."""
    for j in range(i - 1, max(-1, i - 14), -1):
        l = doc.L[j]
        if not l.tok and l.lab:
            return "Σ" + l.key
        if not l.lab:
            break
    return ""


_ASIDE = re.compile(r"\((?:as\s+)?(?:restated|re-?presented|unaudited|audited|notes?\b[^)]*)\)", re.I)


def full(doc, i, profit):
    """꺾인 윗줄까지 이은 이름표('Segment profit before finance' / 'cost, net  334,476') — 표가 두 벌이면 꺾는 자리가 서로 다르다."""
    L, s, j = doc.L, doc.L[i].lab, i - 1
    while not doc.bar and j >= max(0, i - 3) and not L[j].tok and L[j].n == L[j + 1].n - 1 and len(L[j].raw.strip()) <= 60 and not re.search(r"\S\s{2,}\S", L[j].raw):
        s, j = L[j].lab + " " + s, j - 1
    s = _ASIDE.sub("", s).lower().replace("turnover", "revenue")
    return re.sub(r"[^a-z一-鿿가-힣]+", "", _PL.sub("", s)) + ("*" if _PL.search(s) else "") if profit else re.sub(r"[^a-z一-鿿가-힣]+", "", s)


def length(doc, li, back=90):
    """그 줄이 딸린 표의 기간 길이(달) — 위로 가장 가까운 글. 못 읽으면 None."""
    for i in range(li, max(-1, li - back), -1):
        m = _DUR.findall(doc.L[i].raw) if len(doc.L[i].raw) < 400 else None
        if m:
            got = {_LEN.get(next(x for x in g if x).lower()) for g in m} - {None}
            if len(got) == 1:
                return got.pop()
            if got:
                return None                                # 석 달과 아홉 달이 한 줄에 — 머리줄 연도 짝이 가린다
    return None


def cols(doc, a, b):
    """같은 표의 두 줄(a·b)에서 같은 칸끼리 [(a 의 칸|None, b 의 칸|None)]. 칸 수가 같으면 차례대로, 다르면 PDF 는 글자 자리로, HTML 은 왼쪽부터."""
    A, B = doc.L[a].tok, doc.L[b].tok
    if len(A) == len(B) or doc.bar:
        return [(i if i < len(A) else None, i if i < len(B) else None) for i in range(max(len(A), len(B)))]
    out, used = [], set()
    for i, t in enumerate(A):
        c = [(abs(u.x - t.x), j) for j, u in enumerate(B) if j not in used and abs(u.x - t.x) <= 5]
        if c:
            used.add(min(c)[1])
        out.append((i, min(c)[1] if c else None))
    out += [(None, j) for j in range(len(B)) if j not in used]
    return sorted(out, key=lambda p: A[p[0]].x if p[0] is not None else B[p[1]].x)


class Spot:
    """작년 값이 선 자리: v·r = {이름: [(줄, 칸)…]}(여럿이면 더한 것), rows = 모양("가로"·"세로"·"낱장"), sc = 단위 배수."""

    def __init__(self, kind, sc, v, r):
        self.kind, self.sc, self.v, self.r = kind, sc, v, r
        self.vl = sorted({li for c in v.values() for li, _ in c})
        self.rl = sorted({li for c in r.values() for li, _ in c})
        self.lines = sorted(set(self.vl) | set(self.rl))
        self.loose = False                                 # 매출 표와 이익 표의 줄 이름표가 다르다('Subtotal' ↔ 'Hot pot condiments') — 줄 차례와 값으로만 이었다

    def key(self):
        return self.kind, self.sc, tuple(sorted((n, tuple(c)) for n, c in self.v.items())), tuple(sorted((n, tuple(c)) for n, c in self.r.items()))


# ── 자리 찾기 ─────────────────────────────────────────────────────────
def _assign(w, sc, C, val, okv, okr):
    """칸(또는 줄) 목록 C 에 사업부를 하나씩 앉힌다 -> {이름: [칸…]} 또는 None. val(c) = (이익 토큰, 매출 토큰)."""
    pos, used, miss = {}, set(), []
    for n in sorted(w.names, key=lambda n: (not (w.V[n] and w.R[n]), -abs(w.V[n]) - abs(w.R[n] or 0))):
        c = [p for p in C if p not in used and okv(n, val(p)[0]) and okr(n, val(p)[1])]
        if len(c) > 1:
            return None                                    # 어느 칸인지 못 가른다
        if c:
            pos[n] = c
            used.add(c[0])
        else:
            miss.append(n)
    if len(pos) < 2 and not (len(pos) == 1 and len(w.names) == 2):
        return None
    for n in miss:                                         # 우리 한 줄 = 공시의 두세 칸
        free = [p for p in C if p not in used and any(not nil(t) and not t.pct for t in val(p))]
        if len(free) > 14 or w.R[n] is None:
            return None
        got = []
        for k in (2, 3, 4):
            for c in combinations(free, k):
                tv, tr = [val(p)[0] for p in c], [val(p)[1] for p in c]
                if any(t is not None and t.pct for t in tv + tr) or any(not nil(t) and t.v < 0 for t in tr):
                    continue                               # 매출이 음수인 칸은 상계다 — 사업부가 아니다
                sv, sr = (sum(t.v for t in ts if t is not None) * sc for ts in (tv, tr))
                e = 0.55 * k * sc * 10 ** -min([t.d for t in tv + tr if not nil(t)] or [0])
                if abs(sv - w.V[n]) <= e + 0.55 * w.ov and abs(sr - (w.R[n] or 0)) <= e + 0.55 * w.orr and \
                        abs(w.V[n]) + abs(w.R[n] or 0) >= 200 * sc:
                    got.append(c)
            if got:
                break
        if len(got) != 1:
            return None
        pos[n] = list(got[0])
        used |= set(got[0])
    return pos


def _enough(w, doc, v, r, sc):
    """열쇠가 단단한가 — 이익·매출이 다 맞은 사업부 둘 이상, 자릿수 합도 넉넉히."""
    if sum(1 for n in w.both if n in v and n in r) < 2:
        return False
    d = lambda P: sum(len(str(int(abs(P[n]) / sc + 1e-6))) for n in w.both)                  # noqa: E731
    return d(w.V) >= 4 and d(w.R) >= 6


def spots_h(doc, w, sc, cv, cr):
    """가로 표: 매출이 맞는 줄마다 언저리에서 이익이 같은 칸에 맞는 줄."""
    L, out = doc.L, []
    rv, rr = {}, {}
    for src, d in ((cv, rv), (cr, rr)):
        for n, c in src.items():
            for li, ti in c:
                d.setdefault(li, {}).setdefault(n, []).append(ti)
    need = max(1, len(w.both) - 2)
    for lr in [li for li, h in rr.items() if sum(n in w.both for n in h) >= need]:
        for lv in [li for li in rv if li != lr and abs(li - lr) <= NEAR and sum(n in w.both for n in rv[li]) >= need]:
            A, B = L[lv].tok, L[lr].tok
            C = cols(doc, lv, lr)
            val = lambda p: (A[p[0]] if p[0] is not None else None, B[p[1]] if p[1] is not None else None)      # noqa: E731,B023
            okv = lambda n, t: hit(t, w.V[n], sc, w.ov) if w.V[n] else nil(t)                 # noqa: E731
            okr = lambda n, t: w.R[n] is None or (hit(t, w.R[n], sc, w.orr) if w.R[n] else nil(t))      # noqa: E731
            pos = _assign(w, sc, C, val, okv, okr)
            if not pos:
                continue
            v = {n: [(lv, p[0]) for p in c if p[0] is not None] for n, c in pos.items()}
            r = {n: [(lr, p[1]) for p in c if p[1] is not None] for n, c in pos.items() if w.R[n] is not None}
            if any(not c for c in v.values()) or any(not c for c in r.values()) or not _enough(w, doc, v, r, sc):
                continue
            out.append(Spot("가로", sc, v, r))
    return out


def _column(doc, cand, names, P):
    """한 세로줄에 모인 자리 [{이름: (줄, 칸)}] — 줄은 90줄 안, PDF 는 글자 자리 3 안(또는 칸 차례·칸 수가 같음)."""
    L, out, seen = doc.L, [], set()
    names = sorted(names, key=lambda n: (len(cand[n]), -abs(P[n])))
    for li, ti in cand[names[0]][:60]:
        x, pl, used = L[li].tok[ti].x, {names[0]: (li, ti)}, {li}
        for n in names[1:]:
            c = [(abs(l2 - li), l2, t) for l2, t in cand[n] if l2 not in used and abs(l2 - li) <= 90
                 and (t == ti if doc.bar else abs(L[l2].tok[t].x - x) <= 3 or t == ti and len(L[l2].tok) == len(L[li].tok))]
            if not c:
                break
            _, l2, t = min(c)
            pl[n] = (l2, t)
            used.add(l2)
        else:
            k = tuple(sorted(pl.items()))
            if k not in seen:
                seen.add(k)
                out.append(pl)
    return out


def spots_v(doc, w, sc, cv, cr):
    """세로 표와 낱장 표: 매출이 한 세로줄에 선 자리마다 ① 같은 줄의 다른 칸 ② 이름표가 같은 다른 토막 ③ 줄마다 같은 거리 아래."""
    L, out = doc.L, []
    rn = [n for n in w.names if w.R[n]]
    vn = [n for n in w.names if w.V[n]]
    if len(w.both) < 2 or any(not cr.get(n) for n in rn) or any(not cv.get(n) for n in vn):
        return out
    pos_v = {n: set(c) for n, c in cv.items()}
    only = [n for n in vn if not w.R[n]]                   # 매출을 모르는 줄 — 이익 칸으로만 찾는다
    long = lambda n: len(str(int(abs(w.V[n]) / sc + 1e-6))) >= 3       # noqa: E731
    prs = _column(doc, cr, rn, w.R)
    one = {n: [(li, t) for li, t in cr[n] if any(l2 == li and t2 != t for l2, t2 in cv[n])] for n in w.both}
    if all(one.values()):                                  # 작은 줄과 소계의 매출이 같으면(스와이어 — 항공 11,201 이 두 줄) 이익도 있는 줄로
        prs += [p for p in _column(doc, {**cr, **one}, rn, w.R) if p not in prs]
    for pr in prs:
        # ① 같은 줄 — 칸 번호(또는 글자 자리)가 사업부마다 같다
        a = max((n for n in w.both), key=lambda n: abs(w.V[n]))
        for t0 in [t for li, t in cv[a] if li == pr[a][0] and t != pr[a][1]]:
            x0 = L[pr[a][0]].tok[t0].x
            v = {}
            for n in vn:
                rows = [pr[n][0]] if n in pr else [li for li, _ in cv[n] if min(abs(li - q[0]) for q in pr.values()) <= 12 and li not in {q[0] for q in pr.values()}]
                c = [(li, t) for li in rows for t in range(len(L[li].tok)) if (li, t) in pos_v[n] and (
                    t == t0 if doc.bar else abs(L[li].tok[t].x - x0) <= 4 or t == t0 and len(L[li].tok) == len(L[pr[a][0]].tok))]
                if len(c) != 1:
                    break
                v[n] = c
            else:
                for n in w.names:                          # 작년 이익이 0 이던 줄
                    if n not in v and n in pr:
                        c = [t.i for t in L[pr[n][0]].tok if (t.i == t0 if doc.bar else abs(t.x - x0) <= 4)]
                        if len(c) == 1:
                            v[n] = [(pr[n][0], c[0])]
                r = {n: [p] for n, p in pr.items()}
                if _enough(w, doc, v, r, sc):
                    out.append(Spot("세로", sc, v, r))
        # ② 다른 토막 — 줄 이름표가 같거나(②-1), 이름표는 달라도 이익이 모두 세 자리 이상이고 줄 차례가 매출 표와 같거나(②-2)
        lab, seen = {n: L[p[0]].key for n, p in pr.items()}, len(out)
        zero = any(w.V[n] == 0 for n in w.names)           # 작년 이익이 0 이던 줄은 이익 토막에서 자리를 못 찾는다
        away = {n: [c for c in cv[n] if c[0] not in {p[0] for p in pr.values()}] for n in vn}
        for same in (True, False):
            if zero or not all(away.values()) or not all(map(long, only)) or len(out) > seen:
                break
            if same and (not all(lab.values()) or len(set(lab.values())) < len(lab)):
                continue
            few = [] if same else [n for n in w.both if not long(n)]
            first = [n for n in w.both if n not in few]
            if few and (len(few) > 1 or len(first) < 3 or abs(w.V[few[0]]) < 10 * sc) or len(first) < 2:
                continue
            c2 = {n: [c for c in away[n] if L[c[0]].key == lab[n]] if same and n in lab else away[n] for n in vn}
            for pv in _column(doc, c2, first, w.V) if all(c2.values()) else []:
                a, b = min(pv.values()), max(pv.values())
                x = L[a[0]].tok[a[1]].x
                for n in only + few:                       # 매출을 모르거나 이익이 두 자리인 줄 — 그 줄들 사이 같은 세로줄에 하나뿐일 때만
                    c = [q for q in c2[n] if a[0] - 6 <= q[0] <= b[0] + 6 and (q[1] == a[1] if doc.bar else abs(L[q[0]].tok[q[1]].x - x) <= 3)]
                    if len(c) == 1 and c[0] not in pv.values():
                        pv[n] = c[0]
                v, r = {n: [p] for n, p in pv.items()}, {n: [p] for n, p in pr.items()}
                if len(pv) == len(vn) and _enough(w, doc, v, r, sc) and (
                        same or [n for n in sorted(pr, key=pr.get) if n in pv] == [n for n in sorted(pv, key=pv.get) if n in pr]):
                    out.append(Spot("세로", sc, v, r))
                    out[-1].loose = not same
        # ③ 낱장 — 이익 줄 이름표가 다 같고, 매출 줄 이름표도 다 같거나 이익 줄이 저마다 제 매출 줄과 다음 매출 줄 사이에 있다(데카르트 — 'Services revenues … Gross margin …')
        if not only:
            got, one = {}, len({L[p[0]].key for p in pr.values()}) == 1 and L[next(iter(pr.values()))[0]].key
            for n in vn:
                li, ti = pr[n]
                til = min([p[0] for p in pr.values() if p[0] > li], default=li + NEAR)
                for l2, t in cv[n]:
                    if l2 != li and (abs(l2 - li) <= NEAR if one else li < l2 < til) and (t == ti if doc.bar else abs(L[l2].tok[t].x - L[li].tok[ti].x) <= 3) and pkey(L[l2]):
                        got.setdefault((pkey(L[l2]), l2 > li), {}).setdefault(n, []).append((abs(l2 - li), l2, t))
            for g in got.values():
                if len(g) == len(vn) and len(vn) == len(pr):
                    v, r = {n: [min(c)[1:]] for n, c in g.items()}, {n: [p] for n, p in pr.items()}
                    if len({c[0][0] for c in v.values()}) == len(v) and _enough(w, doc, v, r, sc):
                        out.append(Spot("낱장", sc, v, r))
                        out[-1].loose = not one
    return out


def spots(doc, w):
    out, seen, best = [], set(), 0
    for sc in hr.SCALES[w.mk]:
        cv = {n: doc.find(x, sc, w.ov) for n, x in w.V.items() if x}
        cr = {n: doc.find(x, sc, w.orr) for n, x in w.R.items() if x}
        best = max(best, sum(bool(c) for c in cv.values()) / max(1, len(cv)) + sum(bool(c) for c in cr.values()) / max(1, len(cr)))
        for s in spots_h(doc, w, sc, cv, cr) + spots_v(doc, w, sc, cv, cr):
            if s.key() not in seen:
                seen.add(s.key())
                out.append(s)
    return out, best


# ── 올해 칸 ───────────────────────────────────────────────────────────
def moves(doc, w, s):
    """작년 자리에서 올해 자리로 옮기는 길들 -> [(이름, 함수((줄, 칸)) -> (줄, 칸), 두 벌 표의 줄 짝|None, 이익·매출 걸음이 다른가)]"""
    L, out = doc.L, []
    fit = lambda grp: [d for d in range(-12, 13) if d and all(0 <= t + d < len(L[li].tok) for c in grp.values() for li, t in c)]     # noqa: E731
    dv, dr = fit(s.v), fit(s.r)
    for d in sorted(set(dv) & set(dr), key=abs):           # 같은 줄 옆 칸 — 이익도 매출도 같은 걸음
        out.append((f"옆{d:+d}", lambda p, d=d: (p[0], p[1] + d), None, False))
    if s.kind == "가로" and all(not L[i].lab and i and L[i - 1].lab and len(L[i - 1].tok) == len(L[i].tok) for i in s.lines):
        mp = {i: i - 1 for i in s.lines}                   # 이름표 있는 올해 줄 바로 밑에 이름표 없는 작년 줄(인포시스) — 연도는 안 적혀 있어 총매출로 확인될 때만
        out.append(("윗줄", lambda p, mp=mp: (mp[p[0]], p[1]), mp, False))
    for sg in (-1, 1):                                     # 이름표가 같은 다른 줄
        mp = _twin(doc, s, sg)
        if mp:
            out.append(("위 표" if sg < 0 else "아래 표", lambda p, mp=mp: (mp[p[0]], p[1]), mp, False))
    if s.kind == "세로" and not set(s.vl) & set(s.rl):      # 매출 표와 이익 표가 따로면 길도 저마다 다를 수 있다 — 저마다 머리줄이 올해라고 할 때만
        def ways(grp, ls, ds):
            q = [(f"옆{d:+d}", lambda p, d=d: (p[0], p[1] + d), {}) for d in ds if _years(doc, w, s, grp, ls, lambda p, d=d: (p[0], p[1] + d))]
            for sg in (-1, 1):
                mp = _twin(doc, Spot("세로", s.sc, grp, grp), sg)
                if mp and _pages(doc, w, mp, ls) is True:
                    q.append(("위 표" if sg < 0 else "아래 표", lambda p, mp=mp: (mp[p[0]], p[1]), mp))
            return q
        near_r = lambda i: min(abs(i - x) for x in s.rl) < min(abs(i - x) for x in s.vl)      # noqa: E731
        have = {n for n, *_ in out}
        for na, fa, ma in ways(s.v, s.vl, dv):
            for nb, fb, mb in ways(s.r, s.rl, dr):
                if na != nb or na not in have:
                    out.append((f"매출 {nb}·이익 {na}", lambda p, a=fa, b=fb: (b if near_r(p[0]) else a)(p), {**ma, **mb} or None, True))
    return out


def _twin(doc, s, sg):
    """작년 표의 줄마다 올해 표의 줄 — 이름표·칸 수가 같고 줄 사이 거리도 그대로인 가장 가까운 자리. 없으면 None."""
    L = doc.L
    f = {li: (pkey if li in s.vl and (li not in s.rl or s.kind == "가로") else (lambda l: l.key)) for li in s.lines}
    name = lambda i, g: key_at(doc, i, g) or (sect(doc, i) if s.kind != "가로" and not L[i].lab else "")     # noqa: E731
    keys = {li: name(li, f[li]) for li in s.lines}
    if s.kind != "가로" and not all(keys.values()):
        return None
    whole = {li: full(doc, li, f[li] is pkey) for li in s.lines}
    ok = lambda li, i: 0 <= i < len(L) and i not in s.lines and len(L[i].tok) == len(L[li].tok) and (                    # noqa: E731
        name(i, f[li]) == keys[li] or len(whole[li]) >= 6 and full(doc, i, f[li] is pkey) == whole[li])
    l0, best = s.lines[0], None
    rng = range(l0 - 1, max(-1, l0 - 171), -1) if sg < 0 else range(s.lines[-1] + 1, min(len(L), l0 + 171))
    first = None
    for i in rng:
        if first is not None and abs(i - first) > 25:      # 가장 가까운 표에서 25줄 안까지만 견준다
            break
        if not ok(l0, i):
            continue
        mp, sh, far = {l0: i}, i - l0, 0
        for li in s.lines[1:]:
            c = [j for j in range(li + sh - 6, li + sh + 7) if ok(li, j) and j > max(mp.values())]
            if not c:
                break
            mp[li] = min(c, key=lambda j: abs(j - li - sh))
            far += abs(mp[li] - li - sh)
            sh = mp[li] - li
        else:
            if not set(mp.values()) & set(s.lines):
                first = i if first is None else first
                if best is None or far < best[0]:
                    best = far, mp
    return best and best[1]


# 연도만 보면 '3월 말 2020 | 12월 말 2019 | 3월 말 2019' 표에서 12월 칸의 올해를 3월로 안다(ASMPT 00522) — 달까지 같아야 작년·올해 짝이다
_MON = re.compile(r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may(?=[\s,.]*\d|\s*$|\s*\|)|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|"
                  r"dec(?:ember)?)\b|(\d{1,2})\s*月|\bq\s?([1-4])\b|\b([1-4])\s?q\b|第([一二三四])季", re.I)


def mons(s):
    """글에 적힌 달·분기 [(이름, 가운데 자리)]."""
    return [((m.group(1) or "").lower()[:3] or m.group(2) or "q" + (m.group(3) or m.group(4) or str("一二三四".find(m.group(5)) + 1)), (m.start() + m.end()) / 2)
            for m in _MON.finditer(s)]


def _fits(ms, end):
    """머리말의 달들(이름·숫자)에 물은 기간 끝의 달이 있나(한 달까지는 봐준다 — 52주 결산). 분기 이름(q1)뿐이거나 모르면 참."""
    k = [x for x in ("jan feb mar apr may jun jul aug sep oct nov dec".find(m) // 4 + 1 if m.isalpha() else int(m) if m.isdigit() else 0 for m in ms if m) if x]
    return not k or not end or any((x - int(end[5:7])) % 12 in (0, 1, 11) for x in k)


def _same_month(doc, top, xc, xp):
    """PDF 세로 표 — 두 칸 위에 적힌 달이 같으면 그 달, 다르면 False. 칸마다 따로 적지 않은 표는 None."""
    for i in range(top - 1, max(-1, top - 14), -1):
        ms = mons(doc.L[i].raw)
        if len(ms) < 2:
            continue
        a, b = min(ms, key=lambda m: abs(m[1] - xc)), min(ms, key=lambda m: abs(m[1] - xp))
        if a is not b and max(abs(a[1] - xc), abs(b[1] - xp)) <= 18 and abs((a[1] - xc) - (b[1] - xp)) <= 7:
            return a[0] == b[0] and a[0]
    return None


def _short(l):
    """머리말로 볼 글 — 긴 줄(칸 이름이 이어지는 'Six months ended 30th June 2026   HK$M   HK$M …')은 맨 앞 토막만."""
    return l.raw if len(l.raw.strip()) < 170 or "|" in l.raw else re.match(r"\s*\S+(?: \S+)*", l.raw).group(0)


def _page_year(doc, li, back=70):
    """hr.near_year 와 같되 긴 머리줄의 맨 앞 토막도 본다."""
    for i in range(li, max(-1, li - back), -1):
        l = doc.L[i]
        y = hr.near_year(doc, i, 1)
        if y:
            return y
        ys = {int(x) for x in hr._YEAR.findall(_short(l))} if l.years and len(l.raw.strip()) >= 170 else ()
        if len(ys) == 1:
            return "Y", ys.pop()
    return None


def _table_month(doc, li):
    """가로 표 한 벌에 딸린 달들 — 연도가 적힌 가장 가까운 윗줄(그 줄에 없으면 바로 위아래 줄). 기간의 첫 달(1월 1일부터)은 뺀다.
    '6월 30일까지 여섯 달 / 12월 31일 현재' 처럼 자산 날짜까지 적은 표가 있어 하나로 못 박지 않는다."""
    L = doc.L
    for i in range(li, max(-1, li - 70), -1):
        if L[i].years and len(_short(L[i]).strip()) < 170 and hr._YEAR.search(_short(L[i])):
            for j in (i, i - 1, i + 1):
                m = mons(_short(L[j])) if 0 <= j < len(L) and len(_short(L[j]).strip()) < 170 else []
                if m:
                    m = {x for x, _ in m}
                    return m - {"jan", "1"} or m
            break
    return set()


_QY = re.compile(r"(?:([1-4] ?[qh]|\d{1,2} ?m)|([qh] ?[1-4]|fy))[ '’/-]*(?:20)?(\d\d)", re.I)


def _cells(doc, top, li, j, t):
    """SEC 표 — 칸 수가 같은 머리줄의 같은 차례 칸에서 (올해 칸 연도, 작년 칸 연도, 달|None). 머리 칸 이름이 다르면(이익률·증감) (1, 1, None), 모르면 None."""
    L = doc.L
    n = L[li].raw.count("|") + 1
    for i in range(top - 1, max(-1, top - 26), -1):
        l = L[i]
        c = [x.strip().lower() for x in l.raw.split("|")]
        o = len(c) - n
        if o not in (0, -1):
            continue
        a, b = (int(L[li].tok[k].x) - 1 + o for k in (j, t))
        q = [_QY.fullmatch(c[k]) if 0 <= k < len(c) else None for k in (a, b)]
        if all(q):                                         # '3Q 26 | 2Q 26 | 3Q 25 | 9M 26'(아르셀로미탈)
            return (2000 + int(q[0].group(3)), 2000 + int(q[1].group(3)), None) if (q[0].group(1) or q[0].group(2)) == (q[1].group(1) or q[1].group(2)) else (1, 1, None)
        if not l.years:
            pos = [k for k, x in enumerate(c) if x == c[a]] if 0 <= min(a, b) and max(a, b) < len(c) and c[a] == c[b] and re.search("[a-z]", c[a]) else []
            for k in range(i - 1, max(-1, i - 4), -1) if len(pos) >= 2 and not l.tok else []:
                y = [q for q, _ in L[k].years]             # 윗줄에 '2026 | 2025', 아랫줄에 같은 이름의 칸들('Q3 | Q2 | Q1 | Q4 | Q3 …' — 에릭슨) — 이름이 같은 칸의 차례가 연도의 차례다
                if y:
                    if len(y) == len(pos) == len(set(y)):
                        return y[pos.index(a)], y[pos.index(b)], None
                    break
            continue
        ys = [re.findall(r"(?<!\d)20[12]\d(?!\d)", x) for x in c]
        if min(a, b) < 0 or len(ys[b]) != 1 or len({y for y, _ in l.years}) < 2 and not ys[a]:
            continue
        nm = lambda x: re.sub(r"[^a-z]", "", re.sub(r"\([^)]*\)|restated|(?:un)?audited|note", "", x))      # noqa: E731
        if len(ys[a]) != 1 or nm(c[a]) != nm(c[b]):
            return 1, 1, None
        at, mon = [k for k, y in enumerate(ys) if len(y) == 1], None
        for k in range(i, max(-1, i - 4), -1):             # 달은 연도 윗줄에 따로 적기도 한다(CAE 'Q1-2027 | Q4-2026 | … | Q2-2026')
            u = L[k].raw.split("|")
            mm = [(mons(x) or [("",)])[-1][0] for x in u] if len(u) == len(c) else []
            if mm and mm[a] and mm[b]:
                if mm[a] != mm[b]:
                    return 1, 1, None
                at, mon = [z for z in at if mm[z] == mm[a]], mm[a]      # 6월 26 | 3월 26 | 6월 25 — 같은 달 칸끼리만 차례를 센다
                break
        return *hr._pair([int(ys[k][0]) for k in at], at.index(a), at.index(b)), mon
    return None


_NOW = re.compile(r"\b(?:current|this|reporting)\s+(?:reporting\s+|interim\s+)?(?:period|year)\b|本(?:報告|报告)?期|本年", re.I)
_AGO = re.compile(r"\b(?:corresponding|same|last|previous|prior)\s+(?:reporting\s+|interim\s+)?(?:period|year)\b|上年|去年|上期", re.I)


def _words(doc, top, tk, real, j, t, year):
    """머리말이 연도 대신 말인 표(A+H 상장사 — 'Current reporting period | Same period last year')의 (올해 칸, 작년 칸) 연도."""
    for i in range(top - 1, max(-1, top - 14), -1):
        raw = doc.L[i].raw
        g = [(m.start(), m.end(), bool(_AGO.search(m.group(0))), bool(_NOW.search(m.group(0)))) for m in re.finditer(r"\S+(?: \S+)*", raw)]
        a, b = [x for x in g if x[3] and not x[2]], [x for x in g if x[2]]
        if len(a) != 1 or len(b) != 1 or len(raw.strip()) > 230:
            continue
        at = lambda s, k: [q for q in real if s[0] - 5 <= tk[q].x <= s[1] + 9].index(k)       # noqa: E731
        try:
            return (year, year - 1) if at(a[0], j) == at(b[0], t) else (1, 1)
        except ValueError:
            return None, None
    return None, None


def _prose(l):
    """본문 문장인가 — 틈 없이 이어진 긴 글(표의 머리말은 칸 사이가 벌어지거나 'HK$’000 HK$’000 …' 처럼 같은 말이 되풀이된다)."""
    s = l.raw.strip()
    return not l.tok and not re.search(r"\S\s{3,}\S", s) and (len(re.findall(r"[ぁ-んァ-ヶ一-鿿]", s)) >= 30 or
                                                              len(s) >= 90 and len(set(re.findall(r"[a-z]{2,}", s.lower()))) >= 9)


def _heads(doc, top, tk, real, j, t, year):
    """PDF 세로 표·옆 칸 가로 표의 머리줄 연도 (올해 칸, 작년 칸). 글자 자리로 짝지으면 연도와 숫자가 열 자 넘게 어긋난 표(华宝 00206)와
    한 연도 밑에 칸이 여럿인 표(홍콩거래소 — 2021 매출·비용·EBITDA | 2020 매출·비용·EBITDA)를 못 읽는다. 그래서 연도 하나에 칸 g 개씩
    차례로 나누고, 묶음의 같은 차례끼리만 짝이라 한다. 나눈 것이 맞나는 연도의 자리와 소수 자릿수의 되풀이(이익 | 이익률 | 이익 | 이익률)로 본다."""
    L = doc.L
    for i in range(top, max(-1, top - 45), -1):
        ys = L[i].years
        if len(ys) < 2 or len({y for y, _ in ys}) < 2 or len(re.sub(r"\s+", " ", L[i].raw)) > 230 or i == top and len(L[i].tok) >= 2:
            if _prose(L[i]):                               # 본문을 넘어가면 다른 표의 연도다(SBI 8473 — 위쪽 주식 수 줄)
                return _words(doc, top, tk, real, j, t, year)
            continue
        if any(hr._PLAN.search(L[k].raw) for k in range(max(0, i - 1), top)):
            break
        seg = [(g.start(), g.end()) for g in re.finditer(r"\S+(?: \S+)*", L[i].raw)]
        mid = []                                           # 연도가 든 머리 토막('For the six months ended 30 June 2024')의 가운데
        for _, q in ys:
            a, b = next((g for g in seg if g[0] < q <= g[1]), (q - 4, q))
            mid.append((a + b) / 2 if sum(a < z <= b for _, z in ys) == 1 else q - 2)
        x, d, m = [tk[k].x for k in real], [None if nil(tk[k]) else tk[k].d for k in real], len(ys)
        far = 16 if len(real) != m or m < 3 else 25 if m == 3 else 40      # 칸 수가 연도 수와 똑같으면 자리가 꽤 밀려도 차례로 짝이다(열 칸 표에서 서른 자 — 九毛九 09922)
        for g in range(len(real) // m, 0, -1):
            pat = [{d[k * g + c] for k in range(m)} - {None} for c in range(g)]      # 묶음마다 같은 차례 칸의 소수 자릿수
            if any(len(p) > 1 for p in pat) or any(not x[k * g] - far <= q <= x[k * g + g - 1] + 12 for k, q in enumerate(mid)):
                continue
            if g > 1 and len({min(p) for p in pat if p}) < 2 and any(
                    not x[k * g - 1] - 3 < (mid[k - 1] + mid[k]) / 2 < x[k * g] + 3 for k in range(1, m)):
                continue
            if len(real) % m and any(min(range(len(x)), key=lambda c: abs(x[c] - q)) // g != k for k, q in enumerate(mid)):      # 뒤에 남는 칸(증감)
                continue
            a, b = real.index(j), real.index(t)
            if max(a, b) >= m * g:
                return None, None
            at = [*range(m)]
            for k in range(i, max(-1, i - 3), -1):         # 연도마다 달이 적혀 있으면 같은 달끼리만
                ms = mons(L[k].raw)
                if len(ms) == m:
                    if ms[a // g][0] != ms[b // g][0]:
                        return 1, 1
                    at = [z for z in at if ms[z][0] == ms[a // g][0]]
                    break
            return (1, 1) if a % g != b % g else hr._pair([ys[z][0] for z in at], at.index(a // g), at.index(b // g))
        break
    y = hr.head_years(doc, top, tk[j].x, tk[t].x, len(real), real.index(j), real.index(t))
    return _words(doc, top, tk, real, j, t, year) if y == (None, None) else y


def _years(doc, w, s, grp, ls, go):
    """같은 줄 옆 칸 — 그 토막의 머리줄이 올해·작년이라고 하나: True · False · None(모름)."""
    L, got = doc.L, []
    px = {x.x for c in grp.values() for li, _ in c for x in L[li].tok if x.pct}
    for c in grp.values():
        for li, t in c:
            tk = L[li].tok
            real = [x.i for x in tk if not x.pct and not (x.dash and any(abs(x.x - p) <= (0 if doc.bar else 4) for p in px))]      # % 칸의 줄표도 % 칸이다
            j = go((li, t))[1]
            if j not in real or t not in real:
                return False
            top = ls[0] if s.kind != "낱장" and li - ls[0] < 60 else li      # 매출 표와 이익 표가 따로면 머리줄도 따로다
            if doc.bar:
                yc, yp, mon = _cells(doc, top, li, j, t) or (*hr.head_years(doc, top, tk[j].x, tk[t].x, len(real), real.index(j), real.index(t)), None)
                if yc is None and len(real) == 2:          # % 아닌 칸이 둘뿐 — 머리줄의 맨 앞 두 연도('2026 | 2025 | 2026' — 헤일리온, 셋째는 증감 칸)
                    y = next((q for q in ([z for z, _ in L[k].years] for k in range(top - 1, max(-1, top - 12), -1) if "|" in L[k].raw) if len(q) >= 2), [0, 0])
                    yc, yp = (y[real.index(j)], y[real.index(t)]) if y[0] != y[1] else (None, None)
            else:
                (yc, yp), mon = _heads(doc, top, tk, real, j, t, w.year), _same_month(doc, top, tk[j].x, tk[t].x)
            got.append(None if yc is None else yc - yp == 1 and yc in (w.year, w.year + 1) and mon is not False and _fits([mon or ""], w.end))
    return False if False in got else True if got and None not in got else None


def years(doc, w, s, go, two):
    """(이익 칸, 매출 칸)이 저마다 올해인가 — True · False · None."""
    if not two:
        return _years(doc, w, s, s.v, s.vl, go), _years(doc, w, s, s.r, s.rl, go)
    if all(b == a - 1 and not doc.L[a].lab for a, b in two.items()):       # 이름표 없는 작년 줄('윗줄' 길) — 이름표가 연도면('2025 | …' 밑에 '2024 | …') 그대로 본다
        return None, None
    return _pages(doc, w, two, s.vl), _pages(doc, w, two, s.rl)


def _pages(doc, w, two, ls):
    """두 벌 표 — ls 줄들이 옮겨 간 표가 올해 표인가: True · False · None(모름)."""
    a, b = _page_year(doc, two[ls[0]]), _page_year(doc, ls[0])
    k = a[0] if a and b and a[0] == b[0] else ""
    y = (a[1], b[1]) == ("cur", "pri") if k == "W" else a[1] - b[1] == 1 and a[1] in (w.year, w.year + 1) if k == "Y" else None
    lo = min(two[x] for x in ls)
    ma, mb = _table_month(doc, lo), _table_month(doc, ls[0])
    if ma and mb and not ma & mb and len({"q" if x[0] == "q" else x.isdigit() for x in ma | mb}) == 1 or not _fits(ma, w.end):
        return False
    la, lb = length(doc, lo), length(doc, ls[0])
    if la and lb and la != lb or la and la != w.months and lb == la:
        return False                                       # 석 달 표와 아홉 달 표
    return y


def one_frame(doc, s, go):
    """이익 줄과 매출 줄이 한 표의 같은 칸 틀에 있나 — 아니면(표가 따로) 매출 칸이 올해여도 이익 칸은 다른 양(이익률·원가)일 수 있다."""
    L = doc.L
    if s.kind != "세로" or set(s.vl) & set(s.rl):
        return True
    if len({len(L[li].tok) for li in s.lines}) != 1:
        return False
    a, b = (s.rl[-1], s.vl[0]) if s.rl[-1] < s.vl[0] else (s.vl[-1], s.rl[0])
    if any(len({y for y, _ in L[i].years}) >= 2 for i in range(a + 1, b)):
        return False
    x = lambda g, f: [L[f(p)[0]].tok[f(p)[1]].x for c in g.values() for p in c]              # noqa: E731
    return doc.bar or all(abs(max(x(s.v, f)) - max(x(s.r, f))) <= 3 for f in (lambda p: p, go))


# ── 두 벌 표의 머리 이름 ──────────────────────────────────────────────
_DATE = re.compile(r"[年月日]|截至|人民幣|人民币|港幣|美元|[千百萬万]元|審核|审核|重列|重述")
_WORD = re.compile(r"[A-Za-zÀ-ÿ]{2,}|[一-鿿]+")
_SKIP = set("""for the of and as at to in on by or from six three nine twelve months month year years ended ending period periods interim half first second quarter
 january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec
 unaudited audited restated represented reclassified rmb hk us usd hkd eur million millions thousand thousands billion mn cont continued note notes total group consolidated
 segment segments reportable operating sub subtotal""".split())


def heads(doc, li):
    """표의 한 줄 위 머리말에서 칸 이름 낱말들(이름표 칸·날짜·단위·본문은 뺀다). 바로 위에 숫자 줄뿐이면(한 표 안의 아래 토막) 빈 목록."""
    L, out = doc.L, []
    m = re.match(r"\s*\S+(?: \S+)*", L[li].raw) if L[li].lab else None
    edge = m.end() - 2 if m else 0
    for i in range(li - 1, max(-1, li - 32), -1):
        l = L[i]
        num = [t for t in l.tok if not t.dash]
        if num and not l.years:
            if out and len(num) >= 2:
                break
            continue
        if doc.bar:
            ws = _WORD.findall(l.raw) if "|" in l.raw and len(l.raw) < 600 else []
        else:
            seg = [(g.start(), g.group(0)) for g in re.finditer(r"\S+(?: \S+)*", l.raw)]
            if len(seg) == 1 and (len(seg[0][1]) > 45 or seg[0][0] < edge):
                if out:                                    # 본문·표 제목 — 머리말이 끝났다
                    break
                continue
            ws = [w for x, t in seg if x >= edge and len(t) <= 60 for w in _WORD.findall(t)]
        out += [w for w in (re.sub(r"s$", "", w.lower()) for w in ws if w.lower() not in _SKIP) if not _DATE.search(w)]
    return out


def names_gap(doc, a, b):
    """두 벌 표의 머리 낱말이 얼마나 다른가 -> (작년 표에만, 올해 표에만, 같은 수). 한쪽이라도 못 읽으면 None."""
    x, y = heads(doc, a), heads(doc, b)
    if not x or not y:
        return None
    p, q = list(x), list(y)
    for w in x:
        if w in q:
            q.remove(w)
            p.remove(w)
    return p, q, len(x) - len(p)


def read(doc, w, s, name, go, two, apart, no):
    """한 자리·한 길 -> 답 또는 None. 까닭은 no(글, 표는 맞는데 검산에서 떨어졌나) 로."""
    L, sc = doc.L, s.sc
    prior = {p for c in list(s.v.values()) + list(s.r.values()) for p in c}
    cur = {}
    for p in prior:
        q = go(p)
        if q in prior or not 0 <= q[1] < len(L[q[0]].tok):
            return
        cur[p] = L[q[0]].tok[q[1]]
    if any(t.pct for t in cur.values()):
        return
    yv, yr = (True, True) if apart else years(doc, w, s, go, two)
    if yv is False or yr is False:
        return no("머리줄 연도·기간이 올해·작년이 아님")
    v = {n: sum(cur[p].v for p in c) * sc for n, c in s.v.items()}
    r = {n: sum(cur[p].v for p in c) * sc for n, c in s.r.items()}
    if not any(v.values()) or not any(r.values()):
        return no("올해 칸이 비었음")
    def same(A, B):                                        # 열에 여섯이 같은 기간 — 작은 숫자 둘은 우연히 같을 수 있어(데카르트 5.2·2.8) 가장 큰 줄도 같거나 넷 넘게 같을 때만
        ns = [n for n in w.both if n in A and B.get(n)]
        k = sum(hr._same(A[n], B[n]) for n in ns)
        return k >= max(2, 0.6 * len(w.both)) and (k >= 4 or hr._same(*(P[max(ns, key=lambda n: abs(B[n]))] for P in (A, B))))
    if same(r, w.R) and same(v, w.V):
        return                                             # 작년 칸이 두 번 찍힌 것
    if any(same(v, kv) or same(r, kr) for kv, kr in w.known):
        return no("이미 아는 다른 기간 칸")
    # 여기부터는 '올해 칸' 이 맞을 때 표가 달라진 것 — y 가 True 면 다른 자리의 답도 안 믿는다(answer 의 veto)
    if sum(bool(v[n]) and hr._same(v[n], r[n]) for n in w.both if n in v and n in r) >= 2 and not any(hr._same(w.V[n], w.R[n]) for n in w.both):
        return no("올해 이익 칸이 매출 칸")                # 매출 | 비중 | 이익 | 이익률 이 해마다 되풀이되는 표에서 걸음이 다르면(02373)
    y = yv is True and yr is True or one_frame(doc, s, go) and (yv or yr) is True
    if not one_frame(doc, s, go) and not yv:
        return no("이익 칸이 올해라는 증거 없음")
    for grp in (s.v, s.r):
        at = [p for c in grp.values() for p in c]
        a, b = [[t.d for t in ts if not nil(t)] for ts in ([L[i].tok[t] for i, t in at], [cur[p] for p in at])]
        if a and b and max(a) != max(b):                   # 찍힌 소수 자릿수가 다르면 다른 양이다(% 표시 없는 이익률 칸)
            return no("올해 칸의 소수 자릿수가 작년과 다름")
        if s.kind == "세로" and not doc.bar and max(t.x for t in (cur[p] for p in at)) - min(cur[p].x for p in at) > 6:
            return no("올해 칸이 한 세로줄이 아님")
    if any(stray(doc, li) for c in s.v.values() for p in c for li in {p[0], go(p)[0]}):
        return no("이익 줄의 괄호가 숫자와 떨어져 부호를 못 믿음", y)
    if not doc.bar and s.kind == "가로" and any(len(s.v[n]) == len(s.r[n]) == 1 and abs(cur[s.v[n][0]].x - cur[s.r[n][0]].x) > max(
            6, 4 + abs(L[s.v[n][0][0]].tok[s.v[n][0][1]].x - L[s.r[n][0][0]].tok[s.r[n][0][1]].x)) for n in s.v if n in s.r):
        return no("올해 이익 칸과 매출 칸의 자리가 어긋남(빈 칸)", y)
    if s.kind != "가로" and sum(_margin(L[go(c[0])[0]].tok, cur[c[0]], sc, r.get(n)) for n, c in s.v.items() if len(c) == 1) >= 2:
        return no("올해 칸이 이익률")
    g = names_gap(doc, s.lines[0], min(two.values())) if two and s.kind == "가로" else None
    if g and min(len(g[0]), len(g[1])) >= 2:               # 칸 수는 같은데 사업부가 바뀐 표(신련신 01866 — 푸르푸릴알코올 자리에 액체암모니아)
        return no("올해 표의 사업부 이름이 작년 표와 다름", y)
    if _rival(doc, s, go, two, cur) or s.loose and _rival_v(doc, s, go, two):
        return no("작년엔 값이 같던 다른 줄이 올해는 다름", y)
    res = 0.5 * sc * 10 ** -min([t.d for t in cur.values() if not nil(t)] or [0])
    ev = {"연도"} if y else set()
    # 합계 칸 — 작년에 우리 합과 같던 칸은 올해도 같아야 한다
    nt = len(prior) + 1
    for tag, grp, P, X, own in (("이익 합계", s.v, w.V, v, w.ov), ("매출 합계", s.r, w.R, r, w.orr)):
        full = [n for n in w.names if P[n] is not None]
        if set(grp) != {n for n in full if P[n] or n in grp}:
            continue
        sp, sv = sum(P[n] or 0 for n in full), sum(X.values())
        tol = res * nt + 1e-9
        for t in _totals(doc, s, grp, sp / sc, (tol + 0.5 * own * nt) / sc, prior, go, two if two and next(iter(grp.values()))[0][0] in two else None):
            if abs(t.v * sc - sv) > tol * 1.05:
                return no(f"올해 {tag[:2]} 합 ≠ 같은 표 합계(새 줄이 생겼거나 다른 기준)", y)
            ev.add(tag)
    if s.kind == "가로" and two:                           # '앞 칸들의 합 = 끝 칸' 이던 줄은 올해도
        for li in s.lines:
            a, b = L[li].tok, L[two[li]].tok
            if len(a) >= 3 and _adds(a):
                if not _adds(b):
                    return no("작년엔 칸 합이 맞던 줄이 올해는 안 맞음", y)
                ev.add("칸 합")
    if "이익 합계" not in ev and _fresh(doc, s, go, two, prior, res / sc * 2):
        return no("작년엔 없던 줄이 표에 있음", y)
    return {"v": v, "r": r, "ev": ev, "sc": sc, "shape": s.kind + " " + name, "where": L[s.vl[0]].n, "res": res, "mode": (s, go, two),
            "one": all(len(c) == 1 for c in list(s.v.values()) + list(s.r.values()))}


def _margin(tk, t, sc, r):
    """이 칸이 같은 줄 다른 칸의 이익률인가(% 표시가 지워진 SEC 표 — 아머스포츠 18.8 ↔ 이익 126.5 ÷ 매출 674.2)."""
    return bool(r) and not nil(t) and abs(t.v) < 200 and any(x is not t and not nil(x) and not x.pct and abs(100 * x.v * sc / r - t.v) <= 0.6 * 10 ** -t.d + 0.02
                                                             for x in tk)


def _rival(doc, s, go, two, cur):
    """가로 표 — 작년 값이 같은(읽히는 칸은 다 같은) 다른 줄이 있는데 올해 값은 다른가. 글자가 깨져 한 칸이 안 읽힌 줄이 그렇게 숨는다
    (타이힝 06811 '외부 매출 l,177,894 360,915' ↔ '매출 1,177,894 360,915' — 올해는 331,351 ↔ 347,445)."""
    L = doc.L
    if s.kind != "가로" or doc.bar:
        return False
    for grp in (s.v, s.r):
        at = [p for c in grp.values() for p in c]
        l0 = at[0][0]
        for li in range(max(0, l0 - 12), min(len(L), l0 + 13)):
            tk = L[li].tok
            if li in s.lines or not tk or len(tk) >= len(L[l0].tok):
                continue
            hits = {}
            for p in at:
                t0 = L[p[0]].tok[p[1]]
                c = [t for t in tk if abs(t.x - t0.x) <= 4]
                if c and (c[0].v != t0.v or nil(c[0])):
                    hits = {}
                    break
                if c:
                    hits[p] = c[0]
            if not hits or not any(abs(t.v) * 10 ** t.d >= 1000 for t in hits.values()):
                continue
            q = li if not two else li + two[l0] - l0
            for p, t in hits.items():
                c = [u for u in L[q].tok if abs(u.x - cur[p].x) <= 4] if 0 <= q < len(L) and (
                    not two or L[q].key.rstrip("lio") == L[li].key.rstrip("lio")) else []      # 깨진 숫자의 'l' 이 이름표에 붙는다
                if c and c[0].v != cur[p].v:
                    return True
    return False


def _rival_v(doc, s, go, two):
    """이름표로 못 이은 세로 표 — 같은 세로줄에 작년 값이 같은 다른 줄이 있는데 올해 값은 다른가(소계와 그 밑의 한 줄)."""
    L = doc.L
    for grp in (s.v, s.r):
        ls = sorted(li for c in grp.values() for li, _ in c)
        if two and ls[0] in two:
            continue
        for (li, ti), in (c for c in grp.values() if len(c) == 1):
            t0, d = L[li].tok[ti], go((li, ti))[1] - ti
            for i in range(max(0, ls[0] - 6), min(len(L), ls[-1] + 7)):
                for t in L[i].tok if i not in ls else []:
                    if t.v == t0.v and (t.i == ti if doc.bar else abs(t.x - t0.x) <= 4) and 0 <= t.i + d < len(L[i].tok) and L[i].tok[t.i + d].v != L[li].tok[ti + d].v:
                        return True
    return False


def _adds(tk):
    """앞 칸들의 합이 끝 칸인가."""
    if any(t.pct for t in tk) or nil(tk[-1]):
        return False
    d = min(t.d for t in tk if not t.dash)
    return abs(sum(t.v for t in tk[:-1]) - tk[-1].v) <= 0.55 * len(tk) * 10 ** -d


def _totals(doc, s, grp, want, tol, prior, go, tw):
    """작년에 우리 합(want, 찍힌 단위)과 같던 칸들의 **올해** 토큰 — 가로 표는 같은 줄의 남은 칸, 세로 표는 같은 세로줄의 언저리 줄."""
    L, out = doc.L, []
    if abs(want) < 20 * tol and abs(want) < 100 or s.kind == "낱장":
        return out
    if s.kind == "가로":
        li = next(iter(grp.values()))[0][0]
        at = [(li, t.i) for t in L[li].tok if (li, t.i) not in prior and not nil(t) and not t.pct and abs(t.v - want) <= tol]
    else:
        ls = sorted(li for c in grp.values() for li, _ in c)
        l0, t0 = next(iter(grp.values()))[0]
        x0, m, at = L[l0].tok[t0].x, len(L[l0].tok), []
        for li in list(range(ls[-1] + 1, min(len(L), ls[-1] + 14))) + list(range(ls[0] - 1, max(-1, ls[0] - 8), -1)) + [i for i in range(ls[0], ls[-1]) if i not in ls]:
            at += [(li, t.i) for t in L[li].tok if (t.i == t0 if doc.bar else abs(t.x - x0) <= 4 or t.i == t0 and len(L[li].tok) == m)
                   and not nil(t) and not t.pct and abs(t.v - want) <= tol]
    for li, ti in at:
        if tw and li not in tw:          # 두 벌 표의 합계 줄 — 이름표가 같고 같은 만큼 떨어진 줄. 이름이 없으면 마지막 줄 밑 첫 이름 없는 줄
            sh = tw[max(tw)] - max(tw)
            c = [i for i in range(li + sh - 6, li + sh + 7) if 0 <= i < len(L) and i not in tw.values() and L[i].key == L[li].key and len(L[i].tok) == len(L[li].tok)]
            if not c:
                continue
            q = min(c, key=lambda i: abs(i - li - sh)), ti
        else:
            q = go((li, ti))
        if 0 <= q[1] < len(L[q[0]].tok) and not L[q[0]].tok[q[1]].pct:
            out.append(L[q[0]].tok[q[1]])
    return out


def _fresh(doc, s, go, tw, prior, lim):
    """작년 칸은 비었는데(줄표) 올해만 찬 칸·줄이 표 안에 있나."""
    L = doc.L
    if s.kind == "가로":
        taken = {go(p) for p in prior}
        for li in s.lines:
            for t in L[li].tok:
                q = go((li, t.i))
                if (li, t.i) in prior or not 0 <= q[1] < len(L[q[0]].tok) or q in prior or q in taken:
                    continue
                c = L[q[0]].tok[q[1]]
                if nil(t) and not c.pct and abs(c.v) > lim:
                    return True
        return False
    if s.kind == "낱장":
        return False
    for grp in (s.v, s.r):
        ls = sorted(li for c in grp.values() for li, _ in c)
        l0, t0 = next(iter(grp.values()))[0]
        if tw and l0 in tw or ls[-1] - ls[0] > 6 * len(ls):    # 사업부마다 손익표가 선 글에서는 사이의 다른 줄(특별손익)이 비었다 차는 것이 예사다
            continue
        for li in range(max(0, ls[0] - 3), min(len(L), ls[-1] + 6)):
            tk = L[li].tok
            if li in ls or len(tk) != len(L[l0].tok) or not L[li].key:
                continue
            j = go((l0, t0))[1]
            if nil(tk[t0]) and not tk[j].pct and abs(tk[j].v) > lim:
                return True
    return False


# ── 가리기 ────────────────────────────────────────────────────────────
def slack(q):
    """사업부 매출 합/총매출(q, 작년)이 올해 얼마나 달라져도 되나 — 거의 1 이면 2%, 내부 매출이 섞인 합이면 12%."""
    return 0.02 if abs(q - 1) <= 0.03 else 0.12


def verdict(sols, w, doc=None):
    """답들 -> (쓸 답, 까닭). 올해라는 증거(머리줄 연도 또는 총매출 비)가 있고, 총매출과 어긋나지 않고, 답이 하나여야 한다."""
    good, why = [], {}

    def no(x):
        why[x] = why.get(x, 0) + 1
    for s in sols:
        ev = set(s["ev"])
        ns = [n for n in s["r"] if w.R[n] is not None]
        sp, sc = sum(w.R[n] for n in ns), sum(s["r"][n] for n in ns)
        if not sp or not 0.2 <= sc / sp <= 5:
            no("올해 매출 합이 작년의 0.2~5배 밖")
            continue
        far = [(abs(sc / c / (sp / p) - 1), slack(sp / p)) for p, c in w.pairs if p and c]
        if far:
            d, lim = min(far)
            if d <= 0.002 + s["res"] * (len(ns) + 1) / abs(sc):
                ev.add("매출")
            elif d > lim:
                no("올해 매출 합이 우리 총매출과 안 맞음")
                continue
        elif not 0.55 <= sc / sp <= 1.8:
            no("올해 매출 합이 작년의 0.55~1.8배 밖(총매출로 못 견줌)")
            continue
        on = [abs(s["r"][n] - c) <= 0.005 * abs(c) + hr.step_of(c) + 2 * s["res"] for n, c in w.seg.items() if n in s["r"]]
        if False in on:
            no("사업부 매출 그림의 올해 값과 다름")
            continue
        if len(on) >= 2:
            ev.add("사업부 매출")
        # 총매출로 못 확인했으면 글로 — 작년 사업부 매출 합이 찍힌 자리마다 올해 합이 옆에 있어야 한다(handread 와 같은 검사). 매출 밑에 새 줄이 생기거나
        # (스야오 01093 — 작년엔 '외부 매출' = 매출, 올해는 라이선스 수입이 따로) 새 사업부가 딴 줄에 선 것(터퍼웨어를 산 BWMX)은 표 안의 합계로는 안 보인다
        if doc and "매출" not in ev and doc.agree(sp, sc, [s["sc"]], w.orr * len(ns), s["res"] * (len(ns) + 1))[1]:
            no("작년 매출 합 옆에 올해 합이 없는 자리가 있음")
            continue
        if not ev & {"연도", "매출", "사업부 매출"}:
            no("올해 칸이라는 증거 없음")
            continue
        big = [n for n in w.both if n in s["r"] and w.R[n] >= 0.05 * abs(sp)]
        if any(not 0.1 <= (s["r"][n] / sc) / (w.R[n] / sp) <= 8 for n in big if sc and sp):
            no("한 사업부 몫이 작년과 너무 다름")
            continue
        good.append((len(ev), s, ev))
    if not good:
        return None, max(why, key=why.get) if why else ""
    if any(g[1]["one"] for g in good):                     # 한 칸씩 맞은 자리가 있으면 여러 칸을 더해 맞춘 자리는 우연이다
        good = [g for g in good if g[1]["one"]]
    good.sort(key=lambda g: (-len(g[2] & {"매출", "사업부 매출"}), -g[0], g[1]["res"]))
    s, ev = good[0][1:]
    for _, o, _ in good[1:]:
        tol = max(o["res"], s["res"]) * 4.4 + 1e-9
        for k, x in (("v", "이익"), ("r", "매출")):
            if any(abs(o[k][n] - s[k][n]) > tol for n in s[k] if n in o[k]):
                return None, f"두 자리의 올해 {x}이 서로 다름"
    s["ev"] = ev
    return s, ""


def _second(doc, w, s):
    """이익만 따로 적은 다른 표가 올해 값을 다르게 적었나(汇量 01860 — 주석 125,609 ↔ 본문 124,340, 작년은 둘 다 97,476). 어느 쪽인지 못 가린다."""
    sc, (at, go, _) = s["sc"], s["mode"]
    vn = [n for n in w.names if w.V[n]]
    cv = {n: [p for p in doc.find(w.V[n], sc, w.ov) if p not in {q for c in at.v.values() for q in c}] for n in vn}
    if len(vn) < 2 or not all(cv.values()):
        return False
    now = {go(p) for c in at.v.values() for p in c}
    for pv in _column(doc, cv, vn, w.V):
        grp, ls = {n: [p] for n, p in pv.items()}, sorted(li for li, _ in pv.values())
        for d in range(-8, 9):
            to = {n: (li, t + d) for n, (li, t) in pv.items()}
            if not d or any(not 0 <= t < len(doc.L[li].tok) or doc.L[li].tok[t].pct for li, t in to.values()) or set(to.values()) & now or \
                    not _years(doc, w, at if at.kind != "낱장" else Spot("세로", sc, grp, grp), grp, ls, lambda p: (p[0], p[1] + d)):
                continue
            t = {n: doc.L[li].tok[i] for n, (li, i) in to.items()}
            if max(x.d for x in t.values()) == max(doc.L[li].tok[i].d for li, i in pv.values()) and \
                    any(abs(x.v * sc - s["v"][n]) > 4.4 * s["res"] + 0.55 * sc * 10 ** -x.d for n, x in t.items()):
                return True
    return False


def odd(v, r, V, R, pairs):
    """누계에서 앞 기간을 뺀 값(v·r)이 작년 같은 기간(V·R)과 견줘 이상한가 -> 까닭 또는 "". 앞 기간 손값과 이 공시의 사업부 기준이 다르면
    (파마론 03759 — 1분기는 A 주 보고서 기준) 뺄셈이 말이 안 되는 값을 만든다."""
    t = sum(x for x in R.values() if x)
    for n, x in r.items():
        y = R.get(n)
        if not y or y < 0:
            continue
        if x < 0:
            return f"누계에서 앞 기간을 빼니 매출이 음수({n})"
        if y >= 0.01 * t and not 0.1 <= x / y <= 8:
            return f"누계에서 앞 기간을 빼니 매출이 작년과 너무 다름({n})"
        if y >= 0.01 * t and abs(v.get(n, 0)) > x and abs(V.get(n, 0)) <= y:
            return f"누계에서 앞 기간을 빼니 이익이 매출보다 큼({n})"
    ns = [n for n in r if R.get(n) is not None]
    sp, sc = sum(R[n] for n in ns), sum(r[n] for n in ns)
    q = [abs(sc / b / (sp / a) - 1) - slack(sp / a) for a, b in pairs if a and b and 0.5 <= sp / a <= 1.5]
    if q and min(q) > 0:
        return "뺀 매출의 합이 그 기간 총매출과 안 맞음"
    return ""


def _xbrl(x, w):
    """XBRL(20-F·40-F·10-Q) — 이익 꼬리표 하나와 매출 꼬리표 하나가 같은 축의 같은 멤버에서 작년 이익·매출과 함께 맞는 것 -> (답들, 까닭)."""
    q, tabs, sols, best = w.months // 3, ({}, {}), [], 0
    for (tag, ax, rest), keys in x.fam.items():
        if tag == "*" or len(keys) < 2:
            continue
        got = {}
        for k in keys:
            m = next(i for i in k[1].split(";") if i.startswith(ax + "="))
            got[m] = x.at(k, w.pend, q), x.at(k, w.end, q)
        for tab, P, own in ((tabs[0], w.V, w.ov), (tabs[1], w.R, w.orr)):
            hit_ = {n: [m for m, (p, _) in got.items() if p and abs(p - y) <= 0.55 * own + 1e-6 * abs(p)] for n, y in P.items() if y}
            best = max(best, sum(map(bool, hit_.values())))
            if len(hit_) >= 2 and all(len(c) == 1 for c in hit_.values()) and len({c[0] for c in hit_.values()}) == len(hit_):
                tab[tag, ax, rest] = {n: c[0] for n, c in hit_.items()}, got
    for (tv, ax, rv), (mv, gv) in tabs[0].items():
        for (tr, ax2, rr), (mr, gr) in tabs[1].items():
            if ax != ax2 or (tv, rv) == (tr, rr) or any(mv[n] != mr[n] for n in mv if n in mr):
                continue
            m = {**mr, **mv}
            v = {n: gv[m[n]][1] for n in w.names if n in m and m[n] in gv}
            r = {n: gr[m[n]][1] for n in w.names if n in m and m[n] in gr and w.R[n] is not None}
            if set(v) != set(w.names) or None in v.values() or None in r.values():
                continue
            old, big = set(m.values()), 0.01 * sum(abs(y) for y in r.values())
            if any(p is None and c and abs(c) > big for g in (gv, gr) for k, (p, c) in g.items() if k not in old):
                return [], "작년엔 없던 줄이 표에 있음"
            for P, X, own in ((w.V, v, w.ov), (w.R, r, w.orr)):
                sp, sx = sum(P[n] or 0 for n in X), sum(X.values())
                for a, b in ((x.at(k, w.pend, q), x.at(k, w.end, q)) for k in x.tot.get("", [])):
                    if a and b and abs(a - sp) <= 0.55 * own * (len(X) + 1) + 1e-6 * abs(a) and abs(b - sx) > 1e-4 * abs(sx) + 0.002:
                        return [], "올해 줄 합 ≠ 합계"      # 회사가 꼬리표를 잘못 단 것(카마다 2Q22 — 0.899 로 달았는데 합계와 글은 0.889)
            sols.append({"v": v, "r": r, "ev": {"연도"}, "sc": 1e-6, "shape": f"XBRL {tv} · {tr}", "where": ax, "res": 0.0, "one": True})
    return sols, "" if sols else "작년 이익·매출이 XBRL 에 없음" if best < len(w.names) else "작년 이익과 매출이 한 축에 안 모임(한 표에)"


def answer(doc, w):
    """물음 하나의 답 -> ({"v", "r", "ev", "sc", "shape", "where", "res"}, "") 또는 (None, 까닭)."""
    if len(w.both) < 2:
        return None, "작년 이익·매출을 다 아는 사업부가 둘 미만"
    if isinstance(doc, hr.Xb):
        sols, why = _xbrl(doc, w)
        return verdict(sols, w) if sols else (None, why)
    doc = tidy(doc)
    sp, best = spots(doc, w)
    if not sp:
        return None, "작년 이익·매출이 글에 없음" if best < 2 else "작년 이익과 매출이 한 표에 안 모임"
    sols, why, veto = [], {}, []

    def no(x, hard=False):
        why[x] = why.get(x, 0) + 1
        if hard:
            veto.append(x)
    for s in sp:
        if s.kind == "가로" and _BADLAB.search(doc.L[s.vl[0]].lab) and not _OKLAB.search(doc.L[s.vl[0]].lab):
            no("이익 줄이 아님")
            continue
        for name, go, two, apart in moves(doc, w, s):
            a = read(doc, w, s, name, go, two, apart, no)
            if a:
                sols.append(a)
    if not sols:
        return None, veto[0] if veto else max(why, key=why.get) if why else "올해 칸을 못 찾음"
    s, x = verdict(sols, w, doc)
    if s and veto and not s["ev"] & {"매출", "사업부 매출"}:               # 올해 칸이라던 자리 하나가 검산에서 떨어졌다 — 총매출로 확인된 답만 믿는다
        return None, veto[0]
    if s and _second(doc, w, s):
        return None, "공시 안의 두 표가 올해 이익을 다르게 적음"
    return s, x
