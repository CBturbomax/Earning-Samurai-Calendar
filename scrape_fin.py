# -*- coding: utf-8 -*-
"""
미국 실적 '수치' 수집 — 출처: SEC XBRL (재무 시계열) + Nasdaq (발표 완료·서프라이즈)

지금까지는 '언제 발표하는가'만 다뤘다. 여기서는 '무엇을 발표했는가'를 받는다.

두 소스를 쓰는 이유가 각각 있다.

  SEC XBRL  — 회사가 제출한 공식 재무제표. 분기 매출·영업이익을 몇 년치 쭉 준다.
              다만 **미국 국내 기업(10-Q 제출)만** 분기가 있다. SEA·알리바바 같은
              외국 기업은 20-F(연 1회)만 내므로 분기가 아예 없다. 지어내지 않고
              연간만 담고, 화면에 '연간만 있음'이라고 적는다.

  Nasdaq    — 발표 완료 여부와 EPS 서프라이즈. 예정만 있으면 지났는지 알 수 없는데,
              여기서 '실제 EPS 가 찍혔는가'로 판단할 수 있다. 외국 기업도 나온다.

종목이 4천 개라 전부 받으면 오래 걸린다. 시가총액 상위부터 받고, 다음 실행 때
이어서 채운다. 이미 받은 종목은 건너뛴다.

결과: data/financials.json
"""
import json
import os
import re
import sys
import time
import http.client
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from markets import NASDAQ_UA

HERE = Path(__file__).parent
OUT = HERE / "data" / "financials.json"
# 한꺼번에 다시 받을 때(backfill_us.yml) 갈래마다 따로 쓴다 — 읽기는 늘 OUT 에서.
BACKFILL = HERE / "data" / "financials_backfill.json"   # backfill_us.yml 의 제 파일(12/21)
EPS_KEEP = HERE / "data" / "eps_keep_us.json"           # 지워졌던 EPS 이력(12/24, 손으로 한 번 만든 것 — 아무 워크플로도 안 쓴다)
OUT_W = Path(os.environ["FIN_OUT"]) if os.environ.get("FIN_OUT") else OUT

# SEC 는 연락처가 담긴 User-Agent 를 요구한다(그쪽 이용약관).
SEC_UA = os.environ.get("SEC_UA", "Earning Samurai Calendar (cbpark@wisdomasset.co.kr)")

TICKERS = "https://www.sec.gov/files/company_tickers.json"
CONCEPT = "https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/{ns}/{tag}.json"
NAS_EPS = "https://api.nasdaq.com/api/quote/{sym}/eps"

# 매출 태그는 회사마다 다르다. 게다가 한 회사가 도중에 바꾸기도 한다.
# 그래서 하나만 고르지 않고 **여러 개를 받아 합친다**(아래 series 참고).
# 앞에 적은 것이 더 정확한 표현이라 겹치는 분기는 앞의 것을 남긴다.
#
# 앞 넷은 늘 받고, 그래도 분기가 모자랄 때만 뒤엣것까지 간다. 뒤엣것은 업종이
# 특수한 회사들(은행의 '이자 차감 후 순수익' 같은)이라 흔하지 않다.
REV_CORE = ["RevenueFromContractWithCustomerExcludingAssessedTax",
            "Revenues",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
            "SalesRevenueNet"]
REV_MORE = ["RevenuesNetOfInterestExpense",     # 은행
            "SalesRevenueGoodsNet",
            "SalesRevenueServicesNet"]
REV_TAGS = REV_CORE + REV_MORE                  # probe 에서 통째로 쓸 때용
OPI_TAG = "OperatingIncomeLoss"
NI_TAG = "NetIncomeLoss"

# **외국 기업은 회계 언어가 다르다.** 도요타·소니·HSBC·셸·노보노디스크는 미국
# 기준(us-gaap)이 아니라 국제 기준(IFRS)으로 낸다. us-gaap 만 물으면 이 회사들은
# 통째로 빈다 — 실제로 59종목이 그렇게 비었다. 못 찾으면 IFRS 로 한 번 더 묻는다.
IFRS_REV = ["Revenue", "RevenueFromContractsWithCustomers"]
IFRS_OPI = "ProfitLossFromOperatingActivities"
IFRS_NI = "ProfitLoss"
SALES_TAGS = set(REV_TAGS + IFRS_REV)
try:                                            # 손익계산서에 총매출 줄이 있는 회사(까닭은 그 파일 note, 12/24)
    _T = json.loads((HERE / "data" / "rev_tag.json").read_text(encoding="utf-8"))
    TOTAL_CIK, SOME_CIK, NET_CIK = set(_T["total"]), set(_T["some"]), set(_T["net"])
    TAG_CIK = {int(k): v for k, v in (_T.get("tag") or {}).items()}      # 매출 줄을 정해 둔 회사(대출 펀드 · 원유·가스 회사)
    OFF_CIK = set(_T.get("off") or ())                                    # SEC 에 총매출 줄이 없는 회사 — stockanalysis 값만 쓴다
    SALES_TAGS |= {t for v in TAG_CIK.values() for t in v}
except (OSError, ValueError, KeyError):
    TOTAL_CIK, SOME_CIK, NET_CIK, TAG_CIK, OFF_CIK = set(), set(), set(), {}, set()

PER_RUN = int(os.environ.get("FIN_PER_RUN", "250"))   # 한 번에 받을 종목 수
SINCE = "2017-01-01"                                  # 1Q18 부터(회원님 10/30) — 전년비를 그리려면 한 해 더 앞부터

# 저장 형식 번호. 받는 방식을 고치면 이 번호를 올린다. 그러면 이미 받아둔 기록도
# 헌 것으로 쳐서 다시 받는다.
#   2 -> 3  매출 태그를 합치도록. 그 전에는 첫 태그에서 멈춰 엔비디아가 6분기.
#   3 -> 4  IFRS(외국 기업) + 달러 아닌 통화 + 막힌 것과 없는 것을 가름.
#   4 -> 5  뼈대 태그를 개수로 가리도록. 그 전에는 날짜만 봐서 점 두 개짜리가
#           스물두 개짜리를 이겼다(엑슨이 실행마다 22개와 2개를 오갔다).
#   5 -> 6  영업이익·순이익도 companyfacts 에서 같이 꺼낸다. 그 전에는 매출만
#           찾아서 코카콜라·비자·아메리칸타워에 영업이익률 선이 없었다.
#   6 -> 7  결산 분기를 누적값에서 빼서 되살린다. 그 전에는 회사마다 한 분기가
#           매년 통째로 비었다(자료 있는 1,560종목 중 1,504종목). 분기로 보는
#           길이도 60~125일로 넓혔다 — 코스트코의 16주 분기가 빠지고 있었다.
#   7 -> 8  1Q18 부터 받는다(SINCE 2018-10 -> 2017-01). 회원님: "1Q18부터 좀 더 장기로."
#   8 -> 9  대부분 맞는 옛 태그로 빈 분기를 메운다(mostly). 3M 등 929종목의 3Q21~1Q23 구멍.
#   9 -> 10 앞 두 매출 태그를 늘 같이 보고, 꾸준히 1.5배 넘게 작은 쪽(매출의 일부)은 뼈대에서 뺀다(휴매나·SoFi·Greif).
FIN_VER = 13   # 11: 매출총이익(gp)을 같이 받는다(회원님 12/21 — 실적 차트 GPM 선). 12: 원가 태그 넷으로 빈 분기 채움(12/21) 13: 결산 분기를 같은 기준의 연간·9개월로 뺀다(12/24)

BACKOFF = (0, 5, 20, 60)   # SEC 가 막으면 쉬었다 다시. 없는 태그(404)는 재시도 않는다.
GIVE_UP_AFTER = 5          # 연속 이만큼 막히면 이번 실행은 접는다

# 다시 받는 주기. 발표일 언저리 종목은 매일, 나머지는 이 간격으로.
NEAR_DAYS = int(os.environ.get("FIN_NEAR_DAYS", "4"))     # 발표일 ±4일이면 '언저리'
STALE_DAYS = int(os.environ.get("FIN_STALE_DAYS", "7"))
NEAR_REFRESH_H = float(os.environ.get("FIN_NEAR_REFRESH_H", "2"))  # 발표 당일 재수집 간격   # 그 밖은 7일마다


class Throttled(Exception):
    """SEC 가 막았다. '그 회사에 자료가 없다'와 전혀 다른 일이다."""


