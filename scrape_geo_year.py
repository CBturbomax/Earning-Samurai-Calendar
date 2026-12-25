#!/usr/bin/env python3
"""연간 지역 매출 — 분기에는 지역을 안 내고 결산 보고서(10-K · 20-F · 40-F)에만 내는 미국 상장사용(회원님 12/25:
"분기가 IR 자료 같은 데 숨어 있으면 찾아내고, 전혀 안 보이면 연간 막대로라도 해줘").

    data/geo_year.json   {"stocks": {티커: {"cur": 통화, "y": {"2025-12-31": {"tot": 회사 매출, "v": {지역: 값}, "f": 접수일}}}}, "done": [접수번호],
                          "pct": {티커: {분기 끝날: 비중}}}

여기서는 **결산 보고서의 지역 줄을 있는 그대로** 모은다(소계·겹치는 줄까지 다). 무엇을 그릴지는 `picture` 가 고른다 —
합이 회사 매출과 0.5% 안으로 맞는 묶음만. 분기 지역이 있는 회사는 build.py 가 이 자료를 안 쓴다.
도는 곳: segments.yml. 분기 색인 두 장에서 새 결산 보고서만 찾아 뜯으므로 평소엔 할 일이 거의 없다."""
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

import scrape_seg_edgar as se
import scrape_seg_sec as ss
import segop_us as so

HERE = Path(__file__).parent
OUT = HERE / "data" / "geo_year.json"
FORMS = ("10-K", "10-K/A", "10-KT", "20-F", "20-F/A", "40-F", "40-F/A")
ROW = re.compile(r"^((?:10-K|20-F|40-F)\S*)\s{2,}.+?\s{2,}(\d+)\s{2,}(\d{4}-\d{2}-\d{2})\s{2,}(\S+)\s*$")
PER_RUN = int(os.environ.get("GEOY_PER_RUN", "120"))
SECS = int(os.environ.get("GEOY_SECS", "420"))
TOL = 0.005            # 지역 합 ÷ 회사 매출
MAX_ROWS = 9           # 이보다 많으면 작은 나라부터 '기타'로 묶는다
REST = "기타 국가"   # 회사가 안 적은 나머지 = 회사 매출 − 적은 지역
HOME = {"US", "UnitedStates", "UnitedStatesOfAmerica", "Domestic"}


# ── 서류 한 장 ───────────────────────────────────────────────────────────

RISK = re.compile(rb'<(?:\w+:)?explicitMember\s[^>]*dimension="[\w-]+:ConcentrationRiskBy(?:Type|Benchmark)Axis"[^>]*>[^<]*</(?:\w+:)?explicitMember>')
OPSEG = re.compile(rb'<(?:\w+:)?explicitMember\s[^>]*dimension="[\w-]+:ConsolidationItemsAxis"[^>]*>\s*us-gaap:OperatingSegmentsMember\s*</(?:\w+:)?explicitMember>')
CTX = re.compile(rb'<(?:\w+:)?context\s.*?</(?:\w+:)?context>', re.S)


def plain(blob):
    """지역 표에 '집중도'(지역별 쏠림)·'영업 부문 합' 꼬리표를 같이 붙인 회사(퀄컴) — 그 꼬리표만 떼어 보통 지역 줄로 읽는다.
    고객 쏠림(CustomerConcentrationRisk)은 '큰 고객 하나'의 매출이라 그대로 둔다(= 지역 줄로 안 읽는다)."""
    def one(m):
        x = m[0]
        if b"Geograph" not in x:
            return x
        if b"GeographicConcentrationRisk" in x:
            x = RISK.sub(b"", x)
        return OPSEG.sub(b"", x)
    return CTX.sub(one, blob)


