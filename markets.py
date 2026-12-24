# -*- coding: utf-8 -*-
"""
시장 레지스트리 — 일본 / 미국 / 홍콩 / 한국.

시장마다 수집 소스도 다르고 원본 언어도 다르고 휴장일도 다르다.
그 차이를 여기 한 군데 모아두고, build.py 는 이 표만 보고 합친다.
시장을 하나 더 붙이려면 여기에 항목을 추가하고 scrape_*.py 를 하나 쓰면 된다.

각 시장이 내놓는 data/*.json 은 형식이 같다:

    {"source": ..., "source_url": ..., "range": [시작, 끝],
     "ok_days": [...],          # 실제로 수집에 성공한 날. 구멍과 구분하는 근거
     "per_day": {날짜: 건수},
     "rows": [{date, code, name, ...}, ...]}

rows 안의 키는 시장마다 조금씩 다르다(미국은 발표시각·시총이 있고 일본은 없다).
합치는 쪽에서 흡수한다 — build.py 의 pack_* 함수.
"""

# ── 시장 정의 ──────────────────────────────────────────────────────
# accent 는 화면에서 시장을 구분하는 색. 캘린더 칩의 왼쪽 띠에 쓴다.
MARKETS = {
    "jp": {
        "ko": "일본",
        "flag": "🇯🇵",
        "accent": "#F0435A",
        "data": "earnings.json",
        "tz": "Asia/Tokyo",
        "scraper": "scrape.py",
        # 일본은 발표 시각 데이터가 원본에 없다. 관례상 장 마감 후 15시 전후.
        "timing": False,
        # 시총이 캘린더 원본에 같이 오는가. 일본은 안 온다 — scrape_caps.py 가
        # 야후에서 따로 받는다. 그래서 시총이 비어 있으면 '작은 회사'가 아니라
        # '아직 못 받았다'는 뜻이다. 규모 필터에서 그 행을 지우면 안 된다
        # (실제로 히로세전기·SHOEI·청산상사가 그렇게 빠질 뻔했다).
        "cap": False,
        "note": "발표 시각 데이터가 원본에 없습니다. 대부분 장 마감 후 발표.",
    },
    "us": {
        "ko": "미국",
        "flag": "🇺🇸",
        "accent": "#5B9BD5",
        "data": "earnings_us.json",
        "tz": "America/New_York",
        "scraper": "scrape_us.py",
        # 나스닥 소스는 장전(BMO)/장후(AMC) 구분을 준다. 세 시장 중 유일하다.
        "timing": True,
        # 시총이 나스닥 원본에 같이 온다. 그래서 여기서 시총이 비어 있으면
        # 정말로 값이 없는 종목(껍데기 회사·SPAC 따위)이라는 뜻이다.
        "cap": True,
        "note": "장전(BMO)·장후(AMC) 구분과 시가총액이 함께 옵니다.",
    },
    "hk": {
        "ko": "홍콩",
        "flag": "🇭🇰",
        "accent": "#FFB020",
        "data": "earnings_hk.json",
        "tz": "Asia/Hong_Kong",
        "scraper": "scrape_hk.py",
        "timing": False,
        # 일본과 같다 — 시총은 scrape_caps.py 가 따로 받는다.
        "cap": False,
        # 홍콩만 성격이 다르다. 미국·일본은 '앞으로의 예정일'이고 홍콩은
        # '이미 나온 공시'다. 섞어 놓고 말 안 하면 거짓말이 되므로 여기 적어둔다.
        "note": "공시 기준입니다. 이미 발표된 실적이며 앞으로의 예정일이 아닙니다.",
        "past_only": True,
    },
    # 한국(회원님 12/9, docs/intent/korea.md) — 해외 피어와 나란히 보려고 넣은 소비재·메모리·기판·전력기기 회사만(시총 1조 원↑).
    # 수집기가 없다: kr_pack.py 가 세션에서 MCP 로 받은 것(data/kr_raw)을 earnings_kr.json · financials_kr.json 으로 묶는다.
    # 지난 발표일은 DART 잠정실적·정기보고서 접수일, 앞날은 어닝콜 일정이 잡힌 회사만 있다 — 그래서 홍콩처럼 past_only.
    "kr": {
        "ko": "한국",
        "flag": "🇰🇷",
        "accent": "#3FC1A5",
        "data": "earnings_kr.json",
        "tz": "Asia/Seoul",
        "scraper": "kr_pack.py",
        "timing": False,
        # 시총은 earnings_kr.json 의 cap_krw(받아 둔 값) → scrape_caps.py 가 야후(.KS/.KQ)로 갈아 쓴다.
        "cap": False,
        "note": "DART 공시 기준(잠정실적·정기보고서 접수일). 앞날은 어닝콜 일정이 잡힌 회사만 '예정'으로 보입니다. "
                "실적 숫자는 한 번 받아 둔 것이며 자동 갱신은 아직 없습니다.",
        "past_only": True,
        "auto": False,          # 자동 수집이 없다 — 화면이 '회사가 발표하면 그날 채워진다'고 말하지 않게
    },
    # 유럽(회원님 12/9, docs/intent/europe.md) — 피어로 볼 화장품·미용 / 명품·의류 / 반도체 / 전력기기 회사만(companies_eu.py).
    # scrape_eu.py(워크플로 eu.yml)가 stockanalysis 에서 실적·다음 발표일·시총을 받는다. 지난 발표일은 받을 곳이 없어 앞날만 있다.
    "eu": {
        "ko": "유럽",
        "flag": "🇪🇺",
        "accent": "#5B8DEF",
        "data": "earnings_eu.json",
        "tz": "Europe/Paris",
        "scraper": "scrape_eu.py",
        "timing": False,
        "cap": False,
        "note": "다음 발표 예정일만 있습니다(지난 발표일은 받을 곳이 없음). 반기에만 이익을 내는 회사는 반기로 보입니다.",
        "past_only": False,
    },
}

# 화면에 나오는 순서. 시가총액이 아니라 '한국 투자자가 자주 보는 순서'다.
MARKET_ORDER = ["us", "jp", "hk", "kr", "eu"]

# ── 한국 시간 환산 ─────────────────────────────────────────────────
# 캘린더 칸을 '그 시장의 현지 날짜'로 나누면 한국에서 볼 때 어긋난다.
# 미국 장후 발표는 한국 시각으로 다음 날 새벽이라, 현지 날짜로 칸을 나누면
# "오늘 나온다"고 적힌 게 실제로는 내일 새벽이다.
#
# 그래서 각 행마다 한국 시각을 계산해 붙인다. 근거는 시장마다 다르다:
#   홍콩 — 공시에 실제 시각이 찍혀 온다. 유일하게 어림이 아니다.
#   미국 — 장전/장후 구분만 온다. 그 구간의 통상 시각으로 어림한다.
#   일본 — 원본에 시각이 없다. 관례상 장 마감 후 15시 전후.
# 어림한 것은 화면에서 '경'을 붙여 구분한다. 없는 값을 지어내되 지어낸 티를 낸다.

KST = 9                       # UTC+9. 일본(JST)도 같은 값이라 일본은 시차가 없다.
HKT = 8                       # UTC+8. 한국보다 1시간 늦다.

# 미국 동부는 서머타임이 있다. 3월 둘째 일요일 ~ 11월 첫째 일요일이 EDT(-4),
# 나머지가 EST(-5). zoneinfo 를 쓰면 윈도우에서 tzdata 가 없을 때 깨지므로
# 규칙을 직접 적는다 — 규칙 자체는 단순하고 바뀌지 않는다.
US_EDT, US_EST = -4, -5

# 통상 발표 시각(현지). 미국 소스가 주는 건 이 두 구간뿐이다.
US_BMO = (7, 0)               # 장전 — 개장(9:30) 전, 보통 6~9시
US_AMC = (16, 15)             # 장후 — 마감(16:00) 직후
JP_TYPICAL = (15, 0)          # 일본 — 장 마감 후
HK_TYPICAL = (17, 0)          # 홍콩 — 공시 시각이 없을 때만 쓰는 대체값

# 시총은 달러로 들어오는데 규모 감각은 원으로 잡는 게 편하다.
# 필터 눈금을 '1조원' 처럼 원으로 매기려고 둔 환산율이다.
# 정확한 환율이 아니라 눈금용 어림수다 — 이 값이 조금 달라져도 '큰 회사만 보기'라는
# 목적에는 지장이 없다. 화면에도 어림값임을 적어둔다.
USD_KRW = 1400

# 규모 필터 눈금. (원 단위 조, 라벨)
CAP_STEPS = [0.5, 1, 5, 10, 50, 100]

# 나스닥(api.nasdaq.com)에 대는 이름. **브라우저인 척하면 답을 안 준다** — 12/17 부터 요청마다 끊길 때까지 붙들려
# 미국 일정·EPS·업종·소개가 이레 멈췄다. 제 이름을 대면 바로 준다(12/24, docs/notes/us.md).
NASDAQ_UA = "earnings-calendar/1.0"


