# -*- coding: utf-8 -*-
"""
미국 사업부별 이익 -> records() (12/24 — 「사업부별 이익」 두 그림의 미국 재료. 모양은 segop.py 머리말의 RAW)

  바탕  data/segop_us.json              2018년부터 2026년 12월 하순까지 나온 10-Q·10-K 의 사업부 축 줄에서 한 번에 뽑은 것
  꼬리  data/segments_edgar.json 의 "op"  그 뒤에 나온 서류. scrape_seg_edgar.py 가 30분마다 새 서류를 읽어 쌓는다(pack)

records() 는 둘을 이어 붙인다. 바탕을 새로 만들 일은 거의 없다 — 새 분기·다시 쓴 지난해 분기·4분기(연간 − 세 분기)는 꼬리에서 저절로 나온다.

## 왜 이렇게 했나
**이익은 '합 ÷ 총매출' 로 검산할 수 없다**(본사 비용·조정이 얼마인지 표마다 다르다). 그래서 틀린 값이 생길 길을 처음부터 막았다.
  1. 회사마다 이익 태그 하나만 쓴다. 다른 태그는 겹친 분기 값이 똑같을 때만 잇는다(존슨앤드존슨은 2024년에 OperatingIncomeLoss 를 세전이익으로 바꿔 달았다).
  2. **기준(시대)을 나눈다.** 새 서류가 지난해 같은 분기를 다르게 적으면 그 서류부터 새 기준이다(사업부를 다시 나눴거나 비용 배분을 바꾼 것).
     뺄셈(4분기 = 연간 − 9개월)은 **같은 기준끼리만** 한다. 그래서 9개월 줄과 **같은 해에 낸 10-K** 를 짝으로 맞춘다(Table.plan) — 옛 연간에서 이듬해
     다시 쓴 9개월을 빼면 메드트로닉 2025 심혈관이 13억 달러가 아니라 24억 달러로 나온다. 10-K 가 연간만 다시 쓰고 9개월은 옛 기준 그대로인 곳(허니웰 2025 — 분사한 사업을
     연간에서만 뺐다)은 −524 같은 값이 나온다. 이런 칸은 비워 둔다. 다음 10-K 가 나와 짝이 맞으면 그때 채워진다.
  3. 본사·상계·합계 줄과, 다른 사업부 둘 이상을 더한 값과 늘 똑같은 줄(소계)은 뺀다. 매출이 한 번도 없는 '기타' 는 본사 비용이라 뺀다(셰브런 All Other).
"""
import calendar
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import scrape_seg_sec as ss

HERE = Path(__file__).parent
BASE = HERE / "data" / "segop_us.json"
TAIL = HERE / "data" / "segments_edgar.json"

# ── 축과 이름 ────────────────────────────────────────────────────────
SEG_AX = {"BusinessSegments", "Segments"}
CONS_OK = re.compile(r"(OperatingSegments|Reportable(Sub)?[Ss]egments?)(Member)?$")
CONS_BY = re.compile(r"((Material|CorporateAnd)ReconcilingItems|ReportableGeographicalComponents)(Member)?$")      # aside() 가 보고 나서야 쓴다
GEO2 = {"Geographical", "GeographicalAreas"}
OTH_OK = GEO2 | {"Subsegments", "ProductOrService", "ProductsAndServices", "ConsolidatedEntities", "LegalEntity", "EquitySecuritiesByIndustry", "BusinessGroup",
                 "BusinessUnit", "PrimaryBusinessInformationByPrimaryBusiness", "Division", "PublicUtilityRegulatedOrUnregulatedStatus", "EconomicPerformanceGroup"}
USM = re.compile(r"^(US|UnitedStates|UnitedStatesOfAmerica|Domestic|U\.S\.)$", re.I)
NUS = re.compile(r"^(NonUs|NonUnitedStates|International|Foreign|OutsideUnitedStates|ForeignCountries|OutsideTheUnitedStates|InternationalCountries)$", re.I)
# 합계·본사·상계 줄. 'Corporate' 로 시작해도 진짜 사업부가 있다(CorporatePayments · CorporateRiskAndBroking · CorporateFinance) — 이름 전체가 본사 낱말일 때만
NOT_SEG = re.compile(r"Eliminat|Intersegment|InterSegment|Reconcil|Consolidat|SegmentTotal|Aggregation|TotalSegment|Unallocated|Nonsegment|NonSegment"
                     r"|NonOperatingSegment|NonReportable|ParentCompany|FASCAS|Adjustments?(Member)?$|PurchaseAccounting|AsbestosRelatedCosts|GainOnSale"
                     r"|No[nt]Allocated|CorporateEntit|^CostOfSales|^(Depreciation|StockBased|ShareBased)\w*Expense|ExitAndWindDown|^Subtotal|SegmentContinuingOperations"
                     r"|HoldingCorporate|NonOperatingCorporate|SegmentCorpAndOther|CorporateOrOther|SharedServicesAndCorporate|OperatingSegments?All(?=$|Except)|Segments?Excluding|CorporateAndOtherOperating"
                     r"|SegmentsHeadquarters|^RestructuringCharges?$|^Segment(Gross)?Profit$|^SubsegmentOther$|^(FuneralRecognizedPreneed|NonfuneralHome)Revenue$|^StartUpLosses|ExcludingClosureCosts|LossAsReported$", re.I)
TOTALISH = re.compile(r"^(Total|All|Single|One|Sole|The|Our)*(Reportable|Operating|Reporting|Business|Segment|Segments|Reportables)+(Segments?)?(Member)?$"
                      r"|^Total[A-Z].*Segments?$|^Totals?$|^SingleSegment$|^OneSegment$|^(One|Single|Sole|Only)(Reportable|Reporting|Operating)?Segment"
                      r"|^SegmentsExcluding|ExcludingAllOther$|^Segments?(Before|Subtotal)|^ReportableSegments\d+$|^Aggregate(Segments?)?$|^Total(RestaurantOperations|Agri-?Business|IncludingRounding)$|^(Others|NetworkBusiness|TheaterNetwork)Total$", re.I)
CORP = re.compile(r"^(Segment|Segments|All|Other|And|The|General|Total)*(Corporates?|Coporate|HeadOffice|HomeOffice|Headquarters|HoldingCompany|Overhead)"
                  r"(And|All|Other|Others|Segment|Segments|Unassigned|Headquarters|HQ|Expenses?|Overhead|Items|Activities|Functions?|Office|Support|Center|Costs?"
                  r"|Shared|Services|Level|Administrative|General|Member|Unit|Operations?|Entity|Adjustments?|Misc|Miscellaneous|Holding|Company|Treasury"
                  r"|Development|NonOperating|Eliminations?|Financing|FinancingActivities|Interest|\d)*$"
                  r"|^(TreasuryAndCorporate|OtherAndCorporate|CorporateAndOther\d*|OtherCorporate.*|OtherUnallocated.*|AllOtherIncludingCorporate"
                  r"|AllOtherAndCorporate|SegmentReportingAllOtherSegmentsIncludingCorporate|Impact(To|Of|On)[A-Z].*)$", re.I)


def seg_of(dim):
    """축 글자열 'BusinessSegments=…;ConsolidationItems=OperatingSegments;' -> (사업부, 표시, 다른 축) | None.
    ConsolidationItems 가 부문 합 쪽(OperatingSegments)이 아니면 상계·본사 줄이다. 표시: 'op' = 그 표시가 붙음, '' = 없음, '?…' = 조정 축에 단 사업부 줄(aside)."""
    m, cons, oth, sales, sub = None, "", None, "", None
    for p in dim.split(";"):
        if not p:
            continue
        k, _, v = p.partition("=")
        k, v = ss.norm_axis(k), v.split(":")[-1]
        if k.endswith("ConsolidationItems"):
            if not CONS_OK.match(v) and not CONS_BY.match(v):
                return None
            cons = "op" if CONS_OK.match(v) else "?"
        elif k == "ConsolidatedEntities" and CONS_OK.match(v):
            cons = "op"                                        # 스틸다이내믹스 — 같은 표시를 딴 축에 달았다
        elif k == "OperatingActivitiesSegment":
            if v != "SegmentContinuingOperations":
                return None                                    # 중단 사업(뉴몬트)
        elif k == "Subsegments":
            sub = v
        elif k == "ProductOrService" and v in ("SalesAndOtherOperatingRevenue", "SalesRevenueNet", "TotalRevenues"):
            sales = "/매출"                                    # 엑슨 — 상품 축이 '매출 전체' 라는 뜻뿐이다
        elif k in SEG_AX and m is None:
            m = v
        elif oth is None:
            oth = (k, v)
        else:
            return None
    if sub:
        if m is None:
            m = sub                                            # 사업부 축 없이 하위 부문만 단 곳(파카 — 트럭·부품)
        elif oth:
            return None
        else:
            oth = ("Subsegments", sub)
    if m is None and cons == "op" and oth and ss.norm_axis(oth[0]) in GEO2:
        return oth[1], cons + sales + "G", None              # 부문이 지역인 회사가 지역 축에만 적은 것(필립모리스 2020년까지) — '부문 합 쪽' 표시가 있을 때만
    return (m, cons + sales, oth) if m else None


def aside(rows):
    """사업부 줄을 **하나같이 조정 축**(ConsolidationItems=…ReconcilingItems)에 단 서류인가 -> {True 이익 줄이 그렇다, False 매출 줄이 그렇다}.
    마스코·유니버설헬스·앤더슨스는 2024년 4분기부터 부문 이익을 그렇게 적어 그 뒤가 통째로 비었다. 같은 서류에 보통 축의 사업부 줄이 있으면 진짜 조정 줄이라 안 쓴다."""
    by = defaultdict(set)
    for tg, dd, n, u, dim, v, co in rows:
        r = seg_of(dim) if dim and not co and (kind(tg) or is_rev(tg)) else None
        if r and r[2] is None and not bad(r[0]):
            by[(bool(kind(tg)), r[1][:1] == "?", tg, dd, n)].add(nkey(r[0]))
    two = {k[:2] for k, s in by.items() if len(s) > 1}
    return {p for p in (True, False) if (p, True) in two and (p, False) not in two}


def geo_only(dim):
    """축이 지역 하나뿐인 줄의 지역 이름. 부문이 지역인데 사업부 축도 '부문 합 쪽' 표시도 안 다는 회사(트레인)를 rows_of 가 가려 쓴다."""
    p = [x.partition("=") for x in dim.split(";") if x]
    return p[0][2].split(":")[-1] if len(p) == 1 and ss.norm_axis(p[0][0]) in GEO2 else None


def bad(m):
    """합계·본사·상계 줄인가."""
    return bool(NOT_SEG.search(m) or TOTALISH.match(m) or CORP.match(m))


STRIP = re.compile(r"(ReportableSegments?|OperatingSegments?|BusinessSegments?|ReportingSegments?|Segments?|Member|Business|Group|Division|Reportable)$")


def nkey(m):
    """사업부 원이름 -> 견줄 때 쓰는 열쇠('NorthAmericaSegment' · 'NorthAmerica' 가 같아진다)."""
    x = m
    for _ in range(3):
        y = STRIP.sub("", x)
        if y == x or len(y) < 2:
            break
        x = y
    return ss.norm_name(x) or ss.norm_name(m)


# ── 이익 태그의 뜻 ───────────────────────────────────────────────────
NO = re.compile(r"PerShare|TaxExpense|TaxBenefit|InterestIncome|InvestmentIncome|Nonoperating|NonOperating|EquityMethod|Impair|Dispos|Extinguish|SaleOf"
                r"|Discontinued|GainLoss|GainsLosses|Attributable|DividendIncome|FeeIncome|FeeAndCommission|LeaseIncome|RentalIncome|Rental|Depreciation"
                r"|InterestAnd|InterestEx|LossesOn|LossOn|Realized|Unrealized|CreditLoss|Provision|OtherIncome|OtherOperating|OtherExpense|OtherLoss|OtherNon"
                r"|OtherMisc|Noninterest|LossAdjustment|Losses?And|Benefits|TaxesOther|TaxesExcl|Reinsur|FuturePolicy|FutureInsurance|Deferred|Catastroph"
                r"|LossContingency|LossRecovery|LossFrom(?!Oper|Contin|Segm|Report)|Nonrecurring|Adjustments|AdjustmentTo|ReconcilingItem|NotAllocated"
                r"|Unallocated|Corporate(?!$)|Expenses?$|Expense(Income)?$|Costs?$|Costs(And|Of)|Assets|OtherSegment|OtherRevenue|PreferredStock|Domestic"
                r"|Foreign|Partner|Revenue|Sales|Premium|Percent|Ratio(?!n)|Items$|Amortization$|Eliminat|Intersegment|FromInvestment|Trading|Subsidiar"
                r"|JointVenture|AffiliatesNet|UnconsolidatedAff|Stockholders|Parent|Increase|Decrease|LossesIncurred|Noncash|NonMargin|Large|Charges"
                r"|Fees?(And|$)|Capital(?!Markets)|Temporary|EquityIn[A-Z]|ExpensesIn|Commissions|ToNetLoss|ToNetIncome|Financial|ServicesIncome|Defined|Staking"
                r"|^Tax|^Other|Favorable|PriorYear|ExpenseIncluded")


# 이름만 보면 딴 이익 같은 회사 태그 — 원문 표의 줄 이름을 보고 적었다
NAMED = {"*GrossProfitNetOfExpensesIncludingOtherIncome": (0, "영업이익"),                          # 맥케슨 「Segment operating profit」
         "*GrossProfitNetOfMSRAdjustmentDueToValuationAssumptions": (5, "공헌이익"),                 # 로켓 「Contribution margin」
         "*OperatingMargin": (5, "공헌이익"),                                                        # 세노버스 — 매출에서 원료·운송·운영비만 뺀 것
         "*OperatingIncomeLossFromContinuingOperationsBeforeIncomeTax": (2, "조정 세전이익"),          # CNA 「Core income before income tax」
         "*NetOperatingIncomeLossFromContinuingOperationsAttributabletoParent": (7, "조정 순이익"),    # CNA 「Core income」
         "*NetOperatingIncomeLossFromContinuingOperationsAttributableToParent": (7, "조정 순이익"),
         "*OperatingIncomeLoss1": (4, "조정 EBITDA"),                                                # BCE 「Segment profit」 = 매출 − 영업비용
         "*IncomeLossFromContinuingOperationsBeforeIncomeTaxesInterestAndDebtExpenseAndOtherCharges": (1, "EBIT")}      # GE헬스케어 「Segment EBIT」