def of_filing(rows):
    """parse_instance(op=True) 의 줄 -> {통화: {끝날: {"tot": 회사 매출, "v": {지역: 값}}}}. 태그를 섞지 않는다."""
    tot, geo = {}, {}
    for r in rows:
        if r[2] != "op" or r[4] != 4 or r[6] <= 0 or not so.is_rev(r[5]):
            continue
        cur, dim, _op, dd, _q, tag, val = r
        if not dim:
            tot.setdefault((cur, dd), {}).setdefault(tag, val)
            continue
        m = so.geo_only(dim)
        if m and not re.search(r"Reportable|Total|AllCountries", m):
            geo.setdefault((cur, dd), {}).setdefault(tag, {}).setdefault(m, val)
    out = {}
    for (cur, dd), tags in geo.items():
        t = tot.get((cur, dd)) or {}
        if not t:
            continue
        got = None
        for tag, mem in tags.items():
            for w in sorted(set(t.values()), key=lambda w: w != t.get(tag)):      # 같은 태그의 회사 매출 먼저
                hit = subsets(mem, w)
                if hit and (got is None or len(hit[0]) > got[0]):
                    got = (len(hit[0]), w, mem)
        if not got:                                                               # 합이 맞는 묶음이 없다 — 미국만 적은 회사(킴벌리클라크)도 남긴다
            tag, mem = max(tags.items(), key=lambda x: len(x[1]))
            got = (0, t.get(tag) or max(t.values()), mem)
        out.setdefault(cur, {})[ss.iso(dd)] = {"tot": got[1], "v": got[2]}
    return out


def merge(rec, cur, ys, filed):
    """새 서류가 이긴다. 통화가 바뀐 회사는 새 통화로 새로 시작한다."""
    if rec.get("cur") not in (None, cur):
        if filed < max((y["f"] for y in rec["y"].values()), default=""):
            return
        rec["y"] = {}
    rec["cur"] = cur
    for d, y in ys.items():
        old = rec.setdefault("y", {}).get(d)
        if old is None or filed >= old["f"]:
            rec["y"][d] = dict(y, f=filed)


# ── 그림 고르기 ──────────────────────────────────────────────────────────

def subsets(mem, tot, tol=TOL):
    """합이 회사 매출과 맞는 지역 묶음들, 줄 많은 순. 소계와 그 안의 나라가 함께 실리므로(아마존 US · NonUs · DE · GB · JP) 골라야 한다."""
    it = sorted(mem.items(), key=lambda x: (-x[1], x[0]))[:18]
    suf = [0] * (len(it) + 1)
    for i in range(len(it) - 1, -1, -1):
        suf[i] = suf[i + 1] + it[i][1]
    out, steps = [], [0]

    def go(i, left, sel):
        steps[0] += 1
        if steps[0] > 20000 or len(out) > 300:
            return
        if abs(left) <= tol * tot and len(sel) >= 2:
            out.append(tuple(sel))
        if i == len(it) or suf[i] < left - tol * tot:
            return
        for j in range(i, len(it)):
            if it[j][1] <= left + tol * tot:
                go(j + 1, left - it[j][1], sel + [it[j][0]])
    if tot:
        go(0, tot, [])
    return sorted(out, key=lambda s: (-len(s), s))


def one_year(y, like=()):
    """그 해에 그릴 {지역: 값}. like: 다음 해에 고른 이름들 — 줄 수보다 이어지는 이름을 먼저 본다. 못 고르면 None."""
    mem, tot = y["v"], y["tot"]
    hits = subsets(mem, tot)
    if hits:
        s = max(hits, key=lambda s: (len(set(s) & set(like)), len(s)))
        return {m: mem[m] for m in s}
    home = [m for m in mem if m in HOME]
    s = sum(mem.values())
    # 미국(과 몇 나라)만 적고 나머지를 안 적은 회사 — 나머지는 회사 매출에서 뺀 값이다. 소계가 섞이면 합이 넘치므로 안 쓴다.
    if home and 0.05 * tot <= mem[home[0]] and s < tot * (1 - TOL) and not any(re.search(r"NonUs|Foreign|International|Outside", m) for m in mem):
        return dict(mem, **{REST: tot - s})
    # 거꾸로 '미국 밖' 합계만 적은 회사(윌리엄스 소노마) — 미국은 정의대로 나머지다
    if len(mem) == 1 and (x := mem.get("NonUs")) and 0.02 * tot <= x <= 0.95 * tot:
        return {"US": tot - x, "NonUs": x}
    return None


