# -*- coding: utf-8 -*-
"""**손값(data/seg_hand) 뒤의 새 기간을 새 공시에서 저절로 잇는다 — AI 를 부르지 않는다**(12/24).

손으로 옮긴 사업부·지역·수주(seg·geo·ord)는 그 날에 멈춰 있다. 이름이 우리가 붙인 한글이라 수집기가 이어 줄 수도 없었다.
그런데 새 공시에는 늘 '작년 같은 기간' 칸이 있고, 그 숫자를 우리는 이미 안다. **작년 숫자를 열쇠로 줄을 찾고 그 줄의 올해
칸을 읽는다** — 이름은 전혀 안 본다(읽는 법과 검산은 handread.py, 세 시장이 한 벌).
**사업부별 이익(sop)은 작년 이익과 작년 매출이 같은 표의 같은 칸에서 함께 맞을 때만** 읽는다(handsop.py). 이익은 합이 총매출과
맞는지로 걸러지지 않고 부호가 갈려 우연히 맞기 쉬워서다.
손값에 줄 이름표("rows")를 적어 둔 홍콩 회사는 그게 안 될 때 제품별 매출총이익 표를 이름으로 읽는다(handgp.py — 작년 칸이 맞아야 싣는다).

  홍콩  data/earnings_hk.json 의 공고 PDF
  미국  8-K(2.02) 첨부 보도자료 · 6-K(이익 축은 본문까지) · 10-Q·10-K·20-F 의 XBRL(기간이 꼬리표에 적혀 있어 가장 단단하다)
  일본  JPX 상장회사 정보(www2.jpx.co.jp)의 결산단신·결산설명자료 PDF

**안 맞으면 안 싣는다.** 까닭은 asked 에 적고, 같은 공시는 다시 받지 않는다(읽는 법 판 VER 이 오르면 다시 본다).
결과: data/hand_next.json — build.py 의 hand_next_join 이 손값의 마지막 기간 뒤에만 붙인다(손값이 늘 이긴다).

    python hand_next.py                          # 새 공시가 난 회사 전부
    python hand_next.py hk:01055 us:GD           # 몇 종목만
    python hand_next.py --replay hk 40           # 되짚기 시험: 마지막 기간을 뺀 손값으로 그 공시를 다시 읽어 견준다(저장 안 함)
    python hand_next.py --replay hk 40 sop       # 한 축만(seg·geo·ord·sop)
"""
import functools
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import date, timedelta
from pathlib import Path

import handgp
import handread as hr
import handsop as hs
from scrape_fin_intl import stocks_of

HERE = Path(__file__).parent