# ── 휴장일 ─────────────────────────────────────────────────────────
# 발표가 0건인 날이 '원래 없는 날'인지 '아직 못 받은 날'인지 구분해주려고 둔다.
# 여기 없는 평일이 비어 있으면 화면에는 그냥 "발표 없음"으로 나온다 —
# 틀린 휴장 사유를 붙이는 것보다 낫다.

HOLIDAYS_JP = {
    "2026-01-01": "元日", "2026-01-12": "成人の日",
    "2026-02-11": "建国記念の日", "2026-02-23": "天皇誕生日",
    "2026-03-20": "春分の日", "2026-04-29": "昭和の日",
    "2026-05-03": "憲法記念日", "2026-05-04": "みどりの日",
    "2026-05-05": "こどもの日", "2026-05-06": "振替休日",
    "2026-07-20": "海の日", "2026-08-11": "山の日",
    "2026-09-21": "敬老の日", "2026-09-22": "国民の休日",
    "2026-09-23": "秋分の日", "2026-10-12": "スポーツの日",
    "2026-11-03": "文化の日", "2026-11-23": "勤労感謝の日",
    "2026-12-31": "大納会後休場",
    # 2027 — JPX 「営業時間・休業日一覧」 와 맞춤(12/24). 춘분(3/21)이 일요일이라 3/22 에 쉰다.
    "2027-01-01": "元日", "2027-01-11": "成人の日",
    "2027-02-11": "建国記念の日", "2027-02-23": "天皇誕生日",
    "2027-03-22": "振替休日", "2027-04-29": "昭和の日",
    "2027-05-03": "憲法記念日", "2027-05-04": "みどりの日",
    "2027-05-05": "こどもの日", "2027-07-19": "海の日",
    "2027-08-11": "山の日", "2027-09-20": "敬老の日",
    "2027-09-23": "秋分の日", "2027-10-11": "スポーツの日",
    "2027-11-03": "文化の日", "2027-11-23": "勤労感謝の日",
    "2027-12-31": "大納会後休場",
}

# 미국(NYSE·나스닥) 2026년 휴장일. 전부 요일 규칙으로 정해지는 날이라
# 달력만 있으면 검산된다. 7/4 가 토요일이라 7/3(금)에 쉰다.
HOLIDAYS_US = {
    "2026-01-01": "New Year's Day",
    "2026-01-19": "Martin Luther King Jr. Day",
    "2026-02-16": "Washington's Birthday",
    "2026-04-03": "Good Friday",
    "2026-05-25": "Memorial Day",
    "2026-06-19": "Juneteenth",
    "2026-07-03": "Independence Day (observed)",
    "2026-09-07": "Labor Day",
    "2026-11-26": "Thanksgiving Day",
    "2026-12-25": "Christmas Day",
    # 2027 — NYSE 공식 휴장일표와 맞춤(12/24). 6/19·12/25 가 토요일이라 하루 앞, 7/4 가 일요일이라 하루 뒤.
    "2027-01-01": "New Year's Day",
    "2027-01-18": "Martin Luther King Jr. Day",
    "2027-02-15": "Washington's Birthday",
    "2027-03-26": "Good Friday",
    "2027-05-31": "Memorial Day",
    "2027-06-18": "Juneteenth",
    "2027-07-05": "Independence Day (observed)",
    "2027-09-06": "Labor Day",
    "2027-11-25": "Thanksgiving Day",
    "2027-12-24": "Christmas Day",
}

# 홍콩(HKEX) 2026년 휴장일.
#
# 고정일(1/1, 5/1, 7/1, 10/1, 12/25)과 부활절은 확실하다. 나머지 설·청명·
# 석가탄신일·단오·중양절은 음력에서 나오므로, 해가 바뀌면 HKEX 공식 휴장일표로
# 한 번 검산할 것.
#   https://www.hkex.com.hk/Services/Trading-hours-and-Severe-Weather-Arrangements/Trading-Hours/Securities-Market
#
# 없는 날이 둘 있다. 2026년은 중추절 다음날(9/26)과 박싱데이(12/26)가 모두
# 토요일이라 평일 휴장이 생기지 않는다. 홍콩은 일요일에 걸린 공휴일만 다음
# 평일로 옮기고 토요일은 옮기지 않는다. 확실치 않은 대체휴일을 넣느니 비워둔다 —
# 표가 비면 화면에는 그냥 "발표 없음"이라고만 나오지만, 틀린 휴장 사유가 붙으면
# 캘린더가 조용히 거짓말을 하게 된다.
HOLIDAYS_HK = {
    "2026-01-01": "元旦",
    "2026-02-17": "農曆年初一",       # 음력 — 검산 대상
    "2026-02-18": "農曆年初二",       # 음력 — 검산 대상
    "2026-02-19": "農曆年初三",       # 음력 — 검산 대상
    "2026-04-03": "耶穌受難節",
    "2026-04-06": "復活節星期一",
    "2026-04-07": "清明節",           # 4/5(일)이 부활절 월요일과 겹쳐 하루 더 밀린다
    "2026-05-01": "勞動節",
    "2026-05-25": "佛誕",             # 음력 — 5/24(일)의 대체휴일
    "2026-06-19": "端午節",           # 음력 — 검산 대상
    "2026-07-01": "香港特別行政區成立紀念日",
    "2026-10-01": "國慶日",
    "2026-10-19": "重陽節",           # 음력 — 10/18(일)의 대체휴일
    "2026-12-25": "聖誕節",
    "2027-01-01": "元旦",             # 2027 나머지는 HKEX 표로 확인한 뒤 넣을 것(12/24)
}

# 한국(KRX) 2026년 휴장일. 설·추석·부처님오신날은 음력 — 해가 바뀌면 KRX 휴장일표로 검산할 것.
# 확실치 않은 날은 넣지 않는다(위 홍콩과 같은 원칙). 한국 화면은 지난 공시가 대부분이라 영향이 작다.
HOLIDAYS_KR = {
    "2026-01-01": "신정",
    "2026-02-16": "설날 연휴", "2026-02-17": "설날", "2026-02-18": "설날 연휴",   # 음력 — 검산 대상
    "2026-03-02": "삼일절(대체)",
    "2026-05-01": "근로자의 날",
    "2026-05-05": "어린이날",
    "2026-05-25": "부처님오신날(대체)",                                          # 음력 — 검산 대상
    "2026-06-03": "지방선거",
    "2026-08-17": "광복절(대체)",
    "2026-09-24": "추석 연휴", "2026-09-25": "추석",                             # 음력 — 검산 대상
    "2026-10-05": "개천절(대체)",
    "2026-10-09": "한글날",
    "2026-12-25": "성탄절",
    "2026-12-31": "연말 휴장",
    "2027-01-01": "신정",             # 2027 나머지는 KRX 표로 확인한 뒤 넣을 것(12/24)
}

HOLIDAYS = {"jp": HOLIDAYS_JP, "us": HOLIDAYS_US, "hk": HOLIDAYS_HK, "kr": HOLIDAYS_KR, "eu": {}}

# 휴장일 한글 표기. 닫힌 집합이라 전량 대역한다.
HOLIDAY_KO = {
    # 일본
    "元日": "새해 첫날", "成人の日": "성인의 날", "建国記念の日": "건국기념일",
    "天皇誕生日": "천황탄생일", "春分の日": "춘분", "昭和の日": "쇼와의 날",
    "憲法記念日": "헌법기념일", "みどりの日": "녹색의 날", "こどもの日": "어린이날",
    "振替休日": "대체휴일", "海の日": "바다의 날", "山の日": "산의 날",
    "敬老の日": "경로의 날", "国民の休日": "국민의 휴일", "秋分の日": "추분",
    "スポーツの日": "스포츠의 날", "文化の日": "문화의 날",
    "勤労感謝の日": "근로감사의 날", "大納会後休場": "연말 휴장",
    # 미국
    "New Year's Day": "새해 첫날",
    "Martin Luther King Jr. Day": "마틴 루서 킹 데이",
    "Washington's Birthday": "대통령의 날",
    "Good Friday": "성금요일",
    "Memorial Day": "메모리얼 데이",
    "Juneteenth": "준틴스(노예해방 기념일)",
    "Independence Day (observed)": "독립기념일(대체)",
    "Labor Day": "노동절",
    "Thanksgiving Day": "추수감사절",
    "Christmas Day": "크리스마스",
    # 홍콩
    "元旦": "신정", "農曆年初一": "설 연휴 1일", "農曆年初二": "설 연휴 2일",
    "農曆年初三": "설 연휴 3일", "耶穌受難節": "성금요일",
    "復活節星期一": "부활절 월요일", "清明節": "청명절", "勞動節": "노동절",
    "佛誕": "석가탄신일", "端午節": "단오", "中秋節翌日": "중추절 다음날",
    "香港特別行政區成立紀念日": "홍콩 반환 기념일", "國慶日": "국경절",
    "重陽節": "중양절", "聖誕節": "크리스마스",
}