def picture(rec, revs=None, since=2017, name=None, pick=one_year, home=("미국", "국내", "본국")):
    """{"names": [한글 이름], "pts": [["FY25", …]], "marks": [[…]]} — 못 그리면 None.
    revs: {결산 끝날: 화면의 네 분기 매출 합} — 있으면 5% 안으로 맞는 해만(인수 전 회사·다른 기준의 매출을 막는다)."""
    name = name or ko
    years, like = [], ()
    for d in sorted(rec.get("y") or {}, reverse=True):
        y = rec["y"][d]
        if int(d[:4]) < since or not y["tot"]:
            continue
        r = (revs or {}).get(d[:7])
        if r and abs(y["tot"] / r - 1) > 0.05:
            continue
        got = pick(y, like)
        if not got:
            continue
        like, raw = tuple(got), got
        got = {}
        for m, x in raw.items():
            k = name(m)
            if k is None:                                   # 지역이 아닌 줄(유전·법인·제품)이 섞였다 — 그 해는 안 그린다
                got = None
                break
            got[k] = got.get(k, 0) + x
        if not got or len(got) < 2:
            continue
        if "해외" in got and any(k not in home + ("해외",) and not k.startswith("기타") for k in got):
            got["기타 해외"] = got.pop("해외") + got.get("기타 해외", 0)      # 독일·일본을 따로 적고 남은 해외(아마존)
        years.append((d, got))
    if len(years) < 2:
        return None
    years.reverse()
    last = {}
    for d, v in years:                                      # 줄 차례: 최근 해에 큰 것부터, 끝난 이름은 뒤로
        for m, x in v.items():
            last[m] = (d, x)
    names = sorted(last, key=lambda m: (m.startswith("기타"), [-int(c) for c in last[m][0].split("-")], -last[m][1]))
    if len(names) > MAX_ROWS:
        size = {m: max(v.get(m, 0) / sum(v.values()) for _d, v in years) for m in names}
        big = set(sorted((m for m in names if m != REST), key=lambda m: -size[m])[:MAX_ROWS - 1])
        years = [(d, {**{m: x for m, x in v.items() if m in big},
                      **({REST: r} if (r := sum(x for m, x in v.items() if m not in big)) else {})}) for d, v in years]
        names = [m for m in names if m in big] + [REST]
    pts = [["FY" + d[2:4]] + [v.get(m) and int(round(v[m])) for m in names] for d, v in years]
    if len({p[0] for p in pts}) < len(pts):                 # 결산월을 옮긴 해 — 같은 이름이 둘이면 나중 것
        pts = list({p[0]: p for p in pts}.values())
    marks = []
    for (_a, u), (d, v) in zip(years, years[1:]):
        moved = sum(x for m, x in v.items() if m not in u) / sum(v.values())
        gone = sum(x for m, x in u.items() if m not in v) / sum(u.values())
        if max(moved, gone) > 0.08:
            marks.append(["FY" + d[2:4], "지역 나눔 바뀜"])
    return {"names": names, "pts": pts, "marks": marks}


# ── 한글 이름 ───────────────────────────────────────────────────────────

