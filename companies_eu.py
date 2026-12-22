# -*- coding: utf-8 -*-
"""
유럽 회사 사전 — 회원님 12/9(docs/intent/europe.md). 한국·일본·미국 회사와 나란히 볼 피어만 손으로 고른 목록이다.
업종: 화장품·미용 / 명품·의류 / AI·반도체·전력기기. 텔레그램은 안 보낸다.

열쇠는 'eu:코드'(stockanalysis 의 거래소 코드 — OR, ASML, HM.B 처럼). sa 는 stockanalysis 주소 조각(거래소/코드),
yh 는 야후 시세 기호(시총 scrape_caps 용). 회사를 더하고 빼려면 여기만 고치면 된다 — scrape_eu.py 가 다음 실행에 받는다.
"""

GROUP_ORDER = ["화장품·미용", "명품·의류", "반도체", "전력기기·전선", "바이오", "기타"]

# 코드: (한글 이름, 영문 이름, stockanalysis 거래소/코드, 야후 기호, 업종 묶음)
LIST = {
    # 화장품·미용
    "OR":    ("로레알", "L'Oréal", "epa/OR", "OR.PA", "화장품·미용"),
    "BEI":   ("바이어스도르프", "Beiersdorf", "etr/BEI", "BEI.DE", "화장품·미용"),
    "GALD":  ("갈더마", "Galderma", "swx/GALD", "GALD.SW", "화장품·미용"),
    "ITP":   ("인터파퓸", "Interparfums", "epa/ITP", "ITP.PA", "화장품·미용"),
    "PUIG":  ("푸이그", "Puig Brands", "bme/PUIG", "PUIG.MC", "화장품·미용"),
    # 명품·의류
    "MC":    ("LVMH", "LVMH", "epa/MC", "MC.PA", "명품·의류"),
    "RMS":   ("에르메스", "Hermès", "epa/RMS", "RMS.PA", "명품·의류"),
    "KER":   ("케링", "Kering", "epa/KER", "KER.PA", "명품·의류"),
    "MONC":  ("몽클레르", "Moncler", "bit/MONC", "MONC.MI", "명품·의류"),
    "ITX":   ("인디텍스", "Inditex", "bme/ITX", "ITX.MC", "명품·의류"),
    "HM.B":  ("H&M", "H&M", "sto/HM.B", "HM-B.ST", "명품·의류"),
    "ADS":   ("아디다스", "adidas", "etr/ADS", "ADS.DE", "명품·의류"),
    "PUM":   ("퓨마", "Puma", "etr/PUM", "PUM.DE", "명품·의류"),
    # 반도체
    "ASML":  ("ASML", "ASML", "ams/ASML", "ASML.AS", "반도체"),
    "ASM":   ("ASMI", "ASM International", "ams/ASM", "ASM.AS", "반도체"),
    "BESI":  ("BE세미컨덕터", "BE Semiconductor", "ams/BESI", "BESI.AS", "반도체"),
    "IFX":   ("인피니언", "Infineon", "etr/IFX", "IFX.DE", "반도체"),
    "STMPA": ("ST마이크로", "STMicroelectronics", "epa/STMPA", "STMPA.PA", "반도체"),
    "ATS":   ("AT&S", "AT&S", "vie/ATS", "ATS.VI", "반도체"),
    # 전력기기·전선
    "ENR":   ("지멘스에너지", "Siemens Energy", "etr/ENR", "ENR.DE", "전력기기·전선"),
    "SU":    ("슈나이더", "Schneider Electric", "epa/SU", "SU.PA", "전력기기·전선"),
    "ABBN":  ("ABB", "ABB", "swx/ABBN", "ABBN.SW", "전력기기·전선"),
    "PRY":   ("프리즈미안", "Prysmian", "bit/PRY", "PRY.MI", "전력기기·전선"),
    "NEX":   ("넥상스", "Nexans", "epa/NEX", "NEX.PA", "전력기기·전선"),
    "NKT":   ("NKT", "NKT", "cph/NKT", "NKT.CO", "전력기기·전선"),
    "SIE":   ("지멘스", "Siemens", "etr/SIE", "SIE.DE", "전력기기·전선"),
    # 바이오 — 회원님 12/17("여기 나오는 바이오 회사들 다 넣어") · CDMO·공장 소모품·제약
    "LONN":  ("론자", "Lonza", "swx/LONN", "LONN.SW", "바이오"),
    "SRT3":  ("사토리우스", "Sartorius", "etr/SRT3", "SRT3.DE", "바이오"),
    "BANB":  ("바켐", "Bachem", "swx/BANB", "BANB.SW", "바이오"),
    "MRK":   ("머크 KGaA", "Merck KGaA", "etr/MRK", "MRK.DE", "바이오"),
    "ROP":   ("로슈", "Roche", "swx/ROP", "ROP.SW", "바이오"),   # 2026 년에 ROG → ROP 로 코드가 바뀌었다(옛 주소는 빈 페이지, 12/22)
}

COMPANIES = {c: {"name": v[0], "en": v[1], "sa": v[2], "yh": v[3], "sector": v[4]} for c, v in LIST.items()}

# 다른 시장 사전과 같은 꼴: 코드 -> (이름, 영문, 테마 묶음). 목록 전체가 주목종목이다.
NOTABLE = {c: (v["name"], v["en"], v["sector"]) for c, v in COMPANIES.items()}
NAMES = {}