# ── 표기 대역표 ────────────────────────────────────────────────────
# 업종 36종 — 일본. 닫힌 집합이라 전부 한글로 옮긴다.
SECTOR_KO = {
    "その他製造": "기타제조", "その他金融": "기타금융", "ガス": "가스", "ゴム": "고무",
    "サービス": "서비스", "パルプ・紙": "펄프·종이", "不動産": "부동산", "保険": "보험",
    "倉庫": "창고", "化学": "화학", "医薬品": "의약품", "商社": "상사",
    "小売業": "소매업", "建設": "건설", "機械": "기계", "水産": "수산",
    "海運": "해운", "石油": "석유", "空運": "항공", "窯業": "요업",
    "精密機器": "정밀기기", "繊維": "섬유", "自動車": "자동차", "証券": "증권",
    "輸送用機器": "운송용기기", "通信": "통신", "造船": "조선",
    "鉄道・バス": "철도·버스", "鉄鋼": "철강", "鉱業": "광업", "銀行": "은행",
    "陸運": "육운", "電力": "전력", "電気機器": "전기기기",
    "非鉄金属製品": "비철금속제품", "食品": "식품",
    # 여기까지는 닛케이 업종. 아래는 도쿄증권 33업종 — JPX 결산발표 예정일
    # (scrape_jp_sched.py)이 이 표기로 준다. 같은 뜻이라도 글자가 달라서
    # (サービス/サービス業, 食品/食料品) 따로 얹는다. 겹치는 것(化学·機械·
    # 電気機器·精密機器·鉄鋼·医薬品 등)은 위에 이미 있다.
    "その他製品": "기타제품", "その他金融業": "기타금융", "ガラス・土石製品": "유리·토석제품",
    "ゴム製品": "고무제품", "サービス業": "서비스", "不動産業": "부동산",
    "保険業": "보험", "倉庫・運輸関連業": "창고·운수", "建設業": "건설",
    "水産・農林業": "수산·농림", "石油・石炭製品": "석유·석탄제품",
    "繊維製品": "섬유제품", "証券、商品先物取引業": "증권·선물",
    "輸送用機器": "운송용기기", "鉱業": "광업", "銀行業": "은행",
    "陸運業": "육운", "海運業": "해운", "空運業": "항공",
    "電気・ガス業": "전기·가스", "非鉄金属": "비철금속", "食料品": "식료품",
    "情報・通信業": "정보·통신", "卸売業": "도매", "金属製品": "금속제품",
    "REIT": "리츠", "インフラファンド": "인프라펀드",
}

# 영문권 업종 대역표 — 미국(나스닥 스크리너)과 홍콩(야후)에 함께 쓴다.
# 두 곳이 쓰는 낱말이 조금 달라서(Finance vs Financial Services) 양쪽을 다 받아
# 같은 한글로 모은다. 그래야 업종 필터에 '금융'이 하나만 뜬다.
US_SECTOR_KO = {
    "Technology": "기술", "Health Care": "헬스케어", "Finance": "금융",
    "Consumer Discretionary": "경기소비재", "Consumer Staples": "필수소비재",
    "Energy": "에너지", "Industrials": "산업재", "Basic Materials": "소재",
    "Real Estate": "부동산", "Telecommunications": "통신",
    "Utilities": "유틸리티", "Consumer Services": "소비서비스",
    "Capital Goods": "자본재", "Public Utilities": "유틸리티",
    "Transportation": "운송", "Miscellaneous": "기타",
    # 야후가 홍콩 종목에 붙이는 업종명(GICS 계열). 나스닥 것과 낱말이 조금 다르다.
    "Financial Services": "금융", "Healthcare": "헬스케어",
    "Consumer Cyclical": "경기소비재", "Consumer Defensive": "필수소비재",
    "Communication Services": "통신",
}

# 거래소 표기. 시장(region) 안에서 다시 갈리는 층이다.
MARKET_KO = {
    # 일본
    "東証": "도쿄", "名証": "나고야", "札証": "삿포로", "福証": "후쿠오카",
    # 미국 — 나스닥 소스가 주는 값
    "NASDAQ": "나스닥", "NYSE": "뉴욕", "AMEX": "아멕스", "NYSE American": "아멕스",
    # 홍콩
    "Main Board": "메인보드", "GEM": "GEM",
    # 한국
    "KOSPI": "코스피", "KOSDAQ": "코스닥",
}

# 발표 시각. 미국만 원본에 있다.
TIMING_KO = {
    "time-pre-market": "장전",
    "time-after-hours": "장후",
    "time-not-supplied": "",
}


def holiday_ko(name: str) -> str:
    return HOLIDAY_KO.get(name, name)


# ── 부문(세그먼트) 이름 한글 표기 ─────────────────────────────────────
# 부문 이름은 회사 마음대로라 수천 가지다. 통짜 사전은 불가능하므로
# **낱말 단위로 전부 아는 이름만** 옮기고, 한 낱말이라도 모르면 원문을
# 그대로 둔다 — 반쪽 번역('부동산 Alpha')이 원문보다 더 헷갈린다.
# 억지 음차·한자음 지어 읽기 금지 원칙은 회사 이름과 같다.

# 통째로 아는 이름 (일본어·특수 표기). 지리 이름이 대부분이다.
SEG_KO_FULL = {
    "その他": "기타", "その他の事業": "기타 사업", "その他事業": "기타 사업",
    "日本": "일본", "日本地域": "일본", "国内": "국내", "海外": "해외",
    "米州": "미주", "米州地域": "미주", "北米": "북미", "北米地域": "북미",
    "欧州": "유럽", "欧州地域": "유럽", "中華圏": "중화권", "中華圏地域": "중화권",
    "中国": "중국", "東アジア": "동아시아", "東アジア地域": "동아시아",
    "アジア": "아시아", "東南アジア": "동남아시아",
    "東南・南アジア地域": "동남·남아시아", "東南・南アジア": "동남·남아시아",
    "オセアニア": "오세아니아", "オセアニア地域": "오세아니아",
    "オセアニア／東南・南アジア地域": "오세아니아/동남·남아시아",
    "Other": "기타", "Others": "기타", "Other Business": "기타 사업",
    "Other Businesses": "기타 사업", "Other Region": "기타 지역",
    "Other Areas": "기타 지역", "Elimination": "상계",
    "Southeast And South Asia": "동남·남아시아", "Data Center": "데이터센터",
    "International Geographic Areas": "해외", "Geographic Areas": "지역",
    "All Other": "기타", "Corporate and Other": "전사·기타",
    "Datacenter": "데이터센터", "Data Centre": "데이터센터",
    # SEC 멤버 이름을 낱말로 가르다 생긴 모양(애플 IPhoneMember -> 'I Phone')
    "I Phone": "아이폰", "I Pad": "아이패드", "Wearables Homeand Accessories": "웨어러블·홈·액세서리",
    "Wearables Home and Accessories": "웨어러블·홈·액세서리",
    # 나라 두 글자(SEC 지역 축의 country 멤버)
    "TW": "대만", "CN": "중국", "KR": "한국", "JP": "일본", "GB": "영국", "DE": "독일", "SG": "싱가포르",
    "IE": "아일랜드", "NL": "네덜란드", "CH": "스위스", "CA": "캐나다", "MX": "멕시코", "IN": "인도",
    "FR": "프랑스", "AU": "호주", "BR": "브라질", "HK": "홍콩", "MY": "말레이시아", "IL": "이스라엘",
}