CC = {"US": "미국", "CA": "캐나다", "MX": "멕시코", "BR": "브라질", "AR": "아르헨티나", "CL": "칠레", "CO": "콜롬비아", "PE": "페루", "EC": "에콰도르",
      "UY": "우루과이", "GT": "과테말라", "PR": "푸에르토리코", "DO": "도미니카공화국", "GY": "가이아나", "SR": "수리남", "KY": "케이맨제도", "VG": "영국령 버진아일랜드",
      "BM": "버뮤다", "PA": "파나마", "CR": "코스타리카", "GB": "영국", "DE": "독일", "FR": "프랑스", "IT": "이탈리아", "ES": "스페인", "NL": "네덜란드", "BE": "벨기에",
      "CH": "스위스", "AT": "오스트리아", "IE": "아일랜드", "SE": "스웨덴", "NO": "노르웨이", "DK": "덴마크", "FI": "핀란드", "IS": "아이슬란드", "PL": "폴란드",
      "CZ": "체코", "HU": "헝가리", "RO": "루마니아", "PT": "포르투갈", "GR": "그리스", "LU": "룩셈부르크", "SI": "슬로베니아", "RU": "러시아", "UA": "우크라이나",
      "BY": "벨라루스", "TR": "튀르키예", "GE": "조지아", "KZ": "카자흐스탄", "IL": "이스라엘", "SA": "사우디아라비아", "AE": "아랍에미리트", "QA": "카타르",
      "KW": "쿠웨이트", "EG": "이집트", "ZA": "남아프리카공화국", "NG": "나이지리아", "GH": "가나", "TZ": "탄자니아", "ZM": "잠비아", "ML": "말리", "ET": "에티오피아",
      "KE": "케냐", "CY": "키프로스", "CN": "중국", "HK": "홍콩", "TW": "대만", "JP": "일본", "KR": "한국", "SG": "싱가포르", "MY": "말레이시아", "TH": "태국",
      "VN": "베트남", "PH": "필리핀", "ID": "인도네시아", "IN": "인도", "AU": "호주", "NZ": "뉴질랜드"}
# 긴 것부터 갈아 끼운다. 앞뒤 낱말을 다 옮기지 못하면 None — 지역이 아닌 줄(제품·법인 이름)이라는 뜻이라 그림에서 뺀다.
WORD = [("UnitedStatesOfAmerica", "미국"), ("UnitedStates", "미국"), ("UnitesStates", "미국"), ("USA", "미국"), ("U.S.", "미국"), ("US", "미국"), ("Us", "미국"),
        ("UnitedKingdom", "영국"), ("UKAnd", "영국·"), ("Uk", "영국"), ("UK", "영국"), ("Ireland", "아일랜드"), ("PuertoRico", "푸에르토리코"),
        ("MainlandChina", "중국 본토"), ("GreaterChina", "중화권"), ("China", "중국"), ("CHINA", "중국"), ("HongKong", "홍콩"), ("Taiwan", "대만"), ("Japan", "일본"),
        ("Korea", "한국"), ("Singapore", "싱가포르"), ("Vietnam", "베트남"), ("India", "인도"), ("Australia", "호주"), ("NewZealand", "뉴질랜드"), ("Australasia", "오세아니아"), ("Oceania", "오세아니아"),
        ("Canada", "캐나다"), ("Mexico", "멕시코"), ("Brazil", "브라질"), ("Peru", "페루"), ("Colombia", "콜롬비아"), ("Argentina", "아르헨티나"), ("Chile", "칠레"),
        ("Germany", "독일"), ("France", "프랑스"), ("Italy", "이탈리아"), ("Spain", "스페인"), ("Poland", "폴란드"), ("Russia", "러시아"), ("Netherlands", "네덜란드"), ("Israel", "이스라엘"),
        ("Nigeria", "나이지리아"), ("SouthAfrica", "남아프리카공화국"),
        ("EuropeTheMiddleEastAndAfrica", "EMEA(유럽·중동·아프리카)"), ("EuropeMiddleEastAndAfrica", "EMEA(유럽·중동·아프리카)"), ("EuropeMiddleEastAfrica", "EMEA(유럽·중동·아프리카)"),
        ("EuropeTheMiddleEastAndNorthAfrica", "유럽·중동·북아프리카"), ("MiddleEastAndAfrica", "중동·아프리카"), ("MiddleEastNorthAfrica", "중동·북아프리카"), ("EMEA", "EMEA(유럽·중동·아프리카)"),
        ("WesternEurope", "서유럽"), ("EasternEurope", "동유럽"), ("CentralEurope", "중부 유럽"), ("EuropeanUnion", "유럽연합"), ("Europe", "유럽"), ("EUROPE", "유럽"), ("European", "유럽"),
        ("MiddleEast", "중동"), ("WestAfrica", "서아프리카"), ("Africa", "아프리카"), ("SoutheastAsia", "동남아시아"), ("SouthEastAsia", "동남아시아"), ("EasternAsia", "동아시아"), ("EastAsia", "동아시아"), ("FarEast", "극동"),
        ("AsiaPacific", "아시아태평양"), ("APAC", "아시아태평양"), ("Asian", "아시아"), ("Asia", "아시아"), ("CentralAndSouthAmerica", "중남미"), ("SouthAndCentralAmerica", "중남미"), ("NorthandSouthAmerica", "미주"), ("NorthAndSouthAmerica", "미주"),
        ("LatinAmerica", "중남미"), ("Latam", "중남미"), ("SouthAmerica", "남미"), ("NorthAmerica", "북미"), ("Americas", "아메리카"), ("America", "아메리카"), ("Caribbean", "카리브해"),
        ("MatureGeographies", "성숙 시장"), ("GrowthGeographies", "성장 시장"), ("InternationalMarkets", "해외"), ("International", "해외"), ("Domestic", "국내"), ("Foreign", "해외"), ("CountryOfDomicile", "본국"), ("Abroad", "해외"),
        ("And", "·"), ("and", "·"), ("The", ""), ("the", ""), ("Of", ""), ("of", "")]
