# -*- coding: utf-8 -*-
"""
한국 회사 사전 — 다른 시장 사전(companies_hk.py 등)과 같은 꼴: GROUP_ORDER · NOTABLE · NAMES.

한국은 손으로 고른 목록(소비재·메모리·기판·전력기기, 시총 1조 원↑ — docs/intent/korea.md)이라
**목록 전체가 주목종목**이다. 목록은 data/earnings_kr.json 의 companies(kr_pack.py 가 만든다)에서 읽는다 —
회사를 더하고 빼려면 data/kr_raw 에 넣고 kr_pack.py 를 다시 돌린다. 여기는 업종 → 테마 묶음만 정한다.

이름은 이미 한글이라 음차(translit)를 거치지 않는다. 영문명은 받아 둔 것이 없어 비워 둔다(지어 넣지 않는다).
"""
import json
from pathlib import Path

GROUP_ORDER = [
    "식품·음료",
    "화장품·미용",
    "의류·생활용품",
    "제약·의료기기",
    "엔터",
    "메모리",
    "기판",
    "전력기기·전선",
    "로봇",
    "항공",
    "보안",
    "기타",
]

# earnings_kr.json 의 sector → 테마 묶음. 여기 없는 업종은 '기타'.
SECTOR_GROUP = {
    "식품": "식품·음료", "음료·주류": "식품·음료", "담배": "식품·음료",
    "화장품": "화장품·미용", "화장품 ODM": "화장품·미용", "화장품 유통": "화장품·미용", "미용": "화장품·미용",
    "화장품 용기": "화장품·미용",
    "의류": "의류·생활용품", "생활용품": "의류·생활용품",
    "완구": "의류·생활용품",   # 오로라월드(팜팜즈 봉제인형) — 회원님 12/14 지정
    "제약·화장품": "제약·의료기기", "제약·미용": "제약·의료기기", "의료기기": "제약·의료기기",
    "엔터": "엔터",
    "메모리": "메모리",
    "기판": "기판",
    "전력기기": "전력기기·전선", "전선": "전력기기·전선",
    "로봇": "로봇",          # 에스피지(감속기·모터) · 로보티즈(액추에이터) — 회원님 12/11 지정
    "항공": "항공",          # 제주항공·진에어·트리니티항공(옛 티웨이)·에어부산 — 상장 LCC 전부, 회원님 12/14
    "보안": "보안",          # 안랩부터 상장 사이버보안 24곳 — 회원님 12/14 ("국내 보안회사들도 좀 해줘. 안랩부터 해서")
}


def _load():
    try:
        d = json.loads((Path(__file__).parent / "data" / "earnings_kr.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d.get("companies") or {}


COMPANIES = _load()          # 코드 -> {name, sector, mkt, cap_krw}

NOTABLE = {code: (c.get("name") or code, "", SECTOR_GROUP.get(c.get("sector") or "", "기타"))
           for code, c in COMPANIES.items()}

NAMES = {}
