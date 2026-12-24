# -*- coding: utf-8 -*-
"""일본 결산단신 속 **태그 없는 표**에서 지역별 매출과 수주(受注高·受注残高)를 읽는다.

**왜 표를 읽나**(떠보기 2026-11-02). 결산단신 XBRL 에 지역 축 태그는 없다 — 사업부를 지역으로
나눈 회사(마키타·덴소)만 세그먼트 장에 태그가 있다. 그런데 첨부(qualitative.htm · 세그먼트 장)에
「地域別に関する情報」「所在地別売上高」「地域別売上収益」 표가 **HTML 표로** 실려 있다 — 미쓰비시전기·
TDK·무라타·다케다·히타치건기·고마쓰·르네사스·NEC·니덱·레이저텍. 수주도 같다 — 마키노(受注高·
受注残高)·구덴코(工事受注高). PDF 보다 훨씬 곧게 읽힌다.

**열을 짐작하지 않는다 — 같은 공시의 연결 매출로 맞춘다.** 표마다 칸이 제각각이다(금액·구성비·
증감·増減率, 3개월치 표와 누계 표가 나란히, 단위 百万円·億円). 그래서 칸마다 지역 값을 더해 **같은 zip
요약(Summary)의 누계 매출과 1.5% 안에서 맞는 칸**만 쓴다. 맞으면 열도 단위도 기간도 한꺼번에 정해진다.
안 맞으면 버린다 — 고마쓰의 「건설기계 부문의 지역별」 표가 이렇게 걸러진다(회사 전체가 아니다).

**소계를 두 번 세지 않는다.** 「海外計」 처럼 앞뒤 몇 줄을 더한 줄, 「北米のうち米国」 같은 うち 줄,
합계 줄을 뺀다. 아랫줄이 들여 쓰여 있고(앞 칸이 빈) 소계가 내어 쓰여 있으면 **소계를 남긴다** — 고마쓰·
히타치건기는 회사가 크게 묶은 지역(米州·欧州…)이 따로 있다. 들여쓰기가 없으면 아랫줄을 남긴다
(미쓰비시전기의 海外計 는 빼고 北米·アジア·欧州 를 남긴다).

수주는 맞춰 볼 총계가 없다. 그래서 더 좁게 읽는다 — 앞글이나 머리줄에 受注高/受注残高 가 있고,
합계 줄(또는 줄 하나)이 있고, 그 칸이 **위 줄들의 합과 맞는** 금액 칸일 때만 담는다. 예상·계획 표는 뺀다.

python geojp.py      스스로 시험(손으로 만든 표 몇 꼴)
"""
import html as H
import io
import re
import zipfile
from functools import lru_cache

TAGS = re.compile(r"<[^>]+>")
TABLE = re.compile(r"<table\b.*?</table>", re.S | re.I)
ROW = re.compile(r"<tr\b.*?</tr>", re.S | re.I)
CELL = re.compile(r"<t([dh])\b([^>]*)>(.*?)</t[dh]>", re.S | re.I)
SPAN = re.compile(r'colspan\s*=\s*"?(\d+)', re.I)
RSPAN = re.compile(r'rowspan\s*=\s*"?(\d+)', re.I)

GEO_HEAD = re.compile(r"地域|所在地|仕向|国別|エリア|販売先|国内・海外|海外売上")
GEO_WORD = re.compile(
    r"日本|国内|海外|米|北米|南米|中南米|アメリカ|欧|ヨーロッパ|アジア|中国|中華|台湾|韓国|インド|"
    r"東南|大洋州|オセアニア|豪州|中東|中近東|アフリカ|ロシア|CIS|ＣＩＳ|EMEA|ＥＭＥＡ|"
    r"その他の地域|その他地域|Americas|Europe|Asia|China|Japan")