OUTSIDE = re.compile(r"(?:Non-?|Other(?:Countries)?Than(?:Those)?(?:In)?|OutsideOf|Outsideof|LocationsOtherThan|(?:All)?(?:Other)?Countries(?:Minus|OtherThan|Excluding))", re.I)
REST_W = re.compile(r"^(?:All|Various)?(?:Other|Others|OTHERS?|RestOf|Restof|Oher|OtherContinent)(?:The|the)?")
NOUN = re.compile(r"(?:Geographic(?:al)?|Individually|Immaterial|Not(?:Separately)?(?:Disclosed|MentionedAbove)|Total|Countries|countries|Country|countr(?:y|ies)|Regions?|Areas?|Locations?|Places|Groups?|Segments?|Subsegment|Operations|World|Above|Continent)")


ODD = {"NonUSAndExcludingJapan": "해외(일본 제외)", "Others": "기타 국가", "CountryOfDomicile": "본국", "UNITEDSTATES": "미국", "NonUSAndNonUK": "미국·영국 외", "NonUSAndNonCanada": "미국·캐나다 외", "NonIsraelNonUSAndNonNetherlands": "이스라엘·미국·네덜란드 외",
       "Geographicalothercountries": "기타 국가", "Allotherforeigncountries": "기타 해외", "OthersIndividuallyImmaterialCountries": "기타 국가", "TotalOfAllOtherCountries": "기타 국가",
       "CountriesNotMentionedAbove": "기타 국가", "OthersCountries": "기타 국가", "OtherCountriesExcludingNorthAmerica": "기타 국가(북미 제외)", "NonUSOther": "기타 해외", "EMEAother": "기타 EMEA(유럽·중동·아프리카)",
       "AmericasOther": "기타 아메리카", "OtherEuropeanCountries": "기타 유럽", "WesternEuropeAndOtherCountries": "서유럽·기타 국가", "EuropeAndOther": "유럽·기타 국가", "CanadaAndOther": "캐나다·기타 국가",
       "AustralasiaAndOther": "오세아니아·기타 국가", "ChinaIncludingHongKong": "중국(홍콩 포함)", "GeographicDistributionDomestic": "국내", "GeographicDistributionForeign": "해외", "WestAsia": "서아시아",
       "SegmentGeographicalAreaOtherThanUnitesStatesAndUnitedKingdom": "미국·영국 외", "QvcUS": "미국", "QvcJapan": "일본", "QvcGermany": "독일", "LaccGeographicRegion": "중남미·캐나다", "BrazilBusinessSegments": "브라질"}