def kind(tag):
    """이익 태그 -> (차례, 화면에 쓸 이름). 이익이 아니면 None. '*' 는 회사가 만든 태그라는 표시."""
    t = tag.lstrip("*")
    if t == "OperatingIncomeLoss" or t == "ProfitLossFromOperatingActivities":
        return 0, "영업이익"
    if t == "GrossProfit":
        return 6, "매출총이익"
    if t.startswith("IncomeLossFromContinuingOperationsBeforeIncomeTaxes") and tag[0] != "*" and not re.search("Domestic|Foreign", t):
        return 2, "세전이익"
    if t in ("ProfitLossBeforeTax", "IncomeLossIncludingPortionAttributableToNoncontrollingInterest", "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"):
        return 2, "세전이익"
    if t in ("NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "IncomeLossFromContinuingOperations", "NetIncomeLossAttributableToParent"):
        return 7, "순이익"
    if t == "AdjustedEarningsBeforeInterestTaxesDepreciationAndAmortization":
        return 4, "조정 EBITDA"
    if t in ("IncomeLossAttributableToParent", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic"):
        return 2, "세전이익"                                   # 부문 줄에 이 태그를 다는 곳(코어브리지 · 풀티)
    if tag in NAMED:
        return NAMED[tag]
    if re.search("BeforeIncomeTaxes(Domestic|Foreign)", t):
        return None
    if t.startswith("IncomeLossFromContinuingOperationsBeforeInterestExpense"):
        return 1, "EBIT"
    if re.search(r"EBITDA|TaxAndInterest|SegmentOperatingIncome|OperatingIncomeLossIncluding", t, re.I):      # 꼬리에 붙은 말 때문에 버려지지 않게(시저스 · 월풀 · AAR)
        t = re.sub(r"(IncludingPortion)?AttributableTo(Parent|NoncontrollingInterests?)|Including.*EquityMethodInvestments?$|(?<=Income)(Loss)?Expense$", "", t)
    if NO.search(re.sub(r"([Bb]efore|Excluding|Excludes|NetOf|FromContinuing).*", "", t)):
        return None
    t = re.sub(r"Excluding(Corporate|Central|Unallocated).*", "", t)      # 본사 비용을 안 나눴다는 말일 뿐 조정이 아니다(뮐러 · 데커스)
    if re.search(r"Excluding[A-Za-z]*Depreciation[A-Za-z]*Amortization$", t):
        return 4, "EBITDA"
    adj = "조정 " if re.search(r"Adjusted|Adj(?=[A-Z])|Core|Excluding|NonGaap|Underlying|BeforeSpecial|BeforeRestruct", t) else ""
    if re.search(r"EBITDA|Before(Income)?Tax(es)?(And)?Depreciation|EarningsBeforeInterestTaxes?AndDepre|EarningsBeforeInterest(Income)?(Expense)?(And)?(Income)?Tax(es)?Depreciation"
                 r"|BeforeInterest[A-Za-z]*Tax[A-Za-z]*Depreciation|OIBDA|BeforeDepreciation", t, re.I):
        return 4, adj + "EBITDA"
    if re.search(r"BeforeInterest(Expense)?(InterestIncome)?(And)?IncomeTax", t):
        return 1, adj + "EBIT"
    if re.search(r"EBITA(?!DA)|BeforeInterestTax(es)?AndAmortiz", t):
        return 3, adj + "EBITA"
    if re.search(r"EBIT(?!D)|EarningsBeforeInterestAndTax|EarningsBeforeInterestTaxes?(?!AndA|AndD|D)|EarningsBeforeInterestAndIncomeTax|BeforeInterestAndTax"
                 r"|BeforeInterestAndIncomeTax|BeforeAutomotiveInterestAndTax|BeforeTaxAndInterest", t, re.I):
        return 1, adj + "EBIT"
    if re.search(r"GrossProfit|GrossMargin", t, re.I):
        return 6, "매출총이익"
    if re.search(r"Contribution|DirectProfit|DirectMargin|DirectOperatingProfit|VariableMargin|VariableProfit", t, re.I):
        return 5, "공헌이익"
    if re.search(r"Operating(Income|Profit|Earnings|Loss|Margin|Result)|(Income|Earnings)(Loss)?FromOperations|ProfitFromOperations|ProfitLossFromOperat", t, re.I) \
            and not re.search(r"NetOperatingIncome|AfterTax|NetOfTax", t, re.I):
        return 0, adj + "영업이익"
    if re.search(r"Before(Income)?Tax|Pre[Tt]ax|BeforeProvision", t):
        return 2, adj + "세전이익"
    if re.search(r"NetOperatingIncome", t):
        return 5, "순영업소득"
    if re.search(r"NetIncome|NetEarnings|NetLoss|NetProfit|AfterTax|NetOfTax", t):
        return 7, adj + "순이익"
    if re.search(r"Segment.*(Profit|Income|Earnings|Result|Performance|Margin|Loss)|(Profit|Income|Earnings|Results?)(Loss)?.*Segment|BusinessUnitProfit"
                 r"|Underwriting(Income|Profit|Result)|^Contribution|ReportableSegment.*(Profit|Income)", t):
        return 1, "부문이익"
    if re.search(r"RestaurantMargin|RestaurantLevel|StoreLevel|FourWall|ProductMargin", t):
        return 5, "공헌이익"
    if re.search(r"^(FeeRelated|Distributable)Earnings|OperatingUnitProfit|IncomeLossFromContinuingOperationsBefore(Restruct|Special|Other)", t):
        return 1, "부문이익"
    if re.search(r"^(Adjusted)?(Earnings|EarningsLoss|Profit|ProfitLoss|IncomeLoss)(Adjusted|FromOperations)?$", t):
        return 1, "부문이익"
    return None


REV_MORE = {"SalesRevenueGoodsNet", "SalesRevenueServicesNet", "PremiumsEarnedNet", "RevenueFromExternalCustomers", "OilAndGasRevenue",
            "HealthCareOrganizationRevenue", "RealEstateRevenueNet", "RevenuesExcludingInterestAndDividends", "OperatingLeasesIncomeStatementLeaseRevenue",
            "RevenuesIncludingFederalExciseTax"}      # 임페리얼오일


def is_rev(tag):
    """부문 매출 태그인가. 회사가 만든 이름(…NetSales · …Revenue)도 받되 원가·비중·증감은 뺀다."""
    t = tag.lstrip("*")
    if t in REV_MORE or t in ss.REV_TAGS:
        return True
    if re.search(r"Gross\w*[Pp]atient", t):          # 병원의 '총청구액' — 보험사와 깎기 전 값이라 순매출의 세 배쯤이다(UHS 외래 총청구액이 부문 매출이 됐다)
        return False
    if re.search(r"Percent|Cost|Deferred|ProForma|Acqui|Dispos|Related|Remaining|Increase|Decrease|PerShare|Concentr|Growth|Impact|Excise|InterestIncome|Recogni"
                 r"|Previously|Receiv|Loss|Profit|Income|Expense|Tax|Eliminat|Gain|Marketable|Securities|Proceeds|Allowance|Backlog|Discount|Reserve"
                 r"|Sale(Of|s?And)|Other(Operating)?Revenue", t):
        return False
    return bool(re.search(r"(Net)?(Sales|Revenues?)(Net|Total|Segment|FromExternalCustomers|Adjusted|ExternalCustomers|AndOther)?$", t))


GEO_US = re.compile(r"^(.{4,}?)(UnitedStates|US|Domestic)(Segment|Member)?$")
GEO_NU = re.compile(r"^(.{4,}?)(NonUS|NonUs|NonUnitedStates|OutsideUnitedStates)(Segment|Member)?$")


def fold_geo(mv):
    """이름 끝에 지역이 붙은 짝(UpstreamUnitedStates · UpstreamNonUS)이 두 쌍 넘게 있으면 사업부로 합친다(엑슨 2022년까지)."""
    us, nu = {}, {}
    for m in mv:
        x = GEO_NU.match(m)
        y = None if x else GEO_US.match(m)
        if x or y:
            (nu if x else us)[(x or y).group(1)] = m
    both = set(us) & set(nu)
    if len(both) < 2:
        return mv
    out = {m: v for m, v in mv.items() if m not in {us[k] for k in both} | {nu[k] for k in both}}
    for k in both:
        out[k] = mv[us[k]] + mv[nu[k]]
    return out


# ── 서류의 줄 모으기 ─────────────────────────────────────────────────
def wrong_end(per, rows):
    """상반기 10-Q 가 지난해 여섯 달을 '아홉 달' 로 단 줄 {(태그, 종료일)} — 커머셜메탈은 해마다 그랬고, 그 아홉 달을 연간에서 빼면 4분기가 두 배가 됐다
    (2021 회계연도 북미 212 → 419). 그 태그에 올해 여섯 달은 있는데 지난해 여섯 달이 없고 그 석 달 뒤의 아홉 달이 있을 때만."""
    n = lambda d: (d // 10000 * 12 + d // 100 % 100) * 30.4 + d % 100      # noqa: E731
    was, by = n(per - 10000), defaultdict(set)
    for r in rows:
        if r[4] and r[2] in (2, 3) and kind(r[0]):
            by[r[0]].add((r[1], r[2]))
    return {(t, d) for t, X in by.items() if any(m == 2 and abs(n(d) - n(per)) <= 35 for d, m in X) and not any(m == 2 and abs(n(d) - was) <= 35 for d, m in X)
            for d, m in X if m == 3 and 55 <= n(d) - was <= 125}


def rows_of(filings, cur="USD"):
    """서류들 [(번호, 서식, …, 접수일(5번째), …, 줄들)] -> 부문 줄 {(태그, 표시, 다른 축): {(종료일, 분기수): [(접수일, 번호, 서식, 다른 축 값, {사업부: 값})]}}
    와 회사 전체 값 {태그: {(종료일, 분기수): [(접수일, 번호, 서식, 값)]}}. 줄 = (태그, 종료일, 분기수, 통화, 축 글자열, 값, 자회사)"""
    T, W = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(list))
    for f in filings:
        ad, form, filed, per = f[0], f[1], f[5], int(f[2]) if str(f[2] or "").isdigit() else 0
        off = wrong_end(per, f[-1]) if per and form.startswith("10-Q") else ()
        g, w, amb = defaultdict(dict), {}, set()
        own = lambda t: t[0] == "*" and "Segment" in t and kind(t)      # noqa: E731 — 이름에 '부문' 이 든 회사 태그
        solo = any(r[4] and own(r[0]) and geo_only(r[4]) for r in f[-1]) and not any(r[4] and kind(r[0]) and seg_of(r[4]) for r in f[-1])
        by = aside(f[-1])
        for tg, dd, n, u, dim, v, co in f[-1]:
            if co or u != cur or n == 4 and form.startswith("10-Q"):      # 10-Q 의 '연간' 줄은 기간을 잘못 단 것이다(훌리한 · 브룩데일)
                continue
            if n == 3 and (tg, dd) in off:
                continue
            if not dim:
                k = (tg, dd, n)
                if k not in w or abs(v) > abs(w[k]) and round(v, -6) == round(w[k], -6):
                    w[k] = v
                continue
            r = seg_of(dim) if kind(tg) or is_rev(tg) else None
            if r is None and solo and geo_only(dim) and (own(tg) or is_rev(tg)):
                r = geo_only(dim), "G", None
            if r and r[1][:1] == "?":
                r = (r[0], "op" + r[1][1:], r[2]) if bool(kind(tg)) in by else None
            if r is None:
                continue
            m, cons, oth = r
            if oth and not is_rev(tg) and ss.norm_axis(oth[0]) not in OTH_OK:
                continue
            k = (tg, cons, oth[0] if oth else None, oth[1] if oth else None, dd, n)
            o = g[k].get(m)
            if o is None:
                g[k][m] = v
            elif o != v:
                if abs(o - v) > .006 * max(abs(o), abs(v)):
                    amb.add((k, m))                      # 같은 자리에 다른 값 둘 — 어느 쪽인지 모르니 버린다
                elif sig(v) > sig(o):
                    g[k][m] = v                          # 반올림만 다르면 더 자세한 쪽
        if form.startswith("10-K"):
            mis_year(g, w)
        twin(g)
        for (tg, cons, oa, om, dd, n), mv in g.items():
            mv = fold_geo({m: v for m, v in mv.items() if ((tg, cons, oa, om, dd, n), m) not in amb})
            if mv:
                T[(tg, cons, oa)][(dd, n)].append((filed, ad, form, om, mv))
        for (tg, dd, n), v in w.items():
            W[tg][(dd, n)].append((filed, ad, form, v))
    for tg, cons, oa in [k for k in T if k[2] == "Subsegments" and is_rev(k[0])]:      # 하위 부문 이름으로 세운 매출(나이키)
        for dn, L in T[(tg, cons, oa)].items():
            by = defaultdict(dict)
            for a, b, c, om, mv in L:
                by[(a, b, c)][om] = sum(mv.values())
            T[(tg, cons + "/sub", None)][dn] = [x + (None, mv) for x, mv in by.items()]
    for k, X in T.items():
        if is_rev(k[0]) and not k[2]:
            swapped(X, 4)
            copied(X, 4)
    untag(T)
    drop_rev(T)
    return T, W


def twin(g):
    """같은 사업부로 읽히는 이름표 둘이 한 매출 줄에 **다른 값**으로 섰으면 그 서류의 이익 줄이 쓰는 이름표만 남긴다 — 비더블유엑스티는 2019년부터 두 해 동안
    「NuclearServices」 옆에 원전 부문 매출을 「NuclearServicesGroup」 으로 한 번 더 적었다."""
    own = {m for k, mv in g.items() if not is_rev(k[0]) for m in mv}
    for k, mv in g.items():
        by = defaultdict(list)
        for m in mv if is_rev(k[0]) else ():
            by[nkey(m)].append(m)
        for L in by.values():
            if len({mv[m] for m in L}) > 1 and any(m in own for m in L):
                for m in L:
                    if m not in own:
                        del mv[m]


def mis_year(g, w):
    """10-K 가 부문 표의 연간 값에 석 달짜리 기간을 단 것(L3해리스 2025) — 석 달이라는 부문 매출이 그 회사 **연간** 매출과 같으면(합이 회사 연간이거나,
    같은 서류가 같은 값을 연간으로도 적었거나) 연간으로 고친다."""
    days = set()
    for (tg, c, oa, om, dd, n), mv in g.items():
        if n == 1 and not oa and is_rev(tg):
            y = max((v for (t, d, q), v in w.items() if is_rev(t) and d == dd and q == 4), default=0)
            yr = g.get((tg, c, oa, om, dd, 4), {})
            if y > 0 and abs(sum(v for m, v in mv.items() if not bad(m)) / y - 1) <= .06 or sum(sig(v) >= 3 and yr.get(m) == v for m, v in mv.items()) >= 2:
                days.add(dd)
    for k in [k for k in g if k[5] == 1 and k[4] in days]:
        o = g.pop(k)
        for m, v in o.items():
            g[k[:5] + (4,)].setdefault(m, v)


def swapped(R, at=3):
    """석 달과 누계의 기간을 맞바꿔 단 서류(컴캐스트 2025년 여름 10-Q)를 제자리로 — 앞 누계 + 석 달 = 누계 가 맞바꿔야만 맞을 때만. 부호를 통째로
    뒤집은 서류(그리폰 2020년 봄)도 셈으로는 똑같이 맞으므로 세 값의 부호가 같아야 한다. -> 바꾼 [(번호, 종료일)]"""
    val, byf, out = defaultdict(set), defaultdict(dict), []
    for dn, L in R.items():
        for r in L:
            for m, v in r[at].items():
                val[dn + (m,)].add(v)
                byf[r[1]].setdefault(dn, {}).setdefault(m, v)
    for ad, b in byf.items():
        for d, n in [x for x in b if x[1] in (2, 3) and (x[0], 1) in b]:
            q, y, was = b[(d, 1)], b[(d, n)], {m: val.get((shiftm(d, -3), n - 1, m), ()) for m in b[(d, 1)]}
            ms = [m for m in q if m in y and was[m] and sig(q[m]) >= 2 and abs(q[m] - y[m]) > .02 * abs(y[m]) and not bad(m)]
            fit = lambda a, c: sum(any(abs(a[m] + p - c[m]) <= .01 * abs(c[m]) for p in was[m]) for m in ms)      # noqa: E731
            side = {sum(x[m] for m in ms) > 0 for x in (q, y)} | {sum(min(was[m], key=abs) for m in ms) > 0}
            if len(ms) >= 2 and len(side) == 1 and not fit(q, y) and fit(y, q) >= max(2, .8 * len(ms)):
                L1, L2 = R[(d, 1)], R[(d, n)]
                R[(d, 1)] = [r for r in L1 if r[1] != ad] + [r for r in L2 if r[1] == ad]
                R[(d, n)] = [r for r in L2 if r[1] != ad] + [r for r in L1 if r[1] == ad]
                out.append((ad, d))
    return out


def sums(filings, cur="USD"):
    """부문 줄(본사 줄까지)을 다 더하면 나와야 할 값들 {(태그, 번호, (종료일, 분기수)): {값}} — 같은 서류가 적은 회사 전체 · 부문 합계, 거기서 상계·조정 줄을 뺀 것."""
    out = {}
    for f in filings:
        tot, off = defaultdict(set), defaultdict(lambda: [0, 0])
        for tg, dd, n, u, dim, v, co in f[-1]:
            if co or u != cur or not kind(tg):
                continue
            k = (tg, f[0], (dd, n))
            p = {ss.norm_axis(x.partition("=")[0]): x.partition("=")[2].split(":")[-1] for x in dim.split(";") if x}
            c = p.pop("ConsolidationItems", None)
            seg = [p.pop(a) for a in SEG_AX if a in p]
            if p or c is None and seg:
                continue
            if c is None or CONS_OK.match(c) and not seg:
                tot[k].add(v)
            elif not CONS_OK.match(c):
                off[k][bool(seg)] += v
        for k, t in tot.items():
            a, b = off[k]
            out[k] = {x - y for x in t for y in (0, a, b, a + b)}
    return out


def copied(R, at=3):
    """석 달 칸과 누계 칸에 **똑같은 값**을 단 서류(레사카 2025년 12월 10-Q — 여섯 달치가 석 달로도 달려 분기 이익이 두 배였다). 앞 누계가 0 이 아니면 둘이 같을 수 없으므로,
    앞 누계의 분기 평균에 뚜렷이 가까운 쪽만 남긴다(누계가 맞으면 석 달은 누계 빼기로 나온다). 못 가리면 둘 다 버린다. -> 버린 [(번호, 종료일, 분기수)]"""
    val, byf, out = {}, defaultdict(dict), []
    for dn, L in R.items():
        for r in sorted(L, key=lambda r: r[:2]):
            for m, v in r[at].items():
                val[dn + (m,)] = v
                byf[r[1]].setdefault(dn, {}).setdefault(m, v)
    for ad, b in byf.items():
        for d, n in [x for x in b if x[1] in (2, 3) and (x[0], 1) in b]:
            q, y = b[(d, 1)], b[(d, n)]
            both = [m for m in q if m in y and sig(q[m]) >= 2 and not bad(m)]
            ms = [m for m in both if abs(val.get((shiftm(d, -3), n - 1, m), 0)) > .02 * abs(y[m])]
            if len(ms) < 2 or any(q[m] != y[m] for m in both):
                continue
            avg = {m: val[(shiftm(d, -3), n - 1, m)] / (n - 1) for m in ms}
            a, c = (sum(abs(x[m] - avg[m]) for m in ms) for x in (q, {m: y[m] - avg[m] * (n - 1) for m in ms}))
            for k in ([(d, 1)] if c < .5 * a else [(d, n)] if a < .5 * c else [(d, 1), (d, n)]):
                R[k] = [r for r in R[k] if r[1] != ad]
                out.append((ad,) + k)
    for k in [k for k, L in R.items() if not L]:
        del R[k]
    return out


def resign(V, want, T=()):
    """한두 사업부의 부호를 뒤집어 적은 줄을 합계로 가려 바로잡는다(에이에이알 2023년 봄 부품 −25.1 · 피씨에이 2021 연간 종이 −39.1). 그 사업부만 뒤집어야 같은
    서류의 합계와 맞고, 다른 서류가 반대 부호로 적었거나 뒤집어야 '석 달 = 누계 − 앞 누계' 가 이어질 때만 — 합계만 보면 우연히 맞는 줄이 많다(발레로 · 뉴몬트).
    합계가 같은 다른 서류는 맞는데 이 서류만 안 맞고, 어긋난 값이 매출이거나(서버번프로판 2023) 딴 칸의 값이거나(가민 2019) 백 배 넘게 다르면(1-800플라워스 2020)
    옮겨 적다 틀린 줄이라 버린다. -> (합계와 맞은 칸들 {(번호, (종료일, 분기수), 이름)}, 고친 [(번호, (종료일, 분기수), 이름, 값 | None 버림)])"""
    from itertools import combinations
    sure, fixed, sale = set(), [], defaultdict(set)
    for k, X in T.items() if T else ():
        for dn, L in X.items() if is_rev(k[0]) else ():
            sale[dn].update(v for r in L for v in r[4].values() if sig(v) >= 4)
    for R in V.values():
        val, todo = defaultdict(dict), defaultdict(dict)      # val (기간, 이름) -> {번호: 값}
        for dn, L in R.items():
            for _f, ad, _s, mv, _t in L:
                for m, v in mv.items():
                    val[(dn, nkey(m))][ad] = v
        for dn, L in R.items():
            for r in L:
                t, mv = want.get((r[4], r[1], dn)), r[3]
                if not t or len(mv) < 2:
                    continue
                s, tol = sum(mv.values()), 1.01 * unit(mv.values()) * max(2, len(mv) / 2)
                if any(abs(s - x) <= tol for x in t):
                    sure |= {(r[1], dn, m) for m in mv}
                    continue
                big = sorted(m for m, v in mv.items() if abs(v) > 3 * tol)
                got = next((g for k in (1, 2) for g in [[c for c in combinations(big, k) if any(abs(s - 2 * sum(mv[m] for m in c) - x) <= tol for x in t)]] if g), [])
                if len(got) == 1:
                    todo[r[1]][dn] = got[0], r

        flip = {(ad, dn, nkey(m)) for ad, D in todo.items() for dn, (c, _r) in D.items() for m in c}      # 합계가 뒤집으라는 칸들

        def proof(ad, dn, m, v):
            """뒤집은 값 v 를 다른 서류나 누계가 받쳐 주나. 뒤집기 전 값을 받쳐 주는 것이 하나라도 있으면 안 뒤집는다. 다른 서류의 뒤집힐 칸은 증거로 안 친다."""
            (d, n), e, k = dn, shiftm(dn[0], -3), nkey(m)
            at = lambda x, q, own: [-w if (a, (x, q), k) in flip else w for a, w in val[((x, q), k)].items()      # noqa: E731
                                    if (a == ad) == own and (own or (a, (x, q), k) not in flip)]
            eq = lambda x, y: abs(x - y) <= max(.002 * abs(v), 2.02 * unit([v]))      # noqa: E731
            y = at(d, n, False)
            for own in (True, False):
                if n == 1:
                    y += [a - b for i in (2, 3) for a in at(d, i, own) for b in at(e, i - 1, False)]
                else:
                    y += [a + b for a in at(d, 1, own) for b in at(e, n - 1, False)]
            return any(eq(x, v) for x in y) and not any(eq(x, -v) for x in y)

        for ad, D in todo.items():
            for dn, (c, r) in D.items():
                if all(proof(ad, dn, m, -r[3][m]) for m in c):
                    fixed += [(ad, dn, m, -r[3][m]) for m in c]
                    sure |= {(ad, dn, m) for m in r[3]}
        for ad, dn, m, v in fixed:
            for r in R.get(dn, []):
                if r[1] == ad and v and r[3].get(m) == -v:
                    r[3][m] = v
        cell = defaultdict(set)                               # {값: 그 값을 쓴 사업부들}
        for L in R.values():
            for r in L:
                for m, v in r[3].items():
                    if sig(v) >= 4:
                        cell[v].add(nkey(m))
        for dn, L in R.items():
            ok = [r for r in L if len(r[3]) > 1 and all((r[1], dn, m) in sure for m in r[3])]
            for r in [r for r in L if ok and r not in ok]:
                a = {nkey(m): v for m, v in r[3].items()}
                for g in ok:
                    b = {nkey(m): v for m, v in g[3].items()}
                    off = [k for k in a if k in b and abs(a[k] - b[k]) > .3 * max(abs(a[k]), abs(b[k]))]
                    if set(a) == set(b) and off and len(off) <= len(a) / 2 and all(near(a[k], b[k], rowtot(b)) for k in a if k not in off) \
                            and any(abs(x - y) <= .0005 * abs(y) for x in want.get((r[4], r[1], dn), ()) for y in want.get((g[4], g[1], dn), ())) \
                            and any(a[k] in sale[dn] or cell[a[k]] - {k} or a[k] and b[k] and not .01 < abs(a[k] / b[k]) < 100 for k in off):
                        R[dn] = [x for x in R[dn] if x is not r]
                        fixed += [(r[1], dn, k, None) for k in off]
                        break
    return sure, fixed


def untag(T):
    """매출과 이익의 태그를 서로 바꿔 단 칸을 되돌린다 — 마린맥스 2023년 12월 10-Q 는 지난해 칸에 제조 매출 6.5 · 이익 56.3 백만 달러를 적었다(그해 서류에는 거꾸로).
    같은 기간 같은 사업부의 두 값이 **다른 서류에 똑같이 거꾸로** 적힌 칸을 찾고, 그 서류 그 기간에서 이익이 매출보다 큰 칸을 함께 되돌린다."""
    at = defaultdict(lambda: ([], []))                      # (기간, 사업부) -> 이익 칸들, 매출 칸들
    for (tg, _c, oa), X in T.items():
        z = 0 if kind(tg) else 1 if is_rev(tg) else None
        for dn, L in X.items() if z is not None and not oa else ():
            for _f, ad, _s, _o, mv in L:
                for m, v in mv.items():
                    at[(dn, nkey(m))][z].append((ad, mv, m, v))
    bad = set()
    for (dn, _k), (O, R) in at.items():
        for ad, _mv, _m, v in O:
            if sig(v) >= 3 and v > 0:
                for a2, _mv2, _m2, r in R:
                    if a2 == ad and 0 < r < v and sig(r) >= 3 and any(x[0] != ad and x[3] == v for x in R) and any(x[0] != ad and x[3] == r for x in O):
                        bad.add((ad, dn))
    for (dn, _k), (O, R) in at.items() if bad else ():
        for ad in {x[0] for x in O if (x[0], dn) in bad}:
            o, r = ([x for x in L if x[0] == ad] for L in (O, R))
            if len({x[3] for x in o}) == 1 and r and 0 < min(x[3] for x in r) < o[0][3]:
                lo, hi = min(x[3] for x in r), o[0][3]
                for _a, mv, m, _v in o:
                    mv[m] = lo
                for _a, mv, m, v in r:
                    if v == lo:
                        mv[m] = hi


def drop_rev(T):
    """이익 칸에 그 사업부의 **매출**을 적은 서류(우드워드 2024 · 지오그룹 2024)의 그 칸을 버린다. 늘 매출 = 이익인 사업부(로열골드의 로열티)는 둔다."""
    R, same, seen = defaultdict(set), Counter(), Counter()
    for (tg, _c, oa), X in T.items():
        if is_rev(tg) and not oa:
            for dn, L in X.items():
                for _f, ad, _s, _o, mv in L:
                    for m, v in mv.items():
                        R[(ad, dn, nkey(m))].add(v)
    cell = []
    for key, X in T.items():
        if kind(key[0]) and not key[2]:
            for dn, L in X.items():
                for _f, ad, _s, _o, mv in L:
                    for m, v in mv.items():
                        k = nkey(m)
                        seen[(key, k)] += 1
                        if sig(v) >= 3 and v in R.get((ad, dn, k), ()):
                            same[(key, k)] += 1
                            cell.append((key, k, mv, m))
    for key, k, mv, m in cell:
        if same[(key, k)] < .5 * seen[(key, k)]:
            mv.pop(m, None)


def one_axis(T, W, known=()):
    """이익 줄만 {(태그, 표시): {(종료일, 분기수): [(접수일, 번호, 서식, {사업부: 값}, 태그)]}}. 지역으로 한 번 더 갈린 이익은
    미국·미국 밖 둘뿐일 때 더한다(엑슨·셰브런 — 사업부 합계 줄을 XBRL 에 안 단다). 하위 부문(Subsegments)은 sub_rows 가 가른다."""
    V = {}
    for (tg, cons, oa), R in T.items():
        if kind(tg) and not oa:
            V[(tg, cons)] = {dn: [(a, b, c, mv, tg) for a, b, c, _o, mv in L] for dn, L in R.items()}
    for (tg, cons, oa), R in sorted(T.items(), key=lambda x: str(x[0])):
        if kind(tg) and oa and oa != "Subsegments":
            single(V.setdefault((tg, cons), {}), R, tg, lambda ad, dn, P, X, tg=tg, oa=oa: whole(T, W, tg, oa, ad, dn, P, X))
    for (tg, cons, oa), R in T.items():
        if not kind(tg) or oa not in GEO2:
            continue
        O = {}
        for dn, L in R.items():
            by = defaultdict(lambda: defaultdict(dict))
            for a, b, c, om, mv in L:
                side = "us" if USM.match(om) else "nus" if NUS.match(om) else om
                for m, v in mv.items():
                    by[(a, b, c)][m][side] = v
            got = [x + ({m: s["us"] + s["nus"] for m, s in g.items() if set(s) == {"us", "nus"}}, tg) for x, g in by.items()]
            got = [x for x in got if x[3]]
            if got:
                O[dn] = got
        if O:
            V[(tg, cons + "/geo")] = O
    for (tg, cons, oa), R in T.items():
        if oa == "Subsegments" and kind(tg):
            sub_rows(V.setdefault((tg, cons), {}), R, tg, known)
    for R in V.values():
        swapped(R)
        copied(R)
    return V


def single(V, R, tg, whole_=None):
    """사업부마다 다른 축의 값이 **딱 하나**뿐이면 그 축은 꾸밈말이다(엠코어 — 미국 전기·미국 기계·영국 건물을 지역 축에도 단다 · 에머슨 · 스냅온).
    홀로 선 사업부가 둘 넘게 따로 있으면, 꾸밈말을 단 쪽을 더해야 회사 전체가 될 때만 더한다(GM 북미·해외는 「Automotive」 를 달고 금융·크루즈는 안 단다 · WEC)."""
    for dn, L in R.items():
        by = defaultdict(lambda: defaultdict(list))
        for a, b, c, _om, mv in L:
            for m, v in mv.items():
                by[(a, b, c)][m].append(v)
        for (a, b, c), g in by.items():
            r = next((x for x in V.get(dn, []) if x[1] == b), None)
            mv = dict(r[3]) if r else {}
            if sum(not bad(m) for m in mv) > 1:
                g = {m: x for m, x in g.items() if m not in mv and not bad(m)}
                if any(len(x) > 1 for x in g.values()):       # 한 사업부를 다른 축의 조각으로만 적었다(윈 — 마카오 사업을 윈마카오·윈팰리스 두 법인으로)
                    g = {m: [addup(x)] for m, x in g.items()}
                if not g or not whole_ or not whole_(b, dn, mv, {m: x[0] for m, x in g.items()}):
                    continue
            elif any(len(x) > 1 for x in g.values()):
                continue
            for m, x in g.items():
                mv.setdefault(m, x[0])
            if sum(not bad(m) for m in mv) > 1:
                V[dn] = [x for x in V.get(dn, []) if x[1] != b] + [(a, b, c, mv, tg)]


def addup(L):
    """다른 축(상품·법인)으로 갈린 값들을 더한다. 그 가운데 하나가 나머지의 합이면 합계 줄이 섞인 것이라 한 번만 센다(케이비홈 — 주택 = 집 + 땅)."""
    big = max(L, key=abs)
    rest = sum(L) - big
    return big if len(L) > 1 and big and abs(rest - big) <= .003 * abs(big) else sum(L)


def whole(T, W, tg, oa, ad, dn, P, X):
    """홀로 선 사업부 P 에 꾸밈말 단 사업부 X 를 더하면 회사 전체가 되나 — 이익 합계 줄, 없으면 매출 합으로 본다."""
    hq = sum(v for m, v in P.items() if bad(m))               # 본사·상계 줄까지 더해 맞아도 된다(WEC)
    P = {m: v for m, v in P.items() if not bad(m)}
    a = sum(P.values())
    b = a + sum(X.values())
    for t in [v for _f, x, _s, v in W.get(tg, {}).get(dn, []) if x == ad]:
        if t and min(abs(b - t), abs(b + hq - t)) <= .015 * abs(t) and min(abs(a - t), abs(a + hq - t)) > .03 * abs(t):
            return True

    def one(t, c, o):
        q = defaultdict(list)
        for _f, x, _s, _om, mv in T.get((t, c, o), {}).get(dn, []):
            for m, v in mv.items() if x == ad else ():
                q[m].append(v)
        return {m: addup(L) for m, L in q.items()}

    for t in {k[0] for k in T if is_rev(k[0])}:
        tot = max((v for _f, x, _s, v in W.get(t, {}).get(dn, []) if x == ad), default=0)
        for c in ("op", "") if tot > 0 else ():
            p = sum(v for m, v in one(t, c, None).items() if m in P)
            y, z = one(t, c, oa), one(t, c, None)
            x = [y.get(m, z.get(m)) for m in X]
            if p > 0 and None not in x and p / tot < .92 and (.92 if p / tot > .7 else .85) <= (p + sum(x)) / tot <= 1.12:
                return True
    return False


def sub_rows(V, R, tg, known=()):
    """윗사업부 대신 하위 부문을 쓸 곳. 나이키는 북미·중화권을 'NIKE 브랜드' 밑에 달고 2024년 가을부터 브랜드 합계 줄도 함께 낸다 — 그 이름이 늘
    사업부 노릇을 했으면(홀로 섰거나, 윗줄 없이 하위 부문만 나온 서류가 넷 넘음) 하위 부문이 사업부다. known = 바탕이 쓰는 이름들."""
    alone, subs, row = defaultdict(set), defaultdict(lambda: defaultdict(dict)), {}
    for dn, L in V.items():
        for r in L:
            row[(r[1], dn)] = r
            for m in r[3]:
                alone[nkey(m)].add(r[1])
    for dn, L in R.items():
        for f, ad, s, om, mv in L:
            for up, v in mv.items():
                subs[(f, ad, s, dn)][up][om] = v
                if up not in row.get((ad, dn), ("", "", "", {}))[3]:
                    alone[nkey(om)].add(ad)
    for (f, ad, s, dn), ups in subs.items():
        r = row.get((ad, dn)) or (f, ad, s, {}, tg)
        mv = dict(r[3])
        for up, ys in ups.items():
            if sum(nkey(y) in known or len(alone[nkey(y)] - {ad}) >= 4 for y in ys if nkey(y) != nkey(up)) >= 2:
                mv.pop(up, None)
                mv.update(ys)
        if mv != r[3]:
            V[dn] = [x for x in V.get(dn, []) if x[1] != ad] + [r[:3] + (mv, r[4])]


# ── 작은 셈들 ────────────────────────────────────────────────────────
def sig(v):
    """유효 숫자 자릿수 — 1,433,000,000 은 4."""
    return len(str(int(abs(v))).rstrip("0"))


def unit(vals):
    u = 10 ** 9
    while u > 1 and any(v % u for v in vals):
        u //= 10
    return u


def near(a, b, tot, u=0):
    """같은 숫자인가 — 1%, 또는 줄 전체의 0.25%, 또는 반올림 한 칸."""
    return abs(a - b) <= max(.01 * max(abs(a), abs(b)), .0025 * tot, 1.01 * u)


def rowtot(o):
    return sum(abs(v) for v in o.values()) or 1


def shiftm(d, m):
    t = d // 10000 * 12 + d // 100 % 100 - 1 + m
    y, mo = t // 12, t % 12 + 1
    return y * 10000 + mo * 100 + calendar.monthrange(y, mo)[1]


def backs(d, k):
    """d 에서 k 분기 앞 종료일 후보 — 12주·16주 분기 회사(코스트코·펩시코)는 석 달 앞이 아니라 넉 달 앞에 있다."""
    return shiftm(d, -3 * k), shiftm(d, -3 * k - 1), shiftm(d, -3 * k + 1)


# ── 이름 묶기 ────────────────────────────────────────────────────────
class Names:
    """사업부 원이름 -> 묶음 열쇠. 이름만 바뀐 것은 겹친 기간의 값이 똑같을 때 잇는다. 한 줄에 같이 선 적이 있으면 다른 사업부다."""

    def __init__(self, srcs, extra=(), same=()):
        # srcs {변형: {(종료일, 분기수): [(접수일, 번호, 서식, {사업부: 값}, 태그)]}} · extra 이름만 셀 줄 · same 이미 같다고 아는 열쇠 묶음
        self.raw, self.lastf, self.par, rows, when = defaultdict(Counter), {}, {}, defaultdict(list), defaultdict(set)
        for ks in same:
            for k in ks[1:]:
                self.par[k] = ks[0]
        base_ = {k: ks[0] for ks in same for k in ks}             # 바탕이 두 줄로 본 사업부는 새 서류에서도 합치지 않는다(그리폰 — 한 값이 두 줄에 섰다)
        apart = lambda a, b: len({base_[x] for x in base_ if self.f(x) in (self.f(a), self.f(b))}) > 1      # noqa: E731
        for var, R in srcs.items():
            for dn, L in R.items():
                for filed, ad, form, mv, _t in L:
                    o = {}
                    for m, v in mv.items():
                        if bad(m):
                            continue
                        k = nkey(m)
                        self.see(k, m, filed)
                        when[k].add((filed, ad))
                        if k not in o or abs(v) > abs(o[k]):
                            o[k] = v
                    if o:                                            # 같은 태그면 표시(op · 없음 · 지역 축)가 달라도 한데 견준다 — 코스트코는 2025년에 축을 갈아탔다
                        rows[(var[:2] if isinstance(var, tuple) else var,) + dn].append((filed, ad, o, form.startswith("10-Q")))
        for filed, mv in extra:
            for m in mv:
                if not bad(m):
                    self.see(nkey(m), m, filed)
        vote, comp, wt, together, odd = Counter(), Counter(), Counter(), set(), defaultdict(set)
        for L in rows.values():
            L = sorted(L, key=lambda x: x[0])
            for i, (_f, _a, A, qa) in enumerate(L):
                ks = sorted(A)
                together.update((a, b) for j, a in enumerate(ks) for b in ks[j + 1:])
                for _f2, _a2, B, qb in L[i + 1:i + 6]:
                    oa, ob = [k for k in A if k not in B], [k for k in B if k not in A]
                    if not oa or not ob or len(oa) > 12 or len(ob) > 12:
                        continue
                    for a in oa:
                        for b in ob:
                            if A[a] or B[b]:
                                comp[(a, b)] += 1
                                if qa and qb:
                                    odd[(a, b)].add(abs(A[a] - B[b]) <= .1 * max(abs(A[a]), abs(B[b])))
                                if A[a] == B[b]:
                                    vote[(a, b)] += 1
                                    wt[(a, b)] += min(4, sig(A[a]))
        for (a, b), n in sorted(vote.items(), key=lambda x: (-wt[x[0]], x[0])):
            ra, rb = self.f(a), self.f(b)
            if n / comp[(a, b)] < .6 or wt[(a, b)] < 5 or ra == rb or apart(a, b):
                continue
            if odd[(a, b)] | odd[(b, a)] == {False}:                 # 10-Q 끼리는 늘 다른 값 — 10-K 만 옛 이름표를 새 사업부에 다시 쓴 것이다(에너자이저 2022 「Americas」 = 건전지·조명)
                continue
            A, B = [k for k in self.raw if self.f(k) == ra], [k for k in self.raw if self.f(k) == rb]
            if not any(tuple(sorted((x, y))) in together for x in A for y in B):
                self.par[ra] = rb
        for a in sorted(self.raw):                           # 10-K 와 10-Q 가 이름을 번갈아 다르게 다는 회사(코스트코 「Other International」 ↔ 「… Operations」 · 코노코필립스)
            for b in sorted(self.raw):
                if a == b or len(a) < 5 or not b.startswith(a) or self.f(a) == self.f(b) or (a, b) in together or when[a] & when[b] or apart(a, b):
                    continue
                L = [x[1] for x in sorted([(f, 0) for f in when[a]] + [(f, 1) for f in when[b]])]
                if sum(x != y for x, y in zip(L, L[1:])) >= 4:
                    self.par[self.f(a)] = self.f(b)

    def see(self, k, m, filed):
        self.raw[k][m] += 1
        if filed >= self.lastf.get(k, ("",))[0]:
            self.lastf[k] = (filed, m)

    def f(self, k):
        while k in self.par:
            k = self.par[k]
        return k

    def key(self, m):
        return self.f(nkey(m))

    def show(self, k):
        """화면 이름 — 가장 나중까지 쓴 묶음에서 가장 많이 쓴 원이름. 매출 그림과 같은 다듬기(pretty)를 거친다."""
        ks = [x for x in self.raw if self.f(x) == k]
        x = max(ks, key=lambda y: self.lastf[y])
        return ss.pretty(re.sub(r"(?<=[a-z])(?:[Ss]ub)?segments?$", "", max(self.raw[x].items(), key=lambda c: (c[1], c[0]))[0]))


# ── 기준(시대) 나누기와 분기 값 ──────────────────────────────────────
class Table:
    """한 이익 태그의 (종료일, 분기수) 줄들을 기준별로 정리해 분기 값으로 되돌린다."""

    def __init__(self, R, names, minm=2, sub=(), cuts=(), whole=None, sure=(), keep=()):
        # minm 사업부가 이보다 적은 줄은 조각 · sub 소계라 뺄 열쇠({소계: 자식들} 이면 자식이 둘 이상 같이 선 줄에서만) · cuts 여기서부터 무조건 새 기준인 서류(바탕의 점선 자리)
        # whole {(종료일, 분기수): [회사 전체 이익들]} — 부호가 뒤집힌 서류를 가릴 때만 본다 · sure 합계와 맞은 칸들(resign) — 부호를 안 건드린다 · keep oneyear 가 손대지 않을 분기
        byf, self.tag, self.E, self.why = defaultdict(dict), {}, defaultdict(dict), []      # E {(종료일, 분기수): {시대: (접수일, 번호, {열쇠: 값})}}
        self._mate, self._plan, self.top, self.keep = {}, {}, 0, set(keep)
        self.ver, self.yq, self.opened, firm = defaultdict(list), {}, set(), set()      # ver 모든 판 [(접수일, 번호, 시대, 줄)] · yq 10-K 가 따로 적은 4분기 석 달 줄 · opened 새 기준을 연 서류
        for dn, L in R.items():
            for filed, ad, _form, mv, tg in L:
                self.tag[ad] = tg
                o = {}
                off = sub
                if isinstance(sub, dict) and sub:
                    here = {names.key(m) for m in mv if not bad(m)}
                    off = {k for k, c in sub.items() if not c or len(c & here) >= 2}
                for m, v in mv.items():
                    k = None if bad(m) else names.key(m)
                    if k is None or k in off:
                        continue
                    if k not in o or sig(v) > sig(o[k]):
                        o[k] = v
                    if (ad, dn, m) in sure:
                        firm.add(((filed, ad), dn, k))
                if o:
                    byf[(filed, ad)][dn] = o
        for f in byf:
            drop_total(byf[f])
            for d, n in [x for x in byf[f] if x[1] == 1 and (x[0], 4) in byf[f]]:      # 10-K 안의 석 달 줄은 믿기 어렵다(카셀라 2025 — 두 해 전 연간을 적었다)
                self.yq[d] = (f[0], f[1], byf[f].pop((d, n)))
        self.unflip(byf, whole)
        self.signs = self.unsign(byf, firm)
        cur, last, now, split = 0, {}, None, {0}                 # now = 지금 기준의 맨 끝 줄, split = 겹치는 기간 없이 사업부만 갈려 새로 연 기준
        for filed, ad in sorted(byf):
            clean = {}
            for dn, o in byf[(filed, ad)].items():
                p = last.get(dn)
                # 옛 줄의 일부만 되풀이한 것(본문에서 한 사업부만 따로 적은 것)은 조각이라 버린다. 빠진 것이 0 이면(머크 「기타」) 조각이 아니라 새 판이다
                if len(o) >= minm and not (p and set(o) < set(p[2]) and all(near(o[k], p[2][k], rowtot(p[2])) for k in o)
                                           and sum(abs(p[2][k]) for k in set(p[2]) - set(o)) > .005 * rowtot(p[2])):
                    clean[dn] = o
            if not clean:
                continue
            # 지금 기준과 겹치는 기간 가운데 **가장 새 날짜**만 견준다 — 10-K 가 두 해 전 칸까지 새 사업부로 고쳐 써도 지금 기준은 그대로다
            both = [dn for dn in clean if dn in last and last[dn][0] == cur]
            top = max((d for d, _n in both), default=None)
            chg = next((c for dn in sorted(both) if dn[0] == top for c in [self.differs(dn, last[dn][2], clean[dn])] if c), None) or self.year_only(clean, cur)
            tail = clean[max(clean, key=lambda dn: (dn[0], -dn[1]))]
            if ad in cuts:
                chg = (max(clean), "바탕", None, None)
                split.add(cur + 1)
            elif not chg and not both and now and self.gone(now, tail) > .03:
                chg = (max(clean), "사업부", sorted(set(now) - set(tail)), sorted(set(tail) - set(now)))      # 겹치는 기간은 없지만 사업부가 다르다
                split.add(cur + 1)
            if chg:
                cur += 1
                self.why.append((cur, filed, ad, chg))
                self.opened.add(ad)
            now = tail
            for dn, o in clean.items():
                last[dn] = (cur, ad, o)
                self.E[dn][cur] = (filed, ad, o)
                self.ver[dn].append((filed, ad, cur, o))
        self.maxe, fam = cur, [0]
        for e in range(1, cur + 1):                           # 사업부가 그대로이고 값만 조금(5% 안) 고친 기준끼리는 한 식구 — 섞어 써도 줄이 안 끊긴다
            big, gone = self.shift(e - 1, e)
            fam.append(fam[-1] if e not in split and big < .05 and gone < .03 else e)
        self.fam = fam

    @staticmethod
    def unsign(byf, firm=()):
        """한 사업부만 부호가 뒤집힌 칸(에이에이알 2024년 봄 부품 −31.1 · 맨파워 2021 연간 북유럽 −67.8). 석 달 = 누계 − 앞 누계 가 부호를 뒤집어야만 맞으면
        뒤집는다. 연간처럼 견줄 석 달 값이 없는 칸은 다른 서류가 같은 줄을 부호만 반대로 적었을 때 — 합계와 맞은 쪽, 앞 누계와 이어지는 쪽, 그것도 모르면 나중 것.
        합계와 맞은 칸(firm)은 안 뒤집는다 — 여섯 달 줄의 두 사업부를 맞바꿔 단 서류(크렉센도 2026년 여름)가 멀쩡한 석 달을 뒤집었다. -> 고친 칸들"""
        old, fixed, val = defaultdict(list), [], defaultdict(set)
        for b in byf.values():
            for dn, o in b.items():
                for k, v in o.items():
                    val[dn + (k,)].add(v)

        def other(d, n, k):
            """다른 칸들로 셈한 이 칸의 값 -> (뒤 분기에서 거꾸로 셈한 것까지 다, 뒤집을 근거로 쓸 것). 여섯 달치가 석 달치보다 작은 짝은
            근거로 안 쓴다 — 두 칸의 기간을 맞바꿔 단 서류(컴캐스트 2025년 여름)가 멀쩡한 1분기를 뒤집는다."""
            e, x = shiftm(d, -3), shiftm(d, 3)
            if n > 1:
                y = [a + b for a in val[(d, 1, k)] for b in val[(e, n - 1, k)]]
                return y, y
            y = [a - b for i in (2, 3, 4) for a in val[(d, i, k)] for b in val[(e, i - 1, k)]]
            z = [(a, b) for a in val[(x, 2, k)] for b in val[(x, 1, k)]]
            return y + [a - b for a, b in z], y + [a - b for a, b in z if abs(a) >= abs(b)]

        for f in sorted(byf):
            for dn, o in byf[f].items():
                for k, v in list(o.items()):
                    y, z = other(*dn, k) if sig(v) >= 3 and (f, dn, k) not in firm else ((), ())
                    if not any(abs(v - a) <= .1 * abs(v) for a in y) and any(abs(v + a) <= .01 * abs(v) for a in z):
                        o[k] = -v
                        fixed.append((f, dn, k, -v))
        for f in sorted(byf):
            for dn, o in byf[f].items():
                for pf, p in old[dn]:
                    ks = set(o) & set(p)
                    neg = [k for k in ks if sig(o[k]) >= 3 and o[k] == -p[k]]
                    if len(neg) != 1 or len(ks) < 3 or sum(near(o[k], p[k], rowtot(p)) for k in ks) < max(2, .5 * (len(ks) - 1)):      # 나머지가 다 같을 것까지는 없다(맨파워 2023 연간 — 미주 둘은 다시 나눴고 북유럽만 부호가 반대다)
                        continue
                    k, (d, n), v = neg[0], dn, o[neg[0]]
                    a, b = (f, dn, k) in firm, (pf, dn, k) in firm
                    if a and b:
                        continue
                    if a or b:
                        v = v if a else -v
                    elif n > 1 and any(abs(-v - a) < abs(v - a) for a in [a * n / (n - 1) for a in val[(shiftm(d, -3), n - 1, k)]][:1]):
                        v = -v
                    for q in [q for _f, q in old[dn]] + [o]:
                        if q.get(k) == -v:
                            q[k] = v
                    fixed.append((f, dn, k, v))
                old[dn].append((f, o))
        return fixed

    @staticmethod
    def unflip(byf, whole):
        """부호가 통째로 뒤집힌 서류를 바로잡는다(그리폰 2020년 봄·여름 · AMC 2021 — 손실을 양수로, 이익을 음수로 적었다). 같은 기간을 두 서류가 **크기는 같고
        부호만 반대**로 적었을 때, 회사 전체 이익에 가까운 쪽이 맞다. 못 가리면 둘 다 버린다."""
        prev, wrong, right = {}, defaultdict(set), defaultdict(set)
        for f in sorted(byf):
            for dn, o in byf[f].items():
                p = prev.get(dn)
                prev[dn] = (f, o)
                if not p:
                    continue
                ks = [k for k in set(o) & set(p[1]) if sig(o[k]) >= 2]
                neg = [k for k in ks if abs(o[k] + p[1][k]) <= .002 * abs(o[k])]
                if len(neg) < 2 or len(neg) < len(ks):
                    right[f].add(dn)
                    right[p[0]].add(dn)
                    continue
                s, best = sum(o.values()), None
                for w in (whole or {}).get(dn, []) if whole is not None else [sum(p[1].values())]:      # 새 서류를 이을 때는 바탕(먼저 온 쪽)이 맞다고 본다
                    a, b = abs(s - w), abs(-s - w)
                    if min(a, b) <= .7 * max(a, b):
                        best = f if a > b else p[0]
                        break
                for x in (f, p[0]) if best is None else (best,):
                    wrong[x].add((dn, best is None))
        for f, ds in wrong.items():
            for dn in [dn for dn, x in ds if x]:
                byf[f].pop(dn, None)
            flip = {dn for dn, x in ds if not x}
            if flip and not right[f]:
                flip = set(byf[f])                            # 견준 줄이 다 뒤집혔으면 그 서류 전체가 그렇다
            for dn in flip & set(byf[f]):
                byf[f][dn] = {k: -v for k, v in byf[f][dn].items()}

    def shift(self, e0, e1):
        """두 기준이 겹치는 기간에 얼마나 다른가 -> (값이 달라진 몫, 사업부가 갈린 몫)"""
        big = gone = 0
        for E in self.E.values():
            lo, hi = [e for e in E if e <= e0], [e for e in E if e0 < e <= e1]
            if lo and hi:
                x, y = E[max(lo)][2], E[max(hi)][2]
                big = max(big, sum(abs(x.get(k, 0) - y.get(k, 0)) for k in set(x) | set(y)) / max(rowtot(x), rowtot(y)))
                gone = max(gone, self.gone(x, y))
        return big, gone

    @staticmethod
    def gone(a, b):
        """두 줄에서 한쪽에만 있는 사업부의 몫"""
        return (sum(abs(a[k]) for k in set(a) - set(b)) / rowtot(a) + sum(abs(b[k]) for k in set(b) - set(a)) / rowtot(b)) if a and b else 0

    @staticmethod
    def differs(dn, a, b):
        """같은 기간을 두 서류가 다르게 적었나 -> 까닭 | None"""
        add, rem = set(b) - set(a), set(a) - set(b)
        tot, u = max(rowtot(a), rowtot(b)), max(unit(a.values()), unit(b.values()))
        if add and rem:
            return dn, "이름", sorted(rem), sorted(add)
        off = [(k, a[k], b[k]) for k in set(a) & set(b) if not near(a[k], b[k], tot, u)]
        if off:
            return dn, "값", off[:3], None
        if add or rem and sum(abs(b[k]) for k in add) + sum(abs(a[k]) for k in rem) > .02 * tot:
            return dn, "칸", sorted(rem), sorted(add)
        return None

    def year_only(self, clean, cur):
        """10-K 가 지난해 연간을 다시 썼는데 우리가 가진 9개월은 옛 기준 그대로면 10-K 부터 새 기준이다(허니웰 2025). 지난해 4분기를 옛 값·새 값으로
        각각 빼 보고, 달라진 폭이 9개월이 달라진 폭과 앞뒤가 안 맞으면 그렇다고 본다."""
        for (d, n), A2 in clean.items():
            olds = [(e, x) for e, x in self.E.get((d, 4), {}).items() if e < cur] if n == 4 else []
            d9, b2 = self.get(d, 1, 3, cur) if olds else (None, None)
            if not b2:
                continue
            e0, a = max(olds, key=lambda t: t[0])
            b = self.E.get((d9, 3), {}).get(e0)
            off = self.apart(a[2], b[2], A2, b2[2]) if b else None
            if off:
                return (d, n), "연간만 다시 씀", off, None
        return None

    @staticmethod
    def apart(A, B, A2, B2):
        """옛 연간 A·9개월 B 와 새 연간 A2·9개월 B2 로 뺀 두 4분기가 앞뒤가 안 맞는 사업부들. 9개월이 c 만큼 바뀌었으면 4분기는 c/3 쯤 바뀌어야 한다."""
        tot, out = rowtot(A2), []
        for k in set(A) & set(B) & set(B2) & set(A2):
            c, q, q2 = B2[k] - B[k], A[k] - B[k], A2[k] - B2[k]
            if abs(q2 - q - c / 3) > max(.6 * abs(c), .08 * abs(A[k]), .012 * tot):
                out.append((k, q, q2, c))
        return out[:3]

    def get(self, d, k, n, e):
        """d 에서 k 분기 앞, n 분기 누계, 시대 e 의 줄 -> (종료일, 줄)"""
        for x in backs(d, k) if k else (d,):
            r = self.E.get((x, n), {}).get(e)
            if r:
                return x, r
        return None, None

    @staticmethod
    def common(a, b):
        """누계 빼기에 쓸 사업부들 — 두 줄의 사업부가 같아야 한다. 한쪽에만 있는 것이 아주 작으면(2%) 그것만 뺀다."""
        A, B = set(a), set(b)
        if A == B:
            return sorted(A)
        ex = sum(abs(a[k]) for k in A - B) + sum(abs(b[k]) for k in B - A)
        return sorted(A & B) if len(A & B) >= 2 and ex <= .02 * max(rowtot(a), rowtot(b)) else None

    def cand(self, d, e):
        """시대 e 안에서 종료일 d 의 석 달치 -> (값, 근거[(번호, 종료일, 분기수, 부호)], 꼴, 믿음) | None. 꼴 d=그대로 · c=누계 빼기 · f4=연간 − 세 분기"""
        x = self.E.get((d, 1), {}).get(e)
        if x:
            return dict(x[2]), [(x[1], d, 1, 1)], "d", True
        for n in (2, 3):
            a = self.E.get((d, n), {}).get(e)
            dp, p = self.get(d, 1, n - 1, e)
            ks = self.common(a[2], p[2]) if a and p else None
            if ks:
                return {k: a[2][k] - p[2][k] for k in ks}, [(a[1], d, n, 1), (p[1], dp, n - 1, -1)], f"c{n}", True
        got = self.plan(d).get(e)
        if not got and d in self.yq and any(v[2] == e for v in self.ver.get((d, 4), ())):
            f, ad, o = self.yq[d]
            got = dict(o), [(ad, d, 1, 1)], "k", False        # 빼서 못 얻을 때만 10-K 의 석 달 줄 — 매출로 확인돼야 쓴다
        return got

    def nine(self, d, e=None, upto=None):
        """4분기 앞 아홉 달 -> (줄, 근거, 접수일) | None. e = 그 시대의 마지막 판, upto = 그날까지 나온 마지막 판. 아홉 달 줄이 없으면 세 분기를 더한다."""
        def pick(x, n):
            if e is not None:
                r = self.E.get((x, n), {}).get(e)
                return r and (r[0], r[1], r[2])
            r = [v for v in self.ver.get((x, n), ()) if v[0] <= upto]
            return r[-1][:2] + (r[-1][3],) if r else None
        for x in backs(d, 1):
            r = pick(x, 3)
            if r:
                return r[2], [(r[1], x, 3, -1)], r[0]
        rs = [next(((x, r) for x in backs(d, i) for r in [pick(x, 1)] if r), None) for i in (1, 2, 3)]
        if None in rs or len({frozenset(r[2]) for _x, r in rs}) > 1:
            return None
        return {k: sum(r[2][k] for _x, r in rs) for k in rs[0][1][2]}, [(r[1], x, 1, -1) for x, r in rs], max(r[0] for _x, r in rs)

    def in_order(self, d, e):
        """4분기 = 연간 − 아홉 달. 10-K 는 **같은 해에 낸 10-Q** 와 짝이라야 한다 — 이듬해 10-Q 가 아홉 달만 새 기준으로 다시 쓰면(메드트로닉 2025)
        옛 연간에서 새 아홉 달을 빼게 된다. 그래서 아홉 달을 적은 날 **뒤에 처음 나온** 연간을 짝으로 보고, 그 10-K 가 기준을 바꿨으면 옛 연간을 본다."""
        As, b = self.ver.get((d, 4)), self.nine(d, e)
        if not As or not b:
            return None
        B, src, fb = b
        a1 = next((a for a in As if a[0] >= fb and self.common(a[3], B)), None)      # 이듬해 10-K 가 사업부를 갈아엎었으면 짝이 아니다(골드만 2021)
        a0 = next((a for a in reversed(As) if a[0] < fb), None)
        b1 = self.nine(d, upto=a0[0]) if a0 else None
        pick, sure = None, True
        if a1 and a1[2] == e:
            pick = a1
        elif a1 and a1[2] > e:                                # 짝인 10-K 가 새 기준을 열었다 — 지난해 연간·아홉 달이 같은 폭으로 바뀌었으면 짝이 맞다
            off = self.apart(a0[3], b1[0], a1[3], B) if a0 and b1 else self.year_before(d, a1)
            if off == [] or off is None or a0 and a0[1] in self.opened and self.differs((d, 3), b1[0], B):
                pick, sure = a1, off == []
        if not pick and a0:
            if not b1:
                pick, sure = a0 if a0[2] == e else None, False
            elif not self.differs((d, 3), b1[0], B):
                pick, sure = a0 if a0[2] == e or self.fam[a0[2]] == self.fam[e] else None, True
            elif a0[1] in self.opened and a0[2] == e and not a1:      # 10-K 부터 바뀌고 이듬해 10-Q 도 바뀌었다 — 같은 바뀜인지 본다
                old = next((a for a in reversed(As) if a[2] < e and self.common(a[3], b1[0])), None)
                if old and len(set(old[3]) & set(B)) >= 2:                 # 다시 쓰기 전 연간이 있으면 두 4분기가 앞뒤가 맞아야 한다(하우멧 2025)
                    off = self.apart(old[3], b1[0], a0[3], B)
                    pick, sure = (None, True) if off else (a0, True)
                else:                                                      # 그 10-K 가 새로 세운 사업부가 10-Q 에도 똑같이 섰으면 한 기준이다(지뉴인파츠 2025). 아니면 매출로 확인돼야 쓴다
                    pick, sure = a0, bool(set(a0[3]) - set(b1[0])) and set(a0[3]) == set(B)
        ks = self.common(pick[3], B) if pick else None
        if not ks:
            return None
        return {k: pick[3][k] - B[k] for k in ks}, [(pick[1], d, 4, 1)] + src, "c4" if len(src) == 1 else "f4", sure

    def turns(self, d):
        """회계연도(끝 d)의 숫자가 **어느 서류에서 바뀌었나** -> ({접수일: 차례}, [[틈 후보들, {사업부: 바뀐 폭}, 그해 줄에서 봤나]], 살펴본 틈들).
        틈 i = i-1 째와 i 째 서류 사이. 같은 기간을 적은 두 판이 똑같으면 그 사이는 '안 바뀜', 다르면 그 가운데 어딘가에서 바뀐 것이다. 여러 줄을 겹쳐
        **가장 적은 걸음**으로 설명되는 자리를 찾는다. 폭은 아홉 달치로 맞춰 잰다."""
        fs = sorted({v[0] for L in self.ver.values() for v in L})
        at, y0, y1, y3 = {f: i for i, f in enumerate(fs)}, shiftm(d, -25), shiftm(d, -12), shiftm(d, 12)
        same, keep, moved = (set(), set()), defaultdict(set), ([], [])      # 0 그해 줄 · 1 앞뒤 해 줄(그해 줄로 못 가를 때만 본다)
        for (x, m), L in self.ver.items():
            if not y0 < x <= y3:
                continue
            lv, L = 0 if y1 < x <= d else 1, sorted(L, key=lambda v: v[0])
            for a, b in zip(L, L[1:]):
                ks = [k for k in a[3] if k in b[3]]
                if len(ks) < 2 or a[0] == b[0]:
                    continue
                gap, u = set(range(at[a[0]] + 1, at[b[0]] + 1)), max(unit([a[3][k] for k in ks]), unit([b[3][k] for k in ks]))
                off = {k: b[3][k] - a[3][k] for k in ks}
                ch, eq = {k: v for k, v in off.items() if abs(v) > 1.01 * u}, {k for k, v in off.items() if abs(v) <= .51 * u and a[3][k]}
                if ch:
                    moved[lv].append((gap, {k: v * {1: 3, 2: 1.5, 4: .75}.get(m, 1) for k, v in ch.items()}, m))
                    for k in eq if not lv and m >= 3 else ():
                        keep[k] |= gap
                elif eq and all(k in eq for k in ks if a[3][k]):
                    same[lv].update(gap)
        main = lambda ch: {k for k, v in ch.items() if abs(v) >= .25 * sum(map(abs, ch.values()))}      # noqa: E731 — 끝자리만 움직인 사업부로는 가르지 않는다(아이큐비아 2018)
        out = []
        for gap, ch, m in sorted(moved[0], key=lambda x: (x[2] < 3, len(x[0] - same[0]))):
            left = gap - same[0]
            if not left:
                if m < 3:
                    continue                                  # 분기끼리만 옮긴 것 — 연간·아홉 달은 그대로다
                left = set(gap)
            for k in main(ch):
                left = left - keep[k] or left
            g = next((g for g in out if g[0] & left and set(g[1]) & set(ch)), None)
            if g:                                             # 자리도 사업부도 겹치면 한 번의 바뀜이다
                g[0] &= left
            elif m >= 3:                                      # 아홉 달이 바뀐 만큼 연간도 바뀌었으면 자리가 안 겹쳐 보여도 한 번이다(포티브 2024 — 1분기 줄은 안 움직였다)
                g = next((g for g in out if g[3] & gap and all(abs(g[1].get(k, 0) - ch.get(k, 0)) <= .45 * max(abs(g[1].get(k, 0)), abs(ch.get(k, 0)))
                                                               for k in main(g[1]) | main(ch))), None)
                if g:
                    g[0] = g[3] & gap - same[0] or g[3] & gap
            if g:
                g[3] &= gap
                for k, v in ch.items():
                    g[1][k] = max(g[1].get(k, 0), v, key=abs)
            else:
                out.append([left, dict(ch), True, set(gap)])
        near_ = {min(z): ch for gap, ch, _m in moved[1] for z in [gap - same[0] - same[1]] if len(z) == 1 and not any(gap & g[0] - z for g in out)}
        for g in out:
            for z in (g[0] - same[1], g[0] & set(near_), g[0] & {i for h in out if h is not g and len(h[0]) == 1 for i in h[0]}):
                if len(g[0]) > 1 and z:
                    g[0] = z
        out += [[{i}, ch, False] for i, ch in near_.items() if not any(i in g[0] for g in out)]      # 그해 줄에서는 안 보이지만 앞해 연간을 고쳐 쓴 10-K
        return at, out, same[0].union(same[1], *(x[0] for L in moved for x in L))

    def mates(self, d):
        """4분기(끝 d)를 뺄 수 있는 (연간, 아홉 달) 짝들 -> ({시대: (어긋날 폭, 연간 판, 아홉 달 판, 아홉 달 끝)}, {(연간 번호, 아홉 달 번호): 폭}).
        두 서류 사이에서 숫자가 바뀐 만큼 4분기가 어긋난다 — 폭은 그 만큼 ÷ 4분기 값(자리를 못 가른 바뀜은 그 사이에 있을 몫만큼)."""
        if d not in self._mate:
            x9 = next((x for x in backs(d, 1) if self.ver.get((x, 3))), None)
            As, Bs, best, all_ = self.ver.get((d, 4), ()), self.ver.get((x9, 3), ()), {}, {}
            at, turn, seen = self.turns(d) if As and Bs else ({}, (), ())
            for a in As:
                for b in Bs:
                    ks = self.common(a[3], b[3])
                    gap = set(range(min(at[a[0]], at[b[0]]) + 1, max(at[a[0]], at[b[0]]) + 1))
                    if not ks or gap - seen:                  # 견줄 줄이 하나도 없는 틈을 건너는 짝은 모르는 짝이다
                        continue
                    q = {k: a[3][k] - b[3][k] for k in ks}
                    tot, off = rowtot(q), Counter()
                    for g in turn:
                        for k, v in g[1].items() if g[0] & gap else ():
                            off[k] += abs(v) * len(g[0] & gap) / len(g[0])
                    r, e = max((off[k] / max(abs(q[k]), .1 * tot) for k in ks), default=0), max(a[2], b[2])
                    all_[(a[1], b[1])] = r
                    if e not in best or (-round(r, 3), a[0], b[0]) > (-round(best[e][0], 3), best[e][1][0], best[e][2][0]):
                        best[e] = (r, a, b, x9)
            self._mate[d] = best, all_
        return self._mate[d]

    def plan(self, d):
        """4분기(끝 d)를 어느 짝으로 뺄까 -> {시대: cand() 모양}. 숫자가 안 바뀐 짝이 있으면 그것만 쓴다(지금 기준보다 새 기준에만 있으면 거기로 올라간다).
        없으면 낸 차례로 고른 짝(in_order)을 쓰되, 그것이 바뀐 자리를 넘고 훨씬 덜 어긋나는 짝이 따로 있으면 그쪽을 쓴다."""
        if d not in self._plan:
            best, all_ = self.mates(d)
            ok = lambda e: e <= self.top or self.fam[e] == self.fam[self.top]      # noqa: E731
            take = lambda p, sure: ({k: p[1][3][k] - p[2][3][k] for k in self.common(p[1][3], p[2][3])}, [(p[1][1], d, 4, 1), (p[2][1], p[3], 3, -1)], "c4", sure)      # noqa: E731
            out = {}
            for lim in (.005, .02):
                fit = {e: p for e, p in best.items() if p[0] <= lim}
                out = out or {e: take(p, True) for e, p in fit.items() if ok(e)} or ({min(fit): take(fit[min(fit)], True)} if fit else {})
            if not out:
                e, got = next(((e, c) for e in range(self.maxe, -1, -1) if ok(e) for c in [self.in_order(d, e)] if c), (0, None))
                r = all_.get((got[1][0][0], got[1][1][0]), 0) if got and got[2] == "c4" else 0
                e2, p = min(((e, p) for e, p in best.items() if ok(e)), key=lambda x: (x[1][0], -x[0]), default=(0, None))
                if got and p and p[0] < .5 * r and set(got[0]) <= set(p[1][3]):
                    out = {e2: take(p, p[0] <= .1)}
                elif got:
                    out = {e: got[:3] + (got[3] and r <= .1,)}
            self._plan[d] = out
        return self._plan[d]

    def year_before(self, d, a1):
        """그 10-K 가 그해 10-Q 들과 같은 기준인가를 한 해 전 숫자로 본다 -> 어긋난 사업부들 | [] | None(볼 것이 없음)"""
        for p in backs(d, 4):
            A2 = next((a for a in self.ver.get((p, 4), ()) if a[1] == a1[1]), None)
            A = next((a for a in reversed(self.ver.get((p, 4), ())) if a[0] < a1[0]), None)
            B2 = self.nine(p, upto=a1[0])
            B = self.nine(p, upto=A[0]) if A else None
            if A2 and B2 and B:
                return self.apart(A[3], B[0], A2[3], B2[0])
        return None

    def walk(self):
        """가장 새 기준에서 시작해 뒤로 간다. 그 기준에 값이 없는 옛 분기부터 한 기준씩 내려가고 다시 올라오지 않는다 — 두 기준이 번갈아 섞이지 않게
        (한 식구끼리는 다시 올라와도 된다)."""
        out, self.top = {}, self.maxe
        for d in sorted({d for d, _n in self.E}, reverse=True):
            for e in range(self.maxe, -1, -1):
                c = self.cand(d, e) if e <= self.top or self.fam[e] == self.fam[self.top] or e in self.plan(d) else None
                if c:
                    out[d] = dict(v=c[0], src=c[1], how=c[2], e=e, sure=c[3])
                    self.top = e
                    break
        ds = sorted(out)
        for p, a, b in zip(ds, ds[1:], ds[2:]):               # 석 달 간격인 두 분기 사이에 낀 줄(디볼드 2023 — 회생 앞뒤로 나눈 한 달 반짜리)은 버린다
            if shiftm(p, 3) >= b:
                out.pop(a, None)
        self.oneyear(out)
        return out

    def oneyear(self, out):
        """한 해 안에서 기준이 갈린 곳을 잇는다. 고른 1~3분기의 합이 아홉 달(4분기를 뺄 때 쓴 것, 4분기가 아직 없으면 3분기와 같은 서류의 것)과 다르면 합이 딱 맞는
        다른 판으로 바꾼다 — 웨이스트매니지먼트 2020(이듬해 10-Q 가 2·3분기만 새 권역으로 고쳤다) · 머크 2020(오가논을 떼기 전 1분기) · 허니웰 2023(이익 뜻을 2분기에 바꿨다).
        다시 쓴 1분기는 어느 서류에도 따로 안 나오므로 **같은 서류의 여섯 달 − 2분기**로 푼다. 고른 분기가 둘 넘게 이듬해와 이어지는 새 기준이면(코그니전트 2025)
        그대로 두고, 맞는 판도 없으면 그 4분기 앞뒤에 점선을 긋는다."""
        from itertools import product
        self.split = set()
        date = {v[1]: v[0] for L in self.ver.values() for v in L}
        half = lambda x, ad: next((v[3] for v in self.ver.get((x, 2), ()) if v[1] == ad), None)      # noqa: E731
        for x9 in sorted({x for x, n in self.ver if n == 3 and x in out} | {x for x, n in self.ver if n == 2 and x in out and not any(y in out for y in backs(x, -1))}):
            m = 3 if any(v for v in self.ver.get((x9, 3), ())) else 2
            d = next((y for y in backs(x9, -1) if y in out and out[y]["how"] == "c4" and out[y]["src"][1][1] == x9), None) if m == 3 else None
            bd = out[d]["src"][1][0] if d else out[x9]["src"][0][0]
            B = next((v[3] for v in self.ver.get((x9, m), ()) if v[1] == bd), None)
            q = [x9 if not i else next((y for y in backs(x9, i) if y in out), None) for i in range(m - 1, -1, -1)]
            if not B or None in q:
                continue
            ks, T = [k for k in B if not d or k in out[d]["v"]], rowtot(B)
            tol, now = max(3.03 * unit(B.values()), .003 * T), [out[y]["v"] for y in q]
            off = lambda c: max((abs(sum(p.get(k, 0) for p in c) - B[k]) for k in ks), default=0)      # noqa: E731
            if off(now) <= tol:
                continue
            L = [[(0, "", v, None)] + [(1, r[0], r[3], [(r[1], y, 1, 1)]) for r in self.ver.get((y, 1), ()) if r[3] != v] for y, v in zip(q, now)]
            for r in self.ver.get((q[1], 1), ()):
                a = half(q[1], r[1])
                c = a and self.common(a, r[3])
                if c:
                    L[0].append((1, r[0], {k: a[k] - r[3][k] for k in c}, [(r[1], q[1], 2, 1), (r[1], q[1], 1, -1)]))

            def whole(c):
                """바꾸면서 큰 사업부를 잃지 않나 — 없어진 사업부가 뒤에 다시 나오면 그 서류의 표가 모자란 것이다(짐머 2022 — 미주가 빠졌다). 안 나오면 접은 것이다(킴벌리 2024).
                반 넘게 뭉뚱그린 판(풀티 2022 — 지역 일곱이 주택 한 줄로)도 잃은 것이다."""
                return not any(2 * len(p[2]) <= len(a) for a, p in zip(now, c)) and not any(set(p[2]) < set(a) and sum(abs(a[k]) for k in set(a) - set(p[2])) > .005 * rowtot(a)
                               and any(k in out[z]["v"] for z in out if z > x9 for k in set(a) - set(p[2])) for a, p in zip(now, c))

            fit = [c for c in product(*L) if all(set(ks) <= set(p[2]) for p in c) and off([p[2] for p in c]) <= tol and whole(c)]
            best = max((c for c in fit if not any(p[0] and y in self.keep for y, p in zip(q, c))), key=lambda c: (-sum(p[0] for p in c), [p[1] for p in c]), default=None)
            new = d and [y for y in q if date.get(out[y]["src"][0][0], "") > date.get(out[d]["src"][0][0], "")
                         and any(set(out[z]["v"]) == set(out[y]["v"]) for z in backs(y, -4) if z in out)]
            # 새 기준인 분기가 하나뿐이면(린데 2025년 3분기 미주 1,199 → 1,124) 나머지 세 분기가 선 옛 기준으로. 셋 다 새 기준이면(케이비알 2025) 그대로 둔다
            if best and (not new or sum(p[0] for p in best) < 2 and len([y for y in new if not any(
                    r[0] <= date.get(out[d]["src"][0][0], "") and all(abs(r[3].get(k, 0) - z) <= .002 * abs(z) for k, z in out[y]["v"].items()) for r in self.ver.get((y, 1), ()))]) < 2):
                for y, p in zip(q, best):
                    if p[0]:
                        out[y] = dict(out[y], v=dict(p[2]), src=p[3], how="d" if len(p[3]) == 1 else "c2", e=out[d or x9]["e"], was=1)
            elif d and off(now) > .05 * T:
                f3 = out[x9]["src"][0][0]
                r3 = next((v[3] for v in self.ver[(x9, 3)] if v[1] == f3), None)
                if not r3 or off([r3]) > tol:                 # 3분기까지는 옛 기준, 4분기부터 새 기준(또는 그 반대) — 3분기가 이듬해 서류의 새 기준이면 4분기 혼자 다르다
                    self.split |= {d} | set([y for y in sorted(out) if y > d][:1] if date.get(f3, "") > date.get(out[d]["src"][0][0], "") else [])

    def marks(self, w):
        """점선을 그을 자리(그 기준의 첫 분기). 사업부가 바뀌었거나 겹친 기간 값이 5% 넘게 달라진 때만 — 잔손질까지 그으면 점선투성이가 된다."""
        out, ds = [], sorted(w)
        for a, b in zip(ds, ds[1:]):
            e0, e1 = w[a]["e"], w[b]["e"]
            if b in self.split:
                out.append((b, "사업부 기준 바뀜"))
                continue
            if self.fam[e0] == self.fam[e1]:
                continue
            if self.gone(w[a]["v"], w[b]["v"]) > .03 or self.shift(min(e0, e1), max(e0, e1))[0] >= .05:
                out.append((b, "사업부 기준 바뀜"))
        return out


def drop_total(rows):
    """한 서류의 모든 줄에서 나머지 사업부의 합과 똑같은 칸은 합계다 — 이름이 '기타' 라도(콘투어 2019 연간)."""
    for k in {k for o in rows.values() for k in o}:
        L = [o for o in rows.values() if k in o]
        if len(L) >= 2 and all(len(o) >= 3 and sig(o[k]) >= 3 and abs(sum(o.values()) - 2 * o[k]) <= 2.02 * unit(o.values()) for o in L):
            for o in L:
                del o[k]


def merge_rows(R0, R, names, only=None):
    """앞 변형의 줄에 뒤 변형을 더한다. 같은 서류·같은 기간이면 사업부를 합치고 값이 다르면 앞 변형이 이긴다. only = 더해도 되는 사업부 열쇠.
    그 서류의 앞 변형에 그 기간이 아예 없으면 뒤 변형의 줄을 쓴다 — 리바이스는 2026년 서류에서 올해 줄에만 '부문 합 쪽' 표시를 달아 올해가 통째로 빠졌다.
    사업부 수가 그 서류의 다른 줄만큼은 돼야 한다(이튼 2020년 봄은 바뀐 네 사업부의 2018년만 따로 적었다 — 그것을 쓰면 차량 사업이 사라진다)."""
    O, most = defaultdict(dict), defaultdict(int)
    for dn, L in R0.items():
        for r in L:
            O[dn][r[1]] = r[:3] + (dict(r[3]), r[4])
            most[r[1]] = max(most[r[1]], len({names.key(m) for m in r[3] if not bad(m)}))
    for dn, L in R.items():
        for filed, ad, form, mv, tg in L:
            c = O[dn].get(ad)
            if c is None:
                new = {m: v for m, v in mv.items() if only is None or not bad(m) and names.key(m) in only}
                if only is None or len({names.key(m) for m in new}) >= max(2, most[ad]):
                    O[dn][ad] = (filed, ad, form, new, tg)
                continue
            have = {names.key(m) for m in c[3]}
            for m, v in mv.items():
                if not bad(m) and names.key(m) not in have and (only is None or names.key(m) in only):
                    c[3].setdefault(m, v)
    return {dn: list(x.values()) for dn, x in O.items() if x}


# ── 바탕 ────────────────────────────────────────────────────────────
# stocks[티커] = {n 이름들, k 이름마다 원이름 열쇠들, b 이익의 뜻, t 이익 변형 [태그, 표시]들(앞이 주로 쓰는 것), r 매출 변형 [태그, 표시, 다른 축]들,
#               s 소계·본사라 뺀 원이름 열쇠들(새 서류에서도 뺀다), h [[소계, 자식…]…] 자식이 둘 이상 같이 선 줄에서만 빼는 소계, y {10-K 에서만 쓰는 이름 열쇠: 10-Q 이름 열쇠}, c 통화(USD 면 없음), u 값의 단위(원 = 값 × u), q [[종료일, 매출…, 이익…]…], m 기준이 바뀐 분기의 종료일들}
_BASE = None


def base():
    global _BASE
    if _BASE is None:
        try:
            _BASE = json.loads(BASE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _BASE = {"stocks": {}, "cut": "9999-12-31"}
    return _BASE


def run(rec, d, n, at):
    """바탕에서 d 로 끝나는 n 분기의 합 {사업부 자리: 값} | None. at = 1 매출, 1 + 사업부 수 = 이익. 기준이 바뀐 분기를 넘어서는 더하지 않는다."""
    q, part = rec.setdefault("_q", {r[0]: r for r in rec["q"]}), []
    while d in q:
        part.append(q[d])
        if len(part) == n:
            return {i: sum(p[at + i] for p in part) * rec["u"] for i in range(len(rec["n"])) if all(p[at + i] is not None for p in part)}
        d = None if d in (rec.get("m") or []) else next((x for x in backs(d, 1) if x in q), None)
    return None


# ── 새 서류 한 장 -> 꼬리 한 칸 ─────────────────────────────────────
def pack(rec, acc, filed, rows, form=""):
    """scrape_seg_edgar 가 읽은 줄들 [(통화, 축 글자열, "op", 종료일, 분기수, 태그, 값)] 에서 **바탕이 쓰는 이익 태그만** 골라 작게 담는다.
    -> {a 번호, d 접수일, m 사업부 원이름들, o {"종료일/분기수": 이익들}, r {…: 매출들}, s 다 더하면 회사 합계와 맞은 이익 줄들} | None(그 태그가 이 서류에 없음)"""
    if form.split("/")[0].endswith("T"):
        return None                                            # 결산월을 옮길 때 내는 전환 보고서(10-KT · 10-QT) — 두 달 · 넉 달 · 다섯 달짜리라 분기가 아니다(퍼거슨 2025년 11~12월)
    cur, u, ten = rec.get("c", "USD"), rec["u"], form.startswith("10-K") and rec.get("y") or {}
    want = {t for t, _c in rec["t"]}
    if ten:                                                    # 10-K 에서만 딴 이름표를 다는 회사(로퍼 · 에퀴팩스 · 자일럼) — 10-Q 이름으로 바꿔 읽어야 4분기가 나온다
        key = lambda m: nkey(m[0].split(":")[-1])      # noqa: E731
        both = {(r[3:6], key(m)) for r in rows for m in re.finditer(r"(?<==)[^;=]+", r[1])}      # 같은 줄에 10-Q 이름이 따로 있으면 그대로 둔다
        rows = [r[:1] + (re.sub(r"(?<==)[^;=]+", lambda m: m[0] if (r[3:6], ten.get(key(m))) in both else ten.get(key(m), m[0]), r[1]),) + r[2:] for r in rows]
    rows = [(t, int(d), n, c, dim, v, "") for c, dim, _x, d, n, t, v in rows]
    by = aside(rows)                                           # 조정 축 판단은 안 쓰는 이익 태그까지 다 보고 한다
    F = [(acc, form, None, None, None, filed, None, [r for r in rows if (r[0] in want or is_rev(r[0]))
                                                     and (bool(kind(r[0])) in by or not r[4] or (seg_of(r[4]) or ("", ""))[1][:1] != "?")])]
    T, _w = rows_of(F, cur)
    cnt = len(rec["n"])
    # 하위 부문으로 푸는 것은 바탕이 요즘도 하위 부문을 그리는 때만(풀티 — 2022년까지만 지역별로 그렸다)
    V = one_axis(T, _w, {k for i, ks in enumerate(rec["k"]) if any(r[1 + cnt + i] is not None for r in rec["q"][-4:]) for k in ks})
    N = Names({("이익",) + v: R for v, R in V.items()}, same=rec["k"])
    slot = {N.f(k): i for i, ks in enumerate(rec["k"]) for k in ks}
    sure, op = resign(V, sums(F, cur), T)[0], {}
    for t, cons in rec["t"]:
        if (t, cons) in V:
            op = merge_rows(op, V[(t, cons)], N, set(slot) if op else None)
    odd_out(op, T, N, rec, slot)
    have = {N.key(m) for L in op.values() for m in L[0][3] if not bad(m)}
    if len(have) < 1:
        return None
    # 매출은 태그를 갈아타는 회사가 많다(코스트코 2026년 여름). 바탕의 지난해 같은 기간 매출과 맞는 변형을 고르고, 견줄 것이 없으면 쓰던 변형.
    # 지난해 칸이 거의 다 다른 변형은 잣대가 다른 줄(부문 사이 매출까지 든 줄 등)이다 — 이익의 지난해 칸은 바탕과 같으면(= 회사가 부문을 새로 나눈 것이 아니면) 비워 둔다. 이익률이 한 분기만 튄다
    known, fits = [tuple(r) for r in rec["r"]], []
    same_ = [abs(v - b) <= .005 * abs(b) + u for dn, L in op.items() for was in [run(rec, dn[0], dn[1], 1 + cnt) or {}] for m, v in L[0][3].items()
             for b in [was.get(slot.get(N.key(m)))] if b]
    calm = len(same_) > 1 and sum(same_) >= .7 * len(same_)
    for var in known + sorted((v for v in T if is_rev(v[0]) and not v[2] and v not in known), key=str):
        R, eq, ne = {}, 0, 0
        for dn, L in T.get(var, {}).items():
            o = defaultdict(list)
            for _f, _a, _s, om, mv in L:
                if not (var[2] and (NOT_SEG.search(om) or TOTALISH.match(om))):
                    for m, v in mv.items():
                        if not bad(m) and N.key(m) in have:
                            o[m].append(v)
            o = {m: addup(x) for m, x in o.items()}
            if o:
                R[dn] = [(filed, acc, "", dict(o), var[0])]
                was = run(rec, dn[0], dn[1], 1) or {}
                for m, v in o.items():
                    b = was.get(slot.get(N.key(m)))
                    if b:
                        good = abs(v - b) <= .005 * abs(b)
                        eq, ne = eq + good, ne + (not good)
        if R and (var in known or eq > ne or not fits and var[0] in ss.REV_TAGS) and not (calm and ne > 1 and ne > eq):
            fits.append((ne / (eq + ne) if eq > ne else 1 if not ne else 2, known.index(var) if var in known else 9, len(fits), R))
    rv = {}
    for _a, _b, _c, R in sorted(fits, key=lambda x: x[:3]):
        rv = merge_rows(rv, R, N)
    for R, at in ((op, 1 + cnt), (rv, 1)):                     # 석 달 = 누계인 서류는 바탕의 앞 누계를 옆에 놓고 가린다(여섯 달치는 아래에서 버리므로 여기서)
        X = {dn: list(L) for dn, L in R.items()}
        for d, n in [x for x in R if x[1] in (2, 3) and (x[0], 1) in R]:
            was = run(rec, shiftm(d, -3), n - 1, at) or {}
            X.setdefault((shiftm(d, -3), n - 1), []).append(("", "", "", {m: was[slot[N.key(m)]] for m in R[(d, n)][0][3] if was.get(slot.get(N.key(m)))}, ""))
        for _a, d, n in copied(X):
            R.pop((d, n), None)
    ms = sorted({m for R in (op, rv) for L in R.values() for m in L[0][3] if not bad(m)})
    year = sorted((d for d, n in op if n == 4), reverse=True)[:2]
    num = lambda v: None if v is None else int(v / u) if v % u == 0 else round(v / u, 6)      # noqa: E731
    keep = lambda R: {f"{d}/{n}": [num(R[(d, n)][0][3].get(m)) for m in ms] for d, n in sorted(R)       # noqa: E731
                      if n in (1, 3) or n == 4 and d in year or (d, 1) not in R}      # 아홉 달치는 4분기를 뺄 때 쓴다
    out = {"a": acc, "d": filed, "m": ms, "o": keep(op), "r": keep(rv)}
    ok = [x for x in out["o"] for dn in [tuple(map(int, x.split("/")))] if all((acc, dn, m) in sure for m in op[dn][0][3])]
    return out | ({"s": ok} if ok else {})


def crossed(r, v, near_):
    """한 사업부의 매출과 이익을 맞바꿔 적은 칸인가(지오그룹 2023). 바꿔야 **둘 다** 이웃 분기들 near_ [(매출, 이익)] 과 비슷해질 때만 — 외부 매출이 아주 작아
    이익이 매출보다 큰 사업부(그린플레인스 파트너십 · 포치 보험)는 그대로 둔다."""
    mid = lambda L: sorted(L)[len(L) // 2]      # noqa: E731
    R, V = mid([a for a, _b in near_]), mid([b for _a, b in near_])
    return v > 1.05 * r > 0 and R > 0 and .7 < v / R < 1.4 and r / R < .5 and abs(r - V) <= .5 * abs(V) and abs(v - V) >= 1.5 * abs(V)


def odd_out(op, T, N, rec, slot):
    """새 서류의 이익 줄에서 뺄 칸 — 바탕이 모르는 이름인데 아는 사업부 둘~넷의 합과 줄마다 똑같은 것(토르 2026년 가을 「RV 합계」), 바탕에서는
    매출과 이익이 달랐는데 그 사업부 매출을 그대로 적은 것(포치 2026년 가을)."""
    from itertools import combinations
    cnt, rows = len(rec["n"]), [L[0][3] for L in op.values()]
    for m in sorted({m for o in rows for m in o if not bad(m) and N.key(m) not in slot}):
        on = [o for o in rows if sig(o.get(m) or 0) >= 3]
        kid = sorted({x for o in on for x in o if x != m and N.key(x) in slot})
        if len(on) >= 2 and any(all(all(x in o for x in c) and abs(sum(o[x] for x in c) - o[m]) <= 2 * unit(o.values()) for o in on)
                                for n in (2, 3, 4) for c in combinations(kid[:12], n)):
            for o in rows:
                o.pop(m, None)
    sale = defaultdict(set)
    for (tg, _c, oa), X in T.items():
        for dn, L in X.items() if is_rev(tg) and not oa else ():
            for r in L:
                for m, v in r[4].items():
                    sale[(dn, N.key(m))].add(v)
    for dn, L in op.items():
        for m, v in list(L[0][3].items()):
            i = slot.get(N.key(m))
            if i is not None and sig(v) >= 3 and v in sale[(dn, N.key(m))] and not any(r[1 + i] and r[1 + i] == r[1 + cnt + i] for r in rec["q"]):
                L[0][3].pop(m)


# ── 바탕 + 꼬리 ─────────────────────────────────────────────────────
def same_year(rec, cells, d):
    """그 10-K 의 **지난해** 연간이 바탕의 지난해 네 분기 합과 같은가 — 다르거나(코그니전트 2025) 견줄 것이 없으면(이콜랩 2025) 10-K 가 기준을 바꿨을 수 있어
    올해 아홉 달과 짝이라고 믿지 않는다. 12/24 되짚기 시험: 같다고 한 100곳은 1% 안, 그 밖의 16곳은 2곳이 10% 넘게 틀렸다."""
    c = next((c for c in reversed(cells) if f"{d}/4" in c["o"]), None)
    if not c or any(r[0] == d for r in rec["q"]):              # 바탕이 비워 둔 옛 4분기도 똑같이 따진다 — 미심쩍어 비운 칸을 나중 10-K 가 도로 채우지 않게
        return True
    p = max((int(k[:8]) for k in c["o"] if k.endswith("/4") and int(k[:8]) < d - 9000), default=0)
    was = p and run(rec, p, 4, 1 + len(rec["n"]))
    slot = {k: i for i, ks in enumerate(rec["k"]) for k in ks}
    z = [(v * rec["u"], was[slot[nkey(m)]]) for m, v in zip(c["m"], c["o"].get(f"{p}/4") or ()) if was and v is not None and slot.get(nkey(m)) in was]
    return bool(z) and all(abs(a - b) <= .012 * sum(abs(y) for _x, y in z) for a, b in z)


def uncross(rec, cells):
    """새 서류가 두 사업부의 이름표를 **서로 바꿔 단** 줄을 되돌린다 — 표는 맞는데 XBRL 이름만 뒤바뀐 서류가 해마다 몇 장 나온다(카터스 2018~19 · 코그니전트 2025 ·
    모닝스타 2025~26 · 코닥 2026년 가을). ① 이미 아는 분기를 다시 적은 줄이 두 사업부만 딱 맞바뀌었거나 ② 앞 누계 + 석 달 = 누계 가 바꿔야만 맞으면 되돌리고,
    ③ 그렇게 걸린 두 사업부는 그 서류의 견줄 것이 없는 줄에서도 지난해·앞 분기와 뚜렷이 가까운 쪽으로 둔다. 못 가리면 이익은 그 줄을, 매출은 두 칸을 비운다."""
    u, cnt, slot = rec["u"], len(rec["n"]), {k: i for i, ks in enumerate(rec["k"]) for k in ks}
    seen, out = {"n": rec["n"], "u": u, "m": rec.get("m"), "q": list(rec["q"])}, []
    eq = lambda a, b: abs(a - b) <= max(.01 * max(abs(a), abs(b)), 2 * u)      # noqa: E731
    far = lambda a, b, t: sum(abs(a[i] - b[i]) for i in t)      # noqa: E731
    turn = lambda o, t: o | {t[0]: o[t[1]], t[1]: o[t[0]]}      # noqa: E731
    has = lambda o, t: all(o.get(i) is not None for i in t)      # noqa: E731

    def before(d, k, n, s):                                    # d 에서 k 분기 앞에 끝나는 n 분기의 합
        return next((x for x in (run(seen, y, n, s) for y in backs(d, k)) if x), None) or {}

    def lean(o, t, refs, s):                                   # 바꾼 쪽이 가까우면 True, 그대로면 False, 모르면 None. 매출은 둘 사이의 몫으로 — 함께 크면 크기로는 못 가린다
        part = (lambda x: {t[0]: x[t[0]] / ((x[t[0]] + x[t[1]]) or 1), t[1]: 0}) if s == 1 else dict
        a, b = (sum(far(part(x), part(p), t) for p in refs if has(p, t)) for x in (o, turn(o, t)))
        return True if b < .5 * a else False if a < .5 * b else None

    for c in cells:
        at, c, new, pairs = {}, dict(c), {}, set()             # pairs 이 서류가 이름표를 바꿔 단 두 사업부들
        for x, m in enumerate(c["m"]):
            if nkey(m) in slot:
                at.setdefault(slot[nkey(m)], x)
        for box, s in (("o", 1 + cnt), ("r", 1)):
            rows = {tuple(map(int, k.split("/"))): {i: v[x] * u for i, x in at.items() if v[x] is not None} for k, v in c[box].items()}
            was, raw, drop = {dn: run(seen, *dn, s) or {} for dn in rows}, dict(rows), set()
            sure = {dn for dn in rows if was[dn]}
            for dn, o in raw.items():
                t = tuple(i for i in o if i in was[dn] and not eq(o[i], was[dn][i]))
                if len(t) == 2 and all(eq(turn(o, t)[i], was[dn][i]) for i in t):
                    L = [r for r in seen["q"][-9:] if r[0] != dn[0] and all(r[s + i] is not None for i in t)]      # 아는 쪽이 뒤바뀐 것일 수도 있다 — 평소 크기와 견준다
                    mid = {i: sorted(r[s + i] for r in L)[len(L) // 2] * u * dn[1] for i in t} if L else was[dn]
                    if far(o, mid, t) > .5 * far(was[dn], mid, t):
                        rows[dn] = turn(o, t)
                        pairs.add(t)
            for d, n in [dn for dn in raw if dn[1] in (2, 3) and (dn[0], 1) in raw and not was[(dn[0], 1)]]:
                q, y, p = raw[(d, 1)], raw[(d, n)], before(d, 1, n - 1, s)
                t = tuple(i for i in q if i in y and i in p and not eq(q[i] + p[i], y[i]))
                for t in [t] if len(t) == 2 else () if t else sorted(pairs):
                    fit = [(a, b) for a in (q, turn(q, t)) for b in (y, turn(y, t)) if all(eq(a[i] + p[i], b[i]) for i in t)] if has(q, t) and has(y, t) and has(p, t) else ()
                    if len(fit) == 1:
                        rows[(d, 1)], rows[(d, n)] = fit[0]
                        sure |= {(d, 1), (d, n)}
                        if fit[0] != (q, y):
                            pairs.add(t)
            for dn in rows:
                for t in sorted(pairs) if dn not in sure else ():
                    if has(rows[dn], t):
                        z = lean(rows[dn], t, [before(dn[0], 4, dn[1], s)] + [before(dn[0], 1, 1, s)] * (dn[1] == 1), s)
                        if z:
                            rows[dn] = turn(rows[dn], t)
                        elif z is None and s == 1:
                            rows[dn] = rows[dn] | {i: None for i in t}
                        elif z is None:
                            drop.add(dn)
            for dn in [dn for dn in rows if rows[dn] is not raw[dn]]:
                v = list(c[box]["%d/%d" % dn])
                for i, x in rows[dn].items():
                    if x != raw[dn][i]:
                        v[at[i]] = None if x is None else next(c[box]["%d/%d" % dn][at[k]] for k in raw[dn] if raw[dn][k] == x)
                c[box] = c[box] | {"%d/%d" % dn: v}
            c[box] = {k: v for k, v in c[box].items() if tuple(map(int, k.split("/"))) not in drop}
            for (d, n), o in rows.items():
                if n == 1 and (d, n) not in drop and d > rec["q"][-1][0]:
                    new.setdefault(d, [d] + [None] * 2 * cnt)[s:s + cnt] = [None if o.get(i) is None else o[i] / u for i in range(cnt)]
        seen = dict(seen, q=sorted([r for r in seen["q"] if r[0] not in new] + list(new.values()), key=lambda r: r[0]))
        seen.pop("_q", None)
        out.append(c)
    return out


def attach(rec, cells):
    """바탕을 '맨 먼저 나온 서류 한 장' 으로 치고 새 서류들과 같은 셈(Table)에 넣는다 — 이름 바꿈·다시 쓴 지난해 분기·4분기 빼기를
    바탕 만들 때와 한 벌로 한다. 바탕 분기를 둘~넷 이은 합도 누계 줄로 넣어 10-K 의 연간(지난해 칸)과 기준이 같은지 견줄 수 있게 한다."""
    u, ks, cnt, ms = rec["u"], rec["k"], len(rec["n"]), sorted(rec.get("m") or [])
    cells = uncross(rec, cells)
    OP, RV = defaultdict(list), defaultdict(list)
    for r in rec["q"]:
        part = f"바탕{sum(m <= r[0] for m in ms):02d}"        # 바탕 안의 점선마다 한 장으로 친다 — 점선 앞뒤 분기를 한 기준으로 섞지 않게
        for n in (1, 2, 3, 4):
            for R, at in ((RV, 1), (OP, 1 + cnt)):
                o = {ks[i][0]: v for i, v in (run(rec, r[0], n, at) or {}).items()}
                if o:
                    R[(r[0], n)].append(("", part, "", o, ""))
    for c in cells:
        for R, box in ((OP, c["o"]), (RV, c["r"])):
            for dn, vals in box.items():
                d, n = map(int, dn.split("/"))
                o = {m: v * u for m, v in zip(c["m"], vals) if v is not None}
                if o:
                    R[(d, n)].append((c["d"], c["a"], "", o, ""))
    swapped(OP)
    swapped(RV)
    N = Names({"이익": OP, "매출": RV}, same=ks)
    sub = {N.f(k): () for k in rec.get("s", []) if N.f(k) not in {N.f(x[0]) for x in ks}}
    sub.update((N.f(h[0]), {N.f(k) for k in h[1:]}) for h in rec.get("h", []))
    sure = {(c["a"], tuple(map(int, x.split("/"))), m) for c in cells for x in c.get("s", ()) for m in c["m"]}
    tb = Table(OP, N, sub=sub, cuts={f"바탕{i + 1:02d}" for i in range(len(ms))}, sure=sure)
    wo = tb.walk()
    rev = {(r[1], dn): {N.key(m): v for m, v in r[3].items() if not bad(m)} for dn, L in RV.items() for r in L}
    had = bool(rec["r"]) and any(x is not None for r in rec["q"][-4:] for x in r[1:1 + cnt])      # r 이 빈 회사(코닝)는 XBRL 에 부문 매출이 없어 바탕 매출을 화면 값으로 채운 곳이다
    for d, x in list(wo.items()):                              # 매출은 이익과 같은 서류·같은 뺄셈에서
        per = [rev.get((ad, (dd, n)), {}) for ad, dd, n, _s in x["src"]]
        x["r"] = {k: sum(s[3] * p[k] for s, p in zip(x["src"], per)) for k in x["v"] if all(k in p for p in per)}
        if not x["sure"] or x["how"] != "d" and (had and len(x["r"]) < .5 * len(x["v"]) or not same_year(rec, cells, d)):
            mine = [{N.f(ks[i][0]): v for i, v in (run(rec, d, 1, at) or {}).items()} for at in (1 + cnt, 1)]
            if mine[0]:                                        # 바탕에 있던 분기는 바탕 값 그대로
                wo[d] = dict(x, v=mine[0], r=mine[1], how="d", sure=True)
            else:
                del wo[d]                                      # 뺄셈으로 얻은 4분기는 짝이 확실하고 매출도 같은 뺄셈이 되는 때만 믿는다
    keys = [N.f(k[0]) for k in ks]
    for i, k in enumerate(keys[:cnt]):
        was = [(r[1 + i] * u, r[1 + cnt + i] * u) for r in rec["q"][-8:] if r[1 + i] and r[1 + cnt + i] is not None]
        for x in wo.values() if len(was) > 2 else ():
            a, b = x["r"].get(k), x["v"].get(k)
            if a and b and crossed(a, b, was):
                x["r"][k], x["v"][k] = b, a
    name = dict(zip(keys, rec["n"]))
    for k in sorted({k for x in wo.values() for k in x["v"]}):
        if k not in name:
            keys.append(k)
            name[k] = N.show(k)
    pts = [[d, [x["r"].get(k) for k in keys], [x["v"].get(k) for k in keys]] for d, x in sorted(wo.items())]
    use = [i for i in range(len(keys)) if any(p[2][i] is not None for p in pts)]
    return ([name[keys[i]] for i in use], [[p[0], [p[1][i] for i in use], [p[2][i] for i in use]] for p in pts],
            sorted(set(rec.get("m") or []) & set(wo) | {d for d, _t in tb.marks(wo)}))


def records():
    """{"us:AMZN": RAW}. 꼬리 파일이 없거나 깨져도 바탕만으로 돌려준다."""
    try:
        tail = json.loads(TAIL.read_text(encoding="utf-8")).get("op") or {}
    except (OSError, ValueError):
        tail = {}
    out, grown = {}, 0
    for t, rec in base()["stocks"].items():
        u, n = rec["u"], len(rec["n"])
        names, marks = rec["n"], rec.get("m") or []
        pts = [[r[0], r[1:1 + n], r[1 + n:]] for r in rec["q"]]
        mul = lambda v: None if v is None else v * u                                          # noqa: E731
        pts = [[d, [mul(v) for v in a], [mul(v) for v in b]] for d, a, b in pts]
        cells = tail.get(t)
        if cells:
            try:
                last = pts[-1][0]
                names, pts, marks = attach(rec, cells)
                grown += pts[-1][0] > last
            except Exception as e:                                                             # noqa: BLE001 — 한 회사 때문에 나머지를 버리지 않는다
                print(f"  ! 사업부별 이익 꼬리를 못 이었다 {t}: {e!r}")
        out["us:" + t] = {"names": names, "b": rec["b"], "cur": rec.get("c", "USD"),
                          "pts": [[ss.iso(str(d)), 3, a, b] for d, a, b in pts],
                          "marks": [[ss.iso(str(d)), "사업부 기준 바뀜"] for d in marks]}
    print(f"  사업부별 이익(미국): 바탕 {len(out):,}곳 · 새 서류를 이은 곳 {sum(1 for t in tail if 'us:' + t in out):,}(분기가 늘어난 곳 {grown:,})")
    return out
