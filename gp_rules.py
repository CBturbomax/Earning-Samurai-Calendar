"""매출원가라는 이름의 줄이 없는 미국 회사 — **무엇을 직접원가로 볼지** 적어 둔 곳(12/22 회원님 "못 채운 곳 전부 GPM 채워봐").

석유·가스 = 생산·수송·생산세·사 온 원유, 전기·가스 = 연료·사 온 전기와 가스, 철도 = 인건비·연료·용역·장비, 병원 = 인건비·소모품,
건강보험 = 의료비, 방송 = 제작·운영비, 호텔·카지노 = 사업장 직접비. 감가상각·판관비·탐사비·손상은 넣지 않는다.
은행·손해보험·증권은 원가라는 것이 없어 다루지 않는다. 손익계산서의 **줄 이름**으로 고른다(항목 태그는 해마다 바뀐다).

scrape_gp_us.py 가 쓴다: gp_us_map.json 의 값이 {"r": "1311"}(업종) · {"r": "*"}(아래 SYM) · {"r": "label"}(이름이 cost of … 인 줄의 합)이면 이 규칙이다.
"""
import itertools
import re

EP = r'lease (and |operating|oper)|lease.*(operat|workover)|^production|^oil and (natural )?gas (production|operating)|production (and|cost|expense|tax|, )|producing|gathering|transportation|workover|severance|ad valorem|purchased|marketing (cost|expense|and)|taxes other|gas (services|marketing)|^operating( cost| expense|$)|^operating and maintenance|midstream|fuel commodity|power operating|cost of|costs of|^taxes, trans'
UT = r'fuel|purchased|cost of (gas|natural|sales|elec|energy|propane)|natural gas( purchas| cost|$)|gas purchased|resource costs|transmission (cost|service)|propane|energy costs|cost of sales|regulated natural gas and elec|unregulated propane'
RAIL = r'compensation|labor|^fuel|purchased services|equipment|^materials'
HOTEL = r'owned|ownership|reimburs|cost of|costs incurred|rooms|casino|food|beverage|gaming|entertainment|hotel oper|distribution and property'
HOSP = r'salaries|supplies|wages'
BRD = r'direct operating|^operating expenses|station operating|programming|production|cost of|amortization of (broadcast|program)'
HI = r'^benefits?|medical|cost of (prod|care|serv)|claims incurred|net medical|benefit(s)? expense|policyholder'
# SEC 업종 번호 → 줄 이름
T = {}
for _s, _v in (
    ('1311 1381 6792 1040 2911', EP),
    ('4911 4931 4923 4924 4932 4941 4991 4922', UT),
    ('4011', RAIL),
    ('7011 7990 7948 7997', HOTEL + r'|direct operating|purse'),
    ('8062 8060 8051 8050 8093 8000 8011', HOSP),
    ('4833 4832 4841 7812 2711 7810', BRD + r'|^compensation$|newsprint|distribution expense'),
    ('6324', HI),
):
    T.update(dict.fromkeys(_s.split(), _v))