TOTAL = re.compile(r"(合\s*計|総\s*計)$|^(計|連結|全社|Total)$|^売上(高|収益)?\s*計$|^連結(合計|計|売上)", re.I)
SUBNOTE = re.compile(r"うち|内訳|（注|\(注|※")
FCST = re.compile(r"予想|見通し|計画|目標|予定")
ORD_HEAD = re.compile(r"受注")
PCT_CELL = re.compile(r"[%％]")
NUM = re.compile(r"^[△▲\-－−]?\s*[\d,，]+(\.\d+)?$")
GROUPED = re.compile(r"^[△▲\-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
SCALES = (1e6, 1e8, 1e3, 1e4, 1.0)


def clean(s):
    return re.sub(r"\s+", " ", H.unescape(TAGS.sub(" ", s))).replace("　", " ").strip()


@lru_cache(maxsize=1 << 17)
def num(t):
    """'1,285,251' -> 1285251.0 · '△2,658' -> -2658 · 그 밖은 None. 백분율은 None."""
    t = (t or "").strip()
    if not t or PCT_CELL.search(t):
        return None
    t = t.replace("，", ",").replace("－", "-").replace("−", "-").replace("Δ", "△").replace("∆", "△").replace(" ", "")
    if not NUM.match(t) or not re.search(r"\d", t):    # 쉼표 하나만 떨어진 칸(PDF 에서 자간이 벌어진 숫자) — 12/24
        return None
    if "," in t and not GROUPED.match(t):              # 「200,07369,556」 은 두 숫자가 붙은 것이다 — 200억이 아니다(12/24)
        return None
    neg = t[0] in "△▲-"
    v = float(re.sub(r"[^\d.]", "", t))
    return -v if neg else v


def rows_of(tb):
    """표 -> [[칸 글자…]]. colspan 은 오른쪽으로, rowspan 은 아래로 빈 칸을 채워 **격자**를 만든다.

    히타치의 「国内・海外売上収益」 표는 왼쪽에 「海外」 칸이 네 줄을 덮는다(rowspan). 안 펼치면
    둘째 줄부터 칸이 하나씩 모자라 금액이 구성비 자리로 밀린다.
    """
    out, hang = [], {}                 # hang[열] = 아래로 더 덮을 줄 수
    for r in ROW.findall(tb):
        cells, col = [], 0
        for _k, attrs, inner in CELL.findall(r):
            while hang.get(col):
                cells.append("")
                hang[col] -= 1
                col += 1
            span = SPAN.search(attrs)
            rs = RSPAN.search(attrs)
            w = min(int(span.group(1)), 12) if span else 1
            for j in range(w):
                cells.append(clean(inner) if j == 0 else "")
                if rs and int(rs.group(1)) > 1:
                    hang[col] = min(int(rs.group(1)), 40) - 1
                col += 1
        while hang.get(col):
            cells.append("")
            hang[col] -= 1
            col += 1
        if any(cells):
            out.append(cells)
    return out


OPEN_T = re.compile(r"<table\b", re.I)
CLOSE_T = re.compile(r"</table\s*>", re.I)


def innermost(txt):
    """표 안에 표가 든 문서(TDK 옛 공시는 쪽 전체가 바깥 표다)에서 **가장 안쪽 표**만 (시작, 끝)으로.
    `<table.*?</table>` 로 잡으면 바깥 표의 머리부터 첫 안쪽 표 끝까지가 한 덩이로 잡혀 엉뚱한 줄이 섞인다."""
    ev = sorted([(m.start(), 1) for m in OPEN_T.finditer(txt)] + [(m.end(), -1) for m in CLOSE_T.finditer(txt)])
    stack, out = [], []
    for p, k in ev:
        if k == 1:
            stack.append([p, False])
        elif stack:
            st, has_child = stack.pop()
            if not has_child:
                out.append((st, p))
            if stack:
                stack[-1][1] = True
    return sorted(out)


def tables(blob):
    """zip -> [(앞글, 줄들)]. 요약(Summary)은 XBRL 이라 빼고 첨부 htm 만 본다.
    같은 표가 qualitative.htm 과 세그먼트 장에 두 번 실리므로 줄 모양으로 겹침을 지운다."""
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        return []
    out, seen = [], set()
    for n in z.namelist():
        if not n.lower().endswith(".htm") or "Summary" in n:
            continue
        try:
            txt = z.read(n).decode("utf-8", "replace")
        except (KeyError, OSError):
            continue
        pos, lead = 0, ""
        for st, en in innermost(txt):
            before = clean(txt[max(pos, st - 2000):st])[-220:]
            if len(before) < 12 and st - pos > 2000:    # 꾸밈 태그만 2천 자가 넘는 문서
                before = clean(txt[max(pos, st - 12000):st])[-220:]
            pos = en
            rows = rows_of(txt[st:en])
            before = (lead + " " + before).strip()[-220:] if lead else before
            # 「① 受注高」 다음에 「（単位：百万円、％）」 만 든 한 줄짜리 표가 끼고 그다음이 본 표다(다카사고열학 1969 · 가나데비아 7004 · 야하기 1870 —
            # 2022년~). 한 줄짜리 표를 그냥 버리면 제목과 단위를 함께 잃어 무슨 표인지 모른다 — 다음 표의 앞글로 넘긴다
            lead = "" if len(rows) >= 2 else (before + " " + " ".join(c for r in rows for c in r if c)).strip()[-220:]
            if len(rows) < 2:
                continue
            key = repr(rows)
            if key in seen:
                continue
            seen.add(key)
            out.append((before, rows))
    return out


# ── PDF 결산단신(2019~2022년쯤 — zip 에 본문 표가 없던 시절) ─────────────────
#
# **그 시절 zip 에는 재무제표 장만 있다**(떠보기 11/02 — 2019~2021 미쓰비시전기·히타치·다케다·마키노 zip 에 qualitative·
# 세그먼트 장이 없다). 지역·수주 표는 결산단신 PDF 에만 있다. PDF 를 줄·칸으로 펴서(pdftext.extract_cells) **HTML 표와
# 같은 꼴**(앞글, 줄들)로 넘기면, 열·단위·기간을 연결 매출로 맞추는 규칙(geo_from)과 수주 규칙(orders_from)이 그대로 돈다.
# 칸이 비면 PDF 에는 그 칸이 아예 없어 자리가 밀린다 — 그래서 합이 연결 매출과 맞는 칸만 쓰는 검증이 더 중요하다.

def pdf_tables(pdf):
    """결산단신 PDF -> [(앞글, 줄들)]. 지역·수주 낱말이 든 줄을 제목으로 보고 그 아래 서른 줄을 한 표로 본다."""
    try:
        import pdftext
        lines = pdftext.extract_cells(pdf, max_pages=40)
    except Exception:                                   # noqa: BLE001 — 암호·깨진 PDF 는 못 읽은 것으로
        return []
    rows = []
    for cells in lines:
        r = [re.sub(r"\s+", " ", t).strip() for _x, t in sorted(cells) if t.strip()]
        # 이름이 글자마다 칸으로 쪼개져 온다(「日 | 本」·「ア | ジ | ア」) — 첫 숫자 칸 앞의 글자 칸을 하나로 붙인다
        k = next((i for i, c in enumerate(r) if num(c) is not None), len(r))
        if k > 1:
            r = ["".join(r[:k])] + r[k:]
        if r:
            rows.append(r)
    out = []
    for i, r in enumerate(rows):
        txt = " ".join(r)
        if len(txt) > 80 or not (GEO_HEAD.search(txt) or ORD_HEAD.search(txt)):
            continue
        before = " ".join(" ".join(x) for x in rows[max(0, i - 3):i + 1])
        body = rows[i + 1:i + 31]
        if len(body) >= 2:
            out.append((before[-220:], body))
    return out


def pdf_orders(pdf):
    """결산단신 PDF 의 수주 표 -> [{"kind", "cur", "prev"}]. **글자의 가로 자리로 칸을 가른다.**

    PDF 는 빈 칸이 아예 없어 칸 차례로는 당기·전기를 못 가른다(구덴코 418,000 통기 예상을 집은 까닭). 그래서 제목
    (受注高·受注残高 — 예상·계획 제목은 뺀다) 아래 열두 줄 안에서 **머리줄 글자의 x** 를 모아 두고, 합계 줄 숫자마다
    왼쪽으로 가장 가까운 기간 머리(前…/当…)와 종류 머리(金額/構成比)를 붙인다. 当·金額 인 칸이 당기, 前·金額 이 전기다.
    둘 다 못 찾으면 안 담는다. 이 값은 build.py 가 **다른 공시와 맞을 때만** 싣는다(그해 당기 = 이듬해 전기)."""
    try:
        import pdftext
        lines = pdftext.extract_cells(pdf, max_pages=40)
    except Exception:                                   # noqa: BLE001
        return []
    lines = [sorted(c) for c in lines if c]
    out = []
    for i, cells in enumerate(lines):
        txt = "".join(t for _x, t in cells)
        if len(txt) > 40 or "受注" not in txt or FCST.search(txt):
            continue
        kind = "受注残高" if "残" in txt else ("受注高" if re.search(r"受注(高|実績|状況|の状況)", txt) else None)
        if not kind:
            continue
        head = []
        for cells2 in lines[i + 1:i + 13]:
            t2 = "".join(t for _x, t in cells2)
            nums = [(x, num(t)) for x, t in cells2 if num(t) is not None]
            if re.search(r"受注|売上|生産|予想", t2) and not nums and head:
                break                                   # 다음 표 제목
            if not nums or re.search(r"\d{4}[.年]", t2):
                head += [(x, t) for x, t in cells2]
                continue
            lab = "".join(t for x, t in cells2 if num(t) is None and x < nums[0][0])
            if not TOTAL.search(lab.replace(" ", "")):
                continue
            got = {}
            for x, v in nums:
                if v is None or v <= 0:
                    continue
                per = max(((hx, ht) for hx, ht in head if hx <= x + 25 and re.search(r"前|当|増減|比較", ht)),
                          default=None)
                typ = max(((hx, ht) for hx, ht in head if hx <= x + 25 and re.search(r"金額|構成|比率|増減|%|％", ht)),
                          default=None)
                if not per or (typ and not re.search(r"金額", typ[1])):
                    continue
                k = _kind_of(per[1])
                if k and k not in got:
                    got[k] = v
            if "cur" in got:
                sc = 1e8 if "億円" in "".join(t for _x, t in head) else 1e6
                out.append({"kind": kind, "cur": got["cur"] * sc / 1e6, "prev": (got.get("prev") or 0) * sc / 1e6 or None})
            break
    seen, uniq = set(), []
    for o in out:
        if o["kind"] not in seen:
            seen.add(o["kind"])
            uniq.append(o)
    return uniq


# ── 줄 하나 -> (이름, 들여쓰기, 값들) ──────────────────────────────────

def parse_row(cells):
    """앞쪽 빈 칸 = 들여쓰기. 첫 글자 칸이 이름. 값은 **칸의 절대 자리**로 센다.

    이름 칸이 colspan 으로 두 칸을 덮는 줄(히타치건기의 「米州 | (빈) | 160,034」)과 들여 쓴
    아랫줄(「(빈) | 北米 | 144,452」)이 섞여 있어, 이름 뒤부터 세면 칸이 한 자리씩 어긋난다.
    colspan 을 펼쳐 두었으므로 절대 자리가 곧 같은 열이다.
    """
    i = 0
    while i < len(cells) and not cells[i]:
        i += 1
    if i >= len(cells):
        return None
    label = cells[i]
    if num(label) is not None:
        return None                     # 이름이 숫자 — 백분율만 적힌 아랫줄(마키타) 따위
    vals = [None] * (i + 1) + [num(c) for c in cells[i + 1:]]
    label = re.sub(r"\s*[（(]注[^）)]*[）)][\s\d０-９、,，]*|※[\d０-９]*", "", label)   # 「欧州 （注）２」 -> 「欧州」
    label = re.sub(r"(?<=[^\x00-\x7f]) +(?=[^\x00-\x7f])", "", label)      # 「米 州」 -> 「米州」
    return label.strip(), i > 0, vals


def _close(a, b, tol):
    return b and abs(a - b) <= abs(b) * tol


def leaf_set(items, k, coarse=True):
    """[(이름, 들여씀, 값)] (값은 칸 k) -> 소계·합계를 뺀 [(이름, 값)]. 합계 줄 값도 돌려준다."""
    rows, total = [], None
    for name, ind, vals in items:
        v = vals[k] if k < len(vals) else None
        if TOTAL.search(name):
            if v is not None:
                total = v
            break                       # 합계 뒤는 다른 표(収益認識の時期·うち 줄)다
        if SUBNOTE.search(name[:3]) or v is None:
            continue
        rows.append([name, ind, v])
    # 소계 — 바로 앞(또는 뒤)에 붙은 둘 이상의 줄을 더한 값과 같은 줄
    changed = True
    while changed and len(rows) > 2:
        changed = False
        for i, (name, ind, v) in enumerate(rows):
            for lo, hi in _runs(len(rows), i):
                run = rows[lo:hi]
                if len(run) < 2 or abs(sum(r[2] for r in run) - v) > max(3, abs(v) * 2e-5):
                    continue
                if coarse and not ind and all(r[1] for r in run):
                    del rows[lo:hi]      # 들여 쓴 아랫줄 -> 회사가 묶은 큰 지역(소계)을 남긴다
                else:
                    del rows[i]          # 아랫줄을 남긴다
                changed = True
                break
            if changed:
                break
    out = [(r[0], r[2]) for r in rows]
    # 큰 지역으로 묶었더니 「日本 · 海外」 둘뿐이면(히타치) 아랫줄이 낫다
    if coarse and len(out) < 3:
        fine = leaf_set(items, k, coarse=False)[0]
        if len(fine) > len(out):
            return fine, total
    return out, total


def _runs(n, i):
    """줄 i 바로 앞에서 끝나는 묶음들과 바로 뒤에서 시작하는 묶음들."""
    for lo in range(i - 1, -1, -1):
        if i - lo >= 2:
            yield lo, i
    for hi in range(i + 2, n + 1):
        if hi - (i + 1) >= 2:
            yield i + 1, hi


def transpose(rows):
    """지역이 가로로 선 표(고마쓰 【地域別情報】: 머리줄에 지역, 줄마다 기간)를 세로로 돌린다."""
    for h, head in enumerate(rows):
        labs = [c for c in head if c]
        if len(labs) < 2 or sum(1 for c in labs if GEO_WORD.search(c)) < 2:
            continue
        body = [r for r in rows[h + 1:] if any(num(c) is not None for c in r)]
        if not body:
            return None
        n = len(labs)
        cols = []
        for r in body:
            nums = [num(c) for c in r if num(c) is not None]
            if len(nums) < n:
                return None
            cols.append(nums[-n:])       # 오른쪽 끝에 맞춰 짝짓는다
        return [[lab] + [str(c[j]) for c in cols] for j, lab in enumerate(labs)]
    return None


# ── 지역 ──────────────────────────────────────────────────────────

def _try_block(items, headed, pri, spans, got):
    """한 덩이(합계 줄로 끊은 것)에서 칸마다 지역 합을 내어 누계 매출과 맞는 것을 got 에 담는다."""
    end = next((i for i, x in enumerate(items) if TOTAL.search(x[0])), len(items))
    geo_n = sum(1 for x in items[:end] if GEO_WORD.search(x[0]) and not x[0].startswith("その他"))
    # 머리글에 지역 낱말이 없으면(캐논 「売上高明細表」) 지역 이름이 셋은 있어야 한다
    if geo_n < (2 if headed else 3):
        return
    width = max((len(x[2]) for x in items), default=0)
    for k in range(width):
        leaf, total = leaf_set(items, k)
        if len(leaf) < 2 or sum(1 for nm, _ in leaf if GEO_WORD.search(nm)) < len(leaf) - 1:
            continue
        # 지역 매출은 음수가 없다 — 증감 칸(△1,294)이 우연히 매출과 맞은 적이 있다(미쓰비시전기 2018 PDF)
        if any(v <= 0 for _, v in leaf):
            continue
        s = sum(v for _, v in leaf)
        if total and not _close(s, total, 0.005):
            # 「アジア」 아래 「中国」 처럼 '그중' 줄이나 「海外」 소계가 이름표 없이 섞이면 합이 넘친다(미쓰비시전기 PDF 는
            # 둘 다 있다). **두 줄까지** 빼서 합계 줄과 **원 단위까지** 맞는 조합이 **딱 하나**일 때만(0.1% 로는 북미·중국처럼
            # 비슷한 두 줄이 둘 다 맞았다) 그 줄들을 뺀다.
            from itertools import combinations
            sols = [c for size in (1, 2) for c in combinations(range(len(leaf)), size)
                    if abs(s - sum(leaf[i][1] for i in c) - total) <= max(3, abs(total) * 2e-5)]
            sols = [c for c in sols if len(c) == min(len(x) for x in sols)] if sols else []
            if len(sols) != 1 or len(leaf) - len(sols[0]) < 2:
                continue
            leaf = [x for i, x in enumerate(leaf) if i not in sols[0]]
            s = total
        # **칸 하나는 가장 잘 맞는 기간 하나에만** 붙인다. 두 해 매출이 1% 남짓 차이면(미쓰비시전기 2018·2019 2분기)
        # 1.5% 잣대에 둘 다 들어가 전년 칸이 올해 자리에도 앉았다. 같은 기간에 더 잘 맞는 칸이 오면 그쪽이 이긴다.
        best = None
        for span, rev in spans.items():
            if not rev:
                continue
            for sc in SCALES:
                err = abs(s * sc - rev) / rev
                if err <= 0.015 and (best is None or err < best[0]):
                    best = (err, span, sc)
        if best:
            err, span, sc = best
            old = got.get(span)
            if old is None or (pri, -err) > (old[0], -old[2]):
                got[span] = (pri, {nm: v * sc for nm, v in leaf}, err)


def geo_from(tbls, spans):
    """표들 + {(시작, 종료): 누계 매출} -> {(시작, 종료): {지역: 값(엔)}}.

    spans 는 같은 공시 요약의 누계 매출(이번 기간·전년 같은 기간). 칸 합계가 그것과 맞는 표·칸만 쓴다.
    **고객 기준을 출하처 기준보다 먼저 쓴다.** 니덱은 「所在地別(출하처)」 과 「地域別(고객)」 표를 둘 다
    싣고 둘 다 연결 매출과 맞는다. '어디에 팔았나'가 우리가 보려는 것이다.
    """
    got = {}
    for before, rows in tbls:
        head = before + " " + " ".join(" ".join(r) for r in rows[:3])
        if FCST.search(before[-25:] + " ".join(rows[0])):
            continue
        headed = bool(GEO_HEAD.search(head))
        tail = before[-70:]
        pri = 1 if ("所在地" in tail and "顧客" not in tail) else 2
        for cand in (rows, transpose(rows)):
            if not cand:
                continue
            allitems = [x for x in (parse_row(r) for r in cand) if x]
            # 합계 줄마다 끊어 덩이로 본다 — 캐논의 「売上高明細表」 는 사업부 덩이 + 합계 + 지역 덩이다
            starts = [0] + [i + 1 for i, x in enumerate(allitems) if TOTAL.search(x[0])]
            blocks = [allitems[a:] for a in starts if a < len(allitems)]
            for items in blocks:
                _try_block(items, headed, pri, spans, got)
    return {k: v[1] for k, v in got.items()}


# ── 지역 둘째 규칙 — 첫 규칙이 지나친 세 꼴(12/24) ────────────────────────
#
# 시총 1조 원 이상에서 지역이 빈 회사 116곳의 결산단신 461장을 뽑아 보니, 표가 있는데 못 읽은 것이 세 꼴이었다.
#   1) **부문 × 지역 표**  세그먼트 표 안에 지역 줄이 있고 아래가 「外部顧客への売上高」 다(세키스이화학·다이킨). 첫 규칙은
#      「合計」 로 끝나는 표만 알아 지역 아래의 「セグメント間の内部売上高」 까지 더했다.
#   2) **지역이 가로로 선 표**  「外部顧客」 줄 하나만 매출이고 아래는 이익·자산이다(혼다·다이하쓰·스미토모전기).
#   3) **海外売上高 표**  해외 지역만 적고 「連結売上高」 와 「割合」 을 붙인다 — 일본 = 연결 매출 − 해외 계.
# 첫 규칙보다 **더 좁게** 받는다: 지역 줄이 이어져 있고, 합이 바로 뒤 합계 칸과 **줄 수만큼의 끝자리 안에서** 같고, 그 합계가
# 같은 공시의 연결 매출과 맞아야 한다(첫 규칙은 합계 칸이 없어도 1.5% 안이면 받는다).

_REG_NO = re.compile(r"事業|部門|製品|商品|利益|損失|資産|負債|費|工事|官公?|民間|向け|輸出|受注|店|会社|子会社|株|通貨|為替|円|ドル|元|債|投資|年金|"
                     r"人員|従業|台|生産|設備|償却|前[年期連]|比|率|%|％|合計|小計|計$|売上|収益|期間|年度|\d")
_REG_ETC = re.compile(r"^(?:その他|他|その他の?(?:地域|国|諸国|国・地域|国及び地域|海外|海外地域))(?:\s*[(（]注.{0,4}[)）])?$")
_EXT = re.compile(r"外部顧客|外部収益|顧客との契約から|売上高|売上収益|営業収益|収益合計|合\s*計|^計|連結|損益計算書")
_DASHES = re.compile(r"[－\-―ー‐—–]+")
_HDR_NO = re.compile(r"[(（]?自?\s*\d{4}年.*|.*期間.*|.*単位.*|百万円|億円|千円|^[(（].*$|^至.*$")


def _regname(t):
    """칸 글자 -> 지역 이름(아니면 None). 「(1) 日本」·「米 州」·「欧州（注）２」 를 다듬는다."""
    t = re.sub(r"\s*[（(]注[^）)]*[）)][\s\d０-９、,，]*|※[\d０-９]*|^[（(]?\d+[）)．.]\s*|[（(](?:百万円|億円|千円)[）)]", "", t or "")
    t = re.sub(r"(?<=[^\x00-\x7f]) +(?=[^\x00-\x7f])", "", t).strip(" ・、")
    if not t or len(t) > 26 or _REG_NO.search(t):
        return None
    return t if GEO_WORD.search(t) or _REG_ETC.match(t) else None


def _val(t):
    """칸 -> 값. 줄표는 0, 빈 칸·글자는 None."""
    t = (t or "").strip()
    return 0.0 if _DASHES.fullmatch(t) else num(t)


def _pass2(leaf, total, spans, got, pri, extra=None):
    """[(지역, 값)] 의 합이 합계 칸과 끝자리까지 같고 그 합계가 연결 매출이면 담는다. extra = 해외 표의 연결 매출 칸."""
    leaf = [(n, v) for n, v in leaf if v]
    if len(leaf) < (1 if extra else 2) or any(v < 0 for _, v in leaf) or len({n for n, _ in leaf}) < len(leaf):
        return
    if sum(1 for n, _ in leaf if not _REG_ETC.match(n)) < (1 if extra else 2):
        return
    if not total or abs(sum(v for _, v in leaf) - total) > len(leaf) * 1.01:
        return
    rev_cell = extra or total
    best = None
    for span, rev in spans.items():
        for sc in SCALES[:3]:
            err = abs(rev_cell * sc - rev) / rev if rev else 9
            # 「顧客との契約から生じる収益」 은 리스 같은 다른 수익이 빠져 매출보다 조금 작다 — 첫 규칙과 같은 1.5%. 해외 표의 연결 매출 칸은 매출 그대로다
            if err <= (0.002 if extra else 0.015) and (best is None or err < best[0]):
                best = (err, span, sc)
    if not best:
        return
    err, span, sc = best
    if extra:
        home = rev_cell - total
        if home <= 0 or any(re.match(r"日本|国内", n) for n, _ in leaf):
            return
        leaf = [("日本", home)] + leaf
    old = got.get(span)
    if old is None or (pri, -err) > (old[0], -old[2]):
        got[span] = (pri, {n: v * sc for n, v in leaf}, err)


def geo2_from(tbls, spans):
    """표들 + {(시작, 종료): 누계 매출} -> {(시작, 종료): {지역: 값(엔)}} — 위 세 꼴만. 첫 규칙이 못 읽은 기간에만 쓴다."""
    got, seat, gap = {}, False, 0
    for before, rows in tbls:
        if len(rows) < 2 or FCST.search(before[-25:] + " ".join(rows[0])):
            continue
        txt = before[-120:] + " ".join(" ".join(r) for r in rows)
        if len(set(GEO_WORD.findall(txt))) < 2:
            gap += 1
            continue
        seat = _by_seat(before, rows, seat and gap < 2)
        gap, pri = 0, 1 if seat else 2
        width = max(len(r) for r in rows)
        rows = [list(r) + [""] * (width - len(r)) for r in rows]
        labs = []
        for r in rows:                                           # 첫 숫자(또는 줄표) 앞의 마지막 글자 칸이 이름
            k = next((i for i, c in enumerate(r) if _val(c) is not None and (i or num(c) is not None)), None)
            head = [c for c in (r if k is None else r[:k]) if c]
            labs.append((head[-1] if head else "", k))
        # 1) 지역 줄이 세로로 이어진 덩이 — 칸마다 본다
        i = 0
        while i < len(rows):
            if not _regname(labs[i][0]) or labs[i][1] is None:
                i += 1
                continue
            j, run = i, []
            while j < len(rows):
                nm = _regname(labs[j][0])
                if labs[j][1] is None:                           # 숫자 없는 줄(「海外」 묶음 머리)은 건너뛴다
                    if nm and j + 1 < len(rows):
                        j += 1
                        continue
                    break
                if not nm:
                    break
                run.append((nm, j))
                j += 1
            tail = [t for t in range(j, min(j + 3, len(rows))) if labs[t][1] is not None and _EXT.search(labs[t][0])][:2]
            ovs = bool(re.search(r"海外売上", (labs[tail[0]][0] if tail else "")))
            for c in range(width):
                leaf = [(nm, _val(rows[q][c])) for nm, q in run]
                if any(v is None for _, v in leaf):
                    leaf = [(n_, v) for n_, v in leaf if v is not None]
                if len(leaf) < 2:
                    continue
                for t in tail:
                    tot = num(rows[t][c])
                    if tot is None:
                        continue
                    if ovs:                                      # 해외 지역 줄 + 海外売上高 + 連結売上高
                        nx = next((num(rows[u][c]) for u in range(t + 1, min(t + 3, len(rows))) if re.search(r"連結売上|売上高合計|売上収益合計", labs[u][0])), None)
                        if nx:
                            _pass2(leaf, tot, spans, got, pri, extra=nx)
                    else:
                        _pass2(leaf, tot, spans, got, pri)
            i = max(j, i + 1)
        # 2)·3) 지역이 가로로 선 표 — 칸마다 위쪽 머리글을 이어 이름을 만든다
        hdr, fresh = [""] * width, True
        for i, r in enumerate(rows):
            nums = [c for c in range(width) if num(r[c]) is not None]
            if len(nums) < 2:
                txts = [(c, t) for c, t in enumerate(r) if t and _val(t) is None and not _HDR_NO.match(t)]
                if len(txts) >= 2 or (txts and txts[0][0] > 1):
                    if fresh:
                        hdr, fresh = [""] * width, False
                    for c, t in txts:
                        hdr[c] += t
                continue
            fresh = True
            reg = [(c, _regname(hdr[c])) for c in range(width)]
            cols = [(c, n_) for c, n_ in reg if n_ and _val(r[c]) is not None]
            if len(cols) < 2:
                continue
            after = [c for c in nums if c > cols[-1][0]]
            if not after or [c for c in nums if cols[0][0] < c < cols[-1][0] and c not in dict(cols)]:
                continue
            leaf = [(n_, _val(r[c])) for c, n_ in cols]
            tot = num(r[after[0]])
            lab = labs[i][0]
            if re.search(r"海外売上", lab) and not re.search(r"割合|占め|比率", lab):
                nx = next((max((num(x) or 0) for x in rows[u]) for u in range(i + 1, min(i + 4, len(rows))) if re.search(r"連結売上|売上高|売上収益", labs[u][0]) and
                           not re.search(r"割合|占め|比率|海外", labs[u][0]) and any(num(x) for x in rows[u])), None)
                if nx:
                    _pass2(leaf, tot, spans, got, pri, extra=nx)
            else:
                _pass2(leaf, tot, spans, got, pri)
    return got


def _by_seat(before, rows, was=False):
    """파는 회사가 있는 곳으로 가른 표인가(所在地別) — 고객이 있는 곳(顧客の所在地·仕向地)과는 다른 숫자다.
    제목은 전년 표 앞에 한 번만 나온다 — 둘 다 안 적힌 표(이번 기간)는 앞 지역 표(was)를 따른다."""
    top = next((i for i, r in enumerate(rows) if sum(num(c) is not None for c in r) >= 2), len(rows))
    t = (before[-160:] + " ".join(" ".join(r) for r in rows[:top + 1])).replace(" ", "")
    if re.search(r"顧客の?所在|仕向|販売先|販売地域|地域別|地域ごと|海外売上", t):
        return False
    return bool(re.search(r"所在地別|所在地ごと|拠点別|出荷元|会社の所在地", t)) or was


def geo_grids(lines):
    """poppler 줄(pdftext.poppler_cells box=True) -> [(앞글, 격자)]. 숫자 줄이 이어진 덩이 가운데 지역 낱말이 둘 이상 든 것만.
    첫 규칙의 pdf_tables 는 칸을 왼쪽으로 붙여 빈 칸이 있으면 자리가 밀리고, 유니코드 표가 없는 글꼴은 못 읽는다."""
    isn = lambda t: num(t.strip("()（）")) is not None or _DASHES.fullmatch(t.strip()) is not None             # noqa: E731
    many = lambda d: sum(num(t.strip("()（）")) is not None for _a, _b, t in d)                               # noqa: E731
    say = lambda d: "".join(t for _a, _b, t in d)                                                             # noqa: E731
    out, page = [], []
    for c in list(lines) + [None]:
        if c is not None:
            page.append([y for a, b, t in _brackets(c) for y in _nums_apart(a, b, t)])
            continue
        k, n = 0, len(page)
        while k < n:
            if not many(page[k]):
                k += 1
                continue
            e = last = k
            gap = 0
            while e + 1 < n:                                     # 숫자 없는 줄은 다섯까지 건넌다. 문장이 나오면 끝
                e += 1
                if many(page[e]):
                    last, gap = e, 0
                    continue
                gap += 1
                if gap > 5 or "。" in say(page[e]) or len(say(page[e])) > 70:
                    break
            top = k
            while top > 0 and k - top < 8 and "。" not in say(page[top - 1]) and len(say(page[top - 1])) <= 90:
                top -= 1
            body = page[top:last + 1]
            if len(body) <= 60 and len(set(GEO_WORD.findall(" ".join(t for d in body for _a, _b, t in d)))) >= 2:
                before = " ".join(say(d) for d in page[max(0, top - 4):k])[-220:]
                try:
                    g = _grid([list(d) for d in body], isn)
                except Exception:                                # noqa: BLE001 — 격자를 못 세운 덩이
                    g = None
                if g and len(g) >= 2:
                    out.append((before, g))
            k = last + 1
        page = []
    return out


def geo_second(tbls, spans, pdf=False):
    """둘째 규칙으로 읽은 지역 -> ({(시작, 종료): {지역: 엔}} 고객 기준, 같은 꼴의 소재지 기준). **두 기준을 한 줄로 잇지 않는다** —
    스즈키 2021년 6개월은 소재지 기준 일본이 6,393억, 고객 기준이 5,078억 엔이다(수출이 어느 쪽에 드느냐).
    PDF 격자에는 첫 규칙도 한 번 더 돌린다(이름이 모두 지역일 때만)."""
    a, b = {}, {}
    for sp, (pri, row, _err) in geo2_from(tbls, spans).items():
        (b if pri == 1 else a)[sp] = row
    if pdf:
        was, parts = False, ([], [])
        for x in tbls:
            was = _by_seat(*x, was)
            parts[was].append(x)
        for part, dst in zip(parts, (a, b)):
            for sp, row in geo_from(part, spans).items():
                nm = {_regname(k): v for k, v in row.items()}
                if sp not in dst and None not in nm and len(nm) == len(row):
                    dst[sp] = nm
    return a, b


# ── 수주 ──────────────────────────────────────────────────────────

def _head_of(rows, k):
    """머리줄들에서 칸 k 의 이름 — colspan 을 펼쳐 두었으므로 왼쪽으로 가장 가까운 글자가 그 칸을 덮은 이름이다."""
    out = []
    for r in rows:
        if any(num(c) is not None for c in r[1:]) and not any(re.search(r"[年月期]", c) for c in r):
            break                                   # 값 줄에 닿았다
        j = min(k, len(r) - 1)
        while j >= 0 and not r[j]:
            j -= 1
        if j >= 0:
            out.append(r[j])
    return " ".join(out)


def _kind_of(h):
    """칸 이름 -> 'cur'(당기) · 'prev'(전기) · None(증감·비율·예상·통기)."""
    if re.search(r"増減|比較|比率|構成|前年(同期)?比|率|予想|計画|見通し|%|％", h):
        return None
    if re.search(r"当", h):
        return "cur"
    if re.search(r"前(中間|第|年同|連結|四半期|事業|期)", h) and not re.search(r"前期末|前期(実績)?$", h):
        return "prev"
    return None


def orders_from(tbls):
    """표들 -> [{"kind": "受注高"|"受注残高", "cur": 값, "prev": 값|None, "head", "before", "solo"}].

    합계 줄(없으면 줄 하나)의 금액 칸을 **머리줄 칸 이름으로** 가른다 — 「当中間…」 칸이 당기, 「前中間…」 칸이
    전기, 「増減·構成比·前年同期比·予想」 칸은 버린다. 가지마처럼 공종·국내외로 몇 겹 묶인 표도 합계 줄은 하나다.
    머리줄로 못 가르면 마키노 꼴(금액 칸 하나 + 비율)일 때만 그 하나를 당기로 읽는다.
    """
    out = []
    for before, rows in tbls:
        head = " ".join(" ".join(r) for r in rows[:3])
        near = before[-30:]
        ctx = near + " " + head
        # 「生産、受注及び販売の状況 ①売上高」 처럼 **바로 앞 제목이 매출·생산이면** 그 표는 수주가 아니다
        # (가지마·구덴코에서 매출 표를 수주로 읽을 뻔했다). 수주 낱말은 바로 앞 제목이나 머리줄에 있어야 한다.
        tail = re.split(r"[①-⑳]|\(\d\)|（\d）", near)[-1]
        if re.search(r"売上|販売|生産|完成工事|繰越|手持", tail) and "受注" not in tail:
            continue
        if not ORD_HEAD.search(ctx) or FCST.search(near + " " + head):
            continue
        items = [(x, r) for x, r in ((parse_row(r), r) for r in rows) if x]
        tot = next((x for x, r in items if TOTAL.search(x[0])), None)
        valued = [x for x, r in items if any(v is not None for v in x[2])]
        if tot is None:
            if len(valued) != 1:
                continue
            tot = valued[0]
        both = "受注高" in ctx and "受注残" in ctx
        cols = [(k, v) for k, v in enumerate(tot[2]) if v is not None and v > 0 and not 99 <= v <= 101]
        named = [(k, v, _kind_of(_head_of(rows, k)), _head_of(rows, k)) for k, v in cols]
        cur = [(k, v, h) for k, v, kd, h in named if kd == "cur"]
        prev = [(k, v, h) for k, v, kd, h in named if kd == "prev"]
        res = []
        if cur:
            if both:
                for kind in ("受注高", "受注残高"):
                    pick = lambda xs: next((x for x in xs if (kind == "受注残高") == ("残" in x[2])), None)  # noqa: E731
                    c, p_ = pick(cur), pick(prev)
                    if c:
                        res.append((kind, c[1], p_[1] if p_ else None))
            else:
                kind = "受注残高" if "受注残" in ctx and "受注高" not in ctx.replace("受注残高", "") else "受注高"
                res.append((kind, cur[0][1], prev[0][1] if prev else None))
        elif len(cols) == 1 and not both:
            kind = "受注残高" if "受注残" in ctx and "受注高" not in ctx.replace("受注残高", "") else "受注高"
            res.append((kind, cols[0][1], None))
        for kind, c, p_ in res:
            solo = "個別" in before[-80:] or (re.search(r"事業年度|会計期間", head) and "連結" not in head)
            out.append({"kind": kind, "cur": c, "prev": p_, "head": head[:200], "before": before[-90:],
                        "solo": bool(solo)})
    # 연결 표가 있으면 개별(個別) 표는 버린다
    for kind in ("受注高", "受注残高"):
        if any(o["kind"] == kind and not o["solo"] for o in out):
            out = [o for o in out if not (o["kind"] == kind and o["solo"])]
    return out


# ── 수주: 글에서 읽기 ─────────────────────────────────────────────────
#
# **표를 안 싣고 글로만 적는 회사가 더 많다**(12/24 — 결산단신에 수주 금액을 적는 291곳 가운데 표로 읽던 곳은 107곳).
# 오쿠마 「当期の連結受注額は204,019百万円（前期比17.6%減）となりました」. 문장에는 비교 금액(前年同期比304億円減の…)·
# 전년 금액·사업부 금액·통기 예상이 섞여 있어, 아래 넷을 모두 넘은 금액만 담는다.
#   1) **회사 전체**  受注高 를 꾸미는 말이 회사 전체(当社グループ·連結·当中間連結会計期間…)이거나 없다. 「真空機器事業の受注高」,
#      (建設事業) 제목 아래, 「セグメントごとの業績は次のとおり」 뒤, (個別業績), 업계 통계(日本工作機械工業会の受注額)는 버린다.
#   2) **값**  낱말 뒤 첫 금액 가운데 증감액(…増·減·上回る), 전년(…から·前年同期は…), 예상이 아닌 것.
#   3) **기간**  누계인지 석 달치(当第3四半期連結会計期間 — 累計 가 아니다)인지. 석 달치는 "q" 로 따로 돌려준다.
#   4) 다음 낱말(売上高·利益·受注残高)을 넘어가지 않는다.
# 자신이 없으면 안 담는다 — 놓친 것은 빈칸이고, 잘못 담은 것은 거짓이다.

# 회사가 '전체'를 다르게 부르는 곳 — 원문을 보고 하나씩 넣는다. 6141 은 잔고를 기계 본체만 적는다(부품·수리는 바로 나가 잔고가 없다).
# 1812·1820 은 연결 건설수주(토목·건축·해외)를 이 이름으로만 적는다 — 개발·부동산 사업에는 수주가 없다
# 6141 의 「工作機械関連の受注金額」(2017~2018년)는 이듬해부터 「当社の連結受注額」 이라 적은 것과 같은 수다(2017년 4,483억 → 2018년 4,970억 「11%増」)
ORD_OK = {"6480": ("軸受等ならびに諸機械部品",), "6141": ("機械本体", "工作機械関連"), "1812": ("建設事業",), "1820": ("建設事業",)}
ORD_PARENT = {"建設事業"}                            # 이 말을 쓰는 회사에서 「当社の受注高」 는 모회사만이다(가시마)

ORD_ANY = re.compile(r"受\s*注|繰\s*越|手\s*持")      # 이 말이 하나도 없으면 수주를 찾을 것도 없다
_N = r"(?:\d{1,3}(?:,\d{3})+|\d+)"
YEN = re.compile(
    rf"(?:(?P<cho>{_N})\s*兆)?\s*(?:(?P<oku>{_N}(?:\.\d+)?)\s*億)?\s*"
    rf"(?:(?P<sen>\d)\s*千(?:\s*(?P<hya>\d)\s*百)?\s*万|(?P<hm>{_N}(?:\.\d+)?)\s*百\s*万|(?P<man>{_N})\s*万|(?P<k>{_N})\s*千)?\s*円")
ORD_WORD = re.compile(r"(?P<ob>(?:繰越)?受注残(?:高|額)?|(?:次期|翌期|期末|連結)?(?:への)?繰越(?:工事)?高|(?:期末)?手持ち?工事高)"
                      r"|(?P<oh>受注(?:総額|高|額|金額|実績額?|工事高|(?=は\s*、?\s*\d[\d,.]*\s*(?:兆|億|百万)))(?!の?(?:予想|計画|見通|目標)))")
ORD_STOP = re.compile(r"受注(?!し|いたし|でき)|売上|完成工事高|利益|損失|収益|純資産|総資産|生産高|契約高|手持|繰越(?:工事)?高")
_CMP_PRE = re.compile(r"(?:前(?:年|期|連結|事業|中間|第|々)|対前|同)[^、。（(]{0,22}?(?:比|比べ|比較し|比較して|より|対し|対して|を|から)\s*[、,]?\s*[△▲+＋\-]?\s*$|^同\s*$|(?:期首|前期末|年度末|期末)(?:に|と)?(?:比べ|比較し)?て?(?:より|比)?\s*$")
_CMP_POST = re.compile(r"^余?\s*(?:\([^()]{0,40}\))?\s*(?:の)?\s*(?:増|減|上回|下回|上廻|下廻|超過|多い|少ない|高い|低い|プラス|マイナス|拡大し|縮小し|積み増)")
_CMP_POST2 = re.compile(r"^余?\s*[、,・]\s*[△▲+\-]?\d+(?:\.\d+)?\s*%\s*(?:の)?(?:増|減|上回|下回)")
_PRIOR_POST = re.compile(r"^余?\s*(?:\([^()]{0,40}\))?\s*(?:を受注した(?:前|昨)|から|に対し|に比べ|と比べ|と比較|と?ほぼ同|と同水準|を(?:大幅に|大きく)?(?:上回|下回|上廻|下廻))")
# 금액이 아니라 꾸미는 말 — 「70億円を超える大型工事」 「約100億円の大型工事を受注」 「73億円の案件」 「過去最高の…120億81百万円に次ぐ90億36百万円」(닛토쿠 6145)
_MOD_POST = re.compile(r"^余?\s*(?:\([^()]{0,40}\))?\s*(?:に(?:次ぐ|次いで|迫る)|を(?:超|越)え|を(?:超|越)す|以上|超の|規模|の(?:大型|大口|大規模|工事|案件|物件|プロジェクト|受注|設備|影響)|(?:程度|相当|前後|弱|強)の(?:大型|大口|工事|案件|物件|影響)|"
                       # 「10億円を超える大型工事を18件、合計で34,817百万円受注したことにより…の78,754百万円となり」(쇼본드 1414)
                       r"を?受注(?:し(?:た(?:こと|ほか|ため|影響|ものの)|、)|でき))")
# 수주 낱말 뒤에 와야 하는 말 — 주어·주제로 쓰였을 때만 그 뒤의 금액이 수주다. 「受注残高でスタートし…売上高…18,553百万円」
# 「受注残に係る影響は約59億円」 「受注高の増加に伴い…208億円」 은 다른 것의 금액이다(12/24, 결산단신 실물 2천 건에서 본 꼴)
_TAIL_OK = re.compile(r"^\s*(?:\([^()]{0,30}\)|合計|総額|計)?\s*(?:[はも]|が\s*、?\s*(?:約\s*)?(?:\d|前(?:年|期|連結|事業|中間)[^、。]{0,24}?(?:比|より|べ)[^、。]{0,24}\d|過去最高)|"
                      r"(?:に|と)(?:つきまして|ついて|関しまして|関して|おきまして|おいて|しまして|して)|[:、]?\s*約?\s*\d)")
_OUTER = re.compile(r"(?:売上高|売上収益|完成工事高|営業収益|利益|損失|損益)[^、。]{0,6}?(?:は|も|につきまして[はも]|については|に関しては)[^。]*$")
_PLAN = re.compile(r"予想|計画|見通|目標|見込|ガイダンス")
_PLAN_MET = re.compile(r"(?:期初|期首|当初|概ね|ほぼ)?の?(?:計画|予想|目標|見込み?)(?:通り|どおり|を[^、。]{0,8}?(?:上回|下回|超|達成))[^、。]{0,12}、?")


def _planned(t, n=16):
    """값 바로 앞(n 자)에 계획·예상이라는 말이 있나. 「期初計画を上回り」 「概ね計画通りに進捗したことから、」 는 실적을 말하는 것이라 뺀다."""
    return bool(_PLAN.search(_PLAN_MET.sub("", t)[-n:]))


_PLAN_POST = re.compile(r"^余?\s*(?:\([^()]{0,40}\))?\s*(?:程度)?(?:を|と|の|に|になる|となる|へ)?\s*(?:予想|計画|見込|目標|見通|予定|(?:上方|下方)?修正|変更|据え置)")
_ALL_SCOPE = re.compile(
    r"当社グループ全体|グループ全体|当社グループ|当社企業グループ|連結グループ|連結全体|会社全体|全社|当社事業|当社|連結|国内・海外|国内外|"
    r"前(?:年同(?:四半)?期|連結会計年度|事業年度|年度|期)比における|翌(?:年度|期|連結会計年度)以降の売上のベースとなる|"
    r"同?第?[1-4]四半期|同四半期|四半期|中間|累計期間|累計|会計期間|事業年度|会計年度|通期|年度|当期|今期|期間中|期間|期末|年間|上半期|当半期|時点|現在|"
    r"\d{4}年\d{1,2}月期|\d{1,2}月期|"
    r"ベース|新規|総|工事|手持ち?(?=受注残)|手持ち?$|合計|全体|期中|当|計|業績|経営成績|成績|実績|機械(?=受注)|における|において|での|の|は|、|,|\s|\(|\)|:|・|-|第|末|及び|および|並びに|また|なお|さらに|一方|ただし|この結果|その結果|過去最高の?")
_SEG_WORD = re.compile(r"事業|部門|セグメント|分野|関連|子会社|個別|単体|単独|土木|建築|製品|装置|機器|システム|サービス|向け|国内|海外|輸出|官公|民間|地域|米州|欧州|アジア|中国|日本|業界|工業会|協会|市場|統計")
_TOPIC = re.compile(r"(?:^|[、。\n])\s*([^、。\n]{1,40}?)(?:におきましては|においては|につきましては|については|に関しては|では|におきましても|につきましても|についても|でも)\s*(?=[、,\d受]|$)")
_SEG_START = re.compile(r"(?:セグメント|事業(?:の種類)?|部門|報告セグメント|事業部門|品目|分野|主要な?事業|区分|商品|製品|市場|業種)(?:の種類)?\s*(?:別|ごと|毎)の?[^。\n]{0,24}(?:次のとおり|次の通り|以下のとおり|以下の通り|業績|概況|状況|経営成績|概要|受注)|各(?:セグメント|事業|部門)[^。\n]{0,24}(?:次のとおり|次の通り|以下のとおり|以下の通り|とおりで)"
                        r"|(?:報告)?セグメントの(?:業績|経営成績|概況|状況|概要)[^。\n]{0,20}(?:次のとおり|次の通り|以下のとおり|以下の通り)")
_SEG_END = re.compile(r"^\s*(?:\(\d+\)|\d+[.、]|[①-⑳])?\s*(?:当.{0,14}の?)?(?:財政状態|連結財政|キャッシュ・?フロー|連結業績予想|業績予想|今後の見通|経営方針|受注(?:状況|の状況|実績))"
                      # 「製品別の販売状況につきましては…」 뒤에 「以上の結果、当中間会計期間の業績は、売上高67億54百万円…。なお、…受注高は」 로 회사 전체로 돌아온다(일본에어테크 6291)
                      r"|(?:以上|これら)の結果、?(?:当社グループの)?当(?:第\d四半期|中間|期|連結|事業)[^。、\n]{0,16}の(?:連結)?(?:業績|経営成績)は", re.M)
_REV_OF = re.compile(r"([^、。\n]{0,40}?)の?(?:外部顧客への)?(?:売上高|売上収益|完成工事高)(?:は|につきましては|については)")
_SEG_TAIL = re.compile(r"(?:事業|部門|セグメント|分野)(?:全体)?(?:における)?$")
_HEADING = re.compile(r"^[^。]{2,40}$")
_Q3 = re.compile(r"第\s*([2-4])\s*四半期\s*(?:連結)?会計期間(?!末)(?![^。、]{0,6}(?:累計))|第\s*4\s*四半期(?!連結累計|累計|連結会計期間末|会計期間末|末)|の?3[ヶかカケ]?月間?の")
# 「受注残94億円91億円△3億円」 — 금액이 말 없이 이어지면 글이 아니라 PDF 의 표 줄이다(기계 부문 표, 5715)
_ROWLIKE = re.compile(r"円\s*[△▲+\-]?\s*\d[\d,.]*\s*(?:兆|億|百万|千万|万|千)?\s*円")
_LINK = re.compile(r"[、。:;]|(?<!\d),|,(?!\d)|により|による|によって|ため、?|ことから|ことで|ほか|ものの|なかで?|中で|もとで?|下で|結果|において(?!は)|したが|しており|しましたが")
_SOLO = re.compile(r"個別|単体|単独")
_WHOLE = re.compile(r"当社グループ|グループ全体|連結(?:会計|累計|受注|業績|経営)|累計期間|会計期間|事業年度|会計年度|当期|以上の結果|この結果|その結果|これらの結果")


def _nfkc(t):
    import unicodedata
    # ①② 는 1·2 로 바뀌므로 먼저 지켜 둔다. 물결·틸드는 하나로
    t = re.sub(r"[①-⑳]", lambda m: "〔%d〕" % (ord(m.group(0)) - 0x245F), t)
    t = unicodedata.normalize("NFKC", t).replace("〜", "~")
    if "平成" in t or "令和" in t:                       # 「自平成29年4月1日」 — 2019년까지의 결산단신은 연호로 적은 곳이 많다
        t = re.sub(r"(平成|令和)\s*(元|\d{1,2})\s*年", lambda m: "%d年" % ((1988 if m.group(1) == "平成" else 2018) + (1 if m.group(2) == "元" else int(m.group(2)))), t)
    return re.sub(r"[〈《≪]", "<", re.sub(r"[〉》≫]", ">", t))


def yen(m):
    """YEN 짝 -> 엔. 단위가 하나도 없는 '円'(1,234円)은 None — 수주 금액이 아니다(주당 값·환율)."""
    g = m.groupdict()
    if not any(g.values()):
        return None
    f = lambda x: float(x.replace(",", "")) if x else 0.0            # noqa: E731
    return (f(g["cho"]) * 1e12 + f(g["oku"]) * 1e8 + (f(g["sen"]) * 10 + f(g["hya"])) * 1e6
            + f(g["hm"]) * 1e6 + f(g["man"]) * 1e4 + f(g["k"]) * 1e3)


_PARENT_S = r"当社(?:単体|個別)?の(?:業績|経営成績|個別)"


def _scope(text, a, ok=None):
    """낱말 자리 a 앞의 글로 '회사 전체인가'를 가른다 -> 'all' · 'solo' · 'seg'(그 낱말이 사업부 것) · 'unk' ·
    'ctx'(낱말은 멀쩡한데 둘레가 사업부 이야기 — 매출이 연결과 맞는 문장이면 orders_text 가 되살린다)."""
    st = max(text.rfind("。", 0, a), text.rfind("\n", 0, a)) + 1
    sent = text[st:a]
    # (1) 바로 앞에서 꾸미는 말 — 쉼표·이음말 뒤만
    att = _LINK.split(sent)[-1]
    if any(o in att for o in ok or ()):
        return "all"
    if any(o in ORD_PARENT for o in ok or ()) and re.search(r"当社(?!グループ)", att):
        return "solo"                                   # 가시마 — 「建設事業受注高は…。なお、当社の受注高は、開発事業等を含めて…」 의 뒤쪽은 모회사만이다
    solo = bool(_SOLO.search(att))
    rest = _ALL_SCOPE.sub("", _SOLO.sub("", att))
    rest = re.sub(r"\d{4}年|\d+月|\d+日|\d+|[~\[\]〔〕<>【】『』「」&/+=＊*…]|自|至|[が]$", "", rest).strip()
    if rest and _SEG_WORD.search(rest):
        return "seg"
    if len(rest) > 1:
        return "unk"
    # (2) 같은 문장이 다른 것으로 시작했다 — 「建設事業におきましては、受注高は…」「国内市場では、…受注高は…」
    tops = list(_TOPIC.finditer(sent))
    if tops and not re.search(r"合計|全体|当社グループ|国内・海外|国内外|連結受注|全社", att + text[a:a + 6]):
        m = tops[-1]
        x = _ALL_SCOPE.sub("", re.sub(r"売上高?|受注(?:残高|高|額)?|利益面?|損益面?|業績面|業容|需要|状況|市況|環境|工事高|前(?:年|期)[^、]{0,14}", "", m.group(1)))
        x = re.sub(r"\d{4}年|\d+月|\d+日|\d+|[~\[\]〔〕<>【】『』「」&/+=＊*…]|自|至|[がも]$", "", x).strip()
        # 이음말로 다시 회사 전체로 돌아온 문장(「…事業では減少したものの、全体では受注高は…」)은 살린다
        if len(x) > 1 and not re.search(r"全体|当社グループ|以上の結果|この結果|その結果|これらの結果", sent[m.end():]):
            return "seg" if _SEG_WORD.search(x) else "unk"
    # 연결 결산단신 안의 「当社の業績につきましては」 는 개별(모회사만)이다
    if "当社グループ" in text and re.search(_PARENT_S, sent):
        solo = True
    elif not solo and "当社グループ" in text and not re.search(r"連結(?!会計|累計)|グループ|全社", sent):
        # 그 뒤 문장도 모회사 것이다 — 「当社の業績につきましては、受注高は…318億円…。売上高は…。繰越高は、…合計で…252億3千3百万円」(사타건설 1826 — 연결 이월은 269억).
        # 연결 이야기로 돌아오거나 제목이 나오면 끝난다
        for ln in reversed(text[max(0, st - 900):st].rstrip("\n").split("\n")[-8:]):
            q_ = [x for x in ln.split("。") if x.strip()]
            if q_ and not re.search(r"円|\d{3}|%", ln) and _HEADING.match(ln.strip()):
                break
            hit = next((x for x in reversed(q_) if re.search(r"連結(?!会計|累計)|グループ|セグメント|" + _PARENT_S, x)), None)
            if hit:
                solo = bool(re.match(r"\s*(?:(?:また|なお|一方)、?)?" + _PARENT_S, hit)) and not re.search(r"グループ|セグメント", hit)
                break
    # (3) 가까운 제목 — 「(建設事業)」 「(個別業績)」. 제목은 마침표 없는 짧은 줄
    back = text[max(0, st - 900):st].rstrip("\n").split("\n")
    cap = False
    for ln in reversed(back[-14:]):
        t = ln.strip()
        if not t or not _HEADING.match(t) or re.search(r"円|\d{3}|%", t):
            continue
        if re.search(r"業績予想|将来予測|見通し", t):
            # 예상을 적는 절 — 이번 기간의 연결 수주라고 밝힌 문장만(후쿠다구미 「当中間期の業績は、連結受注高が852億円余…」)
            if not (re.search(r"当(?:第|中間|期|連結|事業|四半期)", sent) and "連結受注" in sent[-6:] + text[a:a + 4]):
                return "plan"
            break
        if _SOLO.search(t):
            solo = True
            break
        if re.search(r"連結業績|経営成績|業績全般|全般的?概況|業績の概況|連結経営|当社グループ|受注(?:状況|高・|の状況|実績)", t):
            break
        if re.search(r"別の?(?:売上高?|売上収益|構成比?|内訳|推移)\s*$", t):
            cap = True
            continue
        if re.search(r"事業|部門|セグメント|分野|関連", t) and not re.search(r"事業(?:環境|年度|展開|の状況|の経過)|事業等", t):
            return "ctx"
        break
    # 사업별 매출 표 아래의 글 — 「受注については、クラウドサービスは主に複数年契約の受注となっており、当期末時点で受注残高は10,850百万円」(4847)
    if cap and re.search(r"(?:事業|部門|サービス|分野|領域|製品|システム)[はがも]", sent):
        return "ctx"
    # 바로 앞 문장의 매출이 사업부 것이다 — 「総合建設コンサルタント事業の売上高は128億円…。なお、受注高は131億円」(ウエスコ 6091)
    m = None
    for m in _REV_OF.finditer(text, max(0, st - 420), st):
        pass
    if m and m.group(1) and _SEG_TAIL.search(m.group(1)) and not re.search(
            r"当社グループ|連結(?!会計|累計)|全体|合計|全社", att + m.group(1)):
        return "ctx"
    # 같은 문단의 앞 문장이 사업부 이야기다 — 「橋梁事業につきましては、…減少しました。このような中、当社グループの受注高は133億…」(요코가와브리지)
    # 「クラウドサービス事業については、…。また受注実績については、…受注高は3,461百万円」(인텔리전트웨이브). 「この結果」 부터는 회사 전체로 돌아올 수 있어 막지 않는다
    if not re.search(r"結果|全体|合計|全社|連結(?!会計|累計)", sent):
        para = text[text.rfind("\n", 0, st) + 1:st]
        for q_ in reversed([x for x in para.split("。") if x][-4:]):
            if re.search(r"以上の結果|これらの結果|全体|当社グループの(?:連結)?業績|連結業績", q_):
                break
            if re.match(r"\s*(?:(?:また|なお|一方|次に|まず|さらに)、?)?[^、。]{2,30}?(?:事業|部門|サービス|分野|セグメント)(?:全体)?(?:につい|につきま|におい|におきま|に関し|では)", q_):
                return "ctx"
    # (4) 「セグメントごとの業績は次のとおり」 뒤 — 재무상태·수주 상황 제목이 나오기 전까지
    heads = [m.start() for m in _SEG_START.finditer(text, 0, a)]
    if heads:
        ends = [m.start() for m in _SEG_END.finditer(text, heads[-1], a)]
        if not ends and not re.search(r"当社グループ|連結|全体の|全社の", att):
            return "ctx"
    return "solo" if solo else "all"


def _amount(text, a, b):
    """text[a:b] 에서 '값' 금액 하나와 전년 금액 -> (값, 전년|None) 또는 None."""
    val = prior = None
    pos, part = a, False
    while True:
        m = YEN.search(text, pos, b)
        if not m:
            break
        pos = m.end()
        v = yen(m)
        if v is None:
            continue
        pre, post = text[a:m.start()], text[m.end():m.end() + 60]
        near = re.split(r"[、。]", pre)[-1]
        # 괄호 안 「(前年同期は1兆4,768億円)」
        lp, rp = pre.rfind("("), pre.rfind(")")
        if lp > rp:
            inner = pre[lp + 1:]
            if re.search(r"^\s*(?:前(?:年|期|連結|事業|中間)|対前)[^0-9]{0,24}(?:は|実績|の受注高|、|:)?\s*$", inner) \
                    and not re.search(r"比|増|減|末", inner) and re.match(r"^\s*\)", post) and val is not None and prior is None:
                prior = v
            continue
        if val is not None:
            continue
        if part:                                        # 「建築工事1,201億円、土木工事398億円の合計1,599億円」
            if (re.search(r"合計|総額|全体", near) or re.search(r"(?:合計|総額|全体|全社)(?:で|として|の受注(?:高|額))?は?、\s*$", pre)) and not _CMP_POST.match(post):
                val = v
            # 「受注高は、地盤改良工事が9,439百万円…と好調に推移したことに加え、法面工事が…10,905百万円を確保したことにより、22,145百万円となり」(닛토쿠건설)
            elif re.search(r"(?:により|結果|ことで|ため|ことから|となり)、?\s*(?:前(?:年|期|連結)[^、。]{0,24})?$", pre) and re.match(r"^余?\s*(?:\([^()]{0,40}\))?\s*と(?:なり|な)", post):
                val = v
            continue
        if _planned(near) or _PLAN_POST.match(post) or _MOD_POST.match(post):
            continue
        if _CMP_POST.match(post) or (_CMP_POST2.match(post) and _CMP_PRE.search(pre[-34:])):
            continue
        if _PRIOR_POST.match(post):
            if prior is None and (re.search(r"前(?:年|期|連結|事業|中間)[^、。]{0,20}(?:の|は)\s*$", near)
                                  or re.match(r"^余?\s*を受注した(?:前|昨)", post)):
                prior = v
            continue
        if re.search(r"(?:内訳|うち|内)[はの、]?[^、。]{0,14}$", near):
            return None
        # 값 바로 앞이 부분 이름이면(「国内は100億円、海外は…」·「建築工事1,201億円」) 회사 전체가 아니다 — 뒤에 「合計」 가 있으면 그 값
        m2 = re.search(r"([^、。]{1,16}?)(?:では|向けが|向けは|で|は|が|:)?\s*$", near)
        w = m2.group(1) if m2 else ""
        if w and (_SEG_WORD.search(w[-8:]) or re.search(r"[^\s大口模規型]工事$", w)) and re.search(r"(?:事業|部門|分野|工事|関連|製品|装置|機器|サービス|システム|向け|国内|海外|土木|建築|官公庁|民間|米州|欧州|アジア|中国|日本)(?:では|が|は|で|:)?\s*$", near) \
                and not re.search(r"受注|当社|連結|全体|合計", w):
            part = True
            continue
        val = v
    return None if val is None else (val, prior)


def _join(text):
    """줄바꿈이 문장 가운데 든 것(PDF)을 잇는다 — 앞줄이 마침표·괄호로 안 끝나고 길면 이어진 문장이다."""
    buf = []
    # 「受注高は8 ,457百万円」 — 숫자 가운데 빈칸이 들면 457백만 엔으로 읽힌다(6229 2026-02)
    text = re.sub(r"(?<=\d)[ \t]+(?=,\d{3}(?!\d))|(?<=\d,)[ \t]+(?=\d{3}(?:,\d{3})*\s*(?:百万|千|万|億|円))", "", _nfkc(text))
    text = re.sub(r"(?<=\d千)百(?=万)", "1百", text)      # 「91億1千百万円」(오리지널설계 4642)
    for ln in (x.strip() for x in text.split("\n")):
        # 표 줄(숫자가 셋 이상)은 글이 아니다 — 다음 제목 「<新造船事業>」 까지 한 줄로 붙었다(나무라조선)
        if buf and ln and re.search(r"\d\D{0,3}\)$", buf[-1]) and re.match(r"とな(?:り|った|って)(?![^、。]{0,3}の)", ln):
            buf[-1] += ln                               # 「…建築関連134億9千万円(前期比55.7%増)⏎となり、合計で…269億1千3百万円」(사타건설 1826)
        elif buf and len(buf[-1]) >= 34 and ln and not re.search(r"[。)]$|であります$|ました$", buf[-1]) \
                and (not re.match(r"^[(<【〔\[■●・]", ln) or re.match(r"^\(\s*[△▲\-]?\d[\d.,]*\s*%", ln)) and len(re.findall(r"(?<![\d,.])[△▲-]?[\d,.]+%?(?=\s|$)", buf[-1])) < 3:
            buf[-1] += ln
        elif ln:
            buf.append(ln)
    return "\n".join(buf)


def _same_rev(t, rev, start=False):
    """글 t 에 적힌 매출이 이번 누계 연결 매출 rev 와 **적힌 자릿수까지** 같은가. start: 「売上高…」 로 시작하는 문장이라 금액이 조금 떨어져도 된다."""
    for m in YEN.finditer(t):
        v = yen(m)
        if not v:
            continue
        g = m.groupdict()
        u = 1.5e6 if g["k"] or g["man"] or g["hm"] or g["sen"] else 1e8 / 10 ** len((g["oku"] or "").partition(".")[2])
        if abs(v - rev) > u * 1.01 or u * 200 > rev:
            continue
        w = [x for x in re.finditer(r"(売上高|売上収益|完成工事高|営業収益|売上)|受注|利益|損失|資産|生産", t[:m.start()])]
        if w and w[-1].group(1) and len(t[w[-1].end():m.start()]) <= (100 if start else 12):
            return True
    return False


def orders_text(text, ok=None, solo=False, rev=None):
    """본문 글 -> [{"kind": "受注高"|"受注残高", "v": 엔, "prev": 엔|None, "q": 석달치인가, "src": 문장}]. 회사 전체 것만.
    ok: 그 회사가 회사 전체를 부르는 말들(ORD_OK). solo=True 면 「当社単体における総受注高は…」 같은 개별(모회사만) 문장도
    "solo": True 를 달아 함께 준다(연결과 섞지 않는다).
    rev = 이번 누계 연결 매출. 부문 이야기 뒤에 붙은 「その結果、…受注高は95億93百万円、売上高は95億55百万円」 은 둘레만 보면 부문이지만,
    **그 문장(또는 바로 뒤의 「売上高は…」 문장)의 매출이 연결 매출과 자릿수까지 같으면** 회사 전체다."""
    t = _join(text)
    out, seg_at, all_at = [], -1, -1                    # seg_at: 이 문장에서 사업부 수주를 만났다(뒤의 受注残高 도 사업부 것) · all_at: 회사 전체 수주를 읽은 문장
    proof = solo_at = -1                                # 매출로 회사 전체임이 드러난 문장의 끝 · 개별(모회사만) 수주를 만난 문장
    for w in ORD_WORD.finditer(t):
        kind = "受注残高" if w.group("ob") else "受注高"
        tail = t[w.end():w.end() + 8]
        if re.match(r"\s*(?:及び|および|並びに|ならびに|と|、|・|/)\s*(?:売上|受注|完成)", tail):
            continue                                    # 「受注高及び売上高は…」 — 어느 값인지 모른다
        rest_ = t[w.end():w.end() + 90]
        if not _TAIL_OK.match(rest_):
            continue
        # 「期首手持ち受注高は67,437百万円、受注高は49,919百万円」 — 앞의 것은 기초 잔고다(不動テトラ 1813)
        if kind == "受注高" and re.search(r"(?:手持ち?|繰越)\s*$", t[max(0, w.start() - 6):w.start()]):
            continue
        st = max(t.rfind("。", 0, w.start()), t.rfind("\n", 0, w.start())) + 1
        # 다음 낱말이나 문장 끝까지
        end = t.find("。", w.end())
        end = len(t) if end < 0 else end
        nl = t.find("\n", w.end())
        if 0 <= nl < end and any(yen(m) is not None for m in YEN.finditer(t, w.end(), nl)):
            end = nl
        cut = end
        named = any(re.search(re.escape(o) + r"(?:の|における)?\s*$", t[st:w.start()]) for o in ok or ())    # 회사 전체를 부르는 말 바로 뒤 — 문장 끝까지가 이 낱말의 것
        for sm in () if named else ORD_STOP.finditer(t, w.end(), end):
            # 「…受注高は、専業土木分野の受注高が増加したことにより、598億…」(라이트공업) 「第1四半期の受注高は減少しましたが、…前年同期比8.9%増の38,887百万円」(쇼본드) — 금액 없는 까닭의 절은 넘는다
            # 「受注残高は売上高が受注高を若干上回ったことにより、前期末から714百万円減少、…の73,608百万円」(쇼본드)
            cl = t[sm.start():end].split("、")[0]
            if re.match(r"(?:受注|売上|完成工事)(?:高|額)?が(?:受注|売上|完成工事)(?:高|額)?を(?:若干|大幅に|大きく|やや)?[上下]回った(?:こと|結果|ため)", cl):
                continue
            if sm.group(0).startswith("受注"):
                if not re.search(r"\d", cl) and re.search(r"(?:により|によって|ため|ことから|影響で|ましたが|したが|ものの|た結果)$", cl):
                    continue
            # 원인을 적은 긴 절에 「大型工事の受注により」 가 들 수 있다 — 금액이 나오기 전의 그런 낱말은 막지 않는다
            if any(yen(m) is not None and not _MOD_POST.match(t[m.end():m.end() + 40]) for m in YEN.finditer(t, w.end(), sm.start())) or re.match(
                    r"(?:売上高|売上収益|完成工事高|営業利益|経常利益|受注残高?|受注高|受注額|受注金額)(?:は|が|、|につき|\s|\d)",
                    t[sm.start():sm.start() + 14]):
                cut = sm.start()
                break
        got = _amount(t, w.end(), min(cut, w.end() + 260))
        if not got or _ROWLIKE.search(t[w.start():w.end() + 80]):
            continue
        sc = _scope(t, w.start(), ok)
        fin = t.find("。", w.end())
        fin = len(t) if fin < 0 else fin
        att = _LINK.split(t[st:w.start()])[-1]
        if sc == "ctx" and all_at == st and not _ALL_SCOPE.sub("", att).strip():
            sc = "all"                                  # 「当中間連結会計期間における受注高は21,042百万円、受注残高は13,631百万円」 의 뒤쪽
        elif rev and (sc in ("ctx", "unk") or sc == "seg" and re.search(r"全体|全社", att)):
            nx = t[fin + 1:fin + 141].split("。")[0].strip() if t[fin:fin + 1] == "。" else ""
            if _same_rev(t[st:fin], rev) or re.match(r"(?:また、|なお、|一方、)?(?:売上高|売上収益|完成工事高)", nx) and _same_rev(nx, rev, True) \
                    or sc == "ctx" and kind == "受注残高" and proof == st and re.match(r"\s*(?:また|なお|当|一方|期末|この結果|その結果)", t[st:w.start()]):
                sc, proof = "all", fin + 1
        if sc == "all" and solo_at == st and not re.search(r"連結(?!会計|累計)|グループ", att):
            sc = "solo"                                 # 「当社個別ベースでの受注高は90億円、…当第2四半期末の受注残高は113億円」(닛토쿠 6145)
        if sc not in ("all", "solo"):
            seg_at = st
        elif sc == "all":
            all_at = st
        else:
            solo_at = st
        if sc not in (("all", "solo") if solo else ("all",)) or (seg_at == st and not any(o in t[st:w.start()] for o in ok or ())):
            if sc == "solo":
                seg_at = st
            continue
        before = t[st:w.start()]
        # 「売上高は、受注高は増加したものの、…71,203百万円」 — 바깥 주어(매출)의 금액이다. 수주 바로 뒤에 숫자가 오면 수주 것이다
        m = _OUTER.search(before)
        if m and not any(yen(x) is not None for x in YEN.finditer(m.group(0))) and not re.match(r"\s*[はが:]?\s*、?\s*約?\s*\d", rest_):
            continue
        if re.search(r"(?:前(?:連結会計|事業)?年度末|前期末|期首)(?:の|における)\s*$", before) or _planned(before[-40:]):
            continue
        # 「通期の連結業績は、受注高１兆8,500億円（前回発表値と同じ）、売上高…となる見通しです」(오바야시구미)
        after = t[w.end():fin]
        # 통기 결산단신의 「第2四半期の受注高が減少しましたが、同四半期末の個別受注残高は175億円で」(닛토쿠 6145) — 지나간 분기의 잔고다. 「当第2四半期…同四半期末」 은 이번 것
        m = kind == "受注残高" and re.search(r"(当?)第\s*[1-4]\s*四半期[^。]*?同四半期末[^、。]{0,10}$", before)
        if m and not m.group(1):
            continue
        if re.search(r"通期|次期|来期|翌期|次年度|来年度|翌年度", re.sub(r"(?:次期|翌期)繰越", "", before)) and \
                re.search(r"見通|見込|予想|計画|予定|目指|目標", after):
            continue
        # 「第73期（2027年３月期）の連結業績につきましては、受注高は7,700億円…を見込んでおります」(다이단 1951) — 끝말이 예상이면 예상이다
        if re.search(r"(?:見込(?:み|んで)|予想(?:して)?|見通し(?:て)?|計画(?:して)?|予定(?:して)?|目指して|目標として)(?:おり|い)?(?:ます|であります|です|としております|となっております)?\s*$", t[w.end():end]) \
                and not re.search(r"(?:となりました|なりました|ました|であり|となり|(?:増加|減少)し)、", after):
            continue
        q = amb = False
        if kind == "受注高":
            m = None
            for m in _Q3.finditer(t, max(0, w.start() - 160), w.start()):
                pass
            if m and not re.search(r"累計期間|中間(?:連結)?会計期間|事業年度|連結会計年度", t[m.end():w.start()]):
                q = True
            # 「第3四半期（2025年10月～12月期）における受注高は196億20百万円（前四半期比…」 · 「四半期連結受注高が205億57百万円」 — 석 달치(TOWA)
            m = None
            for m in re.finditer(r"第\s*([2-4])\s*四半期(?!\s*(?:連結|四半期)*\s*(?:累計|会計|末|時点|まで))", before):
                pass
            if m and not re.search(r"累計", before[m.end():]):
                gap = before[m.end():]
                if re.search(r"\(\s*(?:20\d\d\s*年)?\s*(?:4\s*月?\s*[~\-]\s*6|7\s*月?\s*[~\-]\s*9|10\s*月?\s*[~\-]\s*12|1\s*月?\s*[~\-]\s*3|[3-9]\s*月\s*[~\-]\s*[5-9]|[89]\s*月\s*[~\-]\s*1[01])\s*月", gap) \
                        or re.search(r"四半期(?:連結)?\s*$", gap) or re.match(r"[^。]{0,40}?円\s*\((?:直?前四半期|前第\s*\d\s*四半期)比", rest_):
                    q = True
                elif re.match(r"\s*(?:連結会計期間)?(?:の|における|に)?\s*$", gap):
                    amb = True                          # 「当第3四半期の受注高は」 — 누계인지 석 달치인지 말이 없다
            if re.search(r"四半期ベースの?\s*(?:連結)?\s*$|四半期ごとの\s*$", before):
                q = True
            if (q or amb) and rev and t[fin:fin + 1] == "。":
                # 말은 「当第3四半期連結会計期間」 인데 바로 뒤 문장의 매출이 누계다 — 수주도 누계다(NJS 2325 「連結受注高は13,727百万円…となりました。連結売上高は12,370百万円」)
                nx = t[fin + 1:fin + 141].split("。")[0].strip()
                if re.match(r"(?:また、|なお、|一方、)?(?:連結)?(?:売上高|売上収益|完成工事高)", nx) and _same_rev(nx, rev, True):
                    q = amb = False
        out.append({"kind": kind, "v": got[0], "prev": got[1], "q": q, "sure": bool(named or _WHOLE.search(before)),
                    "src": t[st:end].strip()[:220], **({"solo": True} if sc == "solo" else {}), **({"amb": True} if amb else {})})
    # 연결이 먼저, 「以上の結果·全体·合計」 처럼 묶어 말한 문장이 그다음, 회사 전체라는 말이 있는 것, 나머지는 먼저 나온 것
    out.sort(key=lambda r: (bool(r.get("solo")), not re.search(r"以上の結果|これらの結果|グループ全体|全体では|全社|連結受注", r["src"]), not r["sure"]))
    return out


_REV_AMT = re.compile(r"(?:売上高|売上収益|完成工事高|営業収益|売上)(?:は|が|も|につきましては|については)?\s*、?\s*(?:約\s*)?(?=\d)")


def says_rev(src, revs):
    """그 문장에 적힌 매출이 revs(요약의 연결 누계들) 가운데 하나인가(1.1% 안) -> True · False · None(매출 금액이 없다).

    **매출이 다르면 그 문장의 수주도 회사 전체가 아니다** — 「【コアビジネス】 …売上高は74億11百万円…受注高は83億78百万円」
    (8023), 부문 두 개를 나란히 적은 6229. 207개사 4,392문장에서 맞음 1,498 · 어긋남 16, 어긋난 16은 모두 사업부 문장이었다(12/24)."""
    got = None
    for w in _REV_AMT.finditer(src):
        m = YEN.match(src, w.end())
        v = yen(m) if m else None
        if not v:
            continue
        if any(q and abs(v - q) <= 0.011 * q for q in revs):
            return True
        got = False
    return got


_BLOCK = re.compile(r"</(?:p|div|li|h\d|tr|table|td|th)\s*>|<br\s*/?>", re.I)


def text_of(blob):
    """zip 첨부 htm 의 **글만** — 문단마다 한 줄. 표는 뺀다(표는 orders_tbl 이 읽는다). 문단을 표 칸에 넣어 둔 문서가 있어
    마침표가 든 긴 칸은 글로 본다. 소스의 줄바꿈은 뜻이 없다(편집기가 칸 너비로 자른 것)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        return ""
    out, seen = [], set()
    for n in z.namelist():
        if not n.lower().endswith(".htm") or "Summary" in n:
            continue
        try:
            txt = z.read(n).decode("utf-8", "replace")
        except (KeyError, OSError):
            continue
        txt = re.sub(r"<(style|script|title)\b.*?</\1\s*>", "", re.sub(r"[\r\n]+", "", txt), flags=re.S | re.I)
        parts, pos = [], 0
        for st, en in innermost(txt):
            parts.append(txt[pos:st])
            cells = [clean(m.group(3)) for m in CELL.finditer(txt[st:en])]
            parts += ["<br>" + c.replace("<", "＜") + "<br>" for c in cells if len(c) > 60 and "。" in c]
            pos = en
        parts.append(txt[pos:])
        for ln in _BLOCK.sub("\n", "".join(parts)).split("\n"):
            ln = clean(ln)
            if len(ln) > 1 and (len(ln) < 40 or ln not in seen):      # 긴 문단이 두 번 실린 문서(요약 장·본문)
                seen.add(ln)
                out.append(ln)
    return "\n".join(out)


_TOC = re.compile(r"(?:受\s*注|手持工事|繰越工事)[^。]{0,40}?[.．・]{3,}")


def toc_only(tb, txt):
    """차례에는 「受注及び販売の状況（連結） …… 13」 이 있는데 본문 HTML 에서 그 표를 못 찾았나 — 그런 공시는 PDF 를 열어 본다."""
    if not any(_TOC.search(_nfkc(s)) for s in [" ".join(r) for _b, rows in tb for r in rows] + txt.split("\n")):
        return False
    return not any(ORD_ANY.search(_nfkc(b[-120:] + " " + " ".join(" ".join(r) for r in rows[:4])))
                   and sum(num(c) is not None and "," in c for r in rows for c in r) >= 3 for b, rows in tb)


def pdf_lines(pdf):
    """PDF -> poppler 줄(칸마다 왼쪽·오른쪽 자리, 쪽 사이에 None). poppler 가 없거나 깨진 PDF 면 []."""
    import pdftext
    try:
        return pdftext.poppler_cells(pdf, 90, box=True)
    except Exception:                                   # noqa: BLE001
        return []


def pdf_src(pdf, lines=None):
    """결산단신 PDF -> (수주 표들, 글). 본문이 PDF 에만 있던 해(2019~2022년쯤 zip 에는 재무제표 장만 있다)용.

    글자 자리를 poppler(pdftotext -bbox-layout)로 받는다 — 우리 해석기는 유니코드 표가 없는 글꼴(오쿠마 2021 — MS-Mincho)에서
    빈 글을 준다. poppler 가 없으면 우리 해석기로 글만 읽는다.
    **표는 숫자 칸의 가로 범위가 겹치는 것끼리 한 열로 묶어** HTML 표와 같은 격자로 만든다 — 빈 칸이 있어도 자리가 안 밀린다.
    머리글은 그 아래 놓인 열에 붙이고, 칸 수가 딱 나눠지면(前期·当期 두 칸에 숫자 네 열) 고르게 나눈다.
    lines = 이미 꺼낸 poppler 줄(지역도 같은 줄을 쓴다 — pdf_lines)."""
    import pdftext
    lines = pdf_lines(pdf) if lines is None else lines
    if not any(lines):
        try:
            return [], "\n".join("".join(t for _x, t in sorted(c)) for c in pdftext.extract_cells(pdf, max_pages=20) if c)
        except Exception:                               # noqa: BLE001
            return [], ""
    return pdf_tables2(lines)


def _brackets(c):
    """「49,622 | ( | 50.4 | %)」 처럼 괄호가 따로 떨어진 비율을 한 칸 「(50.4%)」 으로."""
    out, i = [], 0
    while i < len(c):
        if c[i][2].strip() in ("(", "（"):
            for n in (2, 3):
                t = "".join(x[2].strip() for x in c[i:i + n])
                if i + n <= len(c) and re.fullmatch(r"[(（][△▲\-－]?[\d.,]+[%％]?[)）]", t):
                    out.append((c[i][0], c[i + n - 1][1], t))
                    i += n
                    break
            else:
                out.append(c[i])
                i += 1
            continue
        out.append(c[i])
        i += 1
    return out


_WORDS = re.compile(r"(?:[①-⑳]|[(（]?[\d１-９]{1,2}[)）.．、])?(?:受注(?:工事)?(?:残)?高|受注残|売上(?:工事)?高|売上収益|生産高|完成工事高|(?:次期|期末|翌期|前期|期首)?(?:繰越|手持)(?:工事)?高|"
                    r"契約高|合計|小計|総計|区分|品目|項目|部門|種別|摘要|前期|当期|前年|本年|金額|構成比|比較増減|増減額?|増減率|連結|個別|民間|官公庁|官庁|土木|建築|国内|海外|計)")
_UNITC = re.compile(r"[(（](?:百万円|千円|億円|円|[%％])[)）]$")


def _joinwords(c):
    """벌려 적은 머리글 「受 | 注 | 残 | 高」 을 한 칸으로. 낱낱이 두 글자 이하이고 붙여서 아는 낱말이 될 때만(레이저텍 6920 · 도다건설 1860 「①受 | 注 | 高」)."""
    out, i = [], 0
    while i < len(c):
        for j in range(min(len(c), i + 7), i + 1, -1):
            raw = [x[2].strip() for x in c[i:j]]
            w = raw[:-1] + [_UNITC.sub("", raw[-1])]        # 「合 | 計（百万円）」(후쿠다구미 1899)
            if all(0 < len(x) <= 2 or k == 0 and len(x) <= 4 for k, x in enumerate(w)) and sum(len(x) == 1 for x in w) >= len(w) - 1 \
                    and max(c[k + 1][0] - c[k][1] for k in range(i, j - 1)) <= 130 and _WORDS.fullmatch("".join(w)):
                out.append((c[i][0], c[j - 1][1], "".join(raw)))
                i = j
                break
        else:
            out.append(c[i])
            i += 1
    return out


_HEADLN = re.compile(r"\s*(?:[①-⑳]|[(（]\s*[\d１-９]{1,2}\s*[)）]|[\d１-９]{1,2}\s*[.．、](?!\s*\d)|[\[［【〔〈<＜(（]\s*(?:個別|連結|単体))")


_BARE = " 줄만 모은 표 受注高"


def pdf_tables2(lines):
    """[[(왼쪽, 오른쪽, 글자)…] | None(쪽 바뀜)] -> (수주 표들, 글). pdf_src 의 뒷부분."""
    isn = lambda t: num(t.strip("()（）")) is not None or re.fullmatch(r"[－\-―ー‐—]+", t.strip()) is not None          # noqa: E731
    share = re.compile(r"^([△▲\-－]?\s*\d[\d,，]*)\s*[(（]\s*[△▲\-－+＋]?\s*[\d.]+\s*[%％]?\s*[)）]$")    # 「596,936( 100 )」 「38,290（△10.1％）」 — 금액에 붙은 비율을 뗀다
    # 「215,528( | 100.0)」 — 괄호가 앞 칸에 붙어 나온 것(도아건설 2016)
    par = lambda t: re.sub(r"^\s*(\d[\d.]*\s*[%％]?)\s*[)）]\s*$", r"(\1)", re.sub(r"^\s*([△▲\-－]?\s*\d[\d,，.]*)\s*[(（]\s*$", r"\1", t))          # noqa: E731
    lines = [c and [(a, b, t.replace("Δ", "△").replace("∆", "△")) for a, b, t in c] for c in lines]                  # 「△13,915」 을 그리스 글자로 적은 곳(야하기건설 1870)
    lines = [c and [y for a, b, t in _brackets(c) for y in _nums_apart(a, b, (share.match(t.strip()) or [t, par(t)])[1])] for c in lines]
    text = "\n".join((" " if sum(isn(t) for _a, _b, t in c) >= 3 else "").join(t for _a, _b, t in c) for c in lines if c)
    lines = [c and _joinwords(c) for c in lines]
    out, i, prev_end, used = [], 0, 0, set()
    carry = None                                        # 「②受注状況 / 前第１四半期連結累計期間（…）」 표의 제목 — 바로 뒤의 「当第１四半期連結累計期間（…）」 표에 물려준다(호덴세이미쓰 6469)
    ptop = lambda t, w: re.match(r"\s*%s[^。、()（）]{0,14}(?:会計期間|累計期間|会計年度|事業年度)\s*[（(]" % w, t)          # noqa: E731
    # 글이 줄 끝에서 잘린 것 — 「は、受注高は、前第１四半期において阪神高速道路株式会社から受注した大型工事を含め四半期ベースでは過去最高」
    prose = lambda t: bool(re.search(r"ました|ます|により|ため[、に]|ことから|こととなり|となり|しており|受注高は、|受注残高は、", t)) or len(t) > 38 and "、" in t and not re.search(r"[)）]$", t)          # noqa: E731
    while i < len(lines):
        c = lines[i]
        ttl = "".join(t for _a, _b, t in c) if c else ""
        nn = sum(isn(t) for _a, _b, t in c or [])
        pair = bool(c and carry and i - prev_end <= 4 and nn < 2 and len(ttl) <= 60 and ptop(ttl, "当"))
        if pair:
            pass
        elif not c or len(ttl) > 60 or nn >= 2 or not ORD_ANY.search(ttl) or "。" in ttl or re.search(r"[.…・]{4}", ttl) or prose(ttl):
            i += 1
            continue
        # 제목 줄부터 아래로: 표가 끝나는 자리(다음 절 제목 · 긴 글 · 쪽 바뀜)까지
        body, at_, seen, gap = [], [], 0, 0
        j = i
        if len(c) >= 3 and sum(bool(_HMET.search(_nfkc(t))) for _a, _b, t in c) >= 2:
            # 「2022年３月期第３四半期 | 2023年３月期第３四半期 / 事業・工種別 | 比較増減 | 増減率 / 受注高（百万円） | 構成比 | 受注高（百万円） | 構成比」 —
            # 수주라는 말이 처음 나오는 줄이 칸 이름 줄이다. 그 위의 기간 줄을 두고 오면 어느 칸이 이번인지 모른다(라이트공업 1926)
            up = []
            while len(up) < 3 and i - len(up) - 1 >= prev_end:
                d = lines[i - len(up) - 1]
                tx = "".join(t for _a, _b, t in d) if d else ""
                if not d or len(d) < 2 or len(tx) > 60 or "。" in tx or prose(tx) or any(num(t) is not None and "," in t for _a, _b, t in d):
                    break
                up.insert(0, d)
            if up and any(re.search(r"20\d\d年|四半期|会計年度|[前当]\s*期", _nfkc(t)) for d in up for _a, _b, t in d):
                body, at_ = list(up), list(range(i - len(up), i))
        while j < len(lines) and len(body) < 60:
            d = lines[j]
            if d is None:
                break
            tx = "".join(t for _a, _b, t in d)
            if re.fullmatch(r"[－\-―ー‐–\s]*(?:\d{1,3})?[－\-―ー‐–\s]*", tx) and j > i:
                j += 1                                  # 쪽 번호 — 두면 제 열을 만들어 머리글이 그리로 간다(고요건설 2020)
                continue
            k = sum(isn(t) for _a, _b, t in d)
            if not seen and j > i and (prose(tx) or "。" in tx) and not tx.lstrip().startswith(("（注", "(注", "※")):
                if len(ttl) > 26 and not re.match(r"\s*(?:[①-⑳]|[(（]?\s*[\d１-９]+\s*[)）.．])", ttl) or j > i + 5:
                    break                               # 제목이 아니라 글 속의 짧은 줄이었다
                j += 1                                  # 제목 아래의 머리말(「…受注実績を事業区分別に示すと、以下のとおりであります。」)
                continue
            if seen and k == 0 and (re.match(r"^\s*(?:[①-⑳]|[(（]\s*[\d１-９]+\s*[)）]|[\d１-９]+\s*[.．])", tx) or "。" in tx or len(tx) > 70):
                break
            if seen and re.fullmatch(r"\s*[(（]\s*注\s*[\d１-９]*\s*[)）]\s*[\d１-９、,]*\s*", tx):
                j += 1                                  # 줄 이름에서 떨어져 나온 주석표 「(注)２」 — 표가 끝난 것이 아니다(센바 6540: 그 아래 合計 줄을 잃었다)
                continue
            if seen and re.fullmatch(r"\s*[(（]\s*注\s*[\d１-９]*\s*[)）]\s*[(（]\s*\d[\d,，]*\s*[)）]\s*", tx):
                j += 1                                  # 칸 위에 얹은 「（注）(29,585)」 — 빼기 전 금액이다(1870)
                continue
            if seen and re.match(r"\s*(?:[(（]\s*注|注\s*[)）\d１-９:：])", tx) and not any(num(t) is not None and "," in t for _a, _b, t in d):
                break
            if k and any(num(t) is not None and "," in t for _a, _b, t in d):
                seen += 1
            gap = 0 if k else gap + 1
            if seen and gap > 6:
                break
            body.append(d)
            at_.append(j)
            j += 1
        # 끝에 붙은 숫자 없는 줄(「◆個別の受注高、売上高及び次期繰越高」 「①受注高」)은 다음 표의 제목이다 — 돌려놓는다(후쿠다구미 1899: 개별 표를 연결로 읽었다)
        while seen and len(body) > 1 and not any(isn(t) and re.search(r"\d", t) for _a, _b, t in body[-1]):
            body.pop()
            at_.pop()
            j = at_[-1] + 1
        if seen >= 1:
            g = _grid(body, isn)
            caps = []
            # 표 위에 얹힌 제목 줄(「受注、販売及び繰越高の状況」 「（１）受注高」)은 칸 이름이 아니다 — 앞글로 옮긴다
            def floats():
                """두 줄로 적은 칸 이름의 윗줄만 떠올랐다 — 「 | | | 受注残高 | 」 다음 줄이 「受注高（百万円） | 前年同期比（％） | | 前年同期比（％）」, 그다음이 「（百万円）」
                (로체 6323 · 오카모토공작기계 6125 · 라이트공업 1926: 잔고 칸의 이름을 표 제목으로 알고 버렸다)."""
                x = [k for k, c in enumerate(g[0]) if c.strip()]
                return len(x) == 1 and x[0] >= 3 and _metric(g[0][x[0]]) in ("oh", "ob", "rv") \
                    and any(k != x[0] and k >= 3 and _HMET.search(_nfkc(c)) for r in g[1:4] if not any(num(c) is not None and "," in c for c in r) for k, c in enumerate(r)) \
                    and not any(_HMET.search(_nfkc(r[x[0]])) for r in g[1:4])
            while g and len(g) > 2 and not floats() and sum(bool(c.strip()) and not re.match(r"\s*(?:[(（]\s*単位|(?:[①-⑳]|[(（]?\s*[\d１-９]{1,2}\s*[)）.．]|(?:[①-⑳]|[(（]?\s*[\d１-９]{1,2}\s*[)）.．])?\s*[\[［【〔(（<＜]\s*(?:個別|連結|単体)\s*[\]］】〕)）>＞])\s*$)", c) for c in g[0]) <= 1 \
                    and (not re.search(r"\d{4}年|四半期|会計期間|会計年度|年度|累計|自.{0,12}至", "".join(g[0]))
                         or re.search(r"受注.{0,30}(?:状況|概況|明細|内訳|推移|高実績)\s*(?:[(（]\s*単位.*)?$", "".join(g[0])) and ORD_ANY.search("".join(g[0]))):
                caps.append(" ".join(c for c in g.pop(0) if c.strip()))
            while g and len(g) > 2 and re.search(r"(?:における|の)(?:生産|受注|販売|仕入).{0,40}(?:示す|示せ|とおり|通り)|における(?:生産|受注|販売|仕入)(?:実績|状況|高)[をは]", "".join(g[0])) and not any(num(c) is not None and "," in c for c in g[0]):
                caps.append("".join(g.pop(0)))
            if g:
                before = " ".join("".join(t for _a, _b, t in x) for x in lines[max(prev_end, i - 6):i] if x and not ("。" in "".join(t for _a, _b, t in x) and len(x) > 8))
                heads = ["".join(t for _a, _b, t in x) for x in lines[prev_end:max(prev_end, i - 6)] if x and len(x) <= 4]
                heads = [h for h in heads if len(h) <= 40 and _HEADLN.match(h) and not re.search(r"。|[.…・]{4}|\d,\d{3}", h)]
                out.append((" ".join(heads)[-300:] + " " + (before + " " + " ".join(caps) + (" " + carry if pair else ""))[-220:], g))
                carry = ttl if not pair and i + 1 < len(lines) and lines[i + 1] and ptop("".join(t for _a, _b, t in lines[i + 1]), "前") else None
                used.update(range(i, j))
                prev_end = j
                i = j
                continue
        i += 1
    # 제목 없이 줄 이름이 곧 종류인 표 — 「受注高 | 100,901 | 103,236 | 2,334 | 2.3％」 「売上高 | 91,845 | 80,864 | …」(산키공업 1961). 앞의 두 금액만 담는다.
    # 어느 칸이 이번 기간인지는 orders_tbl 이 매출 줄로 가린다 — 이번·전년 누계 연결 매출과 안 맞으면 안 쓴다
    def mrow(k):
        c = lines[k] if 0 <= k < len(lines) and k not in used else None
        kd = _metric(c[0][2]) if c and not isn(c[0][2]) else None
        v = [(b, t) for _a, b, t in (c or [])[1:] if num(t) is not None and "," in t][:2]
        return (kd, v, c[0][2]) if kd in ("oh", "ob", "rv") and len(v) == 2 and sum(not isn(t) for _a, _b, t in c) <= 2 else None
    k = 0
    while k < len(lines):
        m = mrow(k)
        if not m or m[0] == "rv":
            k += 1
            continue
        near_ = []
        for step in (-1, 1):
            q = k + step
            while abs(q - k) <= 8 and 0 <= q < len(lines) and lines[q] is not None:
                w = mrow(q)
                if w and all(abs(x[0] - y[0]) <= 12 for x, y in zip(w[1], m[1])):
                    near_.append((q, w))
                q += step
        if any(w[0] == "rv" for _q, w in near_):
            got = sorted(near_ + [(k, m)])
            out.append((_BARE, [[w[2], w[1][0][1], w[1][1][1]] for _q, w in got]))
            used.update(q for q, _w in got)
        k += 1
    return out, text


_NTOK = re.compile(r"[△▲\-－]?\d{1,3}(?:[,，]\d{3})+(?:\.\d+)?|[△▲\-－]?\d+(?:\.\d+)?\s*[%％]?|[－―ー‐—]+")


def _nums_apart(a, b, t):
    """붙어 나온 숫자 칸을 가른다 — 「137,76745.1％」 → 137,767 · 45.1％, 「200,07369,556」 → 200,073 · 69,556(쉼표 뒤는 늘 세 자리라
    가르는 길이 하나뿐이다). 가로 자리는 글자 수로 나눈다."""
    u = t.replace(" ", "")
    if num(u) is not None or not re.fullmatch(r"[\d,，.△▲\-－―ー‐—%％]+", u) or not re.search(r"\d[,，]\d{3}", u):
        return [(a, b, t)]
    ks = _NTOK.findall(u)
    if len(ks) < 2 or "".join(ks) != u:
        return [(a, b, t)]
    out, at = [], 0
    for k in ks:
        out.append((a + (b - a) * at / len(u), a + (b - a) * (at + len(k)) / len(u), k))
        at += len(k)
    return out


_VNAME = ("次期繰越工事高", "期末手持工事高", "次期繰越高", "期末繰越高", "期末手持高", "前期繰越高", "期首繰越高", "期首手持高", "期末受注残高", "繰越工事高", "手持工事高",
          "完成工事高", "受注工事高", "受注残高", "売上収益", "繰越高", "手持高", "受注高", "売上高", "生産高", "契約高", "受注残", "受注額", "受注", "売上", "繰越", "手持", "生産")


def _vertical(rows, first):
    """세로로 한 글자씩 적은 덩이 이름(「売 / 上 / 高」 「受 / 注 / 残 / 高」)을 모아 덩이 첫 줄 위에 이름 줄로 넣는다(요코가와브리지 2019~2021).
    덩이 이름 수와 合計 줄 수가 다르면 어느 덩이인지 모른다 — None(그 표를 안 쓴다)."""
    one = re.compile(r"[受注残高売上収益繰越手持完成工事次期末前首生産契約額]")
    rows = [list(r) for r in rows]
    for r in rows[max(0, first - 3):]:
        if re.fullmatch(r"[受注残高売上収益繰越手持完成工事次期末前首生産契約額]計", r[0] or "") and not r[1]:
            r[0], r[1] = r[0][0], "計"                    # 이름 글자와 소계 이름이 붙었다(도아도로 「繰計」)
    ch = [k for k, r in enumerate(rows) if k >= max(0, first - 3) and one.fullmatch(r[0] or "") and not one.fullmatch(r[1] or "")]
    s = "".join(rows[k][0] for k in ch)
    if len(ch) < 2 or "高" not in s and not re.search(r"受注|売上|繰越|手持", s):
        return rows
    names, at = [], 0
    while at < len(s):
        nm = next((n for n in _VNAME if s.startswith(n, at)), None)
        if not nm:
            return None
        names.append(nm)
        at += len(nm)
    for k in ch:
        rows[k] = rows[k][1:3] + [""] + rows[k][3:]
    tot = [k for k, r in enumerate(rows) if k >= first and any(num(c) is not None for c in r[3:]) and _TOT2.match(_norm(r[0] or r[1]))]
    if len(tot) != len(names):
        tot = [k for k in tot if _norm(rows[k][0] or rows[k][1]) != "計"]        # 덩이마다 소계(計)와 합계(合計)가 있다
    if len(tot) != len(names):
        return None
    st = [first] + [k + 1 for k in tot[:-1]]
    for k, nm in reversed(list(zip(st, names))):
        rows.insert(k, [nm] + [""] * (len(rows[0]) - 1))
    return rows


_RATIOH = re.compile(r"\s*(?:対前|前年(?:同(?:四半)?期)?比|前(?:年|期)同|前期比|対(?:前年|前期)|増減(?!額)|構成比|伸び?率|比率|[(（]?[%％]|[^\s\d]{0,12}[比率]\s*(?:[(（]?\s*[%％]\s*[)）]?)?\s*$)")


def _grid(body, isn):
    """[(왼쪽, 오른쪽, 글자)…] 줄들 -> 격자(HTML 표와 같은 꼴). 숫자 열이 하나도 없으면 None."""
    nolab = lambda d: sum(isn(t) for _a, _b, t in d) >= 2 and all(isn(t) or re.fullmatch(r"[(（]?[△▲\-－]?[\d.,]+\s*[%％]\s*[)）]?", t.strip()) for _a, _b, t in d) and any("," in t for _a, _b, t in d)          # noqa: E731
    k = 1
    while k < len(body) - 1:
        u, d, v = body[k - 1], body[k], body[k + 1]
        if nolab(d) and len(u) == 1 and len(v) == 1 and not isn(u[0][2]) and not isn(v[0][2]) and max(u[0][1], v[0][1]) < d[0][0] \
                and len(u[0][2] + v[0][2]) <= 30 and not _metric(u[0][2]) and not _metric(v[0][2]) and re.match(r"\s*[(（]?(?:前|当|20\d\d|第|平成|令和)", u[0][2]):
            body[k - 1:k + 2] = [[(min(u[0][0], v[0][0]), max(u[0][1], v[0][1]), u[0][2].strip() + v[0][2].strip())] + d]
        k += 1
    first = next((k for k, d in enumerate(body) if any(num(t) is not None and "," in t for _a, _b, t in d)
                  and any(not isn(t) for _a, _b, t in d)), None)
    if first is None:
        return None
    # 이름 칸에 떨어져 나온 긴소리표 「不動産フィ | ー | 事業」 는 「－」(빈 값)가 아니고, 제목 번호 「(4) | 受注残高」 도 값이 아니다 — 옆 글자에 붙인다
    # (세키스이하우스 1928: 이름 칸에 숫자 열이 하나 더 생겨 이름과 금액이 한 칸에 들었다)
    l0 = min(a for d in body[first:] for a, _b, t in d if num(t) is not None and "," in t)
    keep = []
    for d in body:
        e, no = [], None
        for a, b, t in d:
            if b < l0 and _DASHES.fullmatch(t.strip()) and e and not isn(e[-1][2]) and a - e[-1][1] <= 14:
                e[-1] = (e[-1][0], b, e[-1][2] + t.strip())          # 바로 옆에 붙은 것만 — 멀리 떨어진 「不動産事業 | －」 는 금액 칸의 빈 값이다(1434)
                continue
            if b < l0 and re.fullmatch(r"[(（]?\s*[\d１-９]{1,2}\s*[)）]?\s*[.．]?", t):
                no = (a, t.strip())
                continue
            e.append((no[0], b, no[1] + t) if no and not isn(t) else (a, b, t))
            no = None
        keep.append(e)
    body = keep
    # 비율 칸(「28.1%」)도 제 열이다 — 안 세면 옆 금액 칸에 붙어 「13,49428.1%」 가 된다(일본국토개발 2019)
    pct = lambda t: re.fullmatch(r"[(（]?\s*[△▲\-－+＋]?\s*[\d.,]+\s*[%％]\s*[)）]?|[+＋]\s*\d+(?:\.\d+)?", t.strip()) is not None                          # noqa: E731
    iv = sorted((a, b) for d in body[first:] for a, b, t in d if isn(t) or pct(t))
    cols = []
    for a, b in iv:
        if cols and a < cols[-1][1] - 1:
            cols[-1][1] = max(cols[-1][1], b)
        else:
            cols.append([a, b])
    # 「－」 만 든 열은 제 열이 아니라 옆 금액 열의 빈 값이다(가운데 맞춤이라 비켜 앉는다 — 고요건설 2020). 옆 열과 한 줄에 같이 나온 적이 없을 때만 합친다
    at = lambda a, b: next((x for x, (c0, c1) in enumerate(cols) if a < c1 and b > c0 - 1e-6), None)                       # noqa: E731
    row_of = [{at(a, b): pct(t) or num(t.strip("()（）")) is not None for a, b, t in d if isn(t) or pct(t)} for d in body[first:]]
    real = {x for r in row_of for x, v in r.items() if v}
    for x in sorted((x for x in range(len(cols)) if x not in real), reverse=True):
        near = sorted((max(cols[y][0] - cols[x][1], cols[x][0] - cols[y][1]), -y) for y in (x - 1, x + 1)
                      if y in real and not any(x in r and y in r for r in row_of))
        if near and near[0][0] <= 40:
            y = -near[0][1]
            cols[y] = [min(cols[x][0], cols[y][0]), max(cols[x][1], cols[y][1])]
            del cols[x]
            real = {z - (z > x) for z in real}
            row_of = [{z - (z > x): v for z, v in r.items() if z != x} for r in row_of]
    if not cols or len(cols) > 20:
        return None
    # 비율 열 — 금액 열 바로 오른쪽에서 (…)·％·소수뿐인 열. 「当事業年度」 처럼 두 열을 함께 덮는 머리글은 금액 열의 것이다(아래에서 옮긴다)
    vals_ = [[] for _ in cols]
    for d in body[first:]:
        for a, b, t in d:
            if isn(t) or pct(t):
                x = at(a, b)
                if x is not None and re.search(r"\d", t):
                    vals_[x].append(t)
    ratio = [bool(v) and not any(re.search(r"\d[,，]\d{3}", t) for t in v) and sum(bool(pct(t) or re.search(r"\.\d|^\s*[(（]", t)) for t in v) >= 0.8 * len(v) for v in vals_]
    left = cols[0][0]
    # 이름 칸의 오른쪽 끝 — 숫자는 칸 오른쪽에, 머리글은 칸 가운데에 놓여 머리글이 숫자 왼쪽으로 비어져 나온다(「受注高」 180~207 · 숫자 215~250)
    ends = sorted(b for d in body[first:] for a, b, t in d if not isn(t) and a < left and any(isn(u) for _a, _b, u in d))
    lab_r = min(left, ends[int(len(ends) * 0.9)] if ends else left)
    islab = lambda k, a, b, t: (a < left and not isn(t)) if k >= first and any(isn(u) for _a, _b, u in body[k]) else (a + b) / 2 <= lab_r     # noqa: E731
    ovl = [{x for a, b, t in d if not isn(t) for x, (c0, c1) in enumerate(cols) if min(b, c1) - max(a, c0) > 0} for d in body[:first]]
    rows, own_, edges = [], {}, {}
    for k, d in enumerate(body):
        lab = [t for a, b, t in d if islab(k, a, b, t)]
        if len(lab) >= 2 and all(len(t.strip()) == 1 for t in lab):
            lab = ["".join(lab)]                        # 「合 計」 「区 分」
        if len(lab) >= 2 and _UNITC.fullmatch(lab[-1].strip()):
            lab = lab[:-2] + [lab[-2] + lab[-1].strip()]    # 「計 | （百万円）」
        rest = [(a, b, t) for a, b, t in d if not islab(k, a, b, t)]
        row = [""] * (3 + len(cols))
        for m, t in enumerate(lab[:3]):
            row[m] = t
        if len(lab) > 3:
            row[0] = "".join(lab)
            row[1] = row[2] = ""
        head = k < first or not any(isn(t) for _a, _b, t in rest)
        hc = [(a, b, t) for a, b, t in rest if not isn(t)] if head else []
        # 단위·비율만 적은 줄(「％ | ％ | ％」)은 바로 아래 열의 것이다 — 묶음 이름처럼 고르게 펴지 않는다(재팬엔진 6016: 금액 칸이 비율 칸이 됐다)
        own = hc and all(re.fullmatch(r"[(（]?\s*(?:[%％]|円|千円|百万円|億円|金額|構成比率?|比率|増減率?|伸率)\s*(?:[(（].{1,5}[)）])?\s*[)）]?", t) for _a, _b, t in hc)
        if head and len(hc) >= 2 and len(cols) % len(hc) == 0 and not own and not any(_RATIOH.match(t) for _a, _b, t in hc):
            g = len(cols) // len(hc)                    # 머리칸 m 개가 숫자 열 m×g 개를 고르게 덮는다
            mid = [(cols[x * g][0] + cols[x * g + g - 1][1]) / 2 for x in range(len(hc))]
            # 머리칸이 남의 묶음 열 위에 걸치면 고르게 나눈 것이 아니다(도아건설: 전기 금액·비율 | 당기 금액·비율 | 증감 · 증감률 에 머리칸 둘)
            mine = all(c // g == x for x, (a, b, _t) in enumerate(hc) for c, (c0, c1) in enumerate(cols) if min(b, c1) - max(a, c0) > 0)
            # 다른 머리줄이 나머지 칸의 이름을 따로 갖고 있으면(「期首繰越 … 次期繰越」 사이의 「当期受注高 | 当期売上高」) 묶음 이름이 아니다
            mine = mine and not (k < first and any(s2 and not s2 & ovl[k] and len(s2 | ovl[k]) == len(cols) for k2, s2 in enumerate(ovl) if k2 != k))
            if mine and all(abs((a + b) / 2 - c) <= (cols[-1][1] - cols[0][0]) / len(hc) * 0.6 for (a, b, _t), c in zip(hc, mid)):
                for x, (_a, _b, t) in enumerate(hc):
                    row[3 + x * g] = t
                rows.append(row)
                continue
        for a, b, t in rest:
            ov = [(min(b, c1) - max(a, c0), x) for x, (c0, c1) in enumerate(cols)]
            hit = [x for o, x in ov if o > 0] if head else []
            x = hit[0] if hit else max(ov)[1]
            if head and _RATIOH.match(t) and not re.match(r"\s*増減(?!率)", t) and not ratio[x]:
                near = [(-o, y) for o, y in ov if ratio[y] and o > -25]      # 넓은 「対前年」 이 옆 금액 열에 걸쳤다 — 비율 열의 것이다
                x = min(near)[1] if near else x
            row[3 + x] = (row[3 + x] + t) if row[3 + x] else t
        if head and k < first:
            own_[k] = {x for x in range(len(cols)) if row[3 + x].strip()}
            edge = {}
            for a, b, t in rest:
                x = next((x for x in own_[k] if t in row[3 + x] and min(b, cols[x][1]) - max(a, cols[x][0]) > 0), None)
                if x is not None:
                    edge[x] = max(edge.get(x, 0), b)
            edges[k] = edge
        if head:
            for x in range(1, len(cols)):
                t = row[3 + x]
                if ratio[x] and not ratio[x - 1] and t.strip() and not row[2 + x].strip() and not _RATIOH.match(t) and not re.search(r"[比率%％]|増減|伸|シェア|同(?:四半)?期", t):
                    row[2 + x], row[3 + x] = t, ""
            for x in range(3, len(row) - 1):            # 「対前年」 은 제 열만 — 옆 「前期」 열까지 번지면 그 열을 비율로 알고 버린다(레이저텍 6920 · 로체 6323)
                if row[x] and (_RATIOH.match(row[x]) or re.match(r"\s*(?:比\s*較|増\s*減)", row[x])) and not row[x + 1]:
                    row[x + 1] = " "                    # 「比較」 가 옆의 「2023年12月末 受注残高」 까지 번졌다(가나데비아 7004)
            # 머리칸은 옆 머리칸과의 간격만큼만 덮는다 — 「自2019年… | 自2020年… | (빈 칸)」 의 날짜가 옆의 「(参考)」 열까지 번지지 않게 빈칸 하나로 막는다
            xs = [x for x in range(3, len(row)) if row[x]]
            if own and len(xs) >= 2:
                row[3:] = [c or " " for c in row[3:]]
            elif len(xs) >= 2:
                for x in range(xs[-1] + xs[-1] - xs[-2], len(row)):
                    row[x] = " "
        rows.append(row)
    # 「期首繰越 / 受注残高」 는 두 줄, 옆의 「当期受注高」 는 그 사이 한 줄 — 서로 다른 줄에 제 이름을 둔 칸끼리는 이름이 번지지 않는다(1434)
    for k, s_ in own_.items():
        for x in range(len(cols)):
            y = max((y for y in s_ if y < x), default=None)
            if x not in s_ and y is not None and edges[k].get(y, 9e9) <= cols[x][0] and not rows[k][3 + x] and any(x in s2 and not s2 & s_ for k2, s2 in own_.items() if k2 != k):
                rows[k][3 + x] = " "
    rows = _vertical(rows, first)
    if rows is None:
        return None
    # 덩이 이름(受注高)이 세로로 가운데 놓인 표 — 그 덩이의 첫 줄로 올린다
    for k in range(first, len(rows)):
        r = rows[k]
        if r[0] and r[1] and _metric(r[0]) in ("oh", "ob", "rv"):
            m = k
            while m - 1 >= first and rows[m - 1][0] and not rows[m - 1][1] and not _TOT2.match(_norm(rows[m - 1][0])) \
                    and not _metric(rows[m - 1][0]) and any(rows[m - 1][3:]):
                m -= 1
            if m < k:
                rows[m] = [r[0], rows[m][0]] + rows[m][2:]
                rows[k] = [r[1], ""] + r[2:]
    return [r for r in rows if any(r)]


# ── 수주: 표 다시 읽기(둘째 규칙, 12/24) ───────────────────────────────────
#
# 첫 규칙(orders_from)에는 구멍이 넷 있었다 — 따로 읽은 표·원문과 대 보고 알았다(수주 차트가 있던 회사 가운데 서른 곳 남짓이 틀린 값이었다).
#   · **첫 소계를 합계로 읽었다.** 「土木 … 計 / 建築 … 計 / 合計」 에서 처음 만난 計(토목 소계)를 집었다 — 鉄建 115,030 vs 225,654,
#     五洋·東亜·安藤ハザマ·日本国土開発 도 토목 소계였다. 긴덴은 「期首手持＋期中受注」 의 合計(1,121,862)를 수주로 읽었다(맞는 값 540,065).
#   · **「受注高 | 前年同期比 | 受注残高 | 前年同期比」 표를 못 읽었다.** 칸 이름에 当·前 이 없으면 버렸다(가장 흔한 꼴인데도).
#   · **개별(모회사만) 표를 연결로 읽었다.** 종합건설사는 수주를 개별로만 적는 곳이 많다 — 제목 「（２）個別受注高…」 이 표 앞의 앞에 있다.
#   · 단위를 앞글에서 짐작해 억·천이 뒤바뀐 곳이 있다(野澤 178배·昭和真空 1000배).
# 그래서 새 규칙은 **칸 이름·줄 이름·덩이 이름·기간**을 따로 읽고, 값마다 증거를 적어 둔다.
#   rev  같은 표의 매출이 요약(XBRL)의 연결 매출과 맞았다 — 회사 전체이고 이번 기간이라는 가장 센 증거. 어긋나면 False(버린다)
#   sum  합계가 위 줄들(소계는 접어서)의 합과 맞다    id  기초잔고 + 수주 − 매출 = 기말잔고
# 고르는 일은 orders_pick 이 글(orders_text)과 대 보고 한다.

_MET = (("op", re.compile(r"^(?:前期末?|前年度末?|前(?:連結会計|事業)年度末?|期首)の?(?:工事|建設事業|建設|受注)?(?:受注残|繰越|手持).*$")),
        ("oh", re.compile(r"^(?:連結|当期|総|新規|期中|当社グループ)?(?:工事|建設|建設事業|全社)?受注(?:高|額|金額|総額|工事高|実績)?(?:合計|計)?$")),
        ("ob", re.compile(r"^(?:連結|当期末|期末|次期|翌期|総|差引|期末の)?(?:工事|建設事業|建設|受注)?(?:受注残(?:高|額)?|繰越(?:工事|受注残?|受注工事)?(?:残)?高|手持ち?(?:工事|受注)?(?:残)?高?|手持ち?工事)(?:合計|計)?$")),
        ("rv", re.compile(r"^(?:連結|当期|総|内|うち)?(?:売上(?:高|収益|実績)?|完成工事高|営業収益|販売高)(?:合計|計)?$")),
        ("x", re.compile(r"^(?:生産高?|生産実績|仕入高?|契約(?:高|額)|営業利益|経常利益|.*利益|.*損失.*)$")))
_PTTL = re.compile(r"(?:前|当)[^。、()]{0,12}(?:会計期間|累計期間|会計年度|事業年度)\s*(?:\(\s*(?:自[^()]*至|20\d\d年)[^()]*\))?\s*(?:\(単位[^()]*\))?\s*(?:〔\d+〕\s*[^\s。()\d]{2,24})?\s*(?:\(単位[^()]*\))?\s*$")
_HMET = re.compile(r"(?P<op>前(?:期|年度|連結会計年度|事業年度)?(?:末)?の?(?:繰越|受注残|手持)|期首(?:の?(?:繰越|受注残|手持)[^\s]*)?)|(?P<ob>受注残|次期繰越|期末繰越|翌期繰越|繰越(?:工事|受注)?(?:残)?高|手持ち?(?:受注|工事)?(?:残?高|残|額)?)|(?P<oh>受注(?!残))|(?P<rv>売上|完成工事高|販売(?:高|実績))|(?P<x>生産|仕入|利益|契約)")
# 벌려 쓴 표 제목 「① 受 注 高 （単位：千円）」(소넥 1768)
_SPTT = re.compile(r"(?<!\S)(?:受 +注 +高|受 *注 +残 +高|売 +上 +高|(?:次 *期 *)?繰 +越 +(?:工 *事 *)?高)(?![^\s(〔:])")
_HBAD = re.compile(r"(?:^|\s)[増減](?:\s|$)|比(?!較的)|率|%|構成|増減|差額|差異|予想|計画|見通|目標|進捗|達成|数量|台数|件数|隻|戸|対前|対当初|対期")
_TOT2 = re.compile(r"^(?:合計|総計|総合計|全社計|全社合計|連結計|連結合計|連結|受注高?合計|受注高?計|合計金額|計)$")
_HDATE = re.compile(r"(?<![\d.])(?:(20\d\d)|(\d\d))\s*[年./]\s*(\d{1,2})\s*[月./]\s*(\d{1,2})(?!\d)")
_HTOK = re.compile(r"(?P<l1>(?<![\d.,(])\d{1,2}\s*\.(?!\s*\d))|(?P<l2>\(\s*\d{1,2}\s*\))|(?P<l3>〔\d+〕)|(?P<t>[\[(<【]\s*(?:個別|連結|単体)[^\])>】]{0,10}[\])>】]|[◆◇■□●○◎▼▽]\s*(?:当社)?(?:個別|連結|単体)[^\s〔(]{0,20})")


def _norm(c):
    """칸 글자에서 단위·주석·빈칸을 뺀 이름."""
    c = re.sub(r"\((?:単位[:]?)?\s*(?:千円|百万円|億円|円|%|注\d*|※\d*)\)|\s+|※\d*|\(注\)?\d*\)?", "", _nfkc(c))
    c = re.sub(r"^\(([^()]+)\)$", r"\1", c)               # 「（建設事業受注高）」
    return c.strip("・:-*＊ ")


def _metric(name):
    n = re.sub(r"^(?:〔\d+〕|\(\d{1,2}\)|\d{1,2}\.|[a-zア-オ]\.|\([a-zア-オ]\)|[◆◇■□●○◎▼▽]+)", "", _norm(name))
    n = re.sub(r"\([^()]*(?:現在|時点|累計|[期度]末)\)$", "", n)      # 「◆繰越工事高（令和３年６月30日現在）」(기타노건설) · 「受注残高（四半期末）」(아도소루닛신)
    return next((k for k, rx in _MET if rx.match(n)), None)


def _unit(*texts):
    """앞에 준 글부터 단위를 찾는다. 없으면 None."""
    for t in texts:
        m = None
        for m in re.finditer(r"(千円|百万円|億円)", _nfkc(t or "")):
            pass
        if m:
            return {"千円": 1e3, "百万円": 1e6, "億円": 1e8}[m.group(1)]
    return None


def _day(s, n=0):
    from datetime import date, timedelta
    return date.fromisoformat(s) + timedelta(days=n)


def _yago(s):
    d = _day(s)
    try:
        return d.replace(year=d.year - 1).isoformat()
    except ValueError:
        return d.replace(year=d.year - 1, day=28).isoformat()


def _dates(h, now=None):
    """머리글의 날짜들. now(이번 기간의 해)를 주면 두 자리 해를 서기·平成·令和 가운데 가까운 것으로 — 고요건설 「(28.4.1～28.9.30)」 은 平成28년이다."""
    out = []
    h = re.sub(r"(?<!\d)(20\d\d)・(\d{1,2})・(\d{1,2})(?!\d)", r"\1.\2.\3", h)              # 「(2018･9･30現在)」(간덴코 1942)
    # 「2017年３月末 | 2017年12月末」 — 날 없이 달의 끝만 적은 칸(가나데비아 7004 의 연결 수주잔고)
    h = re.sub(r"(20\d\d)\s*年\s*(\d{1,2})\s*月\s*末(?!日)", lambda m: f"{m.group(1)}年{m.group(2)}月{28 if m.group(2) == '2' else 30 if m.group(2) in ('4', '6', '9', '11') else 31}日", h)
    for m in _HDATE.finditer(h):
        y = int(m.group(1) or m.group(2))
        if y < 100:
            y = min((2000 + y, 1988 + y, 2018 + y), key=lambda x: abs(x - now)) if now else 2000 + y
        mo, d = int(m.group(3)), int(m.group(4))
        if 2010 <= y <= 2045 and 1 <= mo <= 12 and 1 <= d <= 31:
            out.append(f"{y}-{mo:02d}-{min(d, 28 if mo == 2 else 30 if mo in (4, 6, 9, 11) else 31):02d}")
    return out


def _per(h, cs):
    """칸·줄 이름의 기간 -> 'cur' · 'prev'(전년 같은 기간) · 'fy'(지난 회계연도) · 'x'(그 밖) · None(말이 없다). cs = 이번 누계 (시작, 끝)."""
    near = lambda a, b: abs((_day(a) - _day(b)).days) <= 5                                       # noqa: E731
    part = re.search(r"中間|四半期|[1-3]Q", re.sub(r"\s+", "", h))      # 한 해의 일부 — 「前第２四 半期連結 累計期間」 처럼 칸 안에서 줄이 갈린 이름도(에바라 2017)
    q = bool(cs) and (_day(cs[1]) - _day(cs[0])).days < 330
    if cs:
        ys, ye, op = _yago(cs[0]), _yago(cs[1]), _day(cs[0], -1).isoformat()
        try:
            ds = _dates(h, int(cs[1][:4]))
            if len(ds) >= 2:
                a, b = ds[0], ds[1]
                if q and near(b, op) and near(a, ys):
                    return "fy"                         # 지난 회계연도 한 해
                return ("cur" if near(a, cs[0]) else "x") if near(b, cs[1]) else ("prev" if near(a, ys) else "x") if near(b, ye) else "x"
            if len(ds) == 1:
                e = ds[0]
                if near(e, cs[1]):
                    return "cur"
                if near(e, ye):
                    return "prev"
                if near(e, op):
                    return "fy"
                if not near(e, cs[0]) and not near(e, ys):
                    return "x"
        except ValueError:
            pass
        # 머리글이 위 표의 줄 이름까지 물고 온 칸이 있다(오모토구미 1793 「2021年３月期第３四半期累計期間 2020年３月期… 2020年３月期 第３四半期累計期間」) — 숫자에 가장 가까운 것
        m = next(iter(list(re.finditer(r"(20\d\d)\s*年\s*(\d{1,2})\s*月期", h))[::-1]), None)
        if m:
            fe = _day(cs[0], 360)                       # 회계연도의 끝 달
            y, mo = int(m.group(1)), int(m.group(2))
            if mo in (fe.month, fe.month % 12 + 1):
                if y == fe.year:
                    return "cur"
                if y == fe.year - 1:
                    return "prev" if not q or part else "fy"
            return "x"
    # 「第1Q | 第2Q | 第3Q | 第3Q累計」 — 이번 분기가 아닌 칸은 버린다(도쿄일렉트론 2017)
    m = re.search(r"第\s*([1-4])\s*(?:Q|四半期)", h)
    if m and cs and int(m.group(1)) != max(1, min(4, round(((_day(cs[1]) - _day(cs[0])).days + 1) / 91.3))):
        return "x"
    if re.search(r"前々|前\s*前", h):
        return "x"
    if re.search(r"当|今期|今回", h):
        # PDF 에서 윗줄 「当第３四」 이 옆 칸 「前年度 同一期間」 머리에 얹혔다 — 어느 해인지 모른다(에바라 2018년 3분기: 전년 372,232 를 이번 값으로 읽었다)
        if re.search(r"前\s*(?:年\s*度|年|期|連結会計年度|事業年度|第)[^比増対]{0,14}(?:同一期間|同\s*期(?!\s*[比増対])|同四半期(?!\s*[比増対]))", h):
            return "x"
        return "cur"
    if re.search(r"前\s*(?:年|期|中間|第|連結|事業|四半期)", h):
        return "fy" if q and not part and not re.search(r"同期|前\s*年", h) else "prev"
    return None


def _yq(h):
    """칸 이름의 해·분기 -> (해, 나머지 이름) · None. 「2026年12月期 第3四半期」 「2026年度 中間期実績」 「第72期」"""
    m = re.search(r"(20\d\d)\s*年\s*(?:\d{1,2}\s*月期|度|\d{1,2}月)|(20\d\d)/\d{1,2}期?|第\s*(\d{2,3})\s*期", h)
    if not m:
        return None
    y = int(next(g for g in m.groups() if g))
    q = re.search(r"第\s*([1-4])\s*四半期|中間|(\d)Q", h[m.end():])
    return y, (("Q" + (q.group(1) or q.group(2) or "2")) if q else "Y")


def _solo_at(bf, stack):
    """표 앞글의 제목(N. · (N) · ①)을 따라가며 지금 자리가 개별(個別)인지. stack 은 표에서 표로 이어진다 —
    「（２）個別受注高・売上高・繰越高 ①受注高 …표… ③繰越高 …표」 의 ③ 표 앞글에는 個別 이라는 말이 없다.
    꼬리표 「〈個別〉」 는 (N) 과 ① 사이의 층이다 — 「（１）受注高・次期繰越高（個別業績） ①受注高 … ③次期繰越高」(호쿠리쿠전기공사)."""
    toks = list(_HTOK.finditer(bf))
    note = re.search(r"[（(]\s*注|※", bf)
    if note:                                             # 「（注）1.受注高は…累計額であります。 2.…」 의 번호는 제목이 아니다(佐藤渡辺 1807)
        cut = [m.start() for m in toks] + [len(bf)]
        toks = [m for i, m in enumerate(toks) if m.start() < note.start() or m.lastgroup == "t" or "。" not in bf[m.end():cut[i + 1]]]
    order = ("l1", "l2", "t", "l3")
    for i, m in enumerate(toks):
        lv = m.lastgroup
        if lv == "t":
            t = m.group(0)
        else:
            nx = next((x.start() for x in toks[i + 1:] if x.lastgroup != "t"), len(bf))
            t = bf[m.end():min(nx, m.end() + 40)].split("。")[0]
        fl = True if _SOLO.search(t) else False if re.search(r"連結|グループ", t) else None
        for k in order[order.index(lv):]:
            stack.pop(k, None)
        stack[lv] = fl
    tail = re.split(r"。", bf[-90:])[-1]
    s = [m.start() for m in _SOLO.finditer(tail)]
    c = [m.start() for m in re.finditer(r"連結(?!会計|累計)", tail)]
    if s and (not c or s[-1] > c[-1]):
        return True
    for k in reversed(order):
        if stack.get(k) is not None:
            return stack[k]
    return False


_GAP = re.compile(r"(?<=[ぁ-んァ-ヶー一-龠々])[ \u3000]+(?=[ぁ-んァ-ヶー一-龠々])")


def _heads_html(rows, n, k):
    """머리줄 n 줄에서 칸 k 를 덮는 이름들(위에서 아래로)."""
    out = []
    for r in rows[:n]:
        j = min(k, len(r) - 1)
        while j > 0 and not r[j]:
            j -= 1
        if j >= 0 and r[j].strip() and (j > 0 or k == 0 or len([c for c in r if c]) == 1):
            if not out or out[-1] != r[j]:
                out.append(r[j])
    # 「受 注 高」「前 期」 — 칸을 채우려고 벌린 글자(아마다·레이저텍). 한 칸 안에서만 붙인다
    return _nfkc(" ".join(_GAP.sub("", c) for c in out))


def _table_rows(rows):
    """격자 -> (머리줄 수, [(이름칸들, {칸: 값}, 첫 칸이 찼나)])."""
    body, n = [], None
    for i, r in enumerate(rows):
        first = next((j for j, c in enumerate(r) if num(c) is not None), None)
        labs = [c for c in (r if first is None else r[:first]) if c.strip() and not (first is not None and _DASHES.fullmatch(c.strip()))]      # 「連結 | － | 124,570」 의 － 는 이름이 아니라 빈 값이다(후쿠다구미 1899)
        # 해·달만 든 줄(「2026 | 2025」)은 값 줄이 아니다
        vals = {} if first is None else {j: num(c) for j, c in enumerate(r) if j >= first and num(c) is not None}
        if vals and not labs and all(1990 < abs(v) < 2100 for v in vals.values()):
            vals = {}
        if vals and n is None and labs:
            n = i
        body.append((labs, vals, bool(r and r[0])))
    return (len(rows) if n is None else n), body


def _yen_cells(rows):
    """「受注高 | 6,587億１千８百万円 | （前期比 4.7％増）」 · 「受注残高（四半期末） | 3,373百万円 | 3,633百万円」 처럼 돈을 글로 적은 표
    (미라이토원 1417 · 아도소루닛신 3837) — 그 칸을 백만 엔 숫자로 바꾼 격자. 수주·매출 줄에 그런 칸이 없으면 None."""
    out, hit = [], False
    for r in rows:
        q = []
        for c in r:
            t = re.sub(r"\s+", "", _nfkc(c))
            m = YEN.fullmatch(t) if t.endswith("円") and t[:1].isdigit() else None
            v = yen(m) if m else None
            q.append(c if v is None else ("%.3f" % (v / 1e6)).rstrip("0").rstrip("."))
        if q != r and any(_metric(c) in ("oh", "ob") for c in r[:3] if c.strip()):
            hit = True
        out.append(q)
    return out if hit else None


_FORM = re.compile(r"20\d\d年\s*\d{1,2}月期\s*(?:\(?(?:第\s*\d\s*四半期|中間期?|通期)\)?){0,2}(?:累計|実績)?")


def _form(title, rows, cs):
    """거래소 서식의 수주 두 줄 — 「（１）個別受注実績 | 受注高 | 百万円 ％ / 2026年３月期第１四半期 27,652 78.6 / 2025年３月期第１四半期 15,484 1.8」
    (제니타카구미 1811). 줄이 기간이고 매출이 없다. 두 금액의 비가 같은 줄에 적힌 증감률과 0.1%p 안에서 맞을 때만 -> (이번, 전년) 엔. 아니면 None.

    HTML 에서는 두 줄이 한 칸에 합쳐져 있기도 하다(「2026年３月期第１四半期 2025年３月期第１四半期 | 百万円 27,652 15,484 | ％ 78.6 1.8」)."""
    if len(rows) > 6 or not cs:
        return None
    got = {}
    for r in rows:
        cells = [_nfkc(c).strip() for c in r if c.strip()]
        ps = [m.group(0) for m in _FORM.finditer(cells[0])] if cells else []
        if not ps:
            continue
        if re.sub(r"\s+", "", cells[0]) != re.sub(r"\s+", "", "".join(ps)) or len(cells) < 3:
            return None                                  # 「2027年３月期予想」 · 줄 이름에 딴 말이 있다
        cols = [[_nfkc(x) for x in re.findall(r"[△▲\-]?\d[\d,]*(?:\.\d+)?", re.sub(r"\s+(?=\d)", " ", c))] for c in cells[1:3]]
        if any(len(q) != len(ps) for q in cols):
            return None
        for p, a, g in zip(ps, *cols):
            per = _per(re.sub(r"\s+", "", p), cs)
            if per in ("cur", "prev") and per not in got and num(a) is not None and num(g) is not None:
                got[per] = (num(a), num(g))
            else:
                return None
    if set(got) != {"cur", "prev"} or got["prev"][0] <= 0 or got["cur"][0] <= 0:
        return None
    u = _unit(" ".join(" ".join(r) for r in rows[:3]), title[-60:])
    (a, g), (b, _g) = got["cur"], got["prev"]
    return (a * u, b * u) if u and abs((a / b - 1) * 100 - g) <= 0.06 + 100 * 1.5 / b * max(1, a / b) else None


def _is_sub(lab):
    return bool(re.search(r"計$", _norm(lab)))


def _cover(above, k, tot):
    """합계 tot 가 위 줄들의 합인가 — 소계는 제 줄들로 접는다. 2 = 덩이 전체를 덮는다 · 1 = 뒤의 몇 줄만 · 0 = 아니다."""
    st = []

    def fold(v, longest):
        s, hit = 0.0, 0
        for m in range(1, len(st) + 1):
            s += st[-m]
            if abs(s - v) <= max(m + 1, abs(v) * 2e-5):
                hit = m
                if not longest and m >= 2:
                    break
        return hit
    for lab, vals in above:
        v = vals.get(k)
        if v is None or re.match(r"^\(?(?:うち|内(?!外|装|線))", _norm(lab)):
            continue
        if _is_sub(lab):
            m = fold(v, False)
            if m:
                del st[-m:]
                # 앞의 소계들을 딴 잣대로 다시 묶은 소계(안도하자마: 国内土木 計 · 国内建築 計 · 国内合計 [官公庁 · 民間] 計) — 같은 것이라 하나로 접는다
                t = 0.0
                for j in range(1, len(st) + 1):
                    t += st[-j]
                    if j >= 2 and abs(t - v) <= max(j + 1, abs(v) * 2e-5):
                        del st[-j:]
                        break
        st.append(v)
    if not st:
        return 0
    m = fold(tot, True)
    if not m:
        return 0
    rest = st[:-m]
    # 다른 잣대로 다시 묶은 표(土木 計 · 建築 計 · 合計: 国内官庁 …) — 남은 소계들의 합도 합계와 비슷하다
    return 2 if not rest or abs(sum(rest) - tot) <= abs(tot) * 0.06 else 1


_HEADISH = re.compile(r"期|年|月|日|円|金額|受注|売上|完成工事|繰越|手持|増減|比|率|[%％]")
_MARK = re.compile(r"^[※*＊]\s*(?=[△▲]?\d{1,3}(?:[,，]\d{3})+$)")         # 「※39,780」 — 주석표가 붙은 금액


def orders_tbl(tbls, spans, heads=_heads_html):
    """표들 + {(시작, 종료): 누계 매출} -> [{"kind", "cur", "prev", "open", "rank", "sum", "rev", "id", "solo", "q", "before"}] (엔).

    prev = 전년 같은 기간 · open = 기초(지난 회계연도 말) 잔고 · rank 1 計 / 2 合計 / 3 줄 이름이 곧 受注高."""
    cs = max(spans, key=lambda s_: (s_[1], (_day(s_[1]) - _day(s_[0])).days)) if spans else None
    revs_of = {}
    if cs:
        revs_of["cur"] = spans[cs]
        for s_, v in spans.items():
            if abs((_day(s_[0]) - _day(_yago(cs[0]))).days) <= 5 and abs((_day(s_[1]) - _day(_yago(cs[1]))).days) <= 5:
                revs_of["prev"] = v
    out, stack, prevk = [], {}, None
    for ti, (before, rows) in enumerate(tbls):
        bf = _SPTT.sub(lambda m: m.group(0).replace(" ", ""), _nfkc(before))
        bare = bf.startswith(_BARE)                     # pdf_tables2 가 줄만 모아 준 표 — 매출이 연결과 끝자리까지 맞아야 쓴다. 앞 표의 「個別」 제목이 따라오지 않는다
        solo_t = False if bare else _solo_at(bf, stack)
        near = re.split(r"〔\d+〕|\(\d\)|\[\d+\]|<\d+>|。", bf[-60:])[-1]
        k0_, was = {m.lastgroup for m in _HMET.finditer(near)}, prevk
        prevk = (ti, next(iter(k0_)) if len(k0_) == 1 else None)
        f2 = _form(bf, rows, cs) if "受注" in near and not re.search(r"売上|完成工事|繰越|受注残|生産", _nfkc(near + " ".join(" ".join(r) for r in rows[:3]))) else None
        if f2:
            out.append({"kind": "受注高", "cur": f2[0], "prev": f2[1], "open": None, "rank": 2, "sum": 2, "rev": None, "id": False, "unit": True, "co": [],
                        "solo": bool(solo_t or _SOLO.search(near)), "q": False, "before": bf[-60:], "bf": bf[-90:], "ti": ti})
            continue
        alltxt = _nfkc(bf[-80:] + " " + " ".join(" ".join(r) for r in rows[:60]))
        if not ORD_ANY.search(alltxt):
            continue
        rows = [[_MARK.sub("", c) if c[:1] in "※*＊" else c for c in r] for r in rows]
        inyen = _yen_cells(rows)
        rows = inyen or rows
        n, body = _table_rows(rows)
        if n >= len(rows):
            continue
        # 머리줄 안의 덩이 이름(「受注高」 한 칸짜리 줄) — 칸 이름이 아니라 첫 덩이의 이름이다
        blk0, hrows = None, []
        # 표 바로 앞 줄이 기간이다 — 「前連結会計年度（自 2023年４月１日 至 2024年３月31日）」 표 다음에 「当連結会計年度…」 표(후지 6134).
        # 작은 제목이 하나 더 붙기도 한다 — 「当中間連結会計期間（自 … 至 …） ①受注高・受注残高」(테녹스 1905)
        m = _PTTL.search(bf[-90:])
        rper0 = _per(re.sub(r"\s+", "", m.group(0)), cs) if m else None

        def stacked(r):
            """기간마다 표를 아래로 쌓은 것(후지 6134 「前第２四半期連結累計期間（自 | 2017年４月１日 | 至 | 2017年９月30日）」) — 칸 이름이 아니라 덩이의 기간이다."""
            one = [c for c in r if c.strip()]
            return "".join(one) if one and r[0].strip() and re.match(r"^[(<【]?(?:前|当)?.{0,12}(?:会計期間|累計期間|会計年度|事業年度)", _nfkc(r[0]).strip()) \
                and all(re.fullmatch(r"[\s自至年月日\d()~～\-－、,.]*", _nfkc(c)) for c in one[1:]) and (len(one) > 1 or re.search(r"自.*\d.*至", _nfkc(r[0]))) else None
        for r in rows[:n]:
            one = [c for c in r if c.strip()]
            if stacked(r):
                rper0 = _per(re.sub(r"\s+", "", _nfkc(stacked(r))), cs)
                continue
            if len(one) == 1 and "。" in one[0]:         # 「※前年（2023年１月期）は収益認識会計基準等の適用に際し、…変更しております。」 — 칸 이름이 아니다(시에시 9692)
                continue
            if len(one) == 2 and re.match(r"^\(?単位|^\([^()]*円[^()]*\)$", _nfkc(one[1]).strip()):
                one = one[:1]                            # 「（建設事業繰越高） | （単位：百万円、％）」 — 단위 칸은 치지 않는다
            if len(one) == 1 and _metric(one[0]) in ("oh", "ob", "rv") and n > 1:
                blk0 = _metric(one[0])
            else:
                hrows.append(r)
        if blk0 and any(_metric(labs[0]) in ("oh", "ob", "rv") for labs, vals, _h in body[n:] if labs and not vals and len(labs) == 1):
            pass                                         # 아래에도 덩이 이름이 있다 — 첫 덩이로 쓴다
        elif blk0 and re.match(r"^\(", _nfkc(next((c for r in rows[:n] for c in r if _metric(c) == blk0), "")).strip()):
            pass                                         # 괄호로 묶은 표 제목 — 덩이 이름과 같은 구실
        elif blk0:
            hrows, blk0 = rows[:n], None                 # 덩이가 하나뿐이면 표 제목이다(칸 이름으로 읽는다)
        for r in rows[:n]:                               # 표 안 첫 칸의 꼬리표 「１．個別 | (単位：百万円)」(안도하자마)
            t = _nfkc(r[0]) if r else ""
            if t and len(t) <= 24 and not re.search(r"連結(?!会計|累計)", t) and _SOLO.search(t):
                solo_t = True
        htxt = _nfkc(" ".join(" ".join(_GAP.sub("", c) for c in r) for r in hrows))
        # 「⑤次期（2027年３月期）の得意先別受注高」 은 내년 계획이다 — 「次期繰越高」 는 잔고라 남긴다
        if re.search(r"(?:次期|来期|翌期)(?!繰越)", near[-40:]):
            continue
        plan = bool(FCST.search(near) or FCST.search(htxt))
        if plan and not re.search(r"実績|当", htxt):
            continue
        # 「(2)［個別］建設事業受注予想」 의 실적 칸은 건설사업만이다 — 같은 공시의 수주표 합계(137,403)와 124,474 로 달랐다(일본국토개발)
        # — 「① 事業別 受注高、売上収益、営業利益、受注残高の状況及び業績予想」 은 사업별로 나눈 전체 표다(에바라제작소 6361, 2023년~)
        if FCST.search(near) and re.search(r"(?:事業|部門|セグメント|分野)(?!\s*別)", re.sub(r"事業年度", "", near)):
            continue
        width = max(len(r) for r in rows)
        # 표 제목이 말하는 종류 — 「生産、受注及び販売の状況」 처럼 여럿을 묶은 제목은 어느 것인지 말해 주지 않는다(테루모의 생산 실적표, 12/24)
        ms = {m.lastgroup for m in _HMET.finditer(re.sub(r"販売(?!代理|会社|子会社)", "販売高", near))}
        if len(ms) > 1:                                  # 「当社個別の受注・売上・繰越高 （建設事業受注高）」 — 마지막 괄호가 이 표의 이름이다
            par = [x for x in re.findall(r"\(([^()]*)\)", near) if not re.search(r"単位|百万円|千円|億円|[%％]|未満", x)]
            m2 = {m.lastgroup for m in _HMET.finditer(par[-1])} if par and re.search(re.escape(par[-1]) + r"\)\s*(?:\([^()]*\)|[^()\s]{0,14}円[^()\s]{0,8})?\s*$", near) else set()
            ms = m2 if len(m2) == 1 else ms
        tkind = next(iter(ms)) if len(ms) == 1 and ms <= {"oh", "ob"} else None
        if not ms and was == (ti - 1, "oh") and re.match(r"^\s*\(注\)", bf) and {m.lastgroup for m in _HMET.finditer(bf)} == {"oh"} and len(bf) < 120:
            tkind = "oh"                                 # 「（１）個別受注実績」 표 다음의 「（注）①受注高は、当該四半期までの累計額 …」 — 앞 표의 각주다. 이어지는 표는 그 내역이다(제니타카구미 1811)
        if not ms and was and was[0] == ti - 1 and was[1] in ("oh", "ob") and m and rper0 == "cur" and not ORD_ANY.search(bf[-90:].split("。")[-1]):
            tkind = was[1]                               # 「②受注状況 前第１四半期連結累計期間（…）」 표 다음의 「当第１四半期連結累計期間（…）」 표(호덴세이미쓰 6469)

        def mkcols(hrows, htxt):
            """머리줄들 -> {칸: 그 칸이 말하는 종류·기간·…}. 비율·증감·예상 칸은 뺀다."""
            H = {k: heads(hrows, len(hrows), k) for k in range(width)}
            half = any(re.search(r"中間|四半期", h) for h in H.values()) and any(re.search(r"通\s*期", h) for h in H.values())
            cols = {}
            for k, h in H.items():
                if not h or _HBAD.search(h) or (half and re.search(r"通\s*期", h)) or (plan and "実績" not in h and FCST.search(near)):
                    continue
                km = [m.lastgroup for m in _HMET.finditer(h)]
                met = "op" if km and km[-1] == "ob" and "op" in km else km[-1] if km else None      # 두 줄로 나뉜 「期首繰越 / 受注残高」 은 기초 잔고다(1434: 기말로 읽었다)
                hp = re.sub(r"前\s*(?:期|年度|連結会計年度|事業年度)?\s*末?\s*の?\s*(?:繰越|受注残|手持)[^\s]*|期首[^\s]*", "", h) if met == "op" else h
                cols[k] = {"met": met, "per": _per(hp, cs), "yq": _yq(h), "h": h,
                           "solo": bool(_SOLO.search(h)), "cons": "連結" in re.sub(r"連結(?:会計|累計)", "", h),
                           "q3": bool(re.search(r"第\s*[2-4]\s*四半期\s*(?:連結)?会計期間(?!末)|3[ヶかカケ]月|第\s*[2-4]\s*Q(?!\s*(?:累計|末))", h))}
            if any(c["cons"] for c in cols.values()) and any(c["solo"] for c in cols.values()):
                cols = {k: c for k, c in cols.items() if not c["solo"]}
            # 분기 표의 「前期 | 当期」 — 지난 한 해가 아니라 짝이 되는 전년 같은 기간이다(레이저텍 6920 「前期 128,112 | 当期 148,851 | 対前年同四半期増減率」)
            bare = [c for c in cols.values() if c["per"] == "fy" and re.search(r"前\s*期(?!\s*(?:末|間|累計|実績))", c["h"]) and not re.search(r"通\s*期|年間|会計年度|事業年度", c["h"])]
            if bare and any(c["per"] == "cur" and re.search(r"当\s*期(?!\s*(?:末|間|累計))", c["h"]) for c in cols.values()):
                for c in bare:
                    c["per"] = "prev" if re.search(r"同\s*(?:四半)?期|前年", htxt) else "x"
            hs[id(cols)] = H
            return cols
        hs = {}
        cols = mkcols(hrows, htxt)
        colmets = {c["met"] for c in cols.values()} & {"oh", "ob"}
        # 머리글이 표 가운데서 다시 나온다 — 「（受注残高） | 前第２四半期連結会計期間末 | 当第２四半期連結会計期間末 …」(미야지 3431),
        # 「| 当期首 | 当期末 | 増減 | 増減率 / 繰越受注高 144,712 160,345 …」(산키공업 1961 — 위 표의 칸 이름으로 읽어 증감 15,632 를 잔고로 알았다)
        vc = min((min(v) for _l, v, _h in body[n:] if v), default=1)
        again, hdrs, title_, i = {}, set(), {}, n
        # 값 줄 — 숫자가 있거나, 비율·「－」 만 든 줄(「増減率 | 33.2% | ― 」)
        data = [bool(v) or any(_DASHES.fullmatch(c.strip()) or re.fullmatch(r"[(（]?\s*[△▲\-－]?\s*[\d.,]+\s*[%％]?\s*[)）]?", c.strip()) for c in r[vc:] if c.strip()) for r, (_l, v, _h) in zip(rows, body)]
        while i < len(body):
            if data[i]:
                i += 1
                continue
            j = i
            while j < len(body) and not data[j]:
                j += 1
            if j < len(body) and any(sum(bool(_HEADISH.search(_nfkc(c))) for c in r[vc:]) >= 2 for r in rows[i:j]) \
                    and any(re.search(r"[期年月]|受注|売上|完成工事|繰越|手持", _nfkc(c)) for r in rows[i:j] for c in r[vc:]) \
                    or j < len(body) and any(sum(bool(re.search(r"[一-龠]", re.sub(r"\([^()]*\)|金\s*額|構成比|比率|増減率?|百万円|千円|億円|円", "", _nfkc(c)))) for c in r[vc:]) >= 2 for r in rows[i:j]):
                # 「％ | ％ | ％」 만 든 줄은 머리글이 아니다 · 「官公庁（百万円） | 民間（百万円） | 合計（百万円）」 은 머리글이다
                hr = [[c if x >= vc else "" for x, c in enumerate(r)] for r in rows[i:j] if not stacked(r)]
                c2 = mkcols(hr, _nfkc(" ".join(" ".join(r) for r in hr)))
                hdrs |= {x for x in range(i, j) if any(c.strip() for c in rows[x][vc:])}      # 되풀이된 머리줄의 말은 줄 이름이 아니다(미야지: 「前第２四半期連結会計期間末」 를 덩이의 기간으로 알았다)
                was = list(again.values())[-1][1] if again else cols
                # 머리글 위의 제목 줄(「事業種別売上高」)이 새 덩이의 종류를 말한다(日比谷総合設備 1982: 매출 표의 計 를 수주로 읽었다)
                ttl = " ".join(_nfkc(one[0]) for r in rows[i:j] for one in [[c for c in r if c.strip()]] if len(one) == 1 and not re.match(r"\(?単位|\(注", _nfkc(one[0]).strip()))
                ks_ = {m.lastgroup for m in _HMET.finditer(re.sub(r"販売(?!代理|会社|子会社)", "販売高", ttl))} | ({"x"} if re.search(r"生産|仕入", ttl) else set())
                named_ = next(iter(ks_)) if len(ks_) == 1 else "x" if ks_ else None
                if named_ or {k: (c["met"], c["per"]) for k, c in c2.items()} != {k: (c["met"], c["per"]) for k, c in was.items() if k >= vc}:       # 같은 머리글이 되풀이된 것은 이어진 표다
                    again[j] = (i, c2)
                    if named_:
                        title_[i] = named_
            i = j
        run0 = {i: c for i, c in again.values()}         # 다시 나온 머리글의 첫 줄 — 새 덩이가 시작된다. 그 칸들이 기간을 말하면 앞 덩이의 기간(「前第２四半期連結累計期間」)도 끝났다

        # ── 줄을 훑으며 덩이(blk)·기간(rper)·합계 후보를 모은다
        blk, bid, grp, rper, dsolo = blk0, 0, None, rper0, None
        above, cand, revs, nrow = [], [], [], 0
        flow = {}                                       # 덩이 -> 그 덩이의 줄들(차례대로)

        def start(kind):
            nonlocal blk, bid, above
            blk, bid, above = kind, bid + 1, []
        now, rvcol, cmets, tk = cols, any(c["met"] == "rv" for c in cols.values()), colmets, tkind
        for i, (labs, vals, _has0) in enumerate(body):
            if i < n:
                continue
            if i in again:
                now = again[i][1]
                cmets = {c["met"] for c in now.values()} & {"oh", "ob"}
            if i in run0:
                blk, bid, above = title_.get(i), bid + 1, []
                if any(_HMET.search(_nfkc(c)) for r in rows[i:next(j for j, (i_, _c) in again.items() if i_ == i)] for c in r):
                    tk = None                           # 새 머리글이 제 종류를 말한다 — 표 제목의 종류는 여기까지다(기타노건설: 「◆受注工事高」 표에 이어 붙은 「◆繰越工事高」 표를 수주로 읽었다)
                if any(c["per"] for c in run0[i].values()):
                    rper = None
            if i in hdrs:                               # 다시 나온 머리줄 — 이름 칸에 든 말(「（受注残高）」)만 덩이 이름으로 본다
                labs = [c for c in rows[i][:vc] if c.strip()]
            m0 = _metric(labs[0]) if labs else None
            if labs and not m0 and re.search(r"会計期間|累計期間|会計年度|事業年度|四半期|中間|自.*至|20\d\d年", _nfkc(labs[0])):
                p_ = _per(re.sub(r"\s+", "", _nfkc(labs[0])), cs)
                if vals and len(labs) == 1 and rvcol and colmets and now is cols:
                    # 줄이 기간이고 칸이 종류인 표(「 | 受注高 | 売上高 | 営業利益 / 当第１四半期連結累計期間 | 50,885 | 35,252 …」) — 같은 줄의 매출이 연결과 맞을 때만 쓴다
                    if p_ in ("cur", "prev"):
                        cand.append({"kind": "col", "vals": vals, "rank": 2, "above": [], "lab": labs[-1], "bid": f"p{i}", "rper": p_, "solo": False, "cols": cols, "need": True})
                    continue
                if p_ and p_ != rper:
                    rper, above = p_, []
                    bid += 1
            if not vals:
                if m0 and len(labs) == 1:
                    start(m0)
                elif len(labs) == 1:
                    t = _nfkc(labs[0])
                    if _SOLO.search(t) and len(t) <= 24:
                        dsolo = True
                    elif re.search(r"連結", t) and len(t) <= 24:
                        dsolo = False
                    grp = labs[0]
                continue
            nrow += 1
            ml = _metric(labs[-1]) if labs else None
            leaf = _norm(labs[-1]) if labs else ""
            sol = solo_t if dsolo is None else dsolo
            if m0 and len(labs) > 1:
                start(m0)
            elif ml and len(labs) == 1:
                # 줄 이름이 곧 종류 — 「受注高 | 86,165 | 148,904」. 위에 사업부 이름 줄이 있으면 그 사업부 것
                seg = grp and _SEG_WORD.search(_ALL_SCOPE.sub("", _nfkc(grp))) and not re.search(r"連結|全社|当社グループ|合計|個別|単体", grp)
                if ml in ("oh", "ob", "op") and not seg:
                    cand.append({"kind": ml, "vals": vals, "rank": 3, "above": [], "lab": labs[-1], "bid": -1, "rper": rper, "solo": sol, "cols": now})
                elif ml == "rv" and not seg:
                    revs.append((vals, rper))
                if ml in ("oh", "ob", "rv") and blk is None:
                    above = []                           # 「土木 / 建築 / 受注高」 — 위 줄들은 이 줄의 속내였다
                continue
            elif ml and len(labs) > 1:
                g = _nfkc(labs[0])
                if re.search(r"連結|全社|合計|^計$|当社グループ", g) and not _SOLO.search(g):
                    if ml in ("oh", "ob", "op"):
                        cand.append({"kind": ml, "vals": vals, "rank": 3, "above": [], "lab": labs[-1], "bid": -1, "rper": rper, "solo": sol, "cols": now})
                    elif ml == "rv":
                        revs.append((vals, rper))
                continue
            if _TOT2.match(leaf):
                rank = 1 if leaf == "計" else 2
                kd = blk if blk in ("oh", "ob", "rv") else "col" if blk is None and cmets else tk if blk is None else None
                if kd == "rv":
                    revs.append((vals, rper))
                elif kd:
                    cand.append({"kind": kd, "vals": vals, "rank": rank, "above": list(above), "lab": labs[-1], "bid": bid, "rper": rper, "solo": sol, "cols": now,
                                 "at": len(flow.get(bid, []))})
            above.append((labs[-1] if labs else "", vals))
            flow.setdefault(bid, []).append((labs[-1] if labs else "", vals))
        # 합계 줄이 없고 줄이 하나뿐인 표
        if not cand and nrow == 1 and (colmets or tkind):
            labs, vals, _h = next(b for b in body[n:] if b[1])
            cand.append({"kind": "col" if colmets else tkind, "vals": vals, "rank": 1, "above": [], "lab": "", "bid": 0, "rper": rper, "solo": solo_t, "cols": now})
        if not cand:
            continue

        def pick(kind, vals, mets, cols):
            """칸 고르기 -> {"cur": 칸, "prev": 칸, "fy": 칸}. mets: 칸 이름의 종류로 가를 때의 종류(없으면 줄·덩이가 종류를 말한다)"""
            ks = [k for k in vals if k in cols and vals[k] > 0 and (cols[k]["met"] == mets if mets else cols[k]["met"] in (None, kind))]
            if kind == "oh":                             # 잔고는 그날의 값이다 — 「当第３四半期会計期間（2025年12月31日）」 칸이 석 달치라는 뜻이 아니다(가시마 1812)
                ks = [k for k in ks if not cols[k]["q3"]] or ks
            got = {}
            for k in ks:
                p_ = cols[k]["per"]
                if p_ and p_ != "x" and p_ not in got:
                    got[p_] = k
            if any(cols[k]["per"] == "x" for k in ks):
                return got                              # 기간을 못 알아본 칸이 있다 — 남은 칸을 이번 기간이라 넘겨짚지 않는다(가와다의 증감 칸)
            ks = [k for k in ks if cols[k]["per"] is None]
            if "cur" not in got and ks:
                ys = [(cols[k]["yq"], k) for k in ks if cols[k]["yq"]]
                if len({y for y, _k in ys}) >= 2:
                    top = max(y[0] for y, _k in ys)
                    c = [(y, k) for y, k in ys if y[0] == top]
                    if len(c) == 1:
                        got["cur"] = c[0][1]
                        pv = [k for y, k in ys if y == (top - 1, c[0][0][1])]
                        if len(pv) == 1:
                            got["prev"] = pv[0]
                elif not got:
                    # 머리칸 하나가 「금액 | 증감률」 두 칸을 덮은 표(아이다 「受注高 | 60,351 | △8.5」) — 비율 칸은 소수이고 훨씬 작다
                    if len(ks) == 2 and ks[1] == ks[0] + 1 and cols[ks[0]]["h"] == cols[ks[1]]["h"] \
                            and vals[ks[0]] >= 1000 > vals[ks[1]] \
                            and (vals[ks[1]] != int(vals[ks[1]]) or vals[ks[0]] >= 20 * vals[ks[1]]):
                        ks = ks[:1]
                    # 비율 칸에 금액이 들었으면 머리글이 이 줄의 것이 아니다 — 기간을 못 박은 칸이 없을 때는 넘겨짚지 않는다(기타노건설 1866)
                    pc = [v for k, v in vals.items() if k not in cols and re.search(r"率|%|構成比", hs.get(id(cols), {}).get(k, "")) and "額" not in hs[id(cols)][k]]
                    if len(ks) == 1 and not (pc and all(abs(v) >= 1000 and v == int(v) for v in pc)):
                        got["cur"] = ks[0]
            return got

        def unit(k, lab, cols):
            return 1e6 if inyen else _unit(cols[k]["h"] if k in cols else "", lab, htxt, bf[-120:])

        def bymoney(vals_list):
            """매출 줄로 칸의 기간·단위를 잡는다 -> {칸: ('cur'|'prev', 단위)}. 요약의 연결 매출과 0.6% 안에서 맞는 칸."""
            m = []
            # 두 해 매출이 적힌 자리에서 안 갈리면(에바라 2019 1분기: 1,301.96억 · 1,302.38억) 어느 칸이 어느 해인지 말해 주지 않는다 — 수주잔고 전년 칸 4,202 를 이번 값으로 읽었다
            same = [u for u in (1e6, 1e8, 1e3) if {"cur", "prev"} <= set(revs_of) and abs(revs_of["cur"] - revs_of["prev"]) <= u]
            for vals, _rp in vals_list:
                for k, v in vals.items():
                    for nm, rv in revs_of.items():
                        for u in (x for x in (1e6, 1e8, 1e3) if x not in same):
                            if rv and v > 0 and abs(v * u - rv) <= (max(1.5e6, u * 1.01) if bare else abs(rv) * (0.006 if u != 1e8 else 0.0005 + 1e8 / abs(rv))):
                                m.append((abs(v * u - rv), nm, k, u))
            # 두 해 매출이 0.6% 안으로 붙은 해가 있다(도아도로 2024/03: 118,721 · 118,060) — 더 가까운 칸이 그해다. 해마다 한 칸, 칸마다 한 해
            got = {}
            for _e, nm, k, u in sorted(m):
                if k not in got and nm not in {a for a, _u in got.values()}:
                    got[k] = (nm, u)
            return got
        money = bymoney(revs)

        def spill(c, k0, rest):
            """計 아래에 붙은 줄이 다음 기간 덩이의 첫 줄인가 — 기간 이름이 덩이의 둘째 줄에 찍힌 표(다이세이온초 1904).
            그 줄들과 다음 덩이의 줄들을 더해 다음 덩이의 計 가 되면 그렇다."""
            for d in cand:
                v = d["vals"].get(k0) or 0
                if "at" in d and d["bid"] != c["bid"] and v > 0:
                    up = [x[k0] for _l, x in flow.get(d["bid"], [])[:d["at"]] if x.get(k0, 0) > 0]
                    if up and abs(sum(rest) + sum(up) - v) <= max(3, v * 0.0005):
                        return True
            return False

        # ── 덩이마다 큰 합계 하나 — 소계(土木 計)를 합계로 읽지 않는다
        best = []
        keys = []
        for c in cand:
            key = (c["kind"], c["bid"], c["rper"], c["solo"]) if c["rank"] < 3 else (id(c),)
            if key not in keys:
                keys.append(key)
        for key in keys:
            cs_ = [c for c in cand if ((c["kind"], c["bid"], c["rper"], c["solo"]) if c["rank"] < 3 else (id(c),)) == key]
            k0 = next((k for k in cs_[-1]["vals"] if k in cs_[-1]["cols"] and cs_[-1]["vals"][k] > 0), None)
            for c in cs_:
                c["cov"] = {}
            two = [c for c in cs_ if c["rank"] == 2]
            if len(cs_) == 1:
                # 「計」 하나뿐인데 그 아래로 줄이 더 있다 — 표가 잘렸거나 첫 갈래의 소계다(야하기건설 1870 2021/09: 建築 計 30,144 를 전체로 알았다. 土木 이 그 아래에 있었다).
                # 아래 줄들이 그 합계를 딴 잣대로 다시 나눈 것(国内 · 海外)이면 괜찮다
                c = cs_[0]
                v0 = c["vals"].get(k0) or 0
                rest = [v[k0] for lab, v in flow.get(c["bid"], [])[c["at"] + 1:] if v.get(k0, 0) > 0 and not re.match(r"^\(?(?:うち|内(?!外|装|線)|注)", _norm(lab))] if c["rank"] == 1 and "at" in c else []
                if rest and abs(sum(rest) - v0) > max(2, v0 * 0.002) and not spill(c, k0, rest):
                    continue
                best.append(c)
            elif two:
                full = [c for c in two if k0 is not None and _cover(c["above"], k0, c["vals"].get(k0) or 0) == 2]
                top = (full or two)[-1] if len(two) == 1 or full else max(two, key=lambda c: c["vals"].get(k0) or 0)
                # 사업마다 合計 가 있고 전체 합계 줄은 없는 표(인프로니아 5076 — 建築事業 合計 · 土木事業 合計 · 舗装事業 合計):
                # 고른 합계 아래에 그 합계에 안 드는 다른 합계가 또 나오면 전체가 아니다
                v0 = top["vals"].get(k0) or 0
                after = [c["vals"].get(k0) or 0 for c in two[two.index(top) + 1:]]
                after = [x for x in after if x > 0 and abs(x - v0) > max(1, v0 * 0.001)]
                if after and abs(sum(after) - v0) > max(2, v0 * 0.002):
                    continue
                best.append(top)
            else:
                full = [c for c in cs_ if k0 is not None and _cover(c["above"], k0, c["vals"].get(k0) or 0) == 2]
                if full:
                    best.append(full[-1])

        def named(k, cols):
            """예상 칸이 따로 있고 이번 칸은 「2019年１月期」 처럼 결산기를 콕 집었다(세키스이하우스 1928 「2018年１月期 | 2019年１月期 | 前期比 | 2020年１月期予想」)."""
            return bool(not FCST.search(near) and re.search(r"20\d\d年\s*\d{1,2}月期(?!\s*[^\s]*(?:第|予|計画|見))", cols[k]["h"]) and not FCST.search(cols[k]["h"])
                        and any(FCST.search(heads(hrows, len(hrows), x)) for x in range(width) if x != k))
        for c in best:
            vals, rp, cols = c["vals"], c["rper"], c["cols"]
            if rp in ("fy", "x"):
                continue
            for kd in (("oh", "ob", "op") if c["kind"] == "col" else (c["kind"],)):
                got = pick(kd, vals, kd if c["kind"] == "col" else None, cols)
                um = None
                if money and c["kind"] != "col":
                    # 매출 줄이 있는 표 — 매출이 맞은 칸이 이번·전년이다
                    mk = {nm: k for k, (nm, _u) in sorted(money.items(), reverse=True) if vals.get(k, 0) > 0}
                    # 칸 이름이 기간을 말하면 그쪽이 이긴다 — 도아건설의 전년 개별 매출 159,663 이 올해 연결 매출 160,155 와 우연히 붙었다
                    if any(a in mk and mk[a] != got[a] and (cols.get(got[a]) or {}).get("per") == a for a in ("cur", "prev") if a in got):
                        mk = {}
                    if "cur" in mk:
                        got = {**{a: b for a, b in got.items() if a == "fy"}, **mk}
                        um = money[mk["cur"]][1]
                if rp == "prev":
                    got = {"prev": got["cur"]} if "cur" in got else {}
                if not got or (kd != "op" and "cur" not in got and rp != "prev"):
                    continue
                if plan and not um and (cols.get(got.get("cur"), {}).get("per") != "cur" or not ("実績" in cols[got["cur"]]["h"] or named(got["cur"], cols))):
                    continue                            # 실적과 예상이 한 표에 있다 — 매출로 맞췄거나 칸 이름이 「当…実績」·그 결산기일 때만
                k = got.get("cur", got.get("prev"))
                if k is None:
                    continue
                u = um or unit(k, c["lab"], cols)
                if u is None and "cur" in revs_of and kd != "op":
                    # 단위 글이 딴 자리에 있다(재팬엔진 — 한 줄짜리 옆 표). 千円·百万円 가운데 매출과 크기가 맞는 쪽이 하나뿐이면 그것이다
                    fit = [x for x in (1e6, 1e3) if 0.2 <= vals[k] * x / max(1, revs_of["cur"]) <= (5 if kd == "oh" else 12)]
                    guess = fit[0] if len(fit) == 1 else None
                else:
                    guess = None
                rec = {"kind": {"oh": "受注高", "ob": "受注残高", "op": "期首残高"}[kd], "cur": None, "prev": None, "open": None, "rank": c["rank"],
                       "sum": 3 if c["rank"] == 3 else _cover(c["above"], k, vals[k]), "rev": None, "id": False, "unit": u is not None,
                       "co": [v for x, v in vals.items() if u is None and x != k and x in cols and cols[x]["met"] is None and v > 0],
                       "solo": bool(c["solo"] or (k in cols and cols[k]["solo"])), "q": bool(kd == "oh" and k in cols and cols[k]["q3"]), "before": bf[-60:], "bf": bf[-90:], "ti": ti}
                u = u or guess or 1e6
                for a in ("cur", "prev"):
                    if a in got:
                        rec[a] = vals[got[a]] * u
                if "fy" in got and kd == "ob":
                    rec["open"] = vals[got["fy"]] * u
                if "fy" in got and kd == "oh" and got["fy"] != got.get("cur"):
                    rec["fy"] = vals[got["fy"]] * u
                if kd == "op":
                    rec["open"], rec["cur"], rec["prev"] = rec["cur"], None, None
                    if rec["open"] is None:
                        continue
                # 같은 줄의 매출 칸, 또는 같은 표의 매출 줄
                if um:
                    rec["rev"] = True
                elif c["kind"] == "col":
                    rk = pick("rv", vals, "rv", cols).get("cur")
                    if c.get("need"):                   # 줄이 기간인 표 — 그 줄의 매출이 요약의 그 기간 매출과 맞아야 한다
                        if rk is None or rp not in revs_of or abs(vals[rk] * (unit(rk, c["lab"], cols) or u) - revs_of[rp]) > abs(revs_of[rp]) * 0.001 + 1.5e6:
                            continue
                        rec["rev"] = True
                    elif rk is not None and "cur" in revs_of:
                        rv = vals[rk] * (unit(rk, c["lab"], cols) or u)
                        rec["rev"] = abs(rv - revs_of["cur"]) <= abs(revs_of["cur"]) * 0.006
                        if abs(rv - revs_of["cur"]) <= 1.5e6:
                            rec["solo"] = False         # 매출이 연결과 백만 엔까지 같다 — 앞 제목의 個別 이 따라온 것이다(닛키 1963)
                        elif abs(rv - revs_of.get("prev", 0)) <= 1.5e6 and rec["cur"] and not rec["prev"]:
                            rec["cur"], rec["prev"], rec["rev"] = None, rec["cur"], None      # 매출이 전년 것이다 — 전년 표
                        # 기초 + 수주 − 매출 = 기말
                        a_ = {x: pick(x, vals, x, cols).get("cur") for x in ("op", "oh", "ob")}
                        if all(a_[x] is not None for x in a_):
                            o_, h_, b_ = (vals[a_[x]] for x in ("op", "oh", "ob"))
                            rec["id"] = abs(o_ + h_ - vals[rk] - b_) <= max(3, abs(b_) * 0.0005)
                elif revs and "cur" in revs_of and rec["cur"]:
                    rs = [v[k] * u for v, r_ in revs if k in v and r_ == rp]
                    if rs:
                        rec["rev"] = any(abs(v - revs_of["cur"]) <= abs(revs_of["cur"]) * 0.006 for v in rs)
                out.append(rec)
    # 전년 덩이(rper=prev)에서 온 것은 이번 덩이의 prev 로 붙인다
    for p_ in [r for r in out if r["cur"] is None and r["prev"] is not None]:
        m = next((r for r in out if r["kind"] == p_["kind"] and r["solo"] == p_["solo"] and r["cur"] is not None and r["prev"] is None
                  and 0 <= r["ti"] - p_["ti"] <= 3), None)
        if m:
            m["prev"] = p_["prev"]
    return [r for r in out if r["cur"] is not None or r["open"] is not None]


def orders_pick(tables_, texts, rev):
    """표에서 읽은 것 + 글에서 읽은 것 -> {"oh"|"ob"|"ohs"|"obs": {"cur", "prev", "open", "ev"}}. s 가 붙은 것은 개별(모회사만).

    같은 값(0.6% 안 — 억엔으로 적은 글과 백만엔 표)끼리 모아 증거가 센 쪽을 고른다. 서로 다른 값이 비슷한 힘으로 맞서면 안 담는다.
    rev = 이번 누계 연결 매출 — 수주가 매출의 1/20 도 안 되거나 스무 배가 넘으면 단위를 잘못 읽은 것이다."""
    out = {}
    close = lambda a, b: abs(a - b) <= max(abs(a), abs(b)) * 0.006                                # noqa: E731
    solo_vals = [r["cur"] for r in tables_ if r["solo"] and r["cur"]] + [r["v"] for r in texts if r.get("solo")]
    # 글이 말한 값이 개별(모회사만) 표의 합계와 같으면 개별이다 — 「当社の受注高は1兆4,444億円」. 매출이 연결과 맞은 표에도 있는 값이면 연결이다
    cons_vals = [r["cur"] for r in tables_ if not r["solo"] and r["cur"] and r["rev"]]
    same = lambda v, c: close(v, c) if round(v) % 10 ** 8 == 0 else abs(v - c) <= 1.5e6           # noqa: E731
    texts = [dict(r, solo=True) if not r.get("solo") and any(same(r["v"], r_["cur"]) for r_ in tables_ if r_["solo"] and r_["cur"] and r_["kind"] == r["kind"])
             and not any(close(r["v"], v) for v in cons_vals) else r for r in texts]
    old_ = lambda r: bool(re.search(r"従来の?(?:会計基準|会計処理|基準|方法)(?:による|に基づ)|旧(?:集計|会計|基準|定義|区分)[^。]{0,6}による", r.get("bf", "")))                # noqa: E731
    tables_ = [r for r in tables_ if not (old_(r) and any(x["kind"] == r["kind"] and x["solo"] == r["solo"] and not old_(x) and x["cur"] for x in tables_))]
    for kind, key in (("受注高", "oh"), ("受注残高", "ob")):
        for solo in (False, True):
            cs = []
            for r in tables_:
                if r["kind"] != kind or r["cur"] is None or r["q"]:
                    continue
                s = r["solo"] or any(abs(r["cur"] - v) <= 1.5e6 for v in solo_vals) and not r["rev"]
                if bool(s) != solo or (not solo and r["rev"] is False):
                    continue
                if not r["unit"] and any(o >= 100 and abs(o * 1e8 - x["v"]) <= 1e8 for o in r.get("co") or () for x in texts
                                         if x["kind"] == "受注高" and not x["q"] and bool(x.get("solo")) == solo):
                    r = dict(r, cur=r["cur"] * 100, prev=r["prev"] and r["prev"] * 100, open=r["open"] and r["open"] * 100, unit=True)
                if not r["unit"] and rev and not 0.2 <= r["cur"] / rev <= (5 if kind == "受注高" else 12):
                    continue                            # 단위를 못 찾은 표 — 크기가 매출과 맞을 때만
                w = 6 if r["rev"] and r["id"] else 5 if r["rev"] or r["id"] else 4 if r["sum"] == 2 and r["rank"] == 2 else 3 if r["sum"] >= 2 \
                    else 1 if r["rank"] == 2 else 0
                if w:
                    cs.append((r["cur"], r["prev"], r["open"], w, "표" + ("·매출" if r["rev"] else "·합" if r["sum"] else "")))
            for r in texts:
                if r["kind"] == kind and not r["q"] and bool(r.get("solo")) == solo:
                    if r.get("amb") and rev and r["v"] < rev * 0.8:
                        continue                        # 석 달치일지 모른다(TOWA 2021년 3분기 14,063 — 누계 매출 20,715)
                    cs.append((r["v"], r["prev"], None, 3 if r["sure"] else 2, "글"))
            lo, hi = (0.05, 20) if kind == "受注高" else (0.02, 60)
            if rev:
                # 누계 매출과 백만 엔까지 똑같은 수주·잔고는 매출 줄을 잘못 읽은 것이다(우연히 같을 일이 없다)
                cs = [c for c in cs if lo <= c[0] / rev <= hi and (abs(c[0] - rev) > 1.5e6 or rev < 1e9)]
            if not cs:
                continue
            groups = []
            for c in cs:
                g = next((g for g in groups if close(g[0][0], c[0])), None)
                if g is None:
                    groups.append([c])
                else:
                    g.append(c)

            def force(g):
                t = [c[3] for c in g if c[4] == "글"]
                b = [c[3] for c in g if c[4] != "글"]
                return max(b or [0]) + (max(t) if t else 0)
            groups.sort(key=lambda g: -force(g))
            if len(groups) > 1 and force(groups[0]) <= force(groups[1]):
                a, b = groups[0][0][0], groups[1][0][0]
                first = next((r for r in texts if r["kind"] == kind and not r["q"] and bool(r.get("solo")) == solo), None)
                if first and any(close(first["v"], g[0][0]) for g in groups[:2]):
                    groups.sort(key=lambda g: not close(g[0][0], first["v"]))        # 글이 말한 회사 전체
                elif max(a, b) > 1.02 * min(a, b):
                    continue
            g = groups[0]
            top = max(g, key=lambda c: (len(str(int(c[0])).rstrip("0")), c[3]))      # 같은 값이면 자릿수가 고운 쪽(억엔 표·글 < 백만엔 표)
            by = sorted(g, key=lambda c: -c[3])
            out[key + ("s" if solo else "")] = {
                "cur": top[0], "prev": next((c[1] for c in by if c[1]), None), "open": next((c[2] for c in by if c[2]), None),
                "ev": "+".join(sorted({c[4] for c in g}))}
        for k2 in ("oh", "ohs") if kind == "受注高" else ():
            fy = [r["fy"] for r in tables_ if r["kind"] == kind and r.get("fy") and k2 in out and r["cur"] and close(r["cur"], out[k2]["cur"])]
            if fy and max(fy) <= min(fy) * 1.001:
                out[k2]["fy"] = fy[0]                   # 지난 회계연도 한 해치 칸(요코가와브리지 1분기 표)
    # 석 달치 — 누계와 섞지 않고 따로 준다(글이 석 달치라고 밝힌 것 · 표의 第3四半期会計期間 칸)
    q3 = [r for r in texts if r["kind"] == "受注高" and r["q"] and not r.get("solo") and r["sure"]]
    if q3 and (not rev or 0.02 <= q3[0]["v"] / rev <= 20) and all(close(r["v"], q3[0]["v"]) for r in q3[1:]) \
            and ("oh" not in out or q3[0]["v"] < out["oh"]["cur"]):
        out["ohq"] = {"cur": q3[0]["v"], "prev": q3[0]["prev"], "open": None, "ev": "글·석달"}
    # 기초 잔고 칸(前期繰越) — 기말 잔고를 읽었을 때만 같은 범위로 붙인다
    for key in ("ob", "obs"):
        if key in out and out[key]["open"] is None:
            o = [r["open"] for r in tables_ if r["kind"] == "期首残高" and r["open"] and r["solo"] == key.endswith("s")]
            if o and max(o) <= min(o) * 1.001 and 0.2 <= o[0] / out[key]["cur"] <= 5:
                out[key]["open"] = o[0]
    return out


# ── 스스로 시험 ────────────────────────────────────────────────────

def _t(rows):
    return "<table>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>"


def _selftest():
    import zipfile as Z

    def zipped(*tbls):
        b = io.BytesIO()
        with Z.ZipFile(b, "w") as z:
            z.writestr("XBRLData/Attachment/qualitative.htm", "".join(tbls))
        return b.getvalue()

    # (가) 미쓰비시전기 꼴 — 海外計 는 빼고 연결합계로 맞춘다. 단위 百万円.
    a = "(地域別に関する情報） 顧客の所在地別に分類した売上高" + _t([
        ["", "前中間連結会計期間", "当中間連結会計期間"],
        ["", "外部顧客", "割合", "外部顧客", "割合"],
        ["日本", "1,285,251", "47.0％", "1,418,228", "45.4％"],
        ["北米", "425,875", "15.6％", "447,919", "14.3％"],
        ["アジア", "589,585", "21.6％", "742,652", "23.8％"],
        ["欧州", "381,696", "14.0％", "455,992", "14.6％"],
        ["その他", "50,097", "1.8％", "60,356", "1.9％"],
        ["海外計", "1,447,253", "53.0％", "1,706,919", "54.6％"],
        ["連結合計", "2,732,504", "100.0％", "3,125,147", "100.0％"],
        ["北米のうち、米国", "363,808", "13.3％", "384,729", "12.3％"]])
    sp = {("2026-04-01", "2026-09-30"): 3125147e6, ("2025-04-01", "2025-09-30"): 2732504e6}
    g = geo_from(tables(zipped(a)), sp)
    cur = g[("2026-04-01", "2026-09-30")]
    assert list(cur) == ["日本", "北米", "アジア", "欧州", "その他"], cur
    assert cur["日本"] == 1418228e6 and ("2025-04-01", "2025-09-30") in g

    # (나) 히타치건기 꼴 — 들여 쓴 아랫줄 + 내어 쓴 소계 -> 소계(큰 지역)를 남긴다.
    b = "販売先地域別の売上収益" + _t([
        ["", "前中間", "当中間", "前年比"],
        ["", "北米", "144,452", "22.1", "145,723", "20.9", "1,271", "0.9"],
        ["", "中南米", "15,582", "2.4", "26,200", "3.8", "10,618", "68.1"],
        ["米州", "", "160,034", "24.5", "171,923", "24.6", "11,889", "7.4"],
        ["欧州", "", "92,356", "14.1", "100,435", "14.4", "8,079", "8.7"],
        ["日本", "", "100,000", "15.3", "110,000", "15.8", "10,000", "10.0"],
        ["合計", "", "352,390", "100.0", "382,358", "100.0", "29,968", "8.5"]])
    g = geo_from(tables(zipped(b)), {("2026-04-01", "2026-09-30"): 382358e6})
    assert list(g[("2026-04-01", "2026-09-30")]) == ["米州", "欧州", "日本"], g

    # (다) 고마쓰 꼴 — 지역이 가로. 건설기계 부문 표(합이 연결과 안 맞음)는 버린다.
    c1 = "建設機械・車両部門の地域別売上高" + _t([
        ["", "前中間", "当中間"], ["米州", "799,064", "1,028,199"], ["日本", "141,583", "136,050"]])
    c2 = "【地域別情報】" + _t([
        ["", "米州", "欧州・ アフリカ・ 中近東", "オセアニア・ アジア※・ CIS", "日本", "連結"],
        ["前中間連結会計期間", "853,908", "352,436", "500,071", "185,172", "1,891,587"],
        ["当中間連結会計期間", "1,080,280", "392,399", "499,903", "186,057", "2,158,639"]])
    g = geo_from(tables(zipped(c1, c2)), {("2026-04-01", "2026-09-30"): 2158639e6,
                                          ("2025-04-01", "2025-09-30"): 1891587e6})
    cur = g[("2026-04-01", "2026-09-30")]
    assert len(cur) == 4 and cur["日本"] == 186057e6, cur
    assert g[("2025-04-01", "2025-09-30")]["米州"] == 853908e6

    # (라) 억엔 단위(다케다) · 증감 칸은 합이 안 맞아 저절로 빠진다
    d = "地域別売上収益 ( 単位 : 億円 )" + _t([
        ["売上収益:", "前年同期", "当期", "増減額"],
        ["日本", "2,191", "2,139", "△52"], ["米国", "10,919", "11,307", "388"],
        ["その他", "9,085", "10,624", "1,539"], ["合計", "22,195", "24,070", "1,875"]])
    g = geo_from(tables(zipped(d)), {("2026-04-01", "2026-09-30"): 2407000e6})
    assert g[("2026-04-01", "2026-09-30")]["米国"] == 11307e8, g

    # (마) 사업부 표는 지역이 아니다 — 앞글에 「地域」 이 있어도 이름이 지역이 아니면 안 읽는다
    e = "地域別に関する情報" + _t([["", "前", "当"], ["消化器系疾患", "6,928", "7,768"],
                                ["希少疾患", "3,805", "3,957"], ["合計", "10,733", "11,725"]])
    assert not geo_from(tables(zipped(e)), {("2026-04-01", "2026-09-30"): 11725e6})

    # (바) 수주 — 마키노 꼴(당기 금액 + 구성비 + 전년비) / 구덴코 꼴(전기·당기·증감)
    f1 = "受注及び販売の状況 １．受注の状況" + _t([
        ["受注高", "（百万円未満切捨て）"], ["セグメントの名称", "当中間連結会計期間", "前年同期比"],
        ["金額", "比率（%）", "比率（%）"], ["Ⅰ", "37,147", "20.9", "+59.7"], ["Ⅱ", "78,237", "44.0", "+26.0"],
        ["Ⅲ", "62,555", "35.1", "+52.0"], ["合計", "177,939", "100.0", "+42.2"]])
    f2 = "②工事受注高" + _t([
        ["期 別 部門別", "前中間連結会計期間", "", "当中間連結会計期間", "", "比較増減", ""],
        ["", "金額(百万円)", "構成比(%)", "金額(百万円)", "構成比(%)", "金額(百万円)", "増減(%)"],
        ["配電線工事", "27,875", "10.1", "29,516", "10.6", "1,640", "5.9"],
        ["屋内線工事", "157,715", "57.3", "145,829", "52.4", "△11,885", "△7.5"],
        ["空調管工事", "89,666", "32.6", "103,060", "37.0", "13,394", "14.9"],
        ["合計", "275,256", "100", "278,405", "100", "3,149", "1.1"]])
    f3 = "⑥通期の売上高・工事受注高の予想" + _t([["部門別", "売上高", "工事受注高"], ["合計", "500,000", "495,000"]])
    o = orders_from(tables(zipped(f1, f2, f3)))
    assert len(o) == 2, o
    assert (o[0]["prev"], o[0]["cur"]) == (None, 177939), o[0]
    assert (o[1]["prev"], o[1]["cur"]) == (275256, 278405), o[1]
    n = _selftest_orders()
    # (사) 지역 둘째 규칙 — 부문 × 지역 표 · 지역이 가로로 선 표 · 海外売上高 표 · 소재지 표
    h1 = {("2022-04-01", "2022-09-30"): 607760e6, ("2021-04-01", "2021-09-30"): 560000e6}
    t1 = "顧客との契約から生じる収益を分解した情報 当第２四半期連結累計期間" + _t([
        ["", "住宅", "環境・ライフライン", "高機能プラスチックス", "メディカル", "その他", "計"],
        ["日本", "250,000", "90,000", "50,000", "20,000", "4,872", "414,872"], ["北米", "0", "3,000", "40,000", "20,000", "81", "63,081"],
        ["欧州", "0", "5,000", "30,000", "8,000", "207", "43,207"], ["中国", "0", "1,000", "42,000", "0", "290", "43,290"],
        ["アジア", "0", "6,000", "30,000", "0", "800", "36,800"], ["その他", "0", "500", "6,000", "0", "10", "6,510"],
        ["外部顧客への売上高", "250,000", "105,500", "198,000", "48,000", "6,260", "607,760"]])
    a_, b_ = geo_second(tables(zipped(t1)), h1)
    assert a_ == {("2022-04-01", "2022-09-30"): {"日本": 414872e6, "北米": 63081e6, "欧州": 43207e6, "中国": 43290e6, "アジア": 36800e6, "その他": 6510e6}} and not b_, (a_, b_)
    t2 = "所在地別セグメント情報 前第２四半期連結累計期間" + _t([
        ["", "日本", "北米", "欧州", "アジア", "その他の地域", "計", "消去", "連結"],
        ["外部顧客への売上収益", "1,129,949", "4,192,771", "318,832", "1,848,097", "376,196", "7,865,845", "－", "7,865,845"]])
    t3 = "当第２四半期連結累計期間" + _t([
        ["", "日本", "北米", "欧州", "アジア", "その他の地域", "計", "消去", "連結"],
        ["外部顧客への売上収益", "1,212,399", "4,184,239", "291,376", "1,677,663", "359,679", "7,725,356", "－", "7,725,356"]])
    a_, b_ = geo_second(tables(zipped(t2, t3)), {("2019-04-01", "2019-09-30"): 7725356e6, ("2018-04-01", "2018-09-30"): 7865845e6})
    assert not a_ and len(b_) == 2 and b_[("2019-04-01", "2019-09-30")]["北米"] == 4184239e6, (a_, b_)      # 제목은 앞 표에만 있다
    t4 = "海外売上高" + _t([
        ["", "アジア", "北米", "その他の地域", "計"], ["Ⅰ 海外売上高（百万円）", "12,000", "8,000", "1,000", "21,000"],
        ["Ⅱ 連結売上高（百万円）", "", "", "", "60,000"], ["Ⅲ 連結売上高に占める海外売上高の割合（％）", "20.0", "13.3", "1.7", "35.0"]])
    a_, b_ = geo_second(tables(zipped(t4)), {("2026-04-01", "2026-06-30"): 60000e6})
    assert a_ == {("2026-04-01", "2026-06-30"): {"日本": 39000e6, "アジア": 12000e6, "北米": 8000e6, "その他の地域": 1000e6}} or \
        a_.get(("2026-04-01", "2026-06-30"), {}).get("日本") == 39000e6, a_
    assert geo_second(tables(zipped(t4)), {("2026-04-01", "2026-06-30"): 66000e6})[0] == {}                 # 연결 매출이 요약과 다르면 안 담는다
    print(f"geojp 스스로 시험: 통과 (6꼴 + 지역 둘째 규칙 3꼴 + 수주 글·표 {n}가지)")


def _selftest_orders():
    """수주 둘째 규칙 — 값은 모두 실제 결산단신에서 옮긴 것(줄은 줄였다)."""
    f = lambda t, **k: [(r["kind"], r["v"] / 1e6, r["prev"] and r["prev"] / 1e6, r["q"], bool(r.get("solo")))  # noqa: E731
                        for r in orders_text(t, **k)]
    n = 0
    # (1) 글 — 회사 전체 누계
    for t, want in (
        ("これらの事業戦略を確実に実行した結果、当期の連結受注額は204,019百万円（前期比17.6%減）、連結売上高は227,994百万円（前期比0.2%増）となりました。",
         [("受注高", 204019, None, False, False)]),
        ("この結果、受注高は6,587億1千8百万円（前期比1.2％増）、売上高は6,023億7千7百万円となりました。", [("受注高", 658718, None, False, False)]),
        ("当中間連結会計期間の受注高は86,101百万円（前年同期は75,047百万円）、受注残高は1,234億円となりました。",
         [("受注高", 86101, 75047, False, False), ("受注残高", 123400, None, False, False)]),
        # 석 달치는 따로 표시한다
        ("当第３四半期連結会計期間の受注高は12,345百万円となりました。", [("受注高", 12345, None, True, False)]),
        # 늘어난 폭은 값이 아니다
        ("受注高は前年同期比1,200百万円増加の9,800百万円となりました。", [("受注高", 9800, None, False, False)]),
        # 사업부·업계 통계·예상은 안 담는다
        ("建設事業におきましては、受注高は1,000億円となりました。", []),
        ("セグメントごとの業績は次のとおりであります。\n（産業機械事業）\n受注高は32,100百万円（前年同期比5.0％増）となりました。", []),
        ("日本工作機械工業会の受注額は1兆4,768億円となりました。", []),
        ("通期の受注高は5,000億円を予想しております。", []),
        # 연결 결산단신 안의 개별 문장 — 달라고 할 때만, 표시를 달아서
        ("当社グループの売上高は100億円となりました。\n当社単体における総受注高は97,453百万円となりました。", []),
    ):
        got = f(t)
        assert got == want, (t, got)
        n += 1
    got = f("当社グループの売上高は100億円となりました。\n当社単体における総受注高は97,453百万円となりました。", solo=True)
    assert got == [("受注高", 97453, None, False, True)], got
    n += 1

    def pk(before, rows, spans, texts=()):
        w = max(len(r) for r in rows)
        t = orders_tbl([(before, [list(r) + [""] * (w - len(r)) for r in rows])], spans)
        cs = max(spans, key=lambda s_: s_[1]) if spans else None
        r = orders_pick(t, list(texts), spans.get(cs))
        return {k: tuple(v[x] and round(v[x] / 1e6, 3) for x in ("cur", "prev", "open")) for k, v in r.items()}
    h1 = {("2026-04-01", "2026-09-30"): 64836e6, ("2025-04-01", "2025-09-30"): 73051e6}
    # (2) 칸 이름에 当·前 이 없는 표(파인덱스) — 단위는 칸 이름의 千円
    r = pk("② 受注状況 当第３四半期連結累計期間の受注状況は、次のとおりであります。", [
        ["事業部門", "受注高（千円）", "前年同期比（％）", "受注残高（千円）", "前年同期比（％）"],
        ["医療ビジネス", "2,753,874", "85.1", "1,986,196", "112.9"], ["公共ビジネス", "140,079", "95.8", "108,286", "96.1"],
        ["ヘルステックビジネス", "60,805", "98.3", "30,000", "253.8"], ["合計", "2,954,759", "85.8", "2,124,483", "112.8"]],
        {("2026-01-01", "2026-09-30"): 4297e6})
    assert r == {"oh": (2954.759, None, None), "ob": (2124.483, None, None)}, r
    # (3) 계 → 조정액 → 합계, 같은 표의 매출이 요약과 맞는다(ピーエス) — 計(91,137)가 아니라 合計(86,101)
    r = pk("受注・売上・利益の状況", [
        ["区分", "", "前中間連結会計期間(自 2025年４月１日 至 2025年９月30日)", "", "当中間連結会計期間(自 2026年４月１日 至 2026年９月30日)", ""],
        ["", "", "金額(百万円)", "構成比 (％)", "金額(百万円)", "構成比 (％)"],
        ["受 注 高", "土木事業", "36,363", "45.0", "24,364", "26.8"], ["", "建築事業", "35,382", "43.7", "55,510", "60.9"],
        ["", "関係会社事業", "8,995", "11.1", "11,058", "12.1"], ["", "その他事業", "185", "0.2", "203", "0.2"],
        ["", "計", "80,927", "100.0", "91,137", "100.0"], ["", "調整額", "△5,879", "－", "△5,036", "－"],
        ["", "合計", "75,047", "－", "86,101", "－"],
        ["売 上 高", "土木事業", "38,012", "48.5", "34,335", "49.1"], ["", "建築事業", "31,785", "40.5", "26,278", "37.6"],
        ["", "計", "78,410", "100.0", "69,877", "100.0"], ["", "調整額", "△5,359", "－", "△5,041", "－"],
        ["", "合計", "73,051", "－", "64,836", "－"]], h1)
    assert r == {"oh": (86101, 75047, None)}, r
    # (4) 기초잔고 | 수주 | 매출 | 기말잔고 — 소계가 여럿(닛키) → 매출이 요약과 맞는 合計, 기초잔고는 지난 회계연도 말
    r = pk("(参考) 受注高、売上高及び受注残高 (単位：百万円)", [
        ["区分", "前連結会計年度末受注残高", "当中間連結会計期間受注高", "当中間連結会計期間売上高", "当中間連結会計期間末受注残高"],
        ["石油・ガス関係", "5,766", "18,385", "8,905", "15,247"], ["その他", "111,438", "17,512", "55,039", "73,911"],
        ["計", "117,204", "35,897", "63,944", "89,158"], ["国内計", "210,045", "40,976", "81,946", "169,075"],
        ["海外計", "1,033,912", "330,676", "296,268", "1,065,346"], ["機能材製造事業", "8,660", "27,243", "26,530", "9,301"],
        ["その他の事業", "835", "5,248", "1,963", "4,208"], ["合計", "1,253,452", "404,145", "406,708", "1,247,932"]],
        {("2024-04-01", "2024-09-30"): 406708e6})
    assert r == {"oh": (404145, None, None), "ob": (1247932, None, 1253452)}, r
    # (5) 개별 표(五洋) — 토목 계(186,747)도 전체 계(367,078)도 아닌 合計, 그리고 연결로 내놓지 않는다
    rows = [["", "", "", "前中間期（25.4.1～25.9.30）", "当中間期（26.4.1～26.9.30）", "増減（△）金額"],
            ["建設事業", "土木", "国内計", "125,809", "171,914", "46,105"], ["", "", "海 外", "172,381", "14,832", "△157,548"],
            ["", "", "計", "298,190", "186,747", "△111,443"], ["", "建築", "国内計", "157,062", "134,127", "△22,935"],
            ["", "", "海 外", "4,352", "46,204", "41,851"], ["", "", "計", "161,415", "180,331", "18,916"],
            ["", "合計", "国内計", "282,872", "306,042", "23,169"], ["", "", "海 外", "176,733", "61,036", "△115,697"],
            ["", "", "計", "459,606", "367,078", "△92,527"], ["", "", "そ の 他", "152", "154", "2"],
            ["", "", "合 計", "459,758", "367,233", "△92,525"]]
    h2 = {("2026-04-01", "2026-09-30"): 397980e6}
    r = pk("（２）第２四半期（中間期）個別受注高・売上高・繰越高の状況 ①受注高 （単位：百万円）", rows, h2)
    assert r == {"ohs": (367233, 459758, None)}, r
    # (6) 줄 이름이 受注高, 억엔 표 — 매출이 맞는 칸이 이번·전년이고, 통기 실적·예상 칸은 안 본다(大成)
    r = pk("2027年３月期連結業績予想の概要 （単位：億円）", [
        ["", "中間会計期間", "", "", "通 期", "", ""], ["", "前期実績", "当期実績", "対前期", "前期実績", "当初予想", "修正予想"],
        ["受注高", "11,733", "11,357", "△375", "24,362", "23,300", "23,600"], ["土木事業", "2,142", "3,809", "1,667", "7,200", "7,000", "7,200"],
        ["売上高", "9,078", "10,759", "1,680", "20,890", "24,200", "24,200"]],
        {("2026-04-01", "2026-09-30"): 1075919e6, ("2025-04-01", "2025-09-30"): 907839e6})
    assert r == {"oh": (1135700, 1173300, None)}, r
    # (7) 덩이 셋(수주·매출·잔고)이 세로로 — 지난 연간 칸은 기초잔고로만(横河ブリッジ)
    r = pk("３．その他 売上高、受注高及び受注残高（連結）", [
        ["期 別", "", "前中間連結会計期間", "当中間連結会計期間", "増 減 （△印は減）", "前連結会計年度"],
        ["区 分", "", "金 額(百万円)", "金 額(百万円)", "金 額(百万円)", "金 額(百万円)"],
        ["売 上 高", "橋梁事業", "37,697", "48,155", "10,458", "78,110"], ["", "その他", "31,832", "39,019", "7,187", "65,767"],
        ["", "合 計", "69,529", "87,174", "17,644", "143,877"],
        ["受 注 高", "橋梁事業", "38,509", "26,876", "△11,633", "83,135"], ["", "その他", "32,082", "43,398", "11,316", "73,232"],
        ["", "合 計", "70,591", "70,274", "△316", "156,367"],
        ["受 注 残 高", "橋梁事業", "130,526", "158,205", "27,679", "179,485"], ["", "その他", "67,067", "87,128", "20,061", "82,501"],
        ["", "合 計", "197,593", "245,333", "47,740", "261,986"]],
        {("2026-04-01", "2026-09-30"): 87174e6, ("2025-04-01", "2025-09-30"): 69529e6})
    assert r == {"oh": (70274, 70591, None), "ob": (245333, 197593, 261986)}, r
    # (8) 예상 표 · 판매 표 · 매출이 요약과 안 맞는 표(부문·개별)는 안 담는다
    assert pk("⑥通期の受注高の予想", [["部門別", "受注高"], ["合計", "495,000"]], h1) == {}
    assert pk("販売の状況", [["区分", "当中間連結会計期間(百万円)"], ["甲", "30,000"], ["乙", "34,836"], ["合計", "64,836"]], h1) == {}
    assert pk("受注及び売上の状況", [["区分", "受注高(百万円)", "売上高(百万円)"], ["甲", "20,000", "15,000"], ["乙", "10,000", "9,000"],
                                 ["合計", "30,000", "24,000"]], h1) == {}
    # (9) 문단을 표 칸에 넣은 문서 — 글로 읽는다
    import zipfile as Z
    b = io.BytesIO()
    with Z.ZipFile(b, "w") as z:
        z.writestr("XBRLData/Attachment/qualitative.htm", "<p>（１）経営成績\r\nに関する説明</p><table><tr><td>この結果、当中間連結会計期間の受注高は86,101百万円"
                   "（前年同期比14.7％増）、売上高は64,836百万円（前年同期比11.2％減）となりました。</td></tr></table>"
                   "<table><tr><td>受注高</td><td>1,234</td></tr></table>")
    assert f(text_of(b.getvalue())) == [("受注高", 86101, None, False, False)], text_of(b.getvalue())
    n += 9
    # (10) 매출이 드러낸 회사 전체 — 부문 이야기 뒤의 「その結果」 문장은 매출이 연결과 자릿수까지 같을 때만(日本ギア 6356)
    t = ("セグメントごとの業績は次のとおりであります。\nバルブ・アクチュエータにつきましては、受注は減少いたしました。\nその結果、当事業年度の受注高は95億93百万円（前事業年度比2.0％増）、"
         "売上高は95億55百万円（同0.7％減）となりました。また、当事業年度末の受注残高は、46億1百万円となりました。")
    assert f(t) == [] and f(t, rev=9000e6) == [], f(t)
    assert f(t, rev=9555e6) == [("受注高", 9593, None, False, False), ("受注残高", 4601, None, False, False)], f(t, rev=9555e6)
    # 부문 이름이 낱말에 바로 붙었으면 매출이 맞아도 안 담는다
    assert f("建設事業の受注高は95億93百万円、当社グループの売上高は95億55百万円となりました。", rev=9555e6) == []
    # (11) 같은 문장의 受注残高 · 내년 예상 문장 · 사이가 벌어진 숫자 · 글로 풀린 표 줄
    assert f("セグメントの業績は次のとおりであります。\nその結果、当中間連結会計期間における当社グループの受注高は21,042百万円（前年同期比11.5％増）、受注残高は13,631百万円となりました。") == [
        ("受注高", 21042, None, False, False), ("受注残高", 13631, None, False, False)]
    assert f("第73期（2027年３月期）の連結業績につきましては、受注高は7,700億円（前期比5.2％減）、営業利益は560億円を見込んでおります。") == []
    assert f("以上の結果、受注高は8 ,457百万円となりました。") == [("受注高", 8457, None, False, False)]
    assert f("受注残94億円91億円△3億円") == []
    # (12) 문장에 적힌 매출이 연결과 다르면 사업부 문장이다(8023) — orders_of 가 버린다
    src = "売上高は74億11百万円（前期比96.1％）、受注高は83億78百万円となりました"
    assert says_rev(_nfkc(src), [9085e6]) is False and says_rev(_nfkc(src), [7411e6]) is True and says_rev("受注高は83億円", [9085e6]) is None
    n += 4

    def pk2(tbls, spans, txt=""):
        ts = [(b_, [list(r) + [""] * (max(len(x) for x in rows) - len(r)) for r in rows]) for b_, rows in tbls]
        cs = max(spans, key=lambda s_: s_[1])
        r = orders_pick(orders_tbl(ts, spans), orders_text(txt, solo=True, rev=spans[cs]), spans[cs])
        return {k: tuple(v[x] and round(v[x] / 1e6, 3) for x in ("cur", "prev", "open")) for k, v in r.items()}
    # (13) 제목 「個別受注の概況」 은 뒤 표까지 간다 — 표 사이 「（注）1.…」 의 번호는 제목이 아니다(佐藤渡辺 1807). 연결은 글에서
    r = pk2([("３．その他 四半期個別受注の概況 個別受注実績", [["", "受注高", ""], ["", "百万円", "％"], ["2024年３月期第１四半期", "10,928", "52.2"], ["2023年３月期第１四半期", "7,178", "△24.4"]]),
             ("（注） １．受注高は当該四半期までの累計額であります。 ２．パーセント表示は、前年同四半期比増減率であります。 受注実績内訳", [
                 ["", "", "前第１四半期", "", "当第１四半期", ""], ["", "", "（自 2022年４月１日", "", "（自 2023年４月１日", ""], ["", "", "至 2022年６月30日）", "", "至 2023年６月30日）", ""],
                 ["工事部門", "", "百万円", "％", "百万円", "％"], ["", "舗装工事", "5,154", "(71.8)", "8,810", "(80.6)"], ["", "土木工事等", "1,255", "(17.5)", "1,234", "(11.3)"],
                 ["", "計", "6,409", "(89.3)", "10,045", "(91.9)"], ["製品等販売部門", "", "768", "(10.7)", "883", "(8.1)"], ["合計", "", "7,178", "(100)", "10,928", "(100)"]])],
            {("2023-04-01", "2023-06-30"): 6478e6}, "当第１四半期連結累計期間の経営成績につきましては、受注高は115億２千３百万円（前年同期比55.1％増）、売上高は64億７千８百万円となりました。")
    assert r.get("oh") == (11523, None, None) and r.get("ohs", (0,))[0] == 10928, r
    # (14) 전년 표와 올해 표가 기간 제목만 달리 이어진다(후지 6134) — 두 해 매출이 0.3% 차이라 매출로는 못 가른다
    hd = ["セグメントの名称", "受注高 (百万円)", "売上高 (百万円)", "受注残高 (百万円)"]
    r = pk2([("（２）受注及び販売の状況 前連結会計年度（自 2023年４月１日 至 2024年３月31日）", [hd, ["ロボット", "104,005", "114,596", "34,536"], ["その他", "12,204", "12,463", "7,309"], ["合計", "116,209", "127,059", "41,845"]]),
             ("当連結会計年度（自 2024年４月１日 至 2025年３月31日）", [hd, ["ロボット", "112,868", "114,157", "33,246"], ["その他", "11,020", "13,230", "5,100"], ["合計", "123,888", "127,387", "38,346"]])],
            {("2024-04-01", "2025-03-31"): 127387e6, ("2023-04-01", "2024-03-31"): 127059e6})
    assert r == {"oh": (123888, 116209, None), "ob": (38346, 41845, None)}, r
    # (15) 글(백만 엔까지)의 연결 수주와 0.5% 차이 나는 개별 표 — 둘은 다른 숫자다(鉄建 1815)
    r = pk2([("５．個別受注高、完成工事高及び繰越工事高の状況 （単位：百万円）", [["区分", "受注高", "完成工事高"], ["土木", "89,024", "80,000"], ["建築", "100,000", "95,000"], ["合計", "189,024", "175,000"]])],
            {("2023-04-01", "2024-03-31"): 183586e6}, "業績面につきましては、当連結会計年度の受注高は190,048百万円（前連結会計年度比0.5％増）、売上高は183,586百万円となりました。")
    assert r.get("oh") == (190048, None, None) and r.get("ohs", (0,))[0] == 189024, r

    def pdf(txt, spans):
        """PDF 줄 「왼쪽-오른쪽:글자 …」 들 -> 읽은 것. 실제 결산단신에서 옮긴 자리다."""
        tb, _t = pdf_tables2([[(int(a), int(b), c) for a, b, c in re.findall(r"(\d+)-(\d+):(\S+)", x)] for x in txt.strip().split("\n")])
        r = orders_pick(orders_tbl(tb, spans), [], spans[max(spans, key=lambda s_: s_[1])])
        return {k: tuple(v[x] and round(v[x] / 1e6) for x in ("cur", "prev", "open")) for k, v in r.items()}
    # (16) 벌려 쓴 이름 · 떨어져 나온 긴소리표 「ー」 · 제목 번호 · 合計 자리의 「連結」 · 옆에 선 예상 칸(積水ハウス 1928)
    r = pdf("""64-77:(3) 82-109:受注高
473-536:(単位：百万円)
207-261:2018年１月期 287-341:2019年１月期 359-399:前期比(%) 410-482:2020年１月期予想 494-534:当期比(%)
62-71:型 96-105:小 168-177:計 238-269:825,873 318-349:811,501 377-399:△1.7 453-484:858,000 521-534:5.7
62-71:ス 81-90:リ 98-107:フ 115-124:ォ 132-141:ー 149-158:ム 166-175:事 183-192:業 238-269:137,835 318-349:148,417 386-399:7.7 453-484:154,000 521-534:3.8
62-71:ト
62-71:ッ 81-90:不 96-105:動 110-119:産 125-134:フ 139-148:ィ 154-163:ー 168-177:事 183-192:業 238-269:489,891 318-349:514,035 386-399:4.9 453-484:539,000 521-534:4.9
62-71:型 96-105:小 168-177:計 238-269:627,726 318-349:662,453 386-399:5.5 453-484:693,000 521-534:4.6
62-71:型 96-105:小 168-177:計 238-269:398,739 318-349:388,637 377-399:△2.5 453-484:378,000 512-534:△2.7
59-68:国 100-109:際 141-150:事 182-192:業 238-269:316,441 318-349:237,535 372-399:△24.9 453-484:369,000 516-534:55.3
59-68:そ 121-130:の 183-192:他 242-269:75,369 322-349:77,429 386-399:2.7 453-484:142,000 516-534:83.4
59-68:連 183-192:結 229-269:2,244,150 309-349:2,177,557 377-399:△3.0 444-484:2,440,000 516-534:12.1
64-77:(4) 82-118:受注残高
473-536:(単位：百万円)
207-261:2018年１月期 287-341:2019年１月期 359-399:前期比(%) 410-482:2020年１月期予想 494-534:当期比(%)
62-71:型 96-105:小 168-177:計 238-269:598,912 318-349:636,407 386-399:6.3 453-484:666,408 521-534:4.7
62-71:ッ 81-90:不 96-105:動 110-119:産 125-134:フ 139-148:ィ 154-163:ー 168-177:事 183-192:業 260-269:－ 340-349:－ 390-399:－ 475-484:－ 525-534:－
59-68:そ 121-130:の 183-192:他 238-269:379,689 318-349:359,435 381-399:10.1 453-484:402,434 521-534:7.5
59-68:連 183-192:結 238-269:978,601 318-349:995,842 386-399:1.8 444-484:1,068,842 521-534:7.3""",
            {("2018-02-01", "2019-01-31"): 2160316e6, ("2017-02-01", "2018-01-31"): 2159363e6})
    assert r["oh"][:2] == (2177557, 2244150) and r["ob"][0] == 995842, r
    # (17) 표 가운데 다시 나오는 머리글(宮地 3431) — 잔고 표의 칸 이름은 제 머리글에서. 지난 회계연도 칸은 기초 잔고
    r = pdf("""69-78:② 87-132:受注の状況
78-123:（受注高）
174-282:前第２四半期連結累計期間 299-407:当第２四半期連結累計期間 447-510:前連結会計年度
81-153:セグメントの名称 182-191:至 200-272:2018年９月30日） 307-316:至 325-397:2019年９月30日） 432-442:至 450-522:2019年３月31日）
196-214:金額 254-281:構成比 322-340:金額 380-407:構成比 447-465:金額 505-532:構成比
187-223:（千円） 254-281:（％） 312-348:（千円） 380-407:（％） 438-474:（千円） 505-532:（％）
72-162:宮地エンジニアリング 191-236:20,272,096 263-281:56.9 316-361:14,517,733 388-406:65.0 442-486:33,006,935 514-531:62.2
74-160:エム・エムブリッジ 191-236:15,380,206 263-281:43.1 321-361:7,806,588 388-406:35.0 442-486:20,021,125 514-531:37.8
108-126:合計 191-236:35,652,303 258-281:100.0 316-361:22,324,322 384-406:100.0 442-486:53,028,060 509-531:100.0
78-132:（受注残高）
169-286:前第２四半期連結会計期間末 294-412:当第２四半期連結会計期間末 442-514:前連結会計年度末
187-268:（2018年９月30日） 312-394:（2019年９月30日） 438-519:（2019年３月31日）
81-153:セグメントの名称
196-214:金額 254-281:構成比 322-340:金額 380-407:構成比 447-465:金額 505-532:構成比
72-162:宮地エンジニアリング 191-236:58,294,316 263-281:62.6 316-361:48,581,476 388-406:64.6 442-486:53,408,495 514-531:64.4
74-160:エム・エムブリッジ 191-236:35,240,581 263-281:37.7 316-361:26,537,974 388-406:35.3 442-486:29,565,951 514-531:35.6
108-126:合計 191-236:93,534,897 258-281:100.0 316-361:75,119,450 384-406:100.0 442-486:82,974,446 509-531:100.0""",
            {("2019-04-01", "2019-09-30"): 30179e6, ("2018-04-01", "2018-09-30"): 24126e6})
    assert r == {"oh": (22324, 35652, None), "ob": (75119, 93535, 82974)}, r
    # (18) 줄이 기간이고 칸이 종류인 표 — 같은 줄의 매출이 요약과 맞을 때만. 이어지는 잔고 줄은 제 머리글(当期首 | 当期末 | 増減)로(三機工業 1961)
    t = """449-521:（単位：百万円）
175-202:受注高 250-277:売上高 307-370:営業損失（△）
86-140:当第１四半期
194-221:50,885 269-296:35,252 349-371:△242
86-140:連結累計期間
86-140:前第１四半期
194-221:38,209 269-296:32,933 349-371:△960
86-140:連結累計期間
100-109:増 118-127:減 194-221:12,676 274-296:2,319 358-371:718
100-127:増減率 199-221:33.2% 278-296:7.0% 334-343:―
311-365:当期首からの
175-202:当期首 250-277:当期末 400-427:増減率
329-347:増減
91-136:繰越受注高 190-221:144,712 265-296:160,345 344-371:15,632 424-446:10.8%"""
    r = pdf(t, {("2018-04-01", "2018-06-30"): 35252e6, ("2017-04-01", "2017-06-30"): 32933e6})
    assert r["oh"][:2] == (50885, 38209) and r["ob"][0] == 160345, r
    assert "oh" not in pdf(t, {("2018-04-01", "2018-06-30"): 40000e6, ("2017-04-01", "2017-06-30"): 39000e6})
    # (19) 기간마다 아래로 쌓은 표 — 같은 칸 이름이 되풀이돼도 앞 덩이의 기간이 전년이다(FUJI 6134)
    r = pdf("""77-185:（１）受注及び販売の状況
95-221:前第２四半期連結累計期間（自 230-302:平成27年４月１日 311-320:至 329-410:平成27年９月30日）
204-231:受注高 265-292:構成比 325-352:売上高 386-413:構成比 442-478:受注残高 508-535:構成比
80-152:セグメントの名称
199-236:(百万円) 269-287:(％) 321-357:(百万円) 391-409:(％) 442-478:(百万円) 512-530:(％)
64-163:ロボットソリューション 208-235:36,111 275-293:81.3 330-357:37,403 397-415:82.6 451-478:10,396 518-536:53.4
64-100:工作機械 213-236:8,285 275-293:18.7 334-357:7,880 397-415:17.4 456-478:9,057 518-536:46.6
107-125:合計 208-235:44,397 271-293:100.0 330-357:45,284 392-415:100.0 451-478:19,454 514-536:100.0
95-221:当第２四半期連結累計期間（自 230-302:平成28年４月１日 311-320:至 329-410:平成28年９月30日）
204-231:受注高 265-292:構成比 325-352:売上高 386-413:構成比 442-478:受注残高 508-535:構成比
80-152:セグメントの名称
199-236:(百万円) 269-287:(％) 321-357:(百万円) 391-409:(％) 442-478:(百万円) 512-530:(％)
64-163:ロボットソリューション 208-235:38,650 275-293:87.1 330-357:36,879 397-415:86.9 451-478:11,082 518-536:60.5
64-100:工作機械 213-236:5,724 275-293:12.9 334-357:5,525 397-415:13.1 456-478:7,239 518-536:39.5
107-125:合計 208-235:44,375 271-293:100.0 330-357:42,404 392-415:100.0 451-478:18,321 514-536:100.0""",
            {("2016-04-01", "2016-09-30"): 42404e6, ("2015-04-01", "2015-09-30"): 45284e6})
    assert r == {"oh": (44375, 44397, None), "ob": (18321, 19454, None)}, r
    # (20) 앞 표에 이어 붙은 「◆繰越工事高」 표의 관공서 칸(13,187)을 앞 제목의 종류로 읽지 않는다(北野建設 1866)
    r = pdf("""82-136:◆受注工事高
100-118:期別 201-219:区分 281-326:特命（％） 375-420:競争（％） 473-509:計（％）
192-228:建築工事 323-341:27.1 417-435:72.9 506-529:100.0
192-228:土木工事 328-341:3.4 417-435:96.6 506-529:100.0
205-214:計 323-341:16.5 417-435:83.5 506-529:100.0
82-136:◆完成工事高
100-118:期別 201-219:区分 268-340:官公庁（百万円） 366-429:民間（百万円） 460-523:合計（百万円）
192-228:建築工事 319-341:1,638 412-435:9,360 502-529:10,998
192-228:土木工事 319-341:1,700 421-435:435 506-529:2,136
205-214:計 319-341:3,338 412-435:9,795 502-529:13,134
82-244:◆繰越工事高（令和３年６月30日現在）
106-124:区分 199-271:官公庁（百万円） 324-387:民間（百万円） 444-507:合計（百万円）
97-133:建築工事 254-277:2,776 370-397:28,028 490-517:30,805
97-133:土木工事 250-277:10,410 383-397:883 490-517:11,294
111-120:計 250-277:13,187 370-397:28,912 490-517:42,099""", {("2021-04-01", "2021-06-30"): 13720e6})
    assert not {13187, 28912} & {v[0] for v in r.values()} and "oh" not in r, r
    # (21) 줄 사이에 떨어진 주석표 「(注)２」 에서 표를 끝내지 않는다(船場 6540)
    r = pdf("""65-74:② 78-114:受注実績
122-140:区分 219-273:受注高(千円) 289-361:対前期増減率(％) 373-436:受注残高(千円) 448-520:対前期増減率(％)
60-87:専門店 236-281:11,469,295 342-360:28.5 399-440:1,403,767 497-519:134.8
60-150:大型店・複合商業施設 236-281:14,206,686 338-360:△4.2 399-440:2,688,918 506-519:6.3
60-197:その他（オフィス・余暇施設等）
240-281:3,450,491 347-360:0.4 408-440:969,732 492-519:△17.2
60-87:(注)２
122-140:合計 236-281:29,126,472 347-360:7.1 399-440:5,062,417 501-519:17.8""", {("2019-01-01", "2019-12-31"): 28363e6})
    assert r == {"oh": (29126, None, None), "ob": (5062, None, None)}, r
    # (22) 문장 — 반각 쉼표로 이은 두 값 · 까닭의 절(「専業土木分野の受注高が増加したことにより」) · 계획을 웃돈 실적 · 회사가 정한 수주 범위(DMG森精機)
    assert f("受注高は34,083百万円(前年同期比18.4%減),受注残高は15,347百万円(前年同期比22.8%減)となりました。") == [
        ("受注高", 34083, None, False, False), ("受注残高", 15347, None, False, False)]
    assert f("当社グループの当第２四半期連結累計期間における受注高は、当社を中心に専業土木分野の受注高が増加したことにより、598億３千４百万円（前年同期比5.1％増）となりました。") == [("受注高", 59834, None, False, False)]
    assert f("当社グループの当連結会計年度の受注高は良好な受注環境の中、新規・追加工事の受注増により期初計画を上回り1,530億９千６百万円となり、前連結会計年度比9.4％増加となりました。") == [("受注高", 153096, None, False, False)]
    t = "当社の工作機械関連の第２四半期累計受注額は、前年同期比24％増の2,661億円（前年同期：2,154億円）と引き続き好調に推移しました。"
    assert f(t) == [] and [x[:2] for x in f(t, ok=ORD_OK["6141"])] == [("受注高", 266100)], (f(t), f(t, ok=ORD_OK["6141"]))
    # (23) 차례에는 있는데 본문에서 못 찾은 수주 표 — PDF 를 연다 · 제목과 본 표 사이에 단위만 든 한 줄짜리 표가 낀 문서(다카사고열학 1969)
    toc = ("○添付資料の目次", [["３．補足情報……………………………………………………", "9"], ["受注及び販売の状況（連結） ………………………………………", "9"]])
    assert toc_only([toc], "") and not toc_only([toc, ("(１）受注高", [["", "前期", "当期"], ["建築", "44,650", "40,524"], ["合計", "64,314", "57,939"]])], "") and not toc_only([], "受注高は好調でした。")
    import zipfile as Z
    b = io.BytesIO()
    with Z.ZipFile(b, "w") as z:
        z.writestr("XBRLData/Attachment/qualitative.htm", "<p>③ 繰越高</p>" + _t([["（単位：億円、％）"]]) + "<div></div>" + _t([
            ["区分", "前第３四半期 連結会計期間末 （2023年12月31日）", "当第３四半期 連結会計期間末 （2024年12月31日）"], ["一般設備", "1,580", "1,768"], ["産業設備", "1,649", "2,157"], ["合計", "3,229", "3,925"]]))
    got = orders_tbl(tables(b.getvalue()), {("2024-04-01", "2024-12-31"): 265193e6, ("2023-04-01", "2023-12-31"): 263732e6})
    assert [(r["kind"], r["cur"], r["prev"]) for r in got] == [("受注残高", 392500e6, 322900e6)], got
    # (24) 돈을 글로 적은 표(미라이토원 1417) — 같은 표의 매출이 연결과 맞을 때 · 「受注残高（四半期末）」(아도소루닛신 3837)
    fy = {("2025-04-01", "2026-03-31"): 602377e6, ("2024-04-01", "2025-03-31"): 578599e6}
    r = pk("以上の結果、当期の連結業績につきましては、", [["受注高", "6,587億１千８百万円", "（前期比 4.7％増）"], ["売上高", "6,023億７千７百万円", "（前期比 4.1％増）"],
                                                       ["親会社株主に帰属する当期純利益", "232億８千２百万円", "（前期比 35.5％増）"]], fy)
    assert r == {"oh": (658718, None, None)}, r
    r = pk("", [["", "2026年３月期 中間連結会計期間", "2027年３月期 中間連結会計期間", "", ""], ["", "", "実績", "増減額", "増減率"], ["売上高", "8,506百万円", "8,438百万円", "△67百万円", "△0.8％"],
                ["受注高（累計）", "8,631百万円", "8,404百万円", "△226百万円", "△2.6％"], ["受注残高（四半期末）", "3,373百万円", "3,633百万円", "+259百万円", "+7.7％"]],
           {("2026-04-01", "2026-09-30"): 8438e6, ("2025-04-01", "2025-09-30"): 8506e6})
    assert r == {"oh": (8404, 8631, None), "ob": (3633, 3373, None)}, r
    # (25) 기간 제목 뒤에 작은 제목이 하나 더 — 전년 표와 올해 표를 가린다(테녹스 1905: 전년 12,505,894 를 올해 것으로 알았다)
    sp = {("2024-04-01", "2024-09-30"): 10800e6, ("2023-04-01", "2023-09-30"): 10100e6}
    hd = ["セグメントの名称", "受注高（千円）", "受注残高（千円）"]
    r = orders_pick(orders_tbl([("受注高・売上高・受注残高内訳表 前中間連結会計期間（自 2023年4月1日 至 2023年9月30日） ①受注高・受注残高", [hd, ["建設事業", "16,387,310", "12,505,894"], ["その他の事業", "－", "－"], ["合 計", "16,387,310", "12,505,894"]]),
                                ("当中間連結会計期間（自 2024年4月1日 至 2024年9月30日） ①受注高・受注残高", [hd, ["建設事業", "12,603,221", "12,380,024"], ["その他の事業", "－", "－"], ["合 計", "12,603,221", "12,380,024"]])], sp), [], 10800e6)
    assert (r["oh"]["cur"], r["oh"]["prev"], r["ob"]["cur"], r["ob"]["prev"]) == (12603221e3, 16387310e3, 12380024e3, 12505894e3), r
    # (26) 거래소 서식의 두 줄 — 줄이 기간이고 매출이 없다. 같은 줄의 증감률로 검산한다(제니타카구미 1811). 안 맞으면 안 쓴다
    q1 = {("2025-04-01", "2025-06-30"): 32263e6, ("2024-04-01", "2024-06-30"): 26365e6}
    form = lambda g: pk("３．補足情報 （１）個別受注実績", [["", "受 注 高", ""], ["2026年３月期第１四半期 2025年３月期第１四半期", "百万円 27,652 15,484", "％ %s 1.8" % g]], q1)          # noqa: E731
    assert form("78.6") == {"ohs": (27652, 15484, None)} and form("7.86") == {}, (form("78.6"), form("7.86"))
    # (27) 잔고 칸의 「当第３四半期会計期間（2025年12月31日）」 는 석 달치가 아니다(가시마 1812)
    r = pk("（4）受注・売上・繰越高（個別） ③ 次期繰越高", [["項 目", "前第３四半期 会計期間 (2024年12月31日)", "当第３四半期 会計期間 (2025年12月31日)", "増減(△)", "前事業年度 (2025年３月31日)"],
                                                          ["土木", "693,604", "858,657", "165,052", "763,773"], ["建築", "1,796,411", "1,982,626", "186,215", "1,787,091"], ["合 計", "2,490,015", "2,841,283", "351,267", "2,550,864"]],
           {("2025-04-01", "2025-12-31"): 2146050e6, ("2024-04-01", "2024-12-31"): 2026390e6})
    assert r == {"obs": (2841283, 2490015, 2550864)}, r
    # (28) 「① 事業別 …受注残高の状況及び業績予想」 은 회사 전체 표다(에바라 6361) · 「建設事業受注予想」 은 아니다
    t = [["", "2025年 12月期 第３四半期", "2026年12月期 第３四半期", "", "2026年 12月期 通期"], ["", "実績", "実績", "増減額", "予想"], ["売上収益 合計", "6,635", "7,459", "823", "10,530"],
         ["受注残高", "", "", "", ""], ["精密・電子", "1,651", "2,823", "1,172", "3,265"], ["環境", "7,545", "8,566", "1,021", "8,275"], ["受注残高 合計", "9,196", "11,389", "2,192", "11,540"]]
    sp = {("2026-01-01", "2026-09-30"): 745937e6, ("2025-01-01", "2025-09-30"): 663555e6}
    r = pk("① 事業別 受注高、売上収益、営業利益、受注残高の状況及び業績予想 （単位：億円）", t, sp)
    assert r == {"ob": (1138900, 919600, None)} and not pk("(2)［個別］建設事業受注予想 （単位：億円）", t, sp), r
    # (29) 「手持受注高」 은 잔고다(오오바 9765)
    r = pk("(2)手持受注高", [["業務の区分等", "手持受注高（千円）", "構成比(%)"], ["建設コンサルタント業務", "8,378,945", "65.1"], ["地理空間情報業務", "4,500,000", "34.9"], ["合計", "12,878,945", "100.0"]], {("2025-06-01", "2025-08-31"): 2944e6})
    assert r == {"ob": (12878.945, None, None)}, r
    # (30) PDF: 칸 이름의 윗줄만 떠오른 것(오카모토공작기계 6125 — 잔고 칸의 이름을 표 제목으로 알았다)
    r = pdf("""68-77:② 82-117:受注状況
396-432:受注残高
100-172:セグメントの名称 214-286:受注高（百万円） 299-371:前年同期比（％） 458-530:前年同期比（％）
392-437:（百万円）
73-109:工作機械 248-275:34,160 337-360:160.8 407-434:17,412 498-520:192.8
73-136:半導体関連装置 248-275:32,702 337-360:225.2 407-434:34,217 498-520:312.1
100-118:合計 248-275:66,863 337-360:186.9 407-434:51,629 498-520:258.3""", {("2021-04-01", "2022-03-31"): 37547e6})
    assert r == {"oh": (66863, None, None), "ob": (51629, None, None)}, r
    # (31) PDF: 수주라는 말이 처음 나오는 줄이 칸 이름 줄이고 기간은 그 위에 있다(라이트공업 1926)
    r = pdf("""91-395:なお、当第３四半期連結累計期間における受注の状況は以下のとおりです。
192-291:2022年３月期第３四半期 317-416:2023年３月期第３四半期
104-158:事業・工種別 440-476:比較増減 500-526:増減率
181-253:受注高（百万円） 266-292:構成比 306-377:受注高（百万円） 390-417:構成比
86-167:斜面・法面対策工事 224-251:33,050 278-301:36.9% 348-375:30,558 403-425:32.3% 453-485:△2,492 508-535:△7.5%
86-167:基礎・地盤改良工事 224-251:56,414 278-301:63.1% 348-375:64,141 403-425:67.7% 462-485:7,727 517-535:13.7%
104-122:合計 224-251:89,464 278-301:100.0% 348-375:94,699 403-425:100.0% 462-485:5,235 517-535:5.9%""",
            {("2022-04-01", "2022-12-31"): 82989e6, ("2021-04-01", "2021-12-31"): 78680e6})
    assert r == {"oh": (94699, 89464, None)}, r
    # (32) PDF: 「②受注状況 / 前第１四半期…（…）」 표 다음의 「当第１四半期…（…）」 표(호덴세이미쓰 6469)
    r = pdf("""83-128:②受注状況
74-381:前第１四半期連結累計期間（2019年３月１日～2019年５月31日） 481-535:(単位：千円)
102-174:セグメントの名称 228-381:（2019年３月１日～2019年５月31日） 424-496:前年同期比（％）
60-141:放電加工・表面処理 338-379:1,617,599 515-533:76.9
60-78:金型 348-379:904,921 515-533:81.5
129-147:合計 338-379:2,522,520 515-533:79.4
83-308:（注）上記金額には、消費税等は含まれておりません。
74-381:当第１四半期連結累計期間（2020年３月１日～2020年５月31日） 481-535:(単位：千円)
102-174:セグメントの名称 228-381:（2020年３月１日～2020年５月31日） 424-496:前年同期比（％）
60-141:放電加工・表面処理 338-379:2,044,670 510-533:126.4
60-78:金型 348-379:957,225 510-533:105.8
129-147:合計 338-379:3,001,895 510-533:119.0""", {("2020-03-01", "2020-05-31"): 2740e6, ("2019-03-01", "2019-05-31"): 2663e6})
    assert r["oh"][0] == 3002, r
    # (33) 「製品別の販売状況につきましては」 뒤라도 「以上の結果、当中間会計期間の業績は」 로 돌아왔으면 회사 전체다(일본에어테크 6291)
    t = ("製品別の販売状況につきましては、「フィルターユニット」が増加した一方、「クリーンルーム」は前年同期を下回りました。\n"
         "以上の結果、当中間会計期間の業績は、売上高67億54百万円（前年同期比9.7％減）となりました。\n"
         "なお、当中間会計期間における受注高は82億83百万円（前年同期比16.3％増）、当中間会計期間末における受注残高は61億40百万円（前年同期比21.3％増）となっております。")
    assert f(t) == [("受注高", 8283, None, False, False), ("受注残高", 6140, None, False, False)], f(t)
    assert f(t.replace("以上の結果、当中間会計期間の業績は、", "クリーンブースの")) == []
    # (37) 견주는 금액 · 지나간 분기의 말일(닛토쿠 6145 — 개별 수주를 12,081 · 잔고를 17,500 으로 읽던 것)
    t = ("当社個別ベース第1四半期の受注高としては過去最高であった前年同期の78億90百万円を超える、また、四半期ベース受注では過去最高の2017年3月第3四半期の120億81百万円に次ぐ90億36百万円を計上しました。")
    assert [r["v"] for r in orders_text(t, solo=True)] == [9036e6], orders_text(t, solo=True)
    t = "当期は、第2四半期の受注高が減少しましたが、同四半期末の個別受注残高は175億円で通期の予想売上達成見込みに不安はないものでした。"
    assert not orders_text(t, solo=True), orders_text(t, solo=True)
    t = "なお、当第2四半期連結会計期間における受注高は3,684百万円(前年同期は3,457百万円)、同四半期末における受注残高は2,685百万円(前年同四半期末は2,211百万円)となりました。"
    assert ("受注残高", 2685e6) in [(r["kind"], r["v"]) for r in orders_text(t)], orders_text(t)
    # (36) 기간 이름 — 위 표의 줄 이름까지 물고 온 머리글(오모토구미 1793) · 칸 안에서 줄이 갈린 이름(에바라 6361) · 「3Q実績 | 通期実績」(오르가노 6368) · 가운뎃점 날짜(간덴코 1942)
    y3, y2 = ("2020-04-01", "2020-12-31"), ("2017-04-01", "2017-09-30")
    assert _per("2021年3月期第3四半期累計期間 2020年3月期第3四半期累計期間 受注実績内訳 2020年3月期 第3四半期累計期間", y3) == "prev"
    assert _per("2021年3月期第3四半期累計期間 2020年3月期第3四半期累計期間 受注実績内訳 2021年3月期 第3四半期累計期間", y3) == "cur"
    assert _per("受注高 前第2四 半期連結 累計期間", y2) == "prev" and _per("受注高 前連結会計年度", y2) == "fy"
    assert _per("2020年3月期 3Q実績 2019.4-12月", y3) == "prev" and _per("2020年3月期 通期実績", y3) == "fy"
    assert _per("2018年3月期第2四半期2017年3月期第2四半期 (2017・9・30現在) 金額", y2) == "cur"
    # (35) 말은 석 달치인데 바로 뒤 문장의 매출이 누계와 같다(NJS 2325)
    t = "この結果、当第３四半期連結会計期間における当社グループの業績は、連結受注高は13,727百万円(前年同期比29.0％増)となりました。連結売上高は12,370百万円(同11.6％増)となりました。"
    assert f(t, rev=12370e6) == [("受注高", 13727, None, False, False)] and f(t, rev=30000e6) == [("受注高", 13727, None, True, False)], f(t, rev=12370e6)
    # (34) 날 없이 달의 끝만 적은 칸(가나데비아 7004 의 옛 연결 수주잔고)
    r = pk2([("③連結受注残高 (単位：億円)", [["事業セグメント", "2017年3月末", "2017年12月末", "比較"], ["環境・プラント", "4,621", "5,113", "492"], ["機械", "931", "865", "△66"],
                                       ["インフラ", "353", "409", "56"], ["その他", "68", "67", "△1"], ["合計", "5,973", "6,454", "481"]])], {("2017-04-01", "2017-12-31"): 248629e6})
    assert r == {"ob": (645400, None, 597300)}, r
    # (36) 벌려 쓴 제목 「① 受 注 高」 와 합계 줄이 「計 | 計」 인 표(소넥 1768) — 첫 규칙은 建築 의 計(16,949)를 읽었다
    hd = ["項 目", "", "", "前連結会計年度 （自 2024年４月１日 至 2025年３月31日）", "当連結会計年度 （自 2025年４月１日 至 2026年３月31日）", "比較増減"]
    r = pk2([("（1）生産、受注及び販売の状況 ① 受 注 高 （単位：千円）", [
        hd, ["建 設 事 業", "建 築", "官公庁", "4,610,539", "2,015,148", "△2,595,390"], ["", "", "民 間", "12,338,263", "17,301,871", "4,963,607"], ["", "", "計", "16,948,803", "19,317,020", "2,368,217"],
        ["", "土 木", "官公庁", "638,349", "20,667", "△617,682"], ["", "", "民 間", "567,834", "439,582", "△128,251"], ["", "", "計", "1,206,183", "460,250", "△745,933"],
        ["", "計", "官公庁", "5,248,889", "2,035,816", "△3,213,072"], ["", "", "民 間", "12,906,097", "17,741,454", "4,835,356"], ["", "", "計", "18,154,986", "19,777,270", "1,622,283"]])],
        {("2025-04-01", "2026-03-31"): 22753788e3, ("2024-04-01", "2025-03-31"): 15196596e3})
    assert r == {"oh": (19777.27, 18154.986, None)}, r
    # (38) 모회사 이야기가 여러 문장으로 이어지고, 연결 문장은 괄호로 끝난 줄에서 끊겼다(사타건설 1826 2017년 3월 — 연결 이월 26,913 을 모회사의 25,233 으로 읽던 것)
    t = ("当社グループはこのような状況下、適正利益の確保に努めてまいりました。\nこの結果、当連結会計年度の業績につきましては、受注高は堅調な受注環境により、土木関連144億6千7百万円(前期比14.8%増)、"
         "建築関連224億2千6百万円(前期比15.1%増)となり、合計で前期と比べ43億3千9百万円増加し374億1千9百万円(前期比13.1%増)となりました。\n繰越高は、堅調な受注により、土木関連134億2千3百万円(前期比34.6%増)、"
         "建築関連134億9千万円(前期比55.7%増)\nとなり、合計で前期と比べ82億7千9百万円増加し269億1千3百万円(前期比44.4%増)となりました。\n営業利益は、10億9千7百万円(前期比10.2%減)となりました。\n"
         "当社の業績につきましては、受注高は土木関連132億7千7百万円(前期比13.5%増)、建築関連180億5千6百万円(前期比23.7%増)となり、合計で前期と比べ45億円増加し318億6千4百万円(前期比16.4%増)となりました。\n"
         "売上高は、土木関連97億6千7百万円(前期比14.4%増)となり、合計で245億7千3百万円(前期比4.4%減)となりました。\n繰越高は、土木関連132億7千9百万円(前期比35.9%増)、建築関連119億5千4百万円(前期比46.3%増)となり、"
         "合計で前期と比べ72億9千1百万円増加し252億3千3百万円(前期比40.6%増)となりました。\n")
    r = [(x["kind"], round(x["v"] / 1e6), bool(x.get("solo"))) for x in orders_text(t, solo=True)]
    assert sorted(r) == sorted([("受注高", 37419, False), ("受注残高", 26913, False), ("受注高", 31864, True), ("受注残高", 25233, True)]), r
    return n + 30


if __name__ == "__main__":
    _selftest()


# ── 사업부(PDF) ──────────────────────────────────────────────────────
# 2021 년 이전 결산단신 zip 에는 본문이 없어 사업부 표가 PDF 에만 있다(미쓰비시전기·도쿄일렉트론의 결산 분기가 해마다 빈
# 까닭, 11/05). 표 생김새: 줄마다 사업부, 칸은 [전년 매출 | 전년 이익 | 올해 매출 | 올해 이익 | 증감…], 아래에 「計」(부문 합)와
# 「連結合計」(연결 매출). **칸 하나를 두 번 검산**한다 — 부문 합 = 「計」(원 단위), 「連結合計」 = 그 기간 연결 매출(1.5% 안).
SEG_HEAD = re.compile(r"セグメント|事業の種類別|事業別|部門別")
SEG_SKIP = re.compile(r"消\s*去|全\s*社|調\s*整|本社|内部|振替|セグメント間")
SEG_GROSS = re.compile(r"^(計|小計|セグメント計|報告セグメント計)$")
SEG_CONS = re.compile(r"^連結(合計|計)?$|^(合\s*計|総\s*計)$")


def seg_lines(pdf):
    """PDF -> 칸으로 나눈 줄들. 우리 해석기가 못 열면(암호) pdftotext."""
    import pdftext
    # pdftotext 가 먼저다 — 우리 해석기는 숫자 글꼴을 못 푸는 PDF(미쓰비시전기 2019)에서 숫자를 통째로 빠뜨린다
    try:
        rows = [[c.strip() for c in ln.split(" | ")] for ln in pdftext.layout_lines(pdf, 40)]
    except Exception:                                   # noqa: BLE001
        rows = []
    if not rows:
        try:
            for cells in pdftext.extract_cells(pdf, max_pages=40):
                rows.append([re.sub(r"\s+", " ", t).strip() for _x, t in sorted(cells) if t.strip()])
        except Exception:                               # noqa: BLE001
            rows = []
    out = []
    for r in rows:
        k = next((i for i, c in enumerate(r) if num(c) is not None), len(r))
        if k > 1:                                       # 「家 | 庭 | 電 | 器」 -> 「家庭電器」
            r = ["".join(r[:k])] + r[k:]
        if r:
            r[0] = re.sub(r"(?<=[^\x00-\x7f]) +(?=[^\x00-\x7f])", "", r[0])
            out.append(r)
    return out


def seg_from_pdf(pdf, spans):
    """결산단신 PDF + {(시작, 종료): 누계 매출} -> {(시작, 종료): {부문: 값(엔)}}. 검산을 못 넘으면 그 칸은 버린다."""
    rows = seg_lines(pdf)
    got = {}
    for i, r in enumerate(rows):
        txt = " ".join(r)
        if len(txt) > 60 or not SEG_HEAD.search(txt) or GEO_HEAD.search(txt):
            continue
        body = rows[i + 1:i + 30]
        segs, gross, cons = [], None, None
        for b in body:
            name, vals = b[0], [num(c) for c in b[1:]]
            if not any(v is not None for v in vals):
                continue
            if SEG_GROSS.match(name):
                gross = vals
                continue
            if SEG_CONS.match(name):
                cons = vals
                break
            if SEG_SKIP.search(name) or num(name) is not None:
                continue
            if gross is None:
                segs.append((name, vals))
        if len(segs) < 2 or not cons:
            continue
        width = min(len(cons), max(len(v) for _, v in segs))
        for k in range(width):
            c = cons[k]
            if not c or c <= 0:
                continue
            leaf = [(n, v[k]) for n, v in segs if k < len(v) and v[k] is not None]
            if len(leaf) < 2 or len(leaf) != len(segs) or any(v <= 0 for _, v in leaf):
                continue
            s = sum(v for _, v in leaf)
            if gross and k < len(gross) and gross[k] is not None:
                if abs(s - gross[k]) > max(3, abs(gross[k]) * 2e-5):
                    continue                            # 부문 합이 「計」와 안 맞는 칸(이익·증감 칸)
            elif abs(s - c) > max(3, abs(c) * 2e-5):
                continue                                # 「計」가 없으면 부문 합 = 연결 매출이어야 한다
            best = None
            for span, rev in spans.items():
                if not rev:
                    continue
                for sc in SCALES:
                    err = abs(c * sc - rev) / rev
                    if err <= 0.003 and (best is None or err < best[0]):   # 연결 매출은 요약과 같은 숫자 — 넉넉하면 전년 칸이 올해에 앉는다
                        best = (err, span, sc)
            if best:
                err, span, sc = best
                if span not in got or err < got[span][0]:
                    got[span] = (err, {n: v * sc for n, v in leaf})
    return {k: v[1] for k, v in got.items()}