# 영어 낱말·구 (긴 구부터 맞춘다). 값이 빈 문자열이면 그 낱말은 지운다.
SEG_KO_EN = {
    # 지역 낱말(지역별 매출 차트, 11/02)
    "rest of asia pacific": "기타 아시아태평양", "rest of world": "기타 지역", "rest of the world": "기타 지역",
    "rest of": "기타", "taiwan": "대만", "korea": "한국", "south korea": "한국", "singapore": "싱가포르",
    "india": "인도", "germany": "독일", "france": "프랑스", "united kingdom": "영국", "canada": "캐나다",
    "mexico": "멕시코", "brazil": "브라질", "latin america": "중남미", "middle east": "중동",
    "africa": "아프리카", "australia": "호주", "ireland": "아일랜드", "netherlands": "네덜란드",
    "switzerland": "스위스", "tw": "대만", "cn": "중국", "kr": "한국", "jp": "일본", "gb": "영국",
    "de": "독일", "sg": "싱가포르", "ie": "아일랜드", "nl": "네덜란드", "ch": "스위스", "ca": "캐나다",
    "foreign": "해외", "domestic": "국내", "countries": "국가",
    "real estate": "부동산", "north america": "북미", "greater china": "중화권",
    "southeast asia": "동남아시아", "south asia": "남아시아",
    "east asia": "동아시아", "asia pacific": "아시아태평양",
    "middle east": "중동", "latin america": "중남미",
    "financial services": "금융서비스", "information technology": "IT",
    "functional materials": "기능성 소재", "chemical products": "화학제품",
    "food services": "외식", "life science": "생명과학",
    "japan": "일본", "domestic": "국내", "overseas": "해외", "global": "글로벌",
    "europe": "유럽", "americas": "미주", "america": "미국", "china": "중국",
    "asia": "아시아", "korea": "한국", "oceania": "오세아니아", "india": "인도",
    "business": "사업", "businesses": "사업", "segment": "", "division": "",
    "leasing": "리스", "banking": "은행", "construction": "건설",
    "transportation": "운송", "logistics": "물류", "engineering": "엔지니어링",
    "energy": "에너지", "chemicals": "화학", "chemical": "화학",
    "electronics": "일렉트로닉스", "hotel": "호텔", "hotels": "호텔",
    "restaurant": "외식", "restaurants": "외식", "solution": "솔루션",
    "solutions": "솔루션", "machinery": "기계", "food": "식품", "foods": "식품",
    "media": "미디어", "medical": "의료", "healthcare": "헬스케어",
    "pharmaceutical": "제약", "pharmaceuticals": "제약", "insurance": "보험",
    "finance": "금융", "financial": "금융", "investment": "투자",
    "investments": "투자", "securities": "증권", "retail": "리테일",
    "wholesale": "도매", "trading": "상사", "manufacturing": "제조",
    "housing": "주택", "automotive": "자동차", "automobile": "자동차",
    "mobility": "모빌리티", "aerospace": "항공우주", "defense": "방산",
    "semiconductor": "반도체", "semiconductors": "반도체",
    "laser": "레이저", "lasers": "레이저", "networking": "네트워킹",
    "datacenter": "데이터센터", "communications": "통신", "photonics": "포토닉스",
    "software": "소프트웨어", "hardware": "하드웨어", "internet": "인터넷",
    "advertising": "광고", "marketing": "마케팅", "consulting": "컨설팅",
    "services": "서비스", "service": "서비스", "systems": "시스템",
    "system": "시스템", "products": "제품", "product": "제품",
    "materials": "소재", "material": "소재", "steel": "철강",
    "metals": "금속", "metal": "금속", "mining": "광업", "paper": "제지",
    "textiles": "섬유", "textile": "섬유", "apparel": "의류",
    "beverages": "음료", "beverage": "음료", "tobacco": "담배",
    "cosmetics": "화장품", "entertainment": "엔터테인먼트", "games": "게임",
    "game": "게임", "gaming": "게이밍", "music": "음악", "pictures": "영화",
    "publishing": "출판", "printing": "인쇄", "broadcasting": "방송",
    "telecommunications": "통신", "telecom": "통신", "communications": "통신",
    "network": "네트워크", "networks": "네트워크", "cloud": "클라우드",
    "digital": "디지털", "platform": "플랫폼", "device": "디바이스",
    "devices": "디바이스", "imaging": "이미징", "precision": "정밀",
    "industrial": "산업", "industries": "산업", "industry": "산업",
    "environment": "환경", "environmental": "환경", "power": "전력",
    "electric": "전기", "electrical": "전기", "gas": "가스", "oil": "석유",
    "petroleum": "석유", "shipping": "해운", "marine": "선박",
    "railway": "철도", "airline": "항공", "airlines": "항공",
    "travel": "여행", "tourism": "관광", "leisure": "레저",
    "sports": "스포츠", "education": "교육", "staffing": "인재파견",
    "recruiting": "채용", "human resources": "인사", "welfare": "복지",
    "nursing": "간병", "care": "케어", "beauty": "뷰티", "fashion": "패션",
    "furniture": "가구", "machinery equipment": "기계설비",
    "equipment": "장비", "components": "부품", "parts": "부품",
    "packaging": "포장", "glass": "유리", "cement": "시멘트",
    "rubber": "고무", "plastics": "플라스틱", "agriculture": "농업",
    "fisheries": "수산", "forestry": "임업", "distribution": "유통",
    "e-commerce": "이커머스", "supermarket": "슈퍼마켓",
    "convenience store": "편의점", "department store": "백화점",
    "drug store": "드러그스토어", "and": "&", "&": "&", "of": "", "the": "",
    # 실제 데이터에서 자주 나오는데 안 옮겨지던 낱말들. 빈도로 뽑았다 —
    # 한 낱말이 모자라 통째로 원문이 되던 이름이 이걸로 많이 풀린다.
    "other": "기타", "others": "기타", "all other": "기타", "revenue": "매출",
    "revenues": "매출", "related": "관련", "sales": "판매", "management": "관리",
    "us": "미국", "u.s.": "미국", "united states": "미국", "fees": "수수료",
    "fee": "수수료", "real estate": "부동산", "international": "해외",
    "corporate": "전사", "corporate and other": "전사·기타", "development": "개발",
    "operations": "사업", "operation": "사업", "group": "그룹",
    "commercial": "상업", "natural gas": "천연가스", "natural": "천연",
    "health": "헬스", "health care": "헬스케어", "subscription": "구독",
    "license": "라이선스", "licensing": "라이선스", "consumer": "소비자",
    "income": "수익", "technology": "테크놀로지", "technologies": "테크놀로지",
    "building": "빌딩", "life": "생명", "card": "카드", "home": "홈",
    "deposit": "예금", "credit": "신용", "reportable": "보고", "account": "계정",
    "processing": "프로세싱", "asset": "자산", "assets": "자산",
    "professional": "프로페셔널", "specialty": "스페셜티",
    "information": "정보", "electronic": "전자", "electronics": "일렉트로닉스",
    "machine": "머신", "rental": "렌털", "royalty": "로열티",
    "production": "생산", "company": "회사", "north": "북부", "south": "남부",
    "east": "동부", "west": "서부", "maintenance": "유지보수",
    "property": "부동산", "advisory": "자문", "emea": "EMEA",
    "water": "수처리", "enterprise": "엔터프라이즈", "performance": "퍼포먼스",
    "wholesale banking": "도매금융", "capital markets": "캐피털마켓",
    "wealth management": "자산관리", "investment bank": "투자은행",
    "private bank": "프라이빗뱅크", "asset management": "자산운용",
    "personal": "개인", "banking": "은행", "bank": "은행", "retail": "리테일",
    "refining": "정유", "integrated": "통합", "lng": "LNG",
    "exploration": "탐사", "outdoor": "아웃도어", "apparel": "의류",
    "technical": "테크니컬", "ball": "볼", "racquet": "라켓",
    "sports": "스포츠", "geographic": "지역", "areas": "지역",
    "segments": "부문", "segment": "부문", "商品": "상품",
    "non": "비", "for": "", "all": "", "it": "IT",
    "imaging": "이미징", "sensing": "센싱", "pet": "펫", "care": "케어",
    "personal care": "개인 케어", "pet care": "펫 케어", "computing": "컴퓨팅",
    "canadian": "캐나다", "american": "미국", "european": "유럽",
    "asian": "아시아", "wealth": "자산", "chinese": "중국",
}