# 회사마다 따로 정한 곳 — (더할 줄, 뺄 줄)이면 총액에서 뺀다(그레이미디어)
SYM = {
    'V': r'^network and processing',
    'UNP': RAIL,
    'BKNG': r'^sales and other',
    'SBUX': r'^product and distribution|^(store|coffeehouse) operating|^cost of sales including',      # 2026 회계연도 10-K 부터 「Coffeehouse operating expenses」
    'HUM': r'^benefits',
    'LYV': r'^direct operating',
    'SKYD': r'^operating$|^operating',
    'CMCSA': r'^programming and production',
    'CHTR': r'^operating costs and expenses',
    'EXC': r'purchased power|purchased fuel|fuel',
    'EXPO': r'compensation|reimbursable',
    'KFY': r'^cost of serv|^compensation|reimburs',
    'SPHR': r'^direct operating',
    'MSGE': r'^(total )?direct operating|^cost',
    'MSGK': r'^direct operating|^cost',
    'XPO': r'salaries, wages|purchased transportation|^fuel|insurance and claims|cost of transportation',
    'PAL': r'salaries, wages|purchased transportation|^fuel|truck expense|insurance premium|driver',
    'VTOL': r'^operating expenses?$|personnel|repairs|fuel|leased-in|^insurance|^other$|training|cost of|reimbursable',
    'GMRS': r'employee wages|maintenance, fuel|insurance',
    'VAL': r'^contract drilling|^reimbursable',
    'SDRL': r'^cost of|^vessel and rig operating',
    'HPK': EP,
    'TPL': r'water service|ad valorem|salaries',
    'LB': r'resource sales|other operating and maint|direct',
    'MDU': r'purchased|fuel|operation and maintenance',
    'SNDA': r'^operating expense|community reimb|managed community',
    'INOD': r'^direct operating',
    'PRG': r'^cost of|depreciation of lease|provision for lease',
    'RMR': r'reimburs|^compensation',
    'CASS': r'^zzz',
    'PSMT': r'^CostOfGoodsSold',
    'CURI': r'^cost of',
    'IDCC': r'^licensing|patent administration|^cost',
    'LAUR': r'^direct cost|^educational',
    'LGCY': r'^educational',
    'LUCK': r'^location|^cost of',
    'MARA': r'^cost of|^purchased energy|^operating and maintenance|^third-party hosting|^depreciation and amort',      # 2025 년부터 줄마다 따로 — 앞 분기의 cost of revenues 와 같은 묶음
    'FUN': r'^cost of food|^operating expenses$|^cost of',
    'PZZA': r'cost of sales|commissary|restaurant expenses|^other expenses',
    'PTLO': r'food, bev|^labor|^occupancy|^other operating',
    'CAKE': r'^food|^cost of|^labor|^other operating',
    'MCD': r'food & paper|payroll|occupancy|company.*restaurant.*expenses|^company-operated restaurant|other restaurant expenses',
    'LNT': r'fuel|purchased|cost of gas|transmission|^cost',
    'SWX': r'cost of (gas|natural|sales)|net cost of gas|infrastructure',
    'WTI': EP,
    'IIIV': r'costs? of (services|revenue)',
    'CPHC': r'purse|minnesota breeders|salaries|cost of food|cost',
    'SEG': r'cost|operating costs|rooms',
    'VENU': r'food and bev|event center|labor|rent',
    'STRZ': r'programming amort|other operating|^direct',
    'LION': r'^direct operating|distribution',
    'PARK': r'total cost|salaries|dental|office occ|other practice|cost',
    'NUTX': r'payroll|contract services|medical supplies|^other$|occupancy|facilities',
    'UAMY': r'^cost',
    'RGS': r'cost of|^rent|site operating|advertising fund|salaries|company-owned',
    'MD': r'practice',
    'NHC': r'salaries|other operating|facility rent',
    'RDI': r'cost of|costs',
    'EVTC': r'^cost of',
    'GATX': r'maintenance|marine operating|operating lease',
    'DJCO': r'salaries|agency|postage|newsprint',
    'LEE': r'^compensation|newsprint',
    'SEZL': r'transaction expense|provision for credit|third-party',
    'GCT': r'^cost',
    'SPCE': r'spaceline|customer experience|cost of',
    'LIND': r'cost of',
    'HLT': r'owned|ownership|reimburs|other expenses from managed',
    'OSW': r'cost of',
    'WYNN': r'^casino|^rooms|^food|^entertainment|^cost of',
    'LVS': r'^casino|^rooms|^food|^mall|^convention|^cost of',
    'NTRA': r'^cost of',
    'TXO': EP,
    'GEG': r'cost of',
    'SGA': r'^station operating',
    'MDIA': r'^operating expenses',
    'ATNI': r'cost of|costs of',
    'SLDP': r'^direct cost',
    'PCT': r'cost of operations',
    'OSCR': r'^medical|claims incurred',
    'ALHC': r'medical',
    'CLOV': r'medical claims|net medical',
    'CNC': r'medical costs|cost of services',
    'QXL': r'traffic',
    'CAR': r'direct operating|vehicle depreciation',
    'CHH': r'^owned hotels|^operating expenses?$|marketing and reservation|reimburs',
    'H': r'^costs? of goods|^other direct|^owned and leased hotels$|^costs incurred|^distribution',
    'GTN': (r'^operating expenses', r'^corporate|^depreciation|^amortization'),
    'GTN.A': (r'^operating expenses', r'^corporate|^depreciation|^amortization'),
    'CNK': r'^film rental|^concession supplies|^salaries and wages',
    'CP': RAIL,
    'CDE': r'^costs applicable|^amortization',
    'ACHC': HOSP,
    'GLIBA': r'^operating expense',
    'GLIBK': r'^operating expense',
    'EVC': r'^cost of rev|^direct operating',
    'SR': r'natural gas|propane gas|gas marketing',
    'TNET': r'^insurance costs|^cost of providing',
    'T': r'^equipment|cost of|^broadcast',
    'MGM': r'^casino|^rooms|^food|^entertainment|cost of|^expenses$|^reimburs',
    'QSR': r'^cost of sales|^supply chain cost|^company restaurant',
    'TRU': r'^cost of',
    'GHC': r'^operating$|^cost of',
    'TRI': r'^operating expenses',
    'BCE': r'^operating costs',
    'TU': r'^goods and services purch',
    'MMYT': r'^procurement|^other cost of providing',
    'CRC': r'production costs|operating costs|cost of|purchased|marketing|electricity|transportation',
    'GOGO': r'^cost of',
    'CXDO': r'^cost of',
    'CCS': r'^cost of',
    'ACTG': r'^cost of|inventor royalt|contingent legal|litigation and lic|amortization of patents',
}
EX = re.compile(r'exploration|general and admin|depreciation|depletion|impairment|gain|\(loss\)|loss on|revenue|income|corporate|pre-?opening|marketing, general|advertising|interest|tax expense|stock.based|equity.based|amortization expense|acquisition|insurance proceeds|^total operating|per share|litigation|accretion', re.I)
KEEP = re.compile(r'cost of|exclusive|exclud|excl\.|programming|broadcast|ad valorem|gathering|lease', re.I)
COSTL = re.compile(r"^(total )?(direct )?(costs?|expenses?) (of|and expenses of|related to|applicable to) |^(total )?costs? of|\bcost of\b", re.I)
NOL = re.compile(r"cost of (capital|debt|removal|abandon|extinguish|reorgan|acqui|withdraw)|% |percent", re.I)
SKIP = re.compile(r"^(CostsAndExpenses|OperatingExpenses|OperatingIncomeLoss|IncomeLoss|NetIncome|ProfitLoss|IncomeTax|Earnings|Weighted|InterestExpense|Nonoperating|OtherNonoperating|Benefits|GrossProfit)")
# 매출 줄인데 이름이 원가와 같은 것(12/24) — 엑셀에너지의 「Natural gas」(RegulatedOperatingRevenueGas)를 원가로 세어 1Q20 이 61% 가 아니라 40% 로 나왔다
REVT = re.compile(r"^(?!.*(Cost|Expense|Purchase)).*(Revenue|Sales)")
AX = ("ProductOrService", "PublicUtilityRegulatedOrUnregulatedStatus", "BusinessGroup", "RelatedPartyTransactionsByRelatedParty",
      "ConsolidationItems=OperatingSegments;", "BusinessSegments")