def ko(m):
    """태그의 지역 이름 → 한글. 지역이 아니면(제품·법인·유전 이름) None."""
    if m == REST or m in CC:
        return CC.get(m, "기타 국가")
    if m in ODD:
        return ODD[m]
    m = re.sub(r"(?<=[a-zA-Z])\d$", "", m)
    if m in CC:
        return CC[m]

    def words(x):
        out = ""
        x = NOUN.sub("", x)
        while x:
            for w, k in WORD:
                if x.startswith(w):
                    out, x = out + ("·" if out and k and k != "·" and not out.endswith("·") else "") + k, x[len(w):]
                    break
            else:
                return None
        return re.sub(r"^·|·$", "", re.sub(r" *· *", "·", out)).strip()
    if re.search(r"GroupsOfCountriesGroup|Corporate|Holding", m):
        return None
    if re.fullmatch(r"(?:Total)?(?:Other)?(?:Non-?U\.?S\.?|NonUnitedStates|Foreign|International)(?:Countries|Country|Operations|Location|Markets)?", m, re.I):
        return "기타 해외" if m.lower().startswith(("other", "totalother")) else "해외"
    head, sep, tail = re.match(r"(.*?)(Excluding|Except|OtherThan|Minus)(.*)$", m).groups() if re.search(r".(?:Excluding|Except|OtherThan|Minus)", m) and not OUTSIDE.match(m) else (m, "", "")
    if sep:
        a, b = ko(head), words(tail)
        return f"{a}({b} 제외)" if a and b else a
    o = OUTSIDE.match(m)
    if o and not re.match(r"(?:All)?Other(?!Than|CountriesThan|Countr\w*OtherThan)", m):
        b = words(m[o.end():])
        return ("해외" if b == "미국" else f"{b} 외") if b else None
    o = REST_W.match(m)
    if o:
        b = words(m[o.end():])
        return None if b is None else "기타 " + b if b else "기타 국가"
    return words(m) or None


# ── 글로만 적는 분기 비중 ───────────────────────────────────────────────
# 분기 보고서(10-Q)에 지역 표는 없고 **문장으로 비중만** 적는 회사(AMD "International sales … were 57% and 64% of net revenue for the three months").
# 분기 매출 × 비중으로 분기 막대를 만들고, 결산 분기는 연간 지역 − 앞 세 분기. 문장 틀이 회사마다 달라 회사별로 적는다. 표를 내는 회사는 여기 넣지 않는다(hand_next 가 잇는다).
# {티커: (비중이 가리키는 곳, 나머지 곳, [문장 틀 — 첫 묶음이 그 분기 비중])}   틀 뒤의 "-" 는 '나머지 곳' 비중이라는 표시
PCT = {
    "AMD": ("해외", "미국", [r"International sales.{0,120}?were (\d+)%(?:(?!six months|nine months).){0,60}?(?:quarter|three months)"]),
    "KLIC": ("해외", "미국", [r"^Approximately ([\d.]+)%.{0,60}net revenue for the three months.{0,160}outside of the U"]),
    "GHC": ("미국", "해외", [r"generated (\d+)%(?: and \d+%)?(?: and)? of its revenues? from U\.S\. domestic sales"]),
    "LQDT": ("해외", "미국", [r"outside of the United States for the three months ended [^.]*?(?:was|were) ([\d.]+)%"]),
    "TTGT": ("해외", "미국", [r"Approximately (\d+)%.{0,60}revenues for the three.{0,120}outside of the United States"]),
    "RHI": ("미국", "해외", [r"Revenues from U\.S\. operations.{0,60}?\(([\d.]+)% of total revenue\)[^.]{0,10} for the three",
                         r"-foreign operations represented ([\d.]+)% of total revenues for (?:both )?(?:the )?three"]),
    "CMCO": ("미국", "해외", [r"three(?: and \w+)? months? (?:periods? )?ended [^.]{0,40}sales to customers in the United States were (?:each )?approximately (\d+)%",
                          r"three(?: and \w+)? months? (?:periods? )?ended [^.]{0,60}?approximately (\d+)%(?: and \d+%)? of sales,?(?: respectively,)? were to customers in the United States"]),
    "RXO": ("해외", "미국", [r"pproximately ([\d.]+)%(?: and [\d.]+%)? of our revenues were generated outside the U\.S\..{0,120}for (?:both |each of )?the three months"]),
    "MQ": ("해외", "미국", [r"outside of the United States, based on the billing address of the customer, was ([\d.]+)%(?: and [\d.]+%)?,? for (?:both |each of )?the three months", r"the three months ended [^.]*?outside of the United States, based on the billing address of the customer, was ([\d.]+)%", r"^During the three(?: and (?:six|nine))? months ended [^,]*, \d{4}, we derived ([\d.]+)%"]),
    "INTU": ("해외", "미국", [r"nternational net revenue was approximately ([\d.]+)%(?: and [\d.]+%)?(?: of (?:our )?(?:total )?consolidated (?:total )?net revenue)? (?:for|in|during) (?:each of |both )?(?:the )?three"]),
    "ORN": ("해외", "미국", [r"outside the United States totaled ([\d.]+)%(?: and [\d.]+%)? of total revenues for (?:both |each of )?the three months"]),
}


