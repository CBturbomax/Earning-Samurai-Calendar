# -*- coding: utf-8 -*-
"""사업부별 이익 -> 화면 payload 의 "sop" (12/24).

회원님: "사업부별 OP 랑 OPM 도 별도로 해줘 — 어떤 사업부는 매출비중 20%인데 이익의 80%를 가져갈 수도 있고 그러잖아."

재료 셋을 한 모양(RAW)으로 받는다. 같은 회사가 둘 이상이면 앞엣것이 이긴다.
  손값   data/seg_hand/<시장_코드>.json 의 "sop" (백만 단위 — 홍콩·외국 회사·예외)
  미국   segop_us.records()
  일본   segop_jp.records(...)
RAW = {"names", "b", "cur", "pts": [[종료일, 달 수(3|6), [매출…], [이익…]]…], "marks": [[종료일, 글]]}  원 단위, 없으면 None

하는 일: 기간 이름(실적 차트와 같은 이름) -> 사업부 이름·색(매출 그림과 같은 줄이면 그 이름) -> 검산 -> 멈춘 그림 빼기
-> 두 시장에 상장한 같은 회사끼리 나누기. 결과 모양과 까닭은 docs/notes/segments.md 「사업부별 이익」.

**틀린 값보다 빈칸.** 이익은 음수가 정상이라 매출 검산(합 ÷ 총매출)으로는 틀린 이익을 못 잡는다 — 그래서 여기서 따로 본다(check).
"""
import importlib
import importlib.util
import re
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
from itertools import combinations
from math import log
from statistics import median

import fixcells

BASIS = ("영업이익", "부문이익", "조정 영업이익", "EBIT", "조정 EBIT", "EBITDA", "조정 EBITDA", "세전이익", "조정 세전이익",
         "순이익", "조정 순이익", "매출총이익", "공헌이익", "경상이익")
CJK, HANGUL = re.compile(r"[぀-ヿ㐀-鿿！-｠]"), re.compile(r"[가-힣]")
# 조정·본사·상계·합계 줄은 사업부가 아니다 — 재료 쪽에서 이미 빼지만 새어 들어오면 막대 합이 두 배가 되므로 한 번 더 본다.
# **이름 전체가 그 낱말일 때만**: Corporate Payments(코페이)·Corporate Investment(도쿄센추리)·'퉁런탕 과기(본사)' 는 진짜 사업부다
NOT_SEG = re.compile(r"(합계|소계|총계|전체|조정액?|상계|제거|본사|미배분|미할당|전사|내부 ?거래|부문 ?간 ?거래)([ ·및&/]*(기타|비용|조정액?|상계|제거|본사|전사|미배분|공통|지원|서포트))*")
NOT_EN = re.compile(r"((total|consolidated)( (reportable|operating|business))?( segments?)?|(corporate|unallocated|eliminations?|inter-?segment|intercompany"
                    r"|reconcil\w+|adjustments?)([ ,&/]*(and|other|all other|items?|expenses?|costs?|eliminations?|unallocated|corporate|adjustments?|transactions?|revenues?))*)", re.I)
# 미국 태그 이름 가운데 사업부가 아닌 것 — 비용 항목(도미노피자 'Cost of Sales Food')·소계·한 번뿐인 손익
JUNK = re.compile(r"^aggregate$|^operating ?segments?(all|corp\w*)?$|asbestos|allocated|^corporate (entities )?(and|or) other|^(general |holding |non operating |shared services ?and )?(corporates|cor?p?orate)$"
                  r"|^cost of sales|(depreciation|compensation|amortization) expense|wind down costs|preneed revenue|nonfuneral|gain ?on ?sale|^general and administrative$"
                  r"|^home office|\b[lf]ifo\b|headquarters|^operating (loss|income)|corpandother|^overhead$|^reportable segments?\d*$|personnel related|^restructuring"
                  r"|^segment gross profit|^start up losses|^total (agri business|restaurant operations)$|^zig zag and stokers|^u sand ", re.I)
ODD = re.compile(r"부문 아님|원가 보고|고정자산 임대")          # 사업부 이름이 아닌 꼬리표 — 같은 줄에 다른 이름이 있으면 그것을 쓴다
INVEST = re.compile(r"투자|펀드|운용|증권|트레이딩|파생|헤지|보험|캐피털 ?마켓|(디지털|암호|가상) ?자산|invest|fund|trading|hedg|deriv|insur|capital ?market|crypto", re.I)     # 매출이 음수일 수 있는 사업(평가손)
MONEY, FEE = re.compile(r"(매출|수익|보험료|수수료|수입)$"), re.compile(r"로열티|라이선스|라이선스·로열티")
AREA = re.compile(r"북미|남미|미주|미국|캐나다|멕시코|브라질|유럽|영국|독일|프랑스|아시아|일본|중국|중화권|홍콩|대만|한국|인도|동남아|오세아니아|호주|중동|아프리카|태평양|아메리카|국내|해외|국제|글로벌|지역|[동서남북중]부|중앙|해안|EMEA|APAC", re.I)
NCOL = 10                       # 화면 SEG_COLORS 의 색 수
# 서버가 옮긴 이름이 틀린 것. 빌드마다 seg_ko_extra.json 을 서버 것으로 덮어써서 그 파일에서는 못 고친다(EQT 가스 수송관 '변속기' · 아반토 '아메아')
RENAME = {"電力ソリューション": "전력 솔루션", "金属資源": "금속자원", "マテリアルソリューション": "소재 솔루션", "Smart Life Creation": "스마트 라이프 크리에이션", "エネルギー＆パワーソリューション": "에너지 & 전력 솔루션", "地球環境エネルギー": "지구환경 에너지", "海外子会社・関連会社": "해외 보험 자회사", "リテール部門": "리테일", "ホールセール部門": "도매", "アセット・マネジメント部門": "자산운용", "ウェルスマネジメント部門": "자산관리", "GMIB部門": "글로벌 마켓·투자은행", "Ｔ＆Ｄユナイテッドキャピタル（連結）": "T&D 유나이티드 캐피털 연결", "不動産投資事業": "부동산 투자", "PE投資事業": "PE 투자", "投資事業": "투자사업", "調整力事業(AS)": "조정력(AS)", "調整力事業(AM)": "조정력(AM)", "電力PF事業": "전력 플랫폼", "再エネPF事業": "재생에너지 플랫폼", "再生可能エネルギー関連投資": "재생에너지 투자", 
          "Transmission": "송전·수송", "Amea": "아시아·중동·아프리카"}
# 매출 그림이 딴 이름을 달아 놓은 줄 — 재료의 이름이 맞다(12/24 재료와 매출 그림의 값을 나란히 놓고 봤다). 매출 그림을 고치면 지워도 된다
KEEP = {"jp:6501": ("モビリティ",), "jp:5444": ("鉄鋼事業（韓国）",), "jp:1847": ("建設事業",), "us:MTH": ("Homebuilding",), "us:MGRC": ("Adler Tanks",), "us:MOH": ("Health Plans",),
        "jp:5541": ("発電事業",), "jp:7841": ("ゴルフ事業",), "jp:9698": ("ココト事業",), "jp:2317": ("海外事業",), "jp:8061": ("電力事業",)}
TAG2 = re.compile(r"(?: \(\d\))+$")
TAIL = re.compile(r"( |·|관련|사업부?|부문|서비스|영역)+$")
SNAP = 20                       # 종료일이 이만큼(일) 안이면 같은 기간
# 홍콩·미국 짝(markets.HK_US_DUAL) 말고도 같은 회사인 짝. 통화·분기 매출이 정말 같은지는 build._dual_same 이 다시 본다
TWINS = {"jp:7203": "us:TM", "jp:6758": "us:SONY", "jp:7267": "us:HMC", "jp:4502": "us:TAK", "jp:8591": "us:IX", "jp:8604": "us:NMR",
         "hk:06288": "jp:9983", "hk:02076": "us:BZ", "hk:06855": "us:AAPG", "hk:09658": "us:HDL", "hk:09698": "us:GDS",
         "hk:00945": "us:MFC", "eu:ASML": "us:ASML", "eu:STMPA": "us:STM", "kr:000660": "us:SKHY"}


# ── 재료 ────────────────────────────────────────────────────────────
def _sales(r):
    """줄 이름표("rows")로 이은 기간에는 매출이 없다(handgp.py) — 같은 기간의 매출 손값에서 이익률 분모를 채운다.
    이익 줄 하나가 매출 줄 여럿이면 "of" 대로 더한다. 이익이 매출보다 큰 줄이 하나라도 있으면 두 표의 갈래가 다른 것이라 그 기간은 비운다."""
    g, sg = r["sop"], {(p.get("end"), p.get("months")): p.get("v") or {} for p in (r.get("seg") or {}).get("periods") or []}
    for p in g.get("periods") or []:
        s = sg.get((p.get("end"), p.get("months")))
        if p.get("r") or not s:
            continue
        got = {}
        for n in p.get("v") or {}:
            q = [s.get(x) for x in (g.get("of") or {}).get(n, [n])]
            if any(x is not None for x in q):
                got[n] = sum(x for x in q if x is not None)
        if len(got) >= 2 and all(abs(p["v"][n] or 0) <= abs(x) for n, x in got.items()):
            p["r"] = got


def hand(files):
    """손값 파일들({종목: 기록}, build.seg_hand_raw) 의 sop 축 -> RAW. 값은 백만 단위라 1e6 을 곱한다."""
    out = {}
    mul = lambda x: None if x is None else x * 1e6                                       # noqa: E731
    for k, r in files.items():
        g = r.get("sop") or {}
        if g.get("rows"):
            _sales(r)
        names = list(g.get("names") or [])
        pts = [[p["end"], p["months"], [mul((p.get("r") or {}).get(n)) for n in names], [mul((p.get("v") or {}).get(n)) for n in names],
                p.get("label")] for p in g.get("periods") or [] if p.get("end") and p.get("months") in (3, 6)]
        if names and pts:
            out[k] = {"names": names, "b": g.get("basis"), "cur": g.get("cur") or r.get("cur"), "pts": pts, "marks": g.get("marks") or [], "hand": 1}
    return out


def auto(mod, *args, say=print):
    """segop_us · segop_jp 의 records(). 파일이 없으면 조용히 건너뛰고, 있는데 0곳이거나 깨지면 크게 찍는다(조용한 0건을 만들지 않는다)."""
    if importlib.util.find_spec(mod) is None:
        return {}
    try:
        got = importlib.import_module(mod).records(*args) or {}
    except Exception as e:                                                                 # noqa: BLE001 — 그림 하나 때문에 페이지가 안 만들어지면 안 된다
        say(f"  !!!!! 사업부별 이익: {mod} 가 멈췄다 — {e!r} !!!!!")
        return {}
    if not got:
        say(f"  !!!!! 사업부별 이익: {mod} 가 0곳을 돌려줬다 — 자료 파일을 볼 것 !!!!!")
    return got


# ── 기간 이름 ───────────────────────────────────────────────────────
@lru_cache(None)                # 같은 날짜·이름을 회사마다 수백 번씩 셈한다 — 외워 두면 빌드가 몇 초 준다
def day(s):
    return date.fromisoformat(s)


@lru_cache(None)
def ix(lab):
    """'3Q25'·'1H25' -> 차례 번호(종류 안에서만 견준다)."""
    return int(lab[2:]) * (4 if lab[1] == "Q" else 2) + int(lab[0]) - 1


@lru_cache(None)
def name_of(i, kind):
    n = 4 if kind == "Q" else 2
    return f"{i % n + 1}{kind}{i // n:02d}"


@lru_cache(None)
def order(lab):
    """분기·반기를 한 줄에 세우는 열쇠(1H = 2분기 끝, 2H = 4분기 끝)."""
    return (int(lab[2:]), int(lab[0]) * (2 if lab[1] == "H" else 1))


def q_name(end):
    d = day(end) - timedelta(days=45)                      # build.q_label 과 같은 셈 — 석 달의 한가운데
    return f"{(d.month - 1) // 3 + 1}Q{d.year % 100:02d}"


def h_name(end):
    d = day(end) - timedelta(days=84)                      # 반년의 한가운데(90일)에서 엿새 늦춘다 — 3월 말 결산의 한가운데는 12/31 이라 앞 해로 넘어간다
    return f"{1 if d.month <= 6 else 2}H{d.year % 100:02d}"


def near(e2l, end):
    """화면 실적 차트가 그 종료일(±20일)에 붙인 이름. 없으면 None."""
    d = day(end)
    best = min(((abs((day(e) - d).days), lab) for e, lab in e2l.items()), default=None)
    return best[1] if best and best[0] <= SNAP else None


def periods(pts, e2l, freq):
    """RAW 의 점들 -> [[이름, 매출들, 이익들, 종료일]…] 한 가지 주기로. 분기와 반기가 섞였으면 더 긴 기간을 덮는 쪽을 고르고,
    반기를 고르면 분기 둘이 다 있는 반기는 더해서 채운다(둘 다 회사가 낸 값이다)."""
    q, h = {}, {}
    for p in sorted(pts, key=lambda p: p[0]):
        end, mon, rev, op = p[:4]
        lab = (p[4] if len(p) > 4 else None) or near(e2l, end)
        if not lab or lab[1:2] != ("Q" if mon == 3 else "H"):     # 분기 회사의 반기 값 · 반기 회사의 분기 값 — 종료일로
            lab = q_name(end) if mon == 3 else h_name(end)
        row = [lab, list(rev), list(op), end]
        box = q if mon == 3 else h
        if lab not in box or sum(x is not None for x in op) >= sum(x is not None for x in box[lab][2]):    # 같은 이름이 둘이면 값이 많은 쪽, 같으면 뒤엣것
            box[lab] = row
    add = lambda a, b: [None if x is None or y is None else x + y for x, y in zip(a, b)]   # noqa: E731
    full = dict(h)
    for lab, b in q.items():
        if lab[0] in "24" and h:
            a, hl = q.get(name_of(ix(lab) - 1, "Q")), f"{int(lab[0]) // 2}H{lab[2:]}"
            if a and hl not in full:
                full[hl] = [hl, add(a[1], b[1]), add(a[2], b[2]), b[3]]
    use = q if len(q) >= 4 and 3 * len(q) >= .6 * 6 * len(full) and freq != "H" or len(full) < 3 else full
    return sorted(use.values(), key=lambda r: order(r[0]))