# 일본어·중국어 토막 (긴 것부터 치환). 다 옮겨져 가나·한자가 안 남을 때만 쓴다.
SEG_KO_CJK = {
    "国内生命保険事業": "국내 생명보험", "国内損害保険事業": "국내 손해보험",
    "海外保険事業": "해외 보험", "生命保険": "생명보험", "損害保険": "손해보험",
    "アミューズメント": "어뮤즈먼트", "エレクトロニクス": "일렉트로닉스",
    "エナジー": "에너지", "エネルギー": "에너지", "モビリティ": "모빌리티",
    "ソリューション": "솔루션", "サービス": "서비스", "システム": "시스템",
    "ヘルスケア": "헬스케어", "ゲーム": "게임", "ネットワーク": "네트워크",
    "リテール": "리테일", "ホテル": "호텔", "リース": "리스",
    "インフラ": "인프라", "デバイス": "디바이스", "イメージング": "이미징",
    "マテリアル": "소재", "セグメント": "", "事業部門": "", "事業": "",
    "部門": "", "地域": "", "の": " ", "・": "·", "＆": "&",
    "金属資源": "금속자원", "四輪": "사륜(자동차)", "二輪": "이륜(모터사이클)",
    "運輸業": "운수", "生活産業": "생활산업", "人材派遣": "인재파견",
    "加工": "가공", "商事": "상사", "技術": "기술", "金属": "금속",
    "化学品": "화학품", "化学": "화학", "自動車": "자동차", "機械": "기계",
    "金融": "금융", "不動産": "부동산", "食料": "식료", "食品": "식품",
    "建設": "건설", "物流": "물류", "運輸": "운수", "電子": "전자",
    "電力": "전력", "半導体": "반도체", "医療": "의료", "医薬": "의약",
    "情報通信": "정보통신", "通信": "통신", "証券": "증권", "銀行": "은행",
    "保険": "보험", "投資": "투자", "小売": "소매", "卸売": "도매",
    "製造": "제조", "販売": "판매", "住宅": "주택", "鉄鋼": "철강",
    "素材": "소재", "環境": "환경", "音楽": "음악", "映画": "영화",
    "出版": "출판", "印刷": "인쇄", "放送": "방송", "広告": "광고",
    "教育": "교육", "外食": "외식", "介護": "간병", "旅行": "여행",
    "繊維": "섬유", "紙": "제지", "ガス": "가스", "石油": "석유",
    "海運": "해운", "鉄道": "철도", "航空": "항공", "農業": "농업",
    "水産": "수산", "国内": "국내", "海外": "해외", "日本": "일본",
    "米州": "미주", "北米": "북미", "欧州": "유럽", "中華圏": "중화권",
    "中国": "중국", "アジア": "아시아", "東南": "동남", "オセアニア": "오세아니아",
    # 지역 토막(지역별 매출 차트, 11/02) — 긴 것부터 맞추므로 「中南米」 가 「米」 보다 먼저 걸린다
    "中南米": "중남미", "南北アメリカ": "남북미", "アメリカ": "미주", "北米および中南米": "북미·중남미",
    "ヨーロッパ": "유럽", "中東およびアフリカ": "중동·아프리카", "中近東": "중동", "中東": "중동",
    "アフリカ": "아프리카", "ロシア": "러시아", "ＣＩＳ": "CIS", "大洋州": "대양주", "インド": "인도",
    "韓国": "한국", "台湾": "대만", "東アジア": "동아시아", "アジアパシフィック": "아시아태평양",
    "パシフィック": "태평양", "米国": "미국", "その他": "기타", "および": "·", "を除く": " 제외", "除く": "제외",
    "（": "(", "）": ")", "、": "·", "／": "/",
    # 홍콩(간체) — 자주 나오는 재무 어휘만
    "销售收入": "판매수익", "销售": "판매", "收入": "수익", "零售店": "소매점",
    "零售": "소매", "批发": "도매", "游戏": "게임", "广告": "광고",
    "金融科技": "핀테크", "企业服务": "기업서비스", "增值服务": "부가서비스",
    "社交网络": "소셜네트워크", "网络": "네트워크", "云": "클라우드",
    "国际": "해외", "中国大陆": "중국 본토", "其他": "기타", "业务": "사업",
    "服务": "서비스", "产品": "제품", "手机": "휴대폰", "汽车": "자동차",
    "物业": "부동산관리", "地产": "부동산", "酒店": "호텔", "餐饮": "외식",
    "医药": "의약", "电商": "이커머스", "智能": "스마트",
    # 새 지역 이름이 원문으로 남지 않게(11/16, Appier 「北東アジア地域」「グレーターチャイナ地域」) — 단위 꼬리도 뗀다
    "北東アジア": "동북아시아", "東北アジア": "동북아시아", "東南アジア": "동남아시아", "グレーターチャイナ": "중화권",
    "欧米": "유럽·미국", "北アメリカ": "북미", "南アメリカ": "남미", "カナダ": "캐나다", "アセアン": "아세안",
    "（百万円）": "", "(百万円)": "", "（千円）": "", "(千円)": "",
    # 분기 부문 이력(EDINET)에서 새로 보인 낱말들.
    "コネクティブインダストリーズ": "커넥티브 인더스트리",
    "ニュートラシューティカルズ": "뉴트라슈티컬",
    "その他のプロジェクト": "기타 프로젝트",
    "コンビニエンスストア": "편의점",
    "エンタテインメント": "엔터테인먼트",
    "パワープロダクツ": "파워프로덕츠",
    "エンジニアリング": "엔지니어링",
    "デジタルシステム": "디지털 시스템",
    "イノベーション": "이노베이션",
    "環境エネルギー": "환경에너지",
    "コンポーネント": "컴포넌트",
    "スーパーストア": "슈퍼스토어",
    "インダストリー": "인더스트리",
    "プロジェクト": "프로젝트",
    "マネジメント": "매니지먼트",
    "テーマパーク": "테마파크",
    "ハードウェア": "하드웨어",
    "社会インフラ": "사회 인프라",
    "テクノロジー": "테크놀로지",
    "ソフトウェア": "소프트웨어",
    "マンション": "아파트",
    "トイホビー": "완구·취미",
    "セラミック": "세라믹",
    "モジュール": "모듈",
    "ユビキタス": "유비쿼터스",
    "ウエルネス": "웰니스",
    "センシング": "센싱",
    "電子材料": "전자재료",
    "デジタル": "디지털",
    "ケミカル": "케미컬",
    "プラント": "플랜트",
    "コマース": "커머스",
    "メディア": "미디어",
    "イクシス": "익시스",
    "ビジネス": "비즈니스",
    "マリン": "마린",
    "冷凍機": "냉동기",
    "たばこ": "담배",
    "ヘルス": "헬스",
    "専門店": "전문점",
    "ライフ": "라이프",
    "材料": "소재",
    "開発": "개발",
    "郵便": "우편",
    "空調": "공조",
    "防衛": "방위",
    "宇宙": "우주",
    "流通": "유통",
    "ライフサイエンス": "라이프사이언스",
    "コンサルティング": "컨설팅",
    "メディカルケア": "메디컬케어",
    "プリンティング": "프린팅",
    "セキュリティ": "보안",
    "ディスプレイ": "디스플레이",
    "カンパニー": "컴퍼니",
    "心臓血管": "심혈관",
    "天然ガス": "천연가스",
    "機能材料": "기능성 소재",
    "電子部品": "전자부품",
    "レジャー": "레저",
    "スポーツ": "스포츠",
    "アパレル": "의류",
    "クラウド": "클라우드",
    "調味料": "조미료",
    "化成品": "화성품",
    "化粧品": "화장품",
    "関連": "관련",
    "及び": "및",
    "血液": "혈액",
    "細胞": "세포",
    "飲料": "음료",
    "製薬": "제약",
}


# ── 은행·리츠는 싣지 않는다 ─────────────────────────────────────────
# 회원님 지시(2026-10-29): "은행 리츠 같은 건 어닝사무라이에서 다 빼버려. 일본 미국
# 홍콩 전부 공통." 매출 줄이 없거나(은행은 이자수익·리츠는 임대수익) 실적 표의
# 생김새가 달라 이 화면이 보려는 '매출·영업이익' 틀에 안 맞는다.
#
# 가르는 근거는 시장마다 다르다 — **세부 업종을 먼저, 없으면 이름으로.**
#   일본  업종 `銀行`·`銀行業`·`REIT`, 이름 `投資法人`, TDnet 이름 앞 `Ｒ－`(리츠)·`Ｉ－`(인프라펀드)
#   미국  나스닥 세부 업종 `Major Banks`·`Savings Institutions`·`Real Estate Investment Trusts`
#   홍콩  야후 세부 업종 `Banks - …`·`REIT - …`
# 업종 이름 'Finance'·'Real Estate' 로는 거르지 않는다 — 보험·증권·부동산 개발사까지
# 쓸려 나간다(회원님이 빼라고 한 것은 은행과 리츠뿐이다).
import re as _re
from pathlib import Path as _Path

# 회원님 지시(2026-10-30): "부동산 / 도시가스 / 한전 같은 지역전력 / 임대업 — 평생 볼 일 없을 회사는 아예
# 가져오지 마." 세 시장 공통. 발전(Power Generation·독립발전사)·재생에너지는 남긴다(지역 전력망 회사가 아니다).
_IND_OUT = _re.compile(r"\bbanks?\b|savings institution|real estate|\breit\b|realty|building operators|"
                       r"electric utilities|utilities - regulated|natural gas distribution|water supply|"
                       r"rental|leasing|"
                       # 택배·물류·해운도 뺀다(회원님 10/30). 항공사·철도 차량 제조는 남는다.
                       r"freight|courier|marine transportation|marine shipping|trucking|logistics", _re.I)
# 나스닥이 「Marine Transportation」에 함께 넣는 해운 아닌 회사(11/23 회원님: 바이킹 VIK 가 왜 없나).
# 위 해운 거름에 같이 쓸려 나갔으므로 세부 업종을 바로잡는다 — scrape_caps 가 caps.json 에 쓸 때 얹는다.
IND_FIX = {"us:VIK": "Cruise Lines", "us:CCL": "Cruise Lines", "us:RCL": "Cruise Lines", "us:NCLH": "Cruise Lines",
           "us:GD": "Aerospace & Defense", "us:HII": "Shipbuilding & Defense",
           "us:MBUU": "Recreational Boats", "us:MCFT": "Recreational Boats",
           "us:BIP": "Infrastructure Operations", "us:BIPC": "Infrastructure Operations"}
_US_NAME_BANK = _re.compile(r"\bbancorp|\bbancshares|\bbankshares|\bbanc\b|\bbank\b", _re.I)
# 나스닥 목록에서 세부 업종이 빠진 날에도 걸리게 — 아파트 리츠(AvalonBay Communities · Equity Residential · Elme Communities)·Modiv 는 이름에 REIT 가 없다(12/24)
_US_NAME_REIT = _re.compile(r"\breit\b|real estate investment trust|realty trust|\bcommunities\b|\bresidential\b|\bapartments?\b|^modiv\b", _re.I)
_HK_NAME_OUT = _re.compile(r"\bbank\b|\bbk\b|銀行|航運|物流|\bshipping\b|\blogistics\b|\breit\b|產業信託|置業信託|房託|房地產投資信託|"
                          r"地產|置業|物業|燃氣|煤氣|電力|電能|\bproperties\b|\bestates?\b|"
                          # 건설·교육도 뺀다(회원님 12/3: "홍콩에 무슨 부동산, 건설, 교육 이런 회사들 다 없애 버려")
                          r"建築|建設|建工|\bconstruction\b|教育|\beducation\b|學校|学校", _re.I)