def read_pct(t, txt):
    """10-Q 글 → 그 분기 비중(PCT 의 첫째 곳, 0~1). 못 읽으면 None."""
    rx = PCT[t][2]
    for ln in txt.split("\n"):
        if "%" not in ln or " | " in ln:
            continue
        for q in re.split(r"(?<=[a-z0-9%)])\. (?=[A-Z])", ln):
            for r in rx:
                m = re.search(r.lstrip("-"), q.strip())
                if m and 0 < float(m[1]) < 100:
                    v = float(m[1]) / 100
                    return round(1 - v if r[0] == "-" else v, 4)
    return None


def quarters(t, rec, pct, pts):
    """{"names", "pts"} — pts: [(분기 이름, 끝날, 회사 매출)] 시간 순. 비중 × 매출, 결산 분기 = 연간 − 앞 세 분기."""
    a, b, _rx = PCT[t]
    day = lambda x: date.fromisoformat(x)
    got = {}
    for lab, end, rev in pts:
        for e, v in pct.items():
            if abs((day(e) - day(end)).days) <= 20 and rev:
                got[lab] = (rev * v, rev * (1 - v))
    for e, y in (rec or {}).get("y", {}).items():
        i = next((i for i, (_l, end, _r) in enumerate(pts) if abs((day(e) - day(end)).days) <= 20), None)
        if i is None or i < 3 or pts[i][0] in got or not pts[i][2] or any(p[0] not in got for p in pts[i - 3:i]):
            continue
        v, four = y["v"], sum(p[2] for p in pts[i - 3:i + 1] if p[2])
        us = next((v[m] for m in v if m in HOME), None)
        if us is None and "NonUs" in v:
            us = y["tot"] - v["NonUs"]
        if us is None or abs(y["tot"] / four - 1) > 0.01:
            continue
        k = 0 if a == "미국" else 1
        x = us - sum(got[p[0]][k] for p in pts[i - 3:i])
        if 0 <= x <= pts[i][2]:
            got[pts[i][0]] = (x, pts[i][2] - x) if k == 0 else (pts[i][2] - x, x)
    rows = [[lab, int(round(got[lab][0])), int(round(got[lab][1]))] for lab, _e, _r in pts if lab in got]
    return {"names": [a, b], "pts": rows} if len(rows) >= 4 else None


# ── 수집 ─────────────────────────────────────────────────────────────────