def get(url, ua, timeout=30):
    """404 는 None(그 태그를 안 쓰는 회사), 그 밖의 실패는 Throttled.

    예전에는 모든 실패를 똑같이 '없음'으로 삼켰다. 그러면 SEC 가 잠깐 막았을
    뿐인데 그 종목을 '자료 없음'으로 찍어 두고 28일간 다시 안 물어본다.
    막힌 것과 없는 것은 반드시 갈라야 한다.
    """
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise Throttled(f"HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException) as e:
        raise Throttled(str(e))


def mid_of(s, e):
    """기간의 한가운데. 분기를 가르는 기준이다."""
    return (s + (e - s) / 2).isoformat()


FRAME_RE = re.compile(r"^CY(\d{4})Q([1-4])$")


def frame_q(frame):
    """SEC 가 스스로 매긴 분기 이름('CY2025Q1' -> '1Q25'). 없으면 빈 문자열.

    한가운데로 가르는 것도 회계 분기가 달력과 여섯 주쯤 어긋나면 빗나간다 —
    코스트코는 2~5월 분기와 11~2월 분기가 둘 다 1분기로 떨어져 라벨이 겹쳤다.
    SEC 가 프레임을 매겨 놨으면 그게 정답이다. 끝에 I 가 붙은 것(CY2025Q1I)은
    시점 값이라 기간이 아니므로 쓰지 않는다.
    """
    m = FRAME_RE.match(str(frame or ""))
    return f"{int(m.group(2))}Q{int(m.group(1)) % 100:02d}" if m else ""


def quarters(units, sales=False):
    """companyconcept 응답 -> ({종료일: (값, 한가운데)}, 연간도 같은 꼴).

    기간 길이로 가른다. 350~380일이면 연간이고, **60~125일이면 분기**다.
    예전에는 80~100일만 분기로 봤는데 그러면 코스트코가 부서진다 — 4분기가
    16주(112일)라 통째로 빠지고, 남은 분기도 라벨이 겹쳤다.

    **결산 분기는 따로 신고되지 않는다.** 이게 컸다. 회사는 10-Q 를 세 번 내고
    마지막 분기는 10-K 안에 **연간 값**으로만 싣는다. 그래서 길이로만 거르면
    회사마다 한 분기가 매년 통째로 빈다.

      애플    3Q(7~9월)가 매년 없었다      마이크로소프트  2Q가 매년 없었다
      코카콜라 4Q가 매년 없었다            오라클        스물넷 중 여덟만 남았다

    SEC 자료가 있는 미국 종목 1,560개 중 1,504개(96.4%)가 그랬다. 넉 잔 중 한 잔이
    비어 있던 셈이다.

    그래서 **누적값에서 빼서 되살린다.** 12개월치에서 같은 날 시작한 9개월치를
    빼면 결산 분기가 나온다. 6개월에서 3개월을 빼면 2분기가 나온다. 52/53주
    회계력이라 시작일이 며칠씩 어긋나므로 이레까지는 같은 시작으로 본다.
    진짜로 신고된 분기 값이 있으면 그쪽이 우선이다 — 뺀 값은 어디까지나 유도한
    값이다.

    열쇠는 **종료일 하나**다. 시작일까지 묶으면 안 된다: 태그마다, 또 매출과
    영업이익 사이에도 시작일이 하루씩 어긋날 때가 있어서 같은 분기가 둘로 갈라지고
    영업이익이 매출에 안 붙는다. 대신 **기간 한가운데**를 값에 붙여 둔다 —
    분기 이름은 끝난 날이 아니라 한가운데로 갈라야 하는데(코카콜라 1~3월 분기가
    4월 3일에 끝난다), 길이가 제각각이면 '끝나기 45일 전'으로는 어림이 안 된다.

    같은 분기가 10-Q 와 나중의 10-K 에 중복해 실린다. 나중 제출본이 정정된 값이므로
    뒤에 나온 것으로 덮는다(응답이 제출 순서대로 온다).
    """
    rows = []
    for x in units:
        s, e, v = x.get("start"), x.get("end"), x.get("val")
        if not s or not e or v is None or e < SINCE:
            continue
        try:
            ds, de = date.fromisoformat(s), date.fromisoformat(e)
        except ValueError:
            continue
        if de < ds:
            continue
        rows.append((ds, de, (de - ds).days + 1, float(v), frame_q(x.get("frame")), x.get("filed") or ""))

    q, a, by = {}, {}, {}                # by: 화면에 쓰는 분기 값을 낸 공시 날짜
    for ds, de, days, v, fr, filed in rows:
        if 60 <= days <= 125:
            k = de.isoformat()
            q[k] = (v, mid_of(ds, de), fr, dict(q[k][3] if k in q else {}, **{filed: v}))   # 넷째 = {낸 날: 값} (same_basis)
            by[k] = filed
        elif 350 <= days <= 380:
            old = a.get(de.isoformat())
            a[de.isoformat()] = (v, mid_of(ds, de), "", (old[3] if old else ()) + (v,))   # 넷째 = 그동안 낸 값 모두(plausible)

    # **지난해 값을 올해 칸에 단 공시**(웨스트우드 10-K 의 분기 표 — 2023년 칸에 2022년·2021년 값): 가장 나중에 낸 값이 한두 해 앞 같은
    # 분기에서 **먼저 나온** 값과 똑같으면, 그런 옛 값들을 걷어 내고 남은 값이 하나뿐일 때 그 값을 쓴다(12/24).
    seen = {k: dict(v[3]) for k, v in q.items()}
    for k, v in q.items():
        if len(set(seen[k].values())) < 2 or not v[0]:
            continue
        end, f0 = date.fromisoformat(k), min(seen[k])
        old = {x for e, d in seen.items() if min(abs((end - date.fromisoformat(e)).days - n) for n in (364, 729)) <= 8
               for f, x in d.items() if f < f0}
        left = {x for x in seen[k].values() if x not in old}
        if v[0] in old and len(left) == 1:
            x = left.pop()
            f = max(f for f, y in seen[k].items() if y == x)
            q[k], by[k] = (x,) + tuple(v[1:3]) + ({f: y for f, y in seen[k].items() if y == x},), f

    # 누적값 - 그보다 짧은 같은 시작의 누적값 = 마지막 조각.
    # **같은 기준으로 낸 값끼리 뺀다**(12/24). 예전에는 '나중에 다시 낸 연간 − 처음 낸 9개월'을 빼서, 사업을 떼어 낸 회사의 결산 분기가
    # 엉뚱했다: 존슨앤드존슨 4Q21 98억(실제 248억) · AT&T 4Q20 170억(457억) · IBM 4Q19 23억(218억) · 엑셀론 4Q20 −83억. 305사 396칸.
    #   9개월 = 우리가 쓰는 3분기 값과 **같은 공시에 실린** 누계(1~3분기와 기준이 같다)
    #   연간   = 그 누계가 처음 나온 뒤 **맨 먼저 낸** 연간 값
    # 매출(sales)만 한 번 더 본다: 그 결과가 앞 분기 가장 작은 값의 0.7배에 못 미치면 다른 짝(처음 낸 9개월 · 다른 연간 값) 가운데
    # 앞 분기들과 나란한 것을 쓴다. 이익은 결산 분기에 손상차손으로 크게 빠지는 일이 흔해 그러지 않는다(달러트리 4Q23).
    derived, longs = {}, {}
    for r in rows:
        if r[2] > 125:
            longs.setdefault((r[1], r[2] // 45), []).append(r)
    for (de, _k), big in sorted(longs.items(), key=lambda t: t[0]):
        ds = big[-1][0]
        prev = [r for r in rows if r[1] < de and abs((r[0] - ds).days) <= 7
                and 76 <= (de - r[1]).days <= 125]      # 남는 조각이 한 분기여야 한다(퍼거슨 2025-12-31: 다섯 달 − 석 달 = 두 달치가 분기로 섰다)
        if not prev:
            continue
        pe = max(r[1] for r in prev)
        nine = {}                                       # 누계 값 -> 처음 낸 날
        for r in prev:
            if r[1] == pe and (r[3] not in nine or r[5] < nine[r[3]]):
                nine[r[3]] = r[5]

        def last(n):
            later = sorted((r for r in big if r[5] >= nine[n]), key=lambda r: r[5])
            return (later[0][3] - n, later[0][5]) if later else None
        same = [r[3] for r in prev if r[1] == pe and r[5] == by.get(pe.isoformat())]
        n0 = same[-1] if same else min(nine, key=lambda n: nine[n])
        # 다시 낸 9개월만 있고 같은 기준의 연간은 아직이면(하니웰 2025년 — 이듬해 결산에야 나온다) 처음 낸 값끼리 뺀다
        got = last(n0) or last(min(nine, key=lambda n: nine[n])) or (big[-1][3] - n0, big[-1][5])
        val, when = got
        part = [q[k][0] for k in q if ds.isoformat() < k <= pe.isoformat()]
        if sales and part and min(part) > 0 and val < 0.7 * min(part):
            for x in [last(n) for n in sorted(nine, key=lambda n: nine[n])] + [(r[3] - n0, r[5]) for r in big]:
                if x and 0.7 * min(part) <= x[0] <= 1.5 * max(part):
                    val, when = x
                    break
        old = {}                                        # 연간을 낸 날마다, 그날까지 나온 9개월 값을 뺀 것
        for r in big:
            m = [n for n in nine if nine[n] <= r[5]]
            if m:
                old[r[5]] = r[3] - max(m, key=lambda n: nine[n])
        if sales and part and min(part) > 0 and val <= 0:
            continue                                    # 매출이 0 이하 — 기준이 다른 둘을 뺀 것이다(어플라이드디지털 2Q25 −33). 빈칸이 낫다
        derived[de.isoformat()] = (val, mid_of(pe + timedelta(days=1), de), "", dict(old, **{when: val}))
    for k, val in derived.items():
        if k in q and k in a and q[k][0] and q[k][0] in a[k][3] and abs(val[0]) < 0.7 * abs(q[k][0]):
            q[k] = val            # 석 달 칸에 한 해 값을 잘못 단 공시다(나이소스 4Q24: 석 달 52억 = 한 해 52억, 12/24)
        elif sales and k in q and k in a and val[0] > 0 and abs(q[k][0] / val[0] - 1) > 0.25:
            # 신고된 결산 분기 값이 앞 세 분기와 더해 어느 연간 값과도 안 맞고, 뺀 값은 맞으면 날짜를 잘못 단 공시다
            # (인스파이어드 4Q19: 신고 31 = 전해 전환기 값 · 153.4 − 87.0 = 66.4, 12/24)
            end = date.fromisoformat(k)
            three = [v[0] for e, v in q.items() if 20 < (end - date.fromisoformat(e)).days < 300]
            if (len(three) == 3 and any(abs(sum(three) + val[0] - y) <= 0.01 * abs(y) for y in a[k][3])
                    and not any(abs(sum(three) + q[k][0] - y) <= 0.03 * abs(y) for y in a[k][3])):
                q[k] = val
        q.setdefault(k, val)      # 신고된 분기 값이 있으면 그쪽이 우선
    # 뺄 9개월이 없어 못 고친 '석 달 칸의 한 해 값'은 버린다 — 오라클은 이 칸 넷 때문에 멀쩡한 계약 매출 줄이 '매출의 일부'로 몰려
    # 버려지고 2018~2021 분기가 통째로 비었다(4Q19 석 달 395억 = 한 해 395억, 12/24).
    if sales and len(q) >= 6:
        mid = sorted(abs(v[0]) for v in q.values())[len(q) // 2]
        for k in [k for k, v in q.items() if k in a and v[0] and v[0] in a[k][3] and v[0] >= 2.2 * mid]:
            del q[k]
        # 연간 칸 없이 석 달 칸에만 한 해 값을 단 공시도 있다(L3해리스 4Q25: 석 달 218.7억, 아홉 달 162.2억, 12/24).
        # 앞 아홉 달 누계를 뺀 값이 앞 세 분기와 나란하면 그것이 결산 분기다.
        for k in [k for k, v in q.items() if k not in a and v[0] and v[0] >= 2.2 * mid]:
            end = date.fromisoformat(k)
            part = [v[0] for e, v in q.items() if 20 < (end - date.fromisoformat(e)).days < 300]
            nine = [r[3] for r in rows if 250 <= r[2] <= 290 and 75 <= (end - r[1]).days <= 110]
            if len(part) == 3 and nine and min(part) > 0:
                left = [q[k][0] - n for n in nine if 0.7 * min(part) <= q[k][0] - n <= 1.5 * max(part)]
                if left:
                    q[k] = (left[-1],) + tuple(q[k][1:3]) + ({x: left[-1] for x in q[k][3]},)
    return q, a


def sure_part(rev_q, rev_a):
    """분기 줄 전체가 연간과 안 맞을 때, **최근 두 해 이상이 딱 맞으면** 맞는 해의 분기만 남긴다(12/24).

    합병으로 회계 주체가 바뀐 회사는 옛 해만 어긋난다 — 브리스토(에라그룹과 역합병)·마그네라(글랫펠터)는 최근 네 해가 다 맞는데도
    옛 해 때문에 분기를 통째로 버리고 연간만 남았다. 어느 해와도 못 맞춰 본 분기는 뺀다."""
    ok, bad = [], []
    for end, av in rev_a.items():
        y_end = date.fromisoformat(end)
        qs = [e for e in rev_q if 0 <= (y_end - date.fromisoformat(e)).days < 350]
        years = [y for y in (av[3] if len(av) > 3 else (av[0],)) if y]
        if len(qs) == 4 and years:
            near = any(0.9 <= sum(rev_q[e][0] for e in qs) / y <= 1.1 for y in years)
            (ok if near else bad).append((end, qs))
    if len(ok) < 2 or any(e > sorted(x for x, _ in ok)[-2] for e, _ in bad):
        return {}
    last = max(x for x, _ in ok)
    keep = {e for _, qs in ok for e in qs} | {e for e in rev_q if e > last}
    return {e: v for e, v in rev_q.items() if e in keep}


def label_of(mid):
    """**기간 한가운데** 날짜 -> '2Q26'.

    회계 분기는 달력에 딱 맞지 않아서 끝난 날로 가르면 어긋난다.

      코카콜라  1~3월 분기가 4월 3일에 끝난다  -> 2Q26 (틀림, 1Q26 이 맞다)
      모토로라  4~6월 분기가 7월 4일에 끝난다  -> 3Q26 (틀림, 2Q26 이 맞다)

    한가운데를 보면 제대로 갈린다. 예전에는 '끝나기 45일 전'으로 어림했는데,
    분기 길이가 회사마다 다르면(코스트코 4분기는 16주) 그 어림이 빗나가
    라벨이 겹쳤다. 지금은 시작일·종료일로 실제 한가운데를 구해 넘긴다.
    """
    d = date.fromisoformat(mid)
    return f"{(d.month - 1) // 3 + 1}Q{d.year % 100:02d}"


def biggest_unit(d):
    """어느 통화로 담긴 값을 쓸지 고른다.

    미국 국내 기업은 USD 뿐이지만 **외국 기업은 본국 통화로 낸다** — 도요타는
    JPY, 노보노디스크는 DKK. USD 만 들여다보면 그 회사들이 통째로 빈다.
    (환산하지 않는다. 몇 년치를 오늘 환율로 바꾸면 매출 추세가 아니라
    환율 추세가 된다.) 값이 가장 많은 통화를 쓴다 — 외국 기업의 USD 는
    맨 뒷해만 붙여 주는 참고 환산인 경우가 많아서다.
    """
    best, cur = [], ""
    for k, v in (d.get("units") or {}).items():
        if len(v) > len(best):
            best, cur = v, k
    return best, cur


def one(cik, ns, tag):
    """태그 하나 -> (분기, 연간, 통화). 그 회사가 안 쓰는 태그면 빈 것."""
    for wait in BACKOFF:
        if wait:
            print(f"      SEC 가 막았다. {wait}초 쉬고 다시 ({tag})",
                  file=sys.stderr, flush=True)
            time.sleep(wait)
        try:
            d = get(CONCEPT.format(cik=cik, ns=ns, tag=tag), SEC_UA)
        except Throttled:
            continue
        finally:
            time.sleep(0.15)   # SEC 는 초당 10건까지. 넉넉히 아래로 둔다.
        if d is None:
            return {}, {}, ""              # 404 — 이 회사는 이 태그를 안 쓴다
        units, cur = biggest_unit(d)
        q, a = quarters(units, sales=tag in SALES_TAGS)
        return q, a, cur
    raise Throttled(f"{tag}: 네 번 다 실패")


def same_basis(rev, x):
    """이 이익·원가 칸이 매출 칸과 **같은 기준**에서 나온 값인가(12/24). 맞춰 줄 배수(대개 1.0)를 돌려주고, 못 맞추면 0.

    사업을 떼어 낸 뒤 매출은 다시 낸 값인데 원가는 옛 값뿐이면 둘을 빼거나 나눈 이익률이 엉뚱하다(XPO 4Q20: 매출은 물류 자회사를
    뺀 29억, 원가는 넣은 23억). 그 이익을 낸 공시가 같은 기간에 적은 매출이 우리 매출과 1% 안이면 그대로 쓰고, 10% 안이면
    **그 공시 안의 이익률**이 그대로 나오게 배수를 준다(gp 는 이익률 선에만 쓴다). 그보다 다르면 딴 회사나 마찬가지라 비운다.
    매출을 다시 낸 적이 없으면 따질 것이 없다."""
    rv, xv = (rev[3] if len(rev) > 3 else {}), (x[3] if len(x) > 3 else {})
    if not rv or not xv or not rev[0]:
        return 1.0
    if all(abs(v - rev[0]) <= 0.01 * abs(rev[0]) for v in rv.values()):
        return 1.0
    r = [rv[d] for d, v in xv.items() if v == x[0] and rv.get(d)]
    if any(abs(v - rev[0]) <= 0.01 * abs(rev[0]) for v in r):
        return 1.0
    r = [rev[0] / v for v in r if 0.9 <= v / rev[0] <= 1.1]
    return min(r, key=lambda k: abs(k - 1)) if r else 0


def compatible(base, add):
    """두 태그가 같은 것을 재고 있나. 겹치는 기간의 값이 맞으면 같은 줄로 본다.

    태그를 마구 합치면 엉뚱한 줄이 섞여 들어온다(부문 매출이나 다른 정의).
    겹치는 데가 있는데 값이 어긋나면 그 태그는 통째로 버린다. 겹치는 데가
    아예 없으면(옛 태그와 새 태그가 시기를 나눠 갖는 경우) 받아들인다 —
    엔비디아가 그 경우다.
    """
    shared = [k for k in add if k in base]
    if not shared:
        return True
    for k in shared:
        b, a = base[k][0], add[k][0]
        if not b:
            continue
        if abs(a - b) / abs(b) > 0.05:
            return False
    return True


def reaches(d):
    """이 줄이 어디까지 오는가. 최근까지 오는 줄이 기준이 돼야 한다."""
    return max(d) if d else ""


def plausible(rev_q, rev_a):
    """분기 넷을 더하면 그해 연간과 맞아야 한다. 안 맞으면 다른 줄이다.

    은행이 특히 헷갈린다. UBS 는 '수수료 수익'이 분기 20억 달러쯤인데 총수익은
    120억 달러다. 이름만 보고 고르면 이 둘을 구분할 수 없다. 그런데 우리는
    연간 총수익을 이미 들고 있으므로, **분기 합이 연간과 맞는지** 재보면 된다.
    맞지 않으면 그 분기 줄은 다른 것을 재고 있는 것이라 쓰지 않는다.

    연간이 없으면 재볼 수가 없다 — 그때는 통과시킨다(모르는 걸 틀렸다고 하지 않는다).
    """
    if not rev_a or len(rev_q) < 2:
        return True
    full = []                                   # 넉 분기가 다 있는 해: 합이 연간과 맞나
    for end, av in rev_a.items():
        years = [y for y in (av[3] if len(av) > 3 else (av[0],)) if y]   # 다시 낸 값까지 — 어느 기준과든 맞으면 된다
        if not years:
            continue
        y_end = date.fromisoformat(end)
        # 그 해에 끝난 분기만(12/24) — 예전에는 전해 결산 분기까지 다섯을 세어, 12월 결산 회사는 온전한 해를 한 번도 견주지 못했다
        qs = [v[0] for e, v in rev_q.items() if 0 <= (y_end - date.fromisoformat(e)).days < 350]
        # 그 해 분기가 다 모여 있지 않아도 된다. 평균 분기에 넷을 곱해 견준다 —
        # 넉 개가 다 있는 해만 따지면 중간중간 빠진 회사는 영영 못 걸러낸다
        # (UBS 가 그랬다: 분기가 띄엄띄엄 열넷이라 온전한 해가 없었다).
        if not 2 <= len(qs) <= 4:
            continue
        ok = any(0.6 <= (sum(qs) / len(qs) * 4) / y <= 1.4 for y in years)
        if len(qs) == 4:
            full.append(ok)
        elif not ok:
            full.append(None)
    # **온전한 해가 있으면 그것으로 판정한다**(12/24) — 두세 분기뿐인 해의 평균은 빨리 크거나 철을 타는 회사에서 크게 어긋난다.
    # 로켓랩은 상장 첫해 두 분기(11 · 16) 때문에 넉 분기가 다 맞는 다섯 해까지 버리고 연간만 남았다.
    whole = [x for x in full if x is not None]
    return sum(whole) >= 0.75 * len(whole) if whole else None not in full


def by_quarter(mq, total, part, whole):
    """총매출(Revenues)이 몇 해만 있어 뼈대로 못 쓰는 회사 — 둘 다 있는 분기는 분기마다 고른다(12/24). mq 를 고친다.

    · 같은 공시에서는 같았는데 총매출만 나중에 다시 낸 값이 있으면 그것(아이쓰리버티컬스 4Q22: 계약 매출 86, 이듬해 총매출 52).
    · 같은 공시에 다르게 나란히 있으면 총매출 — 계약 매출은 그 일부다(스틸다이내믹스 2022년 97% · 유니언퍼시픽은 화물 매출만 93%).
    · 건드리지 않는 것: 둘의 비가 분기마다 들쭉날쭉한 곳(총매출 칸에 투자 이익이 섞였다 — 캐나이), 계약 매출만 있는 분기가 옆에 남아
      기준이 섞이는 곳(나이소스는 결산 분기마다 계약 매출뿐이다)."""
    tq, pq = total[0], part[0]
    off = lambda x: abs(x - 1) > 0.005
    same, tiny, wide, again, less = {}, {}, {}, {}, 0
    for k in tq:
        if k not in pq or not tq[k][0] or not pq[k][0] or len(tq[k]) < 4 or len(pq[k]) < 4:
            continue
        tv, pv, r = tq[k][3], pq[k][3], tq[k][0] / pq[k][0]
        both = [d for d in tv if d in pv and pv[d]]
        if not off(r):
            tiny[k] = tq[k]
        elif k in total[1] and k in part[1] and part[1][k][0] and not off(total[1][k][0] / part[1][k][0]):
            same[k] = r          # 한 해 값은 같은데 결산 분기만 다르다 — 계약 매출 쪽 9개월이 일부였다(유니언퍼시픽 4Q19)
        elif both and off(tv[max(both)] / pv[max(both)]):
            if not off(pv[max(both)] / pq[k][0]) or max(tv) >= max(pv):      # 계약 매출을 그 뒤 다시 냈으면 다시 낸 쪽
                same[k] = r
            elif r > 1.01:
                wide[k] = r
        elif max(tv) > max(pv) and 0.2 <= r < 1:
            again[k] = tq[k]
        elif r < 0.97:
            less += 1            # 총매출이 계약 매출보다 작을 수는 없다 — 합쳐진 두 회사의 숫자가 한 번호에 섞인 것이다
        elif r > 1.01:
            wide[k] = r          # 같은 날 낸 값이 없어 바로 못 견준 분기
    if less >= 2:
        return                   # 이노벡스(드릴퀩과 역합병): 2Q23 까지 드릴퀩, 그 뒤는 이노벡스 매출이 됐다(12/24)
    day = date.fromisoformat
    for k, v in again.items():   # 다시 낸 총매출이 그 분기 하나뿐이면 합병한 상대 회사 값이다(헬릭스 3Q25: 377 대 혼벡 199)
        if any(45 <= abs((day(x) - day(k)).days) <= 135 for x in tq):
            mq[k] = v
    r = sorted(same.values())
    mid = r[len(r) // 2] if r else 0
    if not whole or len(r) < 3 or not 1 < mid <= 1.5 or sum(0.8 * mid <= x <= 1.25 * mid for x in r) < 0.8 * len(r):
        return
    fix, ends = {k: tq[k] for k in same}, sorted(set(tq) | set(pq))
    # 앞뒤 분기를 총매출로 바꾸면 사이에 낀 분기도 같은 비율이면 바꾼다(메르카도리브레 4Q23: 앞뒤 39·43억인데 혼자 계약 매출 31억, 12/24)
    for k, x in wide.items():
        i = ends.index(k)
        near = [e for e in ends[max(0, i - 1):i + 2] if e != k and abs((day(e) - day(k)).days) <= 135]
        if near and all(e in same for e in near) and 0.8 * mid <= x <= 1.25 * mid:
            fix[k] = tq[k]
    # 결산 분기만 총매출이 없을 때: 새 연간 보고서가 계약 매출 칸에 총매출을 적기 시작했으면(지난해 값이 총매출로 바뀌어 있다)
    # 총매출 9개월을 뺀다(MSG 엔터테인먼트 2Q26)
    for k in pq:
        if k in tq or k not in part[1]:
            continue
        y = date.fromisoformat(k)
        nine = [x for x in tq if 60 <= (y - date.fromisoformat(x)).days <= 300]
        last = [x for x in part[1] if x in total[1] and total[1][x][0] and 350 <= (y - date.fromisoformat(x)).days <= 380]
        if len(nine) == 3 and last and sum(x in same for x in nine) >= 2:
            vals = part[1][last[0]][3]
            if not off(vals[-1] / total[1][last[0]][0]) and off(vals[0] / vals[-1]):
                fix[k] = (part[1][k][0] - sum(tq[x][0] for x in nine),) + tuple(pq[k][1:])
    mixed = 0
    for i, k in enumerate(ends):
        if k < "2018-02" or k in tq or k in fix:
            continue
        near = [next((x for x in ends[i::d] if x in tq or x in fix), "") for d in (-1, 1)]     # 앞뒤로 가장 가까운, 둘을 견줄 수 있는 분기
        near = [x for x in near if x and abs((date.fromisoformat(x) - date.fromisoformat(k)).days) <= 200]
        if near and all(x in same for x in near) and mid > 1.01:
            mixed += 1
    if not mixed:
        mq.update(tiny)
        mq.update(fix)


def merged(cik, ns, tags, into=None, enough=0, near=False):
    """여러 태그를 훑어 **가장 최근까지 오는 줄**을 뼈대로 삼고 나머지로 메운다.

    두 가지를 다 조심해야 한다.

    (1) 첫 태그에서 멈추면 안 된다. 회사가 도중에 태그를 갈아타기 때문이다.
        엔비디아가 그랬다 — 옛 태그에 2020년까지만 있어서 6분기만 나왔다.
    (2) 그렇다고 아무거나 합치면 안 된다. 엑슨은 '고객 매출'과 '총수익(기타
        수익 포함)'을 둘 다 쓰는데, 이어 붙이면 정의가 다른 두 줄이 한 막대
        그래프에 섞인다. 겹치는 기간의 값으로 같은 줄인지 가려낸다.

    그래서 뼈대를 **먼저 나온 태그**가 아니라 **가장 최근까지 오는 태그**로
    잡는다. 지금 무엇을 발표했는지 보는 도구라 최근이 비면 쓸모가 없다.

    into 를 주면 거기에 이어 붙인다 — 회계 기준을 갈아탄 회사는 us-gaap 과
    IFRS 를 한 줄로 이어야 한다.
    enough 를 주면 첫 태그만으로 충분할 때 나머지를 건너뛴다(요청 아끼기).
    near 를 주면 총매출 줄이 뼈대와 10% 안에서 비슷하기만 해도 옛 분기를 메우는 데 쓴다(증권·금융 회사의 순매출 줄).
    """
    mq, ma, cur = into if into else ({}, {}, "")
    fresh = (date.today() - timedelta(days=150)).isoformat()

    got, total, part = [], None, None
    for tag in tags:
        q, a, c = one(cik, ns, tag)
        if q or a:
            got.append((q, a, c))
            if tag == "Revenues":
                total = got[-1]
            elif tag == REV_CORE[0]:
                part = got[-1]
        # 첫 태그만으로 넉넉하고 최근까지 온다면 더 물어볼 것이 없다.
        # 다만 앞 둘(고객 계약 매출 · 총매출)은 늘 같이 본다 — 보험·금융은 첫 태그가 매출의 일부뿐이다(휴매나: 고객 계약 매출
        # 30억 달러 대 총매출 320억, SoFi·Greif 도 같은 꼴). 첫 태그에서 멈추면 큰 쪽을 영영 안 묻는다(11/03).
        if (enough and not into and len(got) == 2 and tag != tags[0]
                and len(q) >= enough and reaches(q) >= fresh
                and min(min(g[0], default="9") for g in got) < "2018-05"):   # 2018년 초가 비면 옛 태그도 묻는다(12/24)
            break

    # 뼈대는 분기와 연간을 **따로** 고른다. 한 태그의 (분기, 연간)을 묶어서
    # 고르면, 연간만 최근까지 오는 태그가 뽑히면서 다른 태그의 분기 열넷이
    # 통째로 버려진다(셸이 분기 14개 -> 연간 4개로 줄었다).
    #
    # 고르는 잣대는 '최근까지 오는가'가 **먼저**, 그 다음이 '몇 개인가'다.
    # 다만 최근까지 오는 것끼리는 반드시 개수로 가려야 한다 — 날짜만 보고
    # 고르면 점 두 개짜리 태그가 스물두 개짜리를 이긴다(엑슨이 실행마다
    # 22개와 2개를 오갔다).
    # 다만 점 두세 개뿐인 새 태그가 서른 분기짜리를 이기게 두지 않는다 — 합병으로 회계 주체가 바뀐 헬릭스에너지가 새 태그 두 분기 때문에
    # 옛 분기 서른을 잃었다(12/24). 새 태그가 같은 줄이면 어차피 아래에서 빈 최근 칸을 메운다.
    longest = max((len(t[0]) for t in got), default=0)

    def rank(d, quarter=True):
        return (reaches(d) >= fresh and not (quarter and len(d) < 4 and longest >= 12), len(d), reaches(d))

    # **같은 기간에 한 태그가 다른 태그의 1.5배를 넘게 꾸준히 크면 작은 쪽은 매출의 일부다** — 뼈대 후보에서 뺀다.
    # 총매출(Revenues)은 고객 계약 매출(보험료·이자 제외)보다 작을 수 없다.
    def part_of(small, big):
        # 큰 쪽이 몇 해 전에 끝난 옛 태그면 따질 것이 못 된다(큐리그닥터페퍼: 2018년에 끝난 옛 매출 태그는 합병 전 다른 회사 값, 12/24)
        old = big and small and (date.fromisoformat(max(small)) - date.fromisoformat(max(big))).days > 400
        if old and not (total and int(cik) in TOTAL_CIK and big in total):
            return False
        shared = [k for k in small if k in big and small[k][0] and big[k][0] and small[k][0] > 0]
        if len(shared) < 3:
            return False
        r = sorted(big[k][0] / small[k][0] for k in shared)[len(shared) // 2]
        return r >= 1.5
    keep = [t for t in got if not any(part_of(t[0], u[0]) or part_of(t[1], u[1]) for u in got if u is not t)]
    got = keep or got
    # **총매출(Revenues)과 고객 계약 매출이 같은 기간에 다르면, 손익계산서에 총매출 줄이 있는 회사는 총매출이 뼈대다**(12/24, rev_tag.json).
    # 고객 계약 매출은 임대·이자·파생 매출을 뺀 일부라 1~35% 작다(메르카도리브레 71% · 레이놀즈 97%). 목록에 없는 회사의 Revenues 는
    # 주석에 나오는 다른 숫자다(리퍼블릭서비시스: 자회사 거래를 빼기 전 값) — 안 쓴다.
    # 최근까지 오고 2018년부터 빈 분기가 더 생기지 않을 때만 — 아니면 그림에 구멍이 난다(ATN 인터내셔널). 그때는 by_quarter 가 분기마다 고른다.
    if not mq and total in got and part in got and int(cik) in TOTAL_CIK:
        both = [k for k in total[0] if k in part[0] and total[0][k][0]]
        diff = [k for k in both if abs(part[0][k][0] / total[0][k][0] - 1) > 0.005]
        if (len(diff) >= max(3, 0.2 * len(both)) and reaches(total[0]) >= reaches(part[0])
                and all(k in total[0] for k in part[0] if k >= "2018-02")):
            got = [total] + [t for t in got if t is not total]
            mq, cur = dict(total[0]), cur or total[2]
            if not ma and reaches(total[1]) >= reaches(part[1]):
                ma = dict(total[1])
            total = None
    if not mq and got:
        pick = max(got, key=lambda t: rank(t[0]))
        mq, cur = dict(pick[0]), cur or pick[2]
        if total and part and pick is part and int(cik) in TOTAL_CIK | SOME_CIK:
            by_quarter(mq, total, part, int(cik) in TOTAL_CIK)
    if not ma and got:
        pick = max(got, key=lambda t: rank(t[1], False))
        ma, cur = dict(pick[1]), cur or pick[2]

    # 순매출 줄로 옛 분기를 메울 때(near — 증권·금융 회사 목록) 같은 분기를 가진 줄이 둘이면 **더 온전한 쪽**(1.2배 넘게 큰 쪽)을 쓴다:
    # 렌딩클럽 2018~19년은 수수료(163)와 순매출(205)이 둘 다 있는데 태그 순서 때문에 수수료가 먼저 들어가 작게 섰다(12/24).
    # 다른 회사에는 안 쓴다 — 사업을 떼어 내고 다시 쓴 회사(RTX 1Q18 78억 대 옛 기준 152억 · 듀폰 · 헌츠먼)는 작은 쪽이 맞다.
    base = dict(mq)
    fits = [t[0] for t in got if t[0] and (compatible(base, t[0]) or mostly(base, t[0]) or roughly(base, t[0]))] if near else []
    for q, a, c in got:
        cur = cur or c
        if compatible(mq, q) or mostly(mq, q) or (near and roughly(base, q)):
            for k, v in q.items():
                if k not in mq:
                    mq[k] = max((u[k] for u in fits if k in u and v[0] and u[k][0] and v[0] > 0 and u[k][0] > 1.2 * v[0]),
                                key=lambda x: x[0], default=v)
        if compatible(ma, a) or mostly(ma, a):
            for k, v in a.items():
                ma.setdefault(k, v)
    return mq, ma, cur


def roughly(base, add):
    """겹치는 분기 셋 이상의 차이 가운데 값이 10% 안인가 — 순매출 줄을 이듬해 조금 고쳐 낸 금융 회사(렌딩클럽 2020년 네 분기가 0~9% 차이, 12/24)."""
    off = sorted(abs(add[k][0] / base[k][0] - 1) for k in add if k in base and base[k][0] and add[k][0] is not None)
    return len(off) >= 3 and off[len(off) // 2] <= 0.10


def mostly(base, add):
    """**대부분 맞으면** 빈 기간만 메우는 데 쓴다(회원님 11/01: "빈 분기가 있으면 안 된다").
    3M 은 매출 태그를 갈아타면서 옛 태그의 몇 분기를 사업 분할(솔벤텀) 뒤 재작성했다 — 그 몇 칸이 5% 넘게
    어긋난다고 옛 태그를 통째로 버렸더니 3Q21~1Q23 이 비었다(미국 929종목이 이런 꼴). 겹치는 기간이 셋 이상이고
    그중 80% 이상이 5% 안에서 맞으면 같은 줄로 본다. 정의가 다른 두 줄(엑슨 '고객 매출' 대 '총수익')은 겹치는
    곳마다 어긋나므로 여전히 걸러진다. 있는 값은 덮지 않는다(setdefault)."""
    shared = [k for k in add if k in base and base[k][0]]
    if len(shared) < 3:
        return False
    ok = sum(abs(add[k][0] - base[k][0]) / abs(base[k][0]) <= 0.05 for k in shared)
    return ok / len(shared) >= 0.8


def thin(rev_q, rev_a):
    """더 찾아볼 만큼 얇은가. 분기 12개(3년) 또는 연간 6개면 충분하다고 본다."""
    return len(rev_q) < 12 and len(rev_a) < 6


# 태그 이름을 짐작하는 데는 한계가 있다. 코카콜라·HSBC·아메리칸타워는 위 목록
# 어느 것도 안 써서 통째로 비었다. 그럴 때는 **그 회사가 실제로 무엇을 쓰는지**
# 본다 — companyfacts 가 그 회사의 모든 항목을 한 번에 준다.
# 다만 응답이 수 MB 라 아무 때나 부르지 않는다. 다른 방법이 다 실패했을 때만,
# 한 실행에 몇 종목까지만.
FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
FACTS_PER_RUN = int(os.environ.get("FIN_FACTS_PER_RUN", "40"))
# 매출로 볼 만한 항목 이름. 뒤엣것은 매출이 아니면서 이름만 닮은 것들이라 걸러낸다
# (이연수익·잔여계약·매출원가·매출채권…). 이걸 안 거르면 엉뚱한 줄이 차트에 오른다.
REV_OK = re.compile(r"revenue|sales|turnover", re.I)
# 'tax' 를 통째로 거르면 안 된다 — 정작 가장 흔한 매출 항목 이름이
# RevenueFromContractWithCustomerExcludingAssessedTax 다. 세금 항목만 집어 거른다.
# 'expense' 도 통째로 거르면 안 된다 — 은행의 매출 항목이
# RevenuesNetOfInterestExpense 다. 'cost' 만으로 매출원가는 걸러진다.
REV_NO = re.compile(r"deferred|unearned|remaining|obligation|"
                    r"cost|receivable|percent|concentration|discount|"
                    r"allowance|segment|geographic|disaggregat|adjustment|"
                    r"incometax|taxespaid|pershare|persquare|growth|benchmark|"
                    r"policy|textblock|table|axis|member|domain|"
                    # 유가증권을 사고판 돈·판매세·손익은 매출이 아니다(12/24) — 매출 없는 신약 회사에 '매도가능증권 취득액'이 매출로 올라
                    # 있었다(카발레타 25·50·51 · 아레스캐피털 23억 · 싱크로니). 미국 1,200곳 가운데 마흔 곳이 이 꼴이었다.
                    r"proceeds|payments|purchase|securities|available|heldfor|maturit|fairvalue|unobservable|portfolio|proforma|"
                    r"acqui|excise|salestax|andsalestax|gainloss|comprehensive|sellingprofit|sublease|commission|discontinued|"
                    r"disposal|loans|assetsales|equipment|realestate|saletype|salestype|leaseback|receipts|collected|impairment", re.I)


# 영업이익·순이익도 이름이 갈린다. companyfacts 를 이미 받아 왔으니 같은 응답에서
# 같이 꺼낸다 — 매출만 찾아 놓으면 영업이익률 선이 빠진 차트가 된다(코카콜라·비자·
# 아메리칸타워가 그랬다).
OPI_NAMES = ["OperatingIncomeLoss", "ProfitLossFromOperatingActivities",
             "OperatingIncomeLossIncludingEquityMethodInvestments"]
NI_NAMES = ["NetIncomeLoss", "ProfitLoss",
            "NetIncomeLossAvailableToCommonStockholdersBasic"]


def pick_best(facts, names=None, ok=None, no=None):
    """항목들 중 '최근까지 오면서 점이 많은' 것을 고른다."""
    best = ({}, {}, "")
    for ns in ("us-gaap", "ifrs-full"):
        for name, node in (facts.get(ns) or {}).items():
            if names is not None:
                if name not in names:
                    continue
            elif not ok.search(name) or no.search(name):
                continue
            units, cur = biggest_unit(node)
            q, a = quarters(units, sales=names is None)
            key = (reaches(q) or reaches(a), len(q), len(a))
            cmp = (reaches(best[0]) or reaches(best[1]), len(best[0]), len(best[1]))
            if key > cmp:
                best = (q, a, cur)
    return best


def discover(cik, budget):
    """그 회사가 실제로 쓰는 매출·영업이익·순이익 항목을 찾는다.

    budget 은 남은 호출 수를 담은 한 칸짜리 리스트다(0이면 안 부른다).
    """
    empty = ({}, {}, "")
    if budget[0] <= 0:
        return empty, empty, empty
    budget[0] -= 1
    try:
        d = get(FACTS.format(cik=cik), SEC_UA, timeout=90)
    except Throttled:
        return empty, empty, empty
    finally:
        time.sleep(0.3)
    if not d:
        return empty, empty, empty

    facts = d.get("facts") or {}
    return (pick_best(facts, ok=REV_OK, no=REV_NO),
            pick_best(facts, names=OPI_NAMES),
            pick_best(facts, names=NI_NAMES))


# **법인이 바뀐 회사** — 티커가 새 SEC 번호를 가리켜 옛 분기가 끊긴다(12/24). 새 번호 -> 옛 번호.
# 순이익·매출이 원 단위까지 같은 두 번호를 SEC frames 로 찾아 확인했다. 겹치는 분기가 어긋나면 잇지 않는다(join_old).
PREV_CIK = {2115436: 34088,     # 엑슨모빌
            2012383: 1364742,   # 블랙록
            1835632: 1058057,   # 마벨
            1858681: 1411494,   # 아폴로
            2011641: 1832433,   # 퍼거슨
            2041610: 813828,    # 파라마운트스카이댄스
            1792044: 1623613,   # 비아트리스(마일란)
            1811074: 97517,     # 텍사스퍼시픽랜드
            1996862: 1144519,   # 번지
            2074176: 1602065,   # 바이퍼에너지
            1883685: 1772757,   # 드래프트킹스
            1841666: 6769,      # APA(아파치)
            1895262: 1458891,   # 노블
            1993004: 73088,     # 노스웨스턴에너지
            1819576: 1330436,   # 리퀴디아
            2013745: 1340122,   # 칼루멧
            1748824: 1611702,   # 브라이트스피어
            1867096: 1346302,   # 제리스
            1803696: 1690666,   # 아데이아
            1902733: 1566895,   # 엔시노
            1937653: 1403752,   # 자임웍스
            2126198: 1575828,   # 엑스프로
            1981535: 1025561,   # 샤프링크
            2007919: 1739614,   # 인히브릭스
            1971213: 912752,    # 싱클레어
            1999001: 811532,    # 식스 플래그스(시더페어)
            2104052: 45876,     # 엔바이리
            1958086: 1000229,   # 코어랩
            2119322: 1438231,   # 디지마크
            1770450: 108772,    # 제록스
            1831096: 1082506,   # 그레이트엘름
            2152623: 1593538,   # 나비언트
            2134688: 96021}     # 시스코(식자재 — 지주회사로 바뀜, 12/24)
TOTAL_CIK |= {o for n, o in PREV_CIK.items() if n in TOTAL_CIK}


def join_old(new, old):
    """옛 법인의 분기를 앞에 붙인다. 겹치는 분기가 하나라도 5% 넘게 다르면(사업을 떼고 다시 낸 회사) 안 붙인다. 있는 분기는 안 덮는다."""
    if not old or old["freq"] != "Q" or (new and new["cur"] != old["cur"]):
        return new
    if not new or new["freq"] != "Q" and len(old["points"]) >= 6:
        return old
    if new["freq"] != "Q":
        return new
    d = lambda p: date.fromisoformat(p["end"])
    # 새 법인이 합병 전 껍데기일 때 낸 0 은 매출이 아니다(비아트리스 = 업존 껍데기: 2Q19~3Q20 이 0 이라 마일란 분기를 막았다, 12/24)
    real = [p for p in new["points"] if p["rev"]]
    pts = [p for p in new["points"] if p["rev"] or not any(abs((d(p) - d(o)).days) <= 45 and o["rev"] for o in old["points"] + real)]
    new = dict(new, points=pts) if len(pts) >= 6 else new
    near = [(p, o) for p in new["points"] for o in old["points"] if abs((d(p) - d(o)).days) <= 20 and p["rev"] and o["rev"]]
    if any(abs(o["rev"] / p["rev"] - 1) > 0.05 for p, o in near):
        return new
    first = d(new["points"][0])
    if not near and (first - d(old["points"][-1])).days > 130:
        return new
    add = [o for o in old["points"] if all(abs((d(p) - d(o)).days) > 45 for p in new["points"])]
    return dict(new, points=sorted(add + new["points"], key=lambda p: p["end"]))


def series(cik, budget=None):
    new = series_one(cik, budget)
    old = PREV_CIK.get(int(cik))
    return join_old(new, series_one(old)) if old else new


def fixed_rev(cik, tags):
    """rev_tag.json 의 tag 에 적힌 회사 — 적힌 태그가 매출이다. 그 태그가 시작하기 **앞 분기만** 예전 방식(merged)의 값으로 메운다(12/24).

    대출 펀드(에이리스·메인스트리트…)는 손익계산서 첫 줄이 「총 투자수익」인데 태그가 GrossInvestmentIncomeOperating 이다. 그걸 안 물으니
    Revenues 에 달린 평가손익(에이리스 4Q25 23억 달러 · 진짜 7.9억)이 매출로 섰다. 원유·가스 회사(안테로·레인지·캘리포니아리소시스)의
    Revenues 는 파생상품 평가손익이 섞여 마이너스 매출까지 나온다 — 판 값(고객 계약 매출)이 매출이다.
    앞 분기는 이어지는 두 분기가 1.35배 안이고 저희끼리도 널뛰지 않을 때만 잇는다(사업을 떼어 낸 크레인NXT 는 893 → 333 이라 안 잇는다)."""
    mq, ma, cur = {}, {}, ""
    for tag in tags:
        q, a, c = one(cik, "us-gaap", tag)
        for k, v in q.items():
            if v[0]:
                mq.setdefault(k, v)
        for k, v in a.items():
            ma.setdefault(k, v)
        cur = cur or c
    if len(mq) < 6:
        return None
    first = min(mq)
    q, a, _ = merged(cik, "us-gaap", REV_CORE, enough=24)
    older = {k: v for k, v in q.items() if k < first}
    if older and all(v[0] and v[0] > 0 for v in older.values()):
        line = [older[k][0] for k in sorted(older)] + [mq[first][0]]
        step = [max(x / y, y / x) for x, y in zip(line, line[1:])]
        if step[-1] < 1.35 and sum(s > 1.6 for s in step) <= len(step) // 10:
            mq.update(older)
            for k, v in a.items():
                ma.setdefault(k, v)
    return mq, ma, cur


def series_one(cik, budget=None):
    """한 종목의 분기 매출·영업이익·순이익 시계열.

    미국 기준(us-gaap)과 국제 기준(IFRS)을 **둘 다** 본다. 없으면 넘어가는 게
    아니라, 모자라면 더 찾는다 — 회사가 도중에 기준을 갈아타기 때문이다.
    도요타는 2021년에, 소니는 2022년에 IFRS 로 옮겼다. us-gaap 에서 몇 개
    건졌다고 거기서 멈추면 그 뒤 몇 해가 통째로 빈다(실제로 도요타가
    2019~2020 두 해만 나왔다).
    """
    if int(cik) in OFF_CIK:
        return None
    got = merged(cik, "us-gaap", REV_MORE[:1]) if int(cik) in NET_CIK else ({}, {}, "")
    fixed = fixed_rev(cik, TAG_CIK[int(cik)]) if int(cik) in TAG_CIK else None
    if fixed:
        got = fixed
    elif len(got[0]) >= 6:                       # 증권·금융 회사: 이자비용 뺀 순매출이 매출이다. 옛 분기만 맞는 줄로 메운다
        got = merged(cik, "us-gaap", REV_CORE, into=got, enough=24, near=True)
    else:
        got = merged(cik, "us-gaap", REV_CORE, enough=24)
    if thin(got[0], got[1]):
        more = merged(cik, "us-gaap", REV_MORE, into=got, enough=24)   # 은행 등
        if len(more[0]) < 6 and len(got[0]) < 4 and not got[1]:
            # 점 한두 개짜리 다른 줄이 은행의 진짜 매출 줄을 '값이 어긋난다'고 막는다(모건스탠리: 고객 계약 매출 1분기뿐) — 따로 세워 본다
            alone = merged(cik, "us-gaap", REV_MORE, enough=24)
            more = alone if len(alone[0]) > len(more[0]) else more
        got = more
    used_ifrs = False
    if thin(got[0], got[1]):
        before = (len(got[0]), len(got[1]))
        got = merged(cik, "ifrs-full", IFRS_REV, into=got, enough=24)
        used_ifrs = (len(got[0]), len(got[1])) != before
    # 여기까지 와서도 얇으면 태그 이름을 짐작하는 게 안 통한 것이다.
    # 그 회사가 실제로 쓰는 항목을 찾아본다(무거워서 마지막에만).
    found_opi = found_ni = None
    if budget is not None and thin(got[0], got[1]):
        (q3, a3, c3), found_opi, found_ni = discover(cik, budget)
        # 분기와 연간을 각각 더 긴 쪽으로. 통째로 갈아치우면 안 된다 —
        # 이름을 보고 찾은 줄이 엉뚱할 때 그걸 가려낼 잣대(믿을 만한 연간)까지
        # 같이 버리게 된다. UBS 가 그랬다.
        got = (q3 if len(q3) > len(got[0]) else got[0],
               a3 if len(a3) > len(got[1]) else got[1],
               got[2] or c3)
    if not plausible(got[0], got[1]) or not got[0]:
        # 금융 회사는 계약 매출이 매출의 한 조각이라 연간과 안 맞는다(베터홈앤파이낸스: 3 대 총매출 45) — 이자까지 넣은 순매출 줄을 물어본다(12/24)
        alt = merged(cik, "us-gaap", REV_MORE[:1], enough=24)
        if len(alt[0]) >= 6 and plausible(alt[0], alt[1]):
            got = alt
    rev_q, rev_a, cur = got
    # 분기 줄이 연간과 앞뒤가 안 맞으면(은행의 수수료 수익 같은 다른 줄) 버린다.
    # 긴 줄보다 맞는 줄이 낫다 — 매출이라 적어 놓고 다른 걸 보여주면 안 된다.
    if not plausible(rev_q, rev_a):
        rev_q = sure_part(rev_q, rev_a)
    if not rev_q and not rev_a:
        return None

    # 영업이익·순이익도 매출을 찾은 쪽 기준으로 묻고, 기준을 갈아탄 회사는 둘 다.
    # companyfacts 를 이미 받아 온 종목은 거기서 꺼낸 것을 쓴다 — 요청도 아끼고,
    # 매출만 찾고 영업이익을 못 찾아 영업이익률 선이 빠지는 일도 없다.
    if found_opi and (found_opi[0] or found_opi[1]):
        opi_q, opi_a = found_opi[0], found_opi[1]
    else:
        opi_q, opi_a, _ = one(cik, "us-gaap", OPI_TAG)
    if found_ni and (found_ni[0] or found_ni[1]):
        ni_q, ni_a = found_ni[0], found_ni[1]
    else:
        ni_q, ni_a, _ = one(cik, "us-gaap", NI_TAG)
    if used_ifrs:
        for tag, tq, ta in ((IFRS_OPI, opi_q, opi_a), (IFRS_NI, ni_q, ni_a)):
            q2, a2, _ = one(cik, "ifrs-full", tag)
            for k, v in q2.items():
                tq.setdefault(k, v)
            for k, v in a2.items():
                ta.setdefault(k, v)

    # 매출총이익(GP) — 실적 차트의 GPM 선(회원님 12/21). GrossProfit 을 다는 회사가 많지만
    # 안 다는 회사는 매출 − 매출원가로 구한다. 같은 종료일이 둘 다 있을 때만. 없는 분기를 지어내지 않는다.
    # (12/21 v12) 예전엔 원가 태그 하나만 골라 GrossProfit 이 절반만 있으면 멈췄다 → 홈디포(GP 26분기·매출 56)가 비었다.
    # 이제 빈 분기마다 아래 순서로 채운다. 우버·도어대시·린데·하우멧은 「감가상각 뺀 원가」 태그를 쓴다.
    # 피앤지·화이자처럼 2018년에 원가 태그를 갈아탄 회사는 옛 태그(CostOfGoodsSold)로 앞을 채운다.
    # 디즈니·UPS·버라이즌·철도·전력처럼 원가 줄을 따로 안 내는 회사는 그대로 빈칸이다(지어내지 않는다).
    gp_q, _, _ = one(cik, "us-gaap", "GrossProfit")
    fit = {e: same_basis(rev_q[e], v) for e, v in gp_q.items() if e in rev_q and v[0] is not None}
    gp_q = {e: (gp_q[e][0] * k,) + tuple(gp_q[e][1:]) for e, k in fit.items() if k}
    if len(gp_q) < len(rev_q):
        def fill(cost):
            for e in rev_q:
                if e in gp_q or e not in cost or cost[e][0] is None or not rev_q[e][0]:
                    continue
                k = same_basis(rev_q[e], cost[e])
                if k:
                    gp_q[e] = (rev_q[e][0] - cost[e][0] * k,) + tuple(rev_q[e][1:])
        for tag in ("CostOfRevenue", "CostOfGoodsAndServicesSold",
                    "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization", "CostOfGoodsSold"):
            if len(gp_q) >= len(rev_q):
                break
            cq, _, _ = one(cik, "us-gaap", tag)
            if tag == "CostOfGoodsSold" and cq:
                # 옛 공시는 제품 원가(CostOfGoodsSold)와 용역 원가(CostOfServices)를 따로 냈다(GE·노스롭·T모바일).
                # 둘 다 있는 분기는 더한 것이 매출원가다.
                sq, _, _ = one(cik, "us-gaap", "CostOfServices")
                cq = {e: ((v[0] + sq[e][0],) + tuple(v[1:]) if e in sq and v[0] is not None and sq[e][0] is not None else v)
                      for e, v in cq.items()}
            fill(cq)
    if used_ifrs and len(gp_q) < len(rev_q):
        # IFRS 로 내는 외국 회사(알콘·노마드푸드)는 ifrs-full 에 GrossProfit·CostOfSales 가 있다(12/21).
        g2, _, _ = one(cik, "ifrs-full", "GrossProfit")
        for e, v in g2.items():
            if e in rev_q and e not in gp_q:
                gp_q[e] = v
        if len(gp_q) < len(rev_q):
            c2, _, _ = one(cik, "ifrs-full", "CostOfSales")
            for e in rev_q:
                if e not in gp_q and e in c2 and c2[e][0] is not None and rev_q[e][0]:
                    gp_q[e] = (rev_q[e][0] - abs(c2[e][0]),) + tuple(rev_q[e][1:])   # IFRS 는 원가를 음수로 다는 회사가 있다

    # 앞뒤 분기와 30%p 넘게 동떨어진 GPM 은 버린다 — 하우멧 1Q19 가 −61%(앞뒤 18~19%)로 나왔다.
    # 분할·재작성으로 누적값 빼기가 어긋난 칸이다. 틀린 값보다 빈칸.
    if len(gp_q) >= 5:
        es = sorted(gp_q)
        m = {e: gp_q[e][0] / rev_q[e][0] for e in es if rev_q[e][0]}
        bad = set()
        for i, e in enumerate(es):
            nb = sorted(m[x] for x in es[max(0, i - 2):i] + es[i + 1:i + 3] if x in m)
            if e in m and len(nb) >= 2 and abs(m[e] - nb[len(nb) // 2]) > 0.30:
                bad.add(e)
        for e in bad:
            gp_q.pop(e, None)

    # 분기가 있으면 분기로, 없으면(20-F 만 내는 외국 기업) 연간으로 낸다.
    # 다만 분기가 어쩌다 두어 개 섞여 있는 회사가 있다 — 그걸 붙잡으면 8년치
    # 연간을 버리고 막대 두 개짜리 그림을 그리게 된다. 분기는 여섯 개는 돼야 쓴다.
    use_q = len(rev_q) >= 6 or (bool(rev_q) and not rev_a)
    rev, opi, ni = (rev_q, opi_q, ni_q) if use_q else (rev_a, opi_a, ni_a)
    ends = sorted(rev)
    if not ends:
        return None
    return {
        "v": FIN_VER,
        "freq": "Q" if use_q else "A",
        "cur": cur or "USD",
        "src": "sec",
        "points": [{
            "label": ((rev[e][2] or label_of(rev[e][1])) if use_q
                      else str(date.fromisoformat(e).year)),
            "end": e,
            # 기간 한가운데. 분기 이름은 이걸로 가른다 — 길이가 제각각이라
            # '끝나기 45일 전'으로는 코스트코(16주 분기)가 어긋난다.
            "mid": rev[e][1],
            # SEC 가 스스로 매긴 분기가 있으면 그게 정답이다.
            "q": rev[e][2],
            "rev": rev[e][0],
            "opi": (opi.get(e) or (None,))[0],
            "ni": (ni.get(e) or (None,))[0],
            "gp": _gp_ok((gp_q.get(e) or (None,))[0], rev[e][0]) if use_q else None,
        } for e in ends],
    }


def _gp_ok(gp, rev):
    """매출총이익이 매출보다 크거나 매출만큼 적자면 다른 줄을 잘못 잡은 것 — 틀린 값보다 빈칸."""
    if gp is None or not rev or rev <= 0:
        return None
    return gp if -rev <= gp <= rev * 1.0001 else None


def reported(sym):
    """발표 완료 여부와 최근 EPS. UpcomingQuarter 는 아직 안 나온 분기다."""
    try:
        d = get(NAS_EPS.format(sym=sym), NASDAQ_UA)
    except Exception:
        return None
    eps = (d.get("data") or {}).get("earningsPerShare") or []
    done, upcoming = [], None
    for e in eps:
        row = {"period": e.get("period"), "consensus": e.get("consensus"),
               "actual": e.get("earnings")}
        if e.get("type") == "UpcomingQuarter":
            upcoming = row
        elif row["actual"]:
            done.append(row)
    return {"done": done[-8:], "upcoming": upcoming} if (done or upcoming) else None


def cik_of(cikmap, sym):
    """티커 -> CIK. **점과 붙임표를 맞춰 준다.**

    나스닥은 `BRK.B`, SEC 는 `BRK-B` 로 쓴다. 그대로 찾으면 못 찾는다 — 실제로
    버크셔·브라운포먼·헤이코·레나·모그 같은 복수의결권 회사가 통째로 빠져 있었다
    (기본 화면에 뜨는 1조원 이상 중 수치 없는 76종목의 대부분이 이것이었다).

    차례로 본다: 그대로 -> 점을 붙임표로 -> 밑동만 -> 밑동의 다른 종류주.
    **복수의결권 주식은 같은 회사이고 CIK 도 하나다.** SEC 에 MOG-A 만 있고
    MOG-B 가 없어도 같은 회사이므로 A 를 찾아 쓴다.
    """
    up = re.sub(r"[^A-Z.\-]", "", sym.upper())
    stem = up.split(".")[0].split("-")[0]
    for cand in (up, up.replace(".", "-"), stem,
                 stem + "-A", stem + "-B"):
        if cand and cand in cikmap:
            return cikmap[cand]
    return None


def targets():
    """{종목: (시총, 오늘까지 며칠)} — '며칠'은 가장 가까운 발표일까지의 거리다.

    발표일 언저리 종목은 값이 자주 바뀌므로 더 자주 다시 받아야 한다.
    """
    p = HERE / "data" / "earnings_us.json"
    if not p.exists():
        return {}
    d = json.loads(p.read_text(encoding="utf-8"))
    today = date.today()
    out = {}
    for r in d.get("rows", []):
        c = r.get("code")
        if not c:
            continue
        cap = r.get("cap") or 0
        try:
            gap = abs((date.fromisoformat(r.get("date") or "") - today).days)
        except ValueError:
            gap = 9999
        old_cap, old_gap = out.get(c, (0, 9999))
        out[c] = (max(cap, old_cap), min(gap, old_gap))
    # 상장은 했는데 실적 발표일이 아직 없는 회사(앤트로픽 12/1) — 검색·상세창에 뜨므로 실적도 받는다. SEC 에 없으면 빈 채로 둔다.
    try:
        from markets import us_listed_only
        for r in us_listed_only():
            out.setdefault(r["code"], (r["cap"], 9999))
    except Exception as e:                                    # noqa: BLE001 — 이 목록이 깨져도 평소 수집은 간다
        print(f"  ! 발표일 없는 상장 회사 목록 실패: {e!r}", file=sys.stderr)
    return out


def audit_keys(cats=("stale", "gap", "opi")):
    """빌드가 적은 빈칸 점검(data/audit_gaps.json) — 이 종목들은 앞줄에 세워 다시 받는다(회원님 11/01)."""
    try:
        j = json.loads((Path(__file__).parent / "data" / "audit_gaps.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {r[0] for c in cats for r in (j.get("items") or {}).get(c, []) if r[1] >= 0.1}   # 시총 1천억 원 이상만(대기줄을 안 막게)


def queue(old, cand):
    """이번 실행에서 받을 종목을 순서대로 고른다.

    0순위 아직 못 받았거나 저장 형식이 헌 것
    1순위 발표일 언저리인데 오늘 아직 안 받은 것 — 값이 지금 바뀌는 종목이다
    2순위 받은 지 오래된 것
    3순위 지난번에 아무것도 없던 것 — 아주 가끔만 다시 들춰본다
    같은 순위 안에서는 시가총액이 큰 쪽부터.
    """
    today = date.today().isoformat()
    stale = (date.today() - timedelta(days=STALE_DAYS)).isoformat()
    cold = (date.today() - timedelta(days=STALE_DAYS * 4)).isoformat()
    recent = (datetime.now(timezone.utc) - timedelta(hours=NEAR_REFRESH_H)).strftime("%Y-%m-%dT%H:%M")
    picks = []
    hot = {k[3:] for k in audit_keys() if k.startswith("us:")}
    try:
        from markets import extractive
        _ind = json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8")).get("industries", {})
        low = {k[3:] for k, v in _ind.items() if k.startswith("us:") and extractive("us", "", v, k)}
    except (OSError, ValueError, ImportError):
        low = set()
    hot -= low
    for sym, (cap, gap) in cand.items():
        rec = old.get(sym)
        # **빈칸 점검에 걸린 종목은 앞줄로**(두 시간에 한 번까지) — 발표했는데 그 분기가 없거나 가운데가 빈 회사.
        if sym in hot and rec and (rec.get("ts") or "") < recent:
            picks.append((0.5, -cap, sym))
            continue
        empty = bool(rec) and not rec.get("points") and not rec.get("eps")
        if not rec or rec.get("v") != FIN_VER:
            # 형식만 헌 것(값은 있다)은 방금 발표한 회사 뒤에 선다 — 판을 올린 날 5천 곳이 앞줄을 차지하면 새 분기가 몇 시간 늦는다(12/24)
            pri = 1.5 if rec and rec.get("points") and gap > NEAR_DAYS else 0
        else:
            ts = rec.get("ts") or ""
            if empty:
                # **비었다고 발표 언저리까지 건너뛰지 않는다.** 빈 기록에는 두
                # 가지가 섞여 있다 — 정말 SEC 에 자료가 없는 종목과, 그날
                # 예산(FACTS_PER_RUN)이 떨어졌거나 잠깐 어긋나 빈손으로 돌아온
                # 종목이다. 뒤엣것까지 한 달(cold) 동안 얼려 두면 시총 1,100조
                # 버크셔가 8/12 이후 통째로 비어 있는 일이 생긴다.
                # 발표 언저리(±4일)에는 하루 한 번 다시 두드린다 — 값이 지금
                # 생기는 자리라 여기서 놓치면 그 분기를 통째로 놓친다.
                if gap <= NEAR_DAYS and ts < today:
                    pri = 1
                elif ts >= cold:
                    continue      # 자료가 없는 종목이다. 자주 두드리지 않는다.
                else:
                    pri = 3
            elif gap <= NEAR_DAYS and ts < today:
                pri = 1
            elif gap <= 1 and ts < recent:
                # 발표 당일·이튿날은 두 시간마다 — 10-Q 가 발표 당일 오후에
                # 올라오는 회사가 많다. 하루 한 번이면 그날 밤까지 못 싣는다.
                pri = 1
            elif ts < stale:
                pri = 2
            else:
                continue          # 아직 싱싱하다. 건너뛴다.
        if sym in low:                           # 캐는 회사(광산·석유가스·정유·석탄)는 맨 뒷줄 — 회원님 11/11
            pri += 10
        picks.append((pri, -cap, sym))
    picks.sort()
    return [s for _, _, s in picks]


def probe(syms):
    """몇 종목만 떠본다 — 분기가 빠짐없이 나오는지 눈으로 본다."""
    cik = {v["ticker"].upper(): v["cik_str"]
           for v in get(TICKERS, SEC_UA).values()}
    for sym in syms:
        print(f"\n===== {sym}")
        c = cik.get(sym)
        if not c:
            print("  CIK 를 못 찾음")
            continue
        try:
            # budget 을 줘야 companyfacts 로 항목을 찾는 길까지 간다. 안 주면
            # 코카콜라·존슨컨트롤스처럼 흔한 태그를 안 쓰는 회사가 빈 채로 나온다.
            rec = series(c, [3])
        except Throttled as e:
            print("  막힘:", e)
            continue
        if not rec:
            print("  자료 없음")
            continue
        pts = rec["points"]
        labs = [p["label"] for p in pts]
        print(f"  {rec['freq']} {len(pts)}개 · {rec['cur']} · "
              f"{pts[0]['end']} ~ {pts[-1]['end']}")
        print("  라벨:", " ".join(labs[-14:]))
        dup = [l for l in set(labs) if labs.count(l) > 1]
        print("  겹친 라벨:", dup or "없음")
        for p in pts[-3:]:
            print(f"    {p['end']}  {p['label']}  매출 {p['rev']/1e6:>12,.0f}M  "
                  f"영업익 {(p.get('opi') or 0)/1e6:>10,.0f}M"
                  f"{'  [SEC 프레임]' if p.get('q') else ''}")


def main():
    if "--probe" in sys.argv:
        rest = [a for a in sys.argv[2:] if not a.startswith("-")]
        return probe(rest or ["AAPL", "MSFT", "KO", "COST", "ORCL", "JCI"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    old = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8")).get("stocks", {})
        except (ValueError, OSError):
            pass
    # 한꺼번에 다시 받기(backfill_us.yml) 결과는 제 파일(financials_backfill.json)에 둔다 — financials.json 의 주인은
    # numbers.yml 하나라, 12/21 backfill 이 financials.json 에 2,043곳을 넣자 4분 뒤 numbers 가 옛 판으로 덮었다.
    # 여기서 받아들인다: 같은 판(FIN_VER)이고 우리 것보다 새것일 때만.
    if BACKFILL.exists():
        try:
            bf = json.loads(BACKFILL.read_text(encoding="utf-8")).get("stocks", {})
        except (ValueError, OSError):
            bf = {}
        took = 0
        for k, v in bf.items():
            o = old.get(k)
            if v.get("v") == FIN_VER and (not o or o.get("v") != FIN_VER or (v.get("ts") or "") > (o.get("ts") or "")):
                old[k] = dict(v, eps=o["eps"]) if o and o.get("eps") and not v.get("eps") else v
                took += 1
        print(f"  한꺼번에 받은 것 {took:,}종목 받아들임")
    # 12/17~24 나스닥이 답을 안 주는 동안 지워진 EPS 이력(3,580곳 → 222곳)을 12/16~20 저장본에서 되살린다.
    # 값은 그때 나스닥에서 받은 그대로다. 비어 있는 종목에만 넣고, 새로 받으면 그것이 이긴다.
    if EPS_KEEP.exists():
        keep = json.loads(EPS_KEEP.read_text(encoding="utf-8"))["stocks"]
        back = [k for k, e in keep.items() if k in old and not old[k].get("eps")]
        for k in back:
            old[k] = dict(old[k], eps={"done": keep[k], "upcoming": None})
        print(f"  지워졌던 EPS 이력 {len(back):,}종목 되살림")

    print("  티커→CIK 목록 받는 중")
    cikmap = {}
    for v in get(TICKERS, SEC_UA).values():
        cikmap[v["ticker"].upper()] = v["cik_str"]
    print(f"  {len(cikmap):,}종목")

    cand = targets()
    pending = queue(old, cand)
    if os.environ.get("FIN_SHARD"):                 # "i/N" — N 갈래 중 i 번째만
        i0, n0 = (int(x) for x in os.environ["FIN_SHARD"].split("/"))
        pending = pending[i0::n0]
    todo = pending[:PER_RUN]
    print(f"  받아야 할 종목 {len(pending):,}개 중 이번에 {len(todo)}개 "
          f"(가진 것 {len(old):,}개 / 후보 {len(cand):,}개)")

    today = date.today().isoformat()
    stocks = dict(old)
    got, blocked, streak = 0, 0, 0
    budget = [FACTS_PER_RUN]      # 무거운 companyfacts 호출은 이만큼만
    for i, sym in enumerate(todo):
        rec = {}
        cik = cik_of(cikmap, sym)
        if cik:
            try:
                s = series(cik, budget)
                streak = 0
                o = stocks.get(sym) or {}
                if budget[0] <= 0 and o.get("freq") == "Q" and (
                        not s or s["freq"] != "Q" or len(s["points"]) < len(o.get("points") or [])):
                    # 무거운 조회 예산이 떨어져 얇게 나온 것이다. 긴 옛 기록을 덮지 않고 다음 실행에 다시 받는다(12/24)
                    continue
                if s:
                    rec.update(s)
                elif o.get("src") == "sec" and (o.get("v") or 0) < FIN_VER:
                    # 새 규칙으로 '매출이 없다'고 나왔으면 옛 규칙이 엉뚱한 항목으로 만든 값은 지운다(카발레타·싱크로니 등 31곳, 12/24).
                    # 다른 출처(stockanalysis)에 매출이 있으면 build 가 그것을 쓴다.
                    stocks[sym] = {k: v for k, v in o.items() if k not in ("points", "freq", "cur", "src")}
            except Throttled as e:
                # 막힌 것은 '자료 없음'이 아니다. 기록을 건드리지 않고 넘어가
                # 다음 실행에서 다시 물어본다. 여기서 ts 를 찍어 버리면
                # 잠깐 막혔을 뿐인 종목을 이레 동안 안 물어보게 된다.
                blocked += 1
                streak += 1
                print(f"    {sym} SEC 가 막았다: {e}", file=sys.stderr, flush=True)
                if streak >= GIVE_UP_AFTER:
                    print(f"  연속 {streak}종목이 막혔다. 이번 실행은 여기서 접는다.",
                          file=sys.stderr, flush=True)
                    break
                continue
            except Exception as e:
                print(f"    {sym} 재무 실패: {e}", file=sys.stderr)
        r = reported(sym)
        if r:
            rec["eps"] = r
        elif rec and (stocks.get(sym) or {}).get("eps"):
            rec["eps"] = stocks[sym]["eps"]          # 못 받은 것은 '없어진 것'이 아니다 — 있던 이력을 둔다(12/24)
        if rec:
            got += 1
        else:
            # 아무것도 못 받았다. 있던 것을 지우지는 않되 '못 받았다'고 적어 둔다.
            # 이 표시가 없으면 SEC 에 자료가 없는 종목이 매 실행 맨 앞을 차지해
            # 줄이 앞으로 나아가지 않는다.
            rec = dict(stocks.get(sym) or {})
            rec["none"] = 1
        rec["v"] = FIN_VER
        # 분까지 적는다 — 날짜만 적으면 발표 전 아침에 받은 것과 발표 뒤를 못 가른다.
        rec["ts"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
        stocks[sym] = rec
        if i % 25 == 24:
            print(f"    {i+1}/{len(todo)} (확보 {got})", flush=True)
            OUT_W.write_text(json.dumps({"stocks": stocks}, ensure_ascii=False),
                             encoding="utf-8")
        time.sleep(0.2)

    have = {k: v for k, v in stocks.items() if v.get("points") or v.get("eps")}
    payload = {
        "source": "SEC XBRL (재무 시계열) + Nasdaq (발표 완료·EPS)",
        "note": ("미국 국내 기업만 분기가 있다. SEA·알리바바 같은 외국 기업은 "
                 "SEC 에 20-F(연 1회)만 내므로 연간만 담긴다."),
        "count": len(have),
        "stocks": stocks,
    }
    tmp = OUT_W.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(OUT_W)

    nq = sum(1 for v in have.values() if v.get("freq") == "Q")
    na = sum(1 for v in have.values() if v.get("freq") == "A")
    ne = sum(1 for v in have.values() if v.get("eps"))
    print(f"\n{len(have):,}종목 -> {OUT} (자료 없는 종목 {len(stocks)-len(have):,} 표시만)")
    if blocked:
        print(f"  SEC 가 막아서 못 받은 종목 {blocked:,}개 — 다음 실행에서 다시 받는다")
    print(f"  항목 이름을 직접 찾아본 종목 {FACTS_PER_RUN - budget[0]}개 "
          f"(한 실행 한도 {FACTS_PER_RUN})")
    print(f"  분기 시계열 {nq:,} · 연간만 {na:,} · EPS(발표완료) {ne:,}")

    # 눈으로 한 번 본다. 태그를 갈아탄 회사를 놓치면 여기서 짧게 나온다.
    short = [(len(v["points"]), k) for k, v in have.items()
             if v.get("freq") == "Q" and len(v.get("points") or []) < 12]
    for k in ("AAPL", "NVDA", "MSFT", "AMZN", "GOOGL"):
        v = have.get(k)
        if v and v.get("points"):
            p = v["points"]
            print(f"  {k}: {v['freq']} {len(p)}개 {p[0]['label']}~{p[-1]['label']}")
    if short:
        short.sort()
        head = " ".join(f"{s}({n})" for n, s in short[:12])
        print(f"  ⚠ 분기가 12개 미만인 종목 {len(short)}개: {head}")


if __name__ == "__main__":
    main()