# 홍콩만 더 빼는 세부 업종(야후) — 건설·교육(12/3). 부동산(Real Estate)은 위 _IND_OUT 이 세 시장 공통으로 이미 뺀다.
_HK_IND_OUT = _re.compile(r"engineering & construction|residential construction|education & training", _re.I)
_JP_SECT_OUT = {"銀行", "銀行業", "REIT", "不動産", "不動産業", "電力", "ガス", "電気・ガス業",
                "陸運", "陸運業", "海運", "海運業", "倉庫", "倉庫・運輸関連業"}       # 철도·택배·물류·해운(10/30)
# 철도·지하철도 뺀다(회원님 10/30: "일본 철도, 지하철 뭐 이런 회사들은 보내지 마. 어닝사무라이에도 넣지 말고").
# 업종 '陸運'은 택배·물류(야마토·SG)까지 묶여 있어 이름으로 가른다.
# ETF·ETN 은 회사가 아니다 — 결산단신을 내지만 전망이 없어 가이던스 점검에 '미확인' 125곳으로 쌓였다(10/31).
# 이름 규칙은 끝·앞머리로만(ブルボン·ミネベア·ダブルスタンダード·ファインデックス 같은 진짜 회사를 안 건드리게).
# 제목 규칙(ETF_TITLE)은 결산단신 제목의 「（2026年２月10日～2026年８月10日）」 계산기간·「ＥＴＦ」·「ＥＴＮ」.
ETF_TITLE = _re.compile(r"ＥＴＦ|ＥＴＮ|上場投信|年\s*\d+\s*月\s*\d+\s*日\s*～")
_JP_ETF_NAME = (r"ＥＴＦ|ＥＴＮ|^ＮＦ|^ＭＸＳ|^ＭＸ|^ｉ[ＳＦ]|^ＧＸ|^ＳＭＤＡＭ|^ＮＺＡＭ|^ＳＭＴ|^上場|^ｉシェアーズ|"
                r"(ブル|ベア)$|インバース|レバレッジ|Ｊリート|リート(コア|指数)?$|先物|ＶＩＸ|ヘッジ(有|無|あり|なし)$|アクティブ$")
_JP_NAME_OUT = _re.compile(r"投資法人|銀行|銀$|国債|社債|債券|^Ｏｎｅ|^[ＲＩＥRIE][－\-]|不動産|地所|リース|電力|瓦斯|ガス(?!ト)|" + _JP_ETF_NAME + "|"
                           r"鉄道|電鉄|地下鉄|旅客|急行|東急|阪急|近鉄|京成|京阪|相鉄|西武ホールディングス|"
                           r"^[ＪJ][ＲR]|メトロ|京急|小田急|京王|東武|名鉄|南海電|西鉄")       # TDnet 줄임 이름(ＪＲ東日本·東京メトロ)


# **캐는 회사(광산·석유가스 생산·정유·석탄)는 맨 뒷줄**(회원님 11/11: "미국에 쓰잘데없는 회사가 너무 많다 — 광산이든 정유든 채굴하는 회사는
# 텔레로 쏘지 말고 업데이트도 제일 후순위로"). 화면에서 빼지는 않는다 — 알림을 안 보내고, 수집 대기줄에서 맨 뒤에 선다.
# 11/11 넓힘(회원님: "유전 서비스·파이프라인·도시가스·금속 가공·구리 가공 이런 것도 싹 다, 모든 시장에서"): 유전 서비스·장비, 송유·가스관, 가스 배급,
# 금속 가공, 철강, 알루미늄, 비철금속(일본 非鉄金属·金属製品·鉄鋼·ガス)까지. 일본 「電気・ガス業」은 전력회사가 섞여 있어 안 넣었다.
_EXTRACT_IND = _re.compile(
    r"(?i)oil & gas|oil/gas|oil and gas|oilfield|integrated oil|oil refining|natural gas|regulated gas|precious metals|metal mining|\bmining\b|"
    r"metals and minerals|metal fabrication|\bcoal\b|steel|aluminum|^gold$|^silver$|^copper$|uranium|\bpaper\b|pulp|forest products|lumber & wood|farming/seeds|farm products|agricultural inputs|agricultural chemicals|meat/poultry/fish")
# **미국 EPC·건설·주택 건설사도 같은 대우**(회원님 11/13: "미국에서 EPC 건설 주택 이런 회사들 다 빼버려 알림에서, 업데이트도 가장 후순위").
# 미국에만 건다 — 일본 建設業 은 수주 지표를 보는 업종이라 그대로 둔다. realtime/app.py 의 TG_OUT_BUILD_US 와 같이 고친다.
_BUILD_US = _re.compile(r"(?i)homebuilding|engineering & construction|line construction|bldg contractors|building materials|building products")
# 나스닥이 'Military/Government/Technical' 로 묶어 업종으로는 안 걸리는 EPC·토목 회사 — 플루어·KBR·제이콥스·에이콤·그래닛·스탠텍·테트라텍 등
BUILD_ADD = {"us:FLR", "us:KBR", "us:J", "us:ACM", "us:GVA", "us:STN", "us:TTEK", "us:ROAD", "us:ORN", "us:SHIM", "us:SLND", "us:CDNL", "us:WLDN", "us:MWH"}
_EXTRACT_JP = {"水産", "水産・農林業", "수산", "수산·농림", "パルプ・紙", "펄프·종이", "鉱業", "石油", "石油・石炭製品", "非鉄金属", "非鉄金属製品", "金属製品", "鉄鋼", "ガス", "광업", "석유", "석유·석탄제품", "비철금속", "비철금속제품", "금속제품", "철강", "가스"}


# **업종은 비철금속이지만 AI 수혜주라 빼지 않는 회사**(회원님 11/11: "스미토모전공 같은 회사는 광케이블이 있잖아 — 제외해야지").
# 전선·광섬유: 스미토모전공 5802 · 후루카와전공 5801 · 후지쿠라 5803 · SWCC 5805 / 반도체·AI 서버 소재: JX금속 5016 · 미쓰이금속 5706.
# 11/12 회원님이 고른 'A' 묶음을 더했다: SUMCO 3436 · RS테크놀로지스 3445(웨이퍼) · 토카로 3433(반도체 장비 코팅) · 닛파쓰 5991(HDD 서스펜션) /
# 미국 파커하니핀 PH · 하우멧 HWM · ATI · 카펜터 CRS(항공·특수합금) · 제너락 GNRC(데이터센터 비상 발전) · 베이커휴즈 BKR(가스터빈) · X-에너지 XE(소형 원전).
# 더 넣고 빼려면 이 목록과 realtime/app.py 의 TG_KEEP 을 같이 고친다.
EXTRACT_KEEP = {"jp:5802", "jp:5801", "jp:5803", "jp:5805", "jp:5016", "jp:5706",
     "jp:3436", "jp:3445", "jp:3433", "jp:5991",
     "us:PH", "us:HWM", "us:GNRC", "us:ATI", "us:CRS", "us:BKR", "us:XE",
     # 11/13: 건설 업종이지만 데이터센터·전력망을 짓는 회사 — 콴타 PWR · 컴포트시스템즈 FIX · 엠코 EME · IES · 마스텍 MTZ · 프리모리스 PRIM · MYR · 스털링 STRL
     "us:PWR", "us:FIX", "us:EME", "us:IESC", "us:MTZ", "us:PRIM", "us:MYRG", "us:STRL"}


def extractive(mkt, sector="", industry="", key=""):
    """광산·석유가스 생산·정유·석탄 회사인가(세부 업종이 있으면 그것으로, 일본은 업종으로). key 가 EXTRACT_KEEP 에 있으면 아니다."""
    if key and key in EXTRACT_KEEP:
        return False
    if mkt == "jp":
        return (sector or "") in _EXTRACT_JP
    if key in BUILD_ADD:
        return True
    return bool(industry) and bool(_EXTRACT_IND.search(industry) or (mkt == "us" and _BUILD_US.search(industry)))


# ── 영원히 안 싣는 회사(회원님이 하나씩 짚은 것) — 사이트(캘린더·검색·상세창)와 텔레그램 알림 둘 다에서 뺀다 ──
# 더하려면 '시장:코드' 를 이 목록에 넣고 main 에 올린 뒤 railway 가지에도 민다(서버가 이 파일을 읽는다).
# 12/3 회원님: "알람이든 어닝사무라이에서든 영원히 없앨 회사 — 얘네 다 없애 버려."(신발·의류 소매·중국 중고차 SaaS)
# 목록은 data/blocked.json — 코드에 두면 회사 하나 뺄 때마다 실시간 서버를 다시 배포해야 했다(12/3~4 이틀에 여덟 번 재시작).
# 서버는 main 의 이 파일을 10분마다 새로 받고(History.FILES), blocked() 는 파일이 바뀌면 다시 읽는다.
_BLOCK_FILE = _Path(__file__).parent / "data" / "blocked.json"
_BLOCK = {"mtime": None, "set": frozenset()}


