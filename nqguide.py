"""다음 분기 매출 가이던스 — 실적 차트 맨 오른쪽 「1Q27E」 칸(회원님 12/11 "바로 적용해").

미국: 실적 보도자료의 전망 문단(data/briefs_us.json 의 outlook — scrape_pr_us.py 가 원문을 자르기만 한 것)에서
      **다음 한 분기** 매출 전망만 정규식으로 읽는다. AI 판독 없음. 범위면 중간값, "±3%" 꼴이면 가운데 값.
일본: data/guide_site.json(결산단신 이력) — 다음 분기 누계 전망(_q)에서 그 분기 단독을 빼고,
      3분기 발표 뒤에는 연간 전망 − 1~3분기 실적으로 4분기를 계산한다(회사 공식 수치 아님).

틀린 값은 빈 값보다 나쁘다. 그래서
  ① 지난 실적 문장(was·increased·compared to…)과 부문 매출(subscription·product revenue…)은 버리고,
  ② 점 하나짜리 숫자는 같은 문장에 expect·guidance 같은 전망 낱말이 앞서야만 받고,
  ③ build.py 가 직전 분기 매출과 견주어(0.6~1.7배) 다시 거른다 — 연간 전망(분기의 네 배쯤)·지난 분기 실적이 섞이는 것을 막는다.
"""
import re

# 읽는 규칙을 고치면 올린다 — scrape_pr_us 가 이 번호가 다른 보도자료를 다시 읽는다(12/11 v2: ADBE·SMCI·CIEN 꼴)
VERSION = 3   # 12/11 v3: 「fourth-quarter」 붙임표 · 표의 「(In millions)」 단위(INTC·AMAT)

_N = r"\$\s?(\d[\d,]*(?:\.\d+)?)\s*(billion|million|bn|mn|b|m)?\b"
_RANGE = _N + r"(?:\s*(?:to|and|-|–|—)\s*\$?\s?(\d[\d,]*(?:\.\d+)?)\s*(billion|million|bn|mn|b|m)?\b)?" \
    r"(?:\s*,?\s*(?:plus\s+or\s+minus|\+/-|±)\s*(?:(\d+(?:\.\d+)?)\s*%|\$\s?\d[\d,.]*\s*(?:billion|million|b|m)?))?"
REV = r"(?:revenues?|net\s+sales|sales)"
# 매출 낱말 바로 앞에 와도 되는 말 — 그 밖(subscription·product·cloud·adjusted…)은 부문·조정 매출이라 버린다
OK_WORD = re.compile(r"(?i)(?:^|\W)(?:total|net|gaap|consolidated|operating|and|of|for|the|in|to|that|be|is|expects?|"
                     r"expected|generate|guidance|outlook|quarter|q[1-4]|\d{4}|fy\d{2,4}|our|its|with|calls|range|by|o)\s+$")
OK_MARK = re.compile(r"(?:^|[:•◦▪●–\-(])\s*$")
# 점 하나짜리 숫자는 같은 문장에 이 동사가 있어야 — 머리글의 "Guidance" 낱말만으로는 지난 분기 실적("Guidance Third quarter net revenues of $193 million")과 못 가른다
VERB = re.compile(r"(?i)\b(?:expect\w*|anticipat\w+|forecast\w*|projects?|projected|projecting|guiding|estimates?|sees|targets?)\b")
FCUE = re.compile(r"(?i)\b(?:expect\w*|guidance|guiding|outlook|anticipat\w+|forecast\w*|projects?|projected|projecting|estimates?)\b")
QCUE = re.compile(r"(?i)\b(?:first|second|third|fourth|1st|2nd|3rd|4th|next|current|coming)[\s-]+(?:fiscal\s+)?quarter\b|"
                  r"\bfiscal\s+(?:first|second|third|fourth)\s+quarter\b|\bq[1-4]\b|\bfq[1-4]\b|\b[1-4]q\s?(?:fy)?\s?\d\d\b|"
                  r"\bquarter\s+end(?:ing|s)\b")
PAST = re.compile(r"(?i)\b(?:was|were|increased|decreased|grew|rose|fell|declined|reported|reports|announces?|announced|"
                  r"increase|decrease|delivered|achieved|totaled|posted|generated|compared\s+(?:to|with)|versus|vs\.?|results?|record|consensus|"
                  r"highlights?|included|includes|impact)\b")
OTHER = re.compile(r"(?i)ebitda|income|margin|eps|earnings|expense|cash|growth|%|gmv|billings|bookings|arr\b|run[- ]rate")
YEARLY = re.compile(r"(?i)full[\s-]year|fiscal\s+year\s+20\d\d(?!\s*(?:ending|,))|\bannual|\bfy\s?20\d\d\b(?!\s*guidance)|for\s+20\d\d\b|\bfor\s+(?:the\s+)?fiscal\s+(?:year\s+)?20\d\d\b")


def _amt(num, unit):
    if num is None:
        return None
    v = float(num.replace(",", ""))
    u = (unit or "").lower()
    if u in ("billion", "bn", "b"):
        return v * 1e9
    if u in ("million", "mn", "m"):
        return v * 1e6
    return None                                      # 단위를 모르면 버린다(지어내지 않는다)


def _val(m, g0, unit_hint=None):
    """_RANGE 매치(그룹 g0 부터) -> 중간값 또는 None."""
    a_n, a_u, b_n, b_u = m.group(g0), m.group(g0 + 1), m.group(g0 + 2), m.group(g0 + 3)
    a = _amt(a_n, a_u or b_u or unit_hint)
    if a is None:
        return None
    if b_n:
        b = _amt(b_n, b_u or a_u or unit_hint)
        if b is None or not (0.8 <= b / a <= 1.25):
            return None
        return (a + b) / 2, True
    return a, bool(m.group(g0 + 4)) or "plus or minus" in m.group(0).lower() or "+/-" in m.group(0) or "±" in m.group(0)