def index(y, q, want, pct=()):
    """분기 색인 → (새 결산 보고서, 비중을 읽을 회사의 10-Q). 각각 [(cik, 접수번호, 접수일)]"""
    blob = se.get(se.IDX.format(y=y, q=q), timeout=240)
    if blob is None:
        return [], []
    out, tenq = {}, []
    for ln in blob.decode("latin-1").splitlines():
        if ln.startswith("10-Q "):
            m = se.IDX_ROW.match(ln)
            if m and int(m[3]) in pct:
                tenq.append((int(m[3]), m[5].rsplit("/", 1)[-1].rsplit(".", 1)[0], m[4]))
            continue
        m = ROW.match(ln)
        if m and m[1] in FORMS and int(m[2]) in want:
            acc = m[4].rsplit("/", 1)[-1].rsplit(".", 1)[0]
            if len(acc) == 20:
                out[acc] = (int(m[2]), acc, m[3])
    if not out:
        print(f"  ! {y}Q{q} 색인에서 결산 보고서를 하나도 못 읽었다", file=sys.stderr)
    return list(out.values()), tenq


def load():
    try:
        return json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"stocks": {}, "done": []}


def save(d):
    d["done"] = sorted(set(d["done"]))[-40000:]
    d["ts"] = date.today().isoformat()
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    tmp.replace(OUT)


def main():
    d, t0 = load(), time.time()
    cm, by = ss.cik_map(), {}
    for t in ss.want_tickers():
        c = ss.cik_of(cm, t)
        if c:
            by.setdefault(c, []).append(t)
    done, todo, tenq = set(d["done"]), {}, {}
    who = {ss.cik_of(cm, t): t for t in PCT}
    for y, q in se.recent_index_quarters(2):
        ann, qs = index(y, q, by, who)
        for c, acc, filed in ann:
            if acc not in done:
                todo[acc] = (filed, c)
        tenq.update({acc: (filed, c) for c, acc, filed in qs if acc not in done})
    n = got = bad = 0
    for acc, (filed, c) in sorted(todo.items(), key=lambda x: x[1], reverse=True):
        if n >= PER_RUN or time.time() - t0 > SECS:
            break
        n += 1
        try:
            url = se.instance_url(c, acc)
            blob = se.get(url, timeout=240) if url else None
            ys = of_filing(se.parse_instance(plain(blob), op=True)) if blob else {}
        except ss.Blocked as e:
            bad += 1
            print(f"  ! {c} {acc}: {e}", file=sys.stderr)
            continue
        done.add(acc)
        if ys:
            cur = max(ys, key=lambda k: (len(ys[k]), k != "USD"))        # 위안·엔 회사의 '달러 환산' 칸은 최근 한 해뿐이다
            for t in by[c]:
                merge(d["stocks"].setdefault(t, {}), cur, ys[cur], filed)
            got += 1
    for acc, (filed, c) in sorted(tenq.items()):
        try:
            from hand_next import html_text, sec_txt
            b = sec_txt(c, acc)
            end = re.search(rb"CONFORMED PERIOD OF REPORT:\s*(\d{4})(\d\d)(\d\d)", b)
            v = read_pct(who[c], html_text(b.split(b"</DOCUMENT>")[0]))
        except Exception as e:                              # noqa: BLE001 — 한 장 때문에 나머지를 버리지 않는다. 다음에 다시 본다
            print(f"  ! {who[c]} 10-Q {acc}: {e!r}", file=sys.stderr)
            continue
        done.add(acc)
        if end and v is not None:
            d.setdefault("pct", {}).setdefault(who[c], {})["-".join(x.decode() for x in end.groups())] = v
        else:                                               # 조용히 넘기지 않는다 — 문장 틀이 바뀌면 그림이 거기서 멈춘다
            print(f"  ! {who[c]} 10-Q {acc}({filed}): 지역 비중 문장을 못 찾았다 — PCT 틀을 볼 것", file=sys.stderr)
    d["done"] = list(done)
    save(d)
    print(f"  연간 지역 매출: 새 결산 보고서 {len(todo):,}건 가운데 {n:,}건을 봄 · 지역이 있던 것 {got:,} · 못 읽음 {bad} · 회사 {len(d['stocks']):,}")


if __name__ == "__main__":
    main()