def total(row, fp, e2l):
    """그 칸과 같은 기간의 회사 (총매출, 영업이익). 반기 칸인데 실적이 분기면 두 분기를 더한다."""
    lab, end = row[0], row[3]
    if lab in fp:
        return fp[lab]
    if lab[1] == "H":
        last = near(e2l, end)
        if last and last[1] == "Q":
            a, b = fp.get(name_of(ix(last) - 1, "Q")), fp.get(last)
            if a and b:
                return tuple(None if x is None or y is None else x + y for x, y in zip(a, b))
    return None, None


# ── 이름과 색 ───────────────────────────────────────────────────────
def same_val(a, b):
    """같은 숫자인가 — 1% 안. 백만 단위로 반올림한 작은 값은 60만까지 봐준다."""
    return a * b > 0 and (abs(a - b) <= .01 * max(abs(a), abs(b)) or abs(a - b) <= 6e5 and max(abs(a), abs(b)) >= 2e7)


def screen_cols(sg, rows, e2l):
    """매출 그림(D.seg)의 줄마다 (이름, {우리 칸 이름: 값}, 줄 번호). 우리 칸이 반기이고 그쪽이 분기면 두 분기를 더해 맞춘다."""
    got = []
    by = {r[0]: r for r in (sg or {}).get("pts") or []}
    for j, n in enumerate((sg or {}).get("names") or []):
        c = {}
        for r in rows:
            lab, v = r[0], None
            if lab in by:
                v = by[lab][j + 1]
            elif lab[1] == "H":
                last = near(e2l, r[3]) or q_name(r[3])
                if last[1] == "Q":
                    a, b = by.get(name_of(ix(last) - 1, "Q")), by.get(last)
                    if a and b and a[j + 1] is not None and b[j + 1] is not None:
                        v = a[j + 1] + b[j + 1]
            if v:
                c[lab] = v
        got.append((n, c, j))
    return got


def slide(rows, fp, e2l, note, yen=False):
    """재료가 종료일을 몇 분기씩(많게는 한 해) 잘못 셈한 회사가 있다 — 결산월을 바꾼 곳(야만 3분기)과 20일 결산(다카쇼 네 분기), 12/24 일본 다섯 곳.
    부문 매출 합이 제 기간 총매출과는 다르고 d 분기 옆 총매출과 똑같은 칸이 넷 넘고 그 토막의 여섯 할을 넘으면 토막을 통째로 옮긴다.
    '똑같다' 는 반올림 차이(0.05%, 엔은 백오십만)까지다 — 매출이 고르게 크는 회사는 옆 분기와 0.3% 안으로 우연히 맞는다."""
    off = [{d: abs(s / t[0] - 1) for d in range(-4, 5) for t in [fp.get(name_of(ix(r[0]) + d, "Q"))] if t and t[0]} if s and r[0][1] == "Q" else {} for r in rows for s in [summ(r[1])]]
    same = lambda e, r, d: e[d] <= max(.0005, 1.5e6 / abs(summ(r[1])) if yen else 0)      # noqa: E731
    vote = [next((d for d in sorted(e, key=lambda d: (round(e[d], 4), abs(d)))[:1] if same(e, r, d)), None) for e, r in zip(off, rows)]
    move = [0] * len(rows)
    for d, n in Counter(v for v in vote if v).items():
        i, z = vote.index(d), len(rows) - vote[::-1].index(d)
        while 0 in vote[i:z] and i < z:                    # 결산월을 바꾸기 앞이나 뒤 한 토막만 — 제자리에 맞는 칸이 끼면 그 앞까지
            z = i + vote[i:z].index(0)
        if vote[i:z].count(d) < 4 or vote[i:z].count(d) < .6 * (z - i):
            continue
        closer = lambda e: e.get(d, 9) < e.get(0, 9) or d not in e and e.get(0, 9) > .02     # noqa: E731,B023
        while i and vote[i - 1] is None and closer(off[i - 1]):
            i -= 1
        while z < len(rows) and vote[z] is None and closer(off[z]):
            z += 1
        move[i:z] = [d] * (z - i)
    if not any(move):
        return rows
    ends, out = {v: k for k, v in e2l.items()}, {}
    for r, d in sorted(zip(rows, move), key=lambda x: x[1] != 0):                            # 옮긴 칸은 뒤에 온다
        lab = name_of(ix(r[0]) + d, "Q") if d else r[0]
        if d and lab in out and sorted(x for x in out[lab][2] if x) != sorted(x for x in r[2] if x):
            continue                                       # 그 자리에 제 값이 있다
        out[lab] = [lab, r[1], r[2], ends.get(lab, r[3]) if d else r[3]]
    note("몇 분기 밀린 줄을 되돌림", f"{rows[move.index(next(d for d in move if d))][0]}부터 {next(d for d in move if d):+d}", sum(d != 0 for d in move))
    return sorted(out.values(), key=lambda r: order(r[0]))


def straight(sg, fp, yen=False):
    """매출 그림이 통째로 밀려 있으면(스펙트럼브랜즈 — 손값에 회계연도 분기 이름이 적혔다) 이름을 짝지을 때만 바로 세워서 본다. 화면의 매출 그림은 안 고친다."""
    rows = [[r[0], r[1:], r[1:], ""] for r in (sg or {}).get("pts") or []]
    got = slide(rows, fp, {}, lambda *_: None, yen)
    return sg if got is rows else dict(sg, pts=[[r[0]] + r[1] for r in got])


def unshift(rows, sg, note, f=None):
    """한 기간 밀려 선 줄을 되돌린다(자동 자료만). 재료가 종료일을 석 달 잘못 셈하면 매출이 매출 그림의 **바로 앞뒤 칸과 똑같다** —
    사업부 둘 넘게 0.2% 안으로 같고 제 칸에는 하나도 안 맞을 때만 옮긴다(12/24 일본 3곳: 20일 결산 코셀 · 7821 · 9418).
    매출 그림 쪽 이름이 한 칸 틀린 분기도 있다(유글레나 · 마이크로닉스 · 셉테니) — 그래서 **총매출(f)이 심판**이다. 옮긴 자리가 제자리보다 총매출에 덜 맞으면 안 옮긴다."""
    by = {r[0]: [v for v in r[1:] if v] for r in (sg or {}).get("pts") or []}
    got = {}
    for r in rows:
        hit = {}
        for d in (0, -1, 1):
            box = by.get(name_of(ix(r[0]) + d, r[0][1]), [])
            hit[d] = sum(any(abs(a - v) <= .002 * abs(v) for v in box) for a in r[1] if a)
        best = max(hit, key=lambda d: (hit[d], d == 0))
        got[r[0]] = best if best and hit[best] >= 2 and not hit[0] else 0 if hit[0] >= 2 or hit[0] and not hit[best] else None

    def rate(r, d):
        t = (f or {}).get(name_of(ix(r[0]) + d, r[0][1]))
        return summ(r[1]) / t[0] if t and t[0] and t[0] > 0 and summ(r[1]) else None
    there = [x for x in (rate(r, got[r[0]]) for r in rows if got[r[0]]) if x]
    hub = [1] + ([median(there)] if len(there) >= 4 and usual(there)[1] < .01 else [])       # 사내 매출이 든 회사는 합이 늘 총매출의 1.02배쯤이다(셉테니)

    def fits(r, d):
        a, b = (min(abs(x - c) for c in hub) if x else None for x in (rate(r, 0), rate(r, d)))
        return a is None or (a > .03 if b is None else b <= a + .003)
    got = {r[0]: 0 if got[r[0]] and not fits(r, got[r[0]]) else got[r[0]] for r in rows}
    votes = Counter(got.values())
    moved = votes[-1] + votes[1]
    if moved < 2:
        return rows
    lean = 0 if votes[0] >= moved else max((-1, 1), key=lambda d: votes[d])                  # 증거가 없는 줄은 이 회사에서 더 흔한 쪽을 따른다
    out = {}
    for r in sorted(rows, key=lambda r: got[r[0]] is not None):                              # 증거 있는 줄이 뒤에 와서 이긴다
        d = got[r[0]] if got[r[0]] is not None else lean if lean and fits(r, lean) else 0
        out[name_of(ix(r[0]) + d, r[0][1])] = [name_of(ix(r[0]) + d, r[0][1])] + r[1:]
    note("한 기간 밀린 줄을 되돌림", rows[0][0], moved)
    return sorted(out.values(), key=lambda r: order(r[0]))


def kin(a, b):
    """절반 넘게 겹치는 이름인가('사업·부문' 같은 꼬리는 빼고). '기타' 는 무엇이든 될 수 있어 빼 둔다."""
    a, b = (re.sub(r"[^가-힣A-Za-z0-9]", "", TAIL.sub("", n)) for n in (a, b))
    w = (max(len(a), len(b)) + 1) // 2
    return bool(a and b) and (a == b or "기타" not in (a, b) and w > 1 and any(a[i:i + w] in b for i in range(len(a) - w + 1)))


def ago(a, b):
    """기간 a 에서 b 까지 몇 분기인가."""
    a, b = order(a), order(b)
    return (b[0] - a[0]) * 4 + b[1] - a[1]


def part(names, rows, sg, e2l, note):
    """재료가 한 이름으로 이은 줄이라도 옛 칸은 매출 그림의 m 과, 지금 칸은 다른 줄 n 과 똑같고(셋·둘 이상) 그 앞뒤로 크기가 1.6배 넘게 뛰면
    다른 사업부다 — 매출 그림처럼 둘로 가른다(올림푸스 '치료기기' 에 새 '소화기 솔루션' 을 이어 놓았다, 후지쿠라 '에너지' 는 옛 '에너지·정보통신').
    매출 그림의 n 이 우리 줄보다 더 뛰면 그쪽이 엉뚱한 줄을 이은 것이라 그대로 둔다(어드밴테스트 — 세 배 넘게 뛰면 어느 쪽이든 가른다)."""
    cols = [(n, c) for n, c, _j in screen_cols(sg, rows, e2l) if c]
    mid = lambda c, labs: median(abs(c[x]) for x in labs)                                      # noqa: E731

    def edge(a, labs, g, h, cm, cn):
        """옛 줄과 맞은 마지막 칸과 새 줄과 맞은 첫 칸이 떨어져 있으면(그 사이는 고쳐 쓴 값이라 어느 쪽과도 똑같지는 않다 — 젠쇼) 크기가 갈리는 자리.
        그 칸에 매출 그림의 두 줄이 다 있으면 더 가까운 쪽이다(데이터섹션 — 국내·해외가 맞바뀐 채 이어졌다)."""
        gap = [x for x in labs if order(g[-1]) < order(x) < order(h[0])]
        o, w = mid(a, g[-4:]), mid(a, h[:4])
        off = [[abs(log(abs(a[x] / (c[x] if x in cm and x in cn else z)))) for c, z in ((cm, o), (cn, w))] for x in gap]
        k = min(range(len(gap) + 1), key=lambda k: sum(d[0] for d in off[:k]) + sum(d[1] for d in off[k:]))
        return gap[k - 1] if k else g[-1]
    line = [{r[0]: r[1][j] for r in rows if r[1][j]} for j in range(len(names))]
    eq = [[(n, c, sorted((x for x in a if x in c and abs(a[x] - c[x]) <= .002 * abs(c[x])), key=order)) for n, c in cols] for a in line]
    cut = {}
    for j, a in enumerate(line):
        best, labs = None, sorted(a, key=order)
        for m, cm, g in eq[j]:
            for n, c, h in eq[j]:
                if n == m or len(g) < 3 or len(h) < 2 or order(g[-1]) >= order(h[0]):
                    continue
                z = edge(a, labs, g, h, cm, c)
                jump = lambda d, z=z: [mid(d, x) if x else 0 for x in ([y for y in sorted(d, key=order) if order(y) <= order(z)][-4:],      # noqa: E731
                                                                      [y for y in sorted(d, key=order) if order(y) > order(z)][:4])]
                (o1, n1), (o2, n2) = jump(a), jump(c)
                far = abs(log(n1 / o1))
                if far > log(1.6) and (far > log(3) or not o2 or not n2 or abs(log(n2 / o2)) < far) and (not best or len(g) + len(h) > best[0]):
                    best = (len(g) + len(h), z, m, n)
        if best:
            cut[j] = best[1:]
    for j, (z, m, n) in list(cut.items()):                 # 짝이 맞바뀌어 이어졌으면(옛 칸은 n, 지금 칸은 m) 그 줄도 같은 자리에서 가른다 — 크기가 비슷해 안 뛰어 보인다
        for k in range(len(line)):
            g, h = (next(x for a, _c, x in eq[k] if a == y) for y in (n, m))
            if k not in cut and len(g) >= 3 and len(h) >= 2 and order(g[-1]) <= order(z) < order(h[0]):
                cut[k] = (z, n, m)
    for j, (z, m, n) in cut.items():
        note("한 줄로 이어진 두 사업부를 가름", f"{names[j]} {z}까지 {m} | {n}")
        names = names + [names[j]]
        rows = [[r[0]] + [v + [v[j]] if order(r[0]) <= order(z) else v + [None] for v in r[1:3]] + [r[3]] for r in rows]
        rows = [[r[0]] + [v[:j] + [None] + v[j + 1:] if order(r[0]) <= order(z) else v for v in r[1:3]] + [r[3]] for r in rows]
    return names, rows