def candidates(text):
    """보도자료 전망 문단 -> [(중간값 달러, 근거 글 조각)] — 다음 분기 매출 전망으로 보이는 것 전부(거르기는 build.py)."""
    t = re.sub(r"\s+", " ", text or "")
    if not t or not QCUE.search(t):
        return []
    out = []
    pos = 0
    for seg in re.split(r"(?<=[.;])\s+(?=[A-Z“\"(])|\s(?=[•◦▪●])|\s(?=o\s[A-Z])|\s(?=–\s)", t):
        start = t.find(seg, pos)
        pos = max(pos, start)
        head = t[max(0, start - 300):start]                     # 글머리표 위 머리글("Q2 FY 2027 Guidance:")
        found = []
        # 단위 없는 표 숫자(AMAT "(In millions, except per share amounts) Total revenue $ 11,100 +/- $ 500")는 바로 앞 「In millions」를 단위로
        hint = None
        um = list(re.finditer(r"(?i)\(\s*(?:\$\s*)?in\s+(millions|billions)", head[-200:] + seg))
        if um:
            hint = "million" if um[-1].group(1).lower() == "millions" else "billion"
        # 꼴 ① 매출 … 금액   ("Revenue is expected to be between $X and $Y", "Revenue: $X to $Y")
        for m in re.finditer(r"(?i)" + REV + r"(?P<mid>[^$]{0,70}?)" + _RANGE, seg):
            if OTHER.search(m.group("mid")) or not (OK_WORD.search(seg[:m.start()][-30:]) or OK_MARK.search(seg[:m.start()][-30:])):
                continue
            v = _val(m, 2, hint)
            if v:
                found.append((m.start(), m.end(), v))
        # 꼴 ② 금액 … 매출   ("expects to generate $260 - $270 million in total revenue")
        for m in re.finditer(r"(?i)" + _RANGE + r"\s+in\s+(?:total\s+|net\s+|gaap\s+)?(?:revenues?|net\s+sales)\b", seg):
            v = _val(m, 1)
            if v and v[1]:
                found.append((m.start(), m.end(), v))
        for a, b, (val, ranged) in found:
            before = seg[:a]
            if PAST.search(before):                             # 앞에 지난 실적 낱말 — 실적 문장
                continue
            if re.match(r"\s*\$", seg[b:b + 4]):                 # 바로 뒤에 금액이 또 — 「하한 상한」 표의 한쪽만 잡은 것
                continue
            same_fc = FCUE.search(before) or FCUE.search(seg[a:b])
            if not ranged and not (VERB.search(before) or VERB.search(seg[a:b])):
                continue
            # 머리글이 전망인지 실적인지 — 둘 중 가까운 쪽
            r_fc = max((x.end() for x in FCUE.finditer(head)), default=-1)
            r_past = max((x.end() for x in re.finditer(r"(?i)\bresults?\b|\bhighlights\b|\breported\b", head)), default=-1)
            head_fc = r_fc > r_past
            if not (same_fc or (ranged and head_fc)):
                continue
            # 금액 바로 뒤 「for the second quarter of …」「for fiscal year 2027」 — 가장 가까운 기간 단서라 이것으로 정한다(SMCI 12/11)
            ma = re.match(r"(?i)\s*,?\s*(?:for|in|during)\s+(?:the\s+)?(.{0,60})", seg[b:b + 100])
            if ma and QCUE.match(ma.group(1)):
                out.append((val, seg[max(0, a - 120):b + 60].strip()[:240]))
                continue
            if ma and (YEARLY.match(ma.group(1)) or re.match(r"(?i)(?:fiscal\s+)?(?:year\s+)?20\d\d\b|full|fy", ma.group(1))):
                continue
            ctx = head[-160:] + before
            if not QCUE.search(ctx + seg[a:b]) and not QCUE.search(head):
                continue
            # 가장 가까운 기간 단서가 연간이면 버린다
            q_ends = [x.end() for x in QCUE.finditer(ctx)]
            last_q = max(q_ends, default=-1)
            # 「first quarter FY2027」「Q1 fiscal year 2027」의 연도는 그 분기의 이름이지 연간 단서가 아니다(ADBE 12/11)
            last_y = max((x.end() for x in YEARLY.finditer(ctx)
                          if not any(re.fullmatch(r"\s*(?:of\s+)?(?:the\s+)?", ctx[e:x.start()]) for e in q_ends if e <= x.start())),
                         default=-1)
            if last_y > last_q:
                continue
            out.append((val, seg[max(0, a - 120):b].strip()[:240]))
    if not out:
        # 꼴 ③ 표: "(In millions…) Low High Revenue $2,365 $2,395"
        m = re.search(r"(?i)\blow\b\s+\bhigh\b[^$]{0,40}?\b" + REV + r"\s+" + _N + r"\s+" + _N, t)
        if m:
            pre = t[max(0, m.start() - 300):m.start()]
            u = re.search(r"(?i)\(\s*(?:\$\s*)?in\s+(millions|billions)", pre + m.group(0))
            unit = {"millions": "million", "billions": "billion"}.get(u.group(1).lower()) if u else None
            a, b = _amt(m.group(1), m.group(2) or unit), _amt(m.group(3), m.group(4) or unit)
            if a and b and 0.8 <= b / a <= 1.25 and QCUE.search(pre) and FCUE.search(pre):
                out.append(((a + b) / 2, m.group(0)[:240]))
    return out