def blocked_set():
    """영구 제외 목록(data/blocked.json 의 keys) — 파일이 바뀌었을 때만 다시 읽는다. 못 읽으면 앞서 읽은 것을 쓴다."""
    try:
        mt = _BLOCK_FILE.stat().st_mtime
        if mt != _BLOCK["mtime"]:
            import json as _json
            _BLOCK["set"] = frozenset(_json.loads(_BLOCK_FILE.read_text(encoding="utf-8")).get("keys") or [])
            _BLOCK["mtime"] = mt
    except (OSError, ValueError):
        pass
    return _BLOCK["set"]


# 홍콩 시총 하한 — 이 밑은 사이트·알림 둘 다에서 뺀다(회원님 12/3: "1,000억 언더는 다 지우고 시작해 보자").
# 시총을 모르는 회사(0)는 빼지 않는다 — 못 받은 큰 회사일 수 있다. HK_SMALL_KEEP 은 작아도 남긴다(예스아시아 2209 — 회원님 지정).
HK_MIN_KRW = 1e11
HK_SMALL_KEEP = {"hk:02209"}


def hk_too_small(key, cap_usd_bn, krw_per_usd):
    """홍콩 회사가 시총 1,000억 원 미만인가(cap 은 십억 달러 — caps.json·캘린더 줄과 같은 단위)."""
    if not key.startswith("hk:") or key in HK_SMALL_KEEP or not cap_usd_bn or not krw_per_usd:
        return False
    return cap_usd_bn * 1e9 * krw_per_usd < HK_MIN_KRW


# 시장별 시총 하한 — 이 밑은 사이트(캘린더·검색·상세창)에서 뺀다. 회원님 12/11: "일본, 홍콩, 미국 다 시총 500억 언더는 걍 싹 다 지워버려".
# 홍콩은 12/3 부터 1,000억이라 그대로 둔다(더 높다). 시총을 모르는 회사(0)는 빼지 않는다 — 못 받은 큰 회사일 수 있다.
MIN_KRW_BY_MKT = {"us": 5e10, "jp": 5e10, "hk": HK_MIN_KRW}
# 작아도 남기는 회사 — 회원님 12/11 차트 보고 고름: 컨범(공장 자동화 진공 부품) · NKK스위치즈(산업용 스위치) · 세컨드사이트애널리티카(AI 도입 지원) · 토리도리(인플루언서 마케팅).
SMALL_KEEP = {"jp:6265", "jp:6943", "jp:5028", "jp:9337",
              "jp:2928"}   # RIZAP 그룹 — 삿포로 단독 상장이라 야후 시총이 없다(연매출 1,500억 엔대). 시총 모름 거름의 예외


def too_small(key, cap_usd_bn, krw_per_usd):
    """시장별 하한(MIN_KRW_BY_MKT)보다 시총이 작은가. 홍콩 예외(HK_SMALL_KEEP)는 그대로."""
    m = key.split(":")[0]
    if key in SMALL_KEEP:
        return False
    if m == "hk":
        return hk_too_small(key, cap_usd_bn, krw_per_usd)
    lo = MIN_KRW_BY_MKT.get(m)
    if not lo or not cap_usd_bn or not krw_per_usd:
        return False
    return cap_usd_bn * 1e9 * krw_per_usd < lo


# 홍콩 '짜치는 회사' 거름의 예외 — 회원님 12/3: IMAX차이나·퉁런탕은 남기고, 퍼펙트메디컬도 · "산업이 미용이면 다 빼(남겨) — 산업 순풍이 좋다".
# 미용 여부는 build.py 의 hk_weak 가 한국어 사업 설명(미용·뷰티·화장품·성형·에스테틱)으로 본다.
HK_WEAK_KEEP = {"hk:01970", "hk:01666", "hk:01830"}
HK_BEAUTY = _re.compile(r"미용|뷰티|화장품|코스메틱|성형|에스테틱|피부 관리|피부관리|스킨케어|향수|색조|(?i:beauty|cosmetic|skincare|skin care|aesthetic)")


# 홍콩·미국에 같이 상장한 **같은 회사**(회원님 12/18 비원 메디슨 6160: 홍콩 쪽은 4Q21 부터·제품별 3분기뿐인데 미국 ONC 는 SEC 원문 1Q17 부터).
# 짝이 맞는 것만 손으로 적는다 — 영문 이름 자동 짝짓기는 틀린다(홍콩 FIRST SERVICE ≠ 캐나다 FirstService, 홍콩 PROGRESSIVE P ≠ 미국 프로그레시브).
# build.py 의 dual_fill 이 이력이 긴 쪽으로 짧은 쪽을 메운다(겹치는 분기 매출이 맞을 때만 — 통화가 다르면 비율이 일정할 때만).
HK_US_DUAL = {
    "hk:06160": "us:ONC",  "hk:09987": "us:YUMC", "hk:09688": "us:ZLAB", "hk:00013": "us:HCM",
    "hk:09988": "us:BABA", "hk:09618": "us:JD",   "hk:09999": "us:NTES", "hk:09888": "us:BIDU",
    "hk:09626": "us:BILI", "hk:09961": "us:TCOM", "hk:09868": "us:XPEV", "hk:02015": "us:LI",
    "hk:09866": "us:NIO",  "hk:09898": "us:WB",   "hk:01698": "us:TME",  "hk:02423": "us:BEKE",
    "hk:02026": "us:PONY", "hk:09901": "us:EDU",  "hk:02057": "us:ZTO",  "hk:09896": "us:MNSO",
    "hk:02518": "us:ATHM", "hk:01179": "us:HTHT", "hk:03896": "us:KC",   "hk:02391": "us:TUYA",
    "hk:02390": "us:ZH",   "hk:09991": "us:BZUN", "hk:02525": "us:HSAI", "hk:00800": "us:WRD",
    "hk:06623": "us:LU",   "hk:03660": "us:QFIN", "hk:06686": "us:NOAH",
}


def blocked(mkt, code):
    """회원님이 영원히 빼라고 한 회사인가(data/blocked.json)."""
    return f"{mkt}:{code}" in blocked_set()


# 업종 규칙에 걸리지만 남길 회사 — 야후 업종이 실제 사업과 다른 것. 둥팡전쉬안 01797 은 '교육'으로 잡히지만 라이브커머스 회사다(12/3).
# 큐소 유통 9369 은 업종이 陸運(물류)이라 빠졌지만 회원님이 넣으라고 했다(12/21: "9369 JP 얘도 어닝사무라이에 추가해줘야지").
EXCLUDE_KEEP = {"hk:01797", "jp:9369"}


def excluded(mkt, name="", sector="", industry="", key=""):
    """은행·리츠·부동산·도시가스·지역전력·임대업인가. 세부 업종(industry)이 있으면 그것만 보고, 없을 때만 이름을 본다.
    (홍콩은 업종이 있어도 이름을 한 번 더 본다 — 건설·교육·부동산, 12/3.) key('시장:코드')가 EXCLUDE_KEEP 이면 아니다."""
    if key and key in EXCLUDE_KEEP:
        return False
    if mkt == "jp":
        return sector in _JP_SECT_OUT or bool(_JP_NAME_OUT.search(name or ""))
    if industry:
        return bool(_IND_OUT.search(industry) or (mkt == "hk" and (_HK_IND_OUT.search(industry) or _HK_NAME_OUT.search(name or ""))))
    if mkt == "us":
        if sector == "Finance" and _US_NAME_BANK.search(name or ""):
            return True
        return sector == "Real Estate" and bool(_US_NAME_REIT.search(name or ""))
    if mkt == "hk":
        return bool(_HK_NAME_OUT.search(name or ""))
    if mkt == "kr":                     # 한국은 손으로 고른 목록(소비재·메모리·기판·전력기기)이라 은행·리츠가 없다 — 업종 이름으로만 한 번 더
        return bool(_re.search(r"은행|리츠|부동산|금융지주", (sector or "") + " " + (name or "")))
    return False


# ── 상장은 했는데 실적 발표일이 아직 없는 미국 회사(회원님 12/1: "앤트로픽이 업데이트가 안 됐다 — 신규 상장주들 놓치고 있을 것") ──
# 미국 종목은 나스닥 실적 캘린더에 날짜가 잡혀야 들어온다. 갓 상장한 회사는 지난 발표가 없고 첫 발표일은 수집 범위(60일 앞) 밖이라
# 일정·검색·시총 어디에도 없었다(앤트로픽 ANT: 11/19 상장 · 시총 1.2조 달러). 전 상장 종목 목록은 이미 받고 있다 —
# `scrape_us_fpi.py` 가 여섯 시간마다 받는 나스닥 스크리너(`data/earnings_us_fpi.json` 의 screen, 시총 3억 달러↑).
# 거기 있는데 캘린더·6-K 어디에도 없는 **회사**만 골라 검색·상세창에 올린다(build.py). 발표일은 지어 넣지 않는다 — 달력에는
# 나스닥이 날짜를 주는 순간 평소 길로 들어오고, 그때 이 목록에서는 저절로 빠진다.
# 펀드·ETF·스팩·우선주·채권은 뺀다. 캘린더에 없는 금융 종목은 실측(12/1) 77개가 전부 폐쇄형 펀드·신탁이라 그 세부 업종은 통째로 뺀다
# (새로 상장한 증권·핀테크 회사는 첫 발표일이 잡힐 때 평소 길로 들어온다 — 오검출 하나가 놓침 하나보다 나쁘다).
_LISTED_NOT_CO = _re.compile(
    r"(?i)\bfunds?\b|\btrust\b|\betf\b|\betn\b|\bbonds?\b|\bincome\b|municipal|depositar|\bstrats\b|"
    r"acquisition corp|merger corp|\bspac\b|\bportfolio\b|total return|\bl\.?p\.?$")