def axis(a):
    """us-gaap_ProductOrServiceAxis=us-gaap_ProductMember → ProductOrService=Product;"""
    if "Axis=" not in a:
        return a
    k, _, v = a.partition("=")
    v = re.sub(r"(Member)?$", "", v.rpartition("_")[2], count=1)
    k = k.rpartition("_")[2][:-4]
    return f"{'BusinessSegments' if k == 'StatementBusinessSegments' else k}={v};"


def unit(vs):
    """그 표가 적은 단위(백만·천) — 값들에 공통으로 붙은 0 의 수."""
    return 10 ** min(len(str(int(abs(v)))) - len(str(int(abs(v))).rstrip("0")) for v in vs)


def undup(vs, names=None):
    """소계가 섞여 있으면(주택사업 합 = 주택 + 땅) 소계를 뺀다.
    **우연히 맞는 합은 소계가 아니다**(12/24): 샌즈 1Q22 식음료 65 = 객실 43 + 기타 22, 파크호텔 2Q21 기타 101 = 객실 59 + 식음료 42 처럼
    백만 단위 두세 자리 수는 잘 맞는다. 합이 마지막 자리까지 같고(반올림 몫만), 다섯 자리가 넘거나 이름이 합계일 때만 소계다."""
    ps = [(v, n) for v, n in zip(vs, names or [""] * len(vs)) if v]
    vs = [v for v, _ in ps]
    if not 3 <= len(vs) <= 9:
        return vs
    u = unit(vs)
    for x, n in sorted(ps, key=lambda p: -abs(p[0])):
        if abs(x) < 1e4 * u and not re.search(r"total|aggregate", n, re.I):
            continue
        o = list(ps)
        o.remove((x, n))
        if any(abs(sum(v for v, _ in c) - x) <= len(c) * u for k in range(2, len(o) + 1) for c in itertools.combinations(o, k)):
            return undup([v for v, _ in o], [m for _, m in o])
    return vs