def _read(p, d=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {} if d is None else d


@functools.lru_cache(maxsize=None)
def shift(iso, months):
    import calendar
    y, m, d = map(int, iso.split("-"))
    last = d == calendar.monthrange(y, m)[1]
    m += months
    while m <= 0:
        y, m = y - 1, m + 12
    while m > 12:
        y, m = y + 1, m - 12
    e = calendar.monthrange(y, m)[1]
    return f"{y:04d}-{m:02d}-{e if last else min(d, e):02d}"


@functools.lru_cache(maxsize=None)
def _day(iso):
    return date.fromisoformat(iso).toordinal()


def near(ends, want, days=12):
    w = _day(want)
    best = min(ends, key=lambda e: abs(_day(e) - w), default=None)
    return best if best and abs(_day(best) - w) <= days else None


class Rev:
    """우리 실적 차트의 총매출(백만) — 출처마다 따로 둔다(기준이 다른 숫자를 섞지 않는다)."""
    SRC = ("financials.json", "financials_intl.json", "financials_jp.json", "financials_hk_em.json", "financials_fpi.json")

    def __init__(self):
        self.s = []
        for f in self.SRC:
            st = stocks_of(HERE / "data" / f)                    # 해외 실적은 그날 바뀐 회사가 딴 파일에 있다
            d = {}
            for k, v in st.items():
                if v.get("freq") in ("Q", "H") and v.get("points"):
                    d[k if ":" in k else "us:" + k] = (v.get("cur"), {p["end"]: p["rev"] / 1e6 for p in v["points"] if p.get("end") and p.get("rev")})
            self.s.append(d)

    def pairs(self, key, cur, end, pend, months, late=False):
        """[(작년 매출, 올해 매출)] — 출처마다 하나. 석 달·반기·누계 어느 쪽인지 점 간격으로 센다. late=True 면 올해가 아직 없는 출처도 (작년, None)."""
        out = []
        for d in self.s:
            c, pts = d.get(key) or (None, {})
            if c and cur and c != cur:
                continue
            a, b = self.span(pts, pend, months), self.span(pts, end, months)
            if a and (b or late):
                out.append((a, b))
        return out

    def sums(self, key, cur, end, pend, months):
        """end 기간 말고 이미 아는 총매출 합들(작년 연간·앞 분기 …) — 읽은 합이 이것과 같으면 다른 칸을 집은 것이다."""
        out = set()
        for d in self.s:
            c, pts = d.get(key) or (None, {})
            if c and cur and c != cur:
                continue
            for e in sorted(pts)[-9:]:
                if e < end and not near([e], end, 20):
                    out |= {self.span(pts, e, m) for m in (3, 6, 9, 12) if not (m == months and near([e], pend, 20))}
        return out - {None}

    @staticmethod
    def span(pts, end, months):
        """end 로 끝나는 months 달 매출 — 점들의 간격을 보며 더한다. 셀 수 없으면 None."""
        ends = sorted(pts)
        e = near(ends, end, 20)
        tot, got = 0.0, 0
        while e and got < months:
            i = ends.index(e)
            if i == 0:
                return None
            gap = round((date.fromisoformat(e) - date.fromisoformat(ends[i - 1])).days / 30.44)
            if gap not in (3, 6):
                return None
            tot += pts[e]
            got += gap
            e = ends[i - 1]
        return tot if got == months else None


class LateRev(Rev):
    """되짚기 시험용 — 공시가 막 나온 때처럼 그 기간 총매출이 우리에게 아직 없다."""

    def pairs(self, key, cur, end, pend, months, late=False):
        return [(a, None) for a, b in super().pairs(key, cur, end, pend, months, True)] if late else []


class Axis:
    """한 회사 한 축(seg·geo·ord)의 아는 값."""

    def __init__(self, rec, ax, more=()):
        g = rec.get(ax) or {}
        self.key, self.ax, self.cur = rec.get("key"), ax, rec.get("cur")
        self.g = g
        ps = [r for r in list(g.get("periods") or []) + list(more) if r.get("end") and r.get("months") in (3, 6)]
        last = max((r["end"] for r in ps), default=None)
        self.cad = min((r["months"] for r in ps if r["end"] == last), default=None)
        self.per, self.lab = {}, {}
        for r in ps:
            if r["months"] == self.cad and r["end"] not in self.per:
                self.per[r["end"]] = {n: float(v) for n, v in (r.get("v") or {}).items() if v is not None}
                self.lab[r["end"]] = r.get("label")
        self.last = last
        self.rv = {}                                       # {기간 끝: 합/총매출} — cum 이 '빠진 줄이 정말 0 인가' 를 가른다

    def ratio(self, rev):
        """기간마다 우리 합이 총매출의 몇 배인가(출처 하나로) — 줄 이름이 달라진 기간을 더해도 되는지 보려고 한 번만 센다."""
        for d in rev.s if rev else ():
            c, pts = d.get(self.key) or (None, {})
            if c and self.cur and c != self.cur:
                continue
            for e, v in self.per.items():
                x = rev.span(pts, e, self.cad)
                if x and e not in self.rv and abs(sum(v.values()) / x - 1) <= 0.002:
                    self.rv[e] = True

    def upto(self, end):
        """end 앞의 기간만 남긴 사본(되짚기)."""
        a = object.__new__(type(self))
        a.__dict__.update(self.__dict__)
        a.per, a.rv = {e: v for e, v in self.per.items() if e < end}, {}
        return a

    def cum(self, end, k):
        """end 로 끝나는 k 칸의 합 -> (값표, 반올림 폭) 또는 None. 어느 기간에 이름이 빠져 있으면 그 줄이 0 인지 우리가 못 옮긴
        것인지 모른다 — 합이 총매출과 맞는 기간(빠진 줄 없음)만 더하고 아니면 None(HLX 천해 설비 · ATLC 자동차 금융)."""
        tot, own = {}, 0.0
        es = [near(self.per, shift(end, -self.cad * i)) for i in range(k)]
        if k > 1 and None not in es:
            al = set().union(*(self.per[e] for e in es))
            if any(al - set(self.per[e]) and not self.rv.get(e) for e in es):
                return None
        for i in range(k):
            e = near(self.per, shift(end, -self.cad * i))
            if not e:
                return None
            v = self.per[e]
            if not v:
                return None
            for n, x in v.items():
                tot[n] = tot.get(n, 0.0) + x
            own += min(hr.step_of(round(x, 6)) for x in v.values() if x) if any(v.values()) else 0
        return {n: round(x, 6) for n, x in tot.items()}, own


def read_axis(a, doc, end, rev):
    """새 공시(doc)에서 end 로 끝나는 한 칸 -> ({이름: 백만}, 정보) 또는 (None, 까닭)."""
    pend = shift(end, -12)
    whys = []
    if not a.rv:
        a.ratio(rev)
    for k in range(1, 12 // a.cad + 1):
        P = a.cum(pend, k)
        if not P:
            if k == 1:
                return None, "작년 같은 기간 값이 없음"
            whys.append("앞 기간의 줄이 비어 누계를 못 뺌")
            break
        before = a.cum(shift(end, -a.cad), k - 1) if k > 1 else ({}, 0)
        if not before:
            whys.append("앞 기간의 줄이 비어 누계를 못 뺌")
            break
        if k > 1 and set(P[0]) - set(before[0]) and not all(a.rv.get(near(a.per, shift(end, -a.cad * i))) for i in range(1, k)):
            whys.append("앞 기간의 줄이 비어 누계를 못 뺌")     # 작년엔 있는 줄이 올해 앞 분기에 안 적혀 있다 — 0 으로 세면 그 몫이 이번 분기에 얹힌다
            break
        P, own = P
        known = []
        for e in a.per:
            for kk in range(1, 12 // a.cad + 1):           # 작년 연간·반기 칸도 알아본다(6368 — 전년 통기 칸)
                if near([e], pend) and kk == k:
                    continue
                c = a.cum(e, kk)
                if c:
                    known.append(c[0])
        sp = sum(P.values())
        # 합이 총매출의 0.5~1.5배 밖이면 통화·기준이 다른 숫자다(01521 — 위안 값에 달러 표시) — 증거로 안 쓴다
        prs = [p for p in (rev.pairs(a.key, a.cur, end, pend, a.cad * k, True) if rev else []) if 0.5 <= sp / p[0] <= 1.5]
        prs.sort(key=lambda p: (p[1] is None, abs(sp / p[0] - 1)))
        rp, rc = prs[0] if prs else (None, None)
        sums = [sum(x.values()) for x in known] + [x * sp / rp for x in rev.sums(a.key, a.cur, end, pend, a.cad * k)] if rp else [sum(x.values()) for x in known]
        w = hr.Want(P, own, known, int(end[:4]), rp, rc, k, a.key[:2], a.cad, end, pend, a.ax, sums)
        s, why2 = hr.answer(doc, w)
        if not s:
            whys.append(f"{a.cad * k}달: {why2}")
            continue
        if "나머지" in s["ev"]:
            v0 = a.per.get(near(a.per, shift(end, -a.cad)) or "") or {}
            if sum(abs(x) for n, x in v0.items() if x and n not in s["v"]) > 0.003 * sum(abs(x) for x in v0.values()):
                whys.append("작년엔 없던 줄이 나머지에 섞임")   # 화령의약 06998 — 새 제품이 「기타 제품」으로 들어갔다
                continue
        b0 = a.per.get(near(a.per, shift(end, -a.cad)) or "") or {}
        if k == 1 and "매출" not in s["ev"] and any(b0.values()) and not any((a.per.get(near(a.per, shift(pend, -a.cad)) or "") or {}).values()) \
                and sum(s["v"].values()) >= 0.999 * sum(b0.values()):
            whys.append("작년 앞 기간이 비어 누계 칸인지 못 가름")   # 정대천청 — 상반기 매출 0 이라 하반기 = 연간(02496)
            continue
        if k > 1 and "나머지" in s["ev"]:
            whys.append("나머지 줄은 누계에서 못 뺌(반올림이 쌓인다)")
            continue
        v = {}
        for n, x in s["v"].items():
            y = x - before[0].get(n, 0.0)
            if y < -max(s["res"], own) * 1.2 and P[n] > 0:
                return None, f"누계에서 앞 기간을 빼니 음수({n})"
            v[n] = round(y, 6)
        if k > 1:
            b1 = a.cum(shift(pend, -a.cad), k - 1)
            if any(b1 and b1[0].get(n) and not before[0].get(n) and abs(x) > 0.003 * sum(map(abs, s["v"].values())) for n, x in s["v"].items()):
                return None, "작년엔 있던 줄이 올해 앞 기간에 없음(기준이 바뀜)"   # 그랩 — 앞 분기 손값은 새 기준(신사업을 배달에 합침), 누계는 옛 기준
            miss = [n for n, x in before[0].items() if x and n not in s["v"]]
            if miss and sum(abs(before[0][n]) for n in miss) > 0.003 * sum(abs(x) for x in before[0].values()):
                return None, "올해 앞 기간에만 있는 줄이 있음"
            p1 = a.cum(pend, 1)
            pr1 = rev.pairs(a.key, a.cur, end, pend, a.cad) if rev else []
            if p1 and pr1:
                r = [abs(sum(p1[0].values()) / x - sum(v.values()) / y) for x, y in pr1]
                if min(r) > 0.006:
                    return None, "뺀 값의 합이 그 기간 총매출과 안 맞음"
        for n, x in (a.per.get(near(a.per, pend)) or {}).items():
            if not x and "합계" in s["ev"]:                 # 작년에 0 이라고 적어 둔 줄 — 합계 칸까지 딱 맞았으니 올해도 0(이름이 비면 다음 누계를 못 뺀다)
                v.setdefault(n, 0.0)
        return v, {"k": k, "shape": s["shape"], "ev": sorted(s["ev"]), "sc": s["sc"], "line": s["where"], "chk": bool("매출" in s["ev"] or w.rc)}
    whys.sort(key=lambda x: bool(re.search("글에 없음|XBRL 에 없음|한 표에|둘 미만|비어", x)))      # 값은 찾았는데 검산에서 떨어진 까닭을 먼저
    return None, whys[0] if whys else "앞 기간이 모자라 누계를 못 뺌"


class OpAxis(Axis):
    """사업부별 이익(sop) — 이익(per)과 나란히 그 표의 매출(rr)을 든다. 새 공시에서 줄을 찾는 열쇠가 둘이라야 해서다."""

    def __init__(self, rec, ax="sop", more=()):
        super().__init__(rec, ax, more)
        self.cur = self.g.get("cur") or self.cur
        self.rr = {}
        for r in list(self.g.get("periods") or []) + list(more):
            if r.get("months") == self.cad and r.get("end") in self.per and r["end"] not in self.rr:
                self.rr[r["end"]] = {n: float(x) for n, x in (r.get("r") or {}).items() if x is not None}

    def both(self, end, k):
        """end 로 끝나는 k 칸의 (이익 합, 매출 합, 이익 폭, 매출 폭) 또는 None. 어느 기간에 이익이 빈 이름이 있으면 0 인지 못 옮긴 것인지
        모르므로 None — 매출은 그 이름만 모르는 것(None)으로 둔다."""
        es = [near(self.per, shift(end, -self.cad * i)) for i in range(k)]
        if None in es or any(not self.per[e] or set(self.per[e]) != set(self.per[es[0]]) for e in es):
            return None
        ns = [n for n in self.g.get("names") or [] if n in self.per[es[0]]]
        V = {n: round(sum(self.per[e][n] for e in es), 6) for n in ns}
        R = {n: round(sum(self.rr[e][n] for e in es), 6) if all(n in self.rr.get(e, {}) for e in es) else None for n in ns}
        w = lambda d: sum(min((hr.step_of(round(x, 6)) for x in d.get(e, {}).values() if x), default=0) for e in es)      # noqa: E731
        return V, R, w(self.per), w(self.rr)


def read_sop(a, doc, end, rev, seg=None):
    """새 공시(doc)에서 end 로 끝나는 한 칸의 사업부별 이익·매출 -> ({"v", "r"}, 정보) 또는 (None, 까닭). 읽는 법과 검산은 handsop.py.
    seg = 사업부 매출 축의 (작년 값표, 올해 값표) — 작년 매출이 그 축과 같은 이름은 올해도 같아야 한다."""
    pend, whys = shift(end, -12), []
    r1 = (a.both(pend, 1) or ({}, {}))[1]
    same = {n: seg[1][n] for n, x in r1.items() if x and seg[0].get(n) and seg[1].get(n) and abs(seg[0][n] - x) <= 0.0005 * abs(x) + hr.step_of(x)} if seg else {}
    for k in range(1, 12 // a.cad + 1):
        P = a.both(pend, k)
        if not P and k == 1:
            return None, "작년 같은 기간 값이 없음"
        B = a.both(shift(end, -a.cad), k - 1) if k > 1 else ({}, {}, 0, 0)
        if not P or not B or k > 1 and set(B[0]) != set(P[0]):
            whys.append("앞 기간의 줄이 비어 누계를 못 뺌")
            break
        V, R, ov, orr = P
        for e in a.per:
            x, y = a.per[e], a.rr.get(e) or {}
            if shift(pend, 1) < e < shift(end, -1) and any(n not in V and (abs(x[n]) > 0.01 * sum(map(abs, x.values())) or y.get(n, 0) > 0.01 * sum(y.values())) for n in x):
                return None, "작년엔 없던 사업부가 최근 기간에 있음"
        known = []
        for e in a.per:
            for kk in range(1, 12 // a.cad + 1):
                c = None if near([e], pend) and kk == k else a.both(e, kk)
                if c:
                    known.append(c[:2])
        sr = sum(x for x in R.values() if x)
        prs = [p for p in (rev.pairs(a.key, a.cur, end, pend, a.cad * k, True) if rev else []) if 0.5 <= sr / p[0] <= 1.5]
        w = hs.Ask(V, R, ov, orr, known, prs, int(end[:4]), a.cad * k, a.key[:2], end, pend)
        if k == 1:
            w.seg = same
        s, why = hs.answer(doc, w)
        if not s:
            whys.append(f"{a.cad * k}달: {why}")
            continue
        v, r = s["v"], s["r"]
        if k > 1:
            v, r = {n: x - B[0][n] for n, x in v.items()}, {n: x - B[1][n] for n, x in r.items() if B[1].get(n) is not None}
            why = hs.odd(v, r, *a.both(pend, 1)[:2], rev.pairs(a.key, a.cur, end, pend, a.cad) if rev else [])
            if why:
                return None, why
            if any(n in r and abs(r[n] - c) > 0.005 * abs(c) + hr.step_of(c) + 2 * k * s["res"] for n, c in same.items()):
                return None, "사업부 매출 그림의 올해 값과 다름"
        return {"v": {n: round(x, 6) for n, x in v.items()}, "r": {n: round(x, 6) for n, x in r.items()}}, \
            {"k": k, "shape": s["shape"], "ev": sorted(s["ev"]), "sc": s["sc"], "line": s["where"], "chk": "매출" in s["ev"]}
    whys.sort(key=lambda x: bool(re.search("글에 없음|XBRL 에 없음|한 표에|둘 미만|비어", x)))
    return None, whys[0] if whys else "앞 기간이 모자라 누계를 못 뺌"


def read_gp(a, text, end):
    """줄 이름표("rows")를 적어 둔 홍콩 회사 — 제품별 매출총이익 표를 이름으로 읽는다(handgp.py). 매출은 안 읽는다(build 가 매출 그림에서)."""
    pend, whys = shift(end, -12), []
    for k in (1, 2) if a.cad == 6 else ():
        es = [near(a.per, shift(pend, -6 * i)) for i in range(k)]
        if None in es:
            break
        prev = {n: sum(a.per[e].get(n, 0) for e in es) for e0 in es for n in a.per[e0]}
        h1 = near(a.per, shift(end, -6))
        v, why = handgp.read(text, a.g["rows"], end, prev, k, a.per.get(h1) if h1 else None)
        if v:
            return {"v": v, "r": {}}, {"k": k, "shape": "제품별 매출총이익 표", "chk": True}
        whys.append(why)
    return None, max(whys, key=lambda w: "글에 없음" not in w and "기간이 다름" not in w) if whys else "작년 같은 기간 값이 없음"


def read_ord(a, src, end, prev=()):
    """수주·수주잔고 한 기간 -> ({이름: 백만}, 정보) 또는 (None, 까닭). src = (Doc, 원문 글),
    prev = [(기간 끝, 원문 글)] 바로 앞 기간과 작년 같은 기간의 공시(문장 규칙 시험용).
    이름마다 따로 읽는다(신규 수주만 내는 분기가 있다). 문장 규칙(ord.find)은 **그 두 공시에 돌려 우리가 아는 값이 나올 때만** 믿는다 —
    앞 분기만 보면 4분기 보도자료의 연간 칸을 석 달 값으로 읽는다(GHM · HOV)."""
    doc, text = src
    kind, find = a.g.get("kind") or {}, a.g.get("find") or {}
    pend, last = shift(end, -12), near(a.per, shift(end, -a.cad))
    out, info, whys = {}, {}, []
    for n in a.g.get("names") or []:
        if "RPO" in n:
            continue                                       # 이행의무 잔액은 rpo_us.json 이 이미 저절로 잇는다
        flow = kind.get(n, "flow") == "flow"
        lv = a.per[last].get(n) if last else None
        # ① 회사별 문장 규칙
        r1 = None
        if find.get(n) and lv is not None and prev:
            v, sv = hr.pull(find[n], text, True)
            tt = [(a.per[e].get(n), *hr.pull(find[n], t, True)) for e, t in prev if e in a.per]
            ts = [(k, p) for k, p, _ in tt]
            b3 = [a.per[e].get(n) for e in (near(a.per, shift(end, -a.cad * i)) for i in range(1, 12 // a.cad)) if e]
            if v is None or any(p is None for _, p in ts):
                whys.append("문장 규칙이 안 맞음")
            elif not {last, near(a.per, pend)} <= {e for e, _ in prev} or any(k is None for k, _ in ts):
                whys.append("문장 규칙을 시험할 공시(앞 기간·작년 같은 기간)가 모자람")
            elif any(abs(p - k) > 0.006 * abs(k) + 0.06 for k, p in ts):
                whys.append("문장 규칙이 앞 공시의 아는 값과 다름")
            elif sv > 0.003 * abs(v) and (sv > 1.01 * max(x for _, _, x in tt) or any(abs(k - p) > 1e-6 for k, p in ts)):
                whys.append("문장의 숫자가 어림수")          # '약 490억 달러'(HII — 실제 494억). 늘 그 자릿수로 적는 회사만 받는다
            elif not (0.15 if flow else 0.4) <= v / lv <= (6 if flow else 2.5):
                whys.append("문장 규칙 값이 앞 기간과 너무 다름")
            elif any(v == p for _, p in ts):
                whys.append("문장 규칙 값이 앞 기간과 똑같음(옛 숫자일 수 있다)")
            elif flow and (None in b3 or len(b3) < 12 // a.cad - 1 or v >= 0.98 * sum(b3)):
                whys.append("문장 규칙 값이 연간·누계일 수 있음")   # 한 해 합은 늘 앞 기간들의 합보다 크다
            else:
                r1 = v
        # ② 표 — 작년 값 줄의 올해 칸. 유량은 누계에서 앞 기간을 뺀다
        r2 = None
        for k in range(1, (12 // a.cad if flow else 1) + 1):
            es = [near(a.per, shift(pend, -a.cad * i)) for i in range(k)]
            bs = [near(a.per, shift(end, -a.cad * i)) for i in range(1, k)]
            if None in es or None in bs or any(a.per[e].get(n) is None for e in es + bs):
                break
            ps = [a.per[e][n] for e in es]
            if k > 1 and sum(ps) < 1000 * sum(hr.step_of(x) for x in ps):
                whys.append("누계가 어림수라 못 믿음")     # 21.3 이 여덟 분기 표의 다른 분기 21,334 와 맞았다(SPOK)
                break
            v, why = hr.solve_ord(doc, sum(ps), sum(hr.step_of(x) for x in ps), int(end[:4]), a.key[:2],
                                  [x[n] for e, x in a.per.items() if x.get(n) and e != pend])
            if v is None:
                whys.append(why)
                continue
            v -= sum(a.per[e][n] for e in bs)
            if v <= 0 or k > 1 and not 0.2 <= v / ps[0] <= 5:
                whys.append("누계에서 앞 기간을 빼니 이상함")
                continue
            r2 = round(v, 3)
            break
        if r1 is not None and r2 is not None and abs(r1 - r2) > 0.006 * abs(r1) + 0.06:
            whys.append("문장 규칙과 표가 다른 답")
            continue
        r = r1 if r1 is not None else r2
        if r is not None:
            out[n], info[n] = r, "문장" if r1 is not None else "표"
    return (out, info) if out else (None, whys[0] if whys else "읽을 수주 줄이 없음(RPO 는 따로 잇는다)")


# ══ 공시 받기 ══════════════════════════════════════════════════════════
OUT = HERE / "data" / "hand_next.json"
VER = 1                                                    # 읽는 법 판 — handread.py 를 넓히면 올린다(REDO_DAYS 안의 공시를 다시 본다)
SVER = 1                                                   # 사업부별 이익(sop)만의 판 — handsop.py 를 넓히면 이것만 올린다(본 공시를 이 축만 다시 본다)
SECS = int(os.environ.get("HANDNEXT_SECS", "1200"))
REDO_DAYS = 45
LATE = 130                                                 # 기간 끝 뒤 며칠까지의 공시를 그 기간 것으로 보나
KEEP = 540                                                 # 본 공시 기록을 며칠 두나 — STALE + LATE 보다 길어야 지난 공시를 다시 받지 않는다
STALE = 400                                                # 마지막 기간이 이보다 오래된 축은 기준이 끊긴 것 — 잇지 않는다
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
AXES = ("seg", "geo", "ord", "sop")
T0 = time.time()


class Gate:
    """주소 묶음마다 요청 사이 간격."""

    def __init__(self, gap):
        self.gap, self.next, self.lock = gap, 0.0, threading.Lock()

    def wait(self):
        with self.lock:
            w = max(0.0, self.next - time.time())
            self.next = max(self.next, time.time()) + self.gap
        time.sleep(w)


G_SEC, G_HK, G_JP = Gate(0.14), Gate(0.4), Gate(0.35)


def http(url, gate, headers=None, data=None, opener=None, timeout=90, tries=3):
    """바이트. 404 는 None. 세 번 물러나도 안 되면 예외."""
    err = None
    for i in range(tries):
        gate.wait()
        try:
            req = urllib.request.Request(url, headers=headers or {"User-Agent": UA}, data=data)
            with (opener.open if opener else urllib.request.urlopen)(req, timeout=timeout) as f:
                return f.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except Exception as e:                             # 남의 서버 — 물러났다 다시
            err = e
        time.sleep(4 * (i + 1))
    raise RuntimeError(f"못 받음 {url.split('?')[0][-60:]}: {err}")


def pdf_text(b):
    """PDF -> (글, 칸이 ' | ' 인가). pdftotext -layout 의 글자 자리를 그대로 쓴다. 도구가 없으면 pdftext.py."""
    try:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.pdf"
            p.write_bytes(b)
            r = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(p), "-"], capture_output=True, timeout=150)
        t = r.stdout.decode("utf-8", "replace")
        if len(t.strip()) > 500:
            return t, False
    except (OSError, subprocess.TimeoutExpired):
        pass
    import pdftext
    return "\n".join(pdftext.layout_lines(b, 120) or []), True


# ── 홍콩 ─────────────────────────────────────────────────────────────
def hk_docs(code, since):
    """[(날짜, 주소, 제목)]"""
    import ai_seg_hand as sh
    out = []
    for r in _HK().get(code) or []:
        t = r.get("fy") or ""
        if (r.get("date") or "") <= since or not re.search(r"results|quarterly\s+report|業績|业绩", t, re.I) or \
                re.search(r"date\s+of\s+publication|notice\s+of\s+board", t, re.I) or \
                sh.NOT_RESULTS.search(t) and not re.search(r"results\s+presentation", t, re.I) \
                or not (r.get("link") or "").lower().endswith(".pdf"):
            continue
        out.append((r["date"], r["link"], t))
    return sorted(set(out))


_hk_rows = {}


def _HK():
    if not _hk_rows:
        for r in _read(HERE / "data" / "earnings_hk.json").get("rows") or []:
            _hk_rows.setdefault(r.get("code"), []).append(r)
        _hk_rows.setdefault("", [])
    return _hk_rows


# ── 일본(JPX 상장회사 정보) ───────────────────────────────────────────────
JPX = "https://www2.jpx.co.jp"


def _form(t, name):
    import html
    m = re.search(r'<form[^>]*name="' + name + r'"[^>]*action="([^"]+)"[^>]*>(.*?)</form>', t, re.S)
    if not m:
        return None, []
    f = []
    for i in re.findall(r"<input[^>]*>", m.group(2)):
        n, v = re.search(r'name="([^"]*)"', i), re.search(r'value="([^"]*)"', i)
        if n and re.search(r'type="hidden"', i) and "disabled" not in i:
            f.append((n[1], html.unescape(v[1]) if v else ""))
    return html.unescape(m.group(1)), f


def jp_kind(t):
    """제목 -> T 결산단신 · P 결산설명·보충자료 · None"""
    if re.search(r"決算短信", t) and not re.search(r"訂正|補足|一部|英文", t):
        return "T"
    if re.search(r"補足|説明(?:会)?資料|決算(?:説明|プレゼン|概要|参考|データ)|プレゼンテーション|参考資料|ファクト", t) and \
            re.search(r"決算|四半期|業績|説明会|補足|ファクト", t) and \
            not re.search(r"訂正|中期経営計画|質疑|書き起こし|月次|英文|配当|株主優待", t):
        return "P"
    return None


def jp_docs(code, since):
    """[(날짜, 주소, 제목)] — 단신 먼저. 목록 화면은 세 번 두드려야 나온다(첫 화면 → 검색 → 회사)."""
    import html
    import http.cookiejar as cj
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj.CookieJar()))
    H = {"User-Agent": UA, "Accept-Language": "ja,en;q=0.8"}

    def go(u, f=None):
        b = http(JPX + u, G_JP, H, urllib.parse.urlencode(f).encode() if f is not None else None, op, 50)
        return (b or b"").decode("utf-8", "replace")
    a, f = _form(go("/tseHpFront/JJK010010Action.do?Show=Show"), "JJK010010Form")
    if not a:
        raise RuntimeError("JPX 첫 화면 모양이 바뀜")          # 조용한 0건을 만들지 않는다
    a, f = _form(go(a, f + [("ListShow", "ListShow"), ("eqMgrCd", code), ("dspSsuPd", "10"), ("mgrMiTxtBx", "")]), "JJK010030Form")
    if not a or not any(v == code + "0" for _, v in f):
        raise NoCompany("JPX 에 그 회사가 없음")
    t = go(a, [(n, v) for n, v in f if n not in ("mgrCd", "jjHisiFlg")] + [("mgrCd", code + "0"), ("jjHisiFlg", "1"), ("BaseJh", "BaseJh")])
    out, rows = [], 0
    for m in re.finditer(r"<tr[^>]*>(.*?)</tr>", t, re.S):
        r = m.group(1)
        u = re.search(r'<a[^>]*href="(/disc/[^"]+\.pdf)"[^>]*>(.*?)</a>', r, re.S)
        d = re.search(r"(20\d\d)/(\d\d)/(\d\d)", r)
        if not u or not d:
            continue
        rows += 1
        d, ti = "-".join(d.groups()), re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", u.group(2)))).strip()
        k = jp_kind(ti)
        if k and d > since:
            out.append((d, k != "T", JPX + u.group(1), ti))
    if not rows:
        raise RuntimeError("JPX 공시 목록에 한 줄도 없음")
    return [(d, u, ti) for d, _, u, ti in sorted(set(out))]


# ── 미국(SEC) ─────────────────────────────────────────────────────────
def sec_get(url):
    """SEC 원문 바이트(404 는 None) — 받는 법·이름표는 scrape_seg_edgar 와 한 벌."""
    from scrape_seg_edgar import get
    err = None
    for i in range(3):
        G_SEC.wait()
        try:
            return get(url, timeout=90)
        except Exception as e:
            err = e
            time.sleep(5 * (i + 1))
    raise RuntimeError(str(err)[:120])


@functools.lru_cache(maxsize=8)
def us_recent(cik):
    b = sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    if not b:
        raise RuntimeError("SEC 제출 목록이 없음")
    return json.loads(b.decode("utf-8", "replace"))["filings"]["recent"]


def us_docs(cik, since):
    """[(날짜, 접수번호, 서식)] — 8-K 는 실적(2.02)만."""
    r = us_recent(cik)
    out = []
    for i, f in enumerate(r["form"]):
        if r["filingDate"][i] > since and (f == "8-K" and "2.02" in (r["items"][i] or "") or f in ("10-Q", "10-K", "20-F", "40-F", "6-K")):
            out.append((r["filingDate"][i], r["accessionNumber"][i], f))
    return sorted(out, key=lambda x: (x[0], x[2] == "8-K"))


_BLK = re.compile(r"<(?:br|/p|/div|/li|/h\d|/tr|hr)\b[^>]*>", re.I)
_TAG = re.compile(r"<[^>]*>")
_WS = re.compile(r"[ \t\r\n\xa0\u200b\u2009\u202f]+")


def _table(m):
    import html
    out = []
    for tr in re.split(r"<tr\b", m.group(0), flags=re.I)[1:]:
        cs = [_WS.sub(" ", html.unescape(_TAG.sub(" ", "<" + c))).strip() for c in re.split(r"<t[dh]\b", tr, flags=re.I)[1:]]
        cs = [c for c in cs if c not in ("", "$", "%", ")", ")%", "€", "£", "¥")]
        if cs:
            out.append(" | ".join(cs))
    return "\n" + "\n".join(out) + "\n"


def html_text(b):
    """HTML -> 글. 표는 한 줄에 한 행, 칸은 ' | '(ord.find 규칙이 이 모양에 맞춰 적혀 있다 — 바꾸지 말 것)."""
    import html
    b = b.decode("utf-8", "replace")
    b = re.sub(r"<(script|style|ix:header)\b.*?</\1\s*>", " ", b, flags=re.I | re.S)
    b = re.sub(r"<!--.*?-->", " ", b, flags=re.S)
    for _ in range(3):                                     # 안쪽 표부터
        b, n = re.subn(r"<table\b(?:(?!<table\b).)*?</table\s*>", _table, b, flags=re.I | re.S)
        if not n:
            break
    b = html.unescape(_TAG.sub("", _BLK.sub("\n", b)))
    out = []
    for x in b.split("\n"):
        x = _WS.sub(" ", x).strip()
        if x or (out and out[-1]):
            out.append(x)
    return "\n".join(out)


def sec_txt(cik, acc):
    """제출 전문(.txt) 바이트 — 그림이 나오면 그만 받는다. 404 는 b''."""
    from scrape_seg_edgar import ss
    u = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}.txt"
    err = None
    for i in range(3):
        G_SEC.wait()
        try:
            req = urllib.request.Request(u, headers={"User-Agent": ss.SEC_UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=90) as f:
                d = zlib.decompressobj(31) if f.headers.get("Content-Encoding") == "gzip" else None
                buf = b""
                while len(buf) < 6_000_000:
                    c = f.read(65536)
                    if not c:
                        break
                    buf += d.decompress(c) if d else c
                    if re.search(rb"<TYPE>(GRAPHIC|XML|EX-101|ZIP|EXCEL|PDF)", buf[-140000:]):
                        break
            return buf
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return b""
            err = e
        except Exception as e:
            err = e
        time.sleep(5 * (i + 1))
    raise RuntimeError(f"SEC 전문 못 받음: {err}")


def ex99(cik, acc, body=False):
    """제출 전문에서 보도자료(EX-99)만 글로. body=True 면 (그 글, 본문을 글로 만드는 함수|None) — 부문 주석을 6-K 본문에 적는 회사가 있다
    (BP·페멕스·에퀴노르·KOF 따위 스물 남짓, 사업부별 이익만 거기까지 본다)."""
    buf, out, main = sec_txt(cik, acc), [], []
    for m in re.finditer(rb"<DOCUMENT>\s*<TYPE>([^\r\n<]+)(.*?)(?=<DOCUMENT>|\Z)", buf, re.S):
        t, b = m.group(1).strip(), m.group(2)
        j = b.find(b"<TEXT>")
        if t.startswith(b"EX-99"):
            out.append(html_text(b[j + 6:] if j >= 0 else b))
        elif body and t.startswith(b"6-K"):
            main.append(b[j + 6:] if j >= 0 else b)
    t = "\n".join(out)
    return (t, (lambda: "\n".join(map(html_text, main))) if sum(map(len, main)) > 20000 else None) if body else t


def xbrl(cik, acc, cur):
    """인스턴스의 돈 사실 전부 -> handread.Xb. 비XBRL 서류면 None. 통화가 여럿이면(20-F 의 달러 환산 칸) 우리 통화만."""
    import io
    import xml.etree.ElementTree as ET
    from scrape_seg_edgar import FOLDER, NOT_INSTANCE, local, qtrs_of, ss, strip_member
    base = FOLDER.format(cik=cik, acc=acc.replace("-", ""))
    b = sec_get(base + "/index.json")
    if not b:
        return None
    names = [(x["name"].lower().endswith("_htm.xml"), int(x.get("size") or 0), x["name"]) for x in json.loads(b)["directory"]["item"]
             if x["name"].lower().endswith(".xml") and not NOT_INSTANCE.search(x["name"])]
    b = sec_get(base + "/" + max(names)[2]) if names else None
    if not b:
        return None
    ctx, unit, facts = {}, {}, []
    root = None
    for ev, el in ET.iterparse(io.BytesIO(b), events=("start", "end")):
        if ev == "start":
            root = el if root is None else root
            continue
        n = local(el.tag)
        if n == "context":
            dims = sorted(f"{ss.norm_axis(m.get('dimension') or '')}={strip_member((m.text or '').strip())}"
                          for m in el.iter() if local(m.tag) == "explicitMember")
            d = {local(p.tag): (p.text or "").strip() for p in el.iter() if local(p.tag) in ("startDate", "endDate")}
            q = qtrs_of(d.get("startDate"), d.get("endDate")) if len(d) == 2 else None
            if q and not any(local(m.tag) == "typedMember" for m in el.iter()):
                ctx[el.get("id")] = (d["endDate"].replace("-", ""), q, "".join(x + ";" for x in dims))
        elif n == "unit":
            ms = [(m.text or "").split(":")[-1].strip() for m in el.iter() if local(m.tag) == "measure"]
            unit[el.get("id")] = ms[0] if len(ms) == 1 else ""
        elif el.get("contextRef"):
            if el.get("unitRef") and (el.text or "").strip():
                facts.append((n, el.get("contextRef"), el.get("unitRef"), el.text.strip()))
        else:
            continue
        el.clear()
        if root is not None and n != "measure":
            root.clear()
    out = []
    for n, c, u, x in facts:
        if c in ctx and unit.get(u) == (cur or "USD"):
            try:
                out.append((n, *ctx[c], float(x)))
            except ValueError:
                pass
    return hr.Xb(out) if out else None


# ══ 돌리기 ════════════════════════════════════════════════════════════
class Job:
    """한 회사 — 이을 축과 기간, 받을 공시."""

    def __init__(self, rec, stored, only_end=None, axes=AXES):
        self.key, self.rec = rec["key"], rec
        self.mk, self.code = self.key.split(":", 1)
        self.ax, self.want, self.ends = {}, [], {}         # want = [(축, 기간 끝)], ends = 손값 뒤의 기간 끝 전부(이은 것까지)
        today = date.today()
        for ax in axes:
            if not (rec.get(ax) or {}).get("names") or not (rec.get(ax) or {}).get("periods"):
                continue
            a = (OpAxis if ax == "sop" else Axis)(rec, ax, (stored.get(ax) or {}).get("periods") or [])
            if not a.last or a.cad not in (3, 6):
                continue
            if ax == "sop" and not rec[ax].get("rows") and sum(bool(x and a.rr.get(a.last, {}).get(n)) for n, x in a.per[a.last].items()) < 2:
                continue                                   # 이익과 매출을 함께 아는 사업부가 둘은 있어야 열쇠가 된다
            if ax == "ord" and all("RPO" in n for n in rec[ax]["names"]):
                continue
            self.ax[ax] = a
            if only_end is not None:                       # 되짚기 — 마지막 기간 하나
                self.want.append((ax, a.last))
                self.ax[ax] = a.upto(a.last)
                continue
            hand = max((r["end"] for r in rec[ax]["periods"] if r.get("end") and r.get("months") == a.cad), default=a.last)
            e = shift(hand, a.cad)                         # 손값의 마지막 다음부터 — 가운데 못 읽은 분기도 다시 찾는다(9·12개월 누계는 그 분기가 있어야 풀린다)
            while (today - date.fromisoformat(e)).days >= 8:
                self.ends.setdefault(ax, []).append(e)
                p = near(a.per, e)
                part = ax == "ord" and p and near(a.per, shift(e, -12)) and \
                    any(n not in a.per[p] and "RPO" not in n for n in a.per[near(a.per, shift(e, -12))])
                if (not p or part) and (today - date.fromisoformat(a.last)).days <= STALE and near(a.per, shift(e, -12)):
                    self.want.append((ax, e))
                e = shift(e, a.cad)
        self.since = min((e for _, e in self.want), default=None)

    def come(self, rev):
        """-> 함수("축:기간 끝") — 그 기간의 우리 총매출이 있나."""
        def f(w):
            ax, e = w.split(":")
            a = self.ax.get(ax)
            return bool(a and rev.pairs(a.key, a.cur, e, shift(e, -12), a.cad))
        return f

    def end_of(self, ax, d):
        """공시 날짜 d 가 말하는 기간 끝 — 이 축에서 이을 것 가운데(없으면 None)."""
        ago = lambda e: (date.fromisoformat(d) - date.fromisoformat(e)).days
        es = [e for e in [e for x, e in self.want if x == ax] + self.ends.get(ax, []) if 0 < ago(e) <= LATE]
        e = max(es, default=None)                          # 이미 이은 기간의 공시를 그 앞 기간 것으로 보지 않는다
        return e if (ax, e) in self.want else None


class Store:
    def __init__(self):
        o = _read(OUT)
        self.st, self.asked, self.look = o.get("stocks") or {}, o.get("asked") or {}, o.get("look") or {}
        self.lock, self.n = threading.Lock(), {"공시": 0, "칸": 0, "실패": 0}
        self.why, self.saved = {}, time.time()

    def done(self, url, d, come=lambda w: False, sop=False):
        """이미 본 공시인가(sop=True 면 사업부별 이익 축만 — 판이 따로다). come("축:기간 끝") = 그때 없던 우리 총매출이 이제 왔나 — 왔으면 한 번 더 읽는다."""
        a = self.asked.get(url)
        if not a:
            return False
        if a.get("err"):
            return a.get("n", 1) >= 4                      # 못 받은 것은 네 번까지
        if any(come(w) for w in a.get("wait") or [] if w.startswith("sop:") == sop):
            return False
        return (a.get("s") == SVER if sop else a.get("v") == VER) or (date.today() - date.fromisoformat(d)).days > REDO_DAYS

    def rest(self, job, d, come):
        """이 발표(d)를 다 본 회사인가 — 발표 뒤 두 주가 지나서 한 번 더 봤고, 기다리던 총매출도 새로 안 왔으면 목록도 다시 안 묻는다."""
        k = self.look.get(job.key) or {}
        return bool(d and k.get("d") == d and k.get("v") == VER and (k.get("s") == SVER or "sop" not in dict(job.want))
                    and (date.fromisoformat(k["on"]) - date.fromisoformat(d)).days >= 14
                    and not any(come(w) for a in self.asked.values() if a.get("k") == job.key for w in a.get("wait") or []))

    def put(self, key, ax, rec):
        with self.lock:
            ps = self.st.setdefault(key, {}).setdefault(ax, {"periods": []})["periods"]
            old = next((p for p in ps if p["end"] == rec["end"]), None)
            if old:                                        # 수주만 먼저 읽힌 분기에 잔고를 더한다
                rec["v"] = {**rec["v"], **old["v"]}
            ps[:] = sorted([p for p in ps if p["end"] != rec["end"]] + [rec], key=lambda p: p["end"])
            self.n["칸"] += len(rec["v"])

    def recheck(self, recs, rev):
        """총매출 없이 실은 값(chk 없음)을 우리 총매출이 들어온 뒤 다시 잰다 — 합/매출 비가 작년과 0.6% 넘게 다르면 지우고 그 회사 공시를 다시 연다."""
        gone = {}
        for key, axs in list(self.st.items()):
            for ax, o in list(axs.items()):
                todo = [p for p in o["periods"] if not p.get("chk") and ax != "ord"]
                if not todo or key not in recs:
                    continue
                op = ax == "sop"                           # 이익은 총매출과 못 견준다 — 함께 읽은 사업부 매출로 잰다(내부 매출이 섞여 조금 넓게)
                a = (OpAxis if op else Axis)(recs[key], ax, o["periods"])
                for p in todo:
                    pend, now = shift(p["end"], -12), p.get("r") if op else p["v"]
                    y = (a.rr if op else a.per).get(near(a.per, pend) or "")
                    sp = sum(x for n, x in y.items() if not op or n in now) if y else 0
                    prs = [q for q in rev.pairs(key, a.cur, p["end"], pend, p["months"]) if sp and 0.5 <= sp / q[0] <= 1.5]
                    if not prs:
                        continue
                    if min(abs(sum(now.values()) / c / (sp / b) - 1) - (hs.slack(sp / b) if op else 0.006) for b, c in prs) <= 0:
                        p["chk"] = 1
                    else:
                        gone[key, ax] = p["end"]
                        o["periods"] = [q for q in o["periods"] if q["end"] < p["end"]]   # 그 뒤 기간은 이 값을 빼서 만들었을 수 있다
                        break
        if gone:
            ks = {k for k, _ in gone}
            self.asked = {u: x for u, x in self.asked.items() if x.get("k") not in ks}
            [self.look.pop(k, None) for k in ks]
            print("총매출이 들어와 다시 재니 안 맞아 지운 값: " + " · ".join(f"{k} {ax} {e}" for (k, ax), e in sorted(gone.items())))
        return gone

    def ask(self, url, d, axs=(), come=lambda w: False, **kw):
        """axs = 이번에 읽은 축. 안 읽은 축의 까닭과 아직 안 온 기다림은 전에 적은 대로 둔다(한 축만 다시 볼 때)."""
        with self.lock:
            a = self.asked.get(url) or {}
            r = {"n": a.get("n", 0) + 1, "d": d, "v": VER, **({"s": SVER} if "sop" in axs else {"s": a["s"]} if a.get("s") else {}), **kw}
            if axs and not a.get("err"):
                why = {x: y for x, y in (a.get("why") or {}).items() if x in AXES and x not in axs}
                wait = [x for x in a.get("wait") or [] if x.split(":")[0] not in axs and not come(x)]
                if why:
                    r["why"] = {**why, **(r.get("why") or {})}
                    r.pop("ok", None)
                if wait:
                    r["wait"] = wait + (r.get("wait") or [])
            self.asked[url] = r

    def save(self, force=True):
        with self.lock:
            if not force and time.time() - self.saved < 60:
                return
            self.saved = time.time()
            keep = (date.today() - timedelta(days=KEEP)).isoformat()
            self.asked = {u: a for u, a in self.asked.items() if a.get("d", "") >= keep}
            t = json.dumps({"v": 1, "stocks": dict(sorted(self.st.items())), "asked": dict(sorted(self.asked.items())),
                            "look": dict(sorted(self.look.items()))},
                           ensure_ascii=False, separators=(",", ":"))
            p = OUT.with_suffix(".tmp")
            p.write_text(t, encoding="utf-8")
            p.replace(OUT)


def label_next(a, end):
    """작년 같은 기간에 이름표를 손으로 적어 둔 회사(1분기 16주 따위)는 그 이름표의 해만 하나 올린다."""
    e = near(a.per, shift(end, -12))
    m = re.fullmatch(r"([1-4][QH])(\d\d)", a.lab.get(e) or "") if e else None
    return f"{m.group(1)}{int(m.group(2)) + 1:02d}" if m else None


def _seg_now(job, out, e):
    """사업부 매출 축의 (작년, 올해) 값 — 이번에 같은 공시에서 읽었거나 이미 아는 것. 이익 표의 매출이 그 축과 같은 회사면 올해도 같아야 한다."""
    a = job.ax.get("seg")
    if not a:
        return None
    p, n = a.per.get(near(a.per, shift(e, -12)) or ""), a.per.get(near(a.per, e) or "") or (out.get("seg") or (None,))[0]
    return (p, n) if p and n else None


def read_doc(job, src, d, ends, rev, prev=()):
    """받은 공시 하나 -> {축: (값 또는 None, 정보·까닭)}. src = Doc·Xb(보도자료가 없으면 None) · 원문 글 · 6-K 본문을 여는 함수(이익 축만)."""
    out = {}
    doc, text = src[:2]
    for ax, e in ends.items():
        a = job.ax[ax]
        if ax == "sop":
            v = read_sop(a, doc, e, rev, _seg_now(job, out, e)) if doc else (None, "")
            b = src[2]() if len(src) > 2 and src[2] and v[0] is None else ""
            if b:
                v2 = read_sop(a, hr.Doc(b, True), e, rev, _seg_now(job, out, e))
                v = v2 if v2[0] or not v[1] or re.search("글에 없음", v[1]) else v
            if v[0] is None and a.g.get("rows") and text:
                v2 = read_gp(a, text, e)
                v = v2 if v2[0] else (None, f"{v[1]} / 줄 이름으로: {v2[1]}")
            if v[0] or v[1]:
                out[ax] = v
        elif not doc:
            continue
        elif ax == "ord":
            out[ax] = read_ord(a, (doc, text), e, prev) if text else (None, "XBRL 에는 수주가 없음")
        else:
            out[ax] = read_axis(a, doc, e, rev)
    return out


class NoCompany(Exception):
    """그 회사가 공시 서버 목록에 없다 — 서버가 막힌 것이 아니다."""


def docs_of(job, cikmap):
    """-> [(날짜, 열쇠 주소, 제목, 여는 함수 -> (Doc|Xb, 글)|None)]. 이을 기간 뒤의 공시만."""
    since = job.since
    if job.mk == "hk":
        return [(d, u, t, lambda u=u: open_pdf(u, G_HK)) for d, u, t in hk_docs(job.code, since)]
    if job.mk == "jp":
        return [(d, u, t, lambda u=u: open_pdf(u, G_JP)) for d, u, t in jp_docs(job.code, since)]
    from scrape_seg_edgar import ss
    cik = ss.cik_of(cikmap, job.code)
    if not cik:
        raise NoCompany("SEC 회사 번호를 모름(상장폐지·합병·기호 바뀜)")
    out = []
    for d, acc, f in us_docs(cik, since):
        if f in ("8-K", "6-K"):
            def op(acc=acc, body=f == "6-K" and "sop" in job.ax):
                t, b = ex99(cik, acc, True) if body else (ex99(cik, acc), None)
                return (hr.Doc(t, True) if t.strip() else None, t, b) if t.strip() or b else None
        else:
            def op(acc=acc):
                x = xbrl(cik, acc, job.rec.get("cur"))
                return (x, "") if x else None
        out.append((d, "sec:" + acc, f, op))
    return out


def open_pdf(url, gate):
    b = http(url, gate)
    if not b:
        return None
    t, bar = pdf_text(b)
    return (hr.Doc(t, bar), t) if t.strip() else None


def prev_release(job, cikmap, ends):
    """문장 규칙(ord.find)을 시험할 보도자료 글 [(기간 끝, 글)] — 바로 앞 기간과 작년 같은 기간. 규칙이 있는 회사만."""
    a = job.ax.get("ord")
    if job.mk != "us" or not a or not a.g.get("find") or "ord" not in ends:
        return []
    from scrape_seg_edgar import ss
    cik = ss.cik_of(cikmap, job.code)
    out = []
    for p in (near(a.per, shift(ends["ord"], -a.cad)), near(a.per, shift(ends["ord"], -12))):
        for d, acc, f in us_docs(cik, p) if p else ():
            if f in ("8-K", "6-K") and (date.fromisoformat(d) - date.fromisoformat(p)).days <= 80:
                t = ex99(cik, acc)
                if any(hr.pull(r, t) is not None for r in a.g["find"].values()):
                    out.append((p, t))
                    break
    return out


def title_ok(job, ax, e, title):
    """홍콩 공고 제목의 기간이 이을 기간과 같은가. 제목에서 못 읽으면 날짜로 고른 것을 믿는다."""
    if job.mk != "hk":
        return True
    import ai_seg_hand as sh
    mons = {int(x[5:7]) for x in job.ax[ax].per}
    pe, mm = sh.title_period(title, 12 if 12 in mons else 3 if 3 in mons else 6)
    if mm == 3 and job.ax[ax].cad == 6:
        return False
    return not pe or abs((pe - date.fromisoformat(e)).days) <= 12


def one(job, st, rev, cikmap, left, force=False):
    """한 회사. 새 공시를 차례로 열어 아직 못 이은 기간을 읽는다."""
    got, come = set(), job.come(rev)
    for d, url, title, opn in docs_of(job, cikmap):
        ends = {ax: job.end_of(ax, d) for ax in job.ax}
        ends = {ax: e for ax, e in ends.items() if e and (ax, e) not in got and title_ok(job, ax, e, title)}
        ends = {ax: e for ax, e in ends.items() if force or not st.done(url, d, come, ax == "sop")}
        if not ends:
            continue
        if left() < 25:
            return False
        try:
            src = opn()
            prev = prev_release(job, cikmap, ends) if src and src[1] else []
            res = read_doc(job, src, d, ends, rev, prev) if src else {}
        except Exception as x:                             # 한 건이 막혀도 다음으로 — 까닭은 남긴다
            st.ask(url, d, k=job.key, err=str(x)[:120])
            st.n["실패"] += 1
            continue
        st.n["공시"] += 1
        why, wait = {}, []
        for ax, (v, info) in res.items():
            e, a = ends[ax], job.ax[ax]
            if v is None:
                why[ax] = info
                if ax != "ord" and not come(f"{ax}:{e}") and not re.search("글에 없음|XBRL 에 없음|둘 미만|같은 기간 값이" + ("|한 표에|비어|최근 기간" if ax == "sop" else ""), info):
                    wait.append(f"{ax}:{e}")               # 우리 총매출이 아직 없어 못 가렸을 수 있다 — 들어오면 다시 연다
                w = re.sub(r"\(.*", "", info)
                st.why[w] = st.why.get(w, 0) + 1
                continue
            pe = near(a.per, shift(e, -12))
            r = {"end": e, "months": a.cad, **(v if ax == "sop" else {"v": v}), "src": f"{d} {title[:44]}" + (" — " + info["shape"] if "shape" in info else "")}
            if label_next(a, e):
                r["label"] = label_next(a, e)
            if info.get("chk"):
                r["chk"] = 1                               # 우리 총매출과 맞음(없으면 총매출이 들어온 뒤 recheck 가 다시 잰다)
            st.put(job.key, ax, r)
            a.per[e], a.lab[e] = {n: float(x) for n, x in r["v"].items()}, r.get("label")
            if ax == "sop":
                a.rr[e] = {n: float(x) for n, x in r["r"].items()}
            miss = ax == "ord" and pe and [n for n in a.per[pe] if n not in r["v"] and "RPO" not in n]
            if not miss:                                   # 신규 수주만 읽혔으면 다음 공시에서 잔고를 더 찾는다
                got.add((ax, e))
        st.ask(url, d, tuple(ends), come, k=job.key, **({"wait": wait} if wait else {}), **({"why": why} if why else {"ok": 1} if res else {"why": {"-": "글이 없는 공시"}}))
        st.save(False)
    return True


def hand_recs(only=()):
    for p in sorted((HERE / "data" / "seg_hand").glob("*.json")):
        r = _read(p)
        if r.get("key") and (not only or r["key"] in only):
            yield r


def tail_recs(rev, only=(), have=()):
    """**손값 파일이 없는 일본·홍콩 회사 가운데 실적은 왔는데 사업부·지역이 뒤처진 줄**(12/25 — 일본 사업부 118곳·지역 29곳이 한두 분기 밀려 있었다.
    제품별 매출처럼 XBRL 꼬리표가 없어 수집기가 못 잇는 표들이다). 지금 페이지에 그려진 값을 손값처럼 써서 똑같이 잇는다 — 파일을 따로 두지 않는다.
    build.py 의 tail_next 가 그 그림 뒤에 붙인다. 수집기가 따라오면 그쪽 값이 이기고 여기서는 저절로 빠진다."""
    from realtime import pack
    try:
        p = pack.load_payload((HERE / "index.html").read_text(encoding="utf-8"), pack.dir_get(HERE))
    except (OSError, ValueError, KeyError) as e:
        print(f"::warning::페이지를 못 읽어 뒤처진 그림을 못 잇는다({e!r})")
        return
    num = lambda l: int(l[2:]) * 4 + int(l[0]) * (2 if l[1] == "H" else 1)                    # noqa: E731
    have = set(have)
    for ax in ("seg", "geo"):
        for k, d in p[ax].items():
            f, pts = p["fin"].get(k) or {}, [r for r in d.get("pts") or [] if r[0][1:2] in "QH"]
            if k[:3] not in ("jp:", "hk:") or only and k not in only or (k, ax) in have or not pts or not f.get("points"):
                continue
            u, last = pts[-1][0][1], f["points"][-1]
            if last[0][1:2] != u or num(pts[-1][0]) >= num(last[0]) or not last[1] or d.get("unitNote") or d.get("cov"):
                continue                                   # 안 밀렸거나, 실적과 주기가 다르거나, 회사 표가 아니라 우리가 셈한 그림
            end = next((e for s in rev.s for c, q in [s.get(k) or (None, {})] for e, v in sorted(q.items(), reverse=True)[:3]
                        if abs(v * 1e6 / last[1] - 1) < 1e-3), None)
            if not end:
                continue
            m = 6 if u == "H" else 3
            yield {"key": k, "cur": f.get("cur"), "unit": "million", "tail": 1, ax: {"names": d["names"], "periods": [
                {"end": shift(end, (num(r[0]) - num(last[0])) * 3), "months": m, "label": r[0],
                 "v": {n: round(x / 1e6, 6) for n, x in zip(d["names"], r[1:]) if x is not None}}
                for r in pts[-12:] if r[0][1] == u and any(x is not None for x in r[1:])]}}


def all_recs(rev, only=()):
    """손값 + 뒤처진 그림. 같은 회사의 다른 축은 한 기록으로 묶는다."""
    recs = {r["key"]: r for r in hand_recs(only)}
    n = 0
    for r in tail_recs(rev, only, [(k, ax) for k, r in recs.items() for ax in ("seg", "geo") if (r.get(ax) or {}).get("periods")]):
        o = recs.setdefault(r["key"], {k: v for k, v in r.items() if k not in ("seg", "geo")})
        if o.get("cur") and r.get("cur") and o["cur"] != r["cur"]:
            continue
        for ax in ("seg", "geo"):
            if ax in r:
                o[ax] = r[ax]
                n += 1
    print(f"손값 없이 뒤처진 그림 {n}개")
    return recs


def reported():
    """{시장: {코드: 마지막 발표일}} — 일정표에 발표가 찍힌 회사만 들여다본다(요청 0번으로 거른다)."""
    out, t = {"us": {}, "jp": {}, "hk": {}}, date.today().isoformat()
    for m, f in (("us", "earnings_us.json"), ("us", "earnings_us_fpi.json"), ("jp", "earnings_jp_past.json"), ("hk", "earnings_hk.json")):
        rows = _read(HERE / "data" / f).get("rows") or []
        if not rows:
            print(f"  ! {f} 에 줄이 없다 — 이 시장은 새 공시를 못 가린다", file=sys.stderr)
        for r in rows:
            c, d = r.get("code"), r.get("date") or ""
            if c and d <= t and d > out[m].get(c, ""):
                out[m][c] = d
    for c, v in (_read(HERE / "data" / "live_us.json").get("stocks") or {}).items():
        if (v.get("date") or "") <= t:
            out["us"][c] = max(out["us"].get(c, ""), v.get("date") or "")
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if "--replay" in sys.argv:
        return replay(args)
    st, rev, rep = Store(), Rev(), reported()
    recs = all_recs(rev)
    gone = st.recheck(recs, rev)
    jobs = {"us": [], "jp": [], "hk": []}
    n_all = 0
    for rec in (r for k, r in recs.items() if not args or k in args):
        j = Job(rec, st.st.get(rec["key"]) or {})
        n_all += 1
        if j.mk not in jobs or not j.want:
            continue
        d = rep[j.mk].get(j.code, "")
        late = (date.today() - date.fromisoformat(j.since)).days
        # 발표가 찍혔거나, 일정표에 없어도 두 달이 지났으면(미국 — 20-F·6-K 만 내는 회사) 들여다본다
        if args or (d > j.since or j.mk == "us" and 60 <= late <= LATE) and not st.rest(j, d, j.come(rev)):
            jobs[j.mk].append((d, j))
    print(f"손값 회사 {n_all} · 이을 차례 " + " · ".join(f"{m} {len(v)}" for m, v in jobs.items()), flush=True)
    if not n_all:
        print("::warning::손값 파일(data/seg_hand)이 하나도 없다")
    cikmap = {}
    if jobs["us"]:
        from scrape_seg_edgar import ss
        cikmap = ss.cik_map()
    left = lambda: SECS - (time.time() - T0)
    cut, none = {}, []

    def run(m):
        bad = 0
        for i, (d, j) in enumerate(sorted(jobs[m], key=lambda x: x[0], reverse=True)):
            if left() < 30 or bad >= 8:                    # 여덟 회사 내리 막히면 그 서버는 이번엔 접는다
                cut[m] = len(jobs[m]) - i
                if bad >= 8:
                    print(f"::warning::{m} 이 내리 막혀 접음")
                return
            try:
                if one(j, st, rev, cikmap, left, bool(args)):
                    st.look[j.key] = {"d": d, "on": date.today().isoformat(), "v": VER, "s": SVER}
                bad = 0
            except NoCompany:
                none.append(j.key)
            except Exception as x:
                bad += 1
                st.n["실패"] += 1
                print(f"  ! {j.key}: {str(x)[:140]}", flush=True)
            st.save(False)
    th = [threading.Thread(target=run, args=(m,)) for m in jobs if jobs[m]]
    [t.start() for t in th]
    [t.join() for t in th]
    st.save()
    print(f"연 공시 {st.n['공시']} · 이은 칸 {st.n['칸']} · 못 받음 {st.n['실패']} · {time.time() - T0:.0f}초" +
          (f" · 다음 실행으로 넘긴 회사 {cut}" if cut else ""))
    if none:
        print(f"공시 서버에 없는 회사 {len(none)}: " + " ".join(sorted(none)[:40]))
    for w, n in sorted(st.why.items(), key=lambda x: -x[1])[:12]:
        print(f"    못 읽은 까닭 {n:4d}  {w}")


def replay(args):
    """--replay [hk|us|jp|종목…] [회사 수] [축…] — 마지막 기간을 뺀 손값으로 그 기간 공시를 다시 읽어 손값과 견준다.
    **두 번 읽는다**: 우리 총매출이 있을 때와, 공시가 막 나와 그 기간 총매출이 아직 없을 때(LateRev). 평소는 뒤쪽이다."""
    n = next((int(a) for a in args if a.isdigit() and len(a) < 4), 20)
    mk, keys, axes = {a for a in args if a in ("hk", "us", "jp")}, {a for a in args if ":" in a}, [a for a in AXES if a in args] or AXES
    ways, tot, left = {"총매출 있음": Rev(), "총매출 아직": LateRev()}, {}, lambda: SECS - (time.time() - T0)
    js = [Job(r, {}, only_end=True, axes=axes) for r in hand_recs(keys)]
    js = [j for j in js if j.want and (not mk or j.mk in mk) and (date.today() - date.fromisoformat(j.since)).days < 300]
    js = js[::max(1, len(js) // n)][:n]
    cikmap = {}
    if any(j.mk == "us" for j in js):
        from scrape_seg_edgar import ss
        cikmap = ss.cik_map()
    for j in js:
        if left() < 30:
            break
        flat = lambda p: {**p["v"], **{"매출·" + n: x for n, x in (p.get("r") or {}).items()}}      # noqa: E731 — 이익 축은 함께 읽은 매출도 견준다
        truth = {ax: flat(next(p for p in j.rec[ax]["periods"] if p["end"] == e and p.get("months") == j.ax[ax].cad)) for ax, e in j.want}
        ok, why = {w: {} for w in ways}, {w: {} for w in ways}
        try:
            for d, url, title, opn in docs_of(j, cikmap):
                ends = {ax: j.end_of(ax, d) for ax in j.ax if any(ax not in o for o in ok.values())}
                ends = {ax: e for ax, e in ends.items() if e and title_ok(j, ax, e, title)}
                src = opn() if ends else None
                if not src:
                    continue
                prev = prev_release(j, cikmap, ends) if src[1] else []
                for w, rev in ways.items():
                    for ax, (v, info) in read_doc(j, src, d, {a: e for a, e in ends.items() if a not in ok[w]}, rev, prev).items():
                        if v is None:
                            why[w][ax] = info
                        else:
                            ok[w][ax] = flat(v) if ax == "sop" else v
        except Exception as x:
            print(f"  ! {j.key}: {str(x)[:120]}")
        for w in ways:
            for ax, e in j.want:
                t = tot.setdefault((j.mk, ax, w), [0, 0, 0, 0])
                t[0] += 1
                if ax not in ok[w]:
                    t[3] += 1
                    print(f"{j.key} {ax} {e} [{w}] 못 읽음 — {why[w].get(ax, '그 기간 공시를 못 찾음')}")
                    continue
                v = ok[w][ax]
                tr = {m: x for m, x in truth[ax].items() if m in v or not m.startswith("매출·")}
                sm = sum(abs(x or 0) for x in tr.values())
                bad = [(m, v.get(m), tr.get(m)) for m in {**v, **(tr if ax != "ord" else {})}
                       if abs((v.get(m) or 0) - (tr.get(m) or 0)) > max(0.006 * abs(tr.get(m) or 0), 0.0006 * sm) + 0.06]
                t[1] += len(v) - len(bad)
                t[2] += len(bad)
                print(f"{j.key} {ax} {e} [{w}] " + (f"맞음 {len(v)}칸" if not bad else f"손값과 다름 {bad}"), flush=True)
    for (m, ax, w), t in sorted(tot.items()):
        print(f"== {m} {ax} [{w}]: 물은 기간 {t[0]} · 맞은 칸 {t[1]} · 손값과 다른 칸 {t[2]} · 못 읽은 기간 {t[3]}")


if __name__ == "__main__":
    main()