_LISTED_IND_OUT = _re.compile(
    r"(?i)^trusts except|^investment managers|^investment bankers|^finance companies|^finance/investors services|^blank checks")


# 과거 실적이 한 해치가 안 돼도 검색에 남길 회사 — 회원님이 고른 것(12/2: "애질리티 로보틱스만 한번 해보자" — 휴머노이드 로봇).
US_LISTED_KEEP = {"AGLT"}


def us_listed_only(here=None):
    """[{code, name, sector, cap(십억 달러)}] — 스크리너에는 있는데 실적 캘린더·6-K 에 없는 미국 상장 회사. 시총 큰 순.
    자료가 없거나 깨졌으면 빈 목록(없는 것을 지어내지 않는다)."""
    import json as _json
    from pathlib import Path as _Path
    d = _Path(here or __file__).parent / "data" if not here else _Path(here) / "data"
    try:
        fpi = _json.loads((d / "earnings_us_fpi.json").read_text(encoding="utf-8"))
        cal = _json.loads((d / "earnings_us.json").read_text(encoding="utf-8")).get("rows", [])
    except (OSError, ValueError):
        return []
    screen = (fpi.get("screen") or {}).get("rows") or {}
    if len(screen) < 1000 or len(cal) < 1000:        # 껍데기 목록으로 '없는 회사'를 지어내지 않는다
        return []
    try:
        ind = _json.loads((d / "caps.json").read_text(encoding="utf-8")).get("industries", {})
    except (OSError, ValueError):
        ind = {}
    have = {r.get("code") for r in cal} | {r.get("code") for r in fpi.get("rows", [])}
    out = []
    for code, v in screen.items():
        if code in have or not isinstance(v, list) or len(v) < 3 or blocked("us", code):
            continue
        if len(code) == 5 and code[-1] in "WRU":        # 나스닥 다섯 글자 끝 W·R·U = 워런트·권리·유닛
            continue
        cap, name, sector = v[0], v[1] or "", v[2] or ""
        i = ind.get("us:" + code, "")
        i = "" if i == "-" else i
        if not name or _LISTED_NOT_CO.search(name) or _LISTED_IND_OUT.search(i) or excluded("us", name, sector, i):
            continue
        out.append({"code": code, "name": name, "sector": sector, "cap": cap})
    out.sort(key=lambda r: (-r["cap"], r["code"]))
    return out


# 시총을 못 받았지만(지방 거래소 단독 상장 — 야후에 시세가 없다) 규모 필터를 통과시킬 일본 회사. 매출 1,000억 엔 이상은 build.py 의
# nocap_keep_jp 가 스스로 남기므로, 여기에는 **실적 수치가 아직 안 실려 매출로 못 가르는 큰 회사**만 적는다(12/1).
# 오카야코키 7485(나고야 · 2027/2期 회사 예상 매출 1.2조 엔 · 영업이익 390억 엔).
JP_NOCAP_KEEP = set()       # 12/2 비움 — 오카야코키 7485 는 실적 수치가 없어 뺐다(회원님: 과거 실적 없는 회사는 의미 없다)
# 매출은 1,000억 엔을 넘지만 회원님이 빼라고 한 회사(12/1: "도매상 두 개도 빼줘" — 매출만 크고 이익이 얇다).
# 호쿠야쿠·다케야마 3055(의약품 도매 · 영업이익률 0.5%) · 마루이치산쇼 8228(식품 도매 · 0.8%).
JP_NOCAP_DROP = {"jp:3055", "jp:8228"}


import math
from datetime import datetime, timezone


def _quote(r):
    return ((r.get("indicators") or {}).get("quote") or [{}])[0]


def drop_odd(r):
    """야후 차트 결과(chart.result[0])에서 한 봉만 앞뒤 둘 다와 30배 넘게(마지막 봉은 1,000배) 어긋나면 잘못 온 값이라 뺀다
    (퓨처 4722: 2,434 → 243억 → 2,435엔)."""
    cl = _quote(r).get("close") or []
    at = [i for i, c in enumerate(cl) if c and c > 0]
    odd = [i for a, i, b in zip(at, at[1:], at[2:]) if all(not 1 / 30 < cl[i] / cl[j] < 30 for j in (a, b))]
    if len(at) > 1 and at[-2] not in odd and not 1e-3 < cl[at[-1]] / cl[at[-2]] < 1e3:
        odd.append(at[-1])
    for i in odd:
        cl[i] = None


def split_breaks(r, wide=False):
    """야후 분할 기록(events.splits) 가운데 **일봉이 정말 그 비율만큼 한 번 끊긴 것** — [(분할일, 비율, 앞 봉 시각, 뒤 봉 시각)](12/24).
    야후는 대개 옛 시세를 나눠서 주지만 몇 회사는 기록만 주고 안 나눈다 — 기록만 보고 나누면 멀쩡한 회사가 망가지고, 떨어진 것만 봐도 안 된다
    (진짜 폭락: 브레톤 01333). 끊긴 자리는 분할일이거나 그 열흘쯤 앞이다(딥제로 02723: 10-16 분할, 10-06 부터 나눈 값). 며칠 만에 도로
    튀면(TOPIX ETF 1306: 이틀만 1/10) 옛 시세는 멀쩡한 것이라 뺀다. **주봉·3개월봉으로는 판단하지 말 것** — 3대2 분할 다음 주에 그냥 20%
    떨어진 것과 안 갈린다(인터링크 LINK·레지디오 REZI 를 또 나눴다). wide = 주봉에서 일봉으로 확인할 후보만 넉넉히 고를 때."""
    ts, cl = r.get("timestamp") or [], _quote(r).get("close") or []
    at = [i for i, c in enumerate(cl[:len(ts)]) if c and c > 0]
    step = [(ts[a], ts[b], math.log(cl[b] / cl[a])) for a, b in zip(at, at[1:])]
    out = []
    for s in sorted(((r.get("events") or {}).get("splits") or {}).values(), key=lambda s: -(s.get("date") or 0)):
        try:
            day, n = s["date"], float(s["numerator"]) / float(s["denominator"])
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            continue
        if not n > 0 or 1 / 1.4 < n < 1.4:                   # 작은 주식배당은 하루 등락과 구별이 안 된다
            continue
        want, room = math.log(n), (0.75 if wide else 0.25) * abs(math.log(n))
        hit = [(abs(x + want), a, b) for a, b, x in step
               if abs(x + want) < room and a <= day + 3 * 86400 and b >= day - 14 * 86400 - (b - a) and b not in {c[3] for c in out}]
        if not hit:
            continue
        _, a, b = min(hit)
        if not wide and any(abs(x - want) < room and abs(t - b) <= 20 * 86400 for _, t, x in step):    # 도로 튄 자리가 있다
            continue
        out.append((day, n, a, b))
    return out


def cut_prices(r, cuts):
    """split_breaks 가 찾은 자리 앞의 시·고·저·종가를 비율로 나누고 거래량을 곱한다 — 봉 간격이 무엇이든. 끊긴 자리가 봉 안이면
    (주봉·3개월봉) 종가는 뒤 값이고, 시가와 높은 쪽(병합이면 낮은 쪽) 끝이 앞 값이다."""
    ts, q = r.get("timestamp") or [], _quote(r)
    o, h, lo, c, v = (q.get(k) or [] for k in ("open", "high", "low", "close", "volume"))
    for _, n, a, b in cuts:
        for i, t in enumerate(ts):
            if t > a:
                break
            whole = i + 1 < len(ts) and ts[i + 1] <= b       # 봉이 통째로 끊긴 자리 앞
            for x in (o, h, lo, c) if whole else (o, h if n > 1 else lo):
                if i < len(x) and x[i]:
                    x[i] /= n
            if whole and i < len(v) and v[i]:
                v[i] = int(v[i] * n)
            if not whole:                                    # 고가는 시가·종가보다 낮을 수 없다(저가는 거꾸로)
                ends = [x[i] for x in (o, c) if i < len(x) and x[i]]
                for x, f in ((h, max), (lo, min)):
                    if i < len(x) and x[i]:
                        x[i] = f([x[i]] + ends)


def unsplit(r):
    """**일봉** 전용 — 잘못 온 봉을 빼고, 야후가 주식분할을 알면서 안 나눠 준 옛 시세를 그 자리에서 나눈다(시마무라 8227: 3대1 인데 알림 그림이
    「2년 -62.9%」). 부를 때 주소에 events=div%2Csplits. 돌려주는 것 = 고친 분할 [(날짜, 비율)]. 다시 불러도 또 나누지 않는다."""
    drop_odd(r)
    cuts = split_breaks(r)
    cut_prices(r, cuts)
    return [(datetime.fromtimestamp(day, timezone.utc).date().isoformat(), round(n, 4)) for day, n, _, _ in cuts]