def pair(names, rows, sg, e2l, ko, trust=False, geo=None, cuts=(), keep=()):
    """우리 줄마다 (화면에 쓸 이름, 매출 그림의 줄 번호 | None). **매출 값으로 짝짓는다** — 같은 기간 매출이 1% 안으로 셋 이상
    (겹치는 기간의 40% 이상) 맞으면 매출 그림의 그 줄이다. 재료마다 표기가 달라(North America Segment · 북미) 이름으로만 짝지으면
    두 그림의 이름·색이 어긋난다. 손값(trust)은 사람이 화면 이름을 보고 적은 것이라 이름이 같으면 그것부터 믿고, 값으로 바꾸는 것은
    70% 넘게 맞을 때만. 못 짝지으면 ko(build.seg_ko)로 옮긴다. cuts = 사업부 기준이 바뀐 기간들 — 그 앞뒤 줄은 한두 칸 값이 같다고 잇지 않는다
    (마이크로소프트 3Q26 'Agents and Infra' — 매출 그림이 새 사업부를 옛 이름 '지능형 클라우드' 에 얹어 놓았다). 미국만 — 일본은 그림과 재료의 이름이 한 서류에서 왔다. keep = 매출 그림이 딴 이름을 단 우리 줄(KEEP)."""
    scr = screen_cols(sg, rows, e2l)
    # 아래에 따로 그리는 반기 그림 · 지역이 보고 부문인 회사(애플·아식스)는 지역 그림(D.geo)의 이름. 색 번호는 매출 그림 것만 따른다(지역은 화면이 이름으로 맞춘다)
    scr += [(n, c, None) for g in ((sg or {}).get("h"), geo) for n, c, _j in screen_cols(g, rows, e2l)]
    n_geo = len((geo or {}).get("names") or [])
    mine = [{r[0]: r[1][j] for r in rows if r[1][j]} for j in range(len(names))]
    plain = lambda n: re.sub(r"[ ·&,/()\-]", "", TAIL.sub("", n))                            # noqa: E731
    own = [ko(TAG2.sub("", n)) for n in names]             # 'その他 (2)' — 재료가 못 이은 같은 이름. 때가 안 겹치면 아래에서 한 줄이 된다
    done = lambda n: bool(HANGUL.search(n)) and not CJK.search(n)                              # noqa: E731  한글로 다 옮긴 이름인가
    item = lambda n, o: MONEY.search(n) and not MONEY.search(o) or FEE.fullmatch(n) and not re.search("로열티|라이선스|기타", o)      # noqa: E731  매출 항목 이름인가
    at = {}
    for n, _c, j in scr:
        at.setdefault(n, j)
    out = [(n, at[n]) if trust and n in at else None for n in own]
    both = max((lab for _n, c, _j in scr for lab in c), key=order, default=None)               # 두 그림이 다 가진 마지막 기간
    dup = {n for n, _c, j in scr if j is not None and sum(n == x[0] and x[2] is not None for x in scr) > 1}         # 매출 그림에 같은 이름이 두 줄(드리콤)
    cand = []
    for j, a in enumerate(mine):
        if out[j] or not a or names[j] in keep:
            continue
        end = max(a, key=order)
        for z, (n, b, i) in enumerate(scr):
            g = z >= len(scr) - n_geo                      # 지역 그림의 줄
            sh = [lab for lab in a if lab in b]
            if not sh:
                continue
            hit = sum(same_val(a[lab], b[lab]) for lab in sh)
            just = sum(abs(a[lab] - b[lab]) <= .002 * abs(b[lab]) for lab in sh)              # 값이 똑같은 칸
            two = sorted(sh, key=order)[-2:]               # 겹치는 마지막 두 칸이 똑같다 — 앞 칸은 매출 그림이 고쳐 쓰기 전 값일 수 있다(도쿄해상 3Q25)
            twin = not trust and len(two) == 2 and all(abs(a[lab] - b[lab]) <= .0005 * abs(b[lab]) for lab in two)
            late = twin and ago(two[1], both) <= 3
            few = twin or just == len(sh) and (len(sh) == 2 or len(sh) == 1 and len(a) < 3)     # 겹치는 칸이 한둘뿐이면 다 똑같을 때만
            was = max(b, key=order)
            if not (few or hit >= 3 and (hit >= (.7 if trust else .4) * len(sh) or just >= 3 and not trust)) or "옛" in n and order(end) > order(was) and ago(end, both) <= 4:
                continue                                   # 옛 기준 줄의 이름을 지금도 이어지는 사업부에 붙이지 않는다
            if g and not trust and done(own[j]) and not kin(own[j], n) and not ("기타" in n if "기타" in own[j] else AREA.search(own[j])):
                continue                                   # 우연히 매출이 같은 나라다 — 카지노 하나뿐인 싱가포르(마리나 베이 샌즈), 광산 하나뿐인 멕시코(팔마레호)
            cand.append((late, hit, own[j] == n, hit / len(sh), i is not None, -j, n, i, few and hit < 3 and plain(own[j]) != plain(n)))
    apart = lambda a, b: any(max(map(order, x)) < order(c) <= min(map(order, y)) for c in cuts for x, y in ((a, b), (b, a)))      # noqa: E731
    long = {(-c[5], c[6]) for c in cand if c[1] >= 3}
    # 지금 이름이 옛 이름을 이긴다(late) — 매출 그림은 사업부 이름이 바뀐 해에 줄을 갈아타서, 맞은 칸 수로만 고르면 '업무&솔루션' 이 옛 줄 '테크놀로지&솔루션' 이 된다(DTS).
    # 다만 그 이름이 본디 우리 다른 줄 것이면(레스터 '반도체및전자부품' 줄에 작은 '환경에너지' 를 얹어 놓았다) 매출 그림 쪽이 틀린 것이다
    busy = lambda j: {r[0] for r in rows if r[1][j] is not None or r[2][j] is not None}   # noqa: E731
    cand = [c for c in cand if not c[0] or plain(own[-c[5]]) == plain(c[6]) or not any(z != -c[5] and n == c[6] and plain(own[z]) == plain(n) and busy(z) & busy(-c[5]) for z, n in long)]
    def far(z, j):
        """때가 안 겹치는 두 줄이 이름은 딴판이고 크기도 1.6배(이름이 닮았으면 세 배) 넘게 다르다 — 매출 그림이 한 줄로 이어 놓았어도 같은 사업부가 아니다
        (오이식스 '택배 사업' ↔ 'BtoB 구독', 세이카산업 '전력' ↔ '프로덕트', 메이코네트워크 '입시학원' ↔ '일본어학교')."""
        if busy(z) & busy(j) or not done(own[z]) or not done(own[j]) or plain(own[z]) == plain(own[j]):
            return False
        a, b = sorted((sorted(mine[x], key=order) for x in (z, j)), key=lambda x: order(x[0]) if x else (0, 0))
        a, b = (median(abs(mine[z][x] if x in mine[z] else mine[j][x]) for x in y) if y else 0 for y in (a[-4:], b[:4]))
        return bool(a and b) and abs(log(a / b)) > log(3 if kin(own[z], own[j]) else 1.6)
    # 매출 그림이 옛 이름을 지금 사업부에 달고 있다(랩코프 '코밴스 신약 개발') — 옛 이름은 그 이름을 쓰던 우리 줄 것이다
    cand = [c for c in cand if kin(own[-c[5]], c[6]) or not any(z != -c[5] and n == c[6] and plain(own[z]) == plain(n) and far(z, -c[5]) for z, n in long)]
    his = [o and o[0] for o in out]                        # 짝지은 매출 그림 줄의 이름(화면에 쓸 이름과 다를 수 있다)
    for *_rank, j, n, i, few in sorted(cand, key=lambda c: c[:6], reverse=True):
        j = -j
        if few and any(z != j and mine[z] and (h == n or (z, n) in long) and apart(mine[z], mine[j]) for z, h in enumerate(his)):
            continue
        # 매출 그림의 한 줄에 우리 줄 둘이 걸리면, 때가 안 겹칠 때만(이름만 바뀐 같은 사업부) 같은 이름을 준다
        if not out[j] and not any(h == n and (busy(z) & busy(j) or not trust and far(z, j)) for z, h in enumerate(his) if z != j):
            # 매출 그림 쪽이 덜 옮겨진 이름(TR)이거나 매출 항목 이름(엘리번스 캐럴론Rx ↔ '제품 매출')이면 우리 것
            mine_ok = done(own[j]) and (not HANGUL.search(n) or n in dup or item(n, own[j]))
            first = next((o[0] for o, h in zip(out, his) if h == n and o and n not in dup), None)
            out[j], his[j] = (first or (own[j] if mine_ok and not any(o and o[0] == own[j] for o in out) else n), i), n
    # 매출 그림은 밖에 판 것만, 이익 표의 매출은 사업부끼리 판 것까지일 때가 있다(혼다 미국 상장 — 2% 차이). 여섯 칸 넘게 늘 15% 안이고 다른 줄은 다 멀면 같은 줄이다.
    # 이름이 딴판이면 두 그림의 줄 수가 같을 때만 — 매출을 상품별로 그린 회사에서 크기만 비슷한 줄이 걸린다(리버티글로벌 '영국·아일랜드' ↔ '가정용 유선')
    here = [(n, b, i) for n, b, i in scr if i is not None and b]
    end8 = [r[0] for r in rows[-8:]]
    level = len({own[j] for r in rows[-8:] for j, x in enumerate(r[1]) if x}) == len({n for n, b, _i in here if any(x in b for x in end8)})
    left = [x for x in here if x[0] not in {o[0] for o in out if o}]
    for j, a in enumerate(mine):
        if out[j] or trust or own[j] in at or names[j] in keep or not a:       # 손값에는 안 쓴다 — '북미' 를 '의료 서비스' 로 바꾼다(프레제니우스메디컬 — 몫이 비슷할 뿐이다)
            continue
        gap = lambda b: sorted(abs(log(a[lab] / b[lab])) if a[lab] * b[lab] > 0 else 9 for lab in a if lab in b)    # noqa: E731,B023
        rank = sorted((g[len(g) // 2], n, i) for n, g, i in ((n, gap(b), i) for n, b, i in left) if len(g) >= 6 and len(g) >= .5 * len(a) and g[-1] <= .15)
        if rank and len({r[1] for r in rank}) == 1 and (not done(own[j]) or kin(own[j], rank[0][1]) or level) and all(not g or g[len(g) // 2] > .3 for g in (gap(b) for n, b, _i in here if n != rank[0][1])):
            n, i = rank[0][1:]
            if not any(o and o[0] == n and busy(z) & busy(j) for z, o in enumerate(out)):
                out[j] = (own[j] if done(own[j]) and (not HANGUL.search(n) or item(n, own[j])) else n, i)
    for j, n in enumerate(own):
        if out[j]:
            continue
        if not trust and n not in at:                      # '○○ 사업부' 와 '○○ 사업' 처럼 꼬리만 다르고 때가 안 겹치면 같은 줄이다
            twin = {o[0] for z, o in enumerate(out) if o and TAIL.sub("", o[0]) == TAIL.sub("", n) and not busy(z) & busy(j)}
            n = twin.pop() if len(twin) == 1 else n
        if any(o and o[0] == n and busy(z) & busy(j) for z, o in enumerate(out)):
            # 서로 다른 두 줄이 같은 이름이 되면 안 된다 — 때가 겹치면 뒤엣것은 원문 이름을 쓴다
            used = {o[0] for o in out if o}
            n = names[j] if names[j] not in used and not CJK.search(names[j]) else next(f"{n} ({x})" for x in range(2, 99) if f"{n} ({x})" not in used)
        out[j] = (n, at.get(n))
    return [o[0] for o in out], [o[1] for o in out]


def twins(names, rows, ko, weak=True):
    """서류마다 이름이 다른 같은 사업부를 한 줄로 — 이익이 한 번도 같이 안 나온 두 줄만. 원문 이름이 같거나(꼬리 '(2)' 로 갈림), 이름이 닮고(간병 케어 ↔ 간병·재활)
    세 번 넘게 갈아타며 몫도 비슷하고 서로 말고는 짝이 될 줄이 없을 때. 이름이 안 닮았으면 안 잇는다 — 사업부를 바꾼 해에는 새 기준으로 고쳐 쓴 지난해 칸이
    사이사이 끼어 갈아타는 것처럼 보인다(삿포로 '국내' ↔ '주류', 12/24). 이름은 더 자주 나온 쪽."""
    bare = lambda n: re.sub(r" \(\d\)$", "", n)                                              # noqa: E731
    his = lambda j: [r for r in rows if r[2][j] is not None]                                  # noqa: E731
    part = lambda j: [r[1][j] / size(r[1]) for r in his(j) if r[1][j]]                        # noqa: E731

    while True:
        same, like = [], []
        for k in range(len(names)):
            for j in range(k):
                on = [j if r[2][j] is not None else k for r in rows if (r[2][j] is None) != (r[2][k] is None)]
                if any(r[2][j] is not None and r[2][k] is not None for r in rows) or len(set(on)) < 2:
                    continue
                if ko(bare(names[j])) == ko(bare(names[k])):
                    same.append((j, k, on[-1]))
                    continue
                x, y = part(j), part(k)
                if kin(ko(bare(names[j])), ko(bare(names[k]))) and sum(a != b for a, b in zip(on, on[1:])) >= 3 and x and y and 1 / 1.6 <= median(x) / median(y) <= 1.6:
                    like.append((j, k, on[-1]))
        one = [p for p in like if weak and sum(p[0] in q[:2] or p[1] in q[:2] for q in like) == 1]
        if not same and not one:
            return names, rows
        j, k, last = (same or one)[0]
        q = max((j, k), key=lambda z: (not CJK.search(ko(bare(names[z]))), not ODD.search(ko(bare(names[z]))), len(his(z)), z == last))
        names = names[:j] + [bare(names[q])] + names[j + 1:k] + names[k + 1:]
        for r in rows:
            q = k if r[2][j] is None and (r[2][k] is not None or r[1][j] is None) else j
            for z in (1, 2):
                r[z] = r[z][:j] + [r[z][q]] + r[z][j + 1:k] + r[z][k + 1:]


def fold(names, at, rows):
    """같은 이름을 받은 줄(때가 안 겹치는 것)을 한 줄로."""
    uniq = list(dict.fromkeys(names))
    if len(uniq) == len(names):
        return names, at, rows
    first = lambda v, n: next((v[j] for j, m in enumerate(names) if m == n and v[j] is not None), None)    # noqa: E731
    return uniq, [at[names.index(n)] for n in uniq], [[r[0], [first(r[1], n) for n in uniq], [first(r[2], n) for n in uniq], r[3]] for r in rows]


def paint(at, sg):
    """색 번호 — 매출 그림의 그 줄과 같은 번호, 거기 없는 줄은 두 그림에서 안 쓰는 번호부터."""
    num = (sg or {}).get("ci") or list(range(len((sg or {}).get("names") or [])))
    pts = ((sg or {}).get("pts") or [])[-8:]
    live = {c % NCOL for j, c in enumerate(num) if any(r[j + 1] is not None for r in pts)}
    ci = [None if j is None else num[j] for j in at]
    used = {c % NCOL for c in ci if c is not None}
    for j, c in enumerate(ci):
        if c is None:
            free = [x for x in range(NCOL) if x not in used | live] or [x for x in range(NCOL) if x not in used] or [j % NCOL]
            ci[j] = free[0]
            used.add(free[0])
    return ci


# ── 검산 ────────────────────────────────────────────────────────────
def summ(v):
    return sum(x for x in v if x is not None)


def size(v):
    return sum(abs(x) for x in v if x)


def usual(vals):
    """(가운뎃값, 가운뎃값에서 떨어진 거리의 가운뎃값)."""
    md = median(vals)
    return md, median(abs(v - md) for v in vals)


def sums(rows, tot, note, scr=None):
    """소계 줄을 비운다 — 다른 줄 몇 개를 더한 것과 매출·이익이 다 같은 줄(레나 '주택건설 계', 특수도업 '테크니컬 세라믹스'). 막대 합이 두 배가 된다.
    셋 이상의 합과 늘 비슷한 줄(12% 안, 여덟 칸 넘게 아홉에 아홉)도 — 엑셀론 '페프코 홀딩스' 와 그 아래 전력회사 셋. 매출 그림에 소계만 있으면 아래 것들을 비운다."""
    n = len(rows[0][1]) if rows else 0
    if not 3 <= n <= 13 or sum(bool(t[0]) and size(r[1]) > 1.1 * t[0] for r, t in zip(rows, tot)) < 4:
        return
    same = lambda r, js, j, e=.002: all(abs(sum(r[z][i] for i in js) - r[z][j]) <= max(e * abs(r[z][j]), 1.5e6 if abs(r[1][j]) > 1e9 else 0) for z in (1, 2))   # noqa: E731
    for j in range(n):
        his = [r for r in rows if r[1][j] and r[2][j]]
        for r0 in his[-1:] + his[len(his) // 2:len(his) // 2 + 1]:
            on = [i for i in range(n) if i != j and r0[1][i] and r0[2][i] is not None]
            done = False
            for e, least, some, rate in ((.002, 2, 4, .7), (.12, 3, 8, .9)):
                js = next((c for m in range(least, len(on) + 1) for c in combinations(on, m) if same(r0, c, j, e)), None)
                hit = [r for r in his if js and all(r[1][i] is not None and r[2][i] is not None for i in js)]
                good = [r for r in hit if same(r, js, j, e)]
                if len(good) >= some and len(good) >= rate * len(hit):
                    note("소계 줄", hit[-1][0], len(hit))
                    for r in hit:
                        for i in js if scr and scr[j] and not any(scr[i] for i in js) else [j]:
                            r[1][i] = r[2][i] = None
                    done = True
                    break
            if done:
                break


def sold(rows, tot, scr, note):
    """팔아 버려 회사 총매출에서 빠진 사업부(3M 헬스케어 1Q23~1Q24)와 두 번 센 소계(컴캐스트 'NBC 유니버설') — 매출 그림에 있는 줄만으로 이미 총매출이 차고,
    그 줄을 빼야 (부문 합 − 회사 영업이익)이 그 회사의 보통 크기에 가까워지는 칸을 비운다. 매출이 거의 사내 거래뿐인 진짜 사업부(인텔 파운드리)는 넣어야 맞으므로 남는다."""
    gap = lambda r, t, js: (sum(r[2][j] for j in js) - t[1]) / t[0]                           # noqa: E731
    odd, fine = [], []
    for r, t in zip(rows, tot):
        if not t[0] or t[0] <= 0 or t[1] is None:
            continue
        on = [j for j, x in enumerate(r[2]) if x is not None and r[1][j]]
        yes = [j for j in on if (scr[j] or {}).get(r[0])]
        a, b = (sum(r[1][j] for j in js) / t[0] for js in (yes, on))
        if len(yes) >= 2 and .95 <= a <= 1.05 and b >= 1.08:
            odd.append((r, t, on, yes))
        elif len(on) >= 2 and .85 <= b < 1.08:
            fine.append((r, t, on))
    out = {}
    for r, t, on, yes in odd if len(fine) >= 4 else []:
        near8 = sorted(fine, key=lambda x: abs(ago(x[0][0], r[0])))[:8]
        g = median(gap(*x) for x in near8)
        if abs(gap(r, t, yes) - g) < abs(gap(r, t, on) - g):
            for j in on:
                if j not in yes and r[1][j] >= .03 * t[0]:
                    out.setdefault(j, []).append(r)
    for j, his in out.items():                             # 한 칸뿐이면 매출 그림이 빠뜨린 것일 수 있다(메트라이프). 거의 다 걸리면 줄째로(발라리스 'ARO' — 지분법 회사)
        live = [r for r in rows if r[2][j] is not None]
        if len(his) >= 2:
            his = live if len(his) >= .8 * len(live) else his
            note("총매출에 없는 줄(판 사업·소계)", his[-1][0], len(his))
            for r in his:
                r[1][j] = r[2][j] = None


def turn(rows, scr, note):
    """재료가 어떤 표에서만 두 사업부의 이름을 맞바꿔 단 것을 되돌린다 — 나가세산업은 옛 '자동차·에너지' 를 '전자·에너지' 에 이어 붙였고, 닛토보는 해마다
    반년 표의 두 줄이 뒤집혀 그 분기와 다음 분기(누계에서 뺀 값)가 함께 틀렸다. 이름이 같은 매출 그림이 증인이다: 되돌린 매출이 그림과 똑같은 칸(만분의 5)이
    셋을 넘고 두 사업부의 이익률 차이도 멀쩡한 분기들과 훨씬 가까워질 때만 매출·이익을 함께 되돌린다. 안 그러면 그림 쪽이 뒤집힌 것이다(라인야후 2Q18
    커머스·미디어, 옴론 2Q19 사회시스템·전자부품)."""
    at = {ix(r[0]): r for r in rows if r[0][1] == "Q"}
    gap = lambda v: v[2] / v[0] - v[3] / v[1]              # 두 사업부 이익률의 차이                                    # noqa: E731
    for a in range(len(scr)):
        for b in range(a + 1, len(scr)):
            pic = scr[a] or {}, scr[b] or {}
            old = {z: (r[1][a], r[1][b], r[2][a], r[2][b]) for z, r in at.items() if r[1][a] and r[1][b] and r[2][a] is not None and r[2][b] is not None}

            def same(z, v, t):
                return [abs(x - c[at[z][0]]) <= max(t * abs(c[at[z][0]]), 1.1e6) for x, c in zip(v, pic) if c.get(at[z][0])]
            good = [z for z, v in old.items() if min(v[:2]) > 0 and same(z, v, .002) and all(same(z, v, .002))]
            if len(good) < 4 or len(good) == len(old):
                continue
            new, form = {}, {}

            def off(z, v):                                 # 철을 타므로 다른 해의 같은 분기와 견준다(옴론 사회시스템은 봄마다 적자다)
                like = [gap(old[y]) for y in good if (y - z) % 4 == 0]
                return abs(gap(v) - median(like if len(like) > 1 else [gap(old[y]) for y in good]))

            def tries(z):
                """(0,0) 그 분기 값이 통째로 뒤집힘 · (1,m) 이 누계표가 뒤집힘 · (2,m) 앞 누계표가 뒤집힘 — 앞 m 분기의 (되돌린) 누계로 다시 뺀다"""
                x, y, p, q = old[z]
                yield (0, 0), (y, x, q, p)
                for m in (1, 2, 3):
                    if any(z - i not in old for i in range(1, m + 1)):
                        return
                    d, e = (sum((new.get(z - i) or old[z - i])[w + 1] - (new.get(z - i) or old[z - i])[w] for i in range(1, m + 1)) for w in (0, 2))
                    yield (1, m), (y + d, x - d, q + e, p - e)
                    yield (2, m), (x + d, y - d, p + e, q - e)
            for z in sorted(old):
                eye = same(z, old[z], .002)
                if eye and not all(eye):
                    hit = [(f, v) for f, v in tries(z) if min(v[:2]) > 0 and all(same(z, v, .0005))]
                    if hit:
                        form[z], new[z] = hit[0]
            if sum(len(same(z, v, 0)) for z, v in new.items()) < 3 or sum(off(z, v) for z, v in new.items()) > .5 * sum(off(z, old[z]) for z in new):
                continue
            for z in sorted(old):                          # 증인이 없는 분기 — 앞 표가 뒤집혔으면 거기서 뺀 값이고, 해마다 같은 자리가 뒤집혔으면 그 해도 그렇다(닛토보 4Q22~4Q23)
                if z in good or z in new or any(same(z, old[z], .002)):
                    continue
                want = [form[y] for y in sorted(form, key=lambda y: abs(z - y)) if (z - y) % 4 == 0][:2]
                want = {want[0]} if len(want) > 1 and want[0] == want[1] else set()
                if form.get(z - 1, (2, 0))[0] < 2:
                    want.add((2, form[z - 1][1] + 1))
                hit = [(f, v) for f, v in tries(z) if f in want and min(v[:2]) > 0 and off(z, v) < .5 * off(z, old[z])]
                if hit:
                    form[z], new[z] = hit[0]
            for z, v in new.items():
                r = at[z]
                r[1][a], r[1][b], r[2][a], r[2][b] = v
                note("맞바뀐 이름을 되돌린 줄", r[0], 2)


def mend(rows, tot, scr, note, split=False):
    """이익률의 분모(부문 매출)를 매출 그림에 맞춰 바로잡는다 — 자동 자료만. split = 매출과 이익을 다른 태그에서 읽는 자료(미국 — 매출만 틀릴 때가 많다).
    ㄴ 은 미국만 본다. 일본은 매출·이익이 한 칸(context)에서 나와 따로 놀지 않고, 뒤섞인 쪽이 매출 그림일 때가 많았다(12/24 실측 20곳)."""
    n = len(rows)
    both = [[r[1][j] / b[r[0]] for r in rows if r[1][j] and b.get(r[0])] for j, b in enumerate(b or {} for b in scr)]
    akin = [len(x) >= 4 and sum(abs(y - 1) <= .03 for y in x) >= .6 * len(x) for x in both]      # 평소 매출 그림과 같던 줄(그래야 '딴 줄' 이라고 할 수 있다)

    def steady(j, i):                                      # 매출 그림 쪽이 제 이웃과 이어지나 — 그쪽이 뒤섞인 칸(아사히 1Q24)이면 우리 줄을 탓하지 않는다
        nb = [scr[j][rows[z][0]] for z in range(max(0, i - 3), min(n, i + 4)) if z != i and (scr[j].get(rows[z][0]) or 0) > 0]
        return bool(nb) and scr[j][rows[i][0]] > 0 and .4 <= scr[j][rows[i][0]] / median(nb) <= 2.5
    long = [set() for _ in scr]                            # 넉 칸 넘게 이어서 다르면 뒤섞인 것이 아니라 옛 기준이다(일본담배 '담배' — 2021년까지는 해외담배)
    for j, b in enumerate(b or {} for b in scr):
        run = []
        for i, r in enumerate(rows + [None]):
            if r and r[1][j] and b.get(r[0]) and abs(r[1][j] / b[r[0]] - 1) > .03:
                run.append(i)
            elif not r or r[1][j] and b.get(r[0]):
                long[j] |= set(run) if len(run) > 3 else set()
                run = []
    last = -9                                              # 바로 앞에서 '뒤섞임' 으로 비운 줄
    for i, r in enumerate(rows):
        a, o, t = r[1], r[2], tot[i][0]
        v = [(b or {}).get(r[0]) for b in scr]
        has = [j for j, x in enumerate(o) if x is not None]
        # ㄱ 매출 줄을 작은 것(수수료 매출만)으로 골랐거나 못 찾았다 — 매출 그림 쪽 합이 총매출과 맞으면 그 매출로 나눈다(어슈런트 314 → 2,269백만 달러)
        if t and t > 0 and has:
            mine, his = (sum(x[j] or 0 for j in has) / t for x in (a, v))
            if .7 <= his <= 1.3 and not .6 <= mine <= 1.6:
                r[1] = [v[j] if j in has else x for j, x in enumerate(a)]
                note("매출을 매출 그림 것으로 바꾼 줄", r[0], 1)
                continue
        # ㄴ 줄 이름이 뒤섞였다(우리 칸이 딴 사업부의 매출과 똑같다). 매출만 뒤바뀐 것(테슬라 1Q22)인지 이익도 같이인지(AMD 2Q22)는 이웃 분기의 이익으로 가린다
        off = [j for j in range(len(a)) if akin[j] and i not in long[j] and a[j] and v[j] and abs(a[j] / v[j] - 1) > .2 and steady(j, i)]
        to = {j: next((k for k in range(len(a)) if k != j and a[k] and abs(a[k] / v[j] - 1) <= .0007), None) for j in off if split}
        if any(k is not None for k in to.values()):
            nb = {j: [rows[z][2][j] for z in range(max(0, i - 2), min(n, i + 3)) if z != i and rows[z][2][j] is not None] for j in off}
            if len(off) >= 2 and set(to.values()) == set(off) and all(nb.values()) and all(o[j] is not None for j in off):
                stay, move = (sum(abs(o[k] - median(nb[j])) for j, k in q.items()) for q in ({j: j for j in off}, to))
                if min(stay, move) <= .5 * max(stay, move):
                    r[2] = o if stay <= move else [o[to[j]] if j in to else x for j, x in enumerate(o)]
                    r[1] = [v[j] if j in to else x for j, x in enumerate(a)]
                    note("뒤바뀐 줄을 되돌림", r[0], len(off))
                    continue
            note("줄 이름이 뒤섞인 줄", r[0], len(has))
            r[1], r[2], last = [None] * len(a), [None] * len(o), i
        elif last == i - 1 and any(akin[j] and i not in long[j] and a[j] and v[j] and abs(a[j] / v[j] - 1) > .03 for j in has):
            note("줄 이름이 뒤섞인 줄", r[0], len(has))    # 그다음 결산 분기(연간 − 뒤섞인 아홉 달)도 같이 틀린다(AMD 4Q22)
            r[1], r[2] = [None] * len(a), [None] * len(o)


def check(rows, tot, note, trust=False, scr=None, names=None, split=False):
    """의심스러운 칸을 비운다(rows 를 제자리에서 고친다). note(까닭, 기간, 칸 수) 로 남긴다. trust = 사람이 공시 원문을 보고 적은 손값.
    scr = 줄마다 매출 그림의 같은 줄 {기간: 매출}(없으면 None). split = 매출과 이익을 따로 읽은 자료(미국) — 매출이 어긋난 칸이 하나뿐이면 그 칸만 본다.

    12/24 실측(손값 472곳): '이웃 기간의 열 배' 는 규칙으로 못 쓴다 — 걸린 69칸이 거의 다 진짜였다(에릭슨 엔터프라이즈 손상차손 −333억,
    BP 2Q20 −143억, 페트로브라스 가스관 매각). 이익은 매출과 달라 한 분기에 열 배가 되거나 부호가 바뀐다. 그래서 **매출까지 함께 어긋난 줄**과
    **회사 영업이익이 안 움직였는데 부문 합만 움직인 줄**을 잡고, 이익 칸 하나만 크다고는 지우지 않는다.
    """
    n = len(rows)
    near_ = lambda i, w=2: [z for z in range(max(0, i - w), min(n, i + w + 1)) if z != i]  # noqa: E731
    cut = {}                                               # 매출을 몇 사업부만 아는 줄 {줄: 남긴 매출} — 합으로 재는 검산(②)에서 뺀다

    def wipe(i, name):
        if any(x is not None for x in rows[i][2]):
            note(name, rows[i][0], sum(x is not None for x in rows[i][2]))
            rows[i][1], rows[i][2] = [None] * len(rows[i][1]), [None] * len(rows[i][2])
    # ⓪ 이익이 아닌 줄을 읽었다 — 부문 이익의 크기가 총매출보다도 크고 이웃의 다섯 배가 넘는데 회사의 영업이익·순이익은 안 그렇다(도쿄해상 1Q25·1Q26 −6조 엔)
    for i in range(n) if not trust else []:
        t, nb = tot[i], [size(rows[z][2]) for z in near_(i, 3) if size(rows[z][2])]
        if nb and t[0] and t[0] > 0 and t[1] is not None and size(rows[i][2]) > max(t[0], 5 * median(nb)) and abs(summ(rows[i][2]) - t[1]) > t[0] and not any(x and x * summ(rows[i][2]) > .15 * summ(rows[i][2]) ** 2 for x in t[1:4]):
            wipe(i, "이익이 아닌 것을 읽은 줄")
    # ① 다른 기간을 통째로 베낀 줄 — 매출 합이 총매출과 덜 맞는 쪽을 비운다(누계표의 '작년 같은 기간' 칸을 올해로 읽은 것)
    seen = {}
    off = lambda i: abs(summ(rows[i][1]) / tot[i][0] - 1) if tot[i][0] else 9              # noqa: E731
    for i, r in enumerate(rows):
        t = tuple(sorted(x for x in r[2] if x))            # 줄 이름이 서로 바뀐 채 베낀 것도(다카쇼 1Q26 = 1Q25, 한국과 기타가 자리바꿈)
        if len(t) >= 2:
            j = seen.setdefault(t, i)
            if j != i:
                bad = j if off(j) > off(i) else i
                if len(t) == 2 and off(bad) <= .01 and sorted(x for x in rows[i][1] if x) != sorted(x for x in rows[j][1] if x):
                    continue                               # 사업부가 둘뿐이면 우연히 같을 수 있다(SAIC 1Q24·2Q24 — 1억 2,400만·4,600만 달러) — 매출은 다르고 총매출과 맞는다
                seen[t] = i if bad == j else j
                wipe(bad, "다른 기간을 베낀 줄")
    # ①-2 결산 분기를 이름이 어긋난 채 뺀 줄 — 연간 값이 새 이름에 통째로, −9개월이 옛 이름에 선다. 합은 총매출과 맞아 합으로는 못 잡는다.
    # 첫 석 달과 반년의 기준이 달라도 이렇게 된다. 투자 사업만은 평가손이 매출이라 정말 음수다(SBI PE투자 3Q24 −92억 엔)
    if not trust:
        for i, r in enumerate(rows):
            for j, a in enumerate(r[1]):
                nb = [rows[z][1][j] for z in near_(i, 4) if (rows[z][1][j] or 0) > 0]
                if a and nb and a < -.02 * (tot[i][0] or size(r[1])) and not INVEST.search(names[j] if names else ""):
                    if split and off(i) <= .01 and -a < median(nb):
                        continue                           # 미국은 석 달 값이 공시에 그대로 있어 정말 음수다(시저스 디지털 1Q22 −5,300만 달러 — 판촉비가 매출보다 컸다). 뒤섞인 결산 분기는 세 분기 치만큼 크게 어긋난다
                    wipe(i, "부문 매출이 음수인 줄")
                    break
        # ①-2-2 이익 자리에 매출이 든 칸(서버번프로판 1Q22 프로판 517 = 517백만 달러) — 늘 그런 사업부(힐턴 수수료 · 마이크로칩 라이선스)는 진짜다
        for j in range(len(rows[0][1]) if rows else 0):
            on = [(i, r[2][j] / r[1][j]) for i, r in enumerate(rows) if r[2][j] is not None and (r[1][j] or 0) > 0]
            for i, x in on:
                if abs(x - 1) < 1e-6 and rows[i][1][j] > .05 * (tot[i][0] or size(rows[i][1])) and median(m for _i, m in on) < .6:
                    rows[i][2][j] = None
                    note("이익 자리에 매출이 든 칸", rows[i][0], 1)
    # ①-3 매출 그림과 어긋난 칸 — 평소 같던 줄이 그 기간만 20% 넘게 다르고, 우리 쪽이 이웃과도 더 동떨어졌다
    if not trust:
        far, bad = lambda v, nb: abs(log(v / median(nb))) if v > 0 and nb else 9, {}       # noqa: E731
        same_ = [(summ(r[2]) - t[1]) / t[0] for r, t in zip(rows, tot) if t[0] and t[0] > 0 and t[1] is not None and any(x is not None for x in r[2])]

        def drift(i, v):                                   # 사업부 몫이 이웃 기간의 몫에서 떨어진 거리의 합
            mate = [z for z in near_(i, 6) if all((x is None) == (y is None) for x, y in zip(rows[z][1], rows[i][1]))]      # 사업부를 새로 나눈 뒤와는 견주지 않는다(SWCC 1Q19)
            q = [[rows[z][1][j] / summ(rows[z][1]) for z in (mate if len(mate) > 2 else near_(i, 4)) if (rows[z][1][j] or 0) > 0 and summ(rows[z][1]) > 0] for j in range(len(v))]
            return sum(abs(x / summ(v) - median(b)) for x, b in zip(v, q) if x and b) if summ(v) else 9

        def sound(i):
            """어긋났지만 우리 줄이 옳다 — 합이 총매출 그대로이고, 부문 이익 합과 회사 영업이익의 차이도 늘 같고, 사업부 몫도 이웃과 같다(GS유아사 3Q25 · 일본소다 3Q24 — 그림 쪽이 옛 구분이다)."""
            t = tot[i]
            if len(same_) < 5 or not t[0] or t[1] is None or abs(summ(rows[i][1]) / t[0] - 1) > .01:
                return False
            a, b = usual(same_)
            mine = drift(i, rows[i][1])
            return abs((summ(rows[i][2]) - t[1]) / t[0] - a) <= max(3 * b, .01) and (mine <= .06 or mine <= min(.12, drift(i, [(z or {}).get(rows[i][0]) for z in scr])))
        for j, b in enumerate(scr or []):
            sh = [i for i, r in enumerate(rows) if b and r[1][j] and b.get(r[0])]
            if len(sh) < 2 or sum(abs(rows[i][1][j] / b[rows[i][0]] - 1) <= .03 for i in sh) < .5 * len(sh):
                continue
            for i in sh:
                a, v = rows[i][1][j], b[rows[i][0]]
                if a and abs(a / v - 1) > .2 and v > 0:
                    nb = [rows[z][1][j] for z in near_(i) if (rows[z][1][j] or 0) > 0]
                    if names and names[j].startswith("기타") and tot[i][0] and abs(summ(rows[i][1]) / tot[i][0] - 1) <= .01:
                        continue                           # 제품별 그림의 '기타' 는 부문의 '기타' 와 다른 줄이다(에자이 3Q21) — 우리 합이 총매출과 맞으면 둔다
                    if far(a, nb) > far(v, nb) + .2:
                        bad.setdefault(i, []).append((j, abs(a - v) > .05 * (tot[i][0] or size(rows[i][1]))))
        for i, js in bad.items():
            if sound(i):
                continue
            if any(b for _j, b in js) and not (split and len(js) == 1):
                wipe(i, "매출 그림과 크게 어긋난 줄")
                continue
            for j, _b in js:
                if rows[i][2][j] is not None:
                    nb = [rows[z][2][j] for z in near_(i, 3) if rows[z][2][j] is not None]
                    if not split or not nb or abs(rows[i][2][j] - median(nb)) > 2 * max(map(abs, nb)):
                        rows[i][2][j] = None               # 이익도 이웃과 동떨어졌다(누계를 읽은 것 — 랩코프 4Q22)
                    note("매출 그림과 어긋난 칸", rows[i][0], 1)
                r, v = rows[i], [(z or {}).get(rows[i][0]) for z in scr]
                for k, a in enumerate(r[1]):               # 이 칸에서 빠진 만큼 딴 줄에 얹혀 있다(아사히 4Q19 식품 → 기타)
                    if not split and k != j and a and v[k] and r[1][j] and abs(a / v[k] - 1) > .2 and abs((a + r[1][j]) / (v[k] + v[j]) - 1) <= .0015 and r[2][k] is not None:
                        note("매출 그림과 어긋난 칸", r[0], 1)
                        r[1][k] = r[2][k] = None
                rows[i][1][j] = None                       # 매출만 틀렸으면 이익은 두고 이익률만 뺀다(코노코필립스 캐나다 4Q22)
        # ①-4 사업부 몇 개만 이익이 든 줄 — 누적 막대가 반쪽으로 서면 이익이 준 것처럼 보인다. 이익은 다 있는데 매출만 모자라면 이익률만 뺀다
        def share(i, own=False):                           # 이익이 있는 사업부의 매출 ÷ 총매출. own = 우리 매출만(아니면 매출 그림과 견줘 큰 쪽)
            r, t = rows[i], tot[i][0]
            if not t or t <= 0 or not any(x is not None for x in r[2]):
                return None
            return sum(max(r[1][j] or 0, 0 if own else ((scr or [None] * len(r[2]))[j] or {}).get(r[0]) or 0) for j, x in enumerate(r[2]) if x is not None) / t

        def lack(i):                                       # 이웃 분기에는 있는데 이 줄에만 없는 이익의 몫 · 매출 그림에는 있는데 이익이 없는 사업부의 몫
            r, t, gone, new = rows[i], tot[i][0], 0, 0
            for j, x in enumerate(r[2]):
                a, b = ([abs(rows[z][2][j]) for z in q if rows[z][2][j] is not None] for q in (range(max(0, i - 3), i), range(i + 1, min(n, i + 4))))
                if x is None and (a and b and any(rows[z][2][j] is not None for z in near_(i, 1)) or i == n - 1 and len(a) > 1 and rows[i - 1][2][j] is not None or i == 0 and len(b) > 1 and rows[1][2][j] is not None):
                    gone += median(a + b)
                elif x is not None and all(rows[z][2][j] is None for z in near_(i, 1)):
                    new += abs(x)                          # 끝 칸에서 사업부를 새로 나눴거나 이 칸만 이름이 다르다 — 빠진 것이 아니다
            out = gone / (gone + sum(abs(x) for x in r[2] if x is not None)) if gone and new < .3 * gone else 0
            miss = sum((b or {}).get(r[0]) or 0 for b, x in zip(scr or [], r[2]) if x is None) / t if t and t > 0 else 0
            dark = sum(abs(x) for x, a, b in zip(r[2], r[1], scr or [None] * len(r[2])) if x is not None and a is None and not (b or {}).get(r[0]))
            return max(out, miss if (share(i) or 1) < .6 and dark < .15 * size(r[2]) else 0)      # dark = 이익은 있는데 매출을 모르는 사업부(코닝 옛 구분) — 덮는 몫을 셈할 수 없다
        cov = [share(i, True) for i in range(n)]
        top = sorted(x for x in cov if x)[::-1]
        hi = min(1.1, median(top[:max(3, len(top) // 4)])) if len(top) >= 4 else None      # 1.1 — 사업을 판 뒤 총매출만 다시 쓴 칸(웨스턴디지털 3Q23~ 는 합이 총매출의 2.3배)이 잣대가 되면 멀쩡한 앞 칸이 모자라 보인다
        part = [i for i in range(n) if cov[i] is not None and not (hi and cov[i] >= .9 * hi or .97 <= cov[i] <= 1.03) and lack(i) >= .3]      # 매출 합이 평소만큼이거나 총매출 그대로면 다 있는 줄이다
        for i in part:
            wipe(i, "사업부 몇 개만 있는 줄")
        for i, x in enumerate(cov):
            if i not in part and hi and x is not None and x < .6 * hi and any(rows[i][1]):
                keep = []                                  # 매출 그림의 같은 줄과 같거나 그 사업부의 평소 몫만 하면 분모로 옳다(코닝 '광통신' — 나머지가 옛 구분이라 매출을 모를 뿐이다)
                for j, a in enumerate(rows[i][1]):
                    b = ((scr or [None] * (j + 1))[j] or {}).get(rows[i][0])
                    q = [rows[z][1][j] / tot[z][0] for z in near_(i, 6) if (rows[z][1][j] or 0) > 0 and tot[z][0] and tot[z][0] > 0]
                    keep.append(a if a and (abs(a / b - 1) <= .03 if b else len(q) >= 3 and .67 <= a / tot[i][0] / median(q) <= 1.5) else None)
                if keep != rows[i][1]:
                    note("매출이 모자라 이익률만 뺀 칸", rows[i][0], sum(a is not None and b is None for a, b in zip(rows[i][1], keep)))
                cut[i] = keep
        for i, v in cut.items():
            rows[i][1] = v
        for j in range(len(rows[0][1]) if rows else 0):    # 그러고 띄엄띄엄 남은 이익률은 추이가 아니다(휴마나 — 해마다 4분기만 매출이 맞다)
            on = [r[1][j] is not None for r in rows if r[2][j] is not None]
            if sum(on) < .6 * len(on) and sum(a != b for a, b in zip(on, on[1:])) > 3:
                for r in rows:
                    r[1][j] = None
    # ② 자릿수·기간이 틀린 줄 — 부문 매출 합이 이웃과도, 그 회사의 평소 '합 ÷ 총매출' 과도 몇 배 다르다(천 단위·누계를 석 달로 읽은 것)
    rate = [summ(r[1]) / t[0] if t[0] and t[0] > 0 and summ(r[1]) > 0 and i not in cut else None for i, (r, t) in enumerate(zip(rows, tot))]
    ok = [x for x in rate if x]
    ok2 = median(ok) if len(ok) >= 4 else None
    if len(ok) >= 4 and not trust:                         # 손값에서는 걸린 하나가 진짜였다(APAC 리소시스 — 상품 사업이 한 반기 사실상 쉬었다)
        md = median(ok)
        for i, x in enumerate(rate):
            nb = [size(rows[z][1]) for z in near_(i) if size(rows[z][1])]
            if x and nb and not .6 <= x / md <= 1.6 and not .97 <= x <= 1.03 and not .67 <= size(rows[i][1]) / median(nb) <= 1.5:
                wipe(i, "자릿수·기간이 틀린 줄")
            # 결산월을 바꾼 분기(퍼거슨 4Q25 — 11·12월 두 달치)와 주인이 바뀐 분기(파라마운트 3Q25 — 인수 뒤 55일치): 모든 사업부가 같은 비율로 모자란다
            side = [size(rows[z][1]) for z in near_(i, 1) if size(rows[z][1])]
            if x and x / md < .8 and side and size(rows[i][1]) < .8 * min(side):           # 앞뒤 분기 둘 다보다 뚝 작다(보험사는 투자 손익으로 총매출만 출렁인다)
                less = [rows[i][1][j] / tot[i][0] / median(q) for j, a in enumerate(rows[i][1]) if (a or 0) > 0
                        for q in [[rows[z][1][j] / tot[z][0] for z in near_(i, 3) if (rows[z][1][j] or 0) > 0 and rate[z]]] if q]
                if len(less) >= 2 and max(less) < .85 and max(less) < 1.4 * min(less):
                    wipe(i, "석 달이 안 되는 줄")
    # ③ 부문 합과 회사 영업이익의 차이(본사 비용·조정)가 평소와 크게 다르고, 회사 쪽은 그대로인데 부문 쪽이 움직인 줄
    gap = [None if t[0] is None or t[0] <= 0 or t[1] is None or not any(x is not None for x in r[2])
           else (summ(r[2]) / t[0], t[1] / t[0]) for r, t in zip(rows, tot)]
    diff = [None if g is None else g[0] - g[1] for g in gap]
    ok = [x for x in diff if x is not None]
    md, mad = usual(ok) if len(ok) >= 5 else (None, None)
    # 화면의 영업이익이 손상차손을 뺀 값일 때가 있다(일본 결산 분기 — 니콘 4Q25 화면 −77억·공시 −988억 엔). 공시 누계에서 뺀 값(tot 의 셋째)과 맞으면 안 이상하다
    alts = [[diff[i]] + ([summ(rows[i][2]) / t[0] - t[2] / t[0]] if len(t) > 2 and t[2] is not None else []) if diff[i] is not None else [] for i, t in enumerate(tot)]
    odd = lambda i, k, floor: md is not None and bool(alts[i]) and all(abs(d - md) > max(k * mad, floor) for d in alts[i])   # noqa: E731

    def real(i):
        """한 번뿐인 손익(영업권 손상·사업 매각 이익)이 정말 있었나 — 화면의 영업이익은 그것을 뺀 값이지만 순이익은 같이 움직인다(달러트리 4Q23 · 시그나 4Q20)."""
        ni = lambda z: tot[z][3] if len(tot[z]) > 3 else None                               # noqa: E731
        nb = [z for z in near_(i, 3) if ni(z) is not None and any(x is not None for x in rows[z][2])]
        if ni(i) is None or len(nb) < 2:
            return False
        a, b = summ(rows[i][2]) - median(summ(rows[z][2]) for z in nb), ni(i) - median(ni(z) for z in nb)
        return a * b > 0 and abs(b) >= .35 * abs(a)

    def lone(i):
        """줄이 어긋난 것이 칸 하나 탓이면 그 칸 — 이웃의 다섯 배가 넘고, 이웃만 하다고 치면 줄이 이 회사의 보통으로 돌아온다. 지주회사가 자회사에서
        받은 배당이 거의 다다(마쓰키요코코카라 '관리 서포트' 2Q26 431억 엔 — 합치면 상계된다). 나머지 칸은 회사 영업이익이 맞다고 해 주는 것이라 남긴다."""
        for j, o in enumerate(rows[i][2]):
            nb = [rows[z][2][j] for z in near_(i, 4) if rows[z][2][j] is not None]
            far = abs(o or 0) > (5 * median(map(abs, nb)) if nb else 2 * abs(tot[i][1]))
            if o and far and abs(diff[i] - (o - median(nb or [0])) / tot[i][0] - md) <= max(3 * mad, .01):
                return j
    if md is not None and not trust:
        for i in range(n):
            nb = [gap[z] for z in near_(i) if gap[z]]
            if len(nb) < 2 or not odd(i, 6, .02) or real(i) or rate[i] and ok2 and not .8 <= rate[i] / ok2 <= 1.25:      # 총매출이 이 칸만 다시 쓴 값(포티브 2Q24 — 분사)이면 견줄 수 없다
                continue
            j = lone(i)
            if j is not None:
                rows[i][1][j] = rows[i][2][j] = None
                note("혼자 튀어 회사 영업이익과 안 맞는 칸", rows[i][0], 1)
                continue
            far = abs(diff[i] - md)
            # 평소 딱 맞던 회사(가운뎃값에서 0.3% 안)가 두 사업부 넘게 같이 어긋나면 잣대를 반으로 — 기준이 다른 연간에서 9개월을 뺀 것이다
            # (글로리 1Q25: 국제기준 연간 − 일본기준 9개월). 하나만 어긋난 것은 자회사 배당일 때가 많아(일본페인트 '일본') 그대로 둔다
            move = [abs(o - median(q)) / tot[i][0] for j, o in enumerate(rows[i][2]) for q in [[rows[z][2][j] for z in near_(i, 3) if rows[z][2][j] is not None]] if o is not None and q]
            both = mad <= .003 and len(move) > 1 and sorted(move)[-2] >= .25 * far
            if odd(i, 8, .05 if both else .10) and abs(gap[i][0] - median(g[0] for g in nb)) >= .6 * far and abs(gap[i][1] - median(g[1] for g in nb)) <= .3 * far:
                wipe(i, "부문 합이 회사 영업이익과 따로 움직인 줄")
    # ④ 이익률이 말이 안 되는 칸(100% 초과 · −400% 미만). 이익률은 그리지 않고, 이익은 확인되는 것만 남긴다
    for j in range(len(rows[0][1]) if rows else 0):
        ms = {i: r[2][j] / r[1][j] for i, r in enumerate(rows) if r[2][j] is not None and r[1][j] and r[1][j] > 0}
        if not trust and len(ms) >= 4 and median(ms.values()) < .6:      # 매출 자리에 이익이 든 칸(라스베이거스 샌즈 '페리' 4Q23 6 = 6) — 이익률 100% 가 혼자 솟는다
            for i in [i for i, m in ms.items() if abs(m - 1) < 5e-4]:
                rows[i][1][j] = None
                note("매출이 이익과 똑같아 이익률만 뺀 칸", rows[i][0], 1)
        out = [i for i, r in enumerate(rows) if r[2][j] is not None and r[1][j] and r[1][j] > 0 and not -4 <= r[2][j] / r[1][j] <= 1]
        for i in out:
            a, o = rows[i][1][j], rows[i][2][j]
            big = abs(o) > .01 * (tot[i][0] or size(rows[i][1]) or 1)
            nb = [abs(rows[z][2][j]) for z in near_(i, 3) if rows[z][2][j]]
            like = any(z in out for z in near_(i, 3)) or nb and median(nb) >= abs(o) / 3      # 늘 그런 사업부(연구개발·투자부동산)
            if big and not trust and not like and (md is None or diff[i] is None or odd(i, 4, .03)) and not real(i):
                rows[i][2][j] = None
                note("이익률이 말이 안 되는 칸", rows[i][0], 1)
            else:
                note("뜻 없는 이익률(이익은 둠)", rows[i][0], 1)
            rows[i][1][j] = None                           # 이익률만 뺀다(이익률은 이 매출로 나눈 값이다)
        live = sum(r[1][j] is not None and r[2][j] is not None for r in rows)
        if len(out) >= 2 and len(out) >= .4 * (live + len(out)):   # 매출이 거의 없는 사업부는 이익률 줄을 통째로 뺀다 — 띄엄띄엄 남은 점은 추이가 아니다
            for r in rows:
                r[1][j] = None
    return rows


# ── 그림 하나 ───────────────────────────────────────────────────────
def picture(key, raw, fp, e2l, sg, ko, drop=(), why=None, geo=None, op=None, ni=None):
    """RAW 하나 -> 화면 꼴. 못 실으면 (None, 까닭). why = {까닭: [칸 수, 보기들]} · op = {종료일: 공시의 분기 영업이익}(일본) · ni = {종료일: 순이익}"""
    def note(name, lab, k=1):
        box = (why if why is not None else {}).setdefault(name, [0, []])
        box[0] += k
        box[1].append(f"{key} {lab}")
    f = {p[0]: (p[1], p[2] if len(p) > 2 else None) for p in fp.get("points") or []}
    if raw.get("cur") and fp.get("cur") and raw["cur"] != fp["cur"]:
        return None, f"통화 {raw['cur']}≠{fp['cur']}"
    names, trust = raw["names"], bool(raw.get("hand"))
    yen = fp.get("cur") == "JPY"
    rows, sg = periods(raw["pts"], e2l, fp.get("freq")), straight(sg, f, yen)
    rows = [r for r in (rows if trust else slide(rows, f, e2l, note, yen)) if int(r[0][2:]) >= 18 and r[0] not in drop]
    noseg = [n for n in names if (NOT_SEG.fullmatch(n) and " " not in n and "·" not in n if trust else NOT_SEG.fullmatch(ko(n)) or NOT_EN.fullmatch(n) or JUNK.search(n) or n.endswith("振替"))]
    if noseg:
        note("조정·합계 줄", "·".join(noseg), len(noseg))
    keep = [j for j in range(len(names)) if names[j] not in noseg and any(r[2][j] is not None for r in rows)]
    names = [names[j] for j in keep]
    rows = [[r[0], [r[1][j] for j in keep], [r[2][j] for j in keep], r[3]] for r in rows]
    if len(names) < 2:
        return None, "줄이 하나"
    if len(noseg) > 1 and not trust and not any(x for r in rows for x in r[1]):
        return None, "비용 항목뿐"                         # 부문별 '비용' 표를 이익으로 읽은 자료(코전트바이오 — 임상 단계별 연구비)
    if not trust:
        rows = [r for r in unshift(rows, sg, note, f) if int(r[0][2:]) >= 18]
        names, rows = part(*twins(names, rows, ko, not key.startswith("us:")), sg, e2l, note)
    names, at = pair(names, rows, sg, e2l, ko, trust, geo, [near(e2l, m[0]) or q_name(m[0]) for m in raw.get("marks") or [] if key.startswith("us:") and not trust],
                     () if trust else KEEP.get(key, ()))
    names, at, rows = fold([re.sub(r"\([一-鿿]+\)", "", n) if HANGUL.search(n) else n for n in names], at, rows)             # '기타 주(州)' — 한글 뒤 풀이 한자
    for j in [j for j, n in enumerate(names) if CJK.search(n)][::-1]:                        # 한글로 못 옮긴 이름 — 작은 줄이면 그 줄만, 크면 그 줄이 있는 분기를 뺀다
        his = [r for r in rows if r[1][j] is not None or r[2][j] is not None]
        if max(sum(abs(r[z][j] or 0) for r in his) / (sum(size(r[z]) for r in his) or 1) for z in (1, 2)) >= .05:
            note("한글로 못 옮긴 이름이 있는 분기 " + names[j], his[-1][0], len(his))
            rows = [r for r in rows if r not in his]
            if len(rows) < 3:
                return None, "한글로 못 옮긴 이름 " + names[j]
        else:
            note("한글로 못 옮긴 작은 줄", names[j], 1)
        names, at, rows = names[:j] + names[j + 1:], at[:j] + at[j + 1:], [[r[0], r[1][:j] + r[1][j + 1:], r[2][:j] + r[2][j + 1:], r[3]] for r in rows]
    tot = [total(r, f, e2l) + tuple((x or {}).get(r[3]) if r[0][1] == "Q" else None for x in (op, ni)) for r in rows]
    big = [size(r[1]) / t[0] for r, t in zip(rows, tot) if t[0] and t[0] > 0 and size(r[1])]
    if len(big) >= 3 and not .02 <= median(big) <= 50:
        return None, "단위가 이상함"                       # 백만·천·원 단위를 헷갈린 자료
    cols = {j: c for _n, c, j in screen_cols(sg, rows, e2l)}
    if not trust:
        turn(rows, [cols.get(j) for j in at], note)
        sums(rows, tot, note, [cols.get(j) for j in at])
        if key.startswith("us:"):
            sold(rows, tot, [cols.get(j) for j in at], note)
        mend(rows, tot, [cols.get(j) for j in at], note, key.startswith("us:"))
    rows = check(rows, tot, note, trust, [cols.get(j) for j in at], names, key.startswith("us:"))
    live = [r for r in rows if any(x is not None for x in r[2])]
    keep = [j for j in range(len(names)) if any(r[2][j] is not None for r in live)]           # 검산에서 다 비워진 사업부
    names, at, live = [names[j] for j in keep], [at[j] for j in keep], [[r[0], [r[1][j] for j in keep], [r[2][j] for j in keep], r[3]] for r in live]
    if len(names) < 2:
        return None, "줄이 하나"
    # 큰 사업부가 빠진 회사(콘에디슨 — 뉴욕 본체 CECONY 없이 작은 둘만): 매출을 아는 사업부가 총매출의 35% 도 못 덮고 이익 합도 회사와 딴판이면 안 싣는다
    last = [(r, t) for r, t in zip(rows, tot) if any(x is not None for x in r[2])][-8:]
    seen = [sum(a for a, b in zip(r[1], r[2]) if a and b is not None) / t[0] for r, t in last if t[0] and any(a and b is not None for a, b in zip(r[1], r[2]))]
    got = [summ(r[2]) / t[1] for r, t in last if t[1] and t[1] > 0]
    if not trust and len(seen) >= 2 and median(seen) < .35 and got and not .5 <= median(got) <= 2.5:
        return None, "큰 사업부가 빠짐"
    if len(live) < (3 if live and live[0][0][1] == "H" else 4):
        return None, "기간이 적음"
    if fp.get("points"):                                   # 멈춘 그림 — 매출 그림(build._weak_pic)과 같은 잣대
        a, b = order(live[-1][0]), order(fp["points"][-1][0])
        if (b[0] - a[0]) * 4 + b[1] - a[1] > 8:
            return None, "두 해 넘게 멈춤"
    if all(sum(x is not None for x in r[2]) <= 1 for r in live[-4:]):
        return None, "최근 네 칸이 줄 하나"
    num = lambda x: None if x is None else int(round(x))                                    # noqa: E731
    mg = lambda r, o: round(o / r * 100, 1) if o is not None and r and r > 0 else None      # noqa: E731
    m = [[r[0]] + [mg(a, b) for a, b in zip(r[1], r[2])] for r in live]
    out = {"names": names, "pts": [[r[0]] + [num(x) for x in r[2]] for r in live], "m": [r for r in m if any(x is not None for x in r[1:])],
           "b": raw.get("b") if raw.get("b") in BASIS else "부문이익", "ci": paint(at, sg),
           "_r": [[r[0]] + [None if o is None else num(a) for a, o in zip(r[1], r[2])] for r in live
                  if all(a is not None for a, o in zip(r[1], r[2]) if o is not None)]}        # 이익률을 셈한 사업부 매출 — lend 가 쓰고 뗀다
    marks = dashes(raw.get("marks") or [], live, trust)
    if marks:
        out["marks"] = marks
    return out, ""


def dashes(marks, live, trust):
    """기준이 바뀐 자리(점선) [[기간, 글]…]. 종료일로 적힌 것(미국·일본)은 그 기간 이름으로, 손값은 이름 그대로.
    자동 자료의 점선은 **줄이 정말 바뀐 자리만** 남긴다 — 이름을 값으로 이어 붙이고 나면 바뀐 것이 없는 점선이 절반이었다(아식스 14개, 12/24)."""
    labs, got = [r[0] for r in live], []
    for at, txt in marks:
        lab = at if re.match(r"\d[QH]\d\d$", at) else next((r[0] for r in live if (day(r[3]) - day(at)).days >= -SNAP), None)
        lab = lab if lab in labs else next((x for x in labs if lab and order(x) >= order(lab)), None)
        if lab and lab != labs[0] and lab not in [g[0] for g in got]:
            got.append([lab, txt])
    if trust:
        return got

    def turned(i):
        """바로 그 칸에서 끝난 줄(뒤 넉 칸에 없음)과 시작한 줄(앞 넉 칸에 없음)의 몫이 5% 를 넘나."""
        a, b = live[max(0, i - 4):i], live[i:i + 4]
        seen = lambda rs: {j for r in rs for j, x in enumerate(r[2]) if x is not None}     # noqa: E731
        part = lambda rs, js: sum(abs(r[2][j] or 0) for r in rs for j in js) / (sum(size(r[2]) for r in rs) or 1)    # noqa: E731
        return part(a, seen(a[-1:]) - seen(b)) > .05 or part(b, seen(b[:1]) - seen(a)) > .05
    real = [g for g in got if turned(labs.index(g[0]))]
    same = [g for g in got if g not in real] if len(got) <= 3 else []                      # 이름은 그대로인데 배분만 바꾼 것 — 셋을 넘으면 믿지 않는다
    out = []
    for g in sorted(real + same, key=lambda g: labs.index(g[0])):
        if not out or labs.index(g[0]) - labs.index(out[-1][0]) > (1 if g[0][1] == "H" else 3):      # 한 해 안에 잇달아 선 것은 첫 자리만
            out.append(g)
    return out


def fix(recs, out, seg, geo, say=print):
    """**이익 그림의 틀린 칸을 공시 값으로**(data/fix_cells.json 의 "sop", 12/24). 회사가 부문을 다시 나눠 옛 분기를 새 기준으로 다시 냈는데 자동으로는 못
    읽는 곳(닛폰페인트 2021 · IFF 2024~25)과 이익 줄이 빠진 분기(JT 의약)다. 꼴은 매출 쪽과 같다 —
      {"sop": {"rename": {옛: 새}, "cells": {기간: {사업부: 이익 | [이익, 매출] | null}}, "marks": [[기간, 글]], "unmark": [뗄 점선의 기간],
               "replace": {"names": […], "pts": [[기간, 이익…]]}, "basis": "순이익"}}      replace 가 있으면 그림을 통째로 새로 만든다
    `rename` 은 매출 그림과 이름을 맞춰 같은 색이 되게 할 때 쓴다(먼저 바꾸고 칸을 고친다). 이익률은 같이 적은 매출로, 안 적었으면 바로 위 매출(지역) 그림의 같은 이름·같은 기간 칸으로 셈한다. 둘 다 없으면 이익만 둔다."""
    n = 0
    for key, rec in recs.items():
        fx, g = rec.get("sop"), out.get(key)
        if fx and fx.get("replace"):                 # 통째로 새로(역합병으로 회사가 바뀐 곳)
            w = fx["replace"]
            g = out[key] = {"names": list(w["names"]), "pts": [list(r) for r in w["pts"]], "m": [], "_r": [], "b": fx.get("basis") or (g or {}).get("b") or "부문이익"}
        if not fx or not g:
            continue
        ren = fx.get("rename") or {}
        names, rows = [ren.get(x, x) for x in g["names"]], {r[0]: list(r[1:]) for r in g["pts"]}
        rate, sale = {r[0]: list(r[1:]) for r in g.get("m") or []}, {r[0]: list(r[1:]) for r in g.get("_r") or []}
        pics = [(q["names"], {r[0]: r[1:] for r in q["pts"]}) for q in (seg.get(key), geo.get(key)) if q]
        for lab, cells in (fx.get("cells") or {}).items():
            for nm, v in cells.items():
                nm = nm if nm in names else next((x for x in names if fixcells.flat(x) == fixcells.flat(nm)), nm)
                if nm not in names:
                    if v is None:
                        continue
                    names.append(nm)
                    for box in (rows, rate, sale):
                        for r in box.values():
                            r.append(None)
                i = names.index(nm)
                p, a = v if isinstance(v, list) else (v, None)
                if p is not None and a is None:
                    a = next((at[lab][ns.index(nm)] for ns, at in pics if nm in ns and lab in at and at[lab][ns.index(nm)] is not None), None)
                for box, x in ((rows, p), (sale, a if p is not None else None), (rate, round(p / a * 100, 1) if p is not None and a and a > 0 and -4 <= p / a <= 1 else None)):
                    box.setdefault(lab, [None] * len(names))[i] = x
        live = [i for i in range(len(names)) if any(r[i] is not None for r in rows.values())]
        labs = sorted((lab for lab, r in rows.items() if any(x is not None for x in r)), key=order)
        g["names"] = [names[i] for i in live]
        g["pts"], g["m"], g["_r"] = ([[lab] + [box[lab][i] for i in live] for lab in labs if lab in box and (box is rows or any(x is not None for x in box[lab]))]
                                     for box in (rows, rate, sale))
        marks = {m[0]: m[1] for m in g.get("marks") or [] if m[0] not in (fx.get("unmark") or [])} | {m[0]: m[1] for m in fx.get("marks") or []}
        g.pop("marks", None)
        if marks:
            g["marks"] = sorted(([lab, t] for lab, t in marks.items() if lab in labs), key=lambda m: order(m[0]))
        sg = seg.get(key) or {"names": []}
        g["ci"] = paint([sg["names"].index(x) if x in sg["names"] else None for x in g["names"]], sg)
        n += 1
    say(f"  사업부별 이익의 틀린 칸을 공시 값으로: {n:,}그림")
    return n


def align(out, seg, say=print):
    """이익 그림의 줄 이름이 매출 그림과 띄어쓰기·'사업' 만 다르면 매출 그림의 이름으로(12/24) — 같은 사업부가 두 그림에서 딴 색이 되던 것."""
    n, flat = 0, fixcells.flat
    for key, g in out.items():
        sg = seg.get(key)
        if not sg:
            continue
        free = {}
        for x in sg["names"]:
            free.setdefault(flat(x), []).append(x)
        names = list(g["names"])
        for i, x in enumerate(names):
            to = free.get(flat(x)) or []
            if x not in sg["names"] and len(to) == 1 and to[0] not in names and sum(flat(y) == flat(x) for y in names) == 1:
                names[i] = to[0]
        if names != g["names"]:
            g["names"] = names
            g["ci"] = paint([sg["names"].index(x) if x in sg["names"] else None for x in names], sg)
            n += 1
    if n:
        say(f"  이익 그림의 줄 이름을 매출 그림에 맞춤: {n:,}곳")
    return n


def gap(a, b):
    """두 분기의 사업부 비중이 얼마나 다른가(0 = 같음, 1 = 겹치는 줄 없음)."""
    u, v = ([max(x or 0, 0) for x in r] for r in (a, b))
    p, q = sum(u) or 1, sum(v) or 1
    return sum(abs(x / p - y / q) for x, y in zip(u, v)) / 2


def right(out, seg, geo, fin_pk, say=print):
    """**한 분기만 비중이 튀는 매출 막대를 이익 자료의 사업부 매출로 바로잡는다**(12/24). 합은 회사 매출과 맞아 합 검산으로는 안 보인다.
      · 다시 낸 연간에서 옛 기준 아홉 달을 뺀 결산 분기(마이크로소프트 2Q23 431·90·40억 — 진짜는 183·240·139억)
      · 두 줄이 뒤바뀐 분기(야후재팬 2Q19 커머스 ↔ 미디어) · 누계가 석 달 칸에 앉은 분기(브리지스톤·마루베니 3Q26)
    이익 자료는 서류 한 장 안에서 매출과 이익을 같이 읽어 기준이 섞이지 않는다. 아래를 다 볼 때만 —
      ① 같은 이름의 값이 다른 분기에서는 2% 안(여섯 칸 넘게, 열에 여덟 넘게) — 같은 부문, 같은 정의다
      ② 이익 자료 쪽 합이 회사 매출과 3% 안이고 지금 막대보다 매출에서 멀지 않다
      ③ 지금 막대는 앞뒤 분기 어느 쪽과도 안 닮았고, 이익 자료 쪽은 한쪽과 닮았다. 지금 막대가 한쪽 이웃과 같은 기준이면 나눔이 바뀐 자리일 뿐이라 둔다"""
    done = []
    for k, s in out.items():
        f = {p[0]: p[1] for p in (fin_pk.get(k) or {}).get("points") or [] if p[1] and p[1] > 0}
        rows = {r[0]: r[1:] for r in s.get("_r") or [] if r[0] in f and sum(x is not None for x in r[1:]) >= 2}
        for box in (seg, geo):
            g = box.get(k)
            if not g or not rows:
                continue
            have = {r[0]: r for r in g["pts"]}
            labs = sorted(have, key=order)
            at = [g["names"].index(n) if n in g["names"] else None for n in s["names"]]
            cells = [(have[lab][i + 1], v) for lab, r in rows.items() if lab in have for i, v in zip(at, r) if i is not None and v is not None and have[lab][i + 1] is not None]
            ok = sum(abs(a - b) <= .02 * max(abs(a), abs(b), 1) for a, b in cells)
            if ok < 6 or ok < .8 * len(cells):
                continue
            for lab in [x for x in labs if x in rows]:
                now, new = have[lab][1:], [None] * len(g["names"])
                if any(i is None and v for i, v in zip(at, rows[lab])):          # 매출 그림에 없는 줄이 있으면 통째로 못 바꾼다
                    continue
                for i, v in zip(at, rows[lab]):
                    if i is not None:
                        new[i] = v
                fit = lambda v: abs(sum(x for x in v if x is not None) / f[lab] - 1)
                for i, v in enumerate(now):                                      # 이익 자료에 없는 줄(본사 등)은 합이 회사 매출에 더 가까워질 때만 남긴다
                    if i not in at and v is not None and fit(new[:i] + [v] + new[i + 1:]) < fit(new):
                        new[i] = v
                off, was = fit(new), fit(now)
                if off > .03 or off > was + .005 or all(abs((a or 0) - (b or 0)) <= .005 * f[lab] for a, b in zip(now, new)):
                    continue
                i = labs.index(lab)
                near_ = [have[x][1:] for x in labs[max(0, i - 1):i] + labs[i + 1:i + 2] if abs(order(x)[0] - order(lab)[0]) <= 1]
                a, b = [gap(now, x) for x in near_], [gap(new, x) for x in near_]
                if not near_ or min(b) + .03 >= min(a) or min(b) > .16 or was <= .03 and any(x <= .08 and y > x + .1 for x, y in zip(a, b)):
                    continue
                have[lab][1:] = new
                done.append(f"{k} {lab}")
    say(f"  한 분기만 비중이 튀던 매출 막대를 이익 자료의 사업부 매출로 바로잡음: {len(done):,}분기 {len({d.split()[0] for d in done}):,}곳 — " + " · ".join(done[:60]))


def lend(out, seg, geo, fin_pk, say=print):
    """**매출 그림에 없는 기간을 이익 자료의 사업부 매출로 채운다**(12/24). 이익률은 1Q18 부터 있는데 매출 막대는 2Q20 부터거나(소니) 아예 없는
    회사(콴타)가 346곳 2,223분기였다. 새 숫자가 아니라 이익률을 셈할 때 쓴 바로 그 매출이다. 아래를 다 볼 때만 —
      ① 이익이 있는 사업부는 매출도 빠짐없이 있다(picture 의 "_r")
      ② 두 그림이 같이 있는 기간에서 같은 이름의 값이 2% 안 — 세 칸 넘게, 열에 아홉 넘게. 사업부가 곧 지역인 회사는 지역 그림에서 본다
      ③ 합 ÷ 회사 매출이 그 그림의 평소 비율(처음 세우는 그림은 1.0)과 3% 안
    매출 그림에 줄이 반쪽만 있던 분기(합이 평소보다 5% 넘게 모자람)도 이 줄로 바꾼다."""
    done, new, ex, swap = Counter(), [], [], []
    for k, s in out.items():
        rows = {r[0]: r[1:] for r in s.pop("_r", None) or [] if sum(x is not None for x in r[1:]) >= 2}
        f = {p[0]: p[1] for p in (fin_pk.get(k) or {}).get("points") or [] if p[1] and p[1] > 0}
        rows = {lab: v for lab, v in rows.items() if lab in f}
        if len(rows) < 3:
            continue
        g = kind = None
        for box, word in ((seg, "사업부"), (geo, "지역")):
            q = box.get(k)
            if not q:
                continue
            have = {r[0]: r for r in q["pts"]}
            pairs = [(v[j], have[lab][q["names"].index(n) + 1]) for lab, v in rows.items() if lab in have for j, n in enumerate(s["names"]) if n in q["names"]]
            pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
            ok = sum(abs(a - b) <= .02 * max(abs(a), abs(b), 1) for a, b in pairs)
            if ok >= 6 and ok >= .9 * len(pairs):
                g, kind = q, word
                break
        fits = lambda v, lab: lab in f and .97 <= sum(x for x in v if x is not None) / f[lab] <= 1.03 and sum(x is not None for x in v) >= 2      # noqa: E731
        if g is None:
            good = [r for r in (seg.get(k) or {}).get("pts") or [] if fits(r[1:], r[0])]
            # 지금 그림이 부실하면(매출과 맞는 분기가 이익 자료의 절반도 안 됨 — 넷앱: 제품 줄 몇 토막뿐, 이익 자료에는 두 사업부 26분기) 바꾼다
            if 2 * len(good) >= sum(fits(v, lab) for lab, v in rows.items()) and k in seg or not all(fits(x, lab) for lab, x in list(rows.items())[-4:]):
                continue
            area = all(AREA.search(n) or n in ("기타", "해외", "국내") for n in s["names"])
            if area and (k in geo or k in seg):
                continue
            g, kind = {"names": [], "pts": []}, "지역" if area else "사업부"
            if k in seg:
                swap.append(k)
        have = {r[0]: r for r in g["pts"] if any(x is not None for x in r[1:])}
        rate = lambda v, lab: sum(x for x in v if x is not None) / f[lab]                 # noqa: E731
        old = [rate(r[1:], lab) for lab, r in have.items() if lab in f]
        mid = median(old) if len(old) >= 4 else 1.0
        fit = [lab for lab, v in rows.items() if abs(rate(v, lab) / mid - 1) <= .03 and (lab not in have or lab in f and rate(have[lab][1:], lab) < .95 * mid)]
        if not have:
            fit = [lab for lab in fit if lab[1] == [*rows][-1][1]]
            if len(fit) < 4 or len(fit) < .6 * len(rows):
                continue
            if kind == "지역":
                g["ax"] = kind
            (geo if kind == "지역" else seg)[k] = g
            new.append(k)
        if not fit:
            continue
        for n in s["names"]:
            if n not in g["names"] and any(rows[lab][s["names"].index(n)] is not None for lab in fit):
                g["names"].append(n)
                for r in g["pts"]:
                    r.append(None)
        for lab in fit:
            row = [lab] + [None] * len(g["names"])
            for n, v in zip(s["names"], rows[lab]):
                if v is not None:
                    row[g["names"].index(n) + 1] = v
            g["pts"] = [r for r in g["pts"] if r[0] != lab] + [row]
        g["pts"].sort(key=lambda r: order(r[0]))
        marks, labs = {m[0]: m[1] for m in g.get("marks") or []}, [r[0] for r in g["pts"]]
        far = lambda lab: all(abs(labs.index(lab) - labs.index(m)) > 1 for m in marks if m in labs)      # noqa: E731
        for lab, txt in s.get("marks") or []:
            i = labs.index(lab) if lab in labs else 0
            if i and (lab in fit or labs[i - 1] in fit) and far(lab):
                marks[lab] = txt if kind == "사업부" or txt != "사업부 기준 바뀜" else "지역 기준 바뀜"
        for a, b in zip(g["pts"], g["pts"][1:]):              # 줄이 바뀌는 자리 — 끝난 줄이나 새 줄이 매출의 5% 를 넘으면 점선
            if a[0] in fit or b[0] in fit:
                gone = sum(abs(x) for x, y in zip(a[1:], b[1:]) if x and y is None) / (size(a[1:]) or 1)
                came = sum(abs(y) for x, y in zip(a[1:], b[1:]) if y and x is None) / (size(b[1:]) or 1)
                if max(gone, came) > .05 and far(b[0]):
                    marks[b[0]] = f"{kind} 기준 바뀜"
        if marks:
            g["marks"] = sorted(([lab, t] for lab, t in marks.items()), key=lambda m: order(m[0]))
        if kind == "사업부":
            s["ci"] = paint([g["names"].index(n) if n in g["names"] else None for n in s["names"]], g)
        done[kind, "곳"] += 1
        done[kind, "분기"] += len(fit)
        ex.append(f"{k} {len(fit)}")
    say(f"  이익 자료의 사업부 매출로 매출 그림의 빈 분기를 채움: 사업부 {done['사업부', '곳']:,}곳 {done['사업부', '분기']:,}분기 · 지역 {done['지역', '곳']:,}곳 {done['지역', '분기']:,}분기"
        f" · 새로 세운 그림 {len(new):,} {new[:12]} · 부실한 그림을 바꿈 {len(swap):,} {swap[:12]} — " + " · ".join(ex[:12]))


def gross(got, fin, gp):
    """표에는 'セグメント利益' 라고만 적혔는데 합이 회사 매출총이익 그대로인 곳(BIPROGY·극동개발공업·아사누마구미) — 이익 이름을 바로 적는다."""
    op = {p[0]: p[2] for p in fin.get("points") or []}
    both = [(sum(x for x in r[1:] if x is not None), gp[r[0]], op[r[0]]) for r in got["pts"][-8:] if (gp.get(r[0]) or 0) > 0 and op.get(r[0]) is not None]
    like = lambda w, part: sum(abs(a / b - 1) <= w and o < .85 * b for a, b, o in part)      # noqa: E731
    return len(both) >= 4 and like(.02, both[-4:]) == 4 or len(both) >= 6 and like(.05, both) >= .75 * len(both)


def build(raws, fin_pk, seg, labels, ko, on_screen, pairs=(), same=None, drop=None, geo=None, ops=None, nets=None, gps=None, say=print):
    """raws: 앞엣것이 이기는 RAW 묶음들 [{종목: RAW}…]. labels(종목) -> {종료일: 화면 기간 이름}. same(a, b) -> 같은 회사인가.
    ops: {종목: {종료일: 공시의 분기 영업이익}} — 화면 영업이익과 어긋날 때 이것과 맞으면 지우지 않는다. nets: {종목: {종료일: 순이익}} — 한 번뿐인 손익의 증인.
    gps: {종목: {종료일: 매출총이익}} — 부문 합이 이것과 같으면 이익 이름이 '매출총이익' 이다."""
    raw, name = {}, ko
    for part in raws:
        for k, r in part.items():
            raw.setdefault(k, r)
    drop, why, out, skip = drop or {}, {}, {}, {}

    def ko(n):
        return RENAME.get(n) or name(n)

    def make(k, r):
        e2l = labels(k)
        got, no = picture(k, r, fin_pk.get(k) or {}, e2l, seg.get(k), ko, drop.get(k, ()), why, (geo or {}).get(k), (ops or {}).get(k), (nets or {}).get(k))
        if got:
            # 미국의 '영업이익' 은 회사가 단 태그라 그대로 둔다(발레로 — 정유는 매출총이익이 본사비 빼기 전 영업이익과 거의 같다)
            if (got["b"] == "부문이익" or k[:2] == "jp" and got["b"].endswith("영업이익")) and gross(got, fin_pk.get(k) or {}, {e2l[e]: v for e, v in ((gps or {}).get(k) or {}).items() if e in e2l}):
                got["b"] = "매출총이익"
            out[k] = got
            skip.pop(k, None)
        else:
            skip[k] = no
        return got
    for k, r in raw.items():
        if k in on_screen:
            make(k, r)
    n_dual = []
    for a, b in pairs:                                     # 두 시장에 상장한 같은 회사 — 짧은 쪽 기간을 다 담은 더 긴 재료로 다시 그린다(이름·색은 제 매출 그림 것)
        if a not in on_screen or b not in on_screen or not (a in out or b in out) or not (same and same(a, b)):
            continue
        for x, y in ((a, b), (b, a)):
            gl, gs = out.get(x), out.get(y)
            if gl and (not gs or len(gl["pts"]) > len(gs["pts"]) and {r[0] for r in gs["pts"]} <= {r[0] for r in gl["pts"]}):
                if make(y, raw[x]):
                    raw[y] = raw[x]
                    n_dual.append(f"{y}←{x}")
                elif gs:
                    out[y] = gs
    out = {k: out[k] for k in sorted(out, key=lambda k: (("us", "jp", "hk").index(k[:2]) if k[:2] in ("us", "jp", "hk") else 9, k))}
    by = Counter(k[:2] for k in out)
    say(f"  사업부별 이익(sop): {len(out):,}곳 {dict(by)} · 재료 {[len(p) for p in raws]} · 두 시장 상장 나눔 {len(n_dual)} {n_dual[:10]}")
    for a, (n, ex) in sorted(why.items(), key=lambda x: -x[1][0]):
        say(f"    {a}: {n:,}칸 · {len({x.split()[0] for x in ex}):,}곳 — " + " · ".join(dict.fromkeys(ex[:10])))
    if skip:
        c = Counter(re.sub(r" [^ ]*[぀-ヿ㐀-鿿].*| \w{3}≠\w{3}", "", v) for v in skip.values())
        say(f"    안 실은 곳 {len(skip):,}: " + " · ".join(f"{a} {n:,}" for a, n in c.most_common()) + " — "
            + " · ".join(f"{k} {v}" for k, v in sorted(skip.items(), key=lambda x: (x[0][:2] == "us", x[0]))[:90]))
    return out