def collapse(rows):
    """[(태그, 이름, 축, 값)] → 합계 줄만. 합계 줄이 없는 항목은 제품·용역(또는 규제 여부) 칸을 더한다."""
    top = {r[0] for r in rows if not r[2]}
    out, by = [(t, l, v) for t, l, a, v in rows if not a], {}
    for t, l, a, v in rows:
        if a and t not in top:
            ax = a if a.startswith("ConsolidationItems") else a.split("=")[0]
            if ax in AX:
                by.setdefault(t, {}).setdefault(ax, {}).setdefault(a, (v, l))
    for t, g in by.items():
        d = g[next(a for a in AX if a in g)]
        out.append((t, next(iter(d.values()))[1], sum(undup([x[0] for x in d.values()], list(d)))))
    return out


def lines(rows, rev_tag):
    """손익계산서의 비용 줄 {태그: (값, 이름)}."""
    o = {}
    for t, l, v in rows:
        if not v:
            continue
        if t == "OperatingExpenses" and not re.match("total", l, re.I) or t == "CostsAndExpenses" and re.match("cost of (sales|goods|rev)", l, re.I) \
                or t.startswith("BenefitsLosses") or re.match(r"(benefits?|medical)( expenses?)?$", l, re.I):
            o[t] = (abs(v), l)
        elif not (SKIP.match(t) or rev_tag.match(t) or REVT.search(t) and not re.search(r"cost|expens|purchas", l, re.I)
                  or re.search(r"revenue|sales$|^total|income", l, re.I) and not re.search(r"cost|expens", l, re.I)):
            o.setdefault(t, (abs(v), l))
    return o


def by_label(rows):
    """이름이 「cost of …」인 줄의 합 — 합계 줄이 있으면 그것."""
    ls = [(t, l, abs(v)) for t, l, v in rows if v and COSTL.search(l) and not NOL.search(l)]
    tot = [v for _, l, v in ls if re.match(r"total cost", l, re.I) and not re.search(r"expens", l, re.I)]
    if tot or not ls:
        return max(tot) if tot else None
    d = {t: (v, l) for t, l, v in reversed(ls)}.values()
    return whole([v for v, _ in d], 1, [l for _, l in d])


def whole(vs, n, names=None):
    """값들의 합. 가장 큰 것이 나머지의 합이면(합계와 내역이 같이 있다) 그것 하나 —
    undup 처럼 다섯 자리가 넘거나 이름이 합계일 때만(XPO 1Q26 인건비 880 ≒ 용역 423 + 연료 423 + 보험 35 는 우연이라 16% 가 58% 로 나왔다)."""
    ps = sorted(zip(vs, names or [""] * len(vs)), key=lambda p: -p[0])
    if len(ps) > n and ps[-1][0] > 0 and abs(ps[0][0] - sum(v for v, _ in ps[1:])) <= .003 * ps[0][0]:
        if ps[0][0] >= 1e4 * unit(vs) or re.search(r"total|aggregate", ps[0][1], re.I):
            return ps[0][0]
    return sum(vs)


def cost(sym, rule, rows, rev_tag):
    """rows = [(태그, 이름, 축, 값)] 한 기간 → 직접원가(없으면 None)."""
    rows = collapse([(t, l, axis(a), v) for t, l, a, v in rows])
    if rule == "label":
        return by_label(rows)
    own = rule == "*"
    r = SYM[sym] if own else T[rule]
    add, sub = r if isinstance(r, tuple) else (r, None)
    got = []
    for t, (v, l) in lines(rows, rev_tag).items():
        if sub and re.search(sub, l, re.I):
            got.append((-v, l))
        elif re.search(add, l, re.I) or own and re.search(add, t, re.I):
            if not own and (EX.search(re.sub(r"\(.*?(\)|$)", "", l)) and not KEEP.search(l) or re.match(r"^total (operating )?(costs?|expenses)( and|$)", l, re.I)):
                continue
            got.append((v, l))
    return whole([v for v, _ in got], 2, [l for _, l in got]) if got else None
